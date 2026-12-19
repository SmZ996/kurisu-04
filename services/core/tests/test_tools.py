"""Unit tests for Phase 4 productivity toolset: persistent TodoStore & PomodoroManager."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import RuntimeConfigStore
from app.protocol import dump_message, parse_outbound_message
from app.router.tools import build_default_tool_registry
from app.server import create_app
from app.tools import PomodoroManager, TodoStore

CORE_ROOT = Path(__file__).resolve().parents[1]


def _make_config(tmp_path: Path) -> RuntimeConfigStore:
    example = CORE_ROOT.parents[1] / "config" / "settings.example.toml"
    user_toml = tmp_path / "settings.toml"
    user_toml.write_text("", encoding="utf-8")
    return RuntimeConfigStore(example_path=example, user_path=user_toml)


def test_todo_store_lazy_crud_and_persistence(tmp_path: Path) -> None:
    todo_file = tmp_path / "kurisu_todos.json"
    store = TodoStore(todo_file)
    # Lazy: reading empty list must NOT create the JSON file on disk.
    assert store.list_todos() == []
    assert not todo_file.exists()

    item1 = store.add_todo("买 Dr Pepper", due="今晚")
    item2 = store.add_todo("提交 Phase 4 代码")
    assert todo_file.is_file()
    assert len(store.list_todos()) == 2

    # Complete by keyword
    done_item = store.complete_todo("Dr Pepper")
    assert done_item is not None and done_item["done"] is True
    assert len(store.list_todos(include_completed=False)) == 1

    # Reload from disk preserves state
    reloaded = TodoStore(todo_file)
    items = reloaded.list_todos()
    assert len(items) == 2
    assert any(it["id"] == item1["id"] and it["done"] is True for it in items)

    # Delete by ID
    removed = reloaded.delete_todo(item2["id"])
    assert removed is not None and removed["title"] == "提交 Phase 4 代码"
    assert len(reloaded.list_todos()) == 1
    assert reloaded.delete_todo("不存在") is None


def test_default_tool_registry_replaces_placeholder(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)
    registry = build_default_tool_registry(cfg)
    names = {d.name for d in registry.definitions()}
    assert "list_todo_placeholder" not in names
    assert {
        "get_current_time",
        "get_runtime_status",
        "todo_list",
        "todo_add",
        "todo_complete",
        "todo_delete",
        "timer_start",
        "timer_status",
        "timer_cancel",
    }.issubset(names)


def test_pomodoro_short_cycle_and_cancel(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)
    todo_store = TodoStore(tmp_path / "todos.json")
    pomodoro = PomodoroManager()
    app = create_app(
        cfg,
        todo_store=todo_store,
        pomodoro_manager=pomodoro,
        start_perception_loops=False,
    )

    # 1. Verify expiry pushes speaking -> perform(alert, notice) -> idle via WS
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as ws:
            ws.receive_json()  # init state
            ws.receive_json()  # init fps

            # Trigger 0.05s timer inside running server event loop
            async def _run_expiry() -> None:
                captured: list[dict] = []
                orig_broadcast = app.state.gateway.broadcast

                async def _tap(msg) -> int:
                    dumped = dump_message(msg, validate=True)
                    parse_outbound_message(dumped)
                    captured.append(dumped)
                    return await orig_broadcast(msg)

                app.state.gateway.broadcast = _tap
                try:
                    pomodoro.start(label="喝水休息", duration_sec=0.05)
                    assert pomodoro.status()["active"] is True
                    await asyncio.sleep(0.18)
                finally:
                    app.state.gateway.broadcast = orig_broadcast

                assert pomodoro.status()["active"] is False
                assert len(captured) == 3
                assert captured[0]["type"] == "assistant.state"
                assert captured[0]["payload"]["status"] == "speaking"
                assert captured[1]["type"] == "assistant.perform"
                assert captured[1]["payload"]["expression"] == "alert"
                assert captured[1]["payload"]["motion"] == "notice"
                assert "喝水休息" in captured[1]["payload"]["text_chunk"]
                assert captured[1]["payload"]["is_final"] is True
                assert captured[2]["type"] == "assistant.state"
                assert captured[2]["payload"]["status"] == "idle"

            asyncio.run(_run_expiry())

    # 2. Verify cancel stops callback from firing
    async def _run_cancel() -> None:
        fired = False

        async def _cb(_label: str, _dur: float) -> None:
            nonlocal fired
            fired = True

        pm = PomodoroManager(on_complete=_cb)
        pm.start(label="被取消的闹钟", duration_sec=0.06)
        res = pm.cancel()
        assert res["cancelled"] is True
        await asyncio.sleep(0.12)
        assert fired is False

    asyncio.run(_run_cancel())


def test_tool_registry_executes_todo_end_to_end(tmp_path: Path) -> None:
    from app.tools import build_productivity_tool_registry

    cfg = _make_config(tmp_path)
    todos = TodoStore(tmp_path / "todos.json")
    pm = PomodoroManager()
    reg = build_productivity_tool_registry(cfg, todo_store=todos, pomodoro_manager=pm)

    ok, out = reg.execute("todo_add", {"title": "整理实验日志"})
    assert ok and "整理实验日志" in out
    ok, out = reg.execute("todo_list", {})
    assert ok and len(json.loads(out)["items"]) == 1
    ok, out = reg.execute("todo_complete", {"target": "实验日志"})
    assert ok and json.loads(out)["item"]["done"] is True
    ok, out = reg.execute("todo_delete", {"target": "实验日志"})
    assert ok and json.loads(out)["ok"] is True
    ok, out = reg.execute("todo_list", {})
    assert ok and json.loads(out)["items"] == []
