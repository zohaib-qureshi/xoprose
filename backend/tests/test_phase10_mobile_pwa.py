"""Phase 10 acceptance tests for Mobile Phone PWA, LAN QR Pairing & Remote Mic Handoff."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient
import numpy as np
from PIL import Image
import pytest

from app import database
from app.audio import audio_to_wav_bytes
from app.main import app
from app.stt import TranscriptionResult
from app.ws_hub import ws_hub

REPO_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_PUBLIC = REPO_ROOT / "frontend" / "public"
FRONTEND_INDEX = REPO_ROOT / "frontend" / "index.html"


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Isolated TestClient backed by a fresh temporary SQLite DB and reset WS/app state."""
    db_path = tmp_path / "phase10_xoprose.db"
    monkeypatch.setattr(database, "DEFAULT_DB_PATH", db_path)
    ws_hub.reset()
    app.state.stt_engine = None
    app.state.cleanup_engine = None
    app.state.context_engine = None
    app.state.pairing_session = None
    app.state.test_http_client = None

    with TestClient(app) as test_client:
        yield test_client

    ws_hub.reset()
    app.state.stt_engine = None
    app.state.cleanup_engine = None
    app.state.context_engine = None
    app.state.pairing_session = None
    app.state.test_http_client = None


class FakeMobileSTTEngine:
    """Deterministic STT test double recording language hints and local-only flags."""

    def __init__(
        self,
        raw_text: str = "um let us organize the color palette for the mobile app",
        language: str = "en-GB",
    ) -> None:
        self.raw_text = raw_text
        self.language = language
        self.calls: list[dict[str, Any]] = []

    def transcribe(
        self,
        audio: bytes | np.ndarray,
        *,
        force_local: bool = False,
        languages: list[str] | None = None,
        **_kwargs: Any,
    ) -> TranscriptionResult:
        self.calls.append(
            {
                "byte_len": len(audio),
                "force_local": force_local,
                "languages": languages,
            }
        )
        return TranscriptionResult(
            raw_text=self.raw_text,
            language=self.language,
            engine="local:base",
            duration_ms=2400,
            latency_ms=38,
            fallback_used=False,
        )


class FakeDesktopContextEngine:
    """Spy ContextEngine capturing desktop clipboard copies and live cursor auto-pastes."""

    def __init__(self) -> None:
        self.pasted: list[str] = []
        self.copied: list[str] = []

    def auto_paste(self, text: str) -> bool:
        self.pasted.append(text)
        return True

    def set_text(self, text: str) -> bool:
        self.copied.append(text)
        return True


def test_pwa_manifest_icons_and_service_worker_assets() -> None:
    """Verify installable Mobile PWA manifest, generated PNG/SVG icons, and offline shell SW."""
    manifest_path = FRONTEND_PUBLIC / "manifest.webmanifest"
    assert manifest_path.exists(), "manifest.webmanifest must exist in frontend/public/"

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["short_name"] == "XoProse"
    assert manifest["start_url"] == "/mobile"
    assert manifest["scope"] == "/"
    assert manifest["display"] == "standalone"
    assert manifest["lang"] == "en-GB"

    expected_icons = {
        "icon-192.png": (192, 192),
        "icon-512.png": (512, 512),
        "icon-maskable-512.png": (512, 512),
        "apple-touch-icon.png": (180, 180),
    }
    for filename, dims in expected_icons.items():
        icon_file = FRONTEND_PUBLIC / "icons" / filename
        assert icon_file.exists(), f"Missing generated PWA icon: {filename}"
        with Image.open(icon_file) as img:
            assert img.format == "PNG"
            assert img.size == dims

    svg_icon = FRONTEND_PUBLIC / "icons" / "favicon.svg"
    assert svg_icon.exists()
    assert "<svg" in svg_icon.read_text(encoding="utf-8")

    sw_path = FRONTEND_PUBLIC / "sw.js"
    assert sw_path.exists()
    sw_source = sw_path.read_text(encoding="utf-8")
    assert "xoprose-shell-v2" in sw_source
    assert "'/api/'" in sw_source
    assert "'/ws'" in sw_source

    index_html = FRONTEND_INDEX.read_text(encoding="utf-8")
    assert 'rel="manifest" href="/manifest.webmanifest"' in index_html
    assert 'rel="apple-touch-icon"' in index_html


