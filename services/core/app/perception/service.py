"""Unified perception service coordinating screen diff/mosaic & fullscreen state machine."""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.config import REPO_ROOT, RuntimeConfigStore
from app.perception.fullscreen import (
    ForegroundInspector,
    FullscreenDetector,
    Win32ForegroundInspector,
)
from app.perception.screen import (
    ScreenCapturer,
    TimelineBuffer,
    Win32GdiScreenCapturer,
    is_privacy_blocked,
)
from app.prompts.kurisu import (
    get_companion_accept_ja,
    get_companion_accept_reply,
    get_companion_exit_ja,
    get_companion_exit_reply,
    get_hibernate_goodbye_ja,
    get_hibernate_goodbye_reply,
    get_welcome_back_ja,
    get_welcome_back_reply,
)
from app.protocol import (
    AssistantConfirmPromptMessage,
    AssistantConfirmPromptPayload,
    AssistantStateMessage,
    AssistantStatePayload,
    OutboundMessage,
    UserConfirmReplyMessage,
    WindowControlMessage,
    WindowControlPayload,
)

logger = logging.getLogger("kurisu04.perception")

DEFAULT_PREFS_PATH = REPO_ROOT / "services" / "core" / "data" / "app_preferences.json"
BroadcastFn = Callable[[OutboundMessage], Awaitable[int]]

# Banter frequency tier profiles:
# - "high": lively companion (~25s in game / ~35s on desktop, 2 frames @ 6s sampling)
# - "normal": balanced natural companion (~40s in game / ~65s on desktop, 2 frames @ 8s sampling)
# - "quiet": low-distraction (~90s in game / ~180s on desktop, 3 frames @ 12s sampling)
BANTER_FREQUENCY_PRESETS: dict[str, dict[str, float | int]] = {
    "high": {
        "sample_interval_sec": 6.0,
        "diff_threshold": 0.035,
        "min_changed_frames": 2,
        "daily_cooldown_sec": 35.0,
        "companion_cooldown_sec": 25.0,
    },
    "normal": {
        "sample_interval_sec": 8.0,
        "diff_threshold": 0.05,
        "min_changed_frames": 2,
        "daily_cooldown_sec": 65.0,
        "companion_cooldown_sec": 40.0,
    },
    "quiet": {
        "sample_interval_sec": 12.0,
        "diff_threshold": 0.07,
        "min_changed_frames": 3,
        "daily_cooldown_sec": 180.0,
        "companion_cooldown_sec": 90.0,
    },
}


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _now() -> float:
    return round(time.time(), 3)


