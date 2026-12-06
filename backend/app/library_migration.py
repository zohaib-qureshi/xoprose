"""Phase 8 Library & Migration helpers: Bulk Import, Bootstrap-My-Style, Read-Only Wispr Importer, and Context Packs."""

from __future__ import annotations

import contextlib
import csv
from collections import Counter
from collections.abc import Iterator
from datetime import datetime, timezone
import hashlib
import io
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import tempfile
from typing import Any
from urllib.parse import quote

from fastapi import HTTPException, status
from pydantic import ValidationError

from app import context_engine, database, hotkeys
from app.cleanup import US_TO_UK_MAP
from app.schemas import (
    BootstrapStyleRequest,
    ContextPackDictionaryEntry,
    ContextPackImportRequest,
    ContextPackModeEntry,
    ContextPackSnippetEntry,
    ContextPackTransformEntry,
    DictionaryBulkImportRequest,
    SnippetBulkImportRequest,
    WisprImportApplyRequest,
    WisprImportPreviewRequest,
)
from app.ws_hub import utc_now_iso

logger = logging.getLogger(__name__)

DETERMINISTIC_FALLBACK_TS = "1970-01-01T00:00:00.000Z"

_VALID_SCOPES = frozenset({"personal", "shared"})

_DICT_CSV_HEADER_ALIASES = {
    "spoken_alias",
    "alias",
    "spoken",
    "phrase",
    "term",
    "word",
    "canonical",
    "replacement",
    "target",
    "corrected",
}
_SNIPPET_CSV_HEADER_ALIASES = {
    "trigger_phrase",
    "trigger",
    "phrase",
    "shortcut",
    "name",
    "content",
    "expansion",
    "replacement",
    "text",
    "body",
}

_CATEGORY_CANONICAL_MAP: dict[str, str] = {
    "personal messages": "Personal messages",
    "personal": "Personal messages",
    "work messages": "Work messages",
    "work": "Work messages",
    "email": "Email",
    "emails": "Email",
    "mail": "Email",
    "coding / ai prompts": "Coding / AI Prompts",
    "coding/ai prompts": "Coding / AI Prompts",
    "ai prompts": "Coding / AI Prompts",
    "coding": "Coding / AI Prompts",
    "other": "Other",
    "auto cleanup": "Auto cleanup",
    "documents": "Documents",
}

_UK_SPELLING_SET: frozenset[str] = frozenset(US_TO_UK_MAP.values()) | frozenset(
    {"whilst", "amongst", "cheque", "programme", "programmes", "centre", "centres"}
)
_US_SPELLING_SET: frozenset[str] = frozenset(US_TO_UK_MAP.keys())

_ACRONYM_STOPWORDS: frozenset[str] = frozenset(
    {
        "I",
        "A",
        "AM",
        "PM",
        "UK",
        "US",
        "OK",
        "THE",
        "AND",
        "FOR",
        "BUT",
        "NOT",
        "ALL",
        "YES",
        "NO",
        "OR",
        "TO",
        "IN",
        "ON",
        "AT",
        "IT",
        "IS",
        "BE",
        "AS",
        "BY",
        "OF",
        "WE",
        "HE",
        "SHE",
        "MY",
        "SO",
        "IF",
        "DO",
        "GO",
        "UP",
        "HI",
    }
)

_PROPER_NOUN_STOPWORDS: frozenset[str] = frozenset(
    {
        "The",
        "This",
        "That",
        "These",
        "Those",
        "There",
        "Here",
        "When",
        "Where",
        "What",
        "Which",
        "Who",
        "Why",
        "How",
        "Please",
        "Thanks",
        "Thank",
        "Kind",
        "Best",
        "Warm",
        "Regards",
        "Cheers",
        "Sincerely",
        "Dear",
        "Hello",
        "Hi",
        "Hey",
        "Monday",
        "Tuesday",
        "Wednesday",
        "Thursday",
        "Friday",
        "Saturday",
        "Sunday",
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
        "Today",
        "Tomorrow",
        "Yesterday",
        "Also",
        "However",
        "Therefore",
        "Meanwhile",
        "Because",
        "Although",
        "Could",
        "Would",
        "Should",
        "Will",
        "Can",
        "Let",
        "Just",
        "Make",
        "Need",
        "Want",
        "Have",
        "Has",
        "Had",
        "Note",
        "Goal",
    }
)


def _normalize_category_label(raw: str) -> str:
    cleaned = (raw or "").strip()
    if not cleaned:
        return "Other"
    return _CATEGORY_CANONICAL_MAP.get(cleaned.lower(), cleaned)


def _normalize_app_match(raw: str) -> str:
    return ",".join(tok.strip() for tok in (raw or "").split(",") if tok.strip())


def _normalize_hotkey_in_conn(
    conn: sqlite3.Connection,
    raw_hotkey: str,
    *,
    exclude_id: int | None = None,
    ignore_ids: set[int] | None = None,
    claimed_hotkeys: set[str] | None = None,
) -> tuple[str, str | None]:
    """Validate & canonicalize a transform hotkey; return (canonical_or_empty, warning_or_none)."""
    trimmed = (raw_hotkey or "").strip()
    if not trimmed:
        return "", None

    try:
        parsed = hotkeys.parse_hotkey(trimmed)
    except ValueError as exc:
        return "", f"Cleared invalid hotkey '{trimmed}': {exc}"

    if not parsed.modifiers or parsed.trigger_vk is None:
        return "", f"Cleared hotkey '{trimmed}': must include modifier + trigger key."

    canonical = parsed.canonical
    canon_low = canonical.lower()

    row = conn.execute("SELECT value FROM settings WHERE key = 'hotkey'").fetchone()
    raw_primary = json.loads(row["value"]) if row is not None else database.DEFAULT_SETTINGS["hotkey"]
    try:
        primary_canon = hotkeys.parse_hotkey(str(raw_primary or "ctrl+win")).canonical.lower()
    except ValueError:
        primary_canon = "ctrl+win"

    if canon_low == primary_canon:
        return "", f"Cleared hotkey '{canonical}': conflicts with primary dictation hotkey."

    if claimed_hotkeys is not None and canon_low in claimed_hotkeys:
        return "", f"Cleared duplicate hotkey '{canonical}' already claimed in this batch."

    excluded = set(ignore_ids or set())
    if exclude_id is not None:
        excluded.add(exclude_id)

    rows = conn.execute(
        "SELECT id, name FROM transforms WHERE LOWER(hotkey) = LOWER(?)",
        (canonical,),
    ).fetchall()
    dup = next((r for r in rows if int(r["id"]) not in excluded), None)

    if dup is not None:
        return "", f"Cleared hotkey '{canonical}': already assigned to '{dup['name']}'."

    if claimed_hotkeys is not None:
        claimed_hotkeys.add(canon_low)
    return canonical, None


# ---------------------------------------------------------------------------
# Smart Paste / CSV / JSON Bulk Importers
# ---------------------------------------------------------------------------


_BARE_URL_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://\S+$")


def _split_first_delim(line: str, delimiters: tuple[str, ...]) -> tuple[str, str] | None:
    is_bare_url = bool(_BARE_URL_RE.match(line.strip()))
    for delim in delimiters:
        if delim == ":" and is_bare_url:
            continue
        if delim in line:
            left, right = line.split(delim, 1)
            return left.strip(), right.strip()
    return None


def _looks_like_dict_csv_header(row: list[str]) -> bool:
    if not row:
        return False
    norm = [c.strip().lower().replace(" ", "_") for c in row if c.strip()]
    if len(norm) >= 2 and norm[0] in {"spoken_alias", "alias", "spoken", "phrase", "term", "word"} and norm[1] in {
        "canonical",
        "replacement",
        "target",
        "corrected",
        "word",
    }:
        return True
    if len(norm) == 1 and norm[0] in {"term", "word", "spoken_alias", "canonical", "phrase"}:
        return True
    return False


def _looks_like_snippet_csv_header(row: list[str]) -> bool:
    if len(row) < 2:
        return False
    norm = [c.strip().lower().replace(" ", "_") for c in row]
    return norm[0] in {"trigger_phrase", "trigger", "phrase", "shortcut", "name"} and norm[1] in {
        "content",
        "expansion",
        "replacement",
        "text",
        "body",
    }