def test_pairing_url_includes_pair_param_and_verifies_token(client: TestClient) -> None:
    """GET /api/pairing exposes `?pair=` companion URLs and /api/pairing/verify checks tokens."""
    resp = client.get("/api/pairing", params={"frontend_port": 4173})
    assert resp.status_code == 200
    data = resp.json()

    assert data["app_name"] == "XoProse"
    assert data["frontend_port"] == 4173
    token = data["token"]
    assert token

    parsed = urlparse(data["companion_url"])
    assert parsed.path == "/mobile"
    qs = parse_qs(parsed.query)
    assert qs.get("pair") == [token]
    assert qs.get("token") == [token]
    assert data["pair_url"].endswith(f"/mobile?pair={token}")

    png_bytes = base64.b64decode(data["qr_data_url"].split(",", 1)[1])
    assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"

    # Valid token check via ?pair=
    v_ok = client.get("/api/pairing/verify", params={"pair": token})
    assert v_ok.status_code == 200
    v_body = v_ok.json()
    assert v_body["valid"] is True
    assert v_body["token_supplied"] is True
    assert v_body["languages"] == ["en-GB", "ur"]

    # Invalid token check
    v_bad = client.get("/api/pairing/verify", params={"pair": "wrong-token"})
    assert v_bad.status_code == 200
    assert v_bad.json()["valid"] is False

    # Rotating token invalidates previous token
    rotated = client.post("/api/pairing/refresh", params={"frontend_port": 4173}).json()
    assert rotated["token"] != token
    assert client.get("/api/pairing/verify", params={"pair": token}).json()["valid"] is False
    assert client.get("/api/pairing/verify", params={"pair": rotated["token"]}).json()["valid"] is True


def test_mobile_audio_transcribe_british_english_urdu_and_live_pc_paste(client: TestClient) -> None:
    """POST /api/audio/transcribe from phone cleans EN-GB + Urdu, logs source_device='mobile', and pastes on PC."""
    fake_ctx = FakeDesktopContextEngine()
    app.state.context_engine = fake_ctx

    token = client.get("/api/pairing").json()["token"]
    wav_bytes = audio_to_wav_bytes(np.zeros(3200, dtype=np.float32), sample_rate=16000)

    # 1. British English Remote Mic -> Live Paste to PC
    en_stt = FakeMobileSTTEngine(
        raw_text="um we need to organize the favorite color theme",
        language="en-GB",
    )
    app.state.stt_engine = en_stt

    r_en = client.post(
        "/api/audio/transcribe",
        files={"file": ("mobile.wav", wav_bytes, "audio/wav")},
        data={
            "source_device": "mobile",
            "app_name": "XoProse Mobile PWA",
            "language_hint": "en-GB",
            "desktop_action": "paste",
            "pairing_token": token,
        },
    )
    assert r_en.status_code == 200
    body_en = r_en.json()
    assert en_stt.calls[-1]["languages"] == ["en-GB"]
    assert "organise" in body_en["cleaned_text"].lower()
    assert "favourite" in body_en["cleaned_text"].lower()
    assert "colour" in body_en["cleaned_text"].lower()
    assert body_en["entry"]["source_device"] == "mobile"
    assert body_en["token_verified"] is True
    assert body_en["desktop_delivery"] == {
        "requested": "paste",
        "method_used": "auto_paste",
        "delivered": True,
    }
    assert fake_ctx.pasted == [body_en["cleaned_text"]]

    # 2. Urdu (اردو) Remote Mic -> Copy to PC Clipboard
    ur_text = "ہم آج موبائل ایپ کا نیا ڈیزائن مکمل کریں گے"
    ur_stt = FakeMobileSTTEngine(raw_text=ur_text, language="ur")
    app.state.stt_engine = ur_stt

    r_ur = client.post(
        "/api/audio/transcribe",
        files={"file": ("urdu.wav", wav_bytes, "audio/wav")},
        data={
            "source_device": "mobile",
            "language_hint": "ur",
            "desktop_action": "clipboard",
        },
    )
    assert r_ur.status_code == 200
    body_ur = r_ur.json()
    assert ur_stt.calls[-1]["languages"] == ["ur"]
    assert "موبائل" in body_ur["cleaned_text"]
    assert body_ur["language"] == "ur"
    assert body_ur["desktop_delivery"] == {
        "requested": "clipboard",
        "method_used": "clipboard",
        "delivered": True,
    }
    assert fake_ctx.copied == [body_ur["cleaned_text"]]

    # Invalid desktop_action rejected cleanly with 422
    bad_action = client.post(
        "/api/audio/transcribe",
        files={"file": ("clip.wav", wav_bytes, "audio/wav")},
        data={"desktop_action": "invalid_target"},
    )
    assert bad_action.status_code == 422


