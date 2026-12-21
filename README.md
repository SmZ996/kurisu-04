🌐 **English** | [简体中文](./README.zh-CN.md) | [日本語](./README.ja.md)

# Kurisu 04 · "Amadeus" Makise Kurisu AI Desktop Companion (`v2.1`)

**Kurisu 04** is a Live2D AI desktop companion inspired by *Makise Kurisu (Amadeus)* from *STEINS;GATE*, built for Windows 10/11.  
Powered by a dual-process **Electron 35 + Pure WebGL2 Cubism 5.1.0** frontend and a **Python FastAPI local orchestration gateway**, Kurisu lives directly on your desktop with a permanently non-focus-stealing transparent window (`focusable: false`), pixel-accurate click-through, authentic Japanese voice with trilingual subtitles, speaker-safe full-duplex voice barge-in, in-memory proactive screen companionship, background research & safe file tools, an experiment notebook drawer, and a lightweight MCP external tool dock.

---

## Key Features (`v2.1`)

1. **4K Cubism 5 Live2D Companion & Zero-Focus-Stealing Interaction**
   - Pure WebGL2 pipeline driving the 4K `Kurisu04` Cubism 5 model (10 expressions, 26 motions, 30/60 FPS physics normalization, and live gaze tracking).
   - **`Win32MouseBridge`** hardware-level mouse tracking: keeps `WS_EX_NOACTIVATE` strictly intact so clicking or dragging Kurisu never interrupts games or active apps. Supports transparent click-through, left-drag repositioning, head/nose/body taps, double-click chat launch, up to `4.5x` zoom-to-cursor, right-drag camera pan, and `Ctrl + Scroll` window scaling.
2. **5-Slot Multi-Model Cognitive Architecture**
   - `persona_replyer` (main dialogue, emotion & motion choreography), `visual_mind` (region screenshots & screen timeline), `fast_gate` (long-doc distillation & Japanese voice translation fallback), `tool_planner` (web/file/MCP tools, Pomodoro & to-dos), and `memory_archivist` (background memory consolidation).
   - Works with any OpenAI-compatible `/v1` or Google Gemini native `/v1beta` endpoint with one-click model discovery.
3. **4-Layer Local Long-Term Memory + Visual Memory Editor**
   - Hybrid retrieval combining SQLite WAL + FTS5 full-text search + local **Ollama `bge-m3` (1024-dim embeddings)** + Ebbinghaus half-life decay, with dual-trigger anti-starvation archiving (180s idle + every 12 turns + flush on hibernate/exit).
   - **Settings Tab 4 ("Memory & Profile")** lets you search, inspect, edit in-place (auto-recomputing 1024-dim vectors & FTS5), wake hibernated memories, and import/export JSON backups.
4. **Authentic Japanese Voice + Adaptive EN / ZH / JA Subtitles & Lip Sync**
   - Kurisu keeps her authentic Japanese voice by default regardless of UI language (`[ja:Japanese voice]English/Chinese subtitle`, or zero-overhead single-track Japanese when UI is set to `ja`), driving `ParamMouthOpenY` via a FIFO WebAudio queue with automatic fallback to bubble-only mode.
   - Supports **Fish Audio** (cloud streaming with 3 curated Kurisu voice presets or custom `reference_id`) and local/LAN **GPT-SoVITS** GPU synthesis.
5. **Speaker-Safe Full-Duplex Voice Input (Chromium AEC3) & Instant Barge-In**
   - Runs microphone capture inside the same Electron renderer playing Kurisu's WebAudio output, leveraging Chromium's built-in **AEC3** acoustic echo cancellation + backend semantic echo guard so speaker playback never self-triggers.
   - Supports **Auto Full-Duplex** and **Hold-to-Talk (`Alt + V`)**, with `turn_epoch` instant barge-in that stops audio/lip-sync immediately and records only the sentences actually spoken into memory. Pluggable engines: **Soniox**, **Alibaba Bailian**, and **Local Offline** (`Whisper / SenseVoice` compatible).
6. **Zero-Disk Proactive Screen Companion & Fullscreen Game Mode**
   - 64-bit Win32 GDI in-memory grayscale diff capture + up to 6-frame `2×3` timeline grid: **100% in RAM, zero screenshot files ever written to disk**, automatically skipping privacy-blacklisted windows and protected black/white anti-cheat frames.
   - Detects borderless fullscreen games/focus apps with a non-focus-stealing `[F8] Play Together / [F9] Rest` bar: Companion Mode moves Kurisu to the corner with click-through and switches `bge-m3` to CPU (0 VRAM); Hibernate Mode says goodbye and pauses WebGL (`0% GPU`), welcoming you back automatically when you exit the game.
7. **Async Background Tools & `[F8/F9]` Safety Guardrails**
   - Non-blocking `BackgroundTaskRunner` handles web research (DuckDuckGo / Tavily / Bocha), web & local document reading (`PDF / MD / TXT / JSON / Log`), clipboard assistance, system stats, and controlled folder organization while foreground chat stays responsive.
   - Read-only tools run immediately; all file writes and folder moves require explicit `[F8] Approve / [F9] Reject` confirmation with multi-line path preview (no permanent `rm`/`del` operations).
8. **Amadeus Lab Notebook Drawer (`Ctrl + Alt + N`)**
   - Frosted-glass side drawer with 3 tabs: **Lab Notes** (safe pure-DOM Markdown reader, copy, edit, export `.md`), **Chat History** (voice/text/screen/task source chips + `⚡ Interrupted` badges), and **Tasks & Timer** (background tasks, live Pomodoro countdown, and interactive to-do list).
