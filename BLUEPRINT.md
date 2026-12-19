# Kurisu 04 桌面助手 · 分阶段执行蓝图与多模型开发分工手册（BLUEPRINT）

> **权威层级**：L2 执行蓝图（回答“分哪几步做、每步派给哪个模型、允许改哪些文件、拿到什么证据才算过关”）  
> **蓝图档位**：`single-blueprint`（`runtimePersistentBlueprintBudget = 0`，执行期严禁自行增设子蓝图扩张范围）  
> **配套权威文档**：总架构见 [`DESIGN.md`](./DESIGN.md)，当前活动进度与交接唯一事实源见 [`NEXT.md`](./NEXT.md)

---

## 1. 开发期多模型（碳基米统筹 × 氖基米前端 × 氦基米后端）协作分工总原则

为了充分发挥姐妹模型的各自长处、验证**氦基米（Gemini Helium）**的后端工程表现，并**彻底杜绝互相覆盖代码或无验收闯关**，全部开发任务遵循**“碳基米定契约与审门，氖基米与氦基米按目录物理分包并行，最后联调过门”**的流水线：

| 角色与宿主模型 | 定位与分配职责 | 专属写入目录白名单 | 职责红线与禁止越界范围 |
| :--- | :--- | :--- | :--- |
| **碳基米**<br>（`Gemini 4 Carbon` · 项目主管 / 统筹 / 审核 / 验收） | 1. 全局架构守护、跨阶段排期统筹、签发派单指令与范围变更裁定；<br>2. 审核前后端协议契约对齐度、代码质量、单测有效性与三大红线（模型署名、零 MaiBot GPL 复制、零游戏焦点抢夺/零截图落盘）；<br>3. 主持各工单交付复核与阶段验收门（Phase Gate），裁定准予过门或打回返修。 | `DESIGN.md`、`BLUEPRINT.md`、`NEXT.md`<br>（统筹、审查记录与验收签收） | 常规开发期不越俎代庖直接替前后端写业务代码（除非驾驶员明确授权救火）；绝不无运行证据直接放行过门 |
| **氖基米**<br>（`Gemini 4 Neon` · 前端与桌面渲染主力） | 1. Electron 透明无边框置顶窗（`'screen-saver'` 级）、动态像素穿透、不抢游戏键鼠焦点机制；<br>2. WebGL 2 Live2D 渲染循环（4K 贴图、30/60fps 物理 `deltaTime` 归一化、全局视线追踪、摸头/戳鼻子）；<br>3. 三层动画状态机、悬浮气泡字幕、全屏游戏轻量询问条、系统托盘与前端侧联调。 | `apps/desktop/**`<br>（以及 Phase 0 契约共审、`NEXT.md` 本工单交接更新） | 非联调修 Bug 获批阶段，不直接改 `services/core/app/**` 内部算法 |
| **氦基米**<br>（`Gemini Helium` · 后端与算法主力，接替原 DeepSeek 开发工作） | 1. 统一配置 Schema 与本地 WebSocket 协议数据结构定义；<br>2. Python 核心后端（WebSocket 网关、运行时 5 槽位多模型协同路由器、超时与回退控制）；<br>3. 四层长期记忆引擎（SQLite + FTS5/BM25 + 本地 `bge-m3` 向量检索 + 半衰期衰减）；<br>4. 内存差分看屏 + 6 帧时间线拼图 + Win32 全屏游戏/专注监测状态机；<br>5. Fish Audio / GPT-SoVITS 流式合成、音量口型包络计算、气泡降级与 STT 预留桩 + `pytest` 单元测试。 | `services/core/**`、`shared/**`、`config/**`<br>（以及 `assets/model/Kurisu04/**` 资产拉取、`NEXT.md` 本工单交接更新） | 严禁修改 `apps/desktop/**` 下的前端与窗口代码 |

### 并行推进与碳基米验收拓扑图

