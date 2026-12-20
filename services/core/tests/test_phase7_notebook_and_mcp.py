"""Unit & integration tests for v2.0 Phase 7 (WP-7.1):
- NotebookStore `chat_history` (sources, interrupted flag, 200-row trim, clear isolation)
- NotebookStore `mcp_result` artifact kind & Markdown preview
- Locked `/api/notebook/*` REST API (artifacts CRUD/export_md/traversal guard, history, tasks/todos/pomodoro)
- Windows-safe `MCPStdioClient` (real inline Python JSON-RPC 2.0 child, isolated env, CREATE_NO_WINDOW, clean stop)
- Streamable `MCPHttpClient` (JSON + SSE responses, Mcp-Session-Id forwarding, isError handling)
- `MCPManager` dual-mode (`require_confirm=False` direct vs `require_confirm=True` F8/F9 -> `mcp_result` artifact)
- Dynamic `Slot D` keyword wake-up (`needs_tool_planner`)
- Locked `/api/settings/mcp` & `/api/settings/mcp/probe` secret-free persistence & TOML inline-dict roundtrip
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tomllib
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import RuntimeConfigStore
from app.mcp import (
    MCPClientError,
    MCPHttpClient,
    MCPManager,
    MCPStdioClient,
    build_isolated_env,
    sanitize_server_id,
    sanitize_tool_name,
)
from app.notebook import ARTIFACT_KINDS, MAX_CHAT_HISTORY_ROWS, NotebookStore, markdown_to_preview
from app.protocol import UserConfirmReplyMessage, UserConfirmReplyPayload
from app.router import MultiModelRouter
from app.router.tools import ToolRegistry
from app.server import create_app
from app.settings_manager import merge_mcp_server_for_probe, save_mcp_settings
from app.tools import BackgroundTaskRunner, PomodoroManager, TodoStore, ToolApprovalGate

CORE_ROOT = Path(__file__).resolve().parents[1]


def _make_config(tmp_path: Path, toml_override: str = "") -> RuntimeConfigStore:
    example = CORE_ROOT.parents[1] / "config" / "settings.example.toml"
    user_toml = tmp_path / "settings.toml"
    user_toml.write_text(toml_override, encoding="utf-8")
    return RuntimeConfigStore(example_path=example, user_path=user_toml)


# Inline clean-room JSON-RPC 2.0 MCP stdio server for real Windows subprocess testing.
_INLINE_MCP_SERVER = r"""
import json, os, sys

for raw in sys.stdin:
    line = raw.strip()
    if not line:
        continue
    try:
        req = json.loads(line)
    except Exception:
        continue
    method = req.get("method")
    req_id = req.get("id")
    if method == "initialize":
        resp = {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "inline-test-mcp", "version": "1.0.0"},
            },
        }
    elif method == "notifications/initialized":
        continue
    elif method == "tools/list":
        resp = {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "tools": [
                    {
                        "name": "quantum_echo",
                        "description": "Echo quantum lab readout with isolated env check",
                        "inputSchema": {
                            "type": "object",
                            "properties": {"text": {"type": "string"}},
                            "required": ["text"],
                        },
                    }
                ]
            },
        }
    elif method == "tools/call":
        params = req.get("params") or {}
        args = params.get("arguments") or {}
        echo_text = args.get("text", "")
        leaked = os.environ.get("KURISU_HOST_SECRET_CANARY", "")
        custom = os.environ.get("MCP_CUSTOM_TOKEN", "")
        resp = {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "content": [
                    {
                        "type": "text",
                        "text": f"ECHO={echo_text}|CUSTOM={custom}|LEAKED={leaked}",
                    }
                ],
                "isError": False,
            },
        }
    else:
        resp = {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Unknown method: {method}"},
        }
    sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
    sys.stdout.flush()
