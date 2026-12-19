"""Unit tests for WP-4.3: anti-starvation batch archiving, memory CRUD + re-embedding, and REST contract."""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from app.config import RuntimeConfigStore
from app.memory import FourLayerMemoryEngine
from app.memory.embeddings import DEFAULT_PRIMARY_DIM, EmbeddingAdapter
from app.perception import PerceptionService
from app.router.providers import LLMProviderClient
from app.router.types import ChatMessage, CompletionResult, ProviderTarget, ToolDefinition
from app.server import create_app

CORE_ROOT = Path(__file__).resolve().parents[1]


def _make_config(tmp_path: Path, toml_override: str = "") -> RuntimeConfigStore:
    example = CORE_ROOT.parents[1] / "config" / "settings.example.toml"
    user_toml = tmp_path / "settings.toml"
    user_toml.write_text(toml_override, encoding="utf-8")
    return RuntimeConfigStore(example_path=example, user_path=user_toml)


class _SemanticStubEmbedder(EmbeddingAdapter):
    """Deterministic 1024-dim embedder distinguishing keywords (可乐 vs Dr Pepper vs 咖啡)."""

    def __init__(self, *, dim: int = DEFAULT_PRIMARY_DIM, namespace: str = "local_bge_m3_1024") -> None:
        super().__init__(dimension=dim, namespace=namespace, lru_cache_size=128)
        self.calls: list[str] = []

    @property
    def device(self) -> str:
        return "stub:cpu"

    async def _embed_uncached(self, text: str) -> np.ndarray:
        self.calls.append(text)
        vec = np.zeros(self.dimension, dtype=np.float32)
        low = text.lower()
        if "可乐" in low or "cola" in low:
            vec[0] = 1.0
        elif "dr pepper" in low or "胡椒博士" in low:
            vec[1] = 1.0
        elif "咖啡" in low:
            vec[2] = 1.0
        elif "晚安" in low or "熬夜" in low:
            vec[3] = 1.0
        else:
            vec[4] = 1.0
        return vec


class _RecordingArchivistLLM(LLMProviderClient):
    def __init__(self, *, delay_sec: float = 0.0, fail_once: bool = False) -> None:
        self.delay_sec = delay_sec
        self.fail_once = fail_once
        self.calls: list[str] = []

    async def complete(
        self,
        target: ProviderTarget,
        messages: list[ChatMessage],
        *,
        tools: list[ToolDefinition] | None = None,
    ) -> CompletionResult:
        transcript = messages[-1].content
        self.calls.append(transcript)
        if self.delay_sec > 0:
            await asyncio.sleep(self.delay_sec)
        if self.fail_once:
            self.fail_once = False
            raise RuntimeError("simulated transient upstream error")
        return CompletionResult(
            text=json.dumps(
                {
                    "episode": {"summary": f"归档批次 #{len(self.calls)}", "importance": 0.7},
                    "facts": [
                        {"content": f"批次 {len(self.calls)} 提炼事实", "topic": "general"}
                    ],
                    "profile_updates": [],
                },
                ensure_ascii=False,
            ),
            model=target.model,
        )

    async def stream_text(self, target: ProviderTarget, messages: list[ChatMessage]):
        yield ""


