import { spawn, type ChildProcessByStdio } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import type { Readable, Writable } from 'node:stream';

export type PhysicalMouseButton = 'left' | 'right' | 'middle';

export interface PhysicalMouseDownEvent {
  button: PhysicalMouseButton;
  /** Win32 root HWND under cursor at button-down (uint32, 0 if none) */
  rootHwnd: number;
  /** True when the window under cursor is a native Win32 popup/tray menu (#32768) */
  isMenu: boolean;
  /** True when the root window under cursor carries WS_EX_TOPMOST */
  isTopmost: boolean;
}

export interface Win32MouseBridgeCallbacks {
  onReady?: () => void;
  onButtonDown?: (ev: PhysicalMouseDownEvent) => void;
  onButtonUp?: (button: PhysicalMouseButton) => void;
}

const FALLBACK_PYTHON_PATH = 'E:\\Python3.14\\python.exe';

/**
 * Full OS-hardware mouse button & WS_EX_TRANSPARENT bridge (`ctypes.windll.user32`).
 *
 * Why BOTH `DOWN` and `UP` live here instead of Chromium DOM `pointerdown`/`pointerup`:
 * On Windows 11 + Electron, `mainWindow` must stay `focusable: false` (`WS_EX_NOACTIVATE`) so it
 * never steals keyboard focus from games. Once a `focusable: true` sibling BrowserWindow
 * (`inputWindow` / `settingsWindow`) has focused and hidden, Chromium Aura / DirectComposition
 * can either drop `WM_LBUTTONDOWN` (so DOM `pointerdown` never fires at all) or synthesize a fake
 * `pointerup` 2ms after `pointerdown`.
 *
 * Polling `user32.GetAsyncKeyState` at 125Hz (8ms) in Electron's interactive desktop session
 * completely bypasses Chromium's focusless pointer state machine for both button-down and button-up,
 * while also keeping `WS_EX_TRANSPARENT` synchronized on `mainWindow`'s native HWND.
 */
