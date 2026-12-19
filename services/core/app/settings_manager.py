"""Safe TOML persistence, secret masking, and endpoint connectivity tester for the Tray Settings UI."""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
import tomllib
from typing import Any
from urllib.parse import urlparse

import httpx

from app.config import RuntimeConfigStore
from app.memory import FourLayerMemoryEngine
from app.router.providers import GeminiProvider, OpenAICompatibleProvider
from app.router.types import ChatMessage, ProviderTarget
from app.stt import STTProvider
from app.tts.base import audio_format_to_mime, is_loopback_url
from app.tts.envelope import (
    extract_wav_mouth_envelope,
    is_wav_bytes,
    synthesize_demo_voice_wav,
)
from app.tts.providers import DEFAULT_FISH_AUDIO_MODEL, FISH_AUDIO_MODELS, clean_spoken_text

SLOT_NAMES = (
    "persona_replyer",
    "visual_mind",
    "fast_gate",
    "tool_planner",
    "memory_archivist",
)

# Supplemental Gemini preview/tier aliases that Vertex / Gemini gateways accept even when
# upstream `/models` omits unlisted preview tags (only merged after `/models` auth succeeds on a Gemini endpoint).
_GEMINI_EXTENDED_ALIASES = (
    "gemini-3.8-flash",
    "gemini-4-carbon",
    "gemini-4-hydrogen",
    "gemini-4-neon",
    "gemini-3-flash-preview",
    "gemini-3.1-pro-preview",
)

_BARE_TOML_KEY_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def mask_secret(secret: str) -> str:
    clean = secret.strip()
    if not clean:
        return ""
    if len(clean) <= 8:
        return "•" * len(clean)
    return f"{clean[:4]}••••{clean[-4:]}"


def _format_toml_key(key: str) -> str:
    return key if _BARE_TOML_KEY_RE.match(key) else json.dumps(key, ensure_ascii=False)


def _format_toml_value(val: Any) -> str:
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, int):
        return str(val)
    if isinstance(val, float):
        return repr(val)
    if isinstance(val, str):
        return json.dumps(val, ensure_ascii=False)
    if isinstance(val, list):
        if not val:
            return "[]"
        if all(isinstance(item, dict) for item in val):
            lines = ["["]
            for item in val:
                pairs = ", ".join(
                    f"{_format_toml_key(str(k))} = {_format_toml_value(v)}"
                    for k, v in item.items()
                    if v is not None
                )
                lines.append(f"  {{ {pairs} }},")
            lines.append("]")
            return "\n".join(lines)
        items = ", ".join(_format_toml_value(x) for x in val)
        return f"[{items}]"
    raise TypeError(f"Unsupported TOML value type: {type(val)!r}")


def dump_toml_document(data: dict[str, Any], *, header_comment: str = "") -> str:
    """Deterministically serialize a nested config dict to TOML 1.0 and verify via `tomllib`."""
    lines: list[str] = []
    if header_comment.strip():
        for line in header_comment.strip().splitlines():
            lines.append(line if line.startswith("#") else f"# {line}")
        lines.append("")

    def _emit_table(prefix: list[str], table: dict[str, Any]) -> None:
        scalars: list[tuple[str, Any]] = []
        subtables: list[tuple[str, dict[str, Any]]] = []
        for k, v in table.items():
            if v is None:
                continue
            if isinstance(v, dict):
                subtables.append((str(k), v))
            else:
                scalars.append((str(k), v))

        if prefix and (scalars or not subtables):
            section_name = ".".join(_format_toml_key(p) for p in prefix)
            lines.append(f"[{section_name}]")
            for k, v in scalars:
                lines.append(f"{_format_toml_key(k)} = {_format_toml_value(v)}")
            lines.append("")
        elif not prefix and scalars:
            for k, v in scalars:
                lines.append(f"{_format_toml_key(k)} = {_format_toml_value(v)}")
            lines.append("")

        for sub_k, sub_v in subtables:
            _emit_table([*prefix, sub_k], sub_v)

    _emit_table([], data)
    rendered = "\n".join(lines).rstrip() + "\n"
    tomllib.loads(rendered)
    return rendered


