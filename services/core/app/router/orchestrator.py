"""5-slot multi-model collaborative router implementing DESIGN.md §2.2 & §2.3."""

from __future__ import annotations

import asyncio
import logging
import re
import time
import uuid
from collections import Counter, deque
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from typing import Any

from app.config import RuntimeConfigStore
from app.prompts.kurisu import (
    build_bg_task_report_prompt,
    build_confirm_prompt_text,
    build_fast_condenser_prompt,
    build_fullscreen_confirm_llm_prompt,
    build_persona_replyer_prompt,
    build_proactive_screen_prompt,
    build_tool_planner_prompt,
    build_visual_mind_prompt,
    get_all_slots_failed_reply,
    get_missing_key_reply,
)
from app.prompts.persona_store import DEFAULT_PERSONA_STORE, PersonaStore
from app.protocol import (
    AssistantPerformMessage,
    AssistantPerformPayload,
    AssistantStateMessage,
    AssistantStatePayload,
    OutboundMessage,
    UserChatAttachment,
    UserChatMessage,
)
from app.router.providers import (
    GeminiProvider,
    LLMProviderClient,
    OpenAICompatibleProvider,
)
from app.router.tag_parser import StreamingBubbleChunker, speakable_unit_count
from app.router.tools import ToolRegistry, build_default_tool_registry
from app.router.types import (
    ChatMessage,
    CompletionResult,
    ImagePart,
    MemoryContextProvider,
    NullMemoryContextProvider,
    ProviderTarget,
)
from app.tts import TTSService
from app.tts.providers import clean_spoken_text

logger = logging.getLogger("kurisu04.router")

_DATA_URI_RE = re.compile(r"^data:(?P<mime>image/[a-zA-Z0-9.+-]+);base64,(?P<data>.+)$", re.DOTALL)

# Lightweight intent cues to avoid waking heavy Slot D on ordinary daily chat (~70%).
_TOOL_INTENT_RE = re.compile(
    r"(几点|什么时间|现在时间|今天几号|星期几|日期|运行状态|当前状态|"
    r"多少\s*fps|当前帧率|tts\s*模式|主动看屏开关|"
    r"待办|代办|清单|备忘|todo|记一下|记一条|加一条|添加.*任务|完成.*任务|删.*任务|"
    r"番茄钟|倒计时|定时器|定时|计时|计个时|闹钟|"
    r"(?:\d+|半|一|二|两|三|四|五|六|七|八|九|十|十五|二十|二十五|三十|四十|四十五|五十|六十)\s*(?:秒|分钟?|小时|钟头)后?|"
    r"半小时|一刻钟|到点|时间到了|"
    r"提醒我|叫我|喊我|催我|叫醒我|取消提醒|取消定时|取消番茄钟|取消闹钟|停掉计时|"
    r"还剩多久|还剩几分钟|剩多少时间|还有多久|"
    r"搜索|搜一下|查一下|查资料|联网|调研|网页|链接|https?://|速读|pdf|readme|"
    r"(?:读|看|总结|分析|提取|浏览)[^。！？\n]{0,24}(?:文档|文件|\.md|\.txt|\.pdf|\.json|\.log|\.csv)|"
    r"[a-zA-Z]:[\\/][^\s\"'<>|]+|"
    r"系统状态|cpu|内存|显存|gpu|磁盘|剪贴板|"
    r"实验笔记|保存笔记|写笔记|记笔记|存笔记|文件名(?:叫|为|是)?|落盘|存成文件|保存到本地|"
    r"(?:写|记|存|保存|生成|导出|建)[^。！？\n]{0,28}(?:笔记|简报|markdown|\.md)|"
    r"(?:笔记|简报)[^。！？\n]{0,20}(?:保存|存下|写入|落盘|导出)|"
    r"(?:整理|归档|分类)[^。！？\n]{0,24}(?:文件|目录|文件夹|桌面|下载)|归档|"
    # English intent triggers
    r"\bpomodoro\b|\btimer\b|\bcountdown\b|\bremind(?:er|\s+me)?\b|\btodo\b|\btask\s+list\b|"
    r"\bwhat\s+time\b|\bcurrent\s+time\b|\bsearch\b|\blook\s+up\b|\bsummarize\b|\bfast\s+read\b|"
    r"\bread\s+(?:this\s+|the\s+|my\s+)?(?:file|doc|document|pdf|readme)\b|\bclipboard\b|"
    r"\bram\b|\bmemory\s+usage\b|\bdisk\b|\bsystem\s+status\b|\blab\s+note\b|"
    r"\b(?:write|save|create)\b[^.!?\n]{0,24}\bnote\b|"
    r"\b(?:organize|sort)\b[^.!?\n]{0,24}\b(?:folder|directory|files)\b|"
    # Japanese intent triggers
    r"ポモドーロ|タイマー|アラーム|リマインド|タスク|やること|何時|今何時|"
    r"検索|調べて|要約|読んで|クリップボード|システム状態|メモリ使用率|空き容量|"
    r"ノート|メモ|実験ノート|フォルダ整理|ディレクトリ整理)",
    re.IGNORECASE,
)


def _ja_kanji_kana_chars(text: str) -> str:
    return "".join(
        ch
        for ch in clean_spoken_text(text)
        if ("\u3041" <= ch <= "\u3096")
        or ("\u30a1" <= ch <= "\u30fa")
        or ("\u4e00" <= ch <= "\u9fff")
    )


