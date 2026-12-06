"""SQLite database foundation and default seeding for XoProse."""

from __future__ import annotations

import json
import logging
import sqlite3
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

APP_NAME = "XoProse"
APP_VERSION = "0.1.0"
_PRODUCTION_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "xoprose.db"
DEFAULT_DB_PATH = _PRODUCTION_DB_PATH
LEGACY_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "xoflow.db"

DEFAULT_SETTINGS: dict[str, Any] = {
    "app_name": APP_NAME,
    "hotkey": "ctrl+win",
    "hotkey_mode": "push_to_talk",
    "languages": ["en-GB", "ur"],
    "engine": "hybrid",
    "cleanup_engine": "hybrid",
    "local_whisper_model": "base",
    "microphone_device": "auto",
    "theme": "light",
    "ui_zoom": 100,
    "history_retention_days": 0,
    "groq_api_key": "",
    "grok_api_key": "",
    "gemini_api_key": "",
    "openai_api_key": "",
    "privacy_blocklist": [
        "1password",
        "bitwarden",
        "keepass",
        "incognito",
        "inprivate",
        "private browsing",
    ],
    "launch_at_login": False,
    "show_flow_bar": True,
    "notification_sounds": True,
    "sound_preset": "crisp_glass",
    "sound_volume": 0.7,
    "mute_audio_while_dictating": True,
    "context_awareness": True,
    "local_only_mode": False,
    "filler_removal": True,
    "self_correction_cleanup": True,
    "smart_layout": True,
    "select_and_speak": True,
    "quiet_room_boost": True,
    "restore_clipboard": True,
    "auto_apply_transform": "",
    "learn_from_edits": True,
    "last_digest_dismissed_week": "",
}

DEFAULT_MODES: list[dict[str, Any]] = [
    {
        "name": "Personal messages",
        "category": "Personal messages",
        "app_match": "whatsapp,telegram,signal,messages,discord",
        "tone": "very_casual",
        "system_prompt": (
            "Format as a warm, natural personal message. Keep it concise, remove filler words, "
            "and preserve British English spelling or Urdu script naturally as spoken."
        ),
        "local_only": 0,
        "enabled": 1,
    },
    {
        "name": "Work messages",
        "category": "Work messages",
        "app_match": "slack,teams,ms-teams,zoom",
        "tone": "casual",
        "system_prompt": (
            "Format as a clear, collegial workplace message. Remove filler words, resolve "
            "self-corrections, and use British English spelling when dictating in English."
        ),
        "local_only": 0,
        "enabled": 1,
    },
    {
        "name": "Email",
        "category": "Email",
        "app_match": "outlook,thunderbird,mail,gmail",
        "tone": "formal",
        "system_prompt": (
            "Format as a well-structured professional email with clean paragraphs, polite British "
            "English spelling and punctuation, and zero filler words."
        ),
        "local_only": 0,
        "enabled": 1,
    },
    {
        "name": "Coding / AI Prompts",
        "category": "Coding / AI Prompts",
        "app_match": "code,cursor,antigravity,windsurf,windowsterminal,powershell,wt,claude,chatgpt",
        "tone": "technical",
        "system_prompt": (
            "Format for technical coding or AI prompting. Preserve exact code identifiers, wrap "
            "file paths, symbols, and commands in backticks where appropriate, and keep instructions crisp."
        ),
        "local_only": 0,
        "enabled": 1,
    },
    {
        "name": "Other",
        "category": "Other",
        "app_match": "*",
        "tone": "casual",
        "system_prompt": (
            "Clean up filler words, stutters, and mid-sentence self-corrections while keeping the "
            "speaker's original meaning and British English or Urdu phrasing intact."
        ),
        "local_only": 0,
        "enabled": 1,
    },
]

DEFAULT_MODE_NAMES: frozenset[str] = frozenset(m["name"] for m in DEFAULT_MODES)

DEFAULT_TRANSFORMS: list[dict[str, Any]] = [
    {
        "name": "Polish",
        "hotkey": "win+alt+1",
        "description": "Tighten clarity, grammar, and flow while preserving your voice and British English or Urdu.",
        "system_prompt": (
            "Polish the text for clarity, natural flow, and clean punctuation. Preserve the original "
            "intent, tone, British English spelling (if English), or Urdu script (if Urdu). Do not add "
            "new facts or preamble; return only the polished text."
        ),
        "is_default": 1,
        "enabled": 1,
    },
    {
        "name": "Prompt Engineer",
        "hotkey": "win+alt+2",
        "description": "Turn rough spoken instructions into a structured, high-signal prompt for AI assistants.",
        "system_prompt": (
            "Rewrite the speaker's rough dictation into a clear, well-structured prompt for an AI "
            "coding or reasoning assistant. Organise into concise sections (Goal, Context, Constraints, "
            "Expected Output) only where helpful. Preserve exact technical terms and British English."
        ),
        "is_default": 1,
        "enabled": 1,
    },
]

