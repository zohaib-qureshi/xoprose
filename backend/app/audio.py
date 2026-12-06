"""Phase 1 Audio Pipeline: 16kHz capture, 9-bar FFT metering, VAD trimming, chimes, and auto-mute."""

from __future__ import annotations

import io
import logging
import sys
import threading
import time
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Literal

import numpy as np

from app import database

logger = logging.getLogger(__name__)

DEFAULT_SAMPLE_RATE = 16000
CHIME_SAMPLE_RATE = 48000
DEFAULT_CHANNELS = 1
DEFAULT_BLOCKSIZE = 512  # ~32ms at 16kHz -> ~31fps
NUM_WAVEFORM_BARS = 9
LEVEL_UPDATE_INTERVAL_S = 1.0 / 30.0

ChimeKind = Literal["start", "stop", "complete", "cancel", "error"]
SoundPreset = Literal["crisp_glass", "warm_marimba", "minimal_pop"]


@dataclass(slots=True)
class AudioCaptureResult:
    """Processed audio returned when recording stops."""

    audio: np.ndarray
    sample_rate: int
    duration_ms: int
    raw_duration_ms: int
    has_speech: bool


def list_input_devices() -> list[dict[str, Any]]:
    """Return available microphone input devices from sounddevice."""
    try:
        import sounddevice as sd

        devices = sd.query_devices()
        default_in = sd.default.device[0] if isinstance(sd.default.device, (list, tuple)) else sd.default.device
        results: list[dict[str, Any]] = []
        for idx, dev in enumerate(devices):
            if int(dev.get("max_input_channels", 0)) > 0:
                results.append(
                    {
                        "index": idx,
                        "name": str(dev.get("name", f"Device {idx}")),
                        "channels": int(dev.get("max_input_channels", 1)),
                        "default_samplerate": float(dev.get("default_samplerate", DEFAULT_SAMPLE_RATE)),
                        "is_default": idx == default_in,
                    }
                )
        return results
    except Exception as exc:
        logger.debug("Unable to query audio input devices: %s", exc)
        return []


def compute_waveform_bars(
    samples: np.ndarray,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
    num_bars: int = NUM_WAVEFORM_BARS,
) -> list[float]:
    """Compute symmetrical normalized (0.0..1.0) FFT waveform bars from mono float32 audio.

    For 9 bars, computes 5 speech-band FFT energies (fundamental vocal band at the center,
    higher harmonics toward the outer edges) and mirrors them symmetrically.
    """
    if num_bars <= 0:
        return []

    arr = np.asarray(samples, dtype=np.float32).reshape(-1)
    if arr.size < 16:
        return [0.0] * num_bars

    rms = float(np.sqrt(np.mean(arr * arr)))
    if rms < 1e-4:
        return [0.0] * num_bars

    window = np.hanning(arr.size).astype(np.float32)
    spectrum = np.abs(np.fft.rfft(arr * window))
    freqs = np.fft.rfftfreq(arr.size, d=1.0 / float(sample_rate))

    half_count = (num_bars + 1) // 2  # 5 bands for 9 bars
    # Logarithmically spaced speech bands from 85 Hz to 5500 Hz
    band_edges = np.geomspace(85.0, min(5500.0, sample_rate * 0.48), half_count + 1)

    band_values: list[float] = []
    # Normalize spectrum magnitude relative to sqrt(N) so normal laptop mic speech (RMS ~0.015-0.06) animates vividly
    norm_scale = max(float(np.sqrt(arr.size)) * 0.14, 1.0)
    rms_gate = min(1.0, max(0.0, (rms - 0.0012) * 36.0))
    for i in range(half_count):
        low_hz, high_hz = band_edges[i], band_edges[i + 1]
        mask = (freqs >= low_hz) & (freqs < high_hz)
        if np.any(mask):
            mag = float(np.mean(spectrum[mask])) / norm_scale
        else:
            mag = rms * 4.0
        # Soft logarithmic compression for natural visual movement
        level = float(np.log1p(mag * 26.0) / np.log1p(26.0))
        # Modulate by RMS gate so quiet room background hiss stays near 0 while speech dances
        level = float(np.clip(level * (0.15 + 0.85 * rms_gate), 0.0, 1.0))
        band_values.append(round(level, 4))

    # Build symmetrical bar array with lowest/core vocal band at center
    if num_bars % 2 == 1:
        outer = list(reversed(band_values[1:]))
        bars = outer + [band_values[0]] + band_values[1:]
    else:
        outer = list(reversed(band_values))
        bars = outer + band_values

    return [float(np.clip(v, 0.0, 1.0)) for v in bars[:num_bars]]


