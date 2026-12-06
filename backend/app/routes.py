"""Unified REST API routers for XoProse (Phase 4)."""

from __future__ import annotations

import asyncio
import base64
from collections import Counter
from datetime import date, datetime, timedelta, timezone
import difflib
import io
import json
import logging
import os
import re
import secrets
import socket
import sqlite3
import time
from typing import Any, Literal
from urllib.parse import urlencode, urlparse

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile, status
import httpx
import qrcode

from app import database, feedback, hotkeys, library_migration, phrase_coaching
from app.audio import list_input_devices, play_chime_async
from app.cleanup import US_TO_UK_MAP, CleanupEngine
from app.context_engine import ContextEngine
from app.schemas import (
    ApiKeyTestRequest,
    BootstrapStyleRequest,
    CoachingPhrasePromoteRequest,
    CoachingPhraseStatusUpdate,
    ContextPackImportRequest,
    DictationStartRequest,
    DictationStopRequest,
    DictionaryBulkImportRequest,
    DictionaryCreate,
    DictionaryUpdate,
    FeedbackCorrectionCaptureRequest,
    HistoryRepasteRequest,
    HistoryRetentionPruneRequest,
    HistoryRetransformRequest,
    MobileRemoteMicPushRequest,
    ModeCreate,
    ModeUpdate,
    ScratchpadCreate,
    ScratchpadTransformRequest,
    ScratchpadUpdate,
    SettingsPatchPayload,
    SnippetBulkImportRequest,
    SnippetCreate,
    SnippetUpdate,
    SoundPreviewRequest,
    TransformCreate,
    TransformPreviewRequest,
    TransformUpdate,
    WisprImportApplyRequest,
    WisprImportPreviewRequest,
)
from app.stt import HybridSTTEngine
from app.ws_hub import utc_now_iso, ws_hub

logger = logging.getLogger(__name__)

api_router = APIRouter(prefix="/api")

MAX_AUDIO_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 MB safety cap


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _get_setting_in_conn(conn: sqlite3.Connection, key: str, default: Any = None) -> Any:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    if row is None:
        return default
    return json.loads(row["value"])


def _upsert_setting_in_conn(conn: sqlite3.Connection, key: str, value: Any) -> None:
    conn.execute(
        """
        INSERT INTO settings (key, value, updated_at)
        VALUES (?, ?, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
        ON CONFLICT(key) DO UPDATE SET
            value = excluded.value,
            updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
        """,
        (key, json.dumps(value)),
    )


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return dict(row)


def _escape_like(term: str) -> str:
    """Escape SQLite LIKE wildcard characters (\\, %, _) for literal substring matching."""
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _get_stt_engine(request: Request) -> HybridSTTEngine:
    engine = getattr(request.app.state, "stt_engine", None)
    if engine is None:
        engine = HybridSTTEngine()
        request.app.state.stt_engine = engine
    return engine


def _get_cleanup_engine(request: Request) -> CleanupEngine:
    engine = getattr(request.app.state, "cleanup_engine", None)
    if engine is None:
        engine = CleanupEngine()
        request.app.state.cleanup_engine = engine
    return engine


def _get_context_engine(request: Request) -> Any:
    engine = getattr(request.app.state, "context_engine", None)
    if engine is None:
        engine = ContextEngine()
        request.app.state.context_engine = engine
    return engine


def _is_privacy_blocked(app_name: str, window_title: str, settings: dict[str, Any]) -> bool:
    """Check whether app_name or window_title matches any Privacy Blocklist keyword."""
    raw_list = settings.get("privacy_blocklist")
    if not isinstance(raw_list, list):
        return False
    haystack = f"{app_name} {window_title}".lower()
    if not haystack.strip():
        return False
    for keyword in raw_list:
        token = str(keyword).strip().lower()
        if token and token in haystack:
            return True
    return False


def _insert_history_row(
    *,
    raw_text: str,
    cleaned_text: str,
    app_name: str = "",
    window_title: str = "",
    category: str = "Other",
    mode_name: str = "",
    transform_used: str = "",
    intent: str = "dictate",
    engine: str = "local",
    language: str = "en-GB",
    duration_ms: int = 0,
    latency_ms: int = 0,
    fixes_count: int = 0,
    dict_fixes_count: int = 0,
    source_device: str = "desktop",
) -> dict[str, Any]:
    word_count = len(cleaned_text.split())
    with database.get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO history (
                raw_text, cleaned_text, app_name, window_title, category,
                mode_name, transform_used, intent, engine, language,
                word_count, duration_ms, latency_ms, source_device,
                fixes_count, dict_fixes_count
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                raw_text,
                cleaned_text,
                app_name,
                window_title,
                category,
                mode_name,
                transform_used,
                intent,
                engine,
                language,
                word_count,
                int(duration_ms),
                int(latency_ms),
                source_device,
                int(fixes_count),
                int(dict_fixes_count),
            ),
        )
        entry_id = int(cur.lastrowid or 0)
        row = conn.execute("SELECT * FROM history WHERE id = ?", (entry_id,)).fetchone()
        conn.commit()
    return _row_to_dict(row) if row is not None else {"id": entry_id}


def _detect_lan_ip() -> str:
    """Best-effort local LAN IPv4 detection without making external internet requests."""
    sock: socket.socket | None = None
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        # RFC1918 non-routed connect determines outbound local interface IP locally
        sock.connect(("10.255.255.255", 1))
        ip = sock.getsockname()[0]
        if ip and not ip.startswith("127."):
            return str(ip)
    except OSError:
        pass
    finally:
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass

    try:
        hostname_ip = socket.gethostbyname(socket.gethostname())
        if hostname_ip and not hostname_ip.startswith("127."):
            return str(hostname_ip)
    except OSError:
        pass

    return "127.0.0.1"


