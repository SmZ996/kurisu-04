"""TTS runtime dispatcher with hard timeout and graceful bubble-only fallback."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from app.config import RuntimeConfigStore
from app.tts.base import TTSProvider, TTSResult
from app.tts.providers import BubbleFallbackProvider, FishAudioProvider, GPTSoVITSProvider

logger = logging.getLogger("kurisu04.tts")


class TTSService:
    """Dispatches sentence chunks to the active TTS provider with timeout protection."""

    def __init__(
        self,
        config: RuntimeConfigStore,
        *,
        providers: dict[str, TTSProvider] | None = None,
    ) -> None:
        self.config = config
        self._providers: dict[str, TTSProvider] = providers or {
            "bubble_only": BubbleFallbackProvider(),
            "fish_audio": FishAudioProvider(config),
            "gpt_sovits": GPTSoVITSProvider(config),
        }

    def active_mode(self) -> str:
        mode = str(self.config.snapshot()["runtime"].get("tts_mode", "bubble_only")).strip()
        return mode if mode in self._providers else "bubble_only"

    def health_status(self) -> dict[str, Any]:
        """Return secret-free read-only TTS status suitable for `/health`."""
        tts_cfg = self.config.get_tts_config()
        fish_cfg = tts_cfg.get("fish_audio") or {}
        gsv_cfg = tts_cfg.get("gpt_sovits") or {}
        emotion_refs = gsv_cfg.get("emotion_refs")
        emotion_count = len(emotion_refs) if isinstance(emotion_refs, dict) else 0
        fish_model = str(fish_cfg.get("model") or "s2.1-pro-free").strip() or "s2.1-pro-free"
        fish_proxy = str(fish_cfg.get("proxy_url") or "").strip()
        return {
            "mode": self.active_mode(),
            "preferred_engine": str(tts_cfg.get("preferred_engine") or "fish_audio").strip(),
            "first_chunk_timeout_sec": float(tts_cfg.get("first_chunk_timeout_sec", 12.0)),
            "fallback_to_bubble_on_error": bool(tts_cfg.get("fallback_to_bubble_on_error", True)),
            "mouth_envelope_hz": int(tts_cfg.get("mouth_envelope_hz", 30)),
            "fish_audio": {
                "api_key_configured": bool(self.config.resolve_fish_audio_api_key()),
                "model": fish_model,
                "reference_id_configured": bool(str(fish_cfg.get("reference_id") or "").strip()),
                "proxy_configured": bool(fish_proxy),
                "format": str(fish_cfg.get("format") or "mp3").strip().lower(),
            },
            "gpt_sovits": {
                "base_url": str(gsv_cfg.get("base_url") or "http://127.0.0.1:9880").strip(),
                "default_ref_configured": bool(
                    str(gsv_cfg.get("default_ref_audio_path") or "").strip()
                ),
                "custom_weights_configured": bool(
                    str(gsv_cfg.get("gpt_weights_path") or "").strip()
                    or str(gsv_cfg.get("sovits_weights_path") or "").strip()
                ),
                "emotion_refs_count": emotion_count,
                "media_type": str(gsv_cfg.get("media_type") or "wav").strip().lower(),
            },
        }

    async def synthesize_chunk(
        self,
        text: str,
        *,
        expression: str | None = None,
    ) -> TTSResult:
        """Synthesize a single sentence chunk; degrades cleanly to `bubble_only` on error."""
        clean_text = (text or "").strip()
        mode = self.active_mode()
        if not clean_text or mode == "bubble_only":
            return TTSResult(mode="bubble_only", provider="bubble_only")

        tts_cfg = self.config.get_tts_config()
        timeout_sec = max(0.05, float(tts_cfg.get("first_chunk_timeout_sec", 4.0)))
        if mode == "fish_audio" and timeout_sec >= 4.0:
            # Online Fish Audio (especially free tier over proxy) regularly takes 4-9s on multi-clause lines.
            timeout_sec = max(timeout_sec, 12.0)
        fallback_enabled = bool(tts_cfg.get("fallback_to_bubble_on_error", True))
        envelope_hz = max(5, int(tts_cfg.get("mouth_envelope_hz", 30)))

        provider = self._providers[mode]
        try:
            async with asyncio.timeout(timeout_sec):
                result = await provider.synthesize(
                    clean_text,
                    expression=expression,
                    envelope_hz=envelope_hz,
                )
            if result.fallback_reason:
                logger.info(
                    "TTS provider %s degraded to bubble_only (%s)",
                    mode,
                    result.fallback_reason,
                )
            return result
        except TimeoutError:
            reason = f"timeout_after_{timeout_sec:.2f}s"
            logger.warning("TTS provider %s timed out (%s); degrading to bubble_only", mode, reason)
            if not fallback_enabled:
                raise
            return TTSResult(mode="bubble_only", provider=mode, fallback_reason=reason)
        except Exception as exc:
            reason = f"{type(exc).__name__}: {exc}"
            logger.warning("TTS provider %s failed (%s); degrading to bubble_only", mode, reason)
            if not fallback_enabled:
                raise
            return TTSResult(mode="bubble_only", provider=mode, fallback_reason=reason)
