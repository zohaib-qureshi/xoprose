"""Phase 1 Hybrid Multilingual STT: faster-whisper (CPU int8) + BYOK Groq / Gemini / OpenAI."""

from __future__ import annotations

import base64
import io
import logging
import os
import threading
import time
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import httpx
import numpy as np

from app import database
from app.audio import DEFAULT_SAMPLE_RATE, audio_to_wav_bytes

logger = logging.getLogger(__name__)

MULTILINGUAL_MODELS = ("tiny", "base", "small", "medium", "large-v3", "large-v3-turbo", "turbo")
DEFAULT_LOCAL_MODEL = "base"
DEFAULT_GROQ_MODEL = "whisper-large-v3-turbo"
DEFAULT_OPENAI_MODEL = "whisper-1"
DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"

GROQ_STT_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
OPENAI_STT_URL = "https://api.openai.com/v1/audio/transcriptions"
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


@dataclass(slots=True)
class TranscriptionResult:
    """Structured output returned by HybridSTTEngine."""

    raw_text: str
    language: str
    engine: str
    duration_ms: int
    latency_ms: int
    fallback_used: bool = False
    error: str | None = None


def normalize_whisper_model(model_name: str | None, languages: list[str] | None = None) -> str:
    """Ensure a valid multilingual Whisper model is selected (never default to *.en)."""
    raw = (model_name or DEFAULT_LOCAL_MODEL).strip()
    if not raw:
        return DEFAULT_LOCAL_MODEL

    langs = languages or ["en-GB", "ur"]
    needs_multilingual = any(not lang.lower().startswith("en") for lang in langs) or len(langs) > 1
    if raw.endswith(".en") and needs_multilingual:
        stripped = raw[:-3]
        return stripped if stripped else DEFAULT_LOCAL_MODEL
    if raw == "turbo":
        return "large-v3-turbo"
    return raw


def normalize_language_code(detected: str | None, configured_languages: list[str] | None = None) -> str:
    """Normalize Whisper/cloud language codes to XoProse's preferred codes (e.g. en -> en-GB)."""
    langs = configured_languages or ["en-GB", "ur"]
    if not detected:
        return langs[0] if langs else "en-GB"

    code = detected.strip().lower()
    if code in ("en", "english", "en-gb", "en_gb"):
        for lang in langs:
            if lang.lower().startswith("en"):
                return lang
        return "en-GB"
    if code in ("ur", "urdu", "ur-pk", "ur_pk"):
        return "ur"
    return detected.strip()


