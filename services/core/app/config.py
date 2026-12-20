"""TOML configuration loader with default fallback and thread-safe hot toggles."""

from __future__ import annotations

import copy
import locale as _stdlib_locale
import os
import threading
import time
import tomllib
from pathlib import Path
from typing import Any, Literal

from app.protocol import (
    FPS_OPTIONS,
    TOGGLE_TARGETS,
    TTS_MODES,
)

LocalePreference = Literal["auto", "zh-CN", "en", "ja"]
ResolvedLocale = Literal["zh-CN", "en", "ja"]

LOCALE_PREFERENCES: tuple[str, ...] = ("auto", "zh-CN", "en", "ja")
RESOLVED_LOCALES: tuple[str, ...] = ("zh-CN", "en", "ja")

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_EXAMPLE_CONFIG = REPO_ROOT / "config" / "settings.example.toml"
DEFAULT_USER_CONFIG = REPO_ROOT / "config" / "settings.toml"


def normalize_locale_preference(raw: str | None) -> str:
    """Normalize common locale tags to `auto | zh-CN | en | ja`, raising ValueError on invalid."""
    val = (raw or "auto").strip()
    low = val.lower().replace("_", "-")
    if low == "auto":
        return "auto"
    if low in ("zh-cn", "zh", "zh-hans", "zh-sg"):
        return "zh-CN"
    if low == "ja" or low.startswith("ja-"):
        return "ja"
    if low == "en" or low.startswith("en-"):
        return "en"
    raise ValueError(f"Unsupported locale preference: {raw!r}; expected one of {LOCALE_PREFERENCES}")


def resolve_os_locale_tag(raw_tag: str | None) -> ResolvedLocale:
    """Map an OS locale string to `zh-CN` (`zh*`), `ja` (`ja*`), or `en` (everything else)."""
    low = (raw_tag or "").strip().lower().replace("_", "-")
    if low.startswith("zh"):
        return "zh-CN"
    if low.startswith("ja"):
        return "ja"
    return "en"


