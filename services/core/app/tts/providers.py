"""Concrete TTS providers: BubbleFallback, Fish Audio, and GPT-SoVITS (api_v2)."""

from __future__ import annotations

import asyncio
import base64
import re
from typing import Any

import httpx

from app.config import RuntimeConfigStore
from app.tts.base import (
    TTSProvider,
    TTSProviderError,
    TTSResult,
    audio_format_to_mime,
    is_loopback_url,
)
from app.tts.envelope import extract_wav_mouth_envelope, is_wav_bytes

DEFAULT_FISH_AUDIO_MODEL = "s2.1-pro-free"
FISH_AUDIO_MODELS = ("s2.1-pro-free", "s2.1-pro", "s2-pro", "drama-3", "s1")

# Strip stage/action parentheticals such as （叹气）, (小声), 【轻笑】 so TTS never reads them out loud,
# while preserving normal dialogue text shown in the subtitle bubble.
_STAGE_DIRECTION_RE = re.compile(
    r"(?:（[^（）]{1,24}）|\([^()\n]{1,24}\)|【[^【】]{1,24}】)"
)


def clean_spoken_text(raw_text: str) -> str:
    """Remove non-spoken stage-direction brackets and trim surrounding whitespace."""
    cleaned = _STAGE_DIRECTION_RE.sub("", raw_text or "").strip()
    # If nothing remains except punctuation/symbols, treat as non-spoken
    if not cleaned or not any(ch.isalnum() for ch in cleaned):
        return ""
    return cleaned


class BubbleFallbackProvider(TTSProvider):
    """Silent bubble-only provider that performs zero network calls."""

    name = "bubble_only"

    async def synthesize(
        self,
        text: str,
        *,
        expression: str | None = None,
        envelope_hz: int = 30,
    ) -> TTSResult:
        return TTSResult(mode="bubble_only", provider=self.name)