```mermaid
flowchart LR
    P0["Phase 0: 协议契约与模型资产就位\n(WP-0.1 + WP-0.2 [氦基米] -> 碳基米审契约)"] --> P1A["WP-1.1 [氖基米 Neon]\nElectron 透明穿透置顶窗 + Live2D 30/60fps + 气泡 UI"]
    P0 --> P1B["WP-1.2 [氦基米 Helium]\nPython WS 网关 + 配置加载 + Mock 演出指令台"]
    P1A --> P1C["WP-1.3 [氖基米联调 / 碳基米验收]\nPhase 1 前后端首通联调与桌面实测过门"]
    P1B --> P1C

    P1C --> P2A["WP-2.1 [氦基米 Helium]\n运行时 5 槽位多模型协同路由器 (调 Gemini/DeepSeek API)"]
    P1C --> P2B["WP-2.2 [氦基米 Helium]\n四层长期记忆 + 本地 bge-m3 + FTS5 双路召回 + 半衰期衰减"]
    P1C --> P2C["WP-2.3 [氖基米 Neon]\n快捷键悬浮输入框 + 手动截屏/剪贴板/文件拖拽前端交互"]
    P2A --> P2D["WP-2.4 [氖基米+氦基米联调 / 碳基米验收]\nFirst Playable 首版可玩闭环验收门"]
    P2B --> P2D
    P2C --> P2D

    P2D --> P3A["WP-3.1 [氦基米 Helium]\nFish Audio + GPT-SoVITS 流式适配 + 音量包络 + STT 接口桩"]
    P2D --> P3B["WP-3.2 [氖基米 Neon]\n前端音频流队列播放 + ParamMouthOpenY 口型同步 + 气泡无感降级"]
    P3A --> P4A["WP-4.1 [氦基米 Helium]\n内存差分截屏 + 6帧时间线拼图 + 黑屏反作弊检测"]
    P3B --> P4A
    P4A --> P4B["WP-4.2 [氦基米 + 氖基米 -> 碳基米终验]\n全屏游戏/专注检测 -> 自然询问 -> 陪玩/暂退自动回归闭环"]
```

---

## 2. 跨模型“一键派单模板”与“碳基米验收口令”

### 2.1 给氖基米（Neon）或氦基米（Helium）派开发工单时
当你切换模型（切到 **Gemini 4 Neon** 或 **Gemini Helium**）派活时，只需在 `e:\Makise Kurisu` 工作区发送下面这段话：

```text
请先依次阅读 e:\Makise Kurisu\NEXT.md、DESIGN.md 和 BLUEPRINT.md。
本次任务仅执行工单【填写工单号，如 WP-0.2 或 WP-1.1】：
1. 严格遵守该工单列出的“允许写入路径白名单”与“防坑硬约束”，不要越界修改其他模块或扩张未授权阶段；
2. 完成后运行工单要求的验证步骤，用真实运行输出/测试结果作为证据；
3. 最后按实情更新 NEXT.md 中的该工单状态、交付证据与下一步指针，停下等待驾驶员与碳基米（Carbon）审核验收。
```

### 2.2 切回碳基米（Carbon）执行审核与验收时
当氖基米或氦基米汇报完工后，切回 **Gemini 4 Carbon** 发送：

```text
请读取 NEXT.md 与对应工单要求，以碳基米（项目主管）身份审核并验收工单【填写工单号】：核查写入路径是否越界、契约与红线是否达标、测试/运行证据是否真实充分，并给出准予过门或返修清单及下一单派发建议。
```

---

## 3. 分阶段具体执行工单（Phase 0 ～ Phase 4）

---

### Phase 0：契约锁死、配置模板与模型资产就位（地基阶段）

> **阶段目标**：把 `Kurisu 04` 模型资产规范放入目录，锁死前后端唯一的 WebSocket JSON 协议与 `settings.example.toml`，确保后续氖基米（Neon）和氦基米（Helium）可以完全并行写代码而不会对不上字段；完工后由碳基米（Carbon）核验契约基线。

