"""In-memory async Pomodoro / countdown timer manager triggering Kurisu alert reminders."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger("kurisu04.tools.pomodoro")

TimerCompleteCallback = Callable[[str, float], Awaitable[None]]


@dataclass
class TimerState:
    label: str
    duration_sec: float
    started_at: float
    ends_at: float


class PomodoroManager:
    """Single active in-memory countdown timer with async completion callback."""

    def __init__(self, *, on_complete: TimerCompleteCallback | None = None) -> None:
        self._on_complete = on_complete
        self._state: TimerState | None = None
        self._task: asyncio.Task[None] | None = None

    def set_on_complete(self, callback: TimerCompleteCallback) -> None:
        self._on_complete = callback

    def start(
        self,
        minutes: float = 25.0,
        *,
        label: str = "专注番茄钟",
        duration_sec: float | None = None,
    ) -> dict[str, Any]:
        """Start or replace the active countdown timer."""
        if duration_sec is not None:
            secs = max(0.01, float(duration_sec))
        else:
            secs = max(1.0, float(minutes) * 60.0)

        clean_label = (label or "专注番茄钟").strip()[:60]
        self.cancel()

        now = time.time()
        state = TimerState(
            label=clean_label,
            duration_sec=secs,
            started_at=now,
            ends_at=now + secs,
        )
        self._state = state

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            # No running event loop (e.g. pure synchronous unit call); keep state queryable.
            return self.status()

        async def _runner() -> None:
            try:
                await asyncio.sleep(secs)
            except asyncio.CancelledError:
                return
            self._state = None
            if self._on_complete is not None:
                try:
                    await self._on_complete(clean_label, secs)
                except Exception as exc:
                    logger.warning("Pomodoro completion callback failed: %s", exc)

        self._task = loop.create_task(_runner(), name="kurisu-pomodoro-timer")
        return self.status()

    def status(self) -> dict[str, Any]:
        if self._state is None:
            return {
                "active": False,
                "label": None,
                "remaining_sec": 0.0,
                "duration_sec": 0.0,
            }
        remaining = max(0.0, self._state.ends_at - time.time())
        return {
            "active": True,
            "label": self._state.label,
            "remaining_sec": round(remaining, 2),
            "duration_sec": round(self._state.duration_sec, 2),
            "ends_at": round(self._state.ends_at, 3),
        }

    def cancel(self) -> dict[str, Any]:
        had_active = self._state is not None
        prev_label = self._state.label if self._state is not None else None
        self._state = None
        if self._task is not None and not self._task.done():
            self._task.cancel()
        self._task = None
        return {"cancelled": had_active, "label": prev_label}

    async def stop(self) -> None:
        task = self._task
        self._state = None
        self._task = None
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
