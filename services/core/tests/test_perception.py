"""Unit tests for Phase 4 perception: zero-disk PNG mosaic, anti-cheat filter, silence guard, and fullscreen state machine."""

from __future__ import annotations

import asyncio
import base64
import struct
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from app.config import RuntimeConfigStore
from app.memory import FourLayerMemoryEngine
from app.memory.embeddings import OllamaBgeM3Adapter
from app.perception import (
    AppPreferenceStore,
    ForegroundInfo,
    ForegroundInspector,
    FullscreenDetector,
    PerceptionService,
    ScreenCapturer,
    TimelineBuffer,
    compute_diff_ratio,
    compute_luma,
    encode_png_b64,
    encode_rgb_png,
    is_privacy_blocked,
    is_protected_frame,
    rgb_to_gray,
)
from app.protocol import (
    UserConfirmReplyMessage,
    UserConfirmReplyPayload,
    dump_message,
    parse_outbound_message,
)
from app.router import MultiModelRouter
from app.router.providers import LLMProviderClient
from app.router.types import ChatMessage, CompletionResult, ProviderTarget, ToolDefinition
from app.server import create_app

CORE_ROOT = Path(__file__).resolve().parents[1]


def _make_config(tmp_path: Path, toml_override: str = "") -> RuntimeConfigStore:
    example = CORE_ROOT.parents[1] / "config" / "settings.example.toml"
    user_toml = tmp_path / "settings.toml"
    user_toml.write_text(toml_override, encoding="utf-8")
    return RuntimeConfigStore(example_path=example, user_path=user_toml)


def _make_pattern_frame(seed: int, *, w: int = 640, h: int = 360) -> np.ndarray:
    """Create a bright, distinct synthetic RGB frame guaranteed to pass luma & diff checks."""
    img = np.full((h, w, 3), 90, dtype=np.uint8)
    # Paint distinct large colored block shifting per seed so diff_ratio >> 0.06
    x0 = (seed * 97) % (w - 180)
    y0 = (seed * 53) % (h - 140)
    img[y0 : y0 + 140, x0 : x0 + 180] = (
        (60 + seed * 47) % 220 + 25,
        (90 + seed * 61) % 220 + 25,
        (120 + seed * 73) % 220 + 25,
    )
    return img


class _FakeCapturer(ScreenCapturer):
    def __init__(self, frames: list[np.ndarray]) -> None:
        self._frames = list(frames)
        self.calls = 0

    def capture_rgb(self) -> np.ndarray | None:
        self.calls += 1
        if not self._frames:
            return None
        idx = min(self.calls - 1, len(self._frames) - 1)
        return self._frames[idx]


class _FakeInspector(ForegroundInspector):
    def __init__(self, fg: ForegroundInfo | None = None, *, alive: bool = True) -> None:
        self.fg = fg
        self.alive = alive

    def get_foreground(self) -> ForegroundInfo | None:
        return self.fg

    def is_process_alive(self, pid: int | None, process_name: str | None = None) -> bool:
        return self.alive


class _FakeLLM(LLMProviderClient):
    def __init__(self, replies: list[str]) -> None:
        self._replies = list(replies)
        self.calls: list[tuple[str, list[ChatMessage]]] = []

    async def complete(
        self,
        target: ProviderTarget,
        messages: list[ChatMessage],
        *,
        tools: list[ToolDefinition] | None = None,
    ) -> CompletionResult:
        self.calls.append((target.slot, messages))
        text = self._replies.pop(0) if self._replies else "[SILENT]"
        return CompletionResult(text=text, model=target.model)

    async def stream_text(self, target: ProviderTarget, messages: list[ChatMessage]):
        yield "[exp:calm]你好"


