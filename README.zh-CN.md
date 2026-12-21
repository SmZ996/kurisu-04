🌐 [English](./README.md) | **简体中文** | [日本語](./README.ja.md)

# Kurisu 04 · “Amadeus” 牧濑红莉栖 AI 桌面伴侣 (`v2.1`)

**Kurisu 04** 是一款运行在 Windows 10/11 桌面上的《命运石之门（STEINS;GATE）》牧濑红莉栖（Amadeus）Live2D 智能桌面伴侣。  
采用 **Electron 35 + 纯 WebGL2 Cubism 5.1.0** 前端与 **Python FastAPI 本地协同网关** 双进程架构：主窗口全程**永不抢占系统焦点（`focusable: false`）**、透明像素级穿透，集四层本地向量记忆、恒定牧濑红莉栖日语原声三语字幕与实时口型、Chromium AEC3 外放抗干扰全双工语音打断、零落盘主动看屏陪伴与全屏游戏陪玩、异步联网/文档速读与 `[F8/F9]` 安全审批、Amadeus 实验笔记毛玻璃抽屉、轻量安全 MCP 外部工具扩展坞及全局三语热切换于一体。

---

## 核心特性（`v2.1`）

1. **4K Cubism 5 Live2D 桌面常驻 & 零抢焦点交互**
   - 纯 WebGL2 直驱 `Kurisu04` 4K 模型（10 种表情 + 26 组动作 + 30/60fps 物理归一化修正 + 动态眼神跟随）。
   - **`Win32MouseBridge`** 硬件层按键桥接：主窗严格保持 `WS_EX_NOACTIVATE` 不打断任何前台软件或全屏游戏；支持透明区域点击穿透、左键拖拽移动、单击头/鼻/身互动、双击唤出输入框、最高 `4.5x` 指哪放大哪、右键自由平移镜头与 `Ctrl+滚轮` 缩放窗体。
2. **运行时 5 槽位多模型协同大脑**
   - `persona_replyer`（主对话与情绪动作编排）、`visual_mind`（框选截图与看屏时间线理解）、`fast_gate`（长文浓缩与漏标日语补译）、`tool_planner`（联网/文档/文件/MCP 工具与番茄钟待办）、`memory_archivist`（后台静默记忆提炼）。
   - 兼容任意 OpenAI `/v1` 与 Google Gemini 原生 `/v1beta` 接口，支持在线一键拉取模型列表与多平台混搭。
3. **四层本地长期记忆 + 可视化「记忆与印象」纠偏面板**
   - SQLite WAL + FTS5 全文检索 + 本机 **Ollama `bge-m3`（1024 维稠密向量）** + 艾宾浩斯半衰期衰减混合检索；支持「静默 180 秒 + 满 12 轮定量异步归档 + 休眠/退出冲刷」防饿死写入。
   - 设置中心 **Tab 4「记忆与印象」** 支持分条检索、原位编辑（自动重算 1024 维向量与 FTS5 索引）、手动新增、冬眠唤醒与 JSON 备份导入导出。
4. **恒定日语原声配音 + 三语自适应字幕 & 实时口型同步**
   - 无论界面切换为简体中文、英语还是日语，默认始终保持牧濑红莉栖地道日语原声驱动 `ParamMouthOpenY` 口型（中文/英文采用 `[ja:日语原声]字幕` 双轨，日语界面自动切零损耗单轨直出）；支持 **Fish Audio**（内置 3 款红莉栖精选音色芯片或任意 `reference_id`）与本地 **GPT-SoVITS** 独显推理。
5. **Chromium AEC3 外放抗干扰全双工语音输入 & 开口即打断**
   - 麦克风采集与红莉栖 WebAudio 播放同处主窗渲染进程，直接借力 Chromium 工业级 **AEC3** 回声消除 + 后端语义回声守卫，音箱外放说话不自激。
   - 支持 **自动识别全双工** 与 **按键说话（`Alt+V` 真按住说松手发）**，配合 `turn_epoch` 瞬时停嘴且仅将已实际播出口的句子写入记忆；支持 **阿里云百炼**、**Soniox** 与 **本地离线服务（Whisper / SenseVoice）**。
