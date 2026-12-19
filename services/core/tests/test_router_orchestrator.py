"""End-to-end unit tests for 5-slot MultiModelRouter and WS gateway integration."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import RuntimeConfigStore
from app.prompts.kurisu import KURISU_CORE_PERSONA, MISSING_API_KEY_REPLY
from app.protocol import (
    UserChatAttachment,
    UserChatMessage,
    UserChatPayload,
    dump_message,
    validate_raw_message,
)
from app.router import MemoryContextProvider, MultiModelRouter
from app.router.providers import LLMProviderClient, ProviderError
from app.router.types import ChatMessage, CompletionResult, ProviderTarget, ToolCall, ToolDefinition
from app.server import create_app

EXAMPLE_CONFIG = Path(__file__).resolve().parents[3] / "config" / "settings.example.toml"


class FakeProvider(LLMProviderClient):
    """Programmable fake provider recording calls for channel/slot assertions."""

    def __init__(self, script_fn) -> None:
        self._script_fn = script_fn
        self.stream_calls: list[tuple[ProviderTarget, list[ChatMessage]]] = []
        self.complete_calls: list[tuple[ProviderTarget, list[ChatMessage]]] = []

    async def stream_text(
        self,
        target: ProviderTarget,
        messages: list[ChatMessage],
    ) -> AsyncIterator[str]:
        self.stream_calls.append((target, messages))
        out = self._script_fn("stream", target, messages, None)
        if isinstance(out, Exception):
            raise out
        for item in out:
            if isinstance(item, dict) and "sleep" in item:
                await asyncio.sleep(item["sleep"])
            else:
                yield str(item)

    async def complete(
        self,
        target: ProviderTarget,
        messages: list[ChatMessage],
        *,
        tools: list[ToolDefinition] | None = None,
    ) -> CompletionResult:
        self.complete_calls.append((target, messages))
        out = self._script_fn("complete", target, messages, tools)
        if isinstance(out, Exception):
            raise out
        return out


class FakeMemoryProvider(MemoryContextProvider):
    def __init__(self, context: str) -> None:
        self._context = context
        self.recorded: list[tuple[str, str, str]] = []

    async def build_context(self, query: str) -> str:
        return self._context

    async def record_turn(self, user_text: str, assistant_text: str, *, channel: str) -> None:
        self.recorded.append((user_text, assistant_text, channel))


def _make_store(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    deepseek_key: str = "ds-key",
    gemini_key: str = "gm-key",
    fast_timeout: float | None = None,
) -> RuntimeConfigStore:
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    lines = [
        "[models.providers.deepseek]",
        f'api_key = "{deepseek_key}"',
        "[models.providers.gemini]",
        f'api_key = "{gemini_key}"',
    ]
    if fast_timeout is not None:
        lines.extend(
            [
                "[models.slots.persona_replyer]",
                f"timeout_sec = {fast_timeout}",
            ]
        )
    user_toml = tmp_path / "settings.toml"
    user_toml.write_text("\n".join(lines), encoding="utf-8")
    return RuntimeConfigStore(example_path=EXAMPLE_CONFIG, user_path=user_toml)


def test_persona_prompt_has_no_ai_boilerplate() -> None:
    forbidden = ["作为一个人工智能", "很高兴为您服务", "希望这对您有帮助", "总而言之"]
    for phrase in forbidden:
        assert phrase not in KURISU_CORE_PERSONA
    assert "牧濑红莉栖" in KURISU_CORE_PERSONA
    assert "Consider" in KURISU_CORE_PERSONA


def test_missing_api_key_graceful_fallback_over_ws(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _make_store(tmp_path, monkeypatch, deepseek_key="", gemini_key="")
    app = create_app(store)
    client = TestClient(app)

    health = client.get("/health").json()
    assert health["status"] == "ok"
    assert health["llm_configured"] is False

    with client.websocket_connect("/ws") as ws:
        validate_raw_message(ws.receive_json())  # init state
        validate_raw_message(ws.receive_json())  # init fps
        ws.send_json({"type": "user.chat", "payload": {"text": "在吗？"}})
        frames = [ws.receive_json(), ws.receive_json(), ws.receive_json()]
        for f in frames:
            validate_raw_message(f)
        assert [f["type"] for f in frames] == [
            "assistant.state",
            "assistant.perform",
            "assistant.state",
        ]
        assert frames[0]["payload"]["status"] == "thinking"
        assert frames[1]["payload"]["text_chunk"] == MISSING_API_KEY_REPLY
        assert frames[1]["payload"]["expression"] == "waiting"
        assert frames[1]["payload"]["motion"] == "tilt"
        assert frames[2]["payload"]["status"] == "idle"


def test_fast_chat_single_hop_memory_hook_and_split_tags(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _make_store(tmp_path, monkeypatch)
    fake_oai = FakeProvider(
        lambda mode, target, msgs, tools: [
            "[e",
            "xp:SOFT][mo",
            "tion:consider] ",
            "Dr Pepper ",
            "已经记下了。[exp:fake]明天别忘了。",
        ]
    )
    fake_gem = FakeProvider(lambda *args: [])
    memory = FakeMemoryProvider("用户喜欢喝 Dr Pepper")

    router = MultiModelRouter(
        store,
        providers={"openai_compatible": fake_oai, "gemini": fake_gem},
        memory_provider=memory,
    )

    async def run() -> None:
        events = [
            ev
            async for ev in router.stream_chat_events(
                UserChatMessage(payload=UserChatPayload(text="我最喜欢的饮料是什么？"))
            )
        ]
        dumped = [dump_message(ev) for ev in events]
        for d in dumped:
            validate_raw_message(d)

        assert router.last_route is not None
        assert router.last_route.channel == "fast_chat"
        assert router.last_route.slot_used == "persona_replyer"
        assert router.last_route.provider == "deepseek"
        assert router.last_route.first_token_ms is not None
        assert len(fake_oai.stream_calls) == 1
        assert len(fake_gem.stream_calls) == 0
        # Memory context was injected into Slot C system prompt
        assert "Dr Pepper" in fake_oai.stream_calls[0][1][0].content
        assert memory.recorded and memory.recorded[0][2] == "fast_chat"

        assert dumped[0]["payload"]["status"] == "thinking"
        assert dumped[1]["payload"]["status"] == "speaking"
        assert dumped[2]["type"] == "assistant.perform"
        assert dumped[2]["payload"]["text_chunk"] == "Dr Pepper 已经记下了。"
        assert dumped[2]["payload"]["expression"] == "soft"
        assert dumped[2]["payload"]["motion"] == "Consider"
        assert dumped[2]["payload"]["is_final"] is False
        assert dumped[3]["type"] == "assistant.perform"
        assert dumped[3]["payload"]["text_chunk"] == "明天别忘了。"
        # Hallucinated [exp:fake] was silently dropped -> key omitted (no null!)
        assert "expression" not in dumped[3]["payload"]
        assert "motion" not in dumped[3]["payload"]
        assert dumped[3]["payload"]["is_final"] is False
        # Zero-latency terminal marker because sentence ended on punctuation
        assert dumped[4]["type"] == "assistant.perform"
        assert dumped[4]["payload"]["text_chunk"] == ""
        assert dumped[4]["payload"]["is_final"] is True
        assert dumped[5]["payload"]["status"] == "idle"
        # Same utterance_id shared across the turn
        assert (
            dumped[2]["payload"]["utterance_id"]
            == dumped[3]["payload"]["utterance_id"]
            == dumped[4]["payload"]["utterance_id"]
        )

    asyncio.run(run())


def test_timeout_triggers_automatic_fallback_chain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _make_store(tmp_path, monkeypatch, fast_timeout=0.08)
    fake_oai = FakeProvider(
        lambda mode, target, msgs, tools: [{"sleep": 1.0}, "不会到达"]
    )
    fake_gem = FakeProvider(
        lambda mode, target, msgs, tools: ["[exp:pleased]备用线路接上了。"]
    )
    router = MultiModelRouter(
        store,
        providers={"openai_compatible": fake_oai, "gemini": fake_gem},
    )

    async def run() -> None:
        events = [
            ev
            async for ev in router.stream_chat_events(
                UserChatMessage(payload=UserChatPayload(text="测试超时回退"))
            )
        ]
        performs = [dump_message(e) for e in events if e.type == "assistant.perform"]
        assert performs[0]["payload"]["text_chunk"] == "备用线路接上了。"
        assert performs[-1]["payload"]["is_final"] is True
        assert router.last_route is not None
        assert router.last_route.provider == "gemini"
        assert router.last_route.fallbacks_used == 1

    asyncio.run(run())


def test_visual_direct_routes_to_gemini_slot_b(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _make_store(tmp_path, monkeypatch)
    fake_oai = FakeProvider(lambda *args: [])
    fake_gem = FakeProvider(
        lambda mode, target, msgs, tools: ["[exp:alert][motion:notice]看到红字报错了。"]
    )
    router = MultiModelRouter(
        store,
        providers={"openai_compatible": fake_oai, "gemini": fake_gem},
    )

    async def run() -> None:
        msg = UserChatMessage(
            payload=UserChatPayload(
                text="帮我看看截图",
                attachments=[
                    UserChatAttachment(
                        type="screenshot",
                        data="data:image/png;base64,iVBORw0KGgo=",
                    )
                ],
            )
        )
        events = [ev async for ev in router.stream_chat_events(msg)]
        assert router.last_route is not None
        assert router.last_route.channel == "visual_direct"
        assert router.last_route.slot_used == "visual_mind"
        assert router.last_route.provider == "gemini"
        assert len(fake_oai.stream_calls) == 0
        user_msg = fake_gem.stream_calls[0][1][-1]
        assert len(user_msg.images) == 1
        assert user_msg.images[0].data_b64 == "iVBORw0KGgo="
        performs = [e for e in events if e.type == "assistant.perform"]
        assert performs[0].payload.text_chunk == "看到红字报错了。"

    asyncio.run(run())


def test_long_text_condenses_via_stateless_slot_a_then_slot_c(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _make_store(tmp_path, monkeypatch)
    long_clip = "ERROR Line 42: NullReferenceException\n" * 60  # > 1500 chars
    condensed_summary = "关键报错：第 42 行 NullReferenceException，共重复 60 次。"

    def gem_script(mode: str, target: ProviderTarget, msgs: list[ChatMessage], _tools: Any):
        assert mode == "complete"
        assert target.slot == "fast_gate"
        # Stateless condenser: strictly system + user only (no prior chat history!)
        assert [m.role for m in msgs] == ["system", "user"]
        return CompletionResult(text=condensed_summary, provider="gemini", model=target.model)

    fake_gem = FakeProvider(gem_script)
    fake_oai = FakeProvider(
        lambda mode, target, msgs, tools: ["[exp:thinking]就第 42 行空引用重复了六十次。"]
    )
    router = MultiModelRouter(
        store,
        providers={"openai_compatible": fake_oai, "gemini": fake_gem},
    )

    async def run() -> None:
        # Seed history first to verify Slot A does NOT inherit parent history.
        router._history.append(type("T", (), {"user": "旧对话", "assistant": "旧回答"})())  # type: ignore[arg-type]
        msg = UserChatMessage(
            payload=UserChatPayload(
                text="帮我总结这段日志",
                attachments=[UserChatAttachment(type="clipboard", data=long_clip)],
            )
        )
        events = [ev async for ev in router.stream_chat_events(msg)]
        assert router.last_route is not None
        assert router.last_route.channel == "condense"
        assert router.last_route.condensed is True
        assert len(fake_gem.complete_calls) == 1
        # Condensed summary passed into Slot C system prompt
        assert condensed_summary in fake_oai.stream_calls[0][1][0].content
        performs = [e for e in events if e.type == "assistant.perform"]
        assert performs[0].payload.text_chunk == "就第 42 行空引用重复了六十次。"

    asyncio.run(run())


def test_tool_planner_loop_and_stop_loss_after_two_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _make_store(tmp_path, monkeypatch)
    call_idx = {"n": 0}

    def oai_script(mode: str, target: ProviderTarget, msgs: list[ChatMessage], tools: Any):
        if mode == "complete" and target.slot == "tool_planner":
            call_idx["n"] += 1
            if call_idx["n"] == 1:
                return CompletionResult(
                    text="",
                    tool_calls=[
                        ToolCall(id="c1", name="get_current_time", arguments={}),
                    ],
                )
            return CompletionResult(text="已查询当前时间。")
        return ["[exp:calm][motion:nod]现在时间我都帮你查到了。"]

    fake_oai = FakeProvider(oai_script)
    router = MultiModelRouter(
        store,
        providers={"openai_compatible": fake_oai, "gemini": FakeProvider(lambda *a: [])},
    )

    async def run() -> None:
        events = [
            ev
            async for ev in router.stream_chat_events(
                UserChatMessage(payload=UserChatPayload(text="现在几点了？"))
            )
        ]
        assert router.last_route is not None
        assert router.last_route.channel == "agent_loop"
        assert router.last_route.tool_rounds == 2
        assert "get_current_time (ok)" in fake_oai.stream_calls[0][1][0].content
        assert any(e.type == "assistant.perform" for e in events)

        # Now test 2 consecutive unknown-tool failures stop-loss
        bad_oai = FakeProvider(
            lambda mode, target, msgs, tools: (
                CompletionResult(
                    text="",
                    tool_calls=[
                        ToolCall(id="e1", name="nonexistent_a", arguments={}),
                        ToolCall(id="e2", name="nonexistent_b", arguments={}),
                    ],
                )
                if mode == "complete"
                else ["[exp:annoyed]工具连挂两次，我先停下了。"]
            )
        )
        bad_router = MultiModelRouter(
            store,
            providers={"openai_compatible": bad_oai, "gemini": FakeProvider(lambda *a: [])},
        )
        await asyncio.sleep(0)
        _ = [
            ev
            async for ev in bad_router.stream_chat_events(
                UserChatMessage(payload=UserChatPayload(text="查一下待办清单"))
            )
        ]
        assert bad_router.last_route is not None
        assert bad_router.last_route.tool_rounds == 1
        assert "连续失败 2 次" in bad_oai.stream_calls[0][1][0].content

    asyncio.run(run())


def test_ws_streaming_user_chat_with_mocked_router_contract(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _make_store(tmp_path, monkeypatch)
    fake_oai = FakeProvider(
        lambda mode, target, msgs, tools: ["[exp:soft][motion:tilt]第一句。", "第二句。"]
    )
    router = MultiModelRouter(
        store,
        providers={"openai_compatible": fake_oai, "gemini": FakeProvider(lambda *a: [])},
    )
    app = create_app(store, router=router)
    client = TestClient(app)

    with client.websocket_connect("/ws") as ws:
        validate_raw_message(ws.receive_json())  # init state
        validate_raw_message(ws.receive_json())  # init fps
        ws.send_json({"type": "user.chat", "payload": {"text": "晚安"}})

        frames = [ws.receive_json() for _ in range(6)]
        for f in frames:
            validate_raw_message(f)
        assert [f["type"] for f in frames] == [
            "assistant.state",
            "assistant.state",
            "assistant.perform",
            "assistant.perform",
            "assistant.perform",
            "assistant.state",
        ]
        assert frames[0]["payload"]["status"] == "thinking"
        assert frames[1]["payload"]["status"] == "speaking"
        assert frames[2]["payload"]["text_chunk"] == "第一句。"
        assert frames[3]["payload"]["text_chunk"] == "第二句。"
        assert frames[4]["payload"]["text_chunk"] == ""
        assert frames[4]["payload"]["is_final"] is True
        assert frames[5]["payload"]["status"] == "idle"
