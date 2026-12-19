"""Unit tests for WP-3.1 TTS adapters, 30Hz envelope extraction, circuit breaker, STT stub, and voice-demo."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import math
import sys
import wave
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import numpy as np
from fastapi.testclient import TestClient

from app.config import RuntimeConfigStore
from app.protocol import (
    AssistantPerformMessage,
    AssistantPerformPayload,
    UserChatMessage,
    UserChatPayload,
    dump_message,
    parse_outbound_message,
    validate_raw_message,
)
from app.router import MultiModelRouter
from app.router.providers import LLMProviderClient
from app.router.types import ChatMessage, CompletionResult, ProviderTarget, ToolDefinition
from app.server import create_app
from app.stt import DisabledSTTProvider, STTProvider
from app.tts import (
    BubbleFallbackProvider,
    FishAudioProvider,
    GPTSoVITSProvider,
    TTSProvider,
    TTSResult,
    TTSService,
    audio_format_to_mime,
    extract_wav_mouth_envelope,
    is_loopback_url,
    is_wav_bytes,
    synthesize_demo_voice_wav,
)

CORE_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = CORE_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import mock_director  # noqa: E402


def _make_config(tmp_path: Path, toml_override: str = "") -> RuntimeConfigStore:
    example = CORE_ROOT.parents[1] / "config" / "settings.example.toml"
    user_toml = tmp_path / "settings.toml"
    user_toml.write_text(toml_override, encoding="utf-8")
    return RuntimeConfigStore(example_path=example, user_path=user_toml)


def _make_pcm_wav(
    samples_float: np.ndarray,
    *,
    sample_rate: int = 24000,
    sampwidth: int = 2,
    channels: int = 1,
) -> bytes:
    clipped = np.clip(samples_float, -1.0, 1.0)
    if channels > 1:
        clipped = np.repeat(clipped[:, None], channels, axis=1).reshape(-1)
    if sampwidth == 1:
        raw = np.round(clipped * 127.0 + 128.0).astype(np.uint8).tobytes()
    elif sampwidth == 2:
        raw = np.round(clipped * 32767.0).astype("<i2").tobytes()
    elif sampwidth == 3:
        vals = np.round(clipped * 8388607.0).astype(np.int32)
        vals = np.where(vals < 0, vals + 0x1000000, vals)
        b0 = (vals & 0xFF).astype(np.uint8)
        b1 = ((vals >> 8) & 0xFF).astype(np.uint8)
        b2 = ((vals >> 16) & 0xFF).astype(np.uint8)
        raw = np.stack([b0, b1, b2], axis=1).reshape(-1).tobytes()
    else:
        raise ValueError(f"Unsupported sampwidth: {sampwidth}")

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(sampwidth)
        wf.setframerate(sample_rate)
        wf.writeframes(raw)
    return buf.getvalue()


class _FakeStreamLLM(LLMProviderClient):
    def __init__(self, chunks: list[str]) -> None:
        self._chunks = chunks

    async def complete(
        self,
        target: ProviderTarget,
        messages: list[ChatMessage],
        *,
        tools: list[ToolDefinition] | None = None,
    ) -> CompletionResult:
        return CompletionResult(text="".join(self._chunks), model=target.model)

    async def stream_text(
        self,
        target: ProviderTarget,
        messages: list[ChatMessage],
    ) -> AsyncIterator[str]:
        for ch in self._chunks:
            yield ch


class _RecordingTTSProvider(TTSProvider):
    name = "gpt_sovits"

    def __init__(self, wav_bytes: bytes, envelope: list[float]) -> None:
        self.wav_bytes = wav_bytes
        self.envelope = envelope
        self.calls: list[tuple[str, str | None]] = []

    async def synthesize(
        self,
        text: str,
        *,
        expression: str | None = None,
        envelope_hz: int = 30,
    ) -> TTSResult:
        self.calls.append((text, expression))
        return TTSResult(
            mode="voice",
            provider=self.name,
            audio_bytes=self.wav_bytes,
            audio_b64=base64.b64encode(self.wav_bytes).decode("ascii"),
            audio_mime="audio/wav",
            mouth_envelope=list(self.envelope),
        )


class _FailingThenSlowTTSProvider(TTSProvider):
    name = "gpt_sovits"

    def __init__(self, mode: str = "timeout") -> None:
        self.mode = mode
        self.call_count = 0

    async def synthesize(
        self,
        text: str,
        *,
        expression: str | None = None,
        envelope_hz: int = 30,
    ) -> TTSResult:
        self.call_count += 1
        if self.mode == "timeout":
            await asyncio.sleep(2.0)
        raise ConnectionRefusedError("mock connection refused")


def test_loopback_and_mime_helpers() -> None:
    assert is_loopback_url("http://127.0.0.1:9880/tts") is True
    assert is_loopback_url("http://localhost:9880/tts") is True
    assert is_loopback_url("http://[::1]:9880/tts") is True
    assert is_loopback_url("https://api.fish.audio/v1/tts") is False
    assert is_loopback_url("http://192.168.1.50:9880/tts") is False

    assert audio_format_to_mime("wav") == "audio/wav"
    assert audio_format_to_mime("mp3") == "audio/mpeg"
    assert audio_format_to_mime("opus") == "audio/ogg"
    assert audio_format_to_mime("unknown", content_type="audio/flac; charset=binary") == "audio/flac"


def test_extract_wav_mouth_envelope_formats_and_safety() -> None:
    sr = 24000
    t = np.arange(sr, dtype=np.float32) / float(sr)
    sig = 0.7 * np.sin(2.0 * np.pi * 220.0 * t) * np.linspace(0.1, 1.0, sr, dtype=np.float32)

    for sampwidth, channels in ((1, 1), (2, 1), (2, 2), (3, 1)):
        wav = _make_pcm_wav(sig, sample_rate=sr, sampwidth=sampwidth, channels=channels)
        assert is_wav_bytes(wav)
        env = extract_wav_mouth_envelope(wav, target_hz=30)
        assert env is not None
        assert 28 <= len(env) <= 32
        assert all(math.isfinite(x) and 0.0 <= x <= 1.0 for x in env)
        assert max(env) == 1.0
        assert env[-1] > env[0]

    # Silent WAV produces all zeros cleanly (no division by zero / NaN).
    silent_wav = _make_pcm_wav(np.zeros(12000, dtype=np.float32), sample_rate=sr)
    silent_env = extract_wav_mouth_envelope(silent_wav, target_hz=30)
    assert silent_env is not None and all(x == 0.0 for x in silent_env)

    # Compressed MP3 bytes / garbage return None cleanly.
    assert extract_wav_mouth_envelope(b"ID3\x04\x00\x00fake-mp3", target_hz=30) is None
    assert extract_wav_mouth_envelope(b"", target_hz=30) is None
    assert extract_wav_mouth_envelope(b"RIFF\x00\x00\x00\x00WAVEbad", target_hz=30) is None


def test_synthesize_demo_voice_wav() -> None:
    wav_bytes, env = synthesize_demo_voice_wav(duration_sec=1.25, envelope_hz=30)
    assert is_wav_bytes(wav_bytes)
    assert 35 <= len(env) <= 40
    assert all(math.isfinite(x) and 0.0 <= x <= 1.0 for x in env)
    assert max(env) == 1.0
    assert min(env) < 0.5  # modulated cadence, not a flat tone


def test_bubble_fallback_provider_zero_network() -> None:
    res = asyncio.run(BubbleFallbackProvider().synthesize("测试台词"))
    assert res.mode == "bubble_only"
    assert res.audio_b64 is None
    assert res.mouth_envelope is None


def test_fish_audio_provider_mp3_and_wav_and_missing_key(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("FISH_AUDIO_API_KEY", raising=False)

    # 1. Missing API key degrades cleanly without calling HTTP.
    cfg_no_key = _make_config(
        tmp_path,
        """
