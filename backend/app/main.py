"""Unified FastAPI HTTP + WebSocket server for XoProse (Phase 4)."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import json
import logging
import mimetypes
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import ValidationError

from app.database import APP_NAME, APP_VERSION, init_db
from app.routes import api_router, process_remote_mic_push
from app.schemas import MobileRemoteMicPushRequest
from app.ws_hub import utc_now_iso, ws_hub

logger = logging.getLogger(__name__)

# Guarantee consistent asset MIME types across Windows registry configurations
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("application/javascript", ".mjs")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("application/manifest+json", ".webmanifest")

FRONTEND_DIST_DIR = Path(__file__).resolve().parents[2] / "frontend" / "dist"

# Allow Vite dev server and any RFC1918 LAN origin (phones/tablets on local Wi-Fi)
LAN_ORIGIN_REGEX = (
    r"^https?://("
    r"localhost|127\.0\.0\.1|"
    r"10\.\d{1,3}\.\d{1,3}\.\d{1,3}|"
    r"172\.(1[6-9]|2\d|3[0-1])\.\d{1,3}\.\d{1,3}|"
    r"192\.168\.\d{1,3}\.\d{1,3}"
    r")(:\d+)?$"
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Ensure SQLite database and default seeds exist and register event loop for WS broadcasts."""
    init_db()
    try:
        ws_hub.set_event_loop(asyncio.get_running_loop())
    except RuntimeError:
        ws_hub.set_event_loop(None)
    yield
    ws_hub.set_event_loop(None)


app = FastAPI(
    title=f"{APP_NAME} Local API",
    version=APP_VERSION,
    lifespan=lifespan,
    telemetry={"tracing": False, "metrics": False, "logs": False},
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
        "http://localhost:8765",
        "http://127.0.0.1:8765",
    ],
    allow_origin_regex=LAN_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    """Real-time sync hub for daemon state, audio levels, dictations, and settings/data updates."""
    await ws_hub.connect(websocket)
    try:
        while True:
            raw_text = await websocket.receive_text()
            try:
                raw: Any = json.loads(raw_text)
            except json.JSONDecodeError:
                await websocket.send_json(
                    {
                        "type": "error",
                        "timestamp": utc_now_iso(),
                        "payload": {"detail": "Invalid JSON message."},
                    }
                )
                continue

            if not isinstance(raw, dict):
                await websocket.send_json(
                    {
                        "type": "error",
                        "timestamp": utc_now_iso(),
                        "payload": {"detail": "WebSocket message must be a JSON object."},
                    }
                )
                continue

            msg_type = str(raw.get("type", "")).strip().lower()
            if msg_type == "ping":
                await websocket.send_json({"type": "pong", "timestamp": utc_now_iso(), "payload": {}})
            elif msg_type == "get_status":
                await websocket.send_json(
                    {
                        "type": "status_snapshot",
                        "timestamp": utc_now_iso(),
                        "payload": ws_hub.get_status_payload(),
                    }
                )
            elif msg_type == "dictation_start":
                raw_transform = raw.get("pending_transform")
                raw_badge = raw.get("context_badge")
                pending_transform = raw_transform.strip() if isinstance(raw_transform, str) and raw_transform.strip() else None
                context_badge = raw_badge.strip() if isinstance(raw_badge, str) and raw_badge.strip() else None
                await ws_hub.start_dictation(
                    pending_transform=pending_transform,
                    context_badge=context_badge,
                )
            elif msg_type == "dictation_stop":
                await ws_hub.stop_dictation()
            elif msg_type == "dictation_cancel":
                await ws_hub.cancel_dictation()
            elif msg_type == "remote_mic_text":
                raw_payload = raw.get("payload") if isinstance(raw.get("payload"), dict) else raw
                try:
                    push_req = MobileRemoteMicPushRequest.model_validate(
                        {
                            "raw_text": raw_payload.get("raw_text", ""),
                            "cleaned_text": raw_payload.get("cleaned_text"),
                            "source_device": raw_payload.get("source_device", "mobile"),
                            "app_name": raw_payload.get("app_name", "XoProse Mobile"),
                            "window_title": raw_payload.get("window_title", ""),
                            "category": raw_payload.get("category", "Other"),
                            "mode_name": raw_payload.get("mode_name", ""),
                            "transform_name": raw_payload.get("transform_name"),
                            "language": raw_payload.get("language", ""),
                            "engine": raw_payload.get("engine", ""),
                            "duration_ms": raw_payload.get("duration_ms", 0),
                            "latency_ms": raw_payload.get("latency_ms", 0),
                            "desktop_action": raw_payload.get("desktop_action", "none"),
                            "skip_cleanup": bool(raw_payload.get("skip_cleanup", False)),
                            "save_history": bool(raw_payload.get("save_history", True)),
                            "force_local": bool(raw_payload.get("force_local", False)),
                            "pairing_token": raw_payload.get("pairing_token"),
                        }
                    )
                    ack_result = await process_remote_mic_push(app, push_req)
                    await websocket.send_json(
                        {
                            "type": "remote_mic_ack",
                            "timestamp": utc_now_iso(),
                            "payload": ack_result,
                        }
                    )
                except (ValidationError, HTTPException) as exc:
                    detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
                    await websocket.send_json(
                        {
                            "type": "error",
                            "timestamp": utc_now_iso(),
                            "payload": {"detail": detail},
                        }
                    )
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.debug("WebSocket closed with error: %s", exc)
    finally:
        ws_hub.disconnect(websocket)


