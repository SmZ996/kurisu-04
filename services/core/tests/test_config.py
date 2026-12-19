"""Tests for TOML configuration fallback, deep merge, and runtime hot updates."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.config import ConfigError, RuntimeConfigStore

EXAMPLE_CONFIG = Path(__file__).resolve().parents[3] / "config" / "settings.example.toml"


def test_fallback_to_settings_example_when_user_config_missing(tmp_path: Path) -> None:
    missing_user = tmp_path / "settings.toml"
    store = RuntimeConfigStore(example_path=EXAMPLE_CONFIG, user_path=missing_user)

    snap = store.snapshot()
    assert snap["config_source"] == "settings.example.toml"
    assert snap["user_config_exists"] is False
    assert snap["server"]["host"] == "127.0.0.1"
    assert snap["server"]["port"] == 18765
    assert snap["runtime"] == {
        "fps": 60,
        "tts_mode": "bubble_only",
        "proactive_screen": False,
    }


def test_deep_merge_partial_user_settings(tmp_path: Path) -> None:
    user_toml = tmp_path / "settings.toml"
    user_toml.write_text(
        """
[render]
fps = 30

[tts]
mode = "fish_audio"
""".strip(),
        encoding="utf-8",
    )
    store = RuntimeConfigStore(example_path=EXAMPLE_CONFIG, user_path=user_toml)
    snap = store.snapshot()
    assert snap["config_source"] == "settings.toml+defaults"
    assert snap["user_config_exists"] is True
    assert snap["runtime"]["fps"] == 30
    assert snap["runtime"]["tts_mode"] == "fish_audio"
    assert snap["runtime"]["proactive_screen"] is False

    # Unspecified sibling fields from example config must remain intact.
    raw = store.raw()
    assert raw["render"]["initial_scale"] == 1.0
    assert raw["embedding"]["dimension"] == 1024
    assert raw["tts"]["first_chunk_timeout_sec"] == 4.0


def test_runtime_hot_toggles_and_validation(tmp_path: Path) -> None:
    store = RuntimeConfigStore(example_path=EXAMPLE_CONFIG, user_path=tmp_path / "missing.toml")

    snap = store.apply_toggle("fps", 30)
    assert snap["runtime"]["fps"] == 30

    snap = store.apply_toggle("tts_mode", "gpt_sovits")
    assert snap["runtime"]["tts_mode"] == "gpt_sovits"

    snap = store.apply_toggle("proactive_screen", True)
    assert snap["runtime"]["proactive_screen"] is True

    with pytest.raises(ConfigError):
        store.apply_toggle("fps", 120)
    with pytest.raises(ConfigError):
        store.apply_toggle("fps", True)
    with pytest.raises(ConfigError):
        store.apply_toggle("tts_mode", "invalid_engine")
    with pytest.raises(ConfigError):
        store.apply_toggle("proactive_screen", "true")
    with pytest.raises(ConfigError):
        store.apply_toggle("unknown", 123)

    # Reload restores disk defaults cleanly.
    reloaded = store.reload()
    assert reloaded["runtime"] == {
        "fps": 60,
        "tts_mode": "bubble_only",
        "proactive_screen": False,
    }
