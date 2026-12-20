"""Comprehensive tests for v2.0 Phase 8 (WP-8.1): Trilingual i18n (`zh-CN / en / ja`).

Covers:
1. `auto / zh-CN / en / ja` preference resolution, OS locale mapping, `/health` `"locale"`,
   and `GET / POST /api/settings/locale` contract (never mutating `[tts].voice_language`).
2. 6 native builtin persona presets in `config/persona.default.json`, family sync on locale
   switch, and preservation of user custom presets (`builtin=False`).
3. Constant Japanese TTS voice with adaptive trilingual subtitle pipeline:
   - `en` + `voice_language=ja` -> dual-track `[ja:...]` block + auto-translate fallback when omitted
   - `ja` + `voice_language=ja` -> single-track (no `[ja:...]` directive) + empty-outer-text backfill
4. Trilingual tool intent regex wake-up (`en` & `ja` phrases).
5. Cross-lingual Japanese `voice_line` echo guard registration (`on_voice_line_emitted`) + Soniox hotwords.
"""

from __future__ import annotations

import asyncio
import json
import tomllib
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import (
    RuntimeConfigStore,
    normalize_locale_preference,
    resolve_os_locale_tag,
)
from app.prompts.kurisu import (
    build_bg_task_report_prompt,
    build_fast_condenser_prompt,
    build_fullscreen_confirm_llm_prompt,
    build_persona_replyer_prompt,
    build_proactive_screen_prompt,
    build_tool_planner_prompt,
    get_companion_accept_ja,
    get_companion_accept_reply,
    get_hibernate_goodbye_ja,
    get_hibernate_goodbye_reply,
    get_pomodoro_complete_ja,
    get_pomodoro_complete_reply,
    get_touch_reply_spec,
    get_welcome_back_ja,
    get_welcome_back_reply,
)
from app.prompts.persona_store import (
    DEFAULT_PERSONA_PATH,
    JAPANESE_VOICE_DUAL_TRACK_BLOCK,
    JAPANESE_VOICE_ENGLISH_SUB_BLOCK,
    JAPANESE_VOICE_SINGLE_TRACK_JA_BLOCK,
    PersonaStore,
)
from app.protocol import UserChatMessage, UserChatPayload
from app.router import MultiModelRouter
from app.router.providers import LLMProviderClient
from app.router.types import ChatMessage, CompletionResult, ProviderTarget, ToolDefinition
from app.server import create_app
from app.stt import KURISU_HOTWORDS, STTManager
from app.tts import TTSProvider, TTSResult, TTSService

CORE_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = CORE_ROOT.parents[1]
EXAMPLE_CONFIG = REPO_ROOT / "config" / "settings.example.toml"


def _make_config(tmp_path: Path, toml_override: str = "") -> RuntimeConfigStore:
    user_toml = tmp_path / "settings.toml"
    user_toml.write_text(toml_override, encoding="utf-8")
    return RuntimeConfigStore(example_path=EXAMPLE_CONFIG, user_path=user_toml)


def _make_persona_store(tmp_path: Path) -> PersonaStore:
    return PersonaStore(
        default_path=DEFAULT_PERSONA_PATH,
        custom_path=tmp_path / "persona.custom.json",
    )


class _ScriptedLLMProvider(LLMProviderClient):
    def __init__(self, stream_tokens: list[str], complete_text: str = "") -> None:
        self.stream_tokens = stream_tokens
        self.complete_text = complete_text
        self.seen_system_prompts: list[str] = []
        self.complete_calls: list[list[ChatMessage]] = []

    async def stream_text(
        self,
        target: ProviderTarget,
        messages: list[ChatMessage],
    ) -> AsyncIterator[str]:
        if messages and messages[0].role == "system":
            self.seen_system_prompts.append(messages[0].content)
        for tok in self.stream_tokens:
            yield tok

    async def complete(
        self,
        target: ProviderTarget,
        messages: list[ChatMessage],
        *,
        tools: list[ToolDefinition] | None = None,
    ) -> CompletionResult:
        self.complete_calls.append(messages)
        return CompletionResult(text=self.complete_text)