[tts]
mode = "fish_audio"
[tts.fish_audio]
api_key = ""
""",
    )
    called = False

    def fail_if_called(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(500)

    async def _run_missing() -> TTSResult:
        async with httpx.AsyncClient(transport=httpx.MockTransport(fail_if_called)) as client:
            return await FishAudioProvider(cfg_no_key, http_client=client).synthesize("你好")

    res_missing = asyncio.run(_run_missing())
    assert res_missing.mode == "bubble_only"
    assert res_missing.fallback_reason == "missing_api_key"
    assert called is False

    # 2. MP3 success via env var fallback -> mouth_envelope is None & omitted on exclude_none=True.
    monkeypatch.setenv("FISH_AUDIO_API_KEY", "sk-fish-env-secret")
    captured: dict[str, object] = {}

    def mp3_handler(request: httpx.Request) -> httpx.Response:
        captured["auth"] = request.headers.get("Authorization")
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            headers={"Content-Type": "audio/mpeg"},
            content=b"ID3-fake-mp3-payload",
        )

    cfg_mp3 = _make_config(
        tmp_path,
        """
[tts]
mode = "fish_audio"
[tts.fish_audio]
api_key = ""
reference_id = "ref-kurisu-001"
format = "mp3"
latency = "balanced"
""",
    )

    async def _run_mp3() -> TTSResult:
        async with httpx.AsyncClient(transport=httpx.MockTransport(mp3_handler)) as client:
            return await FishAudioProvider(cfg_mp3, http_client=client).synthesize("El Psy Kongroo")

    res_mp3 = asyncio.run(_run_mp3())
    assert res_mp3.is_voice
    assert res_mp3.audio_mime == "audio/mpeg"
    assert res_mp3.mouth_envelope is None
    assert not (res_mp3.audio_b64 or "").startswith("data:")
    assert captured["auth"] == "Bearer sk-fish-env-secret"
    assert captured["body"] == {
        "text": "El Psy Kongroo",
        "format": "mp3",
        "latency": "balanced",
        "reference_id": "ref-kurisu-001",
    }

    msg = AssistantPerformMessage(
        id="t-1",
        ts=1.0,
        payload=AssistantPerformPayload(
            utterance_id="utt-1",
            text_chunk="El Psy Kongroo",
            mode=res_mp3.mode,
            audio_b64=res_mp3.audio_b64,
            audio_mime=res_mp3.audio_mime,
            mouth_envelope=res_mp3.mouth_envelope,
            is_final=True,
        ),
    )
    dumped = dump_message(msg, validate=True)
    assert "mouth_envelope" not in dumped["payload"]

    # 3. WAV format extracts 30Hz envelope.
    demo_wav, _ = synthesize_demo_voice_wav(duration_sec=0.6, envelope_hz=30)
    cfg_wav = _make_config(
        tmp_path,
        """
