"""Win32 foreground fullscreen / focus-app detector with anti-Alt+Tab debounce."""

from __future__ import annotations

import ctypes
import os
import sys
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from app.perception.screen import ForegroundInfo, is_privacy_blocked

_WS_CAPTION = 0x00C00000
_WS_THICKFRAME = 0x00040000
_GWL_STYLE = -16
_GWL_EXSTYLE = -20
_MONITOR_DEFAULTTONEAREST = 2
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_STILL_ACTIVE = 259


class ForegroundInspector(ABC):
    """Abstract foreground window & process liveness probe (injectable for tests)."""

    @abstractmethod
    def get_foreground(self) -> ForegroundInfo | None:
        """Return snapshot of the active foreground window, or `None` if unavailable."""

    @abstractmethod
    def is_process_alive(self, pid: int | None, process_name: str | None = None) -> bool:
        """Return True if the tracked game/focus process is still running."""


class Win32ForegroundInspector(ForegroundInspector):
    """Pure ctypes Win32 foreground window inspector (64-bit pointer/handle safe, zero extra dependencies)."""

    def __init__(self) -> None:
        self._apis: tuple[Any, Any, Any] | None = None

    def _get_win32_apis(self) -> tuple[Any, Any, Any]:
        if self._apis is not None:
            return self._apis
        from ctypes import wintypes

        u32 = ctypes.WinDLL("user32", use_last_error=True)
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)

        u32.GetForegroundWindow.argtypes = []
        u32.GetForegroundWindow.restype = wintypes.HWND
        u32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        u32.GetWindowTextLengthW.restype = ctypes.c_int
        u32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u32.GetWindowTextW.restype = ctypes.c_int
        u32.GetWindowThreadProcessId.argtypes = [
            wintypes.HWND,
            ctypes.POINTER(wintypes.DWORD),
        ]
        u32.GetWindowThreadProcessId.restype = wintypes.DWORD
        u32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.c_void_p]
        u32.GetWindowRect.restype = wintypes.BOOL
        u32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        u32.MonitorFromWindow.restype = wintypes.HMONITOR
        u32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.c_void_p]
        u32.GetMonitorInfoW.restype = wintypes.BOOL

        get_long = getattr(u32, "GetWindowLongPtrW", u32.GetWindowLongW)
        get_long.argtypes = [wintypes.HWND, ctypes.c_int]
        get_long.restype = ctypes.c_ssize_t

        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.QueryFullProcessImageNameW.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.LPWSTR,
            ctypes.POINTER(wintypes.DWORD),
        ]
        k32.QueryFullProcessImageNameW.restype = wintypes.BOOL
        k32.GetExitCodeProcess.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(wintypes.DWORD),
        ]
        k32.GetExitCodeProcess.restype = wintypes.BOOL
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        k32.CloseHandle.restype = wintypes.BOOL

        self._apis = (u32, k32, get_long)
        return self._apis

    def get_foreground(self) -> ForegroundInfo | None:
        if sys.platform != "win32":
            return None

        from ctypes import wintypes

        user32, kernel32, get_window_long = self._get_win32_apis()

        hwnd_raw = user32.GetForegroundWindow()
        if not hwnd_raw:
            return None
        hwnd = int(hwnd_raw)

        title_len = int(user32.GetWindowTextLengthW(hwnd_raw))
        title_buf = ctypes.create_unicode_buffer(max(1, title_len + 1))
        user32.GetWindowTextW(hwnd_raw, title_buf, len(title_buf))
        title = title_buf.value or ""

        pid_val = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd_raw, ctypes.byref(pid_val))
        pid = int(pid_val.value)

        process_name = ""
        if pid:
            hproc = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
            if hproc:
                try:
                    size = wintypes.DWORD(1024)
                    path_buf = ctypes.create_unicode_buffer(size.value)
                    if kernel32.QueryFullProcessImageNameW(hproc, 0, path_buf, ctypes.byref(size)):
                        process_name = os.path.basename(path_buf.value or "")
                finally:
                    kernel32.CloseHandle(hproc)

        class _RECT(ctypes.Structure):
            _fields_ = [
                ("left", ctypes.c_int32),
                ("top", ctypes.c_int32),
                ("right", ctypes.c_int32),
                ("bottom", ctypes.c_int32),
            ]

        class _MONITORINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", ctypes.c_uint32),
                ("rcMonitor", _RECT),
                ("rcWork", _RECT),
                ("dwFlags", ctypes.c_uint32),
            ]

        win_rect = _RECT()
        if not user32.GetWindowRect(hwnd_raw, ctypes.byref(win_rect)):
            return None
        rect_tuple = (win_rect.left, win_rect.top, win_rect.right, win_rect.bottom)

        mon_tuple = (0, 0, 0, 0)
        hmon = user32.MonitorFromWindow(hwnd_raw, _MONITOR_DEFAULTTONEAREST)
        if hmon:
            mi = _MONITORINFO()
            mi.cbSize = ctypes.sizeof(_MONITORINFO)
            if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                mr = mi.rcMonitor
                mon_tuple = (mr.left, mr.top, mr.right, mr.bottom)

        style = int(get_window_long(hwnd_raw, _GWL_STYLE)) & 0xFFFFFFFF
        ex_style = int(get_window_long(hwnd_raw, _GWL_EXSTYLE)) & 0xFFFFFFFF

        return ForegroundInfo(
            hwnd=hwnd,
            title=title,
            process_name=process_name,
            pid=pid,
            rect=rect_tuple,
            monitor_rect=mon_tuple,
            style=style,
            ex_style=ex_style,
        )

    def is_process_alive(self, pid: int | None, process_name: str | None = None) -> bool:
        if sys.platform != "win32" or not pid:
            return False
        from ctypes import wintypes

        _user32, kernel32, _get_long = self._get_win32_apis()
        hproc = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not hproc:
            return False
        try:
            code = wintypes.DWORD(0)
            if not kernel32.GetExitCodeProcess(hproc, ctypes.byref(code)):
                return False
            return int(code.value) == _STILL_ACTIVE
        finally:
            kernel32.CloseHandle(hproc)


