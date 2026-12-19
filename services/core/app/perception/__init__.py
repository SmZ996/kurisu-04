"""Kurisu 04 perception package (pure in-memory screen diff/mosaic & fullscreen state machine)."""

from app.perception.fullscreen import (
    FullscreenDetector,
    FullscreenTrigger,
    ForegroundInspector,
    Win32ForegroundInspector,
)
from app.perception.screen import (
    ForegroundInfo,
    ScreenCapturer,
    TimelineBuffer,
    TimelineFrame,
    Win32GdiScreenCapturer,
    compute_diff_ratio,
    compute_luma,
    encode_png_b64,
    encode_rgb_png,
    is_privacy_blocked,
    is_protected_frame,
    resize_rgb_area,
    rgb_to_gray,
    stamp_frame_badge,
)
from app.perception.service import AppPreferenceStore, PerceptionService

__all__ = [
    "AppPreferenceStore",
    "ForegroundInfo",
    "ForegroundInspector",
    "FullscreenDetector",
    "FullscreenTrigger",
    "PerceptionService",
    "ScreenCapturer",
    "TimelineBuffer",
    "TimelineFrame",
    "Win32ForegroundInspector",
    "Win32GdiScreenCapturer",
    "compute_diff_ratio",
    "compute_luma",
    "encode_png_b64",
    "encode_rgb_png",
    "is_privacy_blocked",
    "is_protected_frame",
    "resize_rgb_area",
    "rgb_to_gray",
    "stamp_frame_badge",
]