def _build_qr_data_url(payload: str) -> str:
    """Generate a local PNG QR code encoded as a data URL (zero external services)."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=2,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0f766e", back_color="#ffffff")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    encoded = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def _get_or_create_pairing_session(request: Request, *, force_refresh: bool = False) -> dict[str, Any]:
    session = getattr(request.app.state, "pairing_session", None)
    if force_refresh or not isinstance(session, dict) or not session.get("token"):
        session = {
            "token": secrets.token_urlsafe(24),
            "created_at": utc_now_iso(),
        }
        request.app.state.pairing_session = session
    return session


def _compute_streaks(active_dates: set[date], today: date) -> tuple[int, int]:
    """Compute (current_streak_days, longest_streak_days) from UTC activity dates."""
    if not active_dates:
        return 0, 0

    sorted_days = sorted(active_dates)
    longest = 1
    run = 1
    for prev, curr in zip(sorted_days, sorted_days[1:]):
        if (curr - prev).days == 1:
            run += 1
            if run > longest:
                longest = run
        else:
            run = 1

    # Current streak counts back from today, or yesterday if nothing dictated today yet
    cursor: date | None = None
    if today in active_dates:
        cursor = today
    elif (today - timedelta(days=1)) in active_dates:
        cursor = today - timedelta(days=1)

    current = 0
    while cursor is not None and cursor in active_dates:
        current += 1
        cursor = cursor - timedelta(days=1)

    return current, longest


# ---------------------------------------------------------------------------
# Health, Status & Daemon Bridge
# ---------------------------------------------------------------------------


@api_router.get("/health")
def health() -> dict[str, Any]:
    """Return XoProse backend health, SQLite status, and loaded default settings summary."""
    db_summary = database.get_db_summary()
    return {
        "status": "ok",
        "app_name": database.APP_NAME,
        "version": database.APP_VERSION,
        "database": {
            "status": db_summary["status"],
            "path": db_summary["path"],
            "tables": db_summary["tables"],
        },
        "defaults": db_summary["settings_summary"],
    }


@api_router.get("/status")
def get_daemon_status() -> dict[str, Any]:
    """Return live daemon status, engine/privacy flags, and WebSocket client counts."""
    return ws_hub.get_status_payload()


@api_router.post("/dictation/start")
async def dictation_start(payload: DictationStartRequest | None = None) -> dict[str, Any]:
    """Start a dictation session via attached coordinator or standalone daemon bridge."""
    body = payload or DictationStartRequest()
    started, status_payload = await ws_hub.start_dictation(
        pending_transform=body.pending_transform,
        context_badge=body.context_badge,
    )
    return {
        "started": started,
        "status": status_payload,
    }


@api_router.post("/dictation/stop")
async def dictation_stop(
    request: Request,
    payload: DictationStopRequest | None = None,
) -> dict[str, Any]:
    """Stop active dictation; optionally clean & persist supplied raw_text."""
    body = payload or DictationStopRequest()
    entry: dict[str, Any] | None = None

    if body.raw_text is not None and body.raw_text.strip():
        await ws_hub.set_state_and_broadcast("processing")
        try:
            cleanup_engine = _get_cleanup_engine(request)
            settings = database.get_all_settings()
            privacy_blocked = (
                _is_privacy_blocked(body.app_name, body.window_title, settings)
                or body.app_name.strip().lower() == "private"
            )
            local_only = bool(settings.get("local_only_mode", False)) or privacy_blocked
            safe_title = "" if privacy_blocked else body.window_title
            cleanup_result = await asyncio.to_thread(
                cleanup_engine.process,
                body.raw_text,
                mode_name=body.mode_name or None,
                transform_name=body.transform_name,
                force_local=local_only,
            )
            langs = settings.get("languages")
            primary_lang = str(langs[0]) if isinstance(langs, list) and langs else "en-GB"
            entry = _insert_history_row(
                raw_text=body.raw_text.strip(),
                cleaned_text=cleanup_result.cleaned_text,
                app_name=body.app_name,
                window_title=safe_title,
                category=body.category or "Other",
                mode_name=body.mode_name,
                transform_used=cleanup_result.transform_used,
                intent=cleanup_result.intent,
                engine="local" if local_only else str(settings.get("engine") or "hybrid"),
                language=primary_lang,
                duration_ms=body.duration_ms,
                fixes_count=cleanup_result.fixes_count,
                dict_fixes_count=cleanup_result.dict_fixes_count,
                source_device=body.source_device or "desktop",
            )
            await ws_hub.record_dictation_completed(entry)
            await ws_hub.broadcast("data_changed", {"entity": "history", "action": "created", "id": entry["id"]})
        finally:
            status_payload = await ws_hub.set_state_and_broadcast("idle", clear_pending=True)
        return {"stopped": True, "status": status_payload, "entry": entry}

    stopped, status_payload = await ws_hub.stop_dictation()
    return {"stopped": stopped, "status": status_payload, "entry": None}


@api_router.post("/dictation/cancel")
async def dictation_cancel() -> dict[str, Any]:
    """Cancel an active recording or processing session without saving."""
    status_payload = await ws_hub.cancel_dictation()
    return {"cancelled": True, "status": status_payload}


def _normalize_desktop_action(raw_action: str | None) -> Literal["none", "clipboard", "paste"]:
    val = (raw_action or "none").strip().lower()
    if val in ("none", ""):
        return "none"
    if val in ("clipboard", "paste"):
        return val  # type: ignore[return-value]
    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail="desktop_action must be one of: none, clipboard, paste.",
    )


def _resolve_language_override(language_hint: str | None) -> list[str] | None:
    hint = (language_hint or "").strip()
    if not hint or hint.lower() in ("auto", "multilingual", "en-gb+ur"):
        return None
    parts = [p.strip() for p in hint.split(",") if p.strip()]
    return parts if parts else None


@api_router.post("/audio/transcribe")
async def audio_transcribe(
    request: Request,
    file: UploadFile = File(...),
    source_device: str = Form("web"),
    mode_name: str = Form(""),
    transform_name: str = Form(""),
    selected_text: str = Form(""),
    app_name: str = Form(""),
    window_title: str = Form(""),
    category: str = Form("Other"),
    language_hint: str = Form(""),
    desktop_action: str = Form("none"),
    pairing_token: str = Form(""),
    force_local: bool = Form(False),
    save_history: bool = Form(True),
) -> dict[str, Any]:
    """Accept an uploaded audio clip (WAV/PCM), transcribe with HybridSTTEngine, clean up, and optionally paste on PC."""
    normalized_action = _normalize_desktop_action(desktop_action)
    override_languages = _resolve_language_override(language_hint)

    audio_bytes = await file.read(MAX_AUDIO_UPLOAD_BYTES + 1)
    if not audio_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded audio file is empty.")
    if len(audio_bytes) > MAX_AUDIO_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="Uploaded audio exceeds the 25 MB safety limit.",
        )

    settings = database.get_all_settings()
    privacy_blocked = _is_privacy_blocked(app_name, window_title, settings)
    effective_force_local = bool(force_local or settings.get("local_only_mode", False) or privacy_blocked)
    safe_window_title = "" if privacy_blocked else window_title

    session = _get_or_create_pairing_session(request)
    token_verified: bool | None = None
    if pairing_token and pairing_token.strip():
        token_verified = secrets.compare_digest(pairing_token.strip(), str(session.get("token", "")))

    badge = f"🔒 Local • {source_device.title()}" if privacy_blocked else f"{source_device.title()} • Transcribing"
    await ws_hub.set_state_and_broadcast("processing", context_badge=badge)

    try:
        stt_engine = _get_stt_engine(request)
        cleanup_engine = _get_cleanup_engine(request)

        try:
            transcribe_kwargs: dict[str, Any] = {"force_local": effective_force_local}
            if override_languages is not None:
                transcribe_kwargs["languages"] = override_languages
            stt_result = await asyncio.to_thread(
                stt_engine.transcribe,
                audio_bytes,
                **transcribe_kwargs,
            )
        except Exception as exc:
            logger.exception("Audio transcription failed: %s", exc)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unable to transcribe uploaded audio: {exc}",
            ) from exc

        cleanup_result = await asyncio.to_thread(
            cleanup_engine.process,
            stt_result.raw_text,
            selected_text=selected_text or None,
            mode_name=mode_name or None,
            transform_name=transform_name or None,
            force_local=effective_force_local,
        )

        entry: dict[str, Any] | None = None
        if save_history and (stt_result.raw_text.strip() or cleanup_result.cleaned_text.strip()):
            entry = _insert_history_row(
                raw_text=stt_result.raw_text,
                cleaned_text=cleanup_result.cleaned_text,
                app_name=app_name or source_device,
                window_title=safe_window_title,
                category=category or "Other",
                mode_name=mode_name,
                transform_used=cleanup_result.transform_used,
                intent=cleanup_result.intent,
                engine=stt_result.engine,
                language=stt_result.language,
                duration_ms=stt_result.duration_ms,
                latency_ms=stt_result.latency_ms,
                fixes_count=cleanup_result.fixes_count,
                dict_fixes_count=cleanup_result.dict_fixes_count,
                source_device=source_device or "web",
            )
            await ws_hub.record_dictation_completed(entry)
            await ws_hub.broadcast("data_changed", {"entity": "history", "action": "created", "id": entry["id"]})

        final_text = cleanup_result.cleaned_text.strip() or stt_result.raw_text.strip()
        desktop_delivery: dict[str, Any] = {
            "requested": normalized_action,
            "method_used": "none",
            "delivered": False,
        }
        if normalized_action in ("clipboard", "paste") and final_text:
            ctx_engine = _get_context_engine(request)
            method_used = await asyncio.to_thread(_execute_repaste, ctx_engine, final_text, normalized_action)
            desktop_delivery = {
                "requested": normalized_action,
                "method_used": method_used,
                "delivered": True,
            }
            await ws_hub.broadcast(
                "remote_mic_delivered",
                {
                    "text": final_text,
                    "source_device": source_device or "mobile",
                    "desktop_action": normalized_action,
                    "method_used": method_used,
                    "entry_id": entry["id"] if entry else None,
                },
            )

        return {
            "raw_text": stt_result.raw_text,
            "cleaned_text": cleanup_result.cleaned_text,
            "intent": cleanup_result.intent,
            "engine": stt_result.engine,
            "language": stt_result.language,
            "duration_ms": stt_result.duration_ms,
            "latency_ms": stt_result.latency_ms,
            "fixes_count": cleanup_result.fixes_count,
            "dict_fixes_count": cleanup_result.dict_fixes_count,
            "transform_used": cleanup_result.transform_used,
            "snippet_triggered": cleanup_result.snippet_triggered,
            "fallback_used": stt_result.fallback_used,
            "entry": entry,
            "desktop_delivery": desktop_delivery,
            "token_verified": token_verified,
        }
    finally:
        await ws_hub.set_state_and_broadcast("idle", clear_pending=True)


# ---------------------------------------------------------------------------
# Settings & Audio Devices
# ---------------------------------------------------------------------------


@api_router.get("/settings")
def get_settings() -> dict[str, Any]:
    """Return all local XoProse settings stored in SQLite."""
    return database.get_all_settings()


@api_router.patch("/settings")
async def patch_settings(payload: SettingsPatchPayload) -> dict[str, Any]:
    """Persist partial settings updates to SQLite and broadcast changes over WebSocket."""
    updates = payload.to_updates()

    # Reject explicit null values for any known typed setting to prevent corrupting SQLite defaults
    for known_key in SettingsPatchPayload.model_fields:
        if known_key in updates and updates[known_key] is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"{known_key} must not be null.",
            )

    if "languages" in updates:
        langs = [str(item).strip() for item in (updates["languages"] or []) if str(item).strip()]
        if not langs:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="languages must contain at least one language code.",
            )
        updates["languages"] = langs

    if "privacy_blocklist" in updates:
        seen_kw: set[str] = set()
        deduped: list[str] = []
        for item in (updates["privacy_blocklist"] or []):
            token = str(item).strip()
            low = token.lower()
            if token and low not in seen_kw:
                seen_kw.add(low)
                deduped.append(token)
        updates["privacy_blocklist"] = deduped

    for non_blank_str_key in ("hotkey", "local_whisper_model"):
        if non_blank_str_key in updates:
            trimmed = str(updates[non_blank_str_key]).strip()
            if not trimmed:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"{non_blank_str_key} must not be blank.",
                )
            updates[non_blank_str_key] = trimmed

    if "microphone_device" in updates:
        mic_val = str(updates["microphone_device"]).strip()
        updates["microphone_device"] = mic_val or "auto"

    for api_key_field in ("groq_api_key", "grok_api_key", "gemini_api_key", "openai_api_key"):
        if api_key_field in updates:
            updates[api_key_field] = str(updates[api_key_field]).strip()

    updated_keys: list[str] = []
    with database.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if "auto_apply_transform" in updates:
            raw_auto = str(updates["auto_apply_transform"]).strip()
            if not raw_auto:
                updates["auto_apply_transform"] = ""
            else:
                t_row = conn.execute(
                    "SELECT name, enabled FROM transforms WHERE LOWER(name) = LOWER(?)",
                    (raw_auto,),
                ).fetchone()
                if t_row is None:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail="auto_apply_transform must reference an existing transform.",
                    )
                if not bool(t_row["enabled"]):
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail="auto_apply_transform cannot reference a disabled transform.",
                    )
                updates["auto_apply_transform"] = str(t_row["name"])

        for key, value in updates.items():
            clean_key = str(key).strip()
            if not clean_key:
                continue
            _upsert_setting_in_conn(conn, clean_key, value)
            updated_keys.append(clean_key)

        rows = conn.execute("SELECT key, value FROM settings ORDER BY key").fetchall()
        all_settings = {r["key"]: json.loads(r["value"]) for r in rows}
        conn.commit()

    reloaded = ws_hub.reload_coordinator_settings(updated_keys, all_settings)

    if updated_keys:
        await ws_hub.broadcast(
            "settings_updated",
            {
                "updated_keys": updated_keys,
                "settings": all_settings,
            },
        )
        await ws_hub.broadcast("daemon_status", ws_hub.get_status_payload())

    return {
        "updated_keys": updated_keys,
        "settings": all_settings,
        "reloaded": reloaded,
    }


@api_router.post("/sounds/preview")
def preview_sound(payload: SoundPreviewRequest) -> dict[str, Any]:
    """Play a feedback sound preset preview on the desktop audio device."""
    play_chime_async(
        payload.kind,
        enabled=True,
        preset=payload.preset,
        volume=payload.volume,
    )
    return {
        "ok": True,
        "preset": payload.preset,
        "kind": payload.kind,
        "volume": payload.volume,
    }


def _mask_secret(secret: str) -> str:
    """Mask an API key so secrets are never echoed in full."""
    trimmed = secret.strip()
    if not trimmed:
        return ""
    if len(trimmed) <= 8:
        return "•" * len(trimmed)
    return f"{trimmed[:4]}••••{trimmed[-4:]}"


@api_router.post("/settings/test-api-key")
def test_api_key(request: Request, payload: ApiKeyTestRequest) -> dict[str, Any]:
    """Validate a BYOK cloud API key (Groq, Gemini, OpenAI) without leaking secrets."""
    settings = database.get_all_settings()
    provider = payload.provider
    if bool(settings.get("local_only_mode", False)):
        return {
            "ok": False,
            "provider": provider,
            "configured": False,
            "blocked_by_local_only": True,
            "status_code": None,
            "latency_ms": 0,
            "masked_key": "",
            "message": "100% Local-Only Mode is enabled. Disable it to test cloud API keys.",
        }

    candidate = (payload.api_key or "").strip()
    if not candidate:
        env_fallback = os.environ.get(f"{provider.upper()}_API_KEY", "")
        if not env_fallback and provider == "grok":
            env_fallback = os.environ.get("XAI_API_KEY", "")
        candidate = str(settings.get(f"{provider}_api_key") or env_fallback).strip()

    if not candidate:
        return {
            "ok": False,
            "provider": provider,
            "configured": False,
            "blocked_by_local_only": False,
            "status_code": None,
            "latency_ms": 0,
            "masked_key": "",
            "message": f"No {provider.title()} API key provided or saved.",
        }

    masked = _mask_secret(candidate)
    injected_client = getattr(request.app.state, "test_http_client", None)
    client = injected_client if injected_client is not None else httpx.Client(timeout=8.0)
    should_close = injected_client is None
    started = time.perf_counter()

    try:
        if provider == "groq":
            resp = client.get(
                "https://api.groq.com/openai/v1/models",
                headers={"Authorization": f"Bearer {candidate}"},
            )
        elif provider == "grok":
            resp = client.get(
                "https://api.x.ai/v1/models",
                headers={"Authorization": f"Bearer {candidate}"},
            )
        elif provider == "openai":
            resp = client.get(
                "https://api.openai.com/v1/models",
                headers={"Authorization": f"Bearer {candidate}"},
            )
        else:
            resp = client.get(
                "https://generativelanguage.googleapis.com/v1beta/models",
                params={"key": candidate},
            )
        latency_ms = max(1, int((time.perf_counter() - started) * 1000))
        if 200 <= resp.status_code < 300:
            return {
                "ok": True,
                "provider": provider,
                "configured": True,
                "blocked_by_local_only": False,
                "status_code": resp.status_code,
                "latency_ms": latency_ms,
                "masked_key": masked,
                "message": f"{provider.title()} API key verified ({latency_ms} ms).",
            }
        return {
            "ok": False,
            "provider": provider,
            "configured": True,
            "blocked_by_local_only": False,
            "status_code": resp.status_code,
            "latency_ms": latency_ms,
            "masked_key": masked,
            "message": f"{provider.title()} returned HTTP {resp.status_code}. Check your API key and quota.",
        }
    except Exception as exc:
        latency_ms = max(1, int((time.perf_counter() - started) * 1000))
        safe_err = str(exc).replace(candidate, masked) if candidate in str(exc) else type(exc).__name__
        return {
            "ok": False,
            "provider": provider,
            "configured": True,
            "blocked_by_local_only": False,
            "status_code": None,
            "latency_ms": latency_ms,
            "masked_key": masked,
            "message": f"Connection check failed ({safe_err}).",
        }
    finally:
        if should_close:
            client.close()


@api_router.get("/audio/devices")
def get_audio_devices() -> dict[str, Any]:
    """List locally available audio input devices."""
    devices = list_input_devices()
    return {
        "devices": devices,
        "total": len(devices),
    }


# ---------------------------------------------------------------------------
# History & Local Insights
# ---------------------------------------------------------------------------


def _query_history_facets(conn: sqlite3.Connection) -> dict[str, list[str]]:
    """Return sorted distinct non-empty facet values across the entire history table."""
    def _distinct(col: str) -> list[str]:
        rows = conn.execute(
            f"SELECT DISTINCT {col} AS val FROM history WHERE {col} IS NOT NULL AND TRIM({col}) != ''"
        ).fetchall()
        return sorted({str(r["val"]).strip() for r in rows if str(r["val"] or "").strip()})

    return {
        "categories": _distinct("category"),
        "apps": _distinct("app_name"),
        "intents": _distinct("intent"),
        "source_devices": _distinct("source_device"),
        "transforms": _distinct("transform_used"),
    }


@api_router.get("/history")
def list_history(
    q: str | None = Query(default=None, description="Search raw_text, cleaned_text, or app_name"),
    category: str | None = Query(default=None),
    app_name: str | None = Query(default=None),
    source_device: str | None = Query(default=None),
    intent: str | None = Query(default=None),
    transform_used: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """Return paginated, filterable dictation history from SQLite along with facet values."""
    clauses: list[str] = []
    params: list[Any] = []

    if q and q.strip():
        like = _escape_like(q.strip())
        clauses.append(
            "(raw_text LIKE ? ESCAPE '\\' OR cleaned_text LIKE ? ESCAPE '\\' "
            "OR app_name LIKE ? ESCAPE '\\' OR window_title LIKE ? ESCAPE '\\')"
        )
        params.extend([like, like, like, like])
    if category and category.strip():
        clauses.append("category = ?")
        params.append(category.strip())
    if app_name and app_name.strip():
        clauses.append("LOWER(app_name) = LOWER(?)")
        params.append(app_name.strip())
    if source_device and source_device.strip():
        clauses.append("LOWER(source_device) = LOWER(?)")
        params.append(source_device.strip())
    if intent and intent.strip():
        clauses.append("LOWER(intent) = LOWER(?)")
        params.append(intent.strip())
    if transform_used and transform_used.strip():
        clauses.append("LOWER(transform_used) = LOWER(?)")
        params.append(transform_used.strip())

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    with database.get_connection() as conn:
        total = int(conn.execute(f"SELECT COUNT(*) AS c FROM history {where_sql}", params).fetchone()["c"])
        rows = conn.execute(
            f"SELECT * FROM history {where_sql} ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
            [*params, limit, offset],
        ).fetchall()
        facets = _query_history_facets(conn)

    return {
        "items": [_row_to_dict(row) for row in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
        "facets": facets,
    }


@api_router.get("/history/{entry_id}")
def get_history_entry(entry_id: int) -> dict[str, Any]:
    with database.get_connection() as conn:
        row = conn.execute("SELECT * FROM history WHERE id = ?", (entry_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="History entry not found.")
    return _row_to_dict(row)


@api_router.delete("/history/{entry_id}")
async def delete_history_entry(entry_id: int) -> dict[str, Any]:
    with database.get_connection() as conn:
        cur = conn.execute("DELETE FROM history WHERE id = ?", (entry_id,))
        conn.commit()
    if cur.rowcount == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="History entry not found.")
    await ws_hub.broadcast("data_changed", {"entity": "history", "action": "deleted", "id": entry_id})
    return {"deleted": True, "id": entry_id}


@api_router.delete("/history")
async def clear_history() -> dict[str, Any]:
    with database.get_connection() as conn:
        cur = conn.execute("DELETE FROM history")
        deleted_count = int(cur.rowcount or 0)
        conn.commit()
    await ws_hub.broadcast("data_changed", {"entity": "history", "action": "cleared", "id": None})
    return {"deleted": deleted_count}


@api_router.post("/history/prune")
async def prune_history(payload: HistoryRetentionPruneRequest | None = None) -> dict[str, Any]:
    """Delete history entries older than the configured or requested retention window."""
    retention_days = payload.retention_days if payload and payload.retention_days is not None else None
    if retention_days is None:
        raw_setting = database.get_setting("history_retention_days", default=0)
        retention_days = int(raw_setting) if isinstance(raw_setting, (int, float)) else 0

    if retention_days <= 0:
        return {
            "deleted": 0,
            "retention_days": 0,
            "message": "Retention is set to keep forever.",
        }

    with database.get_connection() as conn:
        cur = conn.execute(
            "DELETE FROM history WHERE created_at < strftime('%Y-%m-%dT%H:%M:%fZ', 'now', ?)",
            (f"-{int(retention_days)} days",),
        )
        deleted_count = int(cur.rowcount or 0)
        conn.commit()

    if deleted_count > 0:
        await ws_hub.broadcast("data_changed", {"entity": "history", "action": "pruned", "id": None})

    return {
        "deleted": deleted_count,
        "retention_days": int(retention_days),
        "message": f"Removed {deleted_count} entries older than {int(retention_days)} days.",
    }


_BUILTIN_TRANSFORMS_MAP: dict[str, str] = {
    "polish": "Polish",
    "prompt engineer": "Prompt Engineer",
}


def _resolve_valid_transform_name(conn: sqlite3.Connection, raw_name: str) -> str | None:
    """Validate a non-empty transform name against SQLite transforms and built-ins."""
    trimmed = raw_name.strip()
    if not trimmed:
        return ""
    row = conn.execute(
        "SELECT name FROM transforms WHERE LOWER(name) = LOWER(?)",
        (trimmed,),
    ).fetchone()
    if row is not None:
        return str(row["name"])
    return _BUILTIN_TRANSFORMS_MAP.get(trimmed.lower())


def _execute_repaste(ctx_engine: Any, text: str, mode: str) -> str:
    """Safely copy or auto-paste text via ContextEngine with headless fallback."""
    def _set_clipboard(value: str) -> bool:
        try:
            if hasattr(ctx_engine, "set_text") and callable(ctx_engine.set_text):
                return bool(ctx_engine.set_text(value))
            clip = getattr(ctx_engine, "_clipboard", None)
            if clip is not None and hasattr(clip, "set_text") and callable(clip.set_text):
                return bool(clip.set_text(value))
        except Exception as exc:
            logger.debug("Clipboard set_text failed during repaste: %s", exc)
        return False

    if mode == "paste":
        try:
            if hasattr(ctx_engine, "auto_paste") and callable(ctx_engine.auto_paste):
                if bool(ctx_engine.auto_paste(text)):
                    return "auto_paste"
        except Exception as exc:
            logger.debug("auto_paste failed during repaste, falling back to clipboard: %s", exc)
        if _set_clipboard(text):
            return "clipboard"
        return "headless_fallback"

    if _set_clipboard(text):
        return "clipboard"
    return "headless_fallback"


@api_router.post("/history/{entry_id}/retransform")
async def retransform_history_entry(
    entry_id: int,
    request: Request,
    payload: HistoryRetransformRequest | None = None,
) -> dict[str, Any]:
    """Re-run smart cleanup or a Transform on a history entry, respecting privacy rules."""
    body = payload or HistoryRetransformRequest()
    requested_transform = (body.transform_name or "").strip()

    with database.get_connection() as conn:
        row = conn.execute("SELECT * FROM history WHERE id = ?", (entry_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="History entry not found.")

        clean_transform = ""
        if requested_transform:
            resolved = _resolve_valid_transform_name(conn, requested_transform)
            if resolved is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transform not found.")
            clean_transform = resolved

        effective_mode = (
            body.mode_name.strip()
            if body.mode_name is not None and body.mode_name.strip()
            else str(row["mode_name"] or "").strip()
        )
        mode_local_only = False
        if effective_mode:
            mode_row = conn.execute(
                "SELECT local_only FROM modes WHERE LOWER(name) = LOWER(?) AND enabled = 1",
                (effective_mode,),
            ).fetchone()
            if mode_row is not None:
                mode_local_only = bool(mode_row["local_only"])

    settings = database.get_all_settings()
    privacy_blocked = (
        _is_privacy_blocked(str(row["app_name"] or ""), str(row["window_title"] or ""), settings)
        or str(row["app_name"] or "").strip().lower() == "private"
    )
    effective_local_only = bool(
        privacy_blocked or bool(settings.get("local_only_mode", False)) or mode_local_only
    )

    source_text = str(row["raw_text"] or "").strip() or str(row["cleaned_text"] or "")
    prev_cleaned = str(row["cleaned_text"] or "")
    prev_transform = str(row["transform_used"] or "")

    cleanup_engine = _get_cleanup_engine(request)
    cleanup_result = await asyncio.to_thread(
        cleanup_engine.process,
        source_text,
        mode_name=effective_mode or None,
        transform_name=clean_transform,
        force_local=effective_local_only,
    )

    new_cleaned = cleanup_result.cleaned_text
    new_transform = cleanup_result.transform_used if clean_transform else ""
    new_word_count = len(new_cleaned.split())
    new_engine = "local" if effective_local_only else str(row["engine"] or "local")

    if body.persist:
        with database.get_connection() as conn:
            conn.execute(
                """
                UPDATE history
                SET cleaned_text = ?, transform_used = ?, word_count = ?,
                    fixes_count = ?, dict_fixes_count = ?, engine = ?
                WHERE id = ?
                """,
                (
                    new_cleaned,
                    new_transform,
                    new_word_count,
                    int(cleanup_result.fixes_count),
                    int(cleanup_result.dict_fixes_count),
                    new_engine,
                    entry_id,
                ),
            )
            conn.commit()
            updated_row = conn.execute("SELECT * FROM history WHERE id = ?", (entry_id,)).fetchone()
        entry_dict = _row_to_dict(updated_row) if updated_row is not None else _row_to_dict(row)
        await ws_hub.broadcast("data_changed", {"entity": "history", "action": "updated", "id": entry_id})
    else:
        entry_dict = _row_to_dict(row)
        entry_dict.update(
            {
                "cleaned_text": new_cleaned,
                "transform_used": new_transform,
                "word_count": new_word_count,
                "fixes_count": int(cleanup_result.fixes_count),
                "dict_fixes_count": int(cleanup_result.dict_fixes_count),
                "engine": new_engine,
            }
        )

    return {
        "entry": entry_dict,
        "previous_cleaned_text": prev_cleaned,
        "previous_transform_used": prev_transform,
        "forced_local": effective_local_only,
        "persisted": bool(body.persist),
    }


@api_router.post("/history/{entry_id}/repaste")
async def repaste_history_entry(
    entry_id: int,
    request: Request,
    payload: HistoryRepasteRequest | None = None,
) -> dict[str, Any]:
    """Copy or auto-paste a history entry's text with safe headless fallback."""
    body = payload or HistoryRepasteRequest()
    with database.get_connection() as conn:
        row = conn.execute("SELECT * FROM history WHERE id = ?", (entry_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="History entry not found.")

    text = str(row["cleaned_text"] or "") or str(row["raw_text"] or "")
    ctx_engine = _get_context_engine(request)
    method_used = await asyncio.to_thread(_execute_repaste, ctx_engine, text, body.mode)

    return {
        "ok": True,
        "id": entry_id,
        "mode": body.mode,
        "method_used": method_used,
        "text": text,
        "char_count": len(text),
    }


_DESKTOP_CATEGORY_ORDER: tuple[str, ...] = (
    "AI Prompts",
    "Documents",
    "Personal Messages",
    "Work Messages",
    "Email",
    "Other",
)

_VOICE_TOKEN_RE = re.compile(r"[\w'\u0600-\u06ff]+", re.UNICODE)
_CLAUSE_SPLIT_RE = re.compile(r"[.!?\n;—–۔؟]+")

_FILLER_TOKENS: frozenset[str] = frozenset(
    {"um", "umm", "uh", "uhh", "uhm", "er", "erm", "ah", "ahh", "hmm", "hm", "mm"}
)

_EDGE_GLUE_WORDS: frozenset[str] = frozenset(
    {
        "a",
        "an",
        "the",
        "and",
        "or",
        "but",
        "of",
        "to",
        "in",
        "on",
        "at",
        "for",
        "with",
        "by",
        "from",
        "as",
        "کا",
        "کی",
        "کے",
        "اور",
        "میں",
        "سے",
        "کو",
        "پر",
    }
)

_STOP_WORDS: frozenset[str] = _FILLER_TOKENS | frozenset(
    {
        "the",
        "a",
        "an",
        "and",
        "or",
        "but",
        "nor",
        "so",
        "yet",
        "for",
        "of",
        "in",
        "on",
        "at",
        "to",
        "from",
        "by",
        "with",
        "about",
        "into",
        "through",
        "after",
        "over",
        "between",
        "out",
        "against",
        "during",
        "without",
        "before",
        "under",
        "around",
        "among",
        "is",
        "am",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "have",
        "has",
        "had",
        "having",
        "do",
        "does",
        "did",
        "doing",
        "will",
        "would",
        "shall",
        "should",
        "can",
        "could",
        "may",
        "might",
        "must",
        "i",
        "me",
        "my",
        "mine",
        "myself",
        "you",
        "your",
        "yours",
        "yourself",
        "he",
        "him",
        "his",
        "himself",
        "she",
        "her",
        "hers",
        "herself",
        "it",
        "its",
        "itself",
        "we",
        "us",
        "our",
        "ours",
        "ourselves",
        "they",
        "them",
        "their",
        "theirs",
        "themselves",
        "this",
        "that",
        "these",
        "those",
        "what",
        "which",
        "who",
        "whom",
        "whose",
        "where",
        "when",
        "why",
        "how",
        "all",
        "any",
        "both",
        "each",
        "few",
        "more",
        "most",
        "other",
        "some",
        "such",
        "no",
        "not",
        "only",
        "own",
        "same",
        "than",
        "too",
        "very",
        "just",
        "now",
        "then",
        "here",
        "there",
        "also",
        "well",
        "like",
        "up",
        "down",
        "if",
        "because",
        "while",
        "i'm",
        "you're",
        "we're",
        "they're",
        "it's",
        "that's",
        "don't",
        "doesn't",
        "didn't",
        "can't",
        "won't",
        "isn't",
        "aren't",
        "wasn't",
        "weren't",
        "i've",
        "we've",
        "you've",
        "i'll",
        "we'll",
        "you'll",
        # Common Urdu particles & auxiliaries
        "کا",
        "کی",
        "کے",
        "میں",
        "سے",
        "کو",
        "پر",
        "اور",
        "ہے",
        "ہیں",
        "تھا",
        "تھی",
        "تھے",
        "یہ",
        "وہ",
        "بھی",
        "تو",
        "نے",
        "کہ",
        "تک",
        "لیے",
        "کر",
        "ہو",
        "ہم",
        "آپ",
        "تم",
        "اس",
        "ان",
    }
)


def _normalize_desktop_category(raw_category: str) -> str:
    """Map raw context category strings into the 6 canonical Desktop Usage Breakdown buckets."""
    c = raw_category.strip().lower()
    if c in ("coding / ai prompts", "ai prompts", "coding", "ai", "prompts") or "ai prompt" in c or "coding" in c:
        return "AI Prompts"
    if c in ("documents", "document", "notes", "writing"):
        return "Documents"
    if c in ("personal messages", "personal", "chat"):
        return "Personal Messages"
    if c in ("work messages", "work", "team"):
        return "Work Messages"
    if c in ("email", "emails", "mail"):
        return "Email"
    return "Other"


def _tokenize_words(text: str, *, preserve_case: bool = False) -> list[str]:
    tokens: list[str] = []
    for match in _VOICE_TOKEN_RE.findall(text):
        cleaned = match.strip("'_")
        if not cleaned or cleaned.isdigit():
            continue
        tokens.append(cleaned if preserve_case else cleaned.lower())
    return tokens


def _is_meaningful_ngram(gram: tuple[str, ...]) -> bool:
    if len(gram) < 2 or len(gram) > 4:
        return False
    if gram[0] in _EDGE_GLUE_WORDS or gram[-1] in _EDGE_GLUE_WORDS:
        return False
    content_words = [w for w in gram if w not in _STOP_WORDS and len(w) >= 2]
    if len(gram) == 4:
        return len(content_words) >= 2
    return len(content_words) >= 1


def _format_12h_clock(hour: int) -> str:
    h = hour % 24
    suffix = "AM" if h < 12 else "PM"
    display_h = 12 if (h % 12) == 0 else (h % 12)
    return f"{display_h}:00 {suffix}"


def _format_hour_window(hour: int) -> str:
    return f"{_format_12h_clock(hour)} – {_format_12h_clock((hour + 1) % 24)}"


def _hour_period_label(hour: int) -> str:
    if 5 <= hour < 12:
        return "Morning"
    if 12 <= hour < 17:
        return "Afternoon"
    if 17 <= hour < 21:
        return "Evening"
    return "Night"


def _parse_iso_local_datetime(raw_ts: str, tz_offset_minutes: int = 0) -> datetime | None:
    s = raw_ts.strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = dt.astimezone(timezone.utc)
        if tz_offset_minutes:
            dt = dt + timedelta(minutes=tz_offset_minutes)
        return dt
    except ValueError:
        return None


def _parse_iso_hour(raw_ts: str, tz_offset_minutes: int = 0) -> int | None:
    dt = _parse_iso_local_datetime(raw_ts, tz_offset_minutes)
    return dt.hour if dt is not None else None


def _compute_voice_profile(
    rows: list[sqlite3.Row],
    dict_rows: list[sqlite3.Row],
    tz_offset_minutes: int = 0,
) -> dict[str, Any]:
    """Compute 100% local Voice Profile metrics from SQLite history and dictionary rows."""
    empty_profile: dict[str, Any] = {
        "has_data": False,
        "catchphrase": {"value": None, "count": 0},
        "most_used_word": {"value": None, "count": 0},
        "most_corrected_word": {
            "value": None,
            "from_word": None,
            "to_word": None,
            "count": 0,
        },
        "peak_flow_time": {
            "value": None,
            "hour": None,
            "period_label": None,
            "words": 0,
            "count": 0,
            "hourly_words": [0] * 24,
        },
    }

    if not rows:
        return empty_profile

    word_counts: Counter[str] = Counter()
    ngram_counts: Counter[tuple[str, ...]] = Counter()
    correction_counts: Counter[tuple[str, str]] = Counter()
    correction_sources: dict[tuple[str, str], Counter[str]] = {}
    hourly_words = [0] * 24
    hourly_counts = [0] * 24
    any_words = False

    # Pre-compile non-trivial dictionary alias -> canonical patterns
    dict_entries: list[tuple[str, str, re.Pattern[str], re.Pattern[str]]] = []
    dict_canonical_by_lower: dict[str, str] = {}
    for drow in dict_rows:
        alias_raw = str(drow["spoken_alias"] or "").strip()
        canon_raw = str(drow["canonical"] or "").strip()
        if not alias_raw or not canon_raw:
            continue
        alias_low = alias_raw.lower()
        canon_low = canon_raw.lower()
        dict_canonical_by_lower[canon_low] = canon_raw
        if alias_low != canon_low:
            alias_pat = re.compile(rf"(?:^|(?<!\w)){re.escape(alias_low)}(?!\w)", re.IGNORECASE | re.UNICODE)
            canon_pat = re.compile(rf"(?:^|(?<!\w)){re.escape(canon_low)}(?!\w)", re.IGNORECASE | re.UNICODE)
            dict_entries.append((alias_low, canon_raw, alias_pat, canon_pat))

    for row in rows:
        raw_text = str(row["raw_text"] or "")
        cleaned_text = str(row["cleaned_text"] or "")
        intent = str(row["intent"] or "dictate").lower()
        words = int(row["word_count"] or 0)
        created_raw = str(row["created_at"] or "")

        if words > 0 or cleaned_text.strip():
            any_words = True

        # 1. Peak Flow Time accumulation
        hour = _parse_iso_hour(created_raw, tz_offset_minutes)
        if hour is not None and (words > 0 or cleaned_text.strip()):
            effective_words = words if words > 0 else len(cleaned_text.split())
            hourly_words[hour] += effective_words
            hourly_counts[hour] += 1

        # 2. Most Used Word & Catchphrase (from cleaned_text)
        if cleaned_text.strip():
            for tok in _tokenize_words(cleaned_text):
                if tok not in _STOP_WORDS and len(tok) >= 2:
                    word_counts[tok] += 1

            for clause in _CLAUSE_SPLIT_RE.split(cleaned_text):
                clause_tokens = [t for t in _tokenize_words(clause) if t not in _FILLER_TOKENS]
                n_tok = len(clause_tokens)
                for size in (2, 3, 4):
                    if n_tok < size:
                        continue
                    for idx in range(n_tok - size + 1):
                        gram = tuple(clause_tokens[idx : idx + size])
                        if _is_meaningful_ngram(gram):
                            ngram_counts[gram] += 1

        # 3. Most Corrected Word (dictionary hits + word-level raw -> cleaned replacements)
        if intent not in ("snippet", "quick_ask") and raw_text.strip() and cleaned_text.strip():
            row_covered_pairs: set[tuple[str, str]] = set()

            for alias_low, canon_raw, alias_pat, canon_pat in dict_entries:
                raw_hits = len(alias_pat.findall(raw_text))
                if raw_hits > 0:
                    clean_hits = len(canon_pat.findall(cleaned_text))
                    matched = min(raw_hits, clean_hits)
                    if matched > 0:
                        correction_counts[(alias_low, canon_raw)] += matched
                        correction_sources.setdefault((alias_low, canon_raw), Counter())["dictionary"] += matched
                        row_covered_pairs.add((alias_low, canon_raw.lower()))

            raw_words = [t for t in _tokenize_words(raw_text, preserve_case=True) if t.lower() not in _FILLER_TOKENS]
            clean_words = _tokenize_words(cleaned_text, preserve_case=True)
            if raw_words and clean_words:
                raw_lows = [t.lower() for t in raw_words]
                clean_lows = [t.lower() for t in clean_words]
                matcher = difflib.SequenceMatcher(None, raw_lows, clean_lows)
                for tag, i1, i2, j1, j2 in matcher.get_opcodes():
                    if tag != "replace":
                        continue
                    if (i2 - i1) == (j2 - j1):
                        for offset, (r_tok, c_tok) in enumerate(zip(raw_words[i1:i2], clean_words[j1:j2])):
                            r_low = r_tok.lower()
                            c_low = c_tok.lower()
                            if (
                                r_low == c_low
                                or r_low in _FILLER_TOKENS
                                or len(r_low) < 2
                                or len(c_low) < 2
                                or (r_low, c_low) in row_covered_pairs
                            ):
                                continue
                            if c_low in dict_canonical_by_lower:
                                target_display = dict_canonical_by_lower[c_low]
                                corr_src = "dictionary"
                            elif US_TO_UK_MAP.get(r_low) == c_low:
                                target_display = c_low
                                corr_src = "locale_spelling"
                            elif (j1 + offset) == 0 and c_tok[:1].isupper() and c_tok[1:].islower():
                                target_display = c_low
                                corr_src = "speech_habit"
                            else:
                                target_display = c_tok
                                corr_src = "speech_habit"
                            correction_counts[(r_low, target_display)] += 1
                            correction_sources.setdefault((r_low, target_display), Counter())[corr_src] += 1
                    else:
                        clean_slice_set = set(clean_lows[j1:j2])
                        for r_low in raw_lows[i1:i2]:
                            uk = US_TO_UK_MAP.get(r_low)
                            if uk and uk in clean_slice_set and (r_low, uk) not in row_covered_pairs:
                                correction_counts[(r_low, uk)] += 1
                                correction_sources.setdefault((r_low, uk), Counter())["locale_spelling"] += 1

    if not any_words:
        return empty_profile

    # Resolve Most Used Word
    most_used_word: dict[str, Any] = {"value": None, "count": 0}
    if word_counts:
        best_word, best_word_count = min(
            word_counts.items(),
            key=lambda item: (-item[1], -len(item[0]), item[0]),
        )
        most_used_word = {"value": best_word, "count": best_word_count}

    # Resolve Catchphrase (requires >= 2 occurrences; prefers longer complete phrases on ties)
    catchphrase: dict[str, Any] = {"value": None, "count": 0}
    repeated_ngrams = [(gram, cnt) for gram, cnt in ngram_counts.items() if cnt >= 2]
    if repeated_ngrams:
        best_gram, best_gram_count = min(
            repeated_ngrams,
            key=lambda item: (-item[1], -len(item[0]), -len(" ".join(item[0])), " ".join(item[0])),
        )
        catchphrase = {"value": " ".join(best_gram), "count": best_gram_count}

    # Resolve Most Corrected Word
    most_corrected_word: dict[str, Any] = {
        "value": None,
        "from_word": None,
        "to_word": None,
        "count": 0,
    }
    if correction_counts:
        (from_w, to_w), corr_count = min(
            correction_counts.items(),
            key=lambda item: (-item[1], item[0][0], item[0][1]),
        )
        src_counter = correction_sources.get((from_w, to_w))
        top_src = src_counter.most_common(1)[0][0] if src_counter else "speech_habit"
        most_corrected_word = {
            "value": f"{from_w} → {to_w}",
            "from_word": from_w,
            "to_word": to_w,
            "count": corr_count,
            "source": top_src,
        }

    # Resolve Peak Flow Time
    peak_flow_time: dict[str, Any] = {
        "value": None,
        "hour": None,
        "period_label": None,
        "words": 0,
        "count": 0,
        "hourly_words": hourly_words,
    }
    if any(c > 0 for c in hourly_counts):
        best_hour = max(
            range(24),
            key=lambda h: (hourly_words[h], hourly_counts[h], -h),
        )
        peak_flow_time = {
            "value": _format_hour_window(best_hour),
            "hour": best_hour,
            "period_label": _hour_period_label(best_hour),
            "words": hourly_words[best_hour],
            "count": hourly_counts[best_hour],
            "hourly_words": hourly_words,
        }

    return {
        "has_data": True,
        "catchphrase": catchphrase,
        "most_used_word": most_used_word,
        "most_corrected_word": most_corrected_word,
        "peak_flow_time": peak_flow_time,
    }


@api_router.get("/insights")
def get_insights(
    days: int = Query(default=30, ge=7, le=365),
    tz_offset_minutes: int | None = Query(default=None, ge=-720, le=840),
) -> dict[str, Any]:
    """Compute 100% local usage analytics, streaks, WPM, category breakdowns, and Voice Profile from SQLite."""
    offset_mins = tz_offset_minutes if tz_offset_minutes is not None else 0
    today = (datetime.now(timezone.utc) + timedelta(minutes=offset_mins)).date()
    start_day = today - timedelta(days=days - 1)

    with database.get_connection() as conn:
        rows = conn.execute(
            """
            SELECT raw_text, cleaned_text, intent, word_count, duration_ms,
                   fixes_count, dict_fixes_count, category, source_device, created_at
            FROM history
            """
        ).fetchall()
        dict_rows = conn.execute(
            "SELECT spoken_alias, canonical FROM dictionary"
        ).fetchall()
        snippet_count = int(conn.execute("SELECT COUNT(*) AS c FROM snippets").fetchone()["c"])
        scratchpad_count = int(conn.execute("SELECT COUNT(*) AS c FROM scratchpad").fetchone()["c"])

    dict_count = len(dict_rows)
    total_words = 0
    timed_words = 0
    total_dictations = len(rows)
    today_words = 0
    today_dictations = 0
    total_duration_ms = 0
    total_fixes = 0
    total_dict_fixes = 0
    device_words: dict[str, int] = {"desktop": 0, "mobile": 0, "other": 0}
    device_counts: dict[str, int] = {"desktop": 0, "mobile": 0, "other": 0}
    category_map: dict[str, dict[str, int]] = {}
    desktop_cat_map: dict[str, dict[str, int]] = {
        cat_name: {"count": 0, "words": 0} for cat_name in _DESKTOP_CATEGORY_ORDER
    }
    desktop_total_words = 0
    daily_map: dict[str, dict[str, int]] = {}
    active_dates: set[date] = set()

    for row in rows:
        words = int(row["word_count"] or 0)
        dur = int(row["duration_ms"] or 0)
        fixes = int(row["fixes_count"] or 0)
        dfixes = int(row["dict_fixes_count"] or 0)
        cat = str(row["category"] or "Other")
        dev = str(row["source_device"] or "desktop").lower()
        created_raw = str(row["created_at"] or "")

        total_words += words
        if dur > 0:
            timed_words += words
            total_duration_ms += dur
        total_fixes += fixes
        total_dict_fixes += dfixes

        if dev == "desktop":
            device_words["desktop"] += words
            device_counts["desktop"] += 1
        elif dev in ("mobile", "phone", "pwa"):
            device_words["mobile"] += words
            device_counts["mobile"] += 1
        else:
            device_words["other"] += words
            device_counts["other"] += 1

        if dev not in ("mobile", "phone", "pwa"):
            norm_cat = _normalize_desktop_category(cat)
            desktop_cat_map[norm_cat]["count"] += 1
            desktop_cat_map[norm_cat]["words"] += words
            desktop_total_words += words

        bucket = category_map.setdefault(cat, {"count": 0, "words": 0})
        bucket["count"] += 1
        bucket["words"] += words

        local_dt = _parse_iso_local_datetime(created_raw, offset_mins)
        if local_dt is not None:
            parsed_day = local_dt.date()
            day_str = parsed_day.isoformat()
            active_dates.add(parsed_day)
            if parsed_day == today:
                today_words += words
                today_dictations += 1
            if parsed_day >= start_day:
                d_entry = daily_map.setdefault(day_str, {"words": 0, "count": 0})
                d_entry["words"] += words
                d_entry["count"] += 1
        else:
            day_str = created_raw[:10]
            try:
                parsed_day = date.fromisoformat(day_str)
                active_dates.add(parsed_day)
                if parsed_day == today:
                    today_words += words
                    today_dictations += 1
                if parsed_day >= start_day:
                    d_entry = daily_map.setdefault(day_str, {"words": 0, "count": 0})
                    d_entry["words"] += words
                    d_entry["count"] += 1
            except ValueError:
                pass

    average_wpm = round((timed_words / (total_duration_ms / 60000.0)), 1) if total_duration_ms > 0 else 0.0
    current_streak, longest_streak = _compute_streaks(active_dates, today)

    daily_activity = []
    for offset_day in range(days):
        d = start_day + timedelta(days=offset_day)
        key = d.isoformat()
        stats = daily_map.get(key, {"words": 0, "count": 0})
        daily_activity.append({"date": key, "words": stats["words"], "count": stats["count"]})

    category_breakdown = sorted(
        [
            {
                "category": cat,
                "count": info["count"],
                "words": info["words"],
                "percent": round((info["words"] / total_words) * 100.0, 1) if total_words > 0 else 0.0,
            }
            for cat, info in category_map.items()
        ],
        key=lambda item: (-item["words"], -item["count"], item["category"]),
    )

    desktop_category_breakdown = [
        {
            "category": cat_name,
            "count": desktop_cat_map[cat_name]["count"],
            "words": desktop_cat_map[cat_name]["words"],
            "percent": round((desktop_cat_map[cat_name]["words"] / desktop_total_words) * 100.0, 1)
            if desktop_total_words > 0
            else 0.0,
        }
        for cat_name in _DESKTOP_CATEGORY_ORDER
    ]

    desktop_pct = round((device_words["desktop"] / total_words) * 100.0, 1) if total_words > 0 else 0.0
    mobile_pct = round((device_words["mobile"] / total_words) * 100.0, 1) if total_words > 0 else 0.0

    voice_profile = _compute_voice_profile(rows, dict_rows, offset_mins)

    return {
        "usage_tier": "unlimited",
        "total_words": total_words,
        "total_dictations": total_dictations,
        "today_words": today_words,
        "today_dictations": today_dictations,
        "average_wpm": average_wpm,
        "total_fixes": total_fixes,
        "total_dict_fixes": total_dict_fixes,
        "dictionary_count": dict_count,
        "snippets_count": snippet_count,
        "scratchpad_count": scratchpad_count,
        "current_streak_days": current_streak,
        "longest_streak_days": longest_streak,
        "device_split": {
            "desktop_words": device_words["desktop"],
            "mobile_words": device_words["mobile"],
            "other_words": device_words["other"],
            "desktop_count": device_counts["desktop"],
            "mobile_count": device_counts["mobile"],
            "other_count": device_counts["other"],
            "desktop_percent": desktop_pct,
            "mobile_percent": mobile_pct,
        },
        "category_breakdown": category_breakdown,
        "desktop_category_breakdown": desktop_category_breakdown,
        "daily_activity": daily_activity,
        "voice_profile": voice_profile,
    }


def _current_iso_week_id(now_dt: datetime | None = None) -> str:
    dt = now_dt or datetime.now(timezone.utc)
    iso_year, iso_week, _ = dt.isocalendar()
    return f"{iso_year}-W{iso_week:02d}"


def _summarize_digest_window(rows: list[sqlite3.Row]) -> dict[str, Any]:
    dictations = len(rows)
    words = 0
    timed_words = 0
    duration_ms = 0
    fixes = 0
    habit_fixes = 0
    system_fixes = 0
    filler_counts: Counter[str] = Counter()
    content_tokens: list[str] = []
    examples: list[dict[str, Any]] = []

    filler_re = re.compile(
        r"\b(um|uh|erm|er|ah|like|basically|literally|actually|honestly|you know|i mean|kind of|sort of)\b",
        re.IGNORECASE,
    )

    for row in rows:
        raw_text = str(row["raw_text"] or "").strip()
        cleaned_text = str(row["cleaned_text"] or "").strip()
        w = int(row["word_count"] or 0)
        d = int(row["duration_ms"] or 0)
        smart_f = int(row["fixes_count"] or 0)
        dict_f = int(row["dict_fixes_count"] or 0)
        f = smart_f + dict_f
        words += w
        if d > 0:
            timed_words += w
            duration_ms += d
        fixes += f
        habit_fixes += smart_f
        system_fixes += dict_f

        filler_hits = 0
        for m in filler_re.finditer(raw_text):
            filler_counts[m.group(1).lower()] += 1
            filler_hits += 1

        for tok in _tokenize_words(cleaned_text):
            if tok not in _STOP_WORDS and len(tok) >= 3:
                content_tokens.append(tok)

        if raw_text and cleaned_text and raw_text != cleaned_text and len(examples) < 4:
            if len(raw_text) >= 18:
                if filler_hits > 0:
                    fix_category = "filler_cleanup"
                elif dict_f > 0 and smart_f == 0:
                    fix_category = "locale_spelling"
                else:
                    fix_category = "clarity_rewrite"
                examples.append(
                    {
                        "statement": raw_text,
                        "recommendation": cleaned_text,
                        "fix_category": fix_category,
                        "rationale": (
                            f"Removed {f} filler/correction fix{'es' if f != 1 else ''} and refined phrasing for clarity."
                            if f > 0
                            else "Smoothed sentence flow, punctuation, and British English phrasing."
                        ),
                    }
                )

    avg_wpm = round((timed_words / (duration_ms / 60000.0)), 1) if duration_ms > 0 else 0.0
    fixes_per_dict = round((fixes / dictations), 2) if dictations > 0 else 0.0
    if not content_tokens:
        vocab_diversity = 0.0
    elif len(content_tokens) <= 50:
        vocab_diversity = round((len(set(content_tokens)) / len(content_tokens)) * 100.0, 1)
    else:
        win = 50
        ratios = [
            len(set(content_tokens[idx : idx + win])) / win
            for idx in range(len(content_tokens) - win + 1)
        ]
        vocab_diversity = round((sum(ratios) / len(ratios)) * 100.0, 1)
    return {
        "dictations": dictations,
        "words": words,
        "avg_wpm": avg_wpm,
        "fixes": fixes,
        "habit_fixes": habit_fixes,
        "system_fixes": system_fixes,
        "fixes_per_dictation": fixes_per_dict,
        "vocab_diversity_pct": vocab_diversity,
        "top_fillers": [{"word": w, "count": c} for w, c in filler_counts.most_common(5)],
        "examples": examples,
    }


@api_router.get("/insights/weekly-digest")
def get_weekly_digest(
    tz_offset_minutes: int | None = Query(default=None, ge=-720, le=840),
) -> dict[str, Any]:
    """Build a 7-day Speaking Coach Digest comparing this week vs. the prior 7 days."""
    offset_mins = tz_offset_minutes if tz_offset_minutes is not None else 0
    now_dt = datetime.now(timezone.utc) + timedelta(minutes=offset_mins)
    today = now_dt.date()
    curr_start = today - timedelta(days=6)
    prev_start = today - timedelta(days=13)
    week_id = _current_iso_week_id(now_dt)

    with database.get_connection() as conn:
        rows = conn.execute(
            """
            SELECT raw_text, cleaned_text, word_count, duration_ms,
                   fixes_count, dict_fixes_count, created_at
            FROM history
            ORDER BY id DESC
            """
        ).fetchall()
    dismissed_week = str(database.get_setting("last_digest_dismissed_week", "") or "").strip()

    curr_rows: list[sqlite3.Row] = []
    prev_rows: list[sqlite3.Row] = []
    for row in rows:
        raw_ts = str(row["created_at"] or "")
        local_dt = _parse_iso_local_datetime(raw_ts, offset_mins)
        if local_dt is not None:
            d = local_dt.date()
        else:
            try:
                d = date.fromisoformat(raw_ts[:10])
            except ValueError:
                continue
        if curr_start <= d <= today:
            curr_rows.append(row)
        elif prev_start <= d < curr_start:
            prev_rows.append(row)

    curr = _summarize_digest_window(curr_rows)
    prev = _summarize_digest_window(prev_rows)
    has_data = curr["dictations"] > 0

    wpm_delta = round(curr["avg_wpm"] - prev["avg_wpm"], 1) if prev["avg_wpm"] > 0 else None
    fixes_delta = (
        round(curr["fixes_per_dictation"] - prev["fixes_per_dictation"], 2)
        if prev["dictations"] > 0
        else None
    )

    strengths: list[str] = []
    improvements: list[str] = []
    drills: list[str] = []

    if has_data:
        if 115 <= curr["avg_wpm"] <= 165:
            strengths.append(
                f"Steady speaking cadence at {curr['avg_wpm']} WPM—right in the clear articulation zone."
            )
        elif curr["avg_wpm"] > 165:
            improvements.append(
                f"Speaking pace averaged {curr['avg_wpm']} WPM, which can cause rushed phrasing and slurred words."
            )
            drills.append("Pace Drill: Pause for a beat between clauses to settle around 135–155 WPM.")
        elif curr["avg_wpm"] > 0:
            strengths.append(
                f"Deliberate, unhurried pace at {curr['avg_wpm']} WPM, giving high transcription accuracy."
            )

        if curr["fixes_per_dictation"] <= 1.2:
            strengths.append(
                f"Low cleanup rate ({curr['fixes_per_dictation']} fixes per dictation)—your raw phrasing is already crisp."
            )
        else:
            improvements.append(
                f"Averaged {curr['fixes_per_dictation']} cleanup fixes per dictation—mostly fillers or mid-sentence restarts."
            )
            drills.append("Silent-Pause Drill: Replace 'um', 'so', or 'like' with a half-second silent pause.")

        if fixes_delta is not None and fixes_delta < 0:
            strengths.append(
                f"Cleanup fixes dropped by {abs(fixes_delta)} per dictation compared to last week."
            )

        if curr["vocab_diversity_pct"] >= 55:
            strengths.append(
                f"Strong vocabulary variety ({curr['vocab_diversity_pct']}% unique content words)."
            )
        else:
            improvements.append(
                f"Vocabulary variety is {curr['vocab_diversity_pct']}%—you tend to lean on a few familiar phrases."
            )
            drills.append("Word-Upgrade Drill: Swap 1–2 repeated connector words for sharper British English alternatives.")

        if curr["top_fillers"]:
            top_f = curr["top_fillers"][0]
            improvements.append(
                f"Most frequent filler word: “{top_f['word']}” ({top_f['count']}× this week)."
            )

    if not drills and has_data:
        drills.append("Lead-with-the-Point Drill: State your main ask in the first clause before adding context.")
        drills.append("Standard Cleanup Check: Run 'Standard Cleanup' on 2 history items daily to audit raw phrasing.")

    period_label = f"{curr_start.strftime('%d %b')} – {today.strftime('%d %b')}"
    return {
        "week_id": week_id,
        "period_label": period_label,
        "has_data": has_data,
        "should_prompt": bool(has_data and dismissed_week != week_id),
        "current": curr,
        "previous": prev,
        "wpm_delta": wpm_delta,
        "fixes_delta": fixes_delta,
        "strengths": strengths,
        "improvements": improvements,
        "drills": drills[:3],
    }


@api_router.post("/insights/weekly-digest/dismiss")
def dismiss_weekly_digest() -> dict[str, Any]:
    """Mark the current ISO week's speaking digest prompt as reviewed/dismissed."""
    week_id = _current_iso_week_id()
    database.set_setting("last_digest_dismissed_week", week_id)
    return {"dismissed_week": week_id}


@api_router.get("/insights/phrase-coaching")
def get_phrase_coaching(
    days: int = Query(default=30, ge=7, le=365),
    tz_offset_minutes: int | None = Query(default=None, ge=-720, le=840),
) -> dict[str, Any]:
    """Return recurring Spoken -> Recommended phrase habits, trends, and Top 3 Focus Swaps."""
    offset_mins = tz_offset_minutes if tz_offset_minutes is not None else 0
    with database.get_connection() as conn:
        return phrase_coaching.build_phrase_coaching_report(
            conn,
            days=days,
            offset_minutes=offset_mins,
        )


@api_router.post("/insights/phrase-coaching/status")
def update_phrase_coaching_status(payload: CoachingPhraseStatusUpdate) -> dict[str, Any]:
    """Pin, mark mastered, ignore, or reactivate a speech coaching phrase habit."""
    phrase_key = payload.phrase_key.strip()
    spoken = payload.spoken_phrase.strip()
    recommended = payload.recommended_phrase.strip()
    if not phrase_key or not spoken:
        raise HTTPException(status_code=422, detail="phrase_key and spoken_phrase are required.")

    with database.get_connection() as conn:
        existing = conn.execute(
            "SELECT * FROM coaching_phrase_status WHERE phrase_key = ?",
            (phrase_key,),
        ).fetchone()

        next_status = (
            payload.status
            if payload.status is not None
            else (str(existing["status"]) if existing is not None else "active")
        )
        next_pinned = (
            int(payload.pinned)
            if payload.pinned is not None
            else (int(existing["pinned"]) if existing is not None else 0)
        )
        next_promoted = (
            int(payload.promoted_to_dict)
            if payload.promoted_to_dict is not None
            else (int(existing["promoted_to_dict"]) if existing is not None else 0)
        )

        conn.execute(
            """
            INSERT INTO coaching_phrase_status (
                phrase_key, spoken_phrase, recommended_phrase, status, pinned, promoted_to_dict, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
            ON CONFLICT(phrase_key) DO UPDATE SET
                spoken_phrase = excluded.spoken_phrase,
                recommended_phrase = excluded.recommended_phrase,
                status = excluded.status,
                pinned = excluded.pinned,
                promoted_to_dict = excluded.promoted_to_dict,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            """,
            (phrase_key, spoken, recommended, next_status, next_pinned, next_promoted),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM coaching_phrase_status WHERE phrase_key = ?",
            (phrase_key,),
        ).fetchone()

    result = _row_to_dict(row)
    result["pinned"] = bool(result["pinned"])
    result["promoted_to_dict"] = bool(result["promoted_to_dict"])
    return result


@api_router.post("/insights/phrase-coaching/promote")
async def promote_phrase_to_dictionary(payload: CoachingPhrasePromoteRequest) -> dict[str, Any]:
    """Promote a recurring coaching phrase pair into the auto-replace Dictionary."""
    phrase_key = payload.phrase_key.strip()
    spoken = payload.spoken_phrase.strip()
    recommended = payload.recommended_phrase.strip()
    if not phrase_key or not spoken or not recommended:
        raise HTTPException(
            status_code=422,
            detail="phrase_key, spoken_phrase, and recommended_phrase are required.",
        )

    dict_item: dict[str, Any] | None = None
    created = False
    with database.get_connection() as conn:
        existing_dict = conn.execute(
            """
            SELECT * FROM dictionary
            WHERE LOWER(TRIM(spoken_alias)) = LOWER(?) AND LOWER(TRIM(canonical)) = LOWER(?)
            LIMIT 1
            """,
            (spoken, recommended),
        ).fetchone()

        if existing_dict is not None:
            dict_item = _row_to_dict(existing_dict)
            dict_item["auto_learned"] = bool(dict_item["auto_learned"])
        else:
            cur = conn.execute(
                """
                INSERT INTO dictionary (spoken_alias, canonical, scope, auto_learned)
                VALUES (?, ?, ?, 1)
                """,
                (spoken, recommended, payload.scope),
            )
            item_id = int(cur.lastrowid or 0)
            row = conn.execute("SELECT * FROM dictionary WHERE id = ?", (item_id,)).fetchone()
            dict_item = _row_to_dict(row)
            dict_item["auto_learned"] = bool(dict_item["auto_learned"])
            created = True

        conn.execute(
            """
            INSERT INTO coaching_phrase_status (
                phrase_key, spoken_phrase, recommended_phrase, status, pinned, promoted_to_dict, updated_at
            )
            VALUES (?, ?, ?, 'active', 0, 1, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
            ON CONFLICT(phrase_key) DO UPDATE SET
                promoted_to_dict = 1,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            """,
            (phrase_key, spoken, recommended),
        )
        conn.commit()

    if created and dict_item is not None:
        await ws_hub.broadcast(
            "data_changed",
            {"entity": "dictionary", "action": "created", "id": dict_item["id"]},
        )

    return {
        "phrase_key": phrase_key,
        "promoted_to_dict": True,
        "created": created,
        "dictionary_item": dict_item,
    }


# ---------------------------------------------------------------------------
# Dictionary CRUD
# ---------------------------------------------------------------------------


@api_router.get("/dictionary")
def list_dictionary(
    scope: str | None = Query(default=None),
    q: str | None = Query(default=None),
    auto_learned: bool | None = Query(default=None),
) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[Any] = []
    if scope and scope.strip().lower() not in ("all", ""):
        clauses.append("LOWER(scope) = LOWER(?)")
        params.append(scope.strip())
    if q and q.strip():
        like = _escape_like(q.strip())
        clauses.append("(spoken_alias LIKE ? ESCAPE '\\' OR canonical LIKE ? ESCAPE '\\')")
        params.extend([like, like])
    if auto_learned is not None:
        clauses.append("auto_learned = ?")
        params.append(int(auto_learned))

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with database.get_connection() as conn:
        rows = conn.execute(
            f"SELECT * FROM dictionary {where_sql} ORDER BY id DESC",
            params,
        ).fetchall()
    items = [_row_to_dict(r) for r in rows]
    for item in items:
        item["auto_learned"] = bool(item["auto_learned"])
    return {"items": items, "total": len(items)}


@api_router.post("/dictionary/bulk")
async def bulk_import_dictionary(payload: DictionaryBulkImportRequest) -> dict[str, Any]:
    result = library_migration.bulk_import_dictionary(payload)
    if not result["dry_run"] and result["imported"] > 0:
        await ws_hub.broadcast(
            "data_changed",
            {"entity": "dictionary", "action": "bulk_imported", "count": result["imported"]},
        )
    return result


@api_router.post("/dictionary", status_code=status.HTTP_201_CREATED)
async def create_dictionary_item(payload: DictionaryCreate) -> dict[str, Any]:
    spoken = payload.spoken_alias.strip()
    canonical = payload.canonical.strip()
    if not spoken or not canonical:
        raise HTTPException(status_code=422, detail="spoken_alias and canonical must not be blank.")

    try:
        with database.get_connection() as conn:
            cur = conn.execute(
                """
                INSERT INTO dictionary (spoken_alias, canonical, scope, auto_learned)
                VALUES (?, ?, ?, ?)
                """,
                (spoken, canonical, payload.scope, int(payload.auto_learned)),
            )
            item_id = int(cur.lastrowid or 0)
            row = conn.execute("SELECT * FROM dictionary WHERE id = ?", (item_id,)).fetchone()
            conn.commit()
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Dictionary term already exists.") from exc

    item = _row_to_dict(row)
    item["auto_learned"] = bool(item["auto_learned"])
    await ws_hub.broadcast("data_changed", {"entity": "dictionary", "action": "created", "id": item_id})
    return item


@api_router.patch("/dictionary/{item_id}")
async def update_dictionary_item(item_id: int, payload: DictionaryUpdate) -> dict[str, Any]:
    updates = payload.model_dump(exclude_unset=True)
    with database.get_connection() as conn:
        existing = conn.execute("SELECT * FROM dictionary WHERE id = ?", (item_id,)).fetchone()
        if existing is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dictionary item not found.")

        updated = False
        if updates:
            fields: list[str] = []
            values: list[Any] = []
            for col in ("spoken_alias", "canonical", "scope", "auto_learned"):
                if col in updates and updates[col] is not None:
                    val = int(updates[col]) if col == "auto_learned" else str(updates[col]).strip()
                    if col in ("spoken_alias", "canonical") and not val:
                        raise HTTPException(status_code=422, detail=f"{col} must not be blank.")
                    fields.append(f"{col} = ?")
                    values.append(val)
            if fields:
                values.append(item_id)
                try:
                    conn.execute(f"UPDATE dictionary SET {', '.join(fields)} WHERE id = ?", values)
                    conn.commit()
                    updated = True
                except sqlite3.IntegrityError as exc:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Dictionary term conflicts with an existing entry.",
                    ) from exc

        row = conn.execute("SELECT * FROM dictionary WHERE id = ?", (item_id,)).fetchone()

    item = _row_to_dict(row)
    item["auto_learned"] = bool(item["auto_learned"])
    if updated:
        await ws_hub.broadcast("data_changed", {"entity": "dictionary", "action": "updated", "id": item_id})
    return item


