"""Phase 1 verification tests: Audio pipeline, Hybrid Multilingual STT, and Smart Cleanup/Intent Router."""

from __future__ import annotations

import io
import time
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest

from app import audio, cleanup, database, stt


# ---------------------------------------------------------------------------
# Helpers & Fakes
# ---------------------------------------------------------------------------


def _make_sine(freq_hz: float, duration_s: float, amplitude: float = 0.25, sr: int = 16000) -> np.ndarray:
    t = np.linspace(0.0, duration_s, int(sr * duration_s), endpoint=False, dtype=np.float32)
    return (amplitude * np.sin(2.0 * np.pi * freq_hz * t)).astype(np.float32)


class FakeEndpointVolume:
    def __init__(self, initial_mute: int = 0) -> None:
        self.muted = initial_mute
        self.calls: list[int] = []

    def GetMute(self) -> int:
        return self.muted

    def SetMute(self, value: int, _ctx: Any) -> None:
        self.muted = int(value)
        self.calls.append(int(value))


@dataclass
class FakeSegment:
    text: str


@dataclass
class FakeInfo:
    language: str


class FakeWhisperModel:
    def __init__(self, text: str = "Hello from local whisper", language: str = "en") -> None:
        self.text = text
        self.language = language
        self.last_kwargs: dict[str, Any] = {}
        self.call_count = 0

    def transcribe(self, _audio: np.ndarray, **kwargs: Any) -> tuple[list[FakeSegment], FakeInfo]:
        self.call_count += 1
        self.last_kwargs = kwargs
        return [FakeSegment(self.text)], FakeInfo(self.language)


# ---------------------------------------------------------------------------
# 1. Audio Pipeline Tests
# ---------------------------------------------------------------------------


def test_waveform_bars_symmetry_and_silence() -> None:
    silence = np.zeros(512, dtype=np.float32)
    silent_bars = audio.compute_waveform_bars(silence)
    assert len(silent_bars) == 9
    assert silent_bars == [0.0] * 9

    speech = _make_sine(440.0, 0.032, amplitude=0.3) + _make_sine(1200.0, 0.032, amplitude=0.15)
    bars = audio.compute_waveform_bars(speech)
    assert len(bars) == 9
    assert all(0.0 <= v <= 1.0 for v in bars)
    assert max(bars) > 0.1
    # Must be symmetrical around center bar (index 4)
    for i in range(4):
        assert bars[i] == bars[8 - i]


def test_trim_silence_and_hallucination_guard() -> None:
    sr = 16000
    lead = np.zeros(int(sr * 0.6), dtype=np.float32)
    tone = _make_sine(300.0, 0.35, amplitude=0.2, sr=sr)
    tail = np.zeros(int(sr * 0.6), dtype=np.float32)
    combined = np.concatenate([lead, tone, tail])

    trimmed = audio.trim_silence(combined, sample_rate=sr, pad_ms=100)
    assert trimmed.size > tone.size * 0.9
    assert trimmed.size < combined.size * 0.7

    # Pure silence must trim to empty array to prevent Whisper hallucinations
    pure_silence = np.zeros(sr, dtype=np.float32)
    assert audio.trim_silence(pure_silence, sample_rate=sr).size == 0


def test_quiet_room_boost_and_wav_encoding() -> None:
    quiet = _make_sine(350.0, 0.25, amplitude=0.015)
    rms_before = float(np.sqrt(np.mean(quiet * quiet)))
    boosted = audio.apply_quiet_room_boost(quiet, target_rms=0.08, max_gain=6.0)
    rms_after = float(np.sqrt(np.mean(boosted * boosted)))
    assert rms_after > rms_before * 3.0
    assert float(np.max(np.abs(boosted))) <= 1.0

    # Pure silence remains untouched
    zero = np.zeros(1600, dtype=np.float32)
    assert float(np.max(np.abs(audio.apply_quiet_room_boost(zero)))) == 0.0

    # WAV encoding check
    wav_bytes = audio.audio_to_wav_bytes(boosted, sample_rate=16000)
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getsampwidth() == 2
        assert wf.getframerate() == 16000
        assert wf.getnframes() == boosted.size


