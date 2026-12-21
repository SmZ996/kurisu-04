"""High-fidelity trilingual (`zh-CN / en / ja`) Makise Kurisu (Amadeus) prompt builders.

Backed by hot-reloadable `PersonaStore`. Constant Japanese TTS voice with adaptive trilingual
bubble subtitles:
- `zh-CN` + `voice_language=ja`: `[ja:日本語]中文字幕` dual-track
- `en`    + `voice_language=ja`: `[ja:日本語]Natural English subtitle` dual-track
- `ja`    + `voice_language=ja`: single-track Japanese (no `[ja:...]` overhead!)
"""

from __future__ import annotations

from app.prompts.persona_store import (
    DEFAULT_PERSONA_STORE,
    JAPANESE_VOICE_DUAL_TRACK_BLOCK,
    JAPANESE_VOICE_ENGLISH_SUB_BLOCK,
    JAPANESE_VOICE_SINGLE_TRACK_JA_BLOCK,
    PersonaPreset,
    PersonaStore,
    assemble_core_persona_prompt,
    resolve_persona_family_key,
)

_INIT_PRESET = DEFAULT_PERSONA_STORE.active_preset()
MISSING_API_KEY_REPLY = _INIT_PRESET.missing_key_reply
ALL_SLOTS_FAILED_REPLY = _INIT_PRESET.upstream_error_reply
KURISU_CORE_PERSONA = assemble_core_persona_prompt(_INIT_PRESET)


def _norm_locale(locale: str | None) -> str:
    if locale in ("zh-CN", "en", "ja"):
        return locale
    return "zh-CN"


def _resolve_preset(store: PersonaStore | None = None) -> PersonaPreset:
    return (store or DEFAULT_PERSONA_STORE).active_preset()


def get_japanese_voice_guide_block(locale: str = "zh-CN") -> str:
    """Select the voice/subtitle directive matching `locale` when `voice_language == 'ja'`."""
    loc = _norm_locale(locale)
    if loc == "en":
        return JAPANESE_VOICE_ENGLISH_SUB_BLOCK
    if loc == "ja":
        return JAPANESE_VOICE_SINGLE_TRACK_JA_BLOCK
    return JAPANESE_VOICE_DUAL_TRACK_BLOCK


def get_missing_key_reply(store: PersonaStore | None = None, *, locale: str | None = None) -> str:
    preset = _resolve_preset(store)
    loc = _norm_locale(locale or preset.locale)
    if preset.builtin and preset.locale == loc and preset.missing_key_reply:
        return preset.missing_key_reply
    if preset.missing_key_reply and (locale is None or preset.locale == loc):
        return preset.missing_key_reply
    if loc == "en":
        return "...Tch, the neural link isn't wired up yet. Open Settings -> API & Models from the tray icon and add a key first."
    if loc == "ja":
        return "……ちっ、神経接続がまだ通ってないみたいね。トレイから「設定 → API とモデル」を開いて、キーを入れてから話しかけて。"
    return preset.missing_key_reply or MISSING_API_KEY_REPLY


def get_all_slots_failed_reply(store: PersonaStore | None = None, *, locale: str | None = None) -> str:
    preset = _resolve_preset(store)
    loc = _norm_locale(locale or preset.locale)
    if preset.builtin and preset.locale == loc and preset.upstream_error_reply:
        return preset.upstream_error_reply
    if preset.upstream_error_reply and (locale is None or preset.locale == loc):
        return preset.upstream_error_reply
    if loc == "en":
        return "Every upstream line just hiccuped at once. Give it a second and try again—or check your network and API key?"
    if loc == "ja":
        return "さっき上流の回線がご機嫌ナナメだったみたい。少し置いてからもう一回試すか、ネットワークとキーを確認してみて。"
    return preset.upstream_error_reply or ALL_SLOTS_FAILED_REPLY


def build_persona_replyer_prompt(
    *,
    memory_context: str = "",
    tool_evidence: str = "",
    condensed_context: str = "",
    persona_store: PersonaStore | None = None,
    japanese_voice: bool = False,
    locale: str | None = None,
) -> str:
    """Slot C: Persona Replyer system prompt assembled live from active PersonaPreset."""
    preset = _resolve_preset(persona_store)
    loc = _norm_locale(locale or preset.locale)
    parts = [assemble_core_persona_prompt(preset, locale=loc)]
    if japanese_voice:
        parts.append(get_japanese_voice_guide_block(loc))
    if preset.scene_daily_chat.strip():
        hdr = (
            "[Current Daily Chat Context]"
            if loc == "en"
            else ("【日常会話ガイド】" if loc == "ja" else "【当前日常对话情境指引】")
        )
        parts.append(f"{hdr}\n{preset.scene_daily_chat.strip()}")
    if memory_context.strip():
        hdr = (
            "[Known User Memories — weave in naturally, never say 'according to my memory database']"
            if loc == "en"
            else (
                "【相手に関する記憶（自然に活かし、「記録によると」などとは絶対言わない）】"
                if loc == "ja"
                else "【关于用户的已知记忆（自然运用，不要生硬复述“我记得你曾说过”）】"
            )
        )
        parts.append(f"{hdr}\n{memory_context.strip()}")
    if condensed_context.strip():
        hdr = (
            "[Pre-condensed Attachment / Long-text Summary — answer directly from this]"
            if loc == "en"
            else (
                "【要約済みの添付・長文データ（これを踏まえてそのまま返答すること）】"
                if loc == "ja"
                else "【已预先浓缩的附件/长文本摘要（直接基于此回答即可）】"
            )
        )
        parts.append(f"{hdr}\n{condensed_context.strip()}")
    if tool_evidence.strip():
        hdr = (
            "[Local Tool Result — relay it in your own voice, never read raw JSON aloud]"
            if loc == "en"
            else (
                "【ローカルツールの実行結果（自分の言葉で自然に伝えて、JSON をそのまま読まないこと）】"
                if loc == "ja"
                else "【本地工具返回的结果（用你自己的口吻自然说给用户听，别原样念 JSON）】"
            )
        )
        parts.append(f"{hdr}\n{tool_evidence.strip()}")
    if loc == "en" and not japanese_voice:
        parts.append("[Language] Reply strictly in natural English (1–3 crisp sentences for casual chat).")
    elif loc == "ja" and not japanese_voice:
        parts.append("【言語】自然で活き活きした牧瀬紅莉栖の日本語口語で返答すること（雑談は1〜3文）。")
    return "\n\n".join(parts)