class FishAudioProvider(TTSProvider):
    """Fish Audio HTTP TTS adapter reading `[tts.fish_audio]` settings."""

    name = "fish_audio"

    def __init__(
        self,
        config: RuntimeConfigStore,
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.config = config
        self._injected_client = http_client
        self._pooled_client: httpx.AsyncClient | None = None
        self._pooled_key: tuple[str, bool, float] | None = None

    async def synthesize(
        self,
        text: str,
        *,
        expression: str | None = None,
        envelope_hz: int = 30,
    ) -> TTSResult:
        spoken_text = clean_spoken_text(text)
        if not spoken_text:
            return TTSResult(
                mode="bubble_only",
                provider=self.name,
                fallback_reason="non_spoken_cue",
            )

        tts_cfg = self.config.get_tts_config()
        fish_cfg = tts_cfg.get("fish_audio") or {}
        base_url = str(fish_cfg.get("base_url") or "https://api.fish.audio/v1/tts").strip()
        api_key = self.config.resolve_fish_audio_api_key()
        if not api_key:
            return TTSResult(
                mode="bubble_only",
                provider=self.name,
                fallback_reason="missing_api_key",
            )

        fish_model = str(fish_cfg.get("model") or DEFAULT_FISH_AUDIO_MODEL).strip() or DEFAULT_FISH_AUDIO_MODEL
        reference_id = str(fish_cfg.get("reference_id") or "").strip()
        audio_format = str(fish_cfg.get("format") or "mp3").strip().lower()
        latency = str(fish_cfg.get("latency") or "balanced").strip()
        proxy_url = str(fish_cfg.get("proxy_url") or "").strip()
        req_timeout = max(10.0, float(tts_cfg.get("first_chunk_timeout_sec", 12.0)) + 2.0)

        payload: dict[str, Any] = {
            "text": spoken_text,
            "format": audio_format,
            "latency": latency,
        }
        if reference_id:
            payload["reference_id"] = reference_id

        headers = {
            "Authorization": f"Bearer {api_key}",
            "model": fish_model,
            "Content-Type": "application/json",
            "Accept": "*/*",
        }

        resp = await self._post_json(
            base_url,
            headers=headers,
            json_body=payload,
            proxy_url=proxy_url,
            timeout_sec=req_timeout,
        )
        if resp.status_code == 402:
            raise TTSProviderError(
                f"Fish Audio HTTP 402 (余额不足，建议切换免费模型 {DEFAULT_FISH_AUDIO_MODEL})"
            )
        if resp.status_code >= 400:
            raise TTSProviderError(f"Fish Audio HTTP {resp.status_code}")

        audio_bytes = resp.content
        if not audio_bytes:
            raise TTSProviderError("Fish Audio returned empty audio body")

        audio_mime = audio_format_to_mime(
            audio_format,
            content_type=resp.headers.get("content-type"),
        )
        mouth_env = (
            extract_wav_mouth_envelope(audio_bytes, target_hz=envelope_hz)
            if audio_mime == "audio/wav" or is_wav_bytes(audio_bytes)
            else None
        )
        return TTSResult(
            mode="voice",
            provider=self.name,
            audio_bytes=audio_bytes,
            audio_b64=base64.b64encode(audio_bytes).decode("ascii"),
            audio_mime=audio_mime,
            mouth_envelope=mouth_env,
        )

    async def _get_or_create_client(
        self,
        url: str,
        *,
        proxy_url: str,
        timeout_sec: float,
    ) -> httpx.AsyncClient:
        loopback = is_loopback_url(url)
        eff_proxy = "" if loopback else proxy_url
        key = (eff_proxy, loopback, round(timeout_sec, 1))
        if self._pooled_client is not None and not self._pooled_client.is_closed and self._pooled_key == key:
            return self._pooled_client
        if self._pooled_client is not None and not self._pooled_client.is_closed:
            try:
                await self._pooled_client.aclose()
            except Exception:
                pass
        timeout_cfg = httpx.Timeout(timeout_sec, connect=min(8.0, timeout_sec))
        if loopback:
            client = httpx.AsyncClient(timeout=timeout_cfg, trust_env=False)
        elif eff_proxy:
            client = httpx.AsyncClient(timeout=timeout_cfg, proxy=eff_proxy, trust_env=False)
        else:
            client = httpx.AsyncClient(timeout=timeout_cfg, trust_env=True)
        self._pooled_client = client
        self._pooled_key = key
        return client

    async def _post_json(
        self,
        url: str,
        *,
        headers: dict[str, str],
        json_body: dict[str, Any],
        proxy_url: str = "",
        timeout_sec: float = 14.0,
    ) -> httpx.Response:
        if self._injected_client is not None:
            return await self._injected_client.post(url, headers=headers, json=json_body)
        client = await self._get_or_create_client(
            url,
            proxy_url=proxy_url,
            timeout_sec=timeout_sec,
        )
        return await client.post(url, headers=headers, json=json_body)


class GPTSoVITSProvider(TTSProvider):
    """Local/LAN GPT-SoVITS `api_v2.py` adapter with serial GPU lock, dynamic weights & emotion refs."""

    name = "gpt_sovits"

    def __init__(
        self,
        config: RuntimeConfigStore,
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.config = config
        self._injected_client = http_client
        self._pooled_client: httpx.AsyncClient | None = None
        self._pooled_key: tuple[str, bool, float] | None = None
        self._lock = asyncio.Lock()
        self._loaded_weights: dict[str, str] = {}

    @staticmethod
    def resolve_reference_audio(
        gsv_cfg: dict[str, Any],
        expression: str | None,
    ) -> tuple[str, str, str]:
        """Resolve `(ref_audio_path, prompt_text, prompt_lang)` for an expression."""
        default_ref = str(gsv_cfg.get("default_ref_audio_path") or "").strip()
        default_prompt = str(gsv_cfg.get("default_prompt_text") or "").strip()
        default_lang = str(gsv_cfg.get("prompt_lang") or "ja").strip()

        emotion_refs = gsv_cfg.get("emotion_refs") or {}
        if expression and isinstance(emotion_refs, dict):
            entry = emotion_refs.get(expression)
            if entry is None:
                lower_expr = expression.lower()
                for key, val in emotion_refs.items():
                    if str(key).lower() == lower_expr:
                        entry = val
                        break
            if isinstance(entry, str) and entry.strip():
                return entry.strip(), default_prompt, default_lang
            if isinstance(entry, dict):
                ref_path = str(entry.get("ref_audio_path") or "").strip()
                prompt_text = str(entry.get("prompt_text") or default_prompt).strip()
                prompt_lang = str(entry.get("prompt_lang") or default_lang).strip()
                if ref_path:
                    return ref_path, prompt_text, prompt_lang

        return default_ref, default_prompt, default_lang

    async def synthesize(
        self,
        text: str,
        *,
        expression: str | None = None,
        envelope_hz: int = 30,
    ) -> TTSResult:
        spoken_text = clean_spoken_text(text)
        if not spoken_text:
            return TTSResult(
                mode="bubble_only",
                provider=self.name,
                fallback_reason="non_spoken_cue",
            )

        tts_cfg = self.config.get_tts_config()
        gsv_cfg = tts_cfg.get("gpt_sovits") or {}
        base_url = str(gsv_cfg.get("base_url") or "http://127.0.0.1:9880").strip().rstrip("/")
        endpoint = str(gsv_cfg.get("endpoint") or "/tts").strip()
        if not endpoint.startswith("/"):
            endpoint = "/" + endpoint
        url = f"{base_url}{endpoint}"

        ref_audio_path, prompt_text, prompt_lang = self.resolve_reference_audio(
            gsv_cfg, expression
        )
        if not ref_audio_path:
            return TTSResult(
                mode="bubble_only",
                provider=self.name,
                fallback_reason="missing_ref_audio",
            )

        text_lang = str(gsv_cfg.get("text_lang") or "zh").strip()
        media_type = str(gsv_cfg.get("media_type") or "wav").strip().lower()
        gpt_weights = str(gsv_cfg.get("gpt_weights_path") or "").strip()
        sovits_weights = str(gsv_cfg.get("sovits_weights_path") or "").strip()

        payload: dict[str, Any] = {
            "text": spoken_text,
            "text_lang": text_lang,
            "ref_audio_path": ref_audio_path,
            "prompt_text": prompt_text,
            "prompt_lang": prompt_lang,
            "media_type": media_type,
            "text_split_method": "cut5",
            "parallel_infer": False,
        }

        async with self._lock:
            await self._ensure_weights_loaded(
                base_url,
                gpt_weights=gpt_weights,
                sovits_weights=sovits_weights,
            )
            resp = await self._post_json(url, json_body=payload)

        if resp.status_code >= 400:
            raise TTSProviderError(f"GPT-SoVITS HTTP {resp.status_code}")

        audio_bytes = resp.content
        if not audio_bytes:
            raise TTSProviderError("GPT-SoVITS returned empty audio body")

        audio_mime = audio_format_to_mime(
            media_type,
            content_type=resp.headers.get("content-type"),
        )
        mouth_env = (
            extract_wav_mouth_envelope(audio_bytes, target_hz=envelope_hz)
            if audio_mime == "audio/wav" or is_wav_bytes(audio_bytes)
            else None
        )
        return TTSResult(
            mode="voice",
            provider=self.name,
            audio_bytes=audio_bytes,
            audio_b64=base64.b64encode(audio_bytes).decode("ascii"),
            audio_mime=audio_mime,
            mouth_envelope=mouth_env,
        )

    async def _ensure_weights_loaded(
        self,
        base_url: str,
        *,
        gpt_weights: str,
        sovits_weights: str,
    ) -> None:
        for kind, weight_path in (("gpt", gpt_weights), ("sovits", sovits_weights)):
            if not weight_path:
                continue
            cache_key = f"{base_url}|{kind}"
            if self._loaded_weights.get(cache_key) == weight_path:
                continue
            set_url = f"{base_url}/set_{kind}_weights"
            resp = await self._get_query(set_url, params={"weights_path": weight_path})
            if resp.status_code >= 400:
                raise TTSProviderError(
                    f"GPT-SoVITS set_{kind}_weights HTTP {resp.status_code}"
                )
            self._loaded_weights[cache_key] = weight_path

    async def _get_query(self, url: str, *, params: dict[str, str]) -> httpx.Response:
        if self._injected_client is not None:
            return await self._injected_client.get(url, params=params)
        async with httpx.AsyncClient(trust_env=not is_loopback_url(url)) as client:
            return await client.get(url, params=params)

    async def _post_json(self, url: str, *, json_body: dict[str, Any]) -> httpx.Response:
        if self._injected_client is not None:
            return await self._injected_client.post(url, json=json_body)
        # Force trust_env=False for localhost / 127.0.0.1 / ::1 to bypass HTTP proxy.
        async with httpx.AsyncClient(trust_env=not is_loopback_url(url)) as client:
            return await client.post(url, json=json_body)