#### `WP-0.1` 模型资产拉取与校验 + Git 初始化
- **推荐分配**：**氦基米（Gemini Helium）**（5 分钟轻量工单，作为氦基米首秀热身；**氖基米** 亦可）
- **审核验收**：**碳基米（Gemini 4 Carbon）**
- **允许写入路径**：`.gitignore`、`assets/model/Kurisu04/**`、`NEXT.md`
- **具体任务**：
  1. 在 `e:\Makise Kurisu` 初始化 Git 仓库，编写 `.gitignore`（排除 `node_modules/`、`.venv/`、`__pycache__/`、`config/settings.toml` 真实密钥文件、`data/*.db` 本地记忆库与本地权重缓存）。
  2. 从 `https://github.com/Linaqruf/kurisu-04` 获取 `model/Kurisu04/` 完整目录及 `LICENSE.md` 放入 `assets/model/Kurisu04/`，校验 `Kurisu04.model3.json`、`Kurisu04.moc3`、`Kurisu04.physics3.json`、`Kurisu04.4096/texture_00.png`、10 个 `.exp3.json` 和 26 个 `.motion3.json` 齐全，并核对 Live2D Cubism Web Core (`live2dcubismcore.min.js`) 的本地引入方式（可参考原仓库 `docs/index.html`）。
- **过门验收证据**：文件完整性校验脚本输出全部资产存在且无缺失；`LICENSE.md` 署名完好。

#### `WP-0.2` 锁死前后端 WebSocket 协议 Schema 与全局配置模板
- **推荐分配**：**氦基米（Gemini Helium）**
- **审核验收**：**碳基米（Gemini 4 Carbon）**（重点核查 JSON Schema 严谨度与表情/动作枚举 100% 对齐）
- **允许写入路径**：`shared/ws-protocol.schema.json`、`shared/protocol_constants.json`、`config/settings.example.toml`、`NEXT.md`
- **具体任务**：
  1. 将 `DESIGN.md` 第 4 节的前后端事件协议写成严格的 JSON Schema，并将 `Kurisu04.model3.json` 中的 **10 个合法表情名** 与 **26 个合法动作名** 固化到 `shared/protocol_constants.json`（前后端共用这份白名单，防止大模型编造不存在的表情名报错）。
  2. 编写结构清晰的 `config/settings.example.toml`，包含：
     - `[render]`：`fps = 60`（可选 `30 | 60`）、初始缩放与默认站位；
     - `[models.providers]` 与 `[models.slots]`：5 大职能槽位（`fast_gate`、`visual_mind`、`persona_replyer`、`tool_planner`、`memory_archivist`）的模型绑定、温度、硬超时与回退列表；
     - `[embedding]`：默认本地 `bge-m3` 路径/设备模式（`auto | cuda | cpu_onnx`）及备用在线 API；
     - `[tts]`：`mode = "bubble_only" | "fish_audio" | "gpt_sovits"` 及对应接口地址/音色参数、超时自动降级阈值；
     - `[perception]`：定时截屏采样间隔、差分阈值、拼图发送冷却期、隐私窗口黑名单、全屏游戏/专注程序识别规则与快捷键（如 `F8` 陪玩 / `F9` 暂退）。
- **过门验收证据**：JSON Schema 格式合法校验通过，`protocol_constants.json` 与 `Kurisu04.model3.json` 实际文件名 100% 精确对齐。

---

### Phase 1：Electron 高帧率透明桌宠壳子 + Python 通信底座（并行阶段）

> **阶段目标**：**WP-1.1（氖基米 Neon）与 WP-1.2（氦基米 Helium）可同时并行推进！** 先不接大模型，在桌面上跑起透明置顶、不挡操作、能切 30/60fps、会看鼠标、能弹不抢焦点气泡字幕的牧濑红莉栖。