def test_zero_disk_capture_diff_and_6frame_png_mosaic(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    buf = TimelineBuffer(max_frames=6, thumb_width=320, thumb_height=180)

    # First bright frame accepted
    f1 = _make_pattern_frame(1)
    ok, reason, _ = buf.push_if_changed(f1, now_ts=1700000000.0)
    assert ok and reason == "accepted"

    # Nearly identical static frame rejected (diff ratio ~0)
    static_copy = f1.copy()
    static_copy[0, 0] = (92, 92, 92)
    diff = compute_diff_ratio(rgb_to_gray(buf.frames[-1].thumb_rgb), rgb_to_gray(f1[:180, :320]))
    assert diff >= 0.0  # helper smoke
    ok, reason, metric = buf.push_if_changed(static_copy, now_ts=1700000010.0, diff_threshold=0.06)
    assert not ok and reason == "static_frame" and metric < 0.01

    # Pure black (anti-cheat) and pure white (DRM) frames rejected
    black = np.zeros((360, 640, 3), dtype=np.uint8)
    white = np.full((360, 640, 3), 255, dtype=np.uint8)
    assert is_protected_frame(compute_luma(black))
    assert is_protected_frame(compute_luma(white))
    ok, reason, _ = buf.push_if_changed(black, now_ts=1700000015.0)
    assert not ok and reason == "black_frame"
    ok, reason, _ = buf.push_if_changed(white, now_ts=1700000020.0)
    assert not ok and reason == "white_frame"

    # Push 5 more changed frames -> bounded at 6 frames, 2x3 mosaic
    for idx in range(2, 8):
        ok, reason, _ = buf.push_if_changed(_make_pattern_frame(idx), now_ts=1700000020.0 + idx * 5)
        assert ok and reason == "accepted"
    assert len(buf) == 6

    b64_png = buf.build_mosaic_png_b64()
    assert b64_png is not None
    assert not b64_png.startswith("data:")
    png_bytes = base64.b64decode(b64_png)
    assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"
    # Verify IHDR width & height for 2x3 grid of 320x180 frames with 4px gutter:
    ihdr_len, ihdr_type, width, height = struct.unpack(">I4sII", png_bytes[8:24])
    assert ihdr_len == 13 and ihdr_type == b"IHDR"
    assert width == 320 * 2 + 4
    assert height == 180 * 3 + 4 * 2

    # Zero image files written anywhere under tmp_path!
    disk_images = [
        p for p in tmp_path.rglob("*") if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".bmp")
    ]
    assert disk_images == []

    # Direct encoder sanity check
    tiny_png = encode_rgb_png(np.full((8, 12, 3), 128, dtype=np.uint8))
    assert tiny_png[:8] == b"\x89PNG\r\n\x1a\n"
    assert not encode_png_b64(np.full((8, 12, 3), 128, dtype=np.uint8)).startswith("data:")


def test_privacy_blacklist_silent_silence_guard_and_memory_isolation(tmp_path: Path) -> None:
    cfg = _make_config(
        tmp_path,
        """
[models.primary]
kind = "openai_compatible"
base_url = "https://example.invalid/v1"
api_key = "sk-test-llm"
model = "mock-llm"

[memory]
require_local_bge_m3 = false
db_path = ":memory:"

[perception]
proactive_screen_enabled = true
diff_threshold = 0.05
min_changed_frames_to_send = 1
send_cooldown_sec = 30.0
max_unanswered_proactive_wakes = 2
proactive_silence_seconds = 1200
""",
    )
    fake_llm = _FakeLLM(
        [
            "[SILENT]",
            "[exp:pleased][motion:notice]这段代码看起来挺顺手嘛。",
            "[exp:thinking][motion:tilt]还在看同一页？需要我帮忙理一下吗。",
        ]
    )
    memory = FourLayerMemoryEngine(cfg, db_path=":memory:")
    router = MultiModelRouter(
        cfg,
        providers={"openai_compatible": fake_llm},
        memory_provider=memory,
    )
    emitted: list[dict] = []

    async def _broadcast(msg) -> int:
        dumped = dump_message(msg, validate=True)
        parse_outbound_message(dumped)
        emitted.append(dumped)
        return 1

    capturer = _FakeCapturer([_make_pattern_frame(i) for i in range(1, 10)])
    inspector = _FakeInspector(
        ForegroundInfo(hwnd=1, title="1Password Vault - Personal", process_name="1password.exe", pid=42)
    )
    assert is_privacy_blocked(inspector.fg, cfg.get_perception_config()["privacy_window_blacklist"])

    clock = [1000.0]
    svc = PerceptionService(
        cfg,
        router,
        memory_engine=memory,
        broadcast=_broadcast,
        capturer=capturer,
        inspector=inspector,
        prefs_store=AppPreferenceStore(tmp_path / "prefs.json"),
        now_fn=lambda: clock[0],
    )

    async def _run() -> None:
        # 1. Privacy blacklist skips capture completely (capturer.calls stays 0)
        res = await svc.tick_screen()
        assert res["reason"] == "privacy_blacklist"
        assert capturer.calls == 0

        # 2. Switch to benign editor -> [SILENT] emits nothing & doesn't increment unanswered count
        inspector.fg = ForegroundInfo(hwnd=2, title="main.py - VSCode", process_name="code.exe", pid=99)
        res = await svc.tick_screen()
        assert res["action"] == "silent"
        assert emitted == []
        assert svc.unanswered_proactive_count == 0

        # 3. Proactive wake #1 (after cooldown)
        clock[0] += 40.0
        res = await svc.tick_screen()
        assert res["action"] == "spoke"
        assert res["unanswered_count"] == 1
        assert res["entered_silence"] is False
        assert len(router._history) == 1  # Layer 0 RAM history updated
        assert len(memory.buffer) == 0  # Long-term SQLite buffer untouched!

        # 4. Proactive wake #2 -> automatically enters 1200s silence window!
        clock[0] += 40.0
        res = await svc.tick_screen()
        assert res["action"] == "spoke"
        assert res["unanswered_count"] == 2
        assert res["entered_silence"] is True

        # 5. Next tick inside 20 min is silenced (capturer NOT even called)
        calls_before = capturer.calls
        clock[0] += 60.0
        res = await svc.tick_screen()
        assert res["reason"] == "silenced"
        assert res["silence_remaining_sec"] > 1000.0
        assert capturer.calls == calls_before

        # 6. User interaction resets unanswered counter & lifts silence immediately!
        svc.on_user_interaction()
        assert svc.unanswered_proactive_count == 0
        assert svc.silenced_until_ts == 0.0
        res = await svc.tick_screen()
        assert res["action"] == "silent"  # fake replies exhausted -> silent, NOT silenced!

    asyncio.run(_run())