[tts]
mode = "fish_audio"
[tts.fish_audio]
api_key = "sk-direct-fish"
format = "wav"
""",
    )

    async def _run_wav() -> TTSResult:
        transport = httpx.MockTransport(
            lambda _req: httpx.Response(200, headers={"Content-Type": "audio/wav"}, content=demo_wav)
        )
        async with httpx.AsyncClient(transport=transport) as client:
            return await FishAudioProvider(cfg_wav, http_client=client).synthesize("测试WAV")

    res_wav = asyncio.run(_run_wav())
    assert res_wav.is_voice
    assert res_wav.audio_mime == "audio/wav"
    assert res_wav.mouth_envelope is not None and len(res_wav.mouth_envelope) >= 15


def test_gpt_sovits_emotion_refs_and_missing_ref_fallback(tmp_path: Path) -> None:
    demo_wav, _ = synthesize_demo_voice_wav(duration_sec=0.5, envelope_hz=30)
    cfg = _make_config(
        tmp_path,
        """
[tts]
mode = "gpt_sovits"
[tts.gpt_sovits]
base_url = "http://127.0.0.1:9880"
endpoint = "/tts"
default_ref_audio_path = "E:/refs/default.wav"
default_prompt_text = "デフォルト"
prompt_lang = "ja"
text_lang = "zh"
media_type = "wav"
[tts.gpt_sovits.emotion_refs]
soft = "E:/refs/soft.wav"
[tts.gpt_sovits.emotion_refs.Annoyed]
ref_audio_path = "E:/refs/annoyed.wav"
prompt_text = "うるさい"
prompt_lang = "ja"
""",
    )
    bodies: list[dict[str, object]] = []

    def gsv_handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content.decode("utf-8")))
        assert str(request.url) == "http://127.0.0.1:9880/tts"
        return httpx.Response(200, headers={"Content-Type": "audio/wav"}, content=demo_wav)

    async def _run() -> list[TTSResult]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(gsv_handler)) as client:
            provider = GPTSoVITSProvider(cfg, http_client=client)
            r1 = await provider.synthesize("好啦", expression="soft")
            r2 = await provider.synthesize("别吵", expression="annoyed")  # case-insensitive
            r3 = await provider.synthesize("普通台词", expression="neutral")  # default fallback
            return [r1, r2, r3]

    r1, r2, r3 = asyncio.run(_run())
    assert all(r.is_voice and r.audio_mime == "audio/wav" and r.mouth_envelope for r in (r1, r2, r3))
    assert bodies[0]["ref_audio_path"] == "E:/refs/soft.wav"
    assert bodies[0]["prompt_text"] == "デフォルト"
    assert bodies[1]["ref_audio_path"] == "E:/refs/annoyed.wav"
    assert bodies[1]["prompt_text"] == "うるさい"
    assert bodies[2]["ref_audio_path"] == "E:/refs/default.wav"

    # Missing ref audio degrades cleanly without HTTP call.
    cfg_no_ref = _make_config(
        tmp_path,
        """
