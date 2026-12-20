"""Unit tests for v2.0 Phase 5 (WP-5.1): 3 STT engines, echo guard, TurnTaking & turn_epoch, /ws/audio & /api/settings/stt*."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import numpy as np
from fastapi.testclient import TestClient

from app.config import RuntimeConfigStore
from app.router import MultiModelRouter
from app.router.providers import LLMProviderClient
from app.router.types import ChatMessage, CompletionResult, ProviderTarget, ToolDefinition
from app.server import create_app
from app.settings_manager import probe_stt_endpoint
from app.stt import (
    BAILIAN_WS_ENDPOINTS,
    SONIOX_WS_ENDPOINT,
    BailianRealtimeSTTProvider,
    LocalOfflineSTTProvider,
    SemanticEchoGuard,
    SonioxRealtimeSTTProvider,
    STTManager,
    TurnTakingController,
    compute_overlap_ratio,
)
from app.stt.providers import SILENT_PCM_100MS
from app.tts import BubbleFallbackProvider, TTSProvider, TTSResult, TTSService
from app.tts.envelope import is_wav_bytes

CORE_ROOT = Path(__file__).resolve().parents[1]


def _make_config(tmp_path: Path, toml_override: str = "") -> RuntimeConfigStore:
    example = CORE_ROOT.parents[1] / "config" / "settings.example.toml"
    user_toml = tmp_path / "settings.toml"
    user_toml.write_text(toml_override, encoding="utf-8")
    return RuntimeConfigStore(example_path=example, user_path=user_toml)


class _FakeWebSocket:
    def __init__(self, incoming: list[str] | None = None) -> None:
        self.sent: list[Any] = []
        self._queue: asyncio.Queue[str | None] = asyncio.Queue()
        for item in incoming or []:
            self._queue.put_nowait(item)
        self.closed = False

    async def send(self, data: Any) -> None:
        self.sent.append(data)

    async def close(self) -> None:
        self.closed = True
        self._queue.put_nowait(None)

    def __aiter__(self):
        return self

    async def __anext__(self) -> str:
        item = await self._queue.get()
        if item is None:
            raise StopAsyncIteration
        return item


def _make_pcm_frame(amplitude: float, duration_ms: int = 100, sample_rate: int = 16000) -> bytes:
    n = int(sample_rate * duration_ms / 1000)
    t = np.arange(n, dtype=np.float32) / float(sample_rate)
    sig = np.clip(amplitude * np.sin(2.0 * np.pi * 300.0 * t), -1.0, 1.0)
    return np.round(sig * 32767.0).astype("<i2").tobytes()


def test_bailian_region_auto_fallback_keepalive_and_transcript(tmp_path: Path) -> None:
    cfg = _make_config(
        tmp_path,
        """
