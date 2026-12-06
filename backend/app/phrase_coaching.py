"""Extract recurring Spoken -> Recommended phrase pairs from dictation history."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import difflib
import re
import sqlite3
from typing import Any

_WORD_TOKEN_RE = re.compile(r"[A-Za-z0-9\u0600-\u06FF'’_-]+")

_FILLER_WORDS = {
    "um",
    "uh",
    "erm",
    "er",
    "ah",
    "eh",
    "hmm",
    "like",
    "basically",
    "literally",
    "actually",
    "honestly",
    "right",
    "so",
    "well",
    "yes",
    "yeah",
    "you know",
    "i mean",
    "kind of",
    "sort of",
}

_UK_US_PAIRS = {
    ("color", "colour"),
    ("favor", "favour"),
    ("behavior", "behaviour"),
    ("neighbor", "neighbour"),
    ("honor", "honour"),
    ("humor", "humour"),
    ("labor", "labour"),
    ("center", "centre"),
    ("meter", "metre"),
    ("theater", "theatre"),
    ("organize", "organise"),
    ("realize", "realise"),
    ("recognize", "recognise"),
    ("analyze", "analyse"),
    ("apologize", "apologise"),
    ("optimize", "optimise"),
    ("prioritize", "prioritise"),
    ("customize", "customise"),
    ("program", "programme"),
    ("canceled", "cancelled"),
    ("traveled", "travelled"),
    ("modeling", "modelling"),
    ("defense", "defence"),
    ("offense", "offence"),
    ("license", "licence"),
    ("practice", "practise"),
    ("catalog", "catalogue"),
    ("dialog", "dialogue"),
}


def _parse_created_date(raw_ts: str | None, offset_minutes: int) -> date | None:
    if not raw_ts:
        return None
    ts = str(raw_ts).strip()
    if not ts:
        return None
    try:
        if ts.endswith("Z"):
            ts = ts[:-1] + "+00:00"
        dt = datetime.fromisoformat(ts)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return (dt + timedelta(minutes=offset_minutes)).date()
    except ValueError:
        return None


def _classify_phrase(
    spoken_norm: str,
    refined_norm: str,
    spoken_len: int,
    refined_len: int,
    dict_pairs: set[tuple[str, str]],
) -> str:
    if not refined_norm:
        return "filler"
    if spoken_norm in _FILLER_WORDS and refined_len <= 1:
        return "filler"
    if (spoken_norm, refined_norm) in dict_pairs or (spoken_norm, refined_norm) in _UK_US_PAIRS:
        return "locale"
    if spoken_len > refined_len:
        return "conciseness"
    if spoken_len <= 2 and refined_len <= 2:
        return "word_choice"
    return "grammar_flow"


def build_phrase_coaching_report(
    conn: sqlite3.Connection,
    *,
    days: int = 30,
    offset_minutes: int = 0,
) -> dict[str, Any]:
    """Aggregate recurring Spoken -> Recommended phrase pairs with 7d trends and user status."""
    now_dt = datetime.now(timezone.utc) + timedelta(minutes=offset_minutes)
    today = now_dt.date()
    window_start = today - timedelta(days=days - 1)
    curr_7d_start = today - timedelta(days=6)
    prev_7d_start = today - timedelta(days=13)
    mastery_cutoff = today - timedelta(days=14)

    rows = conn.execute(
        """
        SELECT id, raw_text, cleaned_text, category, created_at
        FROM history
        ORDER BY id DESC
        """
    ).fetchall()

    dict_rows = conn.execute(
        "SELECT LOWER(TRIM(spoken_alias)) AS s, LOWER(TRIM(canonical)) AS c FROM dictionary"
    ).fetchall()
    dict_pairs: set[tuple[str, str]] = {(str(r["s"]), str(r["c"])) for r in dict_rows if r["s"] and r["c"]}

    status_rows = conn.execute("SELECT * FROM coaching_phrase_status").fetchall()
    status_by_key: dict[str, sqlite3.Row] = {str(r["phrase_key"]): r for r in status_rows}

    buckets: dict[str, dict[str, Any]] = {}

    for row in rows:
        raw_text = str(row["raw_text"] or "").strip()
        cleaned_text = str(row["cleaned_text"] or "").strip()
        if not raw_text or not cleaned_text or raw_text == cleaned_text:
            continue

        row_date = _parse_created_date(row["created_at"], offset_minutes)
        if row_date is None:
            continue
        in_window = row_date >= window_start
        in_curr_7d = row_date >= curr_7d_start
        in_prev_7d = prev_7d_start <= row_date < curr_7d_start
        if not (in_window or in_curr_7d or in_prev_7d):
            continue

        raw_orig = _WORD_TOKEN_RE.findall(raw_text)
        clean_orig = _WORD_TOKEN_RE.findall(cleaned_text)
        if not raw_orig or not clean_orig:
            continue
        if len(raw_orig) > 300 or len(clean_orig) > 300:
            continue

        raw_lower = [t.lower() for t in raw_orig]
        clean_lower = [t.lower() for t in clean_orig]
        matcher = difflib.SequenceMatcher(None, raw_lower, clean_lower, autojunk=False)

        seen_in_row: set[str] = set()
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag not in ("replace", "delete"):
                continue
            spoken_tokens = raw_orig[i1:i2]
            refined_tokens = clean_orig[j1:j2]
            if not spoken_tokens:
                continue
            if len(spoken_tokens) > 8 or len(refined_tokens) > 8:
                continue

            spoken_norm = " ".join(raw_lower[i1:i2]).strip()
            refined_norm = " ".join(clean_lower[j1:j2]).strip()
            if not spoken_norm or spoken_norm == refined_norm:
                continue
            if len(spoken_norm) < 2 and spoken_norm not in _FILLER_WORDS:
                continue

            phrase_key = f"{spoken_norm}=>{refined_norm}"
            if phrase_key in seen_in_row:
                continue
            seen_in_row.add(phrase_key)

            bucket = buckets.get(phrase_key)
            if bucket is None:
                bucket = {
                    "phrase_key": phrase_key,
                    "spoken_phrase": " ".join(spoken_tokens),
                    "recommended_phrase": " ".join(refined_tokens),
                    "spoken_norm": spoken_norm,
                    "refined_norm": refined_norm,
                    "category": _classify_phrase(
                        spoken_norm,
                        refined_norm,
                        len(spoken_tokens),
                        len(refined_tokens),
                        dict_pairs,
                    ),
                    "total_count": 0,
                    "current_7d_count": 0,
                    "previous_7d_count": 0,
                    "last_seen_date": row_date,
                    "last_seen_at": str(row["created_at"] or ""),
                    "examples": [],
                }
                buckets[phrase_key] = bucket

            if in_window:
                bucket["total_count"] += 1
            if in_curr_7d:
                bucket["current_7d_count"] += 1
            if in_prev_7d:
                bucket["previous_7d_count"] += 1

            if row_date > bucket["last_seen_date"]:
                bucket["last_seen_date"] = row_date
                bucket["last_seen_at"] = str(row["created_at"] or "")

            if len(bucket["examples"]) < 3:
                bucket["examples"].append(
                    {
                        "history_id": int(row["id"]),
                        "statement": raw_text,
                        "recommendation": cleaned_text,
                        "app_category": str(row["category"] or "Other"),
                        "created_at": str(row["created_at"] or ""),
                    }
                )

    items: list[dict[str, Any]] = []
    for phrase_key, bucket in buckets.items():
        if bucket["total_count"] == 0 and bucket["current_7d_count"] == 0 and bucket["previous_7d_count"] == 0:
            continue

        override = status_by_key.get(phrase_key)
        pinned = bool(override["pinned"]) if override is not None else False
        in_dict = (bucket["spoken_norm"], bucket["refined_norm"]) in dict_pairs
        promoted = (bool(override["promoted_to_dict"]) if override is not None else False) or in_dict

        curr_c = int(bucket["current_7d_count"])
        prev_c = int(bucket["previous_7d_count"])
        total_c = int(bucket["total_count"])

        auto_mastered = False
        if override is not None:
            effective_status = str(override["status"])
        elif curr_c == 0 and total_c >= 2 and bucket["last_seen_date"] <= mastery_cutoff:
            effective_status = "mastered"
            auto_mastered = True
        else:
            effective_status = "active"

        if curr_c > prev_c and prev_c == 0:
            trend = "new"
        elif curr_c > prev_c:
            trend = "rising"
        elif curr_c < prev_c:
            trend = "improving"
        else:
            trend = "steady"

        items.append(
            {
                "phrase_key": phrase_key,
                "spoken_phrase": bucket["spoken_phrase"],
                "recommended_phrase": bucket["recommended_phrase"],
                "category": bucket["category"],
                "total_count": total_c,
                "current_7d_count": curr_c,
                "previous_7d_count": prev_c,
                "trend": trend,
                "status": effective_status,
                "auto_mastered": auto_mastered,
                "pinned": pinned,
                "promoted_to_dict": promoted,
                "last_seen_at": bucket["last_seen_at"],
                "examples": bucket["examples"],
            }
        )

    items.sort(
        key=lambda x: (
            0 if x["pinned"] else 1,
            -int(x["current_7d_count"]),
            -int(x["total_count"]),
            x["spoken_phrase"].lower(),
        )
    )

    active_items = [it for it in items if it["status"] == "active"]
    mastered_items = [it for it in items if it["status"] == "mastered"]
    ignored_items = [it for it in items if it["status"] == "ignored"]

    focus_swaps = [
        {
            "phrase_key": it["phrase_key"],
            "spoken_phrase": it["spoken_phrase"],
            "recommended_phrase": it["recommended_phrase"],
            "category": it["category"],
            "current_7d_count": it["current_7d_count"],
            "total_count": it["total_count"],
            "pinned": it["pinned"],
        }
        for it in active_items[:3]
    ]

    return {
        "days": days,
        "total_active": len(active_items),
        "total_mastered": len(mastered_items),
        "total_ignored": len(ignored_items),
        "focus_swaps": focus_swaps,
        "items": items,
    }