[tts]
mode = "gpt_sovits"
[tts.gpt_sovits]
default_ref_audio_path = ""
""",
    )
    called = False

    async def _run_no_ref() -> TTSResult:
        def nope(_req: httpx.Request) -> httpx.Response:
            nonlocal called
            called = True
            return httpx.Response(500)

        async with httpx.AsyncClient(transport=httpx.MockTransport(nope)) as client:
            return await GPTSoVITSProvider(cfg_no_ref, http_client=client).synthesize("Hi")

    res_no_ref = asyncio.run(_run_no_ref())
    assert res_no_ref.mode == "bubble_only"
    assert res_no_ref.fallback_reason == "missing_ref_audio"
    assert called is False


def test_router_voice_streaming_expression_carryover_and_empty_tail(tmp_path: Path) -> None:
    cfg = _make_config(
        tmp_path,
        """
[models.primary]
kind = "openai_compatible"
base_url = "https://example.invalid/v1"
api_key = "sk-test-llm"
model = "mock-llm"

[tts]
mode = "gpt_sovits"
voice_language = "zh"
first_chunk_timeout_sec = 2.0
mouth_envelope_hz = 30
""",
    )
    demo_wav, env = synthesize_demo_voice_wav(duration_sec=0.5, envelope_hz=30)
    rec_tts = _RecordingTTSProvider(demo_wav, env)
    tts_service = TTSService(cfg, providers={"bubble_only": BubbleFallbackProvider(), "gpt_sovits": rec_tts})
    router = MultiModelRouter(
        cfg,
        providers={"openai_compatible": _FakeStreamLLM(["[exp:soft][motion:tilt]第一句。", "第二句！"])},
        tts_service=tts_service,
    )

    async def _collect():
        msg = UserChatMessage(id="u-1", ts=1.0, payload=UserChatPayload(text="测试语音"))
        return [m async for m in router.stream_chat_events(msg, utterance_id="utt-voice-1")]

    events = asyncio.run(_collect())
    perf_frames = [dump_message(e, validate=True) for e in events if e.type == "assistant.perform"]
    non_empty = [f for f in perf_frames if f["payload"]["text_chunk"]]
    tail_frames = [f for f in perf_frames if not f["payload"]["text_chunk"]]

    assert len(non_empty) == 2
    assert len(tail_frames) == 1
    assert tail_frames[0]["payload"]["mode"] == "bubble_only"
    assert tail_frames[0]["payload"]["is_final"] is True

    # Both non-empty sentences used voice mode and passed Draft 2020-12 schema validation.
    for frame in non_empty:
        p = frame["payload"]
        assert p["mode"] == "voice"
        assert p["audio_mime"] == "audio/wav"
        assert not p["audio_b64"].startswith("data:")
        assert p["mouth_envelope"]

    # Expression carried over into second chunk's TTS call; empty tail never invoked TTS.
    assert rec_tts.calls == [("第一句。", "soft"), ("第二句！", "soft")]


def test_router_single_turn_circuit_breaker_on_timeout_and_refused(tmp_path: Path) -> None:
    for failure_mode in ("timeout", "refused"):
        cfg = _make_config(
            tmp_path,
            """