def _is_duplicate_fallback_ja(candidate_ja: str, prior_explicit_ja: str) -> bool:
    """Detect when a missing-tag fallback JA translation was already spoken in `prior_explicit_ja`."""
    cand = _ja_kanji_kana_chars(candidate_ja)
    prior = _ja_kanji_kana_chars(prior_explicit_ja)
    if len(cand) < 4 or len(prior) < 6:
        return False
    window_len = min(len(prior), max(len(cand) + 6, int(len(cand) * 1.4)))
    prior_tail = prior[-window_len:]
    if cand in prior_tail or prior_tail in cand:
        return True
    cand_bigrams = {cand[i : i + 2] for i in range(len(cand) - 1)}
    tail_bigrams = {prior_tail[i : i + 2] for i in range(len(prior_tail) - 1)}
    if cand_bigrams and (len(cand_bigrams & tail_bigrams) / len(cand_bigrams)) >= 0.42:
        return True
    c_cnt = Counter(cand)
    t_cnt = Counter(prior_tail)
    shared_chars = sum(min(cnt, t_cnt[ch]) for ch, cnt in c_cnt.items())
    return (shared_chars / len(cand)) >= 0.72


def _is_valid_japanese_voice_line(text: str, *, allow_ascii_only: bool = True) -> bool:
    """Hard gatekeeper for `voice_language == 'ja'`: blocks Chinese (and untagged EN) from leaking into TTS!

    - Excludes U+30FB (`・` middle dot often used in Chinese lists/titles) from kana detection.
    - When `allow_ascii_only=True` (explicit `[ja:...]` tag), short Latin phrases like 'El Psy Kongroo' pass.
    - When `allow_ascii_only=False` (untagged fallback `text_chunk` on `en` locale), real kana is REQUIRED
      so omitted `[ja:...]` English lines trigger `_translate_line_to_kurisu_ja`.
    """
    cleaned = clean_spoken_text(text)
    if not cleaned:
        return False
    has_real_kana = any(
        ("\u3041" <= ch <= "\u3096") or ("\u30a1" <= ch <= "\u30fa")
        for ch in cleaned
    )
    if has_real_kana:
        return True
    if not allow_ascii_only:
        return False
    has_cjk = any("\u4e00" <= ch <= "\u9fff" for ch in cleaned)
    return not has_cjk


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _now() -> float:
    return round(time.time(), 3)


def _extract_attachments(
    attachments: list[UserChatAttachment] | None,
) -> tuple[list[ImagePart], list[str]]:
    """Split WS `user.chat.attachments` into inline image parts and plain text excerpts."""
    images: list[ImagePart] = []
    texts: list[str] = []
    if not attachments:
        return images, texts

    for att in attachments:
        raw_data = att.data.strip()
        mime = (att.mime_type or "").strip().lower()
        match = _DATA_URI_RE.match(raw_data)
        if match:
            images.append(ImagePart(mime_type=match.group("mime"), data_b64=match.group("data")))
            continue

        if att.type == "screenshot" or mime.startswith("image/"):
            images.append(
                ImagePart(
                    mime_type=mime if mime.startswith("image/") else "image/png",
                    data_b64=raw_data,
                )
            )
            continue

        label = f"[{att.type}{f': {att.name}' if att.name else ''}]"
        texts.append(f"{label}\n{raw_data}")
    return images, texts


@dataclass
class RouteResult:
    channel: str  # "fast_chat" | "visual_direct" | "agent_loop" | "condense" | "missing_key" | "error"
    slot_used: str
    provider: str = ""
    model: str = ""
    first_token_ms: float | None = None
    total_ms: float = 0.0
    condensed: bool = False
    tool_rounds: int = 0
    fallbacks_used: int = 0
    final_text: str = ""


@dataclass
class ProactiveReply:
    text: str = ""
    spoken_text: str | None = None
    expression: str | None = None
    motion: str | None = None
    silent: bool = False


@dataclass
class _TurnRecord:
    user: str
    assistant: str


