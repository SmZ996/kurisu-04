"""Abstract TTS interfaces, shared result types, and network helpers."""

from __future__ import annotations

import ipaddress
from abc import ABC, abstractmethod
from dataclasses import dataclass
from urllib.parse import urlparse


@dataclass(frozen=True)
class TTSResult:
    """Normalized synthesis result ready for `assistant.perform` emission."""

    mode: str = "bubble_only"  # "voice" | "bubble_only"
    provider: str = "bubble_only"
    audio_bytes: bytes | None = None
    audio_b64: str | None = None
    audio_mime: str | None = None
    mouth_envelope: list[float] | None = None
    fallback_reason: str | None = None

    @property
    def is_voice(self) -> bool:
        return self.mode == "voice" and bool(self.audio_b64) and bool(self.audio_mime)


class TTSProviderError(RuntimeError):
    """Raised internally by a TTS provider when synthesis cannot proceed."""


def is_loopback_url(url: str) -> bool:
    """Return True if URL targets localhost / loopback (must bypass system HTTP proxies)."""
    parsed = urlparse((url or "").strip())
    host = (parsed.hostname or "").strip().lower()
    if not host:
        return False
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def audio_format_to_mime(fmt: str | None, *, content_type: str | None = None) -> str:
    """Map configured audio format or HTTP Content-Type to a clean MIME string."""
    normalized = (fmt or "").strip().lower().lstrip(".")
    mapping = {
        "wav": "audio/wav",
        "wave": "audio/wav",
        "mp3": "audio/mpeg",
        "mpeg": "audio/mpeg",
        "ogg": "audio/ogg",
        "opus": "audio/ogg",
        "flac": "audio/flac",
        "pcm": "audio/wav",
    }
    if normalized in mapping:
        return mapping[normalized]
    if content_type:
        base = content_type.split(";", 1)[0].strip().lower()
        if base.startswith("audio/"):
            return base
    return "audio/wav" if normalized == "wav" else "audio/mpeg"


class TTSProvider(ABC):
    """Unified interface for sentence-level TTS providers."""

    name: str = "base"

    @abstractmethod
    async def synthesize(
        self,
        text: str,
        *,
        expression: str | None = None,
        envelope_hz: int = 30,
    ) -> TTSResult:
        """Synthesize a single non-empty sentence chunk into a `TTSResult`."""
