# Privacy Architecture & User Responsibilities

XoProse is engineered around **100% local ownership** of your voice, vocabulary, and writing history.

## 1. Zero Telemetry & Local Storage
- **No Analytics or Phone-Home:** XoProse contains zero telemetry SDKs, crash beacons, or background tracking requests. FastAPI telemetry is explicitly disabled in [`backend/app/main.py`](backend/app/main.py).
- **On-Device SQLite Database:** All dictation history, custom dictionary entries, voice snippets, style modes, transforms, and scratchpad notes are stored locally on your machine in `backend/data/xoprose.db` (excluded from Git via [`.gitignore`](.gitignore)).
- **Read-Only Data Portability:** When using the optional local migration wizard, source SQLite files are opened strictly in immutable read-only URI mode (`?mode=ro`) inside a temporary copy and are never modified.

## 2. Local Whisper vs. Optional BYOK Cloud Providers
- **100% Local Mode:** Using `faster-whisper` (`int8` CPU) and local rule-based prose cleanup, audio and text never leave your computer. You can enforce **100% Local-Only Mode** globally in Settings at any time.
- **Privacy Blocklist Enforcement:** Even in Hybrid mode, focusing a window matching your Privacy Blocklist (such as `1Password`, `Bitwarden`, `KeePass`, `Incognito`, or `InPrivate`) automatically strips window titles and forces offline local processing.
- **Bring Your Own Key (BYOK):** If you choose to configure your own API key for **Groq**, **Grok (xAI)**, **Google Gemini**, or **OpenAI** (either in Desktop Settings or in the Standalone Mobile PWA's browser `localStorage`), audio/transcript requests are sent directly from your device to that provider's API endpoint and are governed by that provider's privacy policy and terms of service.

## 3. Lawful Recording & Consent Notice
Users are solely responsible for complying with applicable local laws (including UK GDPR, data-protection rules, and workplace recording policies) and obtaining any required consent before recording or transcribing conversations involving third parties.
