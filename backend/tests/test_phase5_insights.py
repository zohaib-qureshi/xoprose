"""Phase 5 verification tests for XoProse Local Voice Profile, Streaks, WPM, and Insights."""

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
    """Isolated TestClient backed by a fresh temporary SQLite DB and reset WS hub."""
    db_path = tmp_path / "phase5_xoprose.db"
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


def _insert_history(
    *,
    raw_text: str,
    cleaned_text: str,
    category: str = "Other",
    source_device: str = "desktop",
    intent: str = "dictate",
    language: str = "en-GB",
    word_count: int | None = None,
    duration_ms: int = 10000,
    fixes_count: int = 0,
    dict_fixes_count: int = 0,
    created_at: str | None = None,
) -> None:
    words = word_count if word_count is not None else len(cleaned_text.split())
    ts = created_at or _iso_utc(datetime.now(timezone.utc))
    with database.get_connection() as conn:
        conn.execute(
            """
            INSERT INTO history (
                raw_text, cleaned_text, app_name, category, intent, engine, language,
                word_count, duration_ms, latency_ms, source_device,
                fixes_count, dict_fixes_count, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                raw_text,
                cleaned_text,
                "VS Code" if source_device == "desktop" else "Mobile PWA",
                category,
                intent,
                "local:base",
                language,
                words,
                duration_ms,
                40,
                source_device,
                fixes_count,
                dict_fixes_count,
                ts,
            ),
        )
        conn.commit()


def test_empty_insights_and_heatmap_day_windows(client: TestClient) -> None:
    """Empty DB returns graceful null/zero fallbacks across summary and Voice Profile."""
    resp = client.get("/api/insights", params={"days": 140})
    assert resp.status_code == 200
    data = resp.json()

    assert data["usage_tier"] == "unlimited"
    assert data["total_words"] == 0
    assert data["total_dictations"] == 0
    assert data["today_words"] == 0
    assert data["today_dictations"] == 0
    assert data["average_wpm"] == 0.0
    assert data["total_fixes"] == 0
    assert data["total_dict_fixes"] == 0
    assert data["current_streak_days"] == 0
    assert data["longest_streak_days"] == 0
    assert len(data["daily_activity"]) == 140

    # All 6 canonical Desktop Usage Breakdown categories exist with 0s
    desktop_cats = data["desktop_category_breakdown"]
    assert [c["category"] for c in desktop_cats] == [
        "AI Prompts",
        "Documents",
        "Personal Messages",
        "Work Messages",
        "Email",
        "Other",
    ]
    assert all(c["words"] == 0 and c["count"] == 0 and c["percent"] == 0.0 for c in desktop_cats)

    # Voice Profile empty state fallbacks
    vp = data["voice_profile"]
    assert vp["has_data"] is False
    assert vp["catchphrase"] == {"value": None, "count": 0}
    assert vp["most_used_word"] == {"value": None, "count": 0}
    assert vp["most_corrected_word"] == {
        "value": None,
        "from_word": None,
        "to_word": None,
        "count": 0,
    }
    assert vp["peak_flow_time"]["value"] is None
    assert vp["peak_flow_time"]["hour"] is None
    assert vp["peak_flow_time"]["period_label"] is None
    assert vp["peak_flow_time"]["words"] == 0
    assert len(vp["peak_flow_time"]["hourly_words"]) == 24

    # 90-day and 180-day heatmap windows also work cleanly
    assert len(client.get("/api/insights", params={"days": 90}).json()["daily_activity"]) == 90
    assert len(client.get("/api/insights", params={"days": 180}).json()["daily_activity"]) == 180


def test_voice_profile_catchphrase_most_used_word_and_urdu_support(client: TestClient) -> None:
    """Catchphrase prefers longest repeated meaningful 2–4 word phrase and excludes stop-word glue."""
    base_day = datetime.now(timezone.utc).replace(hour=9, minute=15, second=0, microsecond=0)

    # Single dictation without repetition -> has_data True, catchphrase still None
    _insert_history(
        raw_text="um we should review architecture diagrams",
        cleaned_text="We should review architecture diagrams",
        category="Coding / AI Prompts",
        created_at=_iso_utc(base_day),
    )
    single_vp = client.get("/api/insights").json()["voice_profile"]
    assert single_vp["has_data"] is True
    assert single_vp["catchphrase"]["value"] is None

    # Add three distinct dictations sharing the 4-word catchphrase "organise the colour palette"
    # and recurring content word "architecture"
    varied_sentences = [
        (
            "uh in the sidebar organize the color palette for architecture",
            "In the sidebar organise the colour palette for architecture",
            10,
        ),
        (
            "next we must organize the color palette across architecture",
            "Next we must organise the colour palette across architecture",
            20,
        ),
        (
            "finally let us organize the color palette inside architecture",
            "Finally let us organise the colour palette inside architecture",
            30,
        ),
    ]
    for raw_s, clean_s, offset_min in varied_sentences:
        _insert_history(
            raw_text=raw_s,
            cleaned_text=clean_s,
            category="Coding / AI Prompts",
            fixes_count=3,
            created_at=_iso_utc(base_day + timedelta(minutes=offset_min)),
        )

    # Also verify Urdu script content words are tokenized without error
    _insert_history(
        raw_text="یہ منصوبہ بہترین ہے",
        cleaned_text="یہ منصوبہ بہترین ہے",
        category="Personal messages",
        language="ur",
        source_device="mobile",
        created_at=_iso_utc(base_day + timedelta(minutes=40)),
    )

    vp = client.get("/api/insights").json()["voice_profile"]
    assert vp["has_data"] is True

    # "architecture" appears 4 times (stop words like "the", "in", "for", "یہ", "ہے" are excluded)
    assert vp["most_used_word"]["value"] == "architecture"
    assert vp["most_used_word"]["count"] == 4

    # 4-word phrase "organise the colour palette" (or "please organise the colour") occurs 3 times
    assert vp["catchphrase"]["count"] == 3
    assert len(vp["catchphrase"]["value"].split()) == 4
    assert "organise" in vp["catchphrase"]["value"]

    # Most corrected word picks up US -> British English "color -> colour" / "organize -> organise"
    assert vp["most_corrected_word"]["count"] == 3
    assert vp["most_corrected_word"]["from_word"] in ("color", "organize")
    assert vp["most_corrected_word"]["to_word"] in ("colour", "organise")

    # Peak flow time is 9:00 AM – 10:00 AM (Morning)
    assert vp["peak_flow_time"]["hour"] == 9
    assert vp["peak_flow_time"]["value"] == "9:00 AM – 10:00 AM"
    assert vp["peak_flow_time"]["period_label"] == "Morning"
    assert vp["peak_flow_time"]["count"] == 5
    assert vp["peak_flow_time"]["hourly_words"][9] > 0


def test_most_corrected_word_detects_custom_dictionary_aliases_and_skips_snippets(client: TestClient) -> None:
    """Custom dictionary spoken_alias -> canonical hits outrank 1-off typos; snippet expansions are ignored."""
    client.post(
        "/api/dictionary",
        json={"spoken_alias": "ex oh prose", "canonical": "XoProse", "scope": "personal"},
    )

    evening = datetime.now(timezone.utc).replace(hour=19, minute=30, second=0, microsecond=0)
    for idx in range(3):
        _insert_history(
            raw_text="we dictate faster with ex oh prose every day",
            cleaned_text="We dictate faster with XoProse every day",
            category="Work messages",
            dict_fixes_count=1,
            created_at=_iso_utc(evening + timedelta(minutes=idx)),
        )

    # Snippet expansion row has completely different raw vs cleaned text and must NOT pollute word diffs
    _insert_history(
        raw_text="my sign off",
        cleaned_text="Kind regards,\nThe XoProse Engineering Team",
        intent="snippet",
        category="Email",
        created_at=_iso_utc(evening + timedelta(minutes=10)),
    )

    vp = client.get("/api/insights").json()["voice_profile"]
    assert vp["most_corrected_word"]["from_word"] == "ex oh prose"
    assert vp["most_corrected_word"]["to_word"] == "XoProse"
    assert vp["most_corrected_word"]["value"] == "ex oh prose → XoProse"
    assert vp["most_corrected_word"]["count"] == 3
    assert vp["peak_flow_time"]["hour"] == 19
    assert vp["peak_flow_time"]["value"] == "7:00 PM – 8:00 PM"
    assert vp["peak_flow_time"]["period_label"] == "Evening"


def test_streaks_desktop_categories_and_live_dictation_stop_wpm(client: TestClient) -> None:
    """Verify historical longest streak vs active yesterday streak, desktop category split, and live stop."""
    today_dt = datetime.now(timezone.utc).replace(hour=14, minute=0, second=0, microsecond=0)

    # Older 4-day streak 15..12 days ago
    for days_ago in (15, 14, 13, 12):
        _insert_history(
            raw_text="archive note",
            cleaned_text="Archive note",
            category="Documents",
            word_count=20,
            duration_ms=10000,
            created_at=_iso_utc(today_dt - timedelta(days=days_ago)),
        )

    # Active yesterday & 2 days ago (nothing today yet -> current streak should still be 2!)
    _insert_history(
        raw_text="email draft",
        cleaned_text="Email draft",
        category="Email",
        word_count=30,
        duration_ms=15000,
        created_at=_iso_utc(today_dt - timedelta(days=2)),
    )
    _insert_history(
        raw_text="mobile message",
        cleaned_text="Mobile message",
        category="Personal messages",
        source_device="mobile",
        word_count=50,
        duration_ms=25000,
        created_at=_iso_utc(today_dt - timedelta(days=1)),
    )

    before_today = client.get("/api/insights", params={"days": 30}).json()
    assert before_today["current_streak_days"] == 2
    assert before_today["longest_streak_days"] == 4

    # Trigger live POST /api/dictation/stop with raw_text and duration_ms today
    stop_resp = client.post(
        "/api/dictation/stop",
        json={
            "raw_text": "um please organize the color tokens for our dashboard",
            "app_name": "Antigravity",
            "category": "Coding / AI Prompts",
            "source_device": "desktop",
            "duration_ms": 4000,
        },
    )
    assert stop_resp.status_code == 200
    entry = stop_resp.json()["entry"]
    assert entry["cleaned_text"] == "Please organise the colour tokens for our dashboard"
    assert entry["duration_ms"] == 4000

    after_today = client.get("/api/insights", params={"days": 30}).json()
    assert after_today["current_streak_days"] == 3
    assert after_today["longest_streak_days"] == 4
    assert after_today["today_dictations"] == 1
    assert after_today["today_words"] == 8
    assert after_today["average_wpm"] > 0

    # Desktop category breakdown includes Documents (80w), Email (30w), AI Prompts (8w),
    # and excludes the 50w mobile Personal messages entry!
    by_cat = {item["category"]: item for item in after_today["desktop_category_breakdown"]}
    assert by_cat["Documents"]["words"] == 80
    assert by_cat["Email"]["words"] == 30
    assert by_cat["AI Prompts"]["words"] == 8
    assert by_cat["Personal Messages"]["words"] == 0


def test_broken_streak_and_midnight_noon_peak_flow_boundaries(client: TestClient) -> None:
    """Broken streak (last active >= 2 days ago) yields current_streak_days=0; 12h clock handles 00:00 and 12:00."""
    three_days_ago_midnight = (datetime.now(timezone.utc) - timedelta(days=3)).replace(
        hour=0, minute=5, second=0, microsecond=0
    )
    four_days_ago_noon = (datetime.now(timezone.utc) - timedelta(days=4)).replace(
        hour=12, minute=10, second=0, microsecond=0
    )

    _insert_history(
        raw_text="midnight thought",
        cleaned_text="Midnight thought with plenty of architecture notes for review",
        word_count=40,
        duration_ms=15000,
        created_at=_iso_utc(three_days_ago_midnight),
    )
    _insert_history(
        raw_text="noon thought",
        cleaned_text="Noon thought",
        word_count=10,
        duration_ms=5000,
        created_at=_iso_utc(four_days_ago_noon),
    )

    ins = client.get("/api/insights").json()
    assert ins["current_streak_days"] == 0
    assert ins["longest_streak_days"] == 2

    vp = ins["voice_profile"]
    assert vp["peak_flow_time"]["hour"] == 0
    assert vp["peak_flow_time"]["value"] == "12:00 AM – 1:00 AM"
    assert vp["peak_flow_time"]["period_label"] == "Night"


def test_websocket_emits_dictation_completed_and_insights_reflect_live_update(client: TestClient) -> None:
    """Triggering POST /api/dictation/stop broadcasts dictation_completed + data_changed and updates /api/insights."""
    with client.websocket_connect("/ws") as ws:
        snap = ws.receive_json()
        assert snap["type"] == "status_snapshot"

        resp = client.post(
            "/api/dictation/stop",
            json={
                "raw_text": "um let us ship this feature, let us ship this feature today",
                "app_name": "VS Code",
                "category": "Coding / AI Prompts",
                "source_device": "desktop",
                "duration_ms": 5000,
            },
        )
        assert resp.status_code == 200

        seen_types: list[str] = []
        for _ in range(4):
            msg = ws.receive_json()
            seen_types.append(msg["type"])

        assert "dictation_completed" in seen_types
        assert "data_changed" in seen_types

    ins = client.get("/api/insights").json()
    assert ins["today_dictations"] == 1
    assert ins["today_words"] >= 10
    assert ins["current_streak_days"] == 1
    assert ins["voice_profile"]["catchphrase"]["count"] >= 2
    assert "ship this feature" in ins["voice_profile"]["catchphrase"]["value"]

