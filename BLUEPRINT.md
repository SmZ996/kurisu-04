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
- **阶段 4 终验门（完整系统真机验收）**：打开一款无边框全屏游戏（或模拟全屏专注程序），实测：① 不抢游戏焦点自然询问；② 按快捷键选“是”能正常浮于游戏上方一起看屏吐槽；③ 选“否”彻底隐藏停渲染，关掉游戏后自动回到桌面打招呼。（**已于 `v1.0.0` 全票通过并封板归档**）

---

## 3. `v2.0` 扩展阶段执行清单与工单边界（Phase 5 ~ Phase 7）

> **版本基线与洁净室红线**：基于 `v1.0.0`（Tag `v1.0.0`）演进；对标参考 `Shiny Colors` 与 `Code-Amadeus` 时**严禁复制任何 GPL/AGPL 源码或提示词**；轻量安全 MCP 外部工具扩展坞纳入 `Phase 7`，重型外部编程 CLI 源码改写明确不纳入 `v2.0`。

### Phase 5：外放抗干扰全双工听觉与开口打断系统（STT）

> **阶段目标**：在音箱外放场景下实现“红莉栖外放说话不自激、玩家一开口她立刻停嘴倾听（且咳嗽/敲键盘不误断）”，同时支持按键说话（PTT）与自动识别双模式，接入阿里云百炼、Soniox 与本地离线识别接口。

#### `WP-5.1` 后端 `/ws/audio` 实时听觉网关 + 百炼/Soniox/本地三引擎 + `TurnTaking & turn_epoch` 打断状态机
- **推荐分配**：**氦基米（Gemini Helium）**（可与氖基米 `WP-5.2` **完全并行**）
- **审核验收**：**碳基米（Gemini 4 Carbon）**
- **允许写入路径**：`services/core/app/stt/**`、`services/core/app/router/**`、`services/core/app/tts/**`、`services/core/app/config.py`、`services/core/app/settings_manager.py`、`services/core/app/server.py`、`config/settings.example.toml`、`services/core/pyproject.toml`（仅在确需轻量纯 Python/预编译依赖如 `websockets` 时修改，严禁引入 `PyAudio` 等重编译 C++ 音频包）、`services/core/tests/**`、`NEXT.md`
- **具体任务**：
  1. **三引擎可插拔 `STTProvider` 实装（`services/core/app/stt/`）**：
     - `BailianRealtimeSTTProvider`：对接阿里云百炼 DashScope 实时语音识别 WebSocket（`16kHz s16le mono PCM`，`100ms` 分包，`vad_model="near_meeting_16k"` 近讲抗噪过滤咳嗽，`language_hints=["zh", "ja"]`，空闲 1s 发送静音包防 23s 超时断连，内置牧濑红莉栖/克里斯蒂娜/Amadeus 热词表，支持 `region="auto"` 先北京后新加坡自动探活并缓存地域）；
     - `SonioxRealtimeSTTProvider`：对接 Soniox WebSocket 流式逐词识别与端点判定，支持独立 `proxy_url` 与中日英混合上下文提示；
     - `LocalOfflineSTTProvider`：标准本地离线识别适配器，默认按段（PTT 松手或本地静默切段后内存封装 WAV）请求本机离线服务 `POST {base_url}{endpoint}`（兼容 OpenAI `/v1/audio/transcriptions` 表单协议，可无缝对接本地 `SenseVoiceSmall` / `Faster-Whisper` 推理端）。
  2. **`/ws/audio` 双向音频控制网关 + 外放语义回声守卫（Semantic Echo Guard）**：
     - 接收二进制 `16kHz PCM` 帧与 JSON 控制帧（`audio.session_start` / `audio.ptt_end` / `audio.session_stop` / `audio.playback_state`）；
     - 当 `playback_state.playing == true` 时，对收到的转写片段与红莉栖当前及最近 4 秒内播报的台词（日文原声与中文字幕）做归一化字符/音节重合比对，过滤极端外放残余回声。
  3. **`TurnTaking` 补充/打断状态机与 `turn_epoch` 代数戳止损**：
     - 维护全局递增整数 `turn_epoch`：每次打断或新发起 `user.chat`（当红莉栖正在说话时打字发送同样立即打断！）即 `turn_epoch += 1`，立即取消在途 LLM 生成流与 Fish Audio / GPT-SoVITS 合成队列，向 `/ws/audio` 下发 `stt.interrupt(turn_epoch, action="abort")`；
     - 区分**「未开口前补充」**（`spoken_utterance_ids` 为空时用户继续说话，丢弃未出声草稿并将新话拼入同轮重答）与**「已开口后打断」**（仅将前端上报已实际开播的 `spoken_utterance_ids` 对应文本截断记入 `ShortTermBuffer` 短期记忆，绝不把未念出的后半段写入记忆！）。
  4. **配置持久化与探活接口**：新增 `GET / POST /api/settings/stt`（密钥脱敏返回 `api_key_configured`、热重载当前引擎）与 `POST /api/settings/stt/test`（百炼自动探活地域并返回延迟、Soniox/本地接口握手校验）；全屏陪玩 `companion_game` 下支持按 `pause_in_companion_game` 自动暂停 `auto` 常驻收音（保留 `ptt` 按键说话）。
