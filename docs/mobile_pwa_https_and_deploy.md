# Mobile PWA: real-device HTTPS, static deploy & manual checklist

## 1. Local HTTPS on the LAN (zero telemetry, local-only)

Phones block `getUserMedia` on `http://<LAN-IP>`; use HTTPS.

1. `powershell -File scripts\generate_lan_cert.ps1` (uses mkcert if present, else OpenSSL self-signed). Output goes to git-ignored `certs/`.
   - mkcert: install `mkcert -CAROOT\rootCA.pem` on the phone to avoid warnings. Self-signed: accept the warning once.
2. Start the API: `backend\.venv\Scripts\python.exe -m app.main` (from `backend`).
3. Start the frontend with HTTPS: `set XOPROSE_HTTPS=1` (PowerShell: `$env:XOPROSE_HTTPS=1`) then `npm run dev` in `frontend/`.
   Vite serves `https://<LAN-IP>:5173` and proxies `/api` + `/ws` to the API, so there is no mixed content.
4. Open the Desktop dashboard via `https://<LAN-IP>:5173` → Mobile page → scan the QR.

Environment variables

| Variable | Effect |
|---|---|
| `XOPROSE_HTTPS=1` | Pairing URLs use `https`/`wss`; Vite serves TLS |
| `XOPROSE_API_TLS=1` | Also serve uvicorn over TLS; `api_url` points at `https://<LAN-IP>:8765` |
| `XOPROSE_FRONTEND_PORT` | Explicit frontend port (default: Origin/Referer, else 5173) |
| `XOPROSE_SSL_CERTFILE` / `XOPROSE_SSL_KEYFILE` | Custom cert paths |

Pairing API is backward compatible: existing fields are unchanged; `scheme` is added. Resolution order for the port: `?frontend_port=` > `XOPROSE_FRONTEND_PORT` > Origin/Referer > 5173.

## 2. Static deploy (Standalone BYOK)

`npm run build` → `frontend/dist`. SPA rewrites: `frontend/vercel.json` (Vercel), `public/_redirects` (Cloudflare Pages / Netlify), `dist/404.html` copy (GitHub Pages, via `postbuild`). With no reachable daemon, `/mobile` defaults to Standalone BYOK. The service worker never touches `/api`, `/ws`, cross-origin requests, or Groq/Google hosts. API keys stay in `localStorage` only.

## 3. Manual checklist (physical phone required; NOT verified automatically)

- [ ] Phone on same Wi-Fi opens the HTTPS dashboard/QR link without a certificate block
- [ ] QR scan over Wi-Fi opens `/mobile` and pairs (status shows Connected)
- [ ] Microphone permission prompt appears; recording a voice note works (Android Chrome, iOS Safari)
- [ ] Transcript is clean in British English and Urdu
- [ ] Remote Mic handoff: copy to PC clipboard works
- [ ] Remote Mic handoff: live paste lands in a focused PC window (Notepad, browser)
- [ ] Wake lock keeps the screen on while recording
- [ ] "Add to Home Screen" installs the PWA; launches standalone
- [ ] Deployed static site on 4G/5G: Standalone BYOK with own Groq/Gemini key transcribes
- [ ] After a deploy, `/mobile` reloaded directly returns the app (no 404)

- [x] `/mobile` visual check in Light and Dark Mode (verified in browser on `http://127.0.0.1:4173/mobile`: HTTP 200, no console errors, Warm Editorial Light and Dark Mode legible, Paired Desktop LAN active when backend daemon is running)
