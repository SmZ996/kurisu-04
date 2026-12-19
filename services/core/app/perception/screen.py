"""Pure in-memory screen capture, anti-cheat frame filtering, grayscale diff, and 6-frame mosaic.

PRIVACY & ZERO-DISK GUARANTEE:
- Never writes any `.png`, `.jpg`, `.bmp`, or temporary image file to disk.
- All capture, downsampling, timestamp badge drawing, mosaic stitching, and PNG encoding
  happen strictly in memory (`numpy.ndarray` / `bytes` / `io.BytesIO`).
- Uses only Python stdlib (`ctypes`, `zlib`, `struct`, `base64`) + `numpy` (no Pillow/mss).
"""

from __future__ import annotations

import base64
import ctypes
import math
import struct
import sys
import time
import zlib
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass
from typing import Any

import numpy as np

# Minimal 5x7 ASCII bitmap font (5 columns wide, 7 rows tall; '1' = ink pixel).
_FONT_5X7: dict[str, tuple[str, ...]] = {
    "0": ("01110", "10001", "10011", "10101", "11001", "10001", "01110"),
    "1": ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    "2": ("01110", "10001", "00001", "00110", "01000", "10000", "11111"),
    "3": ("11110", "00001", "00001", "01110", "00001", "00001", "11110"),
    "4": ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    "5": ("11111", "10000", "11110", "00001", "00001", "10001", "01110"),
    "6": ("01110", "10000", "11110", "10001", "10001", "10001", "01110"),
    "7": ("11111", "00001", "00010", "00100", "01000", "01000", "01000"),
    "8": ("01110", "10001", "10001", "01110", "10001", "10001", "01110"),
    "9": ("01110", "10001", "10001", "01111", "00001", "00010", "11100"),
    "#": ("01010", "11111", "01010", "01010", "11111", "01010", "00000"),
    ":": ("00000", "00100", "00100", "00000", "00100", "00100", "00000"),
    "-": ("00000", "00000", "00000", "11111", "00000", "00000", "00000"),
    ".": ("00000", "00000", "00000", "00000", "00000", "01100", "01100"),
    "/": ("00001", "00010", "00100", "00100", "01000", "10000", "00000"),
    " ": ("00000", "00000", "00000", "00000", "00000", "00000", "00000"),
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "B": ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
    "C": ("01110", "10001", "10000", "10000", "10000", "10001", "01110"),
    "D": ("11100", "10010", "10001", "10001", "10001", "10010", "11100"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "F": ("11111", "10000", "10000", "11110", "10000", "10000", "10000"),
    "M": ("10001", "11011", "10101", "10001", "10001", "10001", "10001"),
    "P": ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    "T": ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
}


@dataclass(frozen=True)
class ForegroundInfo:
    """Snapshot of the currently focused OS foreground window."""

    hwnd: int
    title: str
    process_name: str
    pid: int
    rect: tuple[int, int, int, int] = (0, 0, 0, 0)  # (left, top, right, bottom)
    monitor_rect: tuple[int, int, int, int] = (0, 0, 0, 0)
    style: int = 0
    ex_style: int = 0


def is_privacy_blocked(info: ForegroundInfo | None, blacklist: list[str] | tuple[str, ...]) -> bool:
    """Return True if foreground window title or process matches any privacy substring."""
    if info is None or not blacklist:
        return False
    title_low = (info.title or "").lower()
    proc_low = (info.process_name or "").lower()
    for raw in blacklist:
        token = str(raw or "").strip().lower()
        if not token:
            continue
        if token in title_low or token in proc_low:
            return True
    return False


class ScreenCapturer(ABC):
    """Abstract in-memory screen capture provider (injectable for unit tests)."""

    @abstractmethod
    def capture_rgb(self) -> np.ndarray | None:
        """Capture primary screen as `(H, W, 3)` uint8 RGB array in memory, or `None` on failure."""


class Win32GdiScreenCapturer(ScreenCapturer):
    """Zero-dependency Win32 GDI BitBlt/CreateDIBSection primary-screen capturer (64-bit safe, zero disk writes)."""

    def __init__(self) -> None:
        self._dpi_attempted = False
        self._apis: tuple[Any, Any] | None = None

    def _get_win32_apis(self) -> tuple[Any, Any]:
        if self._apis is not None:
            return self._apis
        from ctypes import wintypes

        u32 = ctypes.WinDLL("user32", use_last_error=True)
        g32 = ctypes.WinDLL("gdi32", use_last_error=True)

        u32.GetSystemMetrics.argtypes = [ctypes.c_int]
        u32.GetSystemMetrics.restype = ctypes.c_int
        u32.GetDC.argtypes = [wintypes.HWND]
        u32.GetDC.restype = wintypes.HDC
        u32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
        u32.ReleaseDC.restype = ctypes.c_int

        g32.CreateCompatibleDC.argtypes = [wintypes.HDC]
        g32.CreateCompatibleDC.restype = wintypes.HDC
        g32.CreateDIBSection.argtypes = [
            wintypes.HDC,
            ctypes.c_void_p,
            wintypes.UINT,
            ctypes.POINTER(ctypes.c_void_p),
            wintypes.HANDLE,
            wintypes.DWORD,
        ]
        g32.CreateDIBSection.restype = wintypes.HBITMAP
        g32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
        g32.SelectObject.restype = wintypes.HGDIOBJ
        g32.BitBlt.argtypes = [
            wintypes.HDC,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.HDC,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.DWORD,
        ]
        g32.BitBlt.restype = wintypes.BOOL
        g32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
        g32.DeleteObject.restype = wintypes.BOOL
        g32.DeleteDC.argtypes = [wintypes.HDC]
        g32.DeleteDC.restype = wintypes.BOOL

        self._apis = (u32, g32)
        return self._apis

    def _ensure_dpi_aware(self) -> None:
        if self._dpi_attempted or sys.platform != "win32":
            return
        self._dpi_attempted = True
        try:
            u32 = ctypes.WinDLL("user32", use_last_error=True)
            u32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
            u32.SetProcessDpiAwarenessContext.restype = ctypes.c_int
            # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
            u32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except Exception:
            try:
                ctypes.WinDLL("user32", use_last_error=True).SetProcessDPIAware()
            except Exception:
                pass

    def capture_rgb(self) -> np.ndarray | None:
        if sys.platform != "win32":
            return None

        self._ensure_dpi_aware()
        user32, gdi32 = self._get_win32_apis()

        SM_CXSCREEN = 0
        SM_CYSCREEN = 1
        SRCCOPY = 0x00CC0020
        DIB_RGB_COLORS = 0
        BI_RGB = 0

        class _BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [
                ("biSize", ctypes.c_uint32),
                ("biWidth", ctypes.c_int32),
                ("biHeight", ctypes.c_int32),
                ("biPlanes", ctypes.c_uint16),
                ("biBitCount", ctypes.c_uint16),
                ("biCompression", ctypes.c_uint32),
                ("biSizeImage", ctypes.c_uint32),
                ("biXPelsPerMeter", ctypes.c_int32),
                ("biYPelsPerMeter", ctypes.c_int32),
                ("biClrUsed", ctypes.c_uint32),
                ("biClrImportant", ctypes.c_uint32),
            ]

        class _BITMAPINFO(ctypes.Structure):
            _fields_ = [
                ("bmiHeader", _BITMAPINFOHEADER),
                ("bmiColors", ctypes.c_uint32 * 3),
            ]

        width = int(user32.GetSystemMetrics(SM_CXSCREEN))
        height = int(user32.GetSystemMetrics(SM_CYSCREEN))
        if width <= 0 or height <= 0:
            return None

        hdc_screen = user32.GetDC(None)
        if not hdc_screen:
            return None

        hdc_mem = None
        hbmp = None
        old_obj = None
        try:
            hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)
            if not hdc_mem:
                return None

            bmi = _BITMAPINFO()
            bmi.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
            bmi.bmiHeader.biWidth = width
            bmi.bmiHeader.biHeight = -height  # top-down DIB
            bmi.bmiHeader.biPlanes = 1
            bmi.bmiHeader.biBitCount = 32
            bmi.bmiHeader.biCompression = BI_RGB
            bmi.bmiHeader.biSizeImage = width * height * 4

            bits_ptr = ctypes.c_void_p()
            hbmp = gdi32.CreateDIBSection(
                hdc_mem,
                ctypes.byref(bmi),
                DIB_RGB_COLORS,
                ctypes.byref(bits_ptr),
                None,
                0,
            )
            if not hbmp or not bits_ptr.value:
                return None

            old_obj = gdi32.SelectObject(hdc_mem, hbmp)
            if not gdi32.BitBlt(hdc_mem, 0, 0, width, height, hdc_screen, 0, 0, SRCCOPY):
                return None

            buf_size = width * height * 4
            raw_bgra = (ctypes.c_ubyte * buf_size).from_address(bits_ptr.value)
            arr = np.frombuffer(raw_bgra, dtype=np.uint8).reshape((height, width, 4))
            # Copy out BGR->RGB before releasing GDI bitmap memory.
            rgb = np.ascontiguousarray(arr[:, :, [2, 1, 0]])
            return rgb
        finally:
            if hdc_mem and old_obj:
                gdi32.SelectObject(hdc_mem, old_obj)
            if hbmp:
                gdi32.DeleteObject(hbmp)
            if hdc_mem:
                gdi32.DeleteDC(hdc_mem)
            if hdc_screen:
                user32.ReleaseDC(None, hdc_screen)


