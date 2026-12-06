"""Frictionless local feedback signal capture: diff filtering, phonetic matching, and post-paste edit watching."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import difflib
import logging
from pathlib import Path
import re
import sys
import threading
import time
from typing import Any, Callable, Protocol

from app import database

logger = logging.getLogger(__name__)

_WORD_RE = re.compile(r"[\w\u0600-\u06FF'’#-]+", re.UNICODE)
_URDU_CHAR_RE = re.compile(r"[\u0600-\u06FF]")

DEFAULT_AUTO_PROMOTE_THRESHOLD = 2


@dataclass(slots=True)
class CorrectionCandidate:
    """A single heard -> corrected phrase pair extracted from a user edit."""

    heard_form: str
    corrected_form: str
    similarity: float
    cross_script: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _has_urdu_script(text: str) -> bool:
    return bool(_URDU_CHAR_RE.search(text))


def _is_latin_only(text: str) -> bool:
    return bool(re.search(r"[A-Za-z]", text)) and not _has_urdu_script(text)


def phonetic_skeleton(text: str) -> str:
    """Compute a lightweight Latin phonetic skeleton for accent/homophone comparison."""
    s = text.lower().strip()
    s = re.sub(r"[^a-z0-9]", "", s)
    if not s:
        return ""
    s = s.replace("ph", "f").replace("ck", "k").replace("qu", "kw").replace("x", "ks")
    s = re.sub(r"c([eiy])", r"s\1", s)
    s = s.replace("c", "k").replace("z", "s")
    # Collapse consecutive duplicate characters
    s = re.sub(r"(.)\1+", r"\1", s)
    # Keep first character, strip interior vowels
    if len(s) > 1:
        s = s[0] + re.sub(r"[aeiouyh]", "", s[1:])
    return s


def compute_correction_similarity(heard: str, corrected: str) -> tuple[float, bool]:
    """Return (similarity_score, is_cross_script) between heard and corrected phrases."""
    heard_clean = heard.strip()
    corrected_clean = corrected.strip()
    if not heard_clean or not corrected_clean:
        return 0.0, False

    cross_script = (
        (_is_latin_only(heard_clean) and _has_urdu_script(corrected_clean))
        or (_has_urdu_script(heard_clean) and _is_latin_only(corrected_clean))
    )
    if cross_script:
        # Cross-script (e.g. Romanized -> Urdu script) cannot be scored by Latin char ratio
        return 0.65, True

    char_ratio = difflib.SequenceMatcher(
        None, heard_clean.lower(), corrected_clean.lower()
    ).ratio()
    skel_a = phonetic_skeleton(heard_clean)
    skel_b = phonetic_skeleton(corrected_clean)
    skel_ratio = (
        difflib.SequenceMatcher(None, skel_a, skel_b).ratio()
        if skel_a and skel_b
        else 0.0
    )
    return round(max(char_ratio, skel_ratio), 4), False


def _is_valid_correction_pair(
    heard: str,
    corrected: str,
    *,
    sentence_similarity: float,
) -> tuple[bool, float, bool]:
    """Filter out unrelated rewrites while keeping misrecognitions, casing/spelling fixes, and cross-script fixes."""
    if heard == corrected:
        return False, 1.0, False

    # Pure casing/punctuation/hyphenation adjustment (e.g. "xoprose" -> "XoProse")
    if heard.lower() == corrected.lower():
        return True, 0.98, False

    score, cross_script = compute_correction_similarity(heard, corrected)
    if cross_script:
        return sentence_similarity >= 0.55, score, True

    char_ratio = difflib.SequenceMatcher(None, heard.lower(), corrected.lower()).ratio()
    skel_a = phonetic_skeleton(heard)
    skel_b = phonetic_skeleton(corrected)
    skel_ratio = (
        difflib.SequenceMatcher(None, skel_a, skel_b).ratio()
        if skel_a and skel_b
        else 0.0
    )

    # Require either strong character similarity (e.g. color -> colour) or strong phonetic match (e.g. zoe prose -> XoProse)
    passed = char_ratio >= 0.60 or skel_ratio >= 0.50
    return passed, score, False


def extract_correction_pairs(
    pasted_text: str,
    edited_text: str,
    *,
    max_span_words: int = 4,
    min_sentence_similarity: float = 0.45,
) -> list[CorrectionCandidate]:
    """Extract high-signal (heard_form, corrected_form) pairs from a user edit after paste."""
    pasted = pasted_text.strip()
    edited = edited_text.strip()
    if not pasted or not edited or pasted == edited:
        return []

    pasted_tokens = _WORD_RE.findall(pasted)
    edited_tokens = _WORD_RE.findall(edited)
    if not pasted_tokens or not edited_tokens:
        return []

    sentence_sim = difflib.SequenceMatcher(
        None,
        [t.lower() for t in pasted_tokens],
        [t.lower() for t in edited_tokens],
    ).ratio()
    if sentence_sim < min_sentence_similarity:
        # User substantially rewrote the text; not a reliable transcription correction signal
        return []

    matcher = difflib.SequenceMatcher(None, pasted_tokens, edited_tokens)
    candidates: list[CorrectionCandidate] = []
    seen: set[tuple[str, str]] = set()

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag != "replace":
            continue
        if (i2 - i1) > max_span_words or (j2 - j1) > max_span_words:
            continue

        heard = " ".join(pasted_tokens[i1:i2]).strip()
        corrected = " ".join(edited_tokens[j1:j2]).strip()
        if not heard or not corrected:
            continue

        ok, sim, cross_script = _is_valid_correction_pair(
            heard,
            corrected,
            sentence_similarity=sentence_sim,
        )
        if not ok:
            continue

        key = (heard.lower(), corrected)
        if key in seen:
            continue
        seen.add(key)
        candidates.append(
            CorrectionCandidate(
                heard_form=heard,
                corrected_form=corrected,
                similarity=sim,
                cross_script=cross_script,
            )
        )

    return candidates


def record_corrections(
    candidates: list[CorrectionCandidate],
    *,
    history_id: int | None = None,
    app_name: str = "",
    category: str = "Other",
    language: str = "en-GB",
    source: str = "auto_watch",
    auto_promote_threshold: int = DEFAULT_AUTO_PROMOTE_THRESHOLD,
    db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Persist correction candidates to SQLite and auto-promote repeated fixes to `dictionary`."""
    if not candidates:
        return []

    results: list[dict[str, Any]] = []
    with database.get_connection(db_path) as conn:
        for cand in candidates:
            conn.execute(
                """
                INSERT INTO correction_events (
                    history_id, heard_form, corrected_form, app_name, category,
                    language, source, similarity, occurrences, promoted_to_dict
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, 0)
                ON CONFLICT(heard_form, corrected_form, category, language) DO UPDATE SET
                    history_id = COALESCE(excluded.history_id, correction_events.history_id),
                    app_name = CASE WHEN excluded.app_name != '' THEN excluded.app_name ELSE correction_events.app_name END,
                    similarity = MAX(correction_events.similarity, excluded.similarity),
                    occurrences = correction_events.occurrences + 1,
                    last_seen_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                """,
                (
                    history_id,
                    cand.heard_form,
                    cand.corrected_form,
                    app_name,
                    category or "Other",
                    language or "en-GB",
                    source,
                    float(cand.similarity),
                ),
            )
            row = conn.execute(
                """
                SELECT * FROM correction_events
                WHERE heard_form = ? AND corrected_form = ? AND category = ? AND language = ?
                """,
                (cand.heard_form, cand.corrected_form, category or "Other", language or "en-GB"),
            ).fetchone()
            if row is None:
                continue

            event_dict = dict(row)
            if (
                auto_promote_threshold > 0
                and int(event_dict["occurrences"]) >= auto_promote_threshold
                and int(event_dict["promoted_to_dict"]) == 0
            ):
                conn.execute(
                    """
                    INSERT OR IGNORE INTO dictionary (spoken_alias, canonical, scope, auto_learned)
                    VALUES (?, ?, 'personal', 1)
                    """,
                    (cand.heard_form, cand.corrected_form),
                )
                conn.execute(
                    "UPDATE correction_events SET promoted_to_dict = 1 WHERE id = ?",
                    (event_dict["id"],),
                )
                event_dict["promoted_to_dict"] = 1

            results.append(event_dict)
        conn.commit()
    return results


