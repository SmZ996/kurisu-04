"""Slot E (`memory_archivist`) background idle archiver extracting episodes, facts, and profile."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from typing import Any

from app.config import RuntimeConfigStore
from app.memory.embeddings import EmbeddingAdapter
from app.memory.store import MemoryStore, ShortTermBuffer, ShortTermTurn
from app.router.providers import GeminiProvider, LLMProviderClient, OpenAICompatibleProvider
from app.router.types import ChatMessage, ProviderTarget

logger = logging.getLogger("kurisu04.memory.archivist")

_JSON_BLOCK_RE = re.compile(r"\{.*\}", re.DOTALL)

_ARCHIVIST_SYSTEM_PROMPTS: dict[str, str] = {
    "zh-CN": """你是桌面陪伴助手的后台记忆整理器。请阅读最近一段对话，提炼值得长期记住的信息，只输出严格 JSON（不要加解释或多余文本）：
{
  "episode": {
    "summary": "1～2句概括这段对话做了什么或讨论了什么",
    "importance": 0.6
  },
  "facts": [
    {"content": "一条具体、可复用的客观事实或项目状态", "topic": "project|preference|habit|general"}
  ],
  "profile_updates": [
    {"key": "字段短名", "value": "偏好或特征值", "evidence": "来自用户原话的直接证据，不可臆测"}
  ]
}
约束：
1. 若某条画像没有用户原话证据，不要输出该条；
2. 不要记录寒暄客套、系统报错提示或模型自己的台词；
3. facts 与 profile_updates 允许为空数组。""",
    "en": """You are the background memory archivist for a desktop companion. Read the recent conversation and extract information worth remembering long-term. Output strict JSON ONLY (no explanation or extra text):
{
  "episode": {
    "summary": "1–2 concise English sentences summarizing what happened or was discussed",
    "importance": 0.6
  },
  "facts": [
    {"content": "One concrete, reusable fact or project status in English", "topic": "project|preference|habit|general"}
  ],
  "profile_updates": [
    {"key": "short_key", "value": "preference or trait value", "evidence": "verbatim quote from the user; never guess"}
  ]
}
Rules:
1. Omit any profile update lacking verbatim evidence from the user's own words;
2. Skip greetings, system error notices, and the assistant's own lines;
3. `facts` and `profile_updates` may be empty arrays.""",
    "ja": """あなたはデスクトップ相棒のバックグラウンド記憶アーカイバです。直近の会話から長期的に覚えておく価値のある情報だけを抽出し、厳密な JSON のみ出力してください（説明文は不要）：
{
  "episode": {
    "summary": "この会話で何を話したか・何をしたかを 1〜2 文の日本語で要約",
    "importance": 0.6
  },
  "facts": [
    {"content": "具体的で再利用可能な事実やプロジェクト状況（日本語）", "topic": "project|preference|habit|general"}
  ],
  "profile_updates": [
    {"key": "短いキー名", "value": "好みや特徴の値", "evidence": "ユーザー自身の発言からの直接引用（推測禁止）"}
  ]
}
制約：
1. ユーザー発言の根拠がない profile_updates は出力しないこと；
2. 挨拶・エラーメッセージ・アシスタント自身の台詞は記録しないこと；
3. facts と profile_updates は空配列でもよい。""",
}
_ARCHIVIST_SYSTEM_PROMPT = _ARCHIVIST_SYSTEM_PROMPTS["zh-CN"]


def _parse_archivist_json(raw_text: str) -> dict[str, Any] | None:
    text = raw_text.strip()
    if not text:
        return None
    # Handle ```json ... ``` fences cleanly
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 3:
            text = "\n".join(lines[1:-1]).strip()
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        match = _JSON_BLOCK_RE.search(text)
        if not match:
            return None
        try:
            parsed = json.loads(match.group(0))
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return None


def _format_turns(turns: list[ShortTermTurn]) -> str:
    lines: list[str] = []
    for idx, turn in enumerate(turns, start=1):
        lines.append(f"[{idx}] 用户：{turn.user_text}")
        lines.append(f"[{idx}] 红莉栖：{turn.assistant_text}")
    return "\n".join(lines)


class MemoryArchivist:
    """Runs Slot E (`memory_archivist`) asynchronously during idle periods."""

    def __init__(
        self,
        config: RuntimeConfigStore,
        store: MemoryStore,
        buffer: ShortTermBuffer,
        embedder: EmbeddingAdapter,
        *,
        providers: dict[str, LLMProviderClient] | None = None,
    ) -> None:
        self.config = config
        self.store = store
        self.buffer = buffer
        self.embedder = embedder
        self._providers: dict[str, LLMProviderClient] = providers or {
            "openai_compatible": OpenAICompatibleProvider(),
            "gemini": GeminiProvider(),
        }
        self._run_lock = asyncio.Lock()

    def idle_trigger_seconds(self) -> float:
        slot = self.config.get_slot_config("memory_archivist")
        return max(1.0, float(slot.get("idle_trigger_seconds", 180)))

    def batch_trigger_turns(self) -> int:
        mem_cfg = self.config.raw().get("memory", {}) or {}
        return max(4, int(mem_cfg.get("batch_trigger_turns", 12)))

    def _build_candidates(self) -> list[ProviderTarget]:
        targets: list[ProviderTarget] = []
        for entry in self.config.resolve_slot_targets("memory_archivist"):
            kind = str(entry["kind"])
            if kind not in self._providers:
                continue
            targets.append(
                ProviderTarget(
                    slot="memory_archivist",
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

    async def _call_archivist_llm(self, transcript: str) -> dict[str, Any]:
        candidates = self._build_candidates()
        if not candidates:
            raise RuntimeError("No API key configured for memory_archivist (Slot E)")

        loc = self.config.resolve_active_locale()
        sys_prompt = _ARCHIVIST_SYSTEM_PROMPTS.get(loc, _ARCHIVIST_SYSTEM_PROMPT)
        messages = [
            ChatMessage(role="system", content=sys_prompt),
            ChatMessage(role="user", content=transcript),
        ]
        last_err: Exception | None = None
        for target in candidates:
            client = self._providers[target.kind]
            try:
                async with asyncio.timeout(target.timeout_sec):
                    result = await client.complete(target, messages)
                parsed = _parse_archivist_json(result.text)
                if parsed is None:
                    raise ValueError("Archivist returned non-JSON payload")
                return parsed
            except Exception as exc:
                last_err = exc
                logger.warning(
                    "Slot E candidate %s/%s failed (%s)",
                    target.provider,
                    target.model,
                    exc,
                )
        raise RuntimeError(f"All Slot E candidates failed: {last_err}")

    async def run_archivist_once(
        self,
        *,
        now_ts: float | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        """Archive buffered turns if idle >= threshold (or immediately when `force=True`)."""
        ts = time.time() if now_ts is None else float(now_ts)
        if self._run_lock.locked():
            return {"archived": False, "reason": "busy"}

        async with self._run_lock:
            buf_len = len(self.buffer)
            if buf_len == 0:
                return {"archived": False, "reason": "empty"}

            idle_elapsed = ts - self.buffer.last_active_ts
            batch_threshold = self.batch_trigger_turns()
            is_idle_due = idle_elapsed >= self.idle_trigger_seconds()
            is_batch_due = buf_len >= batch_threshold

            if not force and not is_idle_due and not is_batch_due:
                return {"archived": False, "reason": "not_idle", "idle_sec": idle_elapsed}

            if not self._build_candidates():
                return {"archived": False, "reason": "missing_api_key"}

            if force or is_idle_due:
                batch_limit = 20
                trigger_reason = "force" if force else "idle"
            else:
                batch_limit = batch_threshold
                trigger_reason = "batch"

            turns = self.buffer.pop_batch(batch_limit)
            if not turns:
                return {"archived": False, "reason": "empty"}

            transcript = _format_turns(turns)
            try:
                extracted = await self._call_archivist_llm(transcript)
            except Exception as exc:
                # Preserve buffer safely so nothing is dropped on transient upstream failure.
                self.buffer.restore_front(turns)
                logger.warning("Slot E archiving skipped (%s); buffer restored", exc)
                return {"archived": False, "reason": "llm_error", "error": str(exc)}

            episode_id: int | None = None
            ep_data = extracted.get("episode")
            if isinstance(ep_data, dict):
                summary = str(ep_data.get("summary", "") or "").strip()
                if summary:
                    importance = float(ep_data.get("importance", 0.6) or 0.6)
                    vec = await self._safe_embed(summary)
                    episode_id = self.store.add_episode(
                        summary,
                        importance=importance,
                        vector=vec,
                        namespace=self.embedder.namespace,
                        now_ts=ts,
                    )

            facts_added = 0
            facts_deduped = 0
            for item in extracted.get("facts") or []:
                if not isinstance(item, dict):
                    continue
                content = str(item.get("content", "") or "").strip()
                if not content:
                    continue
                topic = str(item.get("topic", "general") or "general")
                vec = await self._safe_embed(content)
                _, deduped = self.store.upsert_fact(
                    content,
                    topic=topic,
                    vector=vec,
                    namespace=self.embedder.namespace,
                    now_ts=ts,
                )
                if deduped:
                    facts_deduped += 1
                else:
                    facts_added += 1

            profile_updated = 0
            for item in extracted.get("profile_updates") or []:
                if not isinstance(item, dict):
                    continue
                key = str(item.get("key", "") or "").strip()
                value = str(item.get("value", "") or "").strip()
                evidence = str(item.get("evidence", "") or "").strip()
                # Strictly reject profile updates lacking verbatim user evidence.
                if not key or not value or not evidence:
                    continue
                self.store.upsert_profile(
                    key,
                    value,
                    evidence=evidence,
                    source_episode_id=episode_id,
                    now_ts=ts,
                )
                profile_updated += 1

            return {
                "archived": True,
                "trigger": trigger_reason,
                "turns_archived": len(turns),
                "remaining_buffered_turns": len(self.buffer),
                "episode_id": episode_id,
                "facts_added": facts_added,
                "facts_deduped": facts_deduped,
                "profile_updated": profile_updated,
            }

    async def _safe_embed(self, text: str):
        if not self.embedder.available:
            return None
        try:
            return await self.embedder.embed(text)
        except Exception as exc:
            logger.warning("Embedding failed during archiving (%s); storing text-only FTS5", exc)
            return None