9. **Lightweight Safe MCP External Tool Dock**
   - Zero-heavy-dependency JSON-RPC 2.0 MCP client supporting `stdio` (windowless `CREATE_NO_WINDOW`, secret env isolation, clean process-tree teardown) and `http` (Streamable HTTP).
   - **Settings Tab 5** includes one-click paste import for standard Claude Desktop / Cursor `mcpServers` JSON, live connection probe, and per-server `[F8/F9]` approval switches.
10. **Zero-Restart Trilingual UI & 8-Worldline Persona Switcher (`English / 简体中文 / 日本語`)**
    - Auto-detects OS language on first launch (`zh* -> zh-CN`, `ja* -> ja`, others `-> en`), with instant hot-switching from both the System Tray (`🌐 Language / 语言 / 言語`) and Settings top bar.
    - Ships with **8 distinct Makise Kurisu worldline personas** (`24` trilingual presets: *Amadeus Initial Terminal*, *Amadeus Digital Ghost*, *Midnight Lab*, *LabMem 004 Akihabara Summer*, *`@channel` Lurker*, *Steins;Gate `1.048596`*, *Viktor Chondria Reviewer*, and *Alpha `0.571024`*) with one-click System Tray switching (`🎭 Worldline Persona`), anti-bleed short-term tone flush, Japanese arrival voice lines, and tailored touch/companion reactions.

---

## Keyboard Shortcuts

| Shortcut | Action |
| :--- | :--- |
| `Alt + Space` (or double-click Kurisu) | Toggle floating chat input window |
| `Alt + V` | Hold-to-Talk (PTT) voice input |
| `Ctrl + Alt + S` | Interactive region / fullscreen screenshot capture |
| `Ctrl + Alt + N` | Toggle Amadeus Lab Notebook & History drawer |
| `Ctrl + Alt + K` | Two-way toggle: let Kurisu rest (`0% GPU`) / wake back to desktop |
| `F8` / `F9` | Active only while the top approval/confirm bar is visible; immediately released after choice |

---

## 📦 One-Click Windows Installer (No Python / Node.js Required)

- **Download Latest Release**: [**`Kurisu04-Setup-v2.1.0-win64.exe` (GitHub Releases)**](https://github.com/SmZ996/kurisu-04/releases/latest)
- Self-contained Windows 10/11 (64-bit) installer with embedded Python 3.12 & Electron 35 runtimes. After launching, right-click the system tray icon → **Companion Settings** to enter your LLM API key (and optionally install [Ollama](https://ollama.com/) + `ollama pull bge-m3` for local vector long-term memory).

---

## Quick Start (Development)

### 1. Prerequisites
- **OS**: Windows 10 / Windows 11 (64-bit)
- **Node.js**: 20+
- **Python**: 3.11 – 3.14
- **Optional (Recommended for Long-Term Memory)**: Install [Ollama](https://ollama.com/) and pull the embedding model:
  ```powershell
  ollama pull bge-m3
  ```

### 2. Set Up Python Core Backend
```powershell
cd "services/core"
python -m venv .venv
.\.venv\Scripts\pip install -e ".[dev]"
cd ../..

# Optional: copy example config (or configure visually inside Companion Settings after launch)
if (-not (Test-Path "config/settings.toml")) {
  Copy-Item "config/settings.example.toml" "config/settings.toml"
}
```

### 3. Build & Launch Desktop App
```powershell
cd "apps/desktop"
npm install
npm run build
npm start
```
> Electron automatically spawns and manages the Python core backend (`http://127.0.0.1:18765`) without opening a console window. Right-click the System Tray icon to switch languages, open **Companion Settings**, or toggle the **Lab Notebook**.

### 4. Run Automated Tests
```powershell
# Python Core Backend tests
cd "services/core"
.\.venv\Scripts\python.exe -m pytest

# Electron Desktop Frontend tests (typecheck, Vitest, Cubism 5 WebGL2 smoke)
cd "../../apps/desktop"
npm run typecheck
npm test
npm run smoke
```

---

## Repository Layout

```text
Makise Kurisu/
├── apps/desktop/          # Electron 35 + WebGL2 Cubism 5.1.0 frontend, 5-tab settings & notebook drawer
├── services/core/         # Python FastAPI gateway, 5-slot router, 4-layer memory, TTS/STT, tools & MCP
├── shared/                # Cross-language protocol contracts (ws-protocol.schema.json & constants)
├── config/                # settings.example.toml & 24 built-in trilingual worldline personas (private configs gitignored)
├── assets/model/Kurisu04/ # Live2D Cubism 5 model assets & attribution license
├── README.md              # English (default)
├── README.zh-CN.md        # Simplified Chinese documentation
└── README.ja.md           # Japanese documentation
```

---

## Model Attribution & Non-Commercial Notice

- **Live2D Model Asset (`assets/model/Kurisu04/`)**:
  - Model Name: **Kurisu 04**
  - Illustrator & Rigger: **[`@linaqruf_`](https://x.com/linaqruf_)**
  - Commissioned by (Client): **Astra**
  - Original Dataset: [`huggingface.co/datasets/linaqruf/kurisu-04`](https://huggingface.co/datasets/linaqruf/kurisu-04)
  - Please refer to [`assets/model/Kurisu04/LICENSE.md`](./assets/model/Kurisu04/LICENSE.md): this model and fan project are dedicated to non-commercial learning and creative appreciation of *Makise Kurisu* (*STEINS;GATE*, copyright MAGES. / Nitroplus). **Strictly prohibited for any commercial sale or paid distribution.**
- **Live2D Cubism SDK**: Subject to the Live2D Proprietary Software License (free non-commercial tier).