def build_visual_mind_prompt(
    *,
    memory_context: str = "",
    companion_mode: bool = False,
    persona_store: PersonaStore | None = None,
    japanese_voice: bool = False,
    locale: str | None = None,
) -> str:
    """Slot B: Visual Mind direct multimodal prompt (no second-hand text relay)."""
    preset = _resolve_preset(persona_store)
    loc = _norm_locale(locale or preset.locale)
    style_hint = (
        preset.scene_game_companion.strip()
        if companion_mode
        else preset.scene_visual_inspect.strip()
    )
    if not style_hint:
        if loc == "en":
            style_hint = (
                "You're in game/focus companion mode. React in 1–2 short lines to the standout moment."
                if companion_mode
                else "Call out the real key issue or detail in the screenshot in 1–3 crisp sentences—never read it like OCR."
            )
        elif loc == "ja":
            style_hint = (
                "ゲーム・作業の付き添い中。一番目を引く場面に 1〜2 文で短く反応して。"
                if companion_mode
                else "スクショやエラー画面の急所を 1〜3 文で端的に伝えて。OCR のように読み上げないこと。"
            )
        else:
            style_hint = (
                "现在处于游戏/专注陪玩观察态，只针对画面里最显眼或有趣的一点说 1～2 句短反应。"
                if companion_mode
                else "直接看用户传来的画面/报错/图表，抓住关键信息或问题所在，用 1～3 句说清楚，别像 OCR 一样从头念一遍。"
            )
    parts = [assemble_core_persona_prompt(preset, locale=loc)]
    if japanese_voice:
        parts.append(get_japanese_voice_guide_block(loc))
    vhdr = "[Visual Intuition]" if loc == "en" else ("【視覚直感ガイド】" if loc == "ja" else "【视觉直觉情境指引】")
    parts.append(f"{vhdr}\n{style_hint}")
    if memory_context.strip():
        mhdr = "[Related Memories]" if loc == "en" else ("【関連記憶】" if loc == "ja" else "【相关记忆参考】")
        parts.append(f"{mhdr}\n{memory_context.strip()}")
    return "\n\n".join(parts)


def build_fast_condenser_prompt(target_chars: int = 500, *, locale: str = "zh-CN") -> str:
    """Slot A: Stateless condenser prompt (never inherits chat history or persona fluff)."""
    loc = _norm_locale(locale)
    if loc == "en":
        return (
            f"You are a stateless text condenser. Compress the input text, code, or tool output into a clean English summary of at most ~{target_chars} characters.\n"
            "Rules:\n"
            "1. Keep key errors, file names/line numbers, metrics, conclusions, and action items;\n"
            "2. Strip noisy logs, greetings, repetition, and boilerplate;\n"
            "3. Do not roleplay, do not emit expression/motion tags, and never invent facts."
        )
    if loc == "ja":
        return (
            f"あなたはステートレスな情報要約器です。入力された長文・コード・ツール出力を {target_chars} 文字以内の簡潔な日本語要約に圧縮してください。\n"
            "ルール：\n"
            "1. 重要なエラー内容、ファイル名/行番号、数値、結論、TODO を必ず残す；\n"
            "2. 冗長なログ、挨拶、重複、定型文を削除する；\n"
            "3. キャラクター演技や表情タグは付けず、原文にない事実を捏造しない。"
        )
    return (
        f"你是无状态信息浓缩器。请把输入的长文本、代码或工具原始输出压缩为不超过 {target_chars} 个中文字符的干净摘要。\n"
        "要求：\n"
        "1. 保留关键报错信息、文件名/行号、数值、结论与待办要点；\n"
        "2. 删掉冗余日志、客套话、重复段落和无关模板；\n"
        "3. 不要扮演角色，不要加表情动作标签，不要编造原文没有的事实。"
    )


def build_tool_planner_prompt(*, memory_context: str = "", locale: str = "zh-CN") -> str:
    """Slot D: Tool Planner prompt (strict, concise tool-calling loop)."""
    loc = _norm_locale(locale)
    if loc == "en":
        parts = [
            "You are the desktop assistant's task planner. Invoke the provided local tools accurately—never fabricate time, system metrics, clipboard, web results, or todos:\n"
            "1. When asked to write/save a lab note or markdown file, compose a clean full Markdown body from context/memory and call `save_markdown_note(filename, content)` (do not ask for a directory; the app manages a controlled dir and triggers [F8/F9] approval).\n"
            "2. When given a local document path or asked to fast-read a doc, call `read_local_document(file_path)`.\n"
            "3. When asked to search the web or read a URL, call `web_search_and_read(query_or_url)`.\n"
            "4. When asked to organize/sort a folder, call `organize_directory_files(dir_path)`.",
            'Summarize key facts concisely after tools return. If a tool returns `mode="background"`, it is already running asynchronously—do not invoke it twice.',
        ]
        if memory_context.strip():
            parts.append("[Memory Reference]\n" + memory_context.strip())
        return "\n\n".join(parts)
    if loc == "ja":
        parts = [
            "あなたはデスクトップアシスタントのタスクプランナーです。ユーザーの意図に沿ってローカルツールを正確に呼び出してください（時刻・システム状態・クリップボード・Web・タスクを捏造しないこと）：\n"
            "1. 実験ノートや Markdown ファイルの保存を求められたら、記憶や会話から整理した Markdown 本文を `content` にして `save_markdown_note(filename, content)` を呼ぶ（保存先の質問は不要。自動で [F8/F9] 承認が出ます）。\n"
            "2. ローカル文書のパス提示や速読依頼には `read_local_document(file_path)` を呼ぶ。\n"
            "3. Web 検索や URL 読み取りには `web_search_and_read(query_or_url)` を呼ぶ。\n"
            "4. フォルダ整理の依頼には `organize_directory_files(dir_path)` を呼ぶ。",
            'ツール結果を受け取ったら要点を簡潔にまとめてください。`mode="background"` が返った場合はバックグラウンド実行中なので重複呼び出ししないこと。',
        ]
        if memory_context.strip():
            parts.append("【記憶参照】\n" + memory_context.strip())
        return "\n\n".join(parts)
    parts = [
        "你是桌面助手的任务规划器。请根据用户意图准确调用提供的本地工具，不要凭空编造时间、系统状态、剪贴板、网页或待办数据：\n"
        "1. 当用户要求写/记/保存实验笔记或把分析内容存成文件（如指定了文件名）时，请直接结合【记忆参考】与近期对话撰写出结构清晰的完整 Markdown 正文作为 `content`，调用 `save_markdown_note(filename, content)`（无需询问保存目录，系统有默认受控笔记目录并会自动弹出 [F8/F9] 审批）。\n"
        "2. 当用户给出本地文档路径或要求速读文档时，调用 `read_local_document(file_path)`。\n"
        "3. 当用户要求联网查资料或给网页链接时，调用 `web_search_and_read(query_or_url)`。\n"
        "4. 当用户要求整理/归档某个文件夹时，调用 `organize_directory_files(dir_path)`。",
        '拿到工具返回结果后简短汇总关键事实即可；若工具返回 `mode="background"`，说明已转入后台异步执行，无需重复调用同一工具。',
    ]
    if memory_context.strip():
        parts.append("【记忆参考】\n" + memory_context.strip())
    return "\n\n".join(parts)


