# NEXT · 唯一进度与跨模型交接指针

> **使用规矩（给所有接手的 AI 模型：碳基米 Carbon 主管审核 / 氖基米 Neon 前端 / 氦基米 Helium 后端）**：  
> 1. 每次开工前**必须先读本文件**，再按需查阅 [`DESIGN.md`](./DESIGN.md)（总架构、运行时 5 槽位分工与 WS 协议）和 [`BLUEPRINT.md`](./BLUEPRINT.md)（具体工单边界与验收标准）。  
> 2. **进度只记这一份**，严禁另建平行进度表。  
> 3. 只修改当前获批工单“允许写入路径白名单”内的文件；完工并通过自检后，把真实证据写回本文件对应工单，更新“当前活动指针”后停下等待驾驶员与**碳基米（Carbon）**审核验收确认。

---

## 1. 当前全局状态

- **当前所处阶段**：**🎉 `Kurisu 04 v2.1.0` 全阶段圆满收官封板（`Phase 0 ~ Phase 9` 共 25 张工单全部 `done` & `driver-accepted`）！全栈中/英/日三语零重启热切、八重世界线人设矩阵 (`8×3=24`) 与托盘防串味秒切系统、恒定日语原声口型同步、外放抗干扰全双工语音、零落盘看屏游戏陪玩、异步速读与 `[F8/F9]` 安全护栏、`Ctrl+Alt+N` 实验笔记抽屉及轻量安全 MCP 扩展坞全部就绪！**
- **协作分工体系**：
  - **碳基米（`Gemini 4 Carbon`）**：项目主管、全局统筹、契约/代码审核与阶段验收把关人；
  - **氖基米（`Gemini 4 Neon`）**：桌面前端与 Live2D 渲染主力（`apps/desktop/**`）；
  - **氦基米（`Gemini Helium`）**：Python 核心后端、契约与算法主力（`services/core/**`、`shared/**`、`config/**`，全面接替原企划中 DeepSeek 的开发职责）。
- **蓝图档位**：`single-blueprint`（`runtimePersistentBlueprintBudget = 0`，不增设额外持久子蓝图）
- **临时问题支线**：无（`none`）
- **权威文档链**：
  1. 总设计案与运行时多模型协同架构：[`DESIGN.md`](./DESIGN.md)
  2. 分阶段执行蓝图与多模型分工工单：[`BLUEPRINT.md`](./BLUEPRINT.md)
  3. 当前进度与交接指针：[`NEXT.md`](./NEXT.md)（本文件，**唯一工单进度表**）
  4. 碳基米（项目主管）跨会话接班手册：[`CARBON_HANDOFF.md`](./CARBON_HANDOFF.md)（供新对话碳基米快速恢复团队背景、技术红线与 `Phase 4` 派单要点，不另记平行工单状态）

---

## 2. 工单全局台账（Work Packages）

| 工单号 | 阶段 | 任务简述 | 推荐开发模型 | 审核与验收 | 可否并行 | 状态 | 交付与验证证据 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `WP-0.1` | Phase 0 | Git 初始化 + 拉取校验 `Kurisu04` 模型资产与署名 | **氦基米 (Helium)** / 氖基米 | 碳基米 (Carbon) | 可与 `WP-0.2` 并行 | `done` | Git `main` 已初始化；碳基米已补丁锚定 `.gitignore`（`/data/`、`/models/`、`/weights/`、`/logs/`）防误伤 `app/models/` 等源码目录；`assets/model/Kurisu04/` 44 文件与 `LICENSE.md` 经碳基米独立二进制/JSON 复核 100% 通过 |
| `WP-0.2` | Phase 0 | 锁死 WebSocket JSON Schema、表情动作常量表与 `settings.example.toml` | **氦基米 (Helium)** | 碳基米 (Carbon) | 可与 `WP-0.1` 并行 | `done` | `shared/protocol_constants.json`、`shared/ws-protocol.schema.json`、`config/settings.example.toml` 经碳基米独立脚本交叉复核 100% 对齐；锁死跨语言约定：未赋值的非 `nullable` 可选字段一律省略不发（Python Pydantic 统一 `exclude_none=True`） |
| `WP-1.1` | Phase 1 | Electron 透明置顶穿透窗 + WebGL2 Live2D (30/60fps 物理修正) + 不抢焦点气泡 UI | **氖基米 (Neon)** | 碳基米 (Carbon) | **可与 `WP-1.2` 并行** | `done` | Electron 35.7.5 + 纯 WebGL2 Cubism 5.1.0 渲染管线；碳基米独立复测 `typecheck / build / vitest (8/8) / Electron smoke` 全过，并补丁修复 4 处联调交互隐患（`ConfirmBar` 离线才走本地兜底 + 1.5s 告别延迟休眠、防 `set_fps` 反向乒乓回发、陪玩穿透与手动锁定解耦、无焦点窗纯 DOM 选择器替代原生 `<select>`） |
| `WP-1.2` | Phase 1 | Python 本地 WS 网关 + 配置热加载 + `mock_director.py` 调试发令台 | **氦基米 (Helium)** | 碳基米 (Carbon) | **可与 `WP-1.1` 并行** | `done` | `services/core/` 独立 `.venv`（Python 3.14.10）；碳基米独立复测 `pytest` **35/35 passed in 0.75s**（第三方 `jsonschema 4.26.0` Draft 2020-12 回归、`exclude_none=True` 序列化、配置回退热更新、WS 网关与 `mock_director` 闭环），零返修过门 |
| `WP-1.3` | Phase 1 | Phase 1 前后端首通联调与子进程生命周期托管（**桌面实测过门**） | **氦基米 (Helium)** | **碳基米 + 驾驶员** | 汇总联调 | `done` | `backendManager.ts` 无黑窗托管/外部复用/整树秒退清理 + 桌面快捷方式 `Kurisu 04 · 红莉栖.lnk`；碳基米增补 `4.5x` 鼠标指哪儿放大哪儿（Zoom-to-Cursor）、右键自由平移视角、`Ctrl+滚轮` 缩放窗口、动态眼神锚点与单实例锁；**驾驶员桌面真机试玩验收通过（`driver-accepted`）** |
| `WP-2.1` | Phase 2 | 运行时 5 槽位多模型协同路由器（对接 Gemini + DeepSeek-V3 在线 API） | **氦基米 (Helium)** | 碳基米 (Carbon) | **与氖基米 `WP-2.3` 并行**（氦基米内部先 `2.1` 后 `2.2` 防 `.venv` 并发冲突） | `done` | 碳基米独立复测 50/50 通过；氦基米补齐 2 处真网防坑补丁（Gemini 工具 Schema 递归剥离 `additionalProperties` + `StreamingBubbleChunker.finish()` 句尾待播标签不漏发）并经碳基米回归签收 |
| `WP-2.2` | Phase 2 | 四层长期记忆（SQLite FTS5 + 本地 `bge-m3` + 半衰期衰减 + 后台异步归档） | **氦基米 (Helium)** + 碳基米收口 | 碳基米 (Carbon) | **与氖基米 `WP-2.3` 并行** | `done` | 零 GPL 独立实现（`sqlite3` WAL/FTS5 + `numpy 2.5.5`）；碳基米在 `WP-2.4` 补齐本机 **Ollama `bge-m3:567m` (`1024`-dim, `trust_env=False`, 游戏模式 `num_gpu=0` 零显存切换)** 与 `MemoryStore` 惰性建库 + `require_local_bge_m3 = true`；`setup_bge_m3.py check` 实测 `FOUND (Ollama)`，`pytest` **`63 passed in 1.34s`** |
| `WP-2.3` | Phase 2 | 悬浮快捷键输入框 + 手动截屏/剪贴板/拖放文件被动问答前端交互 | **氖基米 (Neon)** + 碳基米收口 | 碳基米 (Carbon) | **与氦基米 `WP-2.1 / 2.2` 并行** | `done` | 独立可聚焦无边框输入子窗 `inputWindow`（主窗严保 `focusable: false`）+ 中文输入法守卫 + `desktopCapturer` 框选/全屏截图 `snipWindow` + 剪贴板/拖放挂载；碳基米在 `WP-2.4` 彻底根治无焦点主窗多轮双击/拖拽失效（剥离 `setPointerCapture` 解决 Win32 `WS_EX_NOACTIVATE` 二轮 `lostpointercapture` 瞬断，改为 50Hz 系统光标锚定拖拽）并消除顶部白标题栏；`typecheck / build / vitest (14/14) / Electron smoke` 全部 0 错通过 |
| `WP-2.4` | Phase 2 | **`First Playable` 首版可玩闭环联调与真机验收门** | **碳基米 (Carbon)**（收官联调） | **驾驶员桌面真机验收** | 阶段门控 | `done` | 新增双标签「Kurisu 04 · 助手设置中心」（**Tab 1 身份与人设调校**：内置 2 套牧濑红莉栖 Amadeus 官方精调预设 + 4 大性格语感模块 + 4 类分情境提示词 + JSON 导入导出 + Live2D 标签协议底座只读锁死；**Tab 2 API 与模型分工**：通用 OpenAI/Gemini 接口动态 `/models` 拉取 + 未填槽位主模型统管 + `bge-m3` 记忆实时检测徽章）；修复 `httpx` 默认 5s 读超时、无焦点多轮双击/拖拽与顶部白标题栏；**驾驶员桌面真机试玩验收通过（`driver-accepted`）** |
| `WP-3.1` | Phase 3 | Fish Audio + GPT-SoVITS 流式合成 + 音量包络 + 自动降级气泡 + STT 预留桩 | **氦基米 (Helium)** + 碳基米收口 | **碳基米 + 驾驶员** | **可与 `WP-3.2` 并行** | `done` | 氦基米交付 `app/tts/` + `app/stt/` + 单轮快速熔断 + `--voice-demo`；碳基米增补 Fish Audio `headers["model"]`（默认 `s2.1-pro-free` 防 `402`）+ 独立 `proxy_url` + **`[ja:...]` 日语原声配音 + 纯中文字幕双轨流式管线**（含 `fast_gate` 漏标自动补译兜底）+ 动作括号朗读清洗、GPT-SoVITS 单卡串行锁与动态权重挂载、以及 `/api/settings/audio`；`pytest` **`78 passed, 1 warning in 1.66s`**；**驾驶员桌面真机试玩验收通过（`driver-accepted`）** |
| `WP-3.2` | Phase 3 | 前端 WebAudio 分句流式队列 + `ParamMouthOpenY` 口型同步 + 托盘与可视化语音设置 | **氖基米 (Neon)** + 碳基米收口 | **碳基米 + 驾驶员** | **可与 `WP-3.1` 并行** | `done` | 氖基米交付 `voicePlayer.ts`、`ParamMouthOpenY` 后置平滑注入与托盘三模式热切；碳基米增补 `onended` 看门狗、有声分句 FIFO 开播音画对齐、设置中心 **Tab 3「语音与听觉」**（含日语配音/中文配音切换与 3 款牧濑红莉栖精选音色芯片）、输入框 `×`/取消/空草稿失焦自动收起，以及 **`Win32MouseBridge`（`user32.GetAsyncKeyState` 硬件按键追踪 + `clean_frameless_gdi` 零白条清零）**；`typecheck / build / vitest (22/22) / smoke` 全绿；**驾驶员桌面真机试玩验收通过（`driver-accepted`）** |
| `WP-4.1` | Phase 4 | 内存差分截屏 + 6 帧时间线拼图 + 反作弊黑屏拦截 + 三档频率陪伴 + 番茄钟/待办 | **氦基米 (Helium)** + 碳基米收口 | **碳基米 + 驾驶员** | **与氖基米 `WP-4.2` 前端线并行** | `done` | 零新增依赖 Win32 GDI + `numpy` + `zlib` 纯内存截屏差分与 6 帧 `2×3` 带 `#序号 HH:MM:SS` 网格拼图、黑/白帧反作弊拦截、隐私黑名单、默认废除未回应 20 分钟自闭锁 + 托盘三档吐槽频率（`high / normal / quiet`）与持久化记忆、番茄钟日常口语扩容与待办持久化；`pytest` **`93 passed in 2.67s`**；**驾驶员桌面真机试玩验收通过（`driver-accepted`）** |
| `WP-4.2` | Phase 4 | 全屏游戏/专注程序检测 → 自然询问 → 陪玩模式 / 安静暂退（退出自动回归）终验 | **氦基米 + 氖基米** + 碳基米收口 | **碳基米 + 驾驶员** | **前后端物理隔离并行 → 终验汇合** | `done` | Win32 全屏/专注 4s 防抖检测、`Slot C` 自然询问、`companion_game`（立即解除静默 + `bge-m3` 切 `cpu_onnx` 零显存）/ `hibernated`（有声告别播完再休眠 + 进程退出自动 `restore_show` 欢迎回来）、托盘主动看屏开关与三档频率持久化、**`Ctrl+Alt+K` 双向随时暂退/唤醒切换 + 托盘常驻暂退按钮**与 `scrubFramelessWindowGdi` 清零；`vitest (30/30) / smoke / E2E` 全绿；**驾驶员桌面真机试玩验收通过（`driver-accepted`）** |
| `WP-4.3` | Phase 4 | 记忆写入防饿死双触发（12 轮定量 + 休眠/退出冲刷）+ 条目 CRUD 重算向量与导出 API | **氦基米 (Helium)** | **碳基米 + 驾驶员** | **与氖基米 `WP-4.4` 并行** | `done` | `ShortTermBuffer.pop_batch` 满 12 轮异步定量归档（防高频聊天饿死且保留并发新轮次）+ 休眠/退出 `flush_pending` 限时冲刷；`/api/memories*` 13 种操作（编辑事实/情景自动重算 `bge-m3` 1024 维向量并重建 FTS5、冬眠唤醒、导入重嵌入）；`pytest` **`93 passed in 2.67s`**；**驾驶员桌面真机验收通过（`driver-accepted`）** |
| `WP-4.4` | Phase 4 | 设置中心 **Tab 4「记忆与印象」** 分条可视化增删改纠偏面板 + 托盘直达入口 | **氖基米 (Neon)** | **碳基米 + 驾驶员** | **与氦基米 `WP-4.3` 并行** | `done` | `settings.html` 升级四标签 + `memoryTab.ts` 纯 DOM 防注入实现（零 `window.prompt/confirm`），支持画像/事实/情景三分区检索、原位编辑重算向量、手动新增、单条删除、冬眠唤醒加固、一键整理草稿与 JSON 备份导入导出 + 托盘直达；`vitest (30/30) / build / smoke` 全绿；**驾驶员桌面真机验收通过（`driver-accepted`）** |
| `WP-5.1` | Phase 5 (`v2.0`) | `/ws/audio` 听觉网关 + 百炼/Soniox/本地离线三引擎 `STTProvider` + 语义回声守卫 + `TurnTaking & turn_epoch` 补充/打断状态机 | **氦基米 (Helium)** + 碳基米收口 | **碳基米 + 驾驶员** | **与氖基米 `WP-5.2` 并行** | `done` | 氦基米交付 `app/stt/` 与 `/api/settings/stt*`；碳基米增补实词开口即断（≥2 有效词防外放 1 字杂音误断）、Soniox `stt-rt-v6` 对象热词与空串 EOS、百炼 `qwen-audio-3.1-asr-flash-streaming` 近讲协议、Fish Audio 持久连接池 + 12s 超时与多句 `[ja:...]` 1 对 1 分句配对、以及 PTT 跨停顿攒句松手即发即断流；`pytest` **`101 passed`**；**驾驶员桌面外放真机验收通过（`driver-accepted`）** |
| `WP-5.2` | Phase 5 (`v2.0`) | Electron `Chromium AEC3` 拾音重采样 + 自动/按键(PTT)双模 + `turn_epoch` 瞬时停嘴与已播回执 + Tab 3 STT 面板 | **氖基米 (Neon)** + 碳基米收口 | **碳基米 + 驾驶员** | **与氦基米 `WP-5.1` 并行** | `done` | 氖基米交付同进程 `AEC3` 16kHz 分包、`StreamingVoicePlayer` 软压音/瞬断、`SttCapsule`、Tab 3 STT 面板与托盘菜单；碳基米增补单句 `chunkId` 精确回执、Tab 3 串行保存防覆盖、Electron `media` 权限显式放行及 `Alt+V` `GetAsyncKeyState` 物理松手检测（真 Hold-to-Talk）；`vitest (35/35) / smoke` 全绿；**驾驶员桌面外放真机验收通过（`driver-accepted`）** |
| `WP-5.3` | Phase 5 (`v2.0`) | Phase 5 外放抗干扰与开口即打断全栈联调 & 桌面真机验收门 | **碳基米 (Carbon)** | **碳基米 + 驾驶员** | 阶段门控 | `done` | 双 WS 联调 `PHASE5_E2E_OK` + 真网三句连发 Fish Audio 100% `mode=voice` + Soniox `stt-rt-v6` 实连；**驾驶员桌面真机试玩确认抵达完美世界线（`driver-accepted`）** |
| `WP-6.1` | Phase 6 (`v2.0`) | 后台异步任务器 `BackgroundTaskRunner` + 联网查资料/网页文档速读(①) + 剪贴板/受控文件整理与系统小助手(②) + `[F8/F9]` 写操作审批 | **氦基米 (Helium)** + 碳基米收口 | **碳基米 + 驾驶员** | **与氖基米 `WP-6.2` 并行** | `done` | 氦基米交付 `app/notebook/`、`app/tools/{approval,practical,task_runner}`、`/ws/tasks` 与 `/api/settings/tools`；碳基米增补后台工具单轮短路、`_report_lock` + `_speech_guard_until` 不丢汇报、日语真假名硬门禁（防 `・` 中文串音）、自然口语笔记意图扩容、HTTP 302 逐跳 SSRF 拦截与敏感密钥文件禁读；`pytest` **`110 passed`**；**驾驶员桌面真机验收通过（`driver-accepted`）** |
| `WP-6.2` | Phase 6 (`v2.0`) | `ConfirmBar` 多行操作预览扩展 + 后台任务运行态微标 + 联网与笔记安全目录设置 | **氖基米 (Neon)** + 碳基米收口 | **碳基米 + 驾驶员** | **与氦基米 `WP-6.1` 并行** | `done` | 氖基米交付 `ConfirmBar` 琥珀金多行 `tool_confirm_*` 模式、`TasksWsClient` + `TaskBadge`、设置中心 **Tab 5「实用工具与安全」** 与托盘直达；碳基米增补 Tab 5「打开文件夹」原生资源管理器直达、`VoiceQueueController` 后台汇报队尾顺接不腰斩、离线 `tool_confirm_*` 免误休眠与白名单文案对齐；`vitest (42/42) / build / smoke` 全绿；**驾驶员桌面真机验收通过（`driver-accepted`）** |
| `WP-7.1` | Phase 7 (`v2.0`) | 实验笔记/对话历史/待办聚合 REST API (`/api/notebook/*`) + 轻量安全 MCP 客户端扩展坞 (`stdio`/`http` + `[F8/F9]` 分级护栏 + `/api/settings/mcp*`) | **氦基米 (Helium)** + 碳基米收口 | **碳基米 + 驾驶员** | **与氖基米 `WP-7.2` 并行** | `done` | 氦基米交付 `app/mcp/`、`NotebookStore` 历史与 `mcp_result`、`/api/notebook/*` 与 `/api/settings/mcp*`；碳基米增补打断语音 `source="voice"` 溯源、看屏吐槽/后台汇报自动记入历史表，以及 Windows `MCPStdioClient.close()` `taskkill /F /T` 整树静默清理与 `Proactor` 管道零告警关闭；`pytest` **`116 passed`**；驾驶员确认完工 |
| `WP-7.2` | Phase 7 (`v2.0`) | 「Amadeus 实验笔记与对话历史」独立毛玻璃侧边抽屉 (`Ctrl+Alt+N`) + Tab 5 MCP 扩展坞可视化管理与 `mcpServers` JSON 一键导入 | **氖基米 (Neon)** + 碳基米收口 | **碳基米 + 驾驶员** | **与氦基米 `WP-7.1` 并行** | `done` | 氖基米交付独立 `notebookWindow`（零 `innerHTML` 纯 DOM 安全 Markdown 渲染、头顶徽标点击直跳详情）与 Tab 5 `mcpPanel.ts`（支持 Claude/Cursor `mcpServers` JSON 一键粘贴导入）；碳基米缝合 5 处前后端 REST JSON 契约差异并升级双行问答回合历史卡片；`vitest (49/49) / smoke / Node+Python+MCP E2E` 全绿；驾驶员确认完工 |
| `WP-8.1` | Phase 8 (`v2.0`) | 后端三语大脑 (`zh-CN / en / ja`) + 6 套母语级人设库 + 恒定日语原声三语字幕管线 + 三语工具唤醒与外放日语防回声 | **氦基米 (Helium)** + 碳基米终核 | **碳基米 + 驾驶员** | **与氖基米 `WP-8.2` 严格物理隔离并行** | `done` | Win32 `GetUserDefaultLocaleName` 自动识别、`/api/settings/locale`、6 套中/英/日母语级官方人设联动（保护自建预设）、`en` 双轨 `[ja:...]` + 漏标自动补译日语、`ja` 零双轨损耗单轨 + 惯性标签防空泡回填、三语工具意图与 `EchoGuard` 日语原声双登记全部就位；`pytest` **`120 passed`**；**驾驶员验收通过（`driver-accepted`）** |
| `WP-8.2` | Phase 8 (`v2.0`) | 前端五窗口 + 托盘零重启三语热切换 (`zh-CN / en / ja`) + 系统语言自动识别 + 国际开源三语 `README` (`EN / ZH / JA`) | **氖基米 (Neon)** + 碳基米终核 | **碳基米 + 驾驶员** | **与氦基米 `WP-8.1` 严格物理隔离并行** | `done` | 编译期强类型三语字典 `i18n.ts`、系统托盘 + 设置顶栏双入口零重启热切、5 窗口全量本地化，以及默认英文 `README.md` + `README.zh-CN.md` + `README.ja.md` 顶部互跳与 `@linaqruf_` 署名核验通过；`vitest (54/54) / smoke / Node+Python E2E` 全绿；**驾驶员验收通过（`driver-accepted`）** |
| `WP-9.1` | Phase 9 (`v2.1` 演进) | 双轨 TTS 连续标点防复读修复 + 八重克里斯蒂娜三语世界线人设库 (`8×3=24`) + 防串味登场广播与托盘一键秒切系统 | **碳基米 (Carbon)** | **碳基米 + 驾驶员** | 全栈闭环 | `done` | 根治 `哈……？！` 双标点与单标签多子句导致的日语 TTS 二次补译复读；交付双生 `Amadeus`（初始终端 vs 电子幽灵）+ `深夜实验室 / LabMem 004 / @channel 栗悟饭 / Steins;Gate 1.048596 / 魔鬼审稿学姐 / α 0.571024` 共 24 套三语预设、切线自动清短期语风缓存 + 日语登场语音广播 + 专属戳头/陪玩/休眠台词 + 托盘 `🎭 世界线人设` 秒切子菜单；`pytest 124 passed`、`Vitest 55 passed`、`smoke` 与跨栈真进程 `WORLDLINE_FULLSTACK_E2E_OK` 全绿；**驾驶员桌面真机试玩验收通过（`driver-accepted`）** |
| `WP-9.2` | Phase 9 (`v2.1` 安全加固) | 本地网关动态会话令牌与防 DNS 重绑定/防跨站校验 + MCP 探活密钥隔离 + Electron 五窗口 CSP / `sandbox: true` / IPC 来源校验 / 拖放白名单 | **碳基米 (Carbon)** | **碳基米 + 驾驶员** | 全栈闭环 | `done` | HTTP `/api/*` 与三路 WS (`/ws`、`/ws/audio`、`/ws/tasks`) 强制校验 `KURISU_GATEWAY_TOKEN`、`Host` 白名单与 `Origin` 来源；`merge_mcp_server_for_probe` 仅在 `transport/command/args/url` 完全未变时复用已存密钥；5 个 HTML 窗口全量实装 CSP（`script-src 'self' 'wasm-unsafe-eval'`）、`sandbox: true` 自包含预加载、全通道 `isTrustedIpcSender` 校验及拖放路径闭包白名单 + 敏感凭据禁读；`pytest 127 passed`、`Vitest 59 passed`、Electron `sandbox: true` WebGL2 `smoke` 与纯净沙盒一键安装包自检全绿 |