def test_mobile_push_endpoint_websocket_remote_mic_and_device_usage_split(client: TestClient) -> None:
    """POST /api/mobile/push and WS `remote_mic_text` broadcast live to desktop and update Mobile vs Desktop split."""
    fake_ctx = FakeDesktopContextEngine()
    app.state.context_engine = fake_ctx
    token = client.get("/api/pairing").json()["token"]

    # Record a desktop dictation first (4 words)
    client.post(
        "/api/dictation/stop",
        json={
            "raw_text": "Desktop workflow test note.",
            "source_device": "desktop",
            "app_name": "VS Code",
            "category": "Coding / AI Prompts",
            "duration_ms": 2000,
        },
    )

    # Strict token enforcement when require_valid_token=True
    unauth = client.post(
        "/api/mobile/push",
        json={
            "raw_text": "unauthorized push",
            "pairing_token": "bad-token",
            "require_valid_token": True,
        },
    )
    assert unauth.status_code == 401

    # Push mobile dictation via HTTP with live PC paste
    push_resp = client.post(
        "/api/mobile/push",
        json={
            "raw_text": "um please center the mobile button, actually make it larger",
            "source_device": "mobile",
            "desktop_action": "paste",
            "pairing_token": token,
            "require_valid_token": True,
            "duration_ms": 2500,
        },
    )
    assert push_resp.status_code == 200
    push_data = push_resp.json()
    assert push_data["ok"] is True
    assert push_data["token_verified"] is True
    assert "centre" in push_data["cleaned_text"].lower()
    assert push_data["entry"]["source_device"] == "mobile"
    assert push_data["desktop_delivery"]["method_used"] == "auto_paste"
    assert len(fake_ctx.pasted) == 1

    # Push mobile dictation via WebSocket `remote_mic_text` and verify desktop peer receives live events
    with client.websocket_connect("/ws") as desktop_ws, client.websocket_connect("/ws") as phone_ws:
        assert desktop_ws.receive_json()["type"] == "status_snapshot"
        assert phone_ws.receive_json()["type"] == "status_snapshot"

        phone_ws.send_json(
            {
                "type": "remote_mic_text",
                "raw_text": "یہ فون سے بھیجا گیا پیغام ہے",
                "desktop_action": "clipboard",
                "duration_ms": 1800,
            }
        )

        desktop_events: list[str] = []
        for _ in range(5):
            msg = desktop_ws.receive_json()
            desktop_events.append(msg["type"])
            if msg["type"] == "daemon_status" and msg["payload"]["status"] == "idle":
                break

        assert "dictation_completed" in desktop_events
        assert "remote_mic_delivered" in desktop_events
        assert "پیغام" in fake_ctx.copied[-1]

        # Drain phone_ws until remote_mic_ack arrives
        saw_ack = False
        for _ in range(6):
            p_msg = phone_ws.receive_json()
            if p_msg["type"] == "remote_mic_ack":
                assert p_msg["payload"]["language"] == "ur"
                assert p_msg["payload"]["entry"]["source_device"] == "mobile"
                saw_ack = True
                break
        assert saw_ack is True

    # Verify history filtering by source_device="mobile" and Insights Desktop vs Mobile split
    mobile_hist = client.get("/api/history", params={"source_device": "mobile"}).json()
    assert mobile_hist["total"] == 2

    insights = client.get("/api/insights").json()
    split = insights["device_split"]
    assert split["desktop_count"] == 1
    assert split["mobile_count"] == 2
    assert split["desktop_words"] > 0
    assert split["mobile_words"] > 0
    assert abs((split["desktop_percent"] + split["mobile_percent"]) - 100.0) <= 0.2


def test_mobile_push_respects_privacy_blocklist_and_local_only_mode(client: TestClient) -> None:
    """POST /api/mobile/push strips private window titles and forces 100% local processing."""
    fake_ctx = FakeDesktopContextEngine()
    app.state.context_engine = fake_ctx

    # 1. Privacy Blocklist match (Bitwarden) forces local engine & strips window_title
    r_priv = client.post(
        "/api/mobile/push",
        json={
            "raw_text": "um store my backup phrase safely",
            "source_device": "mobile",
            "app_name": "Bitwarden Mobile",
            "window_title": "Vault Unlock - Private Browsing",
            "engine": "groq",
            "desktop_action": "none",
        },
    )
    assert r_priv.status_code == 200
    body_priv = r_priv.json()
    assert body_priv["forced_local"] is True
    assert body_priv["engine"] == "local"
    assert body_priv["entry"]["window_title"] == ""
    assert body_priv["desktop_delivery"]["delivered"] is False

    # 2. Global 100% Local-Only Mode forces local even for normal apps
    client.patch("/api/settings", json={"local_only_mode": True})
    r_local = client.post(
        "/api/mobile/push",
        json={
            "raw_text": "um let us optimize the neighborhood search",
            "source_device": "mobile",
            "app_name": "XoProse Mobile PWA",
            "engine": "gemini",
            "desktop_action": "clipboard",
        },
    )
    assert r_local.status_code == 200
    body_local = r_local.json()
    assert body_local["forced_local"] is True
    assert body_local["engine"] == "local"
    assert "optimise" in body_local["cleaned_text"].lower()
    assert "neighbourhood" in body_local["cleaned_text"].lower()