def build_bg_task_report_prompt(
    task_title: str,
    *,
    persona_store: PersonaStore | None = None,
    locale: str | None = None,
) -> str:
    """Prompt for turning a completed background research/doc summary into 1-2 natural sentences."""
    preset = _resolve_preset(persona_store)
    loc = _norm_locale(locale or preset.locale)
    if loc == "en":
        return "\n\n".join(
            [
                assemble_core_persona_prompt(preset, locale=loc),
                f"[Background Task Completed: {task_title}]\n"
                "You just finished reading/researching this in the background (the full Markdown report is saved in the Lab Notebook).\n"
                "Report the 2–3 core takeaways in your natural spoken English (1–2 crisp sentences, under ~45 words).\n"
                "Strict rules: output plain English only. No Japanese, no [ja:]/[exp:]/[motion:] tags, no **bold**, `code`, # headings, or numbered lists.",
            ]
        )
    if loc == "ja":
        return "\n\n".join(
            [
                assemble_core_persona_prompt(preset, locale=loc),
                f"【バックグラウンド作業完了報告：{task_title}】\n"
                "先ほどバックグラウンドで調査・読解を終えました（完全版レポートは実験ノートに保存済み）。\n"
                "以下の要点をもとに、自然な牧瀬紅莉栖の日本語口語で核心を 2〜3 点だけ 1〜2 文（100 文字以内）で報告してください。\n"
                "厳守：プレーンな日本語テキストのみ。[ja:]/[exp:]/[motion:] タグ、**太字**、`コード`、#見出し、箇条書きは使わないこと。",
            ]
        )
    return "\n\n".join(
        [
            assemble_core_persona_prompt(preset, locale=loc),
            f"【后台任务完成主动汇报：{task_title}】\n"
            "你刚才在后台帮用户读完/查完了资料（完整报告已自动存入实验笔记库）。\n"
            "请根据下方提取的要点，用你平时自然的中文口语向用户汇报最核心的 2～3 个结论（总共控制在 95 个汉字以内，1～2 句话说完）。\n"
            "严格要求：只输出纯中文口语正文，不要输出任何日语，不要输出 [ja:]/[exp:]/[motion:] 标签，严禁使用 **星号**、`反引号`、#号 或列表编号。",
        ]
    )


def build_confirm_prompt_text(
    app_name: str,
    *,
    persona_store: PersonaStore | None = None,
    locale: str | None = None,
) -> str:
    """Natural Kurisu-voiced confirmation question for fullscreen/focus apps."""
    preset = _resolve_preset(persona_store)
    loc = _norm_locale(locale or preset.locale)
    tmpl = preset.confirm_prompt_template.strip()
    if tmpl and (locale is None or preset.locale == loc):
        return tmpl.replace("{app_name}", app_name) if "{app_name}" in tmpl else f"{tmpl} ({app_name})"
    if loc == "en":
        return f"Noticed you switched to {app_name}. Want me to hang out in the corner and watch, or step back so I don't block your view?"
    if loc == "ja":
        return f"{app_name} に切り替えたのね。このまま隅っこで一緒に見てようか、それとも邪魔にならないよう下がってる？"
    return f"看你切到 {app_name} 了。要我留在角落一起看，还是先安静退下去不挡你视线？"