---

## 3. 最近一次会话交接摘要

- **`Kurisu 04 v2.1.0` 全栈本地安全边界加固（`P0 + P2`）与一键安装包同步更新（2026-12-21 · 驾驶员拍板 + 碳基米 `Gemini 4 Carbon` 实施）**：
  1. **【P0 本地网关动态令牌与防重绑定/防跨站拦截】**（[`server.py`](./services/core/app/server.py)、[`main.py`](./services/core/app/main.py)、[`backendManager.ts`](./apps/desktop/src/main/backendManager.ts)、[`wsClient.ts`](./apps/desktop/src/renderer/net/wsClient.ts)、[`audioWsClient.ts`](./apps/desktop/src/renderer/net/audioWsClient.ts)、[`tasksWsClient.ts`](./apps/desktop/src/renderer/net/tasksWsClient.ts)）：Electron 启动托管后端时自动生成 192-bit 随机 `KURISU_GATEWAY_TOKEN`（独立直接启动 `python -m app.main` 亦默认自动生成随机令牌）；全部 REST 接口（除零敏感探针 `/health`）与 `/ws`、`/ws/audio`、`/ws/tasks` 三路 WebSocket 均强制校验 `Host` 本地白名单（封堵 DNS Rebinding）、`Origin` 来源白名单（拦截任意外部网页与非授权本地 Web 端口跨站访问）及常量时间 `hmac.compare_digest` 会话令牌。
  2. **【P0 MCP 探活已存密钥严格隔离】**（[`settings_manager.py`](./services/core/app/settings_manager.py)）：收紧 `merge_mcp_server_for_probe`，仅当探活请求的 `transport`、`command`、`args`、`url` 与已保存服务配置完全一致时才复用旧 `env` / `headers` 密钥；一旦命令、参数或地址发生任何变更，立即清空继承密钥，彻底杜绝借相同 `id` 替换 `command` 套取环境变量密钥。
  3. **【P2 Electron 五窗口 CSP、`sandbox: true`、IPC 调用方校验与拖放路径白名单】**（5 个 HTML 入口、[`index.ts`](./apps/desktop/src/main/index.ts)、[`preload/index.ts`](./apps/desktop/src/preload/index.ts)、[`passiveInput.ts`](./apps/desktop/src/main/passiveInput.ts)）：全量启用严格 `Content-Security-Policy`（`script-src 'self' 'wasm-unsafe-eval'` 兼容 Cubism 5 WebAssembly，`connect-src` 锁定 `127.0.0.1` 与 `kurisu-asset:`）、将 5 个 `BrowserWindow` 全部切换为 `sandbox: true` 并实现零外部相对 `require` 的自包含类型安全预加载脚本、通过 `isTrustedIpcSender` 统一拦截非本地渲染目录的 IPC 调用与外部导航，并在预加载闭包内维护真实 `File` 拖放授权白名单 + 主进程敏感凭据黑名单（硬拦截 `settings.toml`、`persona.custom.json`、`.env*`、`id_rsa*`、`*.pem/*.key/*.kdbx`）。
  4. **全量验证证据**：后端 `pytest` **`127 passed in 4.67s`**（新增 [`test_security_hardening.py`](./services/core/tests/test_security_hardening.py)）；前端 `npm run typecheck` 0 错、`npm run build` 更新 `dist/`、Vitest **`14 files / 59 tests passed`**（新增 [`securityHardening.test.ts`](./apps/desktop/tests/securityHardening.test.ts)）、Electron `sandbox: true` WebGL2 `SMOKE_REPORT ok: true` 通过。

- **`Kurisu 04 v2.1.0` 正式封板与 GitHub 推送（2026-12-21 · 驾驶员真机终验 `driver-accepted` + 碳基米 `Gemini 4 Carbon` 封板）**：
  1. **双轨日语 TTS 连续标点与多子句防复读加固**（[`tag_parser.py`](./services/core/app/router/tag_parser.py)、[`orchestrator.py`](./services/core/app/router/orchestrator.py)）：对称吸收连续句末标点与右引号（`？！`、`！？`、`！”` 等）、拦截跨包纯标点分块消耗 `_pending_spoken`、支持单 `[ja:...]` 多子句自动聚合超短感叹词与新标签边界尾巴归并，并在 `orchestrator.py` 增设超长显式 `[ja:...]` 后续漏标补译重合度去重锁。
  2. **八重克里斯蒂娜三语人设矩阵（`8 世界线 × 3 语言 = 24` 套内置精调预设）**（[`persona.default.json`](./config/persona.default.json)、[`persona_store.py`](./services/core/app/prompts/persona_store.py)、[`kurisu.py`](./services/core/app/prompts/kurisu.py)）：交付双生 `Amadeus`（`0.337187 初始终端` 纯粹清醒 AI 助手 vs `0.337199 电子幽灵` 萌生自我与本尊暗暗较劲）、`1.048728 深夜实验室`、`1.130205 LabMem 004 秋叶原盛夏真身`、`1.130426 栗悟饭与龟波功 @channel 潜伏网瘾少女`、`1.048596 Steins;Gate 恋人线`、`0.456903 维克多研究室魔鬼审稿学姐`、`0.571024 α 世界线时间跳跃前夜`；全部支持中/英/日切换家族自动联动、旧版未改原厂快照平滑升级，以及各世界线专属戳头/戳鼻/陪玩/休眠/唤醒三语气泡 + 日语原声台词。
  3. **防串味世界线跳越与系统托盘一键秒切**（[`server.py`](./services/core/app/server.py)、[`tray.ts`](./apps/desktop/src/main/tray.ts)、[`index.ts`](./apps/desktop/src/main/index.ts)、[`settingsMain.ts`](./apps/desktop/src/renderer/settings/settingsMain.ts)、[`ipc.ts`](./apps/desktop/src/shared/ipc.ts)、[`i18n.ts`](./apps/desktop/src/shared/i18n.ts)）：切人设瞬间自动清空 `MultiModelRouter._history` 最近 8 轮短期语风惯性（100% 保留 `bge-m3` 长期记忆库不丢），用新世界线登场台词锚定首轮语气并异步广播专属表情动作与日语原声气泡；系统托盘右键新增 **`🎭 世界线人设 ▸`** 单选子菜单并与设置中心 Tab 1 按语言分组下拉框双向实时同步。
  4. **`v2.1.0` 稳态自动化回归基线**：后端 `pytest` **`124 passed, 1 warning in 4.53s`**；前端 `npm run typecheck` 0 错、`npm run build` 更新 `dist/`、Vitest **`13 files / 55 tests passed`**、`npm run smoke`（Cubism 5.1.0 WebGL2）通过；独立随机端口跨栈联调 `WORLDLINE_FULLSTACK_E2E_OK` 全绿；驾驶员桌面真机测试确认通过，正式封装推送 `v2.1.0`。

