/**
 * Compile-time strongly-typed trilingual i18n dictionary (zh-CN / en / ja).
 * Missing keys in EN or JA fail TypeScript compilation immediately.
 * Pure text interpolation only — zero innerHTML and zero heavy dependencies.
 */

export type SupportedLocale = 'zh-CN' | 'en' | 'ja';
export type LocalePreference = 'auto' | SupportedLocale;

export function resolveSystemLocale(osLocale?: string | null): SupportedLocale {
  const norm = String(osLocale || '')
    .trim()
    .toLowerCase();
  if (norm.startsWith('zh')) return 'zh-CN';
  if (norm.startsWith('ja')) return 'ja';
  return 'en';
}

export function normalizeLocalePreference(raw: unknown): LocalePreference {
  const v = String(raw || '').trim();
  if (v === 'auto' || v === 'zh-CN' || v === 'en' || v === 'ja') return v;
  const low = v.toLowerCase();
  if (low.startsWith('zh')) return 'zh-CN';
  if (low.startsWith('ja')) return 'ja';
  if (low.startsWith('en')) return 'en';
  return 'auto';
}

export function normalizeSupportedLocale(
  raw: unknown,
  fallback: SupportedLocale = 'zh-CN'
): SupportedLocale {
  const v = String(raw || '').trim();
  if (v === 'zh-CN' || v === 'en' || v === 'ja') return v;
  const low = v.toLowerCase();
  if (low.startsWith('zh')) return 'zh-CN';
  if (low.startsWith('ja')) return 'ja';
  if (low.startsWith('en')) return 'en';
  return fallback;
}