class _DummyVoiceTTSProvider(TTSProvider):
    name = "fish_audio"

    def __init__(self) -> None:
        self.synthesized_lines: list[str] = []

    async def synthesize(
        self,
        text: str,
        *,
        expression: str | None = None,
        envelope_hz: int = 30,
        timeout_sec: float = 4.0,
    ) -> TTSResult:
        self.synthesized_lines.append(text)
        return TTSResult(
            mode="voice",
            audio_b64="UklGRg==",
            audio_mime="audio/wav",
            mouth_envelope=[0.2, 0.5],
        )


def test_locale_resolution_and_rest_api_preserves_voice_language(tmp_path: Path) -> None:
    assert resolve_os_locale_tag("zh-CN") == "zh-CN"
    assert resolve_os_locale_tag("zh_TW") == "zh-CN"
    assert resolve_os_locale_tag("ja-JP") == "ja"
    assert resolve_os_locale_tag("en-US") == "en"
    assert resolve_os_locale_tag("de-DE") == "en"
    assert resolve_os_locale_tag("fr_FR") == "en"

    assert normalize_locale_preference("auto") == "auto"
    assert normalize_locale_preference("zh_CN") == "zh-CN"
    assert normalize_locale_preference("ja-JP") == "ja"
    assert normalize_locale_preference("en-GB") == "en"
    with pytest.raises(ValueError):
        normalize_locale_preference("klingon")

    cfg = _make_config(
        tmp_path,
        '[app]\nlocale = "en"\n\n[tts]\nvoice_language = "ja"\n',
    )
    persona = _make_persona_store(tmp_path)
    app = create_app(cfg, persona_store=persona, start_perception_loops=False)

    with TestClient(app) as client:
        # Startup synced builtin preset to English without creating custom file.
        health = client.get("/health").json()
        assert health["locale"] == "en"

        g0 = client.get("/api/settings/locale")
        assert g0.status_code == 200
        assert g0.json() == {
            "ok": True,
            "preference": "en",
            "locale": "en",
            "active_preset_id": "kurisu_amadeus_en",
        }

        # Switch to Japanese via `locale` alias key
        p_ja = client.post(
            "/api/settings/locale",
            json={"locale": "ja", "sync_builtin_persona": True},
        )
        assert p_ja.status_code == 200
        assert p_ja.json() == {
            "ok": True,
            "preference": "ja",
            "locale": "ja",
            "active_preset_id": "kurisu_amadeus_ja",
        }

        # Confirm voice_language was NEVER modified!
        parsed = tomllib.loads(cfg.user_path.read_text(encoding="utf-8"))
        assert parsed["app"]["locale"] == "ja"
        assert parsed["tts"]["voice_language"] == "ja"

        # Invalid preference -> 422
        bad = client.post("/api/settings/locale", json={"preference": "xx-YY"})
        assert bad.status_code == 422
        assert bad.json()["ok"] is False


def test_six_builtin_presets_family_sync_and_custom_preservation(tmp_path: Path) -> None:
    persona = _make_persona_store(tmp_path)
    view = persona.get_view()
    ids = {p["id"] for p in view["presets"]}
    assert ids == {
        "kurisu_amadeus_default",
        "kurisu_midnight_lab",
        "kurisu_amadeus_en",
        "kurisu_midnight_lab_en",
        "kurisu_amadeus_ja",
        "kurisu_midnight_lab_ja",
    }
    by_id = {p["id"]: p for p in view["presets"]}
    assert by_id["kurisu_amadeus_en"]["locale"] == "en"
    assert by_id["kurisu_midnight_lab_en"]["locale"] == "en"
    assert by_id["kurisu_amadeus_ja"]["locale"] == "ja"
    assert by_id["kurisu_midnight_lab_ja"]["locale"] == "ja"

    # Family sync: midnight_lab -> en -> ja -> zh-CN
    persona.apply_mutation({"action": "select_preset", "preset_id": "kurisu_midnight_lab"})
    assert persona.sync_builtin_for_locale("en") == "kurisu_midnight_lab_en"
    assert persona.sync_builtin_for_locale("ja") == "kurisu_midnight_lab_ja"
    assert persona.sync_builtin_for_locale("zh-CN") == "kurisu_midnight_lab"

    # Custom user preset (builtin=False) must NOT be overwritten on locale switch!
    persona.apply_mutation(
        {
            "action": "save_preset",
            "preset": {
                "id": "my_custom_kurisu",
                "name": "My Custom Kurisu",
                "locale": "en",
                "character_name": "Kurisu",
                "identity_setting": "Custom lab persona",
            },
        }
    )
    assert persona.sync_builtin_for_locale("ja") == "my_custom_kurisu"
    assert persona.active_preset().id == "my_custom_kurisu"


