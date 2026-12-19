"""Kurisu 04 STT stub package exports."""

from app.stt.base import (
    DisabledSTTProvider,
    STTProvider,
    TranscriptCallback,
    WakeWordCallback,
)

__all__ = [
    "DisabledSTTProvider",
    "STTProvider",
    "TranscriptCallback",
    "WakeWordCallback",
]