def list_correction_events(
    *,
    limit: int = 100,
    promoted: bool | None = None,
    db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """List captured correction events ordered by frequency and recency."""
    query = "SELECT * FROM correction_events"
    params: list[Any] = []
    if promoted is not None:
        query += " WHERE promoted_to_dict = ?"
        params.append(1 if promoted else 0)
    query += " ORDER BY occurrences DESC, last_seen_at DESC LIMIT ?"
    params.append(max(1, min(int(limit), 500)))

    with database.get_connection(db_path) as conn:
        rows = conn.execute(query, params).fetchall()
    return [dict(r) for r in rows]


def promote_correction_event(event_id: int, db_path: Path | str | None = None) -> dict[str, Any] | None:
    """Explicitly promote a correction event into the personal dictionary."""
    with database.get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM correction_events WHERE id = ?", (event_id,)).fetchone()
        if row is None:
            return None
        conn.execute(
            """
            INSERT OR IGNORE INTO dictionary (spoken_alias, canonical, scope, auto_learned)
            VALUES (?, ?, 'personal', 1)
            """,
            (row["heard_form"], row["corrected_form"]),
        )
        conn.execute(
            "UPDATE correction_events SET promoted_to_dict = 1 WHERE id = ?",
            (event_id,),
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM correction_events WHERE id = ?", (event_id,)).fetchone()
    return dict(updated) if updated is not None else None


class WindowTextReader(Protocol):
    """Abstraction for reading text from the active/target window after auto-paste."""

    def read_window_text(self, hwnd: int) -> str | None: ...


class WindowsTextReader:
    """Best-effort Windows focused-control text reader via Win32 WM_GETTEXT."""

    WM_GETTEXT = 0x000D
    WM_GETTEXTLENGTH = 0x000E

    def read_window_text(self, hwnd: int) -> str | None:
        if sys.platform != "win32" or hwnd <= 0:
            return None
        try:
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            fg = int(user32.GetForegroundWindow() or 0)
            if fg != hwnd:
                return None

            tid = user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), None)
            if not tid:
                return None

            # Attach thread input briefly to query GetFocus() on the target window
            cur_tid = ctypes.windll.kernel32.GetCurrentThreadId()
            attached = False
            focus_hwnd = hwnd
            if tid != cur_tid:
                attached = bool(user32.AttachThreadInput(cur_tid, tid, True))
            try:
                focused = int(user32.GetFocus() or 0)
                if focused > 0:
                    focus_hwnd = focused
            finally:
                if attached:
                    user32.AttachThreadInput(cur_tid, tid, False)

            length = int(user32.SendMessageW(wintypes.HWND(focus_hwnd), self.WM_GETTEXTLENGTH, 0, 0) or 0)
            if length <= 0 or length > 20000:
                return None

            buf = ctypes.create_unicode_buffer(length + 1)
            copied = int(user32.SendMessageW(wintypes.HWND(focus_hwnd), self.WM_GETTEXT, length + 1, buf) or 0)
            return buf.value[:copied] if copied > 0 else None
        except Exception as exc:
            logger.debug("WindowsTextReader failed: %s", exc)
            return None