def _extract_raw_dictionary_candidates(
    raw_text: str,
    fmt: str,
    default_scope: str,
    default_auto_learned: bool,
) -> tuple[list[dict[str, Any]], int, list[str]]:
    """Parse dictionary entries from raw_text (JSON, CSV, or Smart Paste lines)."""
    stripped = raw_text.strip()
    if not stripped:
        return [], 0, []

    warnings: list[str] = []
    skipped_invalid = 0
    parsed: list[dict[str, Any]] = []

    use_json = fmt == "json" or (fmt == "auto" and stripped[0] in ("[", "{"))
    if use_json:
        try:
            data = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Invalid JSON payload: {exc.msg}",
            ) from exc

        if not isinstance(data, (list, dict)):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="JSON input must be an array or object.",
            )

        raw_entries: list[Any]
        if isinstance(data, list):
            raw_entries = data
        else:
            nested = None
            for key in ("dictionary", "items"):
                if key in data:
                    if not isinstance(data[key], list):
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail=f"JSON field '{key}' must be an array.",
                        )
                    nested = data[key]
                    break
            if nested is not None:
                raw_entries = nested
            elif any(not isinstance(v, str) for v in data.values()):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="JSON object must map aliases to canonical strings or contain a 'dictionary'/'items' list.",
                )
            else:
                raw_entries = [{"spoken_alias": k, "canonical": v} for k, v in data.items()]

        for idx, entry in enumerate(raw_entries, start=1):
            if isinstance(entry, str):
                term = entry.strip()
                if not term or len(term) > 200:
                    skipped_invalid += 1
                    warnings.append(f"JSON item #{idx}: term must be 1..200 chars.")
                    continue
                parsed.append(
                    {
                        "spoken_alias": term,
                        "canonical": term,
                        "scope": default_scope,
                        "auto_learned": default_auto_learned,
                    }
                )
            elif isinstance(entry, dict):
                alias = ""
                for k in ("spoken_alias", "alias", "spoken", "phrase", "word", "term"):
                    val = entry.get(k)
                    if val is not None and str(val).strip():
                        alias = str(val).strip()
                        break
                canonical = ""
                for k in ("canonical", "replacement", "target", "corrected", "phrase", "word"):
                    val = entry.get(k)
                    if val is not None and str(val).strip():
                        canonical = str(val).strip()
                        break
                if not canonical and alias:
                    canonical = alias
                scope_raw = str(entry.get("scope") or default_scope).strip().lower()
                if not alias or not canonical or len(alias) > 200 or len(canonical) > 200:
                    skipped_invalid += 1
                    warnings.append(f"JSON item #{idx}: spoken_alias and canonical must be 1..200 chars.")
                    continue
                if scope_raw not in _VALID_SCOPES:
                    skipped_invalid += 1
                    warnings.append(f"JSON item #{idx}: invalid scope '{scope_raw}'.")
                    continue
                auto_val = entry.get("auto_learned")
                parsed.append(
                    {
                        "spoken_alias": alias,
                        "canonical": canonical,
                        "scope": scope_raw,
                        "auto_learned": bool(auto_val) if auto_val is not None else default_auto_learned,
                    }
                )
            else:
                skipped_invalid += 1
                warnings.append(f"JSON item #{idx}: unsupported entry type.")
        return parsed, skipped_invalid, warnings

    # Check CSV mode
    first_non_comment = ""
    for ln in stripped.splitlines():
        cand = ln.strip()
        if cand and not cand.startswith("#"):
            first_non_comment = cand
            break

    header_cells: list[str] = []
    if first_non_comment:
        try:
            header_cells = next(csv.reader(io.StringIO(first_non_comment)))
        except csv.Error:
            header_cells = []

    use_csv = fmt == "csv" or (fmt == "auto" and _looks_like_dict_csv_header(header_cells))
    if use_csv:
        reader = csv.reader(io.StringIO(stripped))
        seen_header = False
        for row_idx, row in enumerate(reader, start=1):
            if not row or all(not c.strip() for c in row):
                continue
            if row[0].lstrip().startswith("#"):
                continue
            if not seen_header:
                seen_header = True
                if _looks_like_dict_csv_header(row):
                    continue

            cells = [c.strip() for c in row]
            if len(cells) == 1:
                alias = canonical = cells[0]
                scope_raw = default_scope
            elif len(cells) == 2:
                alias, canonical = cells[0], cells[1]
                scope_raw = default_scope
            else:
                alias, canonical = cells[0], cells[1]
                scope_raw = (cells[2] or default_scope).lower()

            if not canonical and alias:
                canonical = alias
            if not alias or not canonical or len(alias) > 200 or len(canonical) > 200:
                skipped_invalid += 1
                warnings.append(f"CSV row #{row_idx}: spoken_alias and canonical must be 1..200 chars.")
                continue
            if scope_raw not in _VALID_SCOPES:
                skipped_invalid += 1
                warnings.append(f"CSV row #{row_idx}: invalid scope '{scope_raw}'.")
                continue

            parsed.append(
                {
                    "spoken_alias": alias,
                    "canonical": canonical,
                    "scope": scope_raw,
                    "auto_learned": default_auto_learned,
                }
            )
        return parsed, skipped_invalid, warnings

    # Smart Paste lines fallback
    delimiters = ("->", "=>", "→", "\t", "|", ":")
    for line_no, raw_line in enumerate(stripped.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        scope_raw = default_scope
        split_res = _split_first_delim(line, delimiters)
        if split_res is not None:
            alias, canonical = split_res
        elif "," in line:
            try:
                csv_row = next(csv.reader([line]))
            except csv.Error:
                csv_row = [p.strip() for p in line.split(",")]
            csv_row = [c.strip() for c in csv_row]
            if len(csv_row) == 1:
                alias = canonical = csv_row[0]
            elif len(csv_row) == 2:
                alias, canonical = csv_row[0], csv_row[1]
            else:
                alias, canonical = csv_row[0], csv_row[1]
                scope_raw = (csv_row[2] or default_scope).lower()
        else:
            alias = canonical = line

        if not alias or not canonical or len(alias) > 200 or len(canonical) > 200:
            skipped_invalid += 1
            warnings.append(f"Line {line_no}: spoken_alias and canonical must be 1..200 chars.")
            continue
        if scope_raw not in _VALID_SCOPES:
            skipped_invalid += 1
            warnings.append(f"Line {line_no}: invalid scope '{scope_raw}'.")
            continue

        parsed.append(
            {
                "spoken_alias": alias,
                "canonical": canonical,
                "scope": scope_raw,
                "auto_learned": default_auto_learned,
            }
        )

    return parsed, skipped_invalid, warnings


def bulk_import_dictionary(payload: DictionaryBulkImportRequest) -> dict[str, Any]:
    """Parse and idempotently bulk-import dictionary entries inside a BEGIN IMMEDIATE transaction."""
    raw_text = payload.raw_text or ""
    if not payload.items and not raw_text.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Provide items or non-empty raw_text.",
        )

    candidates: list[dict[str, Any]] = []
    skipped_invalid = 0
    warnings: list[str] = []

    for idx, item in enumerate(payload.items, start=1):
        alias = item.spoken_alias.strip()
        canonical = item.canonical.strip()
        if not alias or not canonical:
            skipped_invalid += 1
            warnings.append(f"Item #{idx}: spoken_alias and canonical must not be blank.")
            continue
        candidates.append(
            {
                "spoken_alias": alias,
                "canonical": canonical,
                "scope": item.scope,
                "auto_learned": bool(item.auto_learned),
            }
        )

    if raw_text.strip():
        raw_parsed, raw_invalid, raw_warnings = _extract_raw_dictionary_candidates(
            raw_text,
            payload.format,
            payload.default_scope,
            payload.auto_learned,
        )
        candidates.extend(raw_parsed)
        skipped_invalid += raw_invalid
        warnings.extend(raw_warnings)

    parsed_count = len(candidates)
    preview_items: list[dict[str, Any]] = []
    created_items: list[dict[str, Any]] = []
    skipped_duplicates = 0

    with database.get_connection() as conn:
        if not payload.dry_run:
            conn.execute("BEGIN IMMEDIATE")

        existing_keys: set[tuple[str, str, str]] = {
            (
                str(r["spoken_alias"]).strip().lower(),
                str(r["canonical"]).strip().lower(),
                str(r["scope"]).strip().lower(),
            )
            for r in conn.execute("SELECT spoken_alias, canonical, scope FROM dictionary").fetchall()
        }
        seen_batch: set[tuple[str, str, str]] = set()
        to_insert: list[dict[str, Any]] = []

        for cand in candidates:
            key = (
                cand["spoken_alias"].strip().lower(),
                cand["canonical"].strip().lower(),
                cand["scope"].strip().lower(),
            )
            is_dup = key in existing_keys or key in seen_batch
            if is_dup:
                skipped_duplicates += 1
            else:
                seen_batch.add(key)
                to_insert.append(cand)
            preview_items.append(
                {
                    "spoken_alias": cand["spoken_alias"],
                    "canonical": cand["canonical"],
                    "scope": cand["scope"],
                    "auto_learned": bool(cand["auto_learned"]),
                    "duplicate": is_dup,
                }
            )

        if not payload.dry_run:
            for cand in to_insert:
                cur = conn.execute(
                    """
                    INSERT INTO dictionary (spoken_alias, canonical, scope, auto_learned)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        cand["spoken_alias"],
                        cand["canonical"],
                        cand["scope"],
                        int(bool(cand["auto_learned"])),
                    ),
                )
                row_id = int(cur.lastrowid or 0)
                row = conn.execute("SELECT * FROM dictionary WHERE id = ?", (row_id,)).fetchone()
                if row is not None:
                    d = dict(row)
                    d["auto_learned"] = bool(d["auto_learned"])
                    created_items.append(d)
            conn.commit()

    imported_count = len(to_insert) if payload.dry_run else len(created_items)
    return {
        "dry_run": bool(payload.dry_run),
        "parsed_count": parsed_count,
        "imported": imported_count,
        "skipped_duplicates": skipped_duplicates,
        "skipped_invalid": skipped_invalid,
        "items": created_items,
        "preview_items": preview_items,
        "warnings": warnings,
    }


def _extract_raw_snippet_candidates(
    raw_text: str,
    fmt: str,
    default_scope: str,
) -> tuple[list[dict[str, Any]], int, list[str]]:
    """Parse snippet entries from raw_text (JSON, CSV, or Smart Paste lines)."""
    stripped = raw_text.strip()
    if not stripped:
        return [], 0, []

    warnings: list[str] = []
    skipped_invalid = 0
    parsed: list[dict[str, Any]] = []

    use_json = fmt == "json" or (fmt == "auto" and stripped[0] in ("[", "{"))
    if use_json:
        try:
            data = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Invalid JSON payload: {exc.msg}",
            ) from exc

        if not isinstance(data, (list, dict)):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="JSON input must be an array or object.",
            )

        raw_entries: list[Any]
        if isinstance(data, list):
            raw_entries = data
        else:
            nested = None
            for key in ("snippets", "items"):
                if key in data:
                    if not isinstance(data[key], list):
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail=f"JSON field '{key}' must be an array.",
                        )
                    nested = data[key]
                    break
            if nested is not None:
                raw_entries = nested
            elif any(not isinstance(v, str) for v in data.values()):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="JSON object must map triggers to content strings or contain a 'snippets'/'items' list.",
                )
            else:
                raw_entries = [{"trigger_phrase": k, "content": v} for k, v in data.items()]

        for idx, entry in enumerate(raw_entries, start=1):
            if not isinstance(entry, dict):
                skipped_invalid += 1
                warnings.append(f"JSON item #{idx}: snippet entry must be an object.")
                continue
            trigger = ""
            for k in ("trigger_phrase", "trigger", "phrase", "shortcut", "name"):
                val = entry.get(k)
                if val is not None and str(val).strip():
                    trigger = str(val).strip()
                    break
            content = ""
            for k in ("content", "expansion", "replacement", "text", "body"):
                val = entry.get(k)
                if val is not None and str(val).strip():
                    content = str(val)
                    break
            scope_raw = str(entry.get("scope") or default_scope).strip().lower()
            if not trigger or not content.strip() or len(trigger) > 200 or len(content) > 10000:
                skipped_invalid += 1
                warnings.append(f"JSON item #{idx}: trigger_phrase (1..200) and content (1..10000) are required.")
                continue
            if scope_raw not in _VALID_SCOPES:
                skipped_invalid += 1
                warnings.append(f"JSON item #{idx}: invalid scope '{scope_raw}'.")
                continue
            parsed.append({"trigger_phrase": trigger, "content": content, "scope": scope_raw})

        return parsed, skipped_invalid, warnings

    first_non_comment = ""
    for ln in stripped.splitlines():
        cand = ln.strip()
        if cand and not cand.startswith("#"):
            first_non_comment = cand
            break

    header_cells: list[str] = []
    if first_non_comment:
        try:
            header_cells = next(csv.reader(io.StringIO(first_non_comment)))
        except csv.Error:
            header_cells = []

    use_csv = fmt == "csv" or (fmt == "auto" and _looks_like_snippet_csv_header(header_cells))
    if use_csv:
        reader = csv.reader(io.StringIO(stripped))
        seen_header = False
        for row_idx, row in enumerate(reader, start=1):
            if not row or all(not c.strip() for c in row):
                continue
            if row[0].lstrip().startswith("#"):
                continue
            if not seen_header:
                seen_header = True
                if _looks_like_snippet_csv_header(row):
                    continue

            if len(row) < 2:
                skipped_invalid += 1
                warnings.append(f"CSV row #{row_idx}: expected at least 2 columns (trigger_phrase, content).")
                continue

            trigger = row[0].strip()
            content = row[1]
            scope_raw = (row[2].strip() if len(row) >= 3 and row[2].strip() else default_scope).lower()
            if not trigger or not content.strip() or len(trigger) > 200 or len(content) > 10000:
                skipped_invalid += 1
                warnings.append(f"CSV row #{row_idx}: trigger_phrase (1..200) and content (1..10000) are required.")
                continue
            if scope_raw not in _VALID_SCOPES:
                skipped_invalid += 1
                warnings.append(f"CSV row #{row_idx}: invalid scope '{scope_raw}'.")
                continue

            parsed.append({"trigger_phrase": trigger, "content": content, "scope": scope_raw})
        return parsed, skipped_invalid, warnings

    # Smart Paste lines (maxsplit=1 preserves URLs & timestamps like https://... and 10:30)
    delimiters = ("->", "=>", "→", "\t", "|", ":")
    for line_no, raw_line in enumerate(stripped.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        split_res = _split_first_delim(line, delimiters)
        if split_res is None:
            skipped_invalid += 1
            warnings.append(f"Line {line_no}: expected 'trigger -> expansion' delimiter.")
            continue
        trigger, content = split_res
        if not trigger or not content.strip() or len(trigger) > 200 or len(content) > 10000:
            skipped_invalid += 1
            warnings.append(f"Line {line_no}: trigger_phrase (1..200) and content (1..10000) are required.")
            continue
        parsed.append({"trigger_phrase": trigger, "content": content, "scope": default_scope})

    return parsed, skipped_invalid, warnings


def bulk_import_snippets(payload: SnippetBulkImportRequest) -> dict[str, Any]:
    """Parse and idempotently bulk-import snippets inside a BEGIN IMMEDIATE transaction."""
    raw_text = payload.raw_text or ""
    if not payload.items and not raw_text.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Provide items or non-empty raw_text.",
        )

    candidates: list[dict[str, Any]] = []
    skipped_invalid = 0
    warnings: list[str] = []

    for idx, item in enumerate(payload.items, start=1):
        trigger = item.trigger_phrase.strip()
        if not trigger or not item.content.strip():
            skipped_invalid += 1
            warnings.append(f"Item #{idx}: trigger_phrase and content must not be blank.")
            continue
        candidates.append(
            {
                "trigger_phrase": trigger,
                "content": item.content,
                "scope": item.scope,
            }
        )

    if raw_text.strip():
        raw_parsed, raw_invalid, raw_warnings = _extract_raw_snippet_candidates(
            raw_text,
            payload.format,
            payload.default_scope,
        )
        candidates.extend(raw_parsed)
        skipped_invalid += raw_invalid
        warnings.extend(raw_warnings)

    parsed_count = len(candidates)
    preview_items: list[dict[str, Any]] = []
    created_items: list[dict[str, Any]] = []
    skipped_duplicates = 0

    with database.get_connection() as conn:
        if not payload.dry_run:
            conn.execute("BEGIN IMMEDIATE")

        existing_triggers: set[str] = {
            str(r["trigger_phrase"]).strip().lower()
            for r in conn.execute("SELECT trigger_phrase FROM snippets").fetchall()
        }
        seen_batch: set[str] = set()
        to_insert: list[dict[str, Any]] = []

        for cand in candidates:
            key = cand["trigger_phrase"].strip().lower()
            is_dup = key in existing_triggers or key in seen_batch
            if is_dup:
                skipped_duplicates += 1
            else:
                seen_batch.add(key)
                to_insert.append(cand)
            preview_items.append(
                {
                    "trigger_phrase": cand["trigger_phrase"],
                    "content": cand["content"],
                    "scope": cand["scope"],
                    "duplicate": is_dup,
                }
            )

        if not payload.dry_run:
            for cand in to_insert:
                cur = conn.execute(
                    "INSERT INTO snippets (trigger_phrase, content, scope) VALUES (?, ?, ?)",
                    (cand["trigger_phrase"], cand["content"], cand["scope"]),
                )
                row_id = int(cur.lastrowid or 0)
                row = conn.execute("SELECT * FROM snippets WHERE id = ?", (row_id,)).fetchone()
                if row is not None:
                    created_items.append(dict(row))
            conn.commit()

    imported_count = len(to_insert) if payload.dry_run else len(created_items)
    return {
        "dry_run": bool(payload.dry_run),
        "parsed_count": parsed_count,
        "imported": imported_count,
        "skipped_duplicates": skipped_duplicates,
        "skipped_invalid": skipped_invalid,
        "items": created_items,
        "preview_items": preview_items,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# Bootstrap My Style (100% Local Deterministic Writing Sample Analyzer)
# ---------------------------------------------------------------------------


def _is_camel_or_pascal(token: str) -> bool:
    if len(token) < 3 or not token.isascii():
        return False
    has_upper_after_start = any(ch.isupper() for ch in token[1:])
    has_lower = any(ch.islower() for ch in token)
    return has_upper_after_start and has_lower


def _extract_bootstrap_dictionary_candidates(
    text: str,
    existing_dict_keys: set[tuple[str, str]],
) -> list[dict[str, Any]]:
    counts: Counter[str] = Counter()
    proper_noun_counts: Counter[str] = Counter()
    urdu_counts: Counter[str] = Counter()

    # 1. CamelCase / PascalCase / Acronyms / Hyphenated domain terms
    for match in re.finditer(r"\b[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)+\b", text):
        tok = match.group(0)
        if 2 <= len(tok) <= 200 and any(ch.isupper() for ch in tok):
            counts[tok] += 1

    # Sentence starts (to avoid treating ordinary capitalized sentence starters as proper nouns)
    sentence_start_positions: set[int] = set()
    for m in re.finditer(r"(?:^|[.!?۔\n]\s*)([A-Za-z][A-Za-z0-9_]*)", text):
        sentence_start_positions.add(m.start(1))

    for m in re.finditer(r"\b([A-Za-z][A-Za-z0-9]{1,})\b", text):
        tok = m.group(1)
        if len(tok) > 200:
            continue
        if _is_camel_or_pascal(tok):
            counts[tok] += 1
        elif tok.isupper() and len(tok) >= 2 and tok not in _ACRONYM_STOPWORDS:
            counts[tok] += 1
        elif tok[0].isupper() and tok[1:].islower() and tok not in _PROPER_NOUN_STOPWORDS:
            if m.start(1) not in sentence_start_positions:
                proper_noun_counts[tok] += 1

    for tok, cnt in proper_noun_counts.items():
        if cnt >= 2 and tok not in counts:
            counts[tok] += cnt

    # 2. Recurring Urdu tokens (2+ occurrences, length >= 3; exclude Urdu punctuation like ۔ ، ؛ ؟)
    for m in re.finditer(r"[\u0621-\u064a\u0670-\u06d3\u06d5]{3,}", text):
        tok = m.group(0)
        if len(tok) <= 200:
            urdu_counts[tok] += 1
    for tok, cnt in urdu_counts.items():
        if cnt >= 2:
            counts[tok] += cnt

    candidates: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str]] = set()
    for canonical, occ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0].lower())):
        alias = canonical.lower()
        if not (1 <= len(alias) <= 200 and 1 <= len(canonical) <= 200):
            continue
        pair_key = (alias, canonical.lower())
        if pair_key in seen_pairs:
            continue
        seen_pairs.add(pair_key)
        candidates.append(
            {
                "spoken_alias": alias,
                "canonical": canonical,
                "scope": "personal",
                "auto_learned": True,
                "occurrences": occ,
                "already_exists": pair_key in existing_dict_keys,
            }
        )
        if len(candidates) >= 25:
            break

    return candidates


def _extract_bootstrap_snippet_candidates(
    text: str,
    existing_triggers: set[str],
) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    seen_triggers: set[str] = set()

    sign_off_patterns = [
        (r"(?im)^\s*(kind regards[,]?)\s*$", "my sign off"),
        (r"(?im)^\s*(best regards[,]?)\s*$", "best regards"),
        (r"(?im)^\s*(warm regards[,]?)\s*$", "warm regards"),
        (r"(?im)^\s*(yours sincerely[,]?)\s*$", "formal sign off"),
        (r"(?im)^\s*(cheers[,]?)\s*$", "casual sign off"),
    ]
    for pattern, trigger in sign_off_patterns:
        match = re.search(pattern, text)
        if match and trigger not in seen_triggers:
            seen_triggers.add(trigger)
            candidates.append(
                {
                    "trigger_phrase": trigger,
                    "content": match.group(1).strip(),
                    "already_exists": trigger.lower() in existing_triggers,
                }
            )

    greeting_match = re.search(r"(?im)^\s*(hi\s+team[,!]?|hello\s+everyone[,!]?|dear\s+\w+[,:])\s*$", text)
    if greeting_match:
        trig = "team greeting"
        if trig not in seen_triggers:
            seen_triggers.add(trig)
            candidates.append(
                {
                    "trigger_phrase": trig,
                    "content": greeting_match.group(1).strip(),
                    "already_exists": trig.lower() in existing_triggers,
                }
            )

    return candidates


def analyze_and_bootstrap_style(payload: BootstrapStyleRequest) -> dict[str, Any]:
    """Analyze writing samples 100% locally and optionally apply Dictionary & Style Mode."""
    samples = payload.samples_text.strip()
    if not samples:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="samples_text must not be blank.",
        )

    words = re.findall(r"[\w'\u0621-\u064a\u0670-\u06d3\u06d5-]+", samples, re.UNICODE)
    word_count = len(words)
    sentences = [s.strip() for s in re.split(r"[.!?۔؟\n]+", samples) if s.strip()]
    sentence_count = max(1, len(sentences)) if word_count > 0 else 0
    avg_sentence_words = round(word_count / sentence_count, 1) if sentence_count > 0 else 0.0

    lower_words = [w.lower() for w in words]
    uk_hits = sum(1 for w in lower_words if w in _UK_SPELLING_SET)
    us_hits = sum(1 for w in lower_words if w in _US_SPELLING_SET)
    british_english = uk_hits > 0 and uk_hits >= us_hits
    urdu_script = any("\u0600" <= ch <= "\u06ff" for ch in samples)

    normalized_target = _normalize_category_label(payload.target_category)
    sample_lower = samples.lower()

    # Tone & category heuristics
    tech_markers = sum(
        1
        for kw in ("api", "sqlite", "fastapi", "python", "typescript", "react", "json", "endpoint", "```", "->")
        if kw in sample_lower
    )
    formal_markers = sum(
        1
        for kw in ("kind regards", "best regards", "yours sincerely", "please", "dear ", "regarding", "attached", "ensure")
        if kw in sample_lower
    )
    casual_markers = sum(
        1
        for kw in ("hey", "lol", "haha", "btw", "gonna", "wanna", "cheers", "yep", "yeah")
        if kw in sample_lower
    ) + samples.count("!")

    if normalized_target == "Coding / AI Prompts" or tech_markers >= 3:
        recommended_tone = "technical"
    elif formal_markers >= 2 or (avg_sentence_words >= 15.0 and casual_markers == 0):
        recommended_tone = "formal"
    elif casual_markers >= 2 or avg_sentence_words <= 8.0:
        recommended_tone = "very_casual"
    else:
        recommended_tone = "casual"

    recommended_category = normalized_target if payload.target_category.strip() else "Other"
    if not payload.target_category.strip():
        if tech_markers >= 3:
            recommended_category = "Coding / AI Prompts"
        elif formal_markers >= 2:
            recommended_category = "Email"

    lang_clause = (
        "Preserve British English spelling and Urdu script naturally as written."
        if (british_english and urdu_script)
        else (
            "Preserve Urdu script naturally and cleanly."
            if urdu_script
            else "Use British English spelling and crisp punctuation."
        )
    )
    suggested_prompt = (
        f"Format for {recommended_category} in a {recommended_tone.replace('_', ' ')} tone "
        f"(average ~{avg_sentence_words} words per sentence). "
        f"Remove filler words and self-corrections. {lang_clause}"
    )

    applied_dict_count = 0
    applied_mode: dict[str, Any] | None = None
    mode_action: str | None = None

    with database.get_connection() as conn:
        if payload.apply_dictionary or payload.apply_mode:
            conn.execute("BEGIN IMMEDIATE")

        dict_rows = conn.execute("SELECT spoken_alias, canonical, scope FROM dictionary").fetchall()
        existing_dict_any = {
            (str(r["spoken_alias"]).strip().lower(), str(r["canonical"]).strip().lower())
            for r in dict_rows
        }
        existing_dict_personal = {
            (str(r["spoken_alias"]).strip().lower(), str(r["canonical"]).strip().lower())
            for r in dict_rows
            if str(r["scope"]).strip().lower() == "personal"
        }
        existing_triggers = {
            str(r["trigger_phrase"]).strip().lower()
            for r in conn.execute("SELECT trigger_phrase FROM snippets").fetchall()
        }

        dict_candidates = _extract_bootstrap_dictionary_candidates(samples, existing_dict_any)
        snippet_candidates = _extract_bootstrap_snippet_candidates(samples, existing_triggers)

        if payload.apply_dictionary:
            for cand in dict_candidates:
                key = (cand["spoken_alias"].lower(), cand["canonical"].lower())
                if key in existing_dict_personal:
                    continue
                existing_dict_personal.add(key)
                conn.execute(
                    """
                    INSERT INTO dictionary (spoken_alias, canonical, scope, auto_learned)
                    VALUES (?, ?, 'personal', 1)
                    """,
                    (cand["spoken_alias"], cand["canonical"]),
                )
                applied_dict_count += 1

        if payload.apply_mode:
            req_mode_name = (payload.mode_name or "").strip()
            target_row = None
            if req_mode_name:
                target_row = conn.execute(
                    "SELECT * FROM modes WHERE LOWER(name) = LOWER(?)",
                    (req_mode_name,),
                ).fetchone()

            if target_row is not None:
                conn.execute(
                    "UPDATE modes SET tone = ?, system_prompt = ?, enabled = 1 WHERE id = ?",
                    (recommended_tone, suggested_prompt, target_row["id"]),
                )
                mode_row = conn.execute("SELECT * FROM modes WHERE id = ?", (target_row["id"],)).fetchone()
                mode_action = "updated"
            elif req_mode_name:
                cur = conn.execute(
                    """
                    INSERT INTO modes (name, category, app_match, tone, system_prompt, local_only, enabled)
                    VALUES (?, ?, '', ?, ?, 0, 1)
                    """,
                    (req_mode_name, recommended_category, recommended_tone, suggested_prompt),
                )
                mode_id = int(cur.lastrowid or 0)
                mode_row = conn.execute("SELECT * FROM modes WHERE id = ?", (mode_id,)).fetchone()
                mode_action = "created"
            else:
                cat_row = conn.execute(
                    "SELECT * FROM modes WHERE LOWER(category) = LOWER(?) ORDER BY id ASC LIMIT 1",
                    (recommended_category,),
                ).fetchone()
                if cat_row is not None:
                    conn.execute(
                        "UPDATE modes SET tone = ?, system_prompt = ?, enabled = 1 WHERE id = ?",
                        (recommended_tone, suggested_prompt, cat_row["id"]),
                    )
                    mode_row = conn.execute("SELECT * FROM modes WHERE id = ?", (cat_row["id"],)).fetchone()
                    mode_action = "updated"
                else:
                    mode_name_fallback = f"{recommended_category} (Bootstrapped)"
                    cur = conn.execute(
                        """
                        INSERT INTO modes (name, category, app_match, tone, system_prompt, local_only, enabled)
                        VALUES (?, ?, '', ?, ?, 0, 1)
                        """,
                        (mode_name_fallback, recommended_category, recommended_tone, suggested_prompt),
                    )
                    mode_id = int(cur.lastrowid or 0)
                    mode_row = conn.execute("SELECT * FROM modes WHERE id = ?", (mode_id,)).fetchone()
                    mode_action = "created"

            if mode_row is not None:
                applied_mode = dict(mode_row)
                applied_mode["local_only"] = bool(applied_mode["local_only"])
                applied_mode["enabled"] = bool(applied_mode["enabled"])

        if payload.apply_dictionary or payload.apply_mode:
            conn.commit()

    return {
        "result": {
            "sample_stats": {
                "word_count": word_count,
                "sentence_count": sentence_count,
                "avg_sentence_words": avg_sentence_words,
                "british_english": british_english,
                "urdu_script": urdu_script,
            },
            "recommended_category": recommended_category,
            "recommended_tone": recommended_tone,
            "suggested_system_prompt": suggested_prompt,
            "dictionary_candidates": dict_candidates,
            "snippet_candidates": snippet_candidates,
            "applied_dictionary_count": applied_dict_count,
            "applied_mode": applied_mode,
        },
        "mode_action": mode_action,
    }


# ---------------------------------------------------------------------------
# 1-Click Read-Only Wispr Flow Importer
# ---------------------------------------------------------------------------


def _resolve_wispr_paths(
    wispr_dir: str | None,
    db_path: str | None,
    config_path: str | None,
) -> tuple[Path, Path, Path, bool]:
    """Resolve (base_dir, resolved_db, resolved_config, explicit_supplied) without host leakage."""
    w_dir = (wispr_dir or "").strip()
    d_path = (db_path or "").strip()
    c_path = (config_path or "").strip()
    explicit_supplied = bool(w_dir or d_path or c_path)

    if d_path:
        resolved_db = Path(d_path)
        if resolved_db.exists() and resolved_db.is_dir():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="db_path must point to a SQLite file, not a directory.",
            )
        base_dir = Path(w_dir) if w_dir else resolved_db.parent
        if c_path:
            resolved_config = Path(c_path)
            if resolved_config.exists() and resolved_config.is_dir():
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="config_path must point to a JSON file, not a directory.",
                )
        else:
            resolved_config = resolved_db.parent / "config.json"
    elif w_dir:
        base_dir = Path(w_dir)
        if base_dir.exists() and base_dir.is_file():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="wispr_dir must point to a directory, not a file.",
            )
        resolved_db = base_dir / "flow.sqlite"
        if c_path:
            resolved_config = Path(c_path)
            if resolved_config.exists() and resolved_config.is_dir():
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="config_path must point to a JSON file, not a directory.",
                )
        else:
            resolved_config = base_dir / "config.json"
    elif c_path:
        resolved_config = Path(c_path)
        if resolved_config.exists() and resolved_config.is_dir():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="config_path must point to a JSON file, not a directory.",
            )
        base_dir = resolved_config.parent
        resolved_db = base_dir / "flow.sqlite"
    else:
        appdata = os.environ.get("APPDATA", "").strip()
        if appdata:
            base_dir = Path(appdata) / "Wispr Flow"
        elif os.name == "nt":
            base_dir = Path.home() / "AppData" / "Roaming" / "Wispr Flow"
        else:
            base_dir = Path.home() / ".config" / "Wispr Flow"
        resolved_db = base_dir / "flow.sqlite"
        resolved_config = base_dir / "config.json"

    # Reject importing XoProse's own database
    try:
        if resolved_db.resolve() in {Path(database.DEFAULT_DB_PATH).resolve(), Path(database.LEGACY_DB_PATH).resolve()}:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Cannot import XoProse's own database as a Wispr Flow source.",
            )
    except HTTPException:
        raise
    except OSError:
        pass

    if explicit_supplied:
        if w_dir and not base_dir.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Wispr Flow database or directory not found.",
            )
        if d_path and not resolved_db.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Wispr Flow database or directory not found.",
            )
        if c_path and not resolved_config.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Wispr Flow database or directory not found.",
            )
        if not resolved_db.exists() and not resolved_config.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Wispr Flow database or directory not found.",
            )

    return base_dir, resolved_db, resolved_config, explicit_supplied


def _normalize_wispr_timestamp(value: Any) -> str:
    """Deterministically normalize epoch s/ms or ISO/SQLite datetime strings to UTC ISO-8601."""
    if value is None or isinstance(value, bool):
        return DETERMINISTIC_FALLBACK_TS

    if isinstance(value, (int, float)):
        num = float(value)
        if abs(num) > 1e12:
            num = num / 1000.0
        try:
            dt = datetime.fromtimestamp(num, tz=timezone.utc)
            return dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")
        except (ValueError, OSError, OverflowError):
            return DETERMINISTIC_FALLBACK_TS

    raw = str(value).strip()
    if not raw:
        return DETERMINISTIC_FALLBACK_TS

    # Numeric string epoch
    if re.fullmatch(r"-?\d+(?:\.\d+)?", raw):
        try:
            return _normalize_wispr_timestamp(float(raw))
        except ValueError:
            return DETERMINISTIC_FALLBACK_TS

    # Normalize `"2026-04-26 07:41:12.617 +00:00"` -> `"2026-04-26 07:41:12.617+00:00"`
    cleaned = re.sub(r"\s+([+-]\d{2}:?\d{2})$", r"\1", raw)
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = dt.astimezone(timezone.utc)
        return dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")
    except ValueError:
        return DETERMINISTIC_FALLBACK_TS


def _normalize_wispr_language(raw: Any) -> str:
    if raw is None:
        return "en-GB"
    if isinstance(raw, list) and raw:
        raw = raw[0]
    s = str(raw).strip()
    if s.startswith("["):
        try:
            parsed = json.loads(s)
            if isinstance(parsed, list) and parsed:
                s = str(parsed[0]).strip()
        except json.JSONDecodeError:
            pass
    low = s.lower()
    if not low:
        return "en-GB"
    if low.startswith("ur"):
        return "ur"
    if low in ("en", "en-us", "en_us", "en-gb", "en_gb") or low.startswith("en"):
        return "en-GB"
    return s


def _normalize_wispr_shortcut(raw: Any) -> str:
    s = str(raw or "").strip()
    if not s:
        return ""
    try:
        return hotkeys.parse_hotkey(s).canonical
    except ValueError:
        parts = [p.strip().lower() for p in s.split("+") if p.strip()]
        return "+".join(parts)


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _get_table_cols_map(conn: sqlite3.Connection, table_name: str) -> dict[str, str]:
    rows = conn.execute(f"PRAGMA table_info({_quote_ident(table_name)})").fetchall()
    return {str(r["name"]).lower(): str(r["name"]) for r in rows}


def _row_first_str(row: sqlite3.Row, cols_map: dict[str, str], keys: tuple[str, ...]) -> str:
    for k in keys:
        actual = cols_map.get(k)
        if actual is not None:
            val = row[actual]
            if val is not None:
                text = str(val).strip()
                if text:
                    return text
    return ""


def _row_first_raw_str(row: sqlite3.Row, cols_map: dict[str, str], keys: tuple[str, ...]) -> str:
    for k in keys:
        actual = cols_map.get(k)
        if actual is not None:
            val = row[actual]
            if val is not None:
                text = str(val)
                if text.strip():
                    return text
    return ""


def _row_first_int(row: sqlite3.Row, cols_map: dict[str, str], keys: tuple[str, ...]) -> int | None:
    for k in keys:
        actual = cols_map.get(k)
        if actual is not None:
            val = row[actual]
            if val is not None and str(val).strip() != "":
                try:
                    return int(round(float(val)))
                except (ValueError, TypeError):
                    continue
    return None


def _is_shared_row(row: sqlite3.Row, cols_map: dict[str, str]) -> str:
    scope_col = cols_map.get("scope")
    if scope_col is not None:
        raw_scope = str(row[scope_col] or "").strip().lower()
        if raw_scope == "shared":
            return "shared"
    for team_key in ("teamdictionaryid", "teamid", "team_id"):
        team_col = cols_map.get(team_key)
        if team_col is not None:
            val = str(row[team_col] or "").strip()
            if val and val.lower() not in ("0", "none", "null", "00000000-0000-0000-0000-000000000000"):
                return "shared"
    return "personal"


def _coerce_bool(val: Any, default: bool = False) -> bool:
    """Safely coerce SQLite integer/text/bool values (e.g. 1, 'true', 'false', '0', None) to bool."""
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    if isinstance(val, str):
        s = val.strip().lower()
        if s in ("1", "true", "yes", "y", "on"):
            return True
        if s in ("0", "false", "no", "n", "off", ""):
            return False
        try:
            return bool(float(s))
        except ValueError:
            return default
    return bool(val)


def _active_row_clause(col_name: str) -> str:
    """Return a SQL WHERE predicate matching non-deleted rows for integer or string booleans."""
    ident = _quote_ident(col_name)
    return f"LOWER(TRIM(CAST(COALESCE({ident}, 0) AS TEXT))) IN ('0', 'false', 'no', 'off', '')"


@contextlib.contextmanager
def _open_wispr_sqlite_ro(resolved_db: Path) -> Iterator[sqlite3.Connection]:
    """Open Wispr Flow SQLite strictly read-only without ever writing or creating -shm in the source dir."""
    wal_path = Path(f"{resolved_db}-wal")
    shm_path = Path(f"{resolved_db}-shm")
    has_nonempty_wal = wal_path.exists() and wal_path.is_file() and wal_path.stat().st_size > 0

    def _is_wal_header(db_file: Path) -> bool:
        try:
            with open(db_file, "rb") as fh:
                hdr = fh.read(20)
            return len(hdr) >= 20 and hdr[:16] == b"SQLite format 3\x00" and (hdr[18] == 2 or hdr[19] == 2)
        except OSError:
            return False

    if has_nonempty_wal:
        with tempfile.TemporaryDirectory(prefix="xoprose_wispr_ro_") as tmp_dir:
            tmp_root = Path(tmp_dir)
            tmp_db = tmp_root / resolved_db.name
            tmp_db.write_bytes(resolved_db.read_bytes())
            Path(f"{tmp_db}-wal").write_bytes(wal_path.read_bytes())
            if shm_path.exists() and shm_path.is_file():
                Path(f"{tmp_db}-shm").write_bytes(shm_path.read_bytes())
            conn = sqlite3.connect(f"{tmp_db.resolve().as_uri()}?mode=ro", uri=True, timeout=2.0)
            conn.row_factory = sqlite3.Row
            try:
                yield conn
            finally:
                conn.close()
        return

    if _is_wal_header(resolved_db):
        conn = sqlite3.connect(f"{resolved_db.resolve().as_uri()}?mode=ro&immutable=1", uri=True, timeout=2.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()
        return

    conn = sqlite3.connect(f"{resolved_db.resolve().as_uri()}?mode=ro", uri=True, timeout=2.0)
    conn.row_factory = sqlite3.Row
    try:
        try:
            conn.execute("SELECT name FROM sqlite_master WHERE type='table' LIMIT 1").fetchall()
        except sqlite3.OperationalError:
            conn.close()
            conn = sqlite3.connect(f"{resolved_db.resolve().as_uri()}?mode=ro&immutable=1", uri=True, timeout=2.0)
            conn.row_factory = sqlite3.Row
        yield conn
    finally:
        conn.close()


def _read_wispr_config(
    resolved_config: Path,
    warnings: list[str],
) -> tuple[dict[str, Any], dict[str, Any]]:
    summary: dict[str, Any] = {
        "config_loaded": False,
        "languages": [],
        "personalization_styles": {},
        "auto_polish_after_dictation": False,
    }
    if not resolved_config.exists() or not resolved_config.is_file():
        return {}, summary

    try:
        with open(resolved_config, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        warnings.append(f"Malformed or unreadable config.json ({resolved_config.name}): {exc}")
        return {}, summary

    if not isinstance(raw, dict):
        warnings.append(f"Unexpected non-object JSON in {resolved_config.name}.")
        return {}, summary

    prefs = raw.get("prefs") if isinstance(raw.get("prefs"), dict) else raw
    user_prefs = prefs.get("user") if isinstance(prefs.get("user"), dict) else {}
    context_prefs = prefs.get("context") if isinstance(prefs.get("context"), dict) else {}

    langs_raw = user_prefs.get("languages") or prefs.get("languages") or raw.get("languages") or []
    if isinstance(langs_raw, list):
        summary["languages"] = [_normalize_wispr_language(l) for l in langs_raw if str(l).strip()]

    styles = (
        user_prefs.get("personalizationStyleSettings")
        or prefs.get("personalizationStyleSettings")
        or raw.get("personalizationStyleSettings")
        or {}
    )
    if isinstance(styles, dict):
        summary["personalization_styles"] = styles

    polish_instr = user_prefs.get("polishInstructions")
    if isinstance(polish_instr, dict):
        summary["auto_polish_after_dictation"] = bool(
            polish_instr.get("enabled") or polish_instr.get("autoApply") or polish_instr.get("autoPolish")
        )
    elif "autoPolish" in user_prefs or "auto_polish_after_dictation" in prefs:
        summary["auto_polish_after_dictation"] = bool(
            user_prefs.get("autoPolish") or prefs.get("auto_polish_after_dictation")
        )

    summary["config_loaded"] = True
    return raw, summary


def _extract_polish_entries_from_obj(obj: Any, source_label: str) -> list[dict[str, str]]:
    results: list[dict[str, str]] = []
    if obj is None:
        return results
    if isinstance(obj, str):
        s = obj.strip()
        if s:
            try:
                decoded = json.loads(s)
                if isinstance(decoded, (list, dict)):
                    return _extract_polish_entries_from_obj(decoded, source_label)
            except json.JSONDecodeError:
                pass
            collapsed = " ".join(s.split())
            results.append(
                {
                    "name": f"Wispr Polish: {collapsed[:36]}",
                    "hotkey": "",
                    "description": f"Imported from {source_label}",
                    "system_prompt": s,
                    "_auto_polish_collapsed": collapsed,
                }
            )
        return results

    if isinstance(obj, list):
        for entry in obj:
            if isinstance(entry, str) and entry.strip():
                collapsed = " ".join(entry.split())
                results.append(
                    {
                        "name": f"Wispr Polish: {collapsed[:36]}",
                        "hotkey": "",
                        "description": f"Imported from {source_label}",
                        "system_prompt": entry.strip(),
                        "_auto_polish_collapsed": collapsed,
                    }
                )
            elif isinstance(entry, dict):
                instr = str(
                    entry.get("system_prompt")
                    or entry.get("instruction")
                    or entry.get("prompt")
                    or entry.get("text")
                    or ""
                ).strip()
                pname = str(entry.get("name") or entry.get("promptName") or entry.get("title") or "").strip()
                if not instr and (not pname or pname.lower() == "polish"):
                    continue
                auto_collapsed = ""
                if instr and (not pname or pname.lower() == "polish"):
                    auto_collapsed = " ".join(instr.split())
                    pname = f"Wispr Polish: {auto_collapsed[:36]}"
                item_dict: dict[str, str] = {
                    "name": pname[:120],
                    "hotkey": _normalize_wispr_shortcut(
                        entry.get("hotkey") or entry.get("shortcutKey") or entry.get("shortcut") or ""
                    ),
                    "description": str(entry.get("description") or f"Imported from {source_label}").strip()[:500],
                    "system_prompt": (instr or pname)[:5000],
                }
                if auto_collapsed:
                    item_dict["_auto_polish_collapsed"] = auto_collapsed
                results.append(item_dict)
        return results

    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, str) and v.strip():
                k_clean = str(k).strip()
                instr = v.strip()
                auto_collapsed = ""
                if not k_clean or k_clean.lower() == "polish":
                    auto_collapsed = " ".join(instr.split())
                    name = f"Wispr Polish: {auto_collapsed[:36]}"
                else:
                    name = k_clean[:120]
                item_dict = {
                    "name": name,
                    "hotkey": "",
                    "description": f"Imported from {source_label}",
                    "system_prompt": instr[:5000],
                }
                if auto_collapsed:
                    item_dict["_auto_polish_collapsed"] = auto_collapsed
                results.append(item_dict)
            elif isinstance(v, (dict, list)):
                results.extend(_extract_polish_entries_from_obj(v, source_label))
    return results


def _normalize_style_bucket_category(styles: dict[str, Any]) -> str:
    if not styles:
        return "Other"
    for key in styles:
        low = str(key).lower()
        if "email" in low:
            return "Email"
        if "work" in low:
            return "Work messages"
        if "personal" in low:
            return "Personal messages"
        if "code" in low or "prompt" in low:
            return "Coding / AI Prompts"
    return "Other"


def _extract_wispr_snapshot(
    *,
    wispr_dir: str | None,
    db_path: str | None,
    config_path: str | None,
    max_history: int,
) -> dict[str, Any]:
    """Open Wispr Flow SQLite + config.json strictly read-only and compute deduped preview & import sets."""
    base_dir, resolved_db, resolved_config, explicit_supplied = _resolve_wispr_paths(
        wispr_dir, db_path, config_path
    )

    if not explicit_supplied and not resolved_db.exists() and not resolved_config.exists():
        empty_cats = {
            cat: {"total_found": 0, "new_count": 0, "duplicate_count": 0, "samples": []}
            for cat in ("dictionary", "snippets", "transforms", "scratchpad", "history")
        }
        return {
            "detected": False,
            "status": "not_found",
            "message": "Wispr Flow local files were not found on this PC. Use Smart Paste, CSV, or JSON import instead.",
            "read_only": True,
            "wispr_dir": str(base_dir),
            "db_path": str(resolved_db),
            "config_path": str(resolved_config),
            "tables_found": [],
            "categories": empty_cats,
            "config_summary": {
                "config_loaded": False,
                "languages": [],
                "personalization_styles": {},
                "auto_polish_after_dictation": False,
            },
            "warnings": [],
            "_new_items": {c: [] for c in ("dictionary", "snippets", "transforms", "scratchpad", "history")},
        }

    warnings: list[str] = []
    config_raw, config_summary = _read_wispr_config(resolved_config, warnings)

    raw_dict: list[dict[str, Any]] = []
    raw_snippets: list[dict[str, Any]] = []
    raw_transforms: list[dict[str, Any]] = []
    raw_scratchpad: list[dict[str, Any]] = []
    raw_history: list[dict[str, Any]] = []
    tables_found: list[str] = []

    if resolved_db.exists() and resolved_db.is_file():
        try:
            with _open_wispr_sqlite_ro(resolved_db) as wconn:
                tables_found = [
                    str(r["name"])
                    for r in wconn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
                    ).fetchall()
                ]
                table_map = {t.lower(): t for t in tables_found}

                # 1. Dictionary & isSnippet=1 Snippets
                for tbl_key in ("dictionary", "vocabulary", "words", "custom_dictionary", "terms"):
                    actual_tbl = table_map.get(tbl_key)
                    if not actual_tbl:
                        continue
                    cols = _get_table_cols_map(wconn, actual_tbl)
                    where_parts: list[str] = []
                    if "isdeleted" in cols:
                        where_parts.append(_active_row_clause(cols["isdeleted"]))
                    where_sql = f"WHERE {' AND '.join(where_parts)}" if where_parts else ""
                    rows = wconn.execute(f"SELECT * FROM {_quote_ident(actual_tbl)} {where_sql}").fetchall()
                    for row in rows:
                        is_snip = False
                        if "issnippet" in cols and row[cols["issnippet"]] is not None:
                            is_snip = _coerce_bool(row[cols["issnippet"]], False)
                        scope_val = _is_shared_row(row, cols)
                        if is_snip:
                            trig = _row_first_str(row, cols, ("trigger_phrase", "trigger", "phrase", "shortcut", "name", "word"))
                            cont = _row_first_raw_str(row, cols, ("content", "expansion", "replacement", "text", "body", "canonical"))
                            if trig and cont.strip() and len(trig) <= 200 and len(cont) <= 10000:
                                raw_snippets.append({"trigger_phrase": trig, "content": cont, "scope": scope_val})
                        else:
                            alias = _row_first_str(row, cols, ("spoken_alias", "alias", "spoken", "phrase", "word", "term"))
                            canon = _row_first_str(row, cols, ("canonical", "replacement", "target", "corrected", "word", "phrase"))
                            if not canon:
                                canon = alias
                            if not alias or not canon or len(alias) > 200 or len(canon) > 200:
                                continue
                            if "auto_learned" in cols and row[cols["auto_learned"]] is not None:
                                auto_learned = _coerce_bool(row[cols["auto_learned"]], False)
                            elif "manualentry" in cols and row[cols["manualentry"]] is not None:
                                auto_learned = not _coerce_bool(row[cols["manualentry"]], True)
                            else:
                                auto_learned = False
                            raw_dict.append(
                                {
                                    "spoken_alias": alias,
                                    "canonical": canon,
                                    "scope": scope_val,
                                    "auto_learned": auto_learned,
                                }
                            )

                # 2. Dedicated Snippets tables
                for tbl_key in ("snippets", "macros", "text_snippets"):
                    actual_tbl = table_map.get(tbl_key)
                    if not actual_tbl:
                        continue
                    cols = _get_table_cols_map(wconn, actual_tbl)
                    where_sql = (
                        f"WHERE {_active_row_clause(cols['isdeleted'])}"
                        if "isdeleted" in cols
                        else ""
                    )
                    rows = wconn.execute(f"SELECT * FROM {_quote_ident(actual_tbl)} {where_sql}").fetchall()
                    for row in rows:
                        trig = _row_first_str(row, cols, ("trigger_phrase", "trigger", "phrase", "shortcut", "name"))
                        cont = _row_first_raw_str(row, cols, ("content", "expansion", "replacement", "text", "body"))
                        if not trig or not cont.strip() or len(trig) > 200 or len(cont) > 10000:
                            continue
                        raw_snippets.append(
                            {"trigger_phrase": trig, "content": cont, "scope": _is_shared_row(row, cols)}
                        )

                # 3. Transforms (`Polish`) from DB tables
                for tbl_key in ("polish", "transforms", "prompts"):
                    actual_tbl = table_map.get(tbl_key)
                    if not actual_tbl:
                        continue
                    cols = _get_table_cols_map(wconn, actual_tbl)
                    where_sql = (
                        f"WHERE {_active_row_clause(cols['isdeleted'])}"
                        if "isdeleted" in cols
                        else ""
                    )
                    rows = wconn.execute(f"SELECT * FROM {_quote_ident(actual_tbl)} {where_sql}").fetchall()
                    for row in rows:
                        if "polishundone" in cols and row[cols["polishundone"]] is not None:
                            if _coerce_bool(row[cols["polishundone"]], False):
                                continue
                        instr = _row_first_raw_str(row, cols, ("system_prompt", "instruction", "prompt", "text")).strip()
                        pname = _row_first_str(row, cols, ("name", "promptname", "title"))
                        if not instr and (not pname or pname.lower() == "polish"):
                            continue
                        auto_collapsed = ""
                        if instr and (not pname or pname.lower() == "polish"):
                            auto_collapsed = " ".join(instr.split())
                            final_name = f"Wispr Polish: {auto_collapsed[:36]}"
                        else:
                            final_name = pname[:120]
                        hotkey_raw = _row_first_str(row, cols, ("hotkey", "shortcutkey", "shortcut"))
                        desc = _row_first_str(row, cols, ("description", "desc")) or "Imported from Wispr Flow"
                        t_entry: dict[str, Any] = {
                            "name": final_name,
                            "hotkey": _normalize_wispr_shortcut(hotkey_raw),
                            "description": desc[:500],
                            "system_prompt": (instr or desc or final_name)[:5000],
                        }
                        if auto_collapsed:
                            t_entry["_auto_polish_collapsed"] = auto_collapsed
                        raw_transforms.append(t_entry)

                # UserContext(polishPrompts)
                if "usercontext" in table_map:
                    actual_tbl = table_map["usercontext"]
                    cols = _get_table_cols_map(wconn, actual_tbl)
                    if "polishprompts" in cols:
                        where_sql = (
                            f"WHERE {_active_row_clause(cols['isdeleted'])}"
                            if "isdeleted" in cols
                            else ""
                        )
                        for row in wconn.execute(f"SELECT * FROM {_quote_ident(actual_tbl)} {where_sql}").fetchall():
                            raw_transforms.extend(
                                _extract_polish_entries_from_obj(row[cols["polishprompts"]], "Wispr UserContext")
                            )

                # 4. Scratchpad (`Notes`)
                for tbl_key in ("notes", "scratchpad"):
                    actual_tbl = table_map.get(tbl_key)
                    if not actual_tbl:
                        continue
                    cols = _get_table_cols_map(wconn, actual_tbl)
                    where_sql = (
                        f"WHERE {_active_row_clause(cols['isdeleted'])}"
                        if "isdeleted" in cols
                        else ""
                    )
                    rows = wconn.execute(f"SELECT * FROM {_quote_ident(actual_tbl)} {where_sql}").fetchall()
                    for row in rows:
                        title = _row_first_str(row, cols, ("title", "name", "heading"))
                        content = _row_first_raw_str(
                            row, cols, ("content", "body", "text", "contentpreview", "searchablecontent")
                        )
                        if not title.strip() and not content.strip():
                            continue
                        pinned = False
                        for pkey in ("pinned", "ispinned"):
                            if pkey in cols and row[cols[pkey]] is not None:
                                pinned = _coerce_bool(row[cols[pkey]], False)
                                break
                        ts_raw = None
                        for tkey in ("created_at", "createdat", "timestamp", "updated_at", "updatedat"):
                            if tkey in cols and row[cols[tkey]] is not None:
                                ts_raw = row[cols[tkey]]
                                break
                        created_iso = _normalize_wispr_timestamp(ts_raw)
                        upd_raw = None
                        for ukey in ("updated_at", "updatedat", "modified_at", "timestamp", "created_at", "createdat"):
                            if ukey in cols and row[cols[ukey]] is not None:
                                upd_raw = row[cols[ukey]]
                                break
                        updated_iso = _normalize_wispr_timestamp(upd_raw) if upd_raw is not None else created_iso
                        raw_scratchpad.append(
                            {
                                "title": title[:200],
                                "content": content[:50000],
                                "pinned": pinned,
                                "created_at": created_iso,
                                "updated_at": updated_iso,
                            }
                        )

                # 5. History (`History`) — deterministic ORDER BY timestamp DESC + max_history slice
                for tbl_key in ("history", "transcripts", "dictations"):
                    actual_tbl = table_map.get(tbl_key)
                    if not actual_tbl:
                        continue
                    cols = _get_table_cols_map(wconn, actual_tbl)
                    where_sql = (
                        f"WHERE {_active_row_clause(cols['isdeleted'])}"
                        if "isdeleted" in cols
                        else ""
                    )
                    ts_col = None
                    for tkey in ("timestamp", "created_at", "createdat", "updated_at", "modified_at"):
                        if tkey in cols:
                            ts_col = cols[tkey]
                            break
                    order_sql = f"ORDER BY {_quote_ident(ts_col)} DESC, rowid DESC" if ts_col else "ORDER BY rowid DESC"
                    rows = wconn.execute(f"SELECT * FROM {_quote_ident(actual_tbl)} {where_sql} {order_sql}").fetchall()
                    for row in rows:
                        if len(raw_history) >= max_history:
                            break
                        raw_t = _row_first_raw_str(row, cols, ("raw_text", "asrtext", "defaultasrtext", "formattedtext")).strip()
                        clean_t = _row_first_raw_str(
                            row, cols, ("cleaned_text", "editedtext", "formattedtext", "pastedtext", "asrtext")
                        ).strip()
                        if not raw_t and not clean_t:
                            continue
                        if not raw_t:
                            raw_t = clean_t
                        if not clean_t:
                            clean_t = raw_t

                        app_name = _row_first_str(row, cols, ("app_name", "app"))
                        win_title = _row_first_str(row, cols, ("window_title", "title"))
                        if not win_title and "url" in cols:
                            u_val = str(row[cols["url"]] or "").strip()
                            if u_val and u_val.lower() != "unknown":
                                win_title = u_val

                        explicit_cat = _row_first_str(row, cols, ("category",))
                        if explicit_cat:
                            category = explicit_cat
                        else:
                            derived_cat, _, _ = context_engine.resolve_category_and_mode(
                                process_name="",
                                window_title=win_title,
                                app_name=app_name,
                            )
                            if derived_cat == "Other" and (not app_name or app_name.lower() == "wispr flow"):
                                style_cat = _normalize_style_bucket_category(config_summary.get("personalization_styles", {}))
                                category = style_cat
                            else:
                                category = derived_cat

                        fixes_cnt = _row_first_int(row, cols, ("fixes_count", "numwordscorrected")) or 0
                        dict_fixes_cnt = _row_first_int(row, cols, ("dict_fixes_count", "numdictionaryreplacements")) or 0

                        lang_raw: Any = None
                        for lkey in ("language", "lang", "locale", "languages"):
                            if lkey in cols and row[cols[lkey]] is not None:
                                lang_raw = row[cols[lkey]]
                                break
                        language = _normalize_wispr_language(lang_raw)

                        dev_raw = _row_first_str(row, cols, ("source_device", "platform", "device")).lower()
                        source_device = "mobile" if dev_raw in ("ios", "android", "mobile", "phone", "pwa") else "desktop"

                        dur_ms = _row_first_int(row, cols, ("duration_ms",))
                        if dur_ms is None:
                            if "duration" in cols and row[cols["duration"]] is not None:
                                try:
                                    dur_ms = max(0, int(round(float(row[cols["duration"]]) * 1000.0)))
                                except (ValueError, TypeError):
                                    dur_ms = 0
                            else:
                                dur_ms = 0

                        lat_ms = _row_first_int(row, cols, ("latency_ms",))
                        if lat_ms is None:
                            lat_ms = max(0, _row_first_int(row, cols, ("e2elatency",)) or 0)

                        w_cnt = _row_first_int(row, cols, ("word_count", "numwords"))
                        if w_cnt is None or w_cnt < 0:
                            w_cnt = len(clean_t.split())

                        ts_raw = None
                        for tkey in ("timestamp", "created_at", "createdat", "updated_at", "modified_at"):
                            if tkey in cols and row[cols[tkey]] is not None:
                                ts_raw = row[cols[tkey]]
                                break
                        created_iso = _normalize_wispr_timestamp(ts_raw)

                        raw_history.append(
                            {
                                "raw_text": raw_t,
                                "cleaned_text": clean_t,
                                "app_name": app_name,
                                "window_title": win_title,
                                "category": category,
                                "mode_name": "",
                                "transform_used": "",
                                "intent": "dictate",
                                "engine": "wispr-import",
                                "language": language,
                                "word_count": int(w_cnt),
                                "duration_ms": int(dur_ms),
                                "latency_ms": int(lat_ms),
                                "source_device": source_device,
                                "fixes_count": int(fixes_cnt),
                                "dict_fixes_count": int(dict_fixes_cnt),
                                "created_at": created_iso,
                            }
                        )
        except (sqlite3.Error, OSError) as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Unable to read Wispr Flow SQLite database read-only: {exc}",
            ) from exc

    # Config-based Polish transforms
    if config_raw:
        prefs = config_raw.get("prefs") if isinstance(config_raw.get("prefs"), dict) else config_raw
        user_prefs = prefs.get("user") if isinstance(prefs.get("user"), dict) else {}
        ctx_prefs = prefs.get("context") if isinstance(prefs.get("context"), dict) else {}
        polish_instr = user_prefs.get("polishInstructions")
        if isinstance(polish_instr, dict) and "custom" in polish_instr:
            raw_transforms.extend(
                _extract_polish_entries_from_obj(polish_instr.get("custom"), "Wispr config.json")
            )
        elif polish_instr is not None and not isinstance(polish_instr, dict):
            raw_transforms.extend(_extract_polish_entries_from_obj(polish_instr, "Wispr config.json"))
        if "polishPrompts" in ctx_prefs:
            raw_transforms.extend(
                _extract_polish_entries_from_obj(ctx_prefs.get("polishPrompts"), "Wispr config.json")
            )

    # Deduplicate against existing XoProse DB + intra-batch consistently for preview and apply
    with database.get_connection() as xconn:
        existing_dict = {
            (
                str(r["spoken_alias"]).strip().lower(),
                str(r["canonical"]).strip().lower(),
                str(r["scope"]).strip().lower(),
            )
            for r in xconn.execute("SELECT spoken_alias, canonical, scope FROM dictionary").fetchall()
        }
        existing_snips = {
            str(r["trigger_phrase"]).strip().lower()
            for r in xconn.execute("SELECT trigger_phrase FROM snippets").fetchall()
        }
        existing_transform_rows = xconn.execute("SELECT name, system_prompt FROM transforms").fetchall()
        existing_transforms = {
            str(r["name"]).strip().lower() for r in existing_transform_rows
        }
        existing_transform_prompts = {
            str(r["name"]).strip().lower(): str(r["system_prompt"] or "").strip()
            for r in existing_transform_rows
        }
        existing_scratchpad = {
            (str(r["title"]).strip().lower(), str(r["content"]).strip())
            for r in xconn.execute("SELECT title, content FROM scratchpad").fetchall()
        }
        existing_history = {
            (
                str(r["raw_text"]).strip(),
                str(r["cleaned_text"]).strip(),
                str(r["created_at"]).strip(),
            )
            for r in xconn.execute("SELECT raw_text, cleaned_text, created_at FROM history").fetchall()
        }

    def _dedup_bucket(
        items: list[dict[str, Any]],
        existing_keys: set[Any],
        key_fn: Any,
        sample_fn: Any,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        seen: set[Any] = set()
        new_items: list[dict[str, Any]] = []
        dup_items: list[dict[str, Any]] = []
        for item in items:
            k = key_fn(item)
            if k in existing_keys or k in seen:
                dup_items.append(item)
            else:
                seen.add(k)
                new_items.append(item)
        samples = [sample_fn(it) for it in new_items[:5]]
        if len(samples) < 5:
            for it in dup_items:
                samples.append(sample_fn(it))
                if len(samples) >= 5:
                    break
        summary = {
            "total_found": len(items),
            "new_count": len(new_items),
            "duplicate_count": len(dup_items),
            "samples": samples,
        }
        return summary, new_items

    dict_summary, new_dict = _dedup_bucket(
        raw_dict,
        existing_dict,
        lambda it: (it["spoken_alias"].strip().lower(), it["canonical"].strip().lower(), it["scope"].lower()),
        lambda it: {
            "spoken_alias": it["spoken_alias"],
            "canonical": it["canonical"],
            "scope": it["scope"],
            "auto_learned": bool(it["auto_learned"]),
        },
    )
    snip_summary, new_snips = _dedup_bucket(
        raw_snippets,
        existing_snips,
        lambda it: it["trigger_phrase"].strip().lower(),
        lambda it: {
            "trigger_phrase": it["trigger_phrase"],
            "content": it["content"],
            "scope": it["scope"],
        },
    )
    # Disambiguate colliding auto-derived 'Wispr Polish: ...' names when instructions differ
    prompts_by_auto_base: dict[str, set[str]] = {}
    for it in raw_transforms:
        if "_auto_polish_collapsed" in it:
            base_low = it["name"].strip().lower()
            bucket = prompts_by_auto_base.setdefault(base_low, set())
            bucket.add(it["system_prompt"].strip())
            if base_low in existing_transform_prompts:
                bucket.add(existing_transform_prompts[base_low])

    for it in raw_transforms:
        collapsed = it.pop("_auto_polish_collapsed", None)
        if collapsed is not None:
            base_low = it["name"].strip().lower()
            if len(prompts_by_auto_base.get(base_low, set())) > 1:
                short_hash = hashlib.sha256(collapsed.encode("utf-8")).hexdigest()[:6]
                it["name"] = f"Wispr Polish: {collapsed[:36]} ({short_hash})"

    trans_summary, new_trans = _dedup_bucket(
        raw_transforms,
        existing_transforms,
        lambda it: it["name"].strip().lower(),
        lambda it: {
            "name": it["name"],
            "hotkey": it["hotkey"],
            "description": it["description"],
            "system_prompt": it["system_prompt"],
        },
    )
    scratch_summary, new_scratch = _dedup_bucket(
        raw_scratchpad,
        existing_scratchpad,
        lambda it: (it["title"].strip().lower(), it["content"].strip()),
        lambda it: {
            "title": it["title"],
            "content": it["content"],
            "pinned": bool(it["pinned"]),
            "created_at": it["created_at"],
        },
    )
    hist_summary, new_hist = _dedup_bucket(
        raw_history,
        existing_history,
        lambda it: (it["raw_text"].strip(), it["cleaned_text"].strip(), it["created_at"]),
        lambda it: {
            "raw_text": it["raw_text"],
            "cleaned_text": it["cleaned_text"],
            "app_name": it["app_name"],
            "category": it["category"],
            "language": it["language"],
            "word_count": it["word_count"],
            "source_device": it["source_device"],
            "created_at": it["created_at"],
        },
    )

    return {
        "detected": True,
        "status": "ready",
        "message": "Wispr Flow data inspected read-only. Review detected items before importing.",
        "read_only": True,
        "wispr_dir": str(base_dir),
        "db_path": str(resolved_db),
        "config_path": str(resolved_config),
        "tables_found": tables_found,
        "categories": {
            "dictionary": dict_summary,
            "snippets": snip_summary,
            "transforms": trans_summary,
            "scratchpad": scratch_summary,
            "history": hist_summary,
        },
        "config_summary": config_summary,
        "warnings": warnings,
        "_new_items": {
            "dictionary": new_dict,
            "snippets": new_snips,
            "transforms": new_trans,
            "scratchpad": new_scratch,
            "history": new_hist,
        },
    }


def preview_wispr_import(payload: WisprImportPreviewRequest) -> dict[str, Any]:
    """Return read-only Wispr Flow preview payload (without private _new_items)."""
    snap = _extract_wispr_snapshot(
        wispr_dir=payload.wispr_dir,
        db_path=payload.db_path,
        config_path=payload.config_path,
        max_history=payload.max_history,
    )
    snap.pop("_new_items", None)
    return snap


def apply_wispr_import(payload: WisprImportApplyRequest) -> dict[str, Any]:
    """Apply selective read-only Wispr Flow import into xoprose.db inside a single BEGIN IMMEDIATE transaction."""
    snap = _extract_wispr_snapshot(
        wispr_dir=payload.wispr_dir,
        db_path=payload.db_path,
        config_path=payload.config_path,
        max_history=payload.max_history,
    )
    warnings = list(snap["warnings"])
    cats = snap["categories"]
    new_items = snap["_new_items"]

    imported: dict[str, int] = {
        "dictionary": 0,
        "snippets": 0,
        "transforms": 0,
        "scratchpad": 0,
        "history": 0,
    }
    skipped_duplicates: dict[str, int] = {
        "dictionary": cats["dictionary"]["duplicate_count"] if payload.include_dictionary else 0,
        "snippets": cats["snippets"]["duplicate_count"] if payload.include_snippets else 0,
        "transforms": cats["transforms"]["duplicate_count"] if payload.include_transforms else 0,
        "scratchpad": cats["scratchpad"]["duplicate_count"] if payload.include_scratchpad else 0,
        "history": cats["history"]["duplicate_count"] if payload.include_history else 0,
    }

    if snap["detected"]:
        with database.get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")

            # Re-verify current DB keys under BEGIN IMMEDIATE lock to stay 100% race/IntegrityError-safe
            if payload.include_dictionary and new_items["dictionary"]:
                existing_dict = {
                    (
                        str(r["spoken_alias"]).strip().lower(),
                        str(r["canonical"]).strip().lower(),
                        str(r["scope"]).strip().lower(),
                    )
                    for r in conn.execute("SELECT spoken_alias, canonical, scope FROM dictionary").fetchall()
                }
                for it in new_items["dictionary"]:
                    k = (
                        it["spoken_alias"].strip().lower(),
                        it["canonical"].strip().lower(),
                        it["scope"].lower(),
                    )
                    if k in existing_dict:
                        skipped_duplicates["dictionary"] += 1
                        continue
                    existing_dict.add(k)
                    conn.execute(
                        """
                        INSERT INTO dictionary (spoken_alias, canonical, scope, auto_learned)
                        VALUES (?, ?, ?, ?)
                        """,
                        (it["spoken_alias"], it["canonical"], it["scope"], int(bool(it["auto_learned"]))),
                    )
                    imported["dictionary"] += 1

            if payload.include_snippets and new_items["snippets"]:
                existing_snips = {
                    str(r["trigger_phrase"]).strip().lower()
                    for r in conn.execute("SELECT trigger_phrase FROM snippets").fetchall()
                }
                for it in new_items["snippets"]:
                    k = it["trigger_phrase"].strip().lower()
                    if k in existing_snips:
                        skipped_duplicates["snippets"] += 1
                        continue
                    existing_snips.add(k)
                    conn.execute(
                        "INSERT INTO snippets (trigger_phrase, content, scope) VALUES (?, ?, ?)",
                        (it["trigger_phrase"], it["content"], it["scope"]),
                    )
                    imported["snippets"] += 1

            if payload.include_transforms and new_items["transforms"]:
                existing_trans = {
                    str(r["name"]).strip().lower()
                    for r in conn.execute("SELECT name FROM transforms").fetchall()
                }
                claimed_hotkeys: set[str] = set()
                for it in new_items["transforms"]:
                    k = it["name"].strip().lower()
                    if k in existing_trans:
                        skipped_duplicates["transforms"] += 1
                        continue
                    existing_trans.add(k)
                    safe_hotkey, hk_warn = _normalize_hotkey_in_conn(
                        conn,
                        it.get("hotkey", ""),
                        claimed_hotkeys=claimed_hotkeys,
                    )
                    if hk_warn:
                        warnings.append(f"Transform '{it['name']}': {hk_warn}")
                    conn.execute(
                        """
                        INSERT INTO transforms (name, hotkey, description, system_prompt, is_default, enabled)
                        VALUES (?, ?, ?, ?, 0, 1)
                        """,
                        (it["name"], safe_hotkey, it["description"], it["system_prompt"]),
                    )
                    imported["transforms"] += 1

            if payload.include_scratchpad and new_items["scratchpad"]:
                existing_scratch = {
                    (str(r["title"]).strip().lower(), str(r["content"]).strip())
                    for r in conn.execute("SELECT title, content FROM scratchpad").fetchall()
                }
                for it in new_items["scratchpad"]:
                    k = (it["title"].strip().lower(), it["content"].strip())
                    if k in existing_scratch:
                        skipped_duplicates["scratchpad"] += 1
                        continue
                    existing_scratch.add(k)
                    conn.execute(
                        """
                        INSERT INTO scratchpad (title, content, pinned, created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            it["title"],
                            it["content"],
                            int(bool(it["pinned"])),
                            it["created_at"],
                            it["updated_at"],
                        ),
                    )
                    imported["scratchpad"] += 1

            if payload.include_history and new_items["history"]:
                existing_hist = {
                    (str(r["raw_text"]).strip(), str(r["cleaned_text"]).strip(), str(r["created_at"]).strip())
                    for r in conn.execute("SELECT raw_text, cleaned_text, created_at FROM history").fetchall()
                }
                for it in new_items["history"]:
                    k = (it["raw_text"].strip(), it["cleaned_text"].strip(), it["created_at"])
                    if k in existing_hist:
                        skipped_duplicates["history"] += 1
                        continue
                    existing_hist.add(k)
                    conn.execute(
                        """
                        INSERT INTO history (
                            raw_text, cleaned_text, app_name, window_title, category,
                            mode_name, transform_used, intent, engine, language,
                            word_count, duration_ms, latency_ms, source_device,
                            fixes_count, dict_fixes_count, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            it["raw_text"],
                            it["cleaned_text"],
                            it["app_name"],
                            it["window_title"],
                            it["category"],
                            it["mode_name"],
                            it["transform_used"],
                            it["intent"],
                            it["engine"],
                            it["language"],
                            it["word_count"],
                            it["duration_ms"],
                            it["latency_ms"],
                            it["source_device"],
                            it["fixes_count"],
                            it["dict_fixes_count"],
                            it["created_at"],
                        ),
                    )
                    imported["history"] += 1

            conn.commit()
    else:
        warnings.append(snap["message"])

    total_imported = sum(imported.values())
    total_skipped = sum(skipped_duplicates.values())
    return {
        "ok": True,
        "read_only": True,
        "imported": imported,
        "skipped_duplicates": skipped_duplicates,
        "total_imported": total_imported,
        "total_skipped": total_skipped,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# Shareable Context Packs (Export & Import)
# ---------------------------------------------------------------------------


def export_context_pack(
    *,
    scope: str = "all",
    include_modes: bool = True,
    include_transforms: bool = True,
    name: str = "XoProse Context Pack",
) -> dict[str, Any]:
    """Export Dictionary, Snippets, Style Modes, and Transforms as a portable JSON bundle."""
    scope_clean = scope.strip().lower()
    with database.get_connection() as conn:
        if scope_clean in ("personal", "shared"):
            dict_rows = conn.execute(
                "SELECT spoken_alias, canonical, scope, auto_learned FROM dictionary WHERE LOWER(scope) = LOWER(?) ORDER BY id ASC",
                (scope_clean,),
            ).fetchall()
            snip_rows = conn.execute(
                "SELECT trigger_phrase, content, scope FROM snippets WHERE LOWER(scope) = LOWER(?) ORDER BY id ASC",
                (scope_clean,),
            ).fetchall()
        else:
            dict_rows = conn.execute(
                "SELECT spoken_alias, canonical, scope, auto_learned FROM dictionary ORDER BY id ASC"
            ).fetchall()
            snip_rows = conn.execute(
                "SELECT trigger_phrase, content, scope FROM snippets ORDER BY id ASC"
            ).fetchall()

        mode_rows = (
            conn.execute(
                "SELECT name, category, app_match, tone, system_prompt, local_only, enabled FROM modes ORDER BY id ASC"
            ).fetchall()
            if include_modes
            else []
        )
        trans_rows = (
            conn.execute(
                "SELECT name, hotkey, description, system_prompt, is_default, enabled FROM transforms ORDER BY id ASC"
            ).fetchall()
            if include_transforms
            else []
        )

    return {
        "schema_version": 1,
        "app": database.APP_NAME,
        "name": name.strip() or "XoProse Context Pack",
        "exported_at": utc_now_iso(),
        "scope": scope_clean if scope_clean in ("personal", "shared") else "all",
        "dictionary": [
            {
                "spoken_alias": str(r["spoken_alias"]),
                "canonical": str(r["canonical"]),
                "scope": str(r["scope"]),
                "auto_learned": bool(r["auto_learned"]),
            }
            for r in dict_rows
        ],
        "snippets": [
            {
                "trigger_phrase": str(r["trigger_phrase"]),
                "content": str(r["content"]),
                "scope": str(r["scope"]),
            }
            for r in snip_rows
        ],
        "modes": [
            {
                "name": str(r["name"]),
                "category": str(r["category"]),
                "app_match": str(r["app_match"]),
                "tone": str(r["tone"]),
                "system_prompt": str(r["system_prompt"]),
                "local_only": bool(r["local_only"]),
                "enabled": bool(r["enabled"]),
            }
            for r in mode_rows
        ],
        "transforms": [
            {
                "name": str(r["name"]),
                "hotkey": str(r["hotkey"]),
                "description": str(r["description"]),
                "system_prompt": str(r["system_prompt"]),
                "is_default": bool(r["is_default"]),
                "enabled": bool(r["enabled"]),
            }
            for r in trans_rows
        ],
    }


def import_context_pack(payload: ContextPackImportRequest) -> dict[str, Any]:
    """Validate and import a JSON Context Pack inside a single BEGIN IMMEDIATE transaction."""
    has_included_entries = any(
        [
            payload.include_dictionary and len(payload.dictionary) > 0,
            payload.include_snippets and len(payload.snippets) > 0,
            payload.include_modes and len(payload.modes) > 0,
            payload.include_transforms and len(payload.transforms) > 0,
        ]
    )
    if not has_included_entries:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Context pack contains no included dictionary, snippets, modes, or transforms.",
        )

    warnings: list[str] = []
    imported = {"dictionary": 0, "snippets": 0, "modes": 0, "transforms": 0}
    updated = {"dictionary": 0, "snippets": 0, "modes": 0, "transforms": 0}
    skipped = {"dictionary": 0, "snippets": 0, "modes": 0, "transforms": 0}

    settings_changed = False
    all_settings: dict[str, Any] = {}

    with database.get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")

        # 1. Dictionary
        if payload.include_dictionary and payload.dictionary:
            existing_dict = {
                (
                    str(r["spoken_alias"]).strip().lower(),
                    str(r["canonical"]).strip().lower(),
                    str(r["scope"]).strip().lower(),
                )
                for r in conn.execute("SELECT spoken_alias, canonical, scope FROM dictionary").fetchall()
            }
            for idx, raw_row in enumerate(payload.dictionary, start=1):
                try:
                    entry = ContextPackDictionaryEntry.model_validate(raw_row)
                except ValidationError as exc:
                    warnings.append(f"Dictionary entry #{idx} skipped: {exc.errors()[0]['msg']}")
                    continue
                alias = entry.spoken_alias.strip()
                canon = entry.canonical.strip()
                if not alias or not canon:
                    warnings.append(f"Dictionary entry #{idx} skipped: spoken_alias/canonical must not be blank.")
                    continue
                k = (alias.lower(), canon.lower(), entry.scope.lower())
                if k in existing_dict:
                    skipped["dictionary"] += 1
                    continue
                existing_dict.add(k)
                conn.execute(
                    """
                    INSERT INTO dictionary (spoken_alias, canonical, scope, auto_learned)
                    VALUES (?, ?, ?, ?)
                    """,
                    (alias, canon, entry.scope, int(bool(entry.auto_learned))),
                )
                imported["dictionary"] += 1

        # 2. Snippets
        if payload.include_snippets and payload.snippets:
            existing_snips = {
                str(r["trigger_phrase"]).strip().lower(): int(r["id"])
                for r in conn.execute("SELECT id, trigger_phrase FROM snippets").fetchall()
            }
            seen_snip_batch: set[str] = set()
            for idx, raw_row in enumerate(payload.snippets, start=1):
                try:
                    entry = ContextPackSnippetEntry.model_validate(raw_row)
                except ValidationError as exc:
                    warnings.append(f"Snippet entry #{idx} skipped: {exc.errors()[0]['msg']}")
                    continue
                trig = entry.trigger_phrase.strip()
                if not trig or not entry.content.strip():
                    warnings.append(f"Snippet entry #{idx} skipped: trigger_phrase/content must not be blank.")
                    continue
                k = trig.lower()
                if k in seen_snip_batch:
                    skipped["snippets"] += 1
                    continue
                seen_snip_batch.add(k)
                existing_id = existing_snips.get(k)
                if existing_id is not None:
                    if payload.overwrite_existing:
                        conn.execute(
                            "UPDATE snippets SET content = ?, scope = ? WHERE id = ?",
                            (entry.content, entry.scope, existing_id),
                        )
                        updated["snippets"] += 1
                    else:
                        skipped["snippets"] += 1
                    continue
                cur = conn.execute(
                    "INSERT INTO snippets (trigger_phrase, content, scope) VALUES (?, ?, ?)",
                    (trig, entry.content, entry.scope),
                )
                existing_snips[k] = int(cur.lastrowid or 0)
                imported["snippets"] += 1

        # 3. Style Modes
        if payload.include_modes and payload.modes:
            existing_modes = {
                str(r["name"]).strip().lower(): dict(r)
                for r in conn.execute("SELECT * FROM modes").fetchall()
            }
            seen_mode_batch: set[str] = set()
            for idx, raw_row in enumerate(payload.modes, start=1):
                try:
                    entry = ContextPackModeEntry.model_validate(raw_row)
                except ValidationError as exc:
                    warnings.append(f"Mode entry #{idx} skipped: {exc.errors()[0]['msg']}")
                    continue
                mname = entry.name.strip()
                mcat = entry.category.strip() or "Other"
                mtone = entry.tone.strip() or "casual"
                if not mname:
                    warnings.append(f"Mode entry #{idx} skipped: name must not be blank.")
                    continue
                k = mname.lower()
                if k in seen_mode_batch:
                    skipped["modes"] += 1
                    continue
                seen_mode_batch.add(k)
                existing_row = existing_modes.get(k)
                if existing_row is not None:
                    if payload.overwrite_existing:
                        is_default_mode = str(existing_row["name"]) in database.DEFAULT_MODE_NAMES
                        next_cat = str(existing_row["category"]) if is_default_mode else mcat
                        conn.execute(
                            """
                            UPDATE modes
                            SET category = ?, app_match = ?, tone = ?, system_prompt = ?, local_only = ?, enabled = ?
                            WHERE id = ?
                            """,
                            (
                                next_cat,
                                _normalize_app_match(entry.app_match),
                                mtone,
                                entry.system_prompt,
                                int(bool(entry.local_only)),
                                int(bool(entry.enabled)),
                                existing_row["id"],
                            ),
                        )
                        updated["modes"] += 1
                    else:
                        skipped["modes"] += 1
                    continue
                cur = conn.execute(
                    """
                    INSERT INTO modes (name, category, app_match, tone, system_prompt, local_only, enabled)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        mname,
                        mcat,
                        _normalize_app_match(entry.app_match),
                        mtone,
                        entry.system_prompt,
                        int(bool(entry.local_only)),
                        int(bool(entry.enabled)),
                    ),
                )
                existing_modes[k] = {"id": int(cur.lastrowid or 0), "name": mname, "category": mcat}
                imported["modes"] += 1

        # 4. Transforms (with hotkey validation, intra-batch tracking & auto_apply_transform referential sync)
        if payload.include_transforms and payload.transforms:
            existing_trans = {
                str(r["name"]).strip().lower(): dict(r)
                for r in conn.execute("SELECT * FROM transforms").fetchall()
            }
            seen_trans_batch: set[str] = set()
            claimed_hotkeys: set[str] = set()

            validated_entries: list[ContextPackTransformEntry] = []
            overwritten_ids: set[int] = set()
            for idx, raw_row in enumerate(payload.transforms, start=1):
                try:
                    entry = ContextPackTransformEntry.model_validate(raw_row)
                except ValidationError as exc:
                    warnings.append(f"Transform entry #{idx} skipped: {exc.errors()[0]['msg']}")
                    continue
                tname = entry.name.strip()
                if not tname or not entry.system_prompt.strip():
                    warnings.append(f"Transform entry #{idx} skipped: name and system_prompt must not be blank.")
                    continue
                k = tname.lower()
                if k in seen_trans_batch:
                    skipped["transforms"] += 1
                    continue
                seen_trans_batch.add(k)
                validated_entries.append(entry)
                if payload.overwrite_existing and k in existing_trans:
                    overwritten_ids.add(int(existing_trans[k]["id"]))

            auto_row = conn.execute("SELECT value FROM settings WHERE key = 'auto_apply_transform'").fetchone()
            current_auto = str(json.loads(auto_row["value"]) if auto_row is not None else "" or "").strip()

            for entry in validated_entries:
                tname = entry.name.strip()
                k = tname.lower()
                existing_row = existing_trans.get(k)
                if existing_row is not None:
                    if payload.overwrite_existing:
                        safe_hotkey, hk_warn = _normalize_hotkey_in_conn(
                            conn,
                            entry.hotkey,
                            ignore_ids=overwritten_ids,
                            claimed_hotkeys=claimed_hotkeys,
                        )
                        if hk_warn:
                            warnings.append(f"Transform '{tname}': {hk_warn}")
                        conn.execute(
                            """
                            UPDATE transforms
                            SET hotkey = ?, description = ?, system_prompt = ?, enabled = ?
                            WHERE id = ?
                            """,
                            (
                                safe_hotkey,
                                entry.description.strip(),
                                entry.system_prompt,
                                int(bool(entry.enabled)),
                                existing_row["id"],
                            ),
                        )
                        updated["transforms"] += 1
                        if not entry.enabled and current_auto and current_auto.lower() == str(existing_row["name"]).lower():
                            conn.execute(
                                """
                                INSERT INTO settings (key, value, updated_at)
                                VALUES ('auto_apply_transform', '""', strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
                                ON CONFLICT(key) DO UPDATE SET
                                    value = '""',
                                    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                                """
                            )
                            current_auto = ""
                            settings_changed = True
                    else:
                        skipped["transforms"] += 1
                    continue

                safe_hotkey, hk_warn = _normalize_hotkey_in_conn(
                    conn,
                    entry.hotkey,
                    ignore_ids=overwritten_ids,
                    claimed_hotkeys=claimed_hotkeys,
                )
                if hk_warn:
                    warnings.append(f"Transform '{tname}': {hk_warn}")
                cur = conn.execute(
                    """
                    INSERT INTO transforms (name, hotkey, description, system_prompt, is_default, enabled)
                    VALUES (?, ?, ?, ?, 0, ?)
                    """,
                    (
                        tname,
                        safe_hotkey,
                        entry.description.strip(),
                        entry.system_prompt,
                        int(bool(entry.enabled)),
                    ),
                )
                existing_trans[k] = {"id": int(cur.lastrowid or 0), "name": tname}
                imported["transforms"] += 1

            if settings_changed:
                s_rows = conn.execute("SELECT key, value FROM settings ORDER BY key").fetchall()
                all_settings = {r["key"]: json.loads(r["value"]) for r in s_rows}

        conn.commit()

    total_imported = sum(imported.values())
    total_updated = sum(updated.values())
    total_skipped = sum(skipped.values())
    transforms_changed = (imported["transforms"] + updated["transforms"]) > 0

    return {
        "result": {
            "ok": True,
            "imported": imported,
            "updated": updated,
            "skipped_duplicates": skipped,
            "total_imported": total_imported,
            "total_updated": total_updated,
            "total_skipped": total_skipped,
            "warnings": warnings,
        },
        "transforms_changed": transforms_changed,
        "settings_changed": settings_changed,
        "all_settings": all_settings,
    }
