"""Tests for the Speech Coaching Dictionary (Spoken -> Recommended phrase table)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from app import database
from app.main import app
from app.ws_hub import ws_hub


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    db_path = tmp_path / "phrase_coaching_xoprose.db"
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


def _iso_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _insert_history(raw_text: str, cleaned_text: str, created_at: datetime) -> None:
    with database.get_connection() as conn:
        conn.execute(
            """
            INSERT INTO history (
                raw_text, cleaned_text, app_name, category, intent, engine, language,
                word_count, duration_ms, latency_ms, source_device, created_at
            )
            VALUES (?, ?, 'Cursor', 'AI Prompts', 'dictate', 'local', 'en-GB', ?, 5000, 100, 'desktop', ?)
            """,
            (raw_text, cleaned_text, len(cleaned_text.split()), _iso_utc(created_at)),
        )
        conn.commit()


def test_phrase_coaching_extracts_habits_trends_and_actions(client: TestClient) -> None:
    now = datetime.now(timezone.utc)

    # Habit 1: "inside" -> "within" (improving: 2x in previous 7d, 1x in current 7d)
    _insert_history("Build it inside the XoProse app.", "Build it within the XoProse app.", now - timedelta(days=9))
    _insert_history("Check inside the settings panel.", "Check within the settings panel.", now - timedelta(days=8))
    _insert_history("Open it inside the Insights tab.", "Open it within the Insights tab.", now - timedelta(days=1))

    # Habit 2: "areas where I have improved" -> "areas of improvement" (new this week)
    _insert_history(
        "Highlight areas where I have improved over time.",
        "Highlight areas of improvement over time.",
        now - timedelta(days=2),
    )

    # Habit 3: Auto-mastered (> 14 days ago, 0 occurrences in last 7d)
    _insert_history("Every week I check color.", "Each week I check colour.", now - timedelta(days=20))
    _insert_history("Every week I check color.", "Each week I check colour.", now - timedelta(days=18))

    res = client.get("/api/insights/phrase-coaching?days=30")
    assert res.status_code == 200
    data = res.json()

    assert data["total_active"] >= 2
    assert data["total_mastered"] >= 1
    assert len(data["focus_swaps"]) >= 1

    by_key = {item["phrase_key"]: item for item in data["items"]}

    inside_item = by_key["inside=>within"]
    assert inside_item["category"] == "word_choice"
    assert inside_item["total_count"] == 3
    assert inside_item["current_7d_count"] == 1
    assert inside_item["previous_7d_count"] == 2
    assert inside_item["trend"] == "improving"
    assert inside_item["status"] == "active"
    assert len(inside_item["examples"]) == 3

    concise_item = by_key["where i have improved=>of improvement"]
    assert concise_item["category"] == "conciseness"
    assert concise_item["trend"] == "new"

    every_item = by_key["every=>each"]
    assert every_item["status"] == "mastered"
    assert every_item["auto_mastered"] is True

    # Pin & ignore status updates
    pin_res = client.post(
        "/api/insights/phrase-coaching/status",
        json={
            "phrase_key": "inside=>within",
            "spoken_phrase": "inside",
            "recommended_phrase": "within",
            "pinned": True,
        },
    )
    assert pin_res.status_code == 200
    assert pin_res.json()["pinned"] is True

    # Promote to auto-replace Dictionary
    promote_res = client.post(
        "/api/insights/phrase-coaching/promote",
        json={
            "phrase_key": "inside=>within",
            "spoken_phrase": "inside",
            "recommended_phrase": "within",
            "scope": "global",
        },
    )
    assert promote_res.status_code == 200
    assert promote_res.json()["promoted_to_dict"] is True
    assert promote_res.json()["created"] is True

    # Verify it now exists in /api/dictionary and is flagged promoted_to_dict
    dict_res = client.get("/api/dictionary")
    assert dict_res.status_code == 200
    assert any(
        d["spoken_alias"] == "inside" and d["canonical"] == "within"
        for d in dict_res.json()["items"]
    )

    refreshed = client.get("/api/insights/phrase-coaching?days=30").json()
    refreshed_by_key = {item["phrase_key"]: item for item in refreshed["items"]}
    assert refreshed_by_key["inside=>within"]["pinned"] is True
    assert refreshed_by_key["inside=>within"]["promoted_to_dict"] is True