const PYTHON_BRIDGE_SCRIPT = `
import ctypes
from ctypes import wintypes
import sys
import threading
import time

u32 = ctypes.windll.user32
gdi = ctypes.windll.gdi32

u32.GetAsyncKeyState.argtypes = [ctypes.c_int]
u32.GetAsyncKeyState.restype = ctypes.c_short
u32.GetSystemMetrics.argtypes = [ctypes.c_int]
u32.GetSystemMetrics.restype = ctypes.c_int
u32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
u32.GetCursorPos.restype = wintypes.BOOL
u32.WindowFromPoint.argtypes = [wintypes.POINT]
u32.WindowFromPoint.restype = wintypes.HWND
u32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
u32.GetAncestor.restype = wintypes.HWND
u32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
u32.GetClassNameW.restype = ctypes.c_int
u32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
u32.GetWindowLongW.restype = ctypes.c_long
u32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
u32.SetWindowLongW.restype = ctypes.c_long
u32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
u32.GetWindowRect.restype = wintypes.BOOL
u32.GetWindowDC.argtypes = [wintypes.HWND]
u32.GetWindowDC.restype = wintypes.HDC
u32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
u32.ReleaseDC.restype = ctypes.c_int
u32.IsWindow.argtypes = [wintypes.HWND]
u32.IsWindow.restype = wintypes.BOOL
u32.IsWindowVisible.argtypes = [wintypes.HWND]
u32.IsWindowVisible.restype = wintypes.BOOL
gdi.PatBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.DWORD]
gdi.PatBlt.restype = wintypes.BOOL

GWL_STYLE = -16
GWL_EXSTYLE = -20
WS_POPUP = 0x80000000
WS_CAPTION_AND_BOXES = 0x00CF0000
PATBLT_BLACKNESS = 0x00000042  # Writes 32-bit 0x00000000 (BGRA [0,0,0,0] zero-alpha transparent) to GDI surface
WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_LAYERED = 0x00080000
GA_ROOT = 2

state_lock = threading.Lock()
running = True
target_hwnd = 0
desired_ignore = None
out_lock = threading.Lock()

def emit(line: str) -> None:
    with out_lock:
        try:
            sys.stdout.write(line + "\\n")
            sys.stdout.flush()
        except Exception:
            pass

def clean_frameless_gdi(hwnd_val: int) -> None:
    """
    Eliminates Electron 35/36 Windows ghost titlebar (#39959 / #46882):
    1. Converts GWL_STYLE from WS_OVERLAPPED to WS_POPUP (stripping caption/frame bits) so future
       WM_NCACTIVATE / WM_NCPAINT never paints a classic non-client caption strip.
    2. Clears the HWND's underlying 32-bit GDI redirection bitmap to [0, 0, 0, 0] (alpha = 0)
       via PatBlt(BLACKNESS), erasing any [202, 173, 134, 255] strip already painted at creation
       while leaving Chromium's DirectComposition WebGL2/HTML visual layer completely untouched.
    """
    if not hwnd_val:
        return
    hwnd = wintypes.HWND(hwnd_val)
    if not u32.IsWindow(hwnd):
        return
    st = u32.GetWindowLongW(hwnd, GWL_STYLE) & 0xFFFFFFFF
    new_st = (st & (~WS_CAPTION_AND_BOXES)) | WS_POPUP
    if new_st != st:
        u32.SetWindowLongW(hwnd, GWL_STYLE, ctypes.c_long(new_st if new_st < 0x80000000 else new_st - 0x100000000))
    rc = wintypes.RECT()
    if u32.GetWindowRect(hwnd, ctypes.byref(rc)):
        w = max(1, rc.right - rc.left)
        h = max(1, rc.bottom - rc.top)
        hdc = u32.GetWindowDC(hwnd)
        if hdc:
            gdi.PatBlt(hdc, 0, 0, w, h, PATBLT_BLACKNESS)
            u32.ReleaseDC(hwnd, hdc)

def sync_hwnd_ignore(hwnd_val: int, ignore_flag: bool) -> None:
    if not hwnd_val:
        return
    hwnd = wintypes.HWND(hwnd_val)
    if not u32.IsWindow(hwnd):
        return
    ex = u32.GetWindowLongW(hwnd, GWL_EXSTYLE) & 0xFFFFFFFF
    is_transp = bool(ex & WS_EX_TRANSPARENT)
    has_layered = bool(ex & WS_EX_LAYERED)
    # Match Electron 35 DirectComposition state 1:1 (0x08080028 <-> 0x08000008)
    # and NEVER send SWP_FRAMECHANGED (which triggers Win32 DefWindowProc GDI titlebar strip repaint!).
    if ignore_flag and (not is_transp or not has_layered):
        new_ex = ex | WS_EX_TRANSPARENT | WS_EX_LAYERED
        u32.SetWindowLongW(hwnd, GWL_EXSTYLE, ctypes.c_long(new_ex if new_ex < 0x80000000 else new_ex - 0x100000000))
    elif (not ignore_flag) and (is_transp or has_layered):
        new_ex = ex & (~(WS_EX_TRANSPARENT | WS_EX_LAYERED))
        u32.SetWindowLongW(hwnd, GWL_EXSTYLE, ctypes.c_long(new_ex if new_ex < 0x80000000 else new_ex - 0x100000000))

def inspect_window_under_cursor():
    pt = wintypes.POINT()
    if not u32.GetCursorPos(ctypes.byref(pt)):
        return 0, 0, 0
    hit = u32.WindowFromPoint(pt)
    if not hit:
        return 0, 0, 0
    cls_buf = ctypes.create_unicode_buffer(64)
    u32.GetClassNameW(hit, cls_buf, 64)
    hit_cls = cls_buf.value
    root = u32.GetAncestor(hit, GA_ROOT) or hit
    u32.GetClassNameW(root, cls_buf, 64)
    root_cls = cls_buf.value
    is_menu = 1 if (hit_cls == "#32768" or root_cls == "#32768") else 0
    ex = u32.GetWindowLongW(root, GWL_EXSTYLE) & 0xFFFFFFFF
    is_topmost = 1 if (ex & WS_EX_TOPMOST) else 0
    root_int = int(ctypes.cast(root, ctypes.c_void_p).value or 0) & 0xFFFFFFFF
    return root_int, is_menu, is_topmost

def button_poll_loop() -> None:
    prev_state = {"left": False, "right": False, "middle": False}
    tick = 0
    while True:
        with state_lock:
            if not running:
                return
            cur_hwnd = target_hwnd
            cur_ignore = desired_ignore

        swapped = bool(u32.GetSystemMetrics(23))  # SM_SWAPBUTTON
        vk_left = 0x02 if swapped else 0x01
        vk_right = 0x01 if swapped else 0x02
        cur_state = {
            "left": bool(u32.GetAsyncKeyState(vk_left) & 0x8000),
            "right": bool(u32.GetAsyncKeyState(vk_right) & 0x8000),
            "middle": bool(u32.GetAsyncKeyState(0x04) & 0x8000),
        }

        for name in ("left", "right", "middle"):
            was_down = prev_state[name]
            now_down = cur_state[name]
            if now_down and not was_down:
                root_int, is_menu, is_topmost = inspect_window_under_cursor()
                emit(f"BTN DOWN {name} {root_int} {is_menu} {is_topmost}")
            elif was_down and not now_down:
                emit(f"BTN UP {name}")
            prev_state[name] = now_down

        # Periodically verify WS_EX_TRANSPARENT (~96ms) & keep GDI redirection bitmap alpha-zeroed (~480ms)
        tick += 1
        if tick % 12 == 0:
            if cur_hwnd and (cur_ignore is not None):
                try:
                    sync_hwnd_ignore(cur_hwnd, cur_ignore)
                except Exception:
                    pass
        if tick >= 60:
            tick = 0
            if cur_hwnd and u32.IsWindowVisible(wintypes.HWND(cur_hwnd)):
                try:
                    clean_frameless_gdi(cur_hwnd)
                except Exception:
                    pass

        time.sleep(0.008)

worker = threading.Thread(target=button_poll_loop, daemon=True)
worker.start()
emit("READY")

for raw in sys.stdin:
    cmd = raw.strip()
    if not cmd:
        continue
    if cmd == "QUIT":
        with state_lock:
            running = False
        break
    if cmd == "PING":
        emit("PONG")
        continue
    if cmd.startswith("HWND "):
        parts = cmd.split()
        if len(parts) >= 2:
            val = int(parts[1]) & 0xFFFFFFFF
            with state_lock:
                target_hwnd = val
                ign = desired_ignore
            if val:
                clean_frameless_gdi(val)
                if ign is not None:
                    sync_hwnd_ignore(val, ign)
        continue
    if cmd.startswith("CLEAN "):
        parts = cmd.split()
        if len(parts) >= 2:
            val = int(parts[1]) & 0xFFFFFFFF
            if val:
                clean_frameless_gdi(val)
        continue
    if cmd.startswith("IGNORE "):
        parts = cmd.split()
        if len(parts) >= 2:
            ign_bool = parts[1] == "1"
            with state_lock:
                desired_ignore = ign_bool
                h = target_hwnd
            if h:
                sync_hwnd_ignore(h, ign_bool)
        continue
`;