def resize_rgb_area(rgb: np.ndarray, width: int, height: int) -> np.ndarray:
    """Resize `(H, W, 3)` uint8 RGB array to `(height, width, 3)` purely in numpy."""
    src = np.asarray(rgb, dtype=np.uint8)
    if src.ndim != 3 or src.shape[2] < 3:
        raise ValueError(f"Expected (H, W, 3) RGB array, got shape {src.shape}")
    src = src[:, :, :3]
    sh, sw, _ = src.shape
    tw = max(1, int(width))
    th = max(1, int(height))
    if sh == th and sw == tw:
        return np.ascontiguousarray(src)

    # Bilinear/nearest fallback via fast vectorized index mapping.
    ys = np.linspace(0, sh - 1, th)
    xs = np.linspace(0, sw - 1, tw)
    yi = np.round(ys).astype(np.int32)
    xi = np.round(xs).astype(np.int32)
    return np.ascontiguousarray(src[np.ix_(yi, xi)])


def rgb_to_gray(rgb: np.ndarray) -> np.ndarray:
    """Convert `(H, W, 3)` RGB uint8 image into float32 ITU-R BT.601 luma `(H, W)`."""
    arr = np.asarray(rgb[:, :, :3], dtype=np.float32)
    return 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]


def compute_luma(rgb: np.ndarray) -> float:
    """Return mean perceived brightness `[0.0, 255.0]` for an RGB frame."""
    gray = rgb_to_gray(rgb)
    val = float(np.mean(gray))
    return val if math.isfinite(val) else 0.0


