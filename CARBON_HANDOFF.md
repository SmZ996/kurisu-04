# CARBON_HANDOFF · Kurisu 04 (`v2.1.0`) 项目全貌与跨窗口无缝交接手册

> **给新窗口接手的 AI（项目主管 碳基米 `Gemini 4 Carbon` 或后续维护者）**：
> 1. **开工必读顺序**：先读 [`NEXT.md`](./NEXT.md)（**唯一工单进度表**，严守 A0 规则，严禁另建平行进度表）→ 再读本文件 `CARBON_HANDOFF.md` → 涉及深层协议或历史工单细节时按需查 [`DESIGN.md`](./DESIGN.md) 与 [`BLUEPRINT.md`](./BLUEPRINT.md)。
> 2. **仓库与路径速查**：
>    - 本地工作区根目录：`e:\Makise Kurisu`（桌面快捷启动器：`C:\Users\ADMIN\Desktop\Kurisu 04 · 红莉栖.lnk`）
>    - 远端 GitHub 仓库：`https://github.com/SmZ996/kurisu-04`（分支 `main`，已发布标签 `v1.0.0`、`v2.0.0`、`v2.1.0`；Live2D 模型源致谢 `@linaqruf_ × Astra`，严格非商用）
>    - 桌面前端（Electron 35 + WebGL2 Cubism 5.1.0）：`e:\Makise Kurisu\apps\desktop`
>    - 核心后端（Python 3.14 FastAPI 网关）：`e:\Makise Kurisu\services\core`（虚拟环境：`e:\Makise Kurisu\services\core\.venv\Scripts\python.exe`）
>    - 跨语言权威契约：`e:\Makise Kurisu\shared`（`ws-protocol.schema.json` & `protocol_constants.json`）
>    - 配置目录：`e:\Makise Kurisu\config`（开源模板 `settings.example.toml` & 8 世界线×3 语共 24 套官方人设 `persona.default.json`；用户私有 `settings.toml` 与 `persona.custom.json` 严格 `.gitignore`）

---

## 1. 项目一句话概况与当前里程碑（`v2.1.0` 已圆满封板）

**Kurisu 04** 是一款面向全球中文、英语、日语玩家的《命运石之门（STEINS;GATE）》牧濑红莉栖（Amadeus）4K Live2D 智能桌面伴侣。  
截至 **`v2.1.0`**，`Phase 0 ~ Phase 9` 共 **25 张工单已 100% 验收封板（`done` & `driver-accepted`）**，稳态自动化基线为：
- **Python 后端**：`pytest` **`124 passed`**（契约、5 槽位路由、4 层向量记忆、双轨抗复读 TTS、全双工抗回声 STT、内存看屏、异步工具、`stdio/http` MCP、三语国际化与 8 世界线防串味切换系统）
- **Electron 前端**：`npm run typecheck` **0 错**、`npm run build`（`index / input / snip / settings / notebook` 5 页入口）、`Vitest` **`13 files / 55 tests passed`**、`npm run smoke`（Cubism 5.1.0 WebGL2 4K 渲染冒烟）全绿。

---

## 2. 三模型协作分工体系（并行开发规矩）

| 角色代号 | 对应模型 | 职责边界与物理写入白名单 | 协作特点与主管把关要点 |
| :--- | :--- | :--- | :--- |
| **碳基米**（主管） | `Gemini 4 Carbon` | **全局统筹、契约锁死、代码终审、跨栈联调与验收把关**；获驾驶员授权后直接跨端修 Bug 收口 | 派并行单前必须先锁死 REST/WS 每个字段名与完全不重叠的文件路径；完工后亲自读代码 + 跑测试核验，绝不轻信口头“已完成” |
| **氦基米**（后端） | `Gemini Helium` | **Python 核心后端、多模型算法、MCP 客户端与红莉栖三语人设/台词**（`services/core/**`、`config/**`、`shared/**`） | 工程稳健，**写牧濑红莉栖中/英/日角色语感非常地道**；提示词与角色文案优先交她或碳基米把关 |
| **氖基米**（前端） | `Gemini 4 Neon` | **Electron 35 多窗口 UI、强类型 i18n 与 WebGL2 Live2D 渲染**（`apps/desktop/**`、`README*.md`） | 渲染与纯 DOM 状态机扎实；派单时提醒严守 `mainWindow` 无焦点与 `Win32MouseBridge` 基线不动 |

---

## 3. `v2.1.0` 核心架构与防回退技术基线（改代码前必看）

1. **无焦点透明主窗 + `Win32MouseBridge` + 零白条清零**（[`win32MouseBridge.ts`](./apps/desktop/src/main/win32MouseBridge.ts)、[`src/main/index.ts`](./apps/desktop/src/main/index.ts)）：
   - `mainWindow` 永久锁定 `focusable: false`（`WS_EX_NOACTIVATE`），严禁调用 `setResizable(true)` 或 `setOpacity()`（会触发 Win11 顶部 30px 灰白旧标题栏）。
   - 鼠标左/中/右键 `DOWN/UP` 与 `Alt+V` 松手检测统一由 `Win32MouseBridge` 125Hz `GetAsyncKeyState` 硬件轮询驱动，所有无边框子窗显示后均经 `clean_frameless_gdi()`（`WS_POPUP` + `PatBlt BLACKNESS`）清零底层 GDI 重定向位图。
