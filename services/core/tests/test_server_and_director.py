"""End-to-end tests for FastAPI WebSocket gateway and mock_director CLI."""

from __future__ import annotations

import asyncio
import json
import socket
import sys
import threading
import time
from pathlib import Path

import uvicorn
import websockets
from fastapi.testclient import TestClient

from app.config import RuntimeConfigStore
from app.protocol import validate_raw_message
from app.server import create_app

CORE_ROOT = Path(__file__).resolve().parents[1]
if str(CORE_ROOT) not in sys.path:
    sys.path.insert(0, str(CORE_ROOT))

from scripts import mock_director  # noqa: E402

EXAMPLE_CONFIG = Path(__file__).resolve().parents[3] / "config" / "settings.example.toml"


def _make_store(tmp_path: Path) -> RuntimeConfigStore:
    return RuntimeConfigStore(example_path=EXAMPLE_CONFIG, user_path=tmp_path / "settings.toml")


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_ws_initial_sync_toggles_mock_handlers_and_invalid_frames(tmp_path: Path) -> None:
    app = create_app(_make_store(tmp_path))
    client = TestClient(app)

    health = client.get("/health").json()
    assert health["status"] == "ok"
    assert health["runtime"]["fps"] == 60
    assert health["config_source"] == "settings.example.toml"

    with client.websocket_connect("/ws") as ws:
        init_state = ws.receive_json()
        init_fps = ws.receive_json()
        validate_raw_message(init_state)
        validate_raw_message(init_fps)
        assert init_state["type"] == "assistant.state"
        assert init_state["payload"]["status"] == "idle"
        assert init_fps["type"] == "window.control"
        assert init_fps["payload"] == {"action": "set_fps", "fps": 60}

        # Invalid JSON and schema-violating frames must not crash or emit undocumented WS events.
        ws.send_text("{not-json")
        ws.send_json(
            {
                "type": "user.touch",
                "payload": {"area": "invalid_zone"},
            }
        )

        # Toggle FPS -> updates memory config and broadcasts window.control(set_fps=30)
        ws.send_json({"type": "system.toggle", "payload": {"target": "fps", "value": 30}})
        fps_update = ws.receive_json()
        validate_raw_message(fps_update)
        assert fps_update["type"] == "window.control"
        assert fps_update["payload"] == {"action": "set_fps", "fps": 30}

        # Toggle tts_mode and proactive_screen
        ws.send_json(
            {"type": "system.toggle", "payload": {"target": "tts_mode", "value": "fish_audio"}}
        )
        ws.send_json(
            {"type": "system.toggle", "payload": {"target": "proactive_screen", "value": True}}
        )

        # Touch mock response
        ws.send_json({"type": "user.touch", "payload": {"area": "head_pat"}})
        touch_reply = ws.receive_json()
        validate_raw_message(touch_reply)
        assert touch_reply["type"] == "assistant.perform"
        assert touch_reply["payload"]["expression"] == "soft"
        assert touch_reply["payload"]["motion"] == "Pleased"
        assert touch_reply["payload"]["mode"] == "bubble_only"

        # Chat mock response sequence: thinking -> perform -> idle
        ws.send_json({"type": "user.chat", "payload": {"text": "你好，红莉栖"}})
        chat_frames = [ws.receive_json(), ws.receive_json(), ws.receive_json()]
        for frame in chat_frames:
            validate_raw_message(frame)
        assert [f["type"] for f in chat_frames] == [
            "assistant.state",
            "assistant.perform",
            "assistant.state",
        ]
        assert chat_frames[0]["payload"]["status"] == "thinking"
        assert chat_frames[2]["payload"]["status"] == "idle"

        # Verify health & runtime config reflect toggles and invalid inbound count
        health_after = client.get("/health").json()
        assert health_after["invalid_inbound_count"] == 2
        assert health_after["runtime"] == {
            "fps": 30,
            "tts_mode": "fish_audio",
            "proactive_screen": True,
        }

    # Director broadcast rejects invalid expression/motion with HTTP 422
    bad_resp = client.post(
        "/api/director/broadcast",
        json={
            "type": "assistant.perform",
            "payload": {
                "utterance_id": "bad",
                "text_chunk": "oops",
                "expression": "nonexistent",
                "mode": "bubble_only",
            },
        },
    )
    assert bad_resp.status_code == 422
    assert bad_resp.json()["ok"] is False