- **过门验收证据**：单测覆盖百炼/Soniox/本地离线 Mock 流式转写、北京/新加坡地域自动回退探测、外放台词语义回声拦截、未出声补充 vs 已出声打断记忆精准截断、`turn_epoch` 递增后在途 TTS 旧任务零漏发。

#### `WP-5.2` 前端 Electron `Chromium AEC3` 拾音管线 + 双模交互（自动/PTT）+ `turn_epoch` 瞬时停嘴 + Tab 3 设置面板
- **推荐分配**：**氖基米（Gemini 4 Neon）**（可与氦基米 `WP-5.1` **完全并行**）
- **审核验收**：**碳基米（Gemini 4 Carbon）**
- **允许写入路径**：`apps/desktop/**`、`NEXT.md`（**严禁改动 `win32MouseBridge.ts` 核心点击/拖拽逻辑与 `mainWindow` 的 `focusable: false`**）
- **具体任务**：
  1. **同进程 `Chromium AEC3` 麦克风采集与 `16kHz PCM` 流（`src/renderer/audio/`）**：
     - 仅在玩家开启 STT（`auto` 常驻或 `ptt` 按下期间）才调用 `getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } })`（默认关闭时零麦克风权限/占用）；支持指定麦克风 `deviceId` 与拔出自动回退默认麦；
     - 使用 WebAudio `AudioWorklet`（及兼容性回退）重采样为 `16000 Hz, 16-bit little-endian mono PCM`，每 `100ms (3200 bytes)` 经 `ws://127.0.0.1:18765/ws/audio` 发送二进制帧。
  2. **双段式瞬时打断与已播台词精确回执（`voicePlayer.ts` & `renderer/main.ts`）**：
     - `StreamingVoicePlayer` 在每句语音真正开播和播完时通过 `/ws/audio` 同步 `audio.playback_state`（含 `playing`、`active_utterance_id`、`spoken_utterance_ids`）；
     - 支持 `setDucking(active)` 音量软闪避（本地 AEC 后检测到近讲人声持续 >180ms 或收到后端 `duck` 时平滑压低至 `0.22`，收到 `restore` 或静默超时无字词时平滑恢复 `1.0`）；收到 `stt.interrupt(action="abort")` 或按下 PTT 键瞬间执行 `voicePlayer.interrupt()` 清空 WebAudio 缓冲与待播队列，并记录最新 `turnEpoch`。
  3. **按键说话（PTT）与不抢焦点听写微标**：
     - 支持可配置全局 PTT 快捷键（如默认 `Alt+V` 切换/长按，及 `inputWindow` 内按住说话麦克风按钮）；
     - 主窗人物旁/气泡下方新增极简不抢焦点听觉胶囊微标（显示 `倾听中…` 及实时流式识别字词预览，空闲自动隐去）。
  4. **激活设置中心 Tab 3「语音与听觉」下半区 STT 面板 + 托盘快捷菜单**：
     - 支持 STT 总开关、`按键说话 (PTT) / 自动识别 (外放抗干扰)` 模式切换、麦克风设备下拉选择、PTT 快捷键设置、游戏陪玩自动暂停常驻听写开关，以及 **阿里云百炼 / Soniox / 本地离线接口** 三套参数卡片与「测试语音识别连通性」按钮；托盘同步新增「语音听写：关闭 / 按键说话 / 自动识别」快捷菜单。
- **过门验收证据**：`npm run typecheck` 0 错、`npm run build`、`vitest` 单测（覆盖 `16kHz s16le` 编码分包、`turn_epoch` 打断与 `spoken_utterance_ids` 追踪、软闪避音量恢复、Tab 3 STT 表单读写）、`npm run smoke` 全绿。