@api_router.delete("/dictionary/{item_id}")
async def delete_dictionary_item(item_id: int) -> dict[str, Any]:
    with database.get_connection() as conn:
        cur = conn.execute("DELETE FROM dictionary WHERE id = ?", (item_id,))
        conn.commit()
    if cur.rowcount == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dictionary item not found.")
    await ws_hub.broadcast("data_changed", {"entity": "dictionary", "action": "deleted", "id": item_id})
    return {"deleted": True, "id": item_id}


# ---------------------------------------------------------------------------
# Snippets CRUD
# ---------------------------------------------------------------------------


@api_router.get("/snippets")
def list_snippets(
    scope: str | None = Query(default=None),
    q: str | None = Query(default=None),
) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[Any] = []
    if scope and scope.strip().lower() not in ("all", ""):
        clauses.append("LOWER(scope) = LOWER(?)")
        params.append(scope.strip())
    if q and q.strip():
        like = _escape_like(q.strip())
        clauses.append("(trigger_phrase LIKE ? ESCAPE '\\' OR content LIKE ? ESCAPE '\\')")
        params.extend([like, like])

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with database.get_connection() as conn:
        rows = conn.execute(f"SELECT * FROM snippets {where_sql} ORDER BY id DESC", params).fetchall()
    items = [_row_to_dict(r) for r in rows]
    return {"items": items, "total": len(items)}


