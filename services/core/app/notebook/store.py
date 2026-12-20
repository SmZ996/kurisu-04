"""Lazy SQLite WAL storage for experimental notes and task artifacts (`data/kurisu_notebook.db`)."""

from __future__ import annotations

import sqlite3
import threading
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from app.config import REPO_ROOT

DEFAULT_NOTEBOOK_DB = REPO_ROOT / "services" / "core" / "data" / "kurisu_notebook.db"
ARTIFACT_KINDS: tuple[str, ...] = (
    "web_research",
    "doc_summary",
    "clipboard_note",
    "file_organize",
    "system_report",
)


@dataclass(frozen=True)
class ArtifactRecord:
    artifact_id: str
    title: str
    kind: str
    markdown_content: str
    source_ref: str
    created_at: float
    updated_at: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_summary(self) -> dict[str, Any]:
        return {
            "artifact_id": self.artifact_id,
            "title": self.title,
            "kind": self.kind,
            "created_at": self.created_at,
        }


class NotebookStore:
    """Thread-safe lazy SQLite WAL store for Phase 6 artifacts and Phase 7 notebook drawer."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else DEFAULT_NOTEBOOK_DB
        self._lock = threading.RLock()
        self._raw_conn: sqlite3.Connection | None = None

    def _has_existing_store_locked(self) -> bool:
        if self._raw_conn is not None:
            return True
        if str(self.db_path) == ":memory:":
            return False
        return self.db_path.is_file()

    @property
    def _conn(self) -> sqlite3.Connection:
        with self._lock:
            if self._raw_conn is None:
                if str(self.db_path) != ":memory:":
                    self.db_path.parent.mkdir(parents=True, exist_ok=True)
                conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
                conn.row_factory = sqlite3.Row
                conn.execute("PRAGMA journal_mode=WAL;")
                conn.execute("PRAGMA synchronous=NORMAL;")
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS artifacts (
                        artifact_id TEXT PRIMARY KEY,
                        title TEXT NOT NULL,
                        kind TEXT NOT NULL,
                        markdown_content TEXT NOT NULL,
                        source_ref TEXT NOT NULL DEFAULT '',
                        created_at REAL NOT NULL,
                        updated_at REAL NOT NULL
                    )
                    """
                )
                conn.commit()
                self._raw_conn = conn
            return self._raw_conn

    def save_artifact(
        self,
        *,
        title: str,
        kind: str,
        markdown_content: str,
        source_ref: str = "",
        artifact_id: str | None = None,
    ) -> ArtifactRecord:
        clean_title = (title or "未命名实验简报").strip()[:120]
        clean_kind = kind if kind in ARTIFACT_KINDS else "web_research"
        now = round(time.time(), 3)
        aid = artifact_id or f"art_{uuid.uuid4().hex[:10]}"
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO artifacts (
                    artifact_id, title, kind, markdown_content, source_ref, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(artifact_id) DO UPDATE SET
                    title = excluded.title,
                    kind = excluded.kind,
                    markdown_content = excluded.markdown_content,
                    source_ref = excluded.source_ref,
                    updated_at = excluded.updated_at
                """,
                (aid, clean_title, clean_kind, markdown_content, source_ref, now, now),
            )
            self._conn.commit()
        return ArtifactRecord(
            artifact_id=aid,
            title=clean_title,
            kind=clean_kind,
            markdown_content=markdown_content,
            source_ref=source_ref,
            created_at=now,
            updated_at=now,
        )

    def get_artifact(self, artifact_id: str) -> ArtifactRecord | None:
        with self._lock:
            if not self._has_existing_store_locked():
                return None
            row = self._conn.execute(
                "SELECT * FROM artifacts WHERE artifact_id = ?",
                (artifact_id,),
            ).fetchone()
            if row is None:
                return None
            return ArtifactRecord(
                artifact_id=str(row["artifact_id"]),
                title=str(row["title"]),
                kind=str(row["kind"]),
                markdown_content=str(row["markdown_content"]),
                source_ref=str(row["source_ref"]),
                created_at=float(row["created_at"]),
                updated_at=float(row["updated_at"]),
            )

    def latest_artifact_summary(self) -> dict[str, Any] | None:
        with self._lock:
            if not self._has_existing_store_locked():
                return None
            row = self._conn.execute(
                "SELECT artifact_id, title, kind, created_at FROM artifacts ORDER BY created_at DESC LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            return {
                "artifact_id": str(row["artifact_id"]),
                "title": str(row["title"]),
                "kind": str(row["kind"]),
                "created_at": float(row["created_at"]),
            }

    def list_artifacts(self, query: str = "", *, limit: int = 50) -> list[ArtifactRecord]:
        q = (query or "").strip().lower()
        with self._lock:
            if not self._has_existing_store_locked():
                return []
            rows = self._conn.execute(
                "SELECT * FROM artifacts ORDER BY created_at DESC LIMIT ?",
                (max(1, min(200, int(limit))),),
            ).fetchall()
        results: list[ArtifactRecord] = []
        for row in rows:
            title = str(row["title"])
            body = str(row["markdown_content"])
            src = str(row["source_ref"])
            if q and q not in title.lower() and q not in body.lower() and q not in src.lower():
                continue
            results.append(
                ArtifactRecord(
                    artifact_id=str(row["artifact_id"]),
                    title=title,
                    kind=str(row["kind"]),
                    markdown_content=body,
                    source_ref=src,
                    created_at=float(row["created_at"]),
                    updated_at=float(row["updated_at"]),
                )
            )
        return results

    def update_artifact(
        self,
        artifact_id: str,
        *,
        title: str | None = None,
        markdown_content: str | None = None,
    ) -> bool:
        with self._lock:
            if not self._has_existing_store_locked():
                return False
            existing = self.get_artifact(artifact_id)
            if existing is None:
                return False
            now = round(time.time(), 3)
            self._conn.execute(
                """
                UPDATE artifacts
                SET title = ?, markdown_content = ?, updated_at = ?
                WHERE artifact_id = ?
                """,
                (
                    title.strip()[:120] if title is not None else existing.title,
                    markdown_content if markdown_content is not None else existing.markdown_content,
                    now,
                    artifact_id,
                ),
            )
            self._conn.commit()
            return True

    def delete_artifact(self, artifact_id: str) -> bool:
        with self._lock:
            if not self._has_existing_store_locked():
                return False
            cur = self._conn.cursor()
            cur.execute("DELETE FROM artifacts WHERE artifact_id = ?", (artifact_id,))
            deleted = cur.rowcount > 0
            self._conn.commit()
            return deleted

    def close(self) -> None:
        with self._lock:
            if self._raw_conn is not None:
                self._raw_conn.close()
                self._raw_conn = None