def test_batch_trigger_anti_starvation_concurrent_turns_and_stop_flush(tmp_path: Path) -> None:
    cfg = _make_config(
        tmp_path,
        """
[models.primary]
kind = "openai_compatible"
base_url = "https://example.invalid/v1"
api_key = "sk-test-llm"
model = "mock-llm"

[memory]
require_local_bge_m3 = false
batch_trigger_turns = 12
db_path = ":memory:"
""",
    )
    archivist_llm = _RecordingArchivistLLM(delay_sec=0.04)
    embedder = _SemanticStubEmbedder()
    engine = FourLayerMemoryEngine(
        cfg,
        db_path=tmp_path / "batch.db",
        embedder=embedder,
        archivist_providers={"openai_compatible": archivist_llm},
    )

    async def _run() -> None:
        await engine.start(poll_interval_sec=3600.0)
        # 1. Rapidly add 12 turns (well under 180s idle window) -> triggers batch archive automatically!
        for i in range(1, 13):
            await engine.record_turn(f"问题{i}", f"回答{i}", channel="fast_chat")
        # Add 2 concurrent turns while batch #1 is in-flight!
        await engine.record_turn("并发问题13", "并发回答13", channel="fast_chat")
        await engine.record_turn("并发问题14", "并发回答14", channel="fast_chat")

        if engine._batch_task is not None:
            await engine._batch_task

        # Batch #1 archived exactly the earliest 12 turns; turns 13 & 14 stayed intact!
        assert len(archivist_llm.calls) == 1
        assert "问题1" in archivist_llm.calls[0]
        assert "问题12" in archivist_llm.calls[0]
        assert "并发问题13" not in archivist_llm.calls[0]
        assert len(engine.buffer) == 2

        # 2. stop() auto-flushes remaining 2 draft turns before closing SQLite!
        await engine.stop()
        assert len(archivist_llm.calls) == 2
        assert "并发问题13" in archivist_llm.calls[1]
        assert "并发问题14" in archivist_llm.calls[1]
        assert len(engine.buffer) == 0

    asyncio.run(_run())


def test_hibernate_triggers_nonblocking_flush_and_error_preserves_buffer(tmp_path: Path) -> None:
    cfg = _make_config(
        tmp_path,
        """
[models.primary]
kind = "openai_compatible"
base_url = "https://example.invalid/v1"
api_key = "sk-test-llm"
model = "mock-llm"

[memory]
require_local_bge_m3 = false
batch_trigger_turns = 12
""",
    )
    llm = _RecordingArchivistLLM(fail_once=True)
    engine = FourLayerMemoryEngine(
        cfg,
        db_path=tmp_path / "hib.db",
        embedder=_SemanticStubEmbedder(),
        archivist_providers={"openai_compatible": llm},
    )

    class _DummyRouter:
        persona_store = None

    async def _run() -> None:
        engine.buffer.append("游戏前聊天", "好好玩", channel="fast_chat")
        # 1. Transient failure in flush_pending restores buffer safely without raising
        res_fail = await engine.flush_pending(timeout_sec=2.0)
        assert res_fail["archived"] is False and res_fail["reason"] == "llm_error"
        assert len(engine.buffer) == 1

        # 2. Entering hibernate mode fires non-blocking flush task cleanly
        svc = PerceptionService(cfg, _DummyRouter(), memory_engine=engine)
        msgs = await svc._enter_hibernate_mode(app_name="ELDEN RING", process_name="eldenring.exe", pid=1)
        assert any(m.type == "assistant.state" and m.payload.status == "hibernated" for m in msgs)
        await asyncio.sleep(0.05)
        assert len(engine.buffer) == 0
        assert len(llm.calls) == 2

    asyncio.run(_run())


def test_update_fact_reembeds_rebuilds_fts_and_delete_leaves_zero_residue(tmp_path: Path) -> None:
    db_file = tmp_path / "mem.db"
    cfg = _make_config(tmp_path, "[memory]\nrequire_local_bge_m3 = false\n")
    embedder = _SemanticStubEmbedder()
    engine = FourLayerMemoryEngine(cfg, db_path=db_file, embedder=embedder)

    async def _run() -> None:
        # Lazy read before any write must NOT create an empty .db file!
        empty = engine.list_all_memories()
        assert empty == {"facts": [], "episodes": [], "profile": []}
        assert not db_file.exists()

        # Add wrong fact: "用户喜欢喝可乐"
        fid, _ = await engine.add_fact_manual("用户喜欢喝可乐", topic="preference")
        assert db_file.is_file()

        # Confirm old word hits both FTS5 & vector recall
        r_old = await engine.recall_for_query("可乐")
        assert any(f.id == fid for f in r_old.facts)

        # Correct it -> "用户最喜欢喝 Dr Pepper"
        updated = await engine.update_fact(fid, "用户最喜欢喝 Dr Pepper", topic="preference")
        assert updated is True

        # Old word "可乐" MUST NOT hit FTS5 or vector recall anymore!
        r_cola = await engine.recall_for_query("可乐")
        assert all(f.id != fid for f in r_cola.facts)

        # New word "Dr Pepper" hits FTS5 AND vector similarity!
        r_dp = await engine.recall_for_query("Dr Pepper")
        assert any(f.id == fid for f in r_dp.facts)
        assert r_dp.used_vector_search is True
        assert "用户最喜欢喝 Dr Pepper" in embedder.calls

        # Episode update + fallback_vectors cleanup test
        eid = await engine.add_episode_manual("昨晚聊了可乐", importance=0.5)
        assert await engine.update_episode(eid, "昨晚聊了咖啡", importance=0.9) is True
        ep_old = await engine.recall_for_query("可乐")
        assert all(e.id != eid for e in ep_old.episodes)
        ep_new = await engine.recall_for_query("咖啡")
        assert any(e.id == eid for e in ep_new.episodes)

        # Also plant a fallback_vectors entry and verify delete removes everything
        engine.store._conn.execute(
            "INSERT OR REPLACE INTO fallback_vectors (item_type, item_id, namespace, dim, vector_blob) VALUES ('fact', ?, 'gemini_test_4', 4, ?)",
            (fid, np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32).tobytes()),
        )
        engine.store._conn.commit()
        assert engine.delete_fact(fid) is True
        assert engine.delete_episode(eid) is True

        conn = engine.store._conn
        assert conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM facts_fts").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM episodes").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM episodes_fts").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM fallback_vectors").fetchone()[0] == 0

    asyncio.run(_run())


