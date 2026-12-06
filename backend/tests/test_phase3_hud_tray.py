"""Phase 3 verification tests: Floating Pill HUD, System Tray, Registry Startup & Pipeline Coordinator."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
import pytest

from app import audio, cleanup, context_engine, database, hotkeys, hud, stt, tray


# ---------------------------------------------------------------------------
# Fixtures & Headless Fakes
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def qapp() -> QtWidgets.QApplication:
    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication([])
    return app


@pytest.fixture()
def temp_db(tmp_path: Path) -> Path:
    db_path = tmp_path / "xoprose_phase3_test.db"
    database.init_db(db_path)
    return db_path


class FakeClipboardBackend:
    """In-memory clipboard simulator for pipeline tests."""

    def __init__(self, initial_text: str | None = None) -> None:
        self._text: str | None = initial_text
        self._seq: int = 10

    def get_sequence_number(self) -> int:
        return self._seq

    def get_text(self) -> str | None:
        return self._text

    def snapshot(self) -> context_engine.ClipboardSnapshot:
        return context_engine.ClipboardSnapshot(
            text=self._text,
            is_empty=(self._text is None),
            had_non_text=False,
            sequence_number=self._seq,
        )

    def set_text(self, text: str) -> bool:
        self._text = text
        self._seq += 1
        return True

    def restore(self, snapshot: context_engine.ClipboardSnapshot) -> bool:
        self._text = snapshot.text
        self._seq += 1
        return True


class FakeInputSender:
    """Records Ctrl+C / Ctrl+V and simulates selection copy & auto-paste."""

    def __init__(
        self,
        clipboard: FakeClipboardBackend,
        *,
        selection_to_copy: str | None = None,
    ) -> None:
        self.clipboard = clipboard
        self.selection_to_copy = selection_to_copy
        self.pasted_texts: list[str] = []

    def send_ctrl_c(self) -> None:
        if self.selection_to_copy is not None:
            self.clipboard.set_text(self.selection_to_copy)

    def send_ctrl_v(self) -> None:
        self.pasted_texts.append(self.clipboard.get_text() or "")


class FakeAudioRecorder:
    """Deterministic AudioRecorder replacement that emits 9-bar levels and returns speech samples."""

    def __init__(self, capture_result: audio.AudioCaptureResult | None = None) -> None:
        self.on_levels = None
        self.started_calls = 0
        self.stopped_calls = 0
        self.cancelled_calls = 0
        self.is_recording = False
        self._capture_result = capture_result or audio.AudioCaptureResult(
            audio=np.ones(1600, dtype=np.float32) * 0.1,
            sample_rate=16000,
            duration_ms=100,
            raw_duration_ms=120,
            has_speech=True,
        )

    def emit_levels(self, levels: list[float]) -> None:
        if self.on_levels is not None:
            self.on_levels(levels)

    def start(self) -> None:
        self.started_calls += 1
        self.is_recording = True
        self.emit_levels([0.1, 0.3, 0.5, 0.7, 0.9, 0.7, 0.5, 0.3, 0.1])

    def stop(self) -> audio.AudioCaptureResult:
        self.stopped_calls += 1
        self.is_recording = False
        return self._capture_result

    def cancel(self) -> None:
        self.cancelled_calls += 1
        self.is_recording = False


class FakeSTTEngine:
    """Deterministic STT engine recording force_local calls."""

    def __init__(self, raw_text: str, *, language: str = "en-GB", engine: str = "local:base") -> None:
        self.raw_text = raw_text
        self.language = language
        self.engine = engine
        self.calls: list[dict[str, Any]] = []

    def transcribe(
        self,
        audio_data: Any,
        *,
        sample_rate: int = 16000,
        force_local: bool = False,
        **_kwargs: Any,
    ) -> stt.TranscriptionResult:
        self.calls.append({"sample_rate": sample_rate, "force_local": force_local})
        return stt.TranscriptionResult(
            raw_text=self.raw_text,
            language=self.language,
            engine="local:base" if force_local else self.engine,
            duration_ms=100,
            latency_ms=18,
        )


class FakeRegistryBackend:
    """In-memory Windows HKCU registry store."""

    def __init__(self) -> None:
        self.values: dict[tuple[str, str], str] = {}

    def get_value(self, key_path: str, name: str) -> str | None:
        return self.values.get((key_path, name))

    def set_value(self, key_path: str, name: str, value: str) -> None:
        self.values[(key_path, name)] = value

    def delete_value(self, key_path: str, name: str) -> bool:
        return self.values.pop((key_path, name), None) is not None


def _send_click(widget: QtWidgets.QWidget, local_pos: QtCore.QPoint) -> None:
    global_pos = widget.mapToGlobal(local_pos)
    press = QtGui.QMouseEvent(
        QtCore.QEvent.Type.MouseButtonPress,
        QtCore.QPointF(local_pos),
        QtCore.QPointF(global_pos),
        QtCore.Qt.MouseButton.LeftButton,
        QtCore.Qt.MouseButton.LeftButton,
        QtCore.Qt.KeyboardModifier.NoModifier,
    )
    release = QtGui.QMouseEvent(
        QtCore.QEvent.Type.MouseButtonRelease,
        QtCore.QPointF(local_pos),
        QtCore.QPointF(global_pos),
        QtCore.Qt.MouseButton.LeftButton,
        QtCore.Qt.MouseButton.NoButton,
        QtCore.Qt.KeyboardModifier.NoModifier,
    )
    QtWidgets.QApplication.sendEvent(widget, press)
    QtWidgets.QApplication.sendEvent(widget, release)


def _cleanup_hud(pill: hud.FloatingPillHUD) -> None:
    pill.set_state("hidden")
    pill.close()
    QtWidgets.QApplication.processEvents()


# ---------------------------------------------------------------------------
# 1. FloatingPillHUD State Transitions, Flags, Waveform & Quick Ask Tests
# ---------------------------------------------------------------------------


def test_hud_state_transitions_and_flow_bar_toggle(qapp: QtWidgets.QApplication, temp_db: Path) -> None:
    pill = hud.FloatingPillHUD(db_path=temp_db, show_flow_bar=True)
    try:
        assert pill.hud_state == "idle_bar"
        assert pill.isVisible()
        assert not pill._anim_timer.isActive()

        # Toggle flow bar off while idle -> hidden
        pill.set_show_flow_bar(False)
        assert pill.hud_state == "hidden"
        assert not pill.isVisible()

        # Toggle flow bar back on -> idle_bar
        pill.set_show_flow_bar(True)
        assert pill.hud_state == "idle_bar"
        assert pill.isVisible()

        # Recording -> Processing -> Quick Ask -> Idle
        pill.set_state("recording")
        assert pill.hud_state == "recording"
        assert pill._anim_timer.isActive()

        pill.set_state("processing")
        assert pill.hud_state == "processing"
        assert pill._anim_timer.isActive()

        pill.show_quick_ask("Answer body", question="Ask AI: test", badge="VS Code • Coding / AI Prompts")
        assert pill.hud_state == "quick_ask"
        assert pill.quick_ask_card.isVisible()
        assert not pill._anim_timer.isActive()

        pill.dismiss_quick_ask()
        assert pill.hud_state == "idle_bar"
        assert not pill.quick_ask_card.isVisible()

        # With show_flow_bar=False, returning from recording goes to hidden
        pill.set_show_flow_bar(False)
        pill.set_state("recording")
        assert pill.hud_state == "recording"
        pill.return_to_idle()
        assert pill.hud_state == "hidden"
        assert not pill.isVisible()
    finally:
        _cleanup_hud(pill)


def test_hud_non_focus_stealing_flags_and_ws_ex_noactivate(
    qapp: QtWidgets.QApplication, temp_db: Path
) -> None:
    fake_store = {hud.GWL_EXSTYLE: 0x00000010}
    set_calls: list[tuple[int, int, int]] = []

    def fake_get(hwnd: int, idx: int) -> int:
        return fake_store.get(idx, 0)

    def fake_set(hwnd: int, idx: int, val: int) -> int:
        set_calls.append((hwnd, idx, val))
        fake_store[idx] = val
        return val

    pill = hud.FloatingPillHUD(
        db_path=temp_db,
        show_flow_bar=True,
        get_window_long=fake_get,
        set_window_long=fake_set,
    )
    try:
        flags = pill.windowFlags()
        assert flags & QtCore.Qt.WindowType.FramelessWindowHint
        assert flags & QtCore.Qt.WindowType.WindowStaysOnTopHint
        assert flags & QtCore.Qt.WindowType.Tool
        assert flags & QtCore.Qt.WindowType.WindowDoesNotAcceptFocus
        assert pill.testAttribute(QtCore.Qt.WidgetAttribute.WA_ShowWithoutActivating)
        assert pill.focusPolicy() == QtCore.Qt.FocusPolicy.NoFocus

        # Force showEvent execution
        pill.hide()
        pill.show()
        QtWidgets.QApplication.processEvents()

        assert len(set_calls) >= 1
        applied_style = set_calls[-1][2]
        assert applied_style & hud.WS_EX_NOACTIVATE
        assert applied_style & hud.WS_EX_TOOLWINDOW
        assert pill.last_applied_ex_style & hud.WS_EX_NOACTIVATE
    finally:
        _cleanup_hud(pill)


def test_hud_waveform_levels_and_processing_shimmer(qapp: QtWidgets.QApplication, temp_db: Path) -> None:
    pill = hud.FloatingPillHUD(db_path=temp_db, show_flow_bar=True)
    try:
        pill.set_state("recording")
        pill.set_levels([-0.2, 0.2, 0.5, 0.8, 1.5, 0.8, 0.5, 0.2])
        assert len(pill.target_levels) == 9
        assert pill.target_levels[0] == 0.0
        assert pill.target_levels[4] == 1.0
        assert pill.target_levels[8] == 0.0

        # Run animation ticks to verify smooth easing toward targets
        for _ in range(5):
            pill._on_animation_tick()
        assert pill.display_levels[4] > 0.7

        # Processing shimmer advances across 9 bars smoothly
        pill.set_state("processing")
        pill._on_animation_tick()
        snap1 = pill.display_levels
        pill._on_animation_tick()
        snap2 = pill.display_levels
        assert len(snap1) == 9
        assert all(0.0 < v <= 1.0 for v in snap1)
        assert snap1 != snap2
    finally:
        _cleanup_hud(pill)


def test_hud_buttons_drag_and_context_badge(qapp: QtWidgets.QApplication, temp_db: Path) -> None:
    pill = hud.FloatingPillHUD(db_path=temp_db, show_flow_bar=True)
    try:
        idle_clicks: list[bool] = []
        cancels: list[bool] = []
        confirms: list[bool] = []

        pill.dictate_requested.connect(lambda: idle_clicks.append(True))
        pill.cancel_requested.connect(lambda: cancels.append(True))
        pill.confirm_requested.connect(lambda: confirms.append(True))

        # Idle bar click emits dictate_requested
        _send_click(pill, pill.pill_rect.center())
        assert len(idle_clicks) == 1

        # Dragging idle bar (>4px) moves anchor without emitting dictate_requested & persists to DB
        start_local = QtCore.QPointF(pill.pill_rect.center())
        start_global = QtCore.QPointF(pill.mapToGlobal(pill.pill_rect.center()))
        end_global = start_global + QtCore.QPointF(40.0, -30.0)
        QtWidgets.QApplication.sendEvent(
            pill,
            QtGui.QMouseEvent(
                QtCore.QEvent.Type.MouseButtonPress,
                start_local,
                start_global,
                QtCore.Qt.MouseButton.LeftButton,
                QtCore.Qt.MouseButton.LeftButton,
                QtCore.Qt.KeyboardModifier.NoModifier,
            ),
        )
        QtWidgets.QApplication.sendEvent(
            pill,
            QtGui.QMouseEvent(
                QtCore.QEvent.Type.MouseMove,
                start_local + QtCore.QPointF(40.0, -30.0),
                end_global,
                QtCore.Qt.MouseButton.NoButton,
                QtCore.Qt.MouseButton.LeftButton,
                QtCore.Qt.KeyboardModifier.NoModifier,
            ),
        )
        QtWidgets.QApplication.sendEvent(
            pill,
            QtGui.QMouseEvent(
                QtCore.QEvent.Type.MouseButtonRelease,
                start_local + QtCore.QPointF(40.0, -30.0),
                end_global,
                QtCore.Qt.MouseButton.LeftButton,
                QtCore.Qt.MouseButton.NoButton,
                QtCore.Qt.KeyboardModifier.NoModifier,
            ),
        )
        assert len(idle_clicks) == 1
        saved_pos = database.get_setting("hud_position", db_path=temp_db)
        assert isinstance(saved_pos, dict)
        assert saved_pos["x"] == pill.anchor_position[0]
        assert saved_pos["y"] == pill.anchor_position[1]

        # Context micro-badge + Cancel / Confirm clicks in recording state
        pill.set_context_badge("VS Code • Coding / AI Prompts")
        pill.set_state("recording")
        assert pill.context_badge == "VS Code • Coding / AI Prompts"
        assert not pill.badge_rect.isEmpty()

        _send_click(pill, pill.cancel_button_rect.center())
        assert len(cancels) == 1

        _send_click(pill, pill.confirm_button_rect.center())
        assert len(confirms) == 1
    finally:
        _cleanup_hud(pill)


def test_hud_compact_translucent_size_and_hover_action_dock(
    qapp: QtWidgets.QApplication, temp_db: Path
) -> None:
    database.set_setting("hotkey", "ctrl+shift+space", db_path=temp_db)
    pill = hud.FloatingPillHUD(db_path=temp_db, show_flow_bar=True)
    try:
        # 1. Idle pill is compact (40x8) and hotkey label formats cleanly
        assert pill.pill_rect.width() == 40
        assert pill.pill_rect.height() == 8
        assert pill.hotkey_label == "Ctrl + Shift + Space"

        # Render offscreen image to verify outer canvas is alpha=0 click-through and pill center is translucent
        rendered_idle = QtGui.QImage(pill.size(), QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        rendered_idle.fill(0)
        pill.render(rendered_idle)
        assert rendered_idle.pixelColor(2, 2).alpha() == 0
        center_alpha = rendered_idle.pixelColor(pill.pill_rect.center()).alpha()
        assert 80 <= center_alpha <= 185  # Partially translucent smoked glass

        # 2. Hovering smoothly animates hover_progress -> 1.0 and exposes 3 action buttons
        dictate_clicks: list[bool] = []
        polish_clicks: list[bool] = []
        notes_clicks: list[bool] = []
        pill.dictate_requested.connect(lambda: dictate_clicks.append(True))
        pill.polish_requested.connect(lambda: polish_clicks.append(True))
        pill.notes_requested.connect(lambda: notes_clicks.append(True))

        pill.set_hovered(True, "idle_bar")
        assert pill._anim_timer.isActive()
        for _ in range(20):
            pill._on_animation_tick()
        assert pill.hover_progress == pytest.approx(1.0, abs=0.01)

        # Render hovered state to verify expanded 3-button dock & floating tooltip paint cleanly
        rendered_hover = QtGui.QImage(pill.size(), QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        rendered_hover.fill(0)
        pill.render(rendered_hover)
        assert rendered_hover.pixelColor(pill.mic_button_rect.center()).alpha() > 180
        assert rendered_hover.pixelColor(pill.polish_button_rect.center()).alpha() > 180
        assert rendered_hover.pixelColor(pill.notes_button_rect.center()).alpha() > 180

        # Click each of the 3 hover dock buttons
        _send_click(pill, pill.mic_button_rect.center())
        assert len(dictate_clicks) == 1

        _send_click(pill, pill.polish_button_rect.center())
        assert len(polish_clicks) == 1

        _send_click(pill, pill.notes_button_rect.center())
        assert len(notes_clicks) == 1

        # 3. Leaving hover animates hover_progress back to 0.0 and stops timer
        pill.set_hovered(False)
        for _ in range(25):
            pill._on_animation_tick()
        assert pill.hover_progress == pytest.approx(0.0, abs=0.01)
        assert not pill._anim_timer.isActive()
    finally:
        _cleanup_hud(pill)


def test_hud_quick_ask_card_copy_paste_and_dismiss(
    qapp: QtWidgets.QApplication, temp_db: Path
) -> None:
    pill = hud.FloatingPillHUD(db_path=temp_db, show_flow_bar=True)
    try:
        copied: list[str] = []
        pasted: list[str] = []
        dismissed: list[bool] = []

        pill.quick_ask_copy_requested.connect(copied.append)
        pill.quick_ask_paste_requested.connect(pasted.append)
        pill.quick_ask_dismissed.connect(lambda: dismissed.append(True))

        pill.show_quick_ask(
            "SQLite WAL mode allows concurrent reads while writing.",
            question="Ask AI: What is SQLite WAL mode?",
            badge="VS Code • Coding / AI Prompts",
        )
        assert pill.hud_state == "quick_ask"
        assert "SQLite WAL mode" in pill.quick_ask_text.toPlainText()
        assert pill.quick_ask_badge_label.text() == "VS Code • Coding / AI Prompts"

        # Copy button keeps card open and updates text to Copied
        pill.quick_ask_copy_btn.click()
        assert copied == ["SQLite WAL mode allows concurrent reads while writing."]
        assert "Copied" in pill.quick_ask_copy_btn.text()
        assert pill.hud_state == "quick_ask"

        # Paste button emits paste request and dismisses card back to idle_bar
        pill.quick_ask_paste_btn.click()
        assert pasted == ["SQLite WAL mode allows concurrent reads while writing."]
        assert len(dismissed) == 1
        assert pill.hud_state == "idle_bar"
    finally:
        _cleanup_hud(pill)


# ---------------------------------------------------------------------------
# 2. System Tray & Launch-at-Login Registry Tests
# ---------------------------------------------------------------------------


def test_launch_at_login_registry_and_sqlite_sync(temp_db: Path) -> None:
    reg = FakeRegistryBackend()
    mgr = tray.LaunchAtLoginManager(
        db_path=temp_db,
        registry=reg,
        command=r'"C:\Python\pythonw.exe" -m app.tray',
    )

    assert not mgr.is_enabled()
    assert mgr.set_enabled(True) is True
    assert reg.get_value(tray.STARTUP_REG_PATH, tray.STARTUP_VALUE_NAME) == r'"C:\Python\pythonw.exe" -m app.tray'
    assert database.get_setting("launch_at_login", db_path=temp_db) is True

    assert mgr.set_enabled(False) is False
    assert reg.get_value(tray.STARTUP_REG_PATH, tray.STARTUP_VALUE_NAME) is None
    assert database.get_setting("launch_at_login", db_path=temp_db) is False


def test_system_tray_actions_and_icon_rendering(qapp: QtWidgets.QApplication, temp_db: Path) -> None:
    for state in ("idle", "recording", "processing"):
        icon = tray.create_tray_icon(state)  # type: ignore[arg-type]
        assert not icon.isNull()
        assert not icon.pixmap(32, 32).isNull()

    reg = FakeRegistryBackend()
    startup_mgr = tray.LaunchAtLoginManager(db_path=temp_db, registry=reg, command="xoprose.exe")
    pill = hud.FloatingPillHUD(db_path=temp_db, show_flow_bar=True)
    coordinator = tray.DesktopPipelineCoordinator(
        hud=pill,
        audio_recorder=FakeAudioRecorder(),
        stt_engine=FakeSTTEngine("hello"),
        cleanup_engine=cleanup.CleanupEngine(db_path=temp_db),
        db_path=temp_db,
        run_workers_sync=True,
    )
    opened_urls: list[str] = []
    quit_calls: list[bool] = []
    sys_tray = tray.XoProseSystemTray(
        coordinator=coordinator,
        hud=pill,
        db_path=temp_db,
        startup_manager=startup_mgr,
        url_opener=opened_urls.append,
        on_quit=lambda: quit_calls.append(True),
    )
    try:
        sys_tray.open_dashboard()
        assert opened_urls == [tray.DASHBOARD_URL]

        # Clicking Scratchpad/Notes button on HUD opens #/library route
        pill.notes_requested.emit()
        assert opened_urls[-1] == f"{tray.DASHBOARD_URL}/#/library"

        sys_tray.switch_engine("groq")
        assert database.get_setting("engine", db_path=temp_db) == "groq"
        assert sys_tray.engine_actions["groq"].isChecked()
        assert not sys_tray.engine_actions["hybrid"].isChecked()

        sys_tray.toggle_flow_bar(False)
        assert database.get_setting("show_flow_bar", db_path=temp_db) is False
        assert pill.hud_state == "hidden"

        sys_tray.toggle_flow_bar(True)
        assert database.get_setting("show_flow_bar", db_path=temp_db) is True
        assert pill.hud_state == "idle_bar"

        sys_tray.toggle_launch_at_login(True)
        assert reg.get_value(tray.STARTUP_REG_PATH, tray.STARTUP_VALUE_NAME) == "xoprose.exe"
        assert database.get_setting("launch_at_login", db_path=temp_db) is True

        sys_tray.quit_app()
        assert len(quit_calls) == 1
    finally:
        sys_tray.hide()
        _cleanup_hud(pill)


# ---------------------------------------------------------------------------
# 3. End-to-End Mocked Desktop Pipeline Orchestration Tests
# ---------------------------------------------------------------------------


def _build_pipeline(
    temp_db: Path,
    *,
    raw_text: str,
    window_info: context_engine.ActiveWindowInfo,
    selection_to_copy: str | None = None,
) -> tuple[
    hud.FloatingPillHUD,
    FakeAudioRecorder,
    FakeSTTEngine,
    FakeClipboardBackend,
    FakeInputSender,
    tray.DesktopPipelineCoordinator,
]:
    pill = hud.FloatingPillHUD(db_path=temp_db, show_flow_bar=True)
    recorder = FakeAudioRecorder()
    stt_eng = FakeSTTEngine(raw_text)
    clipboard = FakeClipboardBackend(initial_text="original clipboard")
    sender = FakeInputSender(clipboard, selection_to_copy=selection_to_copy)
    ctx_eng = context_engine.ContextEngine(
        db_path=temp_db,
        window_provider=lambda: window_info,
        clipboard_backend=clipboard,
        input_sender=sender,
        copy_wait_ms=10,
        copy_poll_ms=1,
        paste_settle_ms=0,
    )
    hk_mgr = hotkeys.GlobalHotkeyManager(db_path=temp_db, load_from_db=False)
    coordinator = tray.DesktopPipelineCoordinator(
        hud=pill,
        context_engine=ctx_eng,
        audio_recorder=recorder,
        stt_engine=stt_eng,
        cleanup_engine=cleanup.CleanupEngine(db_path=temp_db),
        hotkey_manager=hk_mgr,
        db_path=temp_db,
        run_workers_sync=True,
    )
    return pill, recorder, stt_eng, clipboard, sender, coordinator


def test_pipeline_dictate_autopaste_and_history_insert(
    qapp: QtWidgets.QApplication, temp_db: Path
) -> None:
    win = context_engine.ActiveWindowInfo(
        hwnd=101,
        process_name="Code.exe",
        window_title="hud.py - XoProse - Visual Studio Code",
        app_name="VS Code",
    )
    pill, recorder, _stt_eng, clipboard, sender, coordinator = _build_pipeline(
        temp_db,
        raw_text="um organize my favorite color palette",
        window_info=win,
    )
    try:
        assert coordinator.start_dictation() is True
        assert coordinator.pipeline_state == "recording"
        assert pill.hud_state == "recording"
        assert pill.context_badge == "VS Code • Coding / AI Prompts"
        assert pill.target_levels[4] == 0.9

        assert coordinator.stop_dictation() is True
        assert coordinator.wait_for_idle(timeout=2.0)
        assert coordinator.pipeline_state == "idle"
        assert pill.hud_state == "idle_bar"

        # Auto-pasted British English cleaned text and restored original clipboard
        assert sender.pasted_texts == ["Organise my favourite colour palette"]
        assert clipboard.get_text() == "original clipboard"

        with database.get_connection(temp_db) as conn:
            rows = conn.execute("SELECT * FROM history").fetchall()
        assert len(rows) == 1
        row = dict(rows[0])
        assert row["raw_text"] == "um organize my favorite color palette"
        assert row["cleaned_text"] == "Organise my favourite colour palette"
        assert row["app_name"] == "VS Code"
        assert row["category"] == "Coding / AI Prompts"
        assert row["intent"] == "dictate"
        assert row["source_device"] == "desktop"
        assert row["word_count"] == 5
    finally:
        _cleanup_hud(pill)


def test_pipeline_quick_ask_displays_card_and_allows_paste(
    qapp: QtWidgets.QApplication, temp_db: Path
) -> None:
    win = context_engine.ActiveWindowInfo(
        hwnd=202,
        process_name="Code.exe",
        window_title="notes.md - Visual Studio Code",
        app_name="VS Code",
    )
    pill, _recorder, _stt_eng, _clipboard, sender, coordinator = _build_pipeline(
        temp_db,
        raw_text="Ask AI: What is SQLite WAL mode?",
        window_info=win,
    )
    try:
        assert coordinator.start_dictation() is True
        assert coordinator.stop_dictation() is True
        assert coordinator.wait_for_idle(timeout=2.0)

        # Quick Ask opens HUD card instead of auto-pasting immediately
        assert sender.pasted_texts == []
        assert pill.hud_state == "quick_ask"
        assert pill.quick_ask_card.isVisible()
        assert "SQLite WAL mode" in pill.quick_ask_text.toPlainText()

        # Clicking Paste on Quick Ask card injects answer and dismisses HUD to idle
        pill.quick_ask_paste_btn.click()
        assert len(sender.pasted_texts) == 1
        assert "SQLite WAL mode" in sender.pasted_texts[0]
        assert pill.hud_state == "idle_bar"

        with database.get_connection(temp_db) as conn:
            row = conn.execute("SELECT intent FROM history").fetchone()
        assert row is not None and row["intent"] == "quick_ask"
    finally:
        _cleanup_hud(pill)


def test_pipeline_cancel_aborts_without_paste_or_history(
    qapp: QtWidgets.QApplication, temp_db: Path
) -> None:
    win = context_engine.ActiveWindowInfo(
        hwnd=303,
        process_name="notepad.exe",
        window_title="Untitled - Notepad",
        app_name="Notepad",
    )
    pill, recorder, _stt_eng, _clipboard, sender, coordinator = _build_pipeline(
        temp_db,
        raw_text="should never be pasted",
        window_info=win,
    )
    try:
        assert coordinator.start_dictation() is True
        assert pill.hud_state == "recording"

        coordinator.cancel_dictation()
        assert recorder.cancelled_calls == 1
        assert recorder.stopped_calls == 0
        assert coordinator.pipeline_state == "idle"
        assert pill.hud_state == "idle_bar"
        assert sender.pasted_texts == []

        with database.get_connection(temp_db) as conn:
            count = conn.execute("SELECT COUNT(*) AS c FROM history").fetchone()["c"]
        assert count == 0
    finally:
        _cleanup_hud(pill)


def test_pipeline_privacy_blocklist_forces_local_and_strips_title(
    qapp: QtWidgets.QApplication, temp_db: Path
) -> None:
    win = context_engine.ActiveWindowInfo(
        hwnd=404,
        process_name="1password.exe",
        window_title="Bank Vault - 1Password",
        app_name="1Password",
    )
    pill, _recorder, stt_eng, _clipboard, sender, coordinator = _build_pipeline(
        temp_db,
        raw_text="my private note",
        window_info=win,
    )
    try:
        assert coordinator.start_dictation() is True
        assert pill.context_badge == "🔒 Local"
        assert coordinator.stop_dictation() is True
        assert coordinator.wait_for_idle(timeout=2.0)

        assert stt_eng.calls[-1]["force_local"] is True
        assert sender.pasted_texts == ["My private note"]

        with database.get_connection(temp_db) as conn:
            row = dict(conn.execute("SELECT app_name, window_title FROM history").fetchone())
        assert row["app_name"] == "Private"
        assert row["window_title"] == ""
    finally:
        _cleanup_hud(pill)


def test_pipeline_transform_hotkey_on_selected_text(
    qapp: QtWidgets.QApplication, temp_db: Path
) -> None:
    win = context_engine.ActiveWindowInfo(
        hwnd=505,
        process_name="notepad.exe",
        window_title="draft.txt - Notepad",
        app_name="Notepad",
    )
    pill, _recorder, _stt_eng, _clipboard, sender, coordinator = _build_pipeline(
        temp_db,
        raw_text="",
        window_info=win,
        selection_to_copy="this draft needs polish",
    )
    try:
        coordinator.trigger_transform("Polish")
        assert coordinator.wait_for_idle(timeout=2.0)
        assert sender.pasted_texts == ["This draft needs polish."]

        with database.get_connection(temp_db) as conn:
            row = dict(conn.execute("SELECT intent, transform_used, cleaned_text FROM history").fetchone())
        assert row["intent"] == "edit"
        assert row["transform_used"] == "Polish"
        assert row["cleaned_text"] == "This draft needs polish."
    finally:
        _cleanup_hud(pill)


def test_hud_syncs_to_active_cursor_screen_on_recording(
    qapp: QtWidgets.QApplication, temp_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class _FakeScreen:
        def __init__(self, rect: QtCore.QRect) -> None:
            self._rect = rect

        def availableGeometry(self) -> QtCore.QRect:
            return self._rect

    screen_primary = _FakeScreen(QtCore.QRect(0, 0, 1440, 852))
    screen_secondary = _FakeScreen(QtCore.QRect(2880, 350, 2560, 1392))

    # Simulate saved position on secondary monitor while cursor is on primary
    database.set_setting("hud_position", {"x": 4071, "y": 1734}, db_path=temp_db)

    def _fake_screen_at(pos: QtCore.QPoint):
        if screen_secondary.availableGeometry().contains(pos):
            return screen_secondary
        return screen_primary

    monkeypatch.setattr(QtGui.QGuiApplication, "screens", staticmethod(lambda: [screen_primary, screen_secondary]))
    monkeypatch.setattr(QtGui.QGuiApplication, "screenAt", staticmethod(_fake_screen_at))
    monkeypatch.setattr(QtGui.QCursor, "pos", staticmethod(lambda: QtCore.QPoint(500, 400)))

    pill = hud.FloatingPillHUD(db_path=temp_db, show_flow_bar=True)
    try:
        assert pill.anchor_position == (4071, 1734)
        pill.set_state("recording")
        cx, bottom = pill.anchor_position
        assert screen_primary.availableGeometry().contains(cx, bottom - 2)
    finally:
        _cleanup_hud(pill)


def test_cancel_dictation_plays_cancel_chime_during_processing(
    qapp: QtWidgets.QApplication, temp_db: Path
) -> None:
    win = context_engine.ActiveWindowInfo(
        hwnd=506,
        process_name="notepad.exe",
        window_title="draft.txt - Notepad",
        app_name="Notepad",
    )
    pill, _recorder, _stt_eng, _clipboard, _sender, coordinator = _build_pipeline(
        temp_db, raw_text="", window_info=win
    )
    played: list[str] = []
    coordinator._play_feedback = lambda kind: played.append(kind)  # type: ignore[method-assign]
    try:
        with coordinator._lock:
            coordinator._pipeline_state = "processing"
        coordinator.cancel_dictation()
        assert played == ["cancel"]
        assert coordinator.pipeline_state == "idle"
    finally:
        _cleanup_hud(pill)