@api_router.post("/snippets/bulk")
async def bulk_import_snippets(payload: SnippetBulkImportRequest) -> dict[str, Any]:
    result = library_migration.bulk_import_snippets(payload)
    if not result["dry_run"] and result["imported"] > 0:
        await ws_hub.broadcast(
            "data_changed",
            {"entity": "snippets", "action": "bulk_imported", "count": result["imported"]},
        )
    return result


@api_router.post("/snippets", status_code=status.HTTP_201_CREATED)
async def create_snippet(payload: SnippetCreate) -> dict[str, Any]:
    trigger = payload.trigger_phrase.strip()
    if not trigger:
        raise HTTPException(status_code=422, detail="trigger_phrase must not be blank.")

    try:
        with database.get_connection() as conn:
            cur = conn.execute(
                "INSERT INTO snippets (trigger_phrase, content, scope) VALUES (?, ?, ?)",
                (trigger, payload.content, payload.scope),
            )
            item_id = int(cur.lastrowid or 0)
            row = conn.execute("SELECT * FROM snippets WHERE id = ?", (item_id,)).fetchone()
            conn.commit()
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Snippet trigger already exists.") from exc

    item = _row_to_dict(row)
    await ws_hub.broadcast("data_changed", {"entity": "snippets", "action": "created", "id": item_id})
    return item