async def get_llm_settings_view(
    config: RuntimeConfigStore,
    memory: FourLayerMemoryEngine | None = None,
) -> dict[str, Any]:
    """Return masked settings snapshot + live `bge-m3` detection status for the Settings UI."""
    if memory is not None:
        await memory.refresh_from_config()

    raw = config.raw()
    models_sec = raw.get("models", {}) or {}
    primary = models_sec.get("primary", {}) or {}
    secondary = models_sec.get("secondary", {}) or {}
    overrides = models_sec.get("slot_overrides", {}) or {}

    p_key = str(primary.get("api_key", "") or "").strip()
    s_key = str(secondary.get("api_key", "") or "").strip()
    p_url = str(primary.get("base_url", "") or "").strip()

    slot_view: dict[str, dict[str, str]] = {}
    for slot in SLOT_NAMES:
        ov = overrides.get(slot, {}) or {}
        src = str(ov.get("source", "primary") or "primary").strip()
        if src not in ("primary", "secondary"):
            src = "primary"
        slot_view[slot] = {
            "source": src,
            "model": str(ov.get("model", "") or "").strip(),
        }

    mem_stats = memory.stats() if memory is not None else {
        "memory_active": False,
        "bge_m3_detected": False,
        "embedding_device": "none",
        "embedding_detail": None,
        "episodes": 0,
        "facts": 0,
        "profile": 0,
    }

    return {
        "ok": True,
        "llm_configured": config.has_any_api_key(),
        "primary": {
            "kind": str(primary.get("kind", "openai_compatible") or "openai_compatible"),
            "base_url": p_url,
            "model": str(primary.get("model", "") or "").strip(),
            "has_api_key": bool(p_key),
            "api_key_masked": mask_secret(p_key),
        },
        "secondary": {
            "enabled": bool(secondary.get("enabled", False)),
            "kind": str(secondary.get("kind", "gemini") or "gemini"),
            "base_url": str(
                secondary.get("base_url", "https://generativelanguage.googleapis.com/v1beta") or ""
            ).strip(),
            "has_api_key": bool(s_key),
            "api_key_masked": mask_secret(s_key),
        },
        "slot_overrides": slot_view,
        "memory": mem_stats,
    }


def save_llm_settings(config: RuntimeConfigStore, body: dict[str, Any]) -> None:
    """Persist primary/secondary API & 5-slot overrides to `config/settings.toml` and hot-reload."""
    current = config.raw()
    models_sec = current.setdefault("models", {})

    # 1. Primary interface
    p_in = body.get("primary") or {}
    if not isinstance(p_in, dict):
        raise ValueError("`primary` must be an object")
    p_cur = models_sec.setdefault("primary", {})
    p_kind = str(p_in.get("kind", p_cur.get("kind", "openai_compatible")) or "openai_compatible").strip()
    if p_kind not in ("openai_compatible", "gemini"):
        raise ValueError(f"Unsupported primary provider kind: {p_kind!r}")
    p_cur["kind"] = p_kind
    p_cur["base_url"] = str(p_in.get("base_url", p_cur.get("base_url", "")) or "").strip()
    p_cur["model"] = str(p_in.get("model", p_cur.get("model", "")) or "").strip()

    if bool(p_in.get("clear_api_key", False)):
        p_cur["api_key"] = ""
    else:
        typed_p_key = str(p_in.get("api_key", "") or "").strip()
        if typed_p_key:
            p_cur["api_key"] = typed_p_key
        else:
            p_cur.setdefault("api_key", "")

    # 2. Optional secondary interface
    s_in = body.get("secondary")
    if isinstance(s_in, dict):
        s_cur = models_sec.setdefault("secondary", {})
        s_kind = str(s_in.get("kind", s_cur.get("kind", "gemini")) or "gemini").strip()
        if s_kind not in ("openai_compatible", "gemini"):
            raise ValueError(f"Unsupported secondary provider kind: {s_kind!r}")
        s_cur["enabled"] = bool(s_in.get("enabled", s_cur.get("enabled", False)))
        s_cur["kind"] = s_kind
        s_cur["base_url"] = str(s_in.get("base_url", s_cur.get("base_url", "")) or "").strip()
        if bool(s_in.get("clear_api_key", False)):
            s_cur["api_key"] = ""
        else:
            typed_s_key = str(s_in.get("api_key", "") or "").strip()
            if typed_s_key:
                s_cur["api_key"] = typed_s_key
            else:
                s_cur.setdefault("api_key", "")

    # 3. Per-slot model overrides (empty model => handled automatically by primary model)
    ov_in = body.get("slot_overrides")
    ov_cur = models_sec.setdefault("slot_overrides", {})
    if isinstance(ov_in, dict):
        for slot in SLOT_NAMES:
            item = ov_in.get(slot)
            if not isinstance(item, dict):
                continue
            src = str(item.get("source", "primary") or "primary").strip()
            if src not in ("primary", "secondary"):
                src = "primary"
            ov_cur[slot] = {
                "source": src,
                "model": str(item.get("model", "") or "").strip(),
            }

    # Enforce default bge-m3 memory gate rule
    current.setdefault("memory", {})["require_local_bge_m3"] = True

    header = (
        "# Kurisu 04 · 本地私有运行配置 (受 .gitignore 保护，不会提交至 Git)\n"
        "# 可随时通过系统托盘「API 与模型分工设置…」界面可视化修改并立即热生效。"
    )
    toml_text = dump_toml_document(current, header_comment=header)
    config.user_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = config.user_path.with_suffix(".toml.tmp")
    tmp_path.write_text(toml_text, encoding="utf-8")
    os.replace(tmp_path, config.user_path)
    config.reload()


