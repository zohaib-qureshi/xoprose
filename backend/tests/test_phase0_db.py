"""Phase 0 verification tests for XoProse SQLite foundation and health endpoint."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app import database
from app.main import app


EXPECTED_TABLES = {
    "settings",
    "history",
    "dictionary",
    "snippets",
    "modes",
    "transforms",
    "scratchpad",
}


def test_init_db_creates_tables_and_indexes(tmp_path: Path) -> None:
    db_path = tmp_path / "test_xoprose.db"
    initialized = database.init_db(db_path)
    assert initialized == db_path
    assert db_path.exists()

    with database.get_connection(db_path) as conn:
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        }
        assert EXPECTED_TABLES.issubset(tables)

        indexes = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index' AND name LIKE 'idx_%'"
            ).fetchall()
        }
        assert "idx_history_created_at" in indexes
        assert "idx_dictionary_spoken_alias" in indexes
        assert "idx_snippets_trigger_phrase" in indexes
        assert "idx_modes_category" in indexes
        assert "idx_transforms_hotkey" in indexes
        assert "idx_scratchpad_pinned_updated" in indexes


def test_default_seeds_and_idempotency(tmp_path: Path) -> None:
    db_path = tmp_path / "test_xoprose.db"
    database.init_db(db_path)
    # Calling init_db twice must not duplicate seeded rows
    database.init_db(db_path)

    settings = database.get_all_settings(db_path)
    assert settings["app_name"] == "XoProse"
    assert settings["hotkey"] == "ctrl+win"
    assert settings["hotkey_mode"] == "push_to_talk"
    assert settings["languages"] == ["en-GB", "ur"]
    assert settings["engine"] == "hybrid"
    assert settings["local_whisper_model"] == "base"
    assert settings["theme"] == "light"
    assert settings["launch_at_login"] is False
    assert settings["show_flow_bar"] is True
    assert settings["notification_sounds"] is True
    assert settings["mute_audio_while_dictating"] is True
    for blocked in ("1password", "bitwarden", "keepass", "incognito", "inprivate", "private browsing"):
        assert blocked in settings["privacy_blocklist"]

    with database.get_connection(db_path) as conn:
        mode_names = {row["name"] for row in conn.execute("SELECT name FROM modes").fetchall()}
        assert mode_names == {
            "Personal messages",
            "Work messages",
            "Email",
            "Coding / AI Prompts",
            "Other",
        }

        transforms = {
            row["name"]: row["hotkey"]
            for row in conn.execute("SELECT name, hotkey FROM transforms").fetchall()
        }
        assert transforms == {
            "Polish": "win+alt+1",
            "Prompt Engineer": "win+alt+2",
        }

        snippet_count = conn.execute("SELECT COUNT(*) AS c FROM snippets").fetchone()["c"]
        assert snippet_count == 3


def test_setting_upsert(tmp_path: Path) -> None:
    db_path = tmp_path / "test_xoprose.db"
    database.init_db(db_path)

    database.set_setting("theme", "dark", db_path)
    assert database.get_setting("theme", db_path=db_path) == "dark"


def test_health_endpoint(monkeypatch, tmp_path: Path) -> None:
    db_path = tmp_path / "health_xoprose.db"
    monkeypatch.setattr(database, "DEFAULT_DB_PATH", db_path)

    with TestClient(app) as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["app_name"] == "XoProse"
    assert payload["database"]["status"] == "ok"
    assert payload["defaults"]["hotkey"] == "ctrl+win"
    assert payload["defaults"]["languages"] == ["en-GB", "ur"]
    assert payload["database"]["tables"]["modes"] == 5
    assert payload["database"]["tables"]["transforms"] == 2
    assert payload["database"]["tables"]["snippets"] == 3