@api_router.patch("/snippets/{item_id}")
async def update_snippet(item_id: int, payload: SnippetUpdate) -> dict[str, Any]:
    updates = payload.model_dump(exclude_unset=True)
    with database.get_connection() as conn:
        existing = conn.execute("SELECT * FROM snippets WHERE id = ?", (item_id,)).fetchone()
        if existing is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Snippet not found.")

        updated = False
        if updates:
            fields: list[str] = []
            values: list[Any] = []
            for col in ("trigger_phrase", "content", "scope"):
                if col in updates and updates[col] is not None:
                    val = str(updates[col]).strip() if col != "content" else str(updates[col])
                    if col == "trigger_phrase" and not val:
                        raise HTTPException(status_code=422, detail="trigger_phrase must not be blank.")
                    fields.append(f"{col} = ?")
                    values.append(val)
            if fields:
                values.append(item_id)
                try:
                    conn.execute(f"UPDATE snippets SET {', '.join(fields)} WHERE id = ?", values)
                    conn.commit()
                    updated = True
                except sqlite3.IntegrityError as exc:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Snippet trigger conflicts with an existing entry.",
                    ) from exc

        row = conn.execute("SELECT * FROM snippets WHERE id = ?", (item_id,)).fetchone()

    item = _row_to_dict(row)
    if updated:
        await ws_hub.broadcast("data_changed", {"entity": "snippets", "action": "updated", "id": item_id})
    return item