DEFAULT_SNIPPETS: list[dict[str, str]] = [
    {
        "trigger_phrase": "my sign off",
        "content": "Kind regards,\n",
        "scope": "personal",
    },
    {
        "trigger_phrase": "meeting follow up",
        "content": "Thanks for your time today. Here are the key takeaways and next steps:\n- ",
        "scope": "personal",
    },
    {
        "trigger_phrase": "code review prompt",
        "content": (
            "Please review the following code for bugs, edge cases, performance issues, "
            "and maintainability. Suggest concise, actionable fixes:"
        ),
        "scope": "personal",
    },
]

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    raw_text TEXT NOT NULL,
    cleaned_text TEXT NOT NULL,
    app_name TEXT NOT NULL DEFAULT '',
    window_title TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT 'Other',
    mode_name TEXT NOT NULL DEFAULT '',
    transform_used TEXT NOT NULL DEFAULT '',
    intent TEXT NOT NULL DEFAULT 'dictate',
    engine TEXT NOT NULL DEFAULT 'local',
    language TEXT NOT NULL DEFAULT 'en-GB',
    word_count INTEGER NOT NULL DEFAULT 0,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    source_device TEXT NOT NULL DEFAULT 'desktop',
    fixes_count INTEGER NOT NULL DEFAULT 0,
    dict_fixes_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_history_created_at ON history(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_history_category ON history(category);
CREATE INDEX IF NOT EXISTS idx_history_app_name ON history(app_name);
CREATE INDEX IF NOT EXISTS idx_history_source_device ON history(source_device);

CREATE TABLE IF NOT EXISTS dictionary (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    spoken_alias TEXT NOT NULL,
    canonical TEXT NOT NULL,
    scope TEXT NOT NULL DEFAULT 'personal',
    auto_learned INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(spoken_alias, canonical, scope)
);

CREATE INDEX IF NOT EXISTS idx_dictionary_scope ON dictionary(scope);
CREATE INDEX IF NOT EXISTS idx_dictionary_spoken_alias ON dictionary(spoken_alias COLLATE NOCASE);

CREATE TABLE IF NOT EXISTS snippets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trigger_phrase TEXT NOT NULL UNIQUE,
    content TEXT NOT NULL,
    scope TEXT NOT NULL DEFAULT 'personal',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_snippets_trigger_phrase ON snippets(trigger_phrase COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_snippets_scope ON snippets(scope);

CREATE TABLE IF NOT EXISTS modes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    category TEXT NOT NULL,
    app_match TEXT NOT NULL DEFAULT '',
    tone TEXT NOT NULL DEFAULT 'casual',
    system_prompt TEXT NOT NULL DEFAULT '',
    local_only INTEGER NOT NULL DEFAULT 0,
    enabled INTEGER NOT NULL DEFAULT 1
);

CREATE INDEX IF NOT EXISTS idx_modes_category ON modes(category);
CREATE INDEX IF NOT EXISTS idx_modes_enabled ON modes(enabled);

CREATE TABLE IF NOT EXISTS transforms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    hotkey TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    system_prompt TEXT NOT NULL,
    is_default INTEGER NOT NULL DEFAULT 0,
    enabled INTEGER NOT NULL DEFAULT 1
);

CREATE INDEX IF NOT EXISTS idx_transforms_hotkey ON transforms(hotkey);
CREATE INDEX IF NOT EXISTS idx_transforms_enabled ON transforms(enabled);

CREATE TABLE IF NOT EXISTS scratchpad (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL DEFAULT '',
    pinned INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_scratchpad_pinned_updated ON scratchpad(pinned DESC, updated_at DESC);

CREATE TABLE IF NOT EXISTS correction_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    history_id INTEGER,
    heard_form TEXT NOT NULL,
    corrected_form TEXT NOT NULL,
    app_name TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT 'Other',
    language TEXT NOT NULL DEFAULT 'en-GB',
    source TEXT NOT NULL DEFAULT 'auto_watch',
    similarity REAL NOT NULL DEFAULT 0.0,
    occurrences INTEGER NOT NULL DEFAULT 1,
    promoted_to_dict INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    last_seen_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(heard_form, corrected_form, category, language)
);

CREATE INDEX IF NOT EXISTS idx_correction_events_occurrences ON correction_events(occurrences DESC, last_seen_at DESC);
CREATE INDEX IF NOT EXISTS idx_correction_events_promoted ON correction_events(promoted_to_dict);

CREATE TABLE IF NOT EXISTS coaching_phrase_status (
    phrase_key TEXT PRIMARY KEY,
    spoken_phrase TEXT NOT NULL,
    recommended_phrase TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'mastered', 'ignored')),
    pinned INTEGER NOT NULL DEFAULT 0,
    promoted_to_dict INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_coaching_phrase_status_status ON coaching_phrase_status(status, pinned DESC);