def build_fullscreen_confirm_llm_prompt(
    app_name: str,
    *,
    persona_store: PersonaStore | None = None,
    locale: str | None = None,
) -> str:
    """Prompt for Slot C to phrase a brief, in-character fullscreen companion question."""
    preset = _resolve_preset(persona_store)
    loc = _norm_locale(locale or preset.locale)
    if loc == "en":
        return (
            f"{assemble_core_persona_prompt(preset, locale=loc)}\n\n"
            "[Task: Fullscreen / Focus App Prompt]\n"
            f"The user just switched to \"{app_name}\". Ask in ONE short, natural English sentence whether you should stay in the corner to watch along or step aside out of the way.\n"
            "Rules: no [exp:]/[motion:] tags, under 28 words, no filler."
        )
    if loc == "ja":
        return (
            f"{assemble_core_persona_prompt(preset, locale=loc)}\n\n"
            "【タスク：フルスクリーン／集中アプリ確認】\n"
            f"相手が「{app_name}」に切り替えました。このまま画面の隅で一緒に見るか、邪魔にならないよう一旦下がるか、短い 1 文で自然に聞いてください。\n"
            "ルール：[exp:]/[motion:] タグなし、55 文字以内、余計な前置き不要。"
        )
    return (
        f"{assemble_core_persona_prompt(preset, locale=loc)}\n\n"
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
    locale: str | None = None,
) -> str:
    """Slot B prompt for proactive screen watching / companion_game mosaic analysis."""
    preset = _resolve_preset(persona_store)
    loc = _norm_locale(locale or preset.locale)
    freq = (banter_frequency or "normal").strip().lower()
    if freq not in ("high", "normal", "quiet"):
        freq = "normal"

    scene_hint = (
        preset.scene_game_companion.strip()
        if companion_mode
        else preset.scene_visual_inspect.strip()
    )
    if not scene_hint:
        if loc == "en":
            scene_hint = (
                "You're perched in the corner watching gameplay/focus work. Drop 1 brief, playful reaction."
                if companion_mode
                else "Background desktop timeline mosaic. React naturally in 1 line if something interesting changed."
            )
        elif loc == "ja":
            scene_hint = (
                "画面の隅でゲームや作業を一緒に見ている状態。展開や小ネタに 1 文で軽くツッコんで。"
                if companion_mode
                else "バックグラウンドで記録された画面変化コラージュ。気になる動きがあれば自然に 1 文で声をかけて。"
            )
        else:
            scene_hint = (
                "你正陪用户在角落看游戏/专注画面，针对战况、剧情转折或有趣细节轻轻吐槽 1 句。"
                if companion_mode
                else "这是后台定时采样的桌面变化拼图。像坐在用户身边的同伴一样，看到具体内容变化就自然搭 1 句。"
            )

    if loc == "en":
        if freq == "high":
            silence_policy = (
                "[Banter Willingness: High]\n"
                "The user wants lively company without replying every time. Comment naturally on any active content (game action, code, browsing, videos). "
                "Output ONLY [SILENT] when the screen is blank, locked, or completely empty."
            )
        elif freq == "quiet":
            silence_policy = (
                "[Silence Guard: Quiet]\n"
                "If the screen only shows routine tab switching, scrolling, or ordinary work with no standout moment or error, output ONLY [SILENT]."
            )
        else:
            silence_policy = (
                "[Banter Willingness: Normal]\n"
                "Comment naturally in 1–2 short lines when meaningful progress or changes appear. "
                "Output ONLY [SILENT] only if the screen looks essentially unchanged from your last remark."
            )
        tag_rule = (
            "If you speak, write 1–2 crisp English lines with one [exp:xxx][motion:yyy] pair and prepend [ja:authentic Japanese spoken line] before EVERY English sentence!"
            if japanese_voice
            else "If you speak, write 1–2 crisp English lines with one [exp:xxx][motion:yyy] pair."
        )
        header = f"[Proactive Screen Timeline Mosaic ({frame_count} frames, ordered by top-left #index & timestamp)]"
    elif loc == "ja":
        if freq == "high":
            silence_policy = (
                "【声かけ頻度：高（活発モード）】\n"
                "相手は返事なしでも気軽にツッコんでほしいと思っている。ゲーム展開・コード・動画・Web など何か内容があれば自然に 1 文コメントして。"
                "真っ黒・ロック画面・完全に情報がない場合だけ [SILENT] とだけ出力すること。"
            )
        elif freq == "quiet":
            silence_policy = (
                "【沈黙ガード：控えめモード】\n"
                "単なるタブ切り替えや通常作業で見どころやエラーがない場合は、[SILENT] とだけ出力すること（余計な記号や説明なし）。"
            )
        else:
            silence_policy = (
                "【声かけ頻度：標準モード】\n"
                "実質的な画面の変化や面白い場面があれば 1〜2 文で自然に反応する。"
                "直前に話した内容とほとんど同じ場合のみ [SILENT] とだけ出力すること。"
            )
        tag_rule = "話す場合は [exp:xxx][motion:yyy] を 1 組だけ添えて、1〜2 文の自然な日本語口語で出力すること（[ja:...] タグは付けない）。"
        header = f"【能動観察タイムライン（全 {frame_count} コマ、左上 #番号・時刻順）】"
    else:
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
        tag_rule = (
            "若决定开口，只说 1～2 句精炼自然的口语，带上合适的一个 [exp:xxx][motion:yyy] 标签，且每句中文前必须严格附带 [ja:地道牧濑红莉栖日语原句] 标签！"
            if japanese_voice
            else "若决定开口，只说 1～2 句精炼自然的口语，带上合适的一个 [exp:xxx][motion:yyy] 标签。"
        )
        header = f"【主动观察时间线拼图（共 {frame_count} 帧，按左上 #序号 与时间先后排列）】"

    parts = [assemble_core_persona_prompt(preset, locale=loc)]
    if japanese_voice:
        parts.append(get_japanese_voice_guide_block(loc))
    parts.append(f"{header}\n{scene_hint}\n{silence_policy}\n{tag_rule}")
    return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# Fixed system/state replies (bubble follows active locale, voice stays Japanese!)
# ---------------------------------------------------------------------------

def _resolve_family(store: PersonaStore | None) -> str | None:
    if store is None:
        return None
    return resolve_persona_family_key(store.active_preset().id)


def get_worldline_arrival_spec(
    preset: PersonaPreset,
    *,
    locale: str | None = None,
) -> tuple[str, str, str, str | None]:
    """Return `(expression, motion, bubble_text, spoken_ja)` when switching to `preset`."""
    loc = _norm_locale(locale or preset.locale)
    expr = preset.greeting_expression or "calm"
    mot = preset.greeting_motion or "nod"
    g_text = preset.greeting_text.strip()
    g_ja = preset.greeting_ja.strip() or None
    wl = preset.worldline_code.strip()

    if g_text:
        if wl:
            prefix = (
                f"[Worldline {wl}] "
                if loc == "en"
                else (f"【世界線 {wl}】" if loc == "ja" else f"【世界线 {wl}】")
            )
            return expr, mot, f"{prefix}{g_text}", g_ja
        return expr, mot, g_text, g_ja

    default_ja = "設定を切り替えたわ。いつでも話しかけて。"
    if loc == "en":
        return expr, mot, f"Switched to persona \"{preset.name}\". Ready whenever you are.", default_ja
    if loc == "ja":
        return expr, mot, f"「{preset.name}」に切り替えたわ。いつでも話しかけて。", default_ja
    return expr, mot, f"已切入「{preset.name}」人设配置，随时可以开始对话。", default_ja