const ZH_CN_MESSAGES = {
  // ---- Tray ----
  'tray.tooltip': 'Kurisu 04 · Amadeus 桌面助手',
  'tray.header': 'Kurisu 04 · Amadeus 桌面助手',
  'tray.backend.managed': '后端核心：已托管运行 (18765)',
  'tray.backend.external': '后端核心：已连接外部服务 (18765)',
  'tray.backend.starting': '后端核心：正在启动…',
  'tray.backend.disabled': '后端核心：独立预览模式',
  'tray.backend.disconnected': '后端核心：未连接（离线兜底）',
  'tray.reconnectBackend': '重新连接 / 拉起后端核心',
  'tray.openInput': '打开聊天框{suffix}',
  'tray.closeInput': '收起聊天框{suffix}',
  'tray.notebook': 'Amadeus 实验笔记与历史…{suffix}',
  'tray.persona.menu': '🎭 世界线人设 ({current})',
  'tray.persona.customTag': '自定义',
  'tray.settings.persona': '人设与提示词调校…',
  'tray.settings.api': 'API 与模型分工设置…',
  'tray.settings.audio': '语音与听觉设置（TTS / STT）…',
  'tray.settings.memory': '记忆库查看与调整…',
  'tray.settings.tools': '实用工具与安全设置…',
  'tray.language.menu': '🌐 Language / 语言 / 言語 ({current})',
  'tray.language.auto': 'Auto (跟随系统)',
  'tray.language.zh': '简体中文',
  'tray.language.en': 'English',
  'tray.language.ja': '日本語',
  'tray.fps.menu': '帧率模式 (当前 {fps} FPS)',
  'tray.fps.60': '60 FPS (丝滑)',
  'tray.fps.30': '30 FPS (省电/游戏低占)',
  'tray.lockClickThrough': '位置锁定（全穿透防误触）',
  'tray.proactiveScreen': '主动看屏陪伴（内存差分零落盘）',
  'tray.banter.menu': '看屏吐槽频率 (当前：{freq})',
  'tray.banter.high': '高频活泼（约 25~35 秒，热络互动）',
  'tray.banter.normal': '标准自然（约 40~65 秒，默认推荐）',
  'tray.banter.quiet': '安静克制（约 90~180 秒，专注陪伴）',
  'tray.banter.short.high': '高频活泼',
  'tray.banter.short.normal': '标准自然',
  'tray.banter.short.quiet': '安静克制',
  'tray.voice.menu': '语音模式 (当前：{mode})',
  'tray.voice.bubble': '纯气泡字幕（0 显存）',
  'tray.voice.fish': 'Fish Audio（在线流式）',
  'tray.voice.sovits': 'GPT-SoVITS（本地独显）',
  'tray.voice.short.bubble': '纯气泡',
  'tray.voice.short.fish': 'Fish Audio',
  'tray.voice.short.sovits': 'GPT-SoVITS',
  'tray.stt.menu': '语音听写 (STT：{status})',
  'tray.stt.off': '关闭（零麦克风占用）',
  'tray.stt.auto': '自动识别（外放抗干扰全双工）',
  'tray.stt.ptt': '按键说话（PTT · 按住说松手发）',
  'tray.stt.short.off': '关闭',
  'tray.stt.short.auto': '自动识别',
  'tray.stt.short.ptt': '按键说话',
  'tray.resetView': '重置人物位置与缩放',
  'tray.moveToCorner': '退居右下角',
  'tray.exitCompanion': '退出游戏陪玩模式（恢复常规交互）',
  'tray.wakeRestore': '唤醒红莉栖（恢复显示{suffix}）',
  'tray.sleepHibernate': '让红莉栖先安静暂退（0 GPU{suffix}）',
  'tray.mockPanel': '本地 Mock 调试面板',
  'tray.quit': '退出 Kurisu 04',

  // ---- Main window: ConfirmBar / SttCapsule / TaskBadge / MockPanel ----
  'confirm.defaultApp': '桌面检测',
  'confirm.toolApp': '本地文件安全审批',
  'confirm.rememberApp': '记住该应用的偏好',
  'confirm.rememberTool': '本次运行对该目录免重复确认',
  'stt.listeningPtt': '松手发送 · 倾听中…',
  'stt.recognizing': '识别中…',
  'stt.connError': '语音识别连接异常',
  'stt.disabledNotice': '请先在设置或托盘中开启语音听写',
  'stt.micError': '麦克风未就绪：{msg}',
  'task.runningFallback': '正在执行后台任务…',
  'task.countSuffix': '（共 {count} 项）',
  'task.generatedPrefix': '已生成{kind}：{title}',
  'task.untitled': '未命名产物',
  'task.kind.web_research': '简报',
  'task.kind.doc_summary': '摘要',
  'task.kind.clipboard_note': '笔记',
  'task.kind.file_organize': '整理记录',
  'task.kind.system_report': '报告',
  'task.kind.mcp_result': 'MCP 报告',
  'task.kind.default': '产物',
  'mock.title': '本地调试台',
  'mock.backendOffline': '后端核心尚未连接，请稍候或从托盘重新连接。',

  // ---- Input Window ----
  'input.grip': '对话输入（Esc 或点外部空白收起）',
  'input.gripTitle': '按住此处可拖动输入框',
  'input.closeTitle': '收起输入框 (Esc)',
  'input.placeholder': '和红莉栖说点什么…',
  'input.pttBtn': '按住说话',
  'input.pttHolding': '松手发送',
  'input.pttTitle': '按住开始说话，松手即发送识别',
  'input.screenshot': '截图',
  'input.clipboard': '剪贴板',
  'input.cancel': '取消',
  'input.send': '发送',
  'input.clipboardEmpty': '剪贴板里暂时没有图片或文字',
  'input.attachScreenshot': '截图',
  'input.attachClipboardImg': '剪贴板图片',
  'input.attachClipboardTxt': '剪贴板文本',
  'input.removeAttach': '移除附件',
  'input.pastedText': '已粘贴长文本附件',

  // ---- Snip Window ----
  'snip.title': '区域截图',
  'snip.hint': '拖拽框选区域 · 双击全屏 · Esc / 右键取消',

  // ---- Notebook Window ----
  'nb.title': 'Amadeus 实验笔记与历史',
  'nb.closeTitle': '关闭 (Esc)',
  'nb.tab.artifacts': '实验笔记',
  'nb.tab.history': '对话回溯',
  'nb.tab.tasks': '日程与任务',
  'nb.art.searchPlaceholder': '搜索笔记标题、摘要或类型…',
  'nb.art.refresh': '刷新',
  'nb.art.back': '← 返回列表',
  'nb.art.copy': '复制全文',
  'nb.art.edit': '编辑',
  'nb.art.export': '导出 .md',
  'nb.art.delete': '删除',
  'nb.art.deleteArmed': '再点确认删除？',
  'nb.art.openDir': '打开导出目录',
  'nb.art.editTitlePlaceholder': '笔记标题',
  'nb.art.editContentPlaceholder': 'Markdown 正文内容…',
  'nb.art.save': '保存修改',
  'nb.art.cancel': '取消',
  'nb.art.emptySearch': '没有匹配当前关键词的实验笔记。',
  'nb.art.empty': '暂无实验笔记。让红莉栖联网查资料、读文档或整理剪贴板后会自动沉淀在这里。',
  'nb.art.untitled': '未命名笔记',
  'nb.art.loading': '正在载入笔记正文…',
  'nb.art.notFound': '未能找到该篇实验笔记',
  'nb.art.copied': '已复制全文到剪贴板。',
  'nb.art.copyFail': '复制失败，请重试。',
  'nb.art.saving': '正在保存笔记修改…',
  'nb.art.saved': '笔记已保存。',
  'nb.art.exporting': '正在导出 Markdown 文件…',
  'nb.art.exportedPath': '已导出至 {path}',
  'nb.art.exported': '已导出 .md 文件。',
  'nb.art.deleted': '已删除该篇实验笔记。',
  'nb.kind.web_research': '联网简报',
  'nb.kind.doc_summary': '文档摘要',
  'nb.kind.clipboard_note': '剪贴板笔记',
  'nb.kind.file_organize': '整理记录',
  'nb.kind.system_report': '系统报告',
  'nb.kind.mcp_result': 'MCP 报告',
  'nb.kind.default': '实验笔记',
  'nb.hist.searchPlaceholder': '按关键词或来源筛选对话…',
  'nb.hist.clear': '清空流水',
  'nb.hist.clearArmed': '确认清空？3s内再点',
  'nb.hist.emptySearch': '没有匹配的对话记录。',
  'nb.hist.empty': '暂无近期对话流水。',
  'nb.hist.cleared': '已清空近期对话流水。',
  'nb.hist.copy': '复制',
  'nb.hist.copied': '已复制该条对话。',
  'nb.hist.user': '你',
  'nb.hist.assistant': '红莉栖',
  'nb.hist.interrupted': '⚡ 中途打断',
  'nb.hist.src.voice': '语音',
  'nb.hist.src.text': '文字',
  'nb.hist.src.screen': '看屏陪伴',
  'nb.hist.src.bg_task': '后台回报',
  'nb.pomo.title': '番茄专注计时',
  'nb.pomo.idle': '空闲',
  'nb.pomo.running': '专注计时中',
  'nb.pomo.ready': '准备开启下一轮专注',
  'nb.pomo.runningDefault': '专注进行中…',
  'nb.pomo.start25': '开始 25 分钟',
  'nb.pomo.startCustom': '自定义启动',
  'nb.pomo.cancel': '取消计时',
  'nb.pomo.started': '已启动 {min} 分钟番茄钟。',
  'nb.pomo.cancelled': '已取消当前番茄钟。',
  'nb.tasks.bgTitle': '后台异步任务',
  'nb.tasks.bgEmpty': '当前没有后台运行中的任务。',
  'nb.tasks.viewArtifact': '查看产物',
  'nb.todo.title': '待办事项清单',
  'nb.todo.count': '{pending} 项待办 / 共 {total} 项',
  'nb.todo.placeholder': '输入新待办后按回车添加…',
  'nb.todo.add': '添加',
  'nb.todo.empty': '暂无待办事项。',

  // ---- Settings Center ----
  'settings.title': 'Kurisu 04 · 助手设置中心',
  'settings.close': '关闭',
  'settings.closeTitle': '关闭 (Esc)',
  'settings.langLabel': '语言',
  'settings.langSwitched': '界面语言已切换为「{lang}」，并已同步官方人设。',
  'settings.persona.otherLocalesGroup': '其他语言官方预设',
  'settings.tab.persona': '身份与人设调校',
  'settings.tab.api': 'API 与模型分工',
  'settings.tab.audio': '语音与听觉',
  'settings.tab.memory': '记忆与印象',
  'settings.tab.tools': '实用工具与安全',
  'settings.save.persona': '保存人设并立即生效',
  'settings.save.api': '保存 API 配置并立即生效',
  'settings.save.audio': '保存语音与听觉设置并生效',
  'settings.save.memory': '刷新记忆列表',
  'settings.save.tools': '保存工具与安全设置并生效',
  'settings.previewOnly': '当前不在 Electron 桌面环境中，仅供静态预览。',
  'settings.audio.jaVoiceNote':
    '语音朗读默认保持牧濑红莉栖日语原声，头顶气泡字幕自动跟随当前界面语言。',
  'settings.stt.crossLocaleTip':
    '当前为非中文界面：推荐优先选用 Soniox 或本地离线服务（Whisper / SenseVoice），以获得更佳的英语 / 日语实时听写效果。',
  'settings.tools.secWebSearch': '联网搜索与网页速读',
  'settings.tools.webSearchTitle': '允许红莉栖在需要实时资料时联网检索与阅读网页',
  'settings.tools.webSearchSub':
    '关闭后不会发起任何外部网页抓取或搜索请求，仅依赖本地记忆与已有知识作答。',
  'settings.tools.providerLabel': '搜索引擎',
  'settings.tools.proxyLabel': '独立网络代理（可选）',
  'settings.tools.secGuard': '本地文件与笔记安全护栏',
  'settings.tools.confirmTitle': '写入/移动文件前必须弹出 [F8/F9] 确认条（推荐默认开启）',
  'settings.tools.confirmSub':
    '涉及本地写文件或整理归档目录时，先在红莉栖头顶展示目标路径与变更预览，经你按键确认后再执行。',
  'settings.tools.notesDirLabel': '默认 Markdown 实验笔记保存目录',
  'settings.tools.openFolder': '打开文件夹',
  'settings.tools.whitelistLabel': '允许红莉栖帮忙整理归档的文件夹白名单（可选收紧）',
  'settings.tools.addDir': '+ 添加目录',
  'settings.mcp.secTitle': 'MCP 外部工具扩展坞（Obsidian / 笔记 / 本地服务插件）',
  'settings.mcp.enableTitle': '启用轻量安全 MCP 外部工具扩展坞',
  'settings.mcp.enableSub':
    '默认关闭（零子进程开销）。开启后按服务单独配置 [F8/F9] 安全审批，工具自动挂载到红莉栖工具箱。',
  'settings.mcp.importSummary':
    '📋 粘贴 mcpServers JSON 一键导入（兼容 Claude Desktop / Cursor 配置格式）',
  'settings.mcp.importBtn': '解析并导入服务卡片',
  'settings.mcp.addServer': '+ 手动添加 MCP 服务'
} as const;