"""


def resolve_db_path(db_path: Path | str | None = None) -> Path:
    """Resolve and ensure parent directory exists for the SQLite database path."""
    path = Path(db_path) if db_path is not None else DEFAULT_DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def get_connection(db_path: Path | str | None = None) -> sqlite3.Connection:
    """Open a SQLite connection configured with Row factory, WAL mode, and foreign keys."""
    path = resolve_db_path(db_path)
    conn = sqlite3.connect(str(path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def _migrate_legacy_db_if_needed(target_path: Path) -> bool:
    """Safely snapshot legacy `xoflow.db` (+ live WAL frames) into `xoprose.db` on first upgrade."""
    if target_path.resolve() != _PRODUCTION_DB_PATH.resolve():
        return False
    if target_path.exists() or not LEGACY_DB_PATH.is_file():
        return False
    try:
        src = sqlite3.connect(str(LEGACY_DB_PATH), timeout=10.0)
        dst = sqlite3.connect(str(target_path), timeout=10.0)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        logger.info("Migrated legacy database %s -> %s", LEGACY_DB_PATH, target_path)
        return True
    except sqlite3.Error as exc:
        logger.warning("Could not auto-migrate legacy %s: %s", LEGACY_DB_PATH, exc)
        return False


def init_db(db_path: Path | str | None = None) -> Path:
    """Create all XoProse tables, indexes, and idempotent default seed data."""
    path = resolve_db_path(db_path)
    migrated_from_legacy = _migrate_legacy_db_if_needed(path)
    with get_connection(path) as conn:
        conn.executescript(SCHEMA_SQL)

        for key, value in DEFAULT_SETTINGS.items():
            conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                (key, json.dumps(value)),
            )

        if migrated_from_legacy:
            conn.execute(
                """
                UPDATE settings
                SET value = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE key = 'app_name' AND value = ?
                """,
                (json.dumps(APP_NAME), json.dumps("XoFlow")),
            )
            for alias in ("xo prose", "xoprose", "zo prose", "zoprose", "exo prose", "exoprose"):
                conn.execute(
                    """
                    INSERT OR IGNORE INTO dictionary (spoken_alias, canonical, scope, auto_learned)
                    VALUES (?, ?, 'personal', 0)
                    """,
                    (alias, APP_NAME),
                )

        for mode in DEFAULT_MODES:
            conn.execute(
                """
                INSERT OR IGNORE INTO modes (
                    name, category, app_match, tone, system_prompt, local_only, enabled
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    mode["name"],
                    mode["category"],
                    mode["app_match"],
                    mode["tone"],
                    mode["system_prompt"],
                    mode["local_only"],
                    mode["enabled"],
                ),
            )

        for transform in DEFAULT_TRANSFORMS:
            conn.execute(
                """
                INSERT OR IGNORE INTO transforms (
                    name, hotkey, description, system_prompt, is_default, enabled
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    transform["name"],
                    transform["hotkey"],
                    transform["description"],
                    transform["system_prompt"],
                    transform["is_default"],
                    transform["enabled"],
                ),
            )

        for snippet in DEFAULT_SNIPPETS:
            conn.execute(
                """
                INSERT OR IGNORE INTO snippets (trigger_phrase, content, scope)
                VALUES (?, ?, ?)
                """,
                (snippet["trigger_phrase"], snippet["content"], snippet["scope"]),
            )

        conn.commit()
    return path


def get_setting(key: str, default: Any = None, db_path: Path | str | None = None) -> Any:
    """Retrieve a single JSON-decoded setting by key."""
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    if row is None:
        return default
    return json.loads(row["value"])


def set_setting(key: str, value: Any, db_path: Path | str | None = None) -> None:
    """Upsert a single JSON-encoded setting."""
    with get_connection(db_path) as conn:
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
        conn.commit()


def get_all_settings(db_path: Path | str | None = None) -> dict[str, Any]:
    """Return all settings as a Python dictionary."""
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT key, value FROM settings ORDER BY key").fetchall()
    return {row["key"]: json.loads(row["value"]) for row in rows}


def get_db_summary(db_path: Path | str | None = None) -> dict[str, Any]:
    """Return database connectivity status, table counts, and key settings summary."""
    path = resolve_db_path(db_path)
    tables = (
        "settings",
        "history",
        "dictionary",
        "snippets",
        "modes",
        "transforms",
        "scratchpad",
        "correction_events",
    )
    with get_connection(path) as conn:
        counts = {
            table: conn.execute(f"SELECT COUNT(*) AS c FROM {table}").fetchone()["c"]
            for table in tables
        }
        settings = {
            row["key"]: json.loads(row["value"])
            for row in conn.execute("SELECT key, value FROM settings").fetchall()
        }

    return {
        "status": "ok",
        "path": str(path),
        "tables": counts,
        "settings_summary": {
            "app_name": settings.get("app_name", APP_NAME),
            "hotkey": settings.get("hotkey"),
            "hotkey_mode": settings.get("hotkey_mode"),
            "languages": settings.get("languages", []),
            "engine": settings.get("engine"),
            "local_whisper_model": settings.get("local_whisper_model"),
            "theme": settings.get("theme"),
            "show_flow_bar": settings.get("show_flow_bar"),
            "mute_audio_while_dictating": settings.get("mute_audio_while_dictating"),
            "privacy_blocklist_count": len(settings.get("privacy_blocklist", [])),
        },
    }