#### `WP-1.1` Electron 透明穿透窗口 + Live2D 30/60fps 渲染 + 不抢焦点气泡 UI
- **推荐分配**：**氖基米（Gemini 4 Neon）**（核心前端与图形渲染攻坚）
- **允许写入路径**：`apps/desktop/**`
- **具体任务与防坑硬约束**：
  1. **窗口与焦点控制**：无边框透明 Electron 窗口，置顶级别设为 `setAlwaysOnTop(true, 'screen-saver')`（确保可浮于无边框全屏游戏之上）；主桌宠窗默认**不抢夺外部应用键盘焦点**。
  2. **像素级动态穿透 + 全局鼠标视线**：在主进程定时采集系统全局鼠标坐标（`screen.getCursorScreenPoint()`）推送给渲染进程驱动角色眼球与头部轻微跟随；渲染进程根据鼠标所在画布像素 Alpha 值（或角色包围盒+Alpha 采样）节流切换 `setIgnoreMouseEvents(true, { forward: true })` 与 `false`，做到点人物能摸头/拖拽、点透明空白直穿下层软件。
  3. **30 / 60 fps 热切换与物理归一化（必防鬼畜坑）**：渲染循环支持 30fps / 60fps 实时切换，但调用 Live2D `physics.evaluate` 时**必须按真实帧间隔 `deltaTime` 推进**（或固定 30Hz 物理步进累加器 + 渲染插值），严禁在 60fps 下把物理速度跑快一倍。
  4. **三层动画机与基础互动**：分离底层（呼吸 `Breathe` + 自动眨眼 + 物理）、表情层（10 种 `.exp3.json`）与动作层（26 种 `.motion3.json`，严格读取 `FadeInTime / FadeOutTime` 平滑过渡）；实现摸头、戳鼻子与滚轮缩放。
  5. **悬浮气泡字幕 + 轻量确认条 + 托盘菜单**：角色头顶/侧上方自适应悬浮气泡（支持流式打字机显示与停留消隐，以及带 `[F8] 是 / [F9] 否` 提示的轻量确认条）；系统托盘支持切换 `30/60 FPS`、锁定位置（全穿透防误触）、静音/纯气泡模式、退出。
- **过门验收证据**：前端单独启动（内置本地 Mock 按钮/快捷键）即可在 Windows 桌面流畅显示红莉栖，切换 30/60fps 头发物理速度一致无抖动，点人物外空白区可正常操作背后浏览器/编辑器。

#### `WP-1.2` Python 本地 WebSocket 核心网关 + 配置热加载 + CLI 调试发令台
- **推荐分配**：**氦基米（Gemini Helium）**（与 `WP-1.1` 并行）
- **审核验收**：**碳基米（Gemini 4 Carbon）**
- **允许写入路径**：`services/core/**`
- **具体任务**：
  1. 使用 Python（`FastAPI` + `uvicorn` / `websockets` + `pydantic`）搭建 `ws://127.0.0.1:18765/ws` 本地服务，严格按 `shared/ws-protocol.schema.json` 做消息双向校验。
  2. 实现 `settings.toml` 配置读取、默认值合并与运行期安全热更新（切换 FPS、切换 TTS 模式、开关主动看屏）。
  3. 编写一个轻量命令行调试脚本 `services/core/scripts/mock_director.py`：可在终端一键向前端发送“测试气泡台词 + 指定表情/动作”、“模拟弹出全屏游戏陪同询问”与“切换 30/60fps”指令，方便前后端独立联调。
- **过门验收证据**：`pytest` 通过协议序列化与配置校验单测；运行 `mock_director.py` 能正常发出标准 WS 帧并接收回执。

#### `WP-1.3` Phase 1 前后端首通联调与子进程托管
- **推荐分配**：**氖基米（Gemini 4 Neon）** 主导联调（若发现后端协议偏差则反馈由 **氦基米** 修 `services/core`）
- **阶段门审核与验收**：**碳基米（Gemini 4 Carbon）** + 驾驶员桌面真机确认
- **允许写入路径**：`apps/desktop/**`、`NEXT.md`
- **具体任务**：Electron 启动时自动拉起（或连接已运行的）Python 本地核心服务，退出时优雅关闭子进程；用 `mock_director.py` 走通全套表情切换、动作打断淡入淡出、气泡显示与确认按键回传。
- **阶段 1 真实桌面验收门（碳基米审核 + 停步请驾驶员确认）**：桌面实机跑通、无焦点抢夺、无穿透卡死后再进入 Phase 2。

---

### Phase 2：运行时 5 槽位协同大脑 + 本地 `bge-m3` 四层记忆 + 被动感知（First Playable 闭环）

> **阶段目标**：接入真正的智慧与长期记忆！完成后即便不开语音，也已经是一个能流畅对话、记得住你的习惯、能看你手动截屏/剪贴板、且神态动作鲜活的完整桌面助手（达成 `First Playable` 首版合同）。

