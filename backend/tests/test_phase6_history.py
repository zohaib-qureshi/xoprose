"""Phase 6 verification tests for XoProse History & Transcript Inspector API."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest

from app import database
from app.cleanup import CleanupEngine
from app.main import app
from app.ws_hub import ws_hub


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Isolated TestClient backed by a fresh temporary SQLite DB and reset WS/app state."""
    db_path = tmp_path / "phase6_xoprose.db"
    monkeypatch.setattr(database, "DEFAULT_DB_PATH", db_path)
    ws_hub.reset()
    app.state.stt_engine = None
    app.state.cleanup_engine = None
    app.state.context_engine = None
    app.state.pairing_session = None

    with TestClient(app) as test_client:
        yield test_client

    ws_hub.reset()
    app.state.stt_engine = None
    app.state.cleanup_engine = None
    app.state.context_engine = None
    app.state.pairing_session = None


def _iso_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _insert_history(
    *,
    raw_text: str,
    cleaned_text: str,
    app_name: str = "VS Code",
    window_title: str = "app.py - XoProse",
    category: str = "Coding / AI Prompts",
    mode_name: str = "Coding / AI Prompts",
    transform_used: str = "",
    intent: str = "dictate",
    engine: str = "hybrid",
    language: str = "en-GB",
    source_device: str = "desktop",
    fixes_count: int = 0,
    dict_fixes_count: int = 0,
    created_at: str | None = None,
) -> int:
    ts = created_at or _iso_utc(datetime.now(timezone.utc))
    with database.get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO history (
                raw_text, cleaned_text, app_name, window_title, category,
                mode_name, transform_used, intent, engine, language,
                word_count, duration_ms, latency_ms, source_device,
                fixes_count, dict_fixes_count, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                len(cleaned_text.split()),
                4000,
                55,
                source_device,
                fixes_count,
                dict_fixes_count,
                ts,
            ),
        )
        entry_id = int(cur.lastrowid or 0)
        conn.commit()
    return entry_id


class FakeContextEngine:
    """Deterministic ContextEngine double for repaste tests."""

    def __init__(self, *, paste_ok: bool = True, clip_ok: bool = True, raise_err: bool = False) -> None:
        self.paste_ok = paste_ok
        self.clip_ok = clip_ok
        self.raise_err = raise_err
        self.pasted: list[str] = []
        self.copied: list[str] = []
        self._clipboard = self

    def auto_paste(self, text: str) -> bool:
        if self.raise_err:
            raise RuntimeError("clipboard locked")
        self.pasted.append(text)
        return self.paste_ok

    def set_text(self, text: str) -> bool:
        if self.raise_err:
            raise RuntimeError("clipboard locked")
        self.copied.append(text)
        return self.clip_ok


def test_history_facets_and_transform_used_filter(client: TestClient) -> None:
    """GET /api/history returns global facets even when filtered and filters by transform_used."""
    now = datetime.now(timezone.utc)
    _insert_history(
        raw_text="um organize the color palette",
        cleaned_text="Organise the colour palette.",
        app_name="VS Code",
        category="Coding / AI Prompts",
        transform_used="Polish",
        intent="dictate",
        source_device="desktop",
        created_at=_iso_utc(now),
    )
    _insert_history(
        raw_text="build a fast api endpoint",
        cleaned_text="**Goal:** Build a FastAPI endpoint.",
        app_name="Cursor",
        category="Coding / AI Prompts",
        transform_used="Prompt Engineer",
        intent="dictate",
        source_device="desktop",
        created_at=_iso_utc(now - timedelta(minutes=5)),
    )
    _insert_history(
        raw_text="سالم اردو نوٹس",
        cleaned_text="السلام علیکم اردو نوٹس",
        app_name="Mobile PWA",
        category="Personal messages",
        transform_used="",
        intent="quick_ask",
        language="ur",
        source_device="mobile",
        created_at=_iso_utc(now - timedelta(hours=1)),
    )

    # Unfiltered query
    all_resp = client.get("/api/history")
    assert all_resp.status_code == 200
    all_data = all_resp.json()
    assert all_data["total"] == 3
    assert all_data["facets"] == {
        "categories": ["Coding / AI Prompts", "Personal messages"],
        "apps": ["Cursor", "Mobile PWA", "VS Code"],
        "intents": ["dictate", "quick_ask"],
        "source_devices": ["desktop", "mobile"],
        "transforms": ["Polish", "Prompt Engineer"],
    }

    # Case-insensitive transform_used filter keeps full facets populated
    filtered = client.get("/api/history", params={"transform_used": "prompt engineer"})
    assert filtered.status_code == 200
    f_data = filtered.json()
    assert f_data["total"] == 1
    assert f_data["items"][0]["app_name"] == "Cursor"
    assert f_data["facets"] == all_data["facets"]

    # Blank transform_used is ignored
    blank = client.get("/api/history", params={"transform_used": "   "})
    assert blank.status_code == 200
    assert blank.json()["total"] == 3