function findPythonExecutable(repoRoot: string): string | null {
  const candidates = [
    path.resolve(repoRoot, 'runtime/python/python.exe'),
    path.resolve(repoRoot, 'services/core/.venv/Scripts/python.exe'),
    FALLBACK_PYTHON_PATH,
    'python'
  ];
  for (const cand of candidates) {
    if (cand === 'python' || fs.existsSync(cand)) {
      return cand;
    }
  }
  return null;
}

export class Win32MouseBridge {
  private child: ChildProcessByStdio<Writable, Readable, null> | null = null;
  private ready = false;
  private disposed = false;
  private stdoutBuf = '';
  private readonly callbacks: Win32MouseBridgeCallbacks;
  private pendingHwnd = 0;
  private pendingIgnore: boolean | null = null;
  private readonly pendingCleanHwnds = new Set<number>();
  private readonly pongWaiters: Array<() => void> = [];

  constructor(
    repoRoot: string,
    enabled = process.platform === 'win32',
    callbacks: Win32MouseBridgeCallbacks = {}
  ) {
    this.callbacks = callbacks;
    if (!enabled || process.platform !== 'win32') return;
    const py = findPythonExecutable(repoRoot);
    if (!py) return;

    try {
      const child = spawn(py, ['-X', 'utf8', '-u', '-c', PYTHON_BRIDGE_SCRIPT], {
        windowsHide: true,
        stdio: ['pipe', 'pipe', 'ignore']
      });
      this.child = child;

      child.stdout.setEncoding('utf8');
      child.stdout.on('data', (chunk: string) => {
        this.stdoutBuf += chunk;
        let nlIdx = this.stdoutBuf.indexOf('\n');
        while (nlIdx >= 0) {
          const line = this.stdoutBuf.slice(0, nlIdx).trim();
          this.stdoutBuf = this.stdoutBuf.slice(nlIdx + 1);
          this.handleLine(line);
          nlIdx = this.stdoutBuf.indexOf('\n');
        }
      });

      child.on('error', () => {
        this.ready = false;
        this.child = null;
      });

      child.on('exit', () => {
        this.ready = false;
        this.child = null;
      });
    } catch {
      this.ready = false;
      this.child = null;
    }
  }

