# Situational & Context Awareness Blueprint: XoProse Voice Agent

Architectural blueprint for **XoProse** — a local-first, cross-device (Windows Desktop + Mobile PWA) voice-to-prose engine with **zero usage caps** and **zero telemetry**.

---

## 1. Design Principles vs. Cloud-Only Dictation Tools

| Dimension | Typical Cloud Dictation SaaS | XoProse Architecture |
| :--- | :--- | :--- |
| **Usage Limits & Cost** | Weekly word caps, recurring subscriptions, and no offline fallback. | **Hybrid Engine**: CPU-optimised local Whisper (`faster-whisper` `int8`) + optional BYOK (Groq / Gemini / OpenAI) with automatic offline fallback. |
| **Privacy & Context Trust** | Active-window titles and transcripts routed through vendor servers. | **Transparent, Local-First Context**: Live HUD pill shows exact attached context (e.g. `VS Code • app.ts`), enforces per-app privacy blocklists (1Password, Bitwarden, Incognito), and supports 100% Local-Only Mode. |
| **Desktop Footprint** | Heavy bundled browser runtimes idling at 600–800 MB RAM. | **Thin Native Daemon + On-Demand Web UI**: Lightweight Python FastAPI daemon + native PySide6 floating pill; full dashboard opens only when needed. |
| **Beyond Raw Transcription** | One-way speech-to-text; limited inline editing or intent routing. | **4-Way Intent Router**: Automatically distinguishes *Dictation*, *Select-and-Speak Inline Edit*, *`<5ms` Snippet Trigger*, and *Quick Ask*. |
| **Cross-Device Continuity** | Syncs static account settings rather than live cursor workflows. | **Phone-as-Remote-Mic**: Speak into your phone over LAN Wi-Fi → instant copy to PC clipboard, synced history, or live cursor paste via WebSocket. |
| **Sharing & Portability** | Closed ecosystems requiring paid team seats. | **Open Portability**: Static PWA deployment (browser-local BYOK) + portable `.json` Context Pack export/import. |

---

## 2. The 6-Layer Situational Context Stack

Every trigger assembles a lightweight **Context Envelope** locally in `<25ms` before cleanup and routing:

```mermaid
flowchart TD
    A["Audio Capture + Silero VAD"] --> B["Hybrid STT: faster-whisper int8 CPU / BYOK Groq, Gemini, OpenAI"]
    C["6-Layer Context Envelope"] --> D["Intent Router + Smart Cleanup"]
    B --> D
    D --> E["Dictate: Paste at Cursor"]
    D --> F["Edit: Replace Selected Text"]
    D --> G["Snippet: Instant Macro Expansion"]
    D --> H["Quick Ask: Floating HUD Answer"]
```

1. **Active App & Window Title Awareness**: Uses Windows `win32gui` / `psutil` to adapt formatting per application (VS Code → technical/backticks; Terminal → shell-friendly; Slack/WhatsApp → concise/casual; Gmail/Outlook → structured British prose). Includes an automatic **Privacy Blocklist** (password managers, private browsing) that strips context and forces local-only processing.
2. **Selected Text & Clipboard Safety**: Safely snapshots clipboard contents, checks whether text is highlighted, and restores the original clipboard cleanly. Highlighted text automatically activates **Select-and-Speak Inline Edit Mode** (e.g., highlight a paragraph and say *"make this shorter and bulleted"*).
3. **4-Way Semantic Intent Router**:
   - **Dictate**: Strips fillers (*um, uh, er, like*), resolves mid-sentence self-corrections (*"meet at 3—actually make it 4:30"* → *"meet at 4:30"*), and enforces **British English** spelling or **Urdu (`اردو`)** script naturally.
   - **Inline Edit**: Transforms highlighted text according to your spoken instruction.
   - **Snippet / Macro**: Instant `<5ms` local phrase expansion (*"my sign off"*).
   - **Quick Ask**: Dedicated prefix (*"Ask AI: ..."* or *"Hey XoProse: ..."*) displays a concise answer card above the floating HUD with 1-click Copy/Paste.
4. **Personal & Domain Memory (SQLite)**: Custom dictionary terms injected directly into Whisper's `initial_prompt` (improving recognition of names, acronyms, and brand vocabulary prior to LLM cleanup), per-app style modes, and 100% locally computed usage insights.
5. **Environmental & Device Awareness**: Silence trimming cuts latency and prevents Whisper silence hallucinations; quiet-room RMS gain boost helps soft-spoken dictation; automatic offline fallback keeps dictation working if a network connection drops.
6. **Cross-Device Continuity**: Scan a LAN QR code in the Desktop Dashboard from your phone to pair the **Mobile PWA** for **Remote Mic → Desktop Paste** over local Wi-Fi.

---

## 3. Product Architecture (Desktop + Phone + Shareable PWA)

```mermaid
flowchart LR
    subgraph Desktop["Windows Desktop Daemon (Python + FastAPI + SQLite)"]
        HK["Global Hotkey + System Tray"]
        CTX["Context Engine (win32gui + Clipboard)"]
        STT["Hybrid STT + VAD"]
        LLM["Intent Router + Smart Prose Cleanup"]
        API["Local HTTP + WebSocket Server"]
    end

    subgraph UI["Shared React + Vite + Tailwind Frontend"]
        HUD["Native PySide6 Floating Pill HUD"]
        DASH["Warm Editorial Dashboard"]
        PWA["Mobile Phone PWA (LAN Paired OR Standalone BYOK)"]
    end

    HK --> CTX --> STT --> LLM --> API
    API <--> HUD
    API <--> DASH
    API <--> PWA
```

> [!TIP]
> **Sharing With Colleagues & Teams:**
> - **Standalone Browser / Phone PWA**: Deploy `frontend/dist` statically (Vercel, Cloudflare Pages, Netlify, or GitHub Pages). Users paste their own Groq or Gemini API key (stored exclusively in their browser's `localStorage`) and dictate immediately.
> - **Desktop Power Users**: Run the local Windows daemon (`start_xoprose.vbs`) for global hotkeys (`Ctrl + Win`), non-focus-stealing cursor paste, active-window context, and 100% offline Whisper.
> - **Portable Context Packs**: Export and import Dictionaries, Snippets, Style Modes, and Transforms as a single `.json` file.