def load_dictionary_terms(db_path: Path | str | None = None, limit: int = 80) -> list[str]:
    """Load distinct canonical custom dictionary terms from SQLite for Whisper initial_prompt."""
    try:
        with database.get_connection(db_path) as conn:
            rows = conn.execute(
                """
                SELECT DISTINCT canonical
                FROM dictionary
                WHERE TRIM(canonical) != ''
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [str(row["canonical"]).strip() for row in rows if str(row["canonical"]).strip()]
    except Exception as exc:
        logger.debug("Could not load dictionary terms for initial_prompt: %s", exc)
        return []


def build_initial_prompt(
    db_path: Path | str | None = None,
    languages: list[str] | None = None,
    extra_terms: list[str] | None = None,
    max_chars: int = 550,
) -> str:
    """Build Whisper initial_prompt with British English / Urdu guidance and custom dictionary terms."""
    langs = languages or ["en-GB", "ur"]
    terms: list[str] = []
    seen: set[str] = set()

    for term in load_dictionary_terms(db_path=db_path) + list(extra_terms or []):
        cleaned = term.strip()
        key = cleaned.lower()
        if cleaned and key not in seen:
            seen.add(key)
            terms.append(cleaned)

    parts: list[str] = []
    has_en_gb = any(l.lower() == "en-gb" for l in langs)
    has_ur = any(l.lower().startswith("ur") for l in langs)
    if has_en_gb and has_ur:
        parts.append("Multilingual British English and Urdu (اردو) dictation.")
    elif has_en_gb:
        parts.append("British English dictation.")
    elif has_ur:
        parts.append("Urdu (اردو) dictation.")

    if terms:
        # Pass terms directly without a "Vocabulary:" label so Whisper doesn't echo "Vocabulary." on short/quiet clips.
        parts.append(", ".join(terms) + ".")

    prompt = " ".join(parts).strip()
    if len(prompt) > max_chars:
        prompt = prompt[: max_chars - 1].rsplit(",", 1)[0].strip() + "."
    return prompt


def _audio_duration_ms(audio: np.ndarray | bytes, sample_rate: int = DEFAULT_SAMPLE_RATE) -> int:
    if isinstance(audio, np.ndarray):
        return int(round((audio.size / float(sample_rate)) * 1000.0))
    try:
        with wave.open(io.BytesIO(audio), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate() or sample_rate
            return int(round((frames / float(rate)) * 1000.0))
    except Exception:
        return 0


def _bytes_to_float32(audio_bytes: bytes) -> tuple[np.ndarray, int]:
    """Decode 16-bit PCM WAV bytes into mono float32 numpy array."""
    with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
        rate = wf.getframerate()
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        raw = wf.readframes(wf.getnframes())

    if sampwidth != 2:
        raise ValueError(f"Unsupported WAV sample width: {sampwidth} bytes (expected 16-bit PCM)")

    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if channels > 1:
        pcm = pcm.reshape(-1, channels).mean(axis=1)
    return pcm, rate


class HybridSTTEngine:
    """Hybrid multilingual speech-to-text engine with local faster-whisper and BYOK cloud fallback."""

    def __init__(
        self,
        *,
        db_path: Path | str | None = None,
        model_factory: Callable[[str], Any] | None = None,
        http_client: httpx.Client | None = None,
        timeout_s: float = 12.0,
    ) -> None:
        self.db_path = db_path
        self._model_factory = model_factory
        self._http_client = http_client
        self.timeout_s = timeout_s

        self._model_lock = threading.Lock()
        self._loaded_model_name: str | None = None
        self._whisper_model: Any = None

    def _get_settings(self) -> dict[str, Any]:
        try:
            return database.get_all_settings(self.db_path)
        except Exception:
            return dict(database.DEFAULT_SETTINGS)

    def _get_api_key(self, provider: str, settings: dict[str, Any]) -> str:
        setting_key = f"{provider}_api_key"
        env_key = f"{provider.upper()}_API_KEY"
        val = settings.get(setting_key) or os.environ.get(env_key, "")
        return str(val).strip()

    def _create_whisper_model(self, model_name: str) -> Any:
        if self._model_factory is not None:
            return self._model_factory(model_name)

        from faster_whisper import WhisperModel

        return WhisperModel(model_name, device="cpu", compute_type="int8")

    def prewarm(self, model_name: str | None = None) -> str:
        """Load and cache the local multilingual faster-whisper model in memory."""
        settings = self._get_settings()
        languages = settings.get("languages", ["en-GB", "ur"])
        resolved = normalize_whisper_model(
            model_name or settings.get("local_whisper_model", DEFAULT_LOCAL_MODEL),
            languages=languages,
        )
        with self._model_lock:
            if self._whisper_model is not None and self._loaded_model_name == resolved:
                return resolved
            self._whisper_model = self._create_whisper_model(resolved)
            self._loaded_model_name = resolved
            return resolved

    def _transcribe_local(
        self,
        audio: np.ndarray,
        *,
        languages: list[str],
        initial_prompt: str,
        model_name: str | None = None,
    ) -> tuple[str, str, str]:
        resolved = self.prewarm(model_name=model_name)
        # If multiple languages are configured (e.g. ["en-GB", "ur"]), pass language=None so
        # Whisper auto-detects English vs Urdu seamlessly per utterance.
        whisper_lang: str | None = None
        if len(languages) == 1:
            whisper_lang = languages[0].split("-")[0].lower()

        with self._model_lock:
            model = self._whisper_model

        segments, info = model.transcribe(
            audio,
            language=whisper_lang,
            initial_prompt=initial_prompt or None,
            vad_filter=False,
            beam_size=1,
            condition_on_previous_text=False,
        )
        text = " ".join(str(seg.text).strip() for seg in segments if str(seg.text).strip()).strip()
        detected_lang = getattr(info, "language", None)
        return text, normalize_language_code(detected_lang, languages), f"local:{resolved}"

    def _get_client(self) -> tuple[httpx.Client, bool]:
        if self._http_client is not None:
            return self._http_client, False
        return httpx.Client(timeout=self.timeout_s), True

    def _post_with_retry(
        self,
        client: httpx.Client,
        url: str,
        *,
        retries: int = 1,
        **kwargs: Any,
    ) -> httpx.Response:
        """POST with a single retry on transient timeout/transport errors."""
        last_exc: Exception | None = None
        for attempt in range(retries + 1):
            try:
                return client.post(url, **kwargs)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = exc
                if attempt < retries:
                    time.sleep(0.25)
                    continue
                raise
        assert last_exc is not None
        raise last_exc

    def _transcribe_groq(
        self,
        wav_bytes: bytes,
        *,
        api_key: str,
        languages: list[str],
        initial_prompt: str,
        settings: dict[str, Any],
    ) -> tuple[str, str, str]:
        model = str(settings.get("groq_stt_model") or DEFAULT_GROQ_MODEL)
        data: dict[str, Any] = {
            "model": model,
            "response_format": "verbose_json",
        }
        if initial_prompt:
            data["prompt"] = initial_prompt
        if len(languages) == 1:
            data["language"] = languages[0].split("-")[0].lower()

        client, should_close = self._get_client()
        try:
            resp = self._post_with_retry(
                client,
                GROQ_STT_URL,
                headers={"Authorization": f"Bearer {api_key}"},
                data=data,
                files={"file": ("audio.wav", wav_bytes, "audio/wav")},
            )
            resp.raise_for_status()
            payload = resp.json()
        finally:
            if should_close:
                client.close()

        text = str(payload.get("text", "")).strip()
        detected = payload.get("language")
        return text, normalize_language_code(detected, languages), "groq"

    def _transcribe_openai(
        self,
        wav_bytes: bytes,
        *,
        api_key: str,
        languages: list[str],
        initial_prompt: str,
        settings: dict[str, Any],
    ) -> tuple[str, str, str]:
        model = str(settings.get("openai_stt_model") or DEFAULT_OPENAI_MODEL)
        data: dict[str, Any] = {
            "model": model,
            "response_format": "verbose_json",
        }
        if initial_prompt:
            data["prompt"] = initial_prompt
        if len(languages) == 1:
            data["language"] = languages[0].split("-")[0].lower()

        client, should_close = self._get_client()
        try:
            resp = client.post(
                OPENAI_STT_URL,
                headers={"Authorization": f"Bearer {api_key}"},
                data=data,
                files={"file": ("audio.wav", wav_bytes, "audio/wav")},
            )
            resp.raise_for_status()
            payload = resp.json()
        finally:
            if should_close:
                client.close()

        text = str(payload.get("text", "")).strip()
        detected = payload.get("language")
        return text, normalize_language_code(detected, languages), "openai"

    def _transcribe_gemini(
        self,
        wav_bytes: bytes,
        *,
        api_key: str,
        languages: list[str],
        initial_prompt: str,
        settings: dict[str, Any],
    ) -> tuple[str, str, str]:
        model = str(settings.get("gemini_stt_model") or DEFAULT_GEMINI_MODEL)
        url = f"{GEMINI_API_BASE}/{model}:generateContent"
        instruction = (
            "Transcribe this audio accurately. Support British English and Urdu (اردو) naturally, "
            "including code-switching. Return ONLY the verbatim transcript with no extra commentary."
        )
        if initial_prompt:
            instruction += f" Context hints: {initial_prompt}"

        body = {
            "contents": [
                {
                    "parts": [
                        {"text": instruction},
                        {
                            "inline_data": {
                                "mime_type": "audio/wav",
                                "data": base64.b64encode(wav_bytes).decode("ascii"),
                            }
                        },
                    ]
                }
            ],
            "generationConfig": {"temperature": 0.0},
        }

        client, should_close = self._get_client()
        try:
            resp = client.post(url, params={"key": api_key}, json=body)
            resp.raise_for_status()
            payload = resp.json()
        finally:
            if should_close:
                client.close()

        candidates = payload.get("candidates") or []
        text = ""
        if candidates:
            parts = candidates[0].get("content", {}).get("parts", [])
            text = " ".join(str(p.get("text", "")).strip() for p in parts if p.get("text")).strip()

        # Simple script check for Urdu detection
        has_urdu = any("\u0600" <= ch <= "\u06ff" for ch in text)
        detected = "ur" if has_urdu else (languages[0] if languages else "en-GB")
        return text, normalize_language_code(detected, languages), "gemini"

    def _select_cloud_order(self, engine_pref: str, settings: dict[str, Any]) -> list[tuple[str, str]]:
        """Return ordered list of (provider, api_key) candidates to attempt."""
        pref = engine_pref.strip().lower()
        if pref in ("groq", "gemini", "openai"):
            key = self._get_api_key(pref, settings)
            return [(pref, key)] if key else []

        if pref in ("hybrid", "grok"):
            candidates: list[tuple[str, str]] = []
            for provider in ("groq", "gemini", "openai"):
                key = self._get_api_key(provider, settings)
                if key:
                    candidates.append((provider, key))
            return candidates

        return []

    def transcribe(
        self,
        audio: np.ndarray | bytes,
        *,
        sample_rate: int = DEFAULT_SAMPLE_RATE,
        engine: str | None = None,
        languages: list[str] | None = None,
        force_local: bool = False,
        extra_dictionary_terms: list[str] | None = None,
    ) -> TranscriptionResult:
        """Transcribe float32 audio or WAV bytes using Hybrid/Cloud/Local multilingual STT."""
        t0 = time.perf_counter()
        settings = self._get_settings()
        active_languages = list(languages or settings.get("languages") or ["en-GB", "ur"])
        duration_ms = _audio_duration_ms(audio, sample_rate=sample_rate)

        if isinstance(audio, np.ndarray):
            if audio.size == 0:
                return TranscriptionResult(
                    raw_text="",
                    language=active_languages[0],
                    engine="none",
                    duration_ms=0,
                    latency_ms=0,
                )
            audio_array = np.asarray(audio, dtype=np.float32).reshape(-1)
            wav_bytes: bytes | None = None
        else:
            if not audio:
                return TranscriptionResult(
                    raw_text="",
                    language=active_languages[0],
                    engine="none",
                    duration_ms=0,
                    latency_ms=0,
                )
            wav_bytes = audio
            audio_array, sample_rate = _bytes_to_float32(audio)
            if audio_array.size == 0:
                return TranscriptionResult(
                    raw_text="",
                    language=active_languages[0],
                    engine="none",
                    duration_ms=0,
                    latency_ms=0,
                )

        initial_prompt = build_initial_prompt(
            db_path=self.db_path,
            languages=active_languages,
            extra_terms=extra_dictionary_terms,
        )

        local_only = force_local or bool(settings.get("local_only_mode", False))
        engine_pref = "local" if local_only else str(engine or settings.get("engine") or "hybrid")
        last_cloud_error: str | None = None
        fallback_used = False

        if not local_only and engine_pref.lower() != "local":
            candidates = self._select_cloud_order(engine_pref, settings)
            if candidates:
                if wav_bytes is None:
                    wav_bytes = audio_to_wav_bytes(audio_array, sample_rate=sample_rate)
                for provider, api_key in candidates:
                    try:
                        if provider == "groq":
                            text, lang, used_engine = self._transcribe_groq(
                                wav_bytes,
                                api_key=api_key,
                                languages=active_languages,
                                initial_prompt=initial_prompt,
                                settings=settings,
                            )
                        elif provider == "openai":
                            text, lang, used_engine = self._transcribe_openai(
                                wav_bytes,
                                api_key=api_key,
                                languages=active_languages,
                                initial_prompt=initial_prompt,
                                settings=settings,
                            )
                        else:
                            text, lang, used_engine = self._transcribe_gemini(
                                wav_bytes,
                                api_key=api_key,
                                languages=active_languages,
                                initial_prompt=initial_prompt,
                                settings=settings,
                            )
                        latency_ms = int(round((time.perf_counter() - t0) * 1000.0))
                        return TranscriptionResult(
                            raw_text=text,
                            language=lang,
                            engine=used_engine,
                            duration_ms=duration_ms,
                            latency_ms=latency_ms,
                            fallback_used=False,
                        )
                    except Exception as exc:
                        last_cloud_error = f"{provider}: {exc}"
                        logger.warning("Cloud STT (%s) failed, falling back: %s", provider, exc)
                fallback_used = True

        # Local faster-whisper execution (primary or automatic fallback)
        try:
            text, lang, used_engine = self._transcribe_local(
                audio_array,
                languages=active_languages,
                initial_prompt=initial_prompt,
                model_name=settings.get("local_whisper_model"),
            )
            latency_ms = int(round((time.perf_counter() - t0) * 1000.0))
            return TranscriptionResult(
                raw_text=text,
                language=lang,
                engine=used_engine,
                duration_ms=duration_ms,
                latency_ms=latency_ms,
                fallback_used=fallback_used,
                error=last_cloud_error,
            )
        except Exception as exc:
            local_err = f"local: {exc}"
            combined_error = f"{last_cloud_error}; {local_err}" if last_cloud_error else local_err
            logger.error("Local STT fallback failed: %s", exc)
            latency_ms = int(round((time.perf_counter() - t0) * 1000.0))
            return TranscriptionResult(
                raw_text="",
                language=active_languages[0],
                engine="none",
                duration_ms=duration_ms,
                latency_ms=latency_ms,
                fallback_used=fallback_used,
                error=combined_error,
            )