def test_en_dual_track_fallback_and_ja_single_track_backfill(tmp_path: Path) -> None:
    # 1) Prompt selection sanity checks across all 3 locales
    persona = _make_persona_store(tmp_path)
    p_zh = build_persona_replyer_prompt(persona_store=persona, japanese_voice=True, locale="zh-CN")
    assert JAPANESE_VOICE_DUAL_TRACK_BLOCK in p_zh

    persona.sync_builtin_for_locale("en")
    p_en = build_persona_replyer_prompt(persona_store=persona, japanese_voice=True, locale="en")
    assert JAPANESE_VOICE_ENGLISH_SUB_BLOCK in p_en
    assert "[Live2D Expression & Motion Protocol" in p_en

    persona.sync_builtin_for_locale("ja")
    p_ja = build_persona_replyer_prompt(persona_store=persona, japanese_voice=True, locale="ja")
    assert JAPANESE_VOICE_SINGLE_TRACK_JA_BLOCK in p_ja
    assert JAPANESE_VOICE_DUAL_TRACK_BLOCK not in p_ja
    assert JAPANESE_VOICE_ENGLISH_SUB_BLOCK not in p_ja

    # Confirm other prompt builders accept locale cleanly
    assert "condenser" in build_fast_condenser_prompt(300, locale="en").lower()
    assert "要約" in build_fast_condenser_prompt(300, locale="ja")
    assert "task planner" in build_tool_planner_prompt(locale="en").lower()
    assert "タスクプランナー" in build_tool_planner_prompt(locale="ja")
    assert "Background Task Completed" in build_bg_task_report_prompt("Paper", persona_store=persona, locale="en")
    assert "バックグラウンド作業完了報告" in build_bg_task_report_prompt("論文", persona_store=persona, locale="ja")
    assert "Fullscreen" in build_fullscreen_confirm_llm_prompt("CS2", persona_store=persona, locale="en")
    assert "フルスクリーン" in build_fullscreen_confirm_llm_prompt("CS2", persona_store=persona, locale="ja")
    assert "Proactive Screen Timeline" in build_proactive_screen_prompt(locale="en")
    assert "能動観察タイムライン" in build_proactive_screen_prompt(locale="ja")

    # Fixed replies: bubbles adapt to locale, *_ja stays constant Japanese
    assert "Welcome back" in get_welcome_back_reply("CS2", locale="en")
    assert "おかえり" in get_welcome_back_reply("CS2", locale="ja")
    assert "おかえり" in get_welcome_back_ja()
    assert "Time's up" in get_pomodoro_complete_reply("Focus", 1500, locale="en")
    assert "時間よ" in get_pomodoro_complete_reply("集中", 1500, locale="ja")
    assert "時間よ" in get_pomodoro_complete_ja()
    assert "corner" in get_companion_accept_reply("CS2", locale="en")
    assert "step aside" in get_hibernate_goodbye_reply("CS2", locale="en")
    assert "まあいいわ" in get_companion_accept_ja()
    assert "了解" in get_hibernate_goodbye_ja()
    assert get_touch_reply_spec("head_pat", locale="en")[2].startswith("...Hmph")
    assert "撫でないで" in get_touch_reply_spec("head_pat", locale="ja")[2]

    # 2) Runtime `en` + `voice_language=ja`: LLM omits `[ja:...]` -> triggers fallback JA translation!
    #    Wait: pure ASCII English is currently allowed by `_is_valid_japanese_voice_line` directly,
    #    while Japanese `[ja:...]` paired with English subtitle sends the JA line to TTS AND echo guard.
    cfg_en = _make_config(
        tmp_path,
        """
[app]
locale = "en"
[models.primary]
kind = "openai_compatible"
base_url = "https://mock.local/v1"
api_key = "test-key"
model = "mock-model"
[tts]
mode = "fish_audio"
voice_language = "ja"
""",
    )
    persona_en = _make_persona_store(tmp_path)
    persona_en.sync_builtin_for_locale("en")
    fake_llm_en = _ScriptedLLMProvider(
        stream_tokens=["[exp:flustered][motion:shy][ja:ちょっと、勝手に呼ばないでよ！]Hey, stop calling me that!"]
    )
    dummy_tts_en = _DummyVoiceTTSProvider()
    tts_svc_en = TTSService(cfg_en, providers={"fish_audio": dummy_tts_en})
    router_en = MultiModelRouter(
        cfg_en,
        providers={"openai_compatible": fake_llm_en},
        persona_store=persona_en,
        tts_service=tts_svc_en,
    )
    echo_records: list[tuple[str, str | None, str]] = []
    router_en.on_voice_line_emitted = lambda txt, ja, uid: echo_records.append((txt, ja, uid))

    async def _run_en() -> list[Any]:
        msg = UserChatMessage(id="u1", ts=1.0, payload=UserChatPayload(text="Yo Christina"))
        return [ev async for ev in router_en.stream_chat_events(msg)]

    evs_en = asyncio.run(_run_en())
    perfs_en = [e for e in evs_en if e.type == "assistant.perform"]
    assert perfs_en[0].payload.text_chunk == "Hey, stop calling me that!"
    assert dummy_tts_en.synthesized_lines == ["ちょっと、勝手に呼ばないでよ！"]
    assert echo_records and echo_records[0][1] == "ちょっと、勝手に呼ばないでよ！"

    # 2b) Runtime `en` + `voice_language=ja` when LLM OMITS `[ja:...]` -> auto-translates English to Japanese!
    fake_llm_en_omit = _ScriptedLLMProvider(
        stream_tokens=["[exp:calm][motion:nod]Hold on, let me check that timeout first."],
        complete_text="ちょっと待って、まずそのタイムアウトを確認するわ。",
    )
    dummy_tts_en_omit = _DummyVoiceTTSProvider()
    router_en_omit = MultiModelRouter(
        cfg_en,
        providers={"openai_compatible": fake_llm_en_omit},
        persona_store=persona_en,
        tts_service=TTSService(cfg_en, providers={"fish_audio": dummy_tts_en_omit}),
    )

    async def _run_en_omit() -> list[Any]:
        msg = UserChatMessage(id="u1b", ts=1.5, payload=UserChatPayload(text="Check this error"))
        return [ev async for ev in router_en_omit.stream_chat_events(msg)]

    evs_en_omit = asyncio.run(_run_en_omit())
    perfs_en_omit = [e for e in evs_en_omit if e.type == "assistant.perform"]
    assert perfs_en_omit[0].payload.text_chunk == "Hold on, let me check that timeout first."
    assert dummy_tts_en_omit.synthesized_lines == ["ちょっと待って、まずそのタイムアウトを確認するわ。"]
    assert len(fake_llm_en_omit.complete_calls) == 1

    # 3) Runtime `ja` + `voice_language=ja`: if LLM habitually outputs `[ja:日本語]` with empty outer text,
    #    backfill `text_chunk = spoken_text` so NO blank bubble is ever emitted!
    cfg_ja = _make_config(
        tmp_path,
        """
[app]
locale = "ja"
[models.primary]
kind = "openai_compatible"
base_url = "https://mock.local/v1"
api_key = "test-key"
model = "mock-model"
[tts]
mode = "fish_audio"
voice_language = "ja"
""",
    )
    persona_ja = _make_persona_store(tmp_path)
    persona_ja.sync_builtin_for_locale("ja")
    fake_llm_ja = _ScriptedLLMProvider(
        stream_tokens=["[exp:calm][motion:nod][ja:わかったわ、今すぐ確認するから。]"]
    )
    dummy_tts_ja = _DummyVoiceTTSProvider()
    tts_svc_ja = TTSService(cfg_ja, providers={"fish_audio": dummy_tts_ja})
    router_ja = MultiModelRouter(
        cfg_ja,
        providers={"openai_compatible": fake_llm_ja},
        persona_store=persona_ja,
        tts_service=tts_svc_ja,
    )

    async def _run_ja() -> list[Any]:
        msg = UserChatMessage(id="u2", ts=2.0, payload=UserChatPayload(text="確認して"))
        return [ev async for ev in router_ja.stream_chat_events(msg)]

    evs_ja = asyncio.run(_run_ja())
    perfs_ja = [e for e in evs_ja if e.type == "assistant.perform"]
    assert any(p.payload.text_chunk == "わかったわ、今すぐ確認するから。" for p in perfs_ja)
    assert JAPANESE_VOICE_SINGLE_TRACK_JA_BLOCK in fake_llm_ja.seen_system_prompts[0]
    assert dummy_tts_ja.synthesized_lines == ["わかったわ、今すぐ確認するから。"]


