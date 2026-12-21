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
    expected_ids = {
        "kurisu_amadeus_default",
        "kurisu_amadeus_en",
        "kurisu_amadeus_ja",
        "kurisu_amadeus_ghost",
        "kurisu_amadeus_ghost_en",
        "kurisu_amadeus_ghost_ja",
        "kurisu_midnight_lab",
        "kurisu_midnight_lab_en",
        "kurisu_midnight_lab_ja",
        "kurisu_labmem_004",
        "kurisu_labmem_004_en",
        "kurisu_labmem_004_ja",
        "kurisu_at_channel",
        "kurisu_at_channel_en",
        "kurisu_at_channel_ja",
        "kurisu_steins_gate",
        "kurisu_steins_gate_en",
        "kurisu_steins_gate_ja",
        "kurisu_victor_senpai",
        "kurisu_victor_senpai_en",
        "kurisu_victor_senpai_ja",
        "kurisu_alpha_0571024",
        "kurisu_alpha_0571024_en",
        "kurisu_alpha_0571024_ja",
    }
    assert ids == expected_ids
    by_id = {p["id"]: p for p in view["presets"]}
    assert by_id["kurisu_amadeus_en"]["locale"] == "en"
    assert by_id["kurisu_midnight_lab_en"]["locale"] == "en"
    assert by_id["kurisu_amadeus_ja"]["locale"] == "ja"
    assert by_id["kurisu_midnight_lab_ja"]["locale"] == "ja"
    assert by_id["kurisu_amadeus_ghost"]["worldline_code"] == "0.337199"
    assert by_id["kurisu_steins_gate"]["worldline_code"] == "1.048596"
    assert by_id["kurisu_alpha_0571024"]["worldline_code"] == "0.571024"

    # Family sync across all 8 worldlines: zh-CN -> en -> ja -> zh-CN
    for zh_id, en_id, ja_id in (
        ("kurisu_amadeus_default", "kurisu_amadeus_en", "kurisu_amadeus_ja"),
        ("kurisu_amadeus_ghost", "kurisu_amadeus_ghost_en", "kurisu_amadeus_ghost_ja"),
        ("kurisu_midnight_lab", "kurisu_midnight_lab_en", "kurisu_midnight_lab_ja"),
        ("kurisu_labmem_004", "kurisu_labmem_004_en", "kurisu_labmem_004_ja"),
        ("kurisu_at_channel", "kurisu_at_channel_en", "kurisu_at_channel_ja"),
        ("kurisu_steins_gate", "kurisu_steins_gate_en", "kurisu_steins_gate_ja"),
        ("kurisu_victor_senpai", "kurisu_victor_senpai_en", "kurisu_victor_senpai_ja"),
        ("kurisu_alpha_0571024", "kurisu_alpha_0571024_en", "kurisu_alpha_0571024_ja"),
    ):
        persona.apply_mutation({"action": "select_preset", "preset_id": zh_id})
        assert persona.sync_builtin_for_locale("en") == en_id
        assert persona.sync_builtin_for_locale("ja") == ja_id
        assert persona.sync_builtin_for_locale("zh-CN") == zh_id

    # Legacy untouched v2.0.0 auto-dumped Amadeus snapshot upgrades cleanly to Initial Terminal
    legacy_custom = tmp_path / "legacy_persona.custom.json"
    legacy_custom.write_text(
        json.dumps(
            {
                "active_preset_id": "kurisu_amadeus_default",
                "presets": [
                    {
                        "id": "kurisu_amadeus_default",
                        "name": "牧濑红莉栖 · Amadeus（官方精调）",
                        "builtin": True,
                        "locale": "zh-CN",
                        "identity_setting": "旧版快照",
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    upgraded_store = PersonaStore(default_path=DEFAULT_PERSONA_PATH, custom_path=legacy_custom)
    assert upgraded_store.active_preset().name == "牧濑红莉栖 · Amadeus（初始终端）"
    assert upgraded_store.active_preset().worldline_code == "0.337187"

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


def test_dual_track_double_punctuation_and_overflow_never_repeat_tts(tmp_path: Path) -> None:
    """End-to-end router regression for the `哈……？！没给你看过不是理所当然的吗，笨蛋！` double-TTS bug."""
    cfg_zh = _make_config(
        tmp_path,
        """
[app]
locale = "zh-CN"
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
    persona_zh = _make_persona_store(tmp_path)

    # 1) Character-by-character SSE streaming of the exact screenshot reply:
    #    must synthesize each Japanese line ONCE and trigger ZERO fallback `fast_gate` translations!
    full_reply = (
        "[exp:flustered][ja:はあ……？！見せたことないなんて当たり前でしょ、バカ！]"
        "哈……？！没给你看过不是理所当然的吗，笨蛋！"
        "[ja:昔の写真を掘り返せばあるかもしれないけど……絶対に見せないんだから！]"
        "就算去翻以前的照片大概会有……但也绝对不会拿给你看的啦！"
    )
    fake_llm = _ScriptedLLMProvider(
        stream_tokens=list(full_reply),
        complete_text="見せたことないなんて普通でしょ？バカ！",
    )
    dummy_tts = _DummyVoiceTTSProvider()
    router = MultiModelRouter(
        cfg_zh,
        providers={"openai_compatible": fake_llm},
        persona_store=persona_zh,
        tts_service=TTSService(cfg_zh, providers={"fish_audio": dummy_tts}),
    )

    async def _run_char_stream() -> list[Any]:
        msg = UserChatMessage(id="u-dup-1", ts=3.0, payload=UserChatPayload(text="给我看看以前的照片"))
        return [ev async for ev in router.stream_chat_events(msg)]

    evs = asyncio.run(_run_char_stream())
    perfs = [e for e in evs if e.type == "assistant.perform"]
    assert "".join(p.payload.text_chunk for p in perfs) == (
        "哈……？！没给你看过不是理所当然的吗，笨蛋！就算去翻以前的照片大概会有……但也绝对不会拿给你看的啦！"
    )
    assert len(fake_llm.complete_calls) == 0
    assert dummy_tts.synthesized_lines == [
        "はあ……？！",
        "見せたことないなんて当たり前でしょ、バカ！",
        "昔の写真を掘り返せばあるかもしれないけど……絶対に見せないんだから！",
    ]

    # 2a) Chunker-level merge: multi-clause single `[ja:...]` (`ja_units >= 1.8 * sub_units`) merges both
    #     Chinese clauses into one 1-to-1 voiced chunk with ZERO fallback LLM calls.
    fake_llm_merged = _ScriptedLLMProvider(
        stream_tokens=[
            "[ja:そんな昔のアルバムなんてとっくに押し入れの奥よ、見せたことないなんて当たり前でしょ、バカ！]"
            "那种以前的老相册早就塞进壁橱最里面了。",
            "没给你看过不是理所当然的吗，笨蛋！",
        ],
        complete_text="見せたことないなんて普通でしょ？バカ！",
    )
    dummy_tts_merged = _DummyVoiceTTSProvider()
    router_merged = MultiModelRouter(
        cfg_zh,
        providers={"openai_compatible": fake_llm_merged},
        persona_store=persona_zh,
        tts_service=TTSService(cfg_zh, providers={"fish_audio": dummy_tts_merged}),
    )

    async def _run_merged() -> list[Any]:
        msg = UserChatMessage(id="u-dup-2a", ts=4.0, payload=UserChatPayload(text="真没看过吗"))
        return [ev async for ev in router_merged.stream_chat_events(msg)]

    evs_mg = asyncio.run(_run_merged())
    perfs_mg = [e for e in evs_mg if e.type == "assistant.perform" and e.payload.text_chunk]
    assert [p.payload.text_chunk for p in perfs_mg] == [
        "那种以前的老相册早就塞进壁橱最里面了。没给你看过不是理所当然的吗，笨蛋！"
    ]
    assert len(fake_llm_merged.complete_calls) == 0
    assert dummy_tts_merged.synthesized_lines == [
        "そんな昔のアルバムなんてとっくに押し入れの奥よ、見せたことないなんて当たり前でしょ、バカ！"
    ]

    # 2b) Defense-in-depth in orchestrator: when a long first sentence flushes immediately for low latency
    #     (`sub_units + 6 <= ja_units < 1.8 * sub_units`) and the 2nd sentence lacks `[ja:...]`, orchestrator
    #     detects that the paraphrased fallback translation was already spoken and skips duplicate TTS.
    fake_llm_overflow = _ScriptedLLMProvider(
        stream_tokens=[
            "[ja:昔のアルバムなら奥へしまったし見せたことないなんて当たり前でしょバカ！]"
            "那种以前拍下来的老相册我早就已经全部锁进壁橱最里面去了。",
            "没给你看过不是理所当然的吗，笨蛋！",
        ],
        complete_text="見せたことないなんて普通でしょ？バカ！",
    )
    dummy_tts_overflow = _DummyVoiceTTSProvider()
    router_overflow = MultiModelRouter(
        cfg_zh,
        providers={"openai_compatible": fake_llm_overflow},
        persona_store=persona_zh,
        tts_service=TTSService(cfg_zh, providers={"fish_audio": dummy_tts_overflow}),
    )

    async def _run_overflow() -> list[Any]:
        msg = UserChatMessage(id="u-dup-2b", ts=4.5, payload=UserChatPayload(text="真没看过吗"))
        return [ev async for ev in router_overflow.stream_chat_events(msg)]

    evs_ov = asyncio.run(_run_overflow())
    perfs_ov = [e for e in evs_ov if e.type == "assistant.perform" and e.payload.text_chunk]
    assert [p.payload.text_chunk for p in perfs_ov] == [
        "那种以前拍下来的老相册我早就已经全部锁进壁橱最里面去了。",
        "没给你看过不是理所当然的吗，笨蛋！",
    ]
    assert dummy_tts_overflow.synthesized_lines == [
        "昔のアルバムなら奥へしまったし見せたことないなんて当たり前でしょバカ！"
    ]

    # 3) Explicit intentional emphasis (`[ja:ダメ。]不行。[ja:絶対にダメ！]绝对不行！`) still speaks BOTH!
    fake_llm_emph = _ScriptedLLMProvider(
        stream_tokens=["[ja:ダメ。]不行。[ja:絶対にダメ！]绝对不行！"]
    )
    dummy_tts_emph = _DummyVoiceTTSProvider()
    router_emph = MultiModelRouter(
        cfg_zh,
        providers={"openai_compatible": fake_llm_emph},
        persona_store=persona_zh,
        tts_service=TTSService(cfg_zh, providers={"fish_audio": dummy_tts_emph}),
    )

    async def _run_emph() -> list[Any]:
        msg = UserChatMessage(id="u-dup-3", ts=5.0, payload=UserChatPayload(text="求你了"))
        return [ev async for ev in router_emph.stream_chat_events(msg)]

    asyncio.run(_run_emph())
    assert dummy_tts_emph.synthesized_lines == ["ダメ。", "絶対にダメ！"]


def test_worldline_switch_flushes_short_term_inertia_announces_ja_and_tailors_touch(tmp_path: Path) -> None:
    cfg = _make_config(
        tmp_path,
        """
[app]
locale = "zh-CN"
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
    persona = _make_persona_store(tmp_path)
    dummy_tts = _DummyVoiceTTSProvider()
    tts_svc = TTSService(cfg, providers={"fish_audio": dummy_tts})
    app = create_app(cfg, persona_store=persona, tts_service=tts_svc, start_perception_loops=False)

    with TestClient(app) as client:
        # Seed old short-term RAM history to verify anti-bleed flush on worldline switch
        app.state.router.record_proactive_turn("旧提问", "旧世界线台词")
        assert len(app.state.router._history) == 1

        with client.websocket_connect("/ws") as ws:
            _init_state = ws.receive_json()
            _init_fps = ws.receive_json()

            # 1) Touch reaction in initial Amadeus terminal
            ws.send_json({"type": "user.touch", "payload": {"area": "head_pat"}})
            t1 = ws.receive_json()
            assert t1["type"] == "assistant.perform"
            assert "虚拟终端" in t1["payload"]["text_chunk"]
            assert t1["payload"]["mode"] == "voice"

            # 2) Switch worldline to Amadeus Digital Ghost -> clears old short-term history & broadcasts arrival!
            resp = client.post(
                "/api/settings/persona",
                json={"action": "select_preset", "preset_id": "kurisu_amadeus_ghost", "announce": True},
            )
            assert resp.status_code == 200
            rjson = resp.json()
            assert rjson["ok"] is True
            assert rjson["active_preset_id"] == "kurisu_amadeus_ghost"
            assert rjson["worldline_switched"] is True
            assert rjson["short_term_cleared"] == 1

            st_speak = ws.receive_json()
            perf_arrive = ws.receive_json()
            st_idle = ws.receive_json()
            assert st_speak["type"] == "assistant.state" and st_speak["payload"]["status"] == "speaking"
            assert perf_arrive["type"] == "assistant.perform"
            assert "【世界线 0.337199】" in perf_arrive["payload"]["text_chunk"]
            assert "电子幽灵" in perf_arrive["payload"]["text_chunk"]
            assert perf_arrive["payload"]["expression"] == "soft"
            assert perf_arrive["payload"]["motion"] == "Lean"
            assert perf_arrive["payload"]["mode"] == "voice"
            # Spoken Japanese line must NOT recite "[0.337199]" prefix!
            assert "電子幽霊" in dummy_tts.synthesized_lines[-1]
            assert "0.337199" not in dummy_tts.synthesized_lines[-1]
            assert st_idle["type"] == "assistant.state" and st_idle["payload"]["status"] == "idle"

            # Old turn was wiped and replaced purely by the new worldline arrival anchor
            assert len(app.state.router._history) == 1
            assert "旧世界线台词" not in app.state.router._history[0].assistant

            # 3) Touch reaction now reflects Amadeus Digital Ghost rivalry with original!
            ws.send_json({"type": "user.touch", "payload": {"area": "head_pat"}})
            t2 = ws.receive_json()
            assert t2["type"] == "assistant.perform"
            assert "本尊" in t2["payload"]["text_chunk"]
            assert t2["payload"]["motion"] == "shy"