#### `WP-5.3` Phase 5 全双工外放抗干扰联调与桌面真机验收门
- **推荐分配**：**碳基米（Gemini 4 Carbon）**（联调审核）+ **驾驶员外放真机终验**
- **验收标准**：音箱外放状态下，红莉栖持续说长句日语时不自我触发；驾驶员中途正常开口说话，红莉栖在半秒内干净停嘴倾听并回答新问题，且打开 Tab 4/短期记忆核查被打断那句话只记录了已说出口的前半段；按键说话与自动识别切换无误。

---

### Phase 6：异步实用助理内核 + 联网/文档速读（①）+ 本地文件/剪贴板/系统小助手（②）

#### `WP-6.1` 后端异步任务执行器（`BackgroundTaskRunner`）+ 联网搜索/网页文档速读 + 剪贴板/受控文件与系统工具集
- **推荐分配**：**氦基米（Gemini Helium）**
- **审核验收**：**碳基米（Gemini 4 Carbon）**（重点审查路径越界防护与写操作 100% 必经 `[F8/F9]` 确认门）
- **允许写入路径**：`services/core/app/tools/**`、`services/core/app/router/**`、`services/core/app/storage/**`（或 `app/notebook/**` 持久化产物存储）、`services/core/app/config.py`、`services/core/app/settings_manager.py`、`services/core/app/server.py`、`config/settings.example.toml`、`services/core/tests/**`、`NEXT.md`
- **具体任务**：
  1. **前台陪聊与后台办事解耦**：新增 `BackgroundTaskRunner`，耗时工具（联网多源检索、长文档速读、目录归档整理）转为后台异步任务并持久化保存 `Artifact`（标题、Markdown 正文、来源路径/URL、时间戳）；红莉栖先简短口头接单，后台跑完后主动播报核心结论（执行期间前台 `user.chat` / 语音闲聊完全不阻塞）。
  2. **实用工具包 ①（联网查资料与网页/本地文档速读）**：支持联网关键词搜索（免 Key DuckDuckGo/Bing HTML 轻量检索兜底 + 可选 Tavily / 博查 API Key）、指定 URL 网页正文抓取清洗、本地文档（`PDF / Markdown / TXT / JSON / Log`）分页提取并经 `Slot A` 浓缩要点。
  3. **实用工具包 ②（剪贴板/文件整理与系统状态小助手）**：读取剪贴板文本做翻译/润色/总结、查询本机 CPU/内存/磁盘/显卡状态、扫描指定文件夹生成分类归档方案、在工作笔记目录生成 Markdown 文件。
  4. **写操作 `[F8/F9]` 无焦点审批护栏**：只读工具直接执行；凡涉及写入文件、移动/重命名归档文件或运行受限只读诊断命令，必须生成动作预览摘要并通过 `assistant.confirm_prompt` 等待用户 `[F8] 批准执行 / [F9] 驳回`（严禁任何 `rm / del` 永久删除操作，仅允许移动至归档子目录）。

#### `WP-6.2` 前端多行工具审批预览适配 + 后台任务轻提示角标 + 工具安全设置项
- **推荐分配**：**氖基米（Gemini 4 Neon）**（可与 `WP-6.1` 并行）→ **碳基米 + 驾驶员验收**
- **允许写入路径**：`apps/desktop/**`、`NEXT.md`
- **具体任务**：扩展 `ConfirmBar` 优雅展示工具操作多行预览摘要（不抢焦点、不溢出屏幕）；在气泡旁增加轻量后台任务运行态微标（如 `资料检索中…`）；在设置中心补充联网搜索引擎配置与允许写入的默认笔记输出目录设置。

---

### Phase 7：「Amadeus 实验笔记与对话历史」轻量毛玻璃抽屉（③）+ 轻量安全 MCP 外部工具扩展坞（④）

