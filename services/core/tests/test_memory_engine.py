"""Tests for WP-2.1 truth-net patches and WP-2.2 four-layer memory engine."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest

from app.config import RuntimeConfigStore
from app.memory import (
    DecayParams,
    DimensionMismatchError,
    EmbeddingAdapter,
    FourLayerMemoryEngine,
    LocalBgeM3Adapter,
    MemoryStore,
    NullEmbeddingAdapter,
    OllamaBgeM3Adapter,
    build_embedding_adapter,
    compute_retention,
    is_frozen,
    reinforce_state,
)
from app.router.providers import GeminiProvider, LLMProviderClient
from app.router.tag_parser import StreamingBubbleChunker
from app.router.types import ChatMessage, CompletionResult, ProviderTarget, ToolDefinition

EXAMPLE_CONFIG = Path(__file__).resolve().parents[3] / "config" / "settings.example.toml"
SECONDS_PER_DAY = 86_400.0


def _basis_vec(index: int, dim: int = 1024) -> np.ndarray:
    v = np.zeros(dim, dtype=np.float32)
    v[index] = 1.0
    return v


def _near_vec(base: np.ndarray, noise_idx: int, alpha: float = 0.2) -> np.ndarray:
    v = base.copy()
    v[noise_idx] = alpha
    return v / np.linalg.norm(v)


class FakeEmbedder(EmbeddingAdapter):
    def __init__(self, mapping: dict[str, np.ndarray], *, dim: int = 1024, namespace: str = "local_bge_m3_1024") -> None:
        super().__init__(dimension=dim, namespace=namespace, lru_cache_size=4)
        self._mapping = mapping
        self.calls = 0

    async def _embed_uncached(self, text: str) -> np.ndarray:
        self.calls += 1
        for k, v in self._mapping.items():
            if k in text:
                return v
        return _basis_vec(self.dimension - 1, self.dimension)


class FakeArchivistProvider(LLMProviderClient):
    def __init__(self, response: str | Exception) -> None:
        self._response = response
        self.calls = 0

    async def stream_text(self, target: ProviderTarget, messages: list[ChatMessage]):
        if False:
            yield ""

    async def complete(
        self,
        target: ProviderTarget,
        messages: list[ChatMessage],
        *,
        tools: list[ToolDefinition] | None = None,
    ) -> CompletionResult:
        self.calls += 1
        if isinstance(self._response, Exception):
            raise self._response
        return CompletionResult(text=self._response, provider=target.provider, model=target.model)


def _make_store_cfg(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, deepseek_key: str = "ds-key") -> RuntimeConfigStore:
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    user_toml = tmp_path / "settings.toml"
    user_toml.write_text(
        f"""
[models.providers.deepseek]
api_key = "{deepseek_key}"

[embedding]
ollama_enabled = false
local_path = "{(tmp_path / 'missing_bge').as_posix()}"