class AppPreferenceStore:
    """Lazy JSON store persisting `remember_for_app` choices (never creates file until saved)."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path is not None else DEFAULT_PREFS_PATH
        self._data: dict[str, str] | None = None

    def _ensure_loaded(self) -> dict[str, str]:
        if self._data is not None:
            return self._data
        if self.path.is_file():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    self._data = {
                        str(k).strip().lower(): str(v)
                        for k, v in raw.items()
                        if v in ("yes", "no")
                    }
                    return self._data
            except Exception as exc:
                logger.warning("Failed to load app preferences (%s); starting fresh", exc)
        self._data = {}
        return self._data

    def get(self, process_name: str | None) -> str | None:
        key = (process_name or "").strip().lower()
        if not key:
            return None
        return self._ensure_loaded().get(key)

    def set(self, process_name: str | None, choice: str) -> None:
        key = (process_name or "").strip().lower()
        if not key or choice not in ("yes", "no"):
            return
        data = self._ensure_loaded()
        data[key] = choice
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


@dataclass
class PendingPromptContext:
    prompt_id: str
    app_name: str
    process_name: str
    pid: int
    created_at: float


class PerceptionService:
    """Coordinates proactive screen watching, anti-annoyance silence, and game companion mode."""

    def __init__(
        self,
        config: RuntimeConfigStore,
        router: Any,
        *,
        memory_engine: Any = None,
        broadcast: BroadcastFn | None = None,
        capturer: ScreenCapturer | None = None,
        inspector: ForegroundInspector | None = None,
        prefs_store: AppPreferenceStore | None = None,
        now_fn: Callable[[], float] | None = None,
    ) -> None:
        self.config = config
        self.router = router
        self.memory_engine = memory_engine
        self._broadcast = broadcast
        self.capturer: ScreenCapturer = capturer or Win32GdiScreenCapturer()
        self.inspector: ForegroundInspector = inspector or Win32ForegroundInspector()
        self.prefs_store: AppPreferenceStore = prefs_store or AppPreferenceStore()
        self._now_fn = now_fn or time.time

        p_cfg = self.config.get_perception_config()
        self.timeline = TimelineBuffer(
            max_frames=int(p_cfg.get("timeline_max_frames", 6)),
            thumb_width=int(p_cfg.get("thumbnail_width", 320)),
            thumb_height=int(p_cfg.get("thumbnail_height", 180)),
        )
        self.detector = FullscreenDetector()

        # State machine: "idle" | "prompting" | "companion_game" | "hibernated"
        self.mode: str = "idle"
        self.pending_prompt: PendingPromptContext | None = None
        self.tracked_app_name: str | None = None
        self.tracked_process_name: str | None = None
        self.tracked_pid: int | None = None

        # Anti-annoyance & rate-limit state
        self.changed_frames_since_send: int = 0
        self.last_sent_ts: float = 0.0
        self.unanswered_proactive_count: int = 0
        self.silenced_until_ts: float = 0.0

        self._stop_event: asyncio.Event | None = None
        self._screen_task: asyncio.Task[None] | None = None
        self._fullscreen_task: asyncio.Task[None] | None = None

    def set_broadcast(self, fn: BroadcastFn) -> None:
        self._broadcast = fn

    async def _emit(self, msg: OutboundMessage) -> None:
        if self._broadcast is not None:
            await self._broadcast(msg)

    def _persona_store(self):
        return getattr(self.router, "persona_store", None)

    def on_user_interaction(self) -> None:
        """Reset unanswered proactive counter and cancel active silence period on user activity."""
        self.unanswered_proactive_count = 0
        self.silenced_until_ts = 0.0

    def set_proactive_enabled(self, enabled: bool) -> None:
        """Sync live toggle from `system.toggle(proactive_screen)`."""
        if enabled:
            self.on_user_interaction()
        else:
            self.changed_frames_since_send = 0
            self.timeline.clear()

    def _banter_frequency(self, p_cfg: dict[str, Any] | None = None) -> str:
        cfg = p_cfg if p_cfg is not None else self.config.get_perception_config()
        freq = str(cfg.get("banter_frequency", "normal") or "normal").strip().lower()
        return freq if freq in BANTER_FREQUENCY_PRESETS else "normal"

    def _effective_sample_interval(self) -> float:
        p_cfg = self.config.get_perception_config()
        freq = self._banter_frequency(p_cfg)
        if freq in ("high", "quiet"):
            return float(BANTER_FREQUENCY_PRESETS[freq]["sample_interval_sec"])
        return max(1.0, float(p_cfg.get("sample_interval_sec", 8.0)))

    def _proactive_enabled(self) -> bool:
        return bool(self.config.snapshot()["runtime"].get("proactive_screen", False))

    def _game_mode_device(self) -> str:
        emb_cfg = self.config.raw().get("embedding", {}) or {}
        return str(emb_cfg.get("game_mode_device", "cpu_onnx") or "cpu_onnx").strip()

    def _switch_embedding_for_game(self, enter: bool) -> None:
        if self.memory_engine is None:
            return
        try:
            if enter:
                self.memory_engine.set_embedding_device(self._game_mode_device())
                logger.info("Memory embedding switched to game mode device: %s", self._game_mode_device())
            else:
                if hasattr(self.memory_engine, "restore_embedding_device"):
                    self.memory_engine.restore_embedding_device()
                else:
                    default_dev = str(
                        (self.config.raw().get("embedding", {}) or {}).get("device", "auto") or "auto"
                    )
                    self.memory_engine.set_embedding_device(default_dev)
                logger.info("Memory embedding restored from game mode")
        except Exception as exc:
            logger.warning("Failed to switch embedding device (enter=%s): %s", enter, exc)

    async def _build_perform(
        self,
        text: str,
        *,
        spoken_text: str | None = None,
        expression: str | None = None,
        motion: str | None = None,
    ) -> OutboundMessage:
        if hasattr(self.router, "emit_single_perform"):
            return await self.router.emit_single_perform(
                text,
                spoken_text=spoken_text,
                expression=expression,
                motion=motion,
            )
        from app.protocol import AssistantPerformMessage, AssistantPerformPayload

        return AssistantPerformMessage(
            id=_new_id("srv"),
            ts=_now(),
            payload=AssistantPerformPayload(
                utterance_id=_new_id("perc"),
                text_chunk=text,
                expression=expression,
                motion=motion,
                mode="bubble_only",
                is_final=True,
            ),
        )

    async def _enter_companion_mode(
        self,
        *,
        app_name: str,
        process_name: str,
        pid: int,
    ) -> list[OutboundMessage]:
        self.mode = "companion_game"
        self.pending_prompt = None
        self.tracked_app_name = app_name
        self.tracked_process_name = process_name
        self.tracked_pid = pid
        # Entering companion_game is an explicit user invitation -> always lift any silence lock!
        self.on_user_interaction()
        if process_name or pid:
            self.detector.register_dismissed(process_name, pid)
        self._switch_embedding_for_game(True)
        # Fresh timeline for companion session
        self.timeline.clear()
        self.changed_frames_since_send = 0

        reply_text = get_companion_accept_reply(
            app_name,
            persona_store=self._persona_store(),
            locale=self.config.resolve_active_locale(),
        )
        perf = await self._build_perform(
            reply_text,
            spoken_text=get_companion_accept_ja(self._persona_store()),
            expression="pleased",
            motion="nod",
        )
        return [
            AssistantStateMessage(
                id=_new_id("srv"),
                ts=_now(),
                payload=AssistantStatePayload(status="companion_game"),
            ),
            WindowControlMessage(
                id=_new_id("srv"),
                ts=_now(),
                payload=WindowControlPayload(action="move_to_corner"),
            ),
            perf,
        ]

    async def _enter_hibernate_mode(
        self,
        *,
        app_name: str,
        process_name: str,
        pid: int,
    ) -> list[OutboundMessage]:
        self.mode = "hibernated"
        self.pending_prompt = None
        self.tracked_app_name = app_name
        self.tracked_process_name = process_name
        self.tracked_pid = pid
        if process_name or pid:
            self.detector.register_dismissed(process_name, pid)
        self.timeline.clear()
        self.changed_frames_since_send = 0
        # Non-blocking flush of pre-game draft turns into long-term memory.
        if (
            self.memory_engine is not None
            and hasattr(self.memory_engine, "flush_pending")
            and len(getattr(self.memory_engine, "buffer", ())) > 0
        ):
            try:
                asyncio.create_task(
                    self.memory_engine.flush_pending(timeout_sec=6.0),
                    name="kurisu-hibernate-memory-flush",
                )
            except RuntimeError:
                pass

        reply_text = get_hibernate_goodbye_reply(
            app_name,
            persona_store=self._persona_store(),
            locale=self.config.resolve_active_locale(),
        )
        perf = await self._build_perform(
            reply_text,
            spoken_text=get_hibernate_goodbye_ja(self._persona_store()),
            expression="soft",
            motion="hello",
        )
        return [
            perf,
            AssistantStateMessage(
                id=_new_id("srv"),
                ts=_now(),
                payload=AssistantStatePayload(status="hibernated"),
            ),
            WindowControlMessage(
                id=_new_id("srv"),
                ts=_now(),
                payload=WindowControlPayload(action="hide_hibernate"),
            ),
        ]

    async def tick_screen(self, now_ts: float | None = None) -> dict[str, Any]:
        """Run one in-memory screen sampling, privacy/anti-cheat filter, diff, and mosaic tick."""
        now = self._now_fn() if now_ts is None else float(now_ts)
        if self.mode == "hibernated":
            return {"action": "skipped", "reason": "hibernated"}

        companion_active = self.mode == "companion_game"
        if not self._proactive_enabled() and not companion_active:
            return {"action": "skipped", "reason": "proactive_disabled"}

        if now < self.silenced_until_ts:
            return {
                "action": "skipped",
                "reason": "silenced",
                "silence_remaining_sec": round(self.silenced_until_ts - now, 1),
            }

        p_cfg = self.config.get_perception_config()
        freq = self._banter_frequency(p_cfg)
        tier = BANTER_FREQUENCY_PRESETS[freq]
        blacklist = list(p_cfg.get("privacy_window_blacklist") or [])
        fg = self.inspector.get_foreground()
        if is_privacy_blocked(fg, blacklist):
            return {"action": "skipped", "reason": "privacy_blacklist"}

        rgb = self.capturer.capture_rgb()
        if rgb is None:
            return {"action": "skipped", "reason": "capture_failed"}

        eff_diff = (
            float(tier["diff_threshold"])
            if freq in ("high", "quiet")
            else float(p_cfg.get("diff_threshold", tier["diff_threshold"]))
        )
        accepted, reason, metric = self.timeline.push_if_changed(
            rgb,
            now_ts=now,
            diff_threshold=eff_diff,
            black_frame_luma_max=float(p_cfg.get("black_frame_luma_max", 6.0)),
            white_frame_luma_min=float(p_cfg.get("white_frame_luma_min", 249.0)),
        )
        if not accepted:
            return {"action": "dropped", "reason": reason, "metric": metric}

        self.changed_frames_since_send += 1
        if freq in ("high", "quiet"):
            min_changed = int(tier["min_changed_frames"])
            cooldown = float(
                tier["companion_cooldown_sec"] if companion_active else tier["daily_cooldown_sec"]
            )
        else:
            min_changed = max(1, int(p_cfg.get("min_changed_frames_to_send", tier["min_changed_frames"])))
            base_cooldown = max(1.0, float(p_cfg.get("send_cooldown_sec", tier["daily_cooldown_sec"])))
            cooldown = max(20.0, min(base_cooldown, float(tier["companion_cooldown_sec"]))) if companion_active else base_cooldown

        if self.changed_frames_since_send < min_changed:
            return {
                "action": "buffered",
                "timeline_frames": len(self.timeline),
                "changed_frames_since_send": self.changed_frames_since_send,
                "metric": metric,
            }

        if self.last_sent_ts > 0.0 and (now - self.last_sent_ts) < cooldown:
            return {
                "action": "cooldown",
                "timeline_frames": len(self.timeline),
                "cooldown_remaining_sec": round(cooldown - (now - self.last_sent_ts), 1),
            }

        mosaic_b64 = self.timeline.build_mosaic_png_b64()
        if not mosaic_b64:
            return {"action": "skipped", "reason": "empty_mosaic"}

        frame_count = len(self.timeline)
        self.changed_frames_since_send = 0
        self.last_sent_ts = now

        if not hasattr(self.router, "generate_proactive_screen_comment"):
            return {"action": "skipped", "reason": "router_unsupported"}

        reply = await self.router.generate_proactive_screen_comment(
            mosaic_b64,
            companion_mode=companion_active,
            frame_count=frame_count,
            banter_frequency=freq,
        )
        if reply is None or reply.silent or not (reply.text or "").strip():
            return {"action": "silent", "frame_count": frame_count}

        # Emit speaking -> perform -> restore idle/companion_game.
        await self._emit(
            AssistantStateMessage(
                id=_new_id("srv"),
                ts=_now(),
                payload=AssistantStatePayload(status="speaking"),
            )
        )
        perf_msg = await self._build_perform(
            reply.text,
            spoken_text=reply.spoken_text,
            expression=reply.expression or ("pleased" if companion_active else "calm"),
            motion=reply.motion or ("notice" if companion_active else "tilt"),
        )
        await self._emit(perf_msg)
        restore_status = "companion_game" if self.mode == "companion_game" else "idle"
        await self._emit(
            AssistantStateMessage(
                id=_new_id("srv"),
                ts=_now(),
                payload=AssistantStatePayload(status=restore_status),
            )
        )

        # Record ONLY to short-term Layer 0 buffer (NEVER archived to long-term SQLite).
        if hasattr(self.router, "record_proactive_turn"):
            self.router.record_proactive_turn(
                f"（主动观察画面 {frame_count} 帧）",
                reply.text,
            )

        # Track unanswered proactive wakes; default `max_unanswered_proactive_wakes = 0` disables
        # auto-silence completely so Kurisu keeps accompanying a busy player without requiring replies.
        self.unanswered_proactive_count += 1
        max_unanswered = int(p_cfg.get("max_unanswered_proactive_wakes", 0))
        silence_sec = max(60.0, float(p_cfg.get("proactive_silence_seconds", 1200)))
        entered_silence = False
        if max_unanswered > 0 and self.unanswered_proactive_count >= max_unanswered:
            self.silenced_until_ts = now + silence_sec
            entered_silence = True

        return {
            "action": "spoke",
            "frame_count": frame_count,
            "text": reply.text,
            "unanswered_count": self.unanswered_proactive_count,
            "entered_silence": entered_silence,
        }

    async def tick_fullscreen(self, now_ts: float | None = None) -> dict[str, Any]:
        """Run one fullscreen game / focus app detection or tracked-process exit poll."""
        now = self._now_fn() if now_ts is None else float(now_ts)

        # 1. Monitor tracked process exit in companion_game or hibernated mode.
        if self.mode in ("companion_game", "hibernated") and (
            self.tracked_pid or self.tracked_process_name
        ):
            alive = self.inspector.is_process_alive(self.tracked_pid, self.tracked_process_name)
            if not alive:
                prev_mode = self.mode
                app_label = self.tracked_app_name or self.tracked_process_name or "刚才的程序"
                proc = self.tracked_process_name or ""
                pid = self.tracked_pid or 0
                self.detector.clear_dismissed(proc, pid)
                self.tracked_app_name = None
                self.tracked_process_name = None
                self.tracked_pid = None
                self.mode = "idle"
                self.timeline.clear()
                self.changed_frames_since_send = 0

                if prev_mode == "companion_game":
                    self._switch_embedding_for_game(False)
                    welcome = get_companion_exit_reply(
                        app_label,
                        persona_store=self._persona_store(),
                        locale=self.config.resolve_active_locale(),
                    )
                    await self._emit(
                        AssistantStateMessage(
                            id=_new_id("srv"),
                            ts=_now(),
                            payload=AssistantStatePayload(status="idle"),
                        )
                    )
                    await self._emit(
                        await self._build_perform(
                            welcome,
                            spoken_text=get_companion_exit_ja(),
                            expression="soft",
                            motion="hello",
                        )
                    )
                    return {"action": "companion_exited", "app_name": app_label}

                welcome = get_welcome_back_reply(
                    app_label,
                    persona_store=self._persona_store(),
                    locale=self.config.resolve_active_locale(),
                )
                await self._emit(
                    WindowControlMessage(
                        id=_new_id("srv"),
                        ts=_now(),
                        payload=WindowControlPayload(action="restore_show"),
                    )
                )
                await self._emit(
                    AssistantStateMessage(
                        id=_new_id("srv"),
                        ts=_now(),
                        payload=AssistantStatePayload(status="idle"),
                    )
                )
                await self._emit(
                    await self._build_perform(
                        welcome,
                        spoken_text=get_welcome_back_ja(self._persona_store()),
                        expression="pleased",
                        motion="hello",
                    )
                )
                return {"action": "hibernate_auto_restored", "app_name": app_label}

            return {"action": "tracking", "mode": self.mode, "app_name": self.tracked_app_name}

        p_cfg = self.config.get_perception_config()
        if not bool(p_cfg.get("fullscreen_check_enabled", True)):
            return {"action": "skipped", "reason": "fullscreen_disabled"}

        if self.mode != "idle":
            return {"action": "skipped", "reason": f"busy_{self.mode}"}

        fg = self.inspector.get_foreground()
        trigger = self.detector.observe(
            fg,
            now_ts=now,
            debounce_sec=float(p_cfg.get("fullscreen_debounce_sec", 4.0)),
            focus_app_processes=list(p_cfg.get("focus_app_processes") or []),
            ignore_processes=list(p_cfg.get("fullscreen_ignore_processes") or []),
            privacy_blacklist=list(p_cfg.get("privacy_window_blacklist") or []),
        )
        if trigger is None:
            return {"action": "idle"}

        remembered = self.prefs_store.get(trigger.process_name)
        if remembered == "yes":
            for msg in await self._enter_companion_mode(
                app_name=trigger.app_name,
                process_name=trigger.process_name,
                pid=trigger.pid,
            ):
                await self._emit(msg)
            return {"action": "auto_companion", "app_name": trigger.app_name}
        if remembered == "no":
            for msg in await self._enter_hibernate_mode(
                app_name=trigger.app_name,
                process_name=trigger.process_name,
                pid=trigger.pid,
            ):
                await self._emit(msg)
            return {"action": "auto_hibernate", "app_name": trigger.app_name}

        # Build natural Kurisu prompt via Slot C (with PersonaStore template fallback).
        prompt_id = _new_id("fs")
        if hasattr(self.router, "generate_fullscreen_confirm_text"):
            question = await self.router.generate_fullscreen_confirm_text(trigger.app_name)
        else:
            question = f"检测到你切到 {trigger.app_name} 了。要我留在角落一起看，还是先安静退下？"

        timeout_sec = max(5, min(120, int(p_cfg.get("confirm_prompt_timeout_sec", 20))))
        default_choice = str(p_cfg.get("confirm_default_choice", "no"))
        if default_choice not in ("yes", "no"):
            default_choice = "no"

        self.mode = "prompting"
        self.pending_prompt = PendingPromptContext(
            prompt_id=prompt_id,
            app_name=trigger.app_name,
            process_name=trigger.process_name,
            pid=trigger.pid,
            created_at=now,
        )
        loc = self.config.resolve_active_locale()
        yes_lbl = "[F8] Watch together" if loc == "en" else ("[F8] 一緒に見る" if loc == "ja" else "[F8] 一起玩")
        no_lbl = "[F9] Rest quietly" if loc == "en" else ("[F9] 少し休む" if loc == "ja" else "[F9] 先去休息")
        prompt_msg = AssistantConfirmPromptMessage(
            id=_new_id("srv"),
            ts=_now(),
            payload=AssistantConfirmPromptPayload(
                prompt_id=prompt_id,
                app_name=trigger.app_name,
                text=question,
                yes_label=yes_lbl,
                no_label=no_lbl,
                timeout_sec=timeout_sec,
                default_choice=default_choice,
            ),
        )
        await self._emit(prompt_msg)
        return {
            "action": "prompted",
            "prompt_id": prompt_id,
            "app_name": trigger.app_name,
            "match_reason": trigger.match_reason,
        }

    async def handle_confirm_reply(self, msg: UserConfirmReplyMessage) -> list[OutboundMessage]:
        """Handle `user.confirm_reply` and transition state machine accordingly."""
        ctx = self.pending_prompt
        if ctx is not None and ctx.prompt_id == msg.payload.prompt_id:
            app_name = ctx.app_name
            proc_name = ctx.process_name
            pid = ctx.pid
        else:
            app_name = self.tracked_app_name or "当前程序"
            proc_name = self.tracked_process_name or ""
            pid = self.tracked_pid or 0

        if msg.payload.remember_for_app and proc_name:
            self.prefs_store.set(proc_name, msg.payload.choice)

        if msg.payload.choice == "yes":
            return await self._enter_companion_mode(
                app_name=app_name,
                process_name=proc_name,
                pid=pid,
            )
        return await self._enter_hibernate_mode(
            app_name=app_name,
            process_name=proc_name,
            pid=pid,
        )

    async def handle_manual_action(self, action: str) -> dict[str, Any]:
        """Handle `POST /api/perception/action` (`wake_restore` | `exit_companion` | `sleep_hibernate`)."""
        if action not in ("wake_restore", "exit_companion", "sleep_hibernate"):
            raise ValueError(f"Unsupported perception action: {action!r}")

        if action == "sleep_hibernate":
            if self.mode == "hibernated":
                return {"ok": True, "mode": "hibernated", "changed": False}

            prev_mode = self.mode
            if prev_mode == "companion_game":
                self._switch_embedding_for_game(False)

            app_name = self.tracked_app_name or ""
            proc_name = self.tracked_process_name or ""
            pid = self.tracked_pid or 0

            if not (proc_name or pid) and self.pending_prompt is not None:
                app_name = self.pending_prompt.app_name
                proc_name = self.pending_prompt.process_name
                pid = self.pending_prompt.pid

            # If currently in ordinary idle, check if a fullscreen/focus game is in foreground
            # so closing that game later will still automatically wake Kurisu back up!
            if not (proc_name or pid):
                p_cfg = self.config.get_perception_config()
                fg = self.inspector.get_foreground()
                reason = self.detector.match_reason(
                    fg,
                    focus_app_processes=list(p_cfg.get("focus_app_processes") or []),
                    ignore_processes=list(p_cfg.get("fullscreen_ignore_processes") or []),
                    privacy_blacklist=list(p_cfg.get("privacy_window_blacklist") or []),
                )
                if reason is not None and fg is not None:
                    app_name = (fg.title or "").strip()[:48] or fg.process_name or "当前游戏"
                    proc_name = fg.process_name or ""
                    pid = int(fg.pid)

            label_for_reply = app_name or "专注"
            msgs = await self._enter_hibernate_mode(
                app_name=label_for_reply,
                process_name=proc_name,
                pid=pid,
            )
            if not (proc_name or pid):
                # Pure desktop manual hibernate: keep tracked process empty so she stays asleep until Ctrl+Alt+K / Tray wake
                self.tracked_app_name = None
                self.tracked_process_name = None
                self.tracked_pid = None

            for m in msgs:
                await self._emit(m)
            return {
                "ok": True,
                "mode": "hibernated",
                "changed": True,
                "previous_mode": prev_mode,
                "tracked_app": self.tracked_app_name,
            }

        if self.mode == "idle":
            return {"ok": True, "mode": "idle", "changed": False}

        prev_mode = self.mode
        app_label = self.tracked_app_name or self.tracked_process_name or "刚才的程序"
        if self.tracked_process_name or self.tracked_pid:
            # Keep dismissed so the still-open app won't immediately re-prompt.
            self.detector.register_dismissed(
                self.tracked_process_name or "",
                self.tracked_pid or 0,
            )
        self.pending_prompt = None
        self.tracked_app_name = None
        self.tracked_process_name = None
        self.tracked_pid = None
        self.mode = "idle"
        self.timeline.clear()
        self.changed_frames_since_send = 0

        if prev_mode == "companion_game":
            self._switch_embedding_for_game(False)
            text = get_companion_exit_reply(
                app_label,
                persona_store=self._persona_store(),
                locale=self.config.resolve_active_locale(),
            )
            await self._emit(
                AssistantStateMessage(
                    id=_new_id("srv"),
                    ts=_now(),
                    payload=AssistantStatePayload(status="idle"),
                )
            )
            await self._emit(
                await self._build_perform(
                    text,
                    spoken_text=get_companion_exit_ja(),
                    expression="soft",
                    motion="nod",
                )
            )
            return {"ok": True, "mode": "idle", "changed": True, "previous_mode": prev_mode}

        if prev_mode == "hibernated":
            text = get_welcome_back_reply(
                app_label,
                persona_store=self._persona_store(),
                locale=self.config.resolve_active_locale(),
            )
            await self._emit(
                WindowControlMessage(
                    id=_new_id("srv"),
                    ts=_now(),
                    payload=WindowControlPayload(action="restore_show"),
                )
            )
            await self._emit(
                AssistantStateMessage(
                    id=_new_id("srv"),
                    ts=_now(),
                    payload=AssistantStatePayload(status="idle"),
                )
            )
            await self._emit(
                await self._build_perform(
                    text,
                    spoken_text=get_welcome_back_ja(self._persona_store()),
                    expression="pleased",
                    motion="hello",
                )
            )
            return {"ok": True, "mode": "idle", "changed": True, "previous_mode": prev_mode}

        # prev_mode == "prompting"
        await self._emit(
            AssistantStateMessage(
                id=_new_id("srv"),
                ts=_now(),
                payload=AssistantStatePayload(status="idle"),
            )
        )
        return {"ok": True, "mode": "idle", "changed": True, "previous_mode": prev_mode}

    def health_status(self, now_ts: float | None = None) -> dict[str, Any]:
        """Secret-free read-only summary exposed by `/health`."""
        now = self._now_fn() if now_ts is None else float(now_ts)
        rem = max(0.0, self.silenced_until_ts - now)
        p_cfg = self.config.get_perception_config()
        return {
            "mode": self.mode,
            "proactive_screen_enabled": self._proactive_enabled(),
            "banter_frequency": self._banter_frequency(p_cfg),
            "fullscreen_check_enabled": bool(p_cfg.get("fullscreen_check_enabled", True)),
            "timeline_frames": len(self.timeline),
            "changed_frames_since_send": self.changed_frames_since_send,
            "unanswered_proactive_count": self.unanswered_proactive_count,
            "silenced": rem > 0.0,
            "silence_remaining_sec": round(rem, 1),
            "tracked_app": self.tracked_app_name,
            "tracked_pid": self.tracked_pid,
        }

    async def start(self) -> None:
        if self._screen_task is not None and not self._screen_task.done():
            return
        self._stop_event = asyncio.Event()

        async def _screen_loop() -> None:
            assert self._stop_event is not None
            while not self._stop_event.is_set():
                interval = self._effective_sample_interval()
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=interval)
                    break
                except asyncio.TimeoutError:
                    try:
                        await self.tick_screen()
                    except Exception as exc:
                        logger.warning("Proactive screen loop error: %s", exc)

        async def _fullscreen_loop() -> None:
            assert self._stop_event is not None
            while not self._stop_event.is_set():
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=1.0)
                    break
                except asyncio.TimeoutError:
                    try:
                        await self.tick_fullscreen()
                    except Exception as exc:
                        logger.warning("Fullscreen monitor loop error: %s", exc)

        self._screen_task = asyncio.create_task(_screen_loop(), name="kurisu-screen-perception")
        self._fullscreen_task = asyncio.create_task(
            _fullscreen_loop(), name="kurisu-fullscreen-monitor"
        )

    async def stop(self) -> None:
        if self._stop_event is not None:
            self._stop_event.set()
        for task in (self._screen_task, self._fullscreen_task):
            if task is not None:
                try:
                    await asyncio.wait_for(task, timeout=2.0)
                except (asyncio.TimeoutError, asyncio.CancelledError):
                    task.cancel()
        self._screen_task = None
        self._fullscreen_task = None