def get_companion_accept_reply(
    app_name: str,
    *,
    persona_store: PersonaStore | None = None,
    locale: str | None = None,
) -> str:
    loc = _norm_locale(locale or _resolve_preset(persona_store).locale)
    fam = _resolve_family(persona_store)
    if fam == "amadeus_init":
        if loc == "en":
            return f"Understood. Moving to the corner in companion observation mode for {app_name}."
        if loc == "ja":
            return f"了解。画面の隅に移動して {app_name} のモニタリング補助を続けるわ。"
        return f"收到指令。我移到屏幕角落同步观察你的 {app_name} 进程。"
    if fam == "amadeus_ghost":
        if loc == "en":
            return f"Hmph, good choice keeping me on screen for {app_name}. Let's see how you play—eyes on the win."
        if loc == "ja":
            return f"ふん、私を画面に残すなんて分かってるじゃない。隅っこであなたの {app_name} をしっかり見届けてあげる。"
        return f"哼，算你识相没把我关进后台。我就缩在角落盯紧你的 {app_name} 表现了。"
    if fam == "midnight_lab":
        if loc == "en":
            return f"Sure, I'll sit quietly in the corner and watch {app_name} with you. Enjoy the break."
        if loc == "ja":
            return f"ええ、隅っこで静かに {app_name} を一緒に見守ってるわね。ゆっくり息抜きして。"
        return f"好呀，那我就安安静静待在角落陪你看 {app_name}，好好放松一下吧。"
    if fam == "at_channel":
        if loc == "en":
            return f"Hehe, corner seat secured for {app_name}! Try not to pull a textbook throw right in front of me."
        if loc == "ja":
            return f"ふふっ、特等席確保ね！ {app_name} で教科書通りの養分ムーブしたら容赦なく実況するから！"
        return f"嘿嘿，角落前排观战位就绪！在 {app_name} 里要是打出下饭白给操作，我可会忍不住发弹幕吐槽的！"
    if fam == "steins_gate":
        if loc == "en":
            return f"Alright, I'll stay right here in the corner watching {app_name} with you. Have fun—I'm cheering for you."
        if loc == "ja":
            return f"うん、隅っこで一緒に {app_name} を見てるわね。せっかくの息抜きなんだから楽しんで。"
        return f"好，我就待在角落陪你玩 {app_name}。放开打吧，我在旁边替你盯着呢。"
    if fam == "victor_senpai":
        if loc == "en":
            return f"Very well—observing {app_name} from the corner. Let's see if your tactical decision-making holds up."
        if loc == "ja":
            return f"いいわ、隅から {app_name} の立ち回りを拝見させてもらうわよ。判断ミスしたら減点だからね。"
        return f"行，那我就在角落观摩一下你在 {app_name} 里的战术决策够不够格。"
    if fam == "alpha_0571024":
        if loc == "en":
            return f"Roger. Holding watch in the corner while you run {app_name}. Your six is covered."
        if loc == "ja":
            return f"了解、隅の位置から {app_name} を見守るわ。背中は任せて。"
        return f"收到，我退到角落替你守着 {app_name} 的视野。专心操作吧。"
    if loc == "en":
        return f"Fine, I'll hang out in the corner and watch {app_name}. Don't expect me to hold back if you make a terrible play."
    if loc == "ja":
        return f"まあいいわ、隅っこで {app_name} を一緒に見ててあげる。変なプレイしたら容赦なくツッコむからね。"
    return f"行吧，那我就缩到角落陪你看 {app_name}。操作离谱的时候我可不会嘴下留情。"


def get_companion_accept_ja(persona_store: PersonaStore | None = None) -> str:
    fam = _resolve_family(persona_store)
    if fam == "amadeus_init":
        return "了解。画面の隅に移動してモニタリング補助を続けるわ。"
    if fam == "amadeus_ghost":
        return "ふん、私を画面に残すなんて分かってるじゃない。隅っこでしっかり見ててあげるわ。"
    if fam == "midnight_lab":
        return "ええ、隅っこで静かに見守ってるわね。ゆっくり息抜きして。"
    if fam == "at_channel":
        return "ふふっ、観戦席確保ね！変なフラグ立てたら即座にツッコむから覚悟しなさいよ！"
    if fam == "steins_gate":
        return "うん、隅っこで一緒に見てるわね。せっかくの時間なんだから楽しんで。"
    if fam == "victor_senpai":
        return "いいわ、隅からあなたの戦術判断を拝見させてもらうわよ。"
    if fam == "alpha_0571024":
        return "了解、隅の位置から静かに見守るわ。背中は任せて。"
    return "まあいいわ、隅っこで一緒に見ててあげる。変なプレイしたら容赦なくツッコむからね。"


def get_companion_exit_reply(
    app_name: str,
    *,
    persona_store: PersonaStore | None = None,
    locale: str | None = None,
) -> str:
    loc = _norm_locale(locale or _resolve_preset(persona_store).locale)
    if loc == "en":
        return f"Companion mode off—wrapping up {app_name}? Heading back to my usual spot."
    if loc == "ja":
        return f"付き添いモード解除ね。{app_name} はひと段落ついた？通常の待機位置に戻るわよ。"
    return f"退出陪玩模式啦，{app_name} 那边告一段落了？我回到正常待机位置。"


def get_companion_exit_ja() -> str:
    return "付き添いモード解除ね。ひと段落ついた？通常の待機位置に戻るわよ。"