  isReady(): boolean {
    return this.ready && this.child !== null && !this.disposed;
  }

  setTargetHwnd(hwndUint32: number): void {
    const clean = (Number(hwndUint32) >>> 0) || 0;
    this.pendingHwnd = clean;
    if (this.isReady() && this.child && clean > 0) {
      try {
        this.child.stdin.write(`HWND ${clean}\n`);
      } catch {
        // ignore
      }
    }
  }

  syncIgnoreMouse(ignore: boolean): void {
    this.pendingIgnore = Boolean(ignore);
    if (this.isReady() && this.child) {
      try {
        this.child.stdin.write(`IGNORE ${ignore ? '1' : '0'}\n`);
      } catch {
        // ignore
      }
    }
  }

  cleanWindowGdiSurface(hwndUint32: number): void {
    const clean = (Number(hwndUint32) >>> 0) || 0;
    if (!clean) return;
    if (this.isReady() && this.child) {
      try {
        this.child.stdin.write(`CLEAN ${clean}\n`);
      } catch {
        // ignore
      }
    } else {
      this.pendingCleanHwnds.add(clean);
    }
  }

  ping(): Promise<boolean> {
    if (!this.isReady() || !this.child) {
      return Promise.resolve(false);
    }
    return new Promise<boolean>((resolve) => {
      const timer = setTimeout(() => {
        const idx = this.pongWaiters.indexOf(onPong);
        if (idx >= 0) this.pongWaiters.splice(idx, 1);
        resolve(false);
      }, 800);
      const onPong = () => {
        clearTimeout(timer);
        resolve(true);
      };
      this.pongWaiters.push(onPong);
      try {
        this.child!.stdin.write('PING\n');
      } catch {
        clearTimeout(timer);
        resolve(false);
      }
    });
  }

  dispose(): void {
    if (this.disposed) return;
    this.disposed = true;
    this.ready = false;
    while (this.pongWaiters.length > 0) {
      this.pongWaiters.shift();
    }
    const child = this.child;
    this.child = null;
    if (child) {
      try {
        child.stdin.write('QUIT\n');
        child.stdin.end();
      } catch {
        // ignore
      }
      setTimeout(() => {
        try {
          if (child.exitCode === null) child.kill();
        } catch {
          // ignore
        }
      }, 120);
    }
  }

  private handleLine(line: string): void {
    if (!line) return;
    if (line === 'READY') {
      this.ready = true;
      if (this.child) {
        if (this.pendingHwnd > 0) {
          try {
            this.child.stdin.write(`HWND ${this.pendingHwnd}\n`);
          } catch {
            // ignore
          }
        }
        if (this.pendingIgnore !== null) {
          try {
            this.child.stdin.write(`IGNORE ${this.pendingIgnore ? '1' : '0'}\n`);
          } catch {
            // ignore
          }
        }
        for (const h of this.pendingCleanHwnds) {
          try {
            this.child.stdin.write(`CLEAN ${h}\n`);
          } catch {
            // ignore
          }
        }
        this.pendingCleanHwnds.clear();
      }
      this.callbacks.onReady?.();
      return;
    }
    if (line === 'PONG') {
      const waiter = this.pongWaiters.shift();
      waiter?.();
      return;
    }
    if (line.startsWith('BTN DOWN ')) {
      const parts = line.split(/\s+/);
      if (parts.length >= 6) {
        const btn = parts[2] as PhysicalMouseButton;
        if (btn === 'left' || btn === 'right' || btn === 'middle') {
          const rootHwnd = Number.parseInt(parts[3], 10) >>> 0;
          const isMenu = parts[4] === '1';
          const isTopmost = parts[5] === '1';
          this.callbacks.onButtonDown?.({
            button: btn,
            rootHwnd,
            isMenu,
            isTopmost
          });
        }
      }
      return;
    }
    if (line.startsWith('BTN UP ')) {
      const parts = line.split(/\s+/);
      if (parts.length >= 3) {
        const btn = parts[2] as PhysicalMouseButton;
        if (btn === 'left' || btn === 'right' || btn === 'middle') {
          this.callbacks.onButtonUp?.(btn);
        }
      }
    }
  }
}