class MultiModelRouter:
    """Routes `user.chat` across 3 realtime channels and 5 configured role slots."""

    def __init__(
        self,
        config: RuntimeConfigStore,
        *,
        providers: dict[str, LLMProviderClient] | None = None,
        memory_provider: MemoryContextProvider | None = None,
        tool_registry: ToolRegistry | None = None,
        persona_store: PersonaStore | None = None,
        tts_service: TTSService | None = None,
        history_turns: int = 8,
    ) -> None:
        self.config = config
        self._providers: dict[str, LLMProviderClient] = providers or {
            "openai_compatible": OpenAICompatibleProvider(),
            "gemini": GeminiProvider(),
        }
        self.memory_provider: MemoryContextProvider = memory_provider or NullMemoryContextProvider()
        self.tool_registry: ToolRegistry = tool_registry or build_default_tool_registry(config)
        self.persona_store: PersonaStore = persona_store or DEFAULT_PERSONA_STORE
        self.tts_service: TTSService = tts_service or TTSService(config)
        self._history: deque[_TurnRecord] = deque(maxlen=history_turns)
        self.last_route: RouteResult | None = None
        self._dynamic_tool_keywords_fn: Callable[[], list[str]] | None = None
        self.on_voice_line_emitted: Callable[[str, str | None, str], None] | None = None
        self.on_proactive_recorded: Callable[[str, str], None] | None = None

    def set_dynamic_tool_keywords_fn(self, fn: Callable[[], list[str]]) -> None:
        """Register callable returning active MCP server/tool keywords for Slot D routing."""
        self._dynamic_tool_keywords_fn = fn

    def set_memory_provider(self, provider: MemoryContextProvider) -> None:
        """Mount WP-2.2 four-layer memory engine seamlessly without touching router logic."""
        self.memory_provider = provider

    def set_tool_registry(self, registry: ToolRegistry) -> None:
        """Mount Phase 4 productivity ToolRegistry cleanly."""
        self.tool_registry = registry

    def clear_short_term_history(self) -> int:
        """Clear Layer 0 RAM chat turns on worldline/persona switch so prior tone never bleeds over.

        Long-term `bge-m3` SQLite memories (`FourLayerMemoryEngine`) remain completely intact.
        """
        cleared = len(self._history)
        self._history.clear()
        return cleared

    def record_proactive_turn(self, note: str, assistant_text: str) -> None:
        """Append proactive chatter to Layer 0 RAM history ONLY (never long-term SQLite)."""
        clean = assistant_text.strip()
        if clean:
            self._history.append(_TurnRecord(user=note, assistant=clean))
            if self.on_proactive_recorded is not None:
                self.on_proactive_recorded(note, clean)

    async def emit_single_perform(
        self,
        text: str,
        *,
        spoken_text: str | None = None,
        expression: str | None = None,
        motion: str | None = None,
        utterance_id: str | None = None,
    ) -> AssistantPerformMessage:
        """Build a single TTS-or-bubble `assistant.perform` frame using live `tts_service`."""
        utt_id = utterance_id or _new_id("sys")
        mode = "bubble_only"
        audio_b64: str | None = None
        audio_mime: str | None = None
        mouth_envelope: list[float] | None = None

        if self.tts_service.active_mode() != "bubble_only":
            tts_cfg = self.config.get_tts_config()
            voice_lang = str(tts_cfg.get("voice_language") or "ja").strip().lower()
            if voice_lang == "ja":
                allow_ascii_fallback = self._active_locale() != "en"
                if spoken_text and _is_valid_japanese_voice_line(spoken_text, allow_ascii_only=True):
                    voice_line = spoken_text.strip()
                elif not clean_spoken_text(text):
                    voice_line = ""
                elif _is_valid_japanese_voice_line(text, allow_ascii_only=allow_ascii_fallback):
                    voice_line = clean_spoken_text(text)
                else:
                    translated = await self._translate_line_to_kurisu_ja(text.strip())
                    voice_line = translated if _is_valid_japanese_voice_line(translated) else ""
            else:
                voice_line = clean_spoken_text(text) or (spoken_text or "").strip()

            if voice_line:
                if self.on_voice_line_emitted is not None:
                    self.on_voice_line_emitted(text, voice_line, utt_id)
                tts_res = await self.tts_service.synthesize_chunk(
                    voice_line,
                    expression=expression,
                )
                if tts_res.is_voice:
                    mode = "voice"
                    audio_b64 = tts_res.audio_b64
                    audio_mime = tts_res.audio_mime
                    mouth_envelope = tts_res.mouth_envelope

        return AssistantPerformMessage(
            id=_new_id("srv"),
            ts=_now(),
            payload=AssistantPerformPayload(
                utterance_id=utt_id,
                text_chunk=text,
                expression=expression,
                motion=motion,
                mode=mode,
                audio_b64=audio_b64,
                audio_mime=audio_mime,
                mouth_envelope=mouth_envelope,
                is_final=True,
            ),
        )

    def _active_locale(self) -> str:
        return self.config.resolve_active_locale()

    async def generate_fullscreen_confirm_text(self, app_name: str) -> str:
        """Ask Slot C for a brief in-character fullscreen question; fallback to template."""
        loc = self._active_locale()
        fallback = build_confirm_prompt_text(app_name, persona_store=self.persona_store, locale=loc)
        if not self.config.has_any_api_key():
            return fallback
        messages = [
            ChatMessage(
                role="system",
                content=build_fullscreen_confirm_llm_prompt(
                    app_name, persona_store=self.persona_store, locale=loc
                ),
            ),
            ChatMessage(role="user", content=f"App: {app_name}" if loc == "en" else (f"アプリ名：{app_name}" if loc == "ja" else f"程序名：{app_name}")),
        ]
        try:
            async with asyncio.timeout(5.0):
                result, _fb = await self._complete_with_fallback("persona_replyer", messages)
            text = result.text.strip().strip('"“”')
            if text and len(text) <= 120:
                return text
        except Exception as exc:
            logger.debug("Slot C confirm prompt generation fell back to template: %s", exc)
        return fallback

    async def generate_proactive_screen_comment(
        self,
        mosaic_png_b64: str,
        *,
        companion_mode: bool = False,
        frame_count: int = 1,
        banter_frequency: str = "normal",
    ) -> ProactiveReply:
        """Call Slot B directly with in-memory PNG mosaic; honor `[SILENT]` cleanly."""
        if not self.config.has_any_api_key() or not mosaic_png_b64:
            return ProactiveReply(silent=True)

        loc = self._active_locale()
        tts_cfg = self.config.get_tts_config()
        use_ja = (
            self.tts_service.active_mode() != "bubble_only"
            and str(tts_cfg.get("voice_language", "ja")).strip().lower() == "ja"
        )
        prompt = build_proactive_screen_prompt(
            companion_mode=companion_mode,
            frame_count=frame_count,
            banter_frequency=banter_frequency,
            persona_store=self.persona_store,
            japanese_voice=use_ja,
            locale=loc,
        )
        user_vision_prompt = (
            ("Check this gameplay/focus timeline mosaic." if companion_mode else "Check this desktop timeline mosaic.")
            if loc == "en"
            else (
                ("このゲーム・作業タイムラインを見て。" if companion_mode else "この画面タイムラインを見て。")
                if loc == "ja"
                else ("请看当前游戏/专注时间线拼图。" if companion_mode else "请看这张内存时间线拼图。")
            )
        )
        messages = [
            ChatMessage(role="system", content=prompt),
            *self._history_messages(),
            ChatMessage(
                role="user",
                content=user_vision_prompt,
                images=[ImagePart(mime_type="image/png", data_b64=mosaic_png_b64)],
            ),
        ]
        try:
            result, _fb = await self._complete_with_fallback("visual_mind", messages)
        except Exception as exc:
            logger.warning("Proactive Slot B vision call failed cleanly: %s", exc)
            return ProactiveReply(silent=True)

        raw = (result.text or "").strip()
        if not raw or "[SILENT]" in raw.upper():
            return ProactiveReply(silent=True)

        chunker = StreamingBubbleChunker()
        segs = list(chunker.feed(raw))
        segs.extend(chunker.finish())
        # Safety backfill when locale == "ja" and LLM emitted `[ja:日本語]` with empty outer text.
        if loc == "ja":
            for s in segs:
                if not s.text.strip() and s.spoken_text:
                    s.text = s.spoken_text
        clean_text = "".join(s.text for s in segs).strip()
        if not clean_text or "[SILENT]" in clean_text.upper():
            return ProactiveReply(silent=True)

        first_expr = next((s.expression for s in segs if s.expression), None)
        first_motion = next((s.motion for s in segs if s.motion), None)
        spoken = " ".join(s.spoken_text for s in segs if s.spoken_text).strip() or None
        return ProactiveReply(
            text=clean_text,
            spoken_text=spoken,
            expression=first_expr,
            motion=first_motion,
            silent=False,
        )

    def _build_slot_candidates(self, slot_name: str) -> list[ProviderTarget]:
        targets: list[ProviderTarget] = []
        for entry in self.config.resolve_slot_targets(slot_name):
            kind = str(entry["kind"])
            if kind not in self._providers:
                continue
            targets.append(
                ProviderTarget(
                    slot=slot_name,
                    provider=str(entry["provider"]),
                    kind=kind,
                    base_url=str(entry["base_url"]),
                    model=str(entry["model"]),
                    api_key=str(entry["api_key"]),
                    temperature=float(entry["temperature"]),
                    max_tokens=int(entry["max_tokens"]),
                    timeout_sec=float(entry["timeout_sec"]),
                )
            )
        return targets

    def _condense_limits(self) -> tuple[int, int]:
        gate = self.config.get_slot_config("fast_gate")
        trigger = int(gate.get("condense_trigger_chars", 1500))
        target = int(gate.get("condense_target_chars", 500))
        return max(200, trigger), max(100, target)

    def _max_tool_rounds(self) -> int:
        planner = self.config.get_slot_config("tool_planner")
        return max(1, int(planner.get("max_tool_rounds", 2)))

    def _history_messages(self) -> list[ChatMessage]:
        msgs: list[ChatMessage] = []
        for turn in self._history:
            msgs.append(ChatMessage(role="user", content=turn.user))
            msgs.append(ChatMessage(role="assistant", content=turn.assistant))
        return msgs

    async def _complete_with_fallback(
        self,
        slot_name: str,
        messages: list[ChatMessage],
        *,
        tools: list | None = None,
    ) -> tuple[CompletionResult, int]:
        candidates = self._build_slot_candidates(slot_name)
        if not candidates:
            raise RuntimeError(f"No usable API provider configured for slot {slot_name!r}")

        last_err: Exception | None = None
        for idx, target in enumerate(candidates):
            client = self._providers[target.kind]
            try:
                async with asyncio.timeout(target.timeout_sec):
                    result = await client.complete(target, messages, tools=tools)
                return result, idx
            except Exception as exc:
                last_err = exc
                logger.warning(
                    "Slot %s candidate %s/%s failed (%s); trying fallback",
                    slot_name,
                    target.provider,
                    target.model,
                    exc,
                )
        raise RuntimeError(f"All candidates failed for slot {slot_name!r}: {last_err}")

    async def _translate_line_to_kurisu_ja(self, source_line: str) -> str:
        """Safety-net converter when `voice_language == 'ja'` and an LLM chunk omitted `[ja:...]`."""
        cleaned = clean_spoken_text(source_line)
        if not cleaned:
            return ""
        sys_prompt = (
            "你是《命运石之门》牧濑红莉栖日语台词翻译器。无论输入是中文还是英文、陈述句还是反问句，都【只把输入句子本身翻译成地道自然的日语口语】（必须包含日文假名，严禁回答问题，严禁输出中文或整句英文，不要任何括号、引号、解释或前缀）。"
        )
        messages = [
            ChatMessage(role="system", content=sys_prompt),
            ChatMessage(role="user", content=cleaned),
        ]
        try:
            async with asyncio.timeout(9.0):
                res, _ = await self._complete_with_fallback("fast_gate", messages)
            from app.router.tag_parser import StreamingTagStripper

            stripper = StreamingTagStripper()
            ja = (stripper.feed(res.text).text + stripper.flush().text).strip().strip("「」『』\"'")
            return ja
        except Exception as exc:
            logger.warning("Japanese fallback translation skipped (%r)", exc)
            return ""

    async def condense_for_tool(self, raw_text: str, target_chars: int = 500) -> str:
        """Public wrapper for stateless Slot A condensation used by Phase 6 background tools."""
        summary, _ = await self._condense_text(raw_text, target_chars)
        return summary

    @staticmethod
    def _strip_markdown_decorations(text: str) -> str:
        cleaned = re.sub(r"```[\s\S]*?```", " ", text or "")
        cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
        cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", cleaned)
        cleaned = re.sub(r"^#{1,6}\s*", "", cleaned, flags=re.MULTILINE)
        cleaned = re.sub(r"^\s*[-*+]\s+", "", cleaned, flags=re.MULTILINE)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        return cleaned

    async def phrase_bg_task_report(
        self,
        task_title: str,
        raw_summary: str,
        *,
        tool_name: str = "",
        status: str = "completed",
    ) -> tuple[str, str | None]:
        """Turn background task output into concise spoken Kurisu prose (plus optional Japanese voice line)."""
        loc = self._active_locale()
        default_base = (
            f"Background task \"{task_title}\" finished."
            if loc == "en"
            else (f"バックグラウンド作業「{task_title}」が完了しました。" if loc == "ja" else f"后台任务「{task_title}」已完成。")
        )
        base = (raw_summary or default_base).strip()
        if status != "completed" or tool_name in ("save_markdown_note", "organize_directory_files") or len(base) <= 72:
            return self._strip_markdown_decorations(base)[:160], None

        if not self.config.has_any_api_key():
            stripped = self._strip_markdown_decorations(base)[:120]
            if loc == "en":
                return f"Finished \"{task_title}\" — key takeaways: {stripped}", None
            if loc == "ja":
                return f"「{task_title}」を確認したわ。要点はこんな感じ：{stripped}", None
            return f"「{task_title}」看完了，重点是：{stripped}", None

        messages = [
            ChatMessage(
                role="system",
                content=build_bg_task_report_prompt(
                    task_title,
                    persona_store=self.persona_store,
                    locale=loc,
                ),
            ),
            ChatMessage(
                role="user",
                content=(
                    f"Key points:\n{base[:1200]}"
                    if loc == "en"
                    else (f"要点：\n{base[:1200]}" if loc == "ja" else f"提取要点：\n{base[:1200]}")
                ),
            ),
        ]
        try:
            async with asyncio.timeout(12.0):
                res, _ = await self._complete_with_fallback("fast_gate", messages)
            chunker = StreamingBubbleChunker()
            segs = list(chunker.feed(res.text))
            segs.extend(chunker.finish())
            clean_out = self._strip_markdown_decorations("".join(s.text for s in segs))
            if clean_out:
                return clean_out[:180], None
        except Exception as exc:
            logger.debug("Background task spoken phrasing fell back to plain summary: %s", exc)
        stripped = self._strip_markdown_decorations(base)[:120]
        if loc == "en":
            return f"Saved \"{task_title}\" to your Lab Notebook — highlights: {stripped}", None
        if loc == "ja":
            return f"「{task_title}」を実験ノートにまとめておいたわ。要点は：{stripped}", None
        return f"「{task_title}」已经读完记进实验笔记了，核心是：{stripped}", None

    async def _condense_text(self, raw_text: str, target_chars: int) -> tuple[str, int]:
        """Run stateless Slot A (fast_gate) condenser with NO parent conversation history."""
        sys_prompt = build_fast_condenser_prompt(target_chars, locale=self._active_locale())
        messages = [
            ChatMessage(role="system", content=sys_prompt),
            ChatMessage(role="user", content=raw_text),
        ]
        try:
            result, fallbacks = await self._complete_with_fallback("fast_gate", messages)
            summary = result.text.strip()
            if summary:
                if len(summary) > target_chars:
                    summary = summary[:target_chars]
                return summary, fallbacks
        except Exception as exc:
            logger.warning("Slot A condenser unavailable (%s); using truncated excerpt", exc)
        return raw_text[:target_chars], 0

    async def _run_tool_loop(
        self,
        user_text: str,
        memory_context: str,
        condense_trigger: int,
        condense_target: int,
    ) -> tuple[str, int, bool, int]:
        """Run bounded Slot D Function Calling loop (stop-loss on max rounds or 2 failures)."""
        import json as _json

        max_rounds = self._max_tool_rounds()
        tool_defs = self.tool_registry.definitions()
        recent_history = self._history_messages()[-8:]
        messages: list[ChatMessage] = [
            ChatMessage(
                role="system",
                content=build_tool_planner_prompt(
                    memory_context=memory_context,
                    locale=self._active_locale(),
                ),
            ),
            *recent_history,
            ChatMessage(role="user", content=user_text),
        ]

        rounds_done = 0
        consecutive_failures = 0
        condensed_any = False
        fallbacks_total = 0
        evidence_lines: list[str] = []

        for _ in range(max_rounds):
            rounds_done += 1
            result, fb = await self._complete_with_fallback(
                "tool_planner", messages, tools=tool_defs
            )
            fallbacks_total += fb

            if not result.tool_calls:
                if result.text.strip():
                    evidence_lines.append(result.text.strip())
                break

            messages.append(
                ChatMessage(role="assistant", content=result.text, tool_calls=result.tool_calls)
            )
            all_background_ok = bool(result.tool_calls)
            for tc in result.tool_calls:
                ok, output = await self.tool_registry.execute_async(tc.name, tc.arguments)
                if ok:
                    consecutive_failures = 0
                    try:
                        parsed_out = _json.loads(output)
                        if not (isinstance(parsed_out, dict) and parsed_out.get("mode") == "background"):
                            all_background_ok = False
                    except Exception:
                        all_background_ok = False
                else:
                    consecutive_failures += 1
                    all_background_ok = False

                if len(output) > condense_trigger:
                    output, c_fb = await self._condense_text(output, condense_target)
                    fallbacks_total += c_fb
                    condensed_any = True

                evidence_lines.append(f"{tc.name} ({'ok' if ok else 'error'}): {output}")
                messages.append(
                    ChatMessage(role="tool", content=output, tool_call_id=tc.id, name=tc.name)
                )

                if consecutive_failures >= 2:
                    logger.warning("Slot D hit 2 consecutive tool failures; stopping early")
                    evidence_lines.append("（工具连续失败 2 次，已止损不再重试。）")
                    return "\n".join(evidence_lines), rounds_done, condensed_any, fallbacks_total

            if all_background_ok:
                # Background job already launched asynchronously: skip redundant 2nd Slot D LLM round
                # so Slot C can acknowledge immediately!
                break

        return "\n".join(evidence_lines), rounds_done, condensed_any, fallbacks_total

    async def _stream_with_fallback(
        self,
        slot_name: str,
        messages: list[ChatMessage],
    ) -> AsyncIterator[tuple[str, ProviderTarget, int]]:
        """Yield `(token, target, fallbacks_used)`; falls back only before first emitted token."""
        candidates = self._build_slot_candidates(slot_name)
        if not candidates:
            raise RuntimeError(f"No usable API provider configured for slot {slot_name!r}")

        last_err: Exception | None = None
        for idx, target in enumerate(candidates):
            client = self._providers[target.kind]
            emitted_any = False
            try:
                async with asyncio.timeout(target.timeout_sec):
                    async for token in client.stream_text(target, messages):
                        if token:
                            emitted_any = True
                            yield token, target, idx
                return
            except Exception as exc:
                last_err = exc
                if emitted_any:
                    logger.warning(
                        "Slot %s stream interrupted mid-reply on %s/%s (%s); stopping cleanly",
                        slot_name,
                        target.provider,
                        target.model,
                        exc,
                    )
                    return
                logger.warning(
                    "Slot %s candidate %s/%s failed before first token (%s); trying fallback",
                    slot_name,
                    target.provider,
                    target.model,
                    exc,
                )
        raise RuntimeError(f"All candidates failed for slot {slot_name!r}: {last_err}")

    def needs_tool_planner(self, text: str) -> bool:
        if _TOOL_INTENT_RE.search(text):
            return True
        if self._dynamic_tool_keywords_fn is not None and text:
            low = text.lower()
            for kw in self._dynamic_tool_keywords_fn():
                if kw and kw in low:
                    return True
        return False

    async def stream_chat_events(
        self,
        msg: UserChatMessage,
        *,
        utterance_id: str | None = None,
        epoch_checker: Any | None = None,
        on_chunk_emitted: Any | None = None,
    ) -> AsyncIterator[OutboundMessage]:
        """Execute 3-channel routing and yield schema-valid WS outbound messages.

        Optional `epoch_checker() -> bool` aborts stale LLM/TTS generation immediately on interrupt.
        Optional `on_chunk_emitted(utterance_id, text_chunk, spoken_text, chunk_id, channel)` reports
        each emitted sentence for semantic echo guard and exact spoken-only memory truncation.
        """
        def _still_current() -> bool:
            return epoch_checker is None or bool(epoch_checker())
        t0 = time.perf_counter()
        utt_id = utterance_id or _new_id("chat")
        user_text = msg.payload.text.strip()
        images, text_attachments = _extract_attachments(msg.payload.attachments)

        # Always signal thinking state first.
        yield AssistantStateMessage(
            id=_new_id("srv"),
            ts=_now(),
            payload=AssistantStatePayload(status="thinking"),
        )

        active_loc = self._active_locale()
        if not self.config.has_any_api_key():
            missing_text = get_missing_key_reply(self.persona_store, locale=active_loc)
            total_ms = round((time.perf_counter() - t0) * 1000, 2)
            self.last_route = RouteResult(
                channel="missing_key",
                slot_used="none",
                total_ms=total_ms,
                final_text=missing_text,
            )
            yield AssistantPerformMessage(
                id=_new_id("srv"),
                ts=_now(),
                payload=AssistantPerformPayload(
                    utterance_id=utt_id,
                    text_chunk=missing_text,
                    expression="waiting",
                    motion="tilt",
                    mode="bubble_only",
                    is_final=True,
                ),
            )
            yield AssistantStateMessage(
                id=_new_id("srv"),
                ts=_now(),
                payload=AssistantStatePayload(status="idle"),
            )
            return

        condense_trigger, condense_target = self._condense_limits()
        memory_context = await self.memory_provider.build_context(user_text)

        combined_attach_text = "\n\n".join(text_attachments).strip()
        total_input_text = "\n\n".join(p for p in (user_text, combined_attach_text) if p)

        channel = "fast_chat"
        slot_to_stream = "persona_replyer"
        condensed = False
        tool_rounds = 0
        fallbacks_used = 0
        condensed_context = ""
        tool_evidence = ""

        tts_cfg_now = self.config.get_tts_config()
        voice_active_now = self.tts_service.active_mode() != "bubble_only"
        voice_lang_now = str(tts_cfg_now.get("voice_language") or "ja").strip().lower()
        use_japanese_voice = voice_active_now and voice_lang_now == "ja"

        # Channel 2: Visual Mind direct multimodal path (zero second-hand text relay)
        if images:
            channel = "visual_direct"
            slot_to_stream = "visual_mind"
            prompt_text = total_input_text or "帮我看看这张图里有什么值得注意的地方。"
            if len(prompt_text) > condense_trigger:
                prompt_text, c_fb = await self._condense_text(prompt_text, condense_target)
                fallbacks_used += c_fb
                condensed = True
            stream_messages = [
                ChatMessage(
                    role="system",
                    content=build_visual_mind_prompt(
                        memory_context=memory_context,
                        persona_store=self.persona_store,
                        japanese_voice=use_japanese_voice,
                        locale=active_loc,
                    ),
                ),
                *self._history_messages(),
                ChatMessage(role="user", content=prompt_text, images=images),
            ]
        else:
            # Channel 3a: Long text / attachment -> stateless Slot A condenser -> Slot C
            if len(total_input_text) > condense_trigger:
                channel = "condense"
                condensed_context, c_fb = await self._condense_text(
                    total_input_text, condense_target
                )
                fallbacks_used += c_fb
                condensed = True

            # Channel 3b: Tool intent -> Slot D bounded loop (with Slot A condense on huge results)
            if self.needs_tool_planner(user_text):
                channel = "agent_loop"
                try:
                    (
                        tool_evidence,
                        tool_rounds,
                        tool_condensed,
                        t_fb,
                    ) = await self._run_tool_loop(
                        user_text,
                        memory_context,
                        condense_trigger,
                        condense_target,
                    )
                    condensed = condensed or tool_condensed
                    fallbacks_used += t_fb
                except Exception as exc:
                    logger.warning("Slot D tool planner failed (%s); falling back to Slot C", exc)
                    tool_evidence = f"工具规划暂不可用：{exc}"

            display_user_msg = user_text or "（请根据已附带的资料简短总结并给出建议。）"
            if combined_attach_text and not condensed:
                display_user_msg = total_input_text

            stream_messages = [
                ChatMessage(
                    role="system",
                    content=build_persona_replyer_prompt(
                        memory_context=memory_context,
                        tool_evidence=tool_evidence,
                        condensed_context=condensed_context,
                        persona_store=self.persona_store,
                        japanese_voice=use_japanese_voice,
                        locale=active_loc,
                    ),
                ),
                *self._history_messages(),
                ChatMessage(role="user", content=display_user_msg),
            ]

        chunker = StreamingBubbleChunker()
        first_token_ms: float | None = None
        used_target: ProviderTarget | None = None
        speaking_emitted = False
        collected_clean_parts: list[str] = []
        tts_tripped_for_turn = False
        active_expression: str | None = None
        last_explicit_ja_line = ""
        last_explicit_ja_overflow = False

        async def _build_perform_message(
            text_chunk: str,
            *,
            spoken_text: str | None = None,
            expression: str | None = None,
            motion: str | None = None,
            is_final: bool = False,
        ) -> AssistantPerformMessage:
            nonlocal tts_tripped_for_turn, active_expression
            nonlocal last_explicit_ja_line, last_explicit_ja_overflow
            if expression:
                active_expression = expression

            mode = "bubble_only"
            audio_b64: str | None = None
            audio_mime: str | None = None
            mouth_envelope: list[float] | None = None

            if (
                (text_chunk.strip() or (spoken_text and spoken_text.strip()))
                and not tts_tripped_for_turn
                and self.tts_service.active_mode() != "bubble_only"
            ):
                if use_japanese_voice:
                    allow_ascii_fallback = active_loc != "en"
                    if spoken_text and _is_valid_japanese_voice_line(spoken_text, allow_ascii_only=True):
                        voice_line = spoken_text.strip()
                        sub_units = speakable_unit_count(text_chunk)
                        ja_units = speakable_unit_count(voice_line)
                        last_explicit_ja_line = voice_line
                        last_explicit_ja_overflow = sub_units > 0 and ja_units >= sub_units + 6
                    elif not clean_spoken_text(text_chunk):
                        voice_line = ""
                    elif _is_valid_japanese_voice_line(text_chunk, allow_ascii_only=allow_ascii_fallback):
                        voice_line = text_chunk.strip()
                        last_explicit_ja_line = ""
                        last_explicit_ja_overflow = False
                    else:
                        translated = await self._translate_line_to_kurisu_ja(text_chunk.strip())
                        candidate = translated if _is_valid_japanese_voice_line(translated) else ""
                        if (
                            candidate
                            and last_explicit_ja_overflow
                            and _is_duplicate_fallback_ja(candidate, last_explicit_ja_line)
                        ):
                            logger.info(
                                "Suppressed duplicate fallback JA TTS for utterance_id=%s (%r already covered by %r)",
                                utt_id,
                                candidate,
                                last_explicit_ja_line,
                            )
                            voice_line = ""
                        else:
                            voice_line = candidate
                            last_explicit_ja_line = ""
                            last_explicit_ja_overflow = False
                else:
                    voice_line = text_chunk.strip() or (spoken_text or "").strip()

                if voice_line:
                    if not _still_current():
                        return AssistantPerformMessage(
                            id=_new_id("srv"),
                            ts=_now(),
                            payload=AssistantPerformPayload(
                                utterance_id=utt_id,
                                text_chunk="",
                                mode="bubble_only",
                                is_final=True,
                            ),
                        )
                    if self.on_voice_line_emitted is not None:
                        self.on_voice_line_emitted(text_chunk, voice_line, utt_id)
                    tts_res = await self.tts_service.synthesize_chunk(
                        voice_line,
                        expression=active_expression,
                    )
                    if tts_res.is_voice:
                        mode = "voice"
                        audio_b64 = tts_res.audio_b64
                        audio_mime = tts_res.audio_mime
                        mouth_envelope = tts_res.mouth_envelope
                    elif tts_res.fallback_reason != "non_spoken_cue":
                        # Single-turn fast circuit breaker: remaining chunks skip TTS cleanly.
                        # Pure stage-direction chunks (e.g. "（叹气）") do NOT trip the circuit breaker.
                        tts_tripped_for_turn = True
                        logger.warning(
                            "TTS tripped for utterance_id=%s (reason=%s); falling back to bubble_only",
                            utt_id,
                            tts_res.fallback_reason or "unavailable",
                        )

            return AssistantPerformMessage(
                id=_new_id("srv"),
                ts=_now(),
                payload=AssistantPerformPayload(
                    utterance_id=utt_id,
                    text_chunk=text_chunk,
                    expression=expression,
                    motion=motion,
                    mode=mode,
                    audio_b64=audio_b64,
                    audio_mime=audio_mime,
                    mouth_envelope=mouth_envelope,
                    is_final=is_final,
                ),
            )

        interrupted = False
        try:
            async for token, target, fb_idx in self._stream_with_fallback(
                slot_to_stream, stream_messages
            ):
                if not _still_current():
                    interrupted = True
                    return
                if first_token_ms is None:
                    first_token_ms = round((time.perf_counter() - t0) * 1000, 2)
                    used_target = target
                    fallbacks_used += fb_idx

                emitted_chunks = chunker.feed(token)
                for seg in emitted_chunks:
                    if not _still_current():
                        interrupted = True
                        return
                    if active_loc == "ja" and not seg.text.strip() and seg.spoken_text:
                        seg.text = seg.spoken_text
                    if not speaking_emitted:
                        speaking_emitted = True
                        yield AssistantStateMessage(
                            id=_new_id("srv"),
                            ts=_now(),
                            payload=AssistantStatePayload(status="speaking"),
                        )
                    perf_msg = await _build_perform_message(
                        seg.text,
                        spoken_text=seg.spoken_text,
                        expression=seg.expression,
                        motion=seg.motion,
                        is_final=False,
                    )
                    if not _still_current():
                        interrupted = True
                        return
                    collected_clean_parts.append(seg.text)
                    if on_chunk_emitted is not None:
                        on_chunk_emitted(utt_id, seg.text, seg.spoken_text, perf_msg.id, channel)
                    yield perf_msg

            tail_chunks = chunker.finish()
            for idx, seg in enumerate(tail_chunks):
                if not _still_current():
                    interrupted = True
                    return
                if active_loc == "ja" and not seg.text.strip() and seg.spoken_text:
                    seg.text = seg.spoken_text
                if not speaking_emitted:
                    speaking_emitted = True
                    yield AssistantStateMessage(
                        id=_new_id("srv"),
                        ts=_now(),
                        payload=AssistantStatePayload(status="speaking"),
                    )
                perf_msg = await _build_perform_message(
                    seg.text,
                    spoken_text=seg.spoken_text,
                    expression=seg.expression,
                    motion=seg.motion,
                    is_final=(idx == len(tail_chunks) - 1),
                )
                if not _still_current():
                    interrupted = True
                    return
                collected_clean_parts.append(seg.text)
                if on_chunk_emitted is not None:
                    on_chunk_emitted(utt_id, seg.text, seg.spoken_text, perf_msg.id, channel)
                yield perf_msg

            if not tail_chunks and speaking_emitted and _still_current():
                # Stream ended right after a punctuation flush -> emit clean terminal frame.
                yield await _build_perform_message("", is_final=True)

            final_text = "".join(collected_clean_parts)
            total_ms = round((time.perf_counter() - t0) * 1000, 2)
            self.last_route = RouteResult(
                channel=channel,
                slot_used=slot_to_stream,
                provider=used_target.provider if used_target else "",
                model=used_target.model if used_target else "",
                first_token_ms=first_token_ms,
                total_ms=total_ms,
                condensed=condensed,
                tool_rounds=tool_rounds,
                fallbacks_used=fallbacks_used,
                final_text=final_text,
            )

            if final_text and _still_current():
                turn_user = user_text or "（附件消息）"
                self._history.append(_TurnRecord(user=turn_user, assistant=final_text))
                await self.memory_provider.record_turn(
                    turn_user, final_text, channel=channel
                )
        except asyncio.CancelledError:
            interrupted = True
            raise
        except Exception as exc:
            if not _still_current():
                interrupted = True
                return
            err_text = get_all_slots_failed_reply(self.persona_store, locale=active_loc)
            logger.error("Router failed across all candidates on channel=%s: %s", channel, exc)
            total_ms = round((time.perf_counter() - t0) * 1000, 2)
            self.last_route = RouteResult(
                channel="error",
                slot_used=slot_to_stream,
                total_ms=total_ms,
                fallbacks_used=fallbacks_used,
                final_text=err_text,
            )
            yield AssistantPerformMessage(
                id=_new_id("srv"),
                ts=_now(),
                payload=AssistantPerformPayload(
                    utterance_id=utt_id,
                    text_chunk=err_text,
                    expression="annoyed",
                    motion="sigh",
                    mode="bubble_only",
                    is_final=True,
                ),
            )
        finally:
            if not interrupted and _still_current():
                yield AssistantStateMessage(
                    id=_new_id("srv"),
                    ts=_now(),
                    payload=AssistantStatePayload(status="idle"),
                )