def get_frontend_dist_dir() -> Path:
    """Resolve the built React SPA directory (`frontend/dist`), allowing state/env overrides."""
    state_override = getattr(app.state, "frontend_dist_dir", None)
    if state_override is not None:
        return Path(state_override)
    env_override = os.environ.get("XOPROSE_FRONTEND_DIST", "").strip()
    if env_override:
        return Path(env_override)
    return FRONTEND_DIST_DIR


@app.api_route("/{full_path:path}", methods=["GET", "HEAD"], include_in_schema=False)
async def serve_frontend_spa(full_path: str) -> FileResponse:
    """Serve static production assets from `frontend/dist` with SPA `index.html` fallback."""
    normalized = full_path.strip("/")
    if (
        normalized == "api"
        or normalized.startswith("api/")
        or normalized == "ws"
        or normalized.startswith("ws/")
    ):
        raise HTTPException(status_code=404, detail="Not Found")

    dist_dir = get_frontend_dist_dir()
    index_file = dist_dir / "index.html"
    if not index_file.is_file():
        raise HTTPException(
            status_code=404,
            detail="Frontend production bundle not found. Run 'npm run build' in frontend/.",
        )

    if normalized:
        try:
            dist_resolved = dist_dir.resolve()
            candidate = (dist_resolved / normalized).resolve()
            if candidate.is_relative_to(dist_resolved) and candidate.is_file():
                return FileResponse(candidate)
        except OSError:
            pass

    return FileResponse(index_file, media_type="text/html")


if __name__ == "__main__":
    import uvicorn

    # Optional local-only TLS (XOPROSE_API_TLS=1 + certs from scripts/generate_lan_cert.ps1).
    _repo_certs = os.path.join(os.path.dirname(__file__), "..", "..", "certs")
    _ssl: dict[str, str] = {}
    if os.environ.get("XOPROSE_API_TLS", "").strip().lower() in {"1", "true", "yes", "on"}:
        _cert = os.environ.get("XOPROSE_SSL_CERTFILE", os.path.join(_repo_certs, "xoprose-lan.pem"))
        _key = os.environ.get("XOPROSE_SSL_KEYFILE", os.path.join(_repo_certs, "xoprose-lan-key.pem"))
        if os.path.exists(_cert) and os.path.exists(_key):
            _ssl = {"ssl_certfile": _cert, "ssl_keyfile": _key}
    uvicorn.run("app.main:app", host="0.0.0.0", port=8765, reload=False, **_ssl)