def test_retransform_polish_prompt_custom_reset_and_404(client: TestClient) -> None:
    """POST /api/history/{id}/retransform supports Polish, Prompt Engineer, custom transforms, reset, and 404s."""
    # Create a custom transform in SQLite
    t_resp = client.post(
        "/api/transforms",
        json={
            "name": "Executive Summary",
            "hotkey": "win+alt+9",
            "description": "Concise executive style.",
            "system_prompt": "Summarise concisely in British English.",
        },
    )
    assert t_resp.status_code == 201

    entry_id = _insert_history(
        raw_text="um we need to organize the color scheme. must keep it simple",
        cleaned_text="we need to organize the color scheme. must keep it simple",
        transform_used="",
    )

    # 1. Missing entry -> 404
    assert client.post("/api/history/999999/retransform", json={"transform_name": "Polish"}).status_code == 404

    # 2. Unknown transform -> 404
    unknown = client.post(f"/api/history/{entry_id}/retransform", json={"transform_name": "NonExistent"})
    assert unknown.status_code == 404
    assert unknown.json()["detail"] == "Transform not found."

    # 3. Polish (case-insensitive) + British English enforcement + persist=True + WS broadcast
    with client.websocket_connect("/ws") as ws:
        _snapshot = ws.receive_json()

        polish_resp = client.post(
            f"/api/history/{entry_id}/retransform",
            json={"transform_name": "polish", "persist": True},
        )
        assert polish_resp.status_code == 200
        p_data = polish_resp.json()
        assert p_data["persisted"] is True
        assert p_data["previous_transform_used"] == ""
        assert p_data["entry"]["transform_used"] == "Polish"
        assert "organise" in p_data["entry"]["cleaned_text"]
        assert "colour" in p_data["entry"]["cleaned_text"]

        ws_ev = ws.receive_json()
        assert ws_ev["type"] == "data_changed"
        assert ws_ev["payload"] == {"entity": "history", "action": "updated", "id": entry_id}

    # 4. Prompt Engineer with persist=False leaves SQLite untouched
    preview_resp = client.post(
        f"/api/history/{entry_id}/retransform",
        json={"transform_name": "Prompt Engineer", "persist": False},
    )
    assert preview_resp.status_code == 200
    prev_data = preview_resp.json()
    assert prev_data["persisted"] is False
    assert prev_data["previous_transform_used"] == "Polish"
    assert prev_data["entry"]["transform_used"] == "Prompt Engineer"
    assert "**Goal:**" in prev_data["entry"]["cleaned_text"]

    # Confirm DB still has Polish
    stored = client.get(f"/api/history/{entry_id}").json()
    assert stored["transform_used"] == "Polish"

    # 5. Custom SQLite transform (case-insensitive)
    custom_resp = client.post(
        f"/api/history/{entry_id}/retransform",
        json={"transform_name": "executive summary", "persist": True},
    )
    assert custom_resp.status_code == 200
    assert custom_resp.json()["entry"]["transform_used"] == "Executive Summary"

    # 6. Reset transform with ""
    reset_resp = client.post(
        f"/api/history/{entry_id}/retransform",
        json={"transform_name": "", "persist": True},
    )
    assert reset_resp.status_code == 200
    r_data = reset_resp.json()
    assert r_data["entry"]["transform_used"] == ""
    assert "organise" in r_data["entry"]["cleaned_text"]
    assert "colour" in r_data["entry"]["cleaned_text"]


