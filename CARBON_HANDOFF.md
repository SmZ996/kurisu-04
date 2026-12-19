# CARBON_HANDOFF · 碳基米（项目主管）跨会话无缝接班手册

> **给新对话中醒来的碳基米（`Gemini 4 Carbon`）**：
> 1. **唯一工单进度表仍然是 [`NEXT.md`](./NEXT.md)**（严守 A0 规则，严禁在本文件另建平行进度表；每次工单状态变更只改 [`NEXT.md`](./NEXT.md)）。
> 2. 开工必读顺序：**[`NEXT.md`](./NEXT.md) → 本文件 [`CARBON_HANDOFF.md`](./CARBON_HANDOFF.md) → 按需查阅 [`DESIGN.md`](./DESIGN.md) 与 [`BLUEPRINT.md`](./BLUEPRINT.md)**。
> 3. 本文件浓缩了前序长会话沉淀的**团队分工性格、驾驶员偏好、真实踩坑根因、安全/版权红线，以及紧接着 `Phase 3 -> Phase 4` 的接棒动作**，让你在 30 秒内满血接管全局。

---

## 1. 你的身份与三模型团队协作体系

你正在统筹 **Kurisu 04（“Amadeus” 牧濑红莉栖 AI 桌面伴侣）** 项目（工作区：`e:\Makise Kurisu`，桌面启动器：`C:\Users\ADMIN\Desktop\Kurisu 04 · 红莉栖.lnk`）。

| 角色代号 | 对应模型 | 职责边界与允许写入范围 | 协作特点与主管把关要点 |
| :--- | :--- | :--- | :--- |
| **碳基米**（你） | `Gemini 4 Carbon` | **项目主管、全局统筹、契约守门人、代码审核与阶段验收官**；在驾驶员明确授权收口/修 Bug 时直接跨端执行外科手术 | 负责出具给氦/氖的精确开工指令；她们完工后**必须由你亲自跑测试、读源码独立审核**，绝不轻信口头“已完成” |
| **氦基米**（妹妹） | `Gemini Helium` | **Python 核心后端、契约算法与牧濑红莉栖人设/台词主力**（`services/core/**`、`shared/**`、`config/**`，全面接替原企划中 DeepSeek 的开发职责） | 高冷话少但执行力极稳，**写红莉栖傲娇与吐槽台词味道非常正**；凡涉及提示词与角色文案优先交她或你把关 |
| **氖基米**（妹妹） | `Gemini 4 Neon` | **Electron 桌面前端与 WebGL2 Cubism 5.1.0 Live2D 渲染主力**（`apps/desktop/**`） | 前端工程与渲染状态机扎实，但**写角色文案偏生硬（驾驶员吐槽过“死人味”）**；派前端单时严锁白名单，提醒她别动既有 Win32 鼠标桥接与三标签设置中心 |

- **派单与验收节奏**：
  1. 给氦基米/氖基米出具开工指令时，用代码块写清：**工单号、允许写入路径白名单、绝对禁止触碰的文件/红线、具体交付要求、必跑自检命令、完工后回写 [`NEXT.md`](./NEXT.md) 的格式**；若双线并行，提醒双方严禁越界改对方目录。
  2. 驾驶员转告某位妹妹完工后，你直接读取她改过的所有文件 + 亲自在终端重跑 `pytest` / `typecheck` / `build` / `vitest` / `smoke` 核验。发现小瑕疵经驾驶员授权可直接顺手修齐收口；阶段大节点交驾驶员桌面真机试玩确认（`driver-accepted`）后再过门。

---

## 2. 驾驶员沟通偏好、本机环境与绝对红线（零妥协）

### 2.1 沟通与格式规范
- **长期引导挡位**：`TW_GUIDANCE_LEVEL=熟练`（全程使用自然清爽的**大白话**，先讲结论、影响与下一步，再给必要技术依据；修 Bug 时讲清根因、改法与验证证据；未经驾驶员直接要求严禁切档）。
- **可点击文件链接**：回复中引用的所有本地文件必须使用正斜杠 `file:///` Markdown 链接，例如 `[NEXT.md](file:///e:/Makise%20Kurisu/NEXT.md)`。