export type I18nKey = keyof typeof ZH_CN_MESSAGES;

const EN_MESSAGES: Record<I18nKey, string> = {
  // ---- Tray ----
  'tray.tooltip': 'Kurisu 04 · Amadeus Desktop Companion',
  'tray.header': 'Kurisu 04 · Amadeus Desktop Companion',
  'tray.backend.managed': 'Core Backend: Managed & Running (18765)',
  'tray.backend.external': 'Core Backend: External Connected (18765)',
  'tray.backend.starting': 'Core Backend: Starting…',
  'tray.backend.disabled': 'Core Backend: Standalone Preview',
  'tray.backend.disconnected': 'Core Backend: Disconnected (Offline)',
  'tray.reconnectBackend': 'Reconnect / Launch Core Backend',
  'tray.openInput': 'Open Chat Input{suffix}',
  'tray.closeInput': 'Hide Chat Input{suffix}',
  'tray.notebook': 'Amadeus Lab Notebook & History…{suffix}',
  'tray.persona.menu': '🎭 Worldline Persona ({current})',
  'tray.persona.customTag': 'Custom',
  'tray.settings.persona': 'Persona & Prompt Tuning…',
  'tray.settings.api': 'API & Model Routing…',
  'tray.settings.audio': 'Voice & Hearing (TTS / STT)…',
  'tray.settings.memory': 'Memory & Impressions…',
  'tray.settings.tools': 'Tools, Security & MCP…',
  'tray.language.menu': '🌐 Language / 语言 / 言語 ({current})',
  'tray.language.auto': 'Auto (System)',
  'tray.language.zh': '简体中文',
  'tray.language.en': 'English',
  'tray.language.ja': '日本語',
  'tray.fps.menu': 'Frame Rate (Current: {fps} FPS)',
  'tray.fps.60': '60 FPS (Smooth)',
  'tray.fps.30': '30 FPS (Power Saver / Gaming)',
  'tray.lockClickThrough': 'Lock Position (Full Click-Through)',
  'tray.proactiveScreen': 'Proactive Screen Companion (In-Memory Only)',
  'tray.banter.menu': 'Screen Banter Pace (Current: {freq})',
  'tray.banter.high': 'Lively (~25–35s, frequent chat)',
  'tray.banter.normal': 'Natural (~40–65s, recommended)',
  'tray.banter.quiet': 'Quiet (~90–180s, low distraction)',
  'tray.banter.short.high': 'Lively',
  'tray.banter.short.normal': 'Natural',
  'tray.banter.short.quiet': 'Quiet',
  'tray.voice.menu': 'Voice Mode (Current: {mode})',
  'tray.voice.bubble': 'Bubble Subtitle Only (0 VRAM)',
  'tray.voice.fish': 'Fish Audio (Cloud Streaming)',
  'tray.voice.sovits': 'GPT-SoVITS (Local GPU)',
  'tray.voice.short.bubble': 'Bubble Only',
  'tray.voice.short.fish': 'Fish Audio',
  'tray.voice.short.sovits': 'GPT-SoVITS',
  'tray.stt.menu': 'Voice Input (STT: {status})',
  'tray.stt.off': 'Off (Zero Mic Usage)',
  'tray.stt.auto': 'Auto Full-Duplex (Speaker AEC3)',
  'tray.stt.ptt': 'Push-to-Talk (Hold to Speak)',
  'tray.stt.short.off': 'Off',
  'tray.stt.short.auto': 'Auto',
  'tray.stt.short.ptt': 'PTT',
  'tray.resetView': 'Reset Position & Zoom',
  'tray.moveToCorner': 'Move to Bottom-Right Corner',
  'tray.exitCompanion': 'Exit Game Companion Mode',
  'tray.wakeRestore': 'Wake Kurisu (Restore{suffix})',
  'tray.sleepHibernate': 'Let Kurisu Rest (0 GPU{suffix})',
  'tray.mockPanel': 'Local Mock Debug Panel',
  'tray.quit': 'Quit Kurisu 04',

  // ---- Main window ----
  'confirm.defaultApp': 'Desktop Detection',
  'confirm.toolApp': 'Local File Safety Approval',
  'confirm.rememberApp': 'Remember preference for this app',
  'confirm.rememberTool': 'Trust this folder for this session',
  'stt.listeningPtt': 'Release to send · Listening…',
  'stt.recognizing': 'Recognizing…',
  'stt.connError': 'Speech recognition connection error',
  'stt.disabledNotice': 'Please enable Voice Input (STT) in Settings or Tray first',
  'stt.micError': 'Microphone unavailable: {msg}',
  'task.runningFallback': 'Running background task…',
  'task.countSuffix': ' ({count} active)',
  'task.generatedPrefix': '{kind} ready: {title}',
  'task.untitled': 'Untitled Artifact',
  'task.kind.web_research': 'Brief',
  'task.kind.doc_summary': 'Summary',
  'task.kind.clipboard_note': 'Note',
  'task.kind.file_organize': 'Organize Log',
  'task.kind.system_report': 'System Report',
  'task.kind.mcp_result': 'MCP Report',
  'task.kind.default': 'Artifact',
  'mock.title': 'Local Debug Console',
  'mock.backendOffline': 'Core backend is offline. Please wait or reconnect from Tray.',

  // ---- Input Window ----
  'input.grip': 'Chat Input (Esc or click outside to hide)',
  'input.gripTitle': 'Drag here to move input box',
  'input.closeTitle': 'Hide Input (Esc)',
  'input.placeholder': 'Say something to Kurisu…',
  'input.pttBtn': 'Hold to Talk',
  'input.pttHolding': 'Release to Send',
  'input.pttTitle': 'Hold to speak, release to send transcript',
  'input.screenshot': 'Snip',
  'input.clipboard': 'Clipboard',
  'input.cancel': 'Cancel',
  'input.send': 'Send',
  'input.clipboardEmpty': 'Clipboard has no image or text right now',
  'input.attachScreenshot': 'Screenshot',
  'input.attachClipboardImg': 'Clipboard Image',
  'input.attachClipboardTxt': 'Clipboard Text',
  'input.removeAttach': 'Remove attachment',
  'input.pastedText': 'Attached long pasted text',

  // ---- Snip Window ----
  'snip.title': 'Region Capture',
  'snip.hint': 'Drag to select region · Double-click for full screen · Esc / Right-click to cancel',

  // ---- Notebook Window ----
  'nb.title': 'Amadeus Lab Notebook & History',
  'nb.closeTitle': 'Close (Esc)',
  'nb.tab.artifacts': 'Lab Notes',
  'nb.tab.history': 'Chat History',
  'nb.tab.tasks': 'Tasks & Timer',
  'nb.art.searchPlaceholder': 'Search note title, summary, or type…',
  'nb.art.refresh': 'Refresh',
  'nb.art.back': '← Back',
  'nb.art.copy': 'Copy All',
  'nb.art.edit': 'Edit',
  'nb.art.export': 'Export .md',
  'nb.art.delete': 'Delete',
  'nb.art.deleteArmed': 'Click again to delete?',
  'nb.art.openDir': 'Open Folder',
  'nb.art.editTitlePlaceholder': 'Note title',
  'nb.art.editContentPlaceholder': 'Markdown content…',
  'nb.art.save': 'Save Changes',
  'nb.art.cancel': 'Cancel',
  'nb.art.emptySearch': 'No lab notes match your search.',
  'nb.art.empty': 'No lab notes yet. Web research, doc summaries, and notes will appear here.',
  'nb.art.untitled': 'Untitled Note',
  'nb.art.loading': 'Loading note content…',
  'nb.art.notFound': 'Lab note not found',
  'nb.art.copied': 'Copied full text to clipboard.',
  'nb.art.copyFail': 'Copy failed. Please try again.',
  'nb.art.saving': 'Saving changes…',
  'nb.art.saved': 'Note saved.',
  'nb.art.exporting': 'Exporting Markdown file…',
  'nb.art.exportedPath': 'Exported to {path}',
  'nb.art.exported': 'Exported .md file.',
  'nb.art.deleted': 'Lab note deleted.',
  'nb.kind.web_research': 'Web Brief',
  'nb.kind.doc_summary': 'Doc Summary',
  'nb.kind.clipboard_note': 'Clipboard Note',
  'nb.kind.file_organize': 'Organize Log',
  'nb.kind.system_report': 'System Report',
  'nb.kind.mcp_result': 'MCP Report',
  'nb.kind.default': 'Lab Note',
  'nb.hist.searchPlaceholder': 'Filter history by keyword or source…',
  'nb.hist.clear': 'Clear',
  'nb.hist.clearArmed': 'Click again within 3s',
  'nb.hist.emptySearch': 'No matching chat turns.',
  'nb.hist.empty': 'No recent conversation history yet.',
  'nb.hist.cleared': 'Conversation history cleared.',
  'nb.hist.copy': 'Copy',
  'nb.hist.copied': 'Copied turn to clipboard.',
  'nb.hist.user': 'You',
  'nb.hist.assistant': 'Kurisu',
  'nb.hist.interrupted': '⚡ Interrupted',
  'nb.hist.src.voice': 'Voice',
  'nb.hist.src.text': 'Text',
  'nb.hist.src.screen': 'Screen',
  'nb.hist.src.bg_task': 'Task Report',
  'nb.pomo.title': 'Pomodoro Timer',
  'nb.pomo.idle': 'Idle',
  'nb.pomo.running': 'Focusing',
  'nb.pomo.ready': 'Ready for your next focus session',
  'nb.pomo.runningDefault': 'Focus session in progress…',
  'nb.pomo.start25': 'Start 25 min',
  'nb.pomo.startCustom': 'Custom Start',
  'nb.pomo.cancel': 'Cancel',
  'nb.pomo.started': 'Started {min}-minute Pomodoro timer.',
  'nb.pomo.cancelled': 'Pomodoro timer cancelled.',
  'nb.tasks.bgTitle': 'Background Tasks',
  'nb.tasks.bgEmpty': 'No background tasks running right now.',
  'nb.tasks.viewArtifact': 'View Note',
  'nb.todo.title': 'To-Do List',
  'nb.todo.count': '{pending} open / {total} total',
  'nb.todo.placeholder': 'Add a new task and press Enter…',
  'nb.todo.add': 'Add',
  'nb.todo.empty': 'No to-do items yet.',

  // ---- Settings Center ----
  'settings.title': 'Kurisu 04 · Companion Settings',
  'settings.close': 'Close',
  'settings.closeTitle': 'Close (Esc)',
  'settings.langLabel': 'Language',
  'settings.langSwitched': 'Switched UI language to {lang} and synced official persona.',
  'settings.persona.otherLocalesGroup': 'Official Presets (Other Languages)',
  'settings.tab.persona': 'Persona & Prompts',
  'settings.tab.api': 'API & Model Slots',
  'settings.tab.audio': 'Voice & Hearing',
  'settings.tab.memory': 'Memory & Profile',
  'settings.tab.tools': 'Tools & Security',
  'settings.save.persona': 'Save Persona & Apply',
  'settings.save.api': 'Save API Config & Apply',
  'settings.save.audio': 'Save Voice & STT & Apply',
  'settings.save.memory': 'Refresh Memory List',
  'settings.save.tools': 'Save Tools & MCP & Apply',
  'settings.previewOnly': 'Running outside Electron desktop environment (static preview).',
  'settings.audio.jaVoiceNote':
    'Kurisu keeps her authentic Japanese voice by default while bubble subtitles follow your UI language.',
  'settings.stt.crossLocaleTip':
    'Tip for English/Japanese users: Soniox or a Local Offline server (Whisper / SenseVoice) is recommended for best accuracy.',
  'settings.tools.secWebSearch': 'Web Search & Page Reader',
  'settings.tools.webSearchTitle': 'Allow Kurisu to search the web and read pages when needed',
  'settings.tools.webSearchSub':
    'When off, no external web requests are made; answers rely strictly on local memory and model knowledge.',
  'settings.tools.providerLabel': 'Search Engine',
  'settings.tools.proxyLabel': 'Dedicated Proxy (Optional)',
  'settings.tools.secGuard': 'Local File & Lab Notes Safety Guardrails',
  'settings.tools.confirmTitle': 'Require [F8/F9] approval before writing or moving files (Recommended)',
  'settings.tools.confirmSub':
    'Shows target paths and planned changes above Kurisu before executing any local file write or folder organization.',
  'settings.tools.notesDirLabel': 'Default Markdown Lab Notes Directory',
  'settings.tools.openFolder': 'Open Folder',
  'settings.tools.whitelistLabel': 'Allowed Folder Whitelist for File Organization (Optional)',
  'settings.tools.addDir': '+ Add Folder',
  'settings.mcp.secTitle': 'MCP External Tool Dock (Obsidian / Notes / Local Services)',
  'settings.mcp.enableTitle': 'Enable Lightweight Safe MCP Tool Dock',
  'settings.mcp.enableSub':
    'Disabled by default (zero subprocess overhead). Configure per-server [F8/F9] approval to safely mount external tools.',
  'settings.mcp.importSummary':
    '📋 One-Click Import mcpServers JSON (Claude Desktop / Cursor format)',
  'settings.mcp.importBtn': 'Parse & Import Servers',
  'settings.mcp.addServer': '+ Add MCP Server'
};