def apply_quiet_room_boost(
    audio: np.ndarray,
    target_rms: float = 0.08,
    max_gain: float = 8.0,
    min_rms: float = 0.0008,
) -> np.ndarray:
    """Boost low-volume speech in quiet rooms while leaving pure silence untouched."""
    arr = np.asarray(audio, dtype=np.float32).reshape(-1)
    if arr.size == 0:
        return arr.copy()

    rms = float(np.sqrt(np.mean(arr * arr)))
    # Use 95th-percentile 20ms-frame RMS so leading/trailing silence doesn't dilute short utterances.
    frame_len = 320
    if arr.size >= frame_len:
        num_frames = arr.size // frame_len
        frames = arr[: num_frames * frame_len].reshape(num_frames, frame_len)
        frame_rms = np.sqrt(np.mean(frames * frames, axis=1))
        active_rms = float(np.percentile(frame_rms, 95))
    else:
        active_rms = rms

    effective_rms = max(rms, active_rms)
    if effective_rms < min_rms or effective_rms >= target_rms:
        return np.clip(arr, -1.0, 1.0).astype(np.float32, copy=False)

    gain = min(max_gain, target_rms / max(effective_rms, 1e-8))
    boosted = arr * gain
    # Soft-clip peaks gently above 0.95 to avoid harsh digital clipping
    peak = float(np.max(np.abs(boosted)))
    if peak > 0.98:
        boosted = np.tanh(boosted)
    return np.clip(boosted, -1.0, 1.0).astype(np.float32, copy=False)


def trim_silence(
    audio: np.ndarray,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
    frame_ms: int = 20,
    energy_threshold: float = 0.008,
    pad_ms: int = 180,
    min_speech_ms: int = 60,
) -> np.ndarray:
    """Trim leading and trailing silence using frame-level RMS energy gating.

    Returns an empty float32 array if no active speech above `min_speech_ms` is detected,
    preventing Whisper silence hallucinations.
    """
    arr = np.asarray(audio, dtype=np.float32).reshape(-1)
    if arr.size == 0:
        return np.zeros(0, dtype=np.float32)

    frame_len = max(1, int(sample_rate * frame_ms / 1000))
    num_frames = int(np.ceil(arr.size / frame_len))

    energies = np.empty(num_frames, dtype=np.float32)
    for i in range(num_frames):
        chunk = arr[i * frame_len : (i + 1) * frame_len]
        energies[i] = float(np.sqrt(np.mean(chunk * chunk)))

    # Adaptive floor: keep threshold at least energy_threshold, or 2.2x quietest 10th percentile
    noise_floor = float(np.percentile(energies, 10))
    adaptive_threshold = max(energy_threshold, min(noise_floor * 2.2, energy_threshold * 3.0))

    active_indices = np.where(energies >= adaptive_threshold)[0]
    if active_indices.size == 0:
        return np.zeros(0, dtype=np.float32)

    active_ms = int(active_indices.size * frame_ms)
    if active_ms < min_speech_ms:
        return np.zeros(0, dtype=np.float32)

    pad_frames = max(0, int(np.ceil(pad_ms / frame_ms)))
    start_frame = max(0, int(active_indices[0]) - pad_frames)
    end_frame = min(num_frames, int(active_indices[-1]) + 1 + pad_frames)

    start_sample = start_frame * frame_len
    end_sample = min(arr.size, end_frame * frame_len)
    return arr[start_sample:end_sample].astype(np.float32, copy=True)


def process_captured_audio(
    audio: np.ndarray,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
    quiet_room_boost: bool = True,
    trim: bool = True,
) -> np.ndarray:
    """Run quiet-room gain boost and silence trimming on captured float32 audio."""
    arr = np.asarray(audio, dtype=np.float32).reshape(-1)
    if arr.size == 0:
        return np.zeros(0, dtype=np.float32)

    if quiet_room_boost:
        arr = apply_quiet_room_boost(arr)
    if trim:
        arr = trim_silence(arr, sample_rate=sample_rate)
    return arr


