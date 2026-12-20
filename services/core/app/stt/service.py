"""Runtime STT manager bridging `/ws/audio`, echo guard, providers, and TurnTaking."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import WebSocket

from app.config import RuntimeConfigStore
from app.stt.base import DisabledSTTProvider, STTProvider
from app.stt.echo_guard import SemanticEchoGuard
from app.stt.providers import (
    BailianRealtimeSTTProvider,
    LocalOfflineSTTProvider,
    SonioxRealtimeSTTProvider,
)
from app.stt.turn_taking import TurnTakingController

logger = logging.getLogger("kurisu04.stt.manager")

LaunchChatFn = Callable[[str, int], Awaitable[None]]


class STTManager:
    """Owns the active STT provider, `/ws/audio` sockets, SemanticEchoGuard & TurnTaking."""

    def __init__(
        self,
        config: RuntimeConfigStore,
        *,
        echo_guard: SemanticEchoGuard | None = None,
        turn_taking: TurnTakingController | None = None,
        provider_override: STTProvider | None = None,
        launch_chat: LaunchChatFn | None = None,
    ) -> None:
        self.config = config
        self.echo_guard = echo_guard or SemanticEchoGuard()
        self.turn_taking = turn_taking or TurnTakingController()
        self._provider_override = provider_override
        self._launch_chat = launch_chat

        self.connections: set[WebSocket] = set()
        self._send_lock = asyncio.Lock()
        self._assistant_mode: str = "idle"
        self._session_mode: str = str(config.get_stt_config().get("mode") or "auto")
        self._state: str = "disabled"
        self._detail: str = ""
        self._paused_reason: str = ""
        self._ptt_holding: bool = False
        self._ptt_segments: list[str] = []
        self._ptt_latest_partial: str = ""

        self.provider: STTProvider = self._build_provider()
        self._wire_provider(self.provider)
        self.turn_taking.set_callbacks(broadcast_interrupt=self.broadcast_json)

    def set_launch_chat(self, fn: LaunchChatFn) -> None:
        self._launch_chat = fn

    def _build_provider(self) -> STTProvider:
        if self._provider_override is not None:
            return self._provider_override
        stt_cfg = self.config.get_stt_config()
        if not bool(stt_cfg.get("enabled", False)):
            return DisabledSTTProvider()
        name = str(stt_cfg.get("provider") or "disabled").strip().lower()
        if name == "bailian":
            return BailianRealtimeSTTProvider(self.config)
        if name == "soniox":
            return SonioxRealtimeSTTProvider(self.config)
        if name == "local_offline":
            return LocalOfflineSTTProvider(self.config)
        return DisabledSTTProvider()

    def _wire_provider(self, provider: STTProvider) -> None:
        provider.on_transcript(self._on_provider_transcript)
        provider.on_status(self._on_provider_status)

    async def reload_from_config(self) -> None:
        """Hot-switch provider after `POST /api/settings/stt`."""
        await self.provider.stop_session()
        stt_cfg = self.config.get_stt_config()
        self._session_mode = str(stt_cfg.get("mode") or "auto")
        self.provider = self._build_provider()
        self._wire_provider(self.provider)
        if not bool(stt_cfg.get("enabled", False)):
            self._state = "disabled"
            self._detail = "语音听写已关闭"
        else:
            self._state = "idle"
            self._detail = f"已切换至 {self.provider.name}"
        await self._broadcast_status()

    async def broadcast_json(self, payload: dict[str, Any]) -> None:
        stale: list[WebSocket] = []
        async with self._send_lock:
            targets = list(self.connections)
            for ws in targets:
                try:
                    await ws.send_json(payload)
                except Exception:
                    stale.append(ws)
            for ws in stale:
                self.connections.discard(ws)

    async def _broadcast_status(self) -> None:
        await self.broadcast_json(
            {
                "type": "stt.status",
                "state": self._state,
                "provider": self.provider.name,
                "mode": self._session_mode,
                "detail": self._detail,
            }
        )

    async def _on_provider_status(self, state: str, detail: str) -> None:
        self._state = state
        self._detail = detail
        await self._broadcast_status()

    async def _on_provider_transcript(self, text: str, is_final: bool) -> None:
        # Semantic Echo Guard: drop loudspeaker self-echoes during auto mode.
        if self.echo_guard.should_drop_as_echo(text, mode=self._session_mode):
            logger.debug("Dropped loudspeaker self-echo transcript: %r", text)
            return

        # True Hold-to-Talk (`ptt` while key/button is held): accumulate all speech across pauses
        # and NEVER fire chat early until `audio.ptt_end` arrives!
        if self._session_mode == "ptt" and self._ptt_holding:
            if is_final:
                self._ptt_segments.append(text)
                self._ptt_latest_partial = ""
                preview = " ".join(self._ptt_segments).strip()
            else:
                self._ptt_latest_partial = text
                preview = " ".join([*self._ptt_segments, text]).strip()
            if preview:
                await self.broadcast_json(
                    {
                        "type": "stt.transcript",
                        "text": preview,
                        "is_final": False,
                    }
                )
            return

        await self.broadcast_json(
            {
                "type": "stt.transcript",
                "text": text,
                "is_final": is_final,
            }
        )

        # In auto mode, non-echo real speech words immediately hard-interrupt active speaking on onset!
        if not is_final:
            if self._session_mode == "auto":
                await self.turn_taking.notify_user_speech_onset(text, reason="speech_word")
            return
        if self._launch_chat is not None:
            reason = "ptt" if self._session_mode == "ptt" else "speech_word"
            await self.turn_taking.handle_user_speech(
                text,
                reason=reason,
                launch_chat=self._launch_chat,
            )

    def _should_pause_auto(self) -> str:
        if self._assistant_mode == "hibernated":
            return "休眠中已暂停听写"
        if self._assistant_mode == "companion_game":
            if bool(self.config.get_stt_config().get("pause_in_companion_game", True)):
                return "陪玩模式已自动暂停常驻听写（仍可按键说话）"
        return ""

    async def on_assistant_mode_changed(self, mode: str) -> None:
        """Pause/resume auto STT stream when entering/leaving `companion_game` or `hibernated`."""
        self._assistant_mode = mode
        if mode == "hibernated":
            self._paused_reason = "休眠中已暂停听写"
            if self.provider.is_active:
                await self.provider.stop_session()
            self._state = "idle"
            self._detail = self._paused_reason
            await self._broadcast_status()
            return

        if mode == "companion_game" and self._session_mode == "auto":
            reason = self._should_pause_auto()
            if reason:
                self._paused_reason = reason
                if self.provider.is_active:
                    await self.provider.stop_session()
                self._state = "idle"
                self._detail = reason
                await self._broadcast_status()
                return

        if self._paused_reason:
            self._paused_reason = ""
            if bool(self.config.get_stt_config().get("enabled", False)):
                self._state = "idle"
                self._detail = "已恢复听写就绪"
                await self._broadcast_status()

    async def handle_control_frame(self, data: dict[str, Any]) -> None:
        msg_type = str(data.get("type") or "").strip()
        if msg_type == "audio.session_start":
            mode = str(data.get("mode") or "auto").strip().lower()
            if mode not in ("auto", "ptt"):
                mode = "auto"
            sample_rate = int(data.get("sample_rate", 16000))
            self._session_mode = mode

            if self._assistant_mode == "hibernated":
                self._state = "idle"
                self._detail = "休眠中已暂停听写"
                await self._broadcast_status()
                return
            if mode == "auto" and self._should_pause_auto():
                self._state = "idle"
                self._detail = self._should_pause_auto()
                await self._broadcast_status()
                return
            if not bool(self.config.get_stt_config().get("enabled", False)):
                self._state = "disabled"
                self._detail = "请先在设置中启用语音听写"
                await self._broadcast_status()
                return

            if mode == "ptt":
                self._ptt_holding = True
                self._ptt_segments.clear()
                self._ptt_latest_partial = ""
                if self.echo_guard.playing:
                    await self.turn_taking.interrupt_active(reason="ptt", commit_spoken=True)
            else:
                self._ptt_holding = False
                self._ptt_segments.clear()
                self._ptt_latest_partial = ""
            await self.provider.start_session(mode=mode, sample_rate=sample_rate)
            return

        if msg_type == "audio.ptt_end":
            # Flush remaining words from provider while `_ptt_holding` captures final callback,
            # then immediately close upstream STT stream so PTT NEVER stays open in background!
            await self.provider.finish_utterance()
            was_holding = self._ptt_holding
            self._ptt_holding = False
            parts = list(self._ptt_segments)
            if self._ptt_latest_partial.strip():
                parts.append(self._ptt_latest_partial.strip())
            self._ptt_segments.clear()
            self._ptt_latest_partial = ""
            await self.provider.stop_session()

            full_text = " ".join(parts).strip()
            if full_text:
                await self.broadcast_json(
                    {
                        "type": "stt.transcript",
                        "text": full_text,
                        "is_final": True,
                    }
                )
                self._state = "idle"
                self._detail = "按键语音已发送"
                await self._broadcast_status()
                if self._launch_chat is not None:
                    await self.turn_taking.handle_user_speech(
                        full_text,
                        reason="ptt",
                        launch_chat=self._launch_chat,
                    )
            elif was_holding:
                self._state = "idle"
                self._detail = "已结束按键倾听"
                await self._broadcast_status()
            return

        if msg_type == "audio.session_stop":
            self._ptt_holding = False
            self._ptt_segments.clear()
            self._ptt_latest_partial = ""
            await self.provider.stop_session()
            self._state = "idle" if bool(self.config.get_stt_config().get("enabled", False)) else "disabled"
            self._detail = "听写已停止"
            await self._broadcast_status()
            return

        if msg_type == "audio.playback_state":
            playing = bool(data.get("playing", False))
            active_id = data.get("active_utterance_id")
            spoken_ids = data.get("spoken_utterance_ids") or []
            self.echo_guard.update_playback_state(
                playing=playing,
                active_utterance_id=str(active_id) if active_id else None,
                spoken_utterance_ids=spoken_ids if isinstance(spoken_ids, list) else [],
            )
            self.turn_taking.update_playback_state(
                playing=playing,
                active_utterance_id=str(active_id) if active_id else None,
                spoken_utterance_ids=spoken_ids if isinstance(spoken_ids, list) else [],
            )

    async def handle_pcm_frame(self, pcm_bytes: bytes) -> None:
        if not self.provider.is_active:
            return
        await self.provider.push_pcm(pcm_bytes)

    async def stop(self) -> None:
        await self.provider.stop_session()

    def health_status(self) -> dict[str, Any]:
        stt_cfg = self.config.get_stt_config()
        return {
            "enabled": bool(stt_cfg.get("enabled", False)),
            "provider": self.provider.name,
            "mode": self._session_mode,
            "state": self._state,
            "is_active": self.provider.is_active,
            "turn_epoch": self.turn_taking.turn_epoch,
            "audio_clients": len(self.connections),
        }
