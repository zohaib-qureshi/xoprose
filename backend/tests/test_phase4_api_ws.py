"""Phase 4 verification tests for XoProse local REST API, WebSocket hub, and QR pairing."""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import numpy as np
import pytest

from app import database
from app.audio import audio_to_wav_bytes
from app.main import app
from app.stt import TranscriptionResult
from app.ws_hub import ws_hub


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Isolated TestClient backed by a fresh temporary SQLite DB and reset WS hub."""
    db_path = tmp_path / "phase4_xoprose.db"
    monkeypatch.setattr(database, "DEFAULT_DB_PATH", db_path)
    ws_hub.reset()
    app.state.stt_engine = None
    app.state.cleanup_engine = None
    app.state.pairing_session = None

    with TestClient(app) as test_client:
        yield test_client

    ws_hub.reset()
    app.state.stt_engine = None
    app.state.cleanup_engine = None
    app.state.pairing_session = None


class FakeSTTEngine:
    """Deterministic local STT double for testing /api/audio/transcribe without Whisper weights."""

    def __init__(self, raw_text: str = "um we need to organize the color scheme", language: str = "en-GB") -> None:
        self.raw_text = raw_text
        self.language = language
        self.calls: list[dict[str, Any]] = []

    def transcribe(self, audio: bytes | np.ndarray, *, force_local: bool = False, **_kwargs: Any) -> TranscriptionResult:
        self.calls.append({"size": len(audio), "force_local": force_local})
        return TranscriptionResult(
            raw_text=self.raw_text,
            language=self.language,
            engine="local:base",
            duration_ms=1500,
            latency_ms=42,
            fallback_used=False,
        )


class FakeCoordinator:
    """Minimal DesktopPipelineCoordinator double for bridge delegation tests."""

    def __init__(self) -> None:
        self.pipeline_state = "idle"
        self.events: list[str] = []

    def start_dictation(self, pending_transform: str | None = None) -> bool:
        if self.pipeline_state != "idle":
            return False
        self.pipeline_state = "recording"
        self.events.append(f"start:{pending_transform or ''}")
        return True

    def stop_dictation(self) -> bool:
        if self.pipeline_state != "recording":
            return False
        self.pipeline_state = "processing"
        self.events.append("stop")
        return True

    def cancel_dictation(self) -> None:
        self.pipeline_state = "idle"
        self.events.append("cancel")


# ---------------------------------------------------------------------------
# Health, Status, CORS & Settings
# ---------------------------------------------------------------------------


def test_health_and_status_defaults(client: TestClient) -> None:
    health_resp = client.get("/api/health")
    assert health_resp.status_code == 200
    assert health_resp.json()["app_name"] == "XoProse"

    status_resp = client.get("/api/status")
    assert status_resp.status_code == 200
    data = status_resp.json()
    assert data["status"] == "idle"
    assert data["usage_tier"] == "unlimited"
    assert data["hotkey"] == "ctrl+win"
    assert data["languages"] == ["en-GB", "ur"]
    assert data["engine"] == "hybrid"
    assert data["local_only_mode"] is False


def test_cors_allows_vite_and_lan_rejects_public(client: TestClient) -> None:
    for allowed_origin in ("http://localhost:5173", "http://192.168.1.42:5173", "http://10.0.0.15:5173"):
        resp = client.options(
            "/api/status",
            headers={
                "Origin": allowed_origin,
                "Access-Control-Request-Method": "GET",
            },
        )
        assert resp.status_code == 200
        assert resp.headers.get("access-control-allow-origin") == allowed_origin

    blocked = client.options(
        "/api/status",
        headers={
            "Origin": "https://untrusted.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert blocked.headers.get("access-control-allow-origin") is None


def test_settings_get_patch_and_validation(client: TestClient) -> None:
    initial = client.get("/api/settings")
    assert initial.status_code == 200
    assert initial.json()["theme"] == "light"

    # Patch theme & local_only_mode + custom future key
    patched = client.patch(
        "/api/settings",
        json={"theme": "dark", "local_only_mode": True, "ui_zoom": 105},
    )
    assert patched.status_code == 200
    body = patched.json()
    assert set(body["updated_keys"]) == {"theme", "local_only_mode", "ui_zoom"}
    assert body["settings"]["theme"] == "dark"
    assert body["settings"]["local_only_mode"] is True
    assert body["settings"]["ui_zoom"] == 105

    # /api/status reflects local_only_mode -> effective engine 'local'
    status_data = client.get("/api/status").json()
    assert status_data["engine"] == "local"
    assert status_data["theme"] == "dark"

    # Empty patch is a clean no-op
    noop = client.patch("/api/settings", json={})
    assert noop.status_code == 200
    assert noop.json()["updated_keys"] == []

    # Invalid values return 422
    bad_theme = client.patch("/api/settings", json={"theme": "neon"})
    assert bad_theme.status_code == 422

    bad_langs = client.patch("/api/settings", json={"languages": []})
    assert bad_langs.status_code == 422


def test_audio_devices_endpoint(client: TestClient) -> None:
    resp = client.get("/api/audio/devices")
    assert resp.status_code == 200
    data = resp.json()
    assert isinstance(data["devices"], list)
    assert data["total"] == len(data["devices"])


# ---------------------------------------------------------------------------
# Dictation Bridge & Audio Upload Transcription
# ---------------------------------------------------------------------------


def test_dictation_lifecycle_and_coordinator_delegation(client: TestClient) -> None:
    # Standalone start -> double-start ignored -> cancel
    r1 = client.post("/api/dictation/start", json={"context_badge": "VS Code • Coding / AI Prompts"})
    assert r1.status_code == 200
    assert r1.json()["started"] is True
    assert r1.json()["status"]["status"] == "recording"
    assert r1.json()["status"]["context_badge"] == "VS Code • Coding / AI Prompts"

    r_dup = client.post("/api/dictation/start")
    assert r_dup.status_code == 200
    assert r_dup.json()["started"] is False

    r_cancel = client.post("/api/dictation/cancel")
    assert r_cancel.status_code == 200
    assert r_cancel.json()["status"]["status"] == "idle"

    # Stop with raw_text cleans British English + fillers and persists to history
    r_start2 = client.post("/api/dictation/start")
    assert r_start2.json()["started"] is True

    r_stop = client.post(
        "/api/dictation/stop",
        json={
            "raw_text": "um we should organize the color palette",
            "app_name": "VS Code",
            "category": "Coding / AI Prompts",
            "source_device": "desktop",
        },
    )
    assert r_stop.status_code == 200
    payload = r_stop.json()
    assert payload["stopped"] is True
    assert payload["status"]["status"] == "idle"
    assert payload["entry"]["cleaned_text"] == "We should organise the colour palette"
    assert payload["entry"]["fixes_count"] >= 2

    # Attached coordinator delegation
    fake = FakeCoordinator()
    ws_hub.attach_coordinator(fake)
    assert client.post("/api/dictation/start", json={"pending_transform": "Polish"}).json()["started"] is True
    assert fake.events[-1] == "start:Polish"
    assert client.post("/api/dictation/stop").json()["stopped"] is True
    assert fake.events[-1] == "stop"
    client.post("/api/dictation/cancel")
    assert fake.events[-1] == "cancel"


def test_audio_transcribe_endpoint_success_and_empty_error(client: TestClient) -> None:
    # Empty upload -> 400
    empty_resp = client.post(
        "/api/audio/transcribe",
        files={"file": ("empty.wav", b"", "audio/wav")},
    )
    assert empty_resp.status_code == 400

    # Valid WAV upload with fake STT engine
    fake_stt = FakeSTTEngine(raw_text="uh please summarize the neighbor's color choices", language="en-GB")
    app.state.stt_engine = fake_stt
    wav_bytes = audio_to_wav_bytes(np.zeros(1600, dtype=np.float32), sample_rate=16000)

    resp = client.post(
        "/api/audio/transcribe",
        files={"file": ("clip.wav", wav_bytes, "audio/wav")},
        data={
            "source_device": "mobile",
            "category": "Personal messages",
            "app_name": "Mobile PWA",
            "force_local": "true",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert fake_stt.calls[0]["force_local"] is True
    assert body["cleaned_text"] == "Please summarise the neighbour's colour choices"
    assert body["engine"] == "local:base"
    assert body["entry"] is not None
    assert body["entry"]["source_device"] == "mobile"

    # save_history=false does not create a second history row
    resp_nosave = client.post(
        "/api/audio/transcribe",
        files={"file": ("clip.wav", wav_bytes, "audio/wav")},
        data={"save_history": "false"},
    )
    assert resp_nosave.status_code == 200
    assert resp_nosave.json()["entry"] is None
    assert client.get("/api/history").json()["total"] == 1


# ---------------------------------------------------------------------------
# History & Insights
# ---------------------------------------------------------------------------


def test_history_filtering_deletion_and_insights(client: TestClient) -> None:
    # Empty insights should handle zero division cleanly
    empty_ins = client.get("/api/insights").json()
    assert empty_ins["total_words"] == 0
    assert empty_ins["average_wpm"] == 0.0
    assert empty_ins["current_streak_days"] == 0
    assert empty_ins["longest_streak_days"] == 0
    assert empty_ins["usage_tier"] == "unlimited"
    assert len(empty_ins["daily_activity"]) == 30

    # Seed history rows across today and yesterday
    now = datetime.now(timezone.utc)
    yesterday = (now - timedelta(days=1)).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    today = now.isoformat(timespec="milliseconds").replace("+00:00", "Z")

    with database.get_connection() as conn:
        conn.execute(
            """
            INSERT INTO history (
                raw_text, cleaned_text, app_name, category, intent, engine, language,
                word_count, duration_ms, latency_ms, source_device, fixes_count, dict_fixes_count, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("um hello world", "Hello world", "VS Code", "Coding / AI Prompts", "dictate", "local:base", "en-GB", 120, 60000, 80, "desktop", 3, 1, today),
        )
        conn.execute(
            """
            INSERT INTO history (
                raw_text, cleaned_text, app_name, category, intent, engine, language,
                word_count, duration_ms, latency_ms, source_device, fixes_count, dict_fixes_count, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("سالم", "السلام علیکم", "Mobile PWA", "Personal messages", "dictate", "local:base", "ur", 60, 30000, 90, "mobile", 1, 0, yesterday),
        )
        conn.commit()

    # Filtered history queries
    all_hist = client.get("/api/history").json()
    assert all_hist["total"] == 2

    mobile_hist = client.get("/api/history", params={"source_device": "mobile"}).json()
    assert mobile_hist["total"] == 1
    assert mobile_hist["items"][0]["language"] == "ur"

    search_hist = client.get("/api/history", params={"q": "Hello"}).json()
    assert search_hist["total"] == 1
    entry_id = search_hist["items"][0]["id"]

    # Insights computation
    insights = client.get("/api/insights").json()
    assert insights["total_words"] == 180
    assert insights["total_dictations"] == 2
    assert insights["today_words"] == 120
    assert insights["average_wpm"] == 120.0
    assert insights["total_fixes"] == 4
    assert insights["total_dict_fixes"] == 1
    assert insights["current_streak_days"] == 2
    assert insights["longest_streak_days"] == 2
    assert insights["device_split"]["desktop_words"] == 120
    assert insights["device_split"]["mobile_words"] == 60
    assert len(insights["category_breakdown"]) == 2

    # Single get + delete + 404 + clear
    assert client.get(f"/api/history/{entry_id}").status_code == 200
    assert client.delete(f"/api/history/{entry_id}").status_code == 200
    assert client.delete(f"/api/history/{entry_id}").status_code == 404

    clear_resp = client.delete("/api/history")
    assert clear_resp.status_code == 200
    assert clear_resp.json()["deleted"] == 1
    assert client.get("/api/history").json()["total"] == 0


# ---------------------------------------------------------------------------
# CRUD: Dictionary, Snippets, Scratchpad, Modes, Transforms
# ---------------------------------------------------------------------------


def test_dictionary_crud_and_conflicts(client: TestClient) -> None:
    created = client.post(
        "/api/dictionary",
        json={"spoken_alias": "ex oh prose", "canonical": "XoProse", "scope": "personal"},
    )
    assert created.status_code == 201
    item = created.json()
    assert item["canonical"] == "XoProse"
    assert item["auto_learned"] is False

    # Duplicate -> 409
    dup = client.post(
        "/api/dictionary",
        json={"spoken_alias": "ex oh prose", "canonical": "XoProse", "scope": "personal"},
    )
    assert dup.status_code == 409

    # Filter & search
    listed = client.get("/api/dictionary", params={"scope": "personal", "q": "XoProse"}).json()
    assert listed["total"] == 1

    # Patch & delete
    patched = client.patch(f"/api/dictionary/{item['id']}", json={"auto_learned": True})
    assert patched.status_code == 200
    assert patched.json()["auto_learned"] is True

    assert client.delete(f"/api/dictionary/{item['id']}").status_code == 200
    assert client.delete(f"/api/dictionary/{item['id']}").status_code == 404


def test_snippets_scratchpad_modes_transforms_crud(client: TestClient) -> None:
    # Snippets (3 seeded)
    assert client.get("/api/snippets").json()["total"] == 3
    s_create = client.post(
        "/api/snippets",
        json={"trigger_phrase": "my calendly", "content": "https://cal.example/xoprose", "scope": "personal"},
    )
    assert s_create.status_code == 201
    sid = s_create.json()["id"]
    assert client.post(
        "/api/snippets",
        json={"trigger_phrase": "my calendly", "content": "dup", "scope": "personal"},
    ).status_code == 409
    assert client.patch(f"/api/snippets/{sid}", json={"content": "https://cal.example/updated"}).json()["content"] == "https://cal.example/updated"
    assert client.delete(f"/api/snippets/{sid}").status_code == 200

    # Scratchpad pinned ordering
    n1 = client.post("/api/scratchpad", json={"title": "First", "content": "Alpha", "pinned": False}).json()
    n2 = client.post("/api/scratchpad", json={"title": "Second", "content": "Beta", "pinned": True}).json()
    notes = client.get("/api/scratchpad").json()["items"]
    assert notes[0]["id"] == n2["id"]
    assert notes[0]["pinned"] is True
    assert client.patch(f"/api/scratchpad/{n1['id']}", json={"pinned": True, "title": "First Pinned"}).json()["title"] == "First Pinned"
    assert client.delete(f"/api/scratchpad/{n1['id']}").status_code == 200
    assert client.delete(f"/api/scratchpad/{n2['id']}").status_code == 200

    # Modes (5 seeded)
    assert client.get("/api/modes").json()["total"] == 5
    m_create = client.post(
        "/api/modes",
        json={
            "name": "Legal Review",
            "category": "Documents",
            "app_match": "winword",
            "tone": "formal",
            "system_prompt": "Use formal British legal drafting.",
            "local_only": True,
        },
    )
    assert m_create.status_code == 201
    mid = m_create.json()["id"]
    assert client.patch(f"/api/modes/{mid}", json={"enabled": False}).json()["enabled"] is False
    assert client.delete(f"/api/modes/{mid}").status_code == 200

    # Transforms (2 seeded: Polish, Prompt Engineer)
    assert client.get("/api/transforms").json()["total"] == 2
    t_create = client.post(
        "/api/transforms",
        json={
            "name": "Bullet Summary",
            "hotkey": "win+alt+3",
            "description": "Condense into crisp bullets.",
            "system_prompt": "Summarise into 3-5 crisp bullet points.",
        },
    )
    assert t_create.status_code == 201
    tid = t_create.json()["id"]
    assert client.patch(f"/api/transforms/{tid}", json={"hotkey": "win+alt+4"}).json()["hotkey"] == "win+alt+4"
    assert client.delete(f"/api/transforms/{tid}").status_code == 200


# ---------------------------------------------------------------------------
# LAN QR Pairing & Real-Time WebSocket Sync
# ---------------------------------------------------------------------------


def test_pairing_endpoint_generates_local_qr_and_rotates_token(client: TestClient) -> None:
    r1 = client.get("/api/pairing")
    assert r1.status_code == 200
    data1 = r1.json()
    assert data1["app_name"] == "XoProse"
    assert data1["token"]
    assert data1["api_url"].startswith("http://")
    assert data1["ws_url"].startswith("ws://")
    assert data1["token"] in data1["companion_url"]
    assert data1["qr_data_url"].startswith("data:image/png;base64,")

    # Verify PNG magic header from locally generated QR code
    png_bytes = base64.b64decode(data1["qr_data_url"].split(",", 1)[1])
    assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"

    # Refresh rotates the token
    r2 = client.post("/api/pairing/refresh")
    assert r2.status_code == 200
    assert r2.json()["token"] != data1["token"]


def test_websocket_snapshot_ping_and_live_broadcasts(client: TestClient) -> None:
    with client.websocket_connect("/ws") as ws:
        # 1. Immediate status snapshot on connect
        snapshot = ws.receive_json()
        assert snapshot["type"] == "status_snapshot"
        assert snapshot["payload"]["status"] == "idle"
        assert snapshot["payload"]["usage_tier"] == "unlimited"
        assert snapshot["payload"]["connected_clients"] >= 1

        # 2. Ping / Pong keepalive
        ws.send_json({"type": "ping"})
        pong = ws.receive_json()
        assert pong["type"] == "pong"

        # 3. Dictation start broadcast over WS
        client.post("/api/dictation/start", json={"context_badge": "Antigravity • Coding / AI Prompts"})
        ev_start = ws.receive_json()
        assert ev_start["type"] == "daemon_status"
        assert ev_start["payload"]["status"] == "recording"
        assert ev_start["payload"]["context_badge"] == "Antigravity • Coding / AI Prompts"

        # 4. Dictation cancel broadcast over WS
        client.post("/api/dictation/cancel")
        ev_cancel = ws.receive_json()
        assert ev_cancel["type"] == "daemon_status"
        assert ev_cancel["payload"]["status"] == "idle"

        # 5. Settings PATCH broadcasts settings_updated + daemon_status
        client.patch("/api/settings", json={"theme": "dark"})
        ev_settings = ws.receive_json()
        assert ev_settings["type"] == "settings_updated"
        assert ev_settings["payload"]["settings"]["theme"] == "dark"
        ev_status_after_settings = ws.receive_json()
        assert ev_status_after_settings["type"] == "daemon_status"
        assert ev_status_after_settings["payload"]["theme"] == "dark"

        # 6. Dictionary creation broadcasts data_changed
        client.post("/api/dictionary", json={"spoken_alias": "whisper", "canonical": "Whisper"})
        ev_data = ws.receive_json()
        assert ev_data["type"] == "data_changed"
        assert ev_data["payload"]["entity"] == "dictionary"
        assert ev_data["payload"]["action"] == "created"


# ---------------------------------------------------------------------------
# Regression & Edge-Case Hardening Tests
# ---------------------------------------------------------------------------


def test_settings_null_and_blank_validation_never_bricks_health(client: TestClient) -> None:
    for invalid_payload in (
        {"privacy_blocklist": None},
        {"theme": None},
        {"engine": None},
        {"hotkey": "   "},
        {"local_whisper_model": ""},
        {"local_only_mode": None},
    ):
        resp = client.patch("/api/settings", json=invalid_payload)
        assert resp.status_code == 422, f"Expected 422 for {invalid_payload}, got {resp.status_code}"

    # /api/health and /api/status must stay completely healthy
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["defaults"]["privacy_blocklist_count"] >= 1
    assert client.get("/api/status").status_code == 200


def test_like_wildcards_are_escaped_in_search_queries(client: TestClient) -> None:
    client.post("/api/dictionary", json={"spoken_alias": "normal term", "canonical": "NormalTerm"})
    client.post("/api/dictionary", json={"spoken_alias": "100% local", "canonical": "100%_Local"})
    client.post("/api/snippets", json={"trigger_phrase": "percent_trigger", "content": "50% off"})
    client.post("/api/scratchpad", json={"title": "Regular note", "content": "plain text"})
    client.post("/api/scratchpad", json={"title": "Metric_1", "content": "100% private"})

    with database.get_connection() as conn:
        conn.execute(
            "INSERT INTO history (raw_text, cleaned_text, app_name, word_count, duration_ms) VALUES (?, ?, ?, ?, ?)",
            ("plain text", "Plain text", "Notepad", 2, 1000),
        )
        conn.execute(
            "INSERT INTO history (raw_text, cleaned_text, app_name, word_count, duration_ms) VALUES (?, ?, ?, ?, ?)",
            ("100% private_mode", "100% private_mode", "VS Code", 2, 1000),
        )
        conn.commit()

    # Searching literal '%' must NOT match rows without '%'
    assert client.get("/api/dictionary", params={"q": "%"}).json()["total"] == 1
    assert client.get("/api/dictionary", params={"q": "_"}).json()["total"] == 1
    assert client.get("/api/snippets", params={"q": "%"}).json()["total"] == 1
    assert client.get("/api/snippets", params={"q": "_"}).json()["total"] == 1
    assert client.get("/api/scratchpad", params={"q": "%"}).json()["total"] == 1
    assert client.get("/api/scratchpad", params={"q": "_"}).json()["total"] == 1
    assert client.get("/api/history", params={"q": "%"}).json()["total"] == 1
    assert client.get("/api/history", params={"q": "_"}).json()["total"] == 1


def test_insights_wpm_ignores_untimed_rows(client: TestClient) -> None:
    with database.get_connection() as conn:
        # 30 words in 10 seconds -> 180.0 WPM
        conn.execute(
            "INSERT INTO history (raw_text, cleaned_text, word_count, duration_ms) VALUES (?, ?, ?, ?)",
            ("timed", "timed words", 30, 10000),
        )
        # 500 words with duration_ms=0 (e.g. transform/text-only) must NOT inflate WPM
        conn.execute(
            "INSERT INTO history (raw_text, cleaned_text, word_count, duration_ms) VALUES (?, ?, ?, ?)",
            ("untimed", "untimed transform output", 500, 0),
        )
        conn.commit()

    ins = client.get("/api/insights").json()
    assert ins["total_words"] == 530
    assert ins["average_wpm"] == 180.0


def test_audio_transcribe_enforces_privacy_blocklist_and_caches_engines(client: TestClient) -> None:
    fake_stt = FakeSTTEngine(raw_text="um my secret password note", language="en-GB")
    app.state.stt_engine = fake_stt
    wav_bytes = audio_to_wav_bytes(np.zeros(1600, dtype=np.float32), sample_rate=16000)

    # Privacy-blocked window title must force local processing & strip window_title from DB
    resp = client.post(
        "/api/audio/transcribe",
        files={"file": ("clip.wav", wav_bytes, "audio/wav")},
        data={
            "app_name": "Google Chrome",
            "window_title": "Vault - Incognito",
            "force_local": "false",
        },
    )
    assert resp.status_code == 200
    assert fake_stt.calls[-1]["force_local"] is True
    assert resp.json()["entry"]["window_title"] == ""
    # CleanupEngine should now be cached on app.state for reuse
    assert app.state.cleanup_engine is not None


def test_transforms_reject_blank_system_prompt(client: TestClient) -> None:
    resp = client.post("/api/transforms", json={"name": "BadTransform", "system_prompt": "   "})
    assert resp.status_code == 422

    existing_id = client.get("/api/transforms").json()["items"][0]["id"]
    patch_resp = client.patch(f"/api/transforms/{existing_id}", json={"system_prompt": "\t  \n"})
    assert patch_resp.status_code == 422


def test_websocket_survives_malformed_json_and_multi_client_sync(client: TestClient) -> None:
    with client.websocket_connect("/ws") as ws1, client.websocket_connect("/ws") as ws2:
        snap1 = ws1.receive_json()
        snap2 = ws2.receive_json()
        assert snap1["type"] == "status_snapshot"
        assert snap2["type"] == "status_snapshot"
        assert snap2["payload"]["connected_clients"] == 2

        # Malformed JSON returns error event without dropping the connection
        ws1.send_text("{not-json")
        err = ws1.receive_json()
        assert err["type"] == "error"

        ws1.send_json({"type": "ping"})
        assert ws1.receive_json()["type"] == "pong"

        # Settings update broadcasts to BOTH connected tabs
        client.patch("/api/settings", json={"theme": "dark"})
        ev1 = ws1.receive_json()
        ev2 = ws2.receive_json()
        assert ev1["type"] == "settings_updated"
        assert ev2["type"] == "settings_updated"
        assert ev1["payload"]["settings"]["theme"] == "dark"
        assert ev2["payload"]["settings"]["theme"] == "dark"
        # Drain daemon_status follow-up
        assert ws1.receive_json()["type"] == "daemon_status"
        assert ws2.receive_json()["type"] == "daemon_status"

    # After both clients disconnect, connected_clients drops back to 0
    assert client.get("/api/status").json()["connected_clients"] == 0


def test_attach_coordinator_bridges_and_restores_state_callback(client: TestClient) -> None:
    prior_events: list[str] = []

    class CallbackCoordinator(FakeCoordinator):
        def __init__(self) -> None:
            super().__init__()
            self.on_state_change = lambda s: prior_events.append(s)

    coord = CallbackCoordinator()
    original_cb = coord.on_state_change

    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "status_snapshot"

        ws_hub.attach_coordinator(coord)
        coord.pipeline_state = "processing"
        coord.on_state_change("processing")
        ev_proc = ws.receive_json()
        assert ev_proc["type"] == "daemon_status"
        assert ev_proc["payload"]["status"] == "processing"

        coord.pipeline_state = "idle"
        coord.on_state_change("idle")
        ev_idle = ws.receive_json()
        assert ev_idle["type"] == "daemon_status"
        assert ev_idle["payload"]["status"] == "idle"

        # Both the original callback (e.g. tray) and WS hub were notified
        assert prior_events == ["processing", "idle"]

    # Detaching restores the original callback cleanly
    ws_hub.attach_coordinator(None)
    assert coord.on_state_change is original_cb
