# NOVA Beta 0.7 — Standalone Desktop App, Assistant Hub & Platform Engine

**Release tag:** `v0.7.0-beta`  
**Release status:** Beta (Development line)  
**Core identity:** NOVA is the core local-first AI assistant in the NOVA ecosystem.

---

## 🚀 Welcome to NOVA Beta 0.7

> **NOVA Beta 0.7** evolves NOVA from a browser-hosted assistant into a **standalone Windows desktop application** powered by a dedicated `nova_platform/` engine, an integrated **Assistant Hub**, and a unified multi-agent architecture.

---

## 🌟 Key Highlights in Beta 0.7

### 1. 🖥️ Standalone Windows Desktop App & Overlay System
* **Frameless WebView2 Shell:** Native Windows desktop window (`nova_desktop_window.py`) with custom title bar, taskbar-safe work-area bounds (`SPI_GETWORKAREA`), and global hotkey support.
* **Watchdog Orchestrator:** `nova_orchestrator.py` manages backend, frontend, and desktop lifecycle with automatic crash recovery.
* **Desktop Companions:** `nova_desktop_companion.py` renders supersampled transparent overlay companions with theme-reactive menus and speech bubbles.
* **One-Click Launch & Installer:** Launch via `Launch-NOVA-Desktop.bat` or install via `NOVA-Desktop-Setup-0.7.0-beta.exe` (`installer/NOVA_Setup.iss`).

### 2. 🧩 Assistant Hub (Settings → Assistant Hub)
* **First-Class Settings Integration:** Accessible as the first tab inside **Settings**, styled natively in NOVA's design language.
* **Built-In Productivity Tools:** Live KPI strip, Markdown Note Export, Regex Playground, Git Diff Review, Article Reader & Bookmarks, and Update Checker (`nova_desktop_features.py`).

### 3. ⚙️ `nova_platform/` Core Engine
* **Modular Local Platform:** Dedicated modules for SQLite persistence (`db.py`), local RAG (`rag_engine.py`), OS automation (`os_automation.py`), sandboxed dev execution (`dev_sandbox.py`), intelligence routing (`intelligence_router.py`), model adapters (`model_adapter.py`), connectors (`connectors_watch.py`), security operations (`security_ops.py`), and API routing (`router_api.py`).

### 4. 🎯 4 Core Execution Modes & Coder Specialist
* **Strict 4-Mode Selector:** `Auto`, `Browser`, `Desktop`, and `Coder` modes in the prompt bar.
* **Coder Specialist & Code Indexer:** Deep workspace indexing (`code_indexer.py`), AST syntax validation, and 3-stage permission controls.

### 5. 🎙️ Smarter Voice & Audio Pipeline
* **Auto Mode Priority:** Prioritizes browser `SpeechRecognition` whenever available, with automatic fallback to local Voicebox Whisper transcription and improved utterance grace timing.
* **Wake Word & Audio Cues:** Local wake-word detection (`wakeWordDetector.js`) and synthesized UI audio cues (`novaAudioCue.js`).

### 6. 🎨 Themes, Command Palette & Rich Chat UI
* **Themes & Visuals:** `NOVA Bronze`, `Solar`, and `Cinematic UI` styles, plus `CommandPaletteModal` (`Ctrl+K`).
* **Rich Chat Components:** `LivePreviewSandbox`, `InteractiveBlocks`, and `ExportChatModal`.

---

# ⬇️ Installation & Setup

## 1. System Requirements
- **Operating system:** Windows 10 22H2 (64-bit) or Windows 11 (64-bit)
- **Memory:** 16 GB RAM minimum (32 GB recommended for local Ollama + browser automation)
- **Storage:** 20 GB free space
- **Runtime:** Python 3.11+, Node.js 20+ LTS, Microsoft Edge WebView2 Runtime (built into Windows 11)

## 2. Clone / Download the Release
1. Visit the [NOVA GitHub Releases page](https://github.com/patilomkar7570/NOVA-AI-Agent/releases).
2. Download **Beta 0.7 / `v0.7.0-beta`** (source archive or `NOVA-Desktop-Setup-0.7.0-beta.exe`).
3. Extract to a writable folder (e.g., `C:\NOVA-AI-Agent`).

## 3. Install Python Environment
```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## 4. Install Frontend Dependencies & Build
```powershell
cd frontend
npm install
npm run build
cd ..
```

## 5. Local / Cloud Models
- **Local (Ollama):** Install Ollama for Windows and pull `qwen3:1.7b` / `qwen3:8b`.
- **Cloud (Optional Google Gemini):** Add your API key inside **Settings → Models & AI** (stored locally in gitignored `nova_model_settings.json`).

## 6. Launching NOVA
- **Desktop App:** Run `.\Launch-NOVA-Desktop.bat` (or `.\.venv\Scripts\python.exe launch_nova_desktop.py`).
- **Portable Web Mode:** Run `.\Startup-Portable.bat`.

---

# 🧩 Important Project Files

- `launch_nova_desktop.py` / `Launch-NOVA-Desktop.bat` — Standalone desktop app entry point.
- `nova_orchestrator.py` — Backend/frontend/desktop process manager & watchdog.
- `nova_desktop_window.py` & `nova_desktop_companion.py` — WebView2 desktop shell & transparent overlay companions.
- `nova_desktop_features.py` — Backend endpoints for Assistant Hub & desktop utilities.
- `nova_platform/` — Modular local platform engine (`db.py`, `rag_engine.py`, `os_automation.py`, `dev_sandbox.py`, `intelligence_router.py`, `model_adapter.py`, `connectors_watch.py`, `security_ops.py`, `router_api.py`).
- `api.py` & `agent.py` — FastAPI server & core agent orchestration runtime.
- `nova_agents/` — Multi-agent specialists (`browser_agent.py`, `computer_agent.py`, `coder_agent.py`, `chat_agent.py`, `research_agent.py`), `planner.py`, `orchestrator.py`, `code_indexer.py`, `intelligence.py`, `power_tools.py`, `security_helpers.py`.
- `frontend/src/` — React 19 + Vite UI (`components/hub/`, `components/desktop/`, `components/chat/`, `components/palette/`, `voice/`, `services/`).
- `installer/` — Inno Setup packaging script (`NOVA_Setup.iss`) & launcher stub (`nova_launcher_stub.py`).

---

# 📜 Licensing & Attribution

- **NOVA Core Code:** Licensed under the [PolyForm Noncommercial 1.0.0 License](LICENSE).
- **Third-Party Components:** See [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md) and [`LICENSES/`](LICENSES/).

---

**NOVA Beta 0.7 — Standalone Desktop App, Assistant Hub & Platform Engine**  
*Sovereign AI for Windows. Local-first, voice-ready, and desktop-native.*