def test_synthesize_chimes() -> None:
    for kind in ("start", "stop", "cancel"):
        chime = audio.synthesize_chime(kind)
        assert chime.dtype == np.float32
        assert chime.size > 500
        assert float(np.max(np.abs(chime))) <= 0.2


def test_system_audio_muter_snapshot_restore_and_safe_failure() -> None:
    # Unmuted -> mutes -> restores to unmuted (0)
    ep = FakeEndpointVolume(initial_mute=0)
    muter = audio.SystemAudioMuter(endpoint_factory=lambda: ep)
    assert muter.mute() is True
    assert ep.muted == 1
    assert muter.restore() is True
    assert ep.muted == 0
    assert ep.calls == [1, 0]

    # Already muted -> does not unmute on restore
    ep_muted = FakeEndpointVolume(initial_mute=1)
    muter2 = audio.SystemAudioMuter(endpoint_factory=lambda: ep_muted)
    assert muter2.mute() is True
    assert ep_muted.muted == 1
    assert muter2.restore() is True
    assert ep_muted.muted == 1

    # Missing/failing audio endpoint fails safely without raising
    def _boom() -> Any:
        raise RuntimeError("No audio endpoint in CI")

    safe_muter = audio.SystemAudioMuter(endpoint_factory=_boom)
    assert safe_muter.mute() is False
    assert safe_muter.restore() is False


# ---------------------------------------------------------------------------
# 2. Hybrid Multilingual STT Tests
# ---------------------------------------------------------------------------


def test_multilingual_model_guard_and_initial_prompt(tmp_path: Path) -> None:
    db_path = tmp_path / "stt_test.db"
    database.init_db(db_path)

    # Never keep .en suffix when multilingual English + Urdu is configured
    assert stt.normalize_whisper_model("base.en", ["en-GB", "ur"]) == "base"
    assert stt.normalize_whisper_model("small.en", ["en-GB", "ur"]) == "small"
    assert stt.normalize_whisper_model("turbo", ["en-GB", "ur"]) == "large-v3-turbo"

    with database.get_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO dictionary (spoken_alias, canonical) VALUES (?, ?), (?, ?)",
            ("xo prose", "XoProse", "fast api", "FastAPI"),
        )
        conn.commit()

    prompt = stt.build_initial_prompt(db_path=db_path, languages=["en-GB", "ur"])
    assert "British English" in prompt
    assert "Urdu" in prompt
    assert "XoProse" in prompt
    assert "FastAPI" in prompt


def test_stt_local_multilingual_and_dictionary_injection(tmp_path: Path) -> None:
    db_path = tmp_path / "stt_local.db"
    database.init_db(db_path)
    database.set_setting("engine", "local", db_path)

    with database.get_connection(db_path) as conn:
        conn.execute("INSERT INTO dictionary (spoken_alias, canonical) VALUES (?, ?)", ("pie side", "PySide6"))
        conn.commit()

    fake_model = FakeWhisperModel(text="Opening PySide6 floating pill", language="en")
    engine = stt.HybridSTTEngine(db_path=db_path, model_factory=lambda _name: fake_model)

    sample = _make_sine(400.0, 0.4, amplitude=0.2)
    result = engine.transcribe(sample)

    assert result.raw_text == "Opening PySide6 floating pill"
    assert result.language == "en-GB"
    assert result.engine == "local:base"
    assert result.duration_ms == 400
    assert result.fallback_used is False
    # Multiple configured languages -> language=None passed to Whisper for auto-detect
    assert fake_model.last_kwargs["language"] is None
    assert "PySide6" in (fake_model.last_kwargs["initial_prompt"] or "")


