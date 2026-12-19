"""FastAPI local WebSocket core gateway for Kurisu 04 (Phase 1 WP-1.2)."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

from fastapi import Body, FastAPI, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse

from app.config import RuntimeConfigStore
from app.memory import FourLayerMemoryEngine
from app.mock_handlers import (
    build_confirm_reply_responses,
    build_touch_responses,
)
from app.prompts.persona_store import DEFAULT_PERSONA_STORE, PersonaStore
from app.router import MultiModelRouter
from app.stt import DisabledSTTProvider, STTProvider
from app.tts import TTSService
from app.settings_manager import (
    fetch_available_models,
    get_audio_settings_view,
    get_llm_settings_view,
    probe_audio_tts,
    probe_llm_endpoint,
    save_audio_settings,
    save_llm_settings,
)
from app.protocol import (
    AssistantPerformMessage,
    AssistantPerformPayload,
    AssistantStateMessage,
    AssistantStatePayload,
    OutboundMessage,
    ProtocolValidationError,
    SystemToggleMessage,
    UserChatMessage,
    UserConfirmReplyMessage,
    UserTouchMessage,
    WindowControlMessage,
    WindowControlPayload,
    dump_message,
    parse_inbound_message,
    parse_outbound_message,
    serialize_outbound,
)

logger = logging.getLogger("kurisu04.core")


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


@dataclass
class GatewayState:
    config: RuntimeConfigStore
    router: MultiModelRouter
    memory: FourLayerMemoryEngine | None = None
    tts: TTSService | None = None
    stt: STTProvider = field(default_factory=DisabledSTTProvider)
    connections: set[WebSocket] = field(default_factory=set)
    assistant_status: str = "idle"
    invalid_inbound_count: int = 0
    recent_events: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=100))
    confirm_replies: dict[str, dict[str, Any]] = field(default_factory=dict)
    confirm_waiters: dict[str, asyncio.Event] = field(default_factory=dict)
    _send_lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    async def send_to_client(self, ws: WebSocket, message: OutboundMessage) -> None:
        raw = serialize_outbound(message, validate=True)
        if isinstance(message, AssistantStateMessage):
            self.assistant_status = message.payload.status
        await ws.send_text(raw)

    async def broadcast(self, message: OutboundMessage) -> int:
        raw = serialize_outbound(message, validate=True)
        if isinstance(message, AssistantStateMessage):
            self.assistant_status = message.payload.status

        stale: list[WebSocket] = []
        sent = 0
        async with self._send_lock:
            targets = list(self.connections)
        for ws in targets:
            try:
                await ws.send_text(raw)
                sent += 1
            except Exception as exc:  # pragma: no cover - defensive cleanup
                logger.warning("Failed to send WS frame to client: %s", exc)
                stale.append(ws)
        if stale:
            async with self._send_lock:
                for ws in stale:
                    self.connections.discard(ws)
        return sent

    def record_confirm_reply(self, msg: UserConfirmReplyMessage) -> None:
        prompt_id = msg.payload.prompt_id
        dumped = dump_message(msg, validate=False)
        # Keep bounded memory footprint
        if len(self.confirm_replies) >= 100 and prompt_id not in self.confirm_replies:
            oldest_key = next(iter(self.confirm_replies))
            self.confirm_replies.pop(oldest_key, None)
            self.confirm_waiters.pop(oldest_key, None)
        self.confirm_replies[prompt_id] = dumped
        event = self.confirm_waiters.get(prompt_id)
        if event is not None:
            event.set()

    def get_or_create_waiter(self, prompt_id: str) -> asyncio.Event:
        event = self.confirm_waiters.get(prompt_id)
        if event is None:
            event = asyncio.Event()
            self.confirm_waiters[prompt_id] = event
        return event


def create_app(
    config_store: RuntimeConfigStore | None = None,
    *,
    router: MultiModelRouter | None = None,
    memory_engine: FourLayerMemoryEngine | None = None,
    persona_store: PersonaStore | None = None,
    tts_service: TTSService | None = None,
    stt_provider: STTProvider | None = None,
) -> FastAPI:
    store = config_store if config_store is not None else RuntimeConfigStore()
    active_persona = persona_store if persona_store is not None else DEFAULT_PERSONA_STORE
    active_tts = (
        tts_service
        if tts_service is not None
        else (router.tts_service if router is not None else TTSService(store))
    )
    active_stt: STTProvider = stt_provider if stt_provider is not None else DisabledSTTProvider()
    active_memory: FourLayerMemoryEngine | None = memory_engine
    owns_memory = False
    if active_memory is None and router is None:
        active_memory = FourLayerMemoryEngine(store)
        owns_memory = True

    active_router = (
        router
        if router is not None
        else MultiModelRouter(
            store,
            memory_provider=active_memory,
            persona_store=active_persona,
            tts_service=active_tts,
        )
    )
    if active_memory is not None and router is not None and memory_engine is not None:
        active_router.set_memory_provider(active_memory)

    state = GatewayState(
        config=store,
        router=active_router,
        memory=active_memory,
        tts=active_tts,
        stt=active_stt,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if active_memory is not None:
            await active_memory.start()
        try:
            yield
        finally:
            if active_memory is not None and owns_memory:
                await active_memory.stop()

    app = FastAPI(title="Kurisu 04 Local Core Gateway", version="0.1.0", lifespan=lifespan)
    app.state.gateway = state
    app.state.config = store
    app.state.router = active_router
    app.state.memory = active_memory
    app.state.tts = active_tts
    app.state.stt = active_stt

    ws_path = store.ws_path

    @app.get("/health")
    async def health() -> dict[str, Any]:
        snap = state.config.snapshot()
        return {
            "status": "ok",
            "connected_clients": len(state.connections),
            "assistant_status": state.assistant_status,
            "invalid_inbound_count": state.invalid_inbound_count,
            "config_source": snap["config_source"],
            "llm_configured": state.config.has_any_api_key(),
            "memory": state.memory.stats() if state.memory is not None else None,
            "tts": state.tts.health_status() if state.tts is not None else None,
            "stt": state.stt.health_status(),
            "runtime": snap["runtime"],
            "ws_path": ws_path,
        }

    @app.get("/api/config")
    async def get_config() -> dict[str, Any]:
        return state.config.snapshot()

    @app.post("/api/config/reload")
    async def reload_config() -> dict[str, Any]:
        snap = state.config.reload()
        active_persona.reload()
        if state.memory is not None:
            await state.memory.refresh_from_config()
        return {"ok": True, "config": snap}

    @app.get("/api/settings/persona")
    async def get_persona_settings() -> dict[str, Any]:
        return active_persona.get_view()

    @app.post("/api/settings/persona")
    async def update_persona_settings(body: dict[str, Any] = Body(...)) -> JSONResponse:
        try:
            view = active_persona.apply_mutation(body)
            return JSONResponse(status_code=200, content=view)
        except ValueError as exc:
            return JSONResponse(status_code=422, content={"ok": False, "error": str(exc)})

    @app.post("/api/settings/persona/reset")
    async def reset_persona_settings() -> dict[str, Any]:
        return active_persona.reset_active_or_builtin()

    @app.get("/api/settings/llm")
    async def get_llm_settings() -> dict[str, Any]:
        return await get_llm_settings_view(state.config, state.memory)

    @app.post("/api/settings/llm")
    async def update_llm_settings(body: dict[str, Any] = Body(...)) -> JSONResponse:
        try:
            save_llm_settings(state.config, body)
            view = await get_llm_settings_view(state.config, state.memory)
            return JSONResponse(status_code=200, content=view)
        except ValueError as exc:
            return JSONResponse(status_code=422, content={"ok": False, "error": str(exc)})

    @app.post("/api/settings/llm/models")
    async def list_llm_models(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        return await fetch_available_models(state.config, body)

    @app.post("/api/settings/llm/test")
    async def test_llm_settings(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        return await probe_llm_endpoint(state.config, body)

    @app.get("/api/settings/audio")
    async def get_audio_settings() -> dict[str, Any]:
        return get_audio_settings_view(state.config, state.stt)

    @app.post("/api/settings/audio")
    async def update_audio_settings(body: dict[str, Any] = Body(...)) -> JSONResponse:
        try:
            save_audio_settings(state.config, body)
            view = get_audio_settings_view(state.config, state.stt)
            return JSONResponse(status_code=200, content=view)
        except ValueError as exc:
            return JSONResponse(status_code=422, content={"ok": False, "error": str(exc)})

    @app.post("/api/settings/audio/test")
    async def test_audio_settings(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        result = await probe_audio_tts(state.config, body)
        if result.get("ok") and bool(body.get("broadcast_to_pet", True)) and result.get("audio_b64"):
            perform_msg = AssistantPerformMessage(
                id=_new_id("srv"),
                ts=int(time.time() * 1000),
                payload=AssistantPerformPayload(
                    utterance_id=f"mock-voice-test-{uuid.uuid4().hex[:6]}",
                    text_chunk=str(result.get("text") or "声音与口型同步通道测试正常。"),
                    expression="pleased",
                    motion="nod",
                    mode="voice",
                    audio_b64=str(result["audio_b64"]),
                    audio_mime=str(result.get("audio_mime") or "audio/wav"),
                    mouth_envelope=result.get("mouth_envelope"),
                    is_final=True,
                ),
            )
            delivered = await state.broadcast(perform_msg)
            result["delivered_clients"] = delivered
        return result

    @app.post("/api/window/harden")
    async def harden_frameless_windows(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Reserved no-op endpoint kept for backward compatibility (avoid mutating Chromium GWL_STYLE)."""
        return {"ok": True, "applied": []}

    @app.get("/api/window/lbutton")
    async def check_physical_lbutton() -> dict[str, Any]:
        """Return physical OS left-mouse-button state to prevent stuck window drag if released off-window."""
        import sys as _sys

        if _sys.platform != "win32":
            return {"ok": True, "pressed": False}
        import ctypes

        u32 = ctypes.windll.user32
        swapped = bool(u32.GetSystemMetrics(23))  # SM_SWAPBUTTON
        vk = 0x02 if swapped else 0x01
        pressed = bool(u32.GetAsyncKeyState(vk) & 0x8000)
        return {"ok": True, "pressed": pressed}

    @app.get("/api/director/events")
    async def director_events(limit: int = Query(default=20, ge=1, le=100)) -> dict[str, Any]:
        items = list(state.recent_events)[-limit:]
        return {"ok": True, "events": items}

    @app.post("/api/director/broadcast")
    async def director_broadcast(body: dict[str, Any] = Body(...)) -> JSONResponse:
        try:
            msg = parse_outbound_message(body)
        except ProtocolValidationError as exc:
            return JSONResponse(
                status_code=422,
                content={"ok": False, "error": str(exc)},
            )

        sent = await state.broadcast(msg)
        dumped = dump_message(msg, validate=False)
        state.recent_events.append(
            {
                "direction": "director_outbound",
                "ts": round(time.time(), 3),
                "clients_notified": sent,
                "message": dumped,
            }
        )
        return JSONResponse(
            status_code=200,
            content={"ok": True, "clients_notified": sent, "message": dumped},
        )

    @app.get("/api/director/confirm_replies/{prompt_id}")
    async def wait_confirm_reply(
        prompt_id: str,
        wait_sec: float = Query(default=0.0, ge=0.0, le=120.0),
    ) -> dict[str, Any]:
        existing = state.confirm_replies.get(prompt_id)
        if existing is not None:
            return {"ok": True, "found": True, "prompt_id": prompt_id, "reply": existing}

        if wait_sec <= 0:
            return {"ok": True, "found": False, "prompt_id": prompt_id, "reply": None}

        waiter = state.get_or_create_waiter(prompt_id)
        try:
            await asyncio.wait_for(waiter.wait(), timeout=wait_sec)
        except asyncio.TimeoutError:
            return {"ok": True, "found": False, "prompt_id": prompt_id, "reply": None}

        return {
            "ok": True,
            "found": True,
            "prompt_id": prompt_id,
            "reply": state.confirm_replies.get(prompt_id),
        }

    @app.websocket(ws_path)
    async def websocket_endpoint(websocket: WebSocket) -> None:
        await websocket.accept()
        async with state._send_lock:
            state.connections.add(websocket)
        logger.info("WS client connected (total=%d)", len(state.connections))

        try:
            # Push initial state and current FPS so desktop frontend syncs cleanly.
            init_fps = state.config.snapshot()["runtime"]["fps"]
            await state.send_to_client(
                websocket,
                AssistantStateMessage(
                    id=_new_id("init"),
                    ts=round(time.time(), 3),
                    payload=AssistantStatePayload(status=state.assistant_status),
                ),
            )
            await state.send_to_client(
                websocket,
                WindowControlMessage(
                    id=_new_id("init"),
                    ts=round(time.time(), 3),
                    payload=WindowControlPayload(action="set_fps", fps=init_fps),
                ),
            )

            while True:
                raw_text = await websocket.receive_text()
                try:
                    msg = parse_inbound_message(raw_text)
                except ProtocolValidationError as exc:
                    state.invalid_inbound_count += 1
                    logger.warning("Rejected invalid inbound WS frame: %s", exc)
                    state.recent_events.append(
                        {
                            "direction": "inbound_rejected",
                            "ts": round(time.time(), 3),
                            "error": str(exc),
                        }
                    )
                    # Do NOT emit an undocumented WS frame type (would violate ws-protocol.schema.json).
                    continue

                dumped = dump_message(msg, validate=False)
                state.recent_events.append(
                    {
                        "direction": "inbound",
                        "ts": round(time.time(), 3),
                        "message": dumped,
                    }
                )

                if isinstance(msg, SystemToggleMessage):
                    snap = state.config.apply_toggle(msg.payload.target, msg.payload.value)
                    logger.info(
                        "Runtime toggle applied: %s=%r (runtime=%s)",
                        msg.payload.target,
                        msg.payload.value,
                        snap["runtime"],
                    )
                    if msg.payload.target == "fps":
                        await state.broadcast(
                            WindowControlMessage(
                                id=_new_id("cfg"),
                                ts=round(time.time(), 3),
                                payload=WindowControlPayload(
                                    action="set_fps",
                                    fps=int(msg.payload.value),
                                ),
                            )
                        )
                elif isinstance(msg, UserTouchMessage):
                    for reply_msg in build_touch_responses(msg):
                        await state.send_to_client(websocket, reply_msg)
                elif isinstance(msg, UserChatMessage):
                    async for reply_msg in state.router.stream_chat_events(msg):
                        await state.send_to_client(websocket, reply_msg)
                elif isinstance(msg, UserConfirmReplyMessage):
                    state.record_confirm_reply(msg)
                    for reply_msg in build_confirm_reply_responses(msg):
                        await state.send_to_client(websocket, reply_msg)
        except WebSocketDisconnect:
            logger.info("WS client disconnected")
        finally:
            async with state._send_lock:
                state.connections.discard(websocket)
            logger.info("WS client removed (total=%d)", len(state.connections))

    return app


app = create_app()