#### `WP-2.1` 运行时 5 槽位多模型协同路由器（对接 Gemini + DeepSeek-V3 在线 API 快慢双轨）
- **推荐分配**：**氦基米（Gemini Helium）**
- **审核验收**：**碳基米（Gemini 4 Carbon）**
- **允许写入路径**：`services/core/app/router/**`、`services/core/app/prompts/**`、`services/core/tests/**`
- **具体任务**：
  1. 实现统一多供应商客户端（原生支持 OpenAI 兼容接口供 **DeepSeek** 使用，以及 Google **Gemini** 接口），支持流式输出、硬超时取消（防上游卡死）与按序回退链。
  2. 实现 `DESIGN.md` 第 2.2 节的三条实时通道分流：
     - **纯文本快聊** → 直达 `Slot C (Persona Replyer)` 流式生成，实时解析文本中的 `[exp:xxx][motion:yyy]` 标签（对照 `protocol_constants.json` 清洗非法标签），按句推送 `assistant.perform`（默认 `mode="bubble_only"`）。
     - **带图请求** → 路由至 `Slot B (Visual Mind - Gemini)`。
     - **工具请求** → 唤醒 `Slot D (Tool Planner)` 执行工具，超长返回自动过 `Slot A (Fast Condenser)` 浓缩至 500 字内，再交 `Slot C` 用红莉栖口吻表达。
  3. 编写克制、高还原的牧濑红莉栖 / Amadeus 系统提示词（严禁冗长八股 AI 腔，桌面气泡单次回复默认精炼口语化）。
- **过门验收证据**：单元测试覆盖标签解析、非法动作名兜底、超时自动切备选模型，以及快聊通道单跳直出延迟统计。

#### `WP-2.2` 四层长期记忆引擎 + 本地 `bge-m3` + 双路召回 + 半衰期衰减
- **推荐分配**：**氦基米（Gemini Helium）**
- **审核验收**：**碳基米（Gemini 4 Carbon）**（重点审查代码洁净度，严查零 MaiBot GPL 代码搬运）
- **允许写入路径**：`services/core/app/memory/**`、`services/core/tests/**`
- **具体任务与防坑硬约束**：
  1. **独立实现（严禁复制 MaiBot GPL 代码）**：基于 SQLite（含 FTS5 全文索引）+ 轻量本地向量存储（如 `sqlite-vec` 或 `numpy` 内存映射索引，个人桌面几万条记忆毫秒级检索且零繁重依赖），建好 `episodes`（情景）、`facts`（事实，带语义去重）、`profile`（用户画像，带证据引用）三张持久表与内存短期会话缓冲。
  2. **本地 `bge-m3` Embedding 适配器**：封装 `EmbeddingAdapter`，优先加载本地 `bge-m3`（支持配置 `cuda` 或 `cpu_onnx` 零显存模式，强制锁定校验 `dimension = 1024` 并内置 LRU 查询缓存；同时保留在线 Embedding API 备用实现）。
  3. **双路融合召回 + 惰性半衰期衰减**：每次对话前用 `bge-m3` 向量相似度 + SQLite FTS5 BM25 分数加权召回 Top-K 相关记忆与核心画像；实现基于墙钟时间的纯函数半衰期保留度公式（命中或被强调触发 `REINFORCE`，低于冻结阈值自动静默）。
  4. **异步后台归档（`Slot E: Memory Archivist`）**：监听会话空闲事件（如停止聊天 3 分钟），在后台协程把短期缓冲提炼入库，**绝不阻塞实时聊天响应**。
- **过门验收证据**：`pytest` 验证事实去重、双路召回命中专有名词、墙钟推进后的半衰期冻结与强化恢复、以及切换不同维度模型时的防错拦截。

#### `WP-2.3` 被动感知前端交互（悬浮输入框 + 手动截屏问答 + 剪贴板/拖放）
- **推荐分配**：**氖基米（Gemini 4 Neon）**（可与 `WP-2.1 / 2.2` 并行）
- **允许写入路径**：`apps/desktop/**`
- **具体任务**：
  1. 全局快捷键（如 `Alt + Space`）唤出/收起角色旁的极简半透明输入框（仅在输入框激活时接收键盘焦点，发送或按 `Esc` 后立即归还焦点）。
  2. 支持在输入框一键“附带当前剪贴板文本/图片”、“框选/全屏截图提问（发给 Gemini `Visual Mind`）”，以及直接把本地文档/代码文件拖到红莉栖身上触发摘要问答。
  3. 在角色头顶实现 `thinking` 微状态提示（角色切 `thinking` 表情 + 轻量呼吸点），收到流式文本后无缝转为气泡字幕。