#### `WP-7.1` 后端 `/api/notebook/*` 实验笔记/对话回溯/待办聚合 API + 标准 JSON-RPC `stdio`/`http` 安全 MCP 客户端扩展坞
- **推荐分配**：**氦基米（Gemini Helium）**（可与 `WP-7.2` 并行）
- **允许写入路径**：`services/core/app/**`、`config/settings.example.toml`、`services/core/tests/**`
- **具体任务**：
  1. **实验笔记与历史聚合 REST**：提供 `/api/notebook/artifacts*`（查询、全文检索、编辑、删除与本地 `.md` 安全导出）、`/api/notebook/history*`（近期文字/语音/看屏/后台任务对话流水查询，标注 `interrupted` 中途打断）、`/api/notebook/tasks` 与 `/api/notebook/todos/mutate` & `/api/notebook/pomodoro/mutate`。
  2. **零新增依赖标准 MCP 客户端扩展坞（`services/core/app/mcp/`）**：实现 JSON-RPC 2.0 `initialize -> notifications/initialized -> tools/list -> tools/call`，支持 `stdio`（Windows `CREATE_NO_WINDOW` 零黑窗、`shutil.which` 兼容 `npx/uvx.cmd`、隔离宿主密钥环境变量、退出清理子进程）与 `http`（Streamable HTTP POST + 可选 `headers` 与 `Mcp-Session-Id`）；工具按 `mcp__<server_id>__<tool_name>` 动态挂载至 `Slot D` 并联动意图唤醒；支持单服务 `require_confirm` 分级（`false` 只读直通，`true` 默认走 `BackgroundTaskRunner` + `[F8/F9]` `ToolApprovalGate` 审批并存入 `NotebookStore`）；提供 `/api/settings/mcp` 与 `/api/settings/mcp/probe`（敏感 `env`/`headers` 脱敏回显）。

#### `WP-7.2` 前端「Amadeus 实验笔记」独立毛玻璃抽屉子窗 + Tab 5 MCP 扩展坞可视化管理面板（含一键导入 `mcpServers` JSON）
- **推荐分配**：**氖基米（Gemini 4 Neon）**（可与 `WP-7.1` 并行）→ **碳基米 + 驾驶员 `v2.0` 终验**
- **允许写入路径**：`apps/desktop/**`
- **具体任务**：
  1. **独立毛玻璃侧边抽屉 `notebookWindow`**：快捷键 `Ctrl+Alt+N` / 托盘「Amadeus 实验笔记与历史…」/ 点击气泡新产物角标打开（主窗严保 `focusable: false`，子窗接入 `scrubFramelessWindowGdi` 零白条清零），实现 **① 实验笔记页（纯 DOM 防 XSS Markdown 渲染 + 一键复制 + 编辑 + 导出 `.md`）**、**② 近期对话回溯页（含来源芯片与 `⚡ 中途打断` 标记）**、**③ 日程与任务看板（后台任务 + 番茄钟启停 + 待办勾选增删）**。
  2. **设置中心 Tab 5「MCP 外部工具扩展坞」分区**：支持 MCP 总开关、增删改 `stdio` / `http` MCP 服务卡片、单服务启用开关与 `调用前需 [F8/F9] 审批` 开关、**一键粘贴标准 `mcpServers` JSON 解析导入**，以及「测试连接 / 刷新工具列表」实时展示已挂载工具芯片。

---

### Phase 8：全栈三语国际化（`zh-CN / en / ja` + 恒定牧濑红莉栖日语原声 + 国际开源三语门面）