[models.primary]
kind = "openai_compatible"
base_url = "https://example.invalid/v1"
api_key = "sk-test-llm"
model = "mock-llm"

[tts]
mode = "gpt_sovits"
voice_language = "zh"
first_chunk_timeout_sec = 0.08
fallback_to_bubble_on_error = true
""",
        )
        flaky = _FailingThenSlowTTSProvider(mode=failure_mode)
        tts_service = TTSService(
            cfg,
            providers={"bubble_only": BubbleFallbackProvider(), "gpt_sovits": flaky},
        )
        router = MultiModelRouter(
            cfg,
            providers={"openai_compatible": _FakeStreamLLM(["第一句。", "第二句！", "第三句？"])},
            tts_service=tts_service,
        )

        async def _run_two_turns():
            m1 = UserChatMessage(id="u-1", ts=1.0, payload=UserChatPayload(text="轮次1"))
            ev1 = [e async for e in router.stream_chat_events(m1, utterance_id="utt-cb-1")]
            m2 = UserChatMessage(id="u-2", ts=2.0, payload=UserChatPayload(text="轮次2"))
            ev2 = [e async for e in router.stream_chat_events(m2, utterance_id="utt-cb-2")]
            return ev1, ev2

        ev1, ev2 = asyncio.run(_run_two_turns())
        perf1 = [dump_message(e, validate=True) for e in ev1 if e.type == "assistant.perform"]
        perf2 = [dump_message(e, validate=True) for e in ev2 if e.type == "assistant.perform"]

        # Turn 1 emitted all 3 text sentences as bubble_only with ONLY 1 TTS attempt (short-circuited!).
        assert "".join(f["payload"]["text_chunk"] for f in perf1) == "第一句。第二句！第三句？"
        assert all(f["payload"]["mode"] == "bubble_only" for f in perf1)
        assert all(f["payload"]["mode"] == "bubble_only" for f in perf2)
        # Turn 2 also tried once (total = 2, NOT 6).
        assert flaky.call_count == 2


def test_health_exposes_secret_free_tts_and_stt_status(tmp_path: Path) -> None:
    secret_key = "sk-fish-ULTRA-SECRET-NEVER-LEAK"
    cfg = _make_config(
        tmp_path,
        f"""