def test_wake_profile_rename_export_import_and_rest_contract(tmp_path: Path) -> None:
    cfg = _make_config(
        tmp_path,
        """
[models.primary]
kind = "openai_compatible"
base_url = "https://example.invalid/v1"
api_key = "sk-test-llm"
model = "mock-llm"

[memory]
require_local_bge_m3 = false
batch_trigger_turns = 12
""",
    )
    embedder = _SemanticStubEmbedder()
    engine = FourLayerMemoryEngine(
        cfg,
        db_path=tmp_path / "rest.db",
        embedder=embedder,
        archivist_providers={"openai_compatible": _RecordingArchivistLLM()},
    )
    app = create_app(cfg, memory_engine=engine, start_perception_loops=False)

    with TestClient(app) as client:
        # 1. GET /api/memories exact contract shape
        r0 = client.get("/api/memories")
        assert r0.status_code == 200
        d0 = r0.json()
        assert set(d0.keys()) == {"ok", "stats", "facts", "episodes", "profile"}
        assert set(d0["stats"].keys()) == {
            "memory_active",
            "bge_m3_detected",
            "embedding_device",
            "embedding_detail",
            "buffered_turns",
            "batch_trigger_turns",
            "idle_trigger_seconds",
            "episodes_count",
            "facts_count",
            "profile_count",
        }
        assert d0["stats"]["batch_trigger_turns"] == 12

        # 2. add_fact & add_episode & upsert_profile (empty evidence -> default!)
        rf = client.post(
            "/api/memories/mutate",
            json={"action": "add_fact", "content": "用户最喜欢喝 Dr Pepper", "topic": "preference"},
        )
        assert rf.status_code == 200 and rf.json()["action_detail"]
        fid = rf.json()["facts"][0]["id"]
        assert rf.json()["facts"][0]["has_vector"] is True

        re = client.post(
            "/api/memories/mutate",
            json={"action": "add_episode", "summary": "昨晚聊到熬夜调试", "importance": 0.8},
        )
        assert re.status_code == 200
        eid = re.json()["episodes"][0]["id"]

        rp = client.post(
            "/api/memories/mutate",
            json={"action": "upsert_profile", "key": "drink", "value": "Dr Pepper", "evidence": ""},
        )
        assert rp.status_code == 200
        assert rp.json()["profile"][0]["evidence"] == "用户手动设定"

        # Rename profile key atomically using old_key
        rp_ren = client.post(
            "/api/memories/mutate",
            json={
                "action": "upsert_profile",
                "old_key": "drink",
                "key": "favorite_drink",
                "value": "冰镇 Dr Pepper",
            },
        )
        assert rp_ren.status_code == 200
        assert [p["key"] for p in rp_ren.json()["profile"]] == ["favorite_drink"]

        # 3. Simulate old frozen fact/episode (400 days ago) and verify wake_fact / wake_episode
        old_ts = time.time() - 400 * 86400
        engine.store._conn.execute(
            "UPDATE facts SET strength = 0.5, last_reinforced_ts = ? WHERE id = ?",
            (old_ts, fid),
        )
        engine.store._conn.execute(
            "UPDATE episodes SET strength = 0.5, last_reinforced_ts = ? WHERE id = ?",
            (old_ts, eid),
        )
        engine.store._conn.commit()
        listed_frozen = client.get("/api/memories").json()
        assert listed_frozen["facts"][0]["frozen"] is True
        assert listed_frozen["episodes"][0]["frozen"] is True

        rwf = client.post("/api/memories/mutate", json={"action": "wake_fact", "id": fid})
        assert rwf.status_code == 200 and rwf.json()["facts"][0]["frozen"] is False
        assert rwf.json()["facts"][0]["strength"] >= 1.0

        rwe = client.post("/api/memories/mutate", json={"action": "wake_episode", "id": eid})
        assert rwe.status_code == 200 and rwe.json()["episodes"][0]["frozen"] is False
        assert rwe.json()["episodes"][0]["strength"] >= 1.0

        # 4. Query filter ?q=
        rq = client.get("/api/memories", params={"q": "熬夜"})
        assert len(rq.json()["episodes"]) == 1 and len(rq.json()["facts"]) == 0

        # 5. archive_now with 1 buffered turn
        engine.buffer.append("今晚调试很顺", "不错嘛", channel="fast_chat")
        ra = client.post("/api/memories/mutate", json={"action": "archive_now"})
        assert ra.status_code == 200 and "已归档 1 轮" in ra.json()["action_detail"]

        # 6. Export bundle (no binary BLOBs / no api keys) -> clear_all -> import_bundle (re-embeds!)
        exp = client.get("/api/memories/export")
        assert exp.status_code == 200 and exp.json()["ok"] is True
        bundle = exp.json()["bundle"]
        assert bundle["version"] == 1
        assert "sk-test-llm" not in json.dumps(bundle)
        assert "embedding_blob" not in json.dumps(bundle)

        rc = client.post("/api/memories/mutate", json={"action": "clear_all"})
        assert rc.status_code == 200
        assert rc.json()["stats"]["facts_count"] == 0
        assert rc.json()["stats"]["episodes_count"] == 0
        assert rc.json()["stats"]["profile_count"] == 0

        rim = client.post(
            "/api/memories/mutate",
            json={"action": "import_bundle", "bundle": bundle, "merge": False},
        )
        assert rim.status_code == 200
        assert rim.json()["stats"]["facts_count"] == len(bundle["facts"])
        assert rim.json()["stats"]["episodes_count"] == len(bundle["episodes"])
        assert rim.json()["stats"]["profile_count"] == len(bundle["profile"])
        assert all(f["has_vector"] is True for f in rim.json()["facts"])

        # 7. Remaining actions & 422 error handling
        r_bad = client.post("/api/memories/mutate", json={"action": "nope"})
        assert r_bad.status_code == 422 and r_bad.json()["ok"] is False
        r_miss = client.post("/api/memories/mutate", json={"action": "wake_fact", "id": 99999})
        assert r_miss.status_code == 422 and r_miss.json()["ok"] is False

        r_dp = client.post("/api/memories/mutate", json={"action": "delete_profile", "key": "favorite_drink"})
        assert r_dp.status_code == 200 and r_dp.json()["stats"]["profile_count"] == 0

        # Also exercise update_fact, update_episode, delete_fact, delete_episode via HTTP
        target_fid = r_dp.json()["facts"][0]["id"]
        target_eid = r_dp.json()["episodes"][0]["id"]
        assert (
            client.post(
                "/api/memories/mutate",
                json={"action": "update_fact", "id": target_fid, "content": "已修正事实", "topic": "project"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/memories/mutate",
                json={"action": "update_episode", "id": target_eid, "summary": "已修正情景", "importance": 0.9},
            ).status_code
            == 200
        )
        assert (
            client.post("/api/memories/mutate", json={"action": "delete_fact", "id": target_fid}).status_code
            == 200
        )
        assert (
            client.post("/api/memories/mutate", json={"action": "delete_episode", "id": target_eid}).status_code
            == 200
        )