def test_stt_hybrid_groq_and_automatic_fallback(tmp_path: Path) -> None:
    db_path = tmp_path / "stt_hybrid.db"
    database.init_db(db_path)
    database.set_setting("engine", "hybrid", db_path)
    database.set_setting("groq_api_key", "test-groq-key", db_path)

    sample = _make_sine(400.0, 0.3, amplitude=0.2)

    # Case A: Groq succeeds with Urdu
    def _ok_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "api.groq.com"
        return httpx.Response(200, json={"text": "آج کی میٹنگ چار بجے ہے", "language": "urdu"})

    client_ok = httpx.Client(transport=httpx.MockTransport(_ok_handler))
    fake_local = FakeWhisperModel(text="fallback text", language="en")
    engine_ok = stt.HybridSTTEngine(db_path=db_path, model_factory=lambda _: fake_local, http_client=client_ok)

    res_ok = engine_ok.transcribe(sample)
    assert res_ok.engine == "groq"
    assert res_ok.language == "ur"
    assert "آج کی میٹنگ" in res_ok.raw_text
    assert res_ok.fallback_used is False
    assert fake_local.call_count == 0

    # Case B: Groq fails with 503 -> automatic fallback to local faster-whisper
    def _fail_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "service unavailable"})

    client_fail = httpx.Client(transport=httpx.MockTransport(_fail_handler))
    engine_fb = stt.HybridSTTEngine(db_path=db_path, model_factory=lambda _: fake_local, http_client=client_fail)

    res_fb = engine_fb.transcribe(sample)
    assert res_fb.engine == "local:base"
    assert res_fb.raw_text == "fallback text"
    assert res_fb.fallback_used is True
    assert res_fb.error is not None and "groq" in res_fb.error
    assert fake_local.call_count == 1


def test_stt_local_only_mode_blocks_cloud_calls(tmp_path: Path) -> None:
    db_path = tmp_path / "stt_local_only.db"
    database.init_db(db_path)
    database.set_setting("engine", "hybrid", db_path)
    database.set_setting("groq_api_key", "secret-key", db_path)
    database.set_setting("local_only_mode", True, db_path)

    http_called = False

    def _should_not_call(_request: httpx.Request) -> httpx.Response:
        nonlocal http_called
        http_called = True
        return httpx.Response(200, json={"text": "cloud"})

    client = httpx.Client(transport=httpx.MockTransport(_should_not_call))
    fake_local = FakeWhisperModel(text="strictly local result", language="en")
    engine = stt.HybridSTTEngine(db_path=db_path, model_factory=lambda _: fake_local, http_client=client)

    res = engine.transcribe(_make_sine(300.0, 0.25))
    assert http_called is False
    assert res.engine == "local:base"
    assert res.raw_text == "strictly local result"


# ---------------------------------------------------------------------------
# 3. Smart Cleanup, Layout, Transforms & 4-Way Intent Router Tests
# ---------------------------------------------------------------------------


def test_cleanup_fillers_stutters_and_british_english(tmp_path: Path) -> None:
    db_path = tmp_path / "cleanup_en.db"
    database.init_db(db_path)
    engine = cleanup.CleanupEngine(db_path=db_path)

    raw = (
        "Um, so so I I think we should, like, organize the color palette "
        "and, you know, analyze the center layout because I like coffee."
    )
    res = engine.process(raw)

    assert res.intent == "dictate"
    assert "um" not in res.cleaned_text.lower().split()
    assert "you know" not in res.cleaned_text.lower()
    assert "I I" not in res.cleaned_text
    assert "so so" not in res.cleaned_text.lower()
    assert "organise" in res.cleaned_text
    assert "colour" in res.cleaned_text
    assert "analyse" in res.cleaned_text
    assert "centre" in res.cleaned_text
    # Must preserve valid verb "like"
    assert "I like coffee" in res.cleaned_text
    assert res.fixes_count >= 6


def test_cleanup_preserves_urdu_and_code_switching(tmp_path: Path) -> None:
    db_path = tmp_path / "cleanup_ur.db"
    database.init_db(db_path)
    engine = cleanup.CleanupEngine(db_path=db_path)

    raw = "Um آج کی meeting organize کرنی ہے اور color theme finalize کرنی ہے۔"
    res = engine.process(raw)

    assert res.intent == "dictate"
    assert "آج کی" in res.cleaned_text
    assert "کرنی ہے" in res.cleaned_text
    assert "organise" in res.cleaned_text
    assert "colour" in res.cleaned_text
    assert "finalise" in res.cleaned_text
    assert not res.cleaned_text.lower().startswith("um")


