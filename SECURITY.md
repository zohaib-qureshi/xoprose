# Security Policy & Windows OS Transparency

## Reporting a Vulnerability

Please **do not** report security vulnerabilities through public GitHub issues. Instead, use **GitHub Private Vulnerability Reporting** (`Security` tab → `Report a vulnerability` on this repository) so findings can be reviewed responsibly.

---

## Why XoProse Uses Low-Level Windows APIs (Transparency Note)

Because XoProse is a system-wide desktop dictation and cursor-paste utility, its Python source code uses standard Win32 APIs that security scanners sometimes inspect closely. Every call is open source and auditable in `backend/app/`:

1. **Global Hotkey Hook (`WH_KEYBOARD_LL` in [`backend/app/hotkeys.py`](backend/app/hotkeys.py))**
   - **Why it is used:** Standard `RegisterHotKey` cannot cleanly intercept **`Ctrl + Win`** on Windows without simultaneously popping open the Windows Start Menu. A low-level hook allows XoProse to suppress the Start Menu popup **only** when `Ctrl + Win` (or configured dictation/transform hotkeys) is pressed.
   - **What it never does:** XoProse **never** logs, stores, or transmits general keystrokes. Unmatched keys pass straight through to Windows immediately (`CallNextHookEx`).

2. **Active Window Context & Privacy Blocklist ([`backend/app/context_engine.py`](backend/app/context_engine.py))**
   - **Why it is used:** Reads the foreground process name and window title (`win32gui` / `psutil`) locally in `<5ms` to select your configured Style Mode (e.g., *Coding / AI Prompts* in VS Code vs. *Email* in Outlook).
   - **Built-in Privacy Blocklist:** When a password manager or private browser window is focused (`1Password`, `Bitwarden`, `KeePass`, `Incognito`, `InPrivate`), XoProse automatically strips window context and forces **100% Local-Only Mode** so nothing leaves your machine.

3. **Clipboard-Safe Paste & Inline Selection ([`backend/app/context_engine.py`](backend/app/context_engine.py))**
   - **Why it is used:** Snapshots your current clipboard, pastes cleaned prose at the active cursor (`Ctrl + V` tagged with `XOPROSE_INJECTED_EXTRA_INFO`), and restores your original clipboard contents afterward.

4. **Windowless Launcher ([`start_xoprose.vbs`](start_xoprose.vbs))**
   - Launches `pythonw.exe -m app.launcher` without keeping an empty Command Prompt window open on your taskbar. If your corporate endpoint protection blocks `.vbs` scripts, you can launch directly via `backend\.venv\Scripts\python.exe -m app.launcher` or `start_xoprose_desktop.bat`.

---

## Local Network Security (LAN Mobile Pairing)

- When running on untrusted public Wi-Fi (cafés, airports, hotels), ensure Windows Firewall restricts port `8765` to **Private Networks** only, or run with `--host 127.0.0.1` unless actively pairing your phone over trusted home/office Wi-Fi.
- For LAN microphone access on mobile browsers, generate local-only TLS certificates in git-ignored `certs/` via [`scripts/generate_lan_cert.ps1`](scripts/generate_lan_cert.ps1). Never commit contents of `certs/` or `.env` files.
