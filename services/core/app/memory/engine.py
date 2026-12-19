"""Four-layer memory engine implementing `MemoryContextProvider` for `MultiModelRouter`."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

from app.config import REPO_ROOT, RuntimeConfigStore
from app.memory.archivist import MemoryArchivist
from app.memory.decay import DecayParams
from app.memory.embeddings import EmbeddingAdapter, build_embedding_adapter
from app.memory.store import MemoryStore, RecallResult, ShortTermBuffer
from app.router.types import MemoryContextProvider

logger = logging.getLogger("kurisu04.memory")


def _resolve_db_path(raw_path: str) -> Path:
    if raw_path == ":memory:":
        return Path(":memory:")
    p = Path(raw_path)
    if p.is_absolute():
        return p
    return (REPO_ROOT / "services" / "core" / p).resolve()


class FourLayerMemoryEngine(MemoryContextProvider):
    """Unified facade over Layer 0 buffer, SQLite+FTS5+numpy store, EmbeddingAdapter, and Slot E."""

    def __init__(
        self,
        config: RuntimeConfigStore,
        *,
        db_path: str | Path | None = None,
        embedder: EmbeddingAdapter | None = None,
        archivist_providers: dict | None = None,
    ) -> None:
        self.config = config
        raw = config.raw()
        mem_cfg = raw.get("memory", {}) or {}
        emb_cfg = raw.get("embedding", {}) or {}

        resolved_db = (
            Path(db_path)
            if db_path is not None
            else _resolve_db_path(str(mem_cfg.get("db_path", "data/kurisu_memory.db")))
        )
        decay_params = DecayParams(
            episode_half_life_days=float(mem_cfg.get("episode_half_life_days", 14.0)),
            fact_half_life_days=float(mem_cfg.get("fact_half_life_days", 60.0)),
            reinforce_boost=float(mem_cfg.get("reinforce_boost", 0.35)),
            freeze_threshold=float(mem_cfg.get("freeze_threshold", 0.12)),
        )

        self._custom_embedder = embedder is not None
        self.require_local_bge_m3 = bool(mem_cfg.get("require_local_bge_m3", True))
        raw_device = str(emb_cfg.get("device", "auto") or "auto").strip()
        self._default_embedding_device = (
            raw_device if raw_device in ("auto", "cuda", "cpu_onnx") else "auto"
        )
        self.game_mode_device = str(emb_cfg.get("game_mode_device", "cpu_onnx") or "cpu_onnx").strip()
        self.embedder: EmbeddingAdapter = embedder or build_embedding_adapter(config)
        self.store = MemoryStore(
            resolved_db,
            primary_dim=int(emb_cfg.get("dimension", 1024)),
            decay_params=decay_params,
            dedup_similarity_threshold=float(mem_cfg.get("dedup_similarity_threshold", 0.90)),
            bm25_weight=float(mem_cfg.get("bm25_weight", 0.45)),
            vector_weight=float(mem_cfg.get("vector_weight", 0.55)),
        )
        self.buffer = ShortTermBuffer()
        self.archivist = MemoryArchivist(
            config,
            self.store,
            self.buffer,
            self.embedder,
            providers=archivist_providers,
        )
        self.top_k_episodes = int(mem_cfg.get("top_k_episodes", 4))
        self.top_k_facts = int(mem_cfg.get("top_k_facts", 6))
        self.batch_trigger_turns = max(4, int(mem_cfg.get("batch_trigger_turns", 12)))

        self._started = False
        self._bg_task: asyncio.Task[None] | None = None
        self._batch_task: asyncio.Task[None] | None = None
        self._stop_event: asyncio.Event | None = None

    @property
    def bge_m3_detected(self) -> bool:
        """Return True iff local 1024-dim `bge-m3` (Ollama or local weights) is ready on this PC."""
        return bool(self.embedder.available and self.embedder.namespace == "local_bge_m3_1024")

    @property
    def memory_active(self) -> bool:
        """Memory is enabled by default ONLY when local `bge-m3` is present on this computer."""
        if self.require_local_bge_m3:
            return self.bge_m3_detected
        return True

    async def refresh_from_config(self) -> None:
        """Re-probe local `bge-m3` after settings reload and toggle memory lifecycle cleanly."""
        raw = self.config.raw()
        mem_cfg = raw.get("memory", {}) or {}
        self.require_local_bge_m3 = bool(mem_cfg.get("require_local_bge_m3", True))
        self.batch_trigger_turns = max(4, int(mem_cfg.get("batch_trigger_turns", 12)))
        if not self._custom_embedder:
            self.embedder = build_embedding_adapter(self.config)
            self.archivist.embedder = self.embedder
        if self.memory_active:
            await self.start()

    async def start(self, *, poll_interval_sec: float = 30.0) -> None:
        """Open SQLite store, kick off background embedder warmup, and start idle archivist loop."""
        if not self.memory_active:
            logger.info(
                "Local bge-m3 not detected on this computer; memory remains disabled (realtime banter only)"
            )
            return
        self.store.ensure_open()
        self._started = True
        if self.embedder.available:
            asyncio.create_task(self.embedder.warmup(), name="kurisu-embedder-warmup")
        if self._bg_task is not None and not self._bg_task.done():
            return
        self._stop_event = asyncio.Event()

        async def _loop() -> None:
            assert self._stop_event is not None
            while not self._stop_event.is_set():
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=poll_interval_sec)
                    break
                except asyncio.TimeoutError:
                    try:
                        res = await self.archivist.run_archivist_once()
                        if res.get("archived"):
                            logger.info("Background Slot E archived: %s", res)
                    except Exception as exc:
                        logger.warning("Background archivist loop error: %s", exc)

        self._bg_task = asyncio.create_task(_loop(), name="kurisu-memory-archivist")

    async def flush_pending(self, *, timeout_sec: float = 4.0) -> dict[str, Any]:
        """Force-flush pending short-term buffer turns with hard timeout protection."""
        if not self.memory_active:
            return {"archived": False, "reason": "memory_disabled"}
        if len(self.buffer) == 0:
            return {"archived": False, "reason": "empty"}
        if not self.config.has_any_api_key():
            return {"archived": False, "reason": "missing_api_key"}
        try:
            return await asyncio.wait_for(
                self.archivist.run_archivist_once(force=True),
                timeout=max(0.1, float(timeout_sec)),
            )
        except asyncio.TimeoutError:
            logger.warning("Pending memory flush timed out after %.1fs", timeout_sec)
            return {"archived": False, "reason": "timeout"}
        except Exception as exc:
            logger.warning("Pending memory flush failed cleanly: %s", exc)
            return {"archived": False, "reason": "error", "error": str(exc)}

    async def stop(self) -> None:
        if self._stop_event is not None:
            self._stop_event.set()
        if self._bg_task is not None:
            try:
                await asyncio.wait_for(self._bg_task, timeout=2.0)
            except (asyncio.TimeoutError, asyncio.CancelledError):
                self._bg_task.cancel()
            self._bg_task = None
        if self._batch_task is not None and not self._batch_task.done():
            try:
                await asyncio.wait_for(self._batch_task, timeout=2.0)
            except (asyncio.TimeoutError, asyncio.CancelledError):
                self._batch_task.cancel()
        self._batch_task = None
        if self._started and len(self.buffer) > 0:
            await self.flush_pending(timeout_sec=4.0)
        self._started = False
        self.store.close()

    async def recall_for_query(
        self,
        query: str,
        *,
        now_ts: float | None = None,
        reinforce_on_hit: bool = True,
    ) -> RecallResult:
        if not self.memory_active:
            return RecallResult(episodes=[], facts=[], profile=[], used_vector_search=False)
        q_vec = None
        if self.embedder.available and query.strip():
            try:
                q_vec = await self.embedder.embed(query)
            except Exception as exc:
                logger.warning("Query embedding failed (%s); falling back to FTS5 only", exc)
        return self.store.recall(
            query,
            query_vector=q_vec,
            namespace=self.embedder.namespace,
            top_k_episodes=self.top_k_episodes,
            top_k_facts=self.top_k_facts,
            now_ts=now_ts,
            reinforce_on_hit=reinforce_on_hit,
        )

    async def build_context(self, query: str) -> str:
        """Implement `MemoryContextProvider.build_context` for `MultiModelRouter`."""
        if not self.memory_active:
            return ""
        result = await self.recall_for_query(query, reinforce_on_hit=True)
        sections: list[str] = []

        if result.profile:
            prof_lines = [f"- {p.key}：{p.value}" for p in result.profile[:12]]
            sections.append("用户画像：\n" + "\n".join(prof_lines))
        if result.facts:
            fact_lines = [f"- {f.content}" for f in result.facts]
            sections.append("相关事实：\n" + "\n".join(fact_lines))
        if result.episodes:
            ep_lines = [f"- {e.summary}" for e in result.episodes]
            sections.append("近期情景：\n" + "\n".join(ep_lines))

        return "\n\n".join(sections)

    async def record_turn(self, user_text: str, assistant_text: str, *, channel: str) -> None:
        """Append turn to Layer 0 buffer without blocking realtime chat."""
        if not self.memory_active:
            return
        # Proactive screen chatter shouldn't pollute long-term memory (DESIGN/BLUEPRINT §WP-4.1).
        if channel == "proactive_screen":
            return
        self.buffer.append(user_text, assistant_text, channel=channel)
        # Quantitative batch trigger prevents starvation during continuous high-frequency chat.
        if (
            len(self.buffer) >= self.batch_trigger_turns
            and not self.archivist._run_lock.locked()
            and (self._batch_task is None or self._batch_task.done())
        ):
            self._batch_task = asyncio.create_task(
                self.run_archivist_once(),
                name="kurisu-memory-batch-archive",
            )

    async def run_archivist_once(
        self,
        *,
        now_ts: float | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        if not self.memory_active:
            return {"archived": False, "reason": "bge_m3_missing_memory_disabled"}
        return await self.archivist.run_archivist_once(now_ts=now_ts, force=force)

    def set_embedding_device(self, device: str) -> None:
        """Switch local bge-m3 device mode (e.g. `cpu_onnx` during fullscreen game mode)."""
        self.embedder.set_device(device)

    def restore_embedding_device(self) -> None:
        """Restore local bge-m3 to the configured default device after leaving game mode."""
        self.embedder.set_device(self._default_embedding_device)

    def stats(self) -> dict[str, Any]:
        detail = getattr(self.embedder, "resolved_model", None) or (
            str(getattr(self.embedder, "resolved_path", "") or "") or None
        )
        return {
            **self.store.stats(),
            "memory_active": self.memory_active,
            "bge_m3_detected": self.bge_m3_detected,
            "require_local_bge_m3": self.require_local_bge_m3,
            "embedding_available": self.embedder.available,
            "embedding_namespace": self.embedder.namespace,
            "embedding_device": self.embedder.device,
            "embedding_detail": detail,
            "buffered_turns": len(self.buffer),
            "batch_trigger_turns": self.batch_trigger_turns,
            "idle_trigger_seconds": int(self.archivist.idle_trigger_seconds()),
        }

    def management_stats(self) -> dict[str, Any]:
        """Exact stats shape locked by the `GET /api/memories` REST contract."""
        raw_stats = self.stats()
        return {
            "memory_active": bool(raw_stats["memory_active"]),
            "bge_m3_detected": bool(raw_stats["bge_m3_detected"]),
            "embedding_device": raw_stats["embedding_device"],
            "embedding_detail": raw_stats["embedding_detail"],
            "buffered_turns": int(raw_stats["buffered_turns"]),
            "batch_trigger_turns": int(raw_stats["batch_trigger_turns"]),
            "idle_trigger_seconds": int(raw_stats["idle_trigger_seconds"]),
            "episodes_count": int(raw_stats["episodes"]),
            "facts_count": int(raw_stats["facts"]),
            "profile_count": int(raw_stats["profile"]),
        }

    # ------------------------------------------------------------------
    # Full management CRUD, re-embedding, wake & import/export (WP-4.3)
    # ------------------------------------------------------------------

    async def _safe_embed_optional(self, text: str):
        if not self.embedder.available or not text.strip():
            return None
        try:
            return await self.embedder.embed(text)
        except Exception as exc:
            logger.warning("Re-embedding failed (%s); storing text-only FTS5", exc)
            return None

    def list_all_memories(
        self,
        query: str = "",
        *,
        now_ts: float | None = None,
    ) -> dict[str, list[dict[str, Any]]]:
        return self.store.list_all_memories(query=query, now_ts=now_ts)

    async def add_fact_manual(self, content: str, topic: str = "general") -> tuple[int, bool]:
        clean = (content or "").strip()
        if not clean:
            raise ValueError("事实内容不能为空")
        vec = await self._safe_embed_optional(clean)
        return self.store.add_fact_exact(
            clean,
            topic=topic,
            vector=vec,
            namespace=self.embedder.namespace,
        )

    async def update_fact(self, fact_id: int, content: str, topic: str = "general") -> bool:
        clean = (content or "").strip()
        if not clean:
            raise ValueError("事实内容不能为空")
        vec = await self._safe_embed_optional(clean)
        return self.store.update_fact(
            int(fact_id),
            clean,
            topic=topic,
            vector=vec,
            namespace=self.embedder.namespace,
        )

    def wake_fact(self, fact_id: int) -> bool:
        return self.store.wake_fact(int(fact_id))

    def delete_fact(self, fact_id: int) -> bool:
        return self.store.delete_fact(int(fact_id))

    async def add_episode_manual(self, summary: str, importance: float = 0.6) -> int:
        clean = (summary or "").strip()
        if not clean:
            raise ValueError("情景摘要不能为空")
        vec = await self._safe_embed_optional(clean)
        return self.store.add_episode(
            clean,
            importance=importance,
            vector=vec,
            namespace=self.embedder.namespace,
        )

    async def update_episode(
        self,
        episode_id: int,
        summary: str,
        importance: float = 0.6,
    ) -> bool:
        clean = (summary or "").strip()
        if not clean:
            raise ValueError("情景摘要不能为空")
        vec = await self._safe_embed_optional(clean)
        return self.store.update_episode(
            int(episode_id),
            clean,
            importance=importance,
            vector=vec,
            namespace=self.embedder.namespace,
        )

    def wake_episode(self, episode_id: int) -> bool:
        return self.store.wake_episode(int(episode_id))

    def delete_episode(self, episode_id: int) -> bool:
        return self.store.delete_episode(int(episode_id))

    def upsert_profile_manual(
        self,
        key: str,
        value: str,
        *,
        evidence: str = "",
        old_key: str | None = None,
    ) -> None:
        self.store.upsert_profile_manual(
            key,
            value,
            evidence=evidence,
            old_key=old_key,
        )

    def delete_profile(self, key: str) -> bool:
        return self.store.delete_profile(key)

    def export_bundle(self) -> dict[str, Any]:
        return self.store.export_bundle()

    async def import_bundle(
        self,
        bundle: dict[str, Any],
        *,
        merge: bool = True,
    ) -> dict[str, int]:
        if not isinstance(bundle, dict):
            raise ValueError("导入数据格式错误：bundle 必须是 JSON 对象")
        raw_facts = bundle.get("facts") or []
        raw_episodes = bundle.get("episodes") or []
        raw_profile = bundle.get("profile") or []
        if not (isinstance(raw_facts, list) and isinstance(raw_episodes, list) and isinstance(raw_profile, list)):
            raise ValueError("导入数据格式错误：facts、episodes、profile 必须为数组")

        if not merge:
            self.clear_all()

        facts_imported = 0
        for item in raw_facts:
            if not isinstance(item, dict):
                continue
            content = str(item.get("content", "") or "").strip()
            if not content:
                continue
            topic = str(item.get("topic", "general") or "general").strip() or "general"
            vec = await self._safe_embed_optional(content)
            self.store.add_fact_exact(
                content,
                topic=topic,
                vector=vec,
                namespace=self.embedder.namespace,
            )
            facts_imported += 1

        episodes_imported = 0
        for item in raw_episodes:
            if not isinstance(item, dict):
                continue
            summary = str(item.get("summary", "") or "").strip()
            if not summary:
                continue
            importance = float(item.get("importance", 0.6) or 0.6)
            vec = await self._safe_embed_optional(summary)
            self.store.add_episode(
                summary,
                importance=importance,
                vector=vec,
                namespace=self.embedder.namespace,
            )
            episodes_imported += 1

        profile_imported = 0
        for item in raw_profile:
            if not isinstance(item, dict):
                continue
            key = str(item.get("key", "") or "").strip()
            value = str(item.get("value", "") or "").strip()
            if not key or not value:
                continue
            evidence = str(item.get("evidence", "") or "").strip() or "用户手动导入"
            self.store.upsert_profile_manual(key, value, evidence=evidence)
            profile_imported += 1

        return {
            "facts": facts_imported,
            "episodes": episodes_imported,
            "profile": profile_imported,
        }

    def clear_all(self) -> None:
        self.store.clear_all()
        self.buffer.pop_all()