- **`Kurisu 04 v2.0.0` 国际正式版终验封板与 GitHub 推送（2026-12-21 · 驾驶员终验 `driver-accepted` + 碳基米 `Gemini 4 Carbon` 封板）**：
  - 驾驶员确认 `Phase 7`（`Ctrl+Alt+N` Amadeus 实验笔记毛玻璃抽屉 + 轻量安全 MCP 客户端扩展坞）与 `Phase 8`（全栈中/英/日三语零重启热切 + 恒定日语原声三语字幕管线 + 国际开源三语 `README`）全部验收通过，授权封装推送 `v2.0.0` 并刷新跨窗口接班文档 [`CARBON_HANDOFF.md`](./CARBON_HANDOFF.md)。
  - `v2.0.0` 稳态自动化回归基线：后端 `pytest` **`120 passed, 1 warning in 4.62s`**；前端 `npm run typecheck` 0 错、`npm run build` 5 入口构建完成、Vitest **`13 files / 54 tests passed`**、`npm run smoke`（Cubism 5.1.0 WebGL2）通过、跨栈真进程联调全绿。
- **`v2.0` 国际化终章 `Phase 8`（`WP-8.1` & `WP-8.2`）独立交叉终核与跨栈真进程联调 100% 通过（2026-12-21 · 碳基米 `Gemini 4 Carbon` · `done`）**：
  - **零越界与契约零偏差**：前后端预先锁死的 `/api/settings/locale` 契约与 6 套预设 ID 一次严丝合缝连通；零触碰 `shared/ws-protocol.schema.json`、`win32MouseBridge.ts`（`mainWindow` 严保 `focusable: false`）及用户私有 `config/settings.toml` / `config/persona.custom.json`；碳基米在终审中顺手去除了 `services/core/app/server.py` 中后台任务完成记录的一处双写重影。
  - **全量自动化与跨栈真进程联调证据**：
    - 后端 `pytest`：**`120 passed, 1 warning in 4.62s`**（含 `test_phase8_i18n.py` 覆盖系统语言识别、6 套预设联动与自建预设保护、`en` 双轨 `[ja:...]` 及漏标自动补译日语、`ja` 单轨零损耗及惯性标签回填防空泡、英/日工具意图唤醒、外放日语 `voice_line` 防回声）；
    - 前端 `npm run typecheck` 0 错（三语词典编译期 100% 键对齐）、`npm run build`（更新 `dist/`）、Vitest **`13 files / 54 tests passed`**（含 `phase8I18n.test.ts`）、`npm run smoke`（Cubism 5.1.0 WebGL2）通过；
    - 跨栈真进程联调（Node `dist/shared/i18n.js` + 独立端口 Uvicorn）：`PHASE8_FULLSTACK_E2E_OK={"phase8FullStackE2E":true,"enPreset":"kurisu_amadeus_en","jaPreset":"kurisu_amadeus_ja","customPreserved":"my_custom_lab","voiceLanguageIntact":"ja","uiSampleEn":"Quit Kurisu 04","uiSampleJa":"Kurisu 04 を終了"}`；根目录 [`README.md`](./README.md)（English 主门面）、[`README.zh-CN.md`](./README.zh-CN.md)、[`README.ja.md`](./README.ja.md) 互跳与 `@linaqruf_ × Astra` 署名核验全部通过。
- **`v2.0` 国际化收官章 `Phase 8`（`WP-8.1` & `WP-8.2`：全栈三语 `zh-CN / en / ja` + 恒定牧濑红莉栖日语原声 + 国际开源三语门面）正式立项派单（2026-12-21 · 驾驶员拍板 + 碳基米 `Gemini 4 Carbon` 契约锁死）**：
  - 驾驶员确认 `Phase 7` 完工（`WP-7.1`、`WP-7.2` 置为 `done`），拍板将项目升级为面向全球中文、英语与日语玩家开箱即用的国际化版本（单仓库三语一体热切 + 恒定日语原声配音 + 默认英文 `README.md` 置顶互跳 `README.zh-CN.md` / `README.ja.md`）。
  - 已在 [`DESIGN.md`](./DESIGN.md) §6.4 与 [`BLUEPRINT.md`](./BLUEPRINT.md) §3 Phase 8 锁死跨端唯一接口契约（`[app].locale = "auto" | "zh-CN" | "en" | "ja"`、`GET / POST /api/settings/locale` 固定返回 `{ ok, preference, locale, active_preset_id }`、前后端物理目录 100% 零重叠并行）。
- **`v2.0 Phase 7`（`WP-7.1` & `WP-7.2`）独立交叉审查、7 处跨端契约/运行时外科手术缝合与全栈联调通过（2026-12-21 · 碳基米 `Gemini 4 Carbon` · `done`）**：
  - **白名单与五大红线审计 100% 通过**：氦基米与氖基米零越界、零新增第三方重编译依赖、零触碰 `shared/ws-protocol.schema.json`、`win32MouseBridge.ts`（`mainWindow` 严保 `focusable: false`）及用户私有 `config/settings.toml`；`markdownRenderer.ts` 与 `mcpPanel.ts` 全程纯 DOM `createElement/textContent` 构建（零 `innerHTML`、放行安全 `https://` / `mailto:` 并硬拦截 `javascript:` / `data:` / `file:`），`/api/settings/mcp*` 仅回显 `env_keys` / `header_keys` 键名（零密钥值泄露）。
  - **经驾驶员授权执行的 7 项跨端缝合与 Windows 运行时加固**：
    1. **【P0 前后端产物列表与详情字段适配】**（`apps/desktop/src/shared/ipc.ts`、`src/main/index.ts`）：通过纯函数适配器 `adaptBackendArtifactsList` / `adaptBackendArtifactDetail` 双向对齐后端 `{items, preview}`、`markdown_content` 与前端 `{artifacts, summary}`、`content_md`，使既有 `kurisu_notebook.db` 内的历史速读与笔记开箱即显；
    2. **【P0 导出 `.md` 动作名与返回路径对齐】**（`apps/desktop/src/shared/ipc.ts`、`src/main/index.ts`）：`toBackendArtifactMutateBody` 将前端 `action: "export"` 映射为后端 `"export_md"`，`adaptBackendArtifactMutateResult` 将后端返回 `path` 归一化为 `exported_path` + `output_dir`，确保抽屉「导出 .md」与「打开目录」一键贯通；
    3. **【P0 对话回溯回合结构与四类来源标签对齐】**（`apps/desktop/src/shared/ipc.ts`、`src/renderer/notebook/notebookHelpers.ts`、`notebookMain.ts`、`notebook.css`）：适配后端单轮 `{turn_id, source, user_text, assistant_text, interrupted}` 结构，升级为双行问答回合卡片（`你：…` + `红莉栖：…`），完整展示 `⌨️ 文本`、`🎙️ 语音`、`👁️ 看屏陪伴`（`proactive`）、`📑 后台回报`（`task`）及 `⚡ 中途打断` 徽章；
    4. **【P0 日程与任务面板后台任务字段对齐】**（`apps/desktop/src/shared/ipc.ts`、`src/main/index.ts`）：`adaptBackendTasksView` 对齐后端 `background_tasks` 与前端 `tasks`；
    5. **【P0 Tab 5 MCP 握手探活载荷解包】**（`apps/desktop/src/shared/ipc.ts`、`src/main/index.ts`）：`unwrapMcpProbePayload` 在主进程自动解包 `{ server: ... }` 为平铺对象送往 `/api/settings/mcp/probe`，与后端 `merge_mcp_server_for_probe` 按 `id` 合并已保存密钥无缝衔接；
    6. **【P1 语音打断来源溯源 + 看屏吐槽/后台汇报入历史表】**（`services/core/app/stt/turn_taking.py`、`app/server.py`）：在 `TurnTakingController` 记录 `input_source` 与 `last_interrupted_source`（根治语音提问被打断时因 `channel="fast_chat"` 误标为 `text` 的问题），并将 `active_router.on_proactive_recorded` 接入 `active_notebook.record_history`，使看屏吐槽与后台速读/MCP 汇报全部可在抽屉回溯；
    7. **【P1 Windows `npx` MCP 子进程整树静默清理 & Python 3.14 `Proactor` 零告警】**（`services/core/app/mcp/client.py`）：`MCPStdioClient.close()` 在 Windows 下调用带 `CREATE_NO_WINDOW` 的 `taskkill /F /T /PID` 清理 `npx.cmd -> cmd.exe -> node.exe` 整棵进程树，并显式关闭 `proc._transport`，彻底消除 `_ProactorBasePipeTransport.__del__` `ValueError: I/O operation on closed pipe` 告警。
  - **全套自动化与跨栈真进程联调证据**：
    - 后端 `pytest`：**`116 passed, 1 warning in 4.58s`**（新增 `Phase 7` 契约、MCP stdio/HTTP、安全隔离与打断/主动历史回归单测）；
    - 前端 `npm run typecheck` 0 错、`npm run build` **5 页入口（`index / input / snip / settings / notebook`）262ms 构建更新 `dist/`**、Vitest **`12 files / 49 tests passed`**、`npm run smoke`（Cubism 5.1.0 WebGL2）通过；
    - 独立随机端口真实 Uvicorn + Node 编译产物 `dist/shared/ipc.js` + 真实 Python `stdio` MCP 子进程联调：`PHASE7_FULLSTACK_E2E_OK={"phase7FullStackE2E":true,"artifactExported":"FG204 速读纪要.md","historySources":["proactive","voice"],"todoCount":1,"pomodoroActive":true,"mcpProbeTools":["echo_lab"],"zeroSecretLeak":true}`。
- **`v2.0 Phase 6`（`WP-6.1` & `WP-6.2`）独立交叉审查、6 处真机/安全外科手术收口与双 WS 联调通过（2026-12-20 · 碳基米 `Gemini 4 Carbon` · `driver-accepted` 已推送 `f9130b2`）**：
  - **白名单与红线审计通过**：氦基米与氖基米零越界、零新增第三方重编译依赖、零触碰 `shared/ws-protocol.schema.json`、`win32MouseBridge.ts`（`mainWindow` 严保 `focusable: false`）及用户私有 `config/settings.toml`；本地文件操作零任意 shell 执行、零永久删除（仅移动归档并带 `_1` 防重名覆盖）。
  - **经驾驶员授权执行的 6 项真机/安全收口补丁**：
    1. **【P0 后台汇报不吞句 + 陪玩态保护】**（`services/core/app/server.py`）：修复 `_on_bg_task_finished` 在红莉栖仍在合成/播放前台接单台词（`thinking / speaking` 或 `turn_taking.assistant_playing`）时直接丢弃快任务完成汇报的竞态（现礼貌轮询等待至多 15s 等接单话说完再主动汇报，并同步记入短期上下文 `record_proactive_turn` 供追问），同时修复 `companion_game` 全屏陪玩时查资料汇报后状态被重置为 `idle` 的缺陷；
    2. **【P0 审批状态回调参数顺序修正】**（`services/core/app/tools/approval.py`）：真实双 WS 联调捕获 `on_status("awaiting_confirm", "等待 [F8/F9] 审批：...")` 颠倒了 `(progress_text, status)` 顺序（原本会导致前端胶囊显示英文 `"awaiting_confirm"` 且任务状态停在 `running`），现已校准为 `(f"等待 [F8/F9] 审批：{action_title}", "awaiting_confirm")`；
    3. **【P1 HTTP 重定向逐跳 SSRF 拦截】**（`services/core/app/tools/practical.py`）：将网页抓取改为受控 5 跳重定向循环，每一跳 Location 均强制经 `validate_public_http_url` 校验，封死公网 `302 -> http://127.0.0.1:...` 绕过；
    4. **【P1 敏感凭据文件防读保护】**（`services/core/app/tools/practical.py`）：`read_local_document` 新增 `is_sensitive_secret_file` 硬拦截 `settings.toml`、`persona.custom.json`、`.env*`、`id_rsa*`、`*.pem/*.key/*.pfx/*.kdbx`，防止明文密钥被误读入实验笔记数据库；
    5. **【P1 前端离线工具审批免误休眠】**（`apps/desktop/src/renderer/main.ts`）：`ConfirmBar.onReply` 离线兜底补齐 `!isToolConfirmPromptId(promptId)` 守卫，断线时按 `F9` 驳回写文件绝不误触发全屏游戏休眠/移角；
    6. **【P2 前后端目录白名单文案对齐】**（`apps/desktop/src/renderer/settings/toolsTab.ts`、`apps/desktop/settings.html`）：将 Tab 5 空目录白名单提示对齐为真实后端策略（留空默认允许系统/工程禁区外文件夹经 `[F8/F9]` 审批整理；添加后严格锁定仅限白名单目录）。
  - **自动化与真实双 WS 联调证据**：后端 `pytest` **`109 passed, 1 warning in 3.38s`**；前端 `npm run typecheck` 0 错、`npm run build` 209ms 更新 `dist/`、Vitest **`11 files / 41 tests passed`**、`npm run smoke` 通过；独立端口 Uvicorn `/ws` + `/ws/tasks` 双通道联调 `PHASE6_E2E_OK={"promptId": "tool_confirm_85b0b745e4", "awaitingBadgeText": "等待 [F8/F9] 审批：写入实验笔记", "artifactId": "art_4cd85d68b1", "noteWritten": "steins_gate_brief.md", "reportBubble": "已经把笔记存到 steins_gate_brief.md 里了。", "perceptionModeIntact": "idle"}`。
- **`v2.0 Phase 5` 驾驶员真机终验正式封板（`driver-accepted`）& `Phase 6` 双线并行启动（2026-12-20 · 驾驶员签收 + 碳基米 `Gemini 4 Carbon` 派单）**：
  - 针对驾驶员桌面实测反馈，碳基米完成两项终验加固：① `FishAudioProvider` 升级持久 HTTP 连接池 + `12.0s` 在线超时，并在 `StreamingBubbleChunker` 实装多句 `[ja:...]` 按日文句号 1 对 1 分句配对（消除 `gemini-3.8-flash` 合写 `[ja:...]` 触发第 2 句 4.5s 补译超时掉声，真网三句连发 100% `mode=voice`）；② 将 `Alt+V` 全局快捷键升级为基于 `GET /api/window/keystate`（`GetAsyncKeyState` 零键盘钩子）的**真 Hold-to-Talk（按住跨停顿攒句不抢答，松手整段合并发送并当场关麦退出识别态）**。
  - 驾驶员重启客户端实测验收通过（“我们已经抵达了最完美的世界线”），`WP-5.1`、`WP-5.2`、`WP-5.3` 全部封板为 `done`（后端 `pytest 101 passed`，前端 `Vitest 35 passed`）；现正式派发 `Phase 6`（`WP-6.1` 氦基米 + `WP-6.2` 氖基米）。