def _resolve_probe_credentials(
    config: RuntimeConfigStore, body: dict[str, Any]
) -> tuple[str, str, str, str, str]:
    raw = config.raw()
    models_sec = raw.get("models", {}) or {}
    source = str(body.get("source", "primary") or "primary").strip()
    saved_block = models_sec.get("secondary" if source == "secondary" else "primary", {}) or {}

    kind = str(body.get("kind", saved_block.get("kind", "openai_compatible")) or "openai_compatible").strip()
    base_url = str(body.get("base_url", saved_block.get("base_url", "")) or "").strip().rstrip("/")
    model = str(body.get("model", saved_block.get("model", "")) or "").strip()
    api_key = str(body.get("api_key", "") or "").strip() or str(saved_block.get("api_key", "") or "").strip()
    return source, kind, base_url, api_key, model


async def fetch_available_models(
    config: RuntimeConfigStore,
    body: dict[str, Any],
    *,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Connect to user's OpenAI-compatible or Gemini API and list callable models dynamically."""
    _, kind, base_url, api_key, _ = _resolve_probe_credentials(config, body)

    if kind not in ("openai_compatible", "gemini"):
        return {"ok": False, "models": [], "error": f"不支持的接口协议：{kind}"}
    if not base_url:
        return {"ok": False, "models": [], "error": "请先填写接口地址 (Base URL)"}
    if not api_key:
        return {"ok": False, "models": [], "error": "请先填写 API Key"}

    host = (urlparse(base_url).hostname or "").lower()
    is_loopback = host in ("127.0.0.1", "localhost", "::1")

    url = f"{base_url}/models"
    headers = (
        {"x-goog-api-key": api_key, "Accept": "application/json"}
        if kind == "gemini"
        else {"Authorization": f"Bearer {api_key}", "Accept": "application/json"}
    )

    t0 = time.perf_counter()

    async def _do_get(http_client: httpx.AsyncClient) -> httpx.Response:
        return await http_client.get(url, headers=headers)

    try:
        if client is not None:
            resp = await _do_get(client)
        else:
            async with httpx.AsyncClient(timeout=10.0, trust_env=not is_loopback) as owned:
                resp = await _do_get(owned)
    except Exception as exc:
        return {
            "ok": False,
            "models": [],
            "error": f"无法连接接口 ({base_url})：{exc}",
        }

    latency_ms = round((time.perf_counter() - t0) * 1000, 1)
    if resp.status_code >= 400:
        return {
            "ok": False,
            "models": [],
            "error": f"接口返回 HTTP {resp.status_code}：{resp.text[:200]}",
        }

    try:
        payload = resp.json()
    except Exception as exc:
        return {
            "ok": False,
            "models": [],
            "error": f"解析模型列表 JSON 失败：{exc}",
        }

    discovered: list[str] = []
    seen: set[str] = set()

    def _add(m_id: str) -> None:
        clean = m_id.strip()
        if not clean or clean in seen:
            return
        seen.add(clean)
        discovered.append(clean)

    if kind == "gemini":
        items = payload.get("models") if isinstance(payload, dict) else []
        if isinstance(items, list):
            for item in items:
                if not isinstance(item, dict):
                    continue
                methods = item.get("supportedGenerationMethods")
                if isinstance(methods, list) and methods and "generateContent" not in methods:
                    continue
                raw_name = str(item.get("name", "") or "").strip()
                if raw_name.startswith("models/"):
                    raw_name = raw_name[len("models/") :]
                # Skip pure embedding models from chat dropdown
                if "embedding" in raw_name.lower():
                    continue
                _add(raw_name)
    else:
        items = (
            payload.get("data")
            if isinstance(payload, dict) and isinstance(payload.get("data"), list)
            else (payload.get("models") if isinstance(payload, dict) else payload)
        )
        if isinstance(items, list):
            for item in items:
                if isinstance(item, str):
                    _add(item)
                elif isinstance(item, dict):
                    raw_id = str(item.get("id") or item.get("name") or "").strip()
                    if raw_id.startswith("models/"):
                        raw_id = raw_id[len("models/") :]
                    _add(raw_id)

    # When an authenticated Gemini / Vertex gateway returns Gemini models, include unlisted
    # Vertex/Gemini preview aliases so users can select `gemini-3.8-flash`, `gemini-4-carbon`, etc. directly.
    has_gemini_family = kind == "gemini" or any(m.lower().startswith("gemini-") for m in discovered)
    if has_gemini_family:
        for alias in _GEMINI_EXTENDED_ALIASES:
            _add(alias)

    return {
        "ok": True,
        "latency_ms": latency_ms,
        "models": discovered,
    }


async def probe_llm_endpoint(config: RuntimeConfigStore, body: dict[str, Any]) -> dict[str, Any]:
    """Send a quick 1-turn ping to verify API URL, key, and model."""
    raw = config.raw()
    models_sec = raw.get("models", {}) or {}
    source = str(body.get("source", "primary") or "primary").strip()
    saved_block = models_sec.get("secondary" if source == "secondary" else "primary", {}) or {}

    kind = str(body.get("kind", saved_block.get("kind", "openai_compatible")) or "openai_compatible").strip()
    base_url = str(body.get("base_url", saved_block.get("base_url", "")) or "").strip()
    model = str(body.get("model", saved_block.get("model", "")) or "").strip()
    api_key = str(body.get("api_key", "") or "").strip() or str(saved_block.get("api_key", "") or "").strip()

    if kind not in ("openai_compatible", "gemini"):
        return {"ok": False, "error": f"不支持的接口类型：{kind}"}
    if not base_url:
        return {"ok": False, "error": "请先填写接口地址 (Base URL)"}
    if not api_key:
        return {"ok": False, "error": "请先填写 API Key"}
    if not model:
        return {"ok": False, "error": "请先填写要测试的模型名称"}

    target = ProviderTarget(
        slot="probe",
        provider=source,
        kind=kind,
        base_url=base_url,
        model=model,
        api_key=api_key,
        temperature=0.1,
        max_tokens=256,
        timeout_sec=45.0,
    )
    client = GeminiProvider() if kind == "gemini" else OpenAICompatibleProvider()
    t0 = time.perf_counter()
    try:
        async with asyncio.timeout(45.0):
            res = await client.complete(
                target,
                [ChatMessage(role="user", content="请只回复四个字：连接正常")],
            )
        dt_ms = round((time.perf_counter() - t0) * 1000, 1)
        preview = res.text.strip().replace("\n", " ")[:48] or "（已连通，返回空文本）"
        return {
            "ok": True,
            "latency_ms": dt_ms,
            "model": model,
            "reply_preview": preview,
        }
    except Exception as exc:
        return {
            "ok": False,
            "error": str(exc)[:260],
        }


def get_audio_settings_view(
    config: RuntimeConfigStore,
    stt: STTProvider | None = None,
) -> dict[str, Any]:
    """Return masked TTS + STT settings view for the Settings Console (`语音与听觉`)."""
    raw = config.raw()
    render_sec = raw.get("render", {}) or {}
    tts_sec = raw.get("tts", {}) or {}
    fish_sec = tts_sec.get("fish_audio", {}) or {}
    gsv_sec = tts_sec.get("gpt_sovits", {}) or {}
    stt_sec = raw.get("stt", {}) or {}

    mode = str(tts_sec.get("mode", "bubble_only") or "bubble_only").strip()
    if mode not in ("bubble_only", "fish_audio", "gpt_sovits"):
        mode = "bubble_only"

    pref_engine = str(tts_sec.get("preferred_engine", "") or "").strip()
    if mode in ("fish_audio", "gpt_sovits"):
        pref_engine = mode
    elif pref_engine not in ("fish_audio", "gpt_sovits"):
        pref_engine = "fish_audio"

    fish_direct_key = str(fish_sec.get("api_key", "") or "").strip()
    fish_resolved_key = config.resolve_fish_audio_api_key()
    fish_model = str(fish_sec.get("model", DEFAULT_FISH_AUDIO_MODEL) or DEFAULT_FISH_AUDIO_MODEL).strip()

    stt_status = stt.health_status() if stt is not None else {
        "enabled": False,
        "provider": "disabled",
        "is_active": False,
    }

    voice_lang = str(tts_sec.get("voice_language", "ja") or "ja").strip().lower()
    if voice_lang not in ("ja", "zh"):
        voice_lang = "ja"

    return {
        "ok": True,
        "tts": {
            "enabled": mode != "bubble_only",
            "mode": mode,
            "preferred_engine": pref_engine,
            "voice_language": voice_lang,
            "show_bubble_with_voice": bool(render_sec.get("show_bubble_with_voice", True)),
            "first_chunk_timeout_sec": float(tts_sec.get("first_chunk_timeout_sec", 4.0)),
            "fish_audio": {
                "base_url": str(fish_sec.get("base_url", "https://api.fish.audio/v1/tts") or "").strip(),
                "model": fish_model,
                "available_models": list(FISH_AUDIO_MODELS),
                "reference_id": str(fish_sec.get("reference_id", "") or "").strip(),
                "format": str(fish_sec.get("format", "mp3") or "mp3").strip().lower(),
                "latency": str(fish_sec.get("latency", "balanced") or "balanced").strip(),
                "proxy_url": str(fish_sec.get("proxy_url", "") or "").strip(),
                "has_api_key": bool(fish_resolved_key),
                "api_key_from_env": bool(fish_resolved_key and not fish_direct_key),
                "api_key_masked": mask_secret(fish_resolved_key),
            },
            "gpt_sovits": {
                "base_url": str(gsv_sec.get("base_url", "http://127.0.0.1:9880") or "").strip(),
                "endpoint": str(gsv_sec.get("endpoint", "/tts") or "/tts").strip(),
                "default_ref_audio_path": str(gsv_sec.get("default_ref_audio_path", "") or "").strip(),
                "default_prompt_text": str(gsv_sec.get("default_prompt_text", "") or "").strip(),
                "prompt_lang": str(gsv_sec.get("prompt_lang", "ja") or "ja").strip(),
                "text_lang": str(gsv_sec.get("text_lang", "zh") or "zh").strip(),
                "media_type": str(gsv_sec.get("media_type", "wav") or "wav").strip().lower(),
                "gpt_weights_path": str(gsv_sec.get("gpt_weights_path", "") or "").strip(),
                "sovits_weights_path": str(gsv_sec.get("sovits_weights_path", "") or "").strip(),
            },
        },
        "stt": {
            "enabled": bool(stt_sec.get("enabled", False)),
            "provider": str(stt_sec.get("provider", "disabled") or "disabled").strip(),
            "runtime_active": bool(stt_status.get("is_active", False)),
            "reserved_notice": "当前版本为玩家可选预留开关（永不后台占用麦克风），后续接入按住说话 (Push-to-Talk) 时直接沿用此开关。",
        },
    }


def save_audio_settings(config: RuntimeConfigStore, body: dict[str, Any]) -> None:
    """Persist player TTS & STT toggles and provider settings to `config/settings.toml` and hot-reload."""
    current = config.raw()
    render_sec = current.setdefault("render", {})
    tts_sec = current.setdefault("tts", {})
    fish_cur = tts_sec.setdefault("fish_audio", {})
    gsv_cur = tts_sec.setdefault("gpt_sovits", {})
    stt_cur = current.setdefault("stt", {})

    tts_in = body.get("tts")
    if isinstance(tts_in, dict):
        enabled = bool(tts_in.get("enabled", tts_sec.get("mode", "bubble_only") != "bubble_only"))
        pref_engine = str(
            tts_in.get("preferred_engine", tts_sec.get("preferred_engine", "fish_audio"))
            or "fish_audio"
        ).strip()
        if pref_engine not in ("fish_audio", "gpt_sovits"):
            raise ValueError(f"Unsupported TTS engine: {pref_engine!r}")

        tts_sec["preferred_engine"] = pref_engine
        tts_sec["mode"] = pref_engine if enabled else "bubble_only"

        if "voice_language" in tts_in:
            vlang = str(tts_in.get("voice_language") or "ja").strip().lower()
            tts_sec["voice_language"] = "zh" if vlang == "zh" else "ja"

        if "show_bubble_with_voice" in tts_in:
            render_sec["show_bubble_with_voice"] = bool(tts_in["show_bubble_with_voice"])

        if "first_chunk_timeout_sec" in tts_in:
            timeout_val = float(tts_in["first_chunk_timeout_sec"])
            tts_sec["first_chunk_timeout_sec"] = max(1.0, min(30.0, timeout_val))

        fish_in = tts_in.get("fish_audio")
        if isinstance(fish_in, dict):
            fish_cur["base_url"] = (
                str(fish_in.get("base_url", fish_cur.get("base_url", "https://api.fish.audio/v1/tts")) or "").strip()
                or "https://api.fish.audio/v1/tts"
            )
            fish_model = str(
                fish_in.get("model", fish_cur.get("model", DEFAULT_FISH_AUDIO_MODEL))
                or DEFAULT_FISH_AUDIO_MODEL
            ).strip()
            fish_cur["model"] = fish_model or DEFAULT_FISH_AUDIO_MODEL
            fish_cur["reference_id"] = str(
                fish_in.get("reference_id", fish_cur.get("reference_id", "")) or ""
            ).strip()
            fmt = str(fish_in.get("format", fish_cur.get("format", "mp3")) or "mp3").strip().lower()
            fish_cur["format"] = fmt if fmt in ("mp3", "wav", "ogg") else "mp3"
            fish_cur["latency"] = (
                str(fish_in.get("latency", fish_cur.get("latency", "balanced")) or "balanced").strip()
                or "balanced"
            )
            fish_cur["proxy_url"] = str(
                fish_in.get("proxy_url", fish_cur.get("proxy_url", "")) or ""
            ).strip()

            if bool(fish_in.get("clear_api_key", False)):
                fish_cur["api_key"] = ""
            else:
                typed_key = str(fish_in.get("api_key", "") or "").strip()
                if typed_key:
                    fish_cur["api_key"] = typed_key
                else:
                    fish_cur.setdefault("api_key", "")

        gsv_in = tts_in.get("gpt_sovits")
        if isinstance(gsv_in, dict):
            gsv_cur["base_url"] = (
                str(gsv_in.get("base_url", gsv_cur.get("base_url", "http://127.0.0.1:9880")) or "").strip()
                or "http://127.0.0.1:9880"
            )
            ep = str(gsv_in.get("endpoint", gsv_cur.get("endpoint", "/tts")) or "/tts").strip()
            gsv_cur["endpoint"] = ep if ep.startswith("/") else f"/{ep}"
            gsv_cur["default_ref_audio_path"] = str(
                gsv_in.get("default_ref_audio_path", gsv_cur.get("default_ref_audio_path", "")) or ""
            ).strip()
            gsv_cur["default_prompt_text"] = str(
                gsv_in.get("default_prompt_text", gsv_cur.get("default_prompt_text", "")) or ""
            ).strip()
            gsv_cur["prompt_lang"] = (
                str(gsv_in.get("prompt_lang", gsv_cur.get("prompt_lang", "ja")) or "ja").strip()
                or "ja"
            )
            gsv_cur["text_lang"] = (
                str(gsv_in.get("text_lang", gsv_cur.get("text_lang", "zh")) or "zh").strip()
                or "zh"
            )
            mtype = str(gsv_in.get("media_type", gsv_cur.get("media_type", "wav")) or "wav").strip().lower()
            gsv_cur["media_type"] = mtype if mtype in ("wav", "ogg", "mp3") else "wav"
            gsv_cur["gpt_weights_path"] = str(
                gsv_in.get("gpt_weights_path", gsv_cur.get("gpt_weights_path", "")) or ""
            ).strip()
            gsv_cur["sovits_weights_path"] = str(
                gsv_in.get("sovits_weights_path", gsv_cur.get("sovits_weights_path", "")) or ""
            ).strip()

    stt_in = body.get("stt")
    if isinstance(stt_in, dict):
        stt_enabled = bool(stt_in.get("enabled", stt_cur.get("enabled", False)))
        stt_provider = str(stt_in.get("provider", stt_cur.get("provider", "disabled")) or "disabled").strip()
        stt_cur["enabled"] = stt_enabled
        stt_cur["provider"] = stt_provider if stt_enabled and stt_provider != "disabled" else (
            stt_provider if stt_provider else "disabled"
        )

    header = (
        "# Kurisu 04 · 本地私有运行配置 (受 .gitignore 保护，不会提交至 Git)\n"
        "# 可随时通过系统托盘「Kurisu 04 · 助手设置中心」界面可视化修改并立即热生效。"
    )
    toml_text = dump_toml_document(current, header_comment=header)
    config.user_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = config.user_path.with_suffix(".toml.tmp")
    tmp_path.write_text(toml_text, encoding="utf-8")
    os.replace(tmp_path, config.user_path)
    config.reload()


async def probe_audio_tts(
    config: RuntimeConfigStore,
    body: dict[str, Any],
    *,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Synthesize a short test clip (offline demo WAV, Fish Audio, or local GPT-SoVITS) for the Settings UI."""
    import base64

    engine = str(body.get("engine", "demo") or "demo").strip()
    raw_cfg = config.raw().get("tts", {}) or {}
    voice_lang = str(
        body.get("voice_language", raw_cfg.get("voice_language", "ja")) or "ja"
    ).strip().lower()
    if voice_lang == "zh":
        default_bubble_text = "哼，听得到吗？声音与口型同步通道测试正常。"
        default_spoken_text = default_bubble_text
    else:
        default_bubble_text = "喂，别擅自叫我克里斯蒂娜！……不过，声音能听清楚吗？"
        default_spoken_text = "ちょっと、勝手にクリスティーナって呼ばないでよ！……まあ、声はちゃんと届いてる？"

    raw_text = str(body.get("text") or default_bubble_text).strip()
    raw_spoken = str(body.get("spoken_text") or (body.get("text") or default_spoken_text)).strip()
    spoken = clean_spoken_text(raw_spoken) or default_spoken_text

    t0 = time.perf_counter()
    if engine == "demo":
        wav_bytes, env = synthesize_demo_voice_wav(duration_sec=1.35, envelope_hz=30)
        dt_ms = round((time.perf_counter() - t0) * 1000, 1)
        return {
            "ok": True,
            "engine": "demo",
            "latency_ms": dt_ms,
            "text": raw_text,
            "audio_b64": base64.b64encode(wav_bytes).decode("ascii"),
            "audio_mime": "audio/wav",
            "mouth_envelope": env,
            "detail": "离线语调测试音已生成（已推送桌面红莉栖实时口型演出）",
        }
    if engine == "fish_audio":
        saved_fish = raw_cfg.get("fish_audio", {}) or {}
        fish_in = body.get("fish_audio") if isinstance(body.get("fish_audio"), dict) else {}
        base_url = (
            str(fish_in.get("base_url", saved_fish.get("base_url", "https://api.fish.audio/v1/tts")) or "").strip()
            or "https://api.fish.audio/v1/tts"
        )
        api_key = str(fish_in.get("api_key", "") or "").strip() or config.resolve_fish_audio_api_key()
        if not api_key:
            return {"ok": False, "error": "请先填写 Fish Audio API Key"}

        model = (
            str(fish_in.get("model", saved_fish.get("model", DEFAULT_FISH_AUDIO_MODEL)) or DEFAULT_FISH_AUDIO_MODEL).strip()
            or DEFAULT_FISH_AUDIO_MODEL
        )
        ref_id = str(fish_in.get("reference_id", saved_fish.get("reference_id", "")) or "").strip()
        fmt = str(fish_in.get("format", saved_fish.get("format", "mp3")) or "mp3").strip().lower()
        proxy_url = str(fish_in.get("proxy_url", saved_fish.get("proxy_url", "")) or "").strip()

        payload: dict[str, Any] = {"text": spoken, "format": fmt, "latency": "balanced"}
        if ref_id:
            payload["reference_id"] = ref_id
        headers = {
            "Authorization": f"Bearer {api_key}",
            "model": model,
            "Content-Type": "application/json",
            "Accept": "*/*",
        }

        try:
            if client is not None:
                resp = await client.post(base_url, headers=headers, json=payload)
            elif is_loopback_url(base_url):
                async with httpx.AsyncClient(timeout=12.0, trust_env=False) as owned:
                    resp = await owned.post(base_url, headers=headers, json=payload)
            elif proxy_url:
                async with httpx.AsyncClient(timeout=12.0, proxy=proxy_url, trust_env=False) as owned:
                    resp = await owned.post(base_url, headers=headers, json=payload)
            else:
                async with httpx.AsyncClient(timeout=12.0, trust_env=True) as owned:
                    resp = await owned.post(base_url, headers=headers, json=payload)
        except Exception as exc:
            hint = "（国内直连 api.fish.audio 常被阻断，可在下方填写本地代理如 http://127.0.0.1:7897）" if not proxy_url else ""
            return {"ok": False, "error": f"无法连接 Fish Audio：{exc} {hint}".strip()}

        dt_ms = round((time.perf_counter() - t0) * 1000, 1)
        if resp.status_code == 402:
            return {
                "ok": False,
                "error": f"Fish Audio 返回 HTTP 402（API 余额不足）：请将模型切换为免费档 {DEFAULT_FISH_AUDIO_MODEL}！",
            }
        if resp.status_code >= 400:
            return {
                "ok": False,
                "error": f"Fish Audio 返回 HTTP {resp.status_code}：{resp.text[:180]}",
            }
        if not resp.content:
            return {"ok": False, "error": "Fish Audio 返回了空音频数据"}

        mime = audio_format_to_mime(fmt, content_type=resp.headers.get("content-type"))
        env = (
            extract_wav_mouth_envelope(resp.content, target_hz=30)
            if mime == "audio/wav" or is_wav_bytes(resp.content)
            else None
        )
        return {
            "ok": True,
            "engine": "fish_audio",
            "latency_ms": dt_ms,
            "text": raw_text,
            "audio_b64": base64.b64encode(resp.content).decode("ascii"),
            "audio_mime": mime,
            "mouth_envelope": env,
            "detail": f"Fish Audio ({model}) 合成成功 ({dt_ms}ms)",
        }

    if engine == "gpt_sovits":
        saved_gsv = raw_cfg.get("gpt_sovits", {}) or {}
        gsv_in = body.get("gpt_sovits") if isinstance(body.get("gpt_sovits"), dict) else {}
        base_url = (
            str(gsv_in.get("base_url", saved_gsv.get("base_url", "http://127.0.0.1:9880")) or "").strip().rstrip("/")
            or "http://127.0.0.1:9880"
        )
        endpoint = str(gsv_in.get("endpoint", saved_gsv.get("endpoint", "/tts")) or "/tts").strip()
        if not endpoint.startswith("/"):
            endpoint = f"/{endpoint}"
        ref_path = str(
            gsv_in.get("default_ref_audio_path", saved_gsv.get("default_ref_audio_path", "")) or ""
        ).strip()
        prompt_text = str(
            gsv_in.get("default_prompt_text", saved_gsv.get("default_prompt_text", "")) or ""
        ).strip()
        prompt_lang = str(
            gsv_in.get("prompt_lang", saved_gsv.get("prompt_lang", "ja")) or "ja"
        ).strip()
        text_lang = str(
            gsv_in.get("text_lang", saved_gsv.get("text_lang", "zh")) or "zh"
        ).strip()
        media_type = str(
            gsv_in.get("media_type", saved_gsv.get("media_type", "wav")) or "wav"
        ).strip().lower()

        if not ref_path:
            # Reachability check against /docs when reference audio isn't filled yet
            try:
                if client is not None:
                    ping = await client.get(f"{base_url}/docs")
                else:
                    async with httpx.AsyncClient(timeout=5.0, trust_env=not is_loopback_url(base_url)) as owned:
                        ping = await owned.get(f"{base_url}/docs")
                dt_ms = round((time.perf_counter() - t0) * 1000, 1)
                if ping.status_code < 500:
                    return {
                        "ok": False,
                        "error": f"已连通 GPT-SoVITS 服务 ({dt_ms}ms)，但尚未填写「默认参考音频路径」，填好 3~10 秒干声路径后即可出声！",
                    }
            except Exception as exc:
                return {"ok": False, "error": f"连不上本地 GPT-SoVITS ({base_url})，请确认 api_v2.py 已启动：{exc}"}

        payload = {
            "text": spoken,
            "text_lang": text_lang,
            "ref_audio_path": ref_path,
            "prompt_text": prompt_text,
            "prompt_lang": prompt_lang,
            "media_type": media_type,
            "text_split_method": "cut5",
            "parallel_infer": False,
        }
        try:
            if client is not None:
                resp = await client.post(f"{base_url}{endpoint}", json=payload)
            else:
                async with httpx.AsyncClient(timeout=15.0, trust_env=not is_loopback_url(base_url)) as owned:
                    resp = await owned.post(f"{base_url}{endpoint}", json=payload)
        except Exception as exc:
            return {"ok": False, "error": f"连不上本地 GPT-SoVITS ({base_url})：{exc}"}

        dt_ms = round((time.perf_counter() - t0) * 1000, 1)
        if resp.status_code >= 400:
            return {
                "ok": False,
                "error": f"GPT-SoVITS 返回 HTTP {resp.status_code}：{resp.text[:180]}",
            }
        if not resp.content:
            return {"ok": False, "error": "GPT-SoVITS 返回了空音频数据"}

        mime = audio_format_to_mime(media_type, content_type=resp.headers.get("content-type"))
        env = (
            extract_wav_mouth_envelope(resp.content, target_hz=30)
            if mime == "audio/wav" or is_wav_bytes(resp.content)
            else None
        )
        return {
            "ok": True,
            "engine": "gpt_sovits",
            "latency_ms": dt_ms,
            "text": raw_text,
            "audio_b64": base64.b64encode(resp.content).decode("ascii"),
            "audio_mime": mime,
            "mouth_envelope": env,
            "detail": f"GPT-SoVITS 本地合成成功 ({dt_ms}ms)",
        }

    return {"ok": False, "error": f"未知测试引擎：{engine}"}


BANTER_FREQUENCY_OPTIONS = ("high", "normal", "quiet")


def get_perception_settings_view(config: RuntimeConfigStore) -> dict[str, Any]:
    """Return current proactive screen toggle & banter frequency tier."""
    p_cfg = config.get_perception_config()
    freq = str(p_cfg.get("banter_frequency", "normal") or "normal").strip().lower()
    if freq not in BANTER_FREQUENCY_OPTIONS:
        freq = "normal"
    return {
        "ok": True,
        "proactive_screen_enabled": bool(p_cfg.get("proactive_screen_enabled", False)),
        "banter_frequency": freq,
        "max_unanswered_proactive_wakes": int(p_cfg.get("max_unanswered_proactive_wakes", 0)),
    }


def save_perception_settings(config: RuntimeConfigStore, body: dict[str, Any]) -> dict[str, Any]:
    """Persist proactive screen toggle & banter frequency to `config/settings.toml` without touching secrets."""
    current = config.raw()
    perc_cur = current.setdefault("perception", {})

    if "proactive_screen_enabled" in body:
        val = body["proactive_screen_enabled"]
        if not isinstance(val, bool):
            raise ValueError("`proactive_screen_enabled` must be a boolean")
        perc_cur["proactive_screen_enabled"] = val

    if "banter_frequency" in body:
        freq = str(body.get("banter_frequency") or "").strip().lower()
        if freq not in BANTER_FREQUENCY_OPTIONS:
            raise ValueError(
                f"Unsupported `banter_frequency`: {freq!r}; expected one of {BANTER_FREQUENCY_OPTIONS}"
            )
        perc_cur["banter_frequency"] = freq

    # Always disable legacy unanswered auto-silence lock when saving player perception preferences
    perc_cur["max_unanswered_proactive_wakes"] = int(
        body.get("max_unanswered_proactive_wakes", 0)
    )

    header = (
        "# Kurisu 04 · 本地私有运行配置 (受 .gitignore 保护，不会提交至 Git)\n"
        "# 可随时通过系统托盘「Kurisu 04 · 助手设置中心」界面可视化修改并立即热生效。"
    )
    toml_text = dump_toml_document(current, header_comment=header)
    config.user_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = config.user_path.with_suffix(".toml.tmp")
    tmp_path.write_text(toml_text, encoding="utf-8")
    os.replace(tmp_path, config.user_path)
    config.reload()
    return get_perception_settings_view(config)