- **过门验收证据（衔接 `WP-2.4` 首版闭环验收门，由氖基米与氦基米联调、碳基米全面审核）**：连续多轮文字与截屏问答流畅、表情动作随语境自然切换，重启程序后红莉栖依然记得上一轮告诉她的个人偏好与项目代号（**经碳基米审核与驾驶员真机试用确认，达成 `First Playable` 首版验收门**）。

---

### Phase 3：Fish Audio + GPT-SoVITS 双语音口型同步、无感气泡降级与 STT 预留

> **阶段目标**：让红莉栖开口说话并对上嘴型，同时保证**任何时候关掉语音或本地 TTS 没开，都能 0 报错退回纯气泡字幕**。

#### `WP-3.1` Fish Audio & GPT-SoVITS 流式适配器 + 音量包络提取 + STT 预留桩
- **推荐分配**：**氦基米（Gemini Helium）**
- **审核验收**：**碳基米（Gemini 4 Carbon）**
- **允许写入路径**：`services/core/app/tts/**`、`services/core/app/stt/**`、`services/core/tests/**`
- **具体任务**：
  1. 定义统一 `TTSProvider` 接口，实现三个引擎：
     - `FishAudioProvider`（对接 Fish Audio 在线流式 TTS API）；
     - `GPTSoVITSProvider`（对接本地/局域网 GPT-SoVITS `api_v2.py` 接口，支持按角色当前 `expression` 映射对应情绪参考音频，若未配多情绪则用默认参考音频）；
     - `BubbleFallbackProvider`（纯字幕静默引擎）。
  2. **按标点流式分句合成 + 自动降级熔断**：`Slot C / B` 流式吐出第一句标点即刻送入 TTS 队列，避免等整段生成完才发声；若 Fish Audio / GPT-SoVITS 连接拒绝或首包超时（如 > 4 秒），**当场平滑降级为 `mode="bubble_only"` 下发文字气泡**，绝不让角色哑巴卡死。
  3. 在后端预计算 30Hz/60Hz 归一化的音频 RMS 音量包络数组（或由前端 WebAudio `AnalyserNode` 实时提取），随语音帧下发。
  4. **STT 预留接口桩**：在 `services/core/app/stt/base.py` 中完整定义 `STTProvider` 抽象基类（`start_listening`、`stop_listening`、`on_wake_word`、`on_transcript`）及事件总线挂接点，默认设为 `DisabledSTTProvider`，供日后无缝接入语音唤醒。
- **过门验收证据**：单测模拟 GPT-SoVITS 未启动/超时场景，验证 100% 自动无损降级为 `bubble_only` 消息且不抛未捕获异常。

#### `WP-3.2` 前端流式语音队列播放 + `ParamMouthOpenY` 实时口型同步
- **推荐分配**：**氖基米（Gemini 4 Neon）**
- **允许写入路径**：`apps/desktop/**`
- **具体任务**：
  1. 使用 WebAudio API 按序无缝播放后端推来的分句音频流（同时在上方显示同步气泡字幕，可配置有声时是否隐藏气泡）；支持新对话打断时立即清空未播完的旧音频队列。
  2. 实时读取 `AnalyserNode` 频谱/音量（或后端包络）平滑映射至 Live2D 的 `ParamMouthOpenY`（加指数平滑滤波避免嘴唇高频抽动，音频结束强制归零闭嘴）。
  3. 托盘菜单新增语音模式一键热切：`纯气泡字幕（0 显存）` / `Fish Audio（在线）` / `GPT-SoVITS（本地独显）`。
- **过门验收证据**：实测三种模式热切换：有语音时嘴型随语速停顿自然开合、说完准确闭嘴；故意关掉本地 GPT-SoVITS 服务发消息，自动秒切纯气泡字幕继续对话。

---

### Phase 4：后台定时截屏主动感知 + 全屏游戏“自然询问陪玩 / 暂退”闭环

> **阶段目标**：补齐最具沉浸感的“主动看屏陪伴”与“一起打游戏 / 专心免打扰”智能切换。

