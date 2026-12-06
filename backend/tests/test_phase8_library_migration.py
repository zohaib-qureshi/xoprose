"""Phase 8 acceptance & regression tests for Dictionary, Snippets, Scratchpad,
Bulk/Smart-Paste Import, Bootstrap-My-Style, Read-Only Wispr Flow Importer,
and Shareable Context Packs.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import stat
import time
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest

from app import database
from app.cleanup import CleanupEngine
from app.hotkeys import GlobalHotkeyManager
from app.main import app
from app.ws_hub import ws_hub


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Isolated TestClient backed by a fresh temporary SQLite DB and reset WS/app state."""
    db_path = tmp_path / "phase8_xoprose.db"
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


def _collect_ws_events(ws: Any, expected_count: int = 1) -> list[dict[str, Any]]:
    """Receive `expected_count` WebSocket JSON messages."""
    return [ws.receive_json() for _ in range(expected_count)]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _create_real_wispr_fixture(
    wispr_dir: Path,
    *,
    extra_history_rows: int = 0,
    corrupt_config: bool = False,
) -> tuple[Path, Path]:
    """Create a realistic Wispr Flow SQLite DB (flow.sqlite) + config.json in `wispr_dir`."""
    wispr_dir.mkdir(parents=True, exist_ok=True)
    db_path = wispr_dir / "flow.sqlite"
    config_path = wispr_dir / "config.json"

    conn = sqlite3.connect(str(db_path))
    try:
        conn.executescript(
            """
            CREATE TABLE Dictionary (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                phrase TEXT,
                replacement TEXT,
                word TEXT,
                isSnippet INTEGER DEFAULT 0,
                isDeleted INTEGER DEFAULT 0,
                teamDictionaryId TEXT DEFAULT '',
                manualEntry INTEGER DEFAULT 1
            );

            CREATE TABLE Notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT,
                content TEXT,
                contentPreview TEXT,
                isPinned INTEGER DEFAULT 0,
                isDeleted INTEGER DEFAULT 0,
                createdAt TEXT
            );

            CREATE TABLE Polish (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                promptName TEXT,
                instruction TEXT,
                shortcutKey TEXT DEFAULT '',
                polishUndone INTEGER DEFAULT 0,
                isDeleted INTEGER DEFAULT 0
            );

            CREATE TABLE UserContext (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                polishPrompts TEXT
            );

            CREATE TABLE History (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                asrText TEXT,
                editedText TEXT,
                formattedText TEXT,
                pastedText TEXT,
                app TEXT,
                url TEXT,
                platform TEXT,
                duration REAL DEFAULT 0,
                e2eLatency REAL DEFAULT 0,
                numWords INTEGER DEFAULT 0,
                numWordsCorrected INTEGER DEFAULT 0,
                numDictionaryReplacements INTEGER DEFAULT 0,
                language TEXT DEFAULT 'en',
                timestamp TEXT,
                isDeleted INTEGER DEFAULT 0
            );
            """
        )

        # Dictionary rows (manual, auto-learned, shared team, vocabulary-only, snippet, deleted, intra-batch dup)
        conn.executemany(
            """
            INSERT INTO Dictionary (phrase, replacement, word, isSnippet, isDeleted, teamDictionaryId, manualEntry)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("ex oh prose", "XoProse", None, 0, 0, "", 1),
                ("EX OH PROSE", "XoProse", None, 0, 0, "", 1),  # intra-batch dup
                ("fast api", "FastAPI", None, 0, 0, "team-uuid-123", 0),  # shared + auto-learned
                ("پاکستان", "پاکستان", "پاکستان", 0, 0, "", 1),  # Urdu vocabulary-only
                ("deleted word", "ShouldSkip", None, 0, 1, "", 1),  # soft-deleted
                ("standup update", "Yesterday: shipped tests.\nToday: verify UI.", None, 1, 0, "", 1),  # snippet
                ("my sign off", "Should be skipped as duplicate of seeded snippet", None, 1, 0, "", 1),  # dup snippet
                ("deleted snippet", "Ignore me", None, 1, 1, "", 1),  # deleted snippet
            ],
        )

        # Notes (Scratchpad)
        conn.executemany(
            """
            INSERT INTO Notes (title, content, contentPreview, isPinned, isDeleted, createdAt)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                ("Release Checklist", "Run pytest and vite build.", "", 1, 0, "2026-04-26 07:41:12.617 +00:00"),
                ("Release Checklist", "Run pytest and vite build.", "", 1, 0, "2026-04-26 07:41:12.617 +00:00"),  # intra-batch dup
                ("Urdu Reminder", "آج کی میٹنگ کی تیاری کرنی ہے۔", "", 0, 0, "2026-04-27T08:00:00Z"),
                ("", "", "", 0, 0, "2026-04-27T09:00:00Z"),  # blank -> skipped
                ("Deleted Note", "Do not import", "", 0, 1, "2026-04-27T10:00:00Z"),  # deleted -> skipped
            ],
        )

        # Polish (Transforms)
        conn.executemany(
            """
            INSERT INTO Polish (promptName, instruction, shortcutKey, polishUndone, isDeleted)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                ("Polish", "", "win+alt+1", 0, 0),  # built-in empty instruction -> skip
                ("Polish", "Tighten grammar and British spelling.", "win + alt + 1", 0, 0),  # derived Wispr Polish: ..., hotkey conflicts with XoProse Polish
                ("Crisp Bullets", "Turn into crisp bullet points.", "win + alt + 5", 0, 0),
                ("Undone Style", "Should skip undone", "win+alt+6", 1, 0),  # polishUndone=1 -> skip
                ("Deleted Style", "Should skip deleted", "win+alt+7", 0, 1),  # isDeleted=1 -> skip
            ],
        )

        # History rows
        history_rows = [
            (
                "um organize the color palette",
                "Organise the colour palette.",
                "Organise the colour palette.",
                "",
                "VS Code",
                "routes.py - Visual Studio Code",
                "desktop",
                4.2,
                110.0,
                4,
                2,
                1,
                "en-us",
                "2026-04-26 07:41:12.617 +00:00",
                0,
            ),
            (
                "um organize the color palette",
                "Organise the colour palette.",
                "Organise the colour palette.",
                "",
                "VS Code",
                "routes.py - Visual Studio Code",
                "desktop",
                4.2,
                110.0,
                4,
                2,
                1,
                "en-us",
                "2026-04-26 07:41:12.617 +00:00",
                0,
            ),  # intra-batch dup (same raw, cleaned, timestamp)
            (
                "سالم اردو پیغام",
                "السلام علیکم اردو پیغام",
                "السلام علیکم اردو پیغام",
                "",
                "WhatsApp",
                "unknown",
                "ios",
                2.5,
                95.0,
                4,
                1,
                0,
                "ur",
                "1777190000000",  # epoch ms
                0,
            ),
            (
                "deleted transcript",
                "Deleted transcript",
                "",
                "",
                "Notepad",
                "",
                "desktop",
                1.0,
                50.0,
                2,
                0,
                0,
                "en",
                "2026-04-25T10:00:00Z",
                1,
            ),  # soft-deleted
        ]
        for idx in range(extra_history_rows):
            history_rows.append(
                (
                    f"extra raw {idx}",
                    f"Extra cleaned {idx}",
                    "",
                    "",
                    "Notepad",
                    "notes.txt",
                    "desktop",
                    1.5,
                    45.0,
                    3,
                    0,
                    0,
                    "en-gb",
                    f"2026-04-20T00:00:{idx % 60:02d}.000Z",
                    0,
                )
            )
        conn.executemany(
            """
            INSERT INTO History (
                asrText, editedText, formattedText, pastedText, app, url, platform,
                duration, e2eLatency, numWords, numWordsCorrected, numDictionaryReplacements,
                language, timestamp, isDeleted
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            history_rows,
        )
        conn.commit()
    finally:
        conn.close()

    if corrupt_config:
        config_path.write_text("{broken-json", encoding="utf-8")
    else:
        config_data = {
            "languages": ["en-GB", "ur"],
            "personalizationStyleSettings": {"email": "formal", "work": "casual"},
            "prefs": {
                "user": {
                    "autoPolishAfterDictation": True,
                    "polishInstructions": {
                        "custom": [
                            {
                                "name": "Executive Brief",
                                "instruction": "Summarise concisely for leadership.",
                                "shortcut": "win+alt+6",
                            }
                        ]
                    },
                },
                "context": {
                    "polishPrompts": [
                        {
                            "promptName": "Executive Brief",  # duplicate of prefs.user custom
                            "instruction": "Summarise concisely for leadership.",
                            "shortcutKey": "win+alt+6",
                        }
                    ]
                },
            },
        }
        config_path.write_text(json.dumps(config_data, indent=2), encoding="utf-8")

    return db_path, config_path


def _create_generic_wispr_fixture(wispr_dir: Path) -> Path:
    """Create a generic-schema fixture SQLite DB (dictionary, snippets, transforms, scratchpad, history)."""
    wispr_dir.mkdir(parents=True, exist_ok=True)
    db_path = wispr_dir / "generic_wispr.sqlite"
    conn = sqlite3.connect(str(db_path))
    try:
        conn.executescript(
            """
            CREATE TABLE dictionary (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                spoken_alias TEXT NOT NULL,
                canonical TEXT NOT NULL,
                scope TEXT NOT NULL DEFAULT 'personal',
                auto_learned INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE snippets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                trigger_phrase TEXT NOT NULL,
                content TEXT NOT NULL,
                scope TEXT NOT NULL DEFAULT 'personal'
            );
            CREATE TABLE transforms (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                hotkey TEXT DEFAULT '',
                description TEXT DEFAULT '',
                system_prompt TEXT NOT NULL
            );
            CREATE TABLE scratchpad (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT DEFAULT '',
                content TEXT DEFAULT '',
                pinned INTEGER DEFAULT 0,
                created_at TEXT DEFAULT ''
            );
            CREATE TABLE history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                raw_text TEXT NOT NULL,
                cleaned_text TEXT NOT NULL,
                app_name TEXT DEFAULT '',
                window_title TEXT DEFAULT '',
                category TEXT DEFAULT 'Other',
                language TEXT DEFAULT 'en-GB',
                word_count INTEGER DEFAULT 0,
                duration_ms INTEGER DEFAULT 0,
                latency_ms INTEGER DEFAULT 0,
                source_device TEXT DEFAULT 'desktop',
                fixes_count INTEGER DEFAULT 0,
                dict_fixes_count INTEGER DEFAULT 0,
                created_at TEXT DEFAULT ''
            );
            """
        )
        conn.execute(
            "INSERT INTO dictionary (spoken_alias, canonical, scope, auto_learned) VALUES (?, ?, ?, ?)",
            ("k8s", "Kubernetes", "shared", 1),
        )
        conn.execute(
            "INSERT INTO snippets (trigger_phrase, content, scope) VALUES (?, ?, ?)",
            ("deploy check", "All smoke checks passed.", "shared"),
        )
        conn.execute(
            "INSERT INTO transforms (name, hotkey, description, system_prompt) VALUES (?, ?, ?, ?)",
            ("Client Digest", "win+alt+8", "Digest for clients", "Summarise cleanly for client email."),
        )
        conn.execute(
            "INSERT INTO scratchpad (title, content, pinned, created_at) VALUES (?, ?, ?, ?)",
            ("Sprint Notes", "Ship Phase 8 cleanly.", 1, "2026-05-01T12:00:00Z"),
        )
        conn.execute(
            """
            INSERT INTO history (
                raw_text, cleaned_text, app_name, window_title, category,
                language, word_count, duration_ms, latency_ms, source_device, fixes_count, dict_fixes_count, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "um ship phase eight",
                "Ship phase eight.",
                "Cursor",
                "main.py",
                "Coding / AI Prompts",
                "en-GB",
                3,
                2000,
                40,
                "desktop",
                1,
                0,
                "2026-05-01T12:05:00Z",
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return db_path


# ---------------------------------------------------------------------------
# 1. Dictionary, Snippets, Scratchpad CRUD, Filters, <5ms Match & Transform
# ---------------------------------------------------------------------------


def test_dictionary_crud_filters_auto_learned_and_urdu(client: TestClient) -> None:
    """GET /api/dictionary filters by scope, q, and auto_learned; POST/PATCH/DELETE + 409."""
    r1 = client.post(
        "/api/dictionary",
        json={"spoken_alias": "ex oh prose", "canonical": "XoProse", "scope": "personal", "auto_learned": False},
    )
    r2 = client.post(
        "/api/dictionary",
        json={"spoken_alias": "fast api", "canonical": "FastAPI", "scope": "shared", "auto_learned": True},
    )
    r3 = client.post(
        "/api/dictionary",
        json={"spoken_alias": "سالم", "canonical": "السلام علیکم", "scope": "personal", "auto_learned": True},
    )
    assert r1.status_code == 201
    assert r2.status_code == 201
    assert r3.status_code == 201

    # Duplicate -> 409
    assert (
        client.post(
            "/api/dictionary",
            json={"spoken_alias": "ex oh prose", "canonical": "XoProse", "scope": "personal"},
        ).status_code
        == 409
    )

    assert client.get("/api/dictionary").json()["total"] == 3
    assert client.get("/api/dictionary", params={"scope": "shared"}).json()["total"] == 1
    assert client.get("/api/dictionary", params={"scope": "personal"}).json()["total"] == 2
    assert client.get("/api/dictionary", params={"auto_learned": True}).json()["total"] == 2
    assert client.get("/api/dictionary", params={"auto_learned": False}).json()["total"] == 1
    assert client.get("/api/dictionary", params={"scope": "personal", "auto_learned": True}).json()["total"] == 1
    assert client.get("/api/dictionary", params={"q": "السلام"}).json()["total"] == 1

    # Patch & delete
    item1_id = r1.json()["id"]
    upd = client.patch(f"/api/dictionary/{item1_id}", json={"auto_learned": True, "scope": "shared"})
    assert upd.status_code == 200
    assert upd.json()["auto_learned"] is True
    assert upd.json()["scope"] == "shared"

    assert client.delete(f"/api/dictionary/{item1_id}").status_code == 200
    assert client.delete(f"/api/dictionary/{item1_id}").status_code == 404


def test_snippets_crud_filters_and_sub_5ms_match(client: TestClient) -> None:
    """GET/POST/PATCH/DELETE /api/snippets and <5ms CleanupEngine.match_snippet verification."""
    assert client.get("/api/snippets").json()["total"] == 3  # seeded defaults

    created = client.post(
        "/api/snippets",
        json={"trigger_phrase": "sprint retro", "content": "Went well:\n- ", "scope": "shared"},
    )
    assert created.status_code == 201
    sid = created.json()["id"]

    # Duplicate -> 409
    assert (
        client.post(
            "/api/snippets",
            json={"trigger_phrase": "sprint retro", "content": "other", "scope": "personal"},
        ).status_code
        == 409
    )

    assert client.get("/api/snippets", params={"scope": "shared"}).json()["total"] == 1
    assert client.get("/api/snippets", params={"q": "retro"}).json()["total"] == 1

    # Verify <5ms CleanupEngine.match_snippet() for newly created snippet
    engine = CleanupEngine(db_path=database.DEFAULT_DB_PATH)
    # Warm SQLite connection cache once, then measure match_snippet latency
    assert engine.match_snippet("sprint retro") is not None
    t0 = time.perf_counter()
    matched = engine.match_snippet("insert sprint retro Backend testing")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert matched is not None
    assert matched[0] == "sprint retro"
    assert "Went well:\n- Backend testing" == matched[1]
    assert elapsed_ms < 5.0, f"match_snippet took {elapsed_ms:.2f}ms (>= 5ms)"

    patched = client.patch(f"/api/snippets/{sid}", json={"content": "Updated macro"})
    assert patched.status_code == 200
    assert patched.json()["content"] == "Updated macro"
    assert client.delete(f"/api/snippets/{sid}").status_code == 200
    assert client.delete(f"/api/snippets/{sid}").status_code == 404


def test_scratchpad_crud_pinned_filter_and_quick_transform(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Scratchpad pinned filtering/ordering and POST /api/scratchpad/{id}/transform."""
    n1 = client.post("/api/scratchpad", json={"title": "Draft 1", "content": "um organize color", "pinned": False}).json()
    n2 = client.post("/api/scratchpad", json={"title": "Pinned Note", "content": "um check favorite behavior in اردو", "pinned": True}).json()
    n3 = client.post("/api/scratchpad", json={"title": "Blank Note", "content": "   ", "pinned": False}).json()

    # Ordering: pinned first
    all_notes = client.get("/api/scratchpad").json()
    assert all_notes["total"] == 3
    assert all_notes["items"][0]["id"] == n2["id"]

    # pinned=true / pinned=false filters
    pinned_only = client.get("/api/scratchpad", params={"pinned": True}).json()
    assert pinned_only["total"] == 1
    assert pinned_only["items"][0]["id"] == n2["id"]

    unpinned_only = client.get("/api/scratchpad", params={"pinned": False}).json()
    assert unpinned_only["total"] == 2

    # Search filter
    assert client.get("/api/scratchpad", params={"q": "اردو"}).json()["total"] == 1

    # 404 missing note / unknown transform, 422 blank note
    assert client.post("/api/scratchpad/999999/transform", json={"transform_name": "Polish"}).status_code == 404
    assert client.post(f"/api/scratchpad/{n2['id']}/transform", json={"transform_name": "MissingTransform"}).status_code == 404
    assert client.post(f"/api/scratchpad/{n3['id']}/transform", json={"transform_name": "Polish"}).status_code == 422

    # Respect local_only_mode: forbid _call_llm when local_only_mode is True
    llm_calls: list[str] = []
    engine = CleanupEngine(db_path=database.DEFAULT_DB_PATH)

    def _forbid_llm(*_args: Any, **_kwargs: Any) -> str:
        llm_calls.append("called")
        raise AssertionError("LLM must not be called when local_only_mode is True")

    monkeypatch.setattr(engine, "_call_llm", _forbid_llm)
    app.state.cleanup_engine = engine
    client.patch("/api/settings", json={"groq_api_key": "gsk_test", "local_only_mode": True})

    # Preview (persist=False) -> leaves DB untouched, broadcasts nothing
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "status_snapshot"

        prev_resp = client.post(
            f"/api/scratchpad/{n2['id']}/transform",
            json={"transform_name": "polish", "persist": False},
        )
        assert prev_resp.status_code == 200
        p_data = prev_resp.json()
        assert p_data["persisted"] is False
        assert p_data["forced_local"] is True
        assert p_data["used_llm"] is False
        assert p_data["transform_used"] == "Polish"
        assert p_data["original_content"] == "um check favorite behavior in اردو"
        assert "favourite" in p_data["transformed_content"].lower()
        assert "behaviour" in p_data["transformed_content"].lower()
        assert "اردو" in p_data["transformed_content"]
        assert llm_calls == []

        # Confirm DB still has original content
        stored_before = next(x for x in client.get("/api/scratchpad").json()["items"] if x["id"] == n2["id"])
        assert stored_before["content"] == "um check favorite behavior in اردو"

        # Persist=True -> updates DB + broadcasts WS data_changed
        pers_resp = client.post(
            f"/api/scratchpad/{n2['id']}/transform",
            json={"transform_name": "Polish", "persist": True},
        )
        assert pers_resp.status_code == 200
        pers_data = pers_resp.json()
        assert pers_data["persisted"] is True
        assert pers_data["note"]["content"] == pers_data["transformed_content"]

        ev = ws.receive_json()
        assert ev["type"] == "data_changed"
        assert ev["payload"] == {"entity": "scratchpad", "action": "updated", "id": n2["id"]}

    # Scratchpad transforms never create history rows
    assert client.get("/api/history").json()["total"] == 0
    assert client.delete(f"/api/scratchpad/{n1['id']}").status_code == 200
    assert client.delete(f"/api/scratchpad/999999").status_code == 404


# ---------------------------------------------------------------------------
# 2. Bulk / Smart Paste / CSV / JSON Import (Dictionary & Snippets)
# ---------------------------------------------------------------------------


def test_dictionary_bulk_smart_paste_csv_json_dry_run_and_ws(client: TestClient) -> None:
    """POST /api/dictionary/bulk supports dry_run, Smart Paste, multiline CSV, JSON variants, dedup, and WS."""
    # Empty / non-collection / malformed JSON -> 422
    assert client.post("/api/dictionary/bulk", json={}).status_code == 422
    assert client.post("/api/dictionary/bulk", json={"raw_text": "   "}).status_code == 422
    for bad_json in ("null", "123", "true", '"hello"', "{bad-json"):
        assert (
            client.post("/api/dictionary/bulk", json={"raw_text": bad_json, "format": "json"}).status_code
            == 422
        )

    # Seed one existing entry to test DB deduplication
    client.post("/api/dictionary", json={"spoken_alias": "ex oh prose", "canonical": "XoProse", "scope": "personal"})

    smart_paste = "\n".join(
        [
            "# Comment line should be ignored",
            "ex oh prose -> XoProse",  # DB duplicate
            "fast api => FastAPI",
            "pie side six → PySide6",
            "urdu term : اردو لفظ",
            "docs link : https://xoprose.local:8765/docs",  # URL with ':' preserved via maxsplit=1
            "meeting time : 10:30",  # timestamp preserved
            "fast api -> FastAPI",  # intra-batch duplicate
            "Whisper",  # single term fallback
            "bad scope, Value, invalid_scope",  # invalid scope -> skipped_invalid
        ]
    )

    # Dry run does not write to DB or broadcast
    dry_resp = client.post(
        "/api/dictionary/bulk",
        json={"raw_text": smart_paste, "format": "auto", "default_scope": "personal", "dry_run": True},
    )
    assert dry_resp.status_code == 200
    d_dry = dry_resp.json()
    assert d_dry["dry_run"] is True
    assert d_dry["items"] == []
    assert d_dry["imported"] == 6
    assert d_dry["skipped_duplicates"] == 2
    assert d_dry["skipped_invalid"] == 1
    assert len(d_dry["warnings"]) >= 1
    assert any(p["canonical"] == "https://xoprose.local:8765/docs" for p in d_dry["preview_items"])
    assert any(p["canonical"] == "10:30" for p in d_dry["preview_items"])
    assert client.get("/api/dictionary").json()["total"] == 1  # DB untouched

    # Real import + structured items merged + WS broadcast
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "status_snapshot"

        real_resp = client.post(
            "/api/dictionary/bulk",
            json={
                "items": [{"spoken_alias": "pie test", "canonical": "pytest", "scope": "shared"}],
                "raw_text": smart_paste,
                "format": "auto",
                "default_scope": "personal",
                "dry_run": False,
            },
        )
        assert real_resp.status_code == 200
        r_data = real_resp.json()
        assert r_data["dry_run"] is False
        assert r_data["imported"] == 7
        assert len(r_data["items"]) == 7

        ev = ws.receive_json()
        assert ev["type"] == "data_changed"
        assert ev["payload"] == {"entity": "dictionary", "action": "bulk_imported", "count": 7}

    # Multiline quoted CSV + header
    csv_payload = (
        'spoken_alias,canonical,scope\n'
        '"k eight s","Kubernetes",shared\n'
        '"single term","Single Term",personal\n'
    )
    csv_resp = client.post("/api/dictionary/bulk", json={"raw_text": csv_payload, "format": "csv"})
    assert csv_resp.status_code == 200
    assert csv_resp.json()["imported"] == 2

    # JSON variants: array of strings, object wrapper, flat map
    j1 = client.post(
        "/api/dictionary/bulk",
        json={"raw_text": json.dumps(["SQLite", "Uvicorn"]), "format": "json"},
    )
    assert j1.status_code == 200
    assert j1.json()["imported"] == 2

    j2 = client.post(
        "/api/dictionary/bulk",
        json={"raw_text": json.dumps({"dictionary": [{"alias": "tee ess", "replacement": "TypeScript"}]}), "format": "auto"},
    )
    assert j2.status_code == 200
    assert j2.json()["imported"] == 1

    j3 = client.post(
        "/api/dictionary/bulk",
        json={"raw_text": json.dumps({"pee double u ay": "PWA"}), "format": "json"},
    )
    assert j3.status_code == 200
    assert j3.json()["imported"] == 1


def test_snippets_bulk_smart_paste_multiline_csv_json_and_ws(client: TestClient) -> None:
    """POST /api/snippets/bulk handles Smart Paste URLs, multiline quoted CSV, JSON, dedup & WS."""
    assert client.post("/api/snippets/bulk", json={}).status_code == 422
    assert client.post("/api/snippets/bulk", json={"raw_text": "null", "format": "json"}).status_code == 422

    # Smart Paste preserving URL colons and skipping seeded 'my sign off' duplicate
    smart_text = "\n".join(
        [
            "my sign off -> Duplicate of seeded snippet",
            "book link : https://cal.example.com:8443/meet/xoprose",
            "urdu greeting => السلام علیکم، امید ہے آپ خیریت سے ہوں گے۔",
            "BOOK LINK -> Intra-batch duplicate",
            "invalid line without separator",
        ]
    )

    dry = client.post(
        "/api/snippets/bulk",
        json={"raw_text": smart_text, "format": "auto", "default_scope": "personal", "dry_run": True},
    )
    assert dry.status_code == 200
    dry_data = dry.json()
    assert dry_data["dry_run"] is True
    assert dry_data["imported"] == 2
    assert dry_data["skipped_duplicates"] == 2
    assert dry_data["skipped_invalid"] == 1
    assert all("auto_learned" not in item for item in dry_data["preview_items"])
    assert any(item["content"] == "https://cal.example.com:8443/meet/xoprose" for item in dry_data["preview_items"])

    # Multiline quoted CSV + WS broadcast
    csv_text = (
        'trigger_phrase,content,scope\n'
        '"weekly status","Done:\n- Backend API\n- Tests",shared\n'
    )
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "status_snapshot"

        res = client.post("/api/snippets/bulk", json={"raw_text": csv_text, "format": "csv", "dry_run": False})
        assert res.status_code == 200
        assert res.json()["imported"] == 1
        assert "Done:\n- Backend API\n- Tests" == res.json()["items"][0]["content"]

        ev = ws.receive_json()
        assert ev["type"] == "data_changed"
        assert ev["payload"] == {"entity": "snippets", "action": "bulk_imported", "count": 1}

    # JSON flat object + snippets wrapper
    j_res = client.post(
        "/api/snippets/bulk",
        json={"raw_text": json.dumps({"snippets": [{"trigger": "standup note", "expansion": "No blockers."}]}), "format": "json"},
    )
    assert j_res.status_code == 200
    assert j_res.json()["imported"] == 1


# ---------------------------------------------------------------------------
# 3. Bootstrap My Style
# ---------------------------------------------------------------------------


def test_bootstrap_style_british_urdu_candidates_and_apply(client: TestClient) -> None:
    """POST /api/import/bootstrap-style detects British EN & Urdu, extracts candidates, and applies."""
    assert client.post("/api/import/bootstrap-style", json={"samples_text": "   "}).status_code == 422

    samples = (
        "Dear team, let us organise the colour palette and finalise the behaviour spec for XoProse and FastAPI.\n"
        "We also tested XoProse with SQLite and API routes yesterday. XoProse kept every note local.\n"
        "آج ہم نے اردو نوٹس بھی شامل کیے ہیں۔\n"
        "Kind regards,\n"
        "Alex\n\n"
        "Hi Sarah, please review the XoProse architecture doc and SQLite schema.\n"
        "Best regards,\n"
        "Alex\n"
    )

    # Preview only (apply_dictionary=False, apply_mode=False)
    prev = client.post(
        "/api/import/bootstrap-style",
        json={"samples_text": samples, "target_category": "Personal Messages"},
    )
    assert prev.status_code == 200
    p_data = prev.json()
    stats = p_data["sample_stats"]
    assert stats["word_count"] > 20
    assert stats["sentence_count"] >= 3
    assert stats["british_english"] is True
    assert stats["urdu_script"] is True
    assert p_data["applied_dictionary_count"] == 0
    assert p_data["applied_mode"] is None

    cand_canonicals = {c["canonical"] for c in p_data["dictionary_candidates"]}
    assert {"XoProse", "FastAPI", "SQLite"} <= cand_canonicals
    assert any(s["content"].startswith("Kind regards") and s["already_exists"] is True for s in p_data["snippet_candidates"])

    # Apply dictionary + mode with category alias ("Personal Messages" -> "Personal messages") + WS
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "status_snapshot"

        app_resp = client.post(
            "/api/import/bootstrap-style",
            json={
                "samples_text": samples,
                "target_category": "Personal Messages",
                "apply_dictionary": True,
                "apply_mode": True,
            },
        )
        assert app_resp.status_code == 200
        a_data = app_resp.json()
        assert a_data["applied_dictionary_count"] >= 3
        assert a_data["applied_mode"] is not None
        assert a_data["applied_mode"]["name"] == "Personal messages"
        assert a_data["applied_mode"]["category"] == "Personal messages"

        events = _collect_ws_events(ws, 2)
        entities = {(e["payload"]["entity"], e["payload"]["action"]) for e in events}
        assert ("dictionary", "bootstrapped") in entities
        assert ("modes", "updated") in entities

    # Apply creating a brand-new custom mode with normalized category alias ("AI Prompts" -> "Coding / AI Prompts")
    custom_resp = client.post(
        "/api/import/bootstrap-style",
        json={
            "samples_text": samples,
            "target_category": "AI Prompts",
            "mode_name": "Bootstrapped Engineering",
            "apply_dictionary": False,
            "apply_mode": True,
        },
    )
    assert custom_resp.status_code == 200
    cm = custom_resp.json()["applied_mode"]
    assert cm["name"] == "Bootstrapped Engineering"
    assert cm["category"] == "Coding / AI Prompts"


# ---------------------------------------------------------------------------
# 4. 1-Click Read-Only Wispr Flow Importer
# ---------------------------------------------------------------------------


def test_wispr_importer_real_schema_read_only_preview_apply_and_idempotency(
    client: TestClient,
    tmp_path: Path,
) -> None:
    """Real Wispr Flow schema: strictly read-only, exact counts, Polish rules, max_history, idempotency, WS."""
    wispr_dir = tmp_path / "wispr_real"
    wispr_db, config_path = _create_real_wispr_fixture(wispr_db_dir := wispr_dir, extra_history_rows=4)
    assert wispr_db_dir == wispr_dir

    # Seed one snippet to verify preview duplicate detection against existing XoProse DB
    # ('my sign off' is already seeded by database.init_db)
    db_sha_before = _sha256(wispr_db)
    cfg_sha_before = _sha256(config_path)

    # Make Wispr files read-only on disk to verify zero write/WAL attempts
    os.chmod(wispr_db, stat.S_IREAD)
    os.chmod(config_path, stat.S_IREAD)
    try:
        # 1. Preview with max_history=3 to verify slice consistency between preview and apply
        prev = client.post(
            "/api/import/wispr/preview",
            json={"db_path": str(wispr_db), "max_history": 3},
        )
        assert prev.status_code == 200
        p = prev.json()
        assert p["detected"] is True
        assert p["status"] == "ready"
        assert p["read_only"] is True
        assert p["config_summary"]["config_loaded"] is True
        assert "ur" in p["config_summary"]["languages"]

        cats = p["categories"]
        for cat_name, cat in cats.items():
            assert cat["total_found"] == cat["new_count"] + cat["duplicate_count"], cat_name

        # Dictionary: 4 active non-snippet rows -> 1 intra-batch dup -> 3 unique
        assert cats["dictionary"]["total_found"] == 4
        assert cats["dictionary"]["new_count"] == 3
        assert cats["dictionary"]["duplicate_count"] == 1

        # Snippets: 2 active snippet rows ('standup update', 'my sign off' dup of seeded)
        assert cats["snippets"]["total_found"] == 2
        assert cats["snippets"]["new_count"] == 1
        assert cats["snippets"]["duplicate_count"] == 1

        # Transforms: 1 derived 'Wispr Polish: ...', 1 'Crisp Bullets', 1 'Executive Brief' (deduped across config)
        assert cats["transforms"]["new_count"] == 3

        # Scratchpad: 2 unique active notes + 1 intra-batch dup = 3 found
        assert cats["scratchpad"]["total_found"] == 3
        assert cats["scratchpad"]["new_count"] == 2
        assert cats["scratchpad"]["duplicate_count"] == 1

        # History capped by max_history=3
        assert cats["history"]["total_found"] <= 3

        # Confirm NO WAL/SHM files created and exact SHA-256 unchanged
        assert not (wispr_dir / "flow.sqlite-wal").exists()
        assert not (wispr_dir / "flow.sqlite-shm").exists()
        assert _sha256(wispr_db) == db_sha_before
        assert _sha256(config_path) == cfg_sha_before

        # Attach hotkey coordinator spy to verify reload_coordinator_hotkeys on transform import
        hotkey_mgr = GlobalHotkeyManager(db_path=database.DEFAULT_DB_PATH, load_from_db=True)
        reload_calls: list[int] = []
        orig_reload = hotkey_mgr.reload_from_db
        hotkey_mgr.reload_from_db = lambda: (reload_calls.append(1), orig_reload())[1]  # type: ignore[method-assign]

        class _Coord:
            pipeline_state = "idle"
            hotkey_manager = hotkey_mgr

            def start_dictation(self, pending_transform: str | None = None) -> bool:
                return True

            def stop_dictation(self) -> bool:
                return True

            def cancel_dictation(self) -> None:
                return None

        ws_hub.attach_coordinator(_Coord())

        # 2. Apply all categories with max_history=3 + WS verification
        with client.websocket_connect("/ws") as ws:
            assert ws.receive_json()["type"] == "status_snapshot"

            app_resp = client.post(
                "/api/import/wispr/apply",
                json={"db_path": str(wispr_db), "max_history": 3},
            )
            assert app_resp.status_code == 200
            a = app_resp.json()
            assert a["ok"] is True
            assert a["read_only"] is True
            assert a["imported"]["dictionary"] == cats["dictionary"]["new_count"]
            assert a["imported"]["snippets"] == cats["snippets"]["new_count"]
            assert a["imported"]["transforms"] == cats["transforms"]["new_count"]
            assert a["imported"]["scratchpad"] == cats["scratchpad"]["new_count"]
            assert a["imported"]["history"] == cats["history"]["new_count"]
            assert a["total_imported"] == sum(a["imported"].values())
            assert len(reload_calls) == 1

            # Expect 5 entity data_changed + 1 wispr_import completed event
            ws_events = _collect_ws_events(ws, 6)
            entities = [ev["payload"]["entity"] for ev in ws_events]
            assert set(entities) == {"dictionary", "snippets", "transforms", "scratchpad", "history", "wispr_import"}
            assert ws_events[-1]["payload"]["action"] == "completed"

        # Verify Wispr Polish transform cleared conflicting win+alt+1 hotkey & never set is_default=True
        transforms = client.get("/api/transforms").json()["items"]
        wispr_polish = next(t for t in transforms if t["name"].startswith("Wispr Polish:"))
        assert wispr_polish["hotkey"] == ""
        assert wispr_polish["is_default"] is False
        assert any("hotkey" in w.lower() for w in a["warnings"])

        # Verify Urdu & British English preserved in imported data
        assert client.get("/api/dictionary", params={"q": "پاکستان"}).json()["total"] == 1
        assert client.get("/api/dictionary", params={"scope": "shared", "auto_learned": True}).json()["total"] == 1
        assert client.get("/api/scratchpad", params={"q": "میٹنگ"}).json()["total"] == 1

        # 3. Idempotent second apply -> 0 imported, all skipped
        second = client.post(
            "/api/import/wispr/apply",
            json={"db_path": str(wispr_db), "max_history": 3},
        )
        assert second.status_code == 200
        s = second.json()
        assert s["total_imported"] == 0
        assert s["total_skipped"] > 0

        # Still strictly untouched on disk
        assert not (wispr_dir / "flow.sqlite-wal").exists()
        assert not (wispr_dir / "flow.sqlite-shm").exists()
        assert _sha256(wispr_db) == db_sha_before
        assert _sha256(config_path) == cfg_sha_before
    finally:
        os.chmod(wispr_db, stat.S_IWRITE | stat.S_IREAD)
        os.chmod(config_path, stat.S_IWRITE | stat.S_IREAD)


def test_wispr_importer_generic_schema_selective_apply_and_error_cases(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Generic Wispr schema, selective include_* toggles, malformed config warning, 404/422, and default not_found."""
    # 1. Default missing APPDATA path -> non-error detected=False
    empty_appdata = tmp_path / "empty_appdata"
    empty_appdata.mkdir()
    monkeypatch.setenv("APPDATA", str(empty_appdata))

    missing_default = client.post("/api/import/wispr/preview", json={})
    assert missing_default.status_code == 200
    assert missing_default.json()["detected"] is False
    assert missing_default.json()["status"] == "not_found"
    assert missing_default.json()["read_only"] is True

    # 2. Explicit missing path -> 404
    assert client.post("/api/import/wispr/preview", json={"db_path": str(tmp_path / "nope.sqlite")}).status_code == 404
    assert client.post("/api/import/wispr/apply", json={"wispr_dir": str(tmp_path / "missing_dir")}).status_code == 404

    # 3. Pointing at XoProse's own DB -> 422
    self_db_resp = client.post("/api/import/wispr/preview", json={"db_path": str(database.DEFAULT_DB_PATH)})
    assert self_db_resp.status_code == 422

    # 4. Corrupt SQLite file -> 422
    corrupt_db = tmp_path / "corrupt.sqlite"
    corrupt_db.write_bytes(b"not a sqlite file at all")
    assert client.post("/api/import/wispr/preview", json={"db_path": str(corrupt_db)}).status_code == 422

    # 5. Directory passed as db_path -> 422
    assert client.post("/api/import/wispr/preview", json={"db_path": str(tmp_path)}).status_code == 422

    # 6. Generic schema + malformed local config.json (must warn without failing, and never read APPDATA config.json)
    real_appdata_wispr = empty_appdata / "Wispr Flow"
    real_appdata_wispr.mkdir()
    (real_appdata_wispr / "config.json").write_text(json.dumps({"languages": ["fr"]}), encoding="utf-8")

    gen_dir = tmp_path / "wispr_generic"
    gen_db = _create_generic_wispr_fixture(gen_dir)
    (gen_dir / "config.json").write_text("{invalid json", encoding="utf-8")

    prev = client.post("/api/import/wispr/preview", json={"db_path": str(gen_db)}).json()
    assert prev["detected"] is True
    assert prev["config_summary"]["config_loaded"] is False
    assert len(prev["warnings"]) >= 1
    assert prev["categories"]["dictionary"]["new_count"] == 1
    assert prev["categories"]["snippets"]["new_count"] == 1
    assert prev["categories"]["transforms"]["new_count"] == 1
    assert prev["categories"]["scratchpad"]["new_count"] == 1
    assert prev["categories"]["history"]["new_count"] == 1

    # Selective apply: only dictionary + snippets
    sel = client.post(
        "/api/import/wispr/apply",
        json={
            "db_path": str(gen_db),
            "include_dictionary": True,
            "include_snippets": True,
            "include_transforms": False,
            "include_scratchpad": False,
            "include_history": False,
        },
    )
    assert sel.status_code == 200
    s_data = sel.json()
    assert s_data["imported"] == {
        "dictionary": 1,
        "snippets": 1,
        "transforms": 0,
        "scratchpad": 0,
        "history": 0,
    }
    assert client.get("/api/history").json()["total"] == 0
    assert client.get("/api/scratchpad").json()["total"] == 0


# ---------------------------------------------------------------------------
# 5. Shareable Context Packs
# ---------------------------------------------------------------------------


def test_context_pack_export_roundtrip_overwrite_hotkey_and_auto_apply_sync(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Export filters scope & excludes secrets/history; import supports round-trip, overwrite, hotkeys, and WS."""
    # Seed sensitive settings & history (must NEVER appear in exported context pack)
    client.patch("/api/settings", json={"groq_api_key": "gsk_super_secret", "openai_api_key": "sk_secret"})
    with database.get_connection() as conn:
        conn.execute(
            "INSERT INTO history (raw_text, cleaned_text, word_count) VALUES (?, ?, ?)",
            ("private dictation", "Private dictation.", 2),
        )
        conn.commit()

    client.post("/api/dictionary", json={"spoken_alias": "ex oh prose", "canonical": "XoProse", "scope": "shared"})
    client.post("/api/dictionary", json={"spoken_alias": "personal term", "canonical": "PersonalTerm", "scope": "personal"})
    client.post("/api/snippets", json={"trigger_phrase": "team greeting", "content": "Hello team,", "scope": "shared"})
    client.post(
        "/api/modes",
        json={
            "name": "Engineering Brief",
            "category": "Coding / AI Prompts",
            "app_match": "code,cursor",
            "tone": "technical",
            "system_prompt": "Keep identifiers exact.",
        },
    )
    client.post(
        "/api/transforms",
        json={
            "name": "Action Items",
            "hotkey": "win+alt+5",
            "description": "Extract action items.",
            "system_prompt": "List action items cleanly.",
            "enabled": True,
        },
    )

    # Export shared-only pack
    shared_pack = client.get("/api/context-pack/export", params={"scope": "shared", "name": "Team Pack"})
    assert shared_pack.status_code == 200
    sp = shared_pack.json()
    assert sp["schema_version"] == 1
    assert sp["app"] == "XoProse"
    assert sp["name"] == "Team Pack"
    assert len(sp["dictionary"]) == 1
    assert sp["dictionary"][0]["canonical"] == "XoProse"
    assert len(sp["snippets"]) == 1
    assert sp["snippets"][0]["trigger_phrase"] == "team greeting"

    # Full export never contains secrets or history
    full_pack_resp = client.get("/api/context-pack/export", params={"scope": "all"})
    assert full_pack_resp.status_code == 200
    full_pack = full_pack_resp.json()
    serialized = json.dumps(full_pack)
    assert "gsk_super_secret" not in serialized
    assert "sk_secret" not in serialized
    assert "private dictation" not in serialized
    assert "history" not in full_pack

    # Switch to a clean isolated SQLite DB to test round-trip import
    clean_db = tmp_path / "clean_teammate.db"
    monkeypatch.setattr(database, "DEFAULT_DB_PATH", clean_db)
    database.init_db(clean_db)

    # Empty included pack -> 422
    assert (
        client.post(
            "/api/context-pack/import",
            json={"dictionary": [], "snippets": [], "modes": [], "transforms": []},
        ).status_code
        == 422
    )

    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "status_snapshot"

        imp1 = client.post("/api/context-pack/import", json=full_pack)
        assert imp1.status_code == 200
        i1 = imp1.json()
        assert i1["ok"] is True
        assert i1["imported"]["dictionary"] == 2
        assert i1["imported"]["snippets"] == 1
        assert i1["imported"]["modes"] == 1
        assert i1["imported"]["transforms"] == 1

        ev = ws.receive_json()
        assert ev["type"] == "data_changed"
        assert ev["payload"]["entity"] == "context_pack"
        assert ev["payload"]["action"] == "imported"

    # Idempotent re-import skips all existing items
    imp2 = client.post("/api/context-pack/import", json=full_pack)
    assert imp2.status_code == 200
    i2 = imp2.json()
    assert i2["total_imported"] == 0
    assert i2["total_updated"] == 0
    assert i2["total_skipped"] > 0

    # Set auto_apply_transform="Action Items", then overwrite_existing=True disabling it -> clears setting + WS
    assert client.patch("/api/settings", json={"auto_apply_transform": "Action Items"}).status_code == 200
    assert client.get("/api/settings").json()["auto_apply_transform"] == "Action Items"

    modified_pack = {
        "dictionary": [
            {"spoken_alias": "", "canonical": "InvalidBlankAlias"},  # invalid row -> warning + skip
        ],
        "snippets": [
            {"trigger_phrase": "team greeting", "content": "Hello team — updated!", "scope": "shared"},
        ],
        "modes": [
            {
                "name": "Email",  # default mode: updates prompt/tone without renaming or changing category
                "category": "Other",
                "app_match": "outlook,gmail",
                "tone": "formal",
                "system_prompt": "Updated email prompt.",
                "local_only": True,
                "enabled": True,
            }
        ],
        "transforms": [
            {
                "name": "Action Items",
                "hotkey": "win+alt+5",
                "description": "Disabled by pack",
                "system_prompt": "List action items cleanly.",
                "enabled": False,
            },
            {
                "name": "New Pack Transform A",
                "hotkey": "win+alt+9",
                "system_prompt": "Transform A.",
            },
            {
                "name": "New Pack Transform B",
                "hotkey": "Win + Alt + 9",  # intra-batch conflict with Transform A -> cleared + warning
                "system_prompt": "Transform B.",
            },
        ],
        "overwrite_existing": True,
    }

    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "status_snapshot"

        ov = client.post("/api/context-pack/import", json=modified_pack)
        assert ov.status_code == 200
        ov_data = ov.json()
        assert ov_data["imported"]["transforms"] == 2
        assert ov_data["updated"]["snippets"] == 1
        assert ov_data["updated"]["modes"] == 1
        assert ov_data["updated"]["transforms"] == 1
        assert len(ov_data["warnings"]) >= 2  # invalid dictionary entry + intra-batch hotkey conflict

        events = _collect_ws_events(ws, 3)
        ev_types = {e["type"] for e in events}
        assert {"settings_updated", "daemon_status", "data_changed"} <= ev_types

    # Confirm auto_apply_transform cleared, default Email category preserved, and Transform B hotkey cleared
    assert client.get("/api/settings").json()["auto_apply_transform"] == ""
    email_mode = next(m for m in client.get("/api/modes").json()["items"] if m["name"] == "Email")
    assert email_mode["category"] == "Email"
    assert email_mode["system_prompt"] == "Updated email prompt."

    all_transforms = client.get("/api/transforms").json()["items"]
    t_a = next(t for t in all_transforms if t["name"] == "New Pack Transform A")
    t_b = next(t for t in all_transforms if t["name"] == "New Pack Transform B")
    assert t_a["hotkey"] == "win+alt+9"
    assert t_b["hotkey"] == ""
    assert t_a["is_default"] is False
    assert t_b["is_default"] is False


# ---------------------------------------------------------------------------
# 6. Gate 2 Adversarial Regression Probes (Phase 8 Edge & Concurrency Cases)
# ---------------------------------------------------------------------------


def test_wispr_importer_non_utf8_config_and_string_booleans(
    client: TestClient,
    tmp_path: Path,
) -> None:
    """Non-UTF-8 config.json must warn (not 500), and string booleans in SQLite must not crash."""
    wispr_dir = tmp_path / "wispr_nonutf8"
    wispr_dir.mkdir()
    db_path = wispr_dir / "flow.sqlite"
    conn = sqlite3.connect(str(db_path))
    try:
        conn.executescript(
            """
            CREATE TABLE Dictionary (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                phrase TEXT,
                replacement TEXT,
                isSnippet TEXT,
                manualEntry TEXT
            );
            INSERT INTO Dictionary (phrase, replacement, isSnippet, manualEntry)
            VALUES ('foo', 'Foo', 'false', 'true');
            """
        )
        conn.commit()
    finally:
        conn.close()

    (wispr_dir / "config.json").write_bytes(b"\xff\xfe\x00\x00{broken}")

    prev = client.post("/api/import/wispr/preview", json={"db_path": str(db_path)})
    assert prev.status_code == 200
    data = prev.json()
    assert data["detected"] is True
    assert data["config_summary"]["config_loaded"] is False
    assert len(data["warnings"]) >= 1
    assert data["categories"]["dictionary"]["new_count"] == 1


def test_wispr_importer_wal_mode_read_only_dir_without_shm(
    client: TestClient,
    tmp_path: Path,
) -> None:
    """WAL-mode Wispr DB without -shm in a read-only directory must preview read-only without creating -shm or failing 422."""
    import subprocess

    src_dir = tmp_path / "wal_src"
    src_dir.mkdir()
    src_db = src_dir / "flow.sqlite"

    c1 = sqlite3.connect(str(src_db))
    c2 = None
    try:
        c1.execute("PRAGMA journal_mode=WAL;")
        c1.execute("PRAGMA wal_autocheckpoint=0;")
        c1.execute(
            "CREATE TABLE Dictionary (id INTEGER PRIMARY KEY, phrase TEXT, replacement TEXT, isSnippet INTEGER DEFAULT 0, isDeleted INTEGER DEFAULT 0);"
        )
        c1.execute("INSERT INTO Dictionary (phrase, replacement) VALUES ('base term', 'Base Term');")
        c1.commit()

        c2 = sqlite3.connect(str(src_db))
        c2.execute("SELECT COUNT(*) FROM Dictionary").fetchone()
        c1.execute("INSERT INTO Dictionary (phrase, replacement) VALUES ('wal term', 'WAL Term');")
        c1.commit()

        ro_dir = tmp_path / "wal_ro_dir"
        ro_dir.mkdir()
        (ro_dir / "flow.sqlite").write_bytes(src_db.read_bytes())
        wal_src = src_dir / "flow.sqlite-wal"
        if wal_src.exists():
            (ro_dir / "flow.sqlite-wal").write_bytes(wal_src.read_bytes())
    finally:
        if c2 is not None:
            c2.close()
        c1.close()

    ro_db = ro_dir / "flow.sqlite"
    os.chmod(ro_db, stat.S_IREAD)
    if (ro_dir / "flow.sqlite-wal").exists():
        os.chmod(ro_dir / "flow.sqlite-wal", stat.S_IREAD)

    if os.name == "nt":
        subprocess.run(
            ["icacls", str(ro_dir), "/deny", f"{os.environ['USERNAME']}:(WD,AD)"],
            capture_output=True,
            check=False,
        )
    else:
        os.chmod(ro_dir, stat.S_IREAD | stat.S_IEXEC)

    try:
        prev = client.post("/api/import/wispr/preview", json={"db_path": str(ro_db)})
        assert prev.status_code == 200
        data = prev.json()
        assert data["detected"] is True
        assert data["categories"]["dictionary"]["new_count"] == 2
        assert not (ro_dir / "flow.sqlite-shm").exists()
    finally:
        if os.name == "nt":
            subprocess.run(
                ["icacls", str(ro_dir), "/remove:d", os.environ["USERNAME"]],
                capture_output=True,
                check=False,
            )
        else:
            os.chmod(ro_dir, stat.S_IRWXU)
        os.chmod(ro_db, stat.S_IWRITE | stat.S_IREAD)
        if (ro_dir / "flow.sqlite-wal").exists():
            os.chmod(ro_dir / "flow.sqlite-wal", stat.S_IWRITE | stat.S_IREAD)


def test_wispr_importer_distinct_polish_instructions_sharing_prefix_do_not_collide(
    client: TestClient,
    tmp_path: Path,
) -> None:
    """Two distinct Polish instructions with the same first 36 chars must not falsely collide and drop one."""
    wispr_dir = tmp_path / "wispr_polish_prefix"
    wispr_dir.mkdir()
    db_path = wispr_dir / "flow.sqlite"
    conn = sqlite3.connect(str(db_path))
    try:
        conn.executescript(
            """
            CREATE TABLE Polish (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                promptName TEXT,
                instruction TEXT,
                shortcutKey TEXT DEFAULT '',
                polishUndone INTEGER DEFAULT 0,
                isDeleted INTEGER DEFAULT 0
            );
            INSERT INTO Polish (promptName, instruction)
            VALUES
                ('Polish', 'Rewrite this email to be very formal and polite for executive leadership.'),
                ('Polish', 'Rewrite this email to be very formal and concise for engineering leads.');
            """
        )
        conn.commit()
    finally:
        conn.close()

    prev = client.post("/api/import/wispr/preview", json={"db_path": str(db_path)})
    assert prev.status_code == 200
    t_cat = prev.json()["categories"]["transforms"]
    assert t_cat["total_found"] == 2
    assert t_cat["new_count"] == 2
    assert t_cat["duplicate_count"] == 0


def test_bulk_dictionary_json_null_items_and_bare_url_edge_cases(client: TestClient) -> None:
    """JSON wrapper with null 'items' must not create 'items -> items', and bare URLs in Smart Paste must not split on scheme ':'."""
    null_resp = client.post(
        "/api/dictionary/bulk",
        json={"raw_text": json.dumps({"items": None}), "format": "json"},
    )
    assert null_resp.status_code == 422

    url_resp = client.post(
        "/api/dictionary/bulk",
        json={"raw_text": "https://xoprose.local:8765/docs", "format": "auto", "dry_run": True},
    )
    assert url_resp.status_code == 200
    preview = url_resp.json()["preview_items"]
    assert len(preview) == 1
    assert preview[0]["spoken_alias"] == "https://xoprose.local:8765/docs"
    assert preview[0]["canonical"] == "https://xoprose.local:8765/docs"


def test_bootstrap_style_urdu_punctuation_not_included_in_dictionary_candidates(client: TestClient) -> None:
    """Urdu sentence punctuation (۔, ،, ؟) must not be attached to extracted dictionary candidates."""
    samples = ("پاکستان اور اردو بات۔\n") * 3
    resp = client.post("/api/import/bootstrap-style", json={"samples_text": samples})
    assert resp.status_code == 200
    canonicals = {c["canonical"] for c in resp.json()["dictionary_candidates"]}
    assert "بات۔" not in canonicals
    assert "بات" in canonicals


def test_context_pack_overwrite_hotkey_swap_preserves_both_hotkeys(client: TestClient) -> None:
    """Overwriting two existing transforms that swap hotkeys must preserve both swapped hotkeys."""
    r1 = client.post("/api/transforms", json={"name": "Alpha", "hotkey": "win+alt+5", "system_prompt": "Alpha"})
    r2 = client.post("/api/transforms", json={"name": "Beta", "hotkey": "win+alt+6", "system_prompt": "Beta"})
    assert r1.status_code == 201
    assert r2.status_code == 201

    swap_pack = {
        "transforms": [
            {"name": "Alpha", "hotkey": "win+alt+6", "system_prompt": "Alpha"},
            {"name": "Beta", "hotkey": "win+alt+5", "system_prompt": "Beta"},
        ],
        "overwrite_existing": True,
    }
    imp = client.post("/api/context-pack/import", json=swap_pack)
    assert imp.status_code == 200
    assert imp.json()["warnings"] == []

    hotkeys_by_name = {t["name"]: t["hotkey"] for t in client.get("/api/transforms").json()["items"]}
    assert hotkeys_by_name["Alpha"] == "win+alt+6"
    assert hotkeys_by_name["Beta"] == "win+alt+5"


def test_scratchpad_transform_persist_respects_concurrent_delete(client: TestClient) -> None:
    """If a scratchpad note is deleted while transform(persist=True) is in flight, return 404 instead of 200 persisted=True."""
    import concurrent.futures
    import threading

    engine = CleanupEngine(db_path=database.DEFAULT_DB_PATH)
    orig_preview = engine.preview
    entered = threading.Event()
    release = threading.Event()

    def _slow_preview(*args: Any, **kwargs: Any) -> Any:
        entered.set()
        release.wait(timeout=2.0)
        return orig_preview(*args, **kwargs)

    engine.preview = _slow_preview  # type: ignore[method-assign]
    app.state.cleanup_engine = engine

    note = client.post("/api/scratchpad", json={"title": "Race Note", "content": "um hello world"}).json()
    nid = note["id"]

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        fut = pool.submit(
            lambda: client.post(
                f"/api/scratchpad/{nid}/transform",
                json={"transform_name": "Polish", "persist": True},
            )
        )
        assert entered.wait(timeout=2.0)
        del_resp = client.delete(f"/api/scratchpad/{nid}")
        assert del_resp.status_code == 200
        release.set()
        trans_resp = fut.result(timeout=5.0)

    assert trans_resp.status_code == 404
    assert client.get("/api/scratchpad").json()["total"] == 0