[tts]
mode = "fish_audio"
mouth_envelope_hz = 30
[tts.fish_audio]
api_key = "{secret_key}"
reference_id = "ref-abc"
format = "wav"
""",
    )
    app = create_app(cfg, stt_provider=DisabledSTTProvider())
    with TestClient(app) as client:
        resp = client.get("/health")
        assert resp.status_code == 200
        raw_text = resp.text
        assert secret_key not in raw_text
        data = resp.json()
        assert data["tts"]["mode"] == "fish_audio"
        assert data["tts"]["fish_audio"]["api_key_configured"] is True
        assert data["tts"]["fish_audio"]["reference_id_configured"] is True
        assert data["stt"] == {"enabled": False, "provider": "disabled", "is_active": False}


def test_disabled_stt_provider_stub() -> None:
    stt = DisabledSTTProvider()
    assert isinstance(stt, STTProvider)
    assert stt.is_active is False

    async def _wake(_word: str) -> None:
        return None

    async def _transcript(_text: str, _is_final: bool) -> None:
        return None

    stt.on_wake_word(_wake)
    stt.on_transcript(_transcript)
    asyncio.run(stt.start_listening())
    asyncio.run(stt.stop_listening())
    assert stt.is_active is False


def test_mock_director_voice_demo_schema_valid() -> None:
    parser = mock_director.build_parser()
    parsed = parser.parse_args(
        ["perform", "--text", "第一句。第二句！", "--expression", "soft", "--motion", "tilt", "--stream", "--voice-demo"]
    )
    assert parsed.voice_demo is True

    msgs = mock_director.build_perform_messages(
        text=parsed.text,
        expression=parsed.expression,
        motion=parsed.motion,
        stream=parsed.stream,
        voice_demo=parsed.voice_demo,
    )
    assert len(msgs) == 2
    for idx, msg in enumerate(msgs):
        dumped = dump_message(msg, validate=True)
        validate_raw_message(dumped)
        parse_outbound_message(dumped)
        p = dumped["payload"]
        assert p["mode"] == "voice"
        assert p["audio_mime"] == "audio/wav"
        assert not p["audio_b64"].startswith("data:")
        raw_wav = base64.b64decode(p["audio_b64"])
        assert is_wav_bytes(raw_wav)
        assert isinstance(p["mouth_envelope"], list) and len(p["mouth_envelope"]) >= 30
        assert all(0.0 <= x <= 1.0 for x in p["mouth_envelope"])
        assert p["is_final"] is (idx == 1)


def test_fish_audio_model_header_stage_cues_and_non_tripping_cue(tmp_path: Path) -> None:
    demo_wav, _ = synthesize_demo_voice_wav(duration_sec=0.45, envelope_hz=30)
    captured_requests: list[tuple[str | None, dict[str, object]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(
            (request.headers.get("model"), json.loads(request.content.decode("utf-8")))
        )
        return httpx.Response(200, headers={"Content-Type": "audio/wav"}, content=demo_wav)

    cfg = _make_config(
        tmp_path,
        """
[models.primary]
kind = "openai_compatible"
base_url = "http://127.0.0.1:8080/v1"
api_key = "sk-llm-keep"
model = "test-chat"

[tts]
mode = "fish_audio"
voice_language = "zh"
[tts.fish_audio]
api_key = "sk-fish-test"
format = "wav"
""",
    )

    async def _run() -> list[AssistantPerformMessage]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
            fish = FishAudioProvider(cfg, http_client=http_client)
            tts = TTSService(cfg, providers={"bubble_only": BubbleFallbackProvider(), "fish_audio": fish})
            fake_llm = _FakeStreamLLM(["[exp:soft][motion:sigh]（叹气。）", "（小声）真拿你没办法！"])
            router = MultiModelRouter(
                cfg,
                providers={"openai_compatible": fake_llm, "gemini": fake_llm},
                tts_service=tts,
            )
            chat = UserChatMessage(id="u-cue", ts=1.0, payload=UserChatPayload(text="嗨"))
            out: list[AssistantPerformMessage] = []
            async for ev in router.stream_chat_events(chat):
                if isinstance(ev, AssistantPerformMessage):
                    out.append(ev)
            return out

    performs = asyncio.run(_run())
    # Sentence 1 ("（叹气。）") is non-spoken -> bubble_only WITHOUT tripping circuit breaker!
    # Sentence 2 ("（小声）真拿你没办法！") strips "（小声）" for TTS while keeping full bubble text!
    assert len(performs) >= 2
    assert performs[0].payload.mode == "bubble_only"
    assert performs[0].payload.text_chunk == "（叹气。）"
    assert performs[1].payload.mode == "voice"
    assert performs[1].payload.text_chunk == "（小声）真拿你没办法！"
    assert len(captured_requests) == 1
    sent_model, sent_body = captured_requests[0]
    assert sent_model == "s2.1-pro-free"
    assert sent_body["text"] == "真拿你没办法！"


def test_gpt_sovits_dynamic_weight_loading_and_cut5_params(tmp_path: Path) -> None:
    demo_wav, _ = synthesize_demo_voice_wav(duration_sec=0.4, envelope_hz=30)
    calls: list[tuple[str, str]] = []
    tts_bodies: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, str(request.url)))
        if request.url.path == "/tts":
            tts_bodies.append(json.loads(request.content.decode("utf-8")))
            return httpx.Response(200, headers={"Content-Type": "audio/wav"}, content=demo_wav)
        return httpx.Response(200, json={"ok": True})

    cfg = _make_config(
        tmp_path,
        """