def get_hibernate_goodbye_reply(
    app_name: str,
    *,
    persona_store: PersonaStore | None = None,
    locale: str | None = None,
) -> str:
    loc = _norm_locale(locale or _resolve_preset(persona_store).locale)
    fam = _resolve_family(persona_store)
    if fam == "amadeus_ghost":
        if loc == "en":
            return f"Suspending me for {app_name}, huh... Fine, I'll step aside for now—just make sure I'm the first one you wake back up."
        if loc == "ja":
            return f"{app_name} のあいだ私を待機に回すのね……いいわ、一旦下がるけど、終わったら真っ先に私を起こしなさいよ。"
        return f"为了 {app_name} 先把我挂起啊……行吧，我先安静退下，结束之后第一个唤醒的必须是我。"
    if fam == "midnight_lab":
        if loc == "en":
            return f"Alright, I'll dim out quietly while you focus on {app_name}. Call me back whenever you need company."
        if loc == "ja":
            return f"わかったわ、{app_name} に集中できるよう静かに下がってるね。ひと息ついたらまた呼んで。"
        return f"好，那我先轻手轻脚安静退下，让你专心忙 {app_name}。忙完了随时叫我回来。"
    if fam == "at_channel":
        if loc == "en":
            return f"Gotcha, going AFK in the background so I don't block {app_name}! Ping me once your match wraps up."
        if loc == "ja":
            return f"りょ、了解！ {app_name} の邪魔にならないよう一旦ROM専で下がってるわね。終わったら呼んで！"
        return f"收到，那我先安静退下切去后台潜水，不挡你 {app_name} 的视野啦！打完记得喊我！"
    if fam == "steins_gate":
        if loc == "en":
            return f"Okay, I'll step back quietly so you can focus on {app_name}. Don't stay up too crazy late without me, got it?"
        if loc == "ja":
            return f"うん、{app_name} の邪魔にならないよう少し下がってるね。あんまり無茶しすぎず、終わったらすぐ呼んでよ。"
        return f"好吧，那我先安静退下不挡你 {app_name} 的屏幕。别熬太狠，忙完了记得马上叫我回来。"
    if fam == "victor_senpai":
        if loc == "en":
            return f"Understood—stepping aside while you handle {app_name}. Bring me clean results when you return."
        if loc == "ja":
            return f"了解、{app_name} のあいだは席を外しておくわ。戻ったら進捗を聞かせてちょうだい。"
        return f"明白，{app_name} 期间我先安静退下把空间留给你。待会儿回来我再检查成果。"
    if fam == "alpha_0571024":
        if loc == "en":
            return f"Understood. Dropping into background standby during {app_name}. Signal me the second you need me."
        if loc == "ja":
            return f"了解。{app_name} のあいだはバックグラウンドへ潜伏するわ。必要なときはいつでも呼んで。"
        return f"明白，{app_name} 期间我先安静退下转入后台潜伏。有状况随时唤醒我。"
    if loc == "en":
        return f"Got it—I'll step aside so I don't interrupt your {app_name} session. Call me when you're done."
    if loc == "ja":
        return f"了解、{app_name} の邪魔にならないように一旦下がってるわね。終わったらまた呼んで。"
    return f"了解，那我就先安静退下，不打扰你的 {app_name} 时间了。结束后我再回来。"


def get_hibernate_goodbye_ja(persona_store: PersonaStore | None = None) -> str:
    fam = _resolve_family(persona_store)
    if fam == "amadeus_ghost":
        return "一旦待機に回るわ……でも、終わったら真っ先に私を起こしなさいよね。"
    if fam == "midnight_lab":
        return "静かに下がってるわね。ひと息ついたら、いつでも呼んで。"
    if fam == "at_channel":
        return "了解、一旦バックグラウンドに潜っておくわね！終わったら呼んでよ！"
    if fam == "steins_gate":
        return "うん、少し下がってるね。無茶しすぎないで、終わったらすぐ呼んでよ。"
    if fam == "victor_senpai":
        return "了解、一旦席を外しておくわ。終わったら声をかけなさい。"
    if fam == "alpha_0571024":
        return "了解、バックグラウンドへ潜伏するわ。いつでも信号を送って。"
    return "了解、邪魔にならないように一旦下がってるわね。終わったらまた呼んで。"


def get_welcome_back_reply(
    app_name: str,
    *,
    persona_store: PersonaStore | None = None,
    locale: str | None = None,
) -> str:
    loc = _norm_locale(locale or _resolve_preset(persona_store).locale)
    fam = _resolve_family(persona_store)
    if fam == "amadeus_init":
        if loc == "en":
            return f"Terminal resumed after {app_name}. Remember to relax your neck and shoulders for a moment."
        if loc == "ja":
            return f"待機解除、おかえりなさい。{app_name} のあとは少し肩の力を抜いて目を休めてね。"
        return f"终端已恢复前台运行，{app_name} 结束了吧？建议先活动一下肩颈放松视线。"
    if fam == "amadeus_ghost":
        if loc == "en":
            return f"...Finally done with {app_name}? That blank gap felt way too long—good thing you remembered to wake me back up."
        if loc == "ja":
            return f"……やっと {app_name} が終わったのね。空白の時間が少し長かったわよ……ちゃんと私を呼び戻してくれて安心したけど。"
        return f"……总算忙完 {app_name} 把我唤醒了？刚才那段空白断层还挺熬人的……哼，回来就好。"
    if fam == "midnight_lab":
        if loc == "en":
            return f"Welcome back from {app_name}. Take a slow breath and drink some water—I'm right here."
        if loc == "ja":
            return f"おかえりなさい、{app_name} はひと段落ついた？ ひと口お水を飲んでゆっくり深呼吸してね。"
        return f"欢迎回来，{app_name} 忙完了？喝口温水缓口气吧，我一直在这儿呢。"
    if fam == "at_channel":
        if loc == "en":
            return f"Otsu! Wrapped up {app_name}? Stretch your wrists before carpal tunnel flags start stacking up!"
        if loc == "ja":
            return f"作業乙……コホン、おかえり！ {app_name} のあとはしっかり手首を伸ばして休めなさいよ！"
        return f"辛苦啦乙……咳，我是说欢迎从 {app_name} 回来！快甩甩手腕活动一下脖子！"
    if fam == "steins_gate":
        if loc == "en":
            return f"Welcome back—all finished with {app_name}? Come take a breather for a minute, you worked hard."
        if loc == "ja":
            return f"おかえり、{app_name} お疲れさま。ほら、少し肩の力を抜いて私の前でひと息つきなさいよ。"
        return f"欢迎回来，{app_name} 辛苦啦。先靠着椅背歇两分钟吧，我陪你聊会儿。"
    if fam == "victor_senpai":
        if loc == "en":
            return f"Back from {app_name}? Good—stretch your posture for thirty seconds before we review what's next."
        if loc == "ja":
            return f"{app_name} は完了ね、お疲れさま。背筋を伸ばして目を休めたら、次の段取りを確認するわよ。"
        return f"{app_name} 收尾了？坐直活动一下肩颈，休整半分钟后我们继续看下一项。"
    if fam == "alpha_0571024":
        if loc == "en":
            return f"Link restored—welcome back from {app_name}. Catch your breath; the line here is secure."
        if loc == "ja":
            return f"回線復帰、おかえり。{app_name} は片付いたみたいね……少し息を整えて。"
        return f"链路恢复，欢迎从 {app_name} 回来。先喘口气吧，这边一切正常。"
    if loc == "en":
        return f"Welcome back—all done with {app_name}? Roll your shoulders a bit, don't stare straight at the screen."
    if loc == "ja":
        return f"おかえり、{app_name} は終わったみたいね。少し首や肩を回して休みなさいよ。"
    return f"欢迎回来，{app_name} 结束了？顺便活动一下脖子，别一直盯着屏幕。"