def test_fullscreen_debounce_companion_hibernate_and_manual_action(tmp_path: Path) -> None:
    cfg = _make_config(
        tmp_path,
        """
[models.primary]
kind = "openai_compatible"
base_url = "https://example.invalid/v1"
api_key = "sk-test-llm"
model = "mock-llm"

[embedding]
device = "auto"
game_mode_device = "cpu_onnx"

[memory]
require_local_bge_m3 = false
db_path = ":memory:"

[perception]
proactive_screen_enabled = true
fullscreen_check_enabled = true
fullscreen_debounce_sec = 4.0
""",
    )
    fake_llm = _FakeLLM(["看你在玩艾尔登法环了，要不要我缩在角落一起看？"])
    ollama_stub = OllamaBgeM3Adapter(
        base_url="http://127.0.0.1:11434",
        model="bge-m3",
        resolved_model="bge-m3:567m",
        device="cuda",
    )
    memory = FourLayerMemoryEngine(cfg, db_path=":memory:", embedder=ollama_stub)
    router = MultiModelRouter(
        cfg,
        providers={"openai_compatible": fake_llm},
        memory_provider=memory,
    )
    emitted: list[dict] = []

    async def _broadcast(msg) -> int:
        dumped = dump_message(msg, validate=True)
        parse_outbound_message(dumped)
        emitted.append(dumped)
        return 1

    # Standard maximized desktop window (WS_CAPTION | WS_THICKFRAME) must be ignored
    maximized_chrome = ForegroundInfo(
        hwnd=10,
        title="Docs - Google Chrome",
        process_name="chrome.exe",
        pid=200,
        rect=(0, 0, 1920, 1080),
        monitor_rect=(0, 0, 1920, 1080),
        style=0x00C00000 | 0x00040000,
    )
    det = FullscreenDetector()
    assert det.match_reason(maximized_chrome, focus_app_processes=["eldenring.exe"]) is None

    game_fg = ForegroundInfo(
        hwnd=20,
        title="ELDEN RING",
        process_name="eldenring.exe",
        pid=5001,
        rect=(0, 0, 1920, 1080),
        monitor_rect=(0, 0, 1920, 1080),
        style=0x80000000,  # WS_POPUP borderless fullscreen
    )
    inspector = _FakeInspector(game_fg, alive=True)
    capturer = _FakeCapturer([_make_pattern_frame(1)])
    prefs_path = tmp_path / "app_preferences.json"
    clock = [2000.0]

    svc = PerceptionService(
        cfg,
        router,
        memory_engine=memory,
        broadcast=_broadcast,
        capturer=capturer,
        inspector=inspector,
        prefs_store=AppPreferenceStore(prefs_path),
        now_fn=lambda: clock[0],
    )

    async def _run() -> None:
        # Debounce check: 0s -> idle, Alt+Tab at 2s resets, 4s after re-focus triggers prompt
        assert (await svc.tick_fullscreen())["action"] == "idle"
        clock[0] += 2.0
        inspector.fg = maximized_chrome
        assert (await svc.tick_fullscreen())["action"] == "idle"
        inspector.fg = game_fg
        clock[0] += 1.0
        assert (await svc.tick_fullscreen())["action"] == "idle"
        clock[0] += 4.2
        res = await svc.tick_fullscreen()
        assert res["action"] == "prompted"
        prompt_id = res["prompt_id"]
        assert emitted[-1]["type"] == "assistant.confirm_prompt"

        # Reply YES -> companion_game + move_to_corner + Ollama switched to cpu_onnx
        reply_yes = UserConfirmReplyMessage(
            id="u-1",
            ts=clock[0],
            payload=UserConfirmReplyPayload(
                prompt_id=prompt_id,
                choice="yes",
                remember_for_app=True,
            ),
        )
        msgs = await svc.handle_confirm_reply(reply_yes)
        dumped_yes = [dump_message(m, validate=True) for m in msgs]
        assert any(m["type"] == "assistant.state" and m["payload"]["status"] == "companion_game" for m in dumped_yes)
        assert any(m["type"] == "window.control" and m["payload"]["action"] == "move_to_corner" for m in dumped_yes)
        assert ollama_stub.device == "ollama:cpu_onnx"
        assert prefs_path.is_file()  # remember_for_app persisted

        # Target game exits -> restores embedding device & returns to idle
        emitted.clear()
        inspector.alive = False
        exit_res = await svc.tick_fullscreen()
        assert exit_res["action"] == "companion_exited"
        assert svc.mode == "idle"
        assert ollama_stub.device == "ollama:auto"
        assert any(m["type"] == "assistant.state" and m["payload"]["status"] == "idle" for m in emitted)

        # Now test hibernate flow directly with a new game pid (not persisted)
        inspector.fg = ForegroundInfo(
            hwnd=21,
            title="Cyberpunk 2077",
            process_name="cyberpunk2077.exe",
            pid=6002,
            rect=(0, 0, 1920, 1080),
            monitor_rect=(0, 0, 1920, 1080),
            style=0x80000000,
        )
        inspector.alive = True
        clock[0] += 10.0
        await svc.tick_fullscreen()
        clock[0] += 5.0
        p2 = await svc.tick_fullscreen()
        assert p2["action"] == "prompted"

        reply_no = UserConfirmReplyMessage(
            id="u-2",
            ts=clock[0],
            payload=UserConfirmReplyPayload(
                prompt_id=p2["prompt_id"],
                choice="no",
                remember_for_app=False,
            ),
        )
        msgs_no = await svc.handle_confirm_reply(reply_no)
        dumped_no = [dump_message(m, validate=True) for m in msgs_no]
        assert dumped_no[0]["type"] == "assistant.perform"
        assert dumped_no[1]["type"] == "assistant.state" and dumped_no[1]["payload"]["status"] == "hibernated"
        assert dumped_no[2]["type"] == "window.control" and dumped_no[2]["payload"]["action"] == "hide_hibernate"

        # Screen capture is paused during hibernated
        assert (await svc.tick_screen())["reason"] == "hibernated"
        assert capturer.calls == 0

        # Target game exits -> auto restore_show + idle + welcome back!
        emitted.clear()
        inspector.alive = False
        auto_res = await svc.tick_fullscreen()
        assert auto_res["action"] == "hibernate_auto_restored"
        assert svc.mode == "idle"
        assert emitted[0]["type"] == "window.control" and emitted[0]["payload"]["action"] == "restore_show"
        assert emitted[1]["type"] == "assistant.state" and emitted[1]["payload"]["status"] == "idle"
        assert emitted[2]["type"] == "assistant.perform"

    asyncio.run(_run())


