# XoProse — Architecture & Module Reference

**App Name:** XoProse  
**Default Hotkey:** `Ctrl + Win` (Push-to-Talk & Toggle, configurable in Settings)  
**Primary Languages:** **English (British)** + **Urdu (`اردو`)** multilingual support (configurable in Settings)  
**Design Aesthetic:** Dual theme — **Warm Editorial Light** (alabaster canvas, serif display headings, deep anodized teal accents) + **Machined Obsidian Dark**, paired with a non-focus-stealing **native PySide6 floating pill HUD** at bottom-centre.  
**Core Capabilities:** Zero-telemetry desktop + mobile voice-to-prose engine with filler-word removal (`um`, `uh`, `er`, `like`, `you know`), mid-sentence self-correction resolution, smart paragraph/list formatting, **1-hotkey Transforms** (*Polish* `Win+Alt+1`, *Prompt Engineer* `Win+Alt+2`), **Scratchpad**, and situational context awareness.

---

## Architecture Overview

```mermaid
flowchart LR
    subgraph Desktop["XoProse Desktop Daemon (Python + FastAPI + SQLite)"]
        HK["Global Hotkeys (Ctrl+Win, Win+Alt+1/2) + Tray"]
        CTX["Situational Context Engine (App, Selection, Privacy)"]
        AUD["Audio Capture + Auto-Mute + Chimes + 9-Bar Metering"]
        STT["Hybrid Multilingual STT (faster-whisper int8 / Groq / Gemini / OpenAI)"]
        CLN["Smart Prose Cleanup + British EN/Urdu + Transforms + 4-Way Intent Router"]
        API["Local HTTP + WebSocket Server"]
    end

    subgraph HUD["Native Floating Pill (PySide6)"]
        PILL["Idle Capsule <-> × Cancel | 9-Bar Waveform | ✓ Confirm + Context Badge"]
    end

    subgraph Web["React + Vite + Tailwind App (Light & Dark Themes)"]
        P5["Page 1: Home, Dictations & Insights"]
        P6["Page 2: History & Diff Inspector"]
        P7["Page 3: Style Modes, Transforms & Privacy"]
        P8["Page 4: Dictionary, Snippets, Scratchpad & Data Portability"]
        P9["Page 5: Settings (General, System, Engines, Hotkeys)"]
        P10["Page 6: Mobile Phone PWA & Remote Mic"]
    end

    HK --> CTX --> AUD --> STT --> CLN --> API
    API <--> HUD
    API <--> Web
```

---

## Module Breakdown

### 1. Core Audio, Hybrid Multilingual STT & Smart Prose Engine (`backend/app/`)
- **Audio Pipeline (`audio.py`)**: 16kHz mono low-latency capture, 30fps 9-bar symmetrical FFT waveform metering, automatic silence trimming (VAD), quiet-room gain boost, subtle acoustic chimes, and optional **Mute system audio while dictating** (`pycaw`).
- **Hybrid Multilingual STT (`stt.py`)**: Local `faster-whisper` multilingual model (`base`/`small`/`turbo` CPU `int8`) + optional BYOK adapters (**Groq**, **Grok**, **Gemini**, **OpenAI**) with automatic offline fallback and seamless **English (British) + Urdu** code-switching.
- **Smart Cleanup, Layout & Transforms (`cleanup.py`)**:
  - Removes spoken fillers and immediate stutters.
  - Enforces **British English** spelling and punctuation when dictating in English.
  - Resolves mid-sentence self-corrections (*"meet at 3—actually make it 4:30"* → *"meet at 4:30"*).
  - Formats spoken lists and multi-paragraph prose cleanly.
  - **Built-in & Custom Transforms**: *Polish* (`Win+Alt+1`), *Prompt Engineer* (`Win+Alt+2`), plus optional *Auto Apply After Dictation*.
  - **4-Way Intent Router**: Dictate, Select-and-Speak Inline Edit, `<5ms` Local Snippet Expansion, and Quick Ask.

### 2. Situational Context Engine & Global Hotkeys (`hotkeys.py`, `context_engine.py`)
- **Windows Global Hotkey Hook (`hotkeys.py`)**: Low-level `WH_KEYBOARD_LL` hook supporting **`Ctrl + Win`** without opening the Windows Start Menu, plus Transform hotkeys (`Win+Alt+1`, `Win+Alt+2`), Push-to-Talk, and Toggle Mode.
- **Situational Context Engine (`context_engine.py`)**:
  - Captures active process and window title (`win32gui` / `psutil`) in `<5ms` to select the matching Style Mode (Coding / AI Prompts, Email, Work messages, Personal messages, Documents, Other).
  - Enforces the **Privacy Blocklist** (1Password, Bitwarden, KeePass, Incognito/InPrivate) by stripping window context and forcing 100% local processing.
  - Safely snapshots and restores the Windows clipboard during Select-and-Speak and instant auto-paste.

### 3. Native Floating Pill HUD, System Tray & Unified Launcher (`hud.py`, `tray.py`, `launcher.py`)
- **Floating Pill (`hud.py`)**: Frameless, always-on-top PySide6 capsule at bottom-centre with `WS_EX_NOACTIVATE` so it never steals keyboard focus from your target editor.
- **System Tray (`tray.py`) & Unified Launcher (`launcher.py`)**: Single-process Windows daemon launched silently via `start_xoprose.vbs`, protected by a named Win32 mutex (`Local\XoProseUnifiedDaemonMutex`), with optional Windows login startup (`HKCU\Software\Microsoft\Windows\CurrentVersion\Run\XoProse`).

### 4. Local SQLite Database, REST/WebSocket API & Dashboard (`database.py`, `main.py`, `routes.py`, `frontend/`)
- **100% Local Storage (`backend/data/xoprose.db`)**: Stores settings, dictation history, personal/shared dictionary, voice snippets, style modes, custom transforms, scratchpad notes, and post-paste phrase coaching locally in SQLite WAL mode.
- **User Data Portability (`library_migration.py`)**: Supports CSV/JSON/line bulk imports, style bootstrapping from writing samples, portable `.json` Context Packs, and an optional strictly read-only (`?mode=ro`) local SQLite import utility for users migrating personal vocabulary and notes from Wispr Flow *(independent data-portability tool; XoProse is not affiliated with or endorsed by Wispr Flow)*.
- **Mobile Companion PWA (`frontend/src/pages/MobileCompanionPage.tsx`)**: Pairs over local Wi-Fi via QR code as a live **Desktop Remote Mic**, or runs standalone on 4G/5G using browser-local BYOK keys.
