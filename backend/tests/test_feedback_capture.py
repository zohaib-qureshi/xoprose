"""Tests for frictionless local feedback signal capture, diff filtering, and auto-promotion."""

from __future__ import annotations

from pathlib import Path
import threading

from fastapi.testclient import TestClient

from app import database, feedback
from app.main import app


class _MockWindowTextReader:
    def __init__(self, text_by_hwnd: dict[int, str]) -> None:
        self.text_by_hwnd = dict(text_by_hwnd)

    def read_window_text(self, hwnd: int) -> str | None:
        return self.text_by_hwnd.get(hwnd)


def test_extract_correction_pairs_filters_misrecognitions_from_rewrites() -> None:
    # Phonetic misrecognition ("zoe prose" -> "XoProse")
    pairs = feedback.extract_correction_pairs(
        "Welcome to zoe prose on Windows",
        "Welcome to XoProse on Windows",
    )
    assert [(p.heard_form, p.corrected_form) for p in pairs] == [("zoe prose", "XoProse")]

    # British English spelling fix ("color" -> "colour")
    uk_pairs = feedback.extract_correction_pairs(
        "Update the background color in settings",
        "Update the background colour in settings",
    )
    assert [(p.heard_form, p.corrected_form) for p in uk_pairs] == [("color", "colour")]

    # Deliberate meaning change ("Monday" -> "Friday") should be filtered out
    meaning_change = feedback.extract_correction_pairs(
        "Let us meet on Monday morning",
        "Let us meet on Friday morning",
    )
    assert meaning_change == []

    # Complete rewrite should be filtered out
    rewrite = feedback.extract_correction_pairs(
        "Send the report to Alex",
        "Completely unrelated paragraph about deployment pipelines and servers",
    )
    assert rewrite == []

    # Cross-script Urdu correction
    urdu_pairs = feedback.extract_correction_pairs(
        "Please say shukriya to everyone",
        "Please say شکریہ to everyone",
    )
    assert [(p.heard_form, p.corrected_form) for p in urdu_pairs] == [("shukriya", "شکریہ")]
    assert urdu_pairs[0].cross_script is True


def test_record_corrections_auto_promotes_on_repeat(tmp_path: Path) -> None:
    db_path = tmp_path / "feedback_test.db"
    database.init_db(db_path)

    candidates = feedback.extract_correction_pairs(
        "Open zoe prose dashboard",
        "Open XoProse dashboard",
    )
    first = feedback.record_corrections(
        candidates,
        app_name="VS Code",
        category="Coding / AI Prompts",
        language="en-GB",
        db_path=db_path,
    )
    assert len(first) == 1
    assert first[0]["occurrences"] == 1
    assert first[0]["promoted_to_dict"] == 0

    second = feedback.record_corrections(
        candidates,
        app_name="VS Code",
        category="Coding / AI Prompts",
        language="en-GB",
        db_path=db_path,
    )
    assert len(second) == 1
    assert second[0]["occurrences"] == 2
    assert second[0]["promoted_to_dict"] == 1

    with database.get_connection(db_path) as conn:
        dict_row = conn.execute(
            "SELECT spoken_alias, canonical, scope, auto_learned FROM dictionary WHERE canonical = 'XoProse'"
        ).fetchone()
    assert dict_row is not None
    assert dict_row["spoken_alias"] == "zoe prose"
    assert dict_row["scope"] == "personal"
    assert dict_row["auto_learned"] == 1


def test_post_paste_edit_watcher_captures_and_respects_privacy(tmp_path: Path) -> None:
    db_path = tmp_path / "watcher_test.db"
    database.init_db(db_path)

    done = threading.Event()
    learned_batches: list[list[dict]] = []

    def _on_learned(batch: list[dict]) -> None:
        learned_batches.append(batch)
        done.set()

    reader = _MockWindowTextReader({101: "Hello team, welcome to XoProse today."})
    watcher = feedback.PostPasteEditWatcher(
        db_path=db_path,
        text_reader=reader,
        settle_delay_s=0.05,
        on_learned=_on_learned,
    )

    # Privacy-blocked apps must never schedule edit watching
    blocked = watcher.schedule_watch(
        pasted_text="Hello team, welcome to zoe prose today.",
        target_hwnd=101,
        privacy_blocked=True,
        enabled=True,
    )
    assert blocked is False

    # Normal app schedules and captures the correction
    scheduled = watcher.schedule_watch(
        pasted_text="Hello team, welcome to zoe prose today.",
        target_hwnd=101,
        app_name="Slack",
        category="Work messages",
        language="en-GB",
        privacy_blocked=False,
        enabled=True,
    )
    assert scheduled is True
    assert done.wait(timeout=2.0)
    assert len(learned_batches) == 1
    assert learned_batches[0][0]["heard_form"] == "zoe prose"
    assert learned_batches[0][0]["corrected_form"] == "XoProse"

    # Cancel before settle must prevent recording
    reader.text_by_hwnd[102] = "Check the colour palette"
    watcher.schedule_watch(
        pasted_text="Check the color palette",
        target_hwnd=102,
        privacy_blocked=False,
        enabled=True,
    )
    watcher.cancel()
    items = feedback.list_correction_events(db_path=db_path)
    assert all(i["heard_form"] != "color" for i in items)


def test_feedback_api_endpoints(tmp_path: Path, monkeypatch) -> None:
    db_path = tmp_path / "api_feedback.db"
    database.init_db(db_path)
    monkeypatch.setattr(database, "DEFAULT_DB_PATH", db_path)

    with TestClient(app) as client:
        post_resp = client.post(
            "/api/feedback/corrections",
            json={
                "pasted_text": "Check the color in the theme",
                "edited_text": "Check the colour in the theme",
                "app_name": "VS Code",
                "category": "Coding / AI Prompts",
                "language": "en-GB",
            },
        )
        assert post_resp.status_code == 200
        body = post_resp.json()
        assert body["count"] == 1
        event_id = body["captured"][0]["id"]
        assert body["promoted_count"] == 0

        list_resp = client.get("/api/feedback/corrections")
        assert list_resp.status_code == 200
        assert list_resp.json()["count"] == 1

        promote_resp = client.post(f"/api/feedback/corrections/{event_id}/promote")
        assert promote_resp.status_code == 200
        assert promote_resp.json()["item"]["promoted_to_dict"] == 1