const JA_MESSAGES: Record<I18nKey, string> = {
  // ---- Tray ----
  'tray.tooltip': 'Kurisu 04 · Amadeus デスクトップパートナー',
  'tray.header': 'Kurisu 04 · Amadeus デスクトップパートナー',
  'tray.backend.managed': 'コアバックエンド：稼働中 (18765)',
  'tray.backend.external': 'コアバックエンド：外部接続中 (18765)',
  'tray.backend.starting': 'コアバックエンド：起動中…',
  'tray.backend.disabled': 'コアバックエンド：プレビューモード',
  'tray.backend.disconnected': 'コアバックエンド：未接続（オフライン）',
  'tray.reconnectBackend': '再接続 / バックエンドを起動',
  'tray.openInput': 'チャット入力を開く{suffix}',
  'tray.closeInput': 'チャット入力を閉じる{suffix}',
  'tray.notebook': 'Amadeus 実験ノートと履歴…{suffix}',
  'tray.persona.menu': '🎭 世界線ペルソナ ({current})',
  'tray.persona.customTag': 'カスタム',
  'tray.settings.persona': 'ペルソナとプロンプト調整…',
  'tray.settings.api': 'API とモデル分担設定…',
  'tray.settings.audio': '音声と聴覚設定（TTS / STT）…',
  'tray.settings.memory': '長期記憶と印象の管理…',
  'tray.settings.tools': '実用ツール・安全・MCP 設定…',
  'tray.language.menu': '🌐 Language / 语言 / 言語 ({current})',
  'tray.language.auto': 'Auto (システム言語)',
  'tray.language.zh': '简体中文',
  'tray.language.en': 'English',
  'tray.language.ja': '日本語',
  'tray.fps.menu': 'フレームレート (現在 {fps} FPS)',
  'tray.fps.60': '60 FPS (滑らか)',
  'tray.fps.30': '30 FPS (省電力 / ゲーム向け)',
  'tray.lockClickThrough': '位置を固定（完全クリック透過）',
  'tray.proactiveScreen': '画面見守りコメント（メモリ完結・保存なし）',
  'tray.banter.menu': '見守りコメント頻度 (現在：{freq})',
  'tray.banter.high': 'にぎやか（約 25〜35 秒間隔）',
  'tray.banter.normal': '標準（約 40〜65 秒間隔・推奨）',
  'tray.banter.quiet': '控えめ（約 90〜180 秒間隔）',
  'tray.banter.short.high': 'にぎやか',
  'tray.banter.short.normal': '標準',
  'tray.banter.short.quiet': '控えめ',
  'tray.voice.menu': '音声モード (現在：{mode})',
  'tray.voice.bubble': '字幕のみ（VRAM 消費ゼロ）',
  'tray.voice.fish': 'Fish Audio（クラウド音声）',
  'tray.voice.sovits': 'GPT-SoVITS（ローカル GPU）',
  'tray.voice.short.bubble': '字幕のみ',
  'tray.voice.short.fish': 'Fish Audio',
  'tray.voice.short.sovits': 'GPT-SoVITS',
  'tray.stt.menu': '音声入力 (STT：{status})',
  'tray.stt.off': 'オフ（マイク未使用）',
  'tray.stt.auto': '自動認識（スピーカーAEC3対応）',
  'tray.stt.ptt': 'プッシュトゥトーク（押しながら話す）',
  'tray.stt.short.off': 'オフ',
  'tray.stt.short.auto': '自動認識',
  'tray.stt.short.ptt': 'PTT',
  'tray.resetView': '位置とズームをリセット',
  'tray.moveToCorner': '右下へ移動',
  'tray.exitCompanion': 'ゲーム見守りモードを終了',
  'tray.wakeRestore': '紅莉栖を呼び戻す{suffix}',
  'tray.sleepHibernate': '紅莉栖を少し休ませる（0 GPU{suffix}）',
  'tray.mockPanel': 'ローカルデバッグパネル',
  'tray.quit': 'Kurisu 04 を終了',

  // ---- Main window ----
  'confirm.defaultApp': 'デスクトップ検知',
  'confirm.toolApp': 'ファイル操作の安全承認',
  'confirm.rememberApp': 'このアプリの設定を記憶する',
  'confirm.rememberTool': '今回の起動中は対象フォルダを確認省略',
  'stt.listeningPtt': '離すと送信 · 聞き取り中…',
  'stt.recognizing': '認識中…',
  'stt.connError': '音声認識の接続エラー',
  'stt.disabledNotice': '先に設定またはトレイで音声入力 (STT) を有効にしてください',
  'stt.micError': 'マイクを利用できません：{msg}',
  'task.runningFallback': 'バックグラウンド処理を実行中…',
  'task.countSuffix': '（計 {count} 件）',
  'task.generatedPrefix': '{kind}を作成：{title}',
  'task.untitled': '無題のノート',
  'task.kind.web_research': '調査メモ',
  'task.kind.doc_summary': '文書要約',
  'task.kind.clipboard_note': 'クリップボードメモ',
  'task.kind.file_organize': '整理ログ',
  'task.kind.system_report': 'システム報告',
  'task.kind.mcp_result': 'MCP レポート',
  'task.kind.default': '実験ノート',
  'mock.title': 'ローカルデバッグ台',
  'mock.backendOffline': 'コアバックエンド未接続です。トレイから再接続してください。',

  // ---- Input Window ----
  'input.grip': 'チャット入力（Esc または外側クリックで閉じる）',
  'input.gripTitle': 'ここをドラッグして移動',
  'input.closeTitle': '入力欄を閉じる (Esc)',
  'input.placeholder': '紅莉栖に話しかける…',
  'input.pttBtn': '押して話す',
  'input.pttHolding': '離して送信',
  'input.pttTitle': '押している間録音し、離すと送信します',
  'input.screenshot': 'スクショ',
  'input.clipboard': 'クリップボード',
  'input.cancel': 'キャンセル',
  'input.send': '送信',
  'input.clipboardEmpty': 'クリップボードに画像やテキストがありません',
  'input.attachScreenshot': 'スクリーンショット',
  'input.attachClipboardImg': 'クリップボード画像',
  'input.attachClipboardTxt': 'クリップボード文字',
  'input.removeAttach': '添付を削除',
  'input.pastedText': '長文テキストを添付しました',

  // ---- Snip Window ----
  'snip.title': '範囲スクリーンショット',
  'snip.hint': 'ドラッグで範囲選択 · ダブルクリックで全画面 · Esc / 右クリックで中止',

  // ---- Notebook Window ----
  'nb.title': 'Amadeus 実験ノートと履歴',
  'nb.closeTitle': '閉じる (Esc)',
  'nb.tab.artifacts': '実験ノート',
  'nb.tab.history': '会話履歴',
  'nb.tab.tasks': 'タスク・タイマー',
  'nb.art.searchPlaceholder': 'タイトル・要約・種別で検索…',
  'nb.art.refresh': '更新',
  'nb.art.back': '← 一覧へ',
  'nb.art.copy': '全文コピー',
  'nb.art.edit': '編集',
  'nb.art.export': '.md 出力',
  'nb.art.delete': '削除',
  'nb.art.deleteArmed': 'もう一度押して削除',
  'nb.art.openDir': '出力フォルダを開く',
  'nb.art.editTitlePlaceholder': 'ノートタイトル',
  'nb.art.editContentPlaceholder': 'Markdown 本文…',
  'nb.art.save': '変更を保存',
  'nb.art.cancel': 'キャンセル',
  'nb.art.emptySearch': '条件に一致する実験ノートがありません。',
  'nb.art.empty': '実験ノートはまだありません。Web 調査や要約の結果がここに保存されます。',
  'nb.art.untitled': '無題のノート',
  'nb.art.loading': 'ノートを読み込み中…',
  'nb.art.notFound': '該当するノートが見つかりませんでした',
  'nb.art.copied': '全文をクリップボードにコピーしました。',
  'nb.art.copyFail': 'コピーに失敗しました。',
  'nb.art.saving': '変更を保存中…',
  'nb.art.saved': 'ノートを保存しました。',
  'nb.art.exporting': 'Markdown ファイルを出力中…',
  'nb.art.exportedPath': '{path} に出力しました',
  'nb.art.exported': '.md ファイルを出力しました。',
  'nb.art.deleted': '実験ノートを削除しました。',
  'nb.kind.web_research': 'Web 調査',
  'nb.kind.doc_summary': '文書要約',
  'nb.kind.clipboard_note': 'クリップメモ',
  'nb.kind.file_organize': '整理ログ',
  'nb.kind.system_report': 'システム報告',
  'nb.kind.mcp_result': 'MCP レポート',
  'nb.kind.default': '実験ノート',
  'nb.hist.searchPlaceholder': 'キーワードや入力種別で絞り込み…',
  'nb.hist.clear': '履歴を消去',
  'nb.hist.clearArmed': '3秒以内にもう一度押す',
  'nb.hist.emptySearch': '一致する会話履歴がありません。',
  'nb.hist.empty': '最近の会話履歴はまだありません。',
  'nb.hist.cleared': '会話履歴を消去しました。',
  'nb.hist.copy': 'コピー',
  'nb.hist.copied': 'この会話をコピーしました。',
  'nb.hist.user': 'あなた',
  'nb.hist.assistant': '紅莉栖',
  'nb.hist.interrupted': '⚡ 割り込み中断',
  'nb.hist.src.voice': '音声',
  'nb.hist.src.text': 'テキスト',
  'nb.hist.src.screen': '画面見守り',
  'nb.hist.src.bg_task': 'タスク報告',
  'nb.pomo.title': 'ポモドーロタイマー',
  'nb.pomo.idle': '待機中',
  'nb.pomo.running': '集中計測中',
  'nb.pomo.ready': '次の集中セッションを開始できます',
  'nb.pomo.runningDefault': '集中セッション進行中…',
  'nb.pomo.start25': '25 分開始',
  'nb.pomo.startCustom': '指定分数で開始',
  'nb.pomo.cancel': '中止',
  'nb.pomo.started': '{min} 分のポモドーロタイマーを開始しました。',
  'nb.pomo.cancelled': 'ポモドーロタイマーを中止しました。',
  'nb.tasks.bgTitle': 'バックグラウンドタスク',
  'nb.tasks.bgEmpty': '現在実行中のバックグラウンドタスクはありません。',
  'nb.tasks.viewArtifact': 'ノートを見る',
  'nb.todo.title': 'ToDo リスト',
  'nb.todo.count': '未完了 {pending} 件 / 全 {total} 件',
  'nb.todo.placeholder': '新しいタスクを入力して Enter…',
  'nb.todo.add': '追加',
  'nb.todo.empty': 'ToDo はまだありません。',

  // ---- Settings Center ----
  'settings.title': 'Kurisu 04 · パートナー設定センター',
  'settings.close': '閉じる',
  'settings.closeTitle': '閉じる (Esc)',
  'settings.langLabel': '言語',
  'settings.langSwitched': '表示言語を「{lang}」に切り替え、公式ペルソナを同期しました。',
  'settings.persona.otherLocalesGroup': '他言語の公式プリセット',
  'settings.tab.persona': 'ペルソナ調整',
  'settings.tab.api': 'API・モデル分担',
  'settings.tab.audio': '音声・聴覚',
  'settings.tab.memory': '記憶・印象',
  'settings.tab.tools': 'ツール・安全',
  'settings.save.persona': 'ペルソナを保存して反映',
  'settings.save.api': 'API 設定を保存して反映',
  'settings.save.audio': '音声・STT 設定を保存して反映',
  'settings.save.memory': '記憶一覧を更新',
  'settings.save.tools': 'ツール・MCP 設定を保存して反映',
  'settings.previewOnly': 'Electron 環境外のため静的プレビュー表示です。',
  'settings.audio.jaVoiceNote':
    '紅莉栖の音声はデフォルトで日本語原声を維持し、吹き出し字幕は表示言語に合わせて切り替わります。',
  'settings.stt.crossLocaleTip':
    '日本語・英語環境では、認識精度の高い Soniox またはローカルオフライン（Whisper / SenseVoice）の利用をおすすめします。',
  'settings.tools.secWebSearch': 'Web 検索とページ速読',
  'settings.tools.webSearchTitle': '必要時に紅莉栖が Web 検索・ページ閲覧を行うことを許可',
  'settings.tools.webSearchSub':
    'オフにすると外部 Web アクセスを行わず、ローカル記憶とモデル知識のみで応答します。',
  'settings.tools.providerLabel': '検索エンジン',
  'settings.tools.proxyLabel': '専用プロキシ（任意）',
  'settings.tools.secGuard': 'ローカルファイルと実験ノートの安全ガード',
  'settings.tools.confirmTitle': 'ファイル書き込み・移動前に [F8/F9] 承認バーを表示（推奨）',
  'settings.tools.confirmSub':
    'ローカルファイル作成やフォルダ整理の前に、対象パスと変更内容を頭上に表示して確認を求めます。',
  'settings.tools.notesDirLabel': 'Markdown 実験ノートのデフォルト保存先',
  'settings.tools.openFolder': 'フォルダを開く',
  'settings.tools.whitelistLabel': '整理を許可するフォルダのホワイトリスト（任意）',
  'settings.tools.addDir': '+ フォルダを追加',
  'settings.mcp.secTitle': 'MCP 外部ツールドック（Obsidian / ノート / ローカル連携）',
  'settings.mcp.enableTitle': '軽量・安全な MCP 外部ツールドックを有効にする',
  'settings.mcp.enableSub':
    'デフォルトはオフ（常駐負荷ゼロ）。サーバーごとに [F8/F9] 承認を設定して安全にツールを追加できます。',
  'settings.mcp.importSummary':
    '📋 mcpServers JSON を貼り付けて一括インポート（Claude Desktop / Cursor 互換）',
  'settings.mcp.importBtn': 'JSON を解析して取り込む',
  'settings.mcp.addServer': '+ MCP サーバーを手動追加'
};

