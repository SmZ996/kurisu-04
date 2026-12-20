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
        "你是桌面助手的任务规划器。请根据用户意图准确调用提供的本地工具，不要凭空编造时间、系统状态、剪贴板、网页或待办数据：\n"
        "1. 当用户要求写/记/保存实验笔记或把分析内容存成文件（如指定了文件名）时，请直接结合【记忆参考】与近期对话撰写出结构清晰的完整 Markdown 正文作为 `content`，调用 `save_markdown_note(filename, content)`（无需询问保存目录，系统有默认受控笔记目录并会自动弹出 [F8/F9] 审批）。\n"
        "2. 当用户给出本地文档路径或要求速读文档时，调用 `read_local_document(file_path)`。\n"
        "3. 当用户要求联网查资料或给网页链接时，调用 `web_search_and_read(query_or_url)`。\n"
        "4. 当用户要求整理/归档某个文件夹时，调用 `organize_directory_files(dir_path)`。",
        "拿到工具返回结果后简短汇总关键事实即可；若工具返回 `mode=\"background\"`，说明已转入后台异步执行，无需重复调用同一工具。",
    ]
    if memory_context.strip():
        parts.append("【记忆参考】\n" + memory_context.strip())
    return "\n\n".join(parts)


def build_bg_task_report_prompt(
    task_title: str,
    *,
    persona_store: PersonaStore | None = None,
) -> str:
    """Prompt for turning a completed background research/doc summary into 1-2 natural Chinese Kurisu sentences."""
    preset = _resolve_preset(persona_store)
    parts = [
        assemble_core_persona_prompt(preset),
        f"【后台任务完成主动汇报：{task_title}】\n"
        "你刚才在后台帮用户读完/查完了资料（完整报告已自动存入实验笔记库）。\n"
        "请根据下方提取的要点，用你平时自然的中文口语向用户汇报最核心的 2～3 个结论（总共控制在 95 个汉字以内，1～2 句话说完）。\n"
        "严格要求：只输出纯中文口语正文，不要输出任何日语，不要输出 [ja:]/[exp:]/[motion:] 标签，严禁使用 **星号**、`反引号`、#号 或列表编号。",
    ]
    return "\n\n".join(parts)


def build_confirm_prompt_text(app_name: str, *, persona_store: PersonaStore | None = None) -> str:
    """Natural Kurisu-voiced confirmation question for fullscreen/focus apps."""
    tmpl = _resolve_preset(persona_store).confirm_prompt_template.strip()
    if "{app_name}" in tmpl:
        return tmpl.replace("{app_name}", app_name)
    if tmpl:
        return f"{tmpl} ({app_name})"
    return f"看你切到 {app_name} 了。要我留在角落一起看，还是先安静退下去不挡你视线？"


def build_fullscreen_confirm_llm_prompt(
    app_name: str,
    *,
    persona_store: PersonaStore | None = None,
) -> str:
    """Prompt for Slot C to phrase a brief, in-character fullscreen companion question."""
    preset = _resolve_preset(persona_store)
    return (
        f"{assemble_core_persona_prompt(preset)}\n\n"
        "【当前任务：全屏/专注程序询问】\n"
        f"检测到用户刚刚切到了「{app_name}」。请只用 1 句简短、自然的口语问用户：\n"
        "要不要你留在屏幕角落一起看（陪玩/陪学），还是先安静退下免得挡视线？\n"
        "要求：不要加任何 [exp:]/[motion:] 标签，不要超过 45 个汉字，不要废话。"
    )