#### `WP-8.1` 后端三语大脑、母语级中/英/日人设库、恒定日语原声三语字幕管线、工具意图与跨语种防回声加固
- **推荐分配**：**氦基米（Gemini Helium）**（与 `WP-8.2` 严格物理隔离并行）
- **审核验收**：**碳基米（Gemini 4 Carbon）**
- **允许写入路径**：`services/core/**`、`config/settings.example.toml`、`config/persona.default.json`（**严禁改动 `apps/desktop/**`、`README*.md`、`shared/ws-protocol.schema.json` 或私有 `config/settings.toml` / `config/persona.custom.json`**）
- **锁定契约与具体任务**：
  1. **全局语言配置与 `/api/settings/locale` 端点**：
     - `config/settings.example.toml` 新增 `[app]` 节 `locale = "auto"`（允许值：`"auto" | "zh-CN" | "en" | "ja"`）；`config.py` 提供 `get_locale_preference()` 与 `resolve_active_locale()`（`"auto"` 检测系统语言：`zh* -> "zh-CN"`、`ja* -> "ja"`、其余 `-> "en"`）；`/health` 新增只读 `"locale"` 字段。
     - 新增 `GET /api/settings/locale` 与 `POST /api/settings/locale`（请求体 `{ "preference": "auto" | "zh-CN" | "en" | "ja", "sync_builtin_persona": true }`，兼容 `"locale"` 别名键），均返回固定契约：`{ "ok": true, "preference": "...", "locale": "zh-CN" | "en" | "ja", "active_preset_id": "..." }`；切换语言时**绝不改动 `[tts].voice_language`**（默认始终保持 `"ja"`）。
  2. **6 套母语级官方人设预设与智能联动（`config/persona.default.json` + `persona_store.py`）**：
     - `PersonaPreset` 新增可选字段 `locale: str = "zh-CN"`；在 `config/persona.default.json` 中内置 6 套母语级官方精调预设（拒绝生硬机翻，还原各语区《命运石之门》地道口吻）：
       - `zh-CN`：`kurisu_amadeus_default`、`kurisu_midnight_lab`（保留现有精调文本）
       - `en`：`kurisu_amadeus_en`（*Makise Kurisu · Amadeus (Official)*，地道英文毒舌学者 + `@channel` / *Assistant / Christina / Dr Pepper* 语感，气泡 `15~45 words`）、`kurisu_midnight_lab_en`（*Makise Kurisu · Midnight Lab*）
       - `ja`：`kurisu_amadeus_ja`（*牧瀬紅莉栖・Amadeus（公式）*，原作女性研究者口吻「〜わ」「〜でしょ」「〜じゃない」「ちょっと、助手って呼ばないでよ！」，气泡 `40~130 文字`）、`kurisu_midnight_lab_ja`（*牧瀬紅莉栖・深夜のラボ*）
     - 当 `POST /api/settings/locale` 且 `sync_builtin_persona=True`（或首次按系统语言自动激活且用户尚未在 `persona.custom.json` 中选定自建 `builtin=False` 预设）时，自动将当前官方预设无感切换为目标语言的同系预设（`amadeus <-> amadeus_{en,ja}`，`midnight_lab <-> midnight_lab_{en,ja}`）。
  3. **恒定日语原声 + 三语自适应字幕流式管线（`persona_store.py` + `kurisu.py` + `orchestrator.py`）**：
     - 当 `voice_language == "ja"` 时按当前 `locale` 三路自适应：
       - `zh-CN`：挂载 `JAPANESE_VOICE_DUAL_TRACK_BLOCK`（`[ja:日语原声]中文字幕`）；
       - `en`：挂载 `JAPANESE_VOICE_ENGLISH_SUB_BLOCK`（`[ja:Authentic Japanese spoken line]Natural English bubble subtitle`；若模型漏写 `[ja:...]`，`_is_valid_japanese_voice_line` 自动拦截纯英文并经 `fast_gate` `_translate_line_to_kurisu_ja` 补译成日语再送 TTS）；
       - `ja`：**不挂载 `[ja:...]` 双轨块**（改为单轨日语自然口语指引，直接输出一遍日语供气泡与 TTS 共用，省一半 Token 且零补译延迟；并在 `orchestrator.py` 加安全兜底：若 `locale == "ja"` 时某模型仍惯性输出 `[ja:日本語]` 且外层 `chunk.text` 为空，自动用 `chunk.spoken_text` 回填气泡正文防止空白气泡）。
  4. **全链路提示词、固定台词、三语工具意图唤醒与跨语种外放防回声**：
     - `kurisu.py`（5 槽位提示词、主动看屏提示词、全屏确认询问、后台任务完成汇报）、`archivist.py`（`Slot E` 记忆提炼输出语言跟随 `locale`）、`practical.py`（网页/文档速读纪要与目录整理报告语言跟随 `locale`）、`approval.py`（`[F8/F9]` 按钮文案与进度提示三语化）、`perception/service.py` 与 `server.py`（陪玩开场/退出、休眠告别、游戏结束欢迎回来、番茄钟提醒、触摸反馈等固定台词：气泡文案按 `zh-CN / en / ja` 三语输出，语音始终配地道日语 `spoken_text`）；
     - `orchestrator.py` 扩容 `_TOOL_INTENT_RE` 覆盖中/英/日自然口语工具触发词（英文 `pomodoro / timer / remind / todo / what time / search / summarize / read file / clipboard / system status / lab note / save note / organize folder`；日文 `ポモドーロ / タイマー / リマインド / タスク / やること / 何時 / 検索 / 調べて / 要約 / 読んで / クリップボード / システム状態 / ノート / メモ / 実験ノート / フォルダ整理`）；
     - `server.py` + `stt/providers.py`：`active_router.on_voice_line_emitted` 将红莉栖实际念出口的日语 `voice_line` 连同气泡字幕一并写入 `EchoGuard.record_assistant_line`，确保英文/中文界面下外放日语原声同样 100% 免疫回声自触发；Soniox 热词补齐英/日/中角色词条。