[embedding.fallback_api]
enabled = false
""".strip(),
        encoding="utf-8",
    )
    return RuntimeConfigStore(example_path=EXAMPLE_CONFIG, user_path=user_toml)


# ---------------------------------------------------------------------------
# WP-2.1 regression patches
# ---------------------------------------------------------------------------


def test_gemini_strips_nested_additional_properties_from_tool_schema() -> None:
    provider = GeminiProvider()
    target = ProviderTarget(
        slot="tool_planner",
        provider="gemini",
        kind="gemini",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        model="gemini-2.5-pro",
        api_key="gm-key",
    )
    tool = ToolDefinition(
        name="complex_tool",
        description="nested schema test",
        parameters={
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "meta": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {"tag": {"type": "string"}},
                }
            },
        },
    )
    body = provider._build_body(target, [ChatMessage(role="user", content="hi")], tools=[tool])
    params = body["tools"][0]["functionDeclarations"][0]["parameters"]
    assert "additionalProperties" not in params
    assert "additionalProperties" not in params["properties"]["meta"]
    assert params["properties"]["meta"]["properties"]["tag"] == {"type": "string"}


def test_bubble_chunker_finish_emits_trailing_tags_without_text() -> None:
    chunker = StreamingBubbleChunker()
    first = chunker.feed("晚安。")
    tail = chunker.finish()
    assert len(first) == 1
    assert first[0].text == "晚安。"
    assert tail == []

    # Split chunks: sentence flushed first, trailing tags arrive afterward with zero text
    chunker2 = StreamingBubbleChunker()
    emitted = chunker2.feed("说完了。")
    after_tags = chunker2.feed("[exp:soft][motion:wink]")
    tail2 = chunker2.finish()
    assert len(emitted) == 1
    assert emitted[0].text == "说完了。"
    assert after_tags == []
    assert len(tail2) == 1
    assert tail2[0].text == ""
    assert tail2[0].expression == "soft"
    assert tail2[0].motion == "wink"


# ---------------------------------------------------------------------------
# WP-2.2 decay, dimension lock, dedup, dual-path recall & fallback isolation
# ---------------------------------------------------------------------------


def test_pure_wall_clock_decay_freeze_and_reinforce() -> None:
    params = DecayParams(
        episode_half_life_days=14.0,
        fact_half_life_days=60.0,
        reinforce_boost=0.35,
        freeze_threshold=0.12,
    )
    t0 = 1_700_000_000.0
    # Episode after 60 days: 0.5^(60/14) ~ 0.051 < 0.12 -> frozen
    ep_ret_60 = compute_retention(
        base_strength=1.0,
        last_reinforced_ts=t0,
        now_ts=t0 + 60 * SECONDS_PER_DAY,
        half_life_days=params.episode_half_life_days,
    )
    assert is_frozen(ep_ret_60, params.freeze_threshold) is True

    # Fact after 90 days: 0.5^(90/60) ~ 0.354 >= 0.12 -> active
    fact_ret_90 = compute_retention(
        base_strength=1.0,
        last_reinforced_ts=t0,
        now_ts=t0 + 90 * SECONDS_PER_DAY,
        half_life_days=params.fact_half_life_days,
    )
    assert is_frozen(fact_ret_90, params.freeze_threshold) is False

    # Reinforcing a frozen episode revives it cleanly above freeze_threshold
    new_strength, new_ts = reinforce_state(
        base_strength=1.0,
        last_reinforced_ts=t0,
        now_ts=t0 + 60 * SECONDS_PER_DAY,
        half_life_days=params.episode_half_life_days,
        boost=params.reinforce_boost,
    )
    assert new_strength > params.freeze_threshold
    assert new_ts == t0 + 60 * SECONDS_PER_DAY


def test_dimension_lock_and_fallback_namespace_isolation(tmp_path: Path) -> None:
    with pytest.raises(DimensionMismatchError):
        LocalBgeM3Adapter(local_path=str(tmp_path), dimension=768)

    store = MemoryStore(tmp_path / "mem.db", primary_dim=1024)
    try:
        # Wrong dimension pushed into primary 1024-dim namespace MUST fail loudly
        with pytest.raises(DimensionMismatchError):
            store.upsert_fact("错误维度测试", vector=_basis_vec(0, 768))
        with pytest.raises(DimensionMismatchError):
            store.add_episode("错误维度情景", vector=_basis_vec(0, 768))

        # Isolated fallback namespace (768-dim) succeeds without polluting primary BLOBs
        fid, deduped = store.upsert_fact(
            "备用 768 维向量事实",
            vector=_basis_vec(3, 768),
            namespace="gemini_text-embedding-004_768",
        )
        assert deduped is False
        assert fid > 0
        assert store.stats()["fallback_vectors"] == 1

        # Cross-namespace query with primary 1024-dim vector must NOT crash or mix dimensions
        res_primary = store.recall("向量", query_vector=_basis_vec(3, 1024), namespace="local_bge_m3_1024")
        assert res_primary.used_vector_search is False
        res_fb = store.recall(
            "向量",
            query_vector=_basis_vec(3, 768),
            namespace="gemini_text-embedding-004_768",
        )
        assert res_fb.used_vector_search is True
        assert any(f.id == fid for f in res_fb.facts)
    finally:
        store.close()


def test_fact_semantic_dedup_and_profile_evidence_required(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "mem.db", dedup_similarity_threshold=0.90)
    try:
        v_drink = _basis_vec(1)
        v_drink_dup = _near_vec(v_drink, noise_idx=2, alpha=0.15)  # cosine ~ 0.989 >= 0.90
        v_other = _basis_vec(5)  # orthogonal

        id1, d1 = store.upsert_fact("用户平时喜欢喝冰镇 Dr Pepper", topic="preference", vector=v_drink, now_ts=100.0)
        id2, d2 = store.upsert_fact("驾驶员偏好冷藏胡椒博士汽水", topic="preference", vector=v_drink_dup, now_ts=200.0)
        id3, d3 = store.upsert_fact("项目代号是 Kurisu04。", topic="project", vector=v_other, now_ts=200.0)
        id4, d4 = store.upsert_fact("项目代号是 kurisu04", topic="project", vector=None, now_ts=300.0)

        assert d1 is False
        assert d2 is True and id2 == id1
        assert d3 is False and id3 != id1
        assert d4 is True and id4 == id3
        assert store.stats()["facts"] == 2

        # Profile requires verbatim evidence
        with pytest.raises(ValueError):
            store.upsert_profile("favorite_drink", "Dr Pepper", evidence="   ")
        store.upsert_profile("favorite_drink", "Dr Pepper", evidence="原话：我最爱喝 Dr Pepper")
        assert store.list_profile()[0].evidence == "原话：我最爱喝 Dr Pepper"
    finally:
        store.close()


def test_dual_path_fusion_recall_and_freeze_resurrection(tmp_path: Path) -> None:
    t0 = 1_700_000_000.0
    store = MemoryStore(
        tmp_path / "mem.db",
        decay_params=DecayParams(
            episode_half_life_days=14.0,
            fact_half_life_days=60.0,
            reinforce_boost=0.35,
            freeze_threshold=0.12,
        ),
    )
    try:
        ep_id = store.add_episode(
            "昨晚调试 Kurisu04 的 Live2D 物理步进。",
            vector=_basis_vec(10),
            now_ts=t0,
        )
        store.upsert_fact(
            "用户喜欢喝 Dr Pepper。",
            topic="preference",
            vector=_basis_vec(20),
            now_ts=t0,
        )
        store.upsert_fact(
            "桌面端使用 Electron 和 WebGL2 渲染。",
            topic="project",
            vector=_basis_vec(30),
            now_ts=t0,
        )

        # Fresh dual-path recall hits proper nouns `Dr Pepper` + `Kurisu04`
        res_now = store.recall("Dr Pepper Kurisu04", query_vector=_basis_vec(20), now_ts=t0 + 10)
        assert res_now.used_vector_search is True
        assert any("Dr Pepper" in f.content for f in res_now.facts)
        assert any("Kurisu04" in e.summary for e in res_now.episodes)

        # Advance 60 days: episode is frozen (< 0.12), fact is still active (0.5)
        t_60 = t0 + 60 * SECONDS_PER_DAY
        res_60 = store.recall("Dr Pepper Kurisu04", query_vector=_basis_vec(10), now_ts=t_60)
        assert all(e.id != ep_id for e in res_60.episodes)
        assert any("Dr Pepper" in f.content for f in res_60.facts)

        # Reinforce frozen episode -> resurrected on recall
        boosted = store.reinforce_episode(ep_id, now_ts=t_60)
        assert boosted is not None and boosted > 0.12
        res_revived = store.recall("Kurisu04", query_vector=_basis_vec(10), now_ts=t_60 + 1)
        assert any(e.id == ep_id for e in res_revived.episodes)
    finally:
        store.close()


def test_embedding_lru_cache_and_zero_download_fts5_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _make_store_cfg(tmp_path, monkeypatch)
    adapter = build_embedding_adapter(cfg)
    assert isinstance(adapter, NullEmbeddingAdapter)
    assert adapter.available is False

    # Default rule (`require_local_bge_m3 = true`): when bge-m3 is absent on this PC,
    # memory stays disabled (pure realtime banter only, zero SQLite DB created on disk!)
    no_bge_db = tmp_path / "should_not_exist.db"
    engine_disabled = FourLayerMemoryEngine(cfg, db_path=no_bge_db)
    try:
        assert engine_disabled.bge_m3_detected is False
        assert engine_disabled.memory_active is False
        asyncio.run(engine_disabled.start())
        asyncio.run(engine_disabled.record_turn("你好", "哼，干嘛？", channel="fast_chat"))
        assert len(engine_disabled.buffer) == 0
        assert asyncio.run(engine_disabled.build_context("Dr Pepper")) == ""
        arch_res = asyncio.run(engine_disabled.run_archivist_once(force=True))
        assert arch_res == {"archived": False, "reason": "bge_m3_missing_memory_disabled"}
        assert engine_disabled.stats()["memory_active"] is False
        assert no_bge_db.exists() is False
    finally:
        engine_disabled.store.close()

    # Optional explicit override (`require_local_bge_m3 = false`) still supports pure FTS5 mode
    fts_toml = tmp_path / "fts_override.toml"
    fts_toml.write_text(
        f"""