- **`v2.0 Phase 5`（`WP-5.1` & `WP-5.2`）独立交叉审查、7 处跨端真机外科手术收口与双 WS 联调过门（2026-12-19 · 碳基米 `Gemini 4 Carbon` · `approved_by_carbon` 待驾驶员外放真机终验）**：
  - **白名单与红线审计通过**：氦基米与氖基米零越界、零新增第三方重编译依赖、零触碰 `shared/ws-protocol.schema.json`、`win32MouseBridge.ts`（`mainWindow` 严保 `focusable: false`）及用户私有 `config/settings.toml`。
  - **碳基米跨端走读捕获并收口的 7 处真实环境隐患**：
    1. **【P0 开口即断真双工】** 修复后端 `STTManager._on_provider_transcript` 原本等到 `is_final=True`（整句说完停顿 1.2s）才触发打断的延迟缺陷：在 `TurnTakingController` 新增 `notify_user_speech_onset`，自动模式下收到通过回声守卫的首个真实字词（`is_final=False`）即刻下发 `stt.interrupt(action="abort")` 停嘴并截断记忆；
    2. **【P0 逐句记忆截断颗粒度对齐】** 补齐前端 `StreamingVoicePlayer` 对单句 `chunkId: msg.id` 的开播回执（原先只报整轮共享 `utterance_id`，会导致已入队未开播的第 2、3 句在打断时混入记忆）；
    3. **【P0 百炼真实协议与近讲模型对齐】** 默认模型校准为支持 `vad_model="near_meeting_16k"` 近讲抗咳嗽与内联字典热词 `vocabulary: dict[str, int]` 的 `qwen-audio-3.1-asr-flash-streaming`（同时向下兼容 `paraformer-*`）、补齐 `task-started / task-failed` 握手校验使跨地域 Key 自动回退新加坡生效，并过滤 `heartbeat` 心跳空句；
    4. **【P0 前后端百炼地域枚举对齐防 422】** 修复 `settings.html` 地域下拉值 `cn-beijing / ap-southeast-1` 与后端 `beijing / singapore` 不一致导致的保存 422 报错（两端同步归一化双保险）；
    5. **【P0 Tab 3 保存防并发覆盖竞态】** 将 `settingsMain.ts` 中 `Promise.all([saveAudioSettings, saveSttSettings])` 改为串行保存，并在后端 `settings_manager.py` 加 `threading.RLock()` 与唯一 PID/UUID 临时文件后缀，根治 Windows `os.replace` 并发互踩；
    6. **【P1 `/ws` 主聊流异步可打断 + Windows `Proactor` 发送锁串行化】** 将 `/ws` 的 `UserChatMessage` 挂入 `tt.attach_task` 后台协程使键盘提问的长回复也能被麦克风随时打断，并将 `GatewayState` 与 `STTManager` 的 `_send_lock` 覆盖至 `ws.send_text / send_json` 防止高并发帧触发 `ProactorEventLoop` 写冲突；
    7. **【P1 Electron 本地麦克风权限显式放行】** 在 `src/main/index.ts` 注册 `setPermissionCheckHandler / setPermissionRequestHandler` 放行本地窗口 `'media'` 权限，并在未开总开关按 PTT 时弹出温和提示且即刻释放麦克风。
  - **自动化与双 WS 联调证据**：后端 `pytest` **`100 passed, 1 warning in 2.92s`**；前端 `npm run typecheck` 0 错、`npm run build` 211ms 更新 `dist/`、Vitest **`10 files / 35 tests passed`**、`npm run smoke` 通过；真实 Uvicorn `/ws` + `/ws/audio` 双通道联调 `PHASE5_E2E_OK={"echoDropped": true, "instantAbortEpoch": 2, "turn1MemoryAssistant": "第一句已经播出去了。", "turn2MemoryAssistant": "收到你的打断，马上处理新问题。"}`。
- **`Kurisu 04 v1.0.0` GitHub 推送完成 & `v2.0`（`Phase 5 ~ Phase 7`）正式立项派单（2026-12-19 · 驾驶员拍板 + 碳基米 `Gemini 4 Carbon` 统筹）**：
  - `v1.0.0` 已采用 `-s ours` 无损合并推送至 `https://github.com/SmZ996/kurisu-04`（`main` 提交 `106e8fb` + 远端标签 `v1.0.0`）。
  - 驾驶员拍板 `v2.0` 范围：① **外放抗干扰全双工 STT**（融合 `Shiny Colors` 的 Chromium `AEC3` + 实词确认补充/打断状态机 与 `Amadeus` 的 `turn_epoch` 代数戳止损，保留按键说话与自动识别双模式，接入阿里云百炼、Soniox 与本地离线识别接口）；② **实用功能一至三**（联网查资料与网页/本地文档速读、剪贴板/受控文件整理与系统小助手、Amadeus 实验笔记与历史对话抽屉；外部编程 CLI 与 MCP 暂不纳入）。
  - 已在 [`DESIGN.md`](./DESIGN.md §6) 与 [`BLUEPRINT.md`](./BLUEPRINT.md §3) 锁死 `/ws/audio` 契约与 `WP-5.1 ~ WP-7.2` 共 7 张工单，当前双线并行派发 `WP-5.1`（氦基米）与 `WP-5.2`（氖基米）。
- **`Kurisu 04 v1.0.0` 正式定稿封板与 Git 标签归档（2026-12-19 · 驾驶员终验 `driver-accepted` + 碳基米 `Gemini 4 Carbon` 封板）**：
  - 驾驶员确认保留 Tab 3 三款 Fish Audio 红莉栖精选音色芯片作为快捷选项（同时支持玩家自由输入任意 Fish Audio `reference_id` 或切换外接本地 `GPT-SoVITS`），并确认 `Phase 4`（主动看屏陪伴、CS2 全屏游戏陪玩与 `Ctrl+Alt+K` 双向随时休眠/唤醒、记忆防饿死双触发及 Tab 4「记忆与印象」管理台）全部验收通过，授权封装 `v1.0.0` 正式版并进入 `v2.0` 规划。
  - 全量交付回归基线：后端 `pytest` **`93 passed, 1 warning in 2.67s`**；前端 `npm run typecheck` 0 错、`npm run build` 通过、Vitest **`9 files / 30 tests passed`**、`npm run smoke`（Cubism 5.1.0 WebGL2）通过、Electron + Python `Phase 4` 全栈联调通过；新增项目根目录 [`README.md`](./README.md) 并完成 `v1.0.0` Git 提交与标签归档（零私有密钥、零个人数据入库）。
- **记忆防饿死双触发与第四标签「记忆与印象」管理台独立审核签收（2026-12-19 · 碳基米 `Gemini 4 Carbon` · `WP-4.3` & `WP-4.4` 零返修过门）**：
  - **后端 `WP-4.3`（氦基米交付）**：`ShortTermBuffer.pop_batch` + `FourLayerMemoryEngine.record_turn` 实装「静默满 180s」与「草稿满 12 轮」双触发异步定量归档（不阻塞聊天、不丢并发后继轮次、失败自动 `restore_front`），并在 `stop()` 退出与 `_enter_hibernate_mode()` 休眠时自动执行 `flush_pending` 限时冲刷；`MemoryStore` + `/api/memories` / `/api/memories/mutate` / `/api/memories/export` 完整实现 13 种操作（编辑事实或情景时自动调用本机 `bge-m3` 重新生成 1024 维向量并重建 FTS5 分词，删除时三表零残留）；`pytest` **`93 passed, 1 warning in 2.52s`**，且经只读实测与现有 `kurisu_memory.db`（5 条事实 + 7 条情景，100% 含 1024 维向量）无缝兼容。
  - **前端 `WP-4.4`（氖基米交付）**：系统托盘新增「记忆库查看与调整…」直达菜单，`settings.html` + `src/renderer/settings/memoryTab.ts` 升级为四标签「助手设置中心」（纯 DOM `textContent` 防 XSS、零 `window.prompt/confirm`，清空采用 3s 二次确认防手滑），支持待归档草稿轮数实时查看与「立即整理入库」、关键词搜索与分类筛选、画像/事实/情景逐条原位编辑重算向量、手动新增、冬眠唤醒加固、单条删除及 JSON 备份导入导出；`npm run typecheck` 0 错、`npm run build` 210ms 生产打包完成、Vitest **`9 files / 30 tests passed`**、`Electron smoke` 通过。
- **本次终章审核、真机外科手术收口与全栈联调（2026-12-19 · 碳基米 `Gemini 4 Carbon` · `Phase 4` 全栈收口待驾驶员终验）**：
  - **双线独立审查结论**：氦基米（`WP-4.1 + WP-4.2 后端线`，`services/core/app/perception/**`、`app/tools/**`）与氖基米（`WP-4.2 前端线`，`apps/desktop/src/**`）全部 23 个改动文件 100% 严守物理隔离白名单、零新增重编译依赖、零修改 `ws-protocol.schema.json`、零触碰 `Win32MouseBridge` 与三标签设置中心、零磁盘截图落地。
  - **经驾驶员授权执行的 3 项真机外科手术收口**：
    1. **【P0 真机修复】64 位 Windows 11 GDI 位图与窗口/进程句柄签名绑定（`app/perception/screen.py`、`app/perception/fullscreen.py`）**：实测 Windows 11 64 位下 `CreateDIBSection` 返回的 `HBITMAP` 落在 `0xfffffffff9fcb46c` 等高 32 位非零地址区，默认 `ctypes` 32 位 `c_int` 截断会导致真机抓屏返回 `None` 及句柄无法释放；现已通过独立 `ctypes.WinDLL(..., use_last_error=True)` 显式绑定 `wintypes.HWND / HDC / HBITMAP / HGDIOBJ / HMONITOR / HANDLE` 全部 64 位签名，并新增 `test_win32_gdi_64bit_dib_handle_and_process_liveness` 真机 64 位 DIB `BitBlt` 回归测试；
    2. **【P1 跨端联调】有声模式下按 `F9` 告别语音优雅播完再休眠 + 唤醒后 GDI 防白条清零（`src/renderer/audio/voicePlayer.ts`、`src/renderer/main.ts`、`src/main/index.ts`）**：`StreamingVoicePlayer` 新增 `hasActiveOrPendingSpeech()`，`requestHibernate()` 检测到刚入队的有声告别台词时等待其自然播完（加 `450ms` 闭嘴余韵与 `8s` 安全看门狗兜底）再隐藏主窗并 `controller.pause()` 停 WebGL（0 GPU）；同时在 `triggerManualWakeRestore()`、`applyWindowAction('restore_show')` 与 `Ctrl+Alt+K` 的 `mainWindow.showInactive()` 后补齐 `scrubFramelessWindowGdi(mainWindow)` 杜绝幽灵白条；
    3. **【P2 日语原声双轨全场景覆盖】（`app/prompts/kurisu.py`、`app/router/orchestrator.py`、`app/perception/service.py`、`app/server.py`）**：补齐主动看屏吐槽 `reply.spoken_text`（`[ja:...]`）向 `emit_single_perform` 的透传，并为陪玩接受、退出陪玩、安静退下告别、游戏结束欢迎回来、番茄钟到期提醒 5 类固定台词内置地道牧濑红莉栖日语原声台词（气泡照常显示中文，0 额外翻译延迟）；
    4. **【驾驶员 CS2 真机试玩反馈调优】废除未回应 20 分钟自闭锁 + 托盘三档吐槽频率与开关记忆持久化 + 番茄钟日常口语扩容（`config/settings.example.toml`、`app/settings_manager.py`、`app/perception/service.py`、`app/prompts/kurisu.py`、`app/router/orchestrator.py`、`src/main/tray.ts`、`src/main/index.ts`）**：默认 `max_unanswered_proactive_wakes = 0`（忙于游戏/工作不回话也持续自然陪伴，仅靠画面像素差分在真离开/静止时 0 消耗待机；按 `F8` 进陪玩立即解除任何静默）；新增 `/api/settings/perception` 与托盘 **「看屏吐槽频率」** 三档单选子菜单（`高频活泼 ~25-35s` / `标准自然 ~40-65s` / `安静克制 ~90-180s`），开关与档位均原子持久化至 `config/settings.toml`；扩充 `_TOOL_INTENT_RE` 覆盖 `闹钟/计时/计个时/半小时/到点/叫我/喊我/还剩几分钟/代办` 等日常口语。
  - **全套自动化与真实 Electron 联调证据**：
    - 后端 `pytest`：**`89 passed, 1 warning in 2.26s`**；
    - 前端 `npm run typecheck` 0 错、`npm run build` 174ms 通过、`npm test`（Vitest `8 files / 27 tests`）全绿、`npm run smoke` Cubism 5.1.0 WebGL2 冒烟通过；
    - 真实 Electron + 托管 Python `Phase 4` 全栈联调：`PHASE4_E2E_OK={"connectedClients": 1, "enteredCompanionMode": "companion_game", "exitedToIdle": "idle", "assistantStatus": "idle", "zeroDiskImages": true}`，退出后 `PORT_18765_OPEN_AFTER_EXIT=False` 零残留。
- **Phase 3 正式封板签收、Git 仓库阶段备份 & Phase 4 终章双线并行派单（2026-12-19 · 驾驶员真机验收 + 碳基米 `Gemini 4 Carbon` 统筹派单）**：
  - 驾驶员确认 `Phase 3` 桌面真机试玩验收通过（`driver-accepted`），`WP-3.1` 与 `WP-3.2` 正式封板为 `done`，并在进入 `Phase 4` 前完成 `Phase 0 ~ Phase 3` 首次 Git 存档提交（经严格校验排除 `config/settings.toml`、`config/persona.custom.json`、`data/`、`.venv/`、`node_modules/` 等全部私有配置与运行缓存）。
  - **正式启动终章 `Phase 4`（按物理目录严格隔离，前后端双线一次并行到位，最后由碳基米与驾驶员终验汇合）**：
    - **后端线 `WP-4.1` + `WP-4.2 后端部分`（派发给氦基米 `Gemini Helium`，仅写 `services/core/**`）**：统一在 `app/perception/` 与 `app/tools/` 构建完整的主被动感知与工具引擎：① 纯内存 `BytesIO` 主屏截屏（推荐标准库 Win32 GDI `BitBlt/GetDIBits` + `numpy` + `zlib` 纯内存编码 PNG 零新增重编译依赖）、黑/白帧反作弊拦截、隐私黑名单跳过、`320×180` 灰度差分、`<=6` 帧带 `#序号 + 时间戳` 的 `2×3` 双列拼图送 `Slot B`（支持 `[SILENT]` 静默）、连续 2 次未回应自动静默 20 分钟、只写 Layer 0 不污染长期记忆 SQLite；② Win32 `GetForegroundWindow` + 防抖全屏游戏/专注名单监测 → `Slot C` 生成红莉栖自然询问下发 `assistant.confirm_prompt` → 处理 `user.confirm_reply`（含 `remember_for_app`）切换 `companion_game`（`move_to_corner` + `scene_game_companion` 看屏提示词 + `bge-m3` 零显存 `cpu_onnx`）或 `hibernated`（`hide_hibernate` + 停截屏 + 进程退出自动 `restore_show` 欢迎回来）及 `/api/perception/action` 本地唤醒/退出陪玩端点；③ `app/tools/` 实装番茄钟/定时提醒（到期主动广播 `alert` + `notice` 语音/气泡）与持久化待办增删查改（挂载 `Slot D`）。
    - **前端线 `WP-4.2 前端部分`（派发给氖基米 `Gemini 4 Neon`，仅写 `apps/desktop/**`）**：严保 `Win32MouseBridge` 125Hz 硬件按键 + `clean_frameless_gdi` 零白条基线与三标签设置中心不动；补齐 `DesktopStateSnapshot.proactiveScreen`（启动读 `[perception].proactive_screen_enabled`、托盘勾选开关联动发送 `system.toggle(proactive_screen)`）、注册 `shortcuts.restore_assistant`（默认 `Ctrl+Alt+K`）随时从 `hibernated` 隐藏态唤醒红莉栖、托盘新增陪玩态下的「退出陪玩模式（恢复常规交互）」与休眠态唤醒向后端 `/api/perception/action` 的状态同步（后端离线时本地优雅兜底）。