def test_trilingual_tool_intent_regex_and_echo_guard_cross_lingual(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path, '[app]\nlocale = "en"\n')
    router = MultiModelRouter(cfg)

    # English tool triggers
    for phrase in (
        "Set a 25 minute pomodoro timer",
        "Check my todo list",
        "What time is it right now?",
        "Search quantum decoherence papers",
        "Please read this file and summarize it",
        "What is in my clipboard?",
        "Check CPU and memory usage",
        "Save a lab note about Steins Gate",
        "Organize my Downloads folder",
    ):
        assert router.needs_tool_planner(phrase) is True, f"Should trigger Slot D: {phrase!r}"

    # Japanese tool triggers
    for phrase in (
        "ポモドーロタイマーをセットして",
        "今日のやることリストを見せて",
        "今何時？",
        "量子もつれを検索して調べて",
        "この資料を要約して読んで",
        "クリップボードの内容を見て",
        "メモリ使用率と空き容量を確認",
        "実験ノートにメモを残して",
        "ダウンロードをフォルダ整理して",
    ):
        assert router.needs_tool_planner(phrase) is True, f"Should trigger Slot D: {phrase!r}"

    # Casual chat stays on fast Slot C
    assert router.needs_tool_planner("Good morning Kurisu, how are you feeling today?") is False
    assert router.needs_tool_planner("おはよう紅莉栖、今日の調子はどう？") is False

    # Soniox/Bailian multilingual hotwords include EN/JA/ZH character terms
    for term in ("Makise Kurisu", "Christina", "Amadeus", "Dr Pepper", "牧瀬紅莉栖", "クリスティーナ", "アマデウス"):
        assert term in KURISU_HOTWORDS

    # Cross-lingual echo guard: English UI bubble + Japanese spoken voice line filters speaker leak!
    stt_mgr = STTManager(cfg)
    stt_mgr.echo_guard.record_assistant_line(
        "Hey, stop calling me Christina!",
        spoken_text="ちょっと、勝手にクリスティーナって呼ばないでよ！",
        utterance_id="utt-en-1",
    )
    stt_mgr.echo_guard.update_playback_state(playing=True)
    assert stt_mgr.echo_guard.should_drop_as_echo("ちょっと勝手にクリスティーナって呼ばないでよ", mode="auto") is True
    assert stt_mgr.echo_guard.should_drop_as_echo("What is the weather in Akihabara tomorrow?", mode="auto") is False