6. **零落盘主动看屏陪伴 & 全屏游戏陪玩 / 休眠状态机**
   - 64 位 Win32 GDI 纯内存灰度差分截屏 + 6 帧 `2×3` 时间线拼图：**100% 内存流转，零硬盘截图文件写入**，自动跳过隐私黑名单与反作弊纯黑/纯白帧；托盘支持高频活泼 / 标准自然 / 安静克制三档频率持久化。
   - 检测到无边框全屏游戏时弹出不抢焦点确认条：`[F8] 一起玩` 退居角落穿透陪玩并把 `bge-m3` 切至 CPU 零显存；`[F9] 先去休息` 播完日语告别后停 WebGL（`0% GPU`），退出游戏自动回归欢迎。
7. **异步后台实用工具包 & `[F8/F9]` 本地写操作安全护栏**
   - `BackgroundTaskRunner` 让联网检索（DuckDuckGo / Tavily / 博查）、网页与本地文档速读（`PDF / MD / TXT / JSON / Log`）、剪贴板润色/翻译、本机硬件状态查询与受控目录整理全部在后台异步运行，前台聊天零阻塞。
   - 只读工具直接执行；所有写文件、移动归档操作强制弹出多行路径预览 `[F8] 批准 / [F9] 驳回` 确认条（绝不提供永久删除）。
8. **Amadeus 实验笔记毛玻璃侧边抽屉（`Ctrl+Alt+N`）**
   - 独立毛玻璃侧边窗，支持三页签：**实验笔记**（纯 DOM 防 XSS Markdown 阅读、一键复制、编辑、导出 `.md` 与打开目录）、**对话回溯**（语音/文字/看屏/后台来源芯片与 `⚡ 中途打断` 徽章）、**日程与任务**（后台任务实时状态、番茄钟倒计时与待办清单勾选）。
9. **轻量安全 MCP 外部工具扩展坞**
   - 零重依赖标准 JSON-RPC 2.0 客户端，支持 `stdio`（Windows 无黑窗、宿主密钥隔离、退出整树清理）与 `http`（Streamable HTTP）。
   - 设置中心 **Tab 5** 支持粘贴 Claude Desktop / Cursor 标准 `mcpServers` JSON 一键导入、实时握手探活与单服务 `[F8/F9]` 安全审批开关。
10. **全界面零重启三语热切换 & 八重世界线人设一键秒切（`简体中文 / English / 日本語`）**
    - 首次运行自动识别系统语言，系统托盘（`🌐 Language / 语言 / 言語`）与设置中心顶栏双入口一键热切。
    - 内置 **8 套牧濑红莉栖世界线人设**（共 `24` 套三语母语级预设：`Amadeus 初始终端`、`Amadeus 电子幽灵`、`深夜实验室`、`LabMem 004 秋叶原盛夏真身`、`@channel 栗悟饭与龟波功`、`Steins;Gate 1.048596 恋人线`、`维克多研究室魔鬼审稿学姐`、`α 0.571024 时间跳跃前夜`），支持系统托盘 `🎭 世界线人设` 一键秒切、防串味短期语风清空、专属日语登场演出与差异化摸头/陪玩/休眠反应。

---

## 常用快捷键

| 快捷键 | 作用 |
| :--- | :--- |
| `Alt + Space`（或双击红莉栖） | 唤出 / 收起悬浮聊天输入框 |
| `Alt + V` | 按住说话（PTT），松手即发送语音识别 |
| `Ctrl + Alt + S` | 框选 / 全屏截图发给红莉栖分析 |
| `Ctrl + Alt + N` | 呼出 / 收起 Amadeus 实验笔记与历史抽屉 |
| `Ctrl + Alt + K` | **双向切换**：随时让红莉栖安静暂退（`0% GPU`）/ 立即唤醒回桌面 |
| `F8` / `F9` | 仅在顶部弹出不抢焦点审批/询问条时临时生效，选完即刻释放 |

---