def test_retransform_preserves_urdu_and_enforces_privacy_local_only(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Privacy Blocklist, Private app, and local_only_mode force local processing and preserve Urdu."""
    llm_calls: list[str] = []

    def _forbid_llm(*_args: Any, **_kwargs: Any) -> str:
        llm_calls.append("called")
        raise AssertionError("LLM must not be called when forced_local is True")

    engine = CleanupEngine()
    monkeypatch.setattr(engine, "_call_llm", _forbid_llm)
    app.state.cleanup_engine = engine

    # 1. Privacy-blocked window title (Incognito) + Urdu & British English
    blocked_id = _insert_history(
        raw_text="um please organize اردو نوٹس",
        cleaned_text="Please organize اردو نوٹس",
        app_name="Google Chrome",
        window_title="Secret Tab - Incognito",
        language="ur",
        engine="hybrid",
    )
    resp_blocked = client.post(f"/api/history/{blocked_id}/retransform", json={"transform_name": "Polish"})
    assert resp_blocked.status_code == 200
    b_data = resp_blocked.json()
    assert b_data["forced_local"] is True
    assert b_data["entry"]["engine"] == "local"
    assert "اردو نوٹس" in b_data["entry"]["cleaned_text"]
    assert "organise" in b_data["entry"]["cleaned_text"]
    assert llm_calls == []

    # 2. Private app_name
    priv_id = _insert_history(
        raw_text="uh color check",
        cleaned_text="Color check",
        app_name="Private",
        window_title="",
        engine="hybrid",
    )
    resp_priv = client.post(f"/api/history/{priv_id}/retransform", json={"transform_name": "Polish"})
    assert resp_priv.status_code == 200
    assert resp_priv.json()["forced_local"] is True
    assert resp_priv.json()["entry"]["engine"] == "local"

    # 3. Global local_only_mode setting
    client.patch("/api/settings", json={"local_only_mode": True})
    normal_id = _insert_history(
        raw_text="um favorite color",
        cleaned_text="Favorite color",
        app_name="Notepad",
        window_title="notes.txt",
        engine="hybrid",
    )
    resp_local = client.post(f"/api/history/{normal_id}/retransform", json={"transform_name": "Polish"})
    assert resp_local.status_code == 200
    assert resp_local.json()["forced_local"] is True
    assert resp_local.json()["entry"]["cleaned_text"] == "Favourite colour."
    assert llm_calls == []


def test_repaste_modes_and_headless_fallback(client: TestClient) -> None:
    """POST /api/history/{id}/repaste handles clipboard, paste, fallback, and 404."""
    assert client.post("/api/history/999999/repaste", json={"mode": "clipboard"}).status_code == 404

    entry_id = _insert_history(
        raw_text="um send the report",
        cleaned_text="Send the report.",
    )

    # Clipboard mode
    fake_clip = FakeContextEngine(paste_ok=True, clip_ok=True)
    app.state.context_engine = fake_clip
    r_clip = client.post(f"/api/history/{entry_id}/repaste", json={"mode": "clipboard"})
    assert r_clip.status_code == 200
    assert r_clip.json() == {
        "ok": True,
        "id": entry_id,
        "mode": "clipboard",
        "method_used": "clipboard",
        "text": "Send the report.",
        "char_count": len("Send the report."),
    }
    assert fake_clip.copied == ["Send the report."]

    # Paste mode -> auto_paste
    r_paste = client.post(f"/api/history/{entry_id}/repaste", json={"mode": "paste"})
    assert r_paste.status_code == 200
    assert r_paste.json()["method_used"] == "auto_paste"
    assert fake_clip.pasted == ["Send the report."]

    # Paste mode fallback -> clipboard when auto_paste returns False
    app.state.context_engine = FakeContextEngine(paste_ok=False, clip_ok=True)
    r_fallback_clip = client.post(f"/api/history/{entry_id}/repaste", json={"mode": "paste"})
    assert r_fallback_clip.status_code == 200
    assert r_fallback_clip.json()["method_used"] == "clipboard"

    # Headless fallback when clipboard/paste fail or raise
    app.state.context_engine = FakeContextEngine(paste_ok=False, clip_ok=False, raise_err=True)
    r_headless = client.post(f"/api/history/{entry_id}/repaste", json={"mode": "paste"})
    assert r_headless.status_code == 200
    assert r_headless.json()["ok"] is True
    assert r_headless.json()["method_used"] == "headless_fallback"


def test_dictionary_add_from_transcript_applies_on_retransform(client: TestClient) -> None:
    """Adding a word via POST /api/dictionary from a transcript applies on subsequent retransform."""
    entry_id = _insert_history(
        raw_text="um open ex oh prose dashboard",
        cleaned_text="Open ex oh prose dashboard",
    )

    dict_resp = client.post(
        "/api/dictionary",
        json={"spoken_alias": "ex oh prose", "canonical": "XoProse", "scope": "personal"},
    )
    assert dict_resp.status_code == 201

    re_resp = client.post(
        f"/api/history/{entry_id}/retransform",
        json={"transform_name": "Polish", "persist": True},
    )
    assert re_resp.status_code == 200
    data = re_resp.json()
    assert "XoProse" in data["entry"]["cleaned_text"]
    assert data["entry"]["dict_fixes_count"] >= 1
