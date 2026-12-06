"""Phase 3 Native Floating Pill HUD: compact, partially translucent, hover-animated non-focus-stealing PySide6 HUD."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import logging
import math
from pathlib import Path
import sys
from typing import Any, Callable, Literal

from PySide6 import QtCore, QtGui, QtWidgets

from app import database

logger = logging.getLogger(__name__)

HudState = Literal["hidden", "idle_bar", "recording", "processing", "quick_ask"]

GWL_EXSTYLE = -20
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_TOPMOST = 0x00000008
WM_MOUSEACTIVATE = 0x0021
MA_NOACTIVATE = 3

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
HWND_TOPMOST = -1

NUM_BARS = 9
ANIMATION_INTERVAL_MS = 16  # ~60fps
HOVER_LEAVE_GRACE_MS = 115

# Compact floating capsule dimensions (logical px)
IDLE_PILL_WIDTH = 40
IDLE_PILL_HEIGHT = 8
IDLE_HIT_PAD_X = 8
IDLE_HIT_PAD_Y = 5

HOVER_MIC_WIDTH = 50
HOVER_BTN_HEIGHT = 30
HOVER_CIRCLE_SIZE = 30
HOVER_BTN_GAP = 3

ACTIVE_PILL_WIDTH = 138
ACTIVE_PILL_HEIGHT = 30
CIRCLE_BTN_SIZE = 22
CIRCLE_BTN_PADDING = 4

TOOLTIP_HEIGHT = 28
TOOLTIP_GAP = 6

BADGE_HEIGHT = 20
BADGE_GAP = 6
BADGE_MAX_WIDTH = 276

# Unified transparent canvas for pill modes so hover & recording morph at 60fps without Win32 resize jitter
PILL_CANVAS_WIDTH = 320
PILL_CANVAS_HEIGHT = 82

QUICK_ASK_WIDTH = 340
QUICK_ASK_HEIGHT = 196
BOTTOM_MARGIN = 10
OUTER_PAD = 6


def format_hotkey_display(hotkey_str: str | None) -> str:
    """Format canonical hotkey strings like 'ctrl+win' into 'Ctrl + Win'."""
    raw = (hotkey_str or "ctrl+win").strip()
    if not raw:
        return "Ctrl + Win"
    parts = [p.strip() for p in raw.replace("+", " + ").split("+") if p.strip()]
    if not parts:
        return "Ctrl + Win"
    pretty_map = {
        "ctrl": "Ctrl",
        "control": "Ctrl",
        "win": "Win",
        "windows": "Win",
        "super": "Win",
        "alt": "Alt",
        "shift": "Shift",
        "space": "Space",
        "esc": "Esc",
        "escape": "Esc",
        "enter": "Enter",
        "return": "Enter",
        "tab": "Tab",
        "capslock": "CapsLock",
        "backspace": "Backspace",
        "delete": "Del",
        "pageup": "PgUp",
        "pagedown": "PgDn",
    }
    formatted: list[str] = []
    for token in parts:
        low = token.lower()
        if low in pretty_map:
            formatted.append(pretty_map[low])
        elif len(token) == 1:
            formatted.append(token.upper())
        else:
            formatted.append(token.capitalize())
    return " + ".join(formatted)


def apply_no_activate_window_style(
    hwnd: int,
    *,
    get_window_long: Callable[[int, int], int] | None = None,
    set_window_long: Callable[[int, int, int], int] | None = None,
) -> int:
    """Apply WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW to a Win32 HWND (or injected test hooks)."""
    if get_window_long is not None and set_window_long is not None:
        current = int(get_window_long(hwnd, GWL_EXSTYLE))
        new_style = current | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
        set_window_long(hwnd, GWL_EXSTYLE, new_style)
        return new_style

    if sys.platform != "win32":
        return WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW

    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        if hwnd <= 0 or not bool(user32.IsWindow(wintypes.HWND(hwnd))):
            return WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW

        use_ptr = hasattr(user32, "GetWindowLongPtrW") and hasattr(user32, "SetWindowLongPtrW")
        get_fn = user32.GetWindowLongPtrW if use_ptr else user32.GetWindowLongW
        set_fn = user32.SetWindowLongPtrW if use_ptr else user32.SetWindowLongW

        get_fn.argtypes = [wintypes.HWND, ctypes.c_int]
        get_fn.restype = ctypes.c_ssize_t
        set_fn.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
        set_fn.restype = ctypes.c_ssize_t

        user32.SetWindowPos.argtypes = [
            wintypes.HWND,
            wintypes.HWND,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.UINT,
        ]
        user32.SetWindowPos.restype = wintypes.BOOL

        current = int(get_fn(wintypes.HWND(hwnd), GWL_EXSTYLE))
        new_style = current | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
        set_fn(wintypes.HWND(hwnd), GWL_EXSTYLE, new_style)
        user32.SetWindowPos(
            wintypes.HWND(hwnd),
            wintypes.HWND(HWND_TOPMOST),
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED,
        )
        return new_style
    except Exception as exc:
        logger.debug("apply_no_activate_window_style skipped: %s", exc)
        return WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW


def clamp_anchor_to_rect(
    anchor_cx: int,
    anchor_bottom: int,
    width: int,
    height: int,
    bounds: QtCore.QRect,
    margin: int = 4,
) -> tuple[int, int]:
    """Clamp bottom-center anchor (cx, bottom) so visible HUD content stays inside screen bounds."""
    half_w = width // 2
    min_cx = bounds.left() + margin + half_w
    max_cx = bounds.right() + 1 - margin - (width - half_w)
    if max_cx < min_cx:
        clamped_cx = bounds.center().x()
    else:
        clamped_cx = max(min_cx, min(anchor_cx, max_cx))

    min_bottom = bounds.top() + margin + height
    max_bottom = bounds.bottom() + 1 - margin
    if max_bottom < min_bottom:
        clamped_bottom = bounds.bottom() + 1 - margin
    else:
        clamped_bottom = max(min_bottom, min(anchor_bottom, max_bottom))

    return int(clamped_cx), int(clamped_bottom)


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _ease_out_cubic(t: float) -> float:
    clamped = max(0.0, min(1.0, t))
    inv = 1.0 - clamped
    return 1.0 - inv * inv * inv


class FloatingPillHUD(QtWidgets.QWidget):
    """Frameless, partially translucent, hover-animated floating pill HUD with 9-bar waveform & Quick Ask."""

    dictate_requested = QtCore.Signal()
    polish_requested = QtCore.Signal()
    notes_requested = QtCore.Signal()
    cancel_requested = QtCore.Signal()
    confirm_requested = QtCore.Signal()
    quick_ask_copy_requested = QtCore.Signal(str)
    quick_ask_paste_requested = QtCore.Signal(str)
    quick_ask_dismissed = QtCore.Signal()
    context_menu_requested = QtCore.Signal(QtCore.QPoint)
    state_changed = QtCore.Signal(str)

    # Thread-safe internal bridge signals
    _sig_set_state = QtCore.Signal(str)
    _sig_set_levels = QtCore.Signal(object)
    _sig_set_context_badge = QtCore.Signal(str)
    _sig_set_hotkey_label = QtCore.Signal(str)
    _sig_set_show_flow_bar = QtCore.Signal(bool)
    _sig_show_quick_ask = QtCore.Signal(str, str, str)
    _sig_dismiss_quick_ask = QtCore.Signal()

    def __init__(
        self,
        *,
        db_path: Path | str | None = None,
        show_flow_bar: bool | None = None,
        get_window_long: Callable[[int, int], int] | None = None,
        set_window_long: Callable[[int, int, int], int] | None = None,
        parent: QtWidgets.QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.db_path = db_path
        self._get_window_long = get_window_long
        self._set_window_long = set_window_long
        self.last_applied_ex_style: int = 0

        self.setWindowTitle("XoProse HUD")
        self.setWindowFlags(
            QtCore.Qt.WindowType.FramelessWindowHint
            | QtCore.Qt.WindowType.WindowStaysOnTopHint
            | QtCore.Qt.WindowType.Tool
            | QtCore.Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_Hover, True)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)

        if show_flow_bar is not None:
            self._show_flow_bar = bool(show_flow_bar)
        else:
            self._show_flow_bar = self._load_show_flow_bar_from_db()

        self._hotkey_label: str = self._load_hotkey_label_from_db()
        self._polish_hotkey_label: str = "Win + Alt + 1"

        self._state: HudState = "idle_bar" if self._show_flow_bar else "hidden"
        self._context_badge: str = ""
        self._target_levels: list[float] = [0.0] * NUM_BARS
        self._display_levels: list[float] = [0.0] * NUM_BARS
        self.level_provider: Callable[[], list[float]] | None = None
        self._shimmer_phase: float = 0.0
        self._breath_phase: float = 0.0

        # Smooth 60fps morph state (0.0 = compact idle micro-pill, 1.0 = expanded hover / active recording)
        self._hover_target: float = 0.0
        self._hover_progress: float = 0.0
        self._active_target: float = 0.0
        self._active_progress: float = 0.0
        self._tooltip_center_x: float = 0.0

        self._quick_ask_answer: str = ""
        self._quick_ask_question: str = ""
        self._quick_ask_badge: str = ""

        # Hover / press / drag interaction tracking
        self._hovered_control: str | None = None
        self._last_hover_button: str = "idle_bar"
        self._pressed_control: str | None = None
        self._drag_start_global: QtCore.QPoint | None = None
        self._drag_start_anchor: tuple[int, int] | None = None
        self._dragging: bool = False

        # Geometry rects in widget coordinates
        self._pill_rect = QtCore.QRect()
        self._idle_hit_rect = QtCore.QRect()
        self._mic_rect = QtCore.QRect()
        self._polish_rect = QtCore.QRect()
        self._notes_rect = QtCore.QRect()
        self._hover_zone_rect = QtCore.QRect()
        self._badge_rect = QtCore.QRect()
        self._cancel_rect = QtCore.QRect()
        self._confirm_rect = QtCore.QRect()

        # Screen anchor (bottom-center of primary pill)
        self._anchor_cx: int = 0
        self._anchor_bottom: int = 0
        self._anchor_cx, self._anchor_bottom = self._load_initial_anchor()

        # 60fps animation timer (active during recording, processing, or hover/state morph transitions)
        self._anim_timer = QtCore.QTimer(self)
        self._anim_timer.setInterval(ANIMATION_INTERVAL_MS)
        self._anim_timer.timeout.connect(self._on_animation_tick)

        self._hover_leave_timer = QtCore.QTimer(self)
        self._hover_leave_timer.setSingleShot(True)
        self._hover_leave_timer.setInterval(HOVER_LEAVE_GRACE_MS)
        self._hover_leave_timer.timeout.connect(self._on_hover_leave_timeout)

        self._copy_feedback_timer = QtCore.QTimer(self)
        self._copy_feedback_timer.setSingleShot(True)
        self._copy_feedback_timer.timeout.connect(self._reset_copy_button_text)

        self._build_quick_ask_card()

        # Connect thread-safe signals
        self._sig_set_state.connect(self.set_state)
        self._sig_set_levels.connect(self.set_levels)
        self._sig_set_context_badge.connect(self.set_context_badge)
        self._sig_set_hotkey_label.connect(self.set_hotkey_label)
        self._sig_set_show_flow_bar.connect(self.set_show_flow_bar)
        self._sig_show_quick_ask.connect(self._on_sig_show_quick_ask)
        self._sig_dismiss_quick_ask.connect(self.dismiss_quick_ask)

        self._apply_state_layout()

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def hud_state(self) -> HudState:
        return self._state

    @property
    def show_flow_bar(self) -> bool:
        return self._show_flow_bar

    @property
    def context_badge(self) -> str:
        return self._context_badge

    @property
    def hotkey_label(self) -> str:
        return self._hotkey_label

    @property
    def hover_progress(self) -> float:
        return self._hover_progress

    @property
    def display_levels(self) -> list[float]:
        return list(self._display_levels)

    @property
    def target_levels(self) -> list[float]:
        return list(self._target_levels)

    @property
    def quick_ask_answer(self) -> str:
        return self._quick_ask_answer

    @property
    def cancel_button_rect(self) -> QtCore.QRect:
        return QtCore.QRect(self._cancel_rect)

    @property
    def confirm_button_rect(self) -> QtCore.QRect:
        return QtCore.QRect(self._confirm_rect)

    @property
    def mic_button_rect(self) -> QtCore.QRect:
        return QtCore.QRect(self._mic_rect)

    @property
    def polish_button_rect(self) -> QtCore.QRect:
        return QtCore.QRect(self._polish_rect)

    @property
    def notes_button_rect(self) -> QtCore.QRect:
        return QtCore.QRect(self._notes_rect)

    @property
    def pill_rect(self) -> QtCore.QRect:
        return QtCore.QRect(self._pill_rect)

    @property
    def badge_rect(self) -> QtCore.QRect:
        return QtCore.QRect(self._badge_rect)

    @property
    def anchor_position(self) -> tuple[int, int]:
        return (self._anchor_cx, self._anchor_bottom)

    # ------------------------------------------------------------------
    # Settings & Multi-Monitor Screen Helpers
    # ------------------------------------------------------------------

    def _load_show_flow_bar_from_db(self) -> bool:
        try:
            return bool(database.get_setting("show_flow_bar", default=True, db_path=self.db_path))
        except Exception:
            return True

    def _load_hotkey_label_from_db(self) -> str:
        try:
            raw = database.get_setting("hotkey", default="ctrl+win", db_path=self.db_path)
            return format_hotkey_display(str(raw) if raw else "ctrl+win")
        except Exception:
            return "Ctrl + Win"

    def _screen_bounds(self, prefer_anchor: bool = True) -> QtCore.QRect:
        """Return available geometry of the screen containing the saved anchor (multi-monitor safe), else cursor/primary."""
        screen = None
        if prefer_anchor and (self._anchor_cx != 0 or self._anchor_bottom != 0):
            try:
                probe = QtCore.QPoint(int(self._anchor_cx), int(self._anchor_bottom) - 4)
                screen = QtGui.QGuiApplication.screenAt(probe)
            except Exception:
                screen = None
        if screen is None:
            try:
                cursor_pos = QtGui.QCursor.pos()
                screen = QtGui.QGuiApplication.screenAt(cursor_pos)
            except Exception:
                screen = None
        if screen is None:
            screen = QtGui.QGuiApplication.primaryScreen()
        if screen is not None:
            return screen.availableGeometry()
        return QtCore.QRect(0, 0, 1280, 720)

    def _sync_anchor_to_active_screen(self) -> None:
        """On multi-monitor setups, move HUD to the cursor's active screen if anchored elsewhere."""
        try:
            screens = QtGui.QGuiApplication.screens()
            if len(screens) <= 1:
                return
            active_screen = QtGui.QGuiApplication.screenAt(QtGui.QCursor.pos())
            if active_screen is None:
                return
            anchor_screen = None
            if self._anchor_cx != 0 or self._anchor_bottom != 0:
                anchor_screen = QtGui.QGuiApplication.screenAt(
                    QtCore.QPoint(int(self._anchor_cx), int(self._anchor_bottom) - 4)
                )
            if anchor_screen != active_screen:
                bounds = active_screen.availableGeometry()
                self._anchor_cx = bounds.center().x()
                self._anchor_bottom = bounds.bottom() + 1 - BOTTOM_MARGIN
        except Exception:
            pass

    def _load_initial_anchor(self) -> tuple[int, int]:
        try:
            saved = database.get_setting("hud_position", default=None, db_path=self.db_path)
            if isinstance(saved, dict) and "x" in saved and "y" in saved:
                sx, sy = int(saved["x"]), int(saved["y"])
                probe_screen = QtGui.QGuiApplication.screenAt(QtCore.QPoint(sx, sy - 4))
                if probe_screen is not None:
                    return sx, sy
                # Even in headless tests with synthetic single screen, honor valid coordinates inside primary bounds
                bounds = self._screen_bounds(prefer_anchor=False)
                if bounds.contains(sx, sy - 1):
                    return sx, sy
        except Exception:
            pass
        bounds = self._screen_bounds(prefer_anchor=False)
        default_cx = bounds.center().x()
        default_bottom = bounds.bottom() + 1 - BOTTOM_MARGIN
        return default_cx, default_bottom

    def _persist_anchor(self) -> None:
        if self.db_path is None and not database.DEFAULT_DB_PATH.exists():
            return
        try:
            database.set_setting(
                "hud_position",
                {"x": int(self._anchor_cx), "y": int(self._anchor_bottom)},
                db_path=self.db_path,
            )
        except Exception as exc:
            logger.debug("Could not persist hud_position: %s", exc)

    # ------------------------------------------------------------------
    # Quick Ask Card Construction
    # ------------------------------------------------------------------

    def _build_quick_ask_card(self) -> None:
        self.quick_ask_card = QtWidgets.QFrame(self)
        self.quick_ask_card.setObjectName("QuickAskCard")
        self.quick_ask_card.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.quick_ask_card.setVisible(False)
        self.quick_ask_card.setStyleSheet(
            """
            QFrame#QuickAskCard {
                background-color: rgba(12, 14, 18, 224);
                border: 1px solid rgba(255, 255, 255, 42);
                border-radius: 14px;
            }
            QLabel#QuickAskTitle {
                color: #F4F5F7;
                font-size: 12px;
                font-weight: 600;
                background: transparent;
            }
            QLabel#QuickAskBadge {
                color: #5EEAD4;
                font-size: 10px;
                background: rgba(15, 118, 110, 68);
                border: 1px solid rgba(45, 212, 191, 68);
                border-radius: 8px;
                padding: 2px 7px;
            }
            QPlainTextEdit#QuickAskText {
                background: transparent;
                border: none;
                color: #E5E7EB;
                font-size: 12px;
                selection-background-color: #0F766E;
            }
            QPushButton#QuickAskCloseBtn {
                background: rgba(255, 255, 255, 22);
                color: #D1D5DB;
                border: none;
                border-radius: 10px;
                font-size: 13px;
                font-weight: 600;
            }
            QPushButton#QuickAskCloseBtn:hover {
                background: rgba(255, 255, 255, 46);
                color: #FFFFFF;
            }
            QPushButton#QuickAskCopyBtn {
                background: rgba(255, 255, 255, 22);
                color: #F3F4F6;
                border: 1px solid rgba(255, 255, 255, 34);
                border-radius: 8px;
                padding: 4px 11px;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton#QuickAskCopyBtn:hover {
                background: rgba(255, 255, 255, 38);
            }
            QPushButton#QuickAskPasteBtn {
                background: #FFFFFF;
                color: #111214;
                border: none;
                border-radius: 8px;
                padding: 4px 13px;
                font-size: 11px;
                font-weight: 700;
            }
            QPushButton#QuickAskPasteBtn:hover {
                background: #E5E7EB;
            }
            """
        )

        layout = QtWidgets.QVBoxLayout(self.quick_ask_card)
        layout.setContentsMargins(13, 10, 13, 11)
        layout.setSpacing(7)

        header_row = QtWidgets.QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(8)

        self.quick_ask_title_label = QtWidgets.QLabel("Quick Ask", self.quick_ask_card)
        self.quick_ask_title_label.setObjectName("QuickAskTitle")
        self.quick_ask_title_label.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)

        self.quick_ask_badge_label = QtWidgets.QLabel("", self.quick_ask_card)
        self.quick_ask_badge_label.setObjectName("QuickAskBadge")
        self.quick_ask_badge_label.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.quick_ask_badge_label.setVisible(False)

        self.quick_ask_close_btn = QtWidgets.QPushButton("×", self.quick_ask_card)
        self.quick_ask_close_btn.setObjectName("QuickAskCloseBtn")
        self.quick_ask_close_btn.setFixedSize(20, 20)
        self.quick_ask_close_btn.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.quick_ask_close_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.quick_ask_close_btn.clicked.connect(self.dismiss_quick_ask)

        header_row.addWidget(self.quick_ask_title_label)
        header_row.addWidget(self.quick_ask_badge_label)
        header_row.addStretch(1)
        header_row.addWidget(self.quick_ask_close_btn)
        layout.addLayout(header_row)

        self.quick_ask_text = QtWidgets.QPlainTextEdit(self.quick_ask_card)
        self.quick_ask_text.setObjectName("QuickAskText")
        self.quick_ask_text.setReadOnly(True)
        self.quick_ask_text.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.quick_ask_text.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        layout.addWidget(self.quick_ask_text, 1)

        footer_row = QtWidgets.QHBoxLayout()
        footer_row.setContentsMargins(0, 0, 0, 0)
        footer_row.setSpacing(8)
        footer_row.addStretch(1)

        self.quick_ask_copy_btn = QtWidgets.QPushButton("Copy", self.quick_ask_card)
        self.quick_ask_copy_btn.setObjectName("QuickAskCopyBtn")
        self.quick_ask_copy_btn.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.quick_ask_copy_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.quick_ask_copy_btn.clicked.connect(self._on_quick_ask_copy_clicked)

        self.quick_ask_paste_btn = QtWidgets.QPushButton("Paste", self.quick_ask_card)
        self.quick_ask_paste_btn.setObjectName("QuickAskPasteBtn")
        self.quick_ask_paste_btn.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.quick_ask_paste_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.quick_ask_paste_btn.clicked.connect(self._on_quick_ask_paste_clicked)

        footer_row.addWidget(self.quick_ask_copy_btn)
        footer_row.addWidget(self.quick_ask_paste_btn)
        layout.addLayout(footer_row)

    def _reset_copy_button_text(self) -> None:
        self.quick_ask_copy_btn.setText("Copy")

    def _on_quick_ask_copy_clicked(self) -> None:
        self.quick_ask_copy_requested.emit(self._quick_ask_answer)
        self.quick_ask_copy_btn.setText("Copied ✓")
        self._copy_feedback_timer.start(1400)

    def _on_quick_ask_paste_clicked(self) -> None:
        answer = self._quick_ask_answer
        self.quick_ask_paste_requested.emit(answer)
        self.dismiss_quick_ask()

    # ------------------------------------------------------------------
    # Thread-Safe Posting API (for Audio/Hotkey/Pipeline Worker Threads)
    # ------------------------------------------------------------------

    def _is_gui_thread(self) -> bool:
        return QtCore.QThread.currentThread() == self.thread()

    def post_state(self, state: HudState) -> None:
        if self._is_gui_thread():
            self.set_state(state)
        else:
            self._sig_set_state.emit(state)

    def post_levels(self, levels: list[float]) -> None:
        snapshot = list(levels)
        if self._is_gui_thread():
            self.set_levels(snapshot)
        else:
            self._sig_set_levels.emit(snapshot)

    def post_context_badge(self, label: str) -> None:
        if self._is_gui_thread():
            self.set_context_badge(label)
        else:
            self._sig_set_context_badge.emit(label)

    def post_hotkey_label(self, label: str) -> None:
        if self._is_gui_thread():
            self.set_hotkey_label(label)
        else:
            self._sig_set_hotkey_label.emit(label)

    def post_show_flow_bar(self, enabled: bool) -> None:
        if self._is_gui_thread():
            self.set_show_flow_bar(enabled)
        else:
            self._sig_set_show_flow_bar.emit(bool(enabled))

    def post_quick_ask(self, answer: str, question: str = "", badge: str = "") -> None:
        if self._is_gui_thread():
            self.show_quick_ask(answer, question=question, badge=badge)
        else:
            self._sig_show_quick_ask.emit(answer, question, badge)

    def post_dismiss_quick_ask(self) -> None:
        if self._is_gui_thread():
            self.dismiss_quick_ask()
        else:
            self._sig_dismiss_quick_ask.emit()

    @QtCore.Slot(str, str, str)
    def _on_sig_show_quick_ask(self, answer: str, question: str, badge: str) -> None:
        self.show_quick_ask(answer, question=question, badge=badge)

    # ------------------------------------------------------------------
    # Public HUD Control API
    # ------------------------------------------------------------------

    def _needs_animation(self) -> bool:
        if self._state in ("recording", "processing"):
            return True
        if self._state == "idle_bar":
            if abs(self._hover_progress - self._hover_target) > 0.005:
                return True
            if abs(self._active_progress - self._active_target) > 0.005:
                return True
        return False

    def _sync_anim_timer(self) -> None:
        if self._needs_animation():
            if not self._anim_timer.isActive():
                self._anim_timer.start()
        else:
            if self._anim_timer.isActive():
                self._anim_timer.stop()

    @QtCore.Slot(str)
    def set_state(self, state: str) -> None:
        target: HudState
        if state in ("hidden", "idle_bar", "recording", "processing", "quick_ask"):
            target = state  # type: ignore[assignment]
        else:
            target = "idle_bar" if self._show_flow_bar else "hidden"

        if target == "idle_bar" and not self._show_flow_bar:
            target = "hidden"

        changed = target != self._state
        self._state = target
        self._hover_leave_timer.stop()

        if target in ("recording", "processing"):
            if target == "recording":
                self._sync_anchor_to_active_screen()
            self._hover_target = 0.0
            self._hover_progress = 0.0
            self._active_target = 1.0
            if self._hovered_control in ("idle_bar", "hover_polish", "hover_notes"):
                self._hovered_control = None
        elif target == "idle_bar":
            self._active_target = 0.0
            self._target_levels = [0.0] * NUM_BARS
            self._display_levels = [0.0] * NUM_BARS
        else:
            # hidden or quick_ask
            self._hover_target = 0.0
            self._hover_progress = 0.0
            self._active_target = 0.0
            self._active_progress = 0.0
            self._hovered_control = None
            self._target_levels = [0.0] * NUM_BARS
            self._display_levels = [0.0] * NUM_BARS

        self._apply_state_layout()
        self._sync_anim_timer()

        if changed:
            self.state_changed.emit(self._state)

    def return_to_idle(self) -> None:
        self.set_state("idle_bar" if self._show_flow_bar else "hidden")

    @QtCore.Slot(bool)
    def set_show_flow_bar(self, enabled: bool) -> None:
        self._show_flow_bar = bool(enabled)
        if self._state == "hidden" and self._show_flow_bar:
            self.set_state("idle_bar")
        elif self._state == "idle_bar" and not self._show_flow_bar:
            self.set_state("hidden")

    @QtCore.Slot(object)
    def set_levels(self, levels: list[float] | tuple[float, ...]) -> None:
        normalized: list[float] = []
        raw_list = list(levels or [])
        for i in range(NUM_BARS):
            val = float(raw_list[i]) if i < len(raw_list) else 0.0
            normalized.append(max(0.0, min(1.0, val)))
        self._target_levels = normalized
        if self.isVisible():
            self.update()

    @QtCore.Slot(str)
    def set_context_badge(self, label: str) -> None:
        cleaned = (label or "").strip()
        if cleaned == self._context_badge:
            return
        self._context_badge = cleaned
        self._apply_state_layout()

    @QtCore.Slot(str)
    def set_hotkey_label(self, label: str) -> None:
        formatted = format_hotkey_display(label)
        if formatted == self._hotkey_label:
            return
        self._hotkey_label = formatted
        if self.isVisible():
            self.update()

    def set_hovered(self, hovered: bool, control: str = "idle_bar") -> None:
        """Programmatically or interactively enter/exit the idle hover dock."""
        if self._state != "idle_bar":
            return
        self._hover_leave_timer.stop()
        if hovered:
            self._hover_target = 1.0
            if control in ("idle_bar", "hover_polish", "hover_notes"):
                self._hovered_control = control
                self._last_hover_button = control
            self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        else:
            self._hover_target = 0.0
            self._hovered_control = None
            self.unsetCursor()
        self._sync_anim_timer()
        self.update()

    def show_quick_ask(self, answer: str, *, question: str = "", badge: str = "") -> None:
        self._quick_ask_answer = (answer or "").strip()
        self._quick_ask_question = (question or "").strip()
        self._quick_ask_badge = (badge or self._context_badge).strip()

        self.quick_ask_copy_btn.setText("Copy")
        self.quick_ask_text.setPlainText(self._quick_ask_answer)

        if self._quick_ask_question:
            short_q = self._quick_ask_question
            if len(short_q) > 36:
                short_q = short_q[:35].rstrip() + "…"
            self.quick_ask_title_label.setText(f"Quick Ask · {short_q}")
        else:
            self.quick_ask_title_label.setText("Quick Ask")

        if self._quick_ask_badge:
            self.quick_ask_badge_label.setText(self._quick_ask_badge)
            self.quick_ask_badge_label.setVisible(True)
        else:
            self.quick_ask_badge_label.setVisible(False)

        self.set_state("quick_ask")

    @QtCore.Slot()
    def dismiss_quick_ask(self) -> None:
        was_quick_ask = self._state == "quick_ask"
        self._quick_ask_answer = ""
        self._quick_ask_question = ""
        if was_quick_ask:
            self.quick_ask_dismissed.emit()
        self.return_to_idle()

    def trigger_cancel(self) -> None:
        self.cancel_requested.emit()

    def trigger_confirm(self) -> None:
        self.confirm_requested.emit()

    def trigger_idle_click(self) -> None:
        self.dictate_requested.emit()

    def trigger_polish_click(self) -> None:
        self.polish_requested.emit()

    def trigger_notes_click(self) -> None:
        self.notes_requested.emit()

    # ------------------------------------------------------------------
    # Geometry & Layout Computation
    # ------------------------------------------------------------------

    def _compute_badge_width(self) -> int:
        if not self._context_badge:
            return 0
        font = QtGui.QFont("Segoe UI", 9)
        font.setPixelSize(11)
        font.setWeight(QtGui.QFont.Weight.Medium)
        metrics = QtGui.QFontMetrics(font)
        text_w = metrics.horizontalAdvance(self._context_badge)
        return max(66, min(BADGE_MAX_WIDTH, text_w + 20))

    def _compute_pill_canvas_rects(self, total_w: int, total_h: int) -> None:
        cx = total_w // 2
        bottom_y = total_h - OUTER_PAD

        # Idle 40x8 micro-pill + easy-hover hit pad
        idle_x = cx - (IDLE_PILL_WIDTH // 2)
        idle_y = bottom_y - IDLE_PILL_HEIGHT
        idle_rect = QtCore.QRect(idle_x, idle_y, IDLE_PILL_WIDTH, IDLE_PILL_HEIGHT)
        self._idle_hit_rect = idle_rect.adjusted(
            -IDLE_HIT_PAD_X,
            -IDLE_HIT_PAD_Y,
            IDLE_HIT_PAD_X,
            IDLE_HIT_PAD_Y,
        )

        # Hover action dock: Mic capsule centered directly on anchor_cx so hovering the 40x8 pill
        # lands the cursor straight on Dictate, with Polish & Notes fanning right!
        btn_y = bottom_y - HOVER_BTN_HEIGHT
        mic_x = cx - (HOVER_MIC_WIDTH // 2)
        self._mic_rect = QtCore.QRect(mic_x, btn_y, HOVER_MIC_WIDTH, HOVER_BTN_HEIGHT)

        polish_x = self._mic_rect.right() + 1 + HOVER_BTN_GAP
        self._polish_rect = QtCore.QRect(polish_x, btn_y, HOVER_CIRCLE_SIZE, HOVER_BTN_HEIGHT)

        notes_x = self._polish_rect.right() + 1 + HOVER_BTN_GAP
        self._notes_rect = QtCore.QRect(notes_x, btn_y, HOVER_CIRCLE_SIZE, HOVER_BTN_HEIGHT)

        self._hover_zone_rect = QtCore.QRect(
            self._mic_rect.left() - 6,
            btn_y - 4,
            (self._notes_rect.right() - self._mic_rect.left() + 1) + 12,
            HOVER_BTN_HEIGHT + 8,
        )
        if self._tooltip_center_x <= 0.0:
            self._tooltip_center_x = float(self._mic_rect.center().x())

        if self._state == "idle_bar":
            self._pill_rect = idle_rect
            self._badge_rect = QtCore.QRect()
            self._cancel_rect = QtCore.QRect()
            self._confirm_rect = QtCore.QRect()
        elif self._state in ("recording", "processing"):
            pill_x = cx - (ACTIVE_PILL_WIDTH // 2)
            pill_y = bottom_y - ACTIVE_PILL_HEIGHT
            self._pill_rect = QtCore.QRect(pill_x, pill_y, ACTIVE_PILL_WIDTH, ACTIVE_PILL_HEIGHT)

            cb_y = pill_y + (ACTIVE_PILL_HEIGHT - CIRCLE_BTN_SIZE) // 2
            self._cancel_rect = QtCore.QRect(
                pill_x + CIRCLE_BTN_PADDING,
                cb_y,
                CIRCLE_BTN_SIZE,
                CIRCLE_BTN_SIZE,
            )
            self._confirm_rect = QtCore.QRect(
                pill_x + ACTIVE_PILL_WIDTH - CIRCLE_BTN_PADDING - CIRCLE_BTN_SIZE,
                cb_y,
                CIRCLE_BTN_SIZE,
                CIRCLE_BTN_SIZE,
            )

            badge_w = self._compute_badge_width()
            if badge_w > 0:
                badge_x = cx - (badge_w // 2)
                badge_y = pill_y - BADGE_GAP - BADGE_HEIGHT
                self._badge_rect = QtCore.QRect(badge_x, badge_y, badge_w, BADGE_HEIGHT)
            else:
                self._badge_rect = QtCore.QRect()

    def _apply_state_layout(self) -> None:
        self._pill_rect = QtCore.QRect()
        self._badge_rect = QtCore.QRect()
        self._cancel_rect = QtCore.QRect()
        self._confirm_rect = QtCore.QRect()

        if self._state == "hidden":
            self.quick_ask_card.setVisible(False)
            self.hide()
            return

        bounds = self._screen_bounds(prefer_anchor=True)
        if not self._dragging and not bounds.contains(self._anchor_cx, self._anchor_bottom - 2):
            bounds = self._screen_bounds(prefer_anchor=False)
            self._anchor_cx = bounds.center().x()
            self._anchor_bottom = bounds.bottom() + 1 - BOTTOM_MARGIN

        if self._state in ("idle_bar", "recording", "processing"):
            self.quick_ask_card.setVisible(False)
            total_w = PILL_CANVAS_WIDTH
            total_h = PILL_CANVAS_HEIGHT
            # Clamp based on visible active/hover footprint rather than full transparent canvas
            visible_clamp_w = ACTIVE_PILL_WIDTH + 48
            self._anchor_cx, self._anchor_bottom = clamp_anchor_to_rect(
                self._anchor_cx,
                self._anchor_bottom,
                visible_clamp_w,
                ACTIVE_PILL_HEIGHT + OUTER_PAD * 2,
                bounds,
            )
            self._compute_pill_canvas_rects(total_w, total_h)
            top_left_x = self._anchor_cx - (total_w // 2)
            top_left_y = self._anchor_bottom - (total_h - OUTER_PAD)
        else:
            # quick_ask
            total_w = QUICK_ASK_WIDTH + OUTER_PAD * 2
            total_h = QUICK_ASK_HEIGHT + OUTER_PAD * 2
            self._anchor_cx, self._anchor_bottom = clamp_anchor_to_rect(
                self._anchor_cx,
                self._anchor_bottom,
                total_w,
                total_h,
                bounds,
            )
            self.quick_ask_card.setGeometry(OUTER_PAD, OUTER_PAD, QUICK_ASK_WIDTH, QUICK_ASK_HEIGHT)
            self.quick_ask_card.setVisible(True)
            top_left_x = self._anchor_cx - (total_w // 2)
            top_left_y = self._anchor_bottom - total_h

        if self.width() != total_w or self.height() != total_h:
            self.setFixedSize(total_w, total_h)
        if self.x() != top_left_x or self.y() != top_left_y:
            self.move(top_left_x, top_left_y)
        if not self.isVisible():
            self.show()
        self.raise_()
        self.update()

    # ------------------------------------------------------------------
    # 60fps Animation Tick (Hover Morph, Recording Morph & Waveform)
    # ------------------------------------------------------------------

    @QtCore.Slot()
    def _on_hover_leave_timeout(self) -> None:
        if self._state == "idle_bar" and not self._dragging:
            self.set_hovered(False)

    @QtCore.Slot()
    def _on_animation_tick(self) -> None:
        dirty = False

        # Smooth hover dock progress (0.0 <-> 1.0)
        if abs(self._hover_progress - self._hover_target) > 0.004:
            step_alpha = 0.34 if self._hover_target > self._hover_progress else 0.28
            self._hover_progress += step_alpha * (self._hover_target - self._hover_progress)
            if abs(self._hover_progress - self._hover_target) <= 0.005:
                self._hover_progress = self._hover_target
            dirty = True

        # Smooth active pill morph progress (0.0 <-> 1.0)
        if abs(self._active_progress - self._active_target) > 0.004:
            step_alpha = 0.36 if self._active_target > self._active_progress else 0.28
            self._active_progress += step_alpha * (self._active_target - self._active_progress)
            if abs(self._active_progress - self._active_target) <= 0.005:
                self._active_progress = self._active_target
            dirty = True

        # Smooth tooltip horizontal glide between hovered buttons
        target_tip_x = self._target_tooltip_x()
        if abs(self._tooltip_center_x - target_tip_x) > 0.4:
            self._tooltip_center_x += 0.38 * (target_tip_x - self._tooltip_center_x)
            dirty = True
        else:
            self._tooltip_center_x = target_tip_x

        if self._state == "recording":
            if self.level_provider is not None:
                try:
                    polled = self.level_provider()
                    if polled:
                        self._target_levels = [
                            max(0.0, min(1.0, float(polled[i]) if i < len(polled) else 0.0))
                            for i in range(NUM_BARS)
                        ]
                except Exception:
                    pass
            self._breath_phase = (self._breath_phase + 0.09) % (2.0 * math.pi)
            for i in range(NUM_BARS):
                target = self._target_levels[i]
                center_weight = 1.0 - abs(i - 4) * 0.12
                idle_breath = (0.05 + 0.035 * math.sin(self._breath_phase + i * 0.48)) * center_weight
                effective_target = max(target, idle_breath)
                curr = self._display_levels[i]
                alpha = 0.45 if effective_target >= curr else 0.24
                nxt = curr + alpha * (effective_target - curr)
                if abs(nxt - curr) > 1e-4:
                    dirty = True
                self._display_levels[i] = max(0.0, min(1.0, nxt))
            dirty = True
        elif self._state == "processing":
            self._shimmer_phase = (self._shimmer_phase + 0.16) % (2.0 * math.pi)
            for i in range(NUM_BARS):
                wave = 0.5 + 0.5 * math.sin(self._shimmer_phase - i * 0.55)
                self._display_levels[i] = round(0.18 + 0.68 * wave, 4)
            dirty = True

        if dirty and self.isVisible():
            self.update()

        self._sync_anim_timer()

    def _target_tooltip_x(self) -> float:
        ctrl = self._hovered_control or self._last_hover_button
        if ctrl == "hover_polish" and not self._polish_rect.isEmpty():
            return float(self._polish_rect.center().x())
        if ctrl == "hover_notes" and not self._notes_rect.isEmpty():
            return float(self._notes_rect.center().x())
        if not self._mic_rect.isEmpty():
            return float(self._mic_rect.center().x())
        return float(self.width() / 2.0)

    # ------------------------------------------------------------------
    # Win32 Non-Focus-Stealing Overrides
    # ------------------------------------------------------------------

    def showEvent(self, event: QtGui.QShowEvent) -> None:
        super().showEvent(event)
        try:
            hwnd = int(self.winId())
        except Exception:
            hwnd = 0
        self.last_applied_ex_style = apply_no_activate_window_style(
            hwnd,
            get_window_long=self._get_window_long,
            set_window_long=self._set_window_long,
        )

    def nativeEvent(self, eventType: Any, message: Any) -> tuple[bool, int]:
        if sys.platform == "win32" and eventType in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            try:
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_MOUSEACTIVATE:
                    return True, MA_NOACTIVATE
            except Exception:
                pass
        return super().nativeEvent(eventType, message)

    # ------------------------------------------------------------------
    # Mouse Hover, Drag & Button Hit-Testing
    # ------------------------------------------------------------------

    def _hit_test(self, pos: QtCore.QPoint) -> str | None:
        if self._state in ("recording", "processing"):
            if self._cancel_rect.contains(pos):
                return "cancel"
            if self._confirm_rect.contains(pos):
                return "confirm"
            if self._pill_rect.contains(pos):
                return "pill"
            return None

        if self._state == "idle_bar":
            expanded = self._hover_target > 0.5 or self._hover_progress > 0.35
            if expanded:
                if self._mic_rect.contains(pos):
                    return "idle_bar"
                if self._polish_rect.contains(pos):
                    return "hover_polish"
                if self._notes_rect.contains(pos):
                    return "hover_notes"
                if self._hover_zone_rect.contains(pos):
                    return "hover_gap"
                return None
            if self._pill_rect.contains(pos) or self._idle_hit_rect.contains(pos):
                return "idle_bar"
        return None

    def enterEvent(self, event: QtGui.QEnterEvent) -> None:
        super().enterEvent(event)
        if self._state == "idle_bar":
            pos = event.position().toPoint()
            hit = self._hit_test(pos)
            if hit is not None:
                ctrl = hit if hit in ("idle_bar", "hover_polish", "hover_notes") else "idle_bar"
                self.set_hovered(True, ctrl)

    def leaveEvent(self, event: QtCore.QEvent) -> None:
        super().leaveEvent(event)
        if self._state == "idle_bar" and not self._dragging:
            self._hover_leave_timer.start()
        elif self._hovered_control is not None and not self._dragging:
            self._hovered_control = None
            self.unsetCursor()
            self.update()

    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        if event.button() == QtCore.Qt.MouseButton.RightButton:
            pos = event.position().toPoint()
            if self._hit_test(pos) is not None:
                self.context_menu_requested.emit(event.globalPosition().toPoint())
                event.accept()
            return

        if event.button() != QtCore.Qt.MouseButton.LeftButton:
            return
        pos = event.position().toPoint()
        hit = self._hit_test(pos)
        self._pressed_control = hit
        self._dragging = False
        if hit in ("pill", "idle_bar", "hover_polish", "hover_notes", "hover_gap"):
            self._drag_start_global = event.globalPosition().toPoint()
            self._drag_start_anchor = (self._anchor_cx, self._anchor_bottom)
        else:
            self._drag_start_global = None
            self._drag_start_anchor = None
        self.update()
        event.accept()

    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        pos = event.position().toPoint()
        if (
            self._drag_start_global is not None
            and self._drag_start_anchor is not None
            and (event.buttons() & QtCore.Qt.MouseButton.LeftButton)
        ):
            delta = event.globalPosition().toPoint() - self._drag_start_global
            if not self._dragging and (abs(delta.x()) > 4 or abs(delta.y()) > 4):
                self._dragging = True
            if self._dragging:
                self._anchor_cx = self._drag_start_anchor[0] + delta.x()
                self._anchor_bottom = self._drag_start_anchor[1] + delta.y()
                bounds = self._screen_bounds(prefer_anchor=False)
                visible_clamp_w = ACTIVE_PILL_WIDTH + 48
                self._anchor_cx, self._anchor_bottom = clamp_anchor_to_rect(
                    self._anchor_cx,
                    self._anchor_bottom,
                    visible_clamp_w,
                    ACTIVE_PILL_HEIGHT + OUTER_PAD * 2,
                    bounds,
                )
                top_left_x = self._anchor_cx - (self.width() // 2)
                top_left_y = self._anchor_bottom - (self.height() - OUTER_PAD)
                self.move(top_left_x, top_left_y)
                event.accept()
                return

        hovered = self._hit_test(pos)
        if self._state == "idle_bar":
            if hovered is not None:
                self._hover_leave_timer.stop()
                if self._hover_target < 1.0:
                    self._hover_target = 1.0
                if hovered in ("idle_bar", "hover_polish", "hover_notes"):
                    if hovered != self._hovered_control:
                        self._hovered_control = hovered
                        self._last_hover_button = hovered
                        self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
                self._sync_anim_timer()
                self.update()
            else:
                if self._hover_target > 0.0 and not self._hover_leave_timer.isActive():
                    self._hover_leave_timer.start()
            return

        if hovered != self._hovered_control:
            self._hovered_control = hovered
            if hovered in ("cancel", "confirm"):
                self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            elif hovered == "pill":
                self.setCursor(QtCore.Qt.CursorShape.OpenHandCursor)
            else:
                self.unsetCursor()
            self.update()

    def mouseReleaseEvent(self, event: QtGui.QMouseEvent) -> None:
        if event.button() != QtCore.Qt.MouseButton.LeftButton:
            return

        pos = event.position().toPoint()
        released_on = self._hit_test(pos)
        pressed = self._pressed_control
        was_dragging = self._dragging

        self._pressed_control = None
        self._drag_start_global = None
        self._drag_start_anchor = None
        self._dragging = False
        self.update()

        if was_dragging:
            self._persist_anchor()
            event.accept()
            return

        if pressed == "cancel" and released_on == "cancel":
            self.trigger_cancel()
        elif pressed == "confirm" and released_on == "confirm":
            self.trigger_confirm()
        elif pressed == "idle_bar" and released_on == "idle_bar":
            self.trigger_idle_click()
        elif pressed == "hover_polish" and released_on == "hover_polish":
            self.trigger_polish_click()
        elif pressed == "hover_notes" and released_on == "hover_notes":
            self.trigger_notes_click()
        event.accept()

    # ------------------------------------------------------------------
    # Anti-Aliased Translucent Glass, Hover Dock & Waveform Painting
    # ------------------------------------------------------------------

    def paintEvent(self, _event: QtGui.QPaintEvent) -> None:
        if self._state in ("hidden", "quick_ask"):
            return

        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QtGui.QPainter.RenderHint.TextAntialiasing, True)

        if self._state in ("recording", "processing") or self._active_progress > 0.01:
            self._paint_context_badge(painter)
            self._paint_active_pill(painter)
        elif self._state == "idle_bar":
            self._paint_idle_and_hover_dock(painter)

        painter.end()

    def _paint_idle_and_hover_dock(self, painter: QtGui.QPainter) -> None:
        hp = _ease_out_cubic(self._hover_progress)

        # Invisible Win32 hit-pad (alpha=2) ONLY over the interactive region so:
        # 1. Hovering the 8px micro-pill or crossing 3px button gaps never flickers on Windows DWM
        # 2. Everything outside this small rect remains alpha=0 (100% OS click-through!)
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(QtGui.QColor(0, 0, 0, 2))
        if hp > 0.15:
            painter.drawRoundedRect(QtCore.QRectF(self._hover_zone_rect), 16.0, 16.0)
        else:
            painter.drawRoundedRect(QtCore.QRectF(self._idle_hit_rect), 9.0, 9.0)

        # Primary capsule morphs smoothly from 40x8 translucent idle micro-pill -> 50x30 Mic button!
        idle_r = QtCore.QRectF(self._pill_rect)
        mic_r = QtCore.QRectF(self._mic_rect)
        cur_x = _lerp(idle_r.x(), mic_r.x(), hp)
        cur_y = _lerp(idle_r.y(), mic_r.y(), hp)
        cur_w = _lerp(idle_r.width(), mic_r.width(), hp)
        cur_h = _lerp(idle_r.height(), mic_r.height(), hp)
        cur_rect = QtCore.QRectF(cur_x, cur_y, cur_w, cur_h)
        radius = cur_h / 2.0

        mic_hovered = self._hovered_control == "idle_bar" and hp > 0.2
        mic_pressed = self._pressed_control == "idle_bar"

        # Soft ambient drop shadow
        shadow_alpha = int(_lerp(42.0, 95.0, hp))
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(QtGui.QColor(0, 0, 0, shadow_alpha))
        painter.drawRoundedRect(cur_rect.adjusted(-1.0, 0.8, 1.0, 2.2), radius + 1.0, radius + 1.0)

        # Partially translucent smoked glass body (idle ~47% alpha -> hover ~84% alpha)
        base_alpha = int(_lerp(120.0, 224.0 if mic_hovered else 208.0, hp))
        if mic_pressed:
            fill_color = QtGui.QColor(34, 39, 48, 238)
        elif mic_hovered:
            fill_color = QtGui.QColor(22, 26, 33, base_alpha)
        else:
            fill_color = QtGui.QColor(8, 10, 14, base_alpha)

        border_alpha = int(_lerp(108.0, 86.0 if mic_hovered else 48.0, hp))
        painter.setBrush(fill_color)
        painter.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, border_alpha), 1.0))
        painter.drawRoundedRect(cur_rect, radius, radius)

        # Crisp vector Microphone icon fades & scales in as pill expands
        if hp > 0.18:
            icon_alpha = int(max(0.0, min(1.0, (hp - 0.18) / 0.82)) * 255)
            self._paint_mic_icon(painter, cur_rect.center(), icon_alpha, scale=0.82 + 0.18 * hp)

        # Secondary circular action buttons bloom smoothly out to the right of the Mic capsule
        if hp > 0.08:
            self._paint_secondary_hover_button(
                painter,
                target_rect=QtCore.QRectF(self._polish_rect),
                origin_x=mic_r.center().x(),
                progress=max(0.0, min(1.0, (hp - 0.06) / 0.94)),
                hovered=(self._hovered_control == "hover_polish"),
                pressed=(self._pressed_control == "hover_polish"),
                kind="polish",
            )
            self._paint_secondary_hover_button(
                painter,
                target_rect=QtCore.QRectF(self._notes_rect),
                origin_x=mic_r.center().x(),
                progress=max(0.0, min(1.0, (hp - 0.14) / 0.86)),
                hovered=(self._hovered_control == "hover_notes"),
                pressed=(self._pressed_control == "hover_notes"),
                kind="notes",
            )
            self._paint_hover_tooltip(painter, hp)

    def _paint_secondary_hover_button(
        self,
        painter: QtGui.QPainter,
        *,
        target_rect: QtCore.QRectF,
        origin_x: float,
        progress: float,
        hovered: bool,
        pressed: bool,
        kind: str,
    ) -> None:
        if progress <= 0.01:
            return
        eased = _ease_out_cubic(progress)
        cx = _lerp(origin_x, target_rect.center().x(), eased)
        cy = target_rect.center().y()
        size = target_rect.width() * (0.72 + 0.28 * eased)
        rect = QtCore.QRectF(cx - size / 2.0, cy - size / 2.0, size, size)
        radius = size / 2.0

        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(QtGui.QColor(0, 0, 0, int(85 * eased)))
        painter.drawRoundedRect(rect.adjusted(-0.8, 0.8, 0.8, 2.0), radius + 0.8, radius + 0.8)

        if pressed:
            bg = QtGui.QColor(38, 44, 54, int(238 * eased))
        elif hovered:
            bg = QtGui.QColor(24, 28, 36, int(232 * eased))
        else:
            bg = QtGui.QColor(10, 12, 16, int(210 * eased))

        border_a = int((92 if hovered else 46) * eased)
        painter.setBrush(bg)
        painter.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, border_a), 1.0))
        painter.drawEllipse(rect)

        icon_alpha = int(250 * eased)
        if kind == "polish":
            self._paint_polish_target_icon(painter, rect.center(), icon_alpha, scale=0.85 + 0.15 * eased)
        else:
            self._paint_notes_icon(painter, rect.center(), icon_alpha, scale=0.85 + 0.15 * eased)

    def _paint_mic_icon(
        self,
        painter: QtGui.QPainter,
        center: QtCore.QPointF,
        alpha: int,
        scale: float = 1.0,
    ) -> None:
        cx, cy = center.x(), center.y()
        color = QtGui.QColor(255, 255, 255, max(0, min(255, alpha)))
        # Solid rounded mic head
        head_w = 5.4 * scale
        head_h = 8.6 * scale
        head_rect = QtCore.QRectF(cx - head_w / 2.0, cy - 6.6 * scale, head_w, head_h)
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawRoundedRect(head_rect, head_w / 2.0, head_w / 2.0)

        # U-cradle + stem
        pen = QtGui.QPen(color, 1.55 * scale, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        arc_r = 4.9 * scale
        arc_rect = QtCore.QRectF(cx - arc_r, cy - 3.2 * scale, arc_r * 2.0, arc_r * 1.9)
        painter.drawArc(arc_rect, 180 * 16, 180 * 16)
        stem_top = arc_rect.bottom()
        stem_bot = cy + 6.4 * scale
        painter.drawLine(QtCore.QPointF(cx, stem_top), QtCore.QPointF(cx, stem_bot))
        painter.drawLine(QtCore.QPointF(cx - 2.4 * scale, stem_bot), QtCore.QPointF(cx + 2.4 * scale, stem_bot))

    def _paint_polish_target_icon(
        self,
        painter: QtGui.QPainter,
        center: QtCore.QPointF,
        alpha: int,
        scale: float = 1.0,
    ) -> None:
        """Concentric circle action icon matching Screenshot 2's middle circle button."""
        cx, cy = center.x(), center.y()
        color = QtGui.QColor(255, 255, 255, max(0, min(255, alpha)))
        outer_r = 6.2 * scale
        inner_r = 2.8 * scale
        painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        painter.setPen(QtGui.QPen(color, 1.5 * scale))
        painter.drawEllipse(QtCore.QPointF(cx, cy), outer_r, outer_r)
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(QtCore.QPointF(cx, cy), inner_r, inner_r)

    def _paint_notes_icon(
        self,
        painter: QtGui.QPainter,
        center: QtCore.QPointF,
        alpha: int,
        scale: float = 1.0,
    ) -> None:
        """Rounded document/scratchpad icon with folded bottom-right corner & text lines."""
        cx, cy = center.x(), center.y()
        color = QtGui.QColor(255, 255, 255, max(0, min(255, alpha)))
        half = 5.6 * scale
        fold = 3.0 * scale

        pen = QtGui.QPen(
            color,
            1.4 * scale,
            QtCore.Qt.PenStyle.SolidLine,
            QtCore.Qt.PenCapStyle.RoundCap,
            QtCore.Qt.PenJoinStyle.RoundJoin,
        )
        painter.setPen(pen)
        painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)

        sheet = QtGui.QPainterPath()
        x0, y0 = cx - half, cy - half
        x1, y1 = cx + half, cy + half
        r = 1.8 * scale
        sheet.moveTo(x0 + r, y0)
        sheet.lineTo(x1 - r, y0)
        sheet.quadTo(x1, y0, x1, y0 + r)
        sheet.lineTo(x1, y1 - fold)
        sheet.lineTo(x1 - fold, y1)
        sheet.lineTo(x0 + r, y1)
        sheet.quadTo(x0, y1, x0, y1 - r)
        sheet.lineTo(x0, y0 + r)
        sheet.quadTo(x0, y0, x0 + r, y0)
        painter.drawPath(sheet)

        # Fold crease + 2 crisp lines
        painter.drawLine(QtCore.QPointF(x1 - fold, y1), QtCore.QPointF(x1 - fold, y1 - fold))
        painter.drawLine(QtCore.QPointF(x1 - fold, y1 - fold), QtCore.QPointF(x1, y1 - fold))
        painter.drawLine(QtCore.QPointF(x0 + 2.5 * scale, cy - 2.0 * scale), QtCore.QPointF(x1 - 2.5 * scale, cy - 2.0 * scale))
        painter.drawLine(QtCore.QPointF(x0 + 2.5 * scale, cy + 1.2 * scale), QtCore.QPointF(cx + 0.8 * scale, cy + 1.2 * scale))

    def _paint_hover_tooltip(self, painter: QtGui.QPainter, hp: float) -> None:
        if hp < 0.25:
            return
        alpha_ratio = max(0.0, min(1.0, (hp - 0.25) / 0.75))
        ctrl = self._hovered_control or self._last_hover_button
        if ctrl == "hover_polish":
            prefix = "Polish "
            bold_part = self._polish_hotkey_label
        elif ctrl == "hover_notes":
            prefix = "Scratchpad "
            bold_part = "Notes"
        else:
            prefix = "Dictate "
            bold_part = self._hotkey_label

        reg_font = QtGui.QFont("Segoe UI", 9)
        reg_font.setPixelSize(11)
        reg_font.setWeight(QtGui.QFont.Weight.Normal)

        bold_font = QtGui.QFont("Segoe UI", 9)
        bold_font.setPixelSize(11)
        bold_font.setWeight(QtGui.QFont.Weight.Bold)

        reg_m = QtGui.QFontMetrics(reg_font)
        bold_m = QtGui.QFontMetrics(bold_font)
        w_reg = reg_m.horizontalAdvance(prefix)
        w_bold = bold_m.horizontalAdvance(bold_part)
        pad_x = 12
        tip_w = w_reg + w_bold + pad_x * 2
        tip_h = TOOLTIP_HEIGHT

        min_left = 6.0
        max_left = float(self.width() - tip_w - 6)
        tip_left = max(min_left, min(max_left, self._tooltip_center_x - tip_w / 2.0))
        slide_offset = (1.0 - alpha_ratio) * 4.0
        tip_top = float(self._mic_rect.top() - TOOLTIP_GAP - tip_h) + slide_offset
        tip_rect = QtCore.QRectF(tip_left, tip_top, float(tip_w), float(tip_h))
        radius = tip_h / 2.0

        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(QtGui.QColor(0, 0, 0, int(90 * alpha_ratio)))
        painter.drawRoundedRect(tip_rect.adjusted(-1.0, 1.0, 1.0, 2.5), radius + 1.0, radius + 1.0)

        painter.setBrush(QtGui.QColor(8, 10, 14, int(226 * alpha_ratio)))
        painter.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, int(44 * alpha_ratio)), 1.0))
        painter.drawRoundedRect(tip_rect, radius, radius)

        text_y = tip_rect.top()
        painter.setFont(reg_font)
        painter.setPen(QtGui.QColor(229, 231, 235, int(245 * alpha_ratio)))
        painter.drawText(
            QtCore.QRectF(tip_left + pad_x, text_y, float(w_reg + 2), float(tip_h)),
            QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignLeft,
            prefix,
        )

        painter.setFont(bold_font)
        painter.setPen(QtGui.QColor(255, 255, 255, int(255 * alpha_ratio)))
        painter.drawText(
            QtCore.QRectF(tip_left + pad_x + w_reg, text_y, float(w_bold + 4), float(tip_h)),
            QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignLeft,
            bold_part,
        )

    def _paint_context_badge(self, painter: QtGui.QPainter) -> None:
        if not self._context_badge or self._badge_rect.isEmpty():
            return
        ap = _ease_out_cubic(self._active_progress if self._state == "idle_bar" else max(0.35, self._active_progress))
        if ap <= 0.08:
            return

        rect = QtCore.QRectF(self._badge_rect).translated(0.0, (1.0 - ap) * 4.0)
        radius = rect.height() / 2.0

        painter.setBrush(QtGui.QColor(12, 14, 18, int(192 * ap)))
        painter.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, int(38 * ap)), 1.0))
        painter.drawRoundedRect(rect, radius, radius)

        font = QtGui.QFont("Segoe UI", 8)
        font.setPixelSize(10)
        font.setWeight(QtGui.QFont.Weight.Medium)
        painter.setFont(font)

        if "🔒" in self._context_badge:
            c = QtGui.QColor("#5EEAD4")
            c.setAlpha(int(245 * ap))
            painter.setPen(c)
        else:
            painter.setPen(QtGui.QColor(236, 240, 245, int(230 * ap)))

        text_rect = rect.adjusted(9.0, 0.0, -9.0, 0.0)
        elided = QtGui.QFontMetrics(font).elidedText(
            self._context_badge,
            QtCore.Qt.TextElideMode.ElideRight,
            int(text_rect.width()),
        )
        painter.drawText(text_rect, QtCore.Qt.AlignmentFlag.AlignCenter, elided)

    def _paint_active_pill(self, painter: QtGui.QPainter) -> None:
        ap = _ease_out_cubic(self._active_progress if self._state == "idle_bar" else max(0.25, self._active_progress))
        cx = float(self.width()) / 2.0
        bottom_y = float(self.height() - OUTER_PAD)

        cur_w = _lerp(float(IDLE_PILL_WIDTH), float(ACTIVE_PILL_WIDTH), ap)
        cur_h = _lerp(float(IDLE_PILL_HEIGHT), float(ACTIVE_PILL_HEIGHT), ap)
        rect = QtCore.QRectF(cx - cur_w / 2.0, bottom_y - cur_h, cur_w, cur_h)
        radius = cur_h / 2.0

        # Subtle drop shadow
        shadow_rect = rect.adjusted(-1.2, 1.0, 1.2, 2.5)
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(QtGui.QColor(0, 0, 0, int(_lerp(42.0, 92.0, ap))))
        painter.drawRoundedRect(shadow_rect, radius + 1.2, radius + 1.2)

        # Partially translucent sleek dark capsule
        painter.setBrush(QtGui.QColor(10, 12, 16, int(_lerp(120.0, 212.0, ap))))
        painter.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, int(_lerp(108.0, 46.0, ap))), 1.0))
        painter.drawRoundedRect(rect, radius, radius)

        if ap < 0.35:
            return
        content_alpha = max(0.0, min(1.0, (ap - 0.35) / 0.65))

        # Left circular × cancel button
        cancel_r = QtCore.QRectF(self._cancel_rect)
        if self._pressed_control == "cancel":
            cancel_bg = QtGui.QColor(255, 255, 255, int(88 * content_alpha))
        elif self._hovered_control == "cancel":
            cancel_bg = QtGui.QColor(255, 255, 255, int(68 * content_alpha))
        else:
            cancel_bg = QtGui.QColor(255, 255, 255, int(42 * content_alpha))
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(cancel_bg)
        painter.drawEllipse(cancel_r)

        ccx, ccy = cancel_r.center().x(), cancel_r.center().y()
        cross_half = 3.2
        x_pen = QtGui.QPen(
            QtGui.QColor(255, 255, 255, int(245 * content_alpha)),
            1.65,
            QtCore.Qt.PenStyle.SolidLine,
            QtCore.Qt.PenCapStyle.RoundCap,
        )
        painter.setPen(x_pen)
        painter.drawLine(
            QtCore.QPointF(ccx - cross_half, ccy - cross_half),
            QtCore.QPointF(ccx + cross_half, ccy + cross_half),
        )
        painter.drawLine(
            QtCore.QPointF(ccx + cross_half, ccy - cross_half),
            QtCore.QPointF(ccx - cross_half, ccy + cross_half),
        )

        # Center 9-bar white waveform
        wave_left = float(self._cancel_rect.right() + 10)
        wave_right = float(self._confirm_rect.left() - 10)
        wave_width = max(34.0, wave_right - wave_left)
        bar_w = 2.4
        gap = (wave_width - NUM_BARS * bar_w) / max(1, NUM_BARS - 1)
        min_h = 3.6
        max_h = 15.5
        pill_cy = rect.center().y()

        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        for i in range(NUM_BARS):
            level = max(0.0, min(1.0, self._display_levels[i]))
            bar_h = min_h + level * (max_h - min_h)
            x = wave_left + i * (bar_w + gap)
            y = pill_cy - (bar_h / 2.0)

            if self._state == "processing":
                alpha = int((140 + 115 * level) * content_alpha)
                painter.setBrush(QtGui.QColor(255, 255, 255, max(80, min(255, alpha))))
            else:
                painter.setBrush(QtGui.QColor(255, 255, 255, int(248 * content_alpha)))

            painter.drawRoundedRect(QtCore.QRectF(x, y, bar_w, bar_h), bar_w / 2.0, bar_w / 2.0)

        # Right circular ✓ confirm button
        confirm_r = QtCore.QRectF(self._confirm_rect)
        if self._pressed_control == "confirm":
            confirm_bg = QtGui.QColor(209, 213, 219, int(255 * content_alpha))
        elif self._hovered_control == "confirm":
            confirm_bg = QtGui.QColor(234, 236, 239, int(255 * content_alpha))
        else:
            confirm_bg = QtGui.QColor(255, 255, 255, int(255 * content_alpha))
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(confirm_bg)
        painter.drawEllipse(confirm_r)

        kx, ky = confirm_r.center().x(), confirm_r.center().y()
        check_pen = QtGui.QPen(
            QtGui.QColor(17, 18, 20, int(255 * content_alpha)),
            1.85,
            QtCore.Qt.PenStyle.SolidLine,
            QtCore.Qt.PenCapStyle.RoundCap,
            QtCore.Qt.PenJoinStyle.RoundJoin,
        )
        painter.setPen(check_pen)
        path = QtGui.QPainterPath()
        path.moveTo(kx - 3.9, ky + 0.2)
        path.lineTo(kx - 1.1, ky + 3.0)
        path.lineTo(kx + 4.1, ky - 2.8)
        painter.drawPath(path)