def audio_to_wav_bytes(audio: np.ndarray, sample_rate: int = DEFAULT_SAMPLE_RATE) -> bytes:
    """Encode mono float32 (-1.0..1.0) numpy audio into 16-bit PCM WAV bytes."""
    arr = np.clip(np.asarray(audio, dtype=np.float32).reshape(-1), -1.0, 1.0)
    pcm16 = (arr * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm16.tobytes())
    return buf.getvalue()


def _render_resonant_note(
    freq: float,
    dur_s: float,
    sample_rate: int,
    *,
    harmonics: tuple[tuple[float, float], ...],
    decay_rate: float,
    pitch_bend_ratio: float = 1.0,
    transient_amount: float = 0.08,
    detune_amount: float = 0.14,
) -> np.ndarray:
    """Render a multi-layer acoustic note: harmonic decay, micro-detuned shimmer, and mallet transient."""
    n = max(1, int(sample_rate * dur_s))
    t = np.linspace(0.0, dur_s, n, endpoint=False, dtype=np.float32)

    if abs(pitch_bend_ratio - 1.0) > 1e-4:
        # Smooth exponential frequency glide over the first 22ms for organic pop/attack
        glide_tau = 0.013
        inst_freq = freq * (1.0 + (pitch_bend_ratio - 1.0) * np.exp(-t / glide_tau))
        phase = 2.0 * np.pi * np.cumsum(inst_freq) / float(sample_rate)
    else:
        phase = 2.0 * np.pi * freq * t

    # Layer 1: Primary harmonic body with per-partial decay (upper partials fade faster like real wood/glass)
    tone = np.zeros(n, dtype=np.float32)
    for mult, weight in harmonics:
        partial_decay = decay_rate * (1.0 + 0.55 * max(0.0, float(mult) - 1.0))
        partial_env = np.exp(-t * partial_decay).astype(np.float32)
        tone += float(weight) * np.sin(mult * phase) * partial_env

    # Layer 2: Subtle organic chorus / shimmer (±0.28% detuned fundamental + soft fifth)
    if detune_amount > 0.0:
        shimmer = (
            0.55 * np.sin(phase * 1.0028)
            + 0.45 * np.sin(phase * 0.9972)
        ) * np.exp(-t * (decay_rate * 0.92)).astype(np.float32)
        tone += float(detune_amount) * shimmer

    # Layer 3: Deterministic soft percussive attack transient (felt mallet / crystal tap)
    if transient_amount > 0.0:
        rng = np.random.default_rng(int(round(freq * 100)) & 0xFFFFFFFF)
        noise = rng.standard_normal(n).astype(np.float32)
        # Simple 1-pole low-pass + fast 6ms decay for warm tactile click without hiss
        alpha = 0.25
        filtered = np.empty_like(noise)
        acc = 0.0
        for idx in range(min(n, int(sample_rate * 0.025))):
            acc = acc + alpha * (float(noise[idx]) - acc)
            filtered[idx] = acc
        if n > int(sample_rate * 0.025):
            filtered[int(sample_rate * 0.025) :] = 0.0
        tap_env = np.exp(-t * 210.0).astype(np.float32)
        tone += float(transient_amount) * filtered * tap_env

    attack_samples = max(1, min(n, int(sample_rate * 0.0028)))
    attack = np.linspace(0.0, 1.0, attack_samples, dtype=np.float32)
    tone[:attack_samples] *= attack

    # Smooth 8ms tail fade-out to prevent zero-crossing clicks
    fade_samples = max(1, min(n, int(sample_rate * 0.008)))
    tone[-fade_samples:] *= np.linspace(1.0, 0.0, fade_samples, dtype=np.float32)
    return tone.astype(np.float32)