#### `WP-4.1` 内存差分截屏 + 6 帧时间线拼图 + 反作弊黑屏过滤 + 防打扰冷却
- **推荐分配**：**氦基米（Gemini Helium）**
- **审核验收**：**碳基米（Gemini 4 Carbon）**（重点审查内存 `BytesIO` 零截图落盘隐私红线）
- **允许写入路径**：`services/core/app/perception/**`、`services/core/app/tools/**`、`services/core/tests/**`
- **具体任务**：
  1. 独立实现内存截屏管线（全程 `BytesIO` 不写磁盘）：按配置周期抓取主屏 → 检测是否为纯黑/纯白受保护帧（反作弊拦截兜底）→ `320 × 180` 缩略图灰度差分比对过滤光标/时钟噪点 → 维护最多 6 帧有界时间线并拼成带 `#序号 + 时间戳` 的双列网格图。
  2. **三级防烧钱与防烦人护栏**：
     - 命中隐私窗口黑名单（密码管理器、银行等）直接跳过不截屏；
     - 变化帧累计达标且过冷却期后，先经轻量意愿判断或直接由 `Slot B (Gemini Flash)` 判断“当前画面是否值得自然搭一句话”（无聊切屏可返回 `[SILENT]` 不打扰）；
     - 实装连续 2 次主动搭话未获用户回应即自动静默 20 分钟机制，且主动看屏碎碎念只进短期缓冲，不污染长期记忆库。
  3. 顺手补齐轻量实用工具集（番茄钟/定时提醒到期主动触发 `alert` 表情 + `notice` 动作、待办事项读写）。
- **过门验收证据**：单测验证静止桌面差分比例趋近 0 不触发请求、纯黑帧被准确识别拦截、6 帧拼图尺寸与时间戳标注正确、连续未回应自动进入静默期。

#### `WP-4.2` 全屏游戏 / 专注任务检测 → 自然询问 → 陪玩 / 安静暂退状态机联调
- **推荐分配**：**氦基米（Gemini Helium）**（后端 Win32 检测与状态机）+ **氖基米（Gemini 4 Neon）**（前端不抢焦点快捷确认与陪玩站位/休眠切换）
- **终验门审核**：**碳基米（Gemini 4 Carbon）** + 驾驶员真机验收
- **允许写入路径**：`services/core/app/perception/**`、`apps/desktop/**`、`NEXT.md`
- **具体任务**：
  1. **后端监测（氦基米 Helium）**：通过 Win32 API 监测前台窗口尺寸与进程路径（覆盖无边框全屏游戏及自定义专注应用名单，带 3~5 秒防抖防 `Alt+Tab` 误触）。首次进入时调用 `Slot C` 生成贴合该程序名的自然口吻询问，下发 `assistant.confirm_prompt`。
  2. **前端无感确认与双态切换（氖基米 Neon + 氦基米 Helium）**：
     - 弹出不抢焦点询问气泡，注册临时全局快捷键（如 `F8` 选是 / `F9` 选否，选完即刻注销释放快捷键避免占用游戏键位！也可鼠标轻点后立即归还窗口焦点）。
     - **选「是（陪玩模式）」**：前端自动把红莉栖移至预设边缘安全角落并切入防误触穿透态；后端切入“游戏陪玩看屏提示词”（Gemini 识别战况/剧情给出简短同伴反应），同时若 `bge-m3` 在跑 GPU 可按策略切 CPU 模式、可选提示或自动切轻量语音以让出显存。
     - **选「否（安静暂退模式）」**：红莉栖礼貌应答后窗口淡出隐藏，**完全停止 WebGL 渲染循环与后台截屏**（0 GPU 占用）；后台仅保留进程存活轮询——一旦检测到该游戏/专注程序退出，或用户按下全局唤出快捷键/点托盘，立即恢复窗口并自然打招呼衔接。
- **阶段 4 终验门（完整系统真机验收）**：打开一款无边框全屏游戏（或模拟全屏专注程序），实测：① 不抢游戏焦点自然询问；② 按快捷键选“是”能正常浮于游戏上方一起看屏吐槽；③ 选“否”彻底隐藏停渲染，关掉游戏后自动回到桌面打招呼。