def detect_os_locale() -> ResolvedLocale:
    """Detect current OS UI locale cleanly on Windows / POSIX without mutating locale state."""
    import sys

    if sys.platform == "win32":
        try:
            import ctypes

            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.GetUserDefaultLocaleName.argtypes = [ctypes.c_wchar_p, ctypes.c_int]
            kernel32.GetUserDefaultLocaleName.restype = ctypes.c_int
            buf = ctypes.create_unicode_buffer(85)
            if kernel32.GetUserDefaultLocaleName(buf, len(buf)) > 0 and buf.value:
                return resolve_os_locale_tag(buf.value)
        except Exception:
            pass
    for env_key in ("LC_ALL", "LC_MESSAGES", "LANG"):
        env_val = os.environ.get(env_key, "").strip()
        if env_val:
            return resolve_os_locale_tag(env_val.split(".")[0])
    try:
        loc_tag = _stdlib_locale.getlocale()[0]
        if loc_tag:
            return resolve_os_locale_tag(loc_tag)
    except Exception:
        pass
    return "en"


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge override onto a deep copy of base."""
    merged = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def _load_toml(path: Path) -> dict[str, Any]:
    with path.open("rb") as fh:
        return tomllib.load(fh)


class ConfigError(ValueError):
    """Raised when configuration loading or runtime toggle validation fails."""


class RuntimeConfigStore:
    """Thread-safe configuration holder supporting runtime hot updates in memory."""

    def __init__(
        self,
        *,
        example_path: Path | None = None,
        user_path: Path | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self.example_path = Path(example_path) if example_path is not None else DEFAULT_EXAMPLE_CONFIG
        self.user_path = Path(user_path) if user_path is not None else DEFAULT_USER_CONFIG
        self._data: dict[str, Any] = {}
        self._config_source: str = ""
        self._loaded_at: float = 0.0
        self._updated_at: float = 0.0
        self.reload()

    def reload(self) -> dict[str, Any]:
        """Reload base defaults from settings.example.toml and overlay settings.toml if present."""
        if not self.example_path.is_file():
            raise ConfigError(f"Default config template not found: {self.example_path}")

        defaults = _load_toml(self.example_path)
        if self.user_path.is_file():
            overrides = _load_toml(self.user_path)
            merged = _deep_merge(defaults, overrides)
            source = "settings.toml+defaults"
        else:
            merged = defaults
            source = "settings.example.toml"

        now = time.time()
        with self._lock:
            self._data = merged
            self._config_source = source
            self._loaded_at = now
            self._updated_at = now
            return self.snapshot()

    def raw(self) -> dict[str, Any]:
        """Return a deep copy of the full merged configuration dictionary."""
        with self._lock:
            return copy.deepcopy(self._data)

    @property
    def server_host(self) -> str:
        with self._lock:
            return str(self._data.get("server", {}).get("host", "127.0.0.1"))

    @property
    def server_port(self) -> int:
        with self._lock:
            return int(self._data.get("server", {}).get("port", 18765))

    @property
    def ws_path(self) -> str:
        with self._lock:
            return str(self._data.get("server", {}).get("ws_path", "/ws"))

    @property
    def log_level(self) -> str:
        with self._lock:
            return str(self._data.get("server", {}).get("log_level", "INFO"))

    def get_locale_preference(self) -> LocalePreference:
        """Return configured `[app].locale` preference (`auto | zh-CN | en | ja`)."""
        with self._lock:
            raw_pref = str((self._data.get("app") or {}).get("locale", "auto") or "auto").strip()
        try:
            return normalize_locale_preference(raw_pref)  # type: ignore[return-value]
        except ValueError:
            return "auto"

    def resolve_active_locale(self, *, os_locale: str | None = None) -> ResolvedLocale:
        """Resolve effective locale (`zh-CN | en | ja`) from `[app].locale` + OS fallback."""
        pref = self.get_locale_preference()
        if pref in RESOLVED_LOCALES:
            return pref  # type: ignore[return-value]
        if os_locale is not None:
            return resolve_os_locale_tag(os_locale)
        return detect_os_locale()

    def snapshot(self) -> dict[str, Any]:
        """Return safe, secret-free runtime config snapshot for inspection/UI."""
        with self._lock:
            render = self._data.get("render", {})
            tts = self._data.get("tts", {})
            perception = self._data.get("perception", {})
            server = self._data.get("server", {})
            app_sec = self._data.get("app", {}) or {}
            pref_raw = str(app_sec.get("locale", "auto") or "auto").strip()
        try:
            pref = normalize_locale_preference(pref_raw)
        except ValueError:
            pref = "auto"
        resolved = pref if pref in RESOLVED_LOCALES else detect_os_locale()
        with self._lock:
            return {
                "config_source": self._config_source,
                "user_config_exists": self.user_path.is_file(),
                "loaded_at": self._loaded_at,
                "updated_at": self._updated_at,
                "app": {
                    "locale_preference": pref,
                    "locale": resolved,
                },
                "server": {
                    "host": str(server.get("host", "127.0.0.1")),
                    "port": int(server.get("port", 18765)),
                    "ws_path": str(server.get("ws_path", "/ws")),
                    "log_level": str(server.get("log_level", "INFO")),
                },
                "runtime": {
                    "fps": int(render.get("fps", 60)),
                    "tts_mode": str(tts.get("mode", "bubble_only")),
                    "proactive_screen": bool(perception.get("proactive_screen_enabled", False)),
                },
            }

    def apply_toggle(self, target: str, value: Any) -> dict[str, Any]:
        """Safely apply a runtime system.toggle update in memory."""
        if target not in TOGGLE_TARGETS:
            raise ConfigError(f"Unsupported toggle target: {target!r}")

        with self._lock:
            if target == "fps":
                if isinstance(value, bool) or not isinstance(value, int) or value not in FPS_OPTIONS:
                    raise ConfigError(f"Invalid fps value: {value!r}; expected one of {FPS_OPTIONS}")
                self._data.setdefault("render", {})["fps"] = value
            elif target == "tts_mode":
                if not isinstance(value, str) or value not in TTS_MODES:
                    raise ConfigError(f"Invalid tts_mode value: {value!r}; expected one of {TTS_MODES}")
                self._data.setdefault("tts", {})["mode"] = value
            elif target == "proactive_screen":
                if not isinstance(value, bool):
                    raise ConfigError(
                        f"Invalid proactive_screen value: {value!r}; expected boolean"
                    )
                self._data.setdefault("perception", {})["proactive_screen_enabled"] = value

            self._updated_at = time.time()
            return self.snapshot()

    def get_provider_config(self, provider_name: str) -> dict[str, Any]:
        """Return a deep copy of `[models.providers.<provider_name>]` (or empty dict)."""
        with self._lock:
            providers = self._data.get("models", {}).get("providers", {})
            cfg = providers.get(provider_name, {})
            return copy.deepcopy(cfg) if isinstance(cfg, dict) else {}

    def resolve_api_key(self, provider_name: str) -> str:
        """Resolve API key: prefer explicit `api_key` in settings.toml, fallback to env var."""
        cfg = self.get_provider_config(provider_name)
        direct = str(cfg.get("api_key", "") or "").strip()
        if direct:
            return direct
        env_name = str(cfg.get("api_key_env", "") or "").strip()
        if env_name:
            return os.environ.get(env_name, "").strip()
        return ""

    def has_primary_model(self) -> bool:
        """Return True when unified `[models.primary]` has kind, base_url, api_key, and model."""
        with self._lock:
            primary = self._data.get("models", {}).get("primary", {})
            if not isinstance(primary, dict):
                return False
            kind = str(primary.get("kind", "") or "").strip()
            base_url = str(primary.get("base_url", "") or "").strip()
            api_key = str(primary.get("api_key", "") or "").strip()
            model = str(primary.get("model", "") or "").strip()
            return (
                kind in ("openai_compatible", "gemini")
                and bool(base_url)
                and bool(api_key)
                and bool(model)
            )

    def has_any_api_key(self) -> bool:
        """Return True if `[models.primary]` is configured or any legacy provider has an API key."""
        if self.has_primary_model():
            return True
        with self._lock:
            providers = self._data.get("models", {}).get("providers", {})
            names = list(providers.keys()) if isinstance(providers, dict) else []
        return any(bool(self.resolve_api_key(name)) for name in names)

    def get_tts_config(self) -> dict[str, Any]:
        """Return a deep copy of `[tts]` section (or empty dict)."""
        with self._lock:
            cfg = self._data.get("tts", {})
            return copy.deepcopy(cfg) if isinstance(cfg, dict) else {}

    def resolve_fish_audio_api_key(self) -> str:
        """Resolve Fish Audio API key: prefer explicit `api_key`, fallback to env var."""
        fish_cfg = self.get_tts_config().get("fish_audio") or {}
        if not isinstance(fish_cfg, dict):
            return ""
        direct = str(fish_cfg.get("api_key", "") or "").strip()
        if direct:
            return direct
        env_name = str(fish_cfg.get("api_key_env", "FISH_AUDIO_API_KEY") or "").strip()
        if env_name:
            return os.environ.get(env_name, "").strip()
        return ""

    def get_stt_config(self) -> dict[str, Any]:
        """Return a deep copy of `[stt]` section (or empty dict)."""
        with self._lock:
            cfg = self._data.get("stt", {})
            return copy.deepcopy(cfg) if isinstance(cfg, dict) else {}

    def resolve_stt_api_key(self, provider_name: str) -> str:
        """Resolve STT API key: prefer explicit `api_key` in settings.toml, fallback to env var."""
        stt_cfg = self.get_stt_config()
        sub = stt_cfg.get(provider_name) or {}
        if not isinstance(sub, dict):
            return ""
        direct = str(sub.get("api_key", "") or "").strip()
        if direct:
            return direct
        default_env = {
            "bailian": "DASHSCOPE_API_KEY",
            "soniox": "SONIOX_API_KEY",
        }.get(provider_name, "")
        env_name = str(sub.get("api_key_env", default_env) or "").strip()
        if env_name:
            return os.environ.get(env_name, "").strip()
        return ""

    def get_perception_config(self) -> dict[str, Any]:
        """Return a deep copy of `[perception]` section (or empty dict)."""
        with self._lock:
            cfg = self._data.get("perception", {})
            return copy.deepcopy(cfg) if isinstance(cfg, dict) else {}

    def get_tools_config(self) -> dict[str, Any]:
        """Return a deep copy of `[tools]` section (or empty dict)."""
        with self._lock:
            cfg = self._data.get("tools", {})
            return copy.deepcopy(cfg) if isinstance(cfg, dict) else {}

    def get_mcp_config(self) -> dict[str, Any]:
        """Return a deep copy of `[mcp]` section (or empty dict)."""
        with self._lock:
            cfg = self._data.get("mcp", {})
            return copy.deepcopy(cfg) if isinstance(cfg, dict) else {}

    def resolve_tools_api_key(self, provider_name: str) -> str:
        """Resolve search API key (`tavily` / `bocha`): prefer settings.toml, fallback to env var."""
        tools_cfg = self.get_tools_config()
        key_field = f"{provider_name}_api_key"
        env_field = f"{provider_name}_api_key_env"
        direct = str(tools_cfg.get(key_field, "") or "").strip()
        if direct:
            return direct
        default_env = {
            "tavily": "TAVILY_API_KEY",
            "bocha": "BOCHA_API_KEY",
        }.get(provider_name, "")
        env_name = str(tools_cfg.get(env_field, default_env) or "").strip()
        if env_name:
            return os.environ.get(env_name, "").strip()
        return ""

    def get_slot_config(self, slot_name: str) -> dict[str, Any]:
        """Return a deep copy of `[models.slots.<slot_name>]` (or empty dict)."""
        with self._lock:
            slots = self._data.get("models", {}).get("slots", {})
            cfg = slots.get(slot_name, {})
            return copy.deepcopy(cfg) if isinstance(cfg, dict) else {}

    def resolve_slot_targets(self, slot_name: str) -> list[dict[str, Any]]:
        """Resolve ordered candidate targets for `slot_name`.

        1. If unified `[models.primary]` is configured:
           - Uses `[models.slot_overrides.<slot_name>]` if its `model` is non-empty;
           - Otherwise automatically assigns `[models.primary]` to handle this slot ("主模型包揽"),
             and also keeps `[models.primary]` as fallback behind any per-slot override.
        2. Otherwise falls back to legacy `[models.slots.<slot_name>]` + `[models.providers.*]`.
        """
        slot_cfg = self.get_slot_config(slot_name)
        temperature = float(slot_cfg.get("temperature", 0.7))
        max_tokens = int(slot_cfg.get("max_tokens", 512))
        timeout_sec = float(slot_cfg.get("timeout_sec", 25.0))

        if self.has_primary_model():
            with self._lock:
                models_sec = self._data.get("models", {})
                primary = copy.deepcopy(models_sec.get("primary", {}) or {})
                secondary = copy.deepcopy(models_sec.get("secondary", {}) or {})
                overrides = models_sec.get("slot_overrides", {}) or {}
                ov = copy.deepcopy(overrides.get(slot_name, {}) or {})

            p_entry = {
                "slot": slot_name,
                "provider": "primary",
                "kind": str(primary.get("kind", "openai_compatible")).strip(),
                "base_url": str(primary.get("base_url", "")).strip(),
                "model": str(primary.get("model", "")).strip(),
                "api_key": str(primary.get("api_key", "")).strip(),
                "temperature": temperature,
                "max_tokens": max_tokens,
                "timeout_sec": timeout_sec,
            }

            results: list[dict[str, Any]] = []
            ov_model = str(ov.get("model", "") or "").strip()
            ov_source = str(ov.get("source", "primary") or "primary").strip()

            sec_ready = (
                bool(secondary.get("enabled", False))
                and str(secondary.get("kind", "")).strip() in ("openai_compatible", "gemini")
                and bool(str(secondary.get("base_url", "") or "").strip())
                and bool(str(secondary.get("api_key", "") or "").strip())
            )

            if ov_model:
                if ov_source == "secondary" and sec_ready:
                    results.append(
                        {
                            "slot": slot_name,
                            "provider": "secondary",
                            "kind": str(secondary["kind"]).strip(),
                            "base_url": str(secondary["base_url"]).strip(),
                            "model": ov_model,
                            "api_key": str(secondary["api_key"]).strip(),
                            "temperature": temperature,
                            "max_tokens": max_tokens,
                            "timeout_sec": timeout_sec,
                        }
                    )
                else:
                    results.append({**p_entry, "model": ov_model})

            if not results or (
                results[0]["provider"] != p_entry["provider"]
                or results[0]["model"] != p_entry["model"]
            ):
                results.append(p_entry)
            return results

        if not slot_cfg:
            return []

        raw_chain: list[dict[str, Any]] = []
        if slot_cfg.get("provider") and slot_cfg.get("model"):
            raw_chain.append({"provider": slot_cfg["provider"], "model": slot_cfg["model"]})
        for fb in slot_cfg.get("fallback") or []:
            if isinstance(fb, dict) and fb.get("provider") and fb.get("model"):
                raw_chain.append(fb)

        legacy_results: list[dict[str, Any]] = []
        for item in raw_chain:
            provider_name = str(item["provider"])
            model_name = str(item["model"])
            provider_cfg = self.get_provider_config(provider_name)
            api_key = self.resolve_api_key(provider_name)
            if not provider_cfg or not api_key:
                continue
            kind = str(provider_cfg.get("kind", "openai_compatible"))
            base_url = str(provider_cfg.get("base_url", ""))
            if not base_url:
                continue
            legacy_results.append(
                {
                    "slot": slot_name,
                    "provider": provider_name,
                    "kind": kind,
                    "base_url": base_url,
                    "model": model_name,
                    "api_key": api_key,
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                    "timeout_sec": timeout_sec,
                }
            )
        return legacy_results