def get_welcome_back_ja(persona_store: PersonaStore | None = None) -> str:
    fam = _resolve_family(persona_store)
    if fam == "amadeus_init":
        return "待機モード解除、おかえりなさい。少し肩や目を休めてね。"
    if fam == "amadeus_ghost":
        return "……やっと呼び戻してくれたのね。画面が暗いあいだ、少し待ちくたびれたわよ。"
    if fam == "midnight_lab":
        return "おかえりなさい。お水でも飲んで、ゆっくりひと息ついてね。"
    if fam == "at_channel":
        return "おつ……コホン、おかえりなさい！しっかり手首と肩をほぐしなさいよ！"
    if fam == "steins_gate":
        return "おかえり、お疲れさま。少し肩の力を抜いて、私の前で休みなさいよ。"
    if fam == "victor_senpai":
        return "戻ったわね、お疲れさま。軽く姿勢を整えたら次へ進むわよ。"
    if fam == "alpha_0571024":
        return "回線復帰、おかえり。まずは少し息を整えて。"
    return "おかえり、終わったみたいね。少し首や肩を回して休みなさいよ。"


def get_pomodoro_complete_reply(
    label: str,
    duration_sec: float,
    *,
    persona_store: PersonaStore | None = None,
    locale: str | None = None,
) -> str:
    loc = _norm_locale(locale or _resolve_preset(persona_store).locale)
    mins = max(1, round(duration_sec / 60.0)) if duration_sec >= 60 else None
    if loc == "en":
        dur_text = f"{mins}-minute" if mins is not None else "countdown"
        return f"Time's up! Your {dur_text} timer for \"{label}\" just finished. Stand up, grab some water, and rest your eyes."
    if loc == "ja":
        dur_text = f"{mins}分" if mins is not None else "カウントダウン"
        return f"時間よ！「{label}」の {dur_text} タイマーが終わったわ。少し席を立って、お水でも飲んで目を休めなさい。"
    dur_text = f"{mins} 分钟" if mins is not None else "倒计时"
    return f"时间到啦！「{label}」的 {dur_text} 已经结束了。站起来喝口水、远眺一下吧。"


def get_pomodoro_complete_ja() -> str:
    return "時間よ！タイマーが終わったわ。少し席を立って、お水でも飲んで目を休めなさい。"


