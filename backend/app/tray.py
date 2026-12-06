"""Phase 3 Desktop Runtime Orchestrator, System Tray, and Windows Launch-at-Login Manager."""

from __future__ import annotations

import argparse
import logging
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
from typing import Any, Callable, Literal, Protocol
import webbrowser

from PIL import Image, ImageDraw
from PySide6 import QtCore, QtGui, QtWidgets

from app import database
from app.audio import AudioCaptureResult, AudioRecorder, ChimeKind, play_chime_async
from app.cleanup import CleanupEngine, CleanupResult
from app.context_engine import ContextEngine, ContextEnvelope
from app.feedback import PostPasteEditWatcher
from app.hotkeys import GlobalHotkeyManager
from app.hud import FloatingPillHUD, format_hotkey_display
from app.stt import HybridSTTEngine, TranscriptionResult
from app.ws_hub import ws_hub

logger = logging.getLogger(__name__)

STARTUP_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
STARTUP_VALUE_NAME = "XoProse"
DASHBOARD_URL = os.environ.get("XOPROSE_DASHBOARD_URL", "http://localhost:8765")
REPO_ROOT = Path(__file__).resolve().parents[2]
ENGINE_CHOICES: tuple[str, ...] = ("hybrid", "local", "groq", "grok", "gemini", "openai")

ENGINE_LABELS: dict[str, str] = {
    "hybrid": "Hybrid (Auto)",
    "local": "Local Whisper",
    "groq": "Groq",
    "grok": "Grok (xAI)",
    "gemini": "Gemini",
    "openai": "OpenAI",
}


def open_desktop_app_window(url: str) -> bool:
    """Open XoProse in a standalone Edge/Chrome --app window (no tabs/URL bar), falling back to browser."""
    if sys.platform == "win32":
        candidates = [
            shutil.which("msedge"),
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            shutil.which("chrome"),
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        ]
        for exe in candidates:
            if exe and Path(exe).exists():
                try:
                    subprocess.Popen(
                        [exe, f"--app={url}", "--window-size=1280,840"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    return True
                except Exception as exc:
                    logger.debug("Failed to launch app window via %s: %s", exe, exc)
    return bool(webbrowser.open(url))


class RegistryBackend(Protocol):
    """Protocol for HKCU Run registry operations (injectable for tests)."""

    def get_value(self, key_path: str, name: str) -> str | None: ...
    def set_value(self, key_path: str, name: str, value: str) -> None: ...
    def delete_value(self, key_path: str, name: str) -> bool: ...


class WinRegBackend:
    """Windows HKCU registry backend via winreg."""

    def get_value(self, key_path: str, name: str) -> str | None:
        if sys.platform != "win32":
            return None
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_READ) as key:
                val, _reg_type = winreg.QueryValueEx(key, name)
                return str(val)
        except FileNotFoundError:
            return None

    def set_value(self, key_path: str, name: str, value: str) -> None:
        if sys.platform != "win32":
            return
        import winreg

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, str(value))

    def delete_value(self, key_path: str, name: str) -> bool:
        if sys.platform != "win32":
            return False
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, name)
            return True
        except FileNotFoundError:
            return False


def default_startup_command() -> str:
    """Build the Windows Run command for launching unified XoProse silently."""
    vbs_launcher = REPO_ROOT / "start_xoprose.vbs"
    if vbs_launcher.is_file():
        return f'wscript.exe //B //Nologo "{vbs_launcher}"'
    exe = Path(sys.executable)
    if exe.name.lower() == "python.exe":
        pythonw = exe.with_name("pythonw.exe")
        if pythonw.exists():
            exe = pythonw
    return f'"{exe}" -m app.launcher'


class LaunchAtLoginManager:
    """Manages Windows HKCU Run startup registration synced with SQLite `launch_at_login`."""

    def __init__(
        self,
        *,
        db_path: Path | str | None = None,
        registry: RegistryBackend | None = None,
        command: str | None = None,
        value_name: str = STARTUP_VALUE_NAME,
    ) -> None:
        self.db_path = db_path
        self._registry: RegistryBackend = registry or WinRegBackend()
        self.command = command or default_startup_command()
        self.value_name = value_name

    def is_enabled(self) -> bool:
        try:
            return self._registry.get_value(STARTUP_REG_PATH, self.value_name) is not None
        except Exception as exc:
            logger.debug("LaunchAtLoginManager.is_enabled failed: %s", exc)
            return False

    def set_enabled(self, enabled: bool, *, sync_db: bool = True) -> bool:
        target = bool(enabled)
        if self.value_name == STARTUP_VALUE_NAME:
            self._registry.delete_value(STARTUP_REG_PATH, "XoFlow")
        if target:
            self._registry.set_value(STARTUP_REG_PATH, self.value_name, self.command)
        else:
            self._registry.delete_value(STARTUP_REG_PATH, self.value_name)

        if sync_db:
            try:
                database.set_setting("launch_at_login", target, db_path=self.db_path)
            except Exception as exc:
                logger.debug("Could not persist launch_at_login setting: %s", exc)
        return self.is_enabled()

    def sync_from_db(self) -> bool:
        try:
            enabled = bool(database.get_setting("launch_at_login", default=False, db_path=self.db_path))
        except Exception:
            enabled = False
        return self.set_enabled(enabled, sync_db=False)