2. **恒定牧濑红莉栖日语原声 + 中/英/日三语自适应字幕管线**（[`orchestrator.py`](./services/core/app/router/orchestrator.py)、[`persona_store.py`](./services/core/app/prompts/persona_store.py)、[`voicePlayer.ts`](./apps/desktop/src/renderer/audio/voicePlayer.ts)）：
   - 切换 `[app].locale`（`auto / zh-CN / en / ja`）**绝不改动 `[tts].voice_language = "ja"`**：`zh-CN` 与 `en` 走 `[ja:日语原声]中/英字幕` 双轨流式，并由 `_is_valid_japanese_voice_line` 真假名硬门禁（排除 `・` 中点）拦截漏标句交 `fast_gate` 补译日语；`ja` 自动关闭双轨直接单轨输出省一半 Token（带惯性 `[ja:...]` 防空泡回填）。
   - `VoiceQueueController` 对 `task-* / timer-*` 后台汇报采用队尾 FIFO 顺接，配合后端 `_report_lock` + `_speech_guard_until` 确保快任务汇报绝不被吞句或腰斩前句。
3. **外放抗干扰全双工 STT 与开口即打断**（[`app/stt/`](./services/core/app/stt/)、[`sttController.ts`](./apps/desktop/src/renderer/audio/sttController.ts)）：
   - 同渲染进程 Chromium `AEC3` 回声消除采集 `16kHz s16le PCM` 走 `/ws/audio`，支持 **自动识别** 与 **`Alt+V` 按住说话（跨停顿攒句松手即发）**，接入 **Soniox / 阿里云百炼 / 本地离线 Whisper·SenseVoice**；`EchoGuard` 同时登记气泡字幕与实际播出的日语 `voice_line`；中途打断按单句 `chunkId` 精确截断记忆。
4. **零落盘主动看屏、全屏游戏陪玩与四层 `bge-m3` 向量记忆**（[`app/perception/`](./services/core/app/perception/)、[`app/memory/`](./services/core/app/memory/)）：
   - 64 位 `ctypes.WinDLL` 显式句柄签名 GDI 内存差分截屏（**100% `BytesIO` 零磁盘图片落地**）；`Ctrl+Alt+K` 双向随时安静暂退（0% GPU）/ 唤醒；`bge-m3`（1024 维 Ollama）游戏陪玩自动切 `cpu_onnx` 零显存，支持 180s 静默 + 满 12 轮定量防饿死归档及 Tab 4 可视化增删改重算向量。
5. **异步实用工具、`[F8/F9]` 护栏、`Ctrl+Alt+N` 实验笔记抽屉与安全 MCP 扩展坞**（[`app/tools/`](./services/core/app/tools/)、[`app/mcp/`](./services/core/app/mcp/)、[`notebookMain.ts`](./apps/desktop/src/renderer/notebook/notebookMain.ts)、[`mcpPanel.ts`](./apps/desktop/src/renderer/settings/mcpPanel.ts)）：
   - 后台联网查资料（含 302 逐跳 SSRF 防护）、网页/本地文档速读（拦截敏感密钥文件）、目录归档整理（零永久删除，写操作必经顶部 `[F8/F9]` 琥珀金多行预览审批条）。
   - `Ctrl+Alt+N` 独立毛玻璃抽屉提供纯 DOM 防 XSS Markdown 阅读导出、双行问答回溯（含 `⌨️/🎙️/👁️/📑/⚡` 标签）与番茄钟/待办直控；Tab 5 支持 `stdio`（Windows `CREATE_NO_WINDOW` + `taskkill /F /T` 整树清理 + 私有环境变量隔离）/ `http` 标准 JSON-RPC 2.0 MCP 服务管理与 Claude/Cursor `mcpServers` JSON 一键粘贴导入。

---

## 4. 五条绝对红线与 Windows 终端规矩（零妥协）

1. **沟通偏好**：沿用 `TW_GUIDANCE_LEVEL=熟练`，全程清爽**大白话**，先给结论再讲依据；所有本地文件引用必须用正斜杠可点击链接如 `[NEXT.md](file:///e:/Makise%20Kurisu/NEXT.md)`。
2. **Windows PowerShell 5.1 铁律**：严禁用 `&&` 或 `||`，统一用 `; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }`；桌面客户端常驻占用 **`127.0.0.1:18765`**，写联调测试务必绑定随机空闲端口 `127.0.0.1:0` + `TemporaryDirectory`，切勿误杀驾驶员正在运行的红莉栖。
3. **严禁泄露或入库私有密钥与个人数据**：绝不读取打印、覆盖或 `git add` `config/settings.toml`、`config/persona.custom.json`、`services/core/data/*`。每次 `git commit` 前必须跑脚本核验暂存区 0 私密文件、0 密钥字符串。
4. **洁净室版权与零落盘隐私**：严禁从 `MaiBot`（GPLv3）、`eidolon-sc`（AGPLv3）、`Code-Amadeus`（AGPL-3.0）复制任何代码；严禁后台截屏落盘；未经驾驶员明确口头许可严禁擅自 `git commit / push`。

---

## 5. 后续新窗口常见演进方向参考

- **方向 A（一键免环境便携发行包）**：用 `electron-builder` + Python Windows Embeddable Package 将前端 `dist/`、Python 后端与 `Kurisu04` 模型资产打包为普通玩家解压即双击运行的便携版 `.zip / Setup.exe`（免装 Node.js 与 Python）。
- **方向 B（Live2D 多模型 / 新服装工坊）**：将 `assets/model/` 抽象为可切换模型槽位，支持玩家导入更多 Cubism 4/5 角色或服装配置。
- **方向 C（日常体验微调与新 MCP 技能配方）**：根据驾驶员长期桌面陪伴反馈持续打磨细节，或在 Tab 5 内置常用安全只读 MCP 一键模板。