@dataclass(frozen=True)
class FullscreenTrigger:
    """Emitted once a game or focus app stays matched past the debounce window."""

    app_name: str
    process_name: str
    pid: int
    hwnd: int
    match_reason: str  # "focus_process" | "borderless_fullscreen"


def _rect_covers_monitor(
    win_rect: tuple[int, int, int, int],
    mon_rect: tuple[int, int, int, int],
    *,
    tolerance_px: int = 2,
) -> bool:
    wl, wt, wr, wb = win_rect
    ml, mt, mr, mb = mon_rect
    if (mr - ml) < 320 or (mb - mt) < 240:
        return False
    if (wr - wl) < 320 or (wb - wt) < 240:
        return False
    return (
        wl <= ml + tolerance_px
        and wt <= mt + tolerance_px
        and wr >= mr - tolerance_px
        and wb >= mb - tolerance_px
    )


def _friendly_app_name(info: ForegroundInfo) -> str:
    title = (info.title or "").strip()
    if title:
        return title[:48]
    proc = (info.process_name or "").strip()
    if proc.lower().endswith(".exe"):
        return proc[:-4]
    return proc or "当前应用"


class FullscreenDetector:
    """Stateful debounced detector for fullscreen games and configured focus apps."""

    def __init__(self, *, self_pids: set[int] | None = None) -> None:
        self._self_pids: set[int] = set(self_pids or {os.getpid()})
        self._candidate_key: tuple[str, int] | None = None
        self._candidate_since: float = 0.0
        self._dismissed_keys: set[tuple[str, int]] = set()

    def register_dismissed(self, process_name: str, pid: int) -> None:
        """Prevent re-prompting the same running app instance until it exits."""
        key = ((process_name or "").strip().lower(), int(pid))
        if key[0] or key[1]:
            self._dismissed_keys.add(key)

    def clear_dismissed(self, process_name: str, pid: int) -> None:
        key = ((process_name or "").strip().lower(), int(pid))
        self._dismissed_keys.discard(key)

    def reset_candidate(self) -> None:
        self._candidate_key = None
        self._candidate_since = 0.0

    def match_reason(
        self,
        info: ForegroundInfo | None,
        *,
        focus_app_processes: list[str] | tuple[str, ...] = (),
        ignore_processes: list[str] | tuple[str, ...] = (),
        privacy_blacklist: list[str] | tuple[str, ...] = (),
    ) -> str | None:
        """Classify whether `info` represents a game/focus app needing companion prompt."""
        if info is None or info.pid in self._self_pids:
            return None

        proc_low = (info.process_name or "").strip().lower()
        if not proc_low and not (info.title or "").strip():
            return None

        if proc_low in {str(p).strip().lower() for p in ignore_processes if p}:
            return None
        if is_privacy_blocked(info, privacy_blacklist):
            return None

        focus_set = {str(p).strip().lower() for p in focus_app_processes if p}
        if proc_low and proc_low in focus_set:
            return "focus_process"

        if _rect_covers_monitor(info.rect, info.monitor_rect, tolerance_px=2):
            # Ignore standard maximized desktop windows with both title bar and resizable border.
            is_standard_desktop_win = bool(info.style & _WS_CAPTION) and bool(
                info.style & _WS_THICKFRAME
            )
            if not is_standard_desktop_win:
                return "borderless_fullscreen"

        return None

    def observe(
        self,
        info: ForegroundInfo | None,
        *,
        now_ts: float | None = None,
        debounce_sec: float = 4.0,
        focus_app_processes: list[str] | tuple[str, ...] = (),
        ignore_processes: list[str] | tuple[str, ...] = (),
        privacy_blacklist: list[str] | tuple[str, ...] = (),
    ) -> FullscreenTrigger | None:
        """Observe one foreground snapshot; return `FullscreenTrigger` only after debounce."""
        now = time.time() if now_ts is None else float(now_ts)
        reason = self.match_reason(
            info,
            focus_app_processes=focus_app_processes,
            ignore_processes=ignore_processes,
            privacy_blacklist=privacy_blacklist,
        )
        if reason is None or info is None:
            self.reset_candidate()
            return None

        key = ((info.process_name or "").strip().lower(), int(info.pid))
        if key in self._dismissed_keys:
            self.reset_candidate()
            return None

        if self._candidate_key != key:
            self._candidate_key = key
            self._candidate_since = now
            return None

        elapsed = now - self._candidate_since
        if elapsed < max(0.0, float(debounce_sec)):
            return None

        self.reset_candidate()
        return FullscreenTrigger(
            app_name=_friendly_app_name(info),
            process_name=info.process_name or _friendly_app_name(info),
            pid=int(info.pid),
            hwnd=int(info.hwnd),
            match_reason=reason,
        )
