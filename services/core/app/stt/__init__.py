"""Kurisu 04 full-duplex anti-echo STT package (v2.0 Phase 5)."""

from app.stt.base import (
    KURISU_HOTWORDS,
    DisabledSTTProvider,
    STTProvider,
    StatusCallback,
    TranscriptCallback,
    WakeWordCallback,
)
from app.stt.echo_guard import (
    SemanticEchoGuard,
    compute_overlap_ratio,
    normalize_for_echo,
)
from app.stt.providers import (
    BAILIAN_WS_ENDPOINTS,
    SONIOX_WS_ENDPOINT,
    BailianRealtimeSTTProvider,
    LocalOfflineSTTProvider,
    SonioxRealtimeSTTProvider,
)
from app.stt.service import STTManager
from app.stt.turn_taking import ActiveTurnState, TurnTakingController

__all__ = [
    "ActiveTurnState",
    "BAILIAN_WS_ENDPOINTS",
    "BailianRealtimeSTTProvider",
    "DisabledSTTProvider",
    "KURISU_HOTWORDS",
    "LocalOfflineSTTProvider",
    "SONIOX_WS_ENDPOINT",
    "STTManager",
    "STTProvider",
    "SemanticEchoGuard",
    "SonioxRealtimeSTTProvider",
    "StatusCallback",
    "TranscriptCallback",
    "TurnTakingController",
    "WakeWordCallback",
    "compute_overlap_ratio",
    "normalize_for_echo",
]