#### `WP-8.2` 前端五窗口 + 托盘零重启三语热切换（`zh-CN / en / ja`）+ 国际开源三语 `v2.0` 文档体系
- **推荐分配**：**氖基米（Gemini 4 Neon）**（与 `WP-8.1` 严格物理隔离并行）
- **审核验收**：**碳基米 + 驾驶员终验**
- **允许写入路径**：`apps/desktop/**`、`README.md`、`README.zh-CN.md`、`README.ja.md`（**严禁改动 `services/core/**`、`config/**`、`shared/ws-protocol.schema.json`、`win32MouseBridge.ts` 核心点击/拖拽逻辑与 `mainWindow` 的 `focusable: false`**）
- **锁定契约与具体任务**：
  1. **强类型三语字典与系统语言自动解析（`apps/desktop/src/shared/i18n.ts`）**：
     - 定义 `SupportedLocale = 'zh-CN' | 'en' | 'ja'` 与 `LocalePreference = 'auto' | SupportedLocale`，提供编译期键值对齐的三语字典与 `resolveSystemLocale(osLocale)`（`zh* -> 'zh-CN'`、`ja* -> 'ja'`、其余 `-> 'en'`）。
     - `DesktopStateSnapshot` 新增 `locale: SupportedLocale` 与 `localePreference: LocalePreference`；主进程启动先读 `settings.toml` `[app].locale`（结合 `app.getLocale()` 本地解析保证离线/`--smoke-test` 秒可用），连接后端后与 `GET / POST /api/settings/locale` 同步。
  2. **双入口一键热切换（系统托盘 + 设置中心顶栏）与全窗口实时刷新（免重启）**：
     - **系统托盘（`tray.ts`）**：新增 `🌐 Language / 语言 / 言語` 单选子菜单（`Auto` / `简体中文` / `English` / `日本語`），切换后托盘全部菜单项当场重绘为目标语言；
     - **设置中心顶栏（`settings.html` + `settingsMain.ts`）**：标题栏右上角关闭按钮旁新增简洁优雅的语言切换器，海外玩家一打开设置就能一眼看到并一键切换；切换后自动调用 `POST /api/settings/locale`（`{ preference, sync_builtin_persona: true }`），就地刷新五标签全部文案并重新拉取 Tab 1 人设视图（展示联动切换后的英文/日文红莉栖预设）；在 Tab 3 STT 区当界面为 `en` 或 `ja` 时给出贴心引擎推荐提示（推荐 `Soniox` 或本地离线 `Whisper / SenseVoice`）；
     - **其余全部窗口同步三语化**：主窗 `ConfirmBar`（记住偏好文案与默认角标）、`SttCapsule`、`TaskBadge`、`MockDebugPanel`；`inputWindow`（占位符、截图/剪贴板/语音/发送按钮与附件提示）；`snipWindow`（框选提示条）；`notebookWindow`（实验产物/对话回溯/日程与任务三页签、来源徽章、检索框与操作按钮）。
  3. **GitHub 国际开源三语 `v2.0` 文档门面（`README.md`、`README.zh-CN.md`、`README.ja.md`）**：
     - 默认主页 `README.md` 采用地道 **English**（面向全球开源社区与原模型创作者 `@linaqruf_`），首行置顶语言导航 `🌐 **English** | [简体中文](./README.zh-CN.md) | [日本語](./README.ja.md)`；
     - 同步编写完整的 `README.zh-CN.md`（简体中文）与 `README.ja.md`（自然地道日语技术与作品术语，杜绝生硬机翻）；三份文档均全面覆盖 **Kurisu 04 v2.0** 全部特性（4K Cubism 5 无焦点穿透桌宠、5 槽位大脑、4 层 `bge-m3` 记忆与可视化纠偏、恒定日语原声 + 三语自适应字幕口型、Chromium AEC3 外放抗干扰语音与开口即打断、零落盘主动看屏与全屏游戏陪玩、后台联网/文档速读与 `[F8/F9]` 安全护栏、`Ctrl+Alt+N` 实验笔记抽屉、安全 MCP 扩展坞及 `@linaqruf_ × Astra` 非商用署名）。