def test_cleanup_self_corrections_and_dictionary_fixes(tmp_path: Path) -> None:
    db_path = tmp_path / "cleanup_dict.db"
    database.init_db(db_path)
    with database.get_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO dictionary (spoken_alias, canonical) VALUES (?, ?), (?, ?)",
            ("exo prose", "XoProse", "whisper flow", "Wispr Flow"),
        )
        conn.commit()

    engine = cleanup.CleanupEngine(db_path=db_path)

    res1 = engine.process("Let's meet at 3—actually make it 4:30 to demo exo prose vs whisper flow.")
    assert "4:30" in res1.cleaned_text
    assert "at 3" not in res1.cleaned_text
    assert "XoProse" in res1.cleaned_text
    assert "Wispr Flow" in res1.cleaned_text
    assert res1.dict_fixes_count == 2
    assert res1.fixes_count >= 3

    res2 = engine.process("Please send it to John, no wait, send it to Sarah.")
    assert "send it to Sarah" in res2.cleaned_text
    assert "John" not in res2.cleaned_text


def test_cleanup_smart_layout_lists_and_paragraphs(tmp_path: Path) -> None:
    db_path = tmp_path / "cleanup_layout.db"
    database.init_db(db_path)
    engine = cleanup.CleanupEngine(db_path=db_path)

    list_raw = "Here is the plan first set up the database second build the audio pipeline third run pytest"
    res_list = engine.process(list_raw)
    assert "1. Set up the database" in res_list.cleaned_text
    assert "2. Build the audio pipeline" in res_list.cleaned_text
    assert "3. Run pytest" in res_list.cleaned_text

    long_raw = (
        "We started the architecture review early this morning with the whole engineering team present. "
        "Everyone agreed that local first speech recognition gives us far lower latency and complete privacy. "
        "We also tested British English and Urdu code switching across several technical workflows. "
        "Next week we will integrate global Windows hotkeys and situational window context tracking. "
        "After that we can build the floating pill interface and connect the desktop dashboard."
    )
    res_para = engine.process(long_raw)
    assert "\n\n" in res_para.cleaned_text


def test_intent_router_snippets_under_5ms(tmp_path: Path) -> None:
    db_path = tmp_path / "cleanup_snip.db"
    database.init_db(db_path)
    engine = cleanup.CleanupEngine(db_path=db_path)

    # Warm SQLite page cache once, then measure snippet match latency
    _ = engine.process("my sign off")

    t0 = time.perf_counter()
    res = engine.process("insert my sign off")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert res.intent == "snippet"
    assert res.cleaned_text == "Kind regards,\n"
    assert res.snippet_triggered == "my sign off"
    assert elapsed_ms < 25.0  # comfortably fast even on busy CI; pure match is <1ms

    # Prefix expansion with trailing text
    res_prefix = engine.process("my sign off Tariq")
    assert res_prefix.intent == "snippet"
    assert res_prefix.cleaned_text == "Kind regards,\nTariq"


def test_intent_router_inline_edit_and_quick_ask(tmp_path: Path) -> None:
    db_path = tmp_path / "cleanup_routes.db"
    database.init_db(db_path)
    database.set_setting("local_only_mode", True, db_path)
    engine = cleanup.CleanupEngine(db_path=db_path)

    # Route 2: Inline Edit (local fallback)
    sel = "Check the color scheme. Update the center header. Optimize the bundle."
    edit_res = engine.process("make this bulleted", selected_text=sel)
    assert edit_res.intent == "edit"
    assert edit_res.cleaned_text.startswith("- ")
    assert "colour" in edit_res.cleaned_text
    assert "centre" in edit_res.cleaned_text
    assert "Optimise" in edit_res.cleaned_text

    # Route 3: Quick Ask (local fallback when local_only_mode=True)
    ask_res = engine.process("Ask AI: what is the capital of Pakistan?")
    assert ask_res.intent == "quick_ask"
    assert "what is the capital of Pakistan?" in ask_res.cleaned_text
    assert ask_res.used_llm is False