- **本次审核与收官整合（2026-12-19 · 碳基米 `Gemini 4 Carbon` · `Phase 3` 全栈收口待驾驶员真机验收）**：
  - **独立审核结论**：复核氦基米 `WP-3.1` 与氖基米 `WP-3.2` 全部改动均严守路径白名单、零 GPL 污染、零私有密钥泄露、零回退 `WP-2.4` 无焦点多轮双击与零白边基线。
  - **吸收驾驶员既有实战经验与可视化自选开关收口（零 AGPL 源码复制，洁净独立实现）**：
    1. **三标签「Kurisu 04 · 助手设置中心」—— 新增 Tab 3 `语音与听觉`（`apps/desktop/settings.html`、`src/renderer/settings/*`、`src/main/tray.ts`、`src/main/index.ts`、`services/core/app/settings_manager.py`、`app/server.py`）**：
       - **语音朗读（TTS）玩家独立总开关**：默认关闭（0 显存纯气泡）；开启后可可视化直改 `Fish Audio`（API Key 脱敏回显、模型下拉默认锁定免费档 `s2.1-pro-free` 防 `402`、音色 `reference_id`、独立本地代理 `proxy_url`）或 `GPT-SoVITS`（本地 `api_v2` 地址、参考音频路径/台词/语种、可选 `.ckpt/.pth` 权重路径），支持一键离线试听口型及当前引擎实测发声，并与系统托盘三选一菜单双向持久化联动；
       - **语音输入（STT）玩家独立总开关**：同页内置玩家自主开关与首选识别服务商预留项（默认关闭、永不后台占用麦克风，状态持久化至 `config/settings.toml` `[stt]`，后续接入「按住说话」时直接沿用）。
    2. **前后端真网与音画同步防雷补丁**：
       - `app/tts/providers.py` + `app/router/tag_parser.py` + `app/router/orchestrator.py`：`FishAudioProvider` 补齐 `headers["model"]`（默认 `s2.1-pro-free`）与可选独立 `proxy_url`；朗读前自动剥离 `（叹气）` 等动作括号且不切碎括号内标点，纯动作括号句降级气泡不误触发整轮 TTS 熔断；`GPTSoVITSProvider` 增加单卡 `asyncio.Lock` 串行锁、动态 `/set_gpt_weights` & `/set_sovits_weights` 挂载缓存及 `cut5` + `parallel_infer=False`；
       - `src/renderer/audio/voicePlayer.ts` + `src/renderer/main.ts`：新增 `duration + 500ms` 的 `onended` 丢失防卡死看门狗定时器，并将有声分句的表情、动作、气泡文本改为随队列逐句开播时刻（`onChunkPresent` FIFO 含无声尾帧对齐）同步触发，彻底消除音画抢跑；
       - **日语原声配音 + 纯中文字幕双轨流式 & 输入框随时取消 & `Win32MouseBridge` 全链路硬件按键（`DOWN` + `UP`）与除高频白条收口**：后端支持 `voice_language = "ja"` 流式剥离 `[ja:...]` 送 TTS、气泡仅显中文（漏标自动走 `fast_gate` 补译日语）；输入子窗支持右上角 `×`、底部 `取消`、空草稿点外部自动收起；`src/main/win32MouseBridge.ts` 以 125Hz 直接轮询 Windows `user32.GetAsyncKeyState` 的左/中/右键完整 **`DOWN` + `UP` 边沿**并配合主进程 60Hz 像素级命中表驱动窗口拖拽、单击互动、双击聊天框、放大平移与中键复位（100% 脱离对 `focusable: false` 无焦点主窗 Chromium DOM `pointerdown`/`pointerup` 的依赖）；同时针对 Electron 35/36 上游无边框透明窗幽灵标题栏回归缺陷（`electron#39959` / `electron#46882`），在 `Win32MouseBridge.clean_frameless_gdi()` 中实装 `WS_POPUP` 样式剥离 + `gdi32.PatBlt(GetWindowDC, BLACKNESS)` 底层 32 位 GDI 重定向位图零透明度清零（实测顶部像素由 `BGRA [202, 173, 134, 255]` 彻底归零为 `[0, 0, 0, 0]` 且缩放/失焦/穿透切换后不再复现），同步覆盖 `mainWindow`、`inputWindow` 与 `settingsWindow`。
  - **全套自动化与真实 Electron 联调证据**：
    - 后端 `pytest`：**`78 passed, 1 warning in 1.66s`**；
    - 前端 `npm run typecheck` 0 错、`npm run build` 180ms 通过、`npm test`（Vitest `22/22`，含 `win32MouseBridge.test.ts`）全绿、`npm run smoke` WebGL2 Cubism 5.1.0 冒烟通过；
    - 真实 Electron + 托管 Python 联调：`PHASE3_E2E_RESULT={"ok":true,"connectedClients":1,"healthTtsMode":"bubble_only","audioUiCheck":{"audioTabActive":true,"audioPaneVisible":true,"hasTtsPlayerToggle":true,"hasSttPlayerToggle":true,"defaultFishModel":"s2.1-pro-free"},...,"mainWinFocuslessIntact":true,"mainWinZeroWhiteTitlebar":true}`，退出后 `PORT_18765_OPEN_AFTER_EXIT=False` 零僵尸进程。
- **本次交付（2026-12-19 · 氖基米 `Gemini 4 Neon` · `WP-3.2` 待碳基米审核）**：
  - **允许写入路径与既有基线保护核对**：仅新增/修改 `apps/desktop/src/renderer/audio/voicePlayer.ts`、`apps/desktop/src/renderer/live2d/modelController.ts`、`apps/desktop/src/renderer/ui/bubbleOverlay.ts`、`apps/desktop/src/renderer/ui/mockPanel.ts`、`apps/desktop/src/renderer/main.ts`、`apps/desktop/src/shared/ipc.ts`、`apps/desktop/src/preload/index.ts`、`apps/desktop/src/main/tray.ts`、`apps/desktop/src/main/index.ts`、`apps/desktop/tests/voicePlayer.test.ts` 与本文件 `NEXT.md`；未触碰 `services/core/**`、`shared/**`、`config/**`、`assets/**`；完整保留 `WP-2.4` 既有的 `mainWindow` 无焦点基线（`focusable: false`、`thickFrame: false`、零 `setPointerCapture` / `setResizable(true)` / `setOpacity()`）、双标签设置中心、`4.5x` Zoom-to-Cursor、右键平移视角、`Ctrl+滚轮` 缩放窗口、50Hz 光标锚定拖拽与多轮双击弹聊天框逻辑。
  - **核心交付落地**：
    1. **WebAudio 分句流式队列（`src/renderer/audio/voicePlayer.ts`）**：`VoiceQueueController` + `StreamingVoicePlayer` 接收 `assistant.perform`（`mode === 'voice'` 且非空 `audio_b64`，兼容 `audio/wav`、`audio/mpeg`、`audio/ogg` 等）严格 FIFO 串行解码播放杜绝叠音；新 `user.chat`、不同 `utterance_id`、切换 `bubble_only` 或进入 `hibernated` 时立即停播清队并归零口型；解码失败或坏帧静默跳过，保留气泡文字绝不卡死队列。
    2. **`ParamMouthOpenY` 实时口型同步与渲染顺序**：`LipSyncSmoother` 采用不对称指数平滑（`alphaAttack = 0.40` 快开、`alphaRelease = 0.18` 慢合 + `noiseGate = 0.035` + `< 0.008` 归零夹紧），优先采样 `AnalyserNode` 时域 RMS 并在无有效 RMS 时回退按播放进度插值 `mouth_envelope`；在 `KurisuModelController.stepAndRender()` 中严格于 `animMachine.update` + `physics.evaluate` **之后**、`model.update()` **之前**写入 `ParamMouthOpenY`，播完或打断确定归 `0.0`；`BubbleOverlay.setHoldVisible()` 保证语音播放期间气泡不提前消失，整轮播完后进入正常消隐。
    3. **托盘三模式热切与启动配置对齐**：`src/main/index.ts` 启动时从 `config/settings.toml`（回退 `settings.example.toml`）读取 `[tts].mode` 与 `[render].show_bubble_with_voice`；`src/main/tray.ts` 升级为「语音模式」三选一 `radio` 子菜单（`纯气泡字幕（0 显存）` / `Fish Audio（在线流式）` / `GPT-SoVITS（本地独显）`）；`src/renderer/main.ts` 的 `applyDesktopState` 改为比较 **`prevTtsMode !== next.ttsMode`** 发送 `system.toggle({ target: 'tts_mode', value: next.ttsMode })`，确保 `Fish Audio` 与 `GPT-SoVITS` 互切必通知后端；`MockDebugPanel` 新增「语音口型测试」按钮，本地内存合成两段多音节 WAV + 30Hz 包络直接离线验收发声与口型。
  - **真实构建、单测与 Electron 冒烟证据**：
    - `npm run typecheck`：`tsc -p tsconfig.json --noEmit && tsc -p tsconfig.main.json --noEmit` 0 错；
    - `npm run build`：主进程 `tsc` + Vite 4 页入口（`index / input / snip / settings`）164ms 构建通过；
    - `npm test`（Vitest）：**`Test Files 6 passed (6)` / `Tests 19 passed (19)`**（新增 `voicePlayer.test.ts` 5 例：不对称平滑滤波/底噪门限/归零、RMS 与 `mouth_envelope` 插值、`VoiceQueueController` 同 `utterance_id` FIFO 与跨轮打断、本地 RIFF/WAVE 演示音频生成、`system.toggle(tts_mode)` 三模式 Ajv Draft 2020-12 校验）；
    - `npm run smoke`（真实 Electron 35.7.5 + Cubism 5.1.0 冒烟）：`SMOKE_REPORT={"ok":true,"mocVersion":5,"coreVersion":"5.1.0","drawables":280,"parameters":66,"expressionsLoaded":10,"motionsLoaded":26,"physicsChains":15,"fps":32}`（exit 0）。
  - **未验证项与边界**：
    - 自动化校验已覆盖构建、口型算法/队列/Ajv 单测与 Electron 主窗渲染冒烟；真实扬声器发声听感、口型肉眼观感以及与 `WP-3.1` 后端（`mock_director.py perform --voice-demo` / Fish Audio / GPT-SoVITS）的实时联调与托盘三模式热切需在 Phase 3 联调验收门桌面实测确认。
- **本次交付（2026-12-19 · 氦基米 `Gemini Helium` · `WP-3.1` 待碳基米审核）**：
  - **允许写入路径核对**：仅新增/修改 `services/core/app/tts/**`、`services/core/app/stt/**`、`services/core/app/config.py`、`services/core/app/router/orchestrator.py`、`services/core/app/server.py`、`services/core/scripts/mock_director.py`、`services/core/tests/test_tts_and_stt.py` 与 `NEXT.md`；未触碰并行中的 `apps/desktop/**`、`shared/**`、`assets/**`、`config/settings.toml`、`config/persona.*`，零新增重型二进制依赖（复用 `httpx` + `numpy` + 标准库 `wave`/`math`）。
  - **核心模块交付**：
    1. **三引擎 TTS 与网络/格式防护（`services/core/app/tts/`）**：
       - `base.py`：`TTSResult`、`TTSProvider` 抽象基类、`is_loopback_url()`（`127.0.0.1`/`localhost`/`::1` 自动 `trust_env=False` 绕开系统代理）、`audio_format_to_mime()`；
       - `envelope.py`：`extract_wav_mouth_envelope()` 基于 `wave` + `numpy` 提取 `[0.0, 1.0]` 归一化 30Hz RMS 口型包络（兼容 8/16/24/32-bit PCM 单/双声道，严格防 `NaN/Inf`；非 WAV 压缩音频安全返回 `None` 经 `exclude_none=True` 省略），以及 `synthesize_demo_voice_wav()` 内存合成语调正弦波 WAV 供 `--voice-demo` 与单测使用；
       - `providers.py`：`BubbleFallbackProvider`（零网络）、`FishAudioProvider`（读 `[tts.fish_audio]` 与 `FISH_AUDIO_API_KEY` 环境变量，`MP3/OGG` 保持 `mouth_envelope=None` 由前端 WebAudio `AnalyserNode` 提取、`WAV` 自动附带 30Hz 包络，缺密钥无损降级）、`GPTSoVITSProvider`（对接 `api_v2.py` 默认 `http://127.0.0.1:9880/tts`，支持 `[tts.gpt_sovits.emotion_refs]` 按 `expression` 映射字符串路径或字典覆盖并回退 `default_ref_audio_path`，缺参考音频无损降级）；
       - `service.py`：`TTSService` 按运行期 `runtime.tts_mode` 调度、施加 `first_chunk_timeout_sec` 硬超时并在错误/超时时无异常降级 `bubble_only`，提供无密钥泄露的 `health_status()`。
    2. **标点分句即时合成与单轮快速熔断（`app/router/orchestrator.py` + `app/server.py` + `app/config.py`）**：
       - `stream_chat_events()` 在 `tts_mode` 非 `bubble_only` 且分句非空时即时合成下发 `mode="voice"`（纯 Base64 无 `data:` 前缀）并跨分句延续 `active_expression` 供 GPT-SoVITS 匹配情绪参考音频；空尾帧不触发 TTS 直接发 `bubble_only`；
       - 若任一分句缺密钥/缺参考音频、连接拒绝或超过 `first_chunk_timeout_sec`，当场零异常降级为 `bubble_only` 且对**同一 `utterance_id` 剩余分句直接短路跳过 TTS**，防连环超时卡顿；下一轮对话恢复正常探测；
       - `config.py` 新增 `get_tts_config()`、`resolve_fish_audio_api_key()`、`get_stt_config()`；`/health` 新增只读脱敏 `tts` 与 `stt` 状态字段（严禁暴露 API Key）。
    3. **STT 预留桩（`services/core/app/stt/base.py`）**：定义 `STTProvider` 抽象接口（`start_listening`、`stop_listening`、`on_wake_word`、`on_transcript`、`is_active`）与默认挂载的 `DisabledSTTProvider`（永不开启麦克风）。
    4. **联调发令台增强（`scripts/mock_director.py`）**：为 `perform` 子命令新增 `--voice-demo` 选项（内存生成 1.25s 语调调制 WAV + 30Hz `mouth_envelope`，推送通过 Draft 2020-12 校验的 `mode="voice"` 帧，方便无外部 TTS 时一键验收前端口型）。
  - **真实测试与契约校验输出证据**：
    - `services/core\.venv\Scripts\python.exe -X utf8 -m pytest`：**`74 passed, 1 warning in 1.57s`**（原 63 例 + 新增 `test_tts_and_stt.py` 11 例全绿：loopback/MIME、8/16/24-bit 与静音/压缩音频包络、演示 WAV、纯气泡零网络、Fish Audio 缺 Key/MP3/WAV、GPT-SoVITS 情绪映射/缺参考音频、路由器语音流式与跨分句表情延续/空尾帧跳过、单轮超时与拒连快速熔断、`/health` 脱敏防泄密、STT 桩契约、`mock_director --voice-demo` Schema 校验）；
    - 本地载荷自检：`VOICE_DEMO_OK 2 [('voice', 'audio/wav', 38, False, False), ('voice', 'audio/wav', 38, True, False)]`（`DEMO_EXIT=0`，`audio_b64` 无 `data:` 前缀，每帧 38 个 30Hz 包络点，已通过 `dump_message(..., validate=True)` 与 `parse_outbound_message()`）。
  - **未验证项与边界**：
    - 尚未对接真实付费 Fish Audio 云端密钥或本机启动的 GPT-SoVITS `api_v2.py` 进程做真声听感验收；
    - 与并行线 `WP-3.2`（`apps/desktop` WebAudio 播放队列与 `ParamMouthOpenY` 口型同步）的桌面实机联调待双单审核完成后由碳基米统筹执行（届时可直接用 `mock_director.py perform --expression soft --motion tilt --text "第一句。第二句！" --stream --voice-demo` 一键验口型）。