@api_router.delete("/snippets/{item_id}")
async def delete_snippet(item_id: int) -> dict[str, Any]:
    with database.get_connection() as conn:
        cur = conn.execute("DELETE FROM snippets WHERE id = ?", (item_id,))
        conn.commit()
    if cur.rowcount == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Snippet not found.")
    await ws_hub.broadcast("data_changed", {"entity": "snippets", "action": "deleted", "id": item_id})
    return {"deleted": True, "id": item_id}


# ---------------------------------------------------------------------------
# Scratchpad CRUD
# ---------------------------------------------------------------------------


@api_router.get("/scratchpad")
def list_scratchpad(
    q: str | None = Query(default=None),
    pinned: bool | None = Query(default=None),
) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[Any] = []
    if q and q.strip():
        like = _escape_like(q.strip())
        clauses.append("(title LIKE ? ESCAPE '\\' OR content LIKE ? ESCAPE '\\')")
        params.extend([like, like])
    if pinned is not None:
        clauses.append("pinned = ?")
        params.append(int(pinned))

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with database.get_connection() as conn:
        rows = conn.execute(
            f"SELECT * FROM scratchpad {where_sql} ORDER BY pinned DESC, updated_at DESC, id DESC",
            params,
        ).fetchall()
    items = [_row_to_dict(r) for r in rows]
    for item in items:
        item["pinned"] = bool(item["pinned"])
    return {"items": items, "total": len(items)}


@api_router.post("/scratchpad", status_code=status.HTTP_201_CREATED)
async def create_scratchpad_note(payload: ScratchpadCreate) -> dict[str, Any]:
    with database.get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO scratchpad (title, content, pinned) VALUES (?, ?, ?)",
            (payload.title.strip(), payload.content, int(payload.pinned)),
        )
        item_id = int(cur.lastrowid or 0)
        row = conn.execute("SELECT * FROM scratchpad WHERE id = ?", (item_id,)).fetchone()
        conn.commit()
    item = _row_to_dict(row)
    item["pinned"] = bool(item["pinned"])
    await ws_hub.broadcast("data_changed", {"entity": "scratchpad", "action": "created", "id": item_id})
    return item


@api_router.patch("/scratchpad/{item_id}")
async def update_scratchpad_note(item_id: int, payload: ScratchpadUpdate) -> dict[str, Any]:
    updates = payload.model_dump(exclude_unset=True)
    with database.get_connection() as conn:
        existing = conn.execute("SELECT * FROM scratchpad WHERE id = ?", (item_id,)).fetchone()
        if existing is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scratchpad note not found.")

        fields: list[str] = []
        values: list[Any] = []
        if "title" in updates and updates["title"] is not None:
            fields.append("title = ?")
            values.append(str(updates["title"]).strip())
        if "content" in updates and updates["content"] is not None:
            fields.append("content = ?")
            values.append(str(updates["content"]))
        if "pinned" in updates and updates["pinned"] is not None:
            fields.append("pinned = ?")
            values.append(int(bool(updates["pinned"])))

        updated = False
        if fields:
            fields.append("updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')")
            values.append(item_id)
            conn.execute(f"UPDATE scratchpad SET {', '.join(fields)} WHERE id = ?", values)
            conn.commit()
            updated = True

        row = conn.execute("SELECT * FROM scratchpad WHERE id = ?", (item_id,)).fetchone()

    item = _row_to_dict(row)
    item["pinned"] = bool(item["pinned"])
    if updated:
        await ws_hub.broadcast("data_changed", {"entity": "scratchpad", "action": "updated", "id": item_id})
    return item


@api_router.delete("/scratchpad/{item_id}")
async def delete_scratchpad_note(item_id: int) -> dict[str, Any]:
    with database.get_connection() as conn:
        cur = conn.execute("DELETE FROM scratchpad WHERE id = ?", (item_id,))
        conn.commit()
    if cur.rowcount == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scratchpad note not found.")
    await ws_hub.broadcast("data_changed", {"entity": "scratchpad", "action": "deleted", "id": item_id})
    return {"deleted": True, "id": item_id}


@api_router.post("/scratchpad/{item_id}/transform")
async def transform_scratchpad_note(
    item_id: int,
    request: Request,
    payload: ScratchpadTransformRequest | None = None,
) -> dict[str, Any]:
    """Preview or persist a Transform on a Scratchpad note without writing to history."""
    body = payload or ScratchpadTransformRequest()
    requested_transform = (body.transform_name or "").strip()

    with database.get_connection() as conn:
        row = conn.execute("SELECT * FROM scratchpad WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scratchpad note not found.")

        original_content = str(row["content"] or "")
        source_text = original_content.strip()
        if not source_text:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Scratchpad note content must not be blank.",
            )

        clean_transform = ""
        if requested_transform:
            resolved = _resolve_valid_transform_name(conn, requested_transform)
            if resolved is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transform not found.")
            clean_transform = resolved

        resolved_mode_name = ""
        mode_local_only = False
        if body.mode_name is not None and body.mode_name.strip():
            m_row = conn.execute(
                "SELECT name, local_only FROM modes WHERE LOWER(name) = LOWER(?) AND enabled = 1",
                (body.mode_name.strip(),),
            ).fetchone()
            if m_row is not None:
                resolved_mode_name = str(m_row["name"])
                mode_local_only = bool(m_row["local_only"])

    settings = database.get_all_settings()
    effective_local_only = bool(
        body.force_local or settings.get("local_only_mode", False) or mode_local_only
    )

    cleanup_engine = _get_cleanup_engine(request)
    cleanup_result = await asyncio.to_thread(
        cleanup_engine.preview,
        source_text,
        mode_name=resolved_mode_name or None,
        transform_name=clean_transform,
        allow_disabled_transform=True,
        force_local=effective_local_only,
    )
    transformed_content = cleanup_result.cleaned_text

    if body.persist:
        with database.get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            cur = conn.execute(
                """
                UPDATE scratchpad
                SET content = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE id = ?
                """,
                (transformed_content, item_id),
            )
            if cur.rowcount == 0:
                conn.rollback()
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Scratchpad note not found.",
                )
            updated_row = conn.execute("SELECT * FROM scratchpad WHERE id = ?", (item_id,)).fetchone()
            if updated_row is None:
                conn.rollback()
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Scratchpad note not found.",
                )
            conn.commit()
        note_dict = _row_to_dict(updated_row)
        note_dict["pinned"] = bool(note_dict["pinned"])
        await ws_hub.broadcast("data_changed", {"entity": "scratchpad", "action": "updated", "id": item_id})
    else:
        note_dict = _row_to_dict(row)
        note_dict["pinned"] = bool(note_dict["pinned"])

    return {
        "note": note_dict,
        "original_content": original_content,
        "transformed_content": transformed_content,
        "transform_used": cleanup_result.transform_used,
        "used_llm": bool(cleanup_result.used_llm),
        "forced_local": effective_local_only,
        "persisted": bool(body.persist),
    }


# ---------------------------------------------------------------------------
# Bootstrap My Style, Read-Only Wispr Flow Importer & Context Packs (Phase 8)
# ---------------------------------------------------------------------------


@api_router.post("/import/bootstrap-style")
async def bootstrap_style(payload: BootstrapStyleRequest) -> dict[str, Any]:
    """Analyze writing samples locally and optionally seed Dictionary & Style Mode."""
    outcome = library_migration.analyze_and_bootstrap_style(payload)
    result = outcome["result"]
    if result["applied_dictionary_count"] > 0:
        await ws_hub.broadcast(
            "data_changed",
            {
                "entity": "dictionary",
                "action": "bootstrapped",
                "count": result["applied_dictionary_count"],
            },
        )
    if result["applied_mode"] is not None:
        await ws_hub.broadcast(
            "data_changed",
            {
                "entity": "modes",
                "action": outcome["mode_action"] or "updated",
                "id": result["applied_mode"]["id"],
            },
        )
    return result


@api_router.post("/import/wispr/preview")
def preview_wispr_import(payload: WisprImportPreviewRequest | None = None) -> dict[str, Any]:
    """Strictly read-only preview of local Wispr Flow flow.sqlite & config.json."""
    return library_migration.preview_wispr_import(payload or WisprImportPreviewRequest())


@api_router.post("/import/wispr/apply")
async def apply_wispr_import(payload: WisprImportApplyRequest | None = None) -> dict[str, Any]:
    """Selectively import Wispr Flow data into xoprose.db from strictly read-only sources."""
    result = library_migration.apply_wispr_import(payload or WisprImportApplyRequest())
    for entity in ("dictionary", "snippets", "transforms", "scratchpad", "history"):
        count = int(result["imported"].get(entity, 0))
        if count > 0:
            await ws_hub.broadcast(
                "data_changed",
                {"entity": entity, "action": "imported", "count": count},
            )
    if result["total_imported"] > 0:
        await ws_hub.broadcast(
            "data_changed",
            {
                "entity": "wispr_import",
                "action": "completed",
                "total_imported": result["total_imported"],
            },
        )
    if result["imported"].get("transforms", 0) > 0:
        ws_hub.reload_coordinator_hotkeys()
    return result


@api_router.get("/context-pack/export")
def export_context_pack(
    scope: Literal["all", "personal", "shared"] = Query(default="all"),
    include_modes: bool = Query(default=True),
    include_transforms: bool = Query(default=True),
    name: str = Query(default="XoProse Context Pack", max_length=120),
) -> dict[str, Any]:
    """Export Dictionary, Snippets, Style Modes, and Transforms as a shareable JSON Context Pack."""
    return library_migration.export_context_pack(
        scope=scope,
        include_modes=include_modes,
        include_transforms=include_transforms,
        name=name,
    )


@api_router.post("/context-pack/import")
async def import_context_pack(payload: ContextPackImportRequest) -> dict[str, Any]:
    """Validate and idempotently import a shareable JSON Context Pack."""
    outcome = library_migration.import_context_pack(payload)
    result = outcome["result"]
    if outcome["settings_changed"]:
        await ws_hub.broadcast(
            "settings_updated",
            {"updated_keys": ["auto_apply_transform"], "settings": outcome["all_settings"]},
        )
        await ws_hub.broadcast("daemon_status", ws_hub.get_status_payload())
    if outcome["transforms_changed"]:
        ws_hub.reload_coordinator_hotkeys()
    if result["total_imported"] + result["total_updated"] > 0:
        await ws_hub.broadcast(
            "data_changed",
            {
                "entity": "context_pack",
                "action": "imported",
                "imported": result["imported"],
                "updated": result["updated"],
            },
        )
    return result


# ---------------------------------------------------------------------------
# Style Modes CRUD
# ---------------------------------------------------------------------------


@api_router.get("/modes")
def list_modes(
    category: str | None = Query(default=None),
    enabled: bool | None = Query(default=None),
) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[Any] = []
    if category and category.strip():
        clauses.append("LOWER(category) = LOWER(?)")
        params.append(category.strip())
    if enabled is not None:
        clauses.append("enabled = ?")
        params.append(int(enabled))

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with database.get_connection() as conn:
        rows = conn.execute(f"SELECT * FROM modes {where_sql} ORDER BY id ASC", params).fetchall()
    items = [_row_to_dict(r) for r in rows]
    for item in items:
        item["local_only"] = bool(item["local_only"])
        item["enabled"] = bool(item["enabled"])
    return {"items": items, "total": len(items)}