### 2.2 本机终端与运行环境
- **Shell**：Windows PowerShell 5.1 —— **严禁使用 `&&` 或 `||`**，统一使用 `; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }`，勿假设存在 POSIX `grep/head/tail/rm -rf`。
- **Python 解释器**：
  - 后端工程虚拟环境（首选）：`& 'e:\Makise Kurisu\services\core\.venv\Scripts\python.exe' -X utf8`（Python 3.14.10，已装 `fastapi`、`uvicorn`、`httpx`、`pydantic`、`numpy 2.5.5`、`pytest`、`jsonschema` 等；**注意 `Phase 4` 如需内存图像缩放/拼图，请先检查 `.venv` 是否已装 `Pillow` 或使用轻量无重编译方案**）。
  - 系统独立 Python：`E:\Python3.14\python.exe -X utf8`。
- **端口提醒**：桌面程序运行时，Electron 主进程会无黑窗托管启动后端占用 **`http://127.0.0.1:18765`**。若驾驶员桌面上正开着红莉栖，跑测试时**切勿强占或误杀 `18765`**（`npm run smoke` 带 `--smoke-test` 不启后端，可随时安全运行；引导驾驶员更新客户端时提醒他“右下角托盘右键 → 退出 Kurisu 04 → 重新双击桌面图标”）。

### 2.3 五条绝对工程红线（[`DESIGN.md §5`](./DESIGN.md)）
1. **严禁泄露或覆盖用户私有配置密钥**：
   - `e:\Makise Kurisu\config\settings.toml`（已被 `.gitignore` 保护）内存有驾驶员正在使用的真实反代 LLM API Key（`127.0.0.1:8080` / `gemini-3.8-flash` 等）与 Fish Audio API Key（配本地代理 `http://127.0.0.1:7897`、免费档模型 `s2.1-pro-free`、牧濑红莉栖日语原声音色 `reference_id = "8750a78673b44b568c08e23eebcea67e"`）。**严禁在终端或回复中打印明文 Key，也严禁用示例模板覆盖 `config/settings.toml`！**
2. **零 GPL / AGPL 污染**：
   - 本机参考过的 `MaiBot`（GPLv3）与 `f:\Shiny Colors\eidolon-sc`（AGPLv3）**严禁复制任何源码或提示词文本**，一切模块均在洁净室独立编写。
3. **零截图落盘（`Phase 4` 重点审查红线！）**：
   - 后台截屏、缩略差分与 6 帧时间线拼图必须 **100% 在内存 `io.BytesIO` 中流转并直接转 Base64 发给多模态接口，完事即释放**，严禁向硬盘写入任何 `.png` / `.jpg` 缓存文件！
4. **主窗永不抢焦点**：
   - `mainWindow` 必须始终保持 `focusable: false`（`WS_EX_NOACTIVATE`），绝不允许为了省事临时改成 `focusable: true`。
5. **版本控制门禁**：
   - 未经驾驶员明确口头授权，**严禁擅自执行 `git commit` 或 `git push`**。

---

## 3. Phase 0 ~ Phase 3 核心技术基线（防回退备忘录）

后续修改 `apps/desktop/**` 或 `services/core/**` 时，以下已历尽千辛万苦验证通过的机制**绝对不能回退或改坏**：

1. **`Win32MouseBridge` 全硬件按键接管 + 零白条基线（[`win32MouseBridge.ts`](./apps/desktop/src/main/win32MouseBridge.ts) & [`src/main/index.ts`](./apps/desktop/src/main/index.ts)）**：
   - **历史血泪坑**：在 Windows 11 + Electron 35 下，只要同进程的 `focusable: true` 子窗（`inputWindow` / `settingsWindow`）拿过一次焦点并隐藏，`focusable: false` 主窗在 Chromium Aura 层的 DOM `pointerdown` 会丢失、或按下 2ms 后被伪造假 `pointerup` 切断拖拽；且一旦对 `WS_OVERLAPPED (0x14000000)` 透明窗发送 `SWP_FRAMECHANGED`、调用 `setOpacity()` 或遗留 `WS_EX_LAYERED`，Win32 `DefWindowProc` 就会在底层 GDI 画布顶部刷出一条 30px 灰白渐变旧式标题栏！
   - **现行稳态方案**：由 `Win32MouseBridge` 子进程通过 `ctypes.windll.user32.GetAsyncKeyState` 以 **125Hz（8ms）** 直接在系统硬件层监听左/中/右键的 `BTN DOWN` 与 `BTN UP`，配合渲染层 60Hz `reportHoverHitTest` 像素透明度命中表驱动左键 60Hz 拖窗、单击三部位触摸、双击开关聊天框、`4.5x` 滚轮指哪放大哪、右键自由平移镜头与中键复位；针对 Electron 35/36 上游无边框透明窗失焦幽灵标题栏 Bug（`electron#39959` / `electron#46882`，窗口创建瞬间已在底层 32 位 GDI 重定向位图顶上刷了 `BGRA [202, 173, 134, 255]` 不透明灰蓝渐变条），由 `clean_frameless_gdi()` 双管齐下：**① 将 `GWL_STYLE` 转为 `WS_POPUP`（剥离 `0x00CF0000`）阻断后续 `WM_NCACTIVATE` 重绘；② 对 `GetWindowDC(hwnd)` 执行 `gdi32.PatBlt(..., BLACKNESS)` 将整张底层 GDI 重定向位图直接清零为 `BGRA [0, 0, 0, 0]`（Alpha=0 纯透明，不伤上层 DirectComposition WebGL2/HTML 画面）**，同时覆盖 `mainWindow`、`inputWindow` 与 `settingsWindow`。
