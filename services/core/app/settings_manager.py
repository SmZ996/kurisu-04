"""Safe TOML persistence, secret masking, and endpoint connectivity tester for the Tray Settings UI."""

from __future__ import annotations

import asyncio
import json
import os
import re
import threading
import time
import tomllib
import uuid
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

_SETTINGS_WRITE_LOCK = threading.RLock()
_SETTINGS_HEADER_COMMENT = (
    "# Kurisu 04 · 本地私有运行配置 (受 .gitignore 保护，不会提交至 Git)\n"
    "# 可随时通过系统托盘「Kurisu 04 · 助手设置中心」界面可视化修改并立即热生效。"
)


def _persist_toml_atomically(config: RuntimeConfigStore, current: dict[str, Any]) -> None:
    """Thread-safe atomic TOML write with unique temp suffix to prevent Windows `os.replace` races."""
    toml_text = dump_toml_document(current, header_comment=_SETTINGS_HEADER_COMMENT)
    config.user_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = config.user_path.with_name(
        f"{config.user_path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    )
    try:
        tmp_path.write_text(toml_text, encoding="utf-8")
        os.replace(tmp_path, config.user_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
    config.reload()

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
    if isinstance(val, dict):
        pairs = ", ".join(
            f"{_format_toml_key(str(k))} = {_format_toml_value(v)}"
            for k, v in val.items()
            if v is not None
        )
        return f"{{ {pairs} }}" if pairs else "{}"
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
    with _SETTINGS_WRITE_LOCK:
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

    with _SETTINGS_WRITE_LOCK:
        _persist_toml_atomically(config, current)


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

    with _SETTINGS_WRITE_LOCK:
        _persist_toml_atomically(config, current)
    return get_perception_settings_view(config)


# ---------------------------------------------------------------------------
# v2.0 Phase 5: Full-duplex STT Settings & Connectivity Probe
# ---------------------------------------------------------------------------

STT_PROVIDERS = ("bailian", "soniox", "local_offline", "disabled")
STT_MODES = ("auto", "ptt")
BAILIAN_REGIONS = ("auto", "beijing", "singapore")
_BAILIAN_REGION_ALIASES = {
    "auto": "auto",
    "beijing": "beijing",
    "cn-beijing": "beijing",
    "singapore": "singapore",
    "ap-southeast-1": "singapore",
    "intl": "singapore",
}


def get_stt_settings_view(config: RuntimeConfigStore) -> dict[str, Any]:
    """Return exact masked STT settings snapshot (never exposes raw API keys)."""
    from app.stt.providers import DEFAULT_BAILIAN_STT_MODEL, DEFAULT_SONIOX_STT_MODEL

    stt_cfg = config.get_stt_config()
    b_cfg = stt_cfg.get("bailian") or {}
    s_cfg = stt_cfg.get("soniox") or {}
    l_cfg = stt_cfg.get("local_offline") or {}

    mode = str(stt_cfg.get("mode") or "auto").strip().lower()
    if mode not in STT_MODES:
        mode = "auto"
    provider = str(stt_cfg.get("provider") or "bailian").strip().lower()
    if provider not in STT_PROVIDERS:
        provider = "bailian"
    raw_reg = str(b_cfg.get("region") or "auto").strip().lower()
    region = _BAILIAN_REGION_ALIASES.get(raw_reg, "auto")

    return {
        "enabled": bool(stt_cfg.get("enabled", False)),
        "mode": mode,
        "ptt_hotkey": str(stt_cfg.get("ptt_hotkey") or "Alt+V").strip() or "Alt+V",
        "mic_device_id": str(stt_cfg.get("mic_device_id") or "").strip(),
        "pause_in_companion_game": bool(stt_cfg.get("pause_in_companion_game", True)),
        "provider": provider,
        "bailian": {
            "api_key_configured": bool(config.resolve_stt_api_key("bailian")),
            "region": region,
            "detected_region": str(b_cfg.get("detected_region") or "").strip(),
            "model": str(b_cfg.get("model") or DEFAULT_BAILIAN_STT_MODEL).strip() or DEFAULT_BAILIAN_STT_MODEL,
            "hotwords_enabled": bool(b_cfg.get("hotwords_enabled", True)),
        },
        "soniox": {
            "api_key_configured": bool(config.resolve_stt_api_key("soniox")),
            "model": str(s_cfg.get("model") or DEFAULT_SONIOX_STT_MODEL).strip() or DEFAULT_SONIOX_STT_MODEL,
            "proxy_url": str(s_cfg.get("proxy_url") or "").strip(),
        },
        "local_offline": {
            "base_url": str(l_cfg.get("base_url") or "http://127.0.0.1:9890").strip(),
            "endpoint": str(l_cfg.get("endpoint") or "/v1/audio/transcriptions").strip(),
            "model": str(l_cfg.get("model") or "sensevoice-small").strip(),
            "language": str(l_cfg.get("language") or "auto").strip(),
        },
    }


def save_stt_settings(config: RuntimeConfigStore, body: dict[str, Any]) -> dict[str, Any]:
    """Atomically persist `[stt]` & engine subtables to `config/settings.toml` and reload."""
    from app.stt.providers import DEFAULT_BAILIAN_STT_MODEL, DEFAULT_SONIOX_STT_MODEL

    with _SETTINGS_WRITE_LOCK:
        current = config.raw()
        stt_cur = current.setdefault("stt", {})

        if "enabled" in body:
            stt_cur["enabled"] = bool(body["enabled"])
        if "mode" in body:
            mode = str(body["mode"] or "auto").strip().lower()
            if mode not in STT_MODES:
                raise ValueError(f"Unsupported STT mode: {mode!r}")
            stt_cur["mode"] = mode
        if "ptt_hotkey" in body:
            stt_cur["ptt_hotkey"] = str(body["ptt_hotkey"] or "Alt+V").strip() or "Alt+V"
        if "mic_device_id" in body:
            stt_cur["mic_device_id"] = str(body["mic_device_id"] or "").strip()
        if "pause_in_companion_game" in body:
            stt_cur["pause_in_companion_game"] = bool(body["pause_in_companion_game"])
        if "provider" in body:
            prov = str(body["provider"] or "bailian").strip().lower()
            if prov not in STT_PROVIDERS:
                raise ValueError(f"Unsupported STT provider: {prov!r}")
            stt_cur["provider"] = prov

        def _apply_key(section: dict[str, Any], payload: dict[str, Any]) -> None:
            if bool(payload.get("clear_api_key", False)):
                section["api_key"] = ""
            else:
                typed = str(payload.get("api_key", "") or "").strip()
                if typed:
                    section["api_key"] = typed
                else:
                    section.setdefault("api_key", "")

        b_in = body.get("bailian")
        if isinstance(b_in, dict):
            b_cur = stt_cur.setdefault("bailian", {})
            b_cur.setdefault("api_key_env", "DASHSCOPE_API_KEY")
            _apply_key(b_cur, b_in)
            if "region" in b_in:
                raw_reg = str(b_in["region"] or "auto").strip().lower()
                if raw_reg not in _BAILIAN_REGION_ALIASES:
                    raise ValueError(f"Unsupported Bailian region: {raw_reg!r}")
                b_cur["region"] = _BAILIAN_REGION_ALIASES[raw_reg]
            if "detected_region" in b_in:
                b_cur["detected_region"] = str(b_in["detected_region"] or "").strip()
            if "model" in b_in:
                b_cur["model"] = (
                    str(b_in["model"] or DEFAULT_BAILIAN_STT_MODEL).strip()
                    or DEFAULT_BAILIAN_STT_MODEL
                )
            if "hotwords_enabled" in b_in:
                b_cur["hotwords_enabled"] = bool(b_in["hotwords_enabled"])

        s_in = body.get("soniox")
        if isinstance(s_in, dict):
            from app.stt.providers import DEFAULT_SONIOX_STT_MODEL as _DEF_SONIOX

            s_cur = stt_cur.setdefault("soniox", {})
            s_cur.setdefault("api_key_env", "SONIOX_API_KEY")
            _apply_key(s_cur, s_in)
            if "model" in s_in:
                s_cur["model"] = str(s_in["model"] or _DEF_SONIOX).strip() or _DEF_SONIOX
            if "proxy_url" in s_in:
                s_cur["proxy_url"] = str(s_in["proxy_url"] or "").strip()

        l_in = body.get("local_offline")
        if isinstance(l_in, dict):
            l_cur = stt_cur.setdefault("local_offline", {})
            if "base_url" in l_in:
                l_cur["base_url"] = str(l_in["base_url"] or "http://127.0.0.1:9890").strip()
            if "endpoint" in l_in:
                ep = str(l_in["endpoint"] or "/v1/audio/transcriptions").strip()
                l_cur["endpoint"] = ep if ep.startswith("/") else f"/{ep}"
            if "model" in l_in:
                l_cur["model"] = str(l_in["model"] or "sensevoice-small").strip()
            if "language" in l_in:
                l_cur["language"] = str(l_in["language"] or "auto").strip()

        _persist_toml_atomically(config, current)
        return get_stt_settings_view(config)


async def probe_stt_endpoint(
    config: RuntimeConfigStore,
    body: dict[str, Any],
    *,
    ws_connector=None,
    http_client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Connectivity probe for Bailian (auto region + run-task validation), Soniox, or Local Offline STT."""
    from app.stt.providers import (
        BAILIAN_WS_ENDPOINTS,
        DEFAULT_BAILIAN_STT_MODEL,
        SONIOX_WS_ENDPOINT,
        build_bailian_parameters,
        normalize_bailian_region,
    )

    provider = str(body.get("provider") or config.get_stt_config().get("provider") or "bailian").strip().lower()
    t0 = time.perf_counter()

    if provider == "bailian":
        b_in = body.get("bailian") if isinstance(body.get("bailian"), dict) else {}
        saved_b = config.get_stt_config().get("bailian") or {}
        api_key = str(b_in.get("api_key", "") or "").strip() or config.resolve_stt_api_key("bailian")
        if not api_key:
            return {
                "ok": False,
                "provider": "bailian",
                "detected_region": "",
                "latency_ms": 0.0,
                "detail": "请先填写阿里云百炼 DashScope API Key",
            }
        region_cfg = normalize_bailian_region(
            str(b_in.get("region") or saved_b.get("region") or "auto")
        )
        model = (
            str(b_in.get("model") or saved_b.get("model") or DEFAULT_BAILIAN_STT_MODEL).strip()
            or DEFAULT_BAILIAN_STT_MODEL
        )
        hotwords_enabled = bool(
            b_in.get("hotwords_enabled", saved_b.get("hotwords_enabled", True))
        )
        regions = [region_cfg] if region_cfg in BAILIAN_WS_ENDPOINTS else ["beijing", "singapore"]

        async def _connect(url: str, headers: dict[str, str]):
            if ws_connector is not None:
                return await ws_connector(url, headers=headers)
            import websockets

            return await websockets.connect(url, additional_headers=headers, open_timeout=5.0)

        last_err = ""
        for reg in regions:
            ws = None
            try:
                ws = await _connect(
                    BAILIAN_WS_ENDPOINTS[reg],
                    {"Authorization": f"Bearer {api_key}"},
                )
                task_id = uuid.uuid4().hex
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
                        "parameters": build_bailian_parameters(
                            model=model,
                            sample_rate=16000,
                            hotwords_enabled=hotwords_enabled,
                        ),
                        "input": {},
                    },
                }
                await ws.send(json.dumps(run_task, ensure_ascii=False))
                # Verify actual DashScope `task-started` vs `task-failed` so wrong-region keys auto-fallback!
                wait_sec = 0.08 if ws_connector is not None else 4.0
                try:
                    async with asyncio.timeout(wait_sec):
                        async for raw in ws:
                            if isinstance(raw, bytes):
                                continue
                            ev_obj = json.loads(raw)
                            hdr = ev_obj.get("header") or {}
                            ev_name = str(hdr.get("event") or "")
                            if ev_name == "task-started":
                                await ws.send(
                                    json.dumps(
                                        {
                                            "header": {
                                                "action": "finish-task",
                                                "task_id": task_id,
                                                "streaming": "duplex",
                                            },
                                            "payload": {"input": {}},
                                        }
                                    )
                                )
                                break
                            if ev_name == "task-failed":
                                code = str(hdr.get("error_code") or "")
                                msg = str(hdr.get("error_message") or "task-failed")
                                raise RuntimeError(f"{code}: {msg}".strip(": "))
                except TimeoutError:
                    if ws_connector is None:
                        raise RuntimeError("等待百炼 task-started 响应超时")

                dt_ms = round((time.perf_counter() - t0) * 1000, 1)
                return {
                    "ok": True,
                    "provider": "bailian",
                    "detected_region": reg,
                    "latency_ms": dt_ms,
                    "detail": f"百炼识别任务探活通过（{reg} · {model}，{dt_ms}ms）",
                }
            except Exception as exc:
                last_err = str(exc)
            finally:
                if ws is not None:
                    try:
                        await ws.close()
                    except Exception:
                        pass
        dt_ms = round((time.perf_counter() - t0) * 1000, 1)
        return {
            "ok": False,
            "provider": "bailian",
            "detected_region": "",
            "latency_ms": dt_ms,
            "detail": f"百炼连接失败：{last_err}",
        }

    if provider == "soniox":
        from app.stt.providers import DEFAULT_SONIOX_STT_MODEL

        s_in = body.get("soniox") if isinstance(body.get("soniox"), dict) else {}
        saved_s = config.get_stt_config().get("soniox") or {}
        api_key = str(s_in.get("api_key", "") or "").strip() or config.resolve_stt_api_key("soniox")
        if not api_key:
            return {
                "ok": False,
                "provider": "soniox",
                "detected_region": "",
                "latency_ms": 0.0,
                "detail": "请先填写 Soniox API Key",
            }
        model = (
            str(s_in.get("model") or saved_s.get("model") or DEFAULT_SONIOX_STT_MODEL).strip()
            or DEFAULT_SONIOX_STT_MODEL
        )
        proxy_url = str(
            s_in.get("proxy_url")
            or saved_s.get("proxy_url")
            or ""
        ).strip()
        ws = None
        try:
            if ws_connector is not None:
                ws = await ws_connector(SONIOX_WS_ENDPOINT, proxy_url=proxy_url)
            else:
                import websockets

                kw: dict[str, Any] = {"open_timeout": 5.0}
                if proxy_url:
                    kw["proxy"] = proxy_url
                ws = await websockets.connect(SONIOX_WS_ENDPOINT, **kw)
                await ws.send(
                    json.dumps(
                        {
                            "api_key": api_key,
                            "model": model,
                            "audio_format": "pcm_s16le",
                            "sample_rate": 16000,
                            "num_channels": 1,
                        }
                    )
                )
                await ws.send("")
                async with asyncio.timeout(4.0):
                    async for raw in ws:
                        if isinstance(raw, bytes):
                            continue
                        resp_obj = json.loads(raw)
                        if resp_obj.get("error_code") or resp_obj.get("error_message"):
                            err = str(resp_obj.get("error_message") or resp_obj.get("error_code"))
                            raise RuntimeError(err)
                        break
            dt_ms = round((time.perf_counter() - t0) * 1000, 1)
            return {
                "ok": True,
                "provider": "soniox",
                "detected_region": "global",
                "latency_ms": dt_ms,
                "detail": f"Soniox 实时识别验证通过（{model}，{dt_ms}ms）",
            }
        except Exception as exc:
            dt_ms = round((time.perf_counter() - t0) * 1000, 1)
            return {
                "ok": False,
                "provider": "soniox",
                "detected_region": "",
                "latency_ms": dt_ms,
                "detail": f"Soniox 连接失败：{exc}",
            }
        finally:
            if ws is not None:
                try:
                    await ws.close()
                except Exception:
                    pass

    if provider == "local_offline":
        saved_l = config.get_stt_config().get("local_offline") or {}
        l_in = body.get("local_offline") if isinstance(body.get("local_offline"), dict) else {}
        base_url = str(
            l_in.get("base_url") or saved_l.get("base_url") or "http://127.0.0.1:9890"
        ).strip().rstrip("/")
        probe_url = f"{base_url}/docs"
        try:
            if http_client is not None:
                resp = await http_client.get(probe_url)
            else:
                async with httpx.AsyncClient(
                    timeout=5.0, trust_env=not is_loopback_url(base_url)
                ) as owned:
                    resp = await owned.get(probe_url)
            dt_ms = round((time.perf_counter() - t0) * 1000, 1)
            if resp.status_code < 500:
                return {
                    "ok": True,
                    "provider": "local_offline",
                    "detected_region": "local",
                    "latency_ms": dt_ms,
                    "detail": f"本地离线 STT 服务已连通（HTTP {resp.status_code}，{dt_ms}ms）",
                }
            return {
                "ok": False,
                "provider": "local_offline",
                "detected_region": "",
                "latency_ms": dt_ms,
                "detail": f"本地离线 STT 返回异常 HTTP {resp.status_code}",
            }
        except Exception as exc:
            dt_ms = round((time.perf_counter() - t0) * 1000, 1)
            return {
                "ok": False,
                "provider": "local_offline",
                "detected_region": "",
                "latency_ms": dt_ms,
                "detail": f"无法连接本地离线 STT ({base_url})：{exc}",
            }

    return {
        "ok": False,
        "provider": provider,
        "detected_region": "",
        "latency_ms": 0.0,
        "detail": f"不支持的 STT 引擎：{provider}",
    }


# ---------------------------------------------------------------------------
# v2.0 Phase 6: Practical Tools & Controlled Directory Settings
# ---------------------------------------------------------------------------

SEARCH_PROVIDERS = ("duckduckgo", "tavily", "bocha")


def get_tools_settings_view(config: RuntimeConfigStore) -> dict[str, Any]:
    """Return exact masked `[tools]` snapshot (never exposes Tavily/Bocha API keys)."""
    t_cfg = config.get_tools_config()
    provider = str(t_cfg.get("search_provider") or "duckduckgo").strip().lower()
    if provider not in SEARCH_PROVIDERS:
        provider = "duckduckgo"
    raw_dirs = t_cfg.get("allowed_organize_dirs") or []
    allowed_dirs = [str(d).strip() for d in raw_dirs if str(d).strip()] if isinstance(raw_dirs, list) else []
    return {
        "web_search_enabled": bool(t_cfg.get("web_search_enabled", True)),
        "search_provider": provider,
        "tavily_api_key_configured": bool(config.resolve_tools_api_key("tavily")),
        "bocha_api_key_configured": bool(config.resolve_tools_api_key("bocha")),
        "proxy_url": str(t_cfg.get("proxy_url") or "").strip(),
        "notes_output_dir": str(t_cfg.get("notes_output_dir") or "data/notes").strip() or "data/notes",
        "allowed_organize_dirs": allowed_dirs,
        "require_confirm_for_writes": bool(t_cfg.get("require_confirm_for_writes", True)),
    }


def save_tools_settings(config: RuntimeConfigStore, body: dict[str, Any]) -> dict[str, Any]:
    """Atomically persist `[tools]` settings to `config/settings.toml` and reload."""
    with _SETTINGS_WRITE_LOCK:
        current = config.raw()
        t_cur = current.setdefault("tools", {})

        if "web_search_enabled" in body:
            t_cur["web_search_enabled"] = bool(body["web_search_enabled"])
        if "search_provider" in body:
            prov = str(body["search_provider"] or "duckduckgo").strip().lower()
            if prov not in SEARCH_PROVIDERS:
                raise ValueError(f"Unsupported search_provider: {prov!r}; expected {SEARCH_PROVIDERS}")
            t_cur["search_provider"] = prov
        if "proxy_url" in body:
            t_cur["proxy_url"] = str(body["proxy_url"] or "").strip()
        if "notes_output_dir" in body:
            t_cur["notes_output_dir"] = str(body["notes_output_dir"] or "data/notes").strip() or "data/notes"
        if "allowed_organize_dirs" in body:
            raw_list = body["allowed_organize_dirs"]
            if not isinstance(raw_list, list):
                raise ValueError("`allowed_organize_dirs` must be a list of directory paths")
            t_cur["allowed_organize_dirs"] = [str(x).strip() for x in raw_list if str(x).strip()]
        if "require_confirm_for_writes" in body:
            t_cur["require_confirm_for_writes"] = bool(body["require_confirm_for_writes"])

        t_cur.setdefault("tavily_api_key_env", "TAVILY_API_KEY")
        t_cur.setdefault("bocha_api_key_env", "BOCHA_API_KEY")

        if bool(body.get("clear_tavily_api_key", False)):
            t_cur["tavily_api_key"] = ""
        elif "tavily_api_key" in body:
            val = str(body.get("tavily_api_key") or "").strip()
            if val:
                t_cur["tavily_api_key"] = val

        if bool(body.get("clear_bocha_api_key", False)):
            t_cur["bocha_api_key"] = ""
        elif "bocha_api_key" in body:
            val = str(body.get("bocha_api_key") or "").strip()
            if val:
                t_cur["bocha_api_key"] = val

        _persist_toml_atomically(config, current)
        return get_tools_settings_view(config)


# ---------------------------------------------------------------------------
# v2.0 Phase 7: Lightweight Safe MCP Client Dock Settings
# ---------------------------------------------------------------------------

def _merge_secret_dict(
    existing: dict[str, Any],
    incoming: Any,
    clear_keys: list[str] | tuple[str, ...] = (),
) -> dict[str, str]:
    merged: dict[str, str] = {
        str(k): str(v) for k, v in (existing or {}).items() if str(k).strip() and v is not None
    }
    for ck in clear_keys or ():
        merged.pop(str(ck).strip(), None)
    if isinstance(incoming, dict):
        for k, v in incoming.items():
            sk = str(k or "").strip()
            if not sk or v is None:
                continue
            sv = str(v)
            # Empty string preserves existing secret key unless explicitly cleared via clear_*_keys.
            if sv == "" and sk in merged:
                continue
            merged[sk] = sv
    return merged


def save_mcp_settings(config: RuntimeConfigStore, body: dict[str, Any]) -> None:
    """Atomically persist `[mcp]` servers preserving un-retyped `env` / `headers` secrets."""
    from app.mcp.client import sanitize_server_id

    with _SETTINGS_WRITE_LOCK:
        current = config.raw()
        mcp_cur = current.setdefault("mcp", {})
        if "enabled" in body:
            mcp_cur["enabled"] = bool(body["enabled"])

        existing_by_id: dict[str, dict[str, Any]] = {}
        for old in mcp_cur.get("servers") or []:
            if isinstance(old, dict):
                oid = sanitize_server_id(str(old.get("id") or old.get("name") or "server"))
                existing_by_id[oid] = old

        raw_servers = body.get("servers")
        if raw_servers is not None:
            if not isinstance(raw_servers, list):
                raise ValueError("`servers` 必须为数组")
            new_servers: list[dict[str, Any]] = []
            seen_ids: set[str] = set()
            for entry in raw_servers:
                if not isinstance(entry, dict):
                    continue
                sid = sanitize_server_id(str(entry.get("id") or entry.get("name") or "server"))
                if sid in seen_ids:
                    idx = 2
                    while f"{sid}_{idx}" in seen_ids:
                        idx += 1
                    sid = f"{sid}_{idx}"[:32]
                seen_ids.add(sid)

                old_srv = existing_by_id.get(sid, {})
                transport = str(entry.get("transport") or old_srv.get("transport") or "stdio").strip().lower()
                if transport not in ("stdio", "http"):
                    raise ValueError(f"不支持的 MCP transport：{transport!r}")

                env_merged = _merge_secret_dict(
                    old_srv.get("env") if isinstance(old_srv.get("env"), dict) else {},
                    entry.get("env"),
                    entry.get("clear_env_keys") or (),
                )
                hdr_merged = _merge_secret_dict(
                    old_srv.get("headers") if isinstance(old_srv.get("headers"), dict) else {},
                    entry.get("headers"),
                    entry.get("clear_header_keys") or (),
                )
                args_raw = entry.get("args", old_srv.get("args", []))
                args_list = [str(a) for a in args_raw] if isinstance(args_raw, list) else []

                new_servers.append(
                    {
                        "id": sid,
                        "name": str(entry.get("name") or old_srv.get("name") or sid).strip() or sid,
                        "enabled": bool(entry.get("enabled", True)),
                        "transport": transport,
                        "command": str(entry.get("command", old_srv.get("command", "")) or "").strip(),
                        "args": args_list,
                        "env": env_merged,
                        "url": str(entry.get("url", old_srv.get("url", "")) or "").strip(),
                        "headers": hdr_merged,
                        "require_confirm": bool(entry.get("require_confirm", True)),
                        "timeout_sec": max(1.0, float(entry.get("timeout_sec", 15.0) or 15.0)),
                    }
                )
            mcp_cur["servers"] = new_servers

        _persist_toml_atomically(config, current)


def merge_mcp_server_for_probe(config: RuntimeConfigStore, body: dict[str, Any]) -> dict[str, Any]:
    """Merge existing stored `env`/`headers` into a probe request payload ONLY when endpoint matches."""
    from app.mcp.client import sanitize_server_id

    sid = sanitize_server_id(str(body.get("id") or body.get("name") or "server"))
    old_srv: dict[str, Any] = {}
    for item in config.get_mcp_config().get("servers") or []:
        if isinstance(item, dict) and sanitize_server_id(str(item.get("id") or "")) == sid:
            old_srv = item
            break

    resolved_transport = str(body.get("transport") or old_srv.get("transport") or "stdio").strip().lower()
    resolved_command = str(body.get("command", old_srv.get("command", "")) or "").strip()
    args_raw = body.get("args", old_srv.get("args", []))
    resolved_args = [str(a) for a in args_raw] if isinstance(args_raw, list) else []
    resolved_url = str(body.get("url", old_srv.get("url", "")) or "").strip()

    old_transport = str(old_srv.get("transport") or "stdio").strip().lower()
    old_command = str(old_srv.get("command") or "").strip()
    old_args_raw = old_srv.get("args")
    old_args = [str(a) for a in old_args_raw] if isinstance(old_args_raw, list) else []
    old_url = str(old_srv.get("url") or "").strip()

    # Security boundary: stored env/headers secrets are ONLY reused if transport, command, args, and url
    # match the saved entry verbatim. Substituted commands/URLs never inherit stored credentials.
    can_reuse_stored_secrets = bool(
        old_srv
        and resolved_transport == old_transport
        and resolved_command == old_command
        and resolved_args == old_args
        and resolved_url == old_url
    )

    base_env = old_srv.get("env") if (can_reuse_stored_secrets and isinstance(old_srv.get("env"), dict)) else {}
    base_headers = (
        old_srv.get("headers")
        if (can_reuse_stored_secrets and isinstance(old_srv.get("headers"), dict))
        else {}
    )

    env_merged = _merge_secret_dict(
        base_env,
        body.get("env"),
        body.get("clear_env_keys") or (),
    )
    hdr_merged = _merge_secret_dict(
        base_headers,
        body.get("headers"),
        body.get("clear_header_keys") or (),
    )
    return {
        "id": sid,
        "name": str(body.get("name") or old_srv.get("name") or sid),
        "transport": resolved_transport,
        "command": resolved_command,
        "args": resolved_args,
        "env": env_merged,
        "url": resolved_url,
        "headers": hdr_merged,
        "require_confirm": bool(body.get("require_confirm", True)),
        "timeout_sec": max(1.0, float(body.get("timeout_sec", 15.0) or 15.0)),
    }


# ---------------------------------------------------------------------------
# v2.0 Phase 8: Global Trilingual Locale Settings (`zh-CN / en / ja`)
# ---------------------------------------------------------------------------

def get_locale_settings_view(
    config: RuntimeConfigStore,
    persona_store: Any = None,
) -> dict[str, Any]:
    """Return exact locked response contract for `GET /api/settings/locale`."""
    active_id = ""
    if persona_store is not None:
        try:
            active_id = str(persona_store.active_preset().id)
        except Exception:
            active_id = ""
    return {
        "ok": True,
        "preference": config.get_locale_preference(),
        "locale": config.resolve_active_locale(),
        "active_preset_id": active_id,
    }


def save_locale_settings(
    config: RuntimeConfigStore,
    body: dict[str, Any],
    persona_store: Any = None,
) -> dict[str, Any]:
    """Atomically persist `[app].locale` (never touches `[tts].voice_language`) & optionally sync builtin preset."""
    from app.config import normalize_locale_preference

    raw_pref = body.get("preference")
    if raw_pref is None:
        raw_pref = body.get("locale")
    if raw_pref is None or not isinstance(raw_pref, str):
        raise ValueError("Missing `preference` (expected one of 'auto', 'zh-CN', 'en', 'ja')")

    normalized_pref = normalize_locale_preference(raw_pref)
    sync_builtin = bool(body.get("sync_builtin_persona", True))

    with _SETTINGS_WRITE_LOCK:
        current = config.raw()
        app_sec = current.setdefault("app", {})
        app_sec["locale"] = normalized_pref
        _persist_toml_atomically(config, current)

    resolved = config.resolve_active_locale()
    if sync_builtin and persona_store is not None and hasattr(persona_store, "sync_builtin_for_locale"):
        persona_store.sync_builtin_for_locale(resolved, persist=True)

    return get_locale_settings_view(config, persona_store)