def _normalize_app_match(raw: str) -> str:
    return ",".join(tok.strip() for tok in (raw or "").split(",") if tok.strip())


@api_router.post("/modes", status_code=status.HTTP_201_CREATED)
async def create_mode(payload: ModeCreate) -> dict[str, Any]:
    name = payload.name.strip()
    category = payload.category.strip()
    if not name or not category:
        raise HTTPException(status_code=422, detail="name and category must not be blank.")
    tone = payload.tone.strip() or "casual"
    app_match = _normalize_app_match(payload.app_match)

    try:
        with database.get_connection() as conn:
            dup = conn.execute(
                "SELECT id FROM modes WHERE LOWER(name) = LOWER(?)",
                (name,),
            ).fetchone()
            if dup is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Style mode name already exists.",
                )
            cur = conn.execute(
                """
                INSERT INTO modes (name, category, app_match, tone, system_prompt, local_only, enabled)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    name,
                    category,
                    app_match,
                    tone,
                    payload.system_prompt,
                    int(payload.local_only),
                    int(payload.enabled),
                ),
            )
            item_id = int(cur.lastrowid or 0)
            row = conn.execute("SELECT * FROM modes WHERE id = ?", (item_id,)).fetchone()
            conn.commit()
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Style mode name already exists.") from exc

    item = _row_to_dict(row)
    item["local_only"] = bool(item["local_only"])
    item["enabled"] = bool(item["enabled"])
    await ws_hub.broadcast("data_changed", {"entity": "modes", "action": "created", "id": item_id})
    return item


@api_router.patch("/modes/{item_id}")
async def update_mode(item_id: int, payload: ModeUpdate) -> dict[str, Any]:
    updates = payload.model_dump(exclude_unset=True)
    with database.get_connection() as conn:
        existing = conn.execute("SELECT * FROM modes WHERE id = ?", (item_id,)).fetchone()
        if existing is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Style mode not found.")

        is_default_mode = str(existing["name"]) in database.DEFAULT_MODE_NAMES
        fields: list[str] = []
        values: list[Any] = []
        for col in ("name", "category", "app_match", "tone", "system_prompt", "local_only", "enabled"):
            if col in updates and updates[col] is not None:
                if col in ("local_only", "enabled"):
                    val: Any = int(bool(updates[col]))
                elif col == "system_prompt":
                    val = str(updates[col])
                elif col == "app_match":
                    val = _normalize_app_match(str(updates[col]))
                else:
                    val = str(updates[col]).strip()
                    if col in ("name", "category", "tone") and not val:
                        raise HTTPException(status_code=422, detail=f"{col} must not be blank.")
                    if col == "name":
                        if is_default_mode:
                            if val.lower() != str(existing["name"]).lower():
                                raise HTTPException(
                                    status_code=status.HTTP_409_CONFLICT,
                                    detail="Default style modes cannot be renamed.",
                                )
                            val = str(existing["name"])
                        dup = conn.execute(
                            "SELECT id FROM modes WHERE LOWER(name) = LOWER(?) AND id != ?",
                            (val, item_id),
                        ).fetchone()
                        if dup is not None:
                            raise HTTPException(
                                status_code=status.HTTP_409_CONFLICT,
                                detail="Style mode name conflicts with an existing mode.",
                            )
                    elif col == "category" and is_default_mode:
                        if val.lower() != str(existing["category"]).lower():
                            raise HTTPException(
                                status_code=status.HTTP_409_CONFLICT,
                                detail="Default style mode categories cannot be changed.",
                            )
                        val = str(existing["category"])
                fields.append(f"{col} = ?")
                values.append(val)

        updated = False
        if fields:
            values.append(item_id)
            try:
                conn.execute(f"UPDATE modes SET {', '.join(fields)} WHERE id = ?", values)
                conn.commit()
                updated = True
            except sqlite3.IntegrityError as exc:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Style mode name conflicts with an existing mode.",
                ) from exc

        row = conn.execute("SELECT * FROM modes WHERE id = ?", (item_id,)).fetchone()

    item = _row_to_dict(row)
    item["local_only"] = bool(item["local_only"])
    item["enabled"] = bool(item["enabled"])
    if updated:
        await ws_hub.broadcast("data_changed", {"entity": "modes", "action": "updated", "id": item_id})
    return item


@api_router.delete("/modes/{item_id}")
async def delete_mode(item_id: int) -> dict[str, Any]:
    with database.get_connection() as conn:
        existing = conn.execute("SELECT id, name FROM modes WHERE id = ?", (item_id,)).fetchone()
        if existing is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Style mode not found.")
        if str(existing["name"]) in database.DEFAULT_MODE_NAMES:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Default style modes cannot be deleted; disable them instead.",
            )
        conn.execute("DELETE FROM modes WHERE id = ?", (item_id,))
        conn.commit()
    await ws_hub.broadcast("data_changed", {"entity": "modes", "action": "deleted", "id": item_id})
    return {"deleted": True, "id": item_id}


# ---------------------------------------------------------------------------
# Transforms CRUD & Live Preview
# ---------------------------------------------------------------------------


def _validate_and_canonicalize_hotkey(
    conn: sqlite3.Connection,
    raw_hotkey: str,
    *,
    exclude_id: int | None = None,
) -> str:
    """Validate a transform hotkey with hotkeys.parse_hotkey and enforce uniqueness."""
    trimmed = raw_hotkey.strip()
    if not trimmed:
        return ""
    try:
        parsed = hotkeys.parse_hotkey(trimmed)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Invalid hotkey '{trimmed}': {exc}",
        ) from exc

    canonical = parsed.canonical

    raw_primary = _get_setting_in_conn(conn, "hotkey", database.DEFAULT_SETTINGS["hotkey"])
    try:
        primary_canonical = hotkeys.parse_hotkey(str(raw_primary or "ctrl+win")).canonical
    except ValueError:
        primary_canonical = "ctrl+win"
    if canonical.lower() == primary_canonical.lower():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Transform hotkey conflicts with the primary dictation hotkey.",
        )

    if not parsed.modifiers or parsed.trigger_vk is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Transform hotkey must include at least one modifier and a trigger key (e.g. win+alt+3).",
        )

    if exclude_id is None:
        dup = conn.execute(
            "SELECT id, name FROM transforms WHERE LOWER(hotkey) = LOWER(?)",
            (canonical,),
        ).fetchone()
    else:
        dup = conn.execute(
            "SELECT id, name FROM transforms WHERE LOWER(hotkey) = LOWER(?) AND id != ?",
            (canonical, exclude_id),
        ).fetchone()
    if dup is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Hotkey '{canonical}' is already assigned to '{dup['name']}'.",
        )
    return canonical


@api_router.get("/transforms")
def list_transforms(enabled: bool | None = Query(default=None)) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[Any] = []
    if enabled is not None:
        clauses.append("enabled = ?")
        params.append(int(enabled))

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with database.get_connection() as conn:
        rows = conn.execute(f"SELECT * FROM transforms {where_sql} ORDER BY id ASC", params).fetchall()
    items = [_row_to_dict(r) for r in rows]
    for item in items:
        item["is_default"] = bool(item["is_default"])
        item["enabled"] = bool(item["enabled"])
    return {"items": items, "total": len(items)}


@api_router.post("/transforms", status_code=status.HTTP_201_CREATED)
async def create_transform(payload: TransformCreate) -> dict[str, Any]:
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="name must not be blank.")
    if not payload.system_prompt.strip():
        raise HTTPException(status_code=422, detail="system_prompt must not be blank.")

    try:
        with database.get_connection() as conn:
            dup = conn.execute(
                "SELECT id FROM transforms WHERE LOWER(name) = LOWER(?)",
                (name,),
            ).fetchone()
            if dup is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Transform name already exists.",
                )
            canonical_hotkey = _validate_and_canonicalize_hotkey(conn, payload.hotkey)
            cur = conn.execute(
                """
                INSERT INTO transforms (name, hotkey, description, system_prompt, is_default, enabled)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    name,
                    canonical_hotkey,
                    payload.description.strip(),
                    payload.system_prompt,
                    0,
                    int(payload.enabled),
                ),
            )
            item_id = int(cur.lastrowid or 0)
            row = conn.execute("SELECT * FROM transforms WHERE id = ?", (item_id,)).fetchone()
            conn.commit()
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Transform name already exists.") from exc

    item = _row_to_dict(row)
    item["is_default"] = bool(item["is_default"])
    item["enabled"] = bool(item["enabled"])
    ws_hub.reload_coordinator_hotkeys()
    await ws_hub.broadcast("data_changed", {"entity": "transforms", "action": "created", "id": item_id})
    return item


@api_router.post("/transforms/preview")
async def preview_transform(request: Request, body: TransformPreviewRequest) -> dict[str, Any]:
    """Run a non-destructive live preview of Standard Cleanup, a saved Transform, or an unsaved draft prompt."""
    source_text = body.text.strip()
    if not source_text:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="text must not be blank.",
        )

    draft_prompt = (body.system_prompt or "").strip()
    resolved_transform_name = ""
    resolved_mode_name = ""
    mode_local_only = False

    with database.get_connection() as conn:
        if body.transform_id is not None:
            t_row = conn.execute(
                "SELECT name FROM transforms WHERE id = ?",
                (body.transform_id,),
            ).fetchone()
            if t_row is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transform not found.")
            resolved_transform_name = str(t_row["name"])
        elif body.transform_name is not None and body.transform_name.strip():
            requested_name = body.transform_name.strip()
            resolved = _resolve_valid_transform_name(conn, requested_name)
            if resolved is None:
                if not draft_prompt:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transform not found.")
                resolved_transform_name = requested_name
            else:
                resolved_transform_name = resolved

        if body.mode_name is not None and body.mode_name.strip():
            m_row = conn.execute(
                "SELECT name, local_only FROM modes WHERE LOWER(name) = LOWER(?) AND enabled = 1",
                (body.mode_name.strip(),),
            ).fetchone()
            if m_row is not None:
                resolved_mode_name = str(m_row["name"])
                mode_local_only = bool(m_row["local_only"])

    if draft_prompt:
        effective_transform_name = resolved_transform_name or (body.transform_name or "").strip() or "Custom Preview"
        custom_system_prompt: str | None = draft_prompt
    elif resolved_transform_name:
        effective_transform_name = resolved_transform_name
        custom_system_prompt = None
    else:
        effective_transform_name = ""
        custom_system_prompt = None

    settings = database.get_all_settings()
    privacy_blocked = (
        _is_privacy_blocked(body.app_name, body.window_title, settings)
        or body.app_name.strip().lower() == "private"
    )
    effective_local_only = bool(
        body.force_local
        or settings.get("local_only_mode", False)
        or privacy_blocked
        or mode_local_only
    )

    cleanup_engine = _get_cleanup_engine(request)
    cleanup_result = await asyncio.to_thread(
        cleanup_engine.process,
        source_text,
        mode_name=resolved_mode_name or None,
        transform_name=effective_transform_name,
        explicit_intent="dictate",
        force_local=effective_local_only,
        custom_system_prompt=custom_system_prompt,
        allow_disabled_transform=True,
    )

    if privacy_blocked:
        preview_note = "Processed 100% locally (Privacy Blocklist matched)."
    elif effective_local_only:
        preview_note = "Processed 100% locally (Local-Only / deterministic fallback)."
    elif cleanup_result.used_llm:
        preview_note = "Processed with BYOK LLM provider."
    else:
        preview_note = "Processed 100% locally (deterministic fallback — no cloud LLM key active)."

    return {
        "raw_text": source_text,
        "cleaned_text": cleanup_result.cleaned_text,
        "transform_used": cleanup_result.transform_used,
        "mode_used": resolved_mode_name,
        "used_llm": bool(cleanup_result.used_llm),
        "forced_local": effective_local_only,
        "privacy_blocked": privacy_blocked,
        "fixes_count": int(cleanup_result.fixes_count),
        "dict_fixes_count": int(cleanup_result.dict_fixes_count),
        "preview_note": preview_note,
    }


@api_router.patch("/transforms/{item_id}")
async def update_transform(item_id: int, payload: TransformUpdate) -> dict[str, Any]:
    updates = payload.model_dump(exclude_unset=True)
    sync_settings_changed = False
    all_settings: dict[str, Any] = {}
    with database.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute("SELECT * FROM transforms WHERE id = ?", (item_id,)).fetchone()
        if existing is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transform not found.")

        is_builtin = bool(existing["is_default"])
        if is_builtin and "is_default" in updates and updates["is_default"] is False:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Built-in transforms cannot lose default protection.",
            )

        fields: list[str] = []
        values: list[Any] = []
        for col in ("name", "hotkey", "description", "system_prompt", "is_default", "enabled"):
            if col in updates and updates[col] is not None:
                if col in ("is_default", "enabled"):
                    val: Any = int(bool(updates[col]))
                elif col == "hotkey":
                    val = _validate_and_canonicalize_hotkey(conn, str(updates[col]), exclude_id=item_id)
                elif col == "system_prompt":
                    val = str(updates[col])
                    if not val.strip():
                        raise HTTPException(status_code=422, detail="system_prompt must not be blank.")
                else:
                    val = str(updates[col]).strip()
                    if col == "name":
                        if not val:
                            raise HTTPException(status_code=422, detail="name must not be blank.")
                        if is_builtin:
                            if val.lower() != str(existing["name"]).lower():
                                raise HTTPException(
                                    status_code=status.HTTP_409_CONFLICT,
                                    detail="Built-in transforms cannot be renamed.",
                                )
                            val = str(existing["name"])
                        dup = conn.execute(
                            "SELECT id FROM transforms WHERE LOWER(name) = LOWER(?) AND id != ?",
                            (val, item_id),
                        ).fetchone()
                        if dup is not None:
                            raise HTTPException(
                                status_code=status.HTTP_409_CONFLICT,
                                detail="Transform name conflicts with an existing transform.",
                            )
                fields.append(f"{col} = ?")
                values.append(val)

        updated = False
        if fields:
            values.append(item_id)
            try:
                conn.execute(f"UPDATE transforms SET {', '.join(fields)} WHERE id = ?", values)
                updated = True
            except sqlite3.IntegrityError as exc:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Transform name conflicts with an existing transform.",
                ) from exc

        row = conn.execute("SELECT * FROM transforms WHERE id = ?", (item_id,)).fetchone()
        item = _row_to_dict(row)
        item["is_default"] = bool(item["is_default"])
        item["enabled"] = bool(item["enabled"])

        if updated:
            current_auto = str(_get_setting_in_conn(conn, "auto_apply_transform", "") or "").strip()
            old_name = str(existing["name"])
            if current_auto and current_auto.lower() == old_name.lower():
                if not item["enabled"]:
                    _upsert_setting_in_conn(conn, "auto_apply_transform", "")
                    sync_settings_changed = True
                elif str(item["name"]) != old_name:
                    _upsert_setting_in_conn(conn, "auto_apply_transform", str(item["name"]))
                    sync_settings_changed = True
            if sync_settings_changed:
                s_rows = conn.execute("SELECT key, value FROM settings ORDER BY key").fetchall()
                all_settings = {r["key"]: json.loads(r["value"]) for r in s_rows}
            conn.commit()

    if updated:
        if sync_settings_changed:
            await ws_hub.broadcast(
                "settings_updated",
                {"updated_keys": ["auto_apply_transform"], "settings": all_settings},
            )
            await ws_hub.broadcast("daemon_status", ws_hub.get_status_payload())

        ws_hub.reload_coordinator_hotkeys()
        await ws_hub.broadcast("data_changed", {"entity": "transforms", "action": "updated", "id": item_id})
    return item


