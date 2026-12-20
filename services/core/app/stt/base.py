"""Pluggable STT abstraction and default disabled stub (v2.0 Phase 5)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from typing import Any

WakeWordCallback = Callable[[str], Awaitable[None] | None]
TranscriptCallback = Callable[[str, bool], Awaitable[None] | None]
StatusCallback = Callable[[str, str], Awaitable[None] | None]

KURISU_HOTWORDS: tuple[str, ...] = (
    "牧濑红莉栖",
    "克里斯蒂娜",
    "红莉栖",
    "冈部",
    "Makise Kurisu",
    "Kurisu",
    "Christina",
    "Amadeus",
    "Dr Pepper",
    "Okabe",
    "牧瀬紅莉栖",
    "クリスティーナ",
    "アマデウス",
    "紅莉栖",
    "岡部",
)


class STTProvider(ABC):
    """Abstract streaming speech-to-text interface fed by frontend Chromium AEC3 PCM."""

    name: str = "base"

    @property
    @abstractmethod
    def is_active(self) -> bool:
        """Return True when an STT streaming/capture session is actively running."""

    @abstractmethod
    async def start_listening(self) -> None:
        """Start an STT session (defaults to `auto` mode at `16000Hz`)."""

    @abstractmethod
    async def stop_listening(self) -> None:
        """Stop listening and release any upstream WebSocket/HTTP resources."""

    @abstractmethod
    def on_wake_word(self, callback: WakeWordCallback) -> None:
        """Register callback invoked when a wake word is detected."""

    @abstractmethod
    def on_transcript(self, callback: TranscriptCallback) -> None:
        """Register callback invoked with `(text, is_final)` transcripts."""

    def on_status(self, callback: StatusCallback) -> None:
        """Optional callback invoked with `(state, detail)` status transitions."""
        return None

    async def start_session(self, *, mode: str = "auto", sample_rate: int = 16000) -> None:
        """Open a streaming session for `16kHz s16le mono PCM` frames."""
        await self.start_listening()

    async def push_pcm(self, pcm_bytes: bytes) -> None:
        """Feed one raw `16000Hz 16-bit LE mono PCM` chunk (typically ~100ms = 3200 bytes)."""
        return None

    async def finish_utterance(self) -> None:
        """Flush current utterance immediately (called on `audio.ptt_end`)."""
        return None

    async def stop_session(self) -> None:
        """Close the active streaming session cleanly."""
        await self.stop_listening()

    def health_status(self) -> dict[str, Any]:
        return {
            "enabled": False,
            "provider": self.name,
            "is_active": self.is_active,
        }


class DisabledSTTProvider(STTProvider):
    """Default no-op STT stub that never opens any microphone or upstream connection."""

    name = "disabled"

    def __init__(self) -> None:
        self._wake_callbacks: list[WakeWordCallback] = []
        self._transcript_callbacks: list[TranscriptCallback] = []
        self._status_callbacks: list[StatusCallback] = []

    @property
    def is_active(self) -> bool:
        return False

    async def start_listening(self) -> None:
        return None

    async def stop_listening(self) -> None:
        return None

    def on_wake_word(self, callback: WakeWordCallback) -> None:
        self._wake_callbacks.append(callback)

    def on_transcript(self, callback: TranscriptCallback) -> None:
        self._transcript_callbacks.append(callback)

    def on_status(self, callback: StatusCallback) -> None:
        self._status_callbacks.append(callback)

    def health_status(self) -> dict[str, Any]:
        return {
            "enabled": False,
            "provider": self.name,
            "is_active": False,
        }
