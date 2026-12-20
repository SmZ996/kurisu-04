# Kurisu 04 桌面助手 · 总设计案与运行时多模型协同架构（DESIGN）

> **权威层级**：L1 总设计案（回答“做什么、为什么这样分工、系统边界与通信契约是什么”）  
> **工程根目录**：`e:\Makise Kurisu`  
> **模型资产基底**：[`Linaqruf/kurisu-04`](https://github.com/Linaqruf/kurisu-04)（牧濑红莉栖免费全身 Live2D 模型 · 4K 贴图 / 10 表情 / 26 动作 / 标准眨眼与口型参数）  
> **架构借鉴来源**：本机 MaiBot 装置（`ModelTaskConfig` 多模型槽位、`maisaka` 推理/工具压缩引擎、`A_memorix` 长期记忆、`desktop_pet/screen.py` 差分看屏）

---

## 1. 项目定位与首版四象限合同（First-Version Contract）

### 1.1 一句话目标
在 Windows 独显台式机上，构建一个基于 **Electron 透明置顶窗 + Python 本地核心服务** 的牧濑红莉栖（“Amadeus”形态）桌面陪伴助手：具备 **30/60fps Live2D 交互**、**运行时多模型协同大脑**、**本地 `bge-m3` 四层长期记忆**、**Fish Audio / GPT-SoVITS 语音与纯气泡字幕无感降级**，以及**带全屏游戏“自然询问陪玩/暂退”机制的主被动桌面感知**。

### 1.2 四象限范围切分

| 象限 | 包含范围 | 说明 |
| :--- | :--- | :--- |
| **Core Spine（核心骨架）** | Electron 透明无边框置顶窗 + 像素级鼠标穿透 + 全局视线跟随 + 30/60fps 物理步长归一化 + 人物上方不抢焦点悬浮气泡 + Python 本地 WebSocket 核心服务 | 一切上层能力赖以运行的底座 |
| **First Playable（首个闭环可玩版 · Phase 0~2）** | 桌宠在桌面活起来 + 悬浮输入框/快捷键文字对话 + 5 槽位多模型 API 路由首通（DeepSeek-V3 + Gemini 在线接口）+ 情绪/动作三层平滑联动 + 本地 `bge-m3` 四层记忆读写 + 纯气泡字幕闭环 + 手动截屏/剪贴板被动问答 | 不依赖外部 TTS 服务即可完整对话、看图、记事并展现角色神态 |
| **Growth Tracks（既定扩展 · Phase 3~4）** | ① Fish Audio / GPT-SoVITS 流式语音与 `ParamMouthOpenY` 口型同步（含失败自动降级气泡）；② 后台内存差分 + 时间线拼图主动看屏；③ 全屏游戏/专注任务“自然询问 → 陪玩 / 安静暂退（退出自动回归）”状态机；④ 番茄钟/待办提醒 | 在首版底座稳固后按模块逐层挂载 |
| **Parking Lot（`v1.0` 暂存池 → `v2.0` 演进范围）** | **`v2.0` 已立项启动（Phase 5~7）**：① 外放抗干扰全双工 STT（Chromium `AEC3` + 百炼/Soniox/本地离线接口 + 按键/自动双模 + 开口即打断）；② 异步后台工具流 + 联网查资料/文档速读 + 剪贴板/受控文件整理小助手（带 `[F8/F9]` 无焦点审批）；③ 「Amadeus 实验笔记与历史对话」轻量抽屉。<br>**暂缓不做**：外部编程 CLI 委派、MCP 插件市场、多角色皮肤热切换 | 保持范围克制，按阶段门控推进 |

---

## 2. 运行时多模型协同大脑架构（核心重点）

### 2.1 为什么要改进传统的“规划 → 识图 → 回复 → 整合”串行流水线？

在剖析本机 MaiBot 的 `ModelTaskConfig`（拆分了 `planner`、`replyer`、`vlm`、`memory`、`utils`、`fast_model`、`embedding`、`tts`）与 `maisaka` 引擎后，可以发现桌面助手与群聊机器人有一个本质差异：**桌宠对“首字响应速度”和“画面细节直觉”极其敏感**。

如果每次交互都机械地串行调用 **规划模型 → 识图模型 → 回复模型 → 整合模型**：
1. **延迟叠加灾难**：一句普通闲聊经过 2~3 次 API 往返，要等 4~6 秒角色才张嘴，陪伴感会严重受损。
2. **视觉二手失真**：看游戏画面时，先让视觉模型转成文字描述、再交给纯文本模型吐槽，既多等一轮，又容易漏掉 UI 角落残血、滑稽动作等画面直觉。
3. **人设上下文污染**：长工具返回（如几千字剪贴板）直接塞进回复模型历史，会冲淡角色语气并拉高账单（MaiBot 专门设计了 `tool_result_condenser.py` 用独立无状态小模型做结果压缩来解决此坑）。

### 2.2 更优解：「快慢双轨 + 5 职能槽位（Role Slots）」协同架构

我们将运行时大脑拆为 **5 个解耦的职能模型槽位**（配置文件中可自由绑定任意服务商模型，支持超时自动回退），并通过 **3 条实时短路通道 + 1 条后台异步通道** 协同运转：

```mermaid
flowchart TD
    Input["输入事件 (闲聊 / 带图提问 / 复杂工具指令 / 定时截屏拼图 / 全屏游戏触发)"] --> Dispatch["本地轻量分流器 (规则 + 意图特征 + 本地 bge-m3 记忆预取)"]

    subgraph Realtime["实时响应轨 (按场景短路直达，拒绝无谓串行)"]
        direction TB
        FastChat["通道 1: 纯文本快聊 (占日常 70%)\n直接由【槽位 C: Persona Replyer】流式回复"]
        VisualDirect["通道 2: 视觉直觉快反 (游戏陪玩吐槽 / 后台看屏)\n先过【槽位 A: Fast Gate】判意愿 ->【槽位 B: Visual Mind】看图一步出角色短吐槽"]
        AgentLoop["通道 3: 复杂任务与深层工具链 (查改待办 / 剪贴板长文 / 多步检索)\n【槽位 D: Tool Planner】规划调工具 ->【槽位 A: Fast Condenser】压缩长结果 ->【槽位 C: Persona Replyer】角色化表达"]
    end

    Dispatch -->|"普通对话 + Top-K 记忆"| FastChat
    Dispatch -->|"定时看屏 / 游戏画面"| VisualDirect
    Dispatch -->|"含工具意图 / 复杂图文分析"| AgentLoop

    FastChat --> Output["结构化流式输出: 台词分句 + [exp:表情][motion:动作]"]
    VisualDirect --> Output
    AgentLoop --> Output

    Output --> RenderTTS["前端气泡字幕 / Fish Audio / GPT-SoVITS 口型同步"]

    subgraph AsyncTrack["后台异步慢轨 (0 阻塞对话延迟)"]
        IdleCheck["会话空闲触发器 (对话静默 3 分钟 / 陪玩结束)"] --> Archivist["【槽位 E: Memory Archivist】\n归纳情景 Episode / 抽取去重 Fact / 更新用户画像 Profile"]
        Archivist --> LocalEmbed["【本地 bge-m3 Embedding】\n1024 维向量化 + SQLite FTS5 落库 + 半衰期权重刷新"]
    end

    Output -.->|"写入短期工作记忆缓冲"| IdleCheck
```

### 2.3 五大职能槽位职责与推荐模型绑定表

| 槽位代号 | 职能名称 | 具体负责的工作 | 推荐绑定模型（在线优先 + 本地嵌入） | 备选 / 回退策略 |
| :--- | :--- | :--- | :--- | :--- |
| **Slot A** | **`Fast Gate & Condenser`**<br>（极速门卫与浓缩器） | 1. 判断模糊输入是否需要唤醒重型 `Tool Planner`；<br>2. 借鉴 MaiBot `tool_result_condenser`：把超过 1500 字的工具原始返回/网页/剪贴板浓缩为 500 字内干净结论（不继承父历史，省 Token）；<br>3. 主动看屏前的轻量发言价值初筛。 | **`Gemini 2.5 Flash-Lite`** 或 **`DeepSeek-V3`**（`max_tokens=512`, `temperature=0.1`） | 超时 5s 直接回退默认规则放行 |
| **Slot B** | **`Visual Mind`**<br>（多模态视觉感知槽） | 1. 解析后台定时截屏的 1~6 帧时间线网格拼图；<br>2. **游戏陪玩模式直出**：挂载精简红莉栖人设，直接看游戏画面一步输出“简短同伴吐槽 + 表情动作标签”，免去二次传话；<br>3. 手动截屏问答（报错排查、UI/图表解读）。 | **`Gemini 2.5 Flash`**（主力，看图快准省） / 复杂图纸可切 **`Gemini Pro`** | 遇黑屏保护帧本地直接拦截，不发 API |
| **Slot C** | **`Persona Replyer`**<br>（核心人设表达灵魂槽） | 1. 承担日常主力聊天与情感陪伴，严守牧濑红莉栖 / Amadeus 语言质感；<br>2. 全屏游戏/专注程序启动时，生成极其自然的“要不要我继续陪你”询问台词；<br>3. 接收 `Tool Planner` 的执行结论，转化为角色口吻输出，并附带 `[exp:...][motion:...]` 标签。 | **`DeepSeek-V3`**（主力，中文角色对白自然、缓存命中极便宜） | 回退至 **`Gemini 2.5 Flash / Pro`** |
| **Slot D** | **`Tool Planner`**<br>（规划与工具编排槽） | 1. **按需唤醒**：仅在涉及系统工具（番茄钟、待办增删、主动深搜历史情景记忆、文件/剪贴板处理）时启动；<br>2. 执行 Function Calling 循环，汇总证据后交 `Slot C` 开口（若工具很简单如“定个 25 分钟番茄钟”，也可输出结构化结果一步合成回复）。 | **`DeepSeek-V3`**（开启严格 Tool Call）或 **`Gemini Pro`** | 连续 2 轮工具失败立即止损，交 `Slot C` 如实告知用户 |
| **Slot E** | **`Memory Archivist` + `Embedder`**<br>（后台记忆整合与嵌入槽） | 1. **纯后台异步**：在对话空闲期阅读短期对话缓冲，提炼 **情景摘要（Episode）**、去重 **客观事实（Fact）**、带证据更新 **用户画像（Profile）**；<br>2. 调用**本地 `bge-m3`** 生成 1024 维归一化向量，写入向量表与 SQLite FTS5，重算半衰期保留强度。 | 归纳 LLM：**`DeepSeek-V3`**（低温度 `0.2` 结构化 JSON 抽取）<br>向量化：**本地 `bge-m3`**（ONNX/PyTorch，游戏陪玩时可自动切 CPU 零显存模式） | 本地 `bge-m3` 未就绪时可选回退 Gemini Embedding（须维度隔离） |

> **关键防呆借鉴（来自 MaiBot `desktop_pet/service.py`）**：  
> 引入 `MAX_UNANSWERED_PROACTIVE_WAKES = 2` 与 `PROACTIVE_SILENCE_SECONDS = 1200`——后台主动看屏如果连续搭话 **2 次**你都没有任何互动回应（说明你在专心做事不想理人），主动搭话自动进入 **20 分钟安静期**，绝不变成烦人的碎碎念机器。

---

## 3. 工程目录物理隔离设计（为碳基米统筹 × 氖基米 × 氦基米并行开发量身定制）

为了在 Antigravity 宿主内形成**「主管统筹审核 + 前后端双主力并行开发」**的清晰协作闭环：
- **碳基米（Gemini 4 Carbon · 项目主管 / 统筹 / 审核 / 验收）**：负责全局架构与契约把关、派单调度、代码质量与三大工程红线审查（模型署名、零 GPL 污染、零焦点抢夺/零截图落盘），以及主持各阶段验收门（Phase Gate）。
- **氖基米（Gemini 4 Neon · 前端渲染主力）**：擅长 Electron 桌面窗口、WebGL Live2D 渲染与前端交互动效，专职负责桌面端表现层。
- **氦基米（Gemini Helium · 后端算法主力，接替原计划中 DeepSeek 的开发职责）**：负责 Python 异步核心服务、契约与配置模板、SQLite/本地向量记忆算法、看屏图像管线、多模型路由器实现与 TTS 接口适配。

> **开发期模型 vs. 运行时 API 边界说明**：开发期写代码的工作已全部由**氦基米（Gemini Helium）**接替 DeepSeek；而上文第 2 节**红莉栖程序运行时大脑**通过网络调用的外部在线对话 API（`DeepSeek-V3` + `Gemini 2.5 Flash / Pro`）属于软件运行期配置，保持原设计不变。

工程目录采用**前后端彻底物理隔离 + 单一协议文件对齐**：

```text
e:\Makise Kurisu\
├── DESIGN.md                       # [权威 L1] 本总设计案与运行时多模型架构（碳基米维护与把关）
├── BLUEPRINT.md                    # [权威 L2] 分阶段执行蓝图与碳基米统筹 · 氖基米 / 氦基米派单验收手册
├── NEXT.md                         # [权威 L3] 唯一进度事实源与跨模型交接指针
├── config\
│   └── settings.example.toml       # 统一配置模板（模型槽位、FPS、TTS、游戏名单、记忆参数）
├── shared\
│   └── ws-protocol.schema.json     # [前后端唯一契约] 本地 WebSocket 消息格式与动作/表情枚举
├── assets\
│   └── model\Kurisu04\             # 存放 Linaqruf/kurisu-04 模型资产（保留 LICENSE.md 署名）
├── apps\
│   └── desktop\                    # 【主要由氖基米 Neon 负责】Electron + WebGL2 Live2D + 气泡/输入 UI
│       ├── package.json
│       ├── src\main\               # Electron 主进程：透明置顶窗、动态穿透、全局鼠标/快捷键、托盘
│       ├── src\preload\            # 安全 IPC 桥接
│       └── src\renderer\           # Live2D 渲染器(30/60fps)、三层动画机、悬浮气泡字幕、轻量确认条
└── services\
    └── core\                       # 【主要由氦基米 Helium 负责】Python 本地核心后端 (FastAPI / WebSocket)
        ├── pyproject.toml
        ├── app\
        │   ├── server.py           # 本地 WebSocket 网关与生命周期管理
        │   ├── router\             # 5 槽位多模型协同路由器 (DeepSeek / Gemini / 回退与超时)
        │   ├── memory\             # 四层记忆引擎 (SQLite FTS5 + 本地 bge-m3 + 半衰期衰减)
        │   ├── perception\         # 内存差分截屏、6 帧拼图、Win32 全屏游戏/专注监测与陪玩状态机
        │   ├── tts\                # Fish Audio / GPT-SoVITS 流式合成 + 音量包络 + 气泡降级控制
        │   ├── stt\                # STTProvider 抽象接口预留桩 (本期不实现具体引擎)
        │   └── tools\              # 番茄钟、待办、剪贴板、文件摘要工具集
        └── tests\                  # 后端纯逻辑单元测试 (记忆衰减、差分截屏、协议校验、路由回退)
```

---

## 4. 前后端唯一通信契约草案（本地 WebSocket：`ws://127.0.0.1:18765/ws`）

只要 `apps/desktop` 和 `services/core` 严格遵守以下最小事件协议，两个模型写代码时就能各自用 Mock 独立验证，联调一次即通：

### 4.1 后端 → 前端（驱动角色演出、气泡、语音与询问）
- `assistant.state`：`{ "status": "idle" | "thinking" | "speaking" | "companion_game" | "hibernated" }`
- `assistant.perform`：`{ "utterance_id": "u1", "text_chunk": "看你打开游戏了，", "expression": "soft", "motion": "tilt", "mode": "voice" | "bubble_only", "audio_b64": "...", "mouth_envelope": [0.0, 0.4, 0.8, ...] }`
- `assistant.confirm_prompt`（全屏游戏/专注陪同自然询问，前端渲染不抢焦点气泡）：
  `{ "prompt_id": "p1", "app_name": "ELDEN RING", "text": "要在旁边一起看你玩吗？嫌挡视线我就先退下。", "yes_label": "[F8] 一起玩", "no_label": "[F9] 先去休息", "timeout_sec": 20, "default_choice": "no" }`
- `window.control`：`{ "action": "move_to_corner" | "hide_hibernate" | "restore_show" | "set_fps", "fps": 30 | 60 }`

### 4.2 前端 → 后端（上报交互、被动提问与确认结果）
- `user.chat`：`{ "text": "...", "attachments": [{ "type": "screenshot" | "clipboard" | "file", "data": "..." }] }`
- `user.touch`：`{ "area": "head_pat" | "nose_boop" | "body_tap" }`
- `user.confirm_reply`：`{ "prompt_id": "p1", "choice": "yes" | "no", "remember_for_app": false }`
- `system.toggle`：`{ "target": "fps" | "tts_mode" | "proactive_screen", "value": "..." }`

---

## 5. 合规、许可与工程红线

1. **模型署名与非商用红线**：`assets/model/Kurisu04/` 必须完整保留原作者 `LICENSE.md` 与署名 `Kurisu 04 by @linaqruf_ × Astra · STEINS;GATE fan model`，严禁任何形式的售卖或付费捆绑。
2. **代码许可证洁净度**：本机参考过的 `MaiBot`（GPLv3）、`eidolon-sc`（AGPLv3）及外部对标仓库 `Code-Amadeus/Amadeus`（AGPL-3.0）均受强传染性开源协议约束；本工程仅在洁净室条件下参考架构与交互思想，**所有 Python 与前端代码、配置及提示词必须从零独立编写，严禁复制粘贴任何第三方源码**。
3. **游戏焦点与隐私红线**：全屏游戏弹窗与桌宠气泡严禁抢夺前台窗口键鼠焦点（`focusable: false` + 全局快捷键响应）；后台定时截屏全程在内存 `BytesIO` 处理，绝不向磁盘写入偷偷保存的屏幕截图，且命中隐私黑名单窗口时立即跳过；`v2.0` 本地文件/系统工具必须区分只读与写入，一切改动类操作均须经顶部不抢焦点 `[F8] 批准 / [F9] 驳回` 确认（禁绝永久删除，仅支持归档移动或授权目录写入）。

---

## 6. `v2.0` 架构演进：外放全双工听觉（STT）与异步实用助理（Phase 5 ~ Phase 7）

### 6.1 外放抗干扰全双工 STT 与双段式开口打断架构（Phase 5）
- **同进程 `Chromium AEC3` 硬件级回声消除（零 C++ 扩展编译依赖）**：
  - 红莉栖的语音在 Electron 渲染进程经 WebAudio 播放；麦克风采集同样放在 Electron 渲染进程（`navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } })` + `AudioWorklet` / WebAudio 重采样为 `16000 Hz, 16-bit mono PCM`，每 `100ms = 3200 bytes` 一包），直接利用 Chromium 内置工业级 `AEC3` 以自身音频输出为参考信号实时滤除音箱外放回声，免除 Python `PyAudio` 编译与手动延迟滑块。
- **双拾音模式与三引擎可插拔架构**：
  - **模式切换**：支持 **`auto`（自动识别 · 外放全双工）** 与 **`ptt`（按键说话 · 全局快捷键默认 `Alt+V` 按住收音松手即发 / 输入框麦克风按钮）**。
  - **引擎矩阵（统一实现 `STTProvider`）**：
    1. **`bailian`（阿里云百炼 DashScope WebSocket 实时识别）**：支持北京/新加坡地域自动探活与记忆、`vad_model = "near_meeting_16k"` 近讲抗噪（过滤咳嗽与键盘杂音）、中日双语提示、静音保活（防 23s 断连）及牧濑红莉栖/Amadeus 专属热词；
    2. **`soniox`（Soniox WebSocket 低延迟流式识别）**：毫秒级逐词流式转写与端点检测，支持独立 `proxy_url`；
    3. **`local_offline`（本地离线识别标准接入接口）**：面向本机离线 `SenseVoiceSmall` / `Faster-Whisper` 等兼容 `POST /v1/audio/transcriptions` 服务的标准适配器（进全屏游戏陪玩时可自动暂停常驻监听或释放资源）。
- **独立音频流通道（`ws://127.0.0.1:18765/ws/audio`）与 `TurnTaking + turn_epoch` 瞬时打断**：
  - 独立于 `/ws` 主控协议，避免 10 包/秒二进制音频走 Base64 与 JSON Schema 校验开销：
    - **前端 → 后端**：二进制帧传 `16kHz s16le PCM`；文本帧传 `audio.session_start` / `audio.ptt_end` / `audio.session_stop` / `audio.playback_state`（实时上报 `playing` 与实际已开口播出的 `spoken_utterance_ids`）。
    - **后端 → 前端**：文本帧传 `stt.status` / `stt.transcript`（含 `is_final`）/ `stt.interrupt`（`turn_epoch` + `action: "duck" | "restore" | "abort"`）。
  - **补充 vs 打断 & 语义回声二次防线**：
    - 后端比对实时转写片段与红莉栖当前/刚播完的 `spoken_text` 及中文字幕重合度，彻底拦截极端大音量外放残余漏音；
    - 红莉栖尚未真正出声前（`spoken == false`）用户继续说话视为**「补充」**（静默丢弃未出声草稿，拼接新话重新回答）；红莉栖已出声后（`spoken == true`）一旦实词确认（或按下 PTT / 发送新文字），立即递增 `turn_epoch` 下发 `stt.interrupt(action="abort")` 切断在途 TTS 合成与前端 WebAudio 队列，且**仅将 `spoken_utterance_ids` 中已真正说出口的句子写入对话记忆**。

### 6.2 异步后台工具流与受控桌面工具包（Phase 6）
- **前台陪聊与后台办事解耦（`BackgroundTaskRunner`）**：`Slot D` 升级支持后台异步任务；耗时检索或文档整理在后台协程执行并沉淀为持久化 `Artifact`（实验产物），期间 `Slot C` 日常对话零阻塞，任务完成后主动向驾驶员作角色化简报。
- **内置实用工具包与无焦点审批**：
  - **工具包 ①（联网查资料与网页/本地文档速读）**：联网搜索（免 Key 搜索兜底 + 可选 Tavily/博查 API）、指定 URL 网页正文提取、本地 `PDF / Markdown / TXT / Log` 速读（经 `Slot A` 无状态浓缩后交红莉栖汇报并存为实验笔记）。
  - **工具包 ②（剪贴板/文件整理与系统小助手）**：剪贴板文本翻译/润色/提炼、本机 CPU/内存/磁盘/GPU 状态查询、指定目录文件分类归档预览与笔记写入。只读工具直接放行；一切写文件、移动归档文件或受限系统命令必须复用 `assistant.confirm_prompt` 触发顶部不抢焦点 **`[F8] 批准执行 / [F9] 驳回`** 确认条。

### 6.3 「Amadeus 实验笔记与对话历史」轻量抽屉与安全 MCP 外部工具扩展坞（Phase 7）
- **Amadeus 实验笔记毛玻璃抽屉（`notebookWindow`）**：新增独立按需唤出子窗 `notebookWindow`（快捷键 `Ctrl+Alt+N` / 托盘菜单 / 气泡产物角标唤出；主窗严保 `focusable: false`），通过 `/api/notebook/*` 提供三页签：**① 实验产物（Artifacts Markdown 阅读、一键复制与导出 `.md`）**、**② 近期对话与语音转写回溯（含打断标注）**、**③ 后台任务进度、番茄钟与待办直接勾选看板**。
- **轻量安全 MCP 外部工具扩展坞（`app/mcp/`）**：基于零新增重编译依赖的标准 JSON-RPC 2.0 协议实现 `stdio` 本地无黑窗子进程（`CREATE_NO_WINDOW` + `shutil.which` 解析 `.cmd` + 私有密钥环境变量隔离）与 `http`（Streamable HTTP JSON-RPC）双传输客户端；动态发现的工具以 `mcp__<server_id>__<tool_name>` 命名空间挂载入 `Slot D`，每个 MCP 服务独立配置 **`require_confirm` 安全策略**（只读插件免批直通；有副作用插件默认走 `BackgroundTaskRunner` + 顶部 `[F8] 批准 / [F9] 驳回` 琥珀金审批条并将执行结果沉淀入实验笔记库），并在设置中心 **Tab 5** 提供可视化管理与 Claude/Cursor 标准 `mcpServers` JSON 一键导入（外部重型编程 CLI 源码改写仍明确不纳入）。

### 6.4 全栈三语国际化架构（`zh-CN / en / ja` + 恒定日语原声，Phase 8）
- **单仓库三语一体与零重启热切换**：
  - `[app].locale` 支持 `"auto" | "zh-CN" | "en" | "ja"`（首次运行 `"auto"` 按操作系统语言自动解析：`zh* -> zh-CN`、`ja* -> ja`、其余 `-> en`）；通过 `GET / POST /api/settings/locale` 同步前后端并在系统托盘与设置中心顶栏提供一键实时热切换，零修改 `shared/ws-protocol.schema.json`。
- **恒定牧濑红莉栖日语原声 + 三语自适应气泡管线**：
  - 无论界面切至何种语言，`[tts].voice_language` 默认保持 `"ja"`（红莉栖始终说地道日语驱动口型）：
    1. **`zh-CN`**：沿用 `[ja:日语原声]中文字幕` 双轨协议；
    2. **`en`（Subbed Anime 体验）**：切换为 `[ja:日语原声]Natural English subtitle` 双轨协议，漏标时经假名硬门禁拦截并由 `fast_gate` 自动补译为日语再送 TTS，严防日式声线硬念散装英语；
    3. **`ja`（原生态零损耗单轨）**：直接关闭双轨 `[ja:...]` 提示词，大模型输出一遍地道日语同时用于气泡展示与 TTS 合成（省 50% Token、零翻译延迟；若模型惯性输出 `[ja:...]` 且外层为空则自动回填防空白气泡）。
- **母语级三语人设库、工具唤醒、跨语种防回声与三语文档**：
  - `config/persona.default.json` 内置中/英/日共 6 套母语级精调预设（`kurisu_amadeus_{default,en,ja}` 与 `kurisu_midnight_lab{,_en,_ja}`），切换语言时自动联动对应语种官方预设（不覆盖用户自建预设）；
  - 扩容 `_TOOL_INTENT_RE` 覆盖中/英/日自然口语工具唤醒；`EchoGuard` 同时登记气泡字幕与实际播出的日语 `voice_line`，确保任何界面语言下外放日语原声均不触发自我回声；记忆提炼（`Slot E`）与后台速读/笔记产物跟随当前语言生成；
  - 仓库根目录采用国际开源门面：默认 `README.md` 为 English，顶部与 `README.zh-CN.md`、`README.ja.md` 双向互跳。