def is_protected_frame(
    luma: float,
    *,
    black_max: float = 6.0,
    white_min: float = 249.0,
) -> bool:
    """Detect anti-cheat pure-black or DRM pure-white frames."""
    return luma <= float(black_max) or luma >= float(white_min)


def compute_diff_ratio(
    prev_gray: np.ndarray,
    curr_gray: np.ndarray,
    *,
    pixel_delta_threshold: float = 18.0,
) -> float:
    """Compute fraction `[0.0, 1.0]` of pixels whose luma shifted by >= `pixel_delta_threshold`."""
    if prev_gray.shape != curr_gray.shape or prev_gray.size == 0:
        return 1.0
    delta = np.abs(curr_gray - prev_gray)
    changed = float(np.count_nonzero(delta >= float(pixel_delta_threshold)))
    return changed / float(prev_gray.size)


def stamp_frame_badge(
    rgb: np.ndarray,
    label: str,
    *,
    scale: int = 2,
    pad_x: int = 6,
    pad_y: int = 4,
) -> np.ndarray:
    """Draw a semi-transparent dark badge + crisp 5x7 ASCII timestamp label in top-left."""
    out = np.array(rgb[:, :, :3], dtype=np.uint8, copy=True)
    h, w, _ = out.shape
    text = (label or "").upper()
    if not text or h < 12 or w < 24:
        return out

    s = max(1, int(scale))
    glyph_w = 5 * s
    glyph_h = 7 * s
    step_x = 6 * s
    max_chars = max(1, (w - pad_x * 2) // step_x)
    text = text[:max_chars]

    bar_w = min(w, pad_x * 2 + len(text) * step_x)
    bar_h = min(h, pad_y * 2 + glyph_h)

    # Semi-transparent dark backing (30% original + 70% dark slate).
    region = out[0:bar_h, 0:bar_w].astype(np.float32)
    bg = np.array([18.0, 20.0, 28.0], dtype=np.float32)
    out[0:bar_h, 0:bar_w] = np.clip(region * 0.28 + bg * 0.72, 0, 255).astype(np.uint8)

    cursor_x = pad_x
    for ch in text:
        pattern = _FONT_5X7.get(ch, _FONT_5X7[" "])
        for row_idx, row_bits in enumerate(pattern):
            for col_idx, bit in enumerate(row_bits):
                if bit == "1":
                    y0 = pad_y + row_idx * s
                    x0 = cursor_x + col_idx * s
                    y1 = min(h, y0 + s)
                    x1 = min(w, x0 + s)
                    if y0 < h and x0 < w:
                        out[y0:y1, x0:x1] = (244, 246, 252)
        cursor_x += step_x
    return out


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)


def encode_rgb_png(rgb: np.ndarray) -> bytes:
    """Encode an `(H, W, 3)` uint8 RGB array to valid PNG bytes purely via stdlib zlib/struct."""
    arr = np.ascontiguousarray(rgb[:, :, :3], dtype=np.uint8)
    h, w, _ = arr.shape
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)  # 8-bit RGB

    # Prepend filter byte 0x00 to each scanline.
    raw = np.empty((h, w * 3 + 1), dtype=np.uint8)
    raw[:, 0] = 0
    raw[:, 1:] = arr.reshape((h, w * 3))
    compressed = zlib.compress(raw.tobytes(), level=6)

    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", compressed)
        + _png_chunk(b"IEND", b"")
    )


