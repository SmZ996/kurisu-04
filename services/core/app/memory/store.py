"""Four-layer memory store built from scratch with stdlib `sqlite3` (WAL + FTS5) and `numpy`.

Zero GPL code reuse. Enforces:
- Primary vector dimension lock (`1024` float32 BLOBs on `episodes` / `facts`).
- Separate `fallback_vectors` table keyed by `(item_type, item_id, namespace)` for strict
  dimension/namespace isolation when fallback online embeddings are enabled.
- Mandatory non-empty `evidence` on every `profile` record.
- Safe mixed CJK + ASCII FTS5 tokenization (preserves proper nouns like `Dr Pepper`, `Kurisu04`).
"""

from __future__ import annotations

import re
import sqlite3
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from app.memory.decay import DecayParams, compute_retention, is_frozen, reinforce_state
from app.memory.embeddings import (
    DEFAULT_PRIMARY_DIM,
    DimensionMismatchError,
    normalize_l2,
    pack_vector,
    unpack_vector,
)

_ASCII_WORD_RE = re.compile(r"[A-Za-z0-9_]+")
_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")
_NORM_STRIP_RE = re.compile(r"[\s，。！？；：、,.!?;:\"'`()（）\[\]【】]+")
_PRIMARY_NAMESPACE = "local_bge_m3_1024"


def tokenize_for_fts(text: str) -> str:
    """Produce space-delimited ASCII tokens + overlapping CJK bigrams/unigrams for FTS5."""
    tokens: list[str] = []
    for word in _ASCII_WORD_RE.findall(text):
        low = word.lower()
        if low:
            tokens.append(low)
    for run in _CJK_RUN_RE.findall(text):
        length = len(run)
        if length == 1:
            tokens.append(run)
        else:
            for i in range(length - 1):
                tokens.append(run[i : i + 2])
            for ch in run:
                tokens.append(ch)
    return " ".join(tokens)


def build_fts_query(query: str) -> str:
    """Build an injection-safe FTS5 MATCH query string using quoted OR terms."""
    tokens = tokenize_for_fts(query).split()
    if not tokens:
        return ""
    seen: set[str] = set()
    quoted: list[str] = []
    for tok in tokens:
        if tok in seen:
            continue
        seen.add(tok)
        safe = tok.replace('"', "")
        if safe:
            quoted.append(f'"{safe}"')
        if len(quoted) >= 24:
            break
    return " OR ".join(quoted)


def _normalize_fact_text(text: str) -> str:
    return _NORM_STRIP_RE.sub("", text.strip().lower())


@dataclass(frozen=True)
class ShortTermTurn:
    user_text: str
    assistant_text: str
    channel: str
    ts: float


@dataclass(frozen=True)
class EpisodeRecord:
    id: int
    summary: str
    importance: float
    strength: float
    reinforce_count: int
    created_ts: float
    last_reinforced_ts: float
    score: float = 0.0
    retention: float = 1.0


@dataclass(frozen=True)
class FactRecord:
    id: int
    content: str
    topic: str
    strength: float
    reinforce_count: int
    created_ts: float
    last_reinforced_ts: float
    score: float = 0.0
    retention: float = 1.0


@dataclass(frozen=True)
class ProfileRecord:
    key: str
    value: str
    evidence: str
    source_episode_id: int | None
    updated_ts: float


@dataclass(frozen=True)
class RecallResult:
    episodes: list[EpisodeRecord]
    facts: list[FactRecord]
    profile: list[ProfileRecord]
    used_vector_search: bool


class ShortTermBuffer:
    """Layer 0: bounded in-memory working buffer of unarchived dialog turns."""

    def __init__(self, *, max_turns: int = 40) -> None:
        self._turns: deque[ShortTermTurn] = deque(maxlen=max(4, int(max_turns)))
        self._last_active_ts: float = 0.0
        self._lock = threading.RLock()

    def append(
        self,
        user_text: str,
        assistant_text: str,
        *,
        channel: str = "fast_chat",
        ts: float | None = None,
    ) -> None:
        now = time.time() if ts is None else float(ts)
        with self._lock:
            self._turns.append(
                ShortTermTurn(
                    user_text=user_text.strip(),
                    assistant_text=assistant_text.strip(),
                    channel=channel,
                    ts=now,
                )
            )
            self._last_active_ts = now

    @property
    def last_active_ts(self) -> float:
        with self._lock:
            return self._last_active_ts

    def __len__(self) -> int:
        with self._lock:
            return len(self._turns)

    def snapshot(self) -> list[ShortTermTurn]:
        with self._lock:
            return list(self._turns)

    def pop_all(self) -> list[ShortTermTurn]:
        with self._lock:
            turns = list(self._turns)
            self._turns.clear()
            return turns

    def pop_batch(self, max_turns: int) -> list[ShortTermTurn]:
        """Pop up to `max_turns` earliest turns from the front, preserving newer turns."""
        limit = max(1, int(max_turns))
        with self._lock:
            batch: list[ShortTermTurn] = []
            while self._turns and len(batch) < limit:
                batch.append(self._turns.popleft())
            return batch

    def restore_front(self, turns: list[ShortTermTurn]) -> None:
        """Restore turns if background archiving fails so nothing is silently lost."""
        if not turns:
            return
        with self._lock:
            existing = list(self._turns)
            combined = list(turns) + existing
            self._turns.clear()
            for item in combined[-self._turns.maxlen :]:  # type: ignore[operator]
                self._turns.append(item)