def create_tray_icon(
    state: Literal["idle", "recording", "processing"] = "idle",
    size: int = 64,
) -> QtGui.QIcon:
    """Render a crisp XoProse waveform icon with Pillow and return a QIcon."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad = max(2, size // 16)
    radius = max(8, size // 4)
    if state == "recording":
        bg = (17, 18, 22, 255)
        bar_color = (255, 255, 255, 255)
    elif state == "processing":
        bg = (51, 65, 85, 255)
        bar_color = (45, 212, 191, 255)
    else:
        bg = (15, 118, 110, 255)  # Deep editorial teal
        bar_color = (255, 255, 255, 255)

    draw.rounded_rectangle((pad, pad, size - pad - 1, size - pad - 1), radius=radius, fill=bg)

    # 5 crisp symmetrical waveform bars
    bar_heights = (0.28, 0.48, 0.66, 0.48, 0.28)
    bar_w = max(3, int(round(size * 0.08)))
    gap = max(2, int(round(size * 0.06)))
    total_w = len(bar_heights) * bar_w + (len(bar_heights) - 1) * gap
    start_x = (size - total_w) // 2
    cy = size // 2

    for idx, ratio in enumerate(bar_heights):
        bh = max(4, int(round(size * ratio)))
        x0 = start_x + idx * (bar_w + gap)
        y0 = cy - bh // 2
        x1 = x0 + bar_w
        y1 = y0 + bh
        draw.rounded_rectangle((x0, y0, x1, y1), radius=max(1, bar_w // 2), fill=bar_color)

    if state == "recording":
        dot_r = max(4, size // 9)
        cx = size - pad - dot_r - 1
        dy = pad + dot_r + 1
        draw.ellipse((cx - dot_r, dy - dot_r, cx + dot_r, dy + dot_r), fill=(239, 68, 68, 255))

    raw = img.tobytes("raw", "RGBA")
    qimage = QtGui.QImage(raw, size, size, size * 4, QtGui.QImage.Format.Format_RGBA8888).copy()
    return QtGui.QIcon(QtGui.QPixmap.fromImage(qimage))


def save_history_entry(
    *,
    raw_text: str,
    cleaned_text: str,
    app_name: str = "",
    window_title: str = "",
    category: str = "Other",
    mode_name: str = "",
    transform_used: str = "",
    intent: str = "dictate",
    engine: str = "local",
    language: str = "en-GB",
    duration_ms: int = 0,
    latency_ms: int = 0,
    fixes_count: int = 0,
    dict_fixes_count: int = 0,
    source_device: str = "desktop",
    word_count: int | None = None,
    db_path: Path | str | None = None,
) -> int:
    """Persist a completed dictation/edit/quick-ask entry to SQLite `history`."""
    computed_words = len(cleaned_text.split()) if word_count is None else int(word_count)
    with database.get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO history (
                raw_text, cleaned_text, app_name, window_title, category,
                mode_name, transform_used, intent, engine, language,
                word_count, duration_ms, latency_ms, source_device,
                fixes_count, dict_fixes_count
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                computed_words,
                int(duration_ms),
                int(latency_ms),
                source_device,
                int(fixes_count),
                int(dict_fixes_count),
            ),
        )
        conn.commit()
        return int(cur.lastrowid or 0)


def _fetch_history_dict(entry_id: int, db_path: Path | str | None = None) -> dict[str, Any] | None:
    if entry_id <= 0:
        return None
    try:
        with database.get_connection(db_path) as conn:
            row = conn.execute("SELECT * FROM history WHERE id = ?", (entry_id,)).fetchone()
            return dict(row) if row is not None else None
    except Exception:
        return None


class DesktopPipelineCoordinator:
    """Thread-safe coordinator connecting Hotkeys, ContextEngine, AudioRecorder, STT, Cleanup, HUD & History."""

    def __init__(
        self,
        *,
        hud: FloatingPillHUD,
        context_engine: ContextEngine | None = None,
        audio_recorder: AudioRecorder | None = None,
        stt_engine: HybridSTTEngine | None = None,
        cleanup_engine: CleanupEngine | None = None,
        hotkey_manager: GlobalHotkeyManager | None = None,
        edit_watcher: PostPasteEditWatcher | None = None,
        db_path: Path | str | None = None,
        on_state_change: Callable[[str], None] | None = None,
        run_workers_sync: bool = False,
    ) -> None:
        self.hud = hud
        self.db_path = db_path
        self.context_engine = context_engine or ContextEngine(db_path=db_path)
        self.audio_recorder = audio_recorder or AudioRecorder(db_path=db_path)
        self.stt_engine = stt_engine or HybridSTTEngine(db_path=db_path)
        self.cleanup_engine = cleanup_engine or CleanupEngine(db_path=db_path)
        self.hotkey_manager = hotkey_manager
        self.edit_watcher = edit_watcher or PostPasteEditWatcher(
            db_path=db_path,
            on_learned=self._on_feedback_learned,
        )
        self.startup_manager: LaunchAtLoginManager | None = None
        self.on_state_change = on_state_change
        self.run_workers_sync = bool(run_workers_sync)

        self._lock = threading.Lock()
        self._pipeline_state: Literal["idle", "recording", "processing"] = "idle"
        self._session_id: int = 0
        self._active_context: ContextEnvelope | None = None
        self._pending_transform: str | None = None
        self._worker_done = threading.Event()
        self._worker_done.set()

        # Wire AudioRecorder 30fps levels -> HUD (both callback push and 60fps GUI-thread poll)
        self.audio_recorder.on_levels = self._handle_audio_levels
        self.hud.level_provider = lambda: self.audio_recorder.current_levels

        # Wire HUD signals
        self.hud.dictate_requested.connect(self.toggle_dictation)
        self.hud.polish_requested.connect(self._on_hud_polish_requested)
        self.hud.cancel_requested.connect(self.cancel_dictation)
        self.hud.confirm_requested.connect(self.stop_dictation)
        self.hud.quick_ask_copy_requested.connect(self.copy_quick_ask_answer)
        self.hud.quick_ask_paste_requested.connect(self.paste_quick_ask_answer)

        # Wire GlobalHotkeyManager callbacks if provided
        if self.hotkey_manager is not None:
            self.hotkey_manager.on_dictate_start = self.start_dictation
            self.hotkey_manager.on_dictate_stop = self.stop_dictation
            self.hotkey_manager.on_transform_trigger = self.trigger_transform
            self.hotkey_manager.on_cancel = self.cancel_dictation
            self.hud.post_hotkey_label(self.hotkey_manager.state_machine.dictation_hotkey.canonical)

    @property
    def pipeline_state(self) -> Literal["idle", "recording", "processing"]:
        with self._lock:
            return self._pipeline_state

    def _on_feedback_learned(self, recorded: list[dict[str, Any]]) -> None:
        if ws_hub.coordinator is self and any(int(r.get("promoted_to_dict", 0)) == 1 for r in recorded):
            ws_hub.broadcast_threadsafe(
                "data_changed",
                {"entity": "dictionary", "action": "auto_learned", "count": len(recorded)},
            )

    def _notify_state(self, state: str) -> None:
        if self.on_state_change is not None:
            try:
                self.on_state_change(state)
            except Exception as exc:
                logger.debug("on_state_change callback error: %s", exc)

    def _handle_audio_levels(self, levels: list[float]) -> None:
        self.hud.post_levels(levels)

    def _idle_hud_state(self) -> Literal["idle_bar", "hidden"]:
        return "idle_bar" if self.hud.show_flow_bar else "hidden"

    def _play_feedback(self, kind: ChimeKind) -> None:
        try:
            enabled = self.audio_recorder._setting(
                "notification_sounds",
                self.audio_recorder._chimes_override,
                True,
            )
            if enabled:
                play_chime_async(kind, enabled=True, db_path=self.db_path)
        except Exception as exc:
            logger.debug("Feedback chime (%s) skipped: %s", kind, exc)

    def start_dictation(self, pending_transform: str | None = None) -> bool:
        """Capture context, show active pill HUD, and begin microphone capture."""
        with self._lock:
            if self._pipeline_state != "idle":
                return False

        # Fast <2ms window lookup without injecting Ctrl+C during hotkey press/double-tap
        envelope = self.context_engine.capture_context(include_selection=False)

        with self._lock:
            if self._pipeline_state != "idle":
                return False
            self._session_id += 1
            session_id = self._session_id
            self._pipeline_state = "recording"
            self._active_context = envelope
            self._pending_transform = pending_transform

        self.edit_watcher.cancel()
        badge = f"{pending_transform} • {envelope.badge_label()}" if pending_transform else envelope.badge_label()
        if self.hotkey_manager is not None:
            self.hotkey_manager.set_dictation_active(True)

        if ws_hub.coordinator is self:
            ws_hub.update_state(
                "recording",
                context_badge=badge,
                pending_transform=pending_transform,
            )

        self.hud.post_context_badge(badge)
        self.hud.post_state("recording")
        self._notify_state("recording")
        print(f"[XoProse] Recording... ({badge})", flush=True)

        try:
            self.audio_recorder.start()
        except Exception as exc:
            logger.exception("AudioRecorder.start failed: %s", exc)
            with self._lock:
                if self._session_id == session_id:
                    self._pipeline_state = "idle"
                    self._active_context = None
                    self._pending_transform = None
            if self.hotkey_manager is not None:
                self.hotkey_manager.set_dictation_active(False)
            self.hud.post_state(self._idle_hud_state())
            self._notify_state("idle")
            return False

        return True

    def stop_dictation(self) -> bool:
        """Stop microphone capture and run STT + Cleanup + Auto-Paste/Quick Ask."""
        with self._lock:
            if self._pipeline_state != "recording":
                return False
            session_id = self._session_id
            envelope = self._active_context
            pending_transform = self._pending_transform
            self._pipeline_state = "processing"
            self._worker_done.clear()

        if self.hotkey_manager is not None:
            self.hotkey_manager.set_dictation_active(False)

        self.hud.post_state("processing")
        self._notify_state("processing")

        try:
            capture = self.audio_recorder.stop()
        except Exception as exc:
            logger.exception("AudioRecorder.stop failed: %s", exc)
            with self._lock:
                if self._session_id == session_id:
                    self._pipeline_state = "idle"
                    self._active_context = None
                    self._pending_transform = None
            self._worker_done.set()
            self.hud.post_state(self._idle_hud_state())
            self._notify_state("idle")
            return False

        if envelope is None:
            envelope = ContextEnvelope(
                app_name="Unknown",
                process_name="",
                window_title="",
                category="Other",
                mode_name="Other",
                selected_text="",
                is_private=False,
                force_local=False,
                capture_ms=0.0,
            )

        if self.run_workers_sync:
            self._process_capture(session_id, capture, envelope, pending_transform)
        else:
            worker = threading.Thread(
                target=self._process_capture,
                args=(session_id, capture, envelope, pending_transform),
                name="xoprose-pipeline-worker",
                daemon=True,
            )
            worker.start()

        return True

    def _is_session_active(self, session_id: int) -> bool:
        with self._lock:
            return self._session_id == session_id

    def _process_capture(
        self,
        session_id: int,
        capture: AudioCaptureResult,
        envelope: ContextEnvelope,
        pending_transform: str | None,
    ) -> None:
        try:
            if not self._is_session_active(session_id):
                return

            if not capture.has_speech or capture.audio.size == 0:
                print("[XoProse] No speech detected.", flush=True)
                self._play_feedback("error")
                self.hud.post_state(self._idle_hud_state())
                return

            stt_result: TranscriptionResult = self.stt_engine.transcribe(
                capture.audio,
                sample_rate=capture.sample_rate,
                force_local=envelope.force_local,
            )
            if not self._is_session_active(session_id):
                return

            if not stt_result.raw_text.strip():
                if stt_result.error:
                    logger.warning("STT produced no text (%s): %s", stt_result.engine, stt_result.error)
                    self._play_feedback("error")
                self.hud.post_state(self._idle_hud_state())
                return

            cleanup_result: CleanupResult = self.cleanup_engine.process(
                stt_result.raw_text,
                selected_text=envelope.selected_text or None,
                mode_name=envelope.mode_name or None,
                transform_name=pending_transform,
                force_local=envelope.force_local,
            )
            if not self._is_session_active(session_id):
                return

            entry_id = save_history_entry(
                raw_text=stt_result.raw_text,
                cleaned_text=cleanup_result.cleaned_text,
                app_name=envelope.app_name,
                window_title=envelope.window_title,
                category=envelope.category,
                mode_name=envelope.mode_name,
                transform_used=cleanup_result.transform_used,
                intent=cleanup_result.intent,
                engine=stt_result.engine,
                language=stt_result.language,
                duration_ms=capture.duration_ms or stt_result.duration_ms,
                latency_ms=stt_result.latency_ms,
                fixes_count=cleanup_result.fixes_count,
                dict_fixes_count=cleanup_result.dict_fixes_count,
                source_device="desktop",
                db_path=self.db_path,
            )
            if ws_hub.coordinator is self:
                entry_dict = _fetch_history_dict(entry_id, self.db_path)
                if entry_dict is not None:
                    ws_hub.record_dictation_completed_threadsafe(entry_dict)

            if cleanup_result.intent == "quick_ask":
                self.hud.post_quick_ask(
                    cleanup_result.cleaned_text,
                    stt_result.raw_text,
                    envelope.badge_label(),
                )
                self._play_feedback("complete")
            else:
                self.hud.post_state(self._idle_hud_state())
                if cleanup_result.cleaned_text:
                    pasted = self.context_engine.auto_paste(
                        cleanup_result.cleaned_text,
                        target_hwnd=envelope.hwnd,
                    )
                    if pasted:
                        self._play_feedback("complete")
                        learn_enabled = bool(database.get_setting("learn_from_edits", True, self.db_path))
                        self.edit_watcher.schedule_watch(
                            pasted_text=cleanup_result.cleaned_text,
                            target_hwnd=envelope.hwnd,
                            history_id=entry_id or None,
                            app_name=envelope.app_name,
                            category=envelope.category,
                            language=stt_result.language,
                            privacy_blocked=envelope.is_private,
                            enabled=learn_enabled,
                        )
                    print(
                        f"[XoProse] Transcribed ({stt_result.engine}, {stt_result.latency_ms}ms) "
                        f"pasted={pasted}: {cleanup_result.cleaned_text!r}",
                        flush=True,
                    )
        except Exception as exc:
            logger.exception("Desktop pipeline worker failed: %s", exc)
            self._play_feedback("error")
            if self._is_session_active(session_id):
                self.hud.post_state(self._idle_hud_state())
        finally:
            should_notify = False
            with self._lock:
                if self._session_id == session_id:
                    self._pipeline_state = "idle"
                    self._active_context = None
                    self._pending_transform = None
                    should_notify = True
            self._worker_done.set()
            if should_notify:
                self._notify_state("idle")

    def toggle_dictation(self) -> None:
        state = self.pipeline_state
        if state == "recording":
            self.stop_dictation()
        elif state == "idle":
            self.start_dictation()

    def _on_hud_polish_requested(self) -> None:
        self.trigger_transform("Polish")

    def cancel_dictation(self) -> None:
        """Abort current recording or in-flight pipeline session without pasting or saving."""
        self.edit_watcher.cancel()
        with self._lock:
            self._session_id += 1
            was_recording = self._pipeline_state == "recording"
            was_active = self._pipeline_state in ("recording", "processing")
            self._pipeline_state = "idle"
            self._active_context = None
            self._pending_transform = None
            self._worker_done.set()

        if was_recording:
            try:
                self.audio_recorder.cancel()
            except Exception as exc:
                logger.debug("AudioRecorder.cancel error: %s", exc)
        elif was_active:
            self._play_feedback("cancel")

        if self.hotkey_manager is not None:
            self.hotkey_manager.set_dictation_active(False)

        self.hud.post_state(self._idle_hud_state())
        self._notify_state("idle")

    def trigger_transform(self, transform_name: str) -> None:
        """Transform selected text immediately, or start dictation with transform queued."""
        if self.pipeline_state != "idle":
            return

        envelope = self.context_engine.capture_context(include_selection=True)
        if not envelope.selected_text.strip():
            self.start_dictation(pending_transform=transform_name)
            return

        with self._lock:
            if self._pipeline_state != "idle":
                return
            self._session_id += 1
            session_id = self._session_id
            self._pipeline_state = "processing"
            self._worker_done.clear()

        self.hud.post_context_badge(f"{transform_name} • {envelope.badge_label()}")
        self.hud.post_state("processing")
        self._notify_state("processing")

        if self.run_workers_sync:
            self._process_selection_transform(session_id, envelope, transform_name)
        else:
            worker = threading.Thread(
                target=self._process_selection_transform,
                args=(session_id, envelope, transform_name),
                name="xoprose-transform-worker",
                daemon=True,
            )
            worker.start()

    def _process_selection_transform(
        self,
        session_id: int,
        envelope: ContextEnvelope,
        transform_name: str,
    ) -> None:
        try:
            if not self._is_session_active(session_id):
                return
            transformed, resolved_name, _used_llm = self.cleanup_engine.apply_transform(
                envelope.selected_text,
                transform_name,
                force_local=envelope.force_local,
            )
            if not self._is_session_active(session_id):
                return

            entry_id = save_history_entry(
                raw_text=envelope.selected_text,
                cleaned_text=transformed,
                app_name=envelope.app_name,
                window_title=envelope.window_title,
                category=envelope.category,
                mode_name=envelope.mode_name,
                transform_used=resolved_name,
                intent="edit",
                engine="local" if envelope.force_local else "hybrid",
                language="en-GB",
                duration_ms=0,
                latency_ms=0,
                fixes_count=1 if transformed != envelope.selected_text else 0,
                dict_fixes_count=0,
                source_device="desktop",
                db_path=self.db_path,
            )
            if ws_hub.coordinator is self:
                entry_dict = _fetch_history_dict(entry_id, self.db_path)
                if entry_dict is not None:
                    ws_hub.record_dictation_completed_threadsafe(entry_dict)

            self.hud.post_state(self._idle_hud_state())
            if transformed:
                if self.context_engine.auto_paste(transformed):
                    self._play_feedback("complete")
        except Exception as exc:
            logger.exception("Selection transform failed: %s", exc)
            self._play_feedback("error")
            if self._is_session_active(session_id):
                self.hud.post_state(self._idle_hud_state())
        finally:
            should_notify = False
            with self._lock:
                if self._session_id == session_id:
                    self._pipeline_state = "idle"
                    should_notify = True
            self._worker_done.set()
            if should_notify:
                self._notify_state("idle")

    def copy_quick_ask_answer(self, text: str) -> bool:
        if not text:
            return False
        copied = False
        try:
            copied = bool(self.context_engine._clipboard.set_text(text))
        except Exception:
            copied = False
        if not copied:
            cb = QtGui.QGuiApplication.clipboard()
            if cb is not None:
                cb.setText(text)
                copied = True
        return copied

    def paste_quick_ask_answer(self, text: str) -> bool:
        if not text:
            return False
        return bool(self.context_engine.auto_paste(text))

    def wait_for_idle(self, timeout: float = 5.0) -> bool:
        return self._worker_done.wait(timeout=timeout)


class XoProseSystemTray(QtCore.QObject):
    """Native Windows System Tray icon and menu synced with SQLite settings and HUD."""

    _sig_pipeline_state = QtCore.Signal(str)

    def __init__(
        self,
        *,
        coordinator: DesktopPipelineCoordinator,
        hud: FloatingPillHUD,
        db_path: Path | str | None = None,
        startup_manager: LaunchAtLoginManager | None = None,
        dashboard_url: str = DASHBOARD_URL,
        url_opener: Callable[[str], Any] | None = None,
        on_quit: Callable[[], None] | None = None,
        parent: QtCore.QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.coordinator = coordinator
        self.hud = hud
        self.db_path = db_path
        self.startup_manager = startup_manager or LaunchAtLoginManager(db_path=db_path)
        self.coordinator.startup_manager = self.startup_manager
        self.dashboard_url = dashboard_url
        self._url_opener = url_opener or open_desktop_app_window
        self._on_quit = on_quit

        self._icons: dict[str, QtGui.QIcon] = {
            "idle": create_tray_icon("idle"),
            "recording": create_tray_icon("recording"),
            "processing": create_tray_icon("processing"),
        }

        self.tray_icon = QtWidgets.QSystemTrayIcon(self._icons["idle"], self)
        self.tray_icon.setToolTip("XoProse — Ready (Ctrl + Win)")
        self.menu = QtWidgets.QMenu()

        # 1. Open Dashboard & Scratchpad
        self.open_dashboard_action = self.menu.addAction("Open Dashboard")
        self.open_dashboard_action.triggered.connect(self.open_dashboard)

        self.open_scratchpad_action = self.menu.addAction("Open Scratchpad & Notes")
        self.open_scratchpad_action.triggered.connect(self.open_scratchpad)

        # 2. Toggle Dictation
        self.toggle_dictation_action = self.menu.addAction("Start Dictation")
        self.toggle_dictation_action.triggered.connect(self.coordinator.toggle_dictation)

        self.menu.addSeparator()

        # 3. Switch Engine Submenu
        self.engine_menu = self.menu.addMenu("Switch Engine")
        self.engine_group = QtGui.QActionGroup(self)
        self.engine_group.setExclusive(True)
        self.engine_actions: dict[str, QtGui.QAction] = {}
        current_engine = self._load_setting("engine", "hybrid")
        for eng in ENGINE_CHOICES:
            act = self.engine_menu.addAction(ENGINE_LABELS.get(eng, eng.title()))
            act.setCheckable(True)
            act.setChecked(eng == str(current_engine).lower())
            act.triggered.connect(lambda _checked=False, name=eng: self.switch_engine(name))
            self.engine_group.addAction(act)
            self.engine_actions[eng] = act

        # 4. Toggle Flow Bar
        show_bar = bool(self._load_setting("show_flow_bar", True))
        self.flow_bar_action = self.menu.addAction("Show Flow Bar")
        self.flow_bar_action.setCheckable(True)
        self.flow_bar_action.setChecked(show_bar)
        self.flow_bar_action.triggered.connect(self.toggle_flow_bar)

        # 5. Launch at Login
        launch_enabled = bool(self._load_setting("launch_at_login", False))
        self.launch_at_login_action = self.menu.addAction("Launch at Login")
        self.launch_at_login_action.setCheckable(True)
        self.launch_at_login_action.setChecked(launch_enabled)
        self.launch_at_login_action.triggered.connect(self.toggle_launch_at_login)

        self.menu.addSeparator()

        # 6. Quit
        self.quit_action = self.menu.addAction("Quit XoProse")
        self.quit_action.triggered.connect(self.quit_app)

        self.tray_icon.setContextMenu(self.menu)
        self.tray_icon.activated.connect(self._on_tray_activated)

        # Connect HUD hover Notes button & right-click quick context menu
        self.hud.notes_requested.connect(self.open_scratchpad)
        self.hud.context_menu_requested.connect(self.menu.popup)

        self._sig_pipeline_state.connect(self._apply_pipeline_state)
        self.coordinator.on_state_change = self.notify_pipeline_state

        # Live-sync settings (hotkey, hotkey_mode, show_flow_bar, engine) changed via Web Dashboard
        initial_hk = str(self._load_setting("hotkey", "ctrl+win") or "ctrl+win")
        self.hud.post_hotkey_label(initial_hk)
        self.tray_icon.setToolTip(f"XoProse — Ready ({format_hotkey_display(initial_hk)})")
        self._last_synced_hotkey: tuple[str, str] | None = None
        if self.coordinator.hotkey_manager is not None:
            sm = self.coordinator.hotkey_manager.state_machine
            self._last_synced_hotkey = (sm.dictation_hotkey.canonical, sm.hotkey_mode)
            self.hud.post_hotkey_label(sm.dictation_hotkey.canonical)
            self.tray_icon.setToolTip(f"XoProse — Ready ({format_hotkey_display(sm.dictation_hotkey.canonical)})")
        self._settings_sync_timer = QtCore.QTimer(self)
        self._settings_sync_timer.setInterval(1500)
        self._settings_sync_timer.timeout.connect(self._poll_db_settings)
        self._settings_sync_timer.start()

    @QtCore.Slot()
    def _poll_db_settings(self) -> None:
        if self.coordinator.pipeline_state != "idle":
            return
        try:
            settings = database.get_all_settings(self.db_path)
        except Exception:
            return
        hk = str(settings.get("hotkey") or "ctrl+win").strip().lower()
        mode = str(settings.get("hotkey_mode") or "push_to_talk").strip().lower()
        self.hud.post_hotkey_label(hk)
        hm = self.coordinator.hotkey_manager
        if hm is not None and (hk, mode) != self._last_synced_hotkey:
            hm.reload_from_db()
            new_pair = (hm.state_machine.dictation_hotkey.canonical, hm.state_machine.hotkey_mode)
            if new_pair != self._last_synced_hotkey:
                self._last_synced_hotkey = new_pair
                pretty_hk = format_hotkey_display(new_pair[0])
                self.hud.post_hotkey_label(new_pair[0])
                print(f"[XoProse] Reloaded hotkey from Settings: {pretty_hk} ({new_pair[1]})", flush=True)
                self.tray_icon.setToolTip(f"XoProse — Ready ({pretty_hk})")
        show_bar = bool(settings.get("show_flow_bar", True))
        if show_bar != self.hud.show_flow_bar:
            self.flow_bar_action.setChecked(show_bar)
            self.hud.post_show_flow_bar(show_bar)

    def _load_setting(self, key: str, default: Any) -> Any:
        try:
            return database.get_setting(key, default=default, db_path=self.db_path)
        except Exception:
            return default

    def show(self) -> None:
        self.tray_icon.show()

    def hide(self) -> None:
        self.tray_icon.hide()

    def notify_pipeline_state(self, state: str) -> None:
        if QtCore.QThread.currentThread() == self.thread():
            self._apply_pipeline_state(state)
        else:
            self._sig_pipeline_state.emit(state)

    @QtCore.Slot(str)
    def _apply_pipeline_state(self, state: str) -> None:
        icon = self._icons.get(state, self._icons["idle"])
        self.tray_icon.setIcon(icon)
        if state == "recording":
            self.tray_icon.setToolTip("XoProse — Recording...")
            self.toggle_dictation_action.setText("Stop Dictation")
        elif state == "processing":
            self.tray_icon.setToolTip("XoProse — Processing...")
            self.toggle_dictation_action.setText("Processing...")
        else:
            pretty_hk = self.hud.hotkey_label or "Ctrl + Win"
            self.tray_icon.setToolTip(f"XoProse — Ready ({pretty_hk})")
            self.toggle_dictation_action.setText("Start Dictation")

    def _on_tray_activated(self, reason: QtWidgets.QSystemTrayIcon.ActivationReason) -> None:
        if reason == QtWidgets.QSystemTrayIcon.ActivationReason.DoubleClick:
            self.open_dashboard()

    @QtCore.Slot()
    def open_dashboard(self) -> None:
        self._url_opener(self.dashboard_url)

    @QtCore.Slot()
    def open_scratchpad(self) -> None:
        base = self.dashboard_url.rstrip("/")
        self._url_opener(f"{base}/#/library")

    @QtCore.Slot(str)
    def switch_engine(self, engine_name: str) -> str:
        normalized = engine_name.strip().lower()
        if normalized not in self.engine_actions:
            raise ValueError(f"Unsupported engine: {engine_name!r}")
        database.set_setting("engine", normalized, db_path=self.db_path)
        self.engine_actions[normalized].setChecked(True)
        return normalized

    @QtCore.Slot(bool)
    def toggle_flow_bar(self, enabled: bool) -> bool:
        flag = bool(enabled)
        database.set_setting("show_flow_bar", flag, db_path=self.db_path)
        self.flow_bar_action.setChecked(flag)
        self.hud.post_show_flow_bar(flag)
        return flag

    @QtCore.Slot(bool)
    def toggle_launch_at_login(self, enabled: bool) -> bool:
        flag = bool(enabled)
        self.startup_manager.set_enabled(flag, sync_db=True)
        self.launch_at_login_action.setChecked(flag)
        return flag

    @QtCore.Slot()
    def quit_app(self) -> None:
        self.hide()
        if self._on_quit is not None:
            self._on_quit()


def run_desktop_app(
    *,
    db_path: Path | str | None = None,
    enable_hotkeys: bool = True,
    smoke_exit_ms: int | None = None,
) -> int:
    """Launch XoProse Floating Pill HUD, System Tray, and Desktop Pipeline Coordinator."""
    database.init_db(db_path)

    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName(database.APP_NAME)

    hud = FloatingPillHUD(db_path=db_path)
    hotkey_manager: GlobalHotkeyManager | None = None
    if enable_hotkeys and sys.platform == "win32":
        hotkey_manager = GlobalHotkeyManager(db_path=db_path)

    coordinator = DesktopPipelineCoordinator(
        hud=hud,
        hotkey_manager=hotkey_manager,
        db_path=db_path,
    )

    def _shutdown() -> None:
        if hotkey_manager is not None:
            hotkey_manager.stop()
        coordinator.cancel_dictation()
        hud.set_state("hidden")
        hud.close()
        app.quit()

    tray = XoProseSystemTray(
        coordinator=coordinator,
        hud=hud,
        db_path=db_path,
        on_quit=_shutdown,
    )
    tray.show()

    if hotkey_manager is not None:
        hotkey_manager.start()

    hk_desc = (
        f"{hotkey_manager.state_machine.dictation_hotkey.canonical} ({hotkey_manager.state_machine.hotkey_mode})"
        if hotkey_manager is not None
        else "disabled"
    )
    print(
        f"[XoProse] Ready | Hotkey: {hk_desc} | "
        f"Tray available={QtWidgets.QSystemTrayIcon.isSystemTrayAvailable()} visible={tray.tray_icon.isVisible()} | "
        f"HUD state={hud.hud_state} visible={hud.isVisible()} geo={hud.geometry().getRect()}",
        flush=True,
    )

    if smoke_exit_ms is not None:
        QtCore.QTimer.singleShot(max(10, int(smoke_exit_ms)), tray.quit_app)

    return int(app.exec())


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run XoProse Desktop HUD & System Tray")
    parser.add_argument("--no-hotkeys", action="store_true", help="Disable global keyboard hook")
    parser.add_argument(
        "--smoke-exit-ms",
        type=int,
        default=None,
        help="Automatically quit after N milliseconds (for headless smoke testing)",
    )
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = _parse_args()
    raise SystemExit(
        run_desktop_app(
            enable_hotkeys=not args.no_hotkeys,
            smoke_exit_ms=args.smoke_exit_ms,
        )
    )