[tts]
mode = "gpt_sovits"
[tts.gpt_sovits]
base_url = "http://127.0.0.1:9880"
default_ref_audio_path = "E:/refs/kurisu.wav"
default_prompt_text = "助手じゃない"
gpt_weights_path = "E:/weights/kurisu.ckpt"
sovits_weights_path = "E:/weights/kurisu.pth"
""",
    )

    async def _run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
            gsv = GPTSoVITSProvider(cfg, http_client=http_client)
            r1 = await gsv.synthesize("第一句测试")
            r2 = await gsv.synthesize("第二句复用已挂载权重")
            assert r1.is_voice and r2.is_voice

    asyncio.run(_run())
    # Weights loaded only once across both calls
    weight_calls = [u for m, u in calls if m == "GET"]
    assert len(weight_calls) == 2
    assert "set_gpt_weights" in weight_calls[0]
    assert "set_sovits_weights" in weight_calls[1]
    assert len(tts_bodies) == 2
    assert tts_bodies[0]["text_split_method"] == "cut5"
    assert tts_bodies[0]["parallel_infer"] is False


def test_visual_audio_settings_api_and_probe(tmp_path: Path) -> None:
    cfg = _make_config(
        tmp_path,
        """
[models.primary]
kind = "openai_compatible"
base_url = "http://127.0.0.1:8080/v1beta/openai"
api_key = "sk-llm-do-not-overwrite-123456"
model = "gemini-3.8-flash"
""",
    )
    app = create_app(cfg, stt_provider=DisabledSTTProvider())
    with TestClient(app) as client:
        r0 = client.get("/api/settings/audio")
        assert r0.status_code == 200
        v0 = r0.json()
        assert v0["ok"] is True
        assert v0["tts"]["enabled"] is False
        assert v0["tts"]["mode"] == "bubble_only"
        assert v0["stt"]["enabled"] is False

        # Enable TTS (Fish Audio) + toggle STT opt-in on
        r1 = client.post(
            "/api/settings/audio",
            json={
                "tts": {
                    "enabled": True,
                    "preferred_engine": "fish_audio",
                    "show_bubble_with_voice": True,
                    "fish_audio": {
                        "api_key": "sk-fish-private-key-9999",
                        "model": "s2.1-pro-free",
                        "reference_id": "kurisu-voice-id",
                        "proxy_url": "http://127.0.0.1:7897",
                    },
                },
                "stt": {
                    "enabled": True,
                    "provider": "openai_compatible",
                },
            },
        )
        assert r1.status_code == 200
        assert "sk-fish-private-key-9999" not in r1.text
        v1 = r1.json()
        assert v1["tts"]["enabled"] is True
        assert v1["tts"]["mode"] == "fish_audio"
        assert v1["tts"]["fish_audio"]["has_api_key"] is True
        assert v1["tts"]["fish_audio"]["proxy_url"] == "http://127.0.0.1:7897"
        assert v1["stt"]["enabled"] is True

        # Turn TTS master switch OFF -> mode becomes bubble_only while preferred_engine & key stay saved!
        r2 = client.post(
            "/api/settings/audio",
            json={"tts": {"enabled": False, "preferred_engine": "gpt_sovits"}},
        )
        assert r2.status_code == 200
        v2 = r2.json()
        assert v2["tts"]["enabled"] is False
        assert v2["tts"]["mode"] == "bubble_only"
        assert v2["tts"]["preferred_engine"] == "gpt_sovits"
        assert v2["tts"]["fish_audio"]["has_api_key"] is True
        # Existing LLM primary key untouched!
        assert cfg.raw()["models"]["primary"]["api_key"] == "sk-llm-do-not-overwrite-123456"

        # Offline demo probe returns valid WAV & envelope
        r_probe = client.post("/api/settings/audio/test", json={"engine": "demo"})
        assert r_probe.status_code == 200
        p_data = r_probe.json()
        assert p_data["ok"] is True
        assert p_data["audio_mime"] == "audio/wav"
        assert len(p_data["mouth_envelope"]) >= 30


def test_japanese_voice_with_chinese_subtitle_dual_track_and_fallback(tmp_path: Path) -> None:
    demo_wav, env = synthesize_demo_voice_wav(duration_sec=0.35, envelope_hz=30)
    cfg = _make_config(
        tmp_path,
        """
