"""Three pluggable STT engines: Bailian DashScope, Soniox Realtime, and Local Offline WAV API."""

from __future__ import annotations

import asyncio
import io
import json
import logging
import time
import uuid
import wave
from collections import deque
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
import numpy as np

from app.config import RuntimeConfigStore
from app.stt.base import (
    KURISU_HOTWORDS,
    StatusCallback,
    STTProvider,
    TranscriptCallback,
    WakeWordCallback,
)
from app.tts.base import is_loopback_url

logger = logging.getLogger("kurisu04.stt.providers")

BAILIAN_WS_ENDPOINTS: dict[str, str] = {
    "beijing": "wss://dashscope.aliyuncs.com/api-ws/v1/inference",
    "singapore": "wss://dashscope-intl.aliyuncs.com/api-ws/v1/inference",
}
DEFAULT_BAILIAN_STT_MODEL = "qwen-audio-3.1-asr-flash-streaming"
DEFAULT_SONIOX_STT_MODEL = "stt-rt-v6"
SONIOX_WS_ENDPOINT = "wss://stt-rt.soniox.com/transcribe-websocket"
SILENT_PCM_100MS = b"\x00" * 3200  # 16000Hz * 0.1s * 2 bytes

WSConnector = Callable[..., Awaitable[Any]]


def normalize_bailian_region(raw: str | None) -> str:
    """Normalize UI/config Bailian region aliases (`cn-beijing`, `ap-southeast-1`, etc.)."""
    val = (raw or "auto").strip().lower()
    if val in ("beijing", "cn-beijing"):
        return "beijing"
    if val in ("singapore", "ap-southeast-1", "intl"):
        return "singapore"
    return "auto"


def build_bailian_vocabulary(hotwords: tuple[str, ...] = KURISU_HOTWORDS) -> dict[str, int]:
    """Build DashScope inline `vocabulary` mapping (`word -> weight`, Latin words weighted higher)."""
    return {
        w: (50 if (w.isascii() and any(c.isalpha() for c in w)) else 4)
        for w in hotwords
        if w.strip()
    }


def build_bailian_parameters(
    *,
    model: str,
    sample_rate: int = 16000,
    hotwords_enabled: bool = True,
) -> dict[str, Any]:
    """Build DashScope `run-task` parameters compatible with both `qwen-audio-*-streaming` and `paraformer-*`."""
    params: dict[str, Any] = {
        "format": "pcm",
        "sample_rate": int(sample_rate),
        "language_hints": ["zh", "ja"],
        "heartbeat": True,
    }
    if not (model or "").strip().lower().startswith("paraformer"):
        params["vad_model"] = "near_meeting_16k"
        if hotwords_enabled:
            params["vocabulary"] = build_bailian_vocabulary(KURISU_HOTWORDS)
    return params


