# XoProse

**Raw speech goes in; finished prose comes out.**  
Website: [xoprose.co.uk](https://xoprose.co.uk)

**XoProse** is a local-first, zero-telemetry Windows & Mobile voice-to-prose engine featuring **English** and **multilingual** dictation (including Urdu and 90+ Whisper languages), automatic filler and mid-sentence self-correction cleanup, 1-hotkey transforms, a non-focus-stealing **Floating Pill HUD**, and a **Warm Editorial Light / Dark** dashboard backed by local SQLite (`backend/data/xoprose.db`).

---

## Key Capabilities

- **Unlimited Hybrid Engine:** Run 100% offline with local `faster-whisper` (`int8` CPU) or pair with your own BYOK keys (**Groq**, **Grok**, **Gemini**, **OpenAI**) with automatic offline fallback and zero artificial word caps.
- **Finished Prose, Not Raw Transcripts:** Strips spoken fillers (`um`, `uh`, `er`, `like`, `you know`), resolves mid-sentence self-corrections (*"meet at 3—actually make it 4:30"* → *"meet at 4:30"*), formats spoken lists/paragraphs, and preserves your chosen **English** and **multilingual** phrasing naturally.
- **6-Layer Situational Context & Privacy Blocklist:** Detects the active Windows app in `<5ms` to apply per-category Style Modes (*Coding / AI Prompts*, *Email*, *Work messages*, *Personal messages*) while automatically forcing **100% Local-Only Mode** inside password managers and private browser windows.
- **4-Way Intent Router:** Seamlessly handles *Dictation*, *Select-and-Speak Inline Editing* of highlighted text, *`<5ms` Voice Snippets*, and *Quick Ask* HUD cards.
- **Cross-Device Mobile PWA:** Scan a LAN QR code to turn your phone into a live **Desktop Remote Mic** over Wi-Fi, or deploy `frontend/dist` statically for standalone 4G/5G BYOK dictation.

---

## Quick Start (Windows From Source)

### 1-Click Automated Setup (Recommended)
Run from PowerShell inside the downloaded/cloned repository root:
```powershell
powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1
```
This checks for **Python 3.12+** and **Node.js 18+** (offering to install them via `winget` if missing), creates `backend/.venv`, installs Python & npm dependencies, builds `frontend/dist`, generates PWA icons, and installs your Desktop & Start Menu shortcuts. *(Pass `-Launch` to start XoProse immediately after setup.)*

### Manual Setup (Optional)

#### 1. Backend Setup (Python 3.12+)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
```

### 2. Build the Production Dashboard & PWA Assets
```powershell
cd ..\frontend
npm install
npm run build
cd ..
.\backend\.venv\Scripts\python.exe scripts\generate_pwa_icons.py
```

### 3. 1-Click Silent Windows Startup & Shortcuts
Double-click **`start_xoprose.vbs`** in the repository root to launch XoProse silently (zero console windows) via `pythonw.exe -m app.launcher`. It starts:
- Unified FastAPI + WebSocket + production SPA server on `:8765` (`http://127.0.0.1:8765`)
- Native Windows System Tray & non-focus-stealing Floating Pill HUD
- Global hotkey listener & Situational Context Engine

*(For console logs during debugging, run `start_xoprose_desktop.bat` instead.)*

To install **XoProse** shortcuts on your Windows Desktop and Start Menu (using `scripts\xoprose.ico`):
```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_desktop_shortcut.ps1
```
Optional flags: `-DesktopOnly`, `-StartMenuOnly`, `-Uninstall`. You can also toggle **Launch app at login** from the System Tray or Dashboard Settings.

---

## Global Hotkeys

| Hotkey | Action |
| :--- | :--- |
| `Ctrl + Win` | **Dictate** (Push-to-Talk & Toggle, without opening the Windows Start Menu) |
| `Win + Alt + 1` | **Polish** transform |
| `Win + Alt + 2` | **Prompt Engineer** transform |

---

## LAN QR Mobile Remote Mic Pairing

1. Start XoProse and open `http://127.0.0.1:8765` → **Mobile**.
2. Scan the **LAN QR code** from your phone on the same Wi-Fi network to pair `/mobile` as a **Remote Mic** (instant clipboard copy or live paste into your focused PC window).

### Optional Local HTTPS Setup (Required by Mobile Browsers for Mic Access)
Mobile browsers block `navigator.mediaDevices.getUserMedia` on plain `http://<LAN-IP>`. To enable microphone capture over LAN:
```powershell
powershell -ExecutionPolicy Bypass -File scripts\generate_lan_cert.ps1
$env:XOPROSE_HTTPS = "1"
```
*(Set `$env:XOPROSE_API_TLS = "1"` as well if serving unified TLS directly from Uvicorn on `:8765`.)* See [docs/mobile_pwa_https_and_deploy.md](docs/mobile_pwa_https_and_deploy.md) for full details.

---

## Static Cloud Deployment (`frontend/dist`) — Standalone BYOK Mode

To use XoProse on 4G/5G without your desktop running (or to share the web app with colleagues):
```powershell
cd frontend
npm run build
```
`frontend/dist` includes SPA routing fallbacks out of the box for **Vercel** (`frontend/vercel.json`), **Cloudflare Pages / Netlify** (`frontend/public/_redirects`), and **GitHub Pages** (`dist/404.html`). When no desktop daemon is reachable, `/mobile` automatically enters **Standalone BYOK Mode** with API keys stored exclusively in browser `localStorage`.

---

## Documentation, Security & Governance

- **Architecture & Modules:** [docs/xoprose_implementation_plan.md](docs/xoprose_implementation_plan.md) & [docs/voice_agent_blueprint.md](docs/voice_agent_blueprint.md)
- **Visual Identity:** [docs/brand-guidelines.md](docs/brand-guidelines.md)
- **Security & Win32 Hook Transparency:** [SECURITY.md](SECURITY.md)
- **Privacy Architecture:** [PRIVACY.md](PRIVACY.md)

### Project Governance & Support Policy
XoProse is shared openly in good faith as an open-source tool. Issues and pull requests are reviewed periodically on a best-effort basis, with no guaranteed support SLA or commercial warranty.

---

## Licence & Attribution

Copyright © 2026 **Zohaib Qureshi** ([xoprose.co.uk](https://xoprose.co.uk)).

Licensed under the **Apache License, Version 2.0** — see [LICENSE](LICENSE) and [NOTICE](NOTICE) for full terms, trade mark reservations, and third-party open-source notices.
