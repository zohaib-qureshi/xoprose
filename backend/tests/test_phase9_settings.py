"""Phase 9 acceptance tests for Settings (General, System, Hybrid Engines, Audio & Privacy)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import httpx
import pytest

from app import database
from app.main import app
from app.ws_hub import ws_hub


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Isolated TestClient backed by a fresh temporary SQLite DB and reset WS/app state."""
    db_path = tmp_path / "phase9_xoprose.db"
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


def test_phase9_default_settings_and_audio_devices(client: TestClient) -> None:
    """Default Phase 9 settings and /api/audio/devices respond cleanly."""
    resp = client.get("/api/settings")
    assert resp.status_code == 200
    data = resp.json()

    assert data["hotkey"] == "ctrl+win"
    assert data["hotkey_mode"] == "push_to_talk"
    assert data["languages"] == ["en-GB", "ur"]
    assert data["engine"] == "hybrid"
    assert data["cleanup_engine"] == "hybrid"
    assert data["local_whisper_model"] == "base"
    assert data["microphone_device"] == "auto"
    assert data["ui_zoom"] == 100
    assert data["history_retention_days"] == 0
    assert data["context_awareness"] is True
    assert data["local_only_mode"] is False

    dev_resp = client.get("/api/audio/devices")
    assert dev_resp.status_code == 200
    dev_payload = dev_resp.json()
    assert isinstance(dev_payload["devices"], list)
    assert dev_payload["total"] == len(dev_payload["devices"])


def test_patch_settings_validation_and_persistence(client: TestClient) -> None:
    """PATCH /api/settings validates typed bounds and persists General/System/Engine/Privacy keys."""
    # Invalid ui_zoom (< 75 or > 150)
    assert client.patch("/api/settings", json={"ui_zoom": 50}).status_code == 422
    assert client.patch("/api/settings", json={"ui_zoom": 200}).status_code == 422
    # Invalid cleanup_engine
    assert client.patch("/api/settings", json={"cleanup_engine": "unknown"}).status_code == 422

    patch_resp = client.patch(
        "/api/settings",
        json={
            "hotkey": "alt+space",
            "hotkey_mode": "toggle",
            "languages": ["en-GB", "ur", "ar"],
            "microphone_device": "  ",
            "ui_zoom": 110,
            "theme": "dark",
            "launch_at_login": True,
            "show_flow_bar": False,
            "notification_sounds": False,
            "mute_audio_while_dictating": False,
            "engine": "groq",
            "cleanup_engine": "gemini",
            "local_whisper_model": "small",
            "filler_removal": False,
            "self_correction_cleanup": True,
            "smart_layout": False,
            "select_and_speak": True,
            "quiet_room_boost": False,
            "restore_clipboard": False,
            "context_awareness": False,
            "local_only_mode": True,
            "history_retention_days": 30,
        },
    )
    assert patch_resp.status_code == 200
    body = patch_resp.json()
    saved = body["settings"]

    assert saved["hotkey"] == "alt+space"
    assert saved["hotkey_mode"] == "toggle"
    assert saved["languages"] == ["en-GB", "ur", "ar"]
    assert saved["microphone_device"] == "auto"
    assert saved["ui_zoom"] == 110
    assert saved["theme"] == "dark"
    assert saved["launch_at_login"] is True
    assert saved["show_flow_bar"] is False
    assert saved["notification_sounds"] is False
    assert saved["mute_audio_while_dictating"] is False
    assert saved["engine"] == "groq"
    assert saved["cleanup_engine"] == "gemini"
    assert saved["local_whisper_model"] == "small"
    assert saved["context_awareness"] is False
    assert saved["local_only_mode"] is True
    assert saved["history_retention_days"] == 30