def _mix_layered_notes(
    notes: list[tuple[float, float, float, float]],
    sample_rate: int,
    *,
    harmonics: tuple[tuple[float, float], ...],
    decay_rate: float,
    amplitude: float,
    transient_amount: float = 0.08,
    detune_amount: float = 0.14,
    room_tail: bool = True,
) -> np.ndarray:
    """Mix overlapping multi-layer notes with an optional warm early-reflection room tail."""
    tail_pad_s = 0.040 if room_tail else 0.0
    total_dur = max(offset + dur for offset, _freq, dur, _bend in notes) + tail_pad_s
    total_samples = max(1, int(sample_rate * total_dur) + 1)
    mix = np.zeros(total_samples, dtype=np.float32)

    for offset_s, freq, dur_s, bend in notes:
        note = _render_resonant_note(
            freq,
            dur_s,
            sample_rate,
            harmonics=harmonics,
            decay_rate=decay_rate,
            pitch_bend_ratio=bend,
            transient_amount=transient_amount,
            detune_amount=detune_amount,
        )
        start_idx = int(sample_rate * offset_s)
        end_idx = min(total_samples, start_idx + note.size)
        if end_idx > start_idx:
            mix[start_idx:end_idx] += note[: end_idx - start_idx]

    # Subtle 3-tap early-reflection room tail so cues bloom naturally instead of cutting off dry
    if room_tail and total_samples > 64:
        dry = mix.copy()
        for delay_s, gain in ((0.016, 0.14), (0.032, 0.07), (0.044, 0.032)):
            shift = int(sample_rate * delay_s)
            if shift < total_samples:
                mix[shift:] += dry[: total_samples - shift] * gain
        fade = max(1, min(total_samples, int(sample_rate * 0.015)))
        mix[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)

    peak = float(np.max(np.abs(mix))) if mix.size else 0.0
    if peak > 1e-6:
        mix = (mix / peak) * float(amplitude)
    return mix.astype(np.float32)


def synthesize_chime(
    kind: ChimeKind = "start",
    sample_rate: int = CHIME_SAMPLE_RATE,
    *,
    preset: str = "crisp_glass",
    volume: float = 0.7,
) -> np.ndarray:
    """Synthesize a studio-grade, non-robotic multi-layer acoustic notification cue."""
    clamped_vol = max(0.0, min(1.0, float(volume)))
    normalized_preset = str(preset or "crisp_glass").strip().lower()
    if normalized_preset not in {"crisp_glass", "warm_marimba", "minimal_pop"}:
        normalized_preset = "crisp_glass"

    # Keep peak <= 0.19 at max volume for gentle, non-clipping synthesis (playback applies gain)
    base_amp = 0.18 * clamped_vol

    if normalized_preset == "warm_marimba":
        harmonics = ((1.0, 1.0), (2.0, 0.28), (3.0, 0.08), (4.0, 0.025))
        decay_rate = 15.5
        transient_amount = 0.11
        detune_amount = 0.16
        room_tail = True
        spec = {
            "start": [(0.0, 440.0, 0.070, 0.94), (0.065, 659.25, 0.115, 0.98)],     # A4 -> E5 clear two-note rise
            "stop": [(0.0, 523.25, 0.115, 1.02), (0.044, 392.00, 0.145, 1.0)],      # C5 -> G4 soft settle
            "complete": [(0.0, 493.88, 0.110, 0.98), (0.042, 739.99, 0.155, 0.99), (0.086, 987.77, 0.185, 1.0)],  # B4->F#5->B5
            "cancel": [(0.0, 349.23, 0.105, 1.04), (0.042, 293.66, 0.130, 1.0)],    # F4 -> D4 muted drop
            "error": [(0.0, 293.66, 0.095, 1.0), (0.085, 261.63, 0.115, 1.0)],      # D4 -> C4 warm double-tap
        }
    elif normalized_preset == "minimal_pop":
        harmonics = ((1.0, 1.0), (2.0, 0.14), (3.0, 0.03))
        decay_rate = 34.0
        transient_amount = 0.09
        detune_amount = 0.06
        room_tail = False
        base_amp *= 0.90
        spec = {
            "start": [(0.0, 587.33, 0.075, 0.74)],                                  # Crisp organic wood-drop rise
            "stop": [(0.0, 440.0, 0.068, 1.16)],                                    # Soft downward drop
            "complete": [(0.0, 587.33, 0.062, 0.88), (0.034, 880.0, 0.082, 0.94)],  # Tactile fifth tick
            "cancel": [(0.0, 329.63, 0.065, 1.18)],                                 # Muted low pop
            "error": [(0.0, 293.66, 0.055, 1.0), (0.072, 261.63, 0.068, 1.0)],
        }
    else:
        # "crisp_glass" (Default — studio-grade acoustic bell/marimba hybrid)
        harmonics = ((1.0, 1.0), (2.0, 0.28), (2.756, 0.12), (4.0, 0.045))
        decay_rate = 18.0
        transient_amount = 0.085
        detune_amount = 0.15
        room_tail = True
        spec = {
            "start": [(0.0, 659.25, 0.072, 0.94), (0.065, 987.77, 0.115, 0.98)],     # E5 -> B5 crisp two-note rise
            "stop": [(0.0, 587.33, 0.110, 1.02), (0.042, 440.00, 0.145, 1.0)],      # D5 -> A4 warm resolve
            "complete": [(0.0, 587.33, 0.105, 0.97), (0.040, 880.00, 0.145, 0.99), (0.082, 1174.66, 0.180, 1.0)], # D5->A5->D6
            "cancel": [(0.0, 392.00, 0.100, 1.05), (0.040, 293.66, 0.125, 1.0)],    # G4 -> D4 soft drop
            "error": [(0.0, 329.63, 0.090, 1.0), (0.080, 293.66, 0.110, 1.0)],      # E4 -> D4 gentle double-tap
        }

    notes = spec.get(kind, spec["start"])
    return _mix_layered_notes(
        notes,
        sample_rate,
        harmonics=harmonics,
        decay_rate=decay_rate,
        amplitude=base_amp,
        transient_amount=transient_amount,
        detune_amount=detune_amount,
        room_tail=room_tail,
    )


