"""High-fidelity Makise Kurisu (Amadeus) prompt builders backed by hot-reloadable `PersonaStore`.

Strictly avoids generic assistant clichés, self-references as an "AI language model",
or preachy bullet lists. Enforces concise, spoken desktop-bubble phrasing and valid
Live2D expression/motion tags from `shared/protocol_constants.json`.
"""

from __future__ import annotations

from app.prompts.persona_store import (
    DEFAULT_PERSONA_STORE,
    JAPANESE_VOICE_DUAL_TRACK_BLOCK,
    PersonaPreset,
    PersonaStore,
    assemble_core_persona_prompt,
)

_INIT_PRESET = DEFAULT_PERSONA_STORE.active_preset()
MISSING_API_KEY_REPLY = _INIT_PRESET.missing_key_reply
ALL_SLOTS_FAILED_REPLY = _INIT_PRESET.upstream_error_reply
KURISU_CORE_PERSONA = assemble_core_persona_prompt(_INIT_PRESET)


def _resolve_preset(store: PersonaStore | None = None) -> PersonaPreset:
    return (store or DEFAULT_PERSONA_STORE).active_preset()


def get_missing_key_reply(store: PersonaStore | None = None) -> str:
    return _resolve_preset(store).missing_key_reply or MISSING_API_KEY_REPLY


def get_all_slots_failed_reply(store: PersonaStore | None = None) -> str:
    return _resolve_preset(store).upstream_error_reply or ALL_SLOTS_FAILED_REPLY


def build_persona_replyer_prompt(
    *,
    memory_context: str = "",
    tool_evidence: str = "",
    condensed_context: str = "",
    persona_store: PersonaStore | None = None,
    japanese_voice: bool = False,
) -> str:
    """Slot C: Persona Replyer system prompt assembled live from active PersonaPreset."""
    preset = _resolve_preset(persona_store)
    parts = [assemble_core_persona_prompt(preset)]
    if japanese_voice:
        parts.append(JAPANESE_VOICE_DUAL_TRACK_BLOCK)
    if preset.scene_daily_chat.strip():
        parts.append("【当前日常对话情境指引】\n" + preset.scene_daily_chat.strip())
    if memory_context.strip():
        parts.append(
            "【关于用户的已知记忆（自然运用，不要生硬复述“我记得你曾说过”）】\n"
            + memory_context.strip()
        )
    if condensed_context.strip():
        parts.append(
            "【已预先浓缩的附件/长文本摘要（直接基于此回答即可）】\n"
            + condensed_context.strip()
        )
    if tool_evidence.strip():
        parts.append(
            "【本地工具返回的结果（用你自己的口吻自然说给用户听，别原样念 JSON）】\n"
            + tool_evidence.strip()
        )
    return "\n\n".join(parts)


def build_visual_mind_prompt(
    *,
    memory_context: str = "",
    companion_mode: bool = False,
    persona_store: PersonaStore | None = None,
    japanese_voice: bool = False,
) -> str:
    """Slot B: Visual Mind direct multimodal prompt (no second-hand text relay)."""
    preset = _resolve_preset(persona_store)
    style_hint = (
        preset.scene_game_companion.strip()
        if companion_mode
        else preset.scene_visual_inspect.strip()
    )
    if not style_hint:
        style_hint = (
            "现在处于游戏/专注陪玩观察态，只针对画面里最显眼或有趣的一点说 1～2 句短反应。"
            if companion_mode
            else "直接看用户传来的画面/报错/图表，抓住关键信息或问题所在，用 1～3 句说清楚，别像 OCR 一样从头念一遍。"
        )
    parts = [
        assemble_core_persona_prompt(preset),
    ]
    if japanese_voice:
        parts.append(JAPANESE_VOICE_DUAL_TRACK_BLOCK)
    parts.append(f"【视觉直觉情境指引】\n{style_hint}")
    if memory_context.strip():
        parts.append("【相关记忆参考】\n" + memory_context.strip())
    return "\n\n".join(parts)


def build_fast_condenser_prompt(target_chars: int = 500) -> str:
    """Slot A: Stateless condenser prompt (never inherits chat history or persona fluff)."""
    return (
        f"你是无状态信息浓缩器。请把输入的长文本、代码或工具原始输出压缩为不超过 {target_chars} 个中文字符的干净摘要。\n"
        "要求：\n"
        "1. 保留关键报错信息、文件名/行号、数值、结论与待办要点；\n"
        "2. 删掉冗余日志、客套话、重复段落和无关模板；\n"
        "3. 不要扮演角色，不要加表情动作标签，不要编造原文没有的事实。"
    )


def build_tool_planner_prompt(*, memory_context: str = "") -> str:
    """Slot D: Tool Planner prompt (strict, concise tool-calling loop)."""
    parts = [
        "你是桌面助手的任务规划器。仅在需要时调用提供的本地工具获取事实数据，不要凭空编造时间、配置或待办内容。",
        "拿到足够信息后简短汇总关键事实即可；若工具连续失败或无法完成，直接如实说明失败原因。",
    ]
    if memory_context.strip():
        parts.append("【记忆参考】\n" + memory_context.strip())
    return "\n\n".join(parts)


def build_confirm_prompt_text(app_name: str, *, persona_store: PersonaStore | None = None) -> str:
    """Natural Kurisu-voiced confirmation question for fullscreen/focus apps."""
    tmpl = _resolve_preset(persona_store).confirm_prompt_template.strip()
    if "{app_name}" in tmpl:
        return tmpl.replace("{app_name}", app_name)
    if tmpl:
        return f"{tmpl} ({app_name})"
    return f"看你切到 {app_name} 了。要我留在角落一起看，还是先安静退下去不挡你视线？"