[models.primary]
kind = "openai_compatible"
base_url = "http://127.0.0.1:8080/v1"
api_key = "sk-test"
model = "test-model"

[tts]
mode = "gpt_sovits"
voice_language = "ja"
""",
    )

    rec_tts = _RecordingTTSProvider(demo_wav, env)
    tts_svc = TTSService(
        cfg,
        providers={"bubble_only": BubbleFallbackProvider(), "gpt_sovits": rec_tts},
    )

    # Stream both multi-chunk split [ja:...] AND a 3rd sentence omitting [ja:...] to test fast_gate fallback
    class _DualTrackLLM(_FakeStreamLLM):
        async def complete(
            self,
            target: ProviderTarget,
            messages: list[ChatMessage],
            *,
            tools: list[ToolDefinition] | None = None,
        ) -> CompletionResult:
            return CompletionResult(text="勝手に実験器具に触らないでよ。", model=target.model)

    fake_llm = _DualTrackLLM(
        [
            "[exp:flustered][motion:shy][ja:ちょっと、勝手にクリス",
            "ティーナって呼ばないでよ！]喂，谁允许你擅自叫我克里斯蒂娜的！",
            "[exp:calm][ja:……まあ、用があるなら聞くけど。]……算了，有事我姑且听听。别乱动我的实验器材。",
        ]
    )
    router = MultiModelRouter(
        cfg,
        providers={"openai_compatible": fake_llm, "gemini": fake_llm},
        tts_service=tts_svc,
    )

    async def _collect() -> list[AssistantPerformMessage]:
        chat = UserChatMessage(id="u-ja", ts=1.0, payload=UserChatPayload(text="克里斯蒂娜！"))
        items: list[AssistantPerformMessage] = []
        async for ev in router.stream_chat_events(chat):
            if isinstance(ev, AssistantPerformMessage) and ev.payload.text_chunk:
                items.append(ev)
        return items

    performs = asyncio.run(_collect())
    assert [p.payload.text_chunk for p in performs] == [
        "喂，谁允许你擅自叫我克里斯蒂娜的！",
        "……算了，有事我姑且听听。",
        "别乱动我的实验器材。",
    ]
    assert [spoken for spoken, _expr in rec_tts.calls] == [
        "ちょっと、勝手にクリスティーナって呼ばないでよ！",
        "……まあ、用があるなら聞くけど。",
        "勝手に実験器具に触らないでよ。",
    ]
    # History stores pure Chinese subtitles only (zero [ja:...] pollution)
    assert "クリスティーナ" not in (router.last_route.final_text if router.last_route else "")