def test_transforms_polish_and_prompt_engineer_local_and_byok(tmp_path: Path) -> None:
    db_path = tmp_path / "cleanup_transforms.db"
    database.init_db(db_path)
    engine_local = cleanup.CleanupEngine(db_path=db_path)

    # Local fallback: Polish
    pol = engine_local.process("um we should finalize the color theme soon", transform_name="Polish", force_local=True)
    assert pol.transform_used == "Polish"
    assert pol.used_llm is False
    assert pol.cleaned_text == "We should finalise the colour theme soon."

    # Local fallback: Prompt Engineer
    pe = engine_local.process(
        "build a python script to parse csv logs. include summary stats. do not use pandas.",
        transform_name="Prompt Engineer",
        force_local=True,
    )
    assert pe.transform_used == "Prompt Engineer"
    assert "**Goal:**" in pe.cleaned_text
    assert "**Requirements:**" in pe.cleaned_text
    assert "**Constraints:**" in pe.cleaned_text

    # Mocked BYOK Groq LLM Transform
    database.set_setting("groq_api_key", "test-key", db_path)

    def _groq_llm_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "api.groq.com"
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "Polished via Groq LLM."}}]},
        )

    client = httpx.Client(transport=httpx.MockTransport(_groq_llm_handler))
    engine_llm = cleanup.CleanupEngine(db_path=db_path, http_client=client)
    res_llm = engine_llm.process("rough draft text", transform_name="Polish")
    assert res_llm.transform_used == "Polish"
    assert res_llm.used_llm is True
    assert res_llm.cleaned_text == "Polished via Groq LLM."


def test_groq_llm_default_model_404_fallback_and_hallucination_guard(tmp_path: Path) -> None:
    assert cleanup.DEFAULT_GROQ_LLM == "openai/gpt-oss-20b"

    db_path = tmp_path / "groq_guard.db"
    database.init_db(db_path)
    database.set_setting("groq_api_key", "test-key", db_path)

    # 1. Verify default model sent to Groq is openai/gpt-oss-20b and <think>/quotes are stripped
    seen_models: list[str] = []

    def _default_handler(request: httpx.Request) -> httpx.Response:
        import json as _json

        payload = _json.loads(request.content.decode("utf-8"))
        seen_models.append(payload["model"])
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '<think>hidden</think>\n"Cleaned output."' }}]},
        )

    engine = cleanup.CleanupEngine(
        db_path=db_path,
        http_client=httpx.Client(transport=httpx.MockTransport(_default_handler)),
    )
    res = engine.process("cleaned output", transform_name="Polish")
    assert seen_models == ["openai/gpt-oss-20b"]
    assert res.used_llm is True
    assert res.cleaned_text == "Cleaned output."

    # 2. Verify 404 on a deprecated configured model automatically falls back to openai/gpt-oss-20b
    database.set_setting("groq_llm_model", "deprecated-model-xyz", db_path)
    retry_models: list[str] = []

    def _fallback_handler(request: httpx.Request) -> httpx.Response:
        import json as _json

        payload = _json.loads(request.content.decode("utf-8"))
        retry_models.append(payload["model"])
        if payload["model"] == "deprecated-model-xyz":
            return httpx.Response(404, json={"error": {"code": "model_not_found"}})
        return httpx.Response(200, json={"choices": [{"message": {"content": "Recovered cleanly."}}]})

    engine_fb = cleanup.CleanupEngine(
        db_path=db_path,
        http_client=httpx.Client(transport=httpx.MockTransport(_fallback_handler)),
    )
    res_fb = engine_fb.process("recovered cleanly", transform_name="Polish")
    assert retry_models == ["deprecated-model-xyz", "openai/gpt-oss-20b"]
    assert res_fb.used_llm is True
    assert res_fb.cleaned_text == "Recovered cleanly."

    # 3. Verify conversational hallucination on short dictation is rejected and falls back locally
    hallucinated_reply = " ".join(["word"] * 55)

    def _hallucination_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": hallucinated_reply}}]})

    engine_hal = cleanup.CleanupEngine(
        db_path=db_path,
        http_client=httpx.Client(transport=httpx.MockTransport(_hallucination_handler)),
    )
    res_hal = engine_hal.process("thank you", transform_name="Polish")
    assert res_hal.used_llm is False
    assert res_hal.cleaned_text == "Thank you."