def test_perception_api_endpoint_idempotent_and_health(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)
    app = create_app(cfg, start_perception_loops=False)
    with TestClient(app) as client:
        # /health includes secret-free perception summary
        h = client.get("/health")
        assert h.status_code == 200
        assert h.json()["perception"]["mode"] == "idle"

        # Idempotent when already idle
        r1 = client.post("/api/perception/action", json={"action": "wake_restore"})
        assert r1.status_code == 200 and r1.json() == {"ok": True, "mode": "idle", "changed": False}

        # Invalid action returns 422
        r_bad = client.post("/api/perception/action", json={"action": "bogus"})
        assert r_bad.status_code == 422

        # Force hibernated -> wake_restore restores idle cleanly
        app.state.perception.mode = "hibernated"
        app.state.perception.tracked_app_name = "ELDEN RING"
        r2 = client.post("/api/perception/action", json={"action": "wake_restore"})
        assert r2.status_code == 200 and r2.json()["changed"] is True
        assert app.state.perception.mode == "idle"

        # Manual sleep_hibernate from companion_game keeps tracked game PID for auto-wake on exit
        app.state.perception.mode = "companion_game"
        app.state.perception.tracked_app_name = "Counter-Strike 2"
        app.state.perception.tracked_process_name = "cs2.exe"
        app.state.perception.tracked_pid = 12084
        r3 = client.post("/api/perception/action", json={"action": "sleep_hibernate"})
        assert r3.status_code == 200 and r3.json()["mode"] == "hibernated" and r3.json()["changed"] is True
        assert app.state.perception.tracked_pid == 12084
        # Idempotent second sleep_hibernate
        r3_idem = client.post("/api/perception/action", json={"action": "sleep_hibernate"})
        assert r3_idem.status_code == 200 and r3_idem.json()["changed"] is False
        # Wake back up
        client.post("/api/perception/action", json={"action": "wake_restore"})
        assert app.state.perception.mode == "idle"

        # WS proactive_screen toggle updates perception live
        with client.websocket_connect("/ws") as ws:
            ws.receive_json()  # init state
            ws.receive_json()  # init fps
            ws.send_json(
                {
                    "type": "system.toggle",
                    "id": "t-1",
                    "ts": 1.0,
                    "payload": {"target": "proactive_screen", "value": True},
                }
            )
            h2 = client.get("/health").json()
            assert h2["runtime"]["proactive_screen"] is True
            assert h2["perception"]["proactive_screen_enabled"] is True