def _read_sound_preferences(
    db_path: Path | str | None = None,
    preset: str | None = None,
    volume: float | None = None,
) -> tuple[str, float]:
    resolved_preset = preset
    resolved_volume = volume
    if resolved_preset is None:
        try:
            resolved_preset = str(
                database.get_setting("sound_preset", default="crisp_glass", db_path=db_path)
            )
        except Exception:
            resolved_preset = "crisp_glass"
    if resolved_volume is None:
        try:
            resolved_volume = float(
                database.get_setting("sound_volume", default=0.7, db_path=db_path)
            )
        except Exception:
            resolved_volume = 0.7
    return resolved_preset, max(0.0, min(1.0, float(resolved_volume)))


def play_chime_async(
    kind: ChimeKind = "start",
    enabled: bool = True,
    sample_rate: int = CHIME_SAMPLE_RATE,
    *,
    preset: str | None = None,
    volume: float | None = None,
    db_path: Path | str | None = None,
) -> threading.Thread | None:
    """Play a synthesized chime on a daemon thread without blocking capture."""
    if not enabled:
        return None

    resolved_preset, resolved_volume = _read_sound_preferences(
        db_path=db_path,
        preset=preset,
        volume=volume,
    )
    if resolved_volume <= 0.0:
        return None

    samples = synthesize_chime(
        kind=kind,
        sample_rate=sample_rate,
        preset=resolved_preset,
        volume=resolved_volume,
    )
    # Apply playback gain so subtle synthesized chimes remain clearly audible at typical
    # Windows master volume levels while keeping synthesize_chime() normalized <= 0.2.
    play_samples = np.clip(samples * 3.2, -0.85, 0.85)

    def _worker() -> None:
        if sys.platform == "win32":
            try:
                import winsound

                wav_bytes = audio_to_wav_bytes(play_samples, sample_rate=sample_rate)
                # Synchronous inside this daemon thread so wav_bytes stays alive for playback,
                # routes to the current Windows default output device, and avoids PortAudio contention.
                winsound.PlaySound(wav_bytes, winsound.SND_MEMORY | winsound.SND_NODEFAULT)
                return
            except Exception as exc:
                logger.debug("winsound chime playback fallback (%s): %s", kind, exc)

        try:
            import sounddevice as sd

            sd.play(play_samples, samplerate=sample_rate, blocking=True)
        except Exception as exc:
            logger.debug("Skipping chime playback (%s): %s", kind, exc)

    thread = threading.Thread(target=_worker, name=f"xoprose-chime-{kind}", daemon=True)
    thread.start()
    return thread