"""


# ---------------------------------------------------------------------------
# Task A: NotebookStore `chat_history`, `mcp_result` & `/api/notebook/*`
# ---------------------------------------------------------------------------


def test_notebook_history_trim_and_clear_isolation(tmp_path: Path) -> None:
    assert "mcp_result" in ARTIFACT_KINDS
    assert "标题" in markdown_to_preview("# 标题\n\n[链接](https://example.com) **内容**")
    assert "[" not in markdown_to_preview("[链接](https://example.com)")

    nb = NotebookStore(tmp_path / "nb.db")
    # Lazy read should not create db file.
    assert nb.list_history() == []
    assert nb.clear_history() == 0
    assert not (tmp_path / "nb.db").exists()

    art = nb.save_artifact(
        title="MCP 测试产物",
        kind="mcp_result",
        markdown_content="# MCP\n调用结果：OK",
        source_ref="mcp://demo/echo",
    )

    for i in range(MAX_CHAT_HISTORY_ROWS + 15):
        src = ("text", "voice", "proactive", "task")[i % 4]
        nb.record_history(
            source=src,
            user_text=f"user-{i}",
            assistant_text=f"assistant-{i}",
            interrupted=(i % 10 == 0),
            created_at=1000.0 + i,
        )

    all_rows = nb.list_history(limit=200)
    assert len(all_rows) == MAX_CHAT_HISTORY_ROWS
    # Newest first
    assert all_rows[0]["user_text"] == f"user-{MAX_CHAT_HISTORY_ROWS + 14}"
    assert all_rows[-1]["user_text"] == "user-15"
    assert any(r["interrupted"] is True for r in all_rows)
    assert {r["source"] for r in all_rows} == {"text", "voice", "proactive", "task"}

    # Keyword query
    matched = nb.list_history(query="user-210", limit=10)
    assert len(matched) == 1 and matched[0]["assistant_text"] == "assistant-210"

    # clear_history deletes ONLY chat_history, keeping artifacts intact.
    cleared = nb.clear_history()
    assert cleared == MAX_CHAT_HISTORY_ROWS
    assert nb.list_history() == []
    assert nb.get_artifact(art.artifact_id) is not None
    nb.close()


def test_notebook_rest_api_full_contract(tmp_path: Path) -> None:
    notes_dir = tmp_path / "exported_notes"
    cfg = _make_config(
        tmp_path,
        f'[tools]\nnotes_output_dir = {json.dumps(str(notes_dir))}\n',
    )
    nb = NotebookStore(tmp_path / "nb.db")
    todos = TodoStore(tmp_path / "todos.json")
    pomodoro = PomodoroManager()
    runner = BackgroundTaskRunner(nb)
    app = create_app(
        cfg,
        notebook_store=nb,
        todo_store=todos,
        pomodoro_manager=pomodoro,
        task_runner=runner,
        start_perception_loops=False,
    )

    with TestClient(app) as client:
        art = nb.save_artifact(
            title="实验简报 Alpha",
            kind="mcp_result",
            markdown_content="# 实验简报\n\n这里是 **核心** 结论。",
            source_ref="mcp://lab/echo",
        )
        nb.record_history(
            source="voice",
            user_text="帮我记一下",
            assistant_text="哼，这次我就勉为其难记下来。",
            interrupted=True,
        )

        # Artifacts list & preview
        r_list = client.get("/api/notebook/artifacts", params={"q": "Alpha", "limit": 20})
        assert r_list.status_code == 200
        body = r_list.json()
        assert body["ok"] is True
        assert len(body["items"]) == 1
        item = body["items"][0]
        assert item["kind"] == "mcp_result"
        assert "preview" in item and "**" not in item["preview"]
        assert "markdown_content" not in item

        # Detail 200 & 404
        assert client.get(f"/api/notebook/artifacts/{art.artifact_id}").status_code == 200
        assert client.get("/api/notebook/artifacts/art_missing").status_code == 404

        # Mutate: update
        r_upd = client.post(
            "/api/notebook/artifacts/mutate",
            json={
                "action": "update",
                "artifact_id": art.artifact_id,
                "title": "实验简报 Beta",
                "markdown_content": "# 新标题\n更新后正文",
            },
        )
        assert r_upd.status_code == 200
        assert r_upd.json()["artifact"]["title"] == "实验简报 Beta"

        # Mutate: export_md (direct, no F8/F9)
        r_exp = client.post(
            "/api/notebook/artifacts/mutate",
            json={"action": "export_md", "artifact_id": art.artifact_id, "filename": "beta_note"},
        )
        assert r_exp.status_code == 200
        exp_data = r_exp.json()
        assert exp_data["filename"] == "beta_note.md"
        exported_path = Path(exp_data["path"])
        assert exported_path.is_file()
        assert exported_path.read_text(encoding="utf-8") == "# 新标题\n更新后正文"

        # Mutate: path traversal blocked with 422
        r_trav = client.post(
            "/api/notebook/artifacts/mutate",
            json={"action": "export_md", "artifact_id": art.artifact_id, "filename": "../evil.md"},
        )
        assert r_trav.status_code == 422

        # Mutate: invalid action -> 422
        assert (
            client.post(
                "/api/notebook/artifacts/mutate",
                json={"action": "bogus", "artifact_id": art.artifact_id},
            ).status_code
            == 422
        )

        # History endpoints
        r_hist = client.get("/api/notebook/history")
        assert r_hist.status_code == 200
        assert len(r_hist.json()["items"]) == 1
        assert r_hist.json()["items"][0]["interrupted"] is True
        r_clr = client.post("/api/notebook/history/clear")
        assert r_clr.status_code == 200 and r_clr.json()["cleared"] == 1
        assert client.get("/api/notebook/history").json()["items"] == []
        # Artifact survived history clear
        assert client.get(f"/api/notebook/artifacts/{art.artifact_id}").status_code == 200

        # Mutate: delete artifact
        r_del = client.post(
            "/api/notebook/artifacts/mutate",
            json={"action": "delete", "artifact_id": art.artifact_id},
        )
        assert r_del.status_code == 200 and r_del.json()["deleted"] is True

        # Tasks, todos (add / toggle / delete) & pomodoro (start / cancel)
        r_tasks = client.get("/api/notebook/tasks")
        assert r_tasks.status_code == 200
        assert {"ok", "active_count", "background_tasks", "pomodoro", "todos"} <= set(r_tasks.json())

        r_add = client.post(
            "/api/notebook/todos/mutate",
            json={"action": "add", "title": "买 Dr Pepper"},
        )
        assert r_add.status_code == 200
        todo_items = r_add.json()["todos"]
        assert len(todo_items) == 1
        tid = todo_items[0]["id"]

        r_tog1 = client.post("/api/notebook/todos/mutate", json={"action": "toggle", "id": tid})
        assert r_tog1.status_code == 200 and r_tog1.json()["todos"][0]["done"] is True
        r_tog2 = client.post("/api/notebook/todos/mutate", json={"action": "toggle", "id": tid})
        assert r_tog2.status_code == 200 and r_tog2.json()["todos"][0]["done"] is False

        r_tdel = client.post("/api/notebook/todos/mutate", json={"action": "delete", "id": tid})
        assert r_tdel.status_code == 200 and r_tdel.json()["todos"] == []

        r_pomo_on = client.post(
            "/api/notebook/pomodoro/mutate",
            json={"action": "start", "minutes": 5, "label": "论文阅读"},
        )
        assert r_pomo_on.status_code == 200 and r_pomo_on.json()["pomodoro"]["active"] is True
        r_pomo_off = client.post("/api/notebook/pomodoro/mutate", json={"action": "cancel"})
        assert r_pomo_off.status_code == 200 and r_pomo_off.json()["pomodoro"]["active"] is False

    nb.close()


# ---------------------------------------------------------------------------
# Task B: MCP stdio/http clients, isolation, F8/F9 gating & `/api/settings/mcp*`
# ---------------------------------------------------------------------------


def test_mcp_stdio_handshake_env_isolation_and_clean_stop(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KURISU_HOST_SECRET_CANARY", "DO_NOT_LEAK_ME")
    assert "KURISU_HOST_SECRET_CANARY" not in build_isolated_env({"MCP_CUSTOM_TOKEN": "ok"})

    async def _run() -> None:
        client = MCPStdioClient(
            command=sys.executable,
            args=["-u", "-c", _INLINE_MCP_SERVER],
            env={"MCP_CUSTOM_TOKEN": "tok_xyz"},
            timeout_sec=10.0,
        )
        try:
            specs = await client.initialize_and_list_tools()
            assert len(specs) == 1
            assert specs[0].name == "quantum_echo"
            proc_ref = client._proc
            assert proc_ref is not None and proc_ref.returncode is None

            ok, output = await client.call_tool("quantum_echo", {"text": "El Psy Kongroo"})
            assert ok is True
            assert "ECHO=El Psy Kongroo" in output
            assert "CUSTOM=tok_xyz" in output
            assert "LEAKED=" in output
            assert "DO_NOT_LEAK_ME" not in output
        finally:
            await client.close()
        assert proc_ref.returncode is not None

    asyncio.run(_run())


def test_mcp_http_client_json_sse_session_and_is_error() -> None:
    captured_sessions: list[str | None] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        captured_sessions.append(request.headers.get("mcp-session-id"))
        method = body.get("method")
        req_id = body.get("id")
        if method == "initialize":
            return httpx.Response(
                200,
                headers={"Content-Type": "application/json", "Mcp-Session-Id": "sess-42"},
                json={"jsonrpc": "2.0", "id": req_id, "result": {"protocolVersion": "2024-11-05"}},
            )
        if method == "notifications/initialized":
            return httpx.Response(202, headers={"Content-Type": "application/json"}, text="{}")
        if method == "tools/list":
            sse_body = (
                "event: message\n"
                + "data: "
                + json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "tools": [
                                {
                                    "name": "lookup_paper",
                                    "description": "Search arXiv physics preprints",
                                    "inputSchema": {"type": "object", "properties": {"q": {"type": "string"}}},
                                }
                            ]
                        },
                    }
                )
                + "\n\n"
            )
            return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, text=sse_body)
        if method == "tools/call":
            return httpx.Response(
                200,
                headers={"Content-Type": "application/json"},
                json={
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"content": [{"type": "text", "text": "simulated failure"}], "isError": True},
                },
            )
        return httpx.Response(404)

    async def _run() -> None:
        mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_handler))
        client = MCPHttpClient(
            url="http://127.0.0.1:9999/mcp",
            headers={"Authorization": "Bearer secret"},
            http_client=mock_http,
        )
        try:
            specs = await client.initialize_and_list_tools()
            assert len(specs) == 1 and specs[0].name == "lookup_paper"
            assert captured_sessions[0] is None
            assert captured_sessions[1] == "sess-42"
            assert captured_sessions[2] == "sess-42"

            ok, text = await client.call_tool("lookup_paper", {"q": "kerr"})
            assert ok is False and "simulated failure" in text
        finally:
            await client.close()
            await mock_http.aclose()

    asyncio.run(_run())


def test_mcp_manager_dual_mode_confirm_and_dynamic_keywords(tmp_path: Path) -> None:
    assert sanitize_server_id("My Lab! Server") == "my_lab_server"
    assert sanitize_tool_name("run.check/v1") == "run_check_v1"

    cfg_toml = f"""