def test_win32_gdi_64bit_dib_handle_and_process_liveness() -> None:
    """Regression guard for 64-bit Windows pointer-width HBITMAP/HDC/HANDLE truncation."""
    import ctypes
    import os
    import sys

    from app.perception.fullscreen import Win32ForegroundInspector
    from app.perception.screen import Win32GdiScreenCapturer

    if sys.platform != "win32":
        return

    insp = Win32ForegroundInspector()
    assert insp.is_process_alive(os.getpid()) is True
    assert insp.is_process_alive(99999999) is False

    cap = Win32GdiScreenCapturer()
    u32, g32 = cap._get_win32_apis()

    class _BMIH(ctypes.Structure):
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

    w, h = 64, 36
    hdc_src = g32.CreateCompatibleDC(None)
    hdc_dst = g32.CreateCompatibleDC(None)
    assert hdc_src and hdc_dst
    bmi_src = _BMIH(ctypes.sizeof(_BMIH), w, -h, 1, 32, 0, w * h * 4, 0, 0, 0, 0)
    bmi_dst = _BMIH(ctypes.sizeof(_BMIH), w, -h, 1, 32, 0, w * h * 4, 0, 0, 0, 0)
    ptr_src = ctypes.c_void_p()
    ptr_dst = ctypes.c_void_p()
    dib_src = g32.CreateDIBSection(hdc_src, ctypes.byref(bmi_src), 0, ctypes.byref(ptr_src), None, 0)
    dib_dst = g32.CreateDIBSection(hdc_dst, ctypes.byref(bmi_dst), 0, ctypes.byref(ptr_dst), None, 0)
    assert dib_src and dib_dst and ptr_src.value and ptr_dst.value
    try:
        old_s = g32.SelectObject(hdc_src, dib_src)
        old_d = g32.SelectObject(hdc_dst, dib_dst)
        assert old_s and old_d
        src_arr = np.frombuffer(
            (ctypes.c_ubyte * (w * h * 4)).from_address(ptr_src.value), dtype=np.uint8
        ).reshape((h, w, 4))
        src_arr[:, :] = (42, 128, 210, 255)  # BGRA
        ok = g32.BitBlt(hdc_dst, 0, 0, w, h, hdc_src, 0, 0, 0x00CC0020)
        assert bool(ok) is True
        dst_arr = np.frombuffer(
            (ctypes.c_ubyte * (w * h * 4)).from_address(ptr_dst.value), dtype=np.uint8
        ).reshape((h, w, 4))
        assert tuple(int(v) for v in dst_arr[10, 20, :3]) == (42, 128, 210)
        g32.SelectObject(hdc_src, old_s)
        g32.SelectObject(hdc_dst, old_d)
    finally:
        assert bool(g32.DeleteObject(dib_src)) is True
        assert bool(g32.DeleteObject(dib_dst)) is True
        assert bool(g32.DeleteDC(hdc_src)) is True
        assert bool(g32.DeleteDC(hdc_dst)) is True