def encode_png_b64(rgb: np.ndarray) -> str:
    """Encode RGB frame directly into pure Base64 PNG string (no `data:` prefix)."""
    return base64.b64encode(encode_rgb_png(rgb)).decode("ascii")


@dataclass(frozen=True)
class TimelineFrame:
    """Single accepted thumbnail stored purely in RAM."""

    seq: int
    timestamp_str: str
    captured_at: float
    thumb_rgb: np.ndarray
    gray: np.ndarray


class TimelineBuffer:
    """Bounded in-memory rolling timeline (max 6 frames) with grayscale diff & 2x3 mosaic."""

    def __init__(
        self,
        *,
        max_frames: int = 6,
        thumb_width: int = 320,
        thumb_height: int = 180,
    ) -> None:
        self.max_frames = max(1, int(max_frames))
        self.thumb_width = max(16, int(thumb_width))
        self.thumb_height = max(16, int(thumb_height))
        self._frames: deque[TimelineFrame] = deque(maxlen=self.max_frames)
        self._next_seq = 1

    def __len__(self) -> int:
        return len(self._frames)

    @property
    def frames(self) -> list[TimelineFrame]:
        return list(self._frames)

    def clear(self) -> None:
        self._frames.clear()

    def push_if_changed(
        self,
        rgb: np.ndarray,
        *,
        now_ts: float | None = None,
        diff_threshold: float = 0.06,
        black_frame_luma_max: float = 6.0,
        white_frame_luma_min: float = 249.0,
    ) -> tuple[bool, str, float]:
        """Inspect raw RGB frame, drop protected/static frames, else push thumbnail to RAM queue.

        Returns `(accepted, reason, metric)`.
        """
        ts = time.time() if now_ts is None else float(now_ts)
        thumb = resize_rgb_area(rgb, self.thumb_width, self.thumb_height)
        gray = rgb_to_gray(thumb)
        luma = float(np.mean(gray))
        if not math.isfinite(luma):
            luma = 0.0

        if is_protected_frame(
            luma,
            black_max=black_frame_luma_max,
            white_min=white_frame_luma_min,
        ):
            reason = "black_frame" if luma <= black_frame_luma_max else "white_frame"
            return False, reason, round(luma, 3)

        if self._frames:
            diff_ratio = compute_diff_ratio(self._frames[-1].gray, gray)
            if diff_ratio < float(diff_threshold):
                return False, "static_frame", round(diff_ratio, 4)
        else:
            diff_ratio = 1.0

        stamp = time.strftime("%H:%M:%S", time.localtime(ts))
        self._frames.append(
            TimelineFrame(
                seq=self._next_seq,
                timestamp_str=stamp,
                captured_at=ts,
                thumb_rgb=thumb,
                gray=gray,
            )
        )
        self._next_seq += 1
        return True, "accepted", round(diff_ratio, 4)

    def build_mosaic_rgb(self, *, gutter_px: int = 4) -> np.ndarray | None:
        """Stitch current 1..6 frames into a compact 2-column grid with `#seq HH:MM:SS` badges."""
        items = list(self._frames)
        if not items:
            return None

        n = len(items)
        cols = 1 if n == 1 else 2
        rows = int(math.ceil(n / float(cols)))
        g = max(0, int(gutter_px))
        fw = self.thumb_width
        fh = self.thumb_height

        canvas_w = cols * fw + (cols - 1) * g
        canvas_h = rows * fh + (rows - 1) * g
        # Dark slate gutter background.
        canvas = np.full((canvas_h, canvas_w, 3), (24, 26, 34), dtype=np.uint8)

        for idx, frame in enumerate(items):
            r = idx // cols
            c = idx % cols
            y0 = r * (fh + g)
            x0 = c * (fw + g)
            stamped = stamp_frame_badge(
                frame.thumb_rgb,
                f"#{frame.seq} {frame.timestamp_str}",
                scale=2 if fw >= 200 else 1,
            )
            canvas[y0 : y0 + fh, x0 : x0 + fw] = stamped
        return canvas

    def build_mosaic_png_bytes(self) -> bytes | None:
        mosaic = self.build_mosaic_rgb()
        if mosaic is None:
            return None
        return encode_rgb_png(mosaic)

    def build_mosaic_png_b64(self) -> str | None:
        mosaic = self.build_mosaic_rgb()
        if mosaic is None:
            return None
        return encode_png_b64(mosaic)