- **Phase 2 (`First Playable`) 正式封板签收 & Phase 3 双线并行派单（2026-12-19 · 驾驶员真机验收 + 碳基米 `Gemini 4 Carbon` 统筹派单）**：
  - 驾驶员亲手验收通过 `WP-2.4`（`driver-accepted`），`Phase 2` 全部 4 张工单（`WP-2.1`～`WP-2.4`）圆满收官。
  - **正式启动 `Phase 3`（语音合成、实时口型同步与零报错气泡无感降级）前后端物理隔离双线并行**：
    - **后端线 `WP-3.1`（派发给氦基米 `Gemini Helium`）**：实现 `TTSProvider` 统一接口（`FishAudioProvider`、`GPTSoVITSProvider` 含 `expression -> emotion_refs` 情绪参考音频映射、`BubbleFallbackProvider`）、stdlib `wave`+`numpy` 30Hz `[0.0, 1.0]` RMS 音量包络计算、标点分句即时合成与**单轮快速熔断降级**（首句连接拒绝或 `> first_chunk_timeout_sec` 超时立即无损降级 `mode="bubble_only"`，且同轮后续分句直接短路走气泡防连环卡顿）、`STTProvider` + `DisabledSTTProvider` 预留桩，以及 `mock_director.py` 内置合成正弦波测试语音指令方便无外部 TTS 服务时独立测口型。
    - **前端线 `WP-3.2`（派发给氖基米 `Gemini 4 Neon`）**：基于 WebAudio API 实现按 `utterance_id` 分句有序无缝播放队列（新 `utterance_id` 或新 `user.chat` 立即打断清空旧队列）、`AnalyserNode` 时域 RMS 优先 + `mouth_envelope` 数组兜底驱动 `ParamMouthOpenY`（置于 `animMachine.update` 之后、`model.update` 之前，带快开慢合指数平滑滤波与播完强制归 `0` 闭嘴）、气泡与语音同步显示（读取 `show_bubble_with_voice`），以及系统托盘三模式热切换（`纯气泡字幕（0 显存）` / `Fish Audio（在线）` / `GPT-SoVITS（本地独显）`，注意 `applyDesktopState` 须比较 `prevTtsMode !== next.ttsMode` 发送 `system.toggle`）。
- **历史收官记录（2026-12-19 · 碳基米 `Gemini 4 Carbon` · `WP-2.4` `First Playable`）**：
  - **多轮双击不弹聊天框、二轮拖拽卡顿与顶部白标题栏三大桌面交互根因彻底根治**：
    1. **多轮双击与拖拽失效根因修复（`apps/desktop/src/renderer/main.ts`、`src/main/index.ts`）**：定位证实 Windows 下 `focusable: false`（`WS_EX_NOACTIVATE`）主窗在同进程子窗 `inputWindow` 首次获得过焦点后，Win32 会拒绝主窗的 `SetCapture`，导致 `canvas.setPointerCapture()` 在 `pointerdown` 后约 `2ms` 立即触发 `lostpointercapture`，进而过早调用 `abortActiveDrag()` 掐断拖拽与双击计数。现已彻底剥离主窗 `setPointerCapture` 与 `lostpointercapture`，将左键窗口拖拽升级为主进程 `50Hz` 系统级光标锚定（`START_WINDOW_DRAG` / `END_WINDOW_DRAG` + `isValidCursorPoint` 锁屏/UAC 坐标防护），并将单击/双击判定（`440ms / 44px` + `5×5` 像素邻域与对话气泡命中区）与 `dragMode` 完全解耦；
    2. **Windows 11 无边框透明窗顶部白标题栏根治（`apps/desktop/src/main/index.ts`、`index.html`）**：为 `mainWindow` 增补 `thickFrame: false, minimizable: false, maximizable: false, fullscreenable: false, title: ''`，移除 `Ctrl+滚轮` 缩放时的 `setResizable(true)`，并将截图暂隐红莉栖由 `mainWindow.setOpacity(0/1)`（会永久给 DirectComposition 窗打上 `WS_EX_LAYERED`）改为纯 DOM 渲染隐身（`IPC_CHANNELS.SET_RENDER_CLOAK` -> `document.documentElement.style.opacity`），实测缩放前后 `getBounds() === getContentBounds()` 零白边；
    3. **长耗时反代与思考模型适配（`services/core/app/router/providers.py`、`config/settings.example.toml`）**：为 `httpx.AsyncClient` 显式绑定分阶段 `httpx.Timeout`（读超时 `>= 45s~75s`，消除 `httpx` 默认 `5.0s` `ReadTimeout` 误杀大图/签名首包），并将各槽位 `max_tokens` 提升至 `1536~3072` 防止 Gemini 3/4 思维链占满输出额度截断。
  - **可视化、可热改、可分享的「牧濑红莉栖 · Amadeus 人设与情境提示词系统」**：
    1. **人设与密钥物理分离存储（`config/persona.default.json`、`config/persona.custom.json`、`services/core/app/prompts/persona_store.py`）**：随仓库开源跟踪 `config/persona.default.json`（内置 **「牧濑红莉栖 · Amadeus（官方精调）」** 与 **「牧濑红莉栖 · 深夜实验室（温和陪伴向）」** 两套高还原去 AI 味预设），个人微调与自建预设独立保存至 `.gitignore` 保护的 `config/persona.custom.json`，可一键导入/导出纯净 JSON 分享而不触碰 `config/settings.toml` 中的任何 API 密钥；
    2. **双标签「Kurisu 04 · 助手设置中心」（`apps/desktop/settings.html`、`src/renderer/settings/*`、`src/main/tray.ts`）**：系统托盘升级为 **「人设与提示词调校…」** 与 **「API 与模型分工设置…」** 双直达入口，共用 `760×720` 双标签控制台：
       - **Tab 1（`身份与人设调校`）**：支持预设切换、内联「另存为新预设」（无 `window.prompt` 兼容 Electron）、导入/导出 JSON、删除自建预设、恢复官方默认；可视化编辑角色名称、对用户称呼与关系定位、4 大性格语感模块（人格设定、行为与互动准则、表达风格、原味参考台词）及 4 类分情境提示词（日常对话、截图与文件审视、游戏/专注陪玩观察、全屏询问与断联/缺密钥兜底台词）；底部以只读代码块展示自动硬拼接的 Live2D `[exp:...][motion:...]` 10 表情 / 26 动作协议锁，确保用户怎么改文风都不会弄坏模型动作驱动；保存后即时热生效；
       - **Tab 2（`API 与模型分工`）**：面向开源分享的通用 OpenAI 兼容 / Google Gemini 原生双协议配置，点击「连接并获取模型」动态拉取 `/models` 填充主模型与 5 槽位下拉菜单，未填槽位自动由主模型 100% 包揽，顶部实时展示本机 `bge-m3` 记忆检测徽章（仅本机装有 `bge-m3` 时默认启用长期记忆，否则自动运行纯实时对话吐槽模式）。
  - **全套自动化与真实 Electron 回归证据**：
    - 后端 `pytest`：**`63 passed, 1 warning in 1.34s`**（新增 `PersonaStore` 预设加载、自建预设热切换、恢复默认与 Live2D 标签协议锁单测）；
    - 前端 `npm run typecheck` 0 错、`npm run build`（4 页入口：`index / input / snip / settings`）171ms 通过、`npm test`（Vitest `14/14`）全绿、`npm run smoke`（Cubism 5.1.0 WebGL2 冒烟）通过；
    - 真实 Electron 多轮无焦点联调（`verify_wp24_multiround_persona.cjs`）：`round1InputOpened: true` → 提交收起 → `round2DragHeldCleanly: true`（按住拖动零 `lostpointercapture` 早退）→ `round2InputOpened: true` → `round3InputOpened: true` → `scaledFrameMatchesContent: true`（零白边）→ 退出后 `PORT_18765_OPEN_AFTER_EXIT=False` 零残留。
- **历史交付（2026-12-19 · 氦基米 `Gemini Helium` · `WP-2.1` 两处补丁 + `WP-2.2`）**：
  - **允许写入路径核对**：仅修改/新增 `services/core/app/memory/**`、`services/core/app/router/providers.py`、`services/core/app/router/tag_parser.py`、`services/core/app/server.py`、`services/core/pyproject.toml`、`services/core/scripts/setup_bge_m3.py`、`services/core/tests/test_memory_engine.py` 与 `NEXT.md`；完整保留 `WP-2.3`（`apps/desktop/**`）及 `shared/**`、`assets/**` 原样不动。
  - **WP-2.1 两处真网防坑补丁（`WP-2.1` 已按碳基米反馈置为 `approved_by_carbon`）**：
    1. `app/router/providers.py`：新增 `_strip_additional_properties()`，在 `GeminiProvider._build_body` 中递归剥离 `functionDeclarations[].parameters` 里的 `"additionalProperties"` 键；
    2. `app/router/tag_parser.py`：`StreamingBubbleChunker.finish()` 在 `tail == ""` 但仍有未消费 `_pending_expr` / `_pending_motion` 时仍吐出 `text=""` 的 `EmittedBubbleChunk`，杜绝句尾标签漏播。
  - **WP-2.2 四层长期记忆引擎（零 GPL 污染独立编写，依赖 `numpy 2.5.5` cp314 二进制轮子）**：
    - `app/memory/decay.py`：纯函数墙钟半衰期衰减（`episodes` 14 天 / `facts` 60 天、`freeze_threshold=0.12`、`reinforce_boost=0.35`）；
    - `app/memory/embeddings.py`：`EmbeddingAdapter` 抽象基类（内置 `lru_cache_size=512` 缓存与严格维度校验）、`LocalBgeM3Adapter`（锁定 1024 维，支持 `cuda` / `cpu_onnx` 设备切换接口，**仅探测本地磁盘缓存绝不自动联网下载**）、`GeminiEmbeddingAdapter`（独立命名空间备用 API）及 `NullEmbeddingAdapter`（缺权重秒退纯 FTS5 模式）；
    - `app/memory/store.py`：`ShortTermBuffer`（Layer 0 内存有界队列）+ `MemoryStore`（SQLite WAL + FTS5 混合中英文 bigram/ASCII 分词 + `numpy` L2 归一化 float32 余弦检索）：Layer 1 `episodes`、Layer 2 `facts`（规范化文本 + 向量余弦 `>=0.90` 语义去重强化）、Layer 3 `profile`（SQLite `CHECK` + Python 双重强制非空 `evidence` 引用）、独立 `fallback_vectors` 表严格隔离异维备用向量；
    - `app/memory/archivist.py`：`Slot E (memory_archivist)` 后台空闲异步归档（`idle_trigger_seconds=180`，支持 `run_archivist_once()` 手动触发；无 Key / 上游失败时安全恢复缓冲绝不丢对话）；
    - `app/memory/engine.py` + `app/server.py`：`FourLayerMemoryEngine(MemoryContextProvider)` 通过 FastAPI `lifespan` 挂载进网关与路由器（`/health` 新增只读 `memory` 统计，零阻塞启动；主动看屏通道默认不污染长期记忆）；
    - `scripts/setup_bge_m3.py`：独立按需权重检查/下载脚本（实测 `check` 无权重时返回 `NOT_FOUND` 并提示平滑降级 FTS5）。
  - **真实测试证据**：
    - `services/core\.venv\Scripts\python.exe -X utf8 -m pytest`：**`58 passed, 1 warning in 1.12s`**（原 50 例全绿 + 新增 8 例：Gemini 递归剥离嵌套 `additionalProperties`、句尾分块待播标签补发、纯墙钟衰减冻结/强化复活、1024 维锁定与 768 维备用命名空间隔离、事实余弦 `>=0.90` 语义去重与画像强制 `evidence`、BM25 `Dr Pepper / Kurisu04` + 向量双路融合召回、LRU 缓存与无权重 FTS5 无损降级、`Slot E` JSON 抽取与故障恢复缓冲）。
  - **未验证项与边界**：
    - 本机当前未下载 `BAAI/bge-m3` 权重且 `fallback_api.enabled = false`，运行时默认走 SQLite FTS5 BM25 + Profile 无损降级；日后按需运行 `scripts/setup_bge_m3.py download` 后即可启用本地 1024 维双路向量检索。
    - 尚未填入真实 DeepSeek/Gemini API Key 做 `Slot E` 真网归档联调（留待 `WP-2.4` 验收门）。
- **本次交付（2026-12-19 · 氖基米 `Gemini 4 Neon` · `WP-2.3` 待碳基米审核）**：
  - **允许写入路径与既有能力核对**：仅修改/新增 `apps/desktop/**`（`vite.config.ts`、`input.html`、`snip.html`、`src/shared/attachments.ts`、`src/shared/ipc.ts`、`src/shared/protocol.ts`、`src/preload/index.ts`、`src/main/passiveInput.ts`、`src/main/tray.ts`、`src/main/index.ts`、`src/renderer/main.ts`、`src/renderer/input/*`、`src/renderer/snip/*`、`tests/passiveAttachments.test.ts`）与本文件 `NEXT.md`；完整保留 Phase 1 既有 `4.5x` Zoom-to-Cursor、右键自由平移视角、`Ctrl+滚轮` 缩放窗口、动态眼神锚点、单实例锁与 `PythonBackendManager` 托管逻辑，未触碰 `services/core/**`、`shared/**`、`config/**`、`assets/**`。
  - **核心交付与防坑硬约束落地**：
    1. **独立轻量输入子窗（严保主窗无焦点 + 中文 IME 兼容）**：`mainWindow` 继续锁定 `focusable: false` 绝不动态切换；新增独立无边框透明 `inputWindow`（`focusable: true`、`setAlwaysOnTop(true, 'screen-saver')`、`skipTaskbar: true`），每次显示自动贴靠在红莉栖主窗下方或侧边并 clamp 至显示器 `workArea`；注册全局快捷键 `Alt+Space` 并在托盘菜单顶部新增「打开/收起聊天框 (Alt+Space)」；`<textarea>` 正确守卫 `e.isComposing || e.keyCode === 229` 兼容微软拼音/搜狗输入法，`Enter` 发送（`Shift+Enter` 换行）或 `Esc` 立即 `inputWindow.hide()` 自然归还前台焦点。
    2. **三类被动感知附件（纯内存零落盘 + 严守 `ws-protocol.schema.json`）**：
       - **剪贴板**：点击「剪贴板」按钮或在输入框 `Ctrl+V` 粘贴图片/超 300 字长文本时，通过 Electron `clipboard` 读取图片（PNG 纯 Base64，`type: "clipboard", mime_type: "image/png"`）或文本（`mime_type: "text/plain"`，安全截断上限 120,000 字），在输入框顶部渲染可移除小标签；
       - **框选/全屏截图**：点击「截图」先隐藏输入窗 120ms，主进程用 `desktopCapturer` 抓取主屏高清帧弹出全屏无边框选区蒙层 `snipWindow`（拖拽亮区框选、双击全屏、`Esc`/右键取消），裁切后输出去前缀纯 Base64 作为 `{ type: "screenshot", data, mime_type: "image/png" }` 挂回输入窗并自动聚焦；
       - **本地文件拖放**：同时支持拖放到 `inputWindow` 与 `mainWindow`（拖到红莉栖人物身上松手时通过 `webUtils.getPathForFile` 读取并自动唤出输入窗挂载；图片 8MB 上限转纯 Base64，代码/Markdown/JSON/TXT 等文本 UTF-8 读取并做 2MB/120,000 字上限保护）。
    3. **界面洁净与思考态衔接**：延续 Amadeus 深岩灰毛玻璃 + 暖绯红 `#e57368` 视觉体系，全中文功能短词（`和红莉栖说点什么…`、`截图`、`剪贴板`、`发送`），零英文装饰角标；发送 `user.chat` 后主窗立即切 `thinking` 表情 + `Consider` 动作 + 头顶三点呼吸气泡，收到后端流式 `assistant.perform` 后无缝转为流式字幕（离线时提示未连接不卡死）。
  - **真实构建、契约单测与 Electron 冒烟输出证据**：
    - `npm run typecheck`：`tsc -p tsconfig.json --noEmit && tsc -p tsconfig.main.json --noEmit` 0 错；
    - `npm run build`：主进程 `tsc` + Vite 三页入口（`index.html`、`input.html`、`snip.html`）148ms 构建通过；
    - `npm test`（Vitest）：**`Test Files 5 passed (5)` / `Tests 14 passed (14)`**（新增 `passiveAttachments.test.ts` 4 例：Ajv Draft 2020-12 校验带 `screenshot` / `clipboard` / `file` 三类附件及纯附件 `user.chat`，断言无 `null` 键、无 `data:` URL 前缀污染、无 UI 临时字段泄漏，及超长文本安全截断与 MIME 识别）；
    - `npm run smoke`（真实 Electron 35.7.5 + Cubism 5.1.0 渲染冒烟）：`SMOKE_REPORT={"ok":true,"mocVersion":5,"coreVersion":"5.1.0","drawables":280,"parameters":66,"expressionsLoaded":10,"motionsLoaded":26,"physicsChains":15,"fps":31}`（exit 0）。
  - **未验证项与边界**：
    - 自动化校验已覆盖构建、Ajv 契约与主窗 WebGL2 冒烟；真实 Windows 桌面上 `Alt+Space` 呼出中文输入法打字、`desktopCapturer` 拖拽选区截图、拖放本地文件到红莉栖身上以及与 `WP-2.1/2.2` 真实后端的问答闭环需在 `WP-2.4` 真机验收门人工实测。