def build_proactive_screen_prompt(
    *,
    companion_mode: bool = False,
    frame_count: int = 1,
    banter_frequency: str = "normal",
    persona_store: PersonaStore | None = None,
    japanese_voice: bool = False,
) -> str:
    """Slot B prompt for proactive screen watching / companion_game mosaic analysis."""
    preset = _resolve_preset(persona_store)
    freq = (banter_frequency or "normal").strip().lower()
    if freq not in ("high", "normal", "quiet"):
        freq = "normal"

    scene_hint = (
        preset.scene_game_companion.strip()
        if companion_mode
        else preset.scene_visual_inspect.strip()
    )
    if not scene_hint:
        scene_hint = (
            "你正陪用户在角落看游戏/专注画面，针对战况、剧情转折或有趣细节轻轻吐槽 1 句。"
            if companion_mode
            else "这是后台定时采样的桌面变化拼图。像坐在用户身边的同伴一样，看到具体内容变化就自然搭 1 句。"
        )

    if freq == "high":
        silence_policy = (
            "【陪伴意愿（高频活泼档）】\n"
            "用户希望你随时在旁边吐槽陪伴，不需要等他回话。只要画面里有任何正在进行的具体内容（打游戏战况/装备/跑图、写代码、逛网页、看视频、切窗口忙活），就自然挑一个细节吐槽或搭 1 句简短口语；"
            "只有画面完全空白、锁屏或毫无有效信息时才只输出 [SILENT]。"
        )
    elif freq == "quiet":
        silence_policy = (
            "【静默意愿护栏（安静克制档）】\n"
            "如果画面只是普通切屏、翻文档、常规操作、没有明显亮点或报错，请【只输出】[SILENT]，不要附加任何解释、标点或标签。"
        )
    else:
        silence_policy = (
            "【陪伴意愿（标准自然档）】\n"
            "用户开启了主动看屏陪伴（他专心做事时不一定打字回你，你照常自然陪伴即可）。看到画面里有实质内容推进（游戏战况变化、新网页/视频、代码编辑或报错、有趣细节）就自然搭 1～2 句精炼口语；"
            "只有当画面与上一轮刚吐槽过的内容完全重复、毫无新意时，才【只输出】[SILENT]（不加任何解释或标签）。"
        )

    parts = [assemble_core_persona_prompt(preset)]
    if japanese_voice:
        parts.append(JAPANESE_VOICE_DUAL_TRACK_BLOCK)
    tag_rule = (
        "若决定开口，只说 1～2 句精炼自然的口语，带上合适的一个 [exp:xxx][motion:yyy] 标签，且每句中文前必须严格附带 [ja:地道牧濑红莉栖日语原句] 标签！"
        if japanese_voice
        else "若决定开口，只说 1～2 句精炼自然的口语，带上合适的一个 [exp:xxx][motion:yyy] 标签。"
    )
    parts.append(
        f"【主动观察时间线拼图（共 {frame_count} 帧，按左上 #序号 与时间先后排列）】\n"
        f"{scene_hint}\n"
        f"{silence_policy}\n"
        f"{tag_rule}"
    )
    return "\n\n".join(parts)


def get_companion_accept_reply(app_name: str, *, persona_store: PersonaStore | None = None) -> str:
    _ = _resolve_preset(persona_store)
    return f"行吧，那我就缩到角落陪你看 {app_name}。操作离谱的时候我可不会嘴下留情。"


def get_companion_accept_ja() -> str:
    return "まあいいわ、隅っこで一緒に見ててあげる。変なプレイしたら容赦なくツッコむからね。"


def get_companion_exit_reply(app_name: str, *, persona_store: PersonaStore | None = None) -> str:
    _ = _resolve_preset(persona_store)
    return f"退出陪玩模式啦，{app_name} 那边告一段落了？我回到正常待机位置。"


def get_companion_exit_ja() -> str:
    return "付き添いモード解除ね。ひと段落ついた？通常の待機位置に戻るわよ。"


def get_hibernate_goodbye_reply(app_name: str, *, persona_store: PersonaStore | None = None) -> str:
    _ = _resolve_preset(persona_store)
    return f"了解，那我就先安静退下，不打扰你的 {app_name} 时间了。结束后我再回来。"


def get_hibernate_goodbye_ja() -> str:
    return "了解、邪魔にならないように一旦下がってるわね。終わったらまた呼んで。"


def get_welcome_back_reply(app_name: str, *, persona_store: PersonaStore | None = None) -> str:
    _ = _resolve_preset(persona_store)
    return f"欢迎回来，{app_name} 结束了？顺便活动一下脖子，别一直盯着屏幕。"


def get_welcome_back_ja() -> str:
    return "おかえり、終わったみたいね。少し首や肩を回して休みなさいよ。"


def get_pomodoro_complete_reply(
    label: str,
    duration_sec: float,
    *,
    persona_store: PersonaStore | None = None,
) -> str:
    _ = _resolve_preset(persona_store)
    mins = max(1, round(duration_sec / 60.0)) if duration_sec >= 60 else None
    dur_text = f"{mins} 分钟" if mins is not None else "倒计时"
    return f"时间到啦！「{label}」的 {dur_text} 已经结束了。站起来喝口水、远眺一下吧。"


def get_pomodoro_complete_ja() -> str:
    return "時間よ！タイマーが終わったわ。少し席を立って、お水でも飲んで目を休めなさい。"