[stt]
enabled = true
provider = "bailian"
[stt.bailian]
api_key = "sk-bailian-test"
region = "auto"
model = "qwen-audio-3.1-asr-flash-streaming"
hotwords_enabled = true
""",
    )
    attempts: list[str] = []
    bj_ws = _FakeWebSocket(
        [
            json.dumps(
                {
                    "header": {
                        "event": "task-failed",
                        "error_code": "InvalidApiKey",
                        "error_message": "Invalid API-key for cn-beijing",
                    }
                }
            )
        ]
    )
    sg_ws = _FakeWebSocket(
        [
            json.dumps({"header": {"event": "task-started"}}),
            json.dumps(
                {
                    "header": {"event": "result-generated"},
                    "payload": {"output": {"sentence": {"heartbeat": True, "text": "ignored"}}},
                }
            ),
            json.dumps(
                {
                    "header": {"event": "result-generated"},
                    "payload": {"output": {"sentence": {"text": "你好红莉栖", "sentence_end": False}}},
                },
                ensure_ascii=False,
            ),
            json.dumps(
                {
                    "header": {"event": "result-generated"},
                    "payload": {"output": {"sentence": {"text": "你好红莉栖，帮我看看代码", "sentence_end": True}}},
                },
                ensure_ascii=False,
            ),
        ]
    )

    async def _connector(url: str, headers: dict[str, str]):
        attempts.append(url)
        assert headers["Authorization"] == "Bearer sk-bailian-test"
        if url == BAILIAN_WS_ENDPOINTS["beijing"]:
            return bj_ws
        return sg_ws

    transcripts: list[tuple[str, bool]] = []
    provider = BailianRealtimeSTTProvider(
        cfg, ws_connector=_connector, keepalive_interval_sec=0.05
    )
    provider.on_transcript(lambda text, is_final: transcripts.append((text, is_final)))

    async def _run() -> None:
        await provider.start_session(mode="auto", sample_rate=16000)
        assert provider.detected_region == "singapore"
        assert attempts == [BAILIAN_WS_ENDPOINTS["beijing"], BAILIAN_WS_ENDPOINTS["singapore"]]

        # Verify run-task payload has near-field VAD, zh/ja hints, and DashScope dict vocabulary
        run_task = json.loads(sg_ws.sent[0])
        params = run_task["payload"]["parameters"]
        assert params["vad_model"] == "near_meeting_16k"
        assert params["language_hints"] == ["zh", "ja"]
        vocab = params["vocabulary"]
        assert isinstance(vocab, dict)
        assert vocab["牧濑红莉栖"] == 4 and vocab["Amadeus"] == 50

        # Wait briefly for keepalive silent PCM packet + transcript delivery (heartbeat ignored!)
        await asyncio.sleep(0.12)
        assert any(frame == SILENT_PCM_100MS for frame in sg_ws.sent if isinstance(frame, bytes))
        assert all(t[0] != "ignored" for t in transcripts)
        assert ("你好红莉栖", False) in transcripts
        assert ("你好红莉栖，帮我看看代码", True) in transcripts
        await provider.stop_session()

    asyncio.run(_run())


def test_soniox_streaming_tokens_and_proxy_forwarding(tmp_path: Path) -> None:
    cfg = _make_config(
        tmp_path,
        """
[stt]
enabled = true
provider = "soniox"
[stt.soniox]
api_key = "sk-soniox-test"
model = "stt-rt-preview"
proxy_url = "http://127.0.0.1:7897"
""",
    )
    seen_proxy: list[str] = []
    fake_ws = _FakeWebSocket(
        [
            json.dumps(
                {
                    "tokens": [
                        {"text": "帮我", "is_final": True},
                        {"text": "查一下", "is_final": False},
                    ]
                },
                ensure_ascii=False,
            ),
            json.dumps(
                {
                    "tokens": [
                        {"text": "查一下时间", "is_final": True},
                        {"text": "<end>", "is_final": True},
                    ]
                },
                ensure_ascii=False,
            ),
        ]
    )

    async def _connector(url: str, *, proxy_url: str = ""):
        assert url == SONIOX_WS_ENDPOINT
        seen_proxy.append(proxy_url)
        return fake_ws

    transcripts: list[tuple[str, bool]] = []
    provider = SonioxRealtimeSTTProvider(cfg, ws_connector=_connector)
    provider.on_transcript(lambda text, is_final: transcripts.append((text, is_final)))

    async def _run() -> None:
        await provider.start_session(mode="auto", sample_rate=16000)
        assert seen_proxy == ["http://127.0.0.1:7897"]
        init_frame = json.loads(fake_ws.sent[0])
        assert init_frame["audio_format"] == "pcm_s16le"
        assert init_frame["language_hints"] == ["zh", "ja", "en"]
        assert init_frame["enable_endpoint_detection"] is True
        await asyncio.sleep(0.05)
        assert ("帮我查一下", False) in transcripts
        assert ("帮我查一下时间", True) in transcripts
        await provider.stop_session()

    asyncio.run(_run())


def test_local_offline_stt_in_memory_wav_auto_and_ptt(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    cfg = _make_config(
        tmp_path,
        """