- **本次交付（2026-12-19 · 氦基米 `Gemini Helium` · `WP-2.1` 待碳基米审核）**：
  - **允许写入路径核对**：仅修改/新增 `services/core/app/prompts/**`、`services/core/app/router/**`、`services/core/app/config.py`、`services/core/app/server.py`、`services/core/tests/test_tag_parser.py`、`test_router_providers.py`、`test_router_orchestrator.py` 与 `NEXT.md`；零修改 `pyproject.toml`（复用已有 `httpx`），未触碰并行中的 `apps/desktop/**`、`shared/**`、`assets/**`。
  - **核心模块交付**：
    - `app/prompts/kurisu.py`：牧濑红莉栖（Amadeus）正式人设提示词（`Slot C` 主聊、`Slot B` 视觉直觉/陪玩、`Slot A` 无状态浓缩器、`Slot D` 工具规划器、陪同询问台词、缺密钥/上游全挂友好气泡台词），严格正向口语约束，零 AI 客服套话；
    - `app/router/types.py`：统一消息/图片/工具类型与 **`MemoryContextProvider` 抽象接口**（默认 `NullMemoryContextProvider` 供 `WP-2.2` 无缝挂载 Top-K 记忆与对话缓冲）；
    - `app/router/tag_parser.py`：`StreamingTagStripper` + `StreamingBubbleChunker`（跨 chunk 割裂 `[exp:...][motion:...]` 绝不漏字符；按 `protocol_constants.json` 大小写自动修正如 `consider -> Consider`、`pleased -> Pleased`；幻觉标签静默丢弃；普通 `[F8]`/`[0]` 方括号原样放行）；
    - `app/router/providers.py`：基于 `httpx.AsyncClient` 原生实现 `OpenAICompatibleProvider`（DeepSeek-V3 SSE 流式 + `tool_calls`）与 `GeminiProvider`（`v1beta` `streamGenerateContent?alt=sse` / `generateContent` + 原生 `inlineData` 图片 Base64 + `functionCall`）；
    - `app/router/tools.py`：内置轻量查询桩（`get_current_time`、`get_runtime_status`、`list_todo_placeholder`）供 `Slot D` 闭环验证；
    - `app/router/orchestrator.py`：完整实现 `DESIGN.md §2.2` 三条实时通道（`fast_chat` 单跳直达 `Slot C`、`visual_direct` 图片直达 `Slot B`、`condense`/`agent_loop` 超 `1500` 字经无父历史 `Slot A` 浓缩至 `<= 500` 字 + `Slot D` 最多 2 轮及连续失败 2 次止损）；全槽位独立 `asyncio.timeout` 与首 token 前自动按序 `fallback`；
    - `app/config.py`：补齐 `get_provider_config`、`resolve_api_key`（优先 `settings.toml` `api_key`，为空回退环境变量 `DEEPSEEK_API_KEY` / `GEMINI_API_KEY`）、`has_any_api_key`、`get_slot_config`；
    - `app/server.py`：`user.chat` 接入 `MultiModelRouter.stream_chat_events()`（`/health` 新增布尔 `llm_configured`，无任何密钥泄露）；未配 Key 时 0 报错启动并返回红莉栖口吻配置提示气泡，全流程严格 `exclude_none=True`。
  - **真实测试证据**：
    - `services/core\.venv\Scripts\python.exe -X utf8 -m pytest`：**`50 passed, 1 warning in 1.00s`**（原 35 例全绿 + 新增 15 例：跨 chunk 标签剥离/大小写修正/截断丢弃/幻觉拦截、`httpx.MockTransport` 双供应商 SSE 与 `inlineData`/ToolCall、无 Key 优雅降级、fast_chat 记忆钩子与单跳统计、超时自动切 fallback、visual_direct 路由、超 1500 字无状态 Slot A 浓缩、Slot D 轮次与连续失败 2 次止损、WS `thinking -> speaking -> perform... -> idle` 全帧 Draft 2020-12 校验）。
  - **契约与边界说明**：
    - 流式分句在遇句号/问号/感叹号时**零延迟立即推送**（`is_final=False`），若末尾恰以标点结束，则追加一帧 `text_chunk="", is_final=True` 收尾（`ws-protocol.schema.json` 允许空字符串，前端 `bubbleOverlay` 已兼容），保证首句延迟最低且每轮末尾必有 `is_final=True`。
    - 当前尚未填入真实 DeepSeek / Gemini API Key 做在线真网联调（待驾驶员填入 `config/settings.toml` 后于 `WP-2.4` 验收门实测）。
- **Phase 1 终验封板（2026-12-19 · 驾驶员真机验收 + 碳基米 `Gemini 4 Carbon` 签收）**：
  - 碳基米独立审核通过氦基米交付的 `WP-1.3`（`PythonBackendManager` 探活复用/无黑窗托管/整树清理、双场景 E2E 与 `pytest 35/35`、`vitest 10/10`），在驾驶员桌面部署高清图标无黑框启动器 `Kurisu 04 · 红莉栖.lnk`，并按驾驶员真机试玩反馈完成 `4.5x` 鼠标指哪儿放大哪儿（Zoom-to-Cursor）、右键/中键自由平移视角、`Ctrl+滚轮` 缩放窗口、实时眼球注视锚点校准、单实例防多开锁与瞬退优化。
  - 驾驶员亲手桌面验收确认通过（`driver-accepted`），`WP-1.3` 正式签收为 `done`，**`Phase 1` 圆满收官**！
  - **正式进入 `Phase 2`（`First Playable` 首版闭环攻坚）**：
    - **前端线（氖基米 `Gemini 4 Neon`）**：执行 `WP-2.3`（`apps/desktop/**`，`Alt+Space` 独立可聚焦轻量悬浮输入子窗以兼容中文输入法且关闭即归还焦点 + 剪贴板文本/图片附带 + 框选/全屏截图提问 + 文件拖放摘要问答）。
    - **后端线（氦基米 `Gemini Helium`）**：在同一 `.venv` 下依次执行 `WP-2.1`（运行时 5 槽位多模型协同路由器 + 高还原去 AI 味红莉栖/Amadeus 人设提示词 + `[exp:...][motion:...]` 实时清洗分句流式输出）与 `WP-2.2`（独立零 GPL 四层长期记忆引擎 + SQLite FTS5 + 本地 `bge-m3` 1024 维向量 + 半衰期衰减与后台空闲异步归档），最后在 `WP-2.4` 汇合联调。
- **Phase 1 联调基线记录（2026-12-19 · 氦基米 `Gemini Helium` · `WP-1.3`）**：
  - **允许写入路径核对**：仅修改/新增 `apps/desktop/src/main/backendManager.ts`、`apps/desktop/src/main/index.ts`、`apps/desktop/src/main/tray.ts`、`apps/desktop/src/shared/ipc.ts`、`apps/desktop/src/renderer/main.ts`、`apps/desktop/tests/backendManager.test.ts` 与 `NEXT.md`；未触碰 `services/core/**`、`shared/**`、`config/**`、`assets/**` 或 `.gitignore`。
  - **关键实现（Windows 防坑加固）**：
    - `PythonBackendManager`（`apps/desktop/src/main/backendManager.ts`）：启动先探活 `http://127.0.0.1:18765/health`（1s 超时），已在线标记 `external` 直接复用且退出时绝不误杀；未在线时优先用 `services/core/.venv/Scripts/python.exe`（回退 `E:\Python3.14\python.exe`），以 `cwd=<REPO_ROOT>/services/core`、`PYTHONUTF8=1`、`windowsHide: true`（零黑框控制台）拉起 `-m app.main` 并轮询 `/health` 就绪；
    - 退出清理（`before-quit` 异步拦截 + `will-quit` 同步兜底）：仅在 `hasManagedProcess()` 为真时终止托管进程树。针对 Windows 下 `.venv\Scripts\python.exe` 重定向存根会派生真实 `E:\Python3.14\python.exe` 子进程的特性，采用 `taskkill /PID <pid> /T` 优雅终止 + 超时后 `taskkill /PID <pid> /T /F` 整树清理，杜绝孤儿进程占住 `18765` 端口；
    - 系统托盘（`tray.ts`）：新增只读状态行（`后端核心：运行中 (托管) / 运行中 (外部) / 启动中... / 未连接 / 已禁用`），`disconnected` 时显示可点击的“重新连接 / 拉起后端核心”菜单项；
    - `--smoke-test` 纯前端冒烟模式保持独立（`backendStatus: 'disabled'` 不拉起 Python）；新增 `--e2e-smoke`（含可选 `--e2e-auto-confirm=yes|no` 与 `--e2e-quit-file=<path>`）仅用于自动化联调回归。
  - **真实回归与端到端联调输出证据**：
    - `apps/desktop`：`npm run typecheck` 0 错；`npm run build` 128ms 0 错；`npm test`（Vitest）**`4 passed (4)` / `10 passed (10)`**（新增 `backendManager.test.ts` 2 例）；`npm run smoke` 真实 Electron 35 + Cubism 5.1.0 渲染通过：`SMOKE_REPORT={"ok":true,"mocVersion":5,"coreVersion":"5.1.0","drawables":280,"parameters":66,"expressionsLoaded":10,"motionsLoaded":26,"physicsChains":15,"fps":31}`；
    - `services/core`：`pytest` **`35 passed, 1 warning in 0.96s`**；
    - **真实 Electron + 托管 Python + `mock_director.py` E2E（脚本 `e2e_wp13.py` 退出码 `0`）**：
      - 场景 A（托管拉起）：`E2E_BACKEND_STATUS: {"status": "managed", "managedPid": 17056, "error": null}`；
        - ① `health`：`connected_clients: 1`, `invalid_inbound_count: 0`, `runtime.fps: 60`；
        - ② `perform --expression soft --motion tilt --text "第一句联调测试。第二句流式气泡平滑衔接！" --stream`：两帧均 `clients_notified: 1`（第 2 帧已省略 `expression`/`motion` 无 `null`）；
        - ③ `window --action set_fps --fps 30` 与 `--fps 60`：均 `clients_notified: 1`，实查 `/api/director/events` **反向 `system.toggle` 计数 = `0`**；
        - ④ `prompt --prompt-id wp13-p1 --app "ELDEN RING" --wait 8`：真实 Electron `ConfirmBar` 点击 `.yes` → WS 回传 `user.confirm_reply` → 发令台捕获 `"found": true, "choice": "yes"`，随后 `health.assistant_status == "companion_game"`；
        - ⑤ 触发真实 `app.quit()`：`Stopping managed backend process tree (pid=17056)...` → `Graceful stop timed out for pid=17056; forcing taskkill /T /F` → Electron `exit_code=0` → 复查 **`port_18765_open=False`, `venv_stub_pid(17056)_alive=False`, `uvicorn_pids([70308])_alive=[]`**；
      - 场景 B（外部服务复用不误杀）：预先手动启动 `python -m app.main` 后再启动 Electron → `E2E_BACKEND_STATUS: {"status": "external", "managedPid": null}` → Electron 退出 `exit_code=0` → 外部后端 `/health` 仍返回 `{"status": "ok", "connected_clients": 0}`。
  - **驾驶员桌面一键启动与体验方式**：
    - 在 PowerShell 中执行：`cd "e:\Makise Kurisu\apps\desktop"; npm start`（自动构建并拉起透明置顶红莉栖 + 无黑框托管 Python 后端）。
    - 可另开一个 PowerShell 窗口发导演指令体验联动：
      - `cd "e:\Makise Kurisu\services\core"; .\.venv\Scripts\python.exe scripts/mock_director.py perform --expression soft --motion tilt --text "第一句联调测试。第二句流式气泡平滑衔接！" --stream`
      - `.\.venv\Scripts\python.exe scripts/mock_director.py prompt --app "ELDEN RING" --wait 20`（可在桌宠上按 `F8` 或 `F9` 体验不抢焦点确认与陪玩/休眠切换）
  - **未验证项与边界**：
    - 自动化脚本验证了真实进程托管、WS 双向闭环、UI ConfirmBar 点击回传与整树退出释放端口；**肉眼观感验收**（4K 贴图清晰度、透明背景穿透点击背后应用、托盘菜单操作、真实按键盘 `F8/F9` 与无边框全屏游戏叠加体验）需驾驶员亲手在桌面确认后再由碳基米正式签收 Phase 1 过门。
- **本次审核修复与双单签收（2026-12-19 · 碳基米 `Gemini 4 Carbon` · `WP-1.1` & `WP-1.2` 过门）**：
  - `WP-1.2`（氦基米）经碳基米逐行审查与独立 `pytest`（`35 passed`）复核，**零返修直接签收 `done`**。
  - `WP-1.1`（氖基米）核心 WebGL2 Cubism 5.1.0 渲染器、15 链物理归一化与三层动画机复核通过；经驾驶员授权，碳基米直接在 `apps/desktop/src/**` 内完成 4 处跨端联调与无焦点交互修复：
    1. `ConfirmBar` 按 `F8/F9` 仅在离线（`!sent`）时弹本地兜底，在线时统一由后端 `assistant.perform` 驱动，且收到 `hide_hibernate` 时若刚弹出告别气泡自动留 `1.5s` 阅读缓冲再隐藏停渲染；
    2. 为 `DesktopStateSnapshot` 引入 `lastChangeOrigin: 'init' | 'user' | 'server'`，仅本地用户操作（托盘/面板）才向后端发 `system.toggle`，彻底消除服务端 `window.control(set_fps)` 引发的反向乒乓回传；
    3. 将陪玩态自动穿透 `companionClickThrough` 与用户手动托盘锁定 `lockedClickThrough` 解耦（回到 `idle` 或 `restore_show` 自动恢复可交互动态穿透）；
    4. 将 `MockDebugPanel` 内两个原生 `<select>` 替换为纯 DOM 无焦点选择器（`◀ / 页内展开列表 / ▶`），彻底规避 Windows `focusable: false` 窗口下原生下拉弹层无法激活问题。
  - 重新执行 `npm run typecheck`、`npm run build`、`npm test`（Vitest `8/8`）与 `npm run smoke`（真实 Electron 35 + Cubism 5.1.0 渲染冒烟）全部 0 错通过；正式将 `WP-1.1` 与 `WP-1.2` 置为 `done`。
