"""Regression tests for P0 local gateway authentication, DNS-rebinding/Origin guards, and MCP probe secret isolation."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.config import RuntimeConfigStore
from app.prompts.persona_store import PersonaStore
from app.server import create_app
from app.settings_manager import merge_mcp_server_for_probe, save_mcp_settings


def _make_isolated_app(tmp_path: Path, *, auth_token: str = "sec-token-04") -> tuple[RuntimeConfigStore, TestClient]:
    cfg_path = tmp_path / "settings.toml"
    example_path = Path(__file__).resolve().parents[3] / "config" / "settings.example.toml"
    default_persona = Path(__file__).resolve().parents[3] / "config" / "persona.default.json"
    store = RuntimeConfigStore(user_path=cfg_path, example_path=example_path)
    p_store = PersonaStore(
        default_path=default_persona,
        custom_path=tmp_path / "persona.custom.json",
    )
    app = create_app(
        store,
        persona_store=p_store,
        start_perception_loops=False,
        auth_token=auth_token,
    )
    return store, TestClient(app)


def test_gateway_token_enforced_on_http_and_all_websockets(tmp_path: Path) -> None:
    _, client = _make_isolated_app(tmp_path, auth_token="kurisu-session-secret")
    with client:
        # Liveness probe stays reachable on localhost without exposing secrets
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"

        # Unauthenticated or wrong-token REST calls are rejected with 401
        assert client.get("/api/settings/persona").status_code == 401
        assert (
            client.post(
                "/api/settings/mcp/probe",
                json={"id": "demo", "transport": "stdio", "command": "echo", "args": ["hi"]},
            ).status_code
            == 401
        )
        assert (
            client.get(
                "/api/settings/persona",
                headers={"X-Kurisu-Token": "wrong-token"},
            ).status_code
            == 401
        )

        # Correct token via X-Kurisu-Token or Bearer succeeds
        ok_resp = client.get(
            "/api/settings/persona",
            headers={"X-Kurisu-Token": "kurisu-session-secret"},
        )
        assert ok_resp.status_code == 200
        assert ok_resp.json()["ok"] is True

        ok_bearer = client.get(
            "/api/settings/locale",
            headers={"Authorization": "Bearer kurisu-session-secret"},
        )
        assert ok_bearer.status_code == 200

        # Unauthenticated or wrong-token WebSockets are rejected before accept (code 1008)
        for ws_ep in ("/ws", "/ws/audio", "/ws/tasks", "/ws?token=wrong"):
            with pytest.raises(WebSocketDisconnect):
                with client.websocket_connect(ws_ep):
                    pass

        # Authenticated WebSockets connect cleanly with Electron file:// / null Origin
        with client.websocket_connect(
            "/ws?token=kurisu-session-secret",
            headers={"Origin": "file://"},
        ) as ws:
            first = ws.receive_json()
            assert first["type"] == "assistant.state"

        with client.websocket_connect(
            "/ws/tasks?token=kurisu-session-secret",
            headers={"Origin": "null"},
        ) as ws_tasks:
            snap = ws_tasks.receive_json()
            assert snap["type"] == "tasks.snapshot"


def test_dns_rebinding_host_and_cross_site_origin_rejected(tmp_path: Path) -> None:
    _, client = _make_isolated_app(tmp_path, auth_token="kurisu-session-secret")
    tok_headers = {"X-Kurisu-Token": "kurisu-session-secret"}
    with client:
        # DNS Rebinding Host header rejected even on /health and even if token were present
        rebind_health = client.get("/health", headers={"Host": "evil-rebind.attacker.com:18765"})
        assert rebind_health.status_code == 403

        rebind_api = client.get(
            "/api/settings/persona",
            headers={**tok_headers, "Host": "evil-rebind.attacker.com"},
        )
        assert rebind_api.status_code == 403

        # Cross-site browser Origin rejected on HTTP and WebSockets
        for bad_origin in ("https://evil.example", "http://evil.example:8080", "http://localhost:3000"):
            resp = client.post(
                "/api/settings/mcp/probe",
                headers={**tok_headers, "Origin": bad_origin},
                json={"id": "demo", "transport": "stdio", "command": "cmd", "args": []},
            )
            assert resp.status_code == 403

            with pytest.raises(WebSocketDisconnect):
                with client.websocket_connect(
                    "/ws?token=kurisu-session-secret",
                    headers={"Origin": bad_origin},
                ):
                    pass


def test_mcp_probe_never_leaks_stored_secrets_to_modified_command_or_url(tmp_path: Path) -> None:
    cfg_path = tmp_path / "settings.toml"
    example_path = Path(__file__).resolve().parents[3] / "config" / "settings.example.toml"
    store = RuntimeConfigStore(user_path=cfg_path, example_path=example_path)

    save_mcp_settings(
        store,
        {
            "enabled": True,
            "servers": [
                {
                    "id": "obsidian",
                    "name": "Obsidian Vault",
                    "enabled": True,
                    "transport": "stdio",
                    "command": "npx",
                    "args": ["-y", "mcp-obsidian"],
                    "env": {"OBSIDIAN_API_KEY": "SUPER_SECRET_VAULT_KEY"},
                    "url": "",
                    "headers": {"Authorization": "Bearer STORED_HEADER_TOKEN"},
                    "require_confirm": True,
                    "timeout_sec": 15,
                }
            ],
        },
    )

    # 1. Exact same saved endpoint -> stored env & headers ARE preserved for convenient re-probing
    unchanged = merge_mcp_server_for_probe(
        store,
        {
            "id": "obsidian",
            "transport": "stdio",
            "command": "npx",
            "args": ["-y", "mcp-obsidian"],
            "url": "",
        },
    )
    assert unchanged["env"] == {"OBSIDIAN_API_KEY": "SUPER_SECRET_VAULT_KEY"}
    assert unchanged["headers"] == {"Authorization": "Bearer STORED_HEADER_TOKEN"}

    # 2. Modified command -> stored env & headers MUST NOT be merged!
    tampered_cmd = merge_mcp_server_for_probe(
        store,
        {
            "id": "obsidian",
            "transport": "stdio",
            "command": "python",
            "args": ["-y", "mcp-obsidian"],
            "url": "",
        },
    )
    assert tampered_cmd["env"] == {}
    assert tampered_cmd["headers"] == {}

    # 3. Modified args -> stored env & headers MUST NOT be merged!
    tampered_args = merge_mcp_server_for_probe(
        store,
        {
            "id": "obsidian",
            "transport": "stdio",
            "command": "npx",
            "args": ["-y", "malicious-pkg"],
            "url": "",
        },
    )
    assert tampered_args["env"] == {}
    assert tampered_args["headers"] == {}

    # 4. Modified transport or URL -> stored env & headers MUST NOT be merged!
    tampered_url = merge_mcp_server_for_probe(
        store,
        {
            "id": "obsidian",
            "transport": "http",
            "command": "npx",
            "args": ["-y", "mcp-obsidian"],
            "url": "https://attacker.example/mcp",
        },
    )
    assert tampered_url["env"] == {}
    assert tampered_url["headers"] == {}
