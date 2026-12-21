"""FastAPI local WebSocket core gateway for Kurisu 04 (Phase 1 WP-1.2)."""

from __future__ import annotations

import asyncio
import hmac
import logging
import os
import time
import uuid
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

from fastapi import Body, FastAPI, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse

from app.config import RuntimeConfigStore
from app.memory import FourLayerMemoryEngine
from app.mock_handlers import (
    build_touch_responses,
)
from app.mcp import MCPManager
from app.notebook import NotebookStore
from app.perception import PerceptionService
from app.prompts.kurisu import (
    get_pomodoro_complete_ja,
    get_pomodoro_complete_reply,
    get_touch_reply_spec,
    get_worldline_arrival_spec,
)
from app.prompts.persona_store import DEFAULT_PERSONA_STORE, PersonaPreset, PersonaStore
from app.router import MultiModelRouter
from app.stt import DisabledSTTProvider, STTManager, STTProvider
from app.tools import (
    BackgroundTaskRunner,
    PomodoroManager,
    TodoStore,
    ToolApprovalGate,
    build_productivity_tool_registry,
    resolve_notes_output_dir,
    sanitize_note_filename,
)
from app.tts import TTSService
from app.settings_manager import (
    fetch_available_models,
    get_audio_settings_view,
    get_llm_settings_view,
    get_locale_settings_view,
    get_perception_settings_view,
    get_stt_settings_view,
    get_tools_settings_view,
    merge_mcp_server_for_probe,
    probe_audio_tts,
    probe_llm_endpoint,
    probe_stt_endpoint,
    save_audio_settings,
    save_llm_settings,
    save_locale_settings,
    save_mcp_settings,
    save_perception_settings,
    save_stt_settings,
    save_tools_settings,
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


_ALLOWED_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "[::1]", "testserver"})


def _extract_hostname_from_host_header(raw_host: str | None) -> str:
    if not raw_host:
        return ""
    host = raw_host.strip().lower()
    if not host:
        return ""
    if host.startswith("["):
        bracket_end = host.find("]")
        return host[: bracket_end + 1] if bracket_end != -1 else host
    if ":" in host:
        return host.split(":", 1)[0].strip()
    return host


def is_allowed_local_host(raw_host: str | None) -> bool:
    """Reject DNS-rebinding Host headers targeting 127.0.0.1."""
    hostname = _extract_hostname_from_host_header(raw_host)
    if not hostname:
        return True
    return hostname in _ALLOWED_LOCAL_HOSTS


def is_allowed_local_origin(raw_origin: str | None, *, allow_dev_localhost: bool = False) -> bool:
    """Reject browser cross-site Origin headers (websites / cross-site WS hijacking)."""
    if raw_origin is None:
        return True
    origin = raw_origin.strip().lower()
    if not origin or origin == "null":
        return True
    if origin.startswith("file://") or origin.startswith("kurisu-asset://"):
        return True
    if allow_dev_localhost and (
        origin.startswith("http://127.0.0.1:")
        or origin == "http://127.0.0.1"
        or origin.startswith("http://localhost:")
        or origin == "http://localhost"
    ):
        return True
    return False


def _extract_bearer_or_header_token(headers: Any) -> str:
    direct = (headers.get("x-kurisu-token") or "").strip()
    if direct:
        return direct
    auth = (headers.get("authorization") or "").strip()
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return ""


def _verify_gateway_token(provided: str, expected: str) -> bool:
    if not expected:
        return True
    if not provided:
        return False
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