def test_proactive_and_companion_japanese_dual_track_voice(tmp_path: Path) -> None:
    """Ensure proactive screen comments & companion/hibernate cues speak Japanese while showing Chinese bubbles."""
    from app.tts.base import TTSProvider, TTSResult
    from app.tts.service import TTSService

    class _RecordingTTS(TTSProvider):
        name = "fish_audio"

        def __init__(self) -> None:
            self.spoken_inputs: list[str] = []

        async def synthesize(
            self,
            text: str,
            *,
            expression: str | None = None,
            envelope_hz: int = 30,
        ) -> TTSResult:
            self.spoken_inputs.append(text)
            return TTSResult(
                mode="voice",
                audio_b64="UklGRigAAABXQVZFZm10IBAAAAABAAEARKwAAIhYAQACABAAZGF0YQQAAAAAAA==",
                audio_mime="audio/wav",
                mouth_envelope=[0.2, 0.6, 0.1],
            )

    cfg = _make_config(
        tmp_path,
        """
[models.primary]
kind = "openai_compatible"
base_url = "https://example.invalid/v1"
api_key = "sk-test-llm"
model = "mock-llm"

[tts]
mode = "fish_audio"
voice_language = "ja"

[perception]
proactive_screen_enabled = true
min_changed_frames_to_send = 1
send_cooldown_sec = 5.0
""",
    )
    fake_llm = _FakeLLM(
        [
            "[exp:pleased][motion:notice][ja:そのコード、なかなか綺麗に書けてるじゃない。]这段代码写得还挺漂亮嘛。"
        ]
    )
    rec_tts = _RecordingTTS()
    tts_svc = TTSService(cfg, providers={"fish_audio": rec_tts})
    router = MultiModelRouter(
        cfg,
        providers={"openai_compatible": fake_llm},
        tts_service=tts_svc,
    )
    emitted: list[dict] = []

    async def _broadcast(msg) -> int:
        dumped = dump_message(msg, validate=True)
        parse_outbound_message(dumped)
        emitted.append(dumped)
        return 1

    svc = PerceptionService(
        cfg,
        router,
        broadcast=_broadcast,
        capturer=_FakeCapturer([_make_pattern_frame(3)]),
        inspector=_FakeInspector(
            ForegroundInfo(hwnd=5, title="editor", process_name="code.exe", pid=77)
        ),
        prefs_store=AppPreferenceStore(tmp_path / "prefs.json"),
    )

    async def _run() -> None:
        res = await svc.tick_screen(now_ts=5000.0)
        assert res["action"] == "spoke"
        perf = next(m for m in emitted if m["type"] == "assistant.perform")
        assert perf["payload"]["mode"] == "voice"
        assert perf["payload"]["text_chunk"] == "这段代码写得还挺漂亮嘛。"
        assert "そのコード" in rec_tts.spoken_inputs[-1]

        reply_no = UserConfirmReplyMessage(
            id="u-ja",
            ts=5010.0,
            payload=UserConfirmReplyPayload(
                prompt_id="p-any",
                choice="no",
                remember_for_app=False,
            ),
        )
        msgs_no = await svc.handle_confirm_reply(reply_no)
        goodbye_perf = dump_message(msgs_no[0], validate=True)
        assert goodbye_perf["payload"]["mode"] == "voice"
        assert "安静退下" in goodbye_perf["payload"]["text_chunk"]
        assert "了解、邪魔にならないように" in rec_tts.spoken_inputs[-1]

    asyncio.run(_run())