def _extract_edited_segment(pasted_text: str, field_text: str) -> str:
    """Locate the segment in `field_text` that corresponds to `pasted_text`."""
    pasted = pasted_text.strip()
    field = field_text.strip()
    if not field or not pasted:
        return ""
    if pasted in field:
        return pasted
    if len(field) <= len(pasted) * 2 + 40:
        return field

    # For longer documents, find the best-matching sliding window around pasted_text's length
    pasted_words = pasted.split()
    field_words = field.split()
    win = max(1, len(pasted_words))
    best_ratio = 0.0
    best_slice = ""
    for start in range(0, max(1, len(field_words) - win + 1)):
        candidate = " ".join(field_words[start : start + win + 2])
        ratio = difflib.SequenceMatcher(None, pasted.lower(), candidate.lower()).ratio()
        if ratio > best_ratio:
            best_ratio = ratio
            best_slice = candidate
    return best_slice if best_ratio >= 0.45 else ""


class PostPasteEditWatcher:
    """Watches the target field briefly after auto-paste to capture user corrections passively."""

    def __init__(
        self,
        *,
        db_path: Path | str | None = None,
        text_reader: WindowTextReader | None = None,
        settle_delay_s: float = 6.0,
        on_learned: Callable[[list[dict[str, Any]]], None] | None = None,
    ) -> None:
        self.db_path = db_path
        self._reader: WindowTextReader = text_reader or WindowsTextReader()
        self.settle_delay_s = max(0.05, float(settle_delay_s))
        self.on_learned = on_learned
        self._lock = threading.Lock()
        self._timer: threading.Timer | None = None
        self._watch_token = 0

    def cancel(self) -> None:
        with self._lock:
            self._watch_token += 1
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None

    def schedule_watch(
        self,
        *,
        pasted_text: str,
        target_hwnd: int,
        history_id: int | None = None,
        app_name: str = "",
        category: str = "Other",
        language: str = "en-GB",
        privacy_blocked: bool = False,
        enabled: bool = True,
    ) -> bool:
        """Schedule a non-blocking post-paste edit check. Returns False if skipped."""
        if not enabled or privacy_blocked or not pasted_text.strip() or target_hwnd <= 0:
            return False

        with self._lock:
            self._watch_token += 1
            token = self._watch_token
            if self._timer is not None:
                self._timer.cancel()

            timer = threading.Timer(
                self.settle_delay_s,
                self._inspect_edit,
                kwargs={
                    "token": token,
                    "pasted_text": pasted_text,
                    "target_hwnd": target_hwnd,
                    "history_id": history_id,
                    "app_name": app_name,
                    "category": category,
                    "language": language,
                },
            )
            timer.daemon = True
            self._timer = timer
            timer.start()
        return True

    def _inspect_edit(
        self,
        *,
        token: int,
        pasted_text: str,
        target_hwnd: int,
        history_id: int | None,
        app_name: str,
        category: str,
        language: str,
    ) -> list[dict[str, Any]]:
        with self._lock:
            if token != self._watch_token:
                return []

        field_text = self._reader.read_window_text(target_hwnd)
        if not field_text:
            return []

        edited_segment = _extract_edited_segment(pasted_text, field_text)
        if not edited_segment:
            return []

        candidates = extract_correction_pairs(pasted_text, edited_segment)
        if not candidates:
            return []

        recorded = record_corrections(
            candidates,
            history_id=history_id,
            app_name=app_name,
            category=category,
            language=language,
            source="auto_watch",
            db_path=self.db_path,
        )
        if recorded and self.on_learned is not None:
            try:
                self.on_learned(recorded)
            except Exception as exc:
                logger.debug("on_learned callback error: %s", exc)
        return recorded