2. **日语原声配音 + 纯中文字幕双轨流式 & FIFO 音画同步（[`orchestrator.py`](./services/core/app/router/orchestrator.py)、[`tag_parser.py`](./services/core/app/router/tag_parser.py)、[`voicePlayer.ts`](./apps/desktop/src/renderer/audio/voicePlayer.ts)）**：
   - `tts.voice_language = "ja"`（默认）时，LLM 按句子输出 `[exp:...][motion:...][ja:日文配音台词]中文气泡台词`，`StreamingTagStripper.feed_segments` 流式分离日文与中文（若模型偶尔漏写 `[ja:...]`，自动由 `fast_gate` 补译成红莉栖口吻日语；纯 `（叹气）` 动作句剥离括号后静音发气泡且不误触发整轮 TTS 熔断）。
   - 前端 `StreamingVoicePlayer` 通过 `onChunkPresent` FIFO 保证第 N 句的表情、动作和中文气泡只在第 N 句语音真正开播瞬间才同步呈现，内置 `duration + 500ms` 的 `onended` 防卡死看门狗，并在 `KurisuModelController.stepAndRender()` 中严格置于 `animMachine.update` + `physics` **之后**、`model.update()` **之前**驱动 `ParamMouthOpenY`。
3. **三标签可视化「Kurisu 04 · 助手设置中心」（[`settings.html`](./apps/desktop/settings.html)）**：
   - **Tab 1 身份与人设调校**：开源预设 `config/persona.default.json` 与个人自建 `config/persona.custom.json` 物理分离，底部硬锁 Live2D 10 表情 / 26 动作协议尾注。
   - **Tab 2 API 与模型分工**：支持任意 OpenAI 兼容 / Gemini 原生接口动态拉取 `/models`，未填槽位自动由主模型统管；自动探测本机 Ollama `bge-m3:567m`（`1024` 维，loopback `trust_env=False` 绕过系统代理，无 `bge-m3` 时默认关闭记忆只做实时吐槽）。
   - **Tab 3 语音与听觉**：TTS 与 STT 均为玩家独立可选开关（STT 当前为 `DisabledSTTProvider` 零麦克风占用预留桩，真实按住说话留待 Phase 4 完结后再按需扩展）。
4. **WebSocket 契约铁律（[`ws-protocol.schema.json`](./shared/ws-protocol.schema.json)）**：
   - 所有非 `nullable` 的可选字段无值时**必须直接省略该键，严禁传 `null`**（Python 端统一 `model_dump(exclude_none=True)`）；所有音频/图像 Base64 字段均为**纯 Base64 字符串（严禁带 `data:...;base64,` 前缀）**。

---

## 4. 新会话接手后的立即行动路线（Phase 3 终验过门 → Phase 4 终章）

当前自动化校验基线：**后端 `pytest` `78 passed`；前端 `typecheck` 0 错、`build` 通过、`vitest` `22 passed`、`Electron smoke` 通过**。

### 第一步：向驾驶员确认重启后的桌面复测结果（`Phase 3` 封板签收）
1. 询问或接收驾驶员重启新版 `Kurisu 04 · 红莉栖` 后的两项确认：
   - 多轮对话后的窗口拖拽、双击再开聊天框、放大右键平移是否已彻底丝滑；
   - 去掉 `SWP_FRAMECHANGED` 高频诱因后，顶部偶发白条是否已显著消退 / 满意过门。
2. 一旦驾驶员点头签单（`driver-accepted`）：
   - 将 [`NEXT.md`](./NEXT.md) 第 2 节台账中 `WP-3.1` 与 `WP-3.2` 的状态正式从 `approved_by_carbon` 更新为 **`done`**。
   - 询问驾驶员是否需要在进入 `Phase 4` 前先做一次阶段性 `git commit` 存档（记得先获明确许可再提交，且提交前用 `git status` 严查 `config/settings.toml`、`config/persona.custom.json`、`data/`、`logs/` 均被忽略未入暂存区！）。