def test_no_auto_silence_by_default_banter_tiers_persistence_and_colloquial_timers(
    tmp_path: Path,
) -> None:
    """Verify:
    1. Default `max_unanswered_proactive_wakes = 0` never silences Kurisu when player doesn't reply;
    2. Entering `companion_game` immediately clears any prior silence window;
    3. `/api/settings/perception` persists toggle & `banter_frequency` (`high`/`normal`/`quiet`) safely;
    4. Expanded `_TOOL_INTENT_RE` catches natural colloquial timer & todo phrases.
    """
    cfg = _make_config(
        tmp_path,
        """
[models.primary]
kind = "openai_compatible"
base_url = "https://example.invalid/v1"
api_key = "sk-keep-my-secret-intact"
model = "mock-llm"

[perception]
proactive_screen_enabled = true
min_changed_frames_to_send = 1
send_cooldown_sec = 5.0
""",
    )
    fake_llm = _FakeLLM(
        [
            "[exp:pleased][motion:notice]第一句吐槽。",
            "[exp:calm][motion:tilt]第二句吐槽。",
            "[exp:proud][motion:nod]第三句依然不自闭继续吐槽！",
        ]
    )
    router = MultiModelRouter(cfg, providers={"openai_compatible": fake_llm})

    # Colloquial timer & todo intent checks
    for phrase in (
        "我先写半小时代码，到点叫我",
        "泡面了，3分钟后喊我",
        "帮我定个 15 分钟闹钟",
        "帮我计个时",
        "还剩几分钟？",
        "帮我记一条代办：买胡椒博士",
    ):
        assert router.needs_tool_planner(phrase) is True, phrase
    assert router.needs_tool_planner("今天天气真不错，红莉栖你在干嘛") is False

    svc = PerceptionService(
        cfg,
        router,
        capturer=_FakeCapturer([_make_pattern_frame(i) for i in range(1, 8)]),
        inspector=_FakeInspector(
            ForegroundInfo(hwnd=9, title="CS2", process_name="cs2.exe", pid=88)
        ),
        prefs_store=AppPreferenceStore(tmp_path / "prefs.json"),
    )

    async def _run() -> None:
        # 3 consecutive unanswered proactive comments -> NEVER silenced!
        for step in range(3):
            res = await svc.tick_screen(now_ts=1000.0 + step * 50.0)
            assert res["action"] == "spoke"
            assert res["entered_silence"] is False
            assert svc.silenced_until_ts == 0.0

        # Even if manually silenced, accepting F8 companion_game clears silence immediately
        svc.silenced_until_ts = 99999.0
        await svc.handle_confirm_reply(
            UserConfirmReplyMessage(
                id="u-f8",
                ts=1200.0,
                payload=UserConfirmReplyPayload(
                    prompt_id="p-cs2",
                    choice="yes",
                    remember_for_app=False,
                ),
            )
        )
        assert svc.mode == "companion_game"
        assert svc.silenced_until_ts == 0.0

    asyncio.run(_run())

    # Verify TOML persistence preserves API keys and remembers toggle + banter_frequency
    app = create_app(cfg, start_perception_loops=False)
    with TestClient(app) as client:
        r = client.post(
            "/api/settings/perception",
            json={"proactive_screen_enabled": True, "banter_frequency": "high"},
        )
        assert r.status_code == 200
        assert r.json()["proactive_screen_enabled"] is True
        assert r.json()["banter_frequency"] == "high"

    reloaded = RuntimeConfigStore(
        example_path=CORE_ROOT.parents[1] / "config" / "settings.example.toml",
        user_path=tmp_path / "settings.toml",
    )
    assert reloaded.snapshot()["runtime"]["proactive_screen"] is True
    assert reloaded.get_perception_config()["banter_frequency"] == "high"
    assert reloaded.raw()["models"]["primary"]["api_key"] == "sk-keep-my-secret-intact"