## 📦 一键免环境安装包（普通玩家推荐 · 免装 Python 与 Node.js）

- **直接下载最新版安装程序**：[**`Kurisu04-Setup-v2.1.0-win64.exe`（GitHub Releases 官方下载）**](https://github.com/SmZ996/kurisu-04/releases/latest)
- 适用于 Windows 10 / 11（64 位），已内置独立 Python 3.12 与 Electron 35 运行环境，双击安装即可在桌面唤醒红莉栖。首次启动后右键右下角托盘图标 → **「助手设置中心」** 填入大模型 API Key 即可开聊（推荐同时安装 [Ollama](https://ollama.com/) 并执行 `ollama pull bge-m3` 开启本地长期向量记忆）。

---

## 快速启动（开发环境）

### 1. 环境准备
- **操作系统**：Windows 10 / Windows 11（64 位）
- **Node.js**：20+
- **Python**：3.11 ~ 3.14
- **可选（开启长期记忆推荐）**：安装 [Ollama](https://ollama.com/) 并拉取嵌入模型：
  ```powershell
  ollama pull bge-m3
  ```

### 2. 初始化后端虚拟环境与配置
```powershell
cd "services/core"
python -m venv .venv
.\.venv\Scripts\pip install -e ".[dev]"
cd ../..

# 可选：复制示例配置（也可直接启动后在可视化「助手设置中心」填写保存）
if (-not (Test-Path "config/settings.toml")) {
  Copy-Item "config/settings.example.toml" "config/settings.toml"
}
```

### 3. 构建并启动桌面端
```powershell
cd "apps/desktop"
npm install
npm run build
npm start
```
> Electron 主进程会自动无黑窗托管启动 Python 核心后端（`http://127.0.0.1:18765`），右键右下角托盘图标即可切换语言、打开五标签 **「Kurisu 04 · 助手设置中心」** 或呼出 **实验笔记抽屉**。

### 4. 运行自动化测试套件
```powershell
# Python 核心后端测试
cd "services/core"
.\.venv\Scripts\python.exe -m pytest

# Electron 桌面前端测试（类型检查、Vitest 单测与 Cubism 5 WebGL2 冒烟）
cd "../../apps/desktop"
npm run typecheck
npm test
npm run smoke
```

---

## 目录结构

```text
Makise Kurisu/
├── apps/desktop/          # Electron 35 + WebGL2 Cubism 5.1.0 前端、五标签设置中心与实验笔记抽屉
├── services/core/         # Python FastAPI 网关、5 槽位路由、四层记忆、TTS/STT、工具与 MCP 扩展坞
├── shared/                # 跨语言权威契约 (ws-protocol.schema.json & protocol_constants.json)
├── config/                # settings.example.toml 与 24 套三语八重世界线人设预设（私有配置严格 gitignore）
├── assets/model/Kurisu04/ # Live2D Cubism 5 模型资产与授权声明
├── README.md              # English（国际默认主页）
├── README.zh-CN.md        # 简体中文文档（本文件）
└── README.ja.md           # 日本語ドキュメント
```

---

## 模型版权与致谢（Attribution & Non-Commercial Notice）

- **Live2D 模型资产（`assets/model/Kurisu04/`）**：
  - 模型名称：**Kurisu 04**
  - 原画（Illustrator）与建模绑定（Rigger）：**[`@linaqruf_`](https://x.com/linaqruf_)**
  - 委托企划（Client）：**Astra**
  - 原始发布仓库：[`huggingface.co/datasets/linaqruf/kurisu-04`](https://huggingface.co/datasets/linaqruf/kurisu-04)
  - 详见 [`assets/model/Kurisu04/LICENSE.md`](./assets/model/Kurisu04/LICENSE.md)：本模型与项目基于《命运石之门（STEINS;GATE）》牧濑红莉栖角色进行粉丝向非商业学习与创作，角色版权归 MAGES. / Nitroplus 原权利人所有，**严禁用于任何商业售卖或付费分发用途**。
- **Live2D Cubism SDK**：遵循 Live2D Proprietary Software License（非商业免费许可范围）。