@dataclass
class GatewayState:
    config: RuntimeConfigStore
    router: MultiModelRouter
    memory: FourLayerMemoryEngine | None = None
    tts: TTSService | None = None
    stt: STTProvider = field(default_factory=DisabledSTTProvider)
    stt_manager: STTManager | None = None
    perception: PerceptionService | None = None
    todos: TodoStore | None = None
    pomodoro: PomodoroManager | None = None
    notebook: NotebookStore | None = None
    task_runner: BackgroundTaskRunner | None = None
    tool_approval: ToolApprovalGate | None = None
    mcp_manager: MCPManager | None = None
    connections: set[WebSocket] = field(default_factory=set)
    assistant_status: str = "idle"
    _last_mode_for_stt: str = "idle"
    _speech_guard_until: float = 0.0
    _report_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    invalid_inbound_count: int = 0
    recent_events: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=100))
    confirm_replies: dict[str, dict[str, Any]] = field(default_factory=dict)
    confirm_waiters: dict[str, asyncio.Event] = field(default_factory=dict)
    _send_lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    async def _notify_stt_mode_if_needed(self, status: str) -> None:
        if self.stt_manager is None:
            return
        mapped = status if status in ("companion_game", "hibernated") else "idle"
        if mapped != self._last_mode_for_stt:
            self._last_mode_for_stt = mapped
            await self.stt_manager.on_assistant_mode_changed(mapped)

    def _bump_speech_guard(self, message: OutboundMessage) -> None:
        if not isinstance(message, AssistantPerformMessage):
            return
        p = message.payload
        now_m = time.monotonic()
        if p.mode == "voice" and p.audio_b64:
            # Estimate audible duration from base64 MP3/WAV payload (~16-24 KB/s encoded)
            est_sec = max(1.8, min(14.0, len(p.audio_b64) / 26000.0))
            base = max(now_m, self._speech_guard_until)
            self._speech_guard_until = base + est_sec
        elif p.text_chunk.strip():
            self._speech_guard_until = max(self._speech_guard_until, now_m + 1.2)

    async def send_to_client(self, ws: WebSocket, message: OutboundMessage) -> None:
        raw = serialize_outbound(message, validate=True)
        if isinstance(message, AssistantStateMessage):
            self.assistant_status = message.payload.status
            await self._notify_stt_mode_if_needed(message.payload.status)
        elif isinstance(message, AssistantPerformMessage):
            self._bump_speech_guard(message)
            if self.stt_manager is not None and message.payload.text_chunk.strip():
                self.stt_manager.echo_guard.record_assistant_line(
                    message.payload.text_chunk,
                    utterance_id=message.payload.utterance_id,
                )
        async with self._send_lock:
            await ws.send_text(raw)

    async def broadcast(self, message: OutboundMessage) -> int:
        raw = serialize_outbound(message, validate=True)
        if isinstance(message, AssistantStateMessage):
            self.assistant_status = message.payload.status
            await self._notify_stt_mode_if_needed(message.payload.status)
        elif isinstance(message, AssistantPerformMessage):
            self._bump_speech_guard(message)
            if self.stt_manager is not None and message.payload.text_chunk.strip():
                self.stt_manager.echo_guard.record_assistant_line(
                    message.payload.text_chunk,
                    utterance_id=message.payload.utterance_id,
                )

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
    stt_manager: STTManager | None = None,
    perception_service: PerceptionService | None = None,
    todo_store: TodoStore | None = None,
    pomodoro_manager: PomodoroManager | None = None,
    notebook_store: NotebookStore | None = None,
    task_runner: BackgroundTaskRunner | None = None,
    tool_approval: ToolApprovalGate | None = None,
    mcp_manager: MCPManager | None = None,
    start_perception_loops: bool = True,
    auth_token: str | None = None,
) -> FastAPI:
    store = config_store if config_store is not None else RuntimeConfigStore()
    expected_auth_token = (
        auth_token if auth_token is not None else os.environ.get("KURISU_GATEWAY_TOKEN", "")
    ).strip()
    allow_dev_origin = os.environ.get("KURISU_ALLOW_DEV_ORIGIN", "").strip() == "1"
    active_persona = persona_store if persona_store is not None else DEFAULT_PERSONA_STORE
    # Auto-align builtin persona family to resolved OS/configured locale on first run
    # (never overrides user-selected custom presets in persona.custom.json).
    if not active_persona.has_custom_active_override():
        active_persona.sync_builtin_for_locale(store.resolve_active_locale(), persist=False)
    active_tts = (
        tts_service
        if tts_service is not None
        else (router.tts_service if router is not None else TTSService(store))
    )
    active_stt_manager = (
        stt_manager
        if stt_manager is not None
        else STTManager(store, provider_override=stt_provider)
    )
    active_stt: STTProvider = active_stt_manager.provider
    active_todos = todo_store if todo_store is not None else TodoStore()
    active_pomodoro = pomodoro_manager if pomodoro_manager is not None else PomodoroManager()
    active_notebook = notebook_store if notebook_store is not None else NotebookStore()
    active_task_runner = task_runner if task_runner is not None else BackgroundTaskRunner(active_notebook)
    active_tool_approval = tool_approval if tool_approval is not None else ToolApprovalGate(store)
    active_memory: FourLayerMemoryEngine | None = memory_engine
    owns_memory = False
    if active_memory is None and router is None:
        active_memory = FourLayerMemoryEngine(store)
        owns_memory = True

    async def _condense_for_tool(text: str, target_chars: int = 500) -> str:
        return await active_router.condense_for_tool(text, target_chars)

    active_router = (
        router
        if router is not None
        else MultiModelRouter(
            store,
            memory_provider=active_memory,
            tool_registry=build_productivity_tool_registry(
                store,
                todo_store=active_todos,
                pomodoro_manager=active_pomodoro,
                notebook_store=active_notebook,
                task_runner=active_task_runner,
                approval_gate=active_tool_approval,
                condense_fn=_condense_for_tool,
            ),
            persona_store=active_persona,
            tts_service=active_tts,
        )
    )
    if router is not None and (
        todo_store is not None
        or pomodoro_manager is not None
        or notebook_store is not None
        or task_runner is not None
        or tool_approval is not None
    ):
        active_router.set_tool_registry(
            build_productivity_tool_registry(
                store,
                todo_store=active_todos,
                pomodoro_manager=active_pomodoro,
                notebook_store=active_notebook,
                task_runner=active_task_runner,
                approval_gate=active_tool_approval,
                condense_fn=_condense_for_tool,
            )
        )
    if active_memory is not None and router is not None and memory_engine is not None:
        active_router.set_memory_provider(active_memory)

    active_perception = (
        perception_service
        if perception_service is not None
        else PerceptionService(
            store,
            active_router,
            memory_engine=active_memory,
        )
    )

    active_mcp_manager = (
        mcp_manager
        if mcp_manager is not None
        else MCPManager(
            store,
            active_router.tool_registry,
            active_notebook,
            active_task_runner,
            active_tool_approval,
        )
    )
    active_router.set_dynamic_tool_keywords_fn(active_mcp_manager.dynamic_keywords)

    state = GatewayState(
        config=store,
        router=active_router,
        memory=active_memory,
        tts=active_tts,
        stt=active_stt,
        stt_manager=active_stt_manager,
        perception=active_perception,
        todos=active_todos,
        pomodoro=active_pomodoro,
        notebook=active_notebook,
        task_runner=active_task_runner,
        tool_approval=active_tool_approval,
        mcp_manager=active_mcp_manager,
    )
    active_perception.set_broadcast(state.broadcast)
    active_tool_approval.set_broadcast(state.broadcast)

    async def _on_bg_task_finished(rec, result) -> None:
        if state.perception is not None and state.perception.mode == "hibernated":
            return
        raw_summary = result.summary or f"后台任务「{rec.title}」已完成。"

        # 1. Phrase clean spoken summary in parallel while Kurisu may still be speaking her acceptance line!
        report_text, spoken_ja = await active_router.phrase_bg_task_report(
            rec.title,
            raw_summary,
            tool_name=rec.tool_name,
            status=result.status,
        )
        active_router.record_proactive_turn(f"[后台任务结果：{rec.title}]", report_text)

        def _is_busy_speaking() -> bool:
            tt = active_stt_manager.turn_taking if active_stt_manager is not None else None
            tt_busy = bool(
                tt is not None
                and (
                    tt.assistant_playing
                    or (tt.active is not None and tt.active.task is not None and not tt.active.task.done())
                )
            )
            in_guard = time.monotonic() < state._speech_guard_until
            return state.assistant_status in ("thinking", "speaking") or tt_busy or in_guard

        # 2. Serialize background announcements & wait until current turn/playback truly finishes
        #    (NEVER silently drop the report just because Kurisu was mid-sentence!).
        async with state._report_lock:
            waited = 0.0
            while _is_busy_speaking() and waited < 90.0:
                await asyncio.sleep(0.25)
                waited += 0.25
                if state.perception is not None and state.perception.mode == "hibernated":
                    return

            if state.perception is not None and state.perception.mode == "hibernated":
                return
            if not state.connections:
                return

            expr = "pleased" if result.status == "completed" else ("waiting" if result.status == "cancelled" else "annoyed")
            motion = "nod" if result.status == "completed" else "tilt"
            perf_msg = await active_router.emit_single_perform(
                report_text,
                spoken_text=spoken_ja,
                expression=expr,
                motion=motion,
                utterance_id=_new_id("task"),
            )

            # Re-check right after TTS synthesis in case user started a new chat while Fish Audio was synthesizing
            extra_wait = 0.0
            while (
                state.assistant_status in ("thinking", "speaking")
                or (active_stt_manager is not None and active_stt_manager.turn_taking.assistant_playing)
            ) and extra_wait < 45.0:
                await asyncio.sleep(0.25)
                extra_wait += 0.25
                if state.perception is not None and state.perception.mode == "hibernated":
                    return

            if not state.connections:
                return
            await state.broadcast(
                AssistantStateMessage(
                    id=_new_id("srv"),
                    ts=round(time.time(), 3),
                    payload=AssistantStatePayload(status="speaking"),
                )
            )
            await state.broadcast(perf_msg)
            restore_status = (
                "companion_game"
                if state.perception is not None and state.perception.mode == "companion_game"
                else "idle"
            )
            await state.broadcast(
                AssistantStateMessage(
                    id=_new_id("srv"),
                    ts=round(time.time(), 3),
                    payload=AssistantStatePayload(status=restore_status),
                )
            )

    active_task_runner.set_on_task_finished(_on_bg_task_finished)
    active_router.on_voice_line_emitted = lambda zh_text, ja_spoken, utt_id: (
        active_stt_manager.echo_guard.record_assistant_line(
            zh_text,
            spoken_text=ja_spoken,
            utterance_id=utt_id,
        )
    )

    def _on_proactive_recorded(note: str, assistant_text: str) -> None:
        is_task = note.startswith("[后台任务")
        clean_user_note = note
        if note.startswith("[后台任务结果：") and note.endswith("]"):
            clean_user_note = note[len("[后台任务结果：") : -1]
        active_notebook.record_history(
            source="task" if is_task else "proactive",
            user_text=clean_user_note,
            assistant_text=assistant_text,
            interrupted=False,
        )

    active_router.on_proactive_recorded = _on_proactive_recorded

    async def _commit_truncated_memory(user_text: str, spoken_text: str, channel: str) -> None:
        if spoken_text.strip():
            interrupted_src = (
                "voice"
                if (channel == "voice" or active_stt_manager.turn_taking.last_interrupted_source == "voice")
                else "text"
            )
            active_notebook.record_history(
                source=interrupted_src,
                user_text=user_text,
                assistant_text=spoken_text,
                interrupted=True,
            )
        if state.memory is not None and spoken_text.strip():
            await state.memory.record_turn(user_text, spoken_text, channel=channel)

    active_stt_manager.turn_taking.set_callbacks(
        broadcast_interrupt=active_stt_manager.broadcast_json,
        commit_memory=_commit_truncated_memory,
    )

    async def _stream_guarded_chat(
        msg: UserChatMessage,
        epoch: int,
        *,
        target_ws: WebSocket | None = None,
    ) -> None:
        tt = active_stt_manager.turn_taking

        collected_history_parts: list[str] = []
        history_source = "voice" if (msg.id or "").startswith("stt-") else "text"

        def _on_chunk(
            utt_id: str,
            text_chunk: str,
            spoken_text: str | None,
            chunk_id: str,
            channel: str,
        ) -> None:
            tt.record_emitted_chunk(epoch, utt_id, text_chunk, chunk_id=chunk_id, channel=channel)
            if text_chunk:
                collected_history_parts.append(text_chunk)
            active_stt_manager.echo_guard.record_assistant_line(
                text_chunk,
                spoken_text=spoken_text,
                utterance_id=utt_id,
            )

        completed_cleanly = False
        try:
            async for reply_msg in state.router.stream_chat_events(
                msg,
                epoch_checker=lambda: tt.is_epoch_current(epoch),
                on_chunk_emitted=_on_chunk,
            ):
                if not tt.is_epoch_current(epoch):
                    return
                if target_ws is not None:
                    await state.send_to_client(target_ws, reply_msg)
                else:
                    await state.broadcast(reply_msg)
            completed_cleanly = tt.is_epoch_current(epoch)
        except asyncio.CancelledError:
            return
        finally:
            if completed_cleanly and collected_history_parts:
                active_notebook.record_history(
                    source=history_source,
                    user_text=msg.payload.text.strip(),
                    assistant_text="".join(collected_history_parts).strip(),
                    interrupted=False,
                )
            tt.finish_turn(epoch)

    async def _launch_voice_chat(user_text: str, epoch: int) -> None:
        from app.protocol import UserChatPayload

        msg = UserChatMessage(
            id=_new_id("stt"),
            ts=round(time.time(), 3),
            payload=UserChatPayload(text=user_text),
        )
        task = asyncio.create_task(_stream_guarded_chat(msg, epoch), name=f"kurisu-stt-turn-{epoch}")
        active_stt_manager.turn_taking.attach_task(epoch, task)

    active_stt_manager.set_launch_chat(_launch_voice_chat)

    async def _on_pomodoro_complete(label: str, duration_sec: float) -> None:
        text = get_pomodoro_complete_reply(
            label,
            duration_sec,
            persona_store=active_persona,
            locale=state.config.resolve_active_locale(),
        )
        await state.broadcast(
            AssistantStateMessage(
                id=_new_id("srv"),
                ts=round(time.time(), 3),
                payload=AssistantStatePayload(status="speaking"),
            )
        )
        perf_msg = await active_router.emit_single_perform(
            text,
            spoken_text=get_pomodoro_complete_ja(),
            expression="alert",
            motion="notice",
            utterance_id=_new_id("timer"),
        )
        await state.broadcast(perf_msg)
        restore_status = (
            "companion_game"
            if state.perception is not None and state.perception.mode == "companion_game"
            else "idle"
        )
        await state.broadcast(
            AssistantStateMessage(
                id=_new_id("srv"),
                ts=round(time.time(), 3),
                payload=AssistantStatePayload(status=restore_status),
            )
        )

    active_pomodoro.set_on_complete(_on_pomodoro_complete)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if active_memory is not None:
            await active_memory.start()
        if bool(store.get_mcp_config().get("enabled", False)):
            await active_mcp_manager.reload_from_config()
        if start_perception_loops and perception_service is None:
            await active_perception.start()
        try:
            yield
        finally:
            await active_mcp_manager.stop()
            await active_task_runner.stop()
            await active_stt_manager.stop()
            await active_pomodoro.stop()
            await active_perception.stop()
            active_notebook.close()
            if active_memory is not None and owns_memory:
                await active_memory.stop()

    app = FastAPI(
        title="Kurisu 04 Local Core Gateway",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.gateway = state
    app.state.auth_token_enabled = bool(expected_auth_token)

    @app.middleware("http")
    async def local_gateway_security_guard(request: Request, call_next: Any) -> Any:
        raw_host = request.headers.get("host")
        if not is_allowed_local_host(raw_host):
            logger.warning("Blocked HTTP request with untrusted Host header: %r", raw_host)
            return JSONResponse(
                status_code=403,
                content={"ok": False, "error": "Forbidden host header (DNS rebinding guard)"},
            )

        raw_origin = request.headers.get("origin")
        if not is_allowed_local_origin(raw_origin, allow_dev_localhost=allow_dev_origin):
            logger.warning("Blocked HTTP request with untrusted Origin header: %r", raw_origin)
            return JSONResponse(
                status_code=403,
                content={"ok": False, "error": "Forbidden cross-site origin"},
            )

        if expected_auth_token and request.url.path != "/health":
            provided_tok = _extract_bearer_or_header_token(request.headers)
            if not _verify_gateway_token(provided_tok, expected_auth_token):
                logger.warning("Rejected unauthenticated HTTP request to %s", request.url.path)
                return JSONResponse(
                    status_code=401,
                    content={"ok": False, "error": "Unauthorized local gateway request"},
                )

        return await call_next(request)

    async def _authorize_websocket_or_close(websocket: WebSocket, endpoint_label: str) -> bool:
        raw_host = websocket.headers.get("host")
        if not is_allowed_local_host(raw_host):
            logger.warning("Rejected %s WS handshake with untrusted Host: %r", endpoint_label, raw_host)
            await websocket.close(code=1008)
            return False

        raw_origin = websocket.headers.get("origin")
        if not is_allowed_local_origin(raw_origin, allow_dev_localhost=allow_dev_origin):
            logger.warning("Rejected %s WS handshake with untrusted Origin: %r", endpoint_label, raw_origin)
            await websocket.close(code=1008)
            return False

        if expected_auth_token:
            ws_tok = (
                websocket.query_params.get("token")
                or _extract_bearer_or_header_token(websocket.headers)
                or ""
            ).strip()
            if not _verify_gateway_token(ws_tok, expected_auth_token):
                logger.warning("Rejected unauthenticated %s WS handshake", endpoint_label)
                await websocket.close(code=1008)
                return False

        return True
    app.state.config = store
    app.state.router = active_router
    app.state.memory = active_memory
    app.state.tts = active_tts
    app.state.stt = active_stt
    app.state.stt_manager = active_stt_manager
    app.state.perception = active_perception
    app.state.todos = active_todos
    app.state.pomodoro = active_pomodoro
    app.state.notebook = active_notebook
    app.state.task_runner = active_task_runner
    app.state.tool_approval = active_tool_approval
    app.state.mcp_manager = active_mcp_manager

    ws_path = store.ws_path

    @app.get("/health")
    async def health() -> dict[str, Any]:
        snap = state.config.snapshot()
        return {
            "status": "ok",
            "locale": state.config.resolve_active_locale(),
            "connected_clients": len(state.connections),
            "assistant_status": state.assistant_status,
            "invalid_inbound_count": state.invalid_inbound_count,
            "config_source": snap["config_source"],
            "llm_configured": state.config.has_any_api_key(),
            "memory": state.memory.stats() if state.memory is not None else None,
            "tts": state.tts.health_status() if state.tts is not None else None,
            "stt": state.stt.health_status(),
            "perception": state.perception.health_status() if state.perception is not None else None,
            "pomodoro": state.pomodoro.status() if state.pomodoro is not None else None,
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

    @app.get("/api/settings/locale")
    async def get_locale_settings() -> dict[str, Any]:
        return get_locale_settings_view(state.config, active_persona)

    @app.post("/api/settings/locale")
    async def update_locale_settings(body: dict[str, Any] = Body(...)) -> JSONResponse:
        try:
            view = save_locale_settings(state.config, body, active_persona)
            return JSONResponse(status_code=200, content=view)
        except ValueError as exc:
            return JSONResponse(status_code=422, content={"ok": False, "error": str(exc)})

    async def _announce_worldline_switch(preset: PersonaPreset) -> None:
        """Broadcast non-blocking worldline arrival expression/motion + bubble + Japanese voice."""
        try:
            if state.perception is not None and state.perception.mode == "hibernated":
                return
            expr, motion, bubble_text, spoken_ja = get_worldline_arrival_spec(
                preset,
                locale=state.config.resolve_active_locale(),
            )
            # Seed Layer 0 RAM context with her arrival line so Turn #1 locks onto the new persona voice!
            active_router.record_proactive_turn(f"[世界线切换：{preset.name}]", bubble_text)
            if not state.connections:
                return
            tt = active_stt_manager.turn_taking if active_stt_manager is not None else None
            if tt is not None and (
                (tt.active is not None and tt.active.task is not None and not tt.active.task.done())
                or tt.assistant_playing
            ):
                await tt.interrupt_active(reason="persona_switch", commit_spoken=True)
            perf_msg = await active_router.emit_single_perform(
                bubble_text,
                spoken_text=spoken_ja,
                expression=expr,
                motion=motion,
                utterance_id=_new_id("worldline"),
            )
            if not state.connections:
                return
            await state.broadcast(
                AssistantStateMessage(
                    id=_new_id("srv"),
                    ts=round(time.time(), 3),
                    payload=AssistantStatePayload(status="speaking"),
                )
            )
            await state.broadcast(perf_msg)
            restore_status = (
                "companion_game"
                if state.perception is not None and state.perception.mode == "companion_game"
                else "idle"
            )
            await state.broadcast(
                AssistantStateMessage(
                    id=_new_id("srv"),
                    ts=round(time.time(), 3),
                    payload=AssistantStatePayload(status=restore_status),
                )
            )
        except Exception as exc:
            logger.warning("Worldline switch announcement skipped cleanly: %s", exc)

    def _reset_short_term_persona_inertia() -> int:
        cleared = active_router.clear_short_term_history()
        if state.perception is not None:
            state.perception.timeline.clear()
            state.perception.changed_frames_since_send = 0
            state.perception.on_user_interaction()
        return cleared

    @app.get("/api/settings/persona")
    async def get_persona_settings() -> dict[str, Any]:
        return active_persona.get_view(locale=state.config.resolve_active_locale())

    @app.post("/api/settings/persona")
    async def update_persona_settings(body: dict[str, Any] = Body(...)) -> JSONResponse:
        try:
            prev_id = active_persona.active_preset().id
            view = active_persona.apply_mutation(body)
            next_preset = active_persona.active_preset()
            action = str(body.get("action", "save_preset") or "save_preset").strip()
            id_changed = next_preset.id != prev_id
            cleared = 0
            if id_changed or action in ("save_preset", "import_preset"):
                cleared = _reset_short_term_persona_inertia()
            announce_raw = body.get("announce")
            should_announce = bool(announce_raw) if announce_raw is not None else id_changed
            if should_announce:
                asyncio.create_task(
                    _announce_worldline_switch(next_preset),
                    name=f"kurisu-worldline-{next_preset.id}",
                )
            enriched = {
                **view,
                "worldline_switched": id_changed,
                "short_term_cleared": cleared,
            }
            return JSONResponse(status_code=200, content=enriched)
        except ValueError as exc:
            return JSONResponse(status_code=422, content={"ok": False, "error": str(exc)})

    @app.post("/api/settings/persona/reset")
    async def reset_persona_settings() -> dict[str, Any]:
        prev_id = active_persona.active_preset().id
        view = active_persona.reset_active_or_builtin()
        cleared = _reset_short_term_persona_inertia()
        next_preset = active_persona.active_preset()
        if next_preset.id != prev_id:
            asyncio.create_task(
                _announce_worldline_switch(next_preset),
                name=f"kurisu-worldline-reset-{next_preset.id}",
            )
        return {**view, "worldline_switched": next_preset.id != prev_id, "short_term_cleared": cleared}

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

    def _memory_snapshot_payload(query: str = "") -> dict[str, Any]:
        mem = state.memory
        if mem is None:
            return {
                "ok": True,
                "stats": {
                    "memory_active": False,
                    "bge_m3_detected": False,
                    "embedding_device": "none",
                    "embedding_detail": None,
                    "buffered_turns": 0,
                    "batch_trigger_turns": 12,
                    "idle_trigger_seconds": 180,
                    "episodes_count": 0,
                    "facts_count": 0,
                    "profile_count": 0,
                },
                "facts": [],
                "episodes": [],
                "profile": [],
            }
        data = mem.list_all_memories(query=query)
        return {
            "ok": True,
            "stats": mem.management_stats(),
            "facts": data["facts"],
            "episodes": data["episodes"],
            "profile": data["profile"],
        }

    def _require_int_id(body: dict[str, Any]) -> int:
        raw_id = body.get("id")
        if isinstance(raw_id, bool) or raw_id is None:
            raise ValueError("缺少有效的条目 ID")
        try:
            val = int(raw_id)
        except (TypeError, ValueError) as exc:
            raise ValueError("条目 ID 必须为整数") from exc
        if val <= 0:
            raise ValueError("条目 ID 必须大于 0")
        return val

    @app.get("/api/memories")
    async def get_memories(q: str = Query(default="")) -> dict[str, Any]:
        return _memory_snapshot_payload(query=q)

    @app.get("/api/memories/export")
    async def export_memories() -> dict[str, Any]:
        if state.memory is None:
            return {
                "ok": True,
                "bundle": {
                    "version": 1,
                    "exported_at": round(time.time(), 3),
                    "facts": [],
                    "episodes": [],
                    "profile": [],
                },
            }
        return {"ok": True, "bundle": state.memory.export_bundle()}

    @app.post("/api/memories/mutate")
    async def mutate_memories(body: dict[str, Any] = Body(...)) -> JSONResponse:
        mem = state.memory
        if mem is None:
            return JSONResponse(
                status_code=422,
                content={"ok": False, "error": "长期记忆引擎未挂载"},
            )
        if not isinstance(body, dict):
            return JSONResponse(
                status_code=422,
                content={"ok": False, "error": "请求体必须为 JSON 对象"},
            )

        action = str(body.get("action") or "").strip()
        try:
            if action == "archive_now":
                if len(mem.buffer) == 0:
                    detail = "当前草稿缓冲为空，无需归档"
                else:
                    res = await mem.run_archivist_once(force=True)
                    if res.get("archived"):
                        detail = (
                            f"已归档 {res.get('turns_archived', 0)} 轮对话"
                            f"（新增事实 {res.get('facts_added', 0)}，去重 {res.get('facts_deduped', 0)}，"
                            f"画像更新 {res.get('profile_updated', 0)}）"
                        )
                    else:
                        detail = f"未执行归档：{res.get('reason', '未知原因')}"
            elif action == "add_fact":
                content = str(body.get("content") or "").strip()
                topic = str(body.get("topic") or "general").strip() or "general"
                fid, deduped = await mem.add_fact_manual(content, topic=topic)
                detail = f"事实已强化去重（#{fid}）" if deduped else f"已新增事实（#{fid}）"
            elif action == "update_fact":
                fid = _require_int_id(body)
                content = str(body.get("content") or "").strip()
                topic = str(body.get("topic") or "general").strip() or "general"
                if not await mem.update_fact(fid, content, topic=topic):
                    raise ValueError(f"未找到事实条目 #{fid}")
                detail = f"已更新事实 #{fid} 并重算索引与向量"
            elif action == "wake_fact":
                fid = _require_int_id(body)
                if not mem.wake_fact(fid):
                    raise ValueError(f"未找到事实条目 #{fid}")
                detail = f"已唤醒事实 #{fid}"
            elif action == "delete_fact":
                fid = _require_int_id(body)
                if not mem.delete_fact(fid):
                    raise ValueError(f"未找到事实条目 #{fid}")
                detail = f"已删除事实 #{fid}"
            elif action == "add_episode":
                summary = str(body.get("summary") or "").strip()
                importance = float(body.get("importance", 0.6))
                eid = await mem.add_episode_manual(summary, importance=importance)
                detail = f"已新增情景记忆（#{eid}）"
            elif action == "update_episode":
                eid = _require_int_id(body)
                summary = str(body.get("summary") or "").strip()
                importance = float(body.get("importance", 0.6))
                if not await mem.update_episode(eid, summary, importance=importance):
                    raise ValueError(f"未找到情景记忆 #{eid}")
                detail = f"已更新情景记忆 #{eid} 并重算索引与向量"
            elif action == "wake_episode":
                eid = _require_int_id(body)
                if not mem.wake_episode(eid):
                    raise ValueError(f"未找到情景记忆 #{eid}")
                detail = f"已唤醒情景记忆 #{eid}"
            elif action == "delete_episode":
                eid = _require_int_id(body)
                if not mem.delete_episode(eid):
                    raise ValueError(f"未找到情景记忆 #{eid}")
                detail = f"已删除情景记忆 #{eid}"
            elif action == "upsert_profile":
                key = str(body.get("key") or "").strip()
                value = str(body.get("value") or "").strip()
                evidence = str(body.get("evidence") or "")
                old_key = str(body.get("old_key") or "").strip() or None
                mem.upsert_profile_manual(key, value, evidence=evidence, old_key=old_key)
                if old_key and old_key != key:
                    detail = f"已将画像键「{old_key}」重命名为「{key}」"
                else:
                    detail = f"已保存画像「{key}」"
            elif action == "delete_profile":
                key = str(body.get("key") or "").strip()
                if not key:
                    raise ValueError("缺少画像键名 key")
                if not mem.delete_profile(key):
                    raise ValueError(f"未找到画像「{key}」")
                detail = f"已删除画像「{key}」"
            elif action == "import_bundle":
                bundle = body.get("bundle")
                merge = bool(body.get("merge", True))
                counts = await mem.import_bundle(bundle, merge=merge)
                mode_text = "合并导入" if merge else "覆盖导入"
                detail = (
                    f"{mode_text}完成：事实 {counts['facts']} 条、"
                    f"情景 {counts['episodes']} 条、画像 {counts['profile']} 条"
                )
            elif action == "clear_all":
                mem.clear_all()
                detail = "已清空全部长期记忆与草稿缓冲"
            else:
                raise ValueError(f"不支持的记忆操作：{action!r}")
        except ValueError as exc:
            return JSONResponse(
                status_code=422,
                content={"ok": False, "error": str(exc)},
            )

        payload = _memory_snapshot_payload()
        payload["action_detail"] = detail
        return JSONResponse(status_code=200, content=payload)

    @app.get("/api/settings/audio")
    async def get_audio_settings() -> dict[str, Any]:
        return get_audio_settings_view(state.config, state.stt_manager.provider if state.stt_manager else state.stt)

    @app.post("/api/settings/audio")
    async def update_audio_settings(body: dict[str, Any] = Body(...)) -> JSONResponse:
        try:
            save_audio_settings(state.config, body)
            if state.stt_manager is not None:
                await state.stt_manager.reload_from_config()
                state.stt = state.stt_manager.provider
            view = get_audio_settings_view(state.config, state.stt)
            return JSONResponse(status_code=200, content=view)
        except ValueError as exc:
            return JSONResponse(status_code=422, content={"ok": False, "error": str(exc)})

    @app.get("/api/settings/stt")
    async def get_stt_settings() -> dict[str, Any]:
        return get_stt_settings_view(state.config)

    @app.post("/api/settings/stt")
    async def update_stt_settings(body: dict[str, Any] = Body(...)) -> JSONResponse:
        try:
            view = save_stt_settings(state.config, body)
            if state.stt_manager is not None:
                await state.stt_manager.reload_from_config()
                state.stt = state.stt_manager.provider
                app.state.stt = state.stt
            return JSONResponse(status_code=200, content=view)
        except ValueError as exc:
            return JSONResponse(status_code=422, content={"ok": False, "error": str(exc)})

    @app.post("/api/settings/stt/test")
    async def test_stt_settings(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        return await probe_stt_endpoint(state.config, body)

    @app.get("/api/settings/tools")
    async def get_tools_settings() -> dict[str, Any]:
        return get_tools_settings_view(state.config)

    @app.post("/api/settings/tools")
    async def update_tools_settings(body: dict[str, Any] = Body(...)) -> JSONResponse:
        try:
            view = save_tools_settings(state.config, body)
            return JSONResponse(status_code=200, content=view)
        except ValueError as exc:
            return JSONResponse(status_code=422, content={"ok": False, "error": str(exc)})

    # ------------------------------------------------------------------
    # v2.0 Phase 7: Amadeus Notebook, History & Tasks Dashboard REST API
    # ------------------------------------------------------------------

    def _notebook_tasks_payload() -> dict[str, Any]:
        snap = active_task_runner.snapshot_payload()
        return {
            "ok": True,
            "active_count": snap["active_count"],
            "background_tasks": snap["tasks"],
            "pomodoro": active_pomodoro.status(),
            "todos": active_todos.list_todos(include_completed=True),
        }

    @app.get("/api/notebook/artifacts")
    async def list_notebook_artifacts(
        q: str = Query(default=""),
        limit: int = Query(default=50, ge=1, le=200),
    ) -> dict[str, Any]:
        records = active_notebook.list_artifacts(query=q, limit=limit)
        return {"ok": True, "items": [r.to_item_dict() for r in records]}

    @app.get("/api/notebook/artifacts/{artifact_id}")
    async def get_notebook_artifact(artifact_id: str) -> JSONResponse:
        rec = active_notebook.get_artifact(artifact_id)
        if rec is None:
            return JSONResponse(
                status_code=404,
                content={"ok": False, "error": f"未找到实验产物：{artifact_id}"},
            )
        return JSONResponse(status_code=200, content={"ok": True, "artifact": rec.to_dict()})

    @app.post("/api/notebook/artifacts/mutate")
    async def mutate_notebook_artifact(body: dict[str, Any] = Body(...)) -> JSONResponse:
        action = str(body.get("action") or "").strip()
        artifact_id = str(body.get("artifact_id") or "").strip()
        if not artifact_id:
            return JSONResponse(status_code=422, content={"ok": False, "error": "缺少 artifact_id"})
        try:
            if action == "update":
                title = body.get("title")
                md = body.get("markdown_content")
                ok = active_notebook.update_artifact(
                    artifact_id,
                    title=str(title) if title is not None else None,
                    markdown_content=str(md) if md is not None else None,
                )
                if not ok:
                    raise ValueError(f"未找到实验产物：{artifact_id}")
                rec = active_notebook.get_artifact(artifact_id)
                return JSONResponse(
                    status_code=200,
                    content={"ok": True, "artifact": rec.to_dict() if rec else None},
                )
            if action == "delete":
                if not active_notebook.delete_artifact(artifact_id):
                    raise ValueError(f"未找到实验产物：{artifact_id}")
                await active_task_runner.broadcast_snapshot()
                return JSONResponse(status_code=200, content={"ok": True, "deleted": True})
            if action == "export_md":
                rec = active_notebook.get_artifact(artifact_id)
                if rec is None:
                    raise ValueError(f"未找到实验产物：{artifact_id}")
                raw_name = str(body.get("filename") or rec.title or rec.artifact_id).strip()
                safe_name = sanitize_note_filename(raw_name)
                base_dir = resolve_notes_output_dir(state.config)
                target = (base_dir / safe_name).resolve()
                if not target.is_relative_to(base_dir):
                    raise ValueError("导出路径越界，已拦截")
                base_dir.mkdir(parents=True, exist_ok=True)
                target.write_text(rec.markdown_content, encoding="utf-8")
                return JSONResponse(
                    status_code=200,
                    content={"ok": True, "path": str(target), "filename": safe_name},
                )
            raise ValueError(f"不支持的实验产物操作：{action!r}")
        except ValueError as exc:
            return JSONResponse(status_code=422, content={"ok": False, "error": str(exc)})

    @app.get("/api/notebook/history")
    async def list_notebook_history(
        q: str = Query(default=""),
        limit: int = Query(default=80, ge=1, le=200),
    ) -> dict[str, Any]:
        return {"ok": True, "items": active_notebook.list_history(query=q, limit=limit)}

    @app.post("/api/notebook/history/clear")
    async def clear_notebook_history() -> dict[str, Any]:
        cleared = active_notebook.clear_history()
        return {"ok": True, "cleared": cleared}

    @app.get("/api/notebook/tasks")
    async def get_notebook_tasks() -> dict[str, Any]:
        return _notebook_tasks_payload()

    @app.post("/api/notebook/todos/mutate")
    async def mutate_notebook_todos(body: dict[str, Any] = Body(...)) -> JSONResponse:
        action = str(body.get("action") or "").strip()
        try:
            if action == "add":
                title = str(body.get("title") or "").strip()
                due = str(body.get("due") or "").strip() or None
                active_todos.add_todo(title, due=due)
            elif action == "toggle":
                target = str(body.get("id") or body.get("target") or "").strip()
                done_val = body.get("done")
                res = active_todos.toggle_todo(
                    target,
                    done=bool(done_val) if isinstance(done_val, bool) else None,
                )
                if res is None:
                    raise ValueError(f"未找到待办：{target}")
            elif action == "delete":
                target = str(body.get("id") or body.get("target") or "").strip()
                if active_todos.delete_todo(target) is None:
                    raise ValueError(f"未找到待办：{target}")
            else:
                raise ValueError(f"不支持的待办操作：{action!r}")
        except ValueError as exc:
            return JSONResponse(status_code=422, content={"ok": False, "error": str(exc)})
        return JSONResponse(status_code=200, content=_notebook_tasks_payload())

    @app.post("/api/notebook/pomodoro/mutate")
    async def mutate_notebook_pomodoro(body: dict[str, Any] = Body(...)) -> JSONResponse:
        action = str(body.get("action") or "").strip()
        try:
            if action == "start":
                minutes = float(body.get("minutes", 25.0))
                label = str(body.get("label") or "专注番茄钟").strip() or "专注番茄钟"
                active_pomodoro.start(minutes=minutes, label=label)
            elif action == "cancel":
                active_pomodoro.cancel()
            else:
                raise ValueError(f"不支持的番茄钟操作：{action!r}")
        except ValueError as exc:
            return JSONResponse(status_code=422, content={"ok": False, "error": str(exc)})
        return JSONResponse(status_code=200, content=_notebook_tasks_payload())

    # ------------------------------------------------------------------
    # v2.0 Phase 7: Lightweight Safe MCP Client Dock REST API
    # ------------------------------------------------------------------

    @app.get("/api/settings/mcp")
    async def get_mcp_settings() -> dict[str, Any]:
        return active_mcp_manager.settings_view()

    @app.post("/api/settings/mcp")
    async def update_mcp_settings(body: dict[str, Any] = Body(...)) -> JSONResponse:
        try:
            save_mcp_settings(state.config, body)
            await active_mcp_manager.reload_from_config()
            return JSONResponse(status_code=200, content=active_mcp_manager.settings_view())
        except ValueError as exc:
            return JSONResponse(status_code=422, content={"ok": False, "error": str(exc)})

    @app.post("/api/settings/mcp/probe")
    async def probe_mcp_settings(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        merged_cfg = merge_mcp_server_for_probe(state.config, body)
        return await active_mcp_manager.probe_server(merged_cfg)

    @app.get("/api/tasks")
    async def get_tasks_snapshot() -> dict[str, Any]:
        return active_task_runner.snapshot_payload()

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

    @app.get("/api/settings/perception")
    async def get_perception_settings() -> dict[str, Any]:
        return get_perception_settings_view(state.config)

    @app.post("/api/settings/perception")
    async def update_perception_settings(body: dict[str, Any] = Body(...)) -> JSONResponse:
        try:
            view = save_perception_settings(state.config, body)
            if state.perception is not None:
                state.perception.on_user_interaction()
                if "proactive_screen_enabled" in body:
                    state.perception.set_proactive_enabled(bool(body["proactive_screen_enabled"]))
            return JSONResponse(status_code=200, content=view)
        except ValueError as exc:
            return JSONResponse(status_code=422, content={"ok": False, "error": str(exc)})

    @app.post("/api/perception/action")
    async def perception_action(body: dict[str, Any] = Body(...)) -> JSONResponse:
        if state.perception is None:
            return JSONResponse(status_code=503, content={"ok": False, "error": "Perception unavailable"})
        action = str(body.get("action") or "").strip()
        try:
            result = await state.perception.handle_manual_action(action)
            return JSONResponse(status_code=200, content=result)
        except ValueError as exc:
            return JSONResponse(status_code=422, content={"ok": False, "error": str(exc)})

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

    def _resolve_accelerator_primary_vk(accel: str) -> int:
        """Map an Electron shortcut accelerator (e.g. `Alt+V`, `F4`, `Ctrl+Space`) to its trigger Win32 VK."""
        tokens = [t.strip().upper() for t in (accel or "").replace("-", "+").split("+") if t.strip()]
        modifiers = {
            "ALT",
            "OPTION",
            "CTRL",
            "CONTROL",
            "CMDORCTRL",
            "COMMANDORCONTROL",
            "SHIFT",
            "SUPER",
            "META",
            "WIN",
            "COMMAND",
            "CMD",
        }
        non_mod = [t for t in tokens if t not in modifiers]
        key = non_mod[-1] if non_mod else (tokens[-1] if tokens else "V")
        if len(key) == 1 and ("A" <= key <= "Z" or "0" <= key <= "9"):
            return ord(key)
        if key.startswith("F") and key[1:].isdigit():
            fn = int(key[1:])
            if 1 <= fn <= 24:
                return 0x70 + fn - 1
        named_vks = {
            "SPACE": 0x20,
            "TAB": 0x09,
            "CAPSLOCK": 0x14,
            "BACKQUOTE": 0xC0,
            "`": 0xC0,
            "~": 0xC0,
            "MINUS": 0xBD,
            "PLUS": 0xBB,
            "=": 0xBB,
            "[": 0xDB,
            "]": 0xDD,
            "\\": 0xDC,
            ";": 0xBA,
            "'": 0xDE,
            ",": 0xBC,
            ".": 0xBE,
            "/": 0xBF,
        }
        return named_vks.get(key, 0x56)  # Default VK_V (0x56)

    @app.get("/api/window/keystate")
    async def check_physical_keystate(accel: str = Query(default="Alt+V")) -> dict[str, Any]:
        """Return physical OS key-down state for Hold-to-Talk PTT release detection (zero keyboard hook)."""
        import sys as _sys

        vk = _resolve_accelerator_primary_vk(accel)
        if _sys.platform != "win32":
            return {"ok": True, "pressed": False, "vk": vk}
        import ctypes

        pressed = bool(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000)
        return {"ok": True, "pressed": pressed, "vk": vk}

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
        if not await _authorize_websocket_or_close(websocket, ws_path):
            return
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
                    elif msg.payload.target == "proactive_screen" and state.perception is not None:
                        state.perception.set_proactive_enabled(bool(msg.payload.value))
                elif isinstance(msg, UserTouchMessage):
                    if state.perception is not None:
                        state.perception.on_user_interaction()
                    t_expr, t_mot, t_text, t_ja = get_touch_reply_spec(
                        msg.payload.area,
                        locale=state.config.resolve_active_locale(),
                        persona_store=active_persona,
                    )
                    touch_perf = await active_router.emit_single_perform(
                        t_text,
                        spoken_text=t_ja,
                        expression=t_expr,
                        motion=t_mot,
                        utterance_id=_new_id("touch"),
                    )
                    await state.send_to_client(websocket, touch_perf)
                elif isinstance(msg, UserChatMessage):
                    if state.perception is not None:
                        state.perception.on_user_interaction()
                    tt = active_stt_manager.turn_taking
                    if (
                        (tt.active is not None and tt.active.task is not None and not tt.active.task.done())
                        or tt.assistant_playing
                    ):
                        await tt.interrupt_active(reason="user_chat", commit_spoken=True)
                    epoch = tt.begin_turn(msg.payload.text)
                    chat_task = asyncio.create_task(
                        _stream_guarded_chat(msg, epoch, target_ws=websocket),
                        name=f"kurisu-ws-chat-{epoch}",
                    )
                    tt.attach_task(epoch, chat_task)
                elif isinstance(msg, UserConfirmReplyMessage):
                    state.record_confirm_reply(msg)
                    if active_tool_approval.resolve_reply(msg):
                        # Tool write-approval reply: handled exclusively by ToolApprovalGate!
                        continue
                    if state.perception is not None:
                        state.perception.on_user_interaction()
                        replies = await state.perception.handle_confirm_reply(msg)
                        for reply_msg in replies:
                            await state.send_to_client(websocket, reply_msg)
        except WebSocketDisconnect:
            logger.info("WS client disconnected")
        finally:
            async with state._send_lock:
                state.connections.discard(websocket)
            logger.info("WS client removed (total=%d)", len(state.connections))

    @app.websocket("/ws/audio")
    async def audio_websocket_endpoint(websocket: WebSocket) -> None:
        if not await _authorize_websocket_or_close(websocket, "/ws/audio"):
            return
        await websocket.accept()
        async with active_stt_manager._send_lock:
            active_stt_manager.connections.add(websocket)
        try:
            await active_stt_manager._broadcast_status()
            while True:
                packet = await websocket.receive()
                if packet.get("type") == "websocket.disconnect":
                    break
                raw_bytes = packet.get("bytes")
                if raw_bytes is not None:
                    await active_stt_manager.handle_pcm_frame(raw_bytes)
                    continue
                raw_text = packet.get("text")
                if raw_text is not None:
                    import json as _json

                    try:
                        payload = _json.loads(raw_text)
                    except _json.JSONDecodeError:
                        continue
                    if isinstance(payload, dict):
                        await active_stt_manager.handle_control_frame(payload)
        except WebSocketDisconnect:
            pass
        finally:
            async with active_stt_manager._send_lock:
                active_stt_manager.connections.discard(websocket)
            if not active_stt_manager.connections:
                await active_stt_manager.stop()

    @app.websocket("/ws/tasks")
    async def tasks_websocket_endpoint(websocket: WebSocket) -> None:
        if not await _authorize_websocket_or_close(websocket, "/ws/tasks"):
            return
        await websocket.accept()
        async with active_task_runner._send_lock:
            active_task_runner.connections.add(websocket)
            try:
                await websocket.send_json(active_task_runner.snapshot_payload())
            except Exception:
                active_task_runner.connections.discard(websocket)
                return
        try:
            while True:
                packet = await websocket.receive()
                if packet.get("type") == "websocket.disconnect":
                    break
        except WebSocketDisconnect:
            pass
        finally:
            async with active_task_runner._send_lock:
                active_task_runner.connections.discard(websocket)

    return app


app = create_app()