[embedding]
ollama_enabled = false
local_path = "{(tmp_path / 'missing_bge').as_posix()}"

[memory]
require_local_bge_m3 = false
""".strip(),
        encoding="utf-8",
    )
    cfg_fts = RuntimeConfigStore(example_path=EXAMPLE_CONFIG, user_path=fts_toml)
    engine = FourLayerMemoryEngine(cfg_fts, db_path=tmp_path / "fallback.db")
    try:
        assert engine.memory_active is True
        engine.store.upsert_fact("最爱的饮料是 Dr Pepper", topic="preference")
        engine.store.upsert_fact("正在推进 Kurisu04 桌面助手", topic="project")
        engine.store.upsert_profile("codename", "Kurisu04", evidence="原话：项目代号 Kurisu04")

        ctx = asyncio.run(engine.build_context("Dr Pepper 和 Kurisu04"))
        assert "Dr Pepper" in ctx
        assert "Kurisu04" in ctx
        assert "codename：Kurisu04" in ctx
        assert engine.stats()["embedding_available"] is False
    finally:
        engine.store.close()

    # Verify LRU cache avoids redundant uncached calls
    fake = FakeEmbedder({"Dr Pepper": _basis_vec(7)})
    async def check_cache() -> None:
        v1 = await fake.embed("Dr Pepper")
        v2 = await fake.embed("Dr Pepper")
        assert v1 is not None and v2 is not None
        assert np.allclose(v1, v2)
        assert fake.calls == 1
    asyncio.run(check_cache())


def test_slot_e_archivist_idle_json_extraction_and_error_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _make_store_cfg(tmp_path, monkeypatch)
    embedder = FakeEmbedder(
        {
            "Dr Pepper": _basis_vec(11),
            "Kurisu04": _basis_vec(12),
        }
    )
    archivist_json = """```json
{
  "episode": {"summary": "和用户聊了项目代号 Kurisu04 和最爱饮料。", "importance": 0.8},
  "facts": [
    {"content": "项目代号叫 Kurisu04", "topic": "project"},
    {"content": "用户喜欢喝 Dr Pepper", "topic": "preference"}
  ],
  "profile_updates": [
    {"key": "favorite_drink", "value": "Dr Pepper", "evidence": "原话：我最喜欢喝 Dr Pepper"},
    {"key": "bad_guess", "value": "猫派", "evidence": "   "}
  ]
}
```"""
    fake_llm = FakeArchivistProvider(archivist_json)
    engine = FourLayerMemoryEngine(
        cfg,
        db_path=tmp_path / "arch.db",
        embedder=embedder,
        archivist_providers={"openai_compatible": fake_llm},
    )
    try:
        t0 = 1_700_000_000.0
        engine.buffer.append(
            "记住项目代号是 Kurisu04，我最喜欢喝 Dr Pepper。",
            "记下了，品味还行。",
            ts=t0,
        )
        # Before idle threshold (180s) -> skipped
        early = asyncio.run(engine.run_archivist_once(now_ts=t0 + 60))
        assert early["archived"] is False and early["reason"] == "not_idle"
        assert fake_llm.calls == 0

        # After idle threshold -> extracted & persisted, buffer emptied
        done = asyncio.run(engine.run_archivist_once(now_ts=t0 + 200))
        assert done["archived"] is True
        assert done["facts_added"] == 2
        # Blank-evidence profile guess MUST be rejected!
        assert done["profile_updated"] == 1
        assert len(engine.buffer) == 0
        prof = engine.store.list_profile()
        assert len(prof) == 1 and prof[0].key == "favorite_drink"

        # Transient upstream failure MUST restore turns safely to buffer
        failing_llm = FakeArchivistProvider(RuntimeError("upstream 503"))
        engine.archivist._providers["openai_compatible"] = failing_llm
        engine.buffer.append("新的一句话", "好的", ts=t0 + 300)
        failed = asyncio.run(engine.run_archivist_once(now_ts=t0 + 600))
        assert failed["archived"] is False and failed["reason"] == "llm_error"
        assert len(engine.buffer) == 1
    finally:
        engine.store.close()


def test_ollama_bge_m3_adapter_1024_and_game_mode_cpu_switch() -> None:
    with pytest.raises(DimensionMismatchError):
        OllamaBgeM3Adapter(resolved_model="bge-m3:567m", dimension=768)

    captured_payloads: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/embed"
        import json as _json

        body = _json.loads(request.content.decode("utf-8"))
        captured_payloads.append(body)
        vec = [0.0] * 1024
        vec[42] = 3.0
        vec[43] = 4.0
        return httpx.Response(200, json={"model": body["model"], "embeddings": [vec]})

    async def run_check() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_client:
            adapter = OllamaBgeM3Adapter(
                base_url="http://127.0.0.1:11434",
                model="bge-m3",
                resolved_model="bge-m3:567m",
                client=mock_client,
                lru_cache_size=8,
            )
            assert adapter.available is True
            assert adapter.namespace == "local_bge_m3_1024"

            v1 = await adapter.embed("Dr Pepper")
            assert v1 is not None and v1.shape == (1024,)
            assert np.isclose(np.linalg.norm(v1), 1.0)
            assert "options" not in captured_payloads[0]

            # Switching to fullscreen game mode `cpu_onnx` passes `num_gpu=0` to Ollama
            adapter.set_device("cpu_onnx")
            assert adapter.device == "ollama:cpu_onnx"
            v2 = await adapter.embed("Kurisu04 zero VRAM test")
            assert v2 is not None and v2.shape == (1024,)
            assert captured_payloads[1].get("options") == {"num_gpu": 0}

    asyncio.run(run_check())


def test_memory_store_lazy_sqlite_open(tmp_path: Path) -> None:
    db_file = tmp_path / "nested" / "lazy_kurisu.db"
    store = MemoryStore(db_file)
    try:
        # Instantiation alone must NOT touch disk (prevents `import app.server` side effects)
        assert store.is_open is False
        assert db_file.exists() is False

        # First read/write transparently opens WAL SQLite and initializes schema
        store.upsert_fact("惰性建库校验通过", topic="project")
        assert store.is_open is True
        assert db_file.exists() is True
        assert store.stats()["facts"] == 1
    finally:
        store.close()
    assert store.is_open is False


def test_primary_model_handles_unassigned_slots_and_settings_persistence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.settings_manager import get_llm_settings_view, save_llm_settings

    cfg = _make_store_cfg(tmp_path, monkeypatch, deepseek_key="")
    assert cfg.has_any_api_key() is False

    # Save unified primary Vertex gateway (`gemini-3.8-flash`), overriding ONLY `tool_planner`
    save_llm_settings(
        cfg,
        {
            "primary": {
                "kind": "openai_compatible",
                "base_url": "http://127.0.0.1:8787/v1",
                "api_key": "sk-vertex-local",
                "model": "gemini-3.8-flash",
            },
            "slot_overrides": {
                "persona_replyer": {"source": "primary", "model": ""},
                "visual_mind": {"source": "primary", "model": ""},
                "fast_gate": {"source": "primary", "model": ""},
                "tool_planner": {"source": "primary", "model": "gemini-4-carbon"},
                "memory_archivist": {"source": "primary", "model": ""},
            },
        },
    )

    assert cfg.has_primary_model() is True
    assert cfg.has_any_api_key() is True

    # Unfilled slots are automatically handled 100% by `gemini-3.8-flash`
    for slot in ("persona_replyer", "visual_mind", "fast_gate", "memory_archivist"):
        targets = cfg.resolve_slot_targets(slot)
        assert len(targets) == 1
        assert targets[0]["model"] == "gemini-3.8-flash"
        assert targets[0]["base_url"] == "http://127.0.0.1:8787/v1"

    # Overridden slot tries `gemini-4-carbon` first and keeps `gemini-3.8-flash` as automatic fallback
    planner_targets = cfg.resolve_slot_targets("tool_planner")
    assert [t["model"] for t in planner_targets] == ["gemini-4-carbon", "gemini-3.8-flash"]

    # Updating model without re-typing `api_key` preserves existing saved key and masks it in UI view
    save_llm_settings(
        cfg,
        {
            "primary": {
                "kind": "openai_compatible",
                "base_url": "http://127.0.0.1:8787/v1",
                "api_key": "",
                "model": "gemini-3.8-flash",
            }
        },
    )
    view = asyncio.run(get_llm_settings_view(cfg, None))
    assert view["primary"]["has_api_key"] is True
    assert view["primary"]["api_key_masked"] == "sk-v••••ocal"
    assert "sk-vertex-local" not in str(view)


def test_dynamic_model_discovery_openai_deepseek_and_gemini(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.settings_manager import fetch_available_models

    cfg = _make_store_cfg(tmp_path, monkeypatch, deepseek_key="")

    # 1. Generic OpenAI-compatible API (e.g. DeepSeek) returns ONLY its own models
    def deepseek_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/models"
        assert request.headers.get("Authorization") == "Bearer sk-ds"
        return httpx.Response(
            200,
            json={"object": "list", "data": [{"id": "deepseek-chat"}, {"id": "deepseek-reasoner"}]},
        )

    async def check_ds() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(deepseek_handler)) as client:
            res = await fetch_available_models(
                cfg,
                {
                    "kind": "openai_compatible",
                    "base_url": "https://api.deepseek.com/v1",
                    "api_key": "sk-ds",
                },
                client=client,
            )
            assert res["ok"] is True
            assert res["models"] == ["deepseek-chat", "deepseek-reasoner"]

    asyncio.run(check_ds())

    # 2. Gemini / Vertex OpenAI-compatible gateway merges Gemini preview tier aliases cleanly
    def vertex_gw_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/models"
        return httpx.Response(
            200,
            json={
                "object": "list",
                "data": [{"id": "gemini-3-flash-preview"}, {"id": "gemini-4-argon"}],
            },
        )

    async def check_vertex_gw() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(vertex_gw_handler)) as client:
            res = await fetch_available_models(
                cfg,
                {
                    "kind": "openai_compatible",
                    "base_url": "http://127.0.0.1:8787/v1",
                    "api_key": "sk-vertex-local",
                },
                client=client,
            )
            assert res["ok"] is True
            for expected in (
                "gemini-3.8-flash",
                "gemini-4-carbon",
                "gemini-4-hydrogen",
                "gemini-4-neon",
                "gemini-3-flash-preview",
                "gemini-4-argon",
            ):
                assert expected in res["models"]

    asyncio.run(check_vertex_gw())

    # 3. Native Google Gemini `/v1beta/models` strips `models/` and filters embedding models
    def gemini_native_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1beta/models"
        assert request.headers.get("x-goog-api-key") == "gm-123"
        return httpx.Response(
            200,
            json={
                "models": [
                    {
                        "name": "models/gemini-2.5-flash",
                        "supportedGenerationMethods": ["generateContent"],
                    },
                    {
                        "name": "models/text-embedding-004",
                        "supportedGenerationMethods": ["embedContent"],
                    },
                ]
            },
        )

    async def check_gemini_native() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(gemini_native_handler)) as client:
            res = await fetch_available_models(
                cfg,
                {
                    "kind": "gemini",
                    "base_url": "https://generativelanguage.googleapis.com/v1beta",
                    "api_key": "gm-123",
                },
                client=client,
            )
            assert res["ok"] is True
            assert "gemini-2.5-flash" in res["models"]
            assert "text-embedding-004" not in res["models"]

    asyncio.run(check_gemini_native())


def test_persona_store_presets_hot_override_and_protocol_lock(tmp_path: Path) -> None:
    from app.prompts.kurisu import build_persona_replyer_prompt, build_visual_mind_prompt
    from app.prompts.persona_store import DEFAULT_PERSONA_PATH, PersonaStore

    custom_json = tmp_path / "persona.custom.json"
    store = PersonaStore(default_path=DEFAULT_PERSONA_PATH, custom_path=custom_json)

    view0 = store.get_view()
    assert view0["ok"] is True
    assert view0["active_preset_id"] == "kurisu_amadeus_default"
    assert len(view0["presets"]) >= 2

    # Switch to second builtin preset (`kurisu_midnight_lab`)
    view1 = store.apply_mutation({"action": "select_preset", "preset_id": "kurisu_midnight_lab"})
    assert view1["active_preset_id"] == "kurisu_midnight_lab"
    assert "深夜" in build_persona_replyer_prompt(persona_store=store)

    # Save a brand-new user-tuned preset; verify Live2D tag protocol remains locked automatically
    view2 = store.apply_mutation(
        {
            "action": "save_preset",
            "preset": {
                "id": "",
                "name": "红莉栖 · 实验特调版",
                "character_name": "牧濑红莉栖",
                "user_address": "冈部",
                "identity_setting": "自定义实验室设定：专盯代码质量。",
                "scene_visual_inspect": "只挑代码排版毛病！",
            },
        }
    )
    new_id = view2["active_preset_id"]
    assert new_id.startswith("custom_")
    assert custom_json.is_file()

    chat_prompt = build_persona_replyer_prompt(persona_store=store)
    vis_prompt = build_visual_mind_prompt(persona_store=store)
    assert "专盯代码质量" in chat_prompt
    assert "冈部" in chat_prompt
    assert "[exp:表情名]" in chat_prompt and "Consider" in chat_prompt
    assert "只挑代码排版毛病！" in vis_prompt

    # Reload from disk preserves active custom preset; reset restores factory default
    reloaded = PersonaStore(default_path=DEFAULT_PERSONA_PATH, custom_path=custom_json)
    assert reloaded.active_preset().id == new_id
    reset_view = reloaded.reset_active_or_builtin()
    assert reset_view["active_preset_id"] == "kurisu_amadeus_default"