@api_router.delete("/transforms/{item_id}")
async def delete_transform(item_id: int) -> dict[str, Any]:
    sync_settings_changed = False
    all_settings: dict[str, Any] = {}
    with database.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute("SELECT id, name, is_default FROM transforms WHERE id = ?", (item_id,)).fetchone()
        if existing is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transform not found.")
        if bool(existing["is_default"]):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Built-in transforms cannot be deleted; disable them instead.",
            )
        conn.execute("DELETE FROM transforms WHERE id = ?", (item_id,))

        current_auto = str(_get_setting_in_conn(conn, "auto_apply_transform", "") or "").strip()
        if current_auto and current_auto.lower() == str(existing["name"]).lower():
            _upsert_setting_in_conn(conn, "auto_apply_transform", "")
            sync_settings_changed = True
            s_rows = conn.execute("SELECT key, value FROM settings ORDER BY key").fetchall()
            all_settings = {r["key"]: json.loads(r["value"]) for r in s_rows}
        conn.commit()

    if sync_settings_changed:
        await ws_hub.broadcast(
            "settings_updated",
            {"updated_keys": ["auto_apply_transform"], "settings": all_settings},
        )
        await ws_hub.broadcast("daemon_status", ws_hub.get_status_payload())

    ws_hub.reload_coordinator_hotkeys()
    await ws_hub.broadcast("data_changed", {"entity": "transforms", "action": "deleted", "id": item_id})
    return {"deleted": True, "id": item_id}


# ---------------------------------------------------------------------------
# LAN QR Pairing Info
# ---------------------------------------------------------------------------


def _truthy_env(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _origin_parts(request: Request) -> tuple[str | None, int | None]:
    """Return (scheme, port) of the browser page that called the API (Origin, then Referer)."""
    for header in ("origin", "referer"):
        raw = (request.headers.get(header) or "").strip()
        if not raw:
            continue
        try:
            parsed = urlparse(raw)
            scheme = parsed.scheme.lower()
            if scheme not in {"http", "https"} or not parsed.hostname:
                continue
            port = parsed.port or (443 if scheme == "https" else 80)
            return scheme, port
        except ValueError:
            continue
    return None, None


def _resolve_pairing_origin(request: Request, frontend_port: int | None = None) -> tuple[str, int]:
    """Resolve the (scheme, frontend_port) used in QR/companion URLs.

    Scheme: XOPROSE_HTTPS=1 forces https; otherwise Origin/Referer, then request scheme.
    Port: explicit ``frontend_port`` > XOPROSE_FRONTEND_PORT > Origin/Referer port > 5173.
    """
    origin_scheme, origin_port = _origin_parts(request)
    if _truthy_env("XOPROSE_HTTPS"):
        scheme = "https"
    else:
        scheme = origin_scheme or request.url.scheme or "http"
    port: int | None = frontend_port
    if port is None:
        env_port = os.environ.get("XOPROSE_FRONTEND_PORT", "").strip()
        if env_port.isdigit() and 1 <= int(env_port) <= 65535:
            port = int(env_port)
    if port is None:
        port = origin_port
    if port is None:
        port = 5173
    return scheme, port


def _build_pairing_response(request: Request, *, force_refresh: bool = False, frontend_port: int | None = None) -> dict[str, Any]:
    session = _get_or_create_pairing_session(request, force_refresh=force_refresh)
    lan_ip = _detect_lan_ip()
    scheme, frontend_port = _resolve_pairing_origin(request, frontend_port)
    api_port = int(request.url.port or 8765)
    api_tls = scheme == "https" and _truthy_env("XOPROSE_API_TLS")
    if scheme == "https" and not api_tls:
        # Plain-HTTP API cannot be called from an HTTPS page (mixed content): use the
        # HTTPS dev server's same-origin /api and /ws proxy instead.
        api_url = f"https://{lan_ip}:{frontend_port}"
        ws_url = f"wss://{lan_ip}:{frontend_port}/ws"
    else:
        api_url = f"{scheme}://{lan_ip}:{api_port}"
        ws_url = f"{'wss' if scheme == 'https' else 'ws'}://{lan_ip}:{api_port}/ws"
    token = str(session["token"])
    query = urlencode({"pair": token, "api": api_url, "token": token})
    companion_url = f"{scheme}://{lan_ip}:{frontend_port}/mobile?{query}"
    pair_url = f"{scheme}://{lan_ip}:{frontend_port}/mobile?{urlencode({'pair': token})}"

    return {
        "app_name": database.APP_NAME,
        "lan_ip": lan_ip,
        "scheme": scheme,
        "api_port": api_port,
        "frontend_port": frontend_port,
        "api_url": api_url,
        "ws_url": ws_url,
        "companion_url": companion_url,
        "pair_url": pair_url,
        "token": token,
        "created_at": session["created_at"],
        "qr_payload": companion_url,
        "qr_data_url": _build_qr_data_url(companion_url),
        "connected_clients": ws_hub.connected_clients,
    }


@api_router.get("/pairing")
def get_pairing_info(
    request: Request,
    frontend_port: int | None = Query(default=None, ge=1, le=65535),
) -> dict[str, Any]:
    """Return local LAN pairing URL, session token, and locally generated QR code data URL."""
    return _build_pairing_response(request, force_refresh=False, frontend_port=frontend_port)


@api_router.post("/pairing/refresh")
def refresh_pairing_token(
    request: Request,
    frontend_port: int | None = Query(default=None, ge=1, le=65535),
) -> dict[str, Any]:
    """Rotate the local LAN pairing token and return a fresh QR code payload."""
    return _build_pairing_response(request, force_refresh=True, frontend_port=frontend_port)

@api_router.get("/pairing/verify")
def verify_pairing_token(
    request: Request,
    pair: str | None = Query(default=None),
    token: str | None = Query(default=None),
) -> dict[str, Any]:
    """Verify a mobile companion `?pair=` or `?token=` query value and return daemon capabilities."""
    session = _get_or_create_pairing_session(request, force_refresh=False)
    expected = str(session.get("token") or "")
    candidate = (pair or token or "").strip()
    valid = bool(candidate and expected and secrets.compare_digest(candidate, expected))

    settings = database.get_all_settings()
    raw_langs = settings.get("languages")
    languages = (
        [str(item) for item in raw_langs if str(item).strip()]
        if isinstance(raw_langs, list) and raw_langs
        else ["en-GB", "ur"]
    )
    local_only = bool(settings.get("local_only_mode", False))
    engine = "local" if local_only else str(settings.get("engine") or "hybrid")
    lan_ip = _detect_lan_ip()
    api_port = int(request.url.port or 8765)

    return {
        "app_name": database.APP_NAME,
        "valid": valid,
        "token_supplied": bool(candidate),
        "lan_ip": lan_ip,
        "api_url": f"http://{lan_ip}:{api_port}",
        "ws_url": f"ws://{lan_ip}:{api_port}/ws",
        "languages": languages,
        "engine": engine,
        "local_only_mode": local_only,
        "connected_clients": ws_hub.connected_clients,
    }


async def process_remote_mic_push(
    app_obj: Any,
    payload: MobileRemoteMicPushRequest,
) -> dict[str, Any]:
    """Clean, persist, broadcast, and optionally live-paste a mobile Remote Mic transcript."""
    raw_text = payload.raw_text.strip()
    if not raw_text:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="raw_text must not be blank.",
        )

    session = getattr(app_obj.state, "pairing_session", None)
    if not isinstance(session, dict) or not session.get("token"):
        session = {"token": secrets.token_urlsafe(24), "created_at": utc_now_iso()}
        app_obj.state.pairing_session = session

    token_verified: bool | None = None
    supplied_token = (payload.pairing_token or "").strip()
    if supplied_token:
        token_verified = secrets.compare_digest(supplied_token, str(session["token"]))
    elif payload.require_valid_token:
        token_verified = False

    if payload.require_valid_token and not token_verified:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired pairing token.",
        )

    settings = database.get_all_settings()
    privacy_blocked = (
        _is_privacy_blocked(payload.app_name, payload.window_title, settings)
        or payload.app_name.strip().lower() == "private"
    )
    effective_local = bool(payload.force_local or settings.get("local_only_mode", False) or privacy_blocked)
    safe_window_title = "" if privacy_blocked else payload.window_title

    cleanup_engine = getattr(app_obj.state, "cleanup_engine", None)
    if cleanup_engine is None:
        cleanup_engine = CleanupEngine()
        app_obj.state.cleanup_engine = cleanup_engine

    ctx_engine = getattr(app_obj.state, "context_engine", None)
    if ctx_engine is None:
        ctx_engine = ContextEngine()
        app_obj.state.context_engine = ctx_engine

    source_device = (payload.source_device or "mobile").strip() or "mobile"
    badge = f"🔒 Local • {source_device.title()}" if privacy_blocked else f"{source_device.title()} • Remote Mic"
    await ws_hub.set_state_and_broadcast("processing", context_badge=badge)

    try:
        if payload.skip_cleanup and payload.cleaned_text and payload.cleaned_text.strip():
            cleaned_text = payload.cleaned_text.strip()
            intent = "dictate"
            fixes_count = 0
            dict_fixes_count = 0
            transform_used = (payload.transform_name or "").strip()
        else:
            cleanup_result = await asyncio.to_thread(
                cleanup_engine.process,
                raw_text,
                mode_name=payload.mode_name or None,
                transform_name=payload.transform_name or None,
                force_local=effective_local,
            )
            cleaned_text = cleanup_result.cleaned_text
            intent = cleanup_result.intent
            fixes_count = cleanup_result.fixes_count
            dict_fixes_count = cleanup_result.dict_fixes_count
            transform_used = cleanup_result.transform_used

        langs = settings.get("languages")
        default_lang = str(langs[0]) if isinstance(langs, list) and langs else "en-GB"
        has_urdu = any("\u0600" <= ch <= "\u06ff" for ch in (cleaned_text or raw_text))
        resolved_lang = payload.language.strip() if payload.language.strip() else ("ur" if has_urdu else default_lang)
        resolved_engine = (
            "local"
            if effective_local
            else (payload.engine.strip() or str(settings.get("engine") or "hybrid"))
        )

        entry: dict[str, Any] | None = None
        if payload.save_history:
            entry = _insert_history_row(
                raw_text=raw_text,
                cleaned_text=cleaned_text,
                app_name=payload.app_name or "XoProse Mobile",
                window_title=safe_window_title,
                category=payload.category or "Other",
                mode_name=payload.mode_name,
                transform_used=transform_used,
                intent=intent,
                engine=resolved_engine,
                language=resolved_lang,
                duration_ms=payload.duration_ms,
                latency_ms=payload.latency_ms,
                fixes_count=fixes_count,
                dict_fixes_count=dict_fixes_count,
                source_device=source_device,
            )
            await ws_hub.record_dictation_completed(entry)
            await ws_hub.broadcast("data_changed", {"entity": "history", "action": "created", "id": entry["id"]})

        final_text = cleaned_text.strip() or raw_text
        desktop_delivery: dict[str, Any] = {
            "requested": payload.desktop_action,
            "method_used": "none",
            "delivered": False,
        }
        if payload.desktop_action in ("clipboard", "paste") and final_text:
            method_used = await asyncio.to_thread(_execute_repaste, ctx_engine, final_text, payload.desktop_action)
            desktop_delivery = {
                "requested": payload.desktop_action,
                "method_used": method_used,
                "delivered": True,
            }
            await ws_hub.broadcast(
                "remote_mic_delivered",
                {
                    "text": final_text,
                    "source_device": source_device,
                    "desktop_action": payload.desktop_action,
                    "method_used": method_used,
                    "entry_id": entry["id"] if entry else None,
                },
            )

        return {
            "ok": True,
            "raw_text": raw_text,
            "cleaned_text": cleaned_text,
            "intent": intent,
            "engine": resolved_engine,
            "language": resolved_lang,
            "fixes_count": fixes_count,
            "dict_fixes_count": dict_fixes_count,
            "transform_used": transform_used,
            "entry": entry,
            "desktop_delivery": desktop_delivery,
            "token_verified": token_verified,
            "forced_local": effective_local,
        }
    finally:
        await ws_hub.set_state_and_broadcast("idle", clear_pending=True)


@api_router.post("/mobile/push")
async def mobile_remote_mic_push(
    request: Request,
    payload: MobileRemoteMicPushRequest,
) -> dict[str, Any]:
    """Receive a Remote Mic transcript from a paired phone, save to history, and optionally paste on PC."""
    return await process_remote_mic_push(request.app, payload)


@api_router.get("/feedback/corrections")
async def list_feedback_corrections(
    limit: int = Query(default=100, ge=1, le=500),
    promoted: bool | None = Query(default=None),
) -> dict[str, Any]:
    """List locally captured correction events ordered by frequency and recency."""
    items = feedback.list_correction_events(limit=limit, promoted=promoted)
    return {"items": items, "count": len(items)}


@api_router.post("/feedback/corrections")
async def capture_feedback_corrections(
    payload: FeedbackCorrectionCaptureRequest,
) -> dict[str, Any]:
    """Extract and record correction pairs from an edited transcript, auto-promoting repeated fixes."""
    candidates = feedback.extract_correction_pairs(payload.pasted_text, payload.edited_text)
    recorded = feedback.record_corrections(
        candidates,
        history_id=payload.history_id,
        app_name=payload.app_name,
        category=payload.category,
        language=payload.language,
        source=payload.source,
    )
    promoted_count = sum(1 for item in recorded if int(item.get("promoted_to_dict", 0)) == 1)
    if promoted_count > 0:
        await ws_hub.broadcast(
            "data_changed",
            {"entity": "dictionary", "action": "auto_learned", "count": promoted_count},
        )
    return {
        "captured": recorded,
        "count": len(recorded),
        "promoted_count": promoted_count,
    }


@api_router.post("/feedback/corrections/{event_id}/promote")
async def promote_feedback_correction(event_id: int) -> dict[str, Any]:
    """Promote a captured correction event into the personal dictionary."""
    updated = feedback.promote_correction_event(event_id)
    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Correction event not found")
    await ws_hub.broadcast(
        "data_changed",
        {"entity": "dictionary", "action": "auto_learned", "id": event_id},
    )
    return {"item": updated}