class SystemAudioMuter:
    """Safely mute and restore Windows system audio while dictating using pycaw."""

    def __init__(self, endpoint_factory: Callable[[], Any] | None = None) -> None:
        self._endpoint_factory = endpoint_factory
        self._lock = threading.Lock()
        self._endpoint: Any = None
        self._prior_mute: int | None = None
        self._did_mute: bool = False

    def _acquire_endpoint(self) -> Any:
        if self._endpoint_factory is not None:
            return self._endpoint_factory()

        try:
            import comtypes

            comtypes.CoInitialize()
        except Exception:
            pass

        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

        devices = AudioUtilities.GetSpeakers()
        if devices is None:
            return None

        # pycaw >= 2025 exposes EndpointVolume directly on AudioDevice; older uses Activate()
        if hasattr(devices, "EndpointVolume") and devices.EndpointVolume is not None:
            return devices.EndpointVolume

        interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        return interface.QueryInterface(IAudioEndpointVolume)

    def mute(self) -> bool:
        """Snapshot current mute state and mute system playback. Never raises."""
        with self._lock:
            if self._did_mute:
                return True
            try:
                endpoint = self._acquire_endpoint()
                if endpoint is None:
                    return False
                prior = int(endpoint.GetMute())
                self._endpoint = endpoint
                self._prior_mute = prior
                if prior == 0:
                    endpoint.SetMute(1, None)
                self._did_mute = True
                return True
            except Exception as exc:
                logger.debug("SystemAudioMuter.mute unavailable: %s", exc)
                self._endpoint = None
                self._prior_mute = None
                self._did_mute = False
                return False

    def restore(self) -> bool:
        """Restore prior mute state if we muted it. Safe to call repeatedly."""
        with self._lock:
            if not self._did_mute:
                return False
            endpoint = self._endpoint
            prior = self._prior_mute
            self._endpoint = None
            self._prior_mute = None
            self._did_mute = False
            if endpoint is None or prior is None:
                return False
            try:
                endpoint.SetMute(int(prior), None)
                return True
            except Exception as exc:
                logger.debug("SystemAudioMuter.restore failed: %s", exc)
                return False

    def __enter__(self) -> SystemAudioMuter:
        self.mute()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.restore()