def test_live_uvicorn_and_mock_director_roundtrip(tmp_path: Path) -> None:
    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
    ws_url = f"ws://127.0.0.1:{port}/ws"

    app = create_app(_make_store(tmp_path))
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    # Wait until server starts accepting connections.
    deadline = time.time() + 5.0
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    assert server.started, "Ephemeral uvicorn server failed to start"

    async def scenario() -> None:
        async with websockets.connect(ws_url) as ws:
            # Consume initial sync frames
            init1 = json.loads(await asyncio.wait_for(ws.recv(), timeout=3.0))
            init2 = json.loads(await asyncio.wait_for(ws.recv(), timeout=3.0))
            validate_raw_message(init1)
            validate_raw_message(init2)

            # 1. Streaming perform via mock_director helper
            msgs = mock_director.build_perform_messages(
                text="第一句。第二句！",
                expression="proud",
                motion="wink",
                stream=True,
                utterance_id="utt-e2e",
            )
            assert len(msgs) == 2
            for msg in msgs:
                res = await asyncio.to_thread(mock_director.broadcast_message, base_url, msg)
                assert res["ok"] is True
                assert res["clients_notified"] == 1

            c1 = json.loads(await asyncio.wait_for(ws.recv(), timeout=3.0))
            c2 = json.loads(await asyncio.wait_for(ws.recv(), timeout=3.0))
            validate_raw_message(c1)
            validate_raw_message(c2)
            assert c1["payload"]["text_chunk"] == "第一句。"
            assert c1["payload"]["expression"] == "proud"
            assert c1["payload"]["motion"] == "wink"
            assert c1["payload"]["is_final"] is False
            # Second chunk omitted expression/motion (no null keys!)
            assert "expression" not in c2["payload"]
            assert "motion" not in c2["payload"]
            assert c2["payload"]["text_chunk"] == "第二句！"
            assert c2["payload"]["is_final"] is True

            # 2. Confirm prompt -> frontend replies -> director waiter receives reply
            prompt_id = "p-e2e-1"
            wait_task = asyncio.create_task(
                asyncio.to_thread(mock_director.wait_for_confirm_reply, base_url, prompt_id, 5.0)
            )
            await asyncio.sleep(0.05)

            prompt_msg = mock_director.AssistantConfirmPromptMessage(
                payload=mock_director.AssistantConfirmPromptPayload(
                    prompt_id=prompt_id,
                    app_name="ELDEN RING",
                    text="要我陪你一起看吗？",
                    yes_label="[F8] 一起玩",
                    no_label="[F9] 先去休息",
                    timeout_sec=20,
                    default_choice="no",
                )
            )
            prompt_res = await asyncio.to_thread(mock_director.broadcast_message, base_url, prompt_msg)
            assert prompt_res["clients_notified"] == 1

            received_prompt = json.loads(await asyncio.wait_for(ws.recv(), timeout=3.0))
            validate_raw_message(received_prompt)
            assert received_prompt["type"] == "assistant.confirm_prompt"
            assert received_prompt["payload"]["prompt_id"] == prompt_id

            await ws.send(
                json.dumps(
                    {
                        "type": "user.confirm_reply",
                        "payload": {
                            "prompt_id": prompt_id,
                            "choice": "yes",
                            "remember_for_app": False,
                        },
                    }
                )
            )

            # Drain mock companion_game responses (state -> move_to_corner -> perform)
            for _ in range(3):
                frame = json.loads(await asyncio.wait_for(ws.recv(), timeout=3.0))
                validate_raw_message(frame)

            wait_result = await wait_task
            assert wait_result["found"] is True
            assert wait_result["reply"]["payload"] == {
                "prompt_id": prompt_id,
                "choice": "yes",
                "remember_for_app": False,
            }

            # 3. Window controls (set_fps, move_to_corner, hide_hibernate, restore_show)
            for action, fps in [
                ("set_fps", 30),
                ("move_to_corner", None),
                ("hide_hibernate", None),
                ("restore_show", None),
            ]:
                win_msg = mock_director.WindowControlMessage(
                    payload=mock_director.WindowControlPayload(action=action, fps=fps)
                )
                await asyncio.to_thread(mock_director.broadcast_message, base_url, win_msg)
                recv_win = json.loads(await asyncio.wait_for(ws.recv(), timeout=3.0))
                validate_raw_message(recv_win)
                assert recv_win["type"] == "window.control"
                assert recv_win["payload"]["action"] == action
                if fps is None:
                    assert "fps" not in recv_win["payload"]
                else:
                    assert recv_win["payload"]["fps"] == fps

    try:
        asyncio.run(scenario())
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)