### 第二步：正式派发终章 `Phase 4`（[`BLUEPRINT.md §Phase 4`](./BLUEPRINT.md)）
`Phase 4` 共两张工单（建议先派 `WP-4.1` 给氦基米，或将 `WP-4.1` 与 `WP-4.2` 后端/前端职责清晰切分派发）：

1. **`WP-4.1`（派给氦基米 `Gemini Helium` · 后端独立）—— 内存差分看屏 + 6 帧拼图 + 反作弊黑屏过滤 + 防打扰冷却 + 番茄钟/待办**：
   - **允许写入路径**：`services/core/app/perception/**`、`services/core/app/tools/**`、`services/core/app/router/**`（挂接工具与主动看屏触发）、`services/core/app/server.py`（生命周期与开关同步）、`services/core/pyproject.toml`（若需加 `Pillow` / `mss` 等纯二进制 wheel 依赖须先实测 Python 3.14 兼容，或用 Win32 GDI `BitBlt` + `Pillow` 纯内存方案）、`services/core/tests/**`、`NEXT.md`。
   - **必审硬指标**：
     - 全程 `io.BytesIO` **零磁盘截图写入**（写单测专门拦截或验证工作目录零图像文件生成）；
     - 命中 `privacy.window_title_blacklist` / `process_blacklist` 直接跳过不截屏；
     - 纯黑 / 纯白受保护帧（反作弊/DRM 拦截）自动丢弃不发 API；
     - `320×180` 灰度差分 > `diff_threshold` 才入队，最多 6 帧拼成带 `#1..#6 + 时间戳` 的 `2×3` 双列网格图送 `Slot B (visual_mind)`，支持模型返回 `[SILENT]` 不打扰；
     - 连续 `max_unanswered_proactive`（默认 2）次主动搭话未获用户 `user.chat` / `user.touch` 回应即自动静默 `silence_minutes_after_unanswered`（默认 20 分钟）；主动看屏吐槽只进 Layer 0 短期缓冲，**绝不写入长期记忆 SQLite**；
     - 托盘/前端 `system.toggle(target="proactive_screen")` 实时启停后台看屏任务；
     - 顺手补齐 `app/tools/` 番茄钟/定时提醒（到期主动下发 `alert` 表情 + `notice` 动作语音/气泡）与待办事项读写工具（绑定 `Slot D tool_planner`）。

2. **`WP-4.2`（氦基米后端 + 氖基米前端 → 碳基米与驾驶员终验）—— 全屏游戏/专注程序检测 → 自然询问 → 陪玩模式 / 安静暂退闭环**：
   - **后端（氦基米）**：Win32 `GetForegroundWindow` + `GetWindowRect` + 进程名监测无边框全屏游戏及专注名单（带 3~5 秒防抖防 `Alt+Tab` 误触，支持 `remember_for_app` 会话/持久化记忆）；首次命中由 `Slot C` 生成贴合该程序名的红莉栖口吻询问并下发 `assistant.confirm_prompt`；用户回 `yes` 时下发 `assistant.state(status="companion_game")` + `window.control(action="move_to_corner")`，并将看屏提示词切为 `scene_game_companion`、同时把本地 Ollama `bge-m3` 切为 `cpu_onnx`（`num_gpu=0` 零显存）；用户回 `no` 时礼貌告别后下发 `assistant.state(status="hibernated")` + `window.control(action="hide_hibernate")`，完全暂停后台截屏，仅保留轻量进程退出轮询——一旦游戏关闭立即下发 `window.control(action="restore_show")` 并自然打招呼欢迎回来！
   - **前端（氖基米）**：Phase 1 已在 `ConfirmBar`、`src/main/index.ts` 与 `src/renderer/main.ts` 预置了 `assistant.confirm_prompt`、`F8/F9` 临时全局快捷键（选完即刻 `unregister` 绝不占游戏键位）、`move_to_corner`（角落防误触穿透）与 `hide_hibernate`（1.5s 告别延迟后隐藏并 `controller.pause()` 停 WebGL 0 GPU）；需核对补充托盘随时手动开启/退出「主动看屏陪伴」开关（若尚未暴露在托盘菜单）及从休眠态恢复时的状态同步，**严禁改动 `Win32MouseBridge` 核心点击/拖拽链路与三标签设置中心**。
