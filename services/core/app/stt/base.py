"""Reserved STT abstraction and default disabled stub (Phase 0-4 Parking Lot)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from typing import Any

WakeWordCallback = Callable[[str], Awaitable[None] | None]
TranscriptCallback = Callable[[str, bool], Awaitable[None] | None]


class STTProvider(ABC):
    """Abstract speech-to-text / wake-word interface reserved for future phases."""

    name: str = "base"

    @property
    @abstractmethod
    def is_active(self) -> bool:
        """Return True when microphone listening is actively running."""

    @abstractmethod
    async def start_listening(self) -> None:
        """Start capturing microphone audio for wake-word/ASR detection."""

    @abstractmethod
    async def stop_listening(self) -> None:
        """Stop capturing microphone audio and release hardware resources."""

    @abstractmethod
    def on_wake_word(self, callback: WakeWordCallback) -> None:
        """Register callback invoked when the wake word is detected."""

    @abstractmethod
    def on_transcript(self, callback: TranscriptCallback) -> None:
        """Register callback invoked with `(text, is_final)` transcripts."""

    def health_status(self) -> dict[str, Any]:
        return {
            "enabled": False,
            "provider": self.name,
            "is_active": self.is_active,
        }


class DisabledSTTProvider(STTProvider):
    """Default no-op STT stub that never accesses any microphone."""

    name = "disabled"

    def __init__(self) -> None:
        self._wake_callbacks: list[WakeWordCallback] = []
        self._transcript_callbacks: list[TranscriptCallback] = []

    @property
    def is_active(self) -> bool:
        return False

    async def start_listening(self) -> None:
        # Intentionally no-op: STT stays off by default in Phase 0-4.
        return None

    async def stop_listening(self) -> None:
        return None

    def on_wake_word(self, callback: WakeWordCallback) -> None:
        self._wake_callbacks.append(callback)

    def on_transcript(self, callback: TranscriptCallback) -> None:
        self._transcript_callbacks.append(callback)

    def health_status(self) -> dict[str, Any]:
        return {
            "enabled": False,
            "provider": self.name,
            "is_active": False,
        }