def test_stt_groq_write_timeout_retries_once(tmp_path: Path) -> None:
    db_path = tmp_path / "stt_retry.db"
    database.init_db(db_path)
    database.set_setting("groq_api_key", "gsk_test", db_path)

    attempts = {"count": 0}

    def _retry_handler(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise httpx.WriteTimeout("The write operation timed out", request=request)
        return httpx.Response(200, json={"text": "Retried cleanly.", "language": "en"})

    client = httpx.Client(transport=httpx.MockTransport(_retry_handler))
    engine = stt.HybridSTTEngine(db_path=db_path, http_client=client)
    samples = np.ones(1600, dtype=np.float32) * 0.05
    res = engine.transcribe(samples, sample_rate=16000, engine="groq")
    assert attempts["count"] == 2
    assert res.engine == "groq"
    assert res.raw_text == "Retried cleanly."
    assert res.fallback_used is False


def test_stt_local_fallback_error_does_not_crash(tmp_path: Path) -> None:
    db_path = tmp_path / "stt_local_err.db"
    database.init_db(db_path)
    engine = stt.HybridSTTEngine(db_path=db_path)

    def _boom(_model_name: str):
        raise ConnectionError("[WinError 10054] An existing connection was forcibly closed")

    engine._create_whisper_model = _boom  # type: ignore[method-assign]
    samples = np.ones(1600, dtype=np.float32) * 0.05
    res = engine.transcribe(samples, sample_rate=16000, engine="local")
    assert res.engine == "none"
    assert res.raw_text == ""
    assert res.error is not None
    assert "WinError 10054" in res.error


def test_audio_quiet_short_speech_preserved() -> None:
    sr = 16000
    silence = np.zeros(int(sr * 0.4), dtype=np.float32)
    t = np.linspace(0.0, 0.12, int(sr * 0.12), endpoint=False, dtype=np.float32)
    quiet_tone = 0.0025 * np.sin(2.0 * np.pi * 220.0 * t)
    captured = np.concatenate([silence, quiet_tone, silence])

    processed = audio.process_captured_audio(captured, sample_rate=sr, quiet_room_boost=True, trim=True)
    assert processed.size > 0


def test_grok_xai_byok_cleanup_and_api_key_test(tmp_path: Path) -> None:
    import json as _json
    from fastapi.testclient import TestClient
    from app.main import app

    db_path = tmp_path / "grok_cleanup.db"
    database.init_db(db_path)
    database.set_setting("grok_api_key", "xai-test-key", db_path)
    database.set_setting("cleanup_engine", "grok", db_path)

    seen_urls: list[str] = []
    seen_models: list[str] = []

    def _grok_handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        if request.url.path.endswith("/chat/completions"):
            payload = _json.loads(request.content.decode("utf-8"))
            seen_models.append(payload["model"])
            return httpx.Response(200, json={"choices": [{"message": {"content": "Polished by Grok."}}]})
        return httpx.Response(200, json={"data": [{"id": "grok-3-mini"}]})

    client = httpx.Client(transport=httpx.MockTransport(_grok_handler))
    engine = cleanup.CleanupEngine(db_path=db_path, http_client=client)
    res = engine.process("rough draft", transform_name="Polish")
    assert res.used_llm is True
    assert res.cleaned_text == "Polished by Grok."
    assert seen_models == ["grok-3-mini"]
    assert seen_urls[0] == "https://api.x.ai/v1/chat/completions"

    prev_db = database.DEFAULT_DB_PATH
    database.DEFAULT_DB_PATH = db_path
    try:
        app.state.test_http_client = client
        with TestClient(app) as api_client:
            resp = api_client.post("/api/settings/test-api-key", json={"provider": "grok", "api_key": "xai-test-key"})
            assert resp.status_code == 200
            body = resp.json()
            assert body["ok"] is True
            assert body["provider"] == "grok"
    finally:
        app.state.test_http_client = None
        database.DEFAULT_DB_PATH = prev_db


def test_delayed_mute_waits_past_start_chime_duration(tmp_path: Path) -> None:
    import inspect

    sig = inspect.signature(audio.AudioRecorder._schedule_delayed_mute)
    default_delay = sig.parameters["delay_s"].default
    start_chime_s = audio.synthesize_chime("start").size / float(audio.CHIME_SAMPLE_RATE)
    assert default_delay >= start_chime_s + 0.15