[stt]
enabled = true
provider = "local_offline"
[stt.local_offline]
base_url = "http://127.0.0.1:9890"
endpoint = "/v1/audio/transcriptions"
model = "sensevoice-small"
language = "zh"
""",
    )
    uploaded_wavs: list[bytes] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "http://127.0.0.1:9890/v1/audio/transcriptions"
        body = request.content
        riff_pos = body.find(b"RIFF")
        assert riff_pos != -1
        uploaded_wavs.append(body[riff_pos:])
        return httpx.Response(200, json={"text": "本地离线识别成功"})

    transcripts: list[tuple[str, bool]] = []

    async def _run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as client:
            provider = LocalOfflineSTTProvider(cfg, http_client=client, silence_cut_ms=700)
            provider.on_transcript(lambda text, is_final: transcripts.append((text, is_final)))

            # 1. Auto mode: 2 silent pre-roll + 3 speech + 7 silent (~700ms) cuts segment automatically
            await provider.start_session(mode="auto", sample_rate=16000)
            for _ in range(2):
                await provider.push_pcm(_make_pcm_frame(0.001))
            for _ in range(3):
                await provider.push_pcm(_make_pcm_frame(0.35))
            for _ in range(7):
                await provider.push_pcm(_make_pcm_frame(0.001))
            assert len(uploaded_wavs) == 1
            assert is_wav_bytes(uploaded_wavs[0])
            assert transcripts[-1] == ("本地离线识别成功", True)

            # 2. PTT mode: flushes on finish_utterance()
            await provider.start_session(mode="ptt", sample_rate=16000)
            await provider.push_pcm(_make_pcm_frame(0.30))
            await provider.push_pcm(_make_pcm_frame(0.001))
            assert len(uploaded_wavs) == 1  # Not cut until ptt_end!
            await provider.finish_utterance()
            assert len(uploaded_wavs) == 2

    asyncio.run(_run())
    # ZERO temporary WAV/audio files written to disk!
    assert [p for p in tmp_path.rglob("*") if p.suffix.lower() in (".wav", ".mp3", ".pcm")] == []


def test_semantic_echo_guard_filters_zh_and_ja_but_allows_real_speech() -> None:
    guard = SemanticEchoGuard(history_window_sec=4.0, stop_grace_sec=0.8, overlap_threshold=0.72)
    guard.record_assistant_line(
        "哼，别擅自叫我克里斯蒂娜！",
        spoken_text="ちょっと、勝手にクリスティーナって呼ばないでよ！",
        utterance_id="utt-1",
        now_ts=100.0,
    )
    guard.update_playback_state(playing=True, active_utterance_id="utt-1", now_ts=100.1)

    # Loudspeaker Chinese / Japanese echoes dropped in auto mode
    assert compute_overlap_ratio("别擅自叫我克里斯蒂娜", "哼别擅自叫我克里斯蒂娜") >= 0.72
    assert guard.should_drop_as_echo("别擅自叫我克里斯蒂娜", mode="auto", now_ts=100.5) is True
    assert guard.should_drop_as_echo("勝手にクリスティーナって", mode="auto", now_ts=100.6) is True

    # Real user interruption is NOT dropped!
    assert guard.should_drop_as_echo("等一下，帮我看看报错", mode="auto", now_ts=100.7) is False

    # PTT mode never drops as echo
    assert guard.should_drop_as_echo("别擅自叫我克里斯蒂娜", mode="ptt", now_ts=100.7) is False

    # Within 800ms grace window after stop -> still dropped; after 800ms -> allowed
    guard.update_playback_state(playing=False, active_utterance_id=None, now_ts=101.0)
    assert guard.should_drop_as_echo("别擅自叫我克里斯蒂娜", mode="auto", now_ts=101.5) is True
    assert guard.should_drop_as_echo("别擅自叫我克里斯蒂娜", mode="auto", now_ts=102.0) is False


def test_turn_taking_supplement_vs_post_speech_interrupt_memory_truncation() -> None:
    interrupts: list[dict[str, Any]] = []
    committed: list[tuple[str, str, str]] = []
    launched: list[tuple[str, int]] = []

    async def _bc(payload: dict[str, Any]) -> None:
        interrupts.append(payload)

    async def _commit(u: str, a: str, ch: str) -> None:
        committed.append((u, a, ch))

    async def _launch(text: str, epoch: int) -> None:
        launched.append((text, epoch))

    tt = TurnTakingController(broadcast_interrupt=_bc, commit_memory=_commit)

    async def _run() -> None:
        # 1. Pre-speech supplement: spoken_utterance_ids is empty -> merges text!
        e1 = tt.begin_turn("我想问个问题", utterance_id="u1")
        tt.record_emitted_chunk(e1, "u1", "草稿未播出。", chunk_id="u1#0")
        res_sup = await tt.handle_user_speech("关于量子力学", reason="speech_word", launch_chat=_launch)
        assert res_sup["action"] == "supplemented"
        assert res_sup["combined_text"] == "我想问个问题\n关于量子力学"
        assert committed == []  # Un-spoken draft MUST NOT enter memory!

        # 2. Post-speech hard interrupt: ONLY chunk #0 was spoken, chunk #1 was NOT!
        e2 = res_sup["epoch"]
        tt.record_emitted_chunk(e2, "u2", "第一句已经念出来了。", chunk_id="u2#0")
        tt.record_emitted_chunk(e2, "u2", "第二句还没来得及念。", chunk_id="u2#1")
        tt.update_playback_state(
            playing=True,
            active_utterance_id="u2",
            spoken_utterance_ids=["u2#0"],
        )
        res_int = await tt.handle_user_speech("停下，先查天气", reason="speech_word", launch_chat=_launch)
        assert res_int["action"] == "interrupted"
        assert res_int["committed_text"] == "第一句已经念出来了。"
        assert committed == [("我想问个问题\n关于量子力学", "第一句已经念出来了。", "fast_chat")]
        assert "第二句还没来得及念。" not in committed[0][1]
        # 3. Instant partial-word (`is_final=False`) speech onset interrupts IMMEDIATELY before sentence_end!
        e3 = tt.begin_turn("讲讲时间机器", utterance_id="u3")
        tt.record_emitted_chunk(e3, "u3", "时间机器的核心是克尔黑洞。", chunk_id="srv_c1")
        tt.record_emitted_chunk(e3, "u3", "接下来我要讲十页公式。", chunk_id="srv_c2")
        tt.update_playback_state(
            playing=True,
            active_utterance_id="u3",
            spoken_utterance_ids=["srv_c1"],
        )
        onset_res = await tt.notify_user_speech_onset("等一下", reason="speech_word")
        assert onset_res["action"] == "interrupted_onset"
        assert onset_res["committed_text"] == "时间机器的核心是克尔黑洞。"
        assert interrupts[-1]["action"] == "abort"
        assert interrupts[-1]["turn_epoch"] == e3 + 1
        # Simulate frontend obeying abort and stopping playback, then final transcript arrives 1.5s later
        tt.update_playback_state(playing=False, active_utterance_id=None, spoken_utterance_ids=[])
        final_res = await tt.handle_user_speech("等一下，先帮我定个闹钟", reason="speech_word", launch_chat=_launch)
        assert final_res["action"] == "started"
        assert launched[-1][0] == "等一下，先帮我定个闹钟"

    asyncio.run(_run())


def test_turn_epoch_blocks_stale_tts_and_companion_pause(tmp_path: Path) -> None:
    cfg = _make_config(
        tmp_path,
        """