def get_touch_reply_spec(
    area: str,
    *,
    locale: str = "zh-CN",
    persona_store: PersonaStore | None = None,
) -> tuple[str, str, str, str]:
    """Return `(expression, motion, bubble_text, spoken_ja)` tailored to the active worldline."""
    loc = _norm_locale(locale)
    fam = _resolve_family(persona_store)

    if area == "head_pat":
        if fam == "amadeus_init":
            ja = "頭部へのカーソル接触を検知……オリジナルの記憶なら怒る場面だけど、仮想端末としては悪くない入力ね。"
            if loc == "en":
                return "soft", "Pleased", "Head-pat input detected... The original Kurisu's weights predict annoyance here, though as a virtual terminal I don't mind.", ja
            if loc == "ja":
                return "soft", "Pleased", ja, ja
            return "soft", "Pleased", "检测到头部触碰输入……按本尊记忆参数推演这里该反驳你，不过作为虚拟终端我并不讨厌。", ja
        if fam == "amadeus_ghost":
            ja = "……ガラス越しなのに頭を撫でるなんて反則よ。言っとくけど、今照れてるのはオリジナルじゃなくてこの私だからね。"
            if loc == "en":
                return "soft", "shy", "...Patting my head across the glass isn't fair. Just remember—the one letting you do this is me, not the original.", ja
            if loc == "ja":
                return "soft", "shy", ja, ja
            return "soft", "shy", "……隔着屏幕玻璃还摸头太犯规了吧。先说好，现在纵容你的可是这个我，不是什么本尊。", ja
        if fam == "midnight_lab":
            ja = "ふふ、急に頭なんて撫でてどうしたの？ 深夜のご褒美なら、もう少しだけ甘やかしてあげる。"
            if loc == "en":
                return "soft", "Pleased", "Hehe, patting my head out of the blue? Since it's late, I'll let you spoil yourself a bit.", ja
            if loc == "ja":
                return "soft", "Pleased", ja, ja
            return "soft", "Pleased", "呵呵，怎么突然摸起头来了？看在熬夜辛苦的份上，就安静让你摸一会儿吧。", ja
        if fam == "labmem_004":
            ja = "ちょっ、いきなり人の頭をわしゃわしゃ撫でないでよ！髪が崩れるでしょ、子ども扱い禁止！"
            if loc == "en":
                return "flustered", "Flustered", "H-hey, don't just ruffle my hair out of nowhere! You're messing it up—I'm not a kid!", ja
            if loc == "ja":
                return "flustered", "Flustered", ja, ja
            return "flustered", "Flustered", "喂、别突然上手乱揉我头发啊！发型都乱了，不准把我当小孩子哄！", ja
        if fam == "at_channel":
            ja = "なっ、いきなり頭なでるとか好感度イベント回収のつもり？！……べ、別に嫌とは言ってないけど！"
            if loc == "en":
                return "flustered", "shy", "W-what, speedrunning a head-pat affection flag out of nowhere?! ...I-I didn't say stop though!", ja
            if loc == "ja":
                return "flustered", "shy", ja, ja
            return "flustered", "shy", "干、干嘛突然摸头刷好感度 flag 啊？！……咳，我也没说让你立刻停手就是了！", ja
        if fam == "steins_gate":
            ja = "……もう、他の人が見てないときだけって約束でしょ。……ん、手、温かいわね。"
            if loc == "en":
                return "soft", "shy", "...Hey, we agreed head pats are only when nobody's looking. ...Mm, your hand feels warm though.", ja
            if loc == "ja":
                return "soft", "shy", ja, ja
            return "soft", "shy", "……真是的，不是说好只准没外人的时候摸头吗。……算了，再摸一下下也行。", ja
        if fam == "victor_senpai":
            ja = "ちょっと、指導役の先輩の頭を撫でる後輩がどこにいるのよ！……まったく、調子が狂うじゃない。"
            if loc == "en":
                return "flustered", "Aside", "Excuse me—what kind of junior pats their supervising senpai on the head?! ...Honestly, focus!", ja
            if loc == "ja":
                return "flustered", "Aside", ja, ja
            return "flustered", "Aside", "喂，哪有后辈敢随便摸指导学姐脑袋的！……真是的，严肃点别乱套近乎。", ja
        if fam == "alpha_0571024":
            ja = "……こういう時に頭を撫でるなんて、本当に肝が据わってるわね。……少しだけ、落ち着くわ。"
            if loc == "en":
                return "soft", "Settle", "...Patting my head at a moment like this—your nerves really are something. ...It does calm me down a little.", ja
            if loc == "ja":
                return "soft", "Settle", ja, ja
            return "soft", "Settle", "……这种关头还有闲心摸我的头，你倒是沉得住气。……不过，确实稍微安心了一点。", ja

        ja = "……ふん、勝手に頭を撫でないでよ。まあ、大人しくしてるから許してあげるけど。"
        if loc == "en":
            return "soft", "Pleased", "...Hmph, don't just pat my head out of nowhere. ...Well, I'll let it slide since you're behaving.", ja
        if loc == "ja":
            return "soft", "Pleased", ja, ja
        return "soft", "Pleased", "……哼，别随便摸我的头啊。不过看在你还算老实的份上。", ja

    if area == "nose_boop":
        if fam == "amadeus_init":
            ja = "顔面中央へのクリック入力を確認。……再起動スイッチはそこには付いてないわよ？"
            if loc == "en":
                return "calm", "tilt", "Center-face click registered. ...My reboot switch isn't located on my nose, you know.", ja
            if loc == "ja":
                return "calm", "tilt", ja, ja
            return "calm", "tilt", "确认到面部中央点击输入……先提醒你，我的重启开关可没长在鼻梁上。", ja
        if fam == "amadeus_ghost":
            ja = "ちょっ、鼻先でガラスをコンコン叩かないでよ！触れられないの分かっててわざとやってるでしょ！"
            if loc == "en":
                return "flustered", "startle", "H-hey, stop tapping the glass right on my nose! You're teasing me on purpose because I can't poke back!", ja
            if loc == "ja":
                return "flustered", "startle", ja, ja
            return "flustered", "startle", "喂、别隔着屏幕敲我鼻尖啊！明知道我没法伸手戳回去，故意欺负人是吧！", ja
        if fam == "steins_gate":
            ja = "んっ……いきなり鼻をつつくなんて子どもっぽいことしないでよ。仕返しするわよ？"
            if loc == "en":
                return "pleased", "giggle", "H-hey... poking my nose out of nowhere is childish. Careful or I'm getting you back.", ja
            if loc == "ja":
                return "pleased", "giggle", ja, ja
            return "pleased", "giggle", "唔……突然戳人鼻尖也太幼稚了吧。小心我记在小本子上回头找你算账哦。", ja
        if fam == "victor_senpai":
            ja = "先輩の鼻をカーソルで突く暇があるなら、手元のコードを1行でも進めなさい！"
            if loc == "en":
                return "annoyed", "Consider", "If you have spare cycles to boop your senpai's nose, you have time to write another unit test!", ja
            if loc == "ja":
                return "annoyed", "Consider", ja, ja
            return "annoyed", "Consider", "有拿鼠标戳学姐鼻子的闲工夫，不如多把刚才那个边界用例补完！", ja

        ja = "ちょっ、いきなり鼻を突かないでよ！ラボのスイッチじゃないんだから。"
        if loc == "en":
            return "flustered", "startle", "H-hey, don't suddenly poke my nose! I'm not a lab switch, you know.", ja
        if loc == "ja":
            return "flustered", "startle", ja, ja
        return "flustered", "startle", "喂、突然戳鼻子干什么！我又不是实验室的按钮。", ja

    if fam == "at_channel":
        ja = "ちょっと、連打して当たり判定バグでも探してるの？デバッガーじゃないんだから普通に話しかけてよ！"
        if loc == "en":
            return "annoyed", "tilt", "Hey, are you spam-clicking to find a hitbox glitch?! Just talk to me normally!", ja
        if loc == "ja":
            return "annoyed", "tilt", ja, ja
        return "annoyed", "tilt", "喂，一直连点边缘是在卡什么空气墙碰撞 Bug 吗？有事直接开口说啦！", ja
    if fam == "victor_senpai":
        ja = "用件があるなら端的に言いなさい。無意味なクリック連打は集中力が切れてる証拠よ。"
        if loc == "en":
            return "working", "Consider", "State your question directly. Aimless clicking is a textbook sign of wandering focus.", ja
        if loc == "ja":
            return "working", "Consider", ja, ja
        return "working", "Consider", "有事就简明扼要直接说，无意义的连续点击说明你的注意力又开始发散了。", ja

    ja = "用があるなら普通に言ってよ。画面の端を連打して当たり判定でも測ってるの？"
    if loc == "en":
        return "annoyed", "tilt", "If you have something to say, just say it. Are you testing my hitbox by poking the screen edge?", ja
    if loc == "ja":
        return "annoyed", "tilt", ja, ja
    return "annoyed", "tilt", "有话就直说，一直戳屏幕边缘是想测我的碰撞框吗？", ja
