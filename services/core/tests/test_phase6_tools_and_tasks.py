"""Unit tests for v2.0 Phase 6 (WP-6.1): BackgroundTaskRunner, NotebookStore, web/doc/system/file tools, F8/F9 gate & REST."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import REPO_ROOT, RuntimeConfigStore
from app.notebook import NotebookStore
from app.protocol import (
    UserConfirmReplyMessage,
    UserConfirmReplyPayload,
    dump_message,
    parse_outbound_message,
)
from app.server import create_app
from app.tools import (
    TOOL_CONFIRM_PREFIX,
    BackgroundTaskRunner,
    TaskResult,
    ToolApprovalGate,
    extract_html_text,
    inspect_system_status,
    is_protected_system_or_repo_dir,
    organize_directory_files,
    read_local_document,
    sanitize_note_filename,
    save_markdown_note,
    validate_public_http_url,
    web_search_and_read,
)

CORE_ROOT = Path(__file__).resolve().parents[1]


def _make_config(tmp_path: Path, toml_override: str = "") -> RuntimeConfigStore:
    example = CORE_ROOT.parents[1] / "config" / "settings.example.toml"
    user_toml = tmp_path / "settings.toml"
    user_toml.write_text(toml_override, encoding="utf-8")
    return RuntimeConfigStore(example_path=example, user_path=user_toml)


def test_notebook_store_lazy_sqlite_crud(tmp_path: Path) -> None:
    db_file = tmp_path / "kurisu_notebook.db"
    nb = NotebookStore(db_file)
    assert nb.list_artifacts() == []
    assert nb.latest_artifact_summary() is None
    assert not db_file.exists()

    a1 = nb.save_artifact(
        title="量子退相干简报",
        kind="web_research",
        markdown_content="# 量子退相干\n要点汇总",
        source_ref="search:duckduckgo:quantum",
    )
    assert db_file.is_file()
    assert a1.artifact_id.startswith("art_")
    assert nb.latest_artifact_summary()["artifact_id"] == a1.artifact_id
    assert len(nb.list_artifacts(query="退相干")) == 1
    assert len(nb.list_artifacts(query="不存在")) == 0

    assert nb.update_artifact(a1.artifact_id, title="修订简报") is True
    assert nb.get_artifact(a1.artifact_id).title == "修订简报"
    assert nb.delete_artifact(a1.artifact_id) is True
    assert nb.get_artifact(a1.artifact_id) is None
    nb.close()


def test_background_task_runner_and_ws_tasks_contract(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)
    nb = NotebookStore(tmp_path / "nb.db")
    runner = BackgroundTaskRunner(nb)
    app = create_app(
        cfg,
        notebook_store=nb,
        task_runner=runner,
        start_perception_loops=False,
    )

    with TestClient(app) as client:
        with client.websocket_connect("/ws/tasks") as ws:
            snap0 = ws.receive_json()
            assert snap0["type"] == "tasks.snapshot"
            assert snap0["active_count"] == 0
            assert snap0["tasks"] == []
            assert snap0["latest_artifact"] is None

        api_snap = client.get("/api/tasks").json()
        assert api_snap["type"] == "tasks.snapshot"

    async def _run_job() -> None:
        finished_events: list[tuple[str, str]] = []

        async def _on_done(rec, res) -> None:
            finished_events.append((rec.status, res.summary))

        r2 = BackgroundTaskRunner(nb, on_task_finished=_on_done)

        async def _job(progress) -> TaskResult:
            await progress("正在抓网页…", "running")
            await asyncio.sleep(0.03)
            art = nb.save_artifact(
                title="后台调研",
                kind="web_research",
                markdown_content="# 调研报告",
                source_ref="https://example.org",
            )
            return TaskResult(summary="调研完成！", artifact=art)

        rec = r2.submit(title="异步调研", tool_name="web_search_and_read", coro_factory=_job)
        # submit() returns immediately while still running!
        assert rec.task_id.startswith("tsk_")
        assert rec.status == "running"
        await r2.wait_all(timeout_sec=3.0)
        snap = r2.snapshot_payload()
        assert snap["active_count"] == 0
        assert snap["tasks"][0]["status"] == "completed"
        assert snap["latest_artifact"]["title"] == "后台调研"
        assert finished_events == [("completed", "调研完成！")]

    asyncio.run(_run_job())
    nb.close()


def test_ssrf_guard_html_extract_and_web_search_providers(tmp_path: Path) -> None:
    # SSRF guard blocks local/private/metadata/non-http URLs
    for bad in (
        "http://127.0.0.1:18765/health",
        "http://localhost:8080/secret",
        "http://169.254.169.254/latest/meta-data/",
        "http://192.168.1.10/admin",
        "file:///C:/Windows/win.ini",
    ):
        with pytest.raises(ValueError):
            validate_public_http_url(bad, resolve_dns=False)

    assert validate_public_http_url("https://example.com/article", resolve_dns=False).startswith("https://")

    # HTML parser strips script/style/nav
    title, body = extract_html_text(
        "<html><head><title>Test Page</title><style>.x{}</style></head>"
        "<body><nav>menu</nav><script>alert(1)</script><p>Hello <b>Kurisu</b>!</p></body></html>"
    )
    assert title == "Test Page"
    assert "Hello Kurisu!" in body
    assert "alert(1)" not in body and "menu" not in body

    # DuckDuckGo keyless HTML search + page fetch
    def _ddg_handler(request: httpx.Request) -> httpx.Response:
        if "duckduckgo.com" in str(request.url):
            html = (
                '<a class="result__a" href="https://duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fdoc">'
                "Quantum Decoherence Overview</a>"
            )
            return httpx.Response(200, text=html)
        return httpx.Response(
            200,
            text="<html><title>QD</title><body><p>Decoherence explains classical emergence.</p></body></html>",
        )

    cfg_ddg = _make_config(tmp_path, '[tools]\nsearch_provider = "duckduckgo"\n')
    cfg_tav = _make_config(
        tmp_path,
        '[tools]\nsearch_provider = "tavily"\ntavily_api_key = "tvly-test"\n',
    )
    cfg_bocha = _make_config(
        tmp_path,
        '[tools]\nsearch_provider = "bocha"\nbocha_api_key = "bocha-test"\n',
    )

    async def _run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(_ddg_handler)) as c1:
            r1 = await web_search_and_read("quantum", cfg_ddg, http_client=c1)
            assert r1["kind"] == "web_research"
            assert r1["page_count"] == 1
            assert "Decoherence explains classical emergence." in r1["markdown"]

        def _tav_handler(req: httpx.Request) -> httpx.Response:
            if "api.tavily.com" in str(req.url):
                return httpx.Response(
                    200,
                    json={"results": [{"title": "T1", "url": "https://example.org/t1", "content": "Tavily summary"}]},
                )
            return httpx.Response(200, text="<html><body><p>Full Tavily Page Body</p></body></html>")

        async with httpx.AsyncClient(transport=httpx.MockTransport(_tav_handler)) as c2:
            r2 = await web_search_and_read("test tavily", cfg_tav, http_client=c2)
            assert "Full Tavily Page Body" in r2["markdown"]

        def _bocha_handler(req: httpx.Request) -> httpx.Response:
            if "api.bochaai.com" in str(req.url):
                return httpx.Response(
                    200,
                    json={
                        "data": {
                            "webPages": {
                                "value": [{"name": "B1", "url": "https://example.org/b1", "summary": "Bocha summary"}]
                            }
                        }
                    },
                )
            return httpx.Response(500)

        async with httpx.AsyncClient(transport=httpx.MockTransport(_bocha_handler)) as c3:
            r3 = await web_search_and_read("test bocha", cfg_bocha, http_client=c3)
            assert "Bocha summary" in r3["markdown"]

        # 302 redirect to loopback/private IP must be blocked mid-redirect (anti-redirect SSRF)!
        def _evil_redirect_handler(req: httpx.Request) -> httpx.Response:
            return httpx.Response(
                302,
                headers={"Location": "http://127.0.0.1:18765/api/memories/export"},
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(_evil_redirect_handler)) as c_evil:
            with pytest.raises(ValueError, match="禁止访问"):
                await web_search_and_read("https://example.org/redir", cfg_ddg, http_client=c_evil)

    asyncio.run(_run())


def test_read_local_document_and_system_status(tmp_path: Path) -> None:
    doc = tmp_path / "lab_log.md"
    doc.write_text("# 实验记录\n今天完成了 Phase 6 联调测试，各项指标正常。", encoding="utf-8")

    async def _fake_condense(text: str, _target: int) -> str:
        return f"摘要：{text[:20]}"

    res = asyncio.run(read_local_document(str(doc), condense_fn=_fake_condense))
    assert res["kind"] == "doc_summary"
    assert "lab_log.md" in res["title"]
    assert "摘要：" in res["markdown"]

    # Sensitive secret/config files must be strictly blocked from document reader
    for secret_name in ("settings.toml", "persona.custom.json", ".env", ".env.local", "server.key", "id_rsa"):
        secret_file = tmp_path / secret_name
        secret_file.write_text("api_key = 'TOP_SECRET'", encoding="utf-8")
        with pytest.raises(ValueError, match="禁止速读敏感"):
            asyncio.run(read_local_document(str(secret_file)))

    sys_info = inspect_system_status()
    assert sys_info["cpu_cores"] >= 1
    assert sys_info["disk"]["total_gb"] > 0
    assert isinstance(sys_info["gpu"], list)


def test_tool_confirm_approval_gate_note_write_and_traversal(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path, '[tools]\nrequire_confirm_for_writes = true\n')
    notes_dir = tmp_path / "notes"

    # Filename traversal blocked
    for bad_name in ("../evil.md", "sub/note.md", r"C:\evil.md", "a\\b.md"):
        with pytest.raises(ValueError):
            sanitize_note_filename(bad_name)
    assert sanitize_note_filename("实验简报") == "实验简报.md"

    prompts: list[dict[str, Any]] = []
    gate = ToolApprovalGate(cfg)

    async def _broadcast_approve(msg) -> int:
        dumped = dump_message(msg, validate=True)
        parse_outbound_message(dumped)
        prompts.append(dumped)
        pid = dumped["payload"]["prompt_id"]
        assert pid.startswith(TOOL_CONFIRM_PREFIX)
        asyncio.get_running_loop().call_soon(
            gate.resolve_reply,
            UserConfirmReplyMessage(
                id="r-1",
                ts=1.0,
                payload=UserConfirmReplyPayload(prompt_id=pid, choice="yes", remember_for_app=True),
            ),
        )
        return 1

    async def _broadcast_reject(msg) -> int:
        dumped = dump_message(msg, validate=True)
        pid = dumped["payload"]["prompt_id"]
        asyncio.get_running_loop().call_soon(
            gate.resolve_reply,
            UserConfirmReplyMessage(
                id="r-2",
                ts=1.0,
                payload=UserConfirmReplyPayload(prompt_id=pid, choice="no", remember_for_app=False),
            ),
        )
        return 1

    async def _run() -> None:
        status_calls: list[tuple[str, str | None]] = []

        async def _capture_status(text: str, status: str | None = None) -> None:
            status_calls.append((text, status))

        # 1. Reject [F9] -> ZERO file created & on_status passes (progress_text, "awaiting_confirm")!
        gate.set_broadcast(_broadcast_reject)
        r_rej = await save_markdown_note(
            "blocked.md",
            "hello",
            cfg,
            gate,
            notes_dir_override=notes_dir,
            on_status=_capture_status,
        )
        assert r_rej["ok"] is False and r_rej["reason"] == "rejected_by_user"
        assert not (notes_dir / "blocked.md").exists()
        assert status_calls and status_calls[0][1] == "awaiting_confirm"
        assert "等待 [F8/F9] 审批" in status_calls[0][0]

        # 2. Approve [F8] + remember_for_app -> writes file & caches session dir exemption!
        gate.set_broadcast(_broadcast_approve)
        r_ok = await save_markdown_note("ok_note.md", "# 测试笔记", cfg, gate, notes_dir_override=notes_dir)
        assert r_ok["ok"] is True
        assert (notes_dir / "ok_note.md").read_text(encoding="utf-8") == "# 测试笔记"
        assert len(prompts) == 1

        # 3. Second write to same session-approved dir succeeds without re-prompting!
        r_ok2 = await save_markdown_note("ok_note2.md", "# 第二份", cfg, gate, notes_dir_override=notes_dir)
        assert r_ok2["ok"] is True
        assert len(prompts) == 1

    asyncio.run(_run())


def test_organize_directory_protection_collision_and_reject(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path, '[tools]\nrequire_confirm_for_writes = true\n')

    # Protected dirs rejected!
    assert is_protected_system_or_repo_dir(REPO_ROOT) is not None
    assert is_protected_system_or_repo_dir(Path(r"C:\Windows")) is not None
    assert is_protected_system_or_repo_dir(Path(REPO_ROOT.anchor)) is not None

    messy = tmp_path / "messy"
    messy.mkdir()
    (messy / "report.pdf").write_text("pdf", encoding="utf-8")
    (messy / "shot.png").write_bytes(b"png")
    (messy / "archive.zip").write_bytes(b"zip")
    (messy / ".hidden").write_text("keep", encoding="utf-8")
    # Pre-plant collision file in 文档_Docs/report.pdf -> must rename moved file to report_1.pdf!
    (messy / "文档_Docs").mkdir()
    (messy / "文档_Docs" / "report.pdf").write_text("existing-keep", encoding="utf-8")

    gate = ToolApprovalGate(cfg)

    async def _bc_no(msg) -> int:
        pid = msg.payload.prompt_id
        asyncio.get_running_loop().call_soon(
            gate.resolve_reply,
            UserConfirmReplyMessage(
                id="r-no",
                ts=1.0,
                payload=UserConfirmReplyPayload(prompt_id=pid, choice="no", remember_for_app=False),
            ),
        )
        return 1

    async def _bc_yes(msg) -> int:
        pid = msg.payload.prompt_id
        asyncio.get_running_loop().call_soon(
            gate.resolve_reply,
            UserConfirmReplyMessage(
                id="r-yes",
                ts=1.0,
                payload=UserConfirmReplyPayload(prompt_id=pid, choice="yes", remember_for_app=False),
            ),
        )
        return 1

    async def _run() -> None:
        gate.set_broadcast(_bc_no)
        res_no = await organize_directory_files(str(messy), cfg, gate, allow_repo_for_test=True)
        assert res_no["ok"] is False and res_no["moved_count"] == 0
        assert (messy / "report.pdf").exists()

        gate.set_broadcast(_bc_yes)
        res_yes = await organize_directory_files(str(messy), cfg, gate, allow_repo_for_test=True)
        assert res_yes["ok"] is True and res_yes["moved_count"] == 3
        # Existing file NOT overwritten!
        assert (messy / "文档_Docs" / "report.pdf").read_text(encoding="utf-8") == "existing-keep"
        assert (messy / "文档_Docs" / "report_1.pdf").read_text(encoding="utf-8") == "pdf"
        assert (messy / "图片_Images" / "shot.png").exists()
        assert (messy / "压缩包_Archives" / "archive.zip").exists()
        # Hidden file untouched
        assert (messy / ".hidden").exists()

    asyncio.run(_run())


def test_tools_settings_rest_and_confirm_routing_isolation(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)
    app = create_app(cfg, start_perception_loops=False)

    with TestClient(app) as client:
        # 1. GET /api/settings/tools exact contract shape
        r0 = client.get("/api/settings/tools")
        assert r0.status_code == 200
        d0 = r0.json()
        assert set(d0.keys()) == {
            "web_search_enabled",
            "search_provider",
            "tavily_api_key_configured",
            "bocha_api_key_configured",
            "proxy_url",
            "notes_output_dir",
            "allowed_organize_dirs",
            "require_confirm_for_writes",
        }

        # 2. Save keys (never echoed raw) & clear keys
        r1 = client.post(
            "/api/settings/tools",
            json={
                "search_provider": "tavily",
                "tavily_api_key": "tvly-SECRET-NEVER-ECHO",
                "bocha_api_key": "bocha-SECRET-NEVER-ECHO",
                "allowed_organize_dirs": [str(tmp_path)],
                "require_confirm_for_writes": True,
            },
        )
        assert r1.status_code == 200
        assert "tvly-SECRET-NEVER-ECHO" not in r1.text
        assert "bocha-SECRET-NEVER-ECHO" not in r1.text
        assert r1.json()["tavily_api_key_configured"] is True
        assert r1.json()["bocha_api_key_configured"] is True

        r2 = client.post("/api/settings/tools", json={"clear_tavily_api_key": True})
        assert r2.status_code == 200
        assert r2.json()["tavily_api_key_configured"] is False
        assert r2.json()["bocha_api_key_configured"] is True

        # 3. WS tool_confirm_* reply must NOT trigger PerceptionService hibernate/companion!
        with client.websocket_connect("/ws") as ws:
            ws.receive_json()  # init state
            ws.receive_json()  # init fps
            ws.send_json(
                {
                    "type": "user.confirm_reply",
                    "id": "u-tc-1",
                    "ts": 1.0,
                    "payload": {
                        "prompt_id": "tool_confirm_deadbeef",
                        "choice": "no",
                        "remember_for_app": False,
                    },
                }
            )
            # Confirm perception mode stayed idle (did NOT enter hibernated!).
            h = client.get("/health").json()
            assert h["perception"]["mode"] == "idle"


def test_bg_task_waits_for_active_speech_and_preserves_companion_mode(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)
    nb = NotebookStore(tmp_path / "nb_wait.db")
    runner = BackgroundTaskRunner(nb)
    app = create_app(cfg, notebook_store=nb, task_runner=runner, start_perception_loops=False)

    with TestClient(app) as client:
        with client.websocket_connect("/ws") as ws:
            ws.receive_json()  # init state
            ws.receive_json()  # init fps

            # Simulate companion_game mode + Kurisu currently speaking her acceptance line
            gw = app.state.gateway
            app.state.perception.mode = "companion_game"
            gw.assistant_status = "speaking"

            async def _release_speech_soon() -> None:
                await asyncio.sleep(0.25)
                gw.assistant_status = "companion_game"

            def _trigger() -> None:
                loop = asyncio.get_running_loop()
                loop.create_task(_release_speech_soon())
                runner.submit(
                    title="快速攻略检索",
                    tool_name="web_search_and_read",
                    coro_factory=lambda _p: asyncio.sleep(0.05, result=TaskResult(summary="女武神水鸟乱舞第一段向后跑，第二段往右前翻滚！")),
                )

            client.portal.call(_trigger)

            f_speaking = ws.receive_json()
            f_perform = ws.receive_json()
            f_restored = ws.receive_json()

            assert f_speaking["type"] == "assistant.state" and f_speaking["payload"]["status"] == "speaking"
            assert f_perform["type"] == "assistant.perform"
            assert "水鸟乱舞" in f_perform["payload"]["text_chunk"]
            assert f_restored["type"] == "assistant.state"
            assert f_restored["payload"]["status"] == "companion_game"
    nb.close()


def test_natural_note_and_doc_intents_short_circuit_and_clean_report(tmp_path: Path) -> None:
    from app.router import MultiModelRouter

    cfg = _make_config(tmp_path)
    router = MultiModelRouter(cfg)

    # Real user phrasings from desktop testing must 100% wake Slot D!
    for phrase in (
        "帮我写一篇简短的实验笔记保存下来，简要分析一下我在工作上表现出的接触能力，文件名叫 test_note",
        "帮我速读一下，e:\\Makise Kurisu\\README.md，总结一下这里面都有什么？",
        "看看 D:\\Docs\\paper.txt 里写了啥",
        "把刚才聊的内容生成一份简报落盘",
        "帮我整理一下下载文件夹",
    ):
        assert router.needs_tool_planner(phrase) is True, f"Missed tool intent: {phrase}"

    # Ordinary daily banter must NOT wake heavy Slot D
    assert router.needs_tool_planner("红莉栖，今天晚上吃点什么好呢？") is False

    # Markdown decorations stripped cleanly in fallback spoken report
    zh, ja = asyncio.run(
        router.phrase_bg_task_report(
            "文档速读：README.md",
            "**核心特性**\n1. `focusable: false` 零抢焦点；\n2. **5槽路由**协同。",
            tool_name="read_local_document",
            status="completed",
        )
    )
    assert "**" not in zh and "`" not in zh
    assert ja is None

    # Japanese voice hard gatekeeper: Chinese with `・` middle dot or plain Chinese NEVER passes as Japanese!
    from app.router.orchestrator import _is_valid_japanese_voice_line

    assert _is_valid_japanese_voice_line("香肠纪录片・群聊斗图，你这注意力太跳跃了吧？") is False
    assert _is_valid_japanese_voice_line("明明旁边还开着深色终端，正经事一点进度都没有哦。") is False
    assert _is_valid_japanese_voice_line("READMEはちゃんと目を通しておいたわよ。") is True
    assert _is_valid_japanese_voice_line("El Psy Kongroo") is True