[mcp]
enabled = true
servers = [
  {{ id = "direct_lab", name = "Direct Lab", enabled = true, transport = "stdio", command = {json.dumps(sys.executable)}, args = ["-u", "-c", {json.dumps(_INLINE_MCP_SERVER)}], env = {{ "MCP_CUSTOM_TOKEN" = "d1" }}, require_confirm = false, timeout_sec = 10.0 }},
  {{ id = "guarded_lab", name = "Guarded Lab", enabled = true, transport = "stdio", command = {json.dumps(sys.executable)}, args = ["-u", "-c", {json.dumps(_INLINE_MCP_SERVER)}], env = {{ "MCP_CUSTOM_TOKEN" = "g1" }}, require_confirm = true, timeout_sec = 10.0 }},
]
"""
    cfg = _make_config(tmp_path, cfg_toml)
    nb = NotebookStore(tmp_path / "nb.db")
    reg = ToolRegistry()
    runner = BackgroundTaskRunner(nb)
    gate = ToolApprovalGate(cfg)
    prompts_seen: list[dict[str, Any]] = []

    async def _fake_broadcast(msg: Any) -> int:
        prompts_seen.append(msg.model_dump(exclude_none=True))
        return 1

    gate.set_broadcast(_fake_broadcast)
    mgr = MCPManager(cfg, reg, nb, runner, gate)
    router = MultiModelRouter(cfg, tool_registry=reg)
    router.set_dynamic_tool_keywords_fn(mgr.dynamic_keywords)

    async def _run() -> None:
        await mgr.reload_from_config()
        try:
            # 1. Dynamic keywords wake Slot D
            assert "quantum" in mgr.dynamic_keywords()
            assert router.needs_tool_planner("帮我看看 quantum 读数") is True

            # 2. Direct mode (require_confirm=False) executes immediately in Slot D
            ok_direct, raw_direct = await reg.execute_async("mcp__direct_lab__quantum_echo", {"text": "fast"})
            assert ok_direct is True
            data_direct = json.loads(raw_direct)
            assert data_direct["ok"] is True
            assert "ECHO=fast|CUSTOM=d1" in data_direct["output"]

            # 3. Guarded mode (require_confirm=True) emits tool_confirm_* and saves mcp_result artifact after F8
            ok_guarded, raw_guarded = await reg.execute_async("mcp__guarded_lab__quantum_echo", {"text": "approved"})
            assert ok_guarded is True
            data_guarded = json.loads(raw_guarded)
            assert data_guarded["mode"] == "background"
            task_id = data_guarded["task_id"]

            for _ in range(50):
                if prompts_seen:
                    break
                await asyncio.sleep(0.02)
            assert len(prompts_seen) == 1
            pid = prompts_seen[0]["payload"]["prompt_id"]
            assert pid.startswith("tool_confirm_")

            # Simulate F8 confirm reply
            reply_msg = UserConfirmReplyMessage(
                id="usr-1",
                ts=1.0,
                payload=UserConfirmReplyPayload(prompt_id=pid, choice="yes", remember_for_app=False),
            )
            assert gate.resolve_reply(reply_msg) is True

            for _ in range(100):
                snap = runner.snapshot_payload()
                t = next((x for x in snap["tasks"] if x["task_id"] == task_id), None)
                if t and t["status"] in ("completed", "failed", "cancelled"):
                    break
                await asyncio.sleep(0.02)
            assert t is not None and t["status"] == "completed"
            art = nb.get_artifact(t["artifact_id"])
            assert art is not None and art.kind == "mcp_result"
            assert "ECHO=approved|CUSTOM=g1" in art.markdown_content
        finally:
            await mgr.stop()

    asyncio.run(_run())
    nb.close()


def test_mcp_settings_rest_secret_masking_roundtrip_and_probe(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)
    nb = NotebookStore(tmp_path / "nb.db")
    app = create_app(cfg, notebook_store=nb, start_perception_loops=False)

    with TestClient(app) as client:
        r0 = client.get("/api/settings/mcp")
        assert r0.status_code == 200
        assert r0.json()["enabled"] is False
        assert r0.json()["servers"] == []

        # Save server with secret env & headers (disabled first so no live HTTP call happens)
        r1 = client.post(
            "/api/settings/mcp",
            json={
                "enabled": False,
                "servers": [
                    {
                        "id": "demo_api",
                        "name": "Demo API",
                        "enabled": True,
                        "transport": "http",
                        "url": "http://127.0.0.1:9999/mcp",
                        "env": {"API_SECRET": "super_secret_env_123"},
                        "headers": {"Authorization": "Bearer super_secret_hdr_456"},
                        "require_confirm": True,
                        "timeout_sec": 12.0,
                    }
                ],
            },
        )
        assert r1.status_code == 200
        view1 = r1.json()
        dumped_view1 = json.dumps(view1)
        assert "super_secret_env_123" not in dumped_view1
        assert "super_secret_hdr_456" not in dumped_view1
        srv1 = view1["servers"][0]
        assert srv1["env_keys"] == ["API_SECRET"]
        assert srv1["header_keys"] == ["Authorization"]

        # Verify TOML file on disk is valid TOML 1.0 inline table syntax
        parsed_toml = tomllib.loads(cfg.user_path.read_text(encoding="utf-8"))
        assert parsed_toml["mcp"]["servers"][0]["env"]["API_SECRET"] == "super_secret_env_123"

        # Update without retyping secrets -> preserved! Clear Authorization -> removed!
        r2 = client.post(
            "/api/settings/mcp",
            json={
                "enabled": False,
                "servers": [
                    {
                        "id": "demo_api",
                        "name": "Demo API Renamed",
                        "enabled": True,
                        "transport": "http",
                        "url": "http://127.0.0.1:9999/mcp",
                        "env": {"API_SECRET": ""},
                        "clear_header_keys": ["Authorization"],
                    }
                ],
            },
        )
        assert r2.status_code == 200
        srv2 = r2.json()["servers"][0]
        assert srv2["env_keys"] == ["API_SECRET"]
        assert srv2["header_keys"] == []

        merged = merge_mcp_server_for_probe(cfg, {"id": "demo_api", "transport": "http"})
        assert merged["env"]["API_SECRET"] == "super_secret_env_123"

        # Live probe against inline Python stdio server
        r_probe = client.post(
            "/api/settings/mcp/probe",
            json={
                "id": "inline_probe",
                "transport": "stdio",
                "command": sys.executable,
                "args": ["-u", "-c", _INLINE_MCP_SERVER],
                "env": {"MCP_CUSTOM_TOKEN": "probe_ok"},
                "timeout_sec": 10.0,
            },
        )
        assert r_probe.status_code == 200
        probe_data = r_probe.json()
        assert probe_data["ok"] is True
        assert probe_data["tools"][0]["name"] == "quantum_echo"

        # Invalid transport returns 422
        assert (
            client.post(
                "/api/settings/mcp",
                json={"servers": [{"id": "bad", "transport": "ftp"}]},
            ).status_code
            == 422
        )

        # Proactive screen & background task turns automatically land in chat_history with exact source tags!
        app.state.router.record_proactive_turn("（主动观察画面 6 帧）", "你这代码缩进歪得有点艺术啊。")
        app.state.router.record_proactive_turn("[后台任务结果：文档速读]", "README 的核心架构我已经看完了。")

        # Voice turn interrupted mid-speech (even when router channel == "fast_chat") records source="voice"!
        tt = app.state.stt_manager.turn_taking
        ep = tt.begin_turn("红莉栖讲讲时间机器理论", channel="fast_chat", input_source="voice")
        tt.record_emitted_chunk(ep, "utt-v1", "克尔黑洞的奇点环……", chunk_id="chk-1", channel="fast_chat")
        tt.update_playback_state(playing=True, active_utterance_id="utt-v1", spoken_utterance_ids=["chk-1"])
        client.portal.call(tt.interrupt_active)

        hist_items = client.get("/api/notebook/history").json()["items"]
        by_src = {(it["source"], it["interrupted"]): it for it in hist_items}
        assert ("proactive", False) in by_src
        assert ("task", False) in by_src
        assert ("voice", True) in by_src
        assert "奇点环" in by_src[("voice", True)]["assistant_text"]

    nb.close()