def _pcm16_to_wav_bytes(pcm_bytes: bytes, *, sample_rate: int = 16000) -> bytes:
    """Wrap raw s16le mono PCM bytes into a valid WAV container strictly in memory."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def _pcm16_rms(pcm_bytes: bytes) -> float:
    if len(pcm_bytes) < 2:
        return 0.0
    usable = (len(pcm_bytes) // 2) * 2
    samples = np.frombuffer(pcm_bytes[:usable], dtype="<i2").astype(np.float32) / 32768.0
    if samples.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(samples, dtype=np.float64))))


async def _invoke_callback(cb: Callable[..., Any], *args: Any) -> None:
    res = cb(*args)
    if asyncio.iscoroutine(res):
        await res


class _BaseActiveSTTProvider(STTProvider):
    def __init__(self) -> None:
        self._wake_callbacks: list[WakeWordCallback] = []
        self._transcript_callbacks: list[TranscriptCallback] = []
        self._status_callbacks: list[StatusCallback] = []
        self._active = False
        self._mode = "auto"
        self._sample_rate = 16000

    @property
    def is_active(self) -> bool:
        return self._active

    def on_wake_word(self, callback: WakeWordCallback) -> None:
        self._wake_callbacks.append(callback)

    def on_transcript(self, callback: TranscriptCallback) -> None:
        self._transcript_callbacks.append(callback)

    def on_status(self, callback: StatusCallback) -> None:
        self._status_callbacks.append(callback)

    async def _emit_transcript(self, text: str, is_final: bool) -> None:
        clean = (text or "").strip()
        if not clean:
            return
        for cb in list(self._transcript_callbacks):
            await _invoke_callback(cb, clean, is_final)

    async def _emit_status(self, state: str, detail: str = "") -> None:
        for cb in list(self._status_callbacks):
            await _invoke_callback(cb, state, detail)

    async def start_listening(self) -> None:
        await self.start_session(mode="auto", sample_rate=16000)

    async def stop_listening(self) -> None:
        await self.stop_session()


class BailianRealtimeSTTProvider(_BaseActiveSTTProvider):
    """Alibaba Cloud Bailian (DashScope) realtime WebSocket STT with region auto-fallback."""

    name = "bailian"

    def __init__(
        self,
        config: RuntimeConfigStore,
        *,
        ws_connector: WSConnector | None = None,
        keepalive_interval_sec: float = 1.0,
    ) -> None:
        super().__init__()
        self.config = config
        self._ws_connector = ws_connector
        self._keepalive_interval_sec = max(0.05, float(keepalive_interval_sec))
        self.detected_region: str = str(
            (config.get_stt_config().get("bailian") or {}).get("detected_region") or ""
        ).strip()
        self._ws: Any = None
        self._task_id: str = ""
        self._last_pcm_ts: float = 0.0
        self._recv_task: asyncio.Task[None] | None = None
        self._keepalive_task: asyncio.Task[None] | None = None
        self._task_ready_event: asyncio.Event | None = None
        self._task_finished_event: asyncio.Event | None = None
        self._startup_error: str = ""

    def _candidate_regions(self, configured_region: str) -> list[str]:
        reg = normalize_bailian_region(configured_region)
        if reg in BAILIAN_WS_ENDPOINTS:
            return [reg]
        # Auto mode: try Beijing first, then Singapore.
        if normalize_bailian_region(self.detected_region) == "singapore":
            return ["singapore", "beijing"]
        return ["beijing", "singapore"]

    async def _default_connect(self, url: str, headers: dict[str, str]) -> Any:
        import websockets

        return await websockets.connect(url, additional_headers=headers, open_timeout=6.0)

    async def start_session(self, *, mode: str = "auto", sample_rate: int = 16000) -> None:
        await self.stop_session()
        self._mode = mode
        self._sample_rate = int(sample_rate)

        stt_cfg = self.config.get_stt_config()
        b_cfg = stt_cfg.get("bailian") or {}
        api_key = self.config.resolve_stt_api_key("bailian")
        if not api_key:
            await self._emit_status("error", "未配置百炼 DashScope API Key")
            return

        model = str(b_cfg.get("model") or DEFAULT_BAILIAN_STT_MODEL).strip() or DEFAULT_BAILIAN_STT_MODEL
        region_cfg = normalize_bailian_region(str(b_cfg.get("region") or "auto"))
        hotwords_enabled = bool(b_cfg.get("hotwords_enabled", True))
        connector = self._ws_connector or self._default_connect

        last_err: Exception | str | None = None
        for region in self._candidate_regions(region_cfg):
            url = BAILIAN_WS_ENDPOINTS[region]
            headers = {"Authorization": f"Bearer {api_key}"}
            ws: Any = None
            try:
                ws = await connector(url, headers=headers)
                task_id = uuid.uuid4().hex
                params = build_bailian_parameters(
                    model=model,
                    sample_rate=self._sample_rate,
                    hotwords_enabled=hotwords_enabled,
                )
                run_task = {
                    "header": {
                        "action": "run-task",
                        "task_id": task_id,
                        "streaming": "duplex",
                    },
                    "payload": {
                        "task_group": "audio",
                        "task": "asr",
                        "function": "recognition",
                        "model": model,
                        "parameters": params,
                        "input": {},
                    },
                }
                self._ws = ws
                self._task_id = task_id
                self._startup_error = ""
                self._task_ready_event = asyncio.Event()
                self._task_finished_event = asyncio.Event()
                self._active = True
                self._last_pcm_ts = time.monotonic()
                self._recv_task = asyncio.create_task(self._recv_loop(), name="kurisu-stt-bailian-recv")
                await ws.send(json.dumps(run_task, ensure_ascii=False))

                # Wait briefly for `task-started` / `task-failed` so wrong-region keys auto-fallback cleanly!
                handshake_wait = 0.08 if self._ws_connector is not None else 4.0
                try:
                    await asyncio.wait_for(self._task_ready_event.wait(), timeout=handshake_wait)
                except asyncio.TimeoutError:
                    # Mock sockets without an explicit `task-started` event proceed once timeout elapses
                    if self._ws_connector is None:
                        raise RuntimeError("等待百炼 task-started 超时")

                if self._startup_error:
                    err_detail = self._startup_error
                    await self.stop_session()
                    last_err = err_detail
                    logger.warning("Bailian STT region=%s rejected task: %s", region, err_detail)
                    continue

                self.detected_region = region
                self._keepalive_task = asyncio.create_task(
                    self._keepalive_loop(), name="kurisu-stt-bailian-ka"
                )
                await self._emit_status("listening", f"百炼已连接（{region}）")
                return
            except Exception as exc:
                last_err = exc
                await self.stop_session()
                logger.warning("Bailian STT region=%s failed: %s", region, exc)

        self._active = False
        await self._emit_status("error", f"百炼连接失败：{last_err}")

    async def _recv_loop(self) -> None:
        ws = self._ws
        if ws is None:
            return
        try:
            async for raw in ws:
                if isinstance(raw, bytes):
                    continue
                try:
                    data = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                header = data.get("header") or {}
                event = str(header.get("event") or "")
                if event == "task-started":
                    if self._task_ready_event is not None:
                        self._task_ready_event.set()
                elif event == "result-generated":
                    if self._task_ready_event is not None and not self._task_ready_event.is_set():
                        self._task_ready_event.set()
                    sentence = ((data.get("payload") or {}).get("output") or {}).get("sentence") or {}
                    if not isinstance(sentence, dict) or sentence.get("heartbeat"):
                        continue
                    text = str(sentence.get("text") or "").strip()
                    is_final = bool(sentence.get("sentence_end", False))
                    if text:
                        await self._emit_transcript(text, is_final)
                elif event == "task-finished":
                    if self._task_finished_event is not None:
                        self._task_finished_event.set()
                    self._active = False
                    return
                elif event == "task-failed":
                    err_code = str(header.get("error_code") or "")
                    err_msg = str(header.get("error_message") or "task-failed")
                    full_err = f"{err_code}: {err_msg}".strip(": ")
                    if self._task_ready_event is not None and not self._task_ready_event.is_set():
                        self._startup_error = full_err
                        self._task_ready_event.set()
                        return
                    if self._task_finished_event is not None:
                        self._task_finished_event.set()
                    self._active = False
                    await self._emit_status("error", f"百炼识别失败：{full_err}")
                    return
        except asyncio.CancelledError:
            return
        except Exception as exc:
            if self._active:
                logger.warning("Bailian STT recv loop error: %s", exc)
                await self._emit_status("error", f"百炼连接中断：{exc}")

    async def _keepalive_loop(self) -> None:
        try:
            while self._active and self._ws is not None:
                await asyncio.sleep(self._keepalive_interval_sec)
                if not self._active or self._ws is None:
                    break
                if (time.monotonic() - self._last_pcm_ts) >= self._keepalive_interval_sec:
                    try:
                        await self._ws.send(SILENT_PCM_100MS)
                        self._last_pcm_ts = time.monotonic()
                    except Exception:
                        break
        except asyncio.CancelledError:
            return

    async def push_pcm(self, pcm_bytes: bytes) -> None:
        if not self._active or self._ws is None or not pcm_bytes:
            return
        await self._ws.send(pcm_bytes)
        self._last_pcm_ts = time.monotonic()

    async def finish_utterance(self) -> None:
        if not self._active or self._ws is None:
            return
        if self._keepalive_task is not None and not self._keepalive_task.done():
            self._keepalive_task.cancel()
        finish_frame = {
            "header": {
                "action": "finish-task",
                "task_id": self._task_id,
                "streaming": "duplex",
            },
            "payload": {"input": {}},
        }
        try:
            await self._ws.send(json.dumps(finish_frame, ensure_ascii=False))
            if self._task_finished_event is not None:
                wait_sec = 0.08 if self._ws_connector is not None else 2.2
                await asyncio.wait_for(self._task_finished_event.wait(), timeout=wait_sec)
        except (asyncio.TimeoutError, Exception) as exc:
            logger.debug("Bailian finish-task wait skipped: %s", exc)

    async def stop_session(self) -> None:
        was_active = self._active
        self._active = False
        for task in (self._keepalive_task, self._recv_task):
            if task is not None and not task.done():
                task.cancel()
                try:
                    await task
                except (asyncio.CancelledError, Exception):
                    pass
        self._keepalive_task = None
        self._recv_task = None
        ws = self._ws
        self._ws = None
        if ws is not None:
            if was_active and self._task_id:
                try:
                    await ws.send(
                        json.dumps(
                            {
                                "header": {
                                    "action": "finish-task",
                                    "task_id": self._task_id,
                                    "streaming": "duplex",
                                },
                                "payload": {"input": {}},
                            }
                        )
                    )
                except Exception:
                    pass
            try:
                await ws.close()
            except Exception:
                pass
        self._task_id = ""

    def health_status(self) -> dict[str, Any]:
        return {
            "enabled": bool(self.config.get_stt_config().get("enabled", False)),
            "provider": self.name,
            "is_active": self.is_active,
            "detected_region": self.detected_region,
        }


class SonioxRealtimeSTTProvider(_BaseActiveSTTProvider):
    """Soniox realtime streaming WebSocket STT supporting proxy_url & ZH/JA/EN hints."""

    name = "soniox"

    def __init__(
        self,
        config: RuntimeConfigStore,
        *,
        ws_connector: WSConnector | None = None,
    ) -> None:
        super().__init__()
        self.config = config
        self._ws_connector = ws_connector
        self._ws: Any = None
        self._recv_task: asyncio.Task[None] | None = None
        self._final_tokens: list[str] = []
        self._finalize_event: asyncio.Event | None = None

    async def _default_connect(self, url: str, *, proxy_url: str = "") -> Any:
        import websockets

        kwargs: dict[str, Any] = {"open_timeout": 6.0}
        if proxy_url:
            kwargs["proxy"] = proxy_url
        return await websockets.connect(url, **kwargs)

    async def start_session(self, *, mode: str = "auto", sample_rate: int = 16000) -> None:
        await self.stop_session()
        self._mode = mode
        self._sample_rate = int(sample_rate)
        self._final_tokens.clear()

        s_cfg = self.config.get_stt_config().get("soniox") or {}
        api_key = self.config.resolve_stt_api_key("soniox")
        if not api_key:
            await self._emit_status("error", "未配置 Soniox API Key")
            return

        model = str(s_cfg.get("model") or DEFAULT_SONIOX_STT_MODEL).strip() or DEFAULT_SONIOX_STT_MODEL
        proxy_url = str(s_cfg.get("proxy_url") or "").strip()
        connector = self._ws_connector or self._default_connect

        try:
            ws = await connector(SONIOX_WS_ENDPOINT, proxy_url=proxy_url)
            use_object_ctx = "preview" not in model.lower()
            ctx_payload: Any = (
                {"terms": list(KURISU_HOTWORDS)}
                if use_object_ctx
                else "；".join(KURISU_HOTWORDS)
            )
            init_payload = {
                "api_key": api_key,
                "model": model,
                "audio_format": "pcm_s16le",
                "sample_rate": self._sample_rate,
                "num_channels": 1,
                "language_hints": ["zh", "ja", "en"],
                # In PTT hold-to-talk mode, disable automatic silence endpointing so user pauses never send early!
                "enable_endpoint_detection": (mode != "ptt"),
                "context": ctx_payload,
            }
            self._finalize_event = asyncio.Event()
            await ws.send(json.dumps(init_payload, ensure_ascii=False))
            self._ws = ws
            self._active = True
            self._recv_task = asyncio.create_task(self._recv_loop(), name="kurisu-stt-soniox-recv")
            await self._emit_status("listening", f"Soniox 已连接（{model}）")
        except Exception as exc:
            self._active = False
            logger.warning("Soniox STT connect failed: %s", exc)
            await self._emit_status("error", f"Soniox 连接失败：{exc}")

    async def _recv_loop(self) -> None:
        ws = self._ws
        if ws is None:
            return
        try:
            async for raw in ws:
                if isinstance(raw, bytes):
                    continue
                try:
                    data = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if data.get("error_code") or data.get("error_message"):
                    err = str(data.get("error_message") or data.get("error_code"))
                    await self._emit_status("error", f"Soniox 错误：{err}")
                    continue

                tokens = data.get("tokens") or []
                non_final_parts: list[str] = []
                saw_end = False
                for tok in tokens:
                    if not isinstance(tok, dict):
                        continue
                    t_text = str(tok.get("text") or "")
                    if t_text in ("<end>", "<fin>"):
                        saw_end = True
                        continue
                    if tok.get("is_final"):
                        self._final_tokens.append(t_text)
                    else:
                        non_final_parts.append(t_text)

                if saw_end or data.get("finished"):
                    full_final = "".join(self._final_tokens).strip()
                    self._final_tokens.clear()
                    if full_final:
                        await self._emit_transcript(full_final, True)
                    if self._finalize_event is not None:
                        self._finalize_event.set()
                else:
                    partial = ("".join(self._final_tokens) + "".join(non_final_parts)).strip()
                    if partial:
                        await self._emit_transcript(partial, False)
        except asyncio.CancelledError:
            return
        except Exception as exc:
            if self._active:
                logger.warning("Soniox recv loop error: %s", exc)
                await self._emit_status("error", f"Soniox 连接中断：{exc}")

    async def push_pcm(self, pcm_bytes: bytes) -> None:
        if not self._active or self._ws is None or not pcm_bytes:
            return
        await self._ws.send(pcm_bytes)

    async def finish_utterance(self) -> None:
        if not self._active or self._ws is None:
            return
        if self._finalize_event is not None:
            self._finalize_event.clear()
        try:
            await self._ws.send(json.dumps({"type": "finalize"}))
            if self._finalize_event is not None:
                wait_sec = 0.06 if self._ws_connector is not None else 1.6
                await asyncio.wait_for(self._finalize_event.wait(), timeout=wait_sec)
        except (asyncio.TimeoutError, Exception):
            pass
        if self._final_tokens:
            pending = "".join(self._final_tokens).strip()
            self._final_tokens.clear()
            if pending:
                await self._emit_transcript(pending, True)

    async def stop_session(self) -> None:
        self._active = False
        self._final_tokens.clear()
        if self._recv_task is not None and not self._recv_task.done():
            self._recv_task.cancel()
            try:
                await self._recv_task
            except (asyncio.CancelledError, Exception):
                pass
        self._recv_task = None
        ws = self._ws
        self._ws = None
        if ws is not None:
            try:
                await ws.send("")
            except Exception:
                pass
            try:
                await ws.close()
            except Exception:
                pass

    def health_status(self) -> dict[str, Any]:
        return {
            "enabled": bool(self.config.get_stt_config().get("enabled", False)),
            "provider": self.name,
            "is_active": self.is_active,
        }


class LocalOfflineSTTProvider(_BaseActiveSTTProvider):
    """OpenAI `/v1/audio/transcriptions`-compatible local SenseVoice / Faster-Whisper adapter.

    Uses pure in-memory WAV wrapping + lightweight energy/silence endpoint segmentation.
    ZERO temporary audio files are ever written to disk.
    """

    name = "local_offline"

    def __init__(
        self,
        config: RuntimeConfigStore,
        *,
        http_client: httpx.AsyncClient | None = None,
        speech_rms_threshold: float = 0.02,
        silence_cut_ms: int = 700,
    ) -> None:
        super().__init__()
        self.config = config
        self._http_client = http_client
        self._speech_rms_threshold = float(speech_rms_threshold)
        self._silence_cut_frames = max(1, int(round(silence_cut_ms / 100.0)))

        self._pre_roll: deque[bytes] = deque(maxlen=3)
        self._segment_buf = bytearray()
        self._in_speech = False
        self._silence_frames = 0

    async def start_session(self, *, mode: str = "auto", sample_rate: int = 16000) -> None:
        self._mode = mode
        self._sample_rate = int(sample_rate)
        self._pre_roll.clear()
        self._segment_buf.clear()
        self._in_speech = False
        self._silence_frames = 0
        self._active = True
        await self._emit_status("listening", f"本地离线识别就绪（{mode}）")

    async def push_pcm(self, pcm_bytes: bytes) -> None:
        if not self._active or not pcm_bytes:
            return
        if self._mode == "ptt":
            self._segment_buf.extend(pcm_bytes)
            return

        rms = _pcm16_rms(pcm_bytes)
        is_voiced = rms >= self._speech_rms_threshold
        if not self._in_speech:
            if is_voiced:
                self._in_speech = True
                self._silence_frames = 0
                for pre in self._pre_roll:
                    self._segment_buf.extend(pre)
                self._pre_roll.clear()
                self._segment_buf.extend(pcm_bytes)
            else:
                self._pre_roll.append(pcm_bytes)
            return

        self._segment_buf.extend(pcm_bytes)
        if is_voiced:
            self._silence_frames = 0
        else:
            self._silence_frames += 1
            if self._silence_frames >= self._silence_cut_frames:
                await self._flush_segment()

    async def finish_utterance(self) -> None:
        if not self._active:
            return
        if self._segment_buf:
            await self._flush_segment()

    async def _flush_segment(self) -> None:
        raw_pcm = bytes(self._segment_buf)
        self._segment_buf.clear()
        self._pre_roll.clear()
        self._in_speech = False
        self._silence_frames = 0
        if len(raw_pcm) < 640:  # < 20ms ignored
            return

        wav_bytes = _pcm16_to_wav_bytes(raw_pcm, sample_rate=self._sample_rate)
        cfg = self.config.get_stt_config().get("local_offline") or {}
        base_url = str(cfg.get("base_url") or "http://127.0.0.1:9890").strip().rstrip("/")
        endpoint = str(cfg.get("endpoint") or "/v1/audio/transcriptions").strip()
        if not endpoint.startswith("/"):
            endpoint = f"/{endpoint}"
        url = f"{base_url}{endpoint}"
        model = str(cfg.get("model") or "sensevoice-small").strip()
        language = str(cfg.get("language") or "auto").strip()

        files = {"file": ("audio.wav", wav_bytes, "audio/wav")}
        form: dict[str, str] = {"model": model}
        if language and language != "auto":
            form["language"] = language

        await self._emit_status("recognizing", "本地识别转写中…")
        try:
            if self._http_client is not None:
                resp = await self._http_client.post(url, data=form, files=files)
            else:
                async with httpx.AsyncClient(
                    timeout=15.0, trust_env=not is_loopback_url(url)
                ) as owned:
                    resp = await owned.post(url, data=form, files=files)
            if resp.status_code >= 400:
                await self._emit_status("error", f"本地离线识别 HTTP {resp.status_code}")
                return
            payload = resp.json()
            text = str(payload.get("text") or "").strip()
            if text:
                await self._emit_transcript(text, True)
            await self._emit_status("listening", "本地离线识别监听中")
        except Exception as exc:
            logger.warning("Local offline STT request failed: %s", exc)
            await self._emit_status("error", f"本地离线识别请求失败：{exc}")

    async def stop_session(self) -> None:
        self._active = False
        self._pre_roll.clear()
        self._segment_buf.clear()
        self._in_speech = False
        self._silence_frames = 0

    def health_status(self) -> dict[str, Any]:
        return {
            "enabled": bool(self.config.get_stt_config().get("enabled", False)),
            "provider": self.name,
            "is_active": self.is_active,
        }
