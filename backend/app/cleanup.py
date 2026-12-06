"""Phase 1 Smart Cleanup, British EN/Urdu Preservation, Layout, Transforms & 4-Way Intent Router."""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import httpx

from app import database

logger = logging.getLogger(__name__)

IntentType = Literal["snippet", "edit", "quick_ask", "dictate"]

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
XAI_CHAT_URL = "https://api.x.ai/v1/chat/completions"
OPENAI_CHAT_URL = "https://api.openai.com/openai/v1/chat/completions"
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"

DEFAULT_GROQ_LLM = "openai/gpt-oss-20b"
GROQ_FALLBACK_LLMS: tuple[str, ...] = (
    "openai/gpt-oss-20b",
    "openai/gpt-oss-120b",
    "qwen/qwen3.8-27b",
)
DEFAULT_GROK_LLM = "grok-3-mini"
GROK_FALLBACK_LLMS: tuple[str, ...] = (
    "grok-3-mini",
    "grok-3",
    "grok-2-latest",
)
DEFAULT_OPENAI_LLM = "gpt-4o-mini"
DEFAULT_GEMINI_LLM = "gemini-2.5-flash"

_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", re.IGNORECASE | re.DOTALL)


def _sanitize_llm_output(
    raw: str | None,
    source_text: str,
    *,
    allow_expansion: bool = False,
) -> str | None:
    """Strip reasoning tags/spurious quotes and reject empty or hallucinated LLM replies."""
    if raw is None:
        return None
    cleaned = _THINK_BLOCK_RE.sub("", str(raw)).strip()
    if not cleaned:
        return None

    src = (source_text or "").strip()
    if (
        len(cleaned) >= 2
        and cleaned[0] == cleaned[-1]
        and cleaned[0] in ('"', "'")
        and not (src.startswith(cleaned[0]) and src.endswith(cleaned[0]))
    ):
        cleaned = cleaned[1:-1].strip()
        if not cleaned:
            return None

    # Guard against conversational assistant-speak hallucination on short dictations
    if not allow_expansion and src:
        src_words = len(src.split())
        out_words = len(cleaned.split())
        if src_words <= 8 and out_words > 40 and out_words > src_words * 6:
            logger.warning(
                "Rejected suspected LLM hallucination (src_words=%d, out_words=%d); falling back.",
                src_words,
                out_words,
            )
            return None

    return cleaned

# Unambiguous US -> British English spelling pairs
US_TO_UK_MAP: dict[str, str] = {
    "color": "colour",
    "colors": "colours",
    "colored": "coloured",
    "coloring": "colouring",
    "favorite": "favourite",
    "favorites": "favourites",
    "favor": "favour",
    "favors": "favours",
    "favorable": "favourable",
    "behavior": "behaviour",
    "behaviors": "behaviours",
    "behavioral": "behavioural",
    "honor": "honour",
    "honors": "honours",
    "honored": "honoured",
    "humor": "humour",
    "flavor": "flavour",
    "flavors": "flavours",
    "labor": "labour",
    "neighbor": "neighbour",
    "neighbors": "neighbours",
    "neighborhood": "neighbourhood",
    "organize": "organise",
    "organizes": "organises",
    "organized": "organised",
    "organizing": "organising",
    "organization": "organisation",
    "organizations": "organisations",
    "realize": "realise",
    "realizes": "realises",
    "realized": "realised",
    "realizing": "realising",
    "optimize": "optimise",
    "optimizes": "optimises",
    "optimized": "optimised",
    "optimizing": "optimising",
    "optimization": "optimisation",
    "summarize": "summarise",
    "summarizes": "summarises",
    "summarized": "summarised",
    "summarizing": "summarising",
    "analyze": "analyse",
    "analyzes": "analyses",
    "analyzed": "analysed",
    "analyzing": "analysing",
    "prioritize": "prioritise",
    "prioritized": "prioritised",
    "prioritizing": "prioritising",
    "customize": "customise",
    "customized": "customised",
    "customizing": "customising",
    "customization": "customisation",
    "finalize": "finalise",
    "finalized": "finalised",
    "finalizing": "finalising",
    "utilize": "utilise",
    "utilized": "utilised",
    "utilizing": "utilising",
    "apologize": "apologise",
    "apologized": "apologised",
    "recognize": "recognise",
    "recognized": "recognised",
    "recognizing": "recognising",
    "categorize": "categorise",
    "categorized": "categorised",
    "visualize": "visualise",
    "visualized": "visualised",
    "initialize": "initialise",
    "initialized": "initialised",
    "synchronize": "synchronise",
    "synchronized": "synchronised",
    "authorize": "authorise",
    "authorized": "authorised",
    "center": "centre",
    "centers": "centres",
    "centered": "centred",
    "theater": "theatre",
    "catalog": "catalogue",
    "dialog": "dialogue",
    "gray": "grey",
    "canceled": "cancelled",
    "canceling": "cancelling",
    "traveling": "travelling",
    "traveled": "travelled",
    "labeled": "labelled",
    "modeling": "modelling",
    "defense": "defence",
    "offense": "offence",
}