def test_patch_settings_live_reloads_coordinator_subsystems(client: TestClient) -> None:
    """PATCH /api/settings reloads hotkeys, HUD, audio recorder, and startup manager live."""

    class FakeHotkeyManager:
        def __init__(self) -> None:
            self.reloaded = 0

        def reload_from_db(self) -> None:
            self.reloaded += 1

    class FakeHud:
        def __init__(self) -> None:
            self.flow_bar_calls: list[bool] = []

        def post_show_flow_bar(self, enabled: bool) -> None:
            self.flow_bar_calls.append(enabled)

    class FakeAudioRecorder:
        def __init__(self) -> None:
            self.device: Any = None
            self.mute_while_recording = True
            self.play_chimes = True

    class FakeStartupManager:
        def __init__(self) -> None:
            self.calls: list[tuple[bool, bool]] = []

        def set_enabled(self, enabled: bool, *, sync_db: bool = True) -> bool:
            self.calls.append((enabled, sync_db))
            return enabled

    class FakeCoordinator:
        pipeline_state = "idle"

        def __init__(self) -> None:
            self.hotkey_manager = FakeHotkeyManager()
            self.hud = FakeHud()
            self.audio_recorder = FakeAudioRecorder()
            self.startup_manager = FakeStartupManager()

        def start_dictation(self, pending_transform: str | None = None) -> bool:
            return True

        def stop_dictation(self) -> bool:
            return True

        def cancel_dictation(self) -> None:
            pass

    coord = FakeCoordinator()
    ws_hub.attach_coordinator(coord)

    resp = client.patch(
        "/api/settings",
        json={
            "hotkey": "ctrl+shift+space",
            "hotkey_mode": "toggle",
            "show_flow_bar": False,
            "microphone_device": "2",
            "mute_audio_while_dictating": False,
            "notification_sounds": False,
            "launch_at_login": True,
        },
    )
    assert resp.status_code == 200
    reloaded = resp.json()["reloaded"]

    assert reloaded == {
        "hotkeys": True,
        "hud": True,
        "audio": True,
        "startup": True,
    }
    assert coord.hotkey_manager.reloaded == 1
    assert coord.hud.flow_bar_calls == [False]
    assert coord.audio_recorder.device == 2
    assert coord.audio_recorder.mute_while_recording is False
    assert coord.audio_recorder.play_chimes is False
    assert coord.startup_manager.calls == [(True, False)]


def test_api_key_testing_respects_local_only_and_masks_secrets(client: TestClient) -> None:
    """POST /api/settings/test-api-key verifies keys without leaking secrets and respects local-only mode."""
    secret_groq = "gsk_super_secret_token_987654"
    secret_gemini = "AIzaSySecretGeminiKey12345"

    # 1. Missing key
    missing = client.post("/api/settings/test-api-key", json={"provider": "groq"})
    assert missing.status_code == 200
    assert missing.json()["ok"] is False
    assert missing.json()["configured"] is False

    # 2. Mocked HTTP client returns 200 for Groq and 401 for Gemini
    def handler(req: httpx.Request) -> httpx.Response:
        if "groq.com" in str(req.url):
            assert req.headers.get("Authorization") == f"Bearer {secret_groq}"
            return httpx.Response(200, json={"data": []})
        if "googleapis.com" in str(req.url):
            return httpx.Response(401, json={"error": {"message": "Unauthorized"}})
        return httpx.Response(404)

    app.state.test_http_client = httpx.Client(transport=httpx.MockTransport(handler))

    groq_res = client.post(
        "/api/settings/test-api-key",
        json={"provider": "groq", "api_key": secret_groq},
    )
    assert groq_res.status_code == 200
    groq_body = groq_res.json()
    assert groq_body["ok"] is True
    assert groq_body["status_code"] == 200
    assert secret_groq not in str(groq_body)
    assert groq_body["masked_key"].startswith("gsk_")
    assert groq_body["masked_key"].endswith("7654")

    gemini_res = client.post(
        "/api/settings/test-api-key",
        json={"provider": "gemini", "api_key": secret_gemini},
    )
    assert gemini_res.status_code == 200
    gemini_body = gemini_res.json()
    assert gemini_body["ok"] is False
    assert gemini_body["status_code"] == 401
    assert secret_gemini not in str(gemini_body)

    # 3. Local-only mode blocks outbound test
    client.patch("/api/settings", json={"local_only_mode": True})
    blocked = client.post(
        "/api/settings/test-api-key",
        json={"provider": "groq", "api_key": secret_groq},
    )
    assert blocked.status_code == 200
    assert blocked.json()["ok"] is False
    assert blocked.json()["blocked_by_local_only"] is True
    assert secret_groq not in str(blocked.json())


def test_history_prune_and_clear(client: TestClient) -> None:
    """POST /api/history/prune removes only entries older than retention_days, and DELETE /api/history clears all."""
    with database.get_connection() as conn:
        conn.execute(
            """
            INSERT INTO history (
                raw_text, cleaned_text, app_name, category, intent, engine, language, word_count, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, strftime('%Y-%m-%dT%H:%M:%fZ', 'now', '-45 days'))
            """,
            ("old raw", "old cleaned", "notepad", "Other", "dictate", "local", "en-GB", 2),
        )
        conn.execute(
            """
            INSERT INTO history (
                raw_text, cleaned_text, app_name, category, intent, engine, language, word_count
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("fresh raw", "fresh cleaned", "code", "Coding / AI Prompts", "dictate", "local", "en-GB", 2),
        )
        conn.commit()

    prune_resp = client.post("/api/history/prune", json={"retention_days": 30})
    assert prune_resp.status_code == 200
    assert prune_resp.json()["deleted"] == 1

    remaining = client.get("/api/history").json()
    assert remaining["total"] == 1
    assert remaining["items"][0]["cleaned_text"] == "fresh cleaned"

    clear_resp = client.delete("/api/history")
    assert clear_resp.status_code == 200
    assert clear_resp.json()["deleted"] == 1
    assert client.get("/api/history").json()["total"] == 0