const DICTIONARIES: Record<SupportedLocale, Record<I18nKey, string>> = {
  'zh-CN': ZH_CN_MESSAGES,
  en: EN_MESSAGES,
  ja: JA_MESSAGES
};

export const ALL_I18N_KEYS = Object.keys(ZH_CN_MESSAGES) as readonly I18nKey[];

export function getMessages(locale: SupportedLocale): Record<I18nKey, string> {
  return DICTIONARIES[locale] ?? ZH_CN_MESSAGES;
}

export function t(
  locale: SupportedLocale,
  key: I18nKey,
  params?: Record<string, string | number>
): string {
  const dict = DICTIONARIES[locale] ?? ZH_CN_MESSAGES;
  let text = dict[key] ?? ZH_CN_MESSAGES[key] ?? String(key);
  if (params) {
    for (const [k, v] of Object.entries(params)) {
      text = text.split(`{${k}}`).join(String(v));
    }
  }
  return text;
}

export function formatLocaleDisplayName(locale: SupportedLocale): string {
  switch (locale) {
    case 'en':
      return 'English';
    case 'ja':
      return '日本語';
    default:
      return '简体中文';
  }
}

interface I18nDomElementLike {
  getAttribute(name: string): string | null;
  textContent: string | null;
  placeholder?: string;
  title?: string;
}

interface I18nDomRootLike {
  querySelectorAll(selector: string): Iterable<I18nDomElementLike> | ArrayLike<I18nDomElementLike>;
}

/**
 * Pure-DOM translator for static HTML elements annotated with
 * `data-i18n`, `data-i18n-placeholder`, and `data-i18n-title`.
 */
export function applyI18nToDom(root: I18nDomRootLike, locale: SupportedLocale): void {
  for (const el of Array.from(root.querySelectorAll('[data-i18n]'))) {
    const key = el.getAttribute('data-i18n') as I18nKey | null;
    if (key) {
      el.textContent = t(locale, key);
    }
  }
  for (const el of Array.from(root.querySelectorAll('[data-i18n-placeholder]'))) {
    const key = el.getAttribute('data-i18n-placeholder') as I18nKey | null;
    if (key) {
      el.placeholder = t(locale, key);
    }
  }
  for (const el of Array.from(root.querySelectorAll('[data-i18n-title]'))) {
    const key = el.getAttribute('data-i18n-title') as I18nKey | null;
    if (key) {
      el.title = t(locale, key);
    }
  }
}