- **Phase 1 前后端交付基线（2026-12-19 · 氖基米 `WP-1.1` + 氦基米 `WP-1.2`）**：
  - 严格仅写入 `apps/desktop/**` 与本文件（`NEXT.md`）；未触碰 `services/core/**`、`shared/**`、`config/**`、`assets/model/Kurisu04/**` 与 `.gitignore`。
  - **五大防坑硬约束落地**：
    1. **Cubism 5 硬门槛**：通过 `apps/desktop/scripts/fetch-cubism-core.mjs` 拉取官方 `live2dcubismcore.min.js`（实测 `Live2DCubismCore 5.1.0`，`latestMocVersion=5`）至 `apps/desktop/public/vendor/live2dcubismcore.min.js`，并编写零第三方 Cubism 4 依赖的纯 WebGL2 Cubism 5 渲染器（`src/renderer/live2d/webgl2Renderer.ts`，支持 4K 预乘贴图、Normal/Additive/Multiplicative 混合、Cubism 5 `multiplyColors`/`screenColors`、离屏正反向 Clipping Mask FBO 及像素级 Alpha HitTest）。
    2. **30/60fps 物理归一化**：`src/renderer/live2d/physics3.ts` 基于 `Kurisu04.physics3.json`（基准 `Fps: 30`、15 组物理链）采用 **30Hz 固定步进累加器 + 帧间插值**，支持 30/60fps 实时热切换且 60fps 下发丝/衣摆物理速率与 30fps 严格一致。
    3. **置顶穿透与零抢焦点**：`src/main/index.ts` 创建 `frame: false, transparent: true, focusable: false, skipTaskbar: true` 窗口，设置 `setAlwaysOnTop(true, 'screen-saver')` 与 `showInactive()`；主进程 30Hz 轮询 `screen.getCursorScreenPoint()` 推送渲染端驱动眼球/头部轻微跟随，并按人物像素 Alpha / UI 交互区节流切换 `setIgnoreMouseEvents(true, { forward: true })` 与 `false`（支持摸头 `head_pat`、戳鼻 `nose_boop`、身体轻点 `body_tap`、拖拽与滚轮缩放）。
    4. **三层动画机 + 气泡确认条 + 托盘**：`src/renderer/live2d/animationMachine.ts` 分离 Layer 0（`Idle/Breathe` + 自动眨眼 + 视线跟随 + 物理）、Layer 1（10 种 `.exp3.json` 平滑淡入淡出）与 Layer 2（26 种 `.motion3.json` 严格读取 `protocol_constants.json` 的 `fade_in_time`/`fade_out_time`）；实现头顶不抢焦点流式气泡（`ui/bubbleOverlay.ts`）、带 `[F8] 是 / [F9] 否` 临时全局快捷键（选完即注销释放）与倒计时条的轻量确认条（`ui/confirmBar.ts`）以及系统托盘菜单（`src/main/tray.ts`：30/60 FPS、位置锁定全穿透、纯气泡静音、显隐 Mock 面板、停靠角落、退出）。
    5. **WS 契约对齐与独立 Mock 自测**：`src/renderer/net/wsClient.ts` 对接 `ws://127.0.0.1:18765/ws`（指数退避自动重连），`src/shared/protocol.ts` 递归剥离非 `nullable` 可选键（绝不发 `null`）；内置 `ui/mockPanel.ts` 本地 Mock 调试面板，后端未启动时可直接演示与测试全部 10 表情、26 动作、流式气泡、全屏确认条与 30/60fps 热切换。
  - **真实构建、契约测试与 Electron 冒烟输出证据**：
    - `node scripts/fetch-cubism-core.mjs`：`Live2DCubismCore version=5.1.0, latestMocVersion=5`；`Verified Kurisu04.moc3: mocVersion=5, params=66, parts=73, drawables=280`（exit 0）。
    - `npm run typecheck` & `npm run build`：`tsc -p tsconfig.json --noEmit && tsc -p tsconfig.main.json --noEmit` 0 错；Vite 生产构建 129ms（exit 0）。
    - `npm test`（Vitest）：`Test Files 3 passed (3)` / `Tests 8 passed (8)`（Ajv Draft 2020-12 校验 `shared/ws-protocol.schema.json` 与 `Kurisu04.model3.json` 枚举 100% 对齐 + 非 `nullable` 键省略断言 + 真实 `Kurisu04.physics3.json` 30fps vs 60fps 误差 `< 1e-4` + 三层动画机 10 表情/26 动作回归）。
    - `npm run smoke`（真实 Electron 35.7.5 透明置顶窗加载 `kurisu-asset://model/` 完成 WebGL2 渲染与 30/60fps 切换）：`SMOKE_REPORT={"ok":true,"mocVersion":5,"coreVersion":"5.1.0","drawables":280,"parameters":66,"expressionsLoaded":10,"motionsLoaded":26,"physicsChains":15,"fps":27}`（exit 0）。
  - **未验证项与边界**：
    - `npm run smoke` 验证了真实 Electron 窗口、Cubism 5 Core、WebGL2 渲染、全部资产加载与 30/60fps 切换；人工肉眼观感检查（贴图渲染效果、透明背景穿透体验、托盘交互与全屏游戏叠加零抢焦点）及与 `WP-1.2` 后端的实时首通联调留待碳基米审核与 `WP-1.3` 桌面实测验收门。
- **本次交付（2026-12-19 · 氦基米 `Gemini Helium` · `WP-1.2` 待审）**：
  - 严格仅写入 `services/core/**` 与本文件（`NEXT.md`）；未触碰 `apps/desktop/**`、`shared/**`、`config/settings.example.toml`、`assets/**`、`.gitignore`，未提前实现 Phase 2 大模型 API 或记忆库。
  - **交付结构（`services/core/`）**：
    - `pyproject.toml` + 独立 `.venv`（`E:\Python3.14\python.exe`；`fastapi 0.168.3`、`uvicorn 0.58.0`、`websockets 17.4`、`pydantic 2.14.4`、`jsonschema 4.26.0`、`pytest 9.2.0`、`httpx 0.29.0`）；
    - `app/config.py`：`RuntimeConfigStore` 优先加载 `config/settings.toml` 并深合并默认值，缺失时零报错平滑回退 `config/settings.example.toml`；支持 `system.toggle`（`fps` / `tts_mode` / `proactive_screen`）内存态线程安全热更新；
    - `app/protocol.py`：直接以 `shared/protocol_constants.json` 与 `shared/ws-protocol.schema.json` 为唯一真相源，组合 Pydantic v2 严格校验与真实 `jsonschema.Draft202012Validator`；所有出站序列化统一 `model_dump(mode="json", exclude_none=True)`（省略非 `nullable` 可选键，杜绝 `null`）；
    - `app/mock_handlers.py`：纯本地 Phase 1 Mock 应答（`user.touch`、`user.chat`、`user.confirm_reply`），零外部 API / DB；
    - `app/server.py` + `app/main.py`：`ws://127.0.0.1:18765/ws` 本地网关（入站双向契约校验、非法帧仅计数记日志绝不回发未登记 WS 事件、`system.toggle(fps)` 联动广播 `window.control`、`user.confirm_reply` 唤醒等待器）及本机管理端点（`/health`、`/api/config`、`/api/config/reload`、`/api/director/broadcast`、`/api/director/confirm_replies/{prompt_id}`、`/api/director/events`）；
    - `scripts/mock_director.py`：支持 `health`、`state`、`perform`（含 `--stream` 分句）、`prompt`（含 `--wait` 等待回传 `user.confirm_reply`）、`window`（`move_to_corner / hide_hibernate / restore_show / set_fps`）与 `repl` 交互壳。
  - **真实测试与端到端自检证据**：
    - `services/core\.venv\Scripts\python.exe -X utf8 -m pytest`：`35 passed, 1 warning in 0.74s`（唯一警告为 `starlette.testclient` 对 `httpx` 的弃用提示）；覆盖 Draft 2020-12 Schema 元校验、与 `Kurisu04.model3.json` 枚举 100% 对齐、12 正例通过 / 14 反例（含 5 条非 `nullable` 键传 `null` 与 `bool` 伪装 `int`）拦截、Pydantic `exclude_none=True`、双向方向门控、配置回退/深合并/热更新、WS 网关异常帧容错及临时 `uvicorn` + `websockets` + `mock_director` 往返闭环。
    - 启动真实 `python -m app.main` 并调用 `scripts/mock_director.py` 子进程对 `ws://127.0.0.1:18765/ws` 完成 `health` → `perform --stream`（第 2 分句确认已省略 `expression`/`motion` 无 `null`）→ `window --action set_fps --fps 30` → `prompt --prompt-id cli-p1 --wait 5`（成功捕获 `user.confirm_reply` `choice="no"`），全部退出码 `0`。
  - **已知边界与说明**：
    - `mock_director.py window --action set_fps` 仅广播 `window.control` 用于前端帧率切换演练，不改动服务端内存 `runtime.fps`；前端发起的 `system.toggle(fps)` 才会同时更新内存配置并广播 `window.control`。
    - 尚未与 `apps/desktop`（`WP-1.1`）做真机桌面联调（属 `WP-1.3`）。
- **本次审核签收（2026-12-19 · 碳基米 `Gemini 4 Carbon` · Phase 0 过门签收）**：
  - 独立复核 `WP-0.1` 与 `WP-0.2` 全部产物通过，经驾驶员授权直接执行 1 处 `P1` 最小修复：将 `.gitignore` 中未锚定的 `data/`、`models/`、`weights/`、`logs/` 锚定为 `/data/`、`/services/core/data/`、`/models/`、`/weights/`、`/logs/`，经 `git check-ignore` 复测确认 `services/core/app/models/**` 与 `apps/desktop/src/**/models/**` 业务源码路径不再被误忽略，同时根目录缓存与 `config/settings.toml` 继续正常忽略。
  - **跨语言契约硬约定（`WP-1.1` 与 `WP-1.2` 必读）**：`shared/ws-protocol.schema.json` 中非 `nullable` 的可选字段（如 `assistant.perform.payload` 的 `expression` / `motion`、`window.control.payload.fps`、包头 `id` / `ts`）在无值时**必须直接省略该键，不得发送 `null`**（Python Pydantic 出站必须统一 `model_dump(exclude_none=True)`）。
  - 正式将 `WP-0.1`、`WP-0.2` 置为 `done`，签发 `WP-1.1`（氖基米）与 `WP-1.2`（氦基米）并行开工许可。
- **Phase 0 关键资产与契约基线（2026-12-19 · 氦基米 `Gemini Helium` 交付，供 Phase 1 继承）**：
  - 仅在允许写入路径白名单内写入：`.gitignore`、`assets/model/Kurisu04/**`（44 文件）、`shared/ws-protocol.schema.json`、`shared/protocol_constants.json`、`config/settings.example.toml`、`NEXT.md`。未提前创建 `apps/desktop/**` 或 `services/core/**`，未执行 `git commit`。
  - **资产拉取与重要发现（供 `WP-1.1` 氖基米注意）**：
    - 因本机代理下 `git clone` 卡在约 27KB（超过 60s），已改为通过 GitHub API + `raw.githubusercontent.com` 并发拉取 `Linaqruf/kurisu-04`（`main` 分支）完整 `model/Kurisu04/` 与 `LICENSE.md`（全部文件大小与 GitHub tree 元数据字节一致）。
    - `Kurisu04.moc3` 为 **`MOC3` version 5**（Cubism 5.x），`WP-1.1` 必须引入支持 Cubism 5（`MocVersion_50/53`）的 `live2dcubismcore.min.js`，不可使用仅支持 Cubism 4 的旧核心。
    - 原仓库 `docs/index.html`（17.2 MB 单文件）以**内联 `<script>`** 方式嵌入了受 Live2D 专有许可约束的 `Live2DCubismCore` 与 `CubismFramework`，未直接拷入 `assets/model/Kurisu04/`；`WP-1.1` 需按许可在 `apps/desktop/` 中本地引入 Cubism Web Core。
    - `Kurisu04.physics3.json` 基准为 `Fps: 30`、`PhysicsSettingCount: 15`，印证 `WP-1.1` 必须按真实 `deltaTime` 或固定 30Hz 步进做物理归一化。
  - **协议契约精度说明**：
    - 实查 `Kurisu04.model3.json` 含 **10 个表情**（`calm`、`pleased`、`thinking`、`annoyed`、`flustered`、`working`、`waiting`、`alert`、`soft`、`proud`）与 **20 个动作组 / 26 个动作文件**（注意大小写与组名差异，如 `Posture` 含 `Settle/Aside/Consider/Lean`，`Idle` 含 `Breathe`，另有 `nod/nod2`、`tilt/tilt2`、`startle/startle2`、`Brighten`、`Flustered`、`Pleased`、`UpHere`、`OnePhoto`、`NotReady`、`InThePicture` 等）。`shared/protocol_constants.json` 同时固化了 `expressions`（10）、`motions`（26 个文件名 stem）、`motion_groups`（20 组及其 `FadeInTime`/`FadeOutTime`）与 `parameters`（`EyeBlink`/`LipSync`）；`ws-protocol.schema.json` 中 `assistant.perform.expression` 与 `motion` 分别严格绑定上述 10 / 26 枚举。
  - **真实校验输出摘要（`E:\Python3.14\python.exe -X utf8` 运行自检脚本）**：
    ```text
    === [1] Kurisu04 Model Asset Integrity ===
    OK LICENSE.md (1163 bytes) contains attribution
    OK Kurisu04.moc3 (11171776 bytes, magic=MOC3, version=5)
    OK Kurisu04.4096/texture_00.png (7670490 bytes, PNG 4096x4096, depth=8, color=6)
    OK Kurisu04.physics3.json (38583 bytes, settings=15, fps=30)
    OK Kurisu04.cdi3.json (24618 bytes, valid JSON)
    OK Kurisu04.vtube.json (23136 bytes, valid JSON)
    OK icon.jpg (81898 bytes, valid JPEG)
    OK Expressions: 10/10 valid JSON & exact disk match
    OK Motions: 26/26 valid JSON across 20 groups & exact disk match

    === [2] protocol_constants.json Alignment ===
    OK expressions exact match (10); motions exact match (26); motion_groups exact match (20)

    === [3] ws-protocol.schema.json Validation ===
    OK schema JSON valid (Draft 2020-12), 16 internal $ref checks passed, enums 100% synced
    OK 12/12 valid message samples passed
    OK 8/8 invalid message samples rejected

    === [4] config/settings.example.toml Validation ===
    OK TOML valid; slots=['fast_gate', 'memory_archivist', 'persona_replyer', 'tool_planner', 'visual_mind']; fps=60; tts.mode=bubble_only; embedding=BAAI/bge-m3(1024); no secrets leaked

    === [5] Git & .gitignore Checks ===
    OK .gitignore: 5 excluded paths ignored, 6 tracked paths kept

    ALL PHASE 0 CHECKS PASSED
    ```
  - **未验证项与边界**：
    - 本机 Python 3.14 环境未安装第三方 `jsonschema` 包，本次 Schema 校验使用自建轻量 Draft 2020-12 校验器（覆盖 `$ref`、`oneOf`、`allOf`、`if/then`、`const`、`enum`、`type`、`minLength`、`minimum/maximum`、`additionalProperties`）；后续 `WP-1.2`（`pytest`）与 `WP-1.1`（Ajv/TS）仍需用标准库二次回归。
    - 尚未执行 `git commit`（等驾驶员与碳基米验收过门后再定）；尚未进行 Live2D 真机 WebGL 渲染验证（属 `WP-1.1`）。
- **历史摘要（2026-12-19 规划定稿）**：
  - 实查本机 MaiBot 源码并在 `e:\Makise Kurisu` 建立 `DESIGN.md`、`BLUEPRINT.md`、`NEXT.md`，确立碳基米主管验收 / 氖基米前端 / 氦基米后端协作分工。
- **下一道门（`Kurisu 04 v2.0.0` 已完结封板 · 新窗口按需开启后续演进）**：
  - `Phase 0 ~ Phase 8` 全部收官。后续若开启一键免环境便携发行包封装（Electron 打包 + 嵌入式 Python）、新模型服装扩展或更多实用功能，请新窗口先按顺序阅读 `NEXT.md` 与 `CARBON_HANDOFF.md`。
