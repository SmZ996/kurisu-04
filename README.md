# Kurisu 04 · “Amadeus” 牧濑红莉栖 AI 桌面伴侣 (`v1.0.0`)

**Kurisu 04** 是一款运行在 Windows 10/11 桌面上的《命运石之门（STEINS;GATE）》牧濑红莉栖（Amadeus）Live2D 智能桌面伴侣。  
它采用 **Electron 35 + 纯 WebGL2 Cubism 5.1.0** 前端与 **Python FastAPI 本地协同网关** 双进程架构：主窗口全程**永不抢占系统焦点（`focusable: false`）**、透明像素级鼠标穿透，兼具四层本地向量长期记忆、中日双轨原声口型同步、纯内存零落盘主动看屏吐槽，以及无边框全屏游戏陪玩/休眠自适应。

---

## 核心特性（`v1.0.0`）

1. **4K Cubism 5 Live2D 桌面常驻 & 零抢焦点交互**
   - 纯 WebGL2 直驱 `Kurisu04` 4K 模型（10 种表情 + 26 组动作 + 30/60fps 物理防抖修正 + 动态视线跟随）。
   - `Win32MouseBridge` 系统硬件层按键桥接：主窗严格保持 `WS_EX_NOACTIVATE` 不打断任何前台软件或全屏游戏；支持透明区域点击穿透、左键拖拽移动、单击头/脸/身三部位互动、双击唤出输入框、滚轮指哪放大哪（最高 `4.5x`）、右键自由平移镜头与 `Ctrl+滚轮` 缩放窗体。
2. **运行时 5 槽位多模型协同大脑（支持单主模型统管或跨接口混搭）**
   - `persona_replyer`（红莉栖主对话与情绪动作编排）、`visual_mind`（框选截图与看屏时间线理解）、`fast_gate`（超长文本浓缩与漏标日语补译）、`tool_planner`（时间、番茄钟与持久化待办）、`memory_archivist`（后台静默记忆提炼）。
   - 兼容任意 OpenAI `/v1` 协议与 Google Gemini 原生 `/v1beta` 接口，支持在线一键拉取模型列表。
3. **四层本地长期记忆 + 可视化「记忆与印象」纠偏面板**
   - 基于 SQLite WAL + FTS5 全文检索 + 本机 **Ollama `bge-m3`（1024 维稠密向量）** + 艾宾浩斯半衰期衰减的混合检索架构；支持「静默 180 秒 + 满 12 轮定量异步归档 + 休眠/退出冲刷」防饿死写入。
   - 设置中心 **Tab 4「记忆与印象」** 支持分条查看、检索、原位编辑（自动重算 1024 维向量与 FTS5 索引）、新增、删除、冬眠唤醒与 JSON 备份导入导出。
4. **日语原声配音 + 纯中文字幕双轨流式管线 & 实时口型同步**
   - 默认由大模型流式生成 `[ja:日文原声台词]中文字幕`，WebAudio 分句 FIFO 队列驱动 `ParamMouthOpenY` 音画精确对齐；接口超时自动无感降级为纯气泡字幕。
   - **高度自由的声线方案**：设置中心 **Tab 3「语音与听觉」** 内置 3 款精选牧濑红莉栖 Fish Audio 快捷音色芯片，玩家也可自由输入任意 Fish Audio `reference_id`，或一键切换外接本地/局域网 **GPT-SoVITS** 独显推理引擎。
5. **零落盘主动看屏陪伴 & 全屏游戏陪玩 / 安静休眠状态机**
   - 64 位 Win32 GDI 纯内存灰度差分截屏 + 最多 6 帧 `2×3` 时间线网格拼图：**100% 内存字节流流转，零硬盘截图文件写入**，自动跳过隐私黑名单窗口与反作弊纯黑/纯白受保护帧。
   - 托盘支持开关主动看屏与 **高频活泼 / 标准自然 / 安静克制** 三档吐槽频率持久化。
   - 检测到无边框全屏游戏或专注软件时，不抢焦点弹出询问条：`[F8] 一起玩` 自动退居角落开启穿透陪玩（同时将 `bge-m3` 切至 CPU 零显存模式）；`[F9] 先去休息` 播完日语告别后隐藏并暂停 WebGL（`0% GPU`），游戏退出后自动回到桌面打招呼欢迎回来。

---

## 常用快捷键

| 快捷键 | 作用 |
| :--- | :--- |
| `Alt + Space`（或双击红莉栖） | 唤出 / 收起悬浮聊天输入框 |
| `Ctrl + Alt + S` | 框选屏幕区域截图发给红莉栖吐槽或解答 |
| `Ctrl + Alt + K` | **双向切换**：随时让红莉栖安静暂退（0 GPU）/ 立即唤醒回桌面 |
| `F8` / `F9` | 仅在顶部弹出不抢焦点询问条时临时生效（同意陪玩 / 先去休息，选完即刻释放绝不占用游戏键位） |

---

## 快速启动（开发环境）

### 1. 环境准备
- **操作系统**：Windows 10 / Windows 11（64 位）
- **Node.js**：20+
- **Python**：3.11 ~ 3.14
- **可选（开启长期记忆时推荐）**：本机安装 [Ollama](https://ollama.com/) 并拉取嵌入模型：
  ```powershell
  ollama pull bge-m3
  ```

### 2. 初始化后端虚拟环境与配置
```powershell
cd "services/core"
python -m venv .venv
.\.venv\Scripts\pip install -e ".[dev]"
cd ../..

# 首次运行可复制示例配置（也可直接启动后在可视化「助手设置中心」填写保存）
if (-not (Test-Path "config/settings.toml")) {
  Copy-Item "config/settings.example.toml" "config/settings.toml"
}
```

### 3. 安装前端依赖并启动桌面端
```powershell
cd "apps/desktop"
npm install
npm run build
npm start
```
> Electron 主进程会自动无黑窗托管启动 Python 核心后端（默认监听 `http://127.0.0.1:18765`），右键右下角系统托盘图标即可打开四标签 **「Kurisu 04 · 助手设置中心」**。

### 4. 运行自动化测试套件
```powershell
# Python 核心后端测试（契约、记忆、多模型路由、语音双轨、内存看屏与工具）
cd "services/core"
.\.venv\Scripts\python.exe -m pytest

# Electron 桌面前端测试（TypeScript 类型检查、Vitest 单测与 Cubism 5 WebGL2 冒烟）
cd "../../apps/desktop"
npm run typecheck
npm test
npm run smoke
```

---

## 目录结构

```text
Makise Kurisu/
├── apps/desktop/          # Electron 35 + 纯 WebGL2 Cubism 5.1.0 前端与四标签设置中心
├── services/core/         # Python FastAPI 本地 WS 网关、5 槽位路由、四层记忆、TTS 与内存看屏
├── shared/                # 跨语言唯一权威契约 (ws-protocol.schema.json & protocol_constants.json)
├── config/                # settings.example.toml 与开源默认人设预设 (用户私有 settings.toml 严格 gitignore)
├── assets/model/Kurisu04/ # Live2D Cubism 5 模型资产与授权声明
├── DESIGN.md              # 系统总设计案与安全红线
├── BLUEPRINT.md           # 分阶段工程蓝图
└── NEXT.md                # 唯一跨会话进度与工单台账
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