_US_WORD_RE = re.compile(
    r"\b(" + "|".join(re.escape(k) for k in sorted(US_TO_UK_MAP, key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)

# Standalone hesitation fillers
_HESITATION_RE = re.compile(
    r"(?:^|(?<=[\s,.;:!?—–-]))(?:u+h+m*|u+m+|e+r+m*|a+h+h*)\b[,]?\s*",
    re.IGNORECASE,
)
# Multi-word conversational fillers
_PHRASE_FILLER_RE = re.compile(
    r"(?:^|(?<=[\s,.;:!?—–-]))(?:you know|i mean|kind of like|sort of like)(?:\s*,)?\s*",
    re.IGNORECASE,
)
# Filler "like" between commas or right after hesitations/clause starters (preserves "I like X")
_COMA_LIKE_RE = re.compile(r",\s*\blike\b\s*,", re.IGNORECASE)
_CLAUSE_LIKE_RE = re.compile(r"(?:^|(?<=[.!?]\s))\blike,\s+", re.IGNORECASE)
# Repeated "so" ("so, so " or "so so ")
_REPEATED_SO_RE = re.compile(r"\bso(?:\s*,\s*|\s+)so\b", re.IGNORECASE)
# Immediate word stutter ("I I think", "we we need", "the the")
_STUTTER_RE = re.compile(r"\b([^\W\d_]+)(?:\s*,\s*|\s+)\1\b", re.IGNORECASE | re.UNICODE)

# Quick Ask trigger prefixes
_QUICK_ASK_RE = re.compile(
    r"^\s*(?:ask\s+ai|quick\s+ask|hey\s+xoprose)\s*[:,\-]?\s*(.+)$",
    re.IGNORECASE | re.DOTALL,
)

# Snippet optional leading verbs ("insert my sign off")
_SNIPPET_PREFIX_RE = re.compile(r"^\s*(?:insert|paste|use|expand)\s+", re.IGNORECASE)

# Spoken list markers (ordinal sequences)
_ORDINAL_MARKER_RE = re.compile(
    r"(?:^|(?<=[\s.,;!?]))(?:(first|firstly)|(second|secondly)|(third|thirdly)|(fourth|fourthly)|(fifth|fifthly))\b\s*[:,]?\s*",
    re.IGNORECASE,
)
_NUMBER_MARKER_RE = re.compile(
    r"(?:^|(?<=[\s.,;!?]))(?:number|point|step)\s+(one|two|three|four|five|1|2|3|4|5)\b\s*[:,]?\s*",
    re.IGNORECASE,
)


@dataclass(slots=True)
class CleanupResult:
    """Result returned by the Smart Cleanup & 4-Way Intent Router."""

    cleaned_text: str
    intent: IntentType
    fixes_count: int
    dict_fixes_count: int
    transform_used: str = ""
    snippet_triggered: str = ""
    used_llm: bool = False


def _match_case(source: str, replacement: str) -> str:
    if source.isupper():
        return replacement.upper()
    if source and source[0].isupper():
        return replacement[0].upper() + replacement[1:]
    return replacement


def _has_urdu_script(text: str) -> bool:
    return any("\u0600" <= ch <= "\u06ff" for ch in text)


def _normalize_whitespace_and_punctuation(text: str) -> str:
    cleaned = re.sub(r"[ \t]{2,}", " ", text)
    cleaned = re.sub(r"\s+([,.;:!?])", r"\1", cleaned)
    cleaned = re.sub(r"([,.;:!?]){2,}", lambda m: m.group(1), cleaned)
    cleaned = re.sub(r"^\s*[,;:\-–—]+\s*", "", cleaned)
    cleaned = re.sub(r"\s*\n\s*", "\n", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def remove_fillers_and_stutters(text: str) -> tuple[str, int]:
    """Eradicate filler words (um, uh, er, like, you know, I mean, repeated 'so') and stutters."""
    fixes = 0
    out = text

    out, n = _HESITATION_RE.subn("", out)
    fixes += n

    out, n = _PHRASE_FILLER_RE.subn("", out)
    fixes += n

    out, n = _COMA_LIKE_RE.subn(",", out)
    fixes += n

    out, n = _CLAUSE_LIKE_RE.subn("", out)
    fixes += n

    out, n = _REPEATED_SO_RE.subn(lambda m: m.group(0).split()[0].rstrip(","), out)
    fixes += n

    # Loop up to 3 times to catch triple stutters ("the the the")
    for _ in range(3):
        out, n = _STUTTER_RE.subn(r"\1", out)
        if n == 0:
            break
        fixes += n

    return _normalize_whitespace_and_punctuation(out), fixes


def resolve_self_corrections(text: str) -> tuple[str, int]:
    """Resolve mid-sentence self-corrections such as 'meet at 3—actually make it 4:30'."""
    fixes = 0
    out = text

    # Pattern 1: "<token/value> [—–-,] (actually make it | make that | actually | no wait | wait no | sorry | rather) <replacement>"
    # Handles times, numbers, days, names, or short noun phrases cleanly.
    correction_patterns = [
        # e.g., "meet at 3—actually make it 4:30" or "at 3, actually make it 4:30"
        re.compile(
            r"\b(?:\d{1,2}(?::\d{2})?(?:\s*(?:am|pm))?|\w+)\s*(?:[—–-]|,\s*|\s+)"
            r"(?:actually\s+make\s+it|make\s+it|make\s+that|actually|no\s+wait|wait\s+no|sorry|rather|correction)\s*[:,]?\s+"
            r"(?=(?:\d{1,2}(?::\d{2})?(?:\s*(?:am|pm))?|\w+))",
            re.IGNORECASE,
        ),
        # e.g., "send it to John, no wait, send it to Sarah" -> repeat clause after "no wait" / "scratch that"
        re.compile(
            r"[^.!?\n]*?(?:[—–-]|,\s*|\s+)(?:scratch\s+that|never\s+mind|ignore\s+that)\s*[:,]?\s+",
            re.IGNORECASE,
        ),
    ]

    # Check clause-restart ("scratch that" / "never mind") first
    out, n = correction_patterns[1].subn("", out)
    fixes += n

    # Check repeated-verb clause self-correction: "send it to John, no wait, send it to Sarah"
    clause_repeat_re = re.compile(
        r"\b(\w+\s+(?:\w+\s+){0,3}?)(\w+)\s*(?:[—–-]|,\s*)\s*"
        r"(?:no\s+wait|wait\s+no|actually|sorry)\s*,?\s+(?=\1)",
        re.IGNORECASE,
    )
    out, n = clause_repeat_re.subn("", out)
    fixes += n

    # Check inline value replacement ("meet at 3—actually make it 4:30" -> "meet at 4:30")
    out, n = correction_patterns[0].subn("", out)
    fixes += n

    return _normalize_whitespace_and_punctuation(out), fixes


def apply_dictionary_replacements(
    text: str,
    entries: list[tuple[str, str]],
) -> tuple[str, int]:
    """Apply spoken_alias -> canonical replacements from SQLite dictionary."""
    if not entries or not text:
        return text, 0

    out = text
    total_fixes = 0

    # Sort longest aliases first so multi-word phrases take precedence
    sorted_entries = sorted(
        ((alias.strip(), canonical.strip()) for alias, canonical in entries if alias.strip() and canonical.strip()),
        key=lambda pair: len(pair[0]),
        reverse=True,
    )

    for alias, canonical in sorted_entries:
        if alias.lower() == canonical.lower():
            # Still normalize casing if spoken text has wrong casing
            pattern = re.compile(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", re.IGNORECASE | re.UNICODE)

            def _replace_case(match: re.Match[str], target: str = canonical) -> str:
                return target

            matches = [m for m in pattern.finditer(out) if m.group(0) != canonical]
            if matches:
                out = pattern.sub(_replace_case, out)
                total_fixes += len(matches)
        else:
            pattern = re.compile(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", re.IGNORECASE | re.UNICODE)
            out, count = pattern.subn(canonical, out)
            total_fixes += count

    return out, total_fixes


def apply_british_english(text: str, enabled: bool = True) -> tuple[str, int]:
    """Convert unambiguous US spellings to British English while preserving casing and Urdu script."""
    if not enabled or not text:
        return text, 0

    fixes = 0

    def _sub(match: re.Match[str]) -> str:
        nonlocal fixes
        word = match.group(0)
        uk = US_TO_UK_MAP.get(word.lower())
        if not uk or uk == word.lower():
            return word
        fixes += 1
        return _match_case(word, uk)

    out = _US_WORD_RE.sub(_sub, text)
    return out, fixes


def format_smart_layout(text: str) -> tuple[str, int]:
    """Format spoken lists into numbered items and split long dictations into clean paragraphs."""
    if not text or "\n" in text:
        return text, 0

    # 1. Check ordinal spoken lists ("first..., second..., third...")
    ordinal_matches = list(_ORDINAL_MARKER_RE.finditer(text))
    if len(ordinal_matches) >= 2:
        # Verify they start with first/firstly and advance in order
        ordinals = [
            next(idx for idx, g in enumerate(m.groups(), start=1) if g is not None)
            for m in ordinal_matches
        ]
        if ordinals[0] == 1 and ordinals == sorted(set(ordinals)):
            intro = text[: ordinal_matches[0].start()].strip(" ,:-")
            items: list[str] = []
            for idx, match in enumerate(ordinal_matches):
                end = ordinal_matches[idx + 1].start() if idx + 1 < len(ordinal_matches) else len(text)
                item = text[match.end() : end].strip(" ,;.")
                if item:
                    item = item[0].upper() + item[1:] if len(item) > 1 else item.upper()
                    items.append(f"{idx + 1}. {item}")
            if len(items) >= 2:
                header = f"{intro}:\n" if intro and not intro.endswith(":") else (f"{intro}\n" if intro else "")
                return header + "\n".join(items), 1

    # 2. Check "number one ... number two ..." or "point one ... point two ..."
    num_matches = list(_NUMBER_MARKER_RE.finditer(text))
    if len(num_matches) >= 2:
        intro = text[: num_matches[0].start()].strip(" ,:-")
        items = []
        for idx, match in enumerate(num_matches):
            end = num_matches[idx + 1].start() if idx + 1 < len(num_matches) else len(text)
            item = text[match.end() : end].strip(" ,;.")
            if item:
                item = item[0].upper() + item[1:] if len(item) > 1 else item.upper()
                items.append(f"{idx + 1}. {item}")
        if len(items) >= 2:
            header = f"{intro}:\n" if intro and not intro.endswith(":") else (f"{intro}\n" if intro else "")
            return header + "\n".join(items), 1

    # 3. Paragraph splitting for long dictations (4+ sentences and >= 45 words)
    words = text.split()
    sentences = [s.strip() for s in re.split(r"(?<=[.!?۔])\s+", text) if s.strip()]
    if len(sentences) >= 4 and len(words) >= 45:
        paragraphs: list[str] = []
        chunk_size = 2 if len(sentences) <= 5 else 3
        for i in range(0, len(sentences), chunk_size):
            paragraphs.append(" ".join(sentences[i : i + chunk_size]))
        return "\n\n".join(paragraphs), 1

    return text, 0


def _polish_local(text: str) -> str:
    """Deterministic local Polish transform: clean capitalization and terminal punctuation."""
    cleaned = _normalize_whitespace_and_punctuation(text)
    if not cleaned:
        return ""

    # Capitalize start of each line/sentence for Latin scripts without touching Urdu
    lines = cleaned.split("\n")
    polished_lines: list[str] = []
    for line in lines:
        s = line.strip()
        if not s:
            polished_lines.append("")
            continue
        if s[0].isascii() and s[0].isalpha():
            s = s[0].upper() + s[1:]
        # Capitalize after sentence-ending punctuation
        s = re.sub(
            r"([.!?]\s+)([a-z])",
            lambda m: m.group(1) + m.group(2).upper(),
            s,
        )
        polished_lines.append(s)

    result = "\n".join(polished_lines)
    if result and result[-1] not in ".!?۔:" and not result.endswith("```"):
        if not _has_urdu_script(result[-1]):
            result += "."
    return result


def _prompt_engineer_local(text: str) -> str:
    """Deterministic local Prompt Engineer transform: structure rough dictation into an AI prompt."""
    base = _polish_local(text)
    if not base:
        return ""

    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", base) if s.strip()]
    if len(sentences) == 1:
        return f"**Goal:** {sentences[0]}\n\n**Expected Output:** Provide a clear, concise, and actionable response."

    goal = sentences[0]
    constraints: list[str] = []
    requirements: list[str] = []

    constraint_re = re.compile(
        r"\b(must|do not|don't|without|only|never|avoid|keep it|limit|strictly)\b",
        re.IGNORECASE,
    )
    for sent in sentences[1:]:
        if constraint_re.search(sent):
            constraints.append(f"- {sent}")
        else:
            requirements.append(f"- {sent}")

    sections = [f"**Goal:** {goal}"]
    if requirements:
        sections.append("**Requirements:**\n" + "\n".join(requirements))
    if constraints:
        sections.append("**Constraints:**\n" + "\n".join(constraints))
    sections.append("**Expected Output:** Return a clear, well-structured solution.")
    return "\n\n".join(sections)


def _inline_edit_local(selected_text: str, instruction: str) -> str:
    """Deterministic local fallback for Select-and-Speak inline edits."""
    instr = instruction.strip().lower()
    base = selected_text.strip()
    if not base:
        return ""

    if any(k in instr for k in ("uppercase", "all caps", "capitalise all", "capitalize all")):
        return base.upper()
    if any(k in instr for k in ("lowercase", "lower case")):
        return base.lower()
    if "title case" in instr:
        return base.title()
    if any(k in instr for k in ("bullet", "bulleted", "list")):
        parts = [p.strip(" -•") for p in re.split(r"(?<=[.!?۔])\s+|\n+|;\s*", base) if p.strip()]
        return "\n".join(f"- {p}" for p in parts)
    if any(k in instr for k in ("shorter", "concise", "summarise", "summarize", "shorten")):
        cleaned, _ = remove_fillers_and_stutters(base)
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", cleaned) if s.strip()]
        keep = max(1, (len(sentences) + 1) // 2)
        return _polish_local(" ".join(sentences[:keep]))
    if "prompt" in instr:
        return _prompt_engineer_local(base)

    cleaned, _ = remove_fillers_and_stutters(base)
    cleaned, _ = resolve_self_corrections(cleaned)
    return _polish_local(cleaned)


def _build_adaptive_polish_prompt(
    text: str,
    mode: dict[str, Any] | None,
    base_prompt: str,
    *,
    prefer_en_gb: bool = True,
) -> str:
    """Build a subtle, context-aware Polish prompt adapting to active Mode, spoken intent, British EN & Urdu."""
    low = (text or "").lower()
    detected_hints: list[str] = []

    if re.search(r"(?:^\s*(?:hi|hello|dear|hey)\b|\b(?:best regards|kind regards|regards|sincerely|cheers)\b|\bsubject\s*:)", low):
        detected_hints.append("email formatting (clean greeting, clear paragraphs, polite sign-off)")
    elif re.search(r"\b(?:write a prompt|prompt for|refactor|debug|implement|function|endpoint|database|sql|script|code|bug)\b", low):
        detected_hints.append("technical / AI prompt clarity (preserve exact identifiers, commands, and file paths)")
    elif re.search(r"(?:^|\n)\s*(?:[-*]|\d+\.)\s+", text or ""):
        detected_hints.append("concise structured list formatting")

    if _has_urdu_script(text) or re.search(r"\b(?:aur|hain|nahi|kya|mein|karna|ke liye|theek|acha|yaar)\b", low):
        detected_hints.append("bilingual Urdu / Roman Urdu preservation (keep Urdu phrasing natural; do not translate it away)")

    parts = [base_prompt.strip() or "Polish the text subtly for clarity, flow, and clean punctuation."]
    if mode:
        m_name = str(mode.get("name") or "").strip()
        m_tone = str(mode.get("tone") or "").strip()
        m_prompt = str(mode.get("system_prompt") or "").strip()
        if m_name or m_tone:
            parts.append(f"Active app context: {m_name or 'General'} (target tone: {m_tone or 'natural'}).")
        if m_prompt:
            parts.append(f"Context guidance: {m_prompt}")
    if detected_hints:
        parts.append("Detected content cues: " + "; ".join(detected_hints) + ".")

    lang_rule = (
        "Use natural British English vocabulary and spelling (e.g., colour, optimise, organise, centre, behaviour, cancelled) "
        "when in English, and preserve any Urdu (اردو or Roman Urdu) naturally as spoken."
        if prefer_en_gb
        else "Preserve the speaker's natural language, including Urdu (اردو or Roman Urdu) when spoken."
    )
    parts.append(
        "Subtly remove any remaining filler words, hesitations, and self-corrections, and enhance readability without "
        "changing the speaker's voice or adding invented facts. " + lang_rule + " Return only the final text."
    )
    return "\n".join(parts)


class CleanupEngine:
    """Smart cleanup pipeline, Transforms runner, and 4-Way Intent Router."""

    def __init__(
        self,
        *,
        db_path: Path | str | None = None,
        http_client: httpx.Client | None = None,
        timeout_s: float = 12.0,
    ) -> None:
        self.db_path = db_path
        self._http_client = http_client
        self.timeout_s = timeout_s

    def _get_settings(self) -> dict[str, Any]:
        try:
            return database.get_all_settings(self.db_path)
        except Exception:
            return dict(database.DEFAULT_SETTINGS)

    def _get_api_key(self, provider: str, settings: dict[str, Any]) -> str:
        val = settings.get(f"{provider}_api_key") or os.environ.get(f"{provider.upper()}_API_KEY", "")
        if not val and provider == "grok":
            val = os.environ.get("XAI_API_KEY", "")
        return str(val).strip()

    def _load_snippets(self) -> list[tuple[str, str]]:
        try:
            with database.get_connection(self.db_path) as conn:
                rows = conn.execute(
                    "SELECT trigger_phrase, content FROM snippets ORDER BY LENGTH(trigger_phrase) DESC"
                ).fetchall()
            return [(str(r["trigger_phrase"]), str(r["content"])) for r in rows]
        except Exception:
            return []

    def _load_dictionary(self) -> list[tuple[str, str]]:
        try:
            with database.get_connection(self.db_path) as conn:
                rows = conn.execute("SELECT spoken_alias, canonical FROM dictionary").fetchall()
            return [(str(r["spoken_alias"]), str(r["canonical"])) for r in rows]
        except Exception:
            return []

    def _load_transform(self, name: str, *, include_disabled: bool = False) -> dict[str, Any] | None:
        try:
            query = (
                "SELECT name, hotkey, description, system_prompt, enabled FROM transforms "
                "WHERE LOWER(name) = LOWER(?)"
            )
            if not include_disabled:
                query += " AND enabled = 1"
            with database.get_connection(self.db_path) as conn:
                row = conn.execute(query, (name.strip(),)).fetchone()
            return dict(row) if row is not None else None
        except Exception:
            return None

    def _load_mode(self, name: str) -> dict[str, Any] | None:
        try:
            with database.get_connection(self.db_path) as conn:
                row = conn.execute(
                    "SELECT name, category, tone, system_prompt, local_only, enabled FROM modes "
                    "WHERE LOWER(name) = LOWER(?) AND enabled = 1",
                    (name.strip(),),
                ).fetchone()
            return dict(row) if row is not None else None
        except Exception:
            return None

    def match_snippet(self, raw_text: str) -> tuple[str, str] | None:
        """Fast (<5ms) local snippet exact/prefix trigger matcher."""
        stripped = raw_text.strip()
        if not stripped:
            return None

        candidate = _SNIPPET_PREFIX_RE.sub("", stripped)
        # Normalize punctuation for matching while keeping any trailing argument text
        normalized = re.sub(r"[^\w\s]", "", candidate).strip().lower()
        normalized = re.sub(r"\s+", " ", normalized)
        if not normalized:
            return None

        for trigger, content in self._load_snippets():
            norm_trigger = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", trigger).strip().lower())
            if not norm_trigger:
                continue
            if normalized == norm_trigger:
                return trigger, content
            if normalized.startswith(norm_trigger + " "):
                # Preserve trailing text after the trigger phrase
                pattern = re.compile(
                    r"^\s*(?:(?:insert|paste|use|expand)\s+)?"
                    + r"\s+".join(re.escape(w) for w in trigger.split())
                    + r"[\s,.:;\-]*",
                    re.IGNORECASE,
                )
                tail = pattern.sub("", stripped, count=1).strip()
                expanded = f"{content}{tail}" if content.endswith(("\n", " ")) else f"{content} {tail}".strip()
                return trigger, expanded

        return None

    def _get_client(self) -> tuple[httpx.Client, bool]:
        if self._http_client is not None:
            return self._http_client, False
        return httpx.Client(timeout=self.timeout_s), True

    def _call_openai_compat_chat(
        self,
        client: httpx.Client,
        *,
        url: str,
        api_key: str,
        models: list[str],
        system_prompt: str,
        user_prompt: str,
        temperature: float,
        provider_label: str,
    ) -> str | None:
        """Call an OpenAI-compatible chat completions endpoint with optional 404 model fallback."""
        for idx, model in enumerate(models):
            resp = client.post(
                url,
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "model": model,
                    "temperature": temperature,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                },
            )
            if resp.status_code == 404 and idx < len(models) - 1:
                logger.warning(
                    "%s LLM model %r returned 404; trying next fallback model.",
                    provider_label,
                    model,
                )
                continue
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"].get("content")
            sanitized = _sanitize_llm_output(
                content,
                user_prompt,
                allow_expansion=True,
            )
            if sanitized is not None:
                return sanitized
            break
        return None

    def _call_llm(
        self,
        system_prompt: str,
        user_prompt: str,
        settings: dict[str, Any],
    ) -> str | None:
        """Call configured BYOK LLM provider (Groq, Grok, Gemini, OpenAI). Returns None on failure."""
        pref = str(settings.get("cleanup_engine") or settings.get("engine") or "hybrid").strip().lower()
        if pref == "local":
            return None
        if pref in ("groq", "grok", "gemini", "openai"):
            providers: tuple[str, ...] = (pref,)
        else:
            providers = ("groq", "grok", "gemini", "openai")

        for provider in providers:
            api_key = self._get_api_key(provider, settings)
            if not api_key:
                continue
            client, should_close = self._get_client()
            try:
                if provider == "groq":
                    configured = str(settings.get("groq_llm_model") or DEFAULT_GROQ_LLM).strip()
                    candidates = list(dict.fromkeys([configured, *GROQ_FALLBACK_LLMS]))
                    result = self._call_openai_compat_chat(
                        client,
                        url=GROQ_CHAT_URL,
                        api_key=api_key,
                        models=candidates,
                        system_prompt=system_prompt,
                        user_prompt=user_prompt,
                        temperature=0.1,
                        provider_label="Groq",
                    )
                    if result is not None:
                        return result
                elif provider == "grok":
                    configured = str(settings.get("grok_llm_model") or DEFAULT_GROK_LLM).strip()
                    candidates = list(dict.fromkeys([configured, *GROK_FALLBACK_LLMS]))
                    result = self._call_openai_compat_chat(
                        client,
                        url=XAI_CHAT_URL,
                        api_key=api_key,
                        models=candidates,
                        system_prompt=system_prompt,
                        user_prompt=user_prompt,
                        temperature=0.1,
                        provider_label="Grok",
                    )
                    if result is not None:
                        return result
                elif provider == "openai":
                    model = str(settings.get("openai_llm_model") or DEFAULT_OPENAI_LLM).strip()
                    result = self._call_openai_compat_chat(
                        client,
                        url=OPENAI_CHAT_URL,
                        api_key=api_key,
                        models=[model],
                        system_prompt=system_prompt,
                        user_prompt=user_prompt,
                        temperature=0.2,
                        provider_label="OpenAI",
                    )
                    if result is not None:
                        return result
                else:
                    model = str(settings.get("gemini_llm_model") or DEFAULT_GEMINI_LLM)
                    url = f"{GEMINI_API_BASE}/{model}:generateContent"
                    resp = client.post(
                        url,
                        params={"key": api_key},
                        json={
                            "systemInstruction": {"parts": [{"text": system_prompt}]},
                            "contents": [{"parts": [{"text": user_prompt}]}],
                            "generationConfig": {"temperature": 0.2},
                        },
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    parts = data["candidates"][0]["content"]["parts"]
                    joined = " ".join(str(p.get("text", "")).strip() for p in parts if p.get("text")).strip()
                    sanitized = _sanitize_llm_output(
                        joined,
                        user_prompt,
                        allow_expansion=True,
                    )
                    if sanitized is not None:
                        return sanitized
            except Exception as exc:
                logger.warning("BYOK LLM cleanup (%s) failed, using fallback: %s", provider, exc)
            finally:
                if should_close:
                    client.close()
        return None

    def apply_transform(
        self,
        text: str,
        transform_name: str,
        *,
        system_prompt: str | None = None,
        allow_disabled: bool = False,
        force_local: bool = False,
        settings: dict[str, Any] | None = None,
    ) -> tuple[str, str, bool]:
        """Apply a named or draft Transform from SQLite with graceful local fallback."""
        cfg = settings if settings is not None else self._get_settings()
        local_only = force_local or bool(cfg.get("local_only_mode", False))

        custom_prompt = (system_prompt or "").strip()
        if custom_prompt:
            resolved_name = transform_name.strip() or "Custom Preview"
            effective_prompt = custom_prompt
        else:
            transform = self._load_transform(transform_name, include_disabled=allow_disabled)
            resolved_name = transform["name"] if transform else transform_name.strip()
            effective_prompt = (
                transform["system_prompt"]
                if transform
                else "Improve clarity and structure while preserving British English or Urdu."
            )

        if not local_only:
            allow_exp = resolved_name.strip().lower() == "prompt engineer"
            llm_out = _sanitize_llm_output(
                self._call_llm(effective_prompt, text, cfg),
                text,
                allow_expansion=allow_exp,
            )
            if llm_out:
                return llm_out, resolved_name, True

        # Local deterministic fallback
        key = resolved_name.strip().lower()
        if custom_prompt:
            prompt_lower = custom_prompt.lower()
            if any(kw in prompt_lower for kw in ("bullet", "bulleted", "list")):
                return _inline_edit_local(text, "bullet"), resolved_name, False
            if key == "prompt engineer" and "prompt" in prompt_lower:
                return _prompt_engineer_local(text), resolved_name, False
            return _polish_local(text), resolved_name, False

        if key == "prompt engineer":
            return _prompt_engineer_local(text), resolved_name, False
        if key != "polish" and any(kw in effective_prompt.lower() for kw in ("bullet", "bulleted", "list")):
            return _inline_edit_local(text, "bullet"), resolved_name, False
        return _polish_local(text), resolved_name, False

    def preview(
        self,
        raw_text: str,
        *,
        mode_name: str | None = None,
        transform_name: str | None = None,
        custom_system_prompt: str | None = None,
        allow_disabled_transform: bool = True,
        languages: list[str] | None = None,
        force_local: bool = False,
    ) -> CleanupResult:
        """Run a non-destructive cleanup/transform preview without snippet/Quick-Ask hijacking."""
        return self.process(
            raw_text,
            mode_name=mode_name,
            transform_name=transform_name if transform_name is not None else "",
            explicit_intent="dictate",
            languages=languages,
            force_local=force_local,
            custom_system_prompt=custom_system_prompt,
            allow_disabled_transform=allow_disabled_transform,
        )

    def process(
        self,
        raw_text: str,
        *,
        selected_text: str | None = None,
        mode_name: str | None = None,
        transform_name: str | None = None,
        explicit_intent: IntentType | None = None,
        languages: list[str] | None = None,
        force_local: bool = False,
        custom_system_prompt: str | None = None,
        allow_disabled_transform: bool = False,
    ) -> CleanupResult:
        """Route speech through the 4-Way Intent Router and run Smart Cleanup & Transforms."""
        settings = self._get_settings()
        active_languages = list(languages or settings.get("languages") or ["en-GB", "ur"])
        prefer_en_gb = any(lang.lower() == "en-gb" for lang in active_languages)

        mode = self._load_mode(mode_name) if mode_name else None
        mode_local_only = bool(mode and mode.get("local_only"))
        local_only = force_local or bool(settings.get("local_only_mode", False)) or mode_local_only

        text = (raw_text or "").strip()
        if not text:
            return CleanupResult(
                cleaned_text="",
                intent=explicit_intent or "dictate",
                fixes_count=0,
                dict_fixes_count=0,
            )

        # 1. Route 1: <5ms Local Snippet Expansion (skipped if user explicitly requested edit/quick_ask)
        if explicit_intent in (None, "snippet") and not selected_text:
            matched = self.match_snippet(text)
            if matched is not None:
                trigger, expanded = matched
                return CleanupResult(
                    cleaned_text=expanded,
                    intent="snippet",
                    fixes_count=0,
                    dict_fixes_count=0,
                    snippet_triggered=trigger,
                    used_llm=False,
                )

        # 2. Route 2: Select-and-Speak Inline Edit
        select_enabled = bool(settings.get("select_and_speak", True))
        if (explicit_intent == "edit") or (selected_text and selected_text.strip() and select_enabled):
            sel = (selected_text or "").strip()
            used_llm = False
            edited: str | None = None
            if not local_only:
                edit_system = (
                    "You are XoProse Inline Editor. Transform the user's selected text according to "
                    "their spoken instruction. Preserve British English or Urdu naturally. "
                    "Return ONLY the transformed text with no preamble."
                )
                edit_user = f"Selected text:\n{sel}\n\nInstruction:\n{text}"
                edited = self._call_llm(edit_system, edit_user, settings)
                if edited:
                    used_llm = True

            if not edited:
                edited = _inline_edit_local(sel, text)

            if prefer_en_gb:
                edited, _ = apply_british_english(edited, enabled=True)

            return CleanupResult(
                cleaned_text=edited,
                intent="edit",
                fixes_count=1 if edited != sel else 0,
                dict_fixes_count=0,
                used_llm=used_llm,
            )

        # 3. Route 3: Quick Ask ("Ask AI: ..." / "Quick ask: ...")
        ask_match = _QUICK_ASK_RE.match(text)
        if explicit_intent == "quick_ask" or (explicit_intent is None and ask_match is not None):
            question = ask_match.group(1).strip() if ask_match else text
            question, q_fixes = remove_fillers_and_stutters(question)
            used_llm = False
            answer: str | None = None
            if not local_only:
                ask_system = (
                    "You are XoProse Quick Ask. Answer concisely and clearly. "
                    "Use British English when replying in English, or Urdu when asked in Urdu."
                )
                answer = self._call_llm(ask_system, question, settings)
                if answer:
                    used_llm = True

            if not answer:
                answer = (
                    f"[Local-only Quick Ask] Question: {question}\n"
                    "Configure a Groq, Gemini, or OpenAI API key (with Local-Only Mode off) for live AI answers."
                )

            return CleanupResult(
                cleaned_text=answer,
                intent="quick_ask",
                fixes_count=q_fixes,
                dict_fixes_count=0,
                used_llm=used_llm,
            )

        # 4. Route 4: Standard Smart Dictation
        total_fixes = 0
        dict_fixes = 0
        out = text

        if bool(settings.get("filler_removal", True)):
            out, n = remove_fillers_and_stutters(out)
            total_fixes += n

        if bool(settings.get("self_correction_cleanup", True)):
            out, n = resolve_self_corrections(out)
            total_fixes += n

        dict_entries = self._load_dictionary()
        if dict_entries:
            out, dict_fixes = apply_dictionary_replacements(out, dict_entries)
            total_fixes += dict_fixes

        if prefer_en_gb:
            out, n = apply_british_english(out, enabled=True)
            total_fixes += n

        if bool(settings.get("smart_layout", True)):
            out, n = format_smart_layout(out)
            total_fixes += n

        # Clean up leading capitalization for English text if not already capitalized
        if out and out[0].isascii() and out[0].isalpha() and out[0].islower():
            out = out[0].upper() + out[1:]

        # Optional Transform (explicitly requested or auto-applied from settings)
        auto_applied = False
        if transform_name is not None:
            active_transform = transform_name.strip()
        else:
            auto_name = str(settings.get("auto_apply_transform") or "").strip()
            active_transform = (
                auto_name
                if (auto_name and self._load_transform(auto_name) is not None)
                else ""
            )
            auto_applied = bool(active_transform)

        transform_used = ""
        used_llm = False
        draft_prompt = (custom_system_prompt or "").strip()

        if draft_prompt:
            before_transform = out
            out, transform_used, used_llm = self.apply_transform(
                out,
                active_transform or "Custom Preview",
                system_prompt=draft_prompt,
                allow_disabled=True,
                force_local=local_only,
                settings=settings,
            )
            if out != before_transform:
                total_fixes += 1
        elif active_transform:
            before_transform = out
            adaptive_prompt: str | None = None
            if auto_applied and active_transform.strip().lower() == "polish":
                t_row = self._load_transform(active_transform)
                base_p = str(t_row.get("system_prompt") or "") if t_row else ""
                adaptive_prompt = _build_adaptive_polish_prompt(
                    out,
                    mode,
                    base_p,
                    prefer_en_gb=prefer_en_gb,
                )
            out, transform_used, used_llm = self.apply_transform(
                out,
                active_transform,
                system_prompt=adaptive_prompt,
                allow_disabled=allow_disabled_transform,
                force_local=local_only,
                settings=settings,
            )
            if out != before_transform:
                total_fixes += 1
        elif mode and not local_only and bool(settings.get("llm_cleanup_enabled", False)):
            mode_prompt = str(mode.get("system_prompt") or "").strip()
            mode_tone = str(mode.get("tone") or "").strip()
            if mode_tone:
                mode_prompt = f"{mode_prompt}\nTarget tone: {mode_tone}".strip()
            llm_out = self._call_llm(mode_prompt, out, settings)
            if llm_out:
                if llm_out != out:
                    total_fixes += 1
                out = llm_out
                used_llm = True

        if used_llm and prefer_en_gb:
            out, n_gb = apply_british_english(out, enabled=True)
            total_fixes += n_gb

        return CleanupResult(
            cleaned_text=out,
            intent="dictate",
            fixes_count=total_fixes,
            dict_fixes_count=dict_fixes,
            transform_used=transform_used,
            used_llm=used_llm,
        )