class MemoryStore:
    """SQLite (WAL + FTS5) + numpy vector store covering Layers 1-3."""

    def __init__(
        self,
        db_path: str | Path,
        *,
        primary_dim: int = DEFAULT_PRIMARY_DIM,
        decay_params: DecayParams | None = None,
        dedup_similarity_threshold: float = 0.90,
        bm25_weight: float = 0.45,
        vector_weight: float = 0.55,
    ) -> None:
        self.db_path = Path(db_path)
        self.primary_dim = int(primary_dim)
        self.decay = decay_params or DecayParams()
        self.dedup_similarity_threshold = float(dedup_similarity_threshold)
        self.bm25_weight = float(bm25_weight)
        self.vector_weight = float(vector_weight)

        self._lock = threading.RLock()
        self._raw_conn: sqlite3.Connection | None = None

    @property
    def _conn(self) -> sqlite3.Connection:
        with self._lock:
            if self._raw_conn is None:
                if str(self.db_path) != ":memory:":
                    self.db_path.parent.mkdir(parents=True, exist_ok=True)
                conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
                conn.row_factory = sqlite3.Row
                self._init_schema_on(conn)
                self._raw_conn = conn
            return self._raw_conn

    @property
    def is_open(self) -> bool:
        with self._lock:
            return self._raw_conn is not None

    def ensure_open(self) -> None:
        """Explicitly open and initialize SQLite schema when server lifespan starts."""
        with self._lock:
            _ = self._conn

    @staticmethod
    def _init_schema_on(conn: sqlite3.Connection) -> None:
        cur = conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL;")
        cur.execute("PRAGMA synchronous=NORMAL;")
        cur.execute("PRAGMA foreign_keys=ON;")

        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS episodes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                summary TEXT NOT NULL,
                search_text TEXT NOT NULL,
                importance REAL NOT NULL DEFAULT 0.6,
                strength REAL NOT NULL DEFAULT 1.0,
                reinforce_count INTEGER NOT NULL DEFAULT 0,
                created_ts REAL NOT NULL,
                last_reinforced_ts REAL NOT NULL,
                embedding_dim INTEGER,
                embedding_blob BLOB
            );

            CREATE VIRTUAL TABLE IF NOT EXISTS episodes_fts USING fts5(
                episode_id UNINDEXED,
                search_text,
                tokenize = 'unicode61 remove_diacritics 2'
            );

            CREATE TABLE IF NOT EXISTS facts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                content TEXT NOT NULL,
                normalized_text TEXT NOT NULL,
                topic TEXT NOT NULL DEFAULT 'general',
                search_text TEXT NOT NULL,
                strength REAL NOT NULL DEFAULT 1.0,
                reinforce_count INTEGER NOT NULL DEFAULT 0,
                created_ts REAL NOT NULL,
                last_reinforced_ts REAL NOT NULL,
                embedding_dim INTEGER,
                embedding_blob BLOB
            );

            CREATE INDEX IF NOT EXISTS idx_facts_norm ON facts(normalized_text);

            CREATE VIRTUAL TABLE IF NOT EXISTS facts_fts USING fts5(
                fact_id UNINDEXED,
                search_text,
                topic,
                tokenize = 'unicode61 remove_diacritics 2'
            );

            CREATE TABLE IF NOT EXISTS profile (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                evidence TEXT NOT NULL CHECK(length(trim(evidence)) > 0),
                source_episode_id INTEGER,
                updated_ts REAL NOT NULL,
                FOREIGN KEY(source_episode_id) REFERENCES episodes(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS fallback_vectors (
                item_type TEXT NOT NULL CHECK(item_type IN ('episode', 'fact')),
                item_id INTEGER NOT NULL,
                namespace TEXT NOT NULL,
                dim INTEGER NOT NULL,
                vector_blob BLOB NOT NULL,
                PRIMARY KEY (item_type, item_id, namespace)
            );
            """
        )
        conn.commit()

    def close(self) -> None:
        with self._lock:
            if self._raw_conn is not None:
                self._raw_conn.close()
                self._raw_conn = None

    def _prepare_vector(
        self,
        vector: np.ndarray | None,
        *,
        namespace: str,
    ) -> tuple[bytes | None, bytes | None, int | None]:
        """Validate dimension and route vector to primary BLOB or isolated fallback table."""
        if vector is None:
            return None, None, None
        arr = np.asarray(vector, dtype=np.float32).reshape(-1)
        if namespace == _PRIMARY_NAMESPACE:
            if arr.shape[0] != self.primary_dim:
                raise DimensionMismatchError(
                    f"Primary vector table locked to {self.primary_dim} dims, got {arr.shape[0]}"
                )
            return pack_vector(arr, expected_dim=self.primary_dim), None, self.primary_dim
        # Fallback namespace: strictly isolated from primary 1024-dim column
        blob = pack_vector(arr)
        return None, blob, int(arr.shape[0])

    # ------------------------------------------------------------------
    # Layer 1: Episodes
    # ------------------------------------------------------------------

    def add_episode(
        self,
        summary: str,
        *,
        importance: float = 0.6,
        vector: np.ndarray | None = None,
        namespace: str = _PRIMARY_NAMESPACE,
        now_ts: float | None = None,
    ) -> int:
        clean_summary = summary.strip()
        if not clean_summary:
            raise ValueError("Episode summary cannot be empty")
        ts = time.time() if now_ts is None else float(now_ts)
        primary_blob, fallback_blob, vec_dim = self._prepare_vector(vector, namespace=namespace)
        search_text = tokenize_for_fts(clean_summary)

        with self._lock:
            cur = self._conn.cursor()
            cur.execute(
                """
                INSERT INTO episodes (
                    summary, search_text, importance, strength, reinforce_count,
                    created_ts, last_reinforced_ts, embedding_dim, embedding_blob
                ) VALUES (?, ?, ?, ?, 0, ?, ?, ?, ?)
                """,
                (
                    clean_summary,
                    search_text,
                    max(0.0, min(1.0, float(importance))),
                    1.0,
                    ts,
                    ts,
                    self.primary_dim if primary_blob is not None else None,
                    primary_blob,
                ),
            )
            ep_id = int(cur.lastrowid)
            cur.execute(
                "INSERT INTO episodes_fts (episode_id, search_text) VALUES (?, ?)",
                (ep_id, search_text),
            )
            if fallback_blob is not None and vec_dim is not None:
                cur.execute(
                    """
                    INSERT OR REPLACE INTO fallback_vectors
                        (item_type, item_id, namespace, dim, vector_blob)
                    VALUES ('episode', ?, ?, ?, ?)
                    """,
                    (ep_id, namespace, vec_dim, fallback_blob),
                )
            self._conn.commit()
            return ep_id

    # ------------------------------------------------------------------
    # Layer 2: Facts (with semantic cosine >= 0.90 + normalized text dedup)
    # ------------------------------------------------------------------

    def upsert_fact(
        self,
        content: str,
        *,
        topic: str = "general",
        vector: np.ndarray | None = None,
        namespace: str = _PRIMARY_NAMESPACE,
        now_ts: float | None = None,
    ) -> tuple[int, bool]:
        """Insert a fact or reinforce an existing duplicate. Returns `(fact_id, deduplicated)`."""
        clean = content.strip()
        if not clean:
            raise ValueError("Fact content cannot be empty")
        norm_text = _normalize_fact_text(clean)
        clean_topic = (topic or "general").strip() or "general"
        ts = time.time() if now_ts is None else float(now_ts)
        primary_blob, fallback_blob, vec_dim = self._prepare_vector(vector, namespace=namespace)
        norm_query_vec: np.ndarray | None = None
        if vector is not None:
            norm_query_vec = normalize_l2(
                vector, expected_dim=self.primary_dim if namespace == _PRIMARY_NAMESPACE else vec_dim
            )

        with self._lock:
            cur = self._conn.cursor()

            # 1. Exact normalized text duplicate check
            row = cur.execute(
                "SELECT id, strength, reinforce_count, last_reinforced_ts FROM facts WHERE normalized_text = ? LIMIT 1",
                (norm_text,),
            ).fetchone()
            if row is not None:
                self._reinforce_row_locked("facts", row, ts, self.decay.fact_half_life_days)
                self._conn.commit()
                return int(row["id"]), True

            # 2. Semantic vector cosine similarity dedup (same namespace & dimension only!)
            if norm_query_vec is not None:
                best_id, best_sim = self._find_most_similar_fact_locked(
                    norm_query_vec, namespace=namespace
                )
                if best_id is not None and best_sim >= self.dedup_similarity_threshold:
                    dup_row = cur.execute(
                        "SELECT id, strength, reinforce_count, last_reinforced_ts FROM facts WHERE id = ?",
                        (best_id,),
                    ).fetchone()
                    if dup_row is not None:
                        self._reinforce_row_locked(
                            "facts", dup_row, ts, self.decay.fact_half_life_days
                        )
                        self._conn.commit()
                        return best_id, True

            # 3. Insert novel fact
            search_text = tokenize_for_fts(f"{clean} {clean_topic}")
            cur.execute(
                """
                INSERT INTO facts (
                    content, normalized_text, topic, search_text, strength,
                    reinforce_count, created_ts, last_reinforced_ts, embedding_dim, embedding_blob
                ) VALUES (?, ?, ?, ?, 1.0, 0, ?, ?, ?, ?)
                """,
                (
                    clean,
                    norm_text,
                    clean_topic,
                    search_text,
                    ts,
                    ts,
                    self.primary_dim if primary_blob is not None else None,
                    primary_blob,
                ),
            )
            fact_id = int(cur.lastrowid)
            cur.execute(
                "INSERT INTO facts_fts (fact_id, search_text, topic) VALUES (?, ?, ?)",
                (fact_id, search_text, tokenize_for_fts(clean_topic)),
            )
            if fallback_blob is not None and vec_dim is not None:
                cur.execute(
                    """
                    INSERT OR REPLACE INTO fallback_vectors
                        (item_type, item_id, namespace, dim, vector_blob)
                    VALUES ('fact', ?, ?, ?, ?)
                    """,
                    (fact_id, namespace, vec_dim, fallback_blob),
                )
            self._conn.commit()
            return fact_id, False

    def _find_most_similar_fact_locked(
        self,
        query_vec: np.ndarray,
        *,
        namespace: str,
    ) -> tuple[int | None, float]:
        ids: list[int] = []
        vecs: list[np.ndarray] = []
        cur = self._conn.cursor()

        if namespace == _PRIMARY_NAMESPACE:
            rows = cur.execute(
                "SELECT id, embedding_dim, embedding_blob FROM facts WHERE embedding_blob IS NOT NULL"
            ).fetchall()
            for r in rows:
                if r["embedding_dim"] != query_vec.shape[0]:
                    continue
                ids.append(int(r["id"]))
                vecs.append(unpack_vector(r["embedding_blob"], expected_dim=query_vec.shape[0]))
        else:
            rows = cur.execute(
                """
                SELECT item_id, dim, vector_blob FROM fallback_vectors
                WHERE item_type = 'fact' AND namespace = ?
                """,
                (namespace,),
            ).fetchall()
            for r in rows:
                if r["dim"] != query_vec.shape[0]:
                    continue
                ids.append(int(r["item_id"]))
                vecs.append(unpack_vector(r["vector_blob"], expected_dim=query_vec.shape[0]))

        if not ids:
            return None, 0.0
        matrix = np.vstack(vecs)
        sims = matrix @ query_vec
        best_idx = int(np.argmax(sims))
        return ids[best_idx], float(sims[best_idx])

    # ------------------------------------------------------------------
    # Layer 3: Profile (mandatory evidence citation)
    # ------------------------------------------------------------------

    def upsert_profile(
        self,
        key: str,
        value: str,
        *,
        evidence: str,
        source_episode_id: int | None = None,
        now_ts: float | None = None,
    ) -> None:
        clean_key = key.strip()
        clean_val = value.strip()
        clean_evidence = evidence.strip()
        if not clean_key or not clean_val:
            raise ValueError("Profile key and value cannot be empty")
        if not clean_evidence:
            raise ValueError("Profile entry requires non-empty evidence citation")
        ts = time.time() if now_ts is None else float(now_ts)

        with self._lock:
            self._conn.execute(
                """
                INSERT INTO profile (key, value, evidence, source_episode_id, updated_ts)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    evidence = excluded.evidence,
                    source_episode_id = excluded.source_episode_id,
                    updated_ts = excluded.updated_ts
                """,
                (clean_key, clean_val, clean_evidence, source_episode_id, ts),
            )
            self._conn.commit()

    def list_profile(self) -> list[ProfileRecord]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT key, value, evidence, source_episode_id, updated_ts FROM profile ORDER BY updated_ts DESC"
            ).fetchall()
        return [
            ProfileRecord(
                key=str(r["key"]),
                value=str(r["value"]),
                evidence=str(r["evidence"]),
                source_episode_id=r["source_episode_id"],
                updated_ts=float(r["updated_ts"]),
            )
            for r in rows
        ]

    # ------------------------------------------------------------------
    # Reinforcement helpers
    # ------------------------------------------------------------------

    def _reinforce_row_locked(
        self,
        table: str,
        row: sqlite3.Row,
        now_ts: float,
        half_life_days: float,
    ) -> float:
        new_strength, new_ts = reinforce_state(
            base_strength=float(row["strength"]),
            last_reinforced_ts=float(row["last_reinforced_ts"]),
            now_ts=now_ts,
            half_life_days=half_life_days,
            boost=self.decay.reinforce_boost,
        )
        new_count = int(row["reinforce_count"]) + 1
        self._conn.execute(
            f"UPDATE {table} SET strength = ?, last_reinforced_ts = ?, reinforce_count = ? WHERE id = ?",
            (new_strength, new_ts, new_count, int(row["id"])),
        )
        return new_strength

    def reinforce_fact(self, fact_id: int, *, now_ts: float | None = None) -> float | None:
        ts = time.time() if now_ts is None else float(now_ts)
        with self._lock:
            row = self._conn.execute(
                "SELECT id, strength, reinforce_count, last_reinforced_ts FROM facts WHERE id = ?",
                (fact_id,),
            ).fetchone()
            if row is None:
                return None
            new_strength = self._reinforce_row_locked(
                "facts", row, ts, self.decay.fact_half_life_days
            )
            self._conn.commit()
            return new_strength

    def reinforce_episode(self, episode_id: int, *, now_ts: float | None = None) -> float | None:
        ts = time.time() if now_ts is None else float(now_ts)
        with self._lock:
            row = self._conn.execute(
                "SELECT id, strength, reinforce_count, last_reinforced_ts FROM episodes WHERE id = ?",
                (episode_id,),
            ).fetchone()
            if row is None:
                return None
            new_strength = self._reinforce_row_locked(
                "episodes", row, ts, self.decay.episode_half_life_days
            )
            self._conn.commit()
            return new_strength

    # ------------------------------------------------------------------
    # Dual-path fusion recall (BM25 + numpy cosine * half-life retention)
    # ------------------------------------------------------------------

    def _bm25_candidates_locked(self, fts_table: str, id_col: str, fts_query: str) -> dict[int, float]:
        if not fts_query:
            return {}
        rows = self._conn.execute(
            f"""
            SELECT {id_col} AS item_id, bm25({fts_table}) AS raw_bm25
            FROM {fts_table}
            WHERE {fts_table} MATCH ?
            ORDER BY raw_bm25 ASC
            LIMIT 60
            """,
            (fts_query,),
        ).fetchall()
        if not rows:
            return {}
        positive = {int(r["item_id"]): max(0.0, -float(r["raw_bm25"])) for r in rows}
        max_val = max(positive.values()) if positive else 0.0
        if max_val <= 1e-12:
            return {k: 1.0 for k in positive}
        return {k: v / max_val for k, v in positive.items()}

    def _vector_candidates_locked(
        self,
        item_type: str,
        table: str,
        query_vec: np.ndarray,
        *,
        namespace: str,
    ) -> dict[int, float]:
        ids: list[int] = []
        vecs: list[np.ndarray] = []
        cur = self._conn.cursor()

        if namespace == _PRIMARY_NAMESPACE:
            rows = cur.execute(
                f"SELECT id, embedding_dim, embedding_blob FROM {table} WHERE embedding_blob IS NOT NULL"
            ).fetchall()
            for r in rows:
                if r["embedding_dim"] != query_vec.shape[0]:
                    continue
                ids.append(int(r["id"]))
                vecs.append(unpack_vector(r["embedding_blob"], expected_dim=query_vec.shape[0]))
        else:
            rows = cur.execute(
                """
                SELECT item_id, dim, vector_blob FROM fallback_vectors
                WHERE item_type = ? AND namespace = ?
                """,
                (item_type, namespace),
            ).fetchall()
            for r in rows:
                if r["dim"] != query_vec.shape[0]:
                    continue
                ids.append(int(r["item_id"]))
                vecs.append(unpack_vector(r["vector_blob"], expected_dim=query_vec.shape[0]))

        if not ids:
            return {}
        matrix = np.vstack(vecs)
        sims = np.clip(matrix @ query_vec, 0.0, 1.0)
        return {item_id: float(sim) for item_id, sim in zip(ids, sims)}

    def _fuse_rank_locked(
        self,
        *,
        table: str,
        item_type: str,
        fts_table: str,
        id_col: str,
        query: str,
        query_vec: np.ndarray | None,
        namespace: str,
        top_k: int,
        now_ts: float,
        half_life_days: float,
        reinforce_on_hit: bool,
    ) -> tuple[list[tuple[sqlite3.Row, float, float]], bool]:
        if top_k <= 0:
            return [], False

        fts_query = build_fts_query(query)
        bm25_scores = self._bm25_candidates_locked(fts_table, id_col, fts_query)
        vec_scores: dict[int, float] = {}
        used_vec = False

        if query_vec is not None:
            norm_q = normalize_l2(
                query_vec,
                expected_dim=self.primary_dim if namespace == _PRIMARY_NAMESPACE else int(query_vec.shape[0]),
            )
            vec_scores = self._vector_candidates_locked(
                item_type, table, norm_q, namespace=namespace
            )
            used_vec = bool(vec_scores)

        candidate_ids = set(bm25_scores.keys()) | set(vec_scores.keys())
        if not candidate_ids:
            return [], used_vec

        placeholders = ",".join("?" for _ in candidate_ids)
        rows = self._conn.execute(
            f"SELECT * FROM {table} WHERE id IN ({placeholders})",
            tuple(candidate_ids),
        ).fetchall()

        ranked: list[tuple[sqlite3.Row, float, float]] = []
        for row in rows:
            item_id = int(row["id"])
            retention = compute_retention(
                base_strength=float(row["strength"]),
                last_reinforced_ts=float(row["last_reinforced_ts"]),
                now_ts=now_ts,
                half_life_days=half_life_days,
            )
            if is_frozen(retention, self.decay.freeze_threshold):
                continue

            bm25_s = bm25_scores.get(item_id, 0.0)
            if used_vec:
                vec_s = vec_scores.get(item_id, 0.0)
                relevance = self.vector_weight * vec_s + self.bm25_weight * bm25_s
            else:
                relevance = bm25_s

            if relevance <= 1e-6:
                continue
            final_score = relevance * retention
            ranked.append((row, final_score, retention))

        ranked.sort(key=lambda item: item[1], reverse=True)
        top = ranked[:top_k]

        if reinforce_on_hit and top:
            for row, _, _ in top:
                self._reinforce_row_locked(table, row, now_ts, half_life_days)
            self._conn.commit()
        return top, used_vec

    def recall(
        self,
        query: str,
        *,
        query_vector: np.ndarray | None = None,
        namespace: str = _PRIMARY_NAMESPACE,
        top_k_episodes: int = 4,
        top_k_facts: int = 6,
        now_ts: float | None = None,
        reinforce_on_hit: bool = False,
    ) -> RecallResult:
        """Perform dual-path fusion recall across episodes, facts, and profile."""
        ts = time.time() if now_ts is None else float(now_ts)
        with self._lock:
            ep_ranked, ep_vec = self._fuse_rank_locked(
                table="episodes",
                item_type="episode",
                fts_table="episodes_fts",
                id_col="episode_id",
                query=query,
                query_vec=query_vector,
                namespace=namespace,
                top_k=top_k_episodes,
                now_ts=ts,
                half_life_days=self.decay.episode_half_life_days,
                reinforce_on_hit=reinforce_on_hit,
            )
            fact_ranked, fact_vec = self._fuse_rank_locked(
                table="facts",
                item_type="fact",
                fts_table="facts_fts",
                id_col="fact_id",
                query=query,
                query_vec=query_vector,
                namespace=namespace,
                top_k=top_k_facts,
                now_ts=ts,
                half_life_days=self.decay.fact_half_life_days,
                reinforce_on_hit=reinforce_on_hit,
            )
            profile = self.list_profile()

        episodes = [
            EpisodeRecord(
                id=int(r["id"]),
                summary=str(r["summary"]),
                importance=float(r["importance"]),
                strength=float(r["strength"]),
                reinforce_count=int(r["reinforce_count"]),
                created_ts=float(r["created_ts"]),
                last_reinforced_ts=float(r["last_reinforced_ts"]),
                score=score,
                retention=ret,
            )
            for r, score, ret in ep_ranked
        ]
        facts = [
            FactRecord(
                id=int(r["id"]),
                content=str(r["content"]),
                topic=str(r["topic"]),
                strength=float(r["strength"]),
                reinforce_count=int(r["reinforce_count"]),
                created_ts=float(r["created_ts"]),
                last_reinforced_ts=float(r["last_reinforced_ts"]),
                score=score,
                retention=ret,
            )
            for r, score, ret in fact_ranked
        ]
        return RecallResult(
            episodes=episodes,
            facts=facts,
            profile=profile,
            used_vector_search=ep_vec or fact_vec,
        )

    def stats(self) -> dict[str, Any]:
        with self._lock:
            if self._raw_conn is None and not self.db_path.is_file():
                return {
                    "episodes": 0,
                    "facts": 0,
                    "profile": 0,
                    "fallback_vectors": 0,
                    "db_path": str(self.db_path),
                    "primary_dim": self.primary_dim,
                }
            ep_count = int(self._conn.execute("SELECT COUNT(*) FROM episodes").fetchone()[0])
            fact_count = int(self._conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0])
            prof_count = int(self._conn.execute("SELECT COUNT(*) FROM profile").fetchone()[0])
            fb_count = int(self._conn.execute("SELECT COUNT(*) FROM fallback_vectors").fetchone()[0])
        return {
            "episodes": ep_count,
            "facts": fact_count,
            "profile": prof_count,
            "fallback_vectors": fb_count,
            "db_path": str(self.db_path),
            "primary_dim": self.primary_dim,
        }

    # ------------------------------------------------------------------
    # Full management CRUD, wake, export/import & FTS5/vector sync (WP-4.3)
    # ------------------------------------------------------------------

    def _has_existing_store_locked(self) -> bool:
        if self._raw_conn is not None:
            return True
        if str(self.db_path) == ":memory:":
            return False
        return self.db_path.is_file()

    def _has_fallback_vector_locked(self, item_type: str, item_id: int) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM fallback_vectors WHERE item_type = ? AND item_id = ? LIMIT 1",
            (item_type, item_id),
        ).fetchone()
        return row is not None

    def list_all_memories(
        self,
        query: str = "",
        *,
        now_ts: float | None = None,
    ) -> dict[str, list[dict[str, Any]]]:
        """Lazy, thread-safe dump of all facts, episodes, and profile with optional substring filter."""
        ts = time.time() if now_ts is None else float(now_ts)
        q = (query or "").strip().lower()

        with self._lock:
            if not self._has_existing_store_locked():
                return {"facts": [], "episodes": [], "profile": []}

            cur = self._conn.cursor()
            fb_fact_ids = {
                int(r["item_id"])
                for r in cur.execute(
                    "SELECT DISTINCT item_id FROM fallback_vectors WHERE item_type = 'fact'"
                ).fetchall()
            }
            fb_ep_ids = {
                int(r["item_id"])
                for r in cur.execute(
                    "SELECT DISTINCT item_id FROM fallback_vectors WHERE item_type = 'episode'"
                ).fetchall()
            }

            fact_rows = cur.execute(
                """
                SELECT id, content, topic, strength, reinforce_count, created_ts,
                       last_reinforced_ts, embedding_blob IS NOT NULL AS has_primary_vec
                FROM facts
                ORDER BY created_ts DESC, id DESC
                """
            ).fetchall()
            ep_rows = cur.execute(
                """
                SELECT id, summary, importance, strength, reinforce_count, created_ts,
                       last_reinforced_ts, embedding_blob IS NOT NULL AS has_primary_vec
                FROM episodes
                ORDER BY created_ts DESC, id DESC
                """
            ).fetchall()
            prof_rows = cur.execute(
                """
                SELECT key, value, evidence, source_episode_id, updated_ts
                FROM profile
                ORDER BY updated_ts DESC, key ASC
                """
            ).fetchall()

        facts: list[dict[str, Any]] = []
        for r in fact_rows:
            content = str(r["content"])
            topic = str(r["topic"])
            if q and q not in content.lower() and q not in topic.lower():
                continue
            strength = float(r["strength"])
            last_ts = float(r["last_reinforced_ts"])
            retention = compute_retention(
                base_strength=strength,
                last_reinforced_ts=last_ts,
                now_ts=ts,
                half_life_days=self.decay.fact_half_life_days,
            )
            fid = int(r["id"])
            facts.append(
                {
                    "id": fid,
                    "content": content,
                    "topic": topic,
                    "strength": round(strength, 3),
                    "retention": round(retention, 3),
                    "frozen": is_frozen(retention, self.decay.freeze_threshold),
                    "reinforce_count": int(r["reinforce_count"]),
                    "created_ts": float(r["created_ts"]),
                    "last_reinforced_ts": last_ts,
                    "has_vector": bool(r["has_primary_vec"]) or (fid in fb_fact_ids),
                }
            )

        episodes: list[dict[str, Any]] = []
        for r in ep_rows:
            summary = str(r["summary"])
            if q and q not in summary.lower():
                continue
            strength = float(r["strength"])
            last_ts = float(r["last_reinforced_ts"])
            retention = compute_retention(
                base_strength=strength,
                last_reinforced_ts=last_ts,
                now_ts=ts,
                half_life_days=self.decay.episode_half_life_days,
            )
            eid = int(r["id"])
            episodes.append(
                {
                    "id": eid,
                    "summary": summary,
                    "importance": round(float(r["importance"]), 3),
                    "strength": round(strength, 3),
                    "retention": round(retention, 3),
                    "frozen": is_frozen(retention, self.decay.freeze_threshold),
                    "reinforce_count": int(r["reinforce_count"]),
                    "created_ts": float(r["created_ts"]),
                    "last_reinforced_ts": last_ts,
                    "has_vector": bool(r["has_primary_vec"]) or (eid in fb_ep_ids),
                }
            )

        profile: list[dict[str, Any]] = []
        for r in prof_rows:
            key = str(r["key"])
            value = str(r["value"])
            evidence = str(r["evidence"])
            if (
                q
                and q not in key.lower()
                and q not in value.lower()
                and q not in evidence.lower()
            ):
                continue
            profile.append(
                {
                    "key": key,
                    "value": value,
                    "evidence": evidence,
                    "source_episode_id": r["source_episode_id"],
                    "updated_ts": float(r["updated_ts"]),
                }
            )

        return {"facts": facts, "episodes": episodes, "profile": profile}

    def add_fact_exact(
        self,
        content: str,
        *,
        topic: str = "general",
        vector: np.ndarray | None = None,
        namespace: str = _PRIMARY_NAMESPACE,
        now_ts: float | None = None,
    ) -> tuple[int, bool]:
        """Insert a fact manually; if exact normalized text already exists, update & reinforce."""
        clean = content.strip()
        if not clean:
            raise ValueError("事实内容不能为空")
        norm_text = _normalize_fact_text(clean)
        clean_topic = (topic or "general").strip() or "general"
        ts = time.time() if now_ts is None else float(now_ts)
        primary_blob, fallback_blob, vec_dim = self._prepare_vector(vector, namespace=namespace)
        search_text = tokenize_for_fts(f"{clean} {clean_topic}")

        with self._lock:
            cur = self._conn.cursor()
            row = cur.execute(
                "SELECT id, strength, reinforce_count, last_reinforced_ts FROM facts WHERE normalized_text = ? LIMIT 1",
                (norm_text,),
            ).fetchone()
            if row is not None:
                fid = int(row["id"])
                new_strength = max(float(row["strength"]), 1.0)
                new_count = int(row["reinforce_count"]) + 1
                cur.execute(
                    """
                    UPDATE facts
                    SET content = ?, topic = ?, search_text = ?, strength = ?,
                        reinforce_count = ?, last_reinforced_ts = ?,
                        embedding_dim = ?, embedding_blob = ?
                    WHERE id = ?
                    """,
                    (
                        clean,
                        clean_topic,
                        search_text,
                        new_strength,
                        new_count,
                        ts,
                        self.primary_dim if primary_blob is not None else None,
                        primary_blob,
                        fid,
                    ),
                )
                cur.execute("DELETE FROM facts_fts WHERE fact_id = ?", (fid,))
                cur.execute(
                    "INSERT INTO facts_fts (fact_id, search_text, topic) VALUES (?, ?, ?)",
                    (fid, search_text, tokenize_for_fts(clean_topic)),
                )
                cur.execute(
                    "DELETE FROM fallback_vectors WHERE item_type = 'fact' AND item_id = ?",
                    (fid,),
                )
                if fallback_blob is not None and vec_dim is not None:
                    cur.execute(
                        """
                        INSERT OR REPLACE INTO fallback_vectors
                            (item_type, item_id, namespace, dim, vector_blob)
                        VALUES ('fact', ?, ?, ?, ?)
                        """,
                        (fid, namespace, vec_dim, fallback_blob),
                    )
                self._conn.commit()
                return fid, True

            cur.execute(
                """
                INSERT INTO facts (
                    content, normalized_text, topic, search_text, strength,
                    reinforce_count, created_ts, last_reinforced_ts, embedding_dim, embedding_blob
                ) VALUES (?, ?, ?, ?, 1.0, 0, ?, ?, ?, ?)
                """,
                (
                    clean,
                    norm_text,
                    clean_topic,
                    search_text,
                    ts,
                    ts,
                    self.primary_dim if primary_blob is not None else None,
                    primary_blob,
                ),
            )
            fact_id = int(cur.lastrowid)
            cur.execute(
                "INSERT INTO facts_fts (fact_id, search_text, topic) VALUES (?, ?, ?)",
                (fact_id, search_text, tokenize_for_fts(clean_topic)),
            )
            if fallback_blob is not None and vec_dim is not None:
                cur.execute(
                    """
                    INSERT OR REPLACE INTO fallback_vectors
                        (item_type, item_id, namespace, dim, vector_blob)
                    VALUES ('fact', ?, ?, ?, ?)
                    """,
                    (fact_id, namespace, vec_dim, fallback_blob),
                )
            self._conn.commit()
            return fact_id, False

    def update_fact(
        self,
        fact_id: int,
        content: str,
        topic: str = "general",
        *,
        vector: np.ndarray | None = None,
        namespace: str = _PRIMARY_NAMESPACE,
        now_ts: float | None = None,
    ) -> bool:
        """Update fact text/topic, rebuild FTS5 row, replace vector, and refresh strength."""
        clean = content.strip()
        if not clean:
            raise ValueError("事实内容不能为空")
        clean_topic = (topic or "general").strip() or "general"
        norm_text = _normalize_fact_text(clean)
        ts = time.time() if now_ts is None else float(now_ts)
        primary_blob, fallback_blob, vec_dim = self._prepare_vector(vector, namespace=namespace)
        search_text = tokenize_for_fts(f"{clean} {clean_topic}")

        with self._lock:
            if not self._has_existing_store_locked():
                return False
            cur = self._conn.cursor()
            row = cur.execute(
                "SELECT id, strength FROM facts WHERE id = ?",
                (int(fact_id),),
            ).fetchone()
            if row is None:
                return False
            new_strength = max(float(row["strength"]), 1.0)
            cur.execute(
                """
                UPDATE facts
                SET content = ?, normalized_text = ?, topic = ?, search_text = ?,
                    strength = ?, last_reinforced_ts = ?,
                    embedding_dim = ?, embedding_blob = ?
                WHERE id = ?
                """,
                (
                    clean,
                    norm_text,
                    clean_topic,
                    search_text,
                    new_strength,
                    ts,
                    self.primary_dim if primary_blob is not None else None,
                    primary_blob,
                    int(fact_id),
                ),
            )
            cur.execute("DELETE FROM facts_fts WHERE fact_id = ?", (int(fact_id),))
            cur.execute(
                "INSERT INTO facts_fts (fact_id, search_text, topic) VALUES (?, ?, ?)",
                (int(fact_id), search_text, tokenize_for_fts(clean_topic)),
            )
            cur.execute(
                "DELETE FROM fallback_vectors WHERE item_type = 'fact' AND item_id = ?",
                (int(fact_id),),
            )
            if fallback_blob is not None and vec_dim is not None:
                cur.execute(
                    """
                    INSERT OR REPLACE INTO fallback_vectors
                        (item_type, item_id, namespace, dim, vector_blob)
                    VALUES ('fact', ?, ?, ?, ?)
                    """,
                    (int(fact_id), namespace, vec_dim, fallback_blob),
                )
            self._conn.commit()
            return True

    def wake_fact(self, fact_id: int, *, now_ts: float | None = None) -> bool:
        ts = time.time() if now_ts is None else float(now_ts)
        with self._lock:
            if not self._has_existing_store_locked():
                return False
            cur = self._conn.cursor()
            row = cur.execute(
                "SELECT id, strength, reinforce_count, last_reinforced_ts FROM facts WHERE id = ?",
                (int(fact_id),),
            ).fetchone()
            if row is None:
                return False
            new_strength, new_ts = reinforce_state(
                base_strength=float(row["strength"]),
                last_reinforced_ts=float(row["last_reinforced_ts"]),
                now_ts=ts,
                half_life_days=self.decay.fact_half_life_days,
                boost=self.decay.reinforce_boost,
            )
            cur.execute(
                "UPDATE facts SET strength = ?, last_reinforced_ts = ?, reinforce_count = ? WHERE id = ?",
                (max(new_strength, 1.0), max(new_ts, ts), int(row["reinforce_count"]) + 1, int(fact_id)),
            )
            self._conn.commit()
            return True

    def delete_fact(self, fact_id: int) -> bool:
        with self._lock:
            if not self._has_existing_store_locked():
                return False
            cur = self._conn.cursor()
            cur.execute("DELETE FROM facts WHERE id = ?", (int(fact_id),))
            deleted = cur.rowcount > 0
            cur.execute("DELETE FROM facts_fts WHERE fact_id = ?", (int(fact_id),))
            cur.execute(
                "DELETE FROM fallback_vectors WHERE item_type = 'fact' AND item_id = ?",
                (int(fact_id),),
            )
            self._conn.commit()
            return deleted

    def update_episode(
        self,
        episode_id: int,
        summary: str,
        importance: float = 0.6,
        *,
        vector: np.ndarray | None = None,
        namespace: str = _PRIMARY_NAMESPACE,
        now_ts: float | None = None,
    ) -> bool:
        """Update episode summary/importance, rebuild FTS5 row, replace vector, refresh strength."""
        clean_summary = summary.strip()
        if not clean_summary:
            raise ValueError("情景摘要不能为空")
        imp = max(0.0, min(1.0, float(importance)))
        ts = time.time() if now_ts is None else float(now_ts)
        primary_blob, fallback_blob, vec_dim = self._prepare_vector(vector, namespace=namespace)
        search_text = tokenize_for_fts(clean_summary)

        with self._lock:
            if not self._has_existing_store_locked():
                return False
            cur = self._conn.cursor()
            row = cur.execute(
                "SELECT id, strength FROM episodes WHERE id = ?",
                (int(episode_id),),
            ).fetchone()
            if row is None:
                return False
            new_strength = max(float(row["strength"]), 1.0)
            cur.execute(
                """
                UPDATE episodes
                SET summary = ?, search_text = ?, importance = ?,
                    strength = ?, last_reinforced_ts = ?,
                    embedding_dim = ?, embedding_blob = ?
                WHERE id = ?
                """,
                (
                    clean_summary,
                    search_text,
                    imp,
                    new_strength,
                    ts,
                    self.primary_dim if primary_blob is not None else None,
                    primary_blob,
                    int(episode_id),
                ),
            )
            cur.execute("DELETE FROM episodes_fts WHERE episode_id = ?", (int(episode_id),))
            cur.execute(
                "INSERT INTO episodes_fts (episode_id, search_text) VALUES (?, ?)",
                (int(episode_id), search_text),
            )
            cur.execute(
                "DELETE FROM fallback_vectors WHERE item_type = 'episode' AND item_id = ?",
                (int(episode_id),),
            )
            if fallback_blob is not None and vec_dim is not None:
                cur.execute(
                    """
                    INSERT OR REPLACE INTO fallback_vectors
                        (item_type, item_id, namespace, dim, vector_blob)
                    VALUES ('episode', ?, ?, ?, ?)
                    """,
                    (int(episode_id), namespace, vec_dim, fallback_blob),
                )
            self._conn.commit()
            return True

    def wake_episode(self, episode_id: int, *, now_ts: float | None = None) -> bool:
        ts = time.time() if now_ts is None else float(now_ts)
        with self._lock:
            if not self._has_existing_store_locked():
                return False
            cur = self._conn.cursor()
            row = cur.execute(
                "SELECT id, strength, reinforce_count, last_reinforced_ts FROM episodes WHERE id = ?",
                (int(episode_id),),
            ).fetchone()
            if row is None:
                return False
            new_strength, new_ts = reinforce_state(
                base_strength=float(row["strength"]),
                last_reinforced_ts=float(row["last_reinforced_ts"]),
                now_ts=ts,
                half_life_days=self.decay.episode_half_life_days,
                boost=self.decay.reinforce_boost,
            )
            cur.execute(
                "UPDATE episodes SET strength = ?, last_reinforced_ts = ?, reinforce_count = ? WHERE id = ?",
                (max(new_strength, 1.0), max(new_ts, ts), int(row["reinforce_count"]) + 1, int(episode_id)),
            )
            self._conn.commit()
            return True

    def delete_episode(self, episode_id: int) -> bool:
        with self._lock:
            if not self._has_existing_store_locked():
                return False
            cur = self._conn.cursor()
            cur.execute("DELETE FROM episodes WHERE id = ?", (int(episode_id),))
            deleted = cur.rowcount > 0
            cur.execute("DELETE FROM episodes_fts WHERE episode_id = ?", (int(episode_id),))
            cur.execute(
                "DELETE FROM fallback_vectors WHERE item_type = 'episode' AND item_id = ?",
                (int(episode_id),),
            )
            self._conn.commit()
            return deleted

    def upsert_profile_manual(
        self,
        key: str,
        value: str,
        *,
        evidence: str = "",
        old_key: str | None = None,
        source_episode_id: int | None = None,
        now_ts: float | None = None,
    ) -> None:
        clean_key = key.strip()
        clean_val = value.strip()
        if not clean_key or not clean_val:
            raise ValueError("画像键名和内容不能为空")
        clean_evidence = (evidence or "").strip() or "用户手动设定"
        clean_old = (old_key or "").strip() if old_key else ""
        ts = time.time() if now_ts is None else float(now_ts)

        with self._lock:
            cur = self._conn.cursor()
            if clean_old and clean_old != clean_key:
                cur.execute("DELETE FROM profile WHERE key = ?", (clean_old,))
            cur.execute(
                """
                INSERT INTO profile (key, value, evidence, source_episode_id, updated_ts)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    evidence = excluded.evidence,
                    source_episode_id = excluded.source_episode_id,
                    updated_ts = excluded.updated_ts
                """,
                (clean_key, clean_val, clean_evidence, source_episode_id, ts),
            )
            self._conn.commit()

    def delete_profile(self, key: str) -> bool:
        clean_key = (key or "").strip()
        if not clean_key:
            return False
        with self._lock:
            if not self._has_existing_store_locked():
                return False
            res = self._conn.execute("DELETE FROM profile WHERE key = ?", (clean_key,))
            self._conn.commit()
            return res.rowcount > 0

    def export_bundle(self, *, now_ts: float | None = None) -> dict[str, Any]:
        ts = time.time() if now_ts is None else float(now_ts)
        data = self.list_all_memories(query="", now_ts=ts)
        return {
            "version": 1,
            "exported_at": round(ts, 3),
            "facts": data["facts"],
            "episodes": data["episodes"],
            "profile": data["profile"],
        }

    def clear_all(self) -> None:
        with self._lock:
            if not self._has_existing_store_locked():
                return
            cur = self._conn.cursor()
            cur.executescript(
                """
                DELETE FROM profile;
                DELETE FROM fallback_vectors;
                DELETE FROM facts_fts;
                DELETE FROM facts;
                DELETE FROM episodes_fts;
                DELETE FROM episodes;
                """
            )
            self._conn.commit()
