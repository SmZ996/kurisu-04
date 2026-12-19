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

        self._bg_task: asyncio.Task[None] | None = None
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

    async def stop(self) -> None:
        if self._stop_event is not None:
            self._stop_event.set()
        if self._bg_task is not None:
            try:
                await asyncio.wait_for(self._bg_task, timeout=2.0)
            except (asyncio.TimeoutError, asyncio.CancelledError):
                self._bg_task.cancel()
            self._bg_task = None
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
        }