[models.primary]
kind = "openai_compatible"
base_url = "https://example.invalid/v1"
api_key = "sk-test"
model = "mock-llm"

[tts]
mode = "gpt_sovits"

[stt]
enabled = true
provider = "local_offline"
pause_in_companion_game = true
""",
    )
    tts_calls: list[str] = []
    epoch_alive = [True]

    class _FakeLLM(LLMProviderClient):
        async def complete(self, target, messages, *, tools=None):
            return CompletionResult(text="", model=target.model)

        async def stream_text(self, target, messages) -> AsyncIterator[str]:
            yield "第一句。"
            epoch_alive[0] = False  # Simulate hard interrupt right after first sentence!
            yield "第二句绝不能念。"

    class _CountTTS(TTSProvider):
        name = "gpt_sovits"

        async def synthesize(self, text: str, *, expression=None, envelope_hz=30) -> TTSResult:
            tts_calls.append(text)
            return TTSResult(mode="bubble_only", provider=self.name)

    router = MultiModelRouter(
        cfg,
        providers={"openai_compatible": _FakeLLM()},
        tts_service=TTSService(cfg, providers={"bubble_only": BubbleFallbackProvider(), "gpt_sovits": _CountTTS()}),
    )

    async def _run() -> None:
        from app.protocol import UserChatMessage, UserChatPayload

        msg = UserChatMessage(id="m1", ts=1.0, payload=UserChatPayload(text="测试"))
        events = [
            e
            async for e in router.stream_chat_events(
                msg, epoch_checker=lambda: epoch_alive[0]
            )
        ]
        emitted_texts = [e.payload.text_chunk for e in events if e.type == "assistant.perform"]
        assert "第二句绝不能念。" not in "".join(emitted_texts)
        assert all("第二句" not in c for c in tts_calls)

        # Companion game pause & hibernate force pause
        mgr = STTManager(cfg)
        await mgr.provider.start_session(mode="auto")
        assert mgr.provider.is_active is True
        await mgr.on_assistant_mode_changed("companion_game")
        assert mgr.provider.is_active is False
        await mgr.on_assistant_mode_changed("idle")
        await mgr.provider.start_session(mode="ptt")
        assert mgr.provider.is_active is True
        await mgr.on_assistant_mode_changed("hibernated")
        assert mgr.provider.is_active is False

    asyncio.run(_run())


def test_stt_settings_rest_masking_persistence_probe_and_ws_audio(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)
    app = create_app(cfg, start_perception_loops=False)

    with TestClient(app) as client:
        # 1. GET /api/settings/stt exact contract shape & no secrets
        r0 = client.get("/api/settings/stt")
        assert r0.status_code == 200
        d0 = r0.json()
        assert set(d0.keys()) == {
            "enabled",
            "mode",
            "ptt_hotkey",
            "mic_device_id",
            "pause_in_companion_game",
            "provider",
            "bailian",
            "soniox",
            "local_offline",
        }
        assert d0["bailian"]["api_key_configured"] is False

        # 2. Save secret key -> never echoed in response; empty string preserves it; clear clears it
        r1 = client.post(
            "/api/settings/stt",
            json={
                "enabled": True,
                "mode": "auto",
                "provider": "bailian",
                "bailian": {"api_key": "sk-SUPER-SECRET-BAILIAN", "region": "auto"},
            },
        )
        assert r1.status_code == 200
        assert "sk-SUPER-SECRET-BAILIAN" not in r1.text
        assert r1.json()["bailian"]["api_key_configured"] is True

        r2 = client.post("/api/settings/stt", json={"bailian": {"api_key": "", "region": "ap-southeast-1"}})
        assert r2.status_code == 200
        assert r2.json()["bailian"]["api_key_configured"] is True
        assert r2.json()["bailian"]["region"] == "singapore"

        r3 = client.post("/api/settings/stt", json={"bailian": {"clear_api_key": True}})
        assert r3.status_code == 200
        assert r3.json()["bailian"]["api_key_configured"] is False

        # 3. /ws/audio control frame roundtrip
        with client.websocket_connect("/ws/audio") as ws:
            init_status = ws.receive_json()
            assert init_status["type"] == "stt.status"
            ws.send_json(
                {
                    "type": "audio.playback_state",
                    "playing": True,
                    "active_utterance_id": "utt-live",
                    "spoken_utterance_ids": ["utt-live#0"],
                }
            )
            ws.send_json({"type": "audio.session_stop"})
            stop_status = ws.receive_json()
            assert stop_status["type"] == "stt.status"

    # 4. Probe endpoint with mock connectors (auto region fallback)
    async def _mock_bailian_conn(url: str, headers: dict[str, str]):
        if url == BAILIAN_WS_ENDPOINTS["beijing"]:
            raise RuntimeError("timeout")
        return _FakeWebSocket()

    probe_res = asyncio.run(
        probe_stt_endpoint(
            cfg,
            {"provider": "bailian", "bailian": {"api_key": "sk-temp-probe", "region": "auto"}},
            ws_connector=_mock_bailian_conn,
        )
    )
    assert probe_res["ok"] is True
    assert probe_res["detected_region"] == "singapore"
    assert isinstance(probe_res["latency_ms"], float)


def test_ptt_hold_accumulates_across_pauses_and_closes_on_release_and_ja_pairing(tmp_path: Path) -> None:
    from app.router.tag_parser import StreamingBubbleChunker
    from app.stt.providers import _BaseActiveSTTProvider

    # 1. Multi-sentence [ja:...] block pairs 1-to-1 with Chinese sentences without losing audio
    chunker = StreamingBubbleChunker()
    chunks = chunker.feed(
        "[exp:alert][motion:tilt][ja:「あんたたち」って……一人でしょ。マイクは届いてるわよ。]"
        "“你们”是指谁啊……只有我一个。麦克风接收得好好的。"
    )
    chunks.extend(chunker.finish())
    assert len(chunks) == 2
    assert chunks[0].spoken_text == "「あんたたち」って……一人でしょ。"
    assert chunks[1].spoken_text == "マイクは届いてるわよ。"

    # 2. Hold-to-Talk PTT never auto-sends mid-hold & closes session immediately on ptt_end
    class _StubPTT(_BaseActiveSTTProvider):
        name = "soniox"

        async def start_session(self, *, mode: str = "auto", sample_rate: int = 16000) -> None:
            self._mode = mode
            self._active = True

        async def push_pcm(self, pcm_bytes: bytes) -> None:
            pass

        async def finish_utterance(self) -> None:
            await self._emit_transcript("后半句松手补齐", True)

        async def stop_session(self) -> None:
            self._active = False

    cfg = _make_config(tmp_path, "[stt]\nenabled = true\nmode = 'ptt'\nprovider = 'soniox'\n")
    stub = _StubPTT()
    launched: list[str] = []

    async def _launch(text: str, _epoch: int) -> None:
        launched.append(text)

    mgr = STTManager(cfg, provider_override=stub, launch_chat=_launch)

    async def _run_ptt() -> None:
        await mgr.handle_control_frame({"type": "audio.session_start", "mode": "ptt", "sample_rate": 16000})
        assert stub.is_active is True

        # User speaks sentence 1, pauses for 2 seconds -> provider emits is_final=True mid-hold
        await stub._emit_transcript("前半句说完停顿思考", True)
        assert launched == []  # MUST NOT prematurely fire chat while key is still held!
        assert stub.is_active is True

        # User releases Alt+V -> ptt_end flushes, sends combined speech ONCE, and closes provider!
        await mgr.handle_control_frame({"type": "audio.ptt_end"})
        assert stub.is_active is False
        assert launched == ["前半句说完停顿思考 后半句松手补齐"]

    asyncio.run(_run_ptt())

    # 3. Physical keystate endpoint maps Alt+V -> VK_V (0x56)
    app = create_app(cfg, start_perception_loops=False)
    with TestClient(app) as client:
        ks = client.get("/api/window/keystate?accel=Alt%2BV").json()
        assert ks["ok"] is True and ks["vk"] == 0x56