class AudioRecorder:
    """Low-latency 16kHz mono microphone recorder with 30fps 9-bar metering and auto-mute."""

    def __init__(
        self,
        *,
        sample_rate: int = DEFAULT_SAMPLE_RATE,
        device: int | str | None = None,
        on_levels: Callable[[list[float]], None] | None = None,
        mute_system_audio: bool | None = None,
        notification_sounds: bool | None = None,
        quiet_room_boost: bool | None = None,
        db_path: Path | str | None = None,
        muter: SystemAudioMuter | None = None,
    ) -> None:
        self.sample_rate = sample_rate
        self.device = device
        self.on_levels = on_levels
        self.db_path = db_path
        self._muter = muter or SystemAudioMuter()

        self._mute_override = mute_system_audio
        self._chimes_override = notification_sounds
        self._boost_override = quiet_room_boost

        self._lock = threading.Lock()
        self._chunks: list[np.ndarray] = []
        self._stream: Any = None
        self._recording = False
        self._mute_timer: threading.Timer | None = None
        self._current_levels: list[float] = [0.0] * NUM_WAVEFORM_BARS
        self._last_level_emit = 0.0

    def _setting(self, key: str, override: bool | None, default: bool) -> bool:
        if override is not None:
            return override
        try:
            return bool(database.get_setting(key, default=default, db_path=self.db_path))
        except Exception:
            return default

    @property
    def is_recording(self) -> bool:
        with self._lock:
            return self._recording

    @property
    def current_levels(self) -> list[float]:
        with self._lock:
            return list(self._current_levels)

    def _audio_callback(
        self,
        indata: np.ndarray,
        _frames: int,
        _time_info: Any,
        status: Any,
    ) -> None:
        if status:
            logger.debug("Audio input status: %s", status)

        mono = np.asarray(indata[:, 0] if indata.ndim > 1 else indata, dtype=np.float32).copy()
        now = time.monotonic()
        emit_levels: list[float] | None = None

        with self._lock:
            if not self._recording:
                return
            self._chunks.append(mono)
            if now - self._last_level_emit >= LEVEL_UPDATE_INTERVAL_S:
                raw_bars = compute_waveform_bars(mono, sample_rate=self.sample_rate)
                # Exponential moving average for smooth 30fps animation
                smoothed = [
                    round(0.45 * prev + 0.55 * curr, 4)
                    for prev, curr in zip(self._current_levels, raw_bars)
                ]
                self._current_levels = smoothed
                self._last_level_emit = now
                emit_levels = list(smoothed)

        if emit_levels is not None and self.on_levels is not None:
            try:
                self.on_levels(emit_levels)
            except Exception as exc:
                logger.debug("on_levels callback error: %s", exc)

    def _cancel_mute_timer(self) -> None:
        with self._lock:
            timer = self._mute_timer
            self._mute_timer = None
        if timer is not None:
            timer.cancel()

    def _schedule_delayed_mute(self, delay_s: float = 0.38) -> None:
        self._cancel_mute_timer()

        def _do_mute() -> None:
            with self._lock:
                self._mute_timer = None
                still_recording = self._recording
            if still_recording:
                self._muter.mute()

        timer = threading.Timer(delay_s, _do_mute)
        timer.daemon = True
        with self._lock:
            self._mute_timer = timer
        timer.start()

    def start(self) -> None:
        """Start microphone capture, optional system audio mute, and start chime."""
        self._cancel_mute_timer()
        with self._lock:
            if self._recording:
                return
            self._chunks = []
            self._current_levels = [0.0] * NUM_WAVEFORM_BARS
            self._last_level_emit = 0.0

        use_chimes = self._setting("notification_sounds", self._chimes_override, True)
        use_mute = self._setting("mute_audio_while_dictating", self._mute_override, True)

        if use_chimes:
            play_chime_async("start", enabled=True, db_path=self.db_path)
        if use_mute and not use_chimes:
            self._muter.mute()

        try:
            import sounddevice as sd

            stream = sd.InputStream(
                samplerate=self.sample_rate,
                channels=DEFAULT_CHANNELS,
                dtype="float32",
                blocksize=DEFAULT_BLOCKSIZE,
                device=self.device,
                callback=self._audio_callback,
            )
            with self._lock:
                self._stream = stream
                self._recording = True
            stream.start()
            if use_mute and use_chimes:
                self._schedule_delayed_mute()
        except Exception:
            self._cancel_mute_timer()
            self._muter.restore()
            with self._lock:
                self._stream = None
                self._recording = False
            raise

    def stop(self) -> AudioCaptureResult:
        """Stop capture, restore system audio, trim silence, and return processed audio."""
        self._cancel_mute_timer()
        stream: Any = None
        chunks: list[np.ndarray] = []
        with self._lock:
            self._recording = False
            stream = self._stream
            self._stream = None
            chunks = self._chunks
            self._chunks = []
            self._current_levels = [0.0] * NUM_WAVEFORM_BARS

        try:
            if stream is not None:
                stream.stop()
                stream.close()
        finally:
            self._muter.restore()

        use_chimes = self._setting("notification_sounds", self._chimes_override, True)
        if use_chimes:
            play_chime_async("stop", enabled=True, db_path=self.db_path)

        if not chunks:
            return AudioCaptureResult(
                audio=np.zeros(0, dtype=np.float32),
                sample_rate=self.sample_rate,
                duration_ms=0,
                raw_duration_ms=0,
                has_speech=False,
            )

        raw = np.concatenate(chunks).astype(np.float32, copy=False)
        raw_duration_ms = int(round((raw.size / float(self.sample_rate)) * 1000.0))

        use_boost = self._setting("quiet_room_boost", self._boost_override, True)
        processed = process_captured_audio(
            raw,
            sample_rate=self.sample_rate,
            quiet_room_boost=use_boost,
            trim=True,
        )
        duration_ms = int(round((processed.size / float(self.sample_rate)) * 1000.0))
        return AudioCaptureResult(
            audio=processed,
            sample_rate=self.sample_rate,
            duration_ms=duration_ms,
            raw_duration_ms=raw_duration_ms,
            has_speech=processed.size > 0,
        )

    def cancel(self) -> None:
        """Abort recording immediately, discard audio, and restore system audio."""
        self._cancel_mute_timer()
        stream: Any = None
        with self._lock:
            self._recording = False
            stream = self._stream
            self._stream = None
            self._chunks = []
            self._current_levels = [0.0] * NUM_WAVEFORM_BARS

        try:
            if stream is not None:
                stream.stop()
                stream.close()
        finally:
            self._muter.restore()

        use_chimes = self._setting("notification_sounds", self._chimes_override, True)
        if use_chimes:
            play_chime_async("cancel", enabled=True, db_path=self.db_path)
