"""Phase 2 Windows Global Hotkey Hook (WH_KEYBOARD_LL) and Hotkey State Machine."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import logging
import queue
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Literal

from app import database

logger = logging.getLogger(__name__)

# Virtual Key Constants
VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3
VK_CONTROL = 0x11
VK_LWIN = 0x5B
VK_RWIN = 0x5C
VK_LMENU = 0xA4
VK_RMENU = 0xA5
VK_MENU = 0x12
VK_LSHIFT = 0xA0
VK_RSHIFT = 0xA1
VK_SHIFT = 0x10
VK_ESCAPE = 0x1B
VK_START_MENU_MASK = 0xE8  # Unassigned VK used to mask Windows Start Menu activation
ALTGR_LCONTROL_SCANCODE = 0x21D  # Synthetic LCtrl scan code emitted by Windows AltGr (UK/EU layouts)

# Win32 Hook & Message Constants
WH_KEYBOARD_LL = 13
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_QUIT = 0x0012
LLKHF_INJECTED = 0x10
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002

# Marker tagged onto XoProse's own SendInput calls so our hook ignores them
XOPROSE_INJECTED_EXTRA_INFO = 0x584F5052  # "XOPR"

HotkeyMode = Literal["push_to_talk", "toggle", "hybrid"]
ActionType = Literal["dictate_start", "dictate_stop", "transform", "cancel"]

HOLD_THRESHOLD_S = 0.32
DOUBLE_TAP_WINDOW_S = 0.50

_VALID_HOTKEY_MODES: frozenset[str] = frozenset({"push_to_talk", "toggle", "hybrid"})


def _normalize_hotkey_mode(mode: str | None) -> HotkeyMode:
    cleaned = str(mode or "push_to_talk").strip().lower()
    if cleaned == "toggle":
        return "toggle"
    if cleaned == "hybrid":
        return "hybrid"
    return "push_to_talk"

_MODIFIER_ALIASES: dict[str, str] = {
    "ctrl": "ctrl",
    "control": "ctrl",
    "lctrl": "ctrl",
    "rctrl": "ctrl",
    "win": "win",
    "windows": "win",
    "super": "win",
    "meta": "win",
    "cmd": "win",
    "lwin": "win",
    "rwin": "win",
    "alt": "alt",
    "option": "alt",
    "lalt": "alt",
    "ralt": "alt",
    "shift": "shift",
    "lshift": "shift",
    "rshift": "shift",
}

_MODIFIER_ORDER = ("ctrl", "win", "alt", "shift")

_VK_TO_MODIFIER: dict[int, str] = {
    VK_CONTROL: "ctrl",
    VK_LCONTROL: "ctrl",
    VK_RCONTROL: "ctrl",
    VK_LWIN: "win",
    VK_RWIN: "win",
    VK_MENU: "alt",
    VK_LMENU: "alt",
    VK_RMENU: "alt",
    VK_SHIFT: "shift",
    VK_LSHIFT: "shift",
    VK_RSHIFT: "shift",
}

_NAMED_KEYS: dict[str, int] = {
    "space": 0x20,
    "tab": 0x09,
    "enter": 0x0D,
    "return": 0x0D,
    "esc": 0x1B,
    "escape": 0x1B,
    "backspace": 0x08,
    "delete": 0x2E,
    "del": 0x2E,
    "insert": 0x2D,
    "ins": 0x2D,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pgup": 0x21,
    "pagedown": 0x22,
    "pgdn": 0x22,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
    "capslock": 0x14,
    "pause": 0x13,
    "minus": 0xBD,
    "equals": 0xBB,
    "comma": 0xBC,
    "period": 0xBE,
    "slash": 0xBF,
    "semicolon": 0xBA,
    "quote": 0xDE,
    "lbracket": 0xDB,
    "rbracket": 0xDD,
    "backslash": 0xDC,
    "grave": 0xC0,
    "backtick": 0xC0,
}

# Add A-Z, 0-9, and F1-F24
for _ch in range(ord("A"), ord("Z") + 1):
    _NAMED_KEYS[chr(_ch).lower()] = _ch
for _d in range(ord("0"), ord("9") + 1):
    _NAMED_KEYS[chr(_d)] = _d
for _fn in range(1, 25):
    _NAMED_KEYS[f"f{_fn}"] = 0x6F + _fn

_CANONICAL_KEY_NAMES: dict[int, str] = {
    0x20: "space",
    0x09: "tab",
    0x0D: "enter",
    0x1B: "esc",
    0x08: "backspace",
    0x2E: "delete",
    0x2D: "insert",
    0x24: "home",
    0x23: "end",
    0x21: "pageup",
    0x22: "pagedown",
    0x25: "left",
    0x26: "up",
    0x27: "right",
    0x28: "down",
    0x14: "capslock",
    0x13: "pause",
    0xBD: "minus",
    0xBB: "equals",
    0xBC: "comma",
    0xBE: "period",
    0xBF: "slash",
    0xBA: "semicolon",
    0xDE: "quote",
    0xDB: "lbracket",
    0xDD: "rbracket",
    0xDC: "backslash",
    0xC0: "grave",
}
for _ch in range(ord("A"), ord("Z") + 1):
    _CANONICAL_KEY_NAMES[_ch] = chr(_ch).lower()
for _d in range(ord("0"), ord("9") + 1):
    _CANONICAL_KEY_NAMES[_d] = chr(_d)
for _fn in range(1, 25):
    _CANONICAL_KEY_NAMES[0x6F + _fn] = f"f{_fn}"


def vk_to_modifier(vk_code: int) -> str | None:
    """Return canonical modifier name ('ctrl', 'win', 'alt', 'shift') for a VK code, or None."""
    return _VK_TO_MODIFIER.get(vk_code)


def pressed_modifiers(pressed_vks: set[int]) -> frozenset[str]:
    """Compute the active canonical modifier set from currently pressed VK codes."""
    mods: set[str] = set()
    for vk in pressed_vks:
        mod = _VK_TO_MODIFIER.get(vk)
        if mod is not None:
            mods.add(mod)
    return frozenset(mods)


@dataclass(frozen=True, slots=True)
class HotkeySpec:
    """Parsed representation of a desktop hotkey chord."""

    raw: str
    modifiers: frozenset[str]
    trigger_vk: int | None
    canonical: str

    def matches_press(self, active_modifiers: frozenset[str], vk_code: int) -> bool:
        """Return True if a key-down of `vk_code` with `active_modifiers` activates this chord."""
        if self.trigger_vk is None:
            mod = vk_to_modifier(vk_code)
            return mod is not None and mod in self.modifiers and active_modifiers == self.modifiers
        return vk_code == self.trigger_vk and active_modifiers == self.modifiers

    def is_held(self, active_modifiers: frozenset[str], pressed_vks: set[int]) -> bool:
        """Return True while all required modifiers and trigger key remain held."""
        if not self.modifiers.issubset(active_modifiers):
            return False
        if self.trigger_vk is not None and self.trigger_vk not in pressed_vks:
            return False
        return True


def parse_hotkey(spec_str: str) -> HotkeySpec:
    """Parse a hotkey string (e.g. 'ctrl+win', 'win+alt+1', 'ctrl+shift+space') into HotkeySpec."""
    raw = (spec_str or "").strip()
    if not raw:
        raise ValueError("Hotkey specification cannot be empty")

    tokens = [tok.strip().lower() for tok in raw.split("+")]
    if any(not tok for tok in tokens):
        raise ValueError(f"Invalid hotkey specification: {spec_str!r}")

    modifiers: set[str] = set()
    trigger_vk: int | None = None

    for tok in tokens:
        if tok in _MODIFIER_ALIASES:
            modifiers.add(_MODIFIER_ALIASES[tok])
        elif tok in _NAMED_KEYS:
            if trigger_vk is not None:
                raise ValueError(f"Multiple non-modifier keys in hotkey specification: {spec_str!r}")
            trigger_vk = _NAMED_KEYS[tok]
        else:
            raise ValueError(f"Unknown key token {tok!r} in hotkey specification: {spec_str!r}")

    ordered_mods = [m for m in _MODIFIER_ORDER if m in modifiers]
    parts = list(ordered_mods)
    if trigger_vk is not None:
        parts.append(_CANONICAL_KEY_NAMES.get(trigger_vk, f"0x{trigger_vk:02x}"))

    return HotkeySpec(
        raw=raw,
        modifiers=frozenset(modifiers),
        trigger_vk=trigger_vk,
        canonical="+".join(parts),
    )


@dataclass(frozen=True, slots=True)
class KeyEvent:
    """Normalized keyboard event consumed by HotkeyStateMachine."""

    vk_code: int
    is_key_down: bool
    is_injected: bool = False
    extra_info: int = 0
    timestamp: float = 0.0
    scan_code: int = 0
    flags: int = 0


@dataclass(frozen=True, slots=True)
class KeyDecision:
    """Decision returned by HotkeyStateMachine for a single key event."""

    suppress: bool = False
    mask_start_menu: bool = False
    action: ActionType | None = None
    transform_name: str | None = None


class HotkeyStateMachine:
    """Pure-Python state machine for Push-to-Talk, Toggle, Cancel, Transforms, and Win-menu masking."""

    def __init__(
        self,
        *,
        dictation_hotkey: str | HotkeySpec = "ctrl+win",
        hotkey_mode: HotkeyMode = "push_to_talk",
        transform_hotkeys: dict[str, str | HotkeySpec] | None = None,
    ) -> None:
        self._pressed_vks: set[int] = set()
        self._dictation_active = False
        self._dictation_chord_held = False
        self._suppressed_trigger_vks: set[int] = set()
        self._win_menu_masked = False
        self._altgr_synthetic_ctrl = False
        self._lctrl_down_ts = 0.0
        self._press_started_at: float = 0.0
        self._double_tap_deadline: float = 0.0
        self._hands_free_locked: bool = False
        self._stop_on_release: bool = False

        self.dictation_hotkey: HotkeySpec = (
            dictation_hotkey if isinstance(dictation_hotkey, HotkeySpec) else parse_hotkey(dictation_hotkey)
        )
        self.hotkey_mode: HotkeyMode = _normalize_hotkey_mode(hotkey_mode)
        self.transform_hotkeys: dict[str, HotkeySpec] = {}
        self.update_bindings(
            dictation_hotkey=self.dictation_hotkey,
            hotkey_mode=self.hotkey_mode,
            transform_hotkeys=transform_hotkeys or {},
        )

    @property
    def is_dictating(self) -> bool:
        return self._dictation_active

    @property
    def is_hands_free_locked(self) -> bool:
        return self._hands_free_locked

    @property
    def win_menu_masked(self) -> bool:
        return self._win_menu_masked

    def pending_double_tap_remaining(self, now: float | None = None) -> float:
        """Seconds remaining in the hybrid double-tap window, or 0.0 if none is pending."""
        if (
            self.hotkey_mode != "hybrid"
            or not self._dictation_active
            or self._hands_free_locked
            or self._dictation_chord_held
            or self._double_tap_deadline <= 0.0
        ):
            return 0.0
        ts = time.monotonic() if now is None else float(now)
        return max(0.001, self._double_tap_deadline - ts)

    def expire_pending_tap(self, now: float | None = None) -> ActionType | None:
        """Expire an unanswered quick single-tap in hybrid mode and return 'dictate_stop' if due."""
        if (
            self.hotkey_mode != "hybrid"
            or not self._dictation_active
            or self._hands_free_locked
            or self._dictation_chord_held
            or self._double_tap_deadline <= 0.0
        ):
            return None
        ts = time.monotonic() if now is None else float(now)
        if ts < self._double_tap_deadline:
            return None
        self._double_tap_deadline = 0.0
        self._stop_on_release = False
        self._dictation_active = False
        return "dictate_stop"

    def set_dictation_active(self, active: bool) -> None:
        """Synchronize dictation state when started/stopped externally (e.g., HUD or tray)."""
        was_active = self._dictation_active
        self._dictation_active = bool(active)
        if not active:
            self._dictation_chord_held = False
            self._hands_free_locked = False
            self._stop_on_release = False
            self._double_tap_deadline = 0.0
        elif not was_active and not self._dictation_chord_held:
            # Started externally via HUD pill click or tray menu -> lock hands-free so 1 tap stops it
            self._hands_free_locked = True
            self._stop_on_release = False
            self._double_tap_deadline = 0.0

    def reset(self) -> None:
        """Clear all tracked key and chord states."""
        self._pressed_vks.clear()
        self._dictation_active = False
        self._dictation_chord_held = False
        self._suppressed_trigger_vks.clear()
        self._win_menu_masked = False
        self._altgr_synthetic_ctrl = False
        self._lctrl_down_ts = 0.0
        self._press_started_at = 0.0
        self._double_tap_deadline = 0.0
        self._hands_free_locked = False
        self._stop_on_release = False

    def update_bindings(
        self,
        *,
        dictation_hotkey: str | HotkeySpec | None = None,
        hotkey_mode: HotkeyMode | None = None,
        transform_hotkeys: dict[str, str | HotkeySpec] | None = None,
    ) -> None:
        """Update active hotkey bindings and mode cleanly."""
        if dictation_hotkey is not None:
            self.dictation_hotkey = (
                dictation_hotkey
                if isinstance(dictation_hotkey, HotkeySpec)
                else parse_hotkey(dictation_hotkey)
            )
            self._dictation_chord_held = False
        if hotkey_mode is not None:
            self.hotkey_mode = _normalize_hotkey_mode(hotkey_mode)
        if transform_hotkeys is not None:
            parsed: dict[str, HotkeySpec] = {}
            for name, spec in transform_hotkeys.items():
                if not name:
                    continue
                if isinstance(spec, HotkeySpec):
                    parsed[name] = spec
                elif str(spec).strip():
                    parsed[name] = parse_hotkey(str(spec))
            self.transform_hotkeys = parsed

    def prune_stale_modifiers(
        self,
        is_key_pressed: Callable[[int], bool],
        *,
        exclude_vk: int = 0,
    ) -> None:
        """Discard any modifier VKs that Windows reports as no longer physically pressed."""
        for vk in list(self._pressed_vks):
            if vk == exclude_vk or vk not in _VK_TO_MODIFIER:
                continue
            try:
                if not is_key_pressed(vk):
                    self._pressed_vks.discard(vk)
            except Exception:
                continue

    def process_event(self, event: KeyEvent) -> KeyDecision:
        """Process a single keyboard event and return suppression, masking, and action decisions."""
        if event.is_injected or event.extra_info == XOPROSE_INJECTED_EXTRA_INFO:
            return KeyDecision()

        vk = int(event.vk_code)
        if vk == VK_START_MENU_MASK:
            return KeyDecision()

        ts = float(event.timestamp) if event.timestamp > 0.0 else time.monotonic()
        if event.is_key_down:
            return self._handle_key_down(
                vk,
                ts,
                scan_code=int(event.scan_code),
            )
        return self._handle_key_up(vk, ts)

    def _handle_key_down(self, vk: int, ts: float, *, scan_code: int = 0) -> KeyDecision:
        # On UK/EU Windows layouts, AltGr sends a synthetic VK_LCONTROL (scanCode 0x21D)
        # immediately before VK_RMENU. Ignore that synthetic Ctrl so AltGr acts as Alt.
        if vk == VK_LCONTROL:
            if scan_code == ALTGR_LCONTROL_SCANCODE:
                self._altgr_synthetic_ctrl = True
                return KeyDecision()
            self._lctrl_down_ts = ts
        elif vk == VK_RMENU and VK_LCONTROL in self._pressed_vks:
            if (ts - self._lctrl_down_ts) <= 0.025 and VK_RCONTROL not in self._pressed_vks:
                self._pressed_vks.discard(VK_LCONTROL)
                self._altgr_synthetic_ctrl = True

        was_already_pressed = vk in self._pressed_vks
        self._pressed_vks.add(vk)
        active_mods = pressed_modifiers(self._pressed_vks)

        # Cancel active dictation on Esc
        if vk == VK_ESCAPE and self._dictation_active:
            self._dictation_active = False
            self._dictation_chord_held = False
            self._hands_free_locked = False
            self._stop_on_release = False
            self._double_tap_deadline = 0.0
            self._suppressed_trigger_vks.add(vk)
            return KeyDecision(suppress=True, action="cancel")

        # Check Transform hotkeys first (always have a non-modifier trigger key)
        for name, spec in self.transform_hotkeys.items():
            if spec.matches_press(active_mods, vk):
                if was_already_pressed:
                    if spec.trigger_vk is not None:
                        self._suppressed_trigger_vks.add(vk)
                        return KeyDecision(suppress=True)
                    return KeyDecision()

                mask_needed = ("win" in spec.modifiers) or ("alt" in spec.modifiers)
                if mask_needed:
                    self._win_menu_masked = True
                suppress = spec.trigger_vk is not None
                if suppress:
                    self._suppressed_trigger_vks.add(vk)
                return KeyDecision(
                    suppress=suppress,
                    mask_start_menu=mask_needed,
                    action="transform",
                    transform_name=name,
                )

        # Check primary dictation hotkey
        if self.dictation_hotkey.matches_press(active_mods, vk):
            suppress = self.dictation_hotkey.trigger_vk is not None
            if suppress:
                self._suppressed_trigger_vks.add(vk)

            if self._dictation_chord_held:
                return KeyDecision(suppress=suppress)

            self._dictation_chord_held = True
            mask_needed = ("win" in self.dictation_hotkey.modifiers) or (
                "alt" in self.dictation_hotkey.modifiers
            )
            if mask_needed:
                self._win_menu_masked = True

            action: ActionType | None
            if self.hotkey_mode == "toggle":
                self._dictation_active = not self._dictation_active
                action = "dictate_start" if self._dictation_active else "dictate_stop"
            elif self.hotkey_mode == "hybrid":
                if not self._dictation_active:
                    self._dictation_active = True
                    self._hands_free_locked = False
                    self._stop_on_release = False
                    self._double_tap_deadline = 0.0
                    self._press_started_at = ts
                    action = "dictate_start"
                elif (
                    not self._hands_free_locked
                    and self._double_tap_deadline > 0.0
                    and ts <= self._double_tap_deadline
                ):
                    # 2nd tap within double-tap window -> lock hands-free!
                    self._hands_free_locked = True
                    self._double_tap_deadline = 0.0
                    self._stop_on_release = False
                    action = None
                else:
                    # Single tap while hands-free locked -> stop cleanly on key release
                    self._hands_free_locked = False
                    self._double_tap_deadline = 0.0
                    self._stop_on_release = True
                    action = None
            else:
                self._dictation_active = True
                action = "dictate_start"

            return KeyDecision(
                suppress=suppress,
                mask_start_menu=mask_needed,
                action=action,
            )

        return KeyDecision()

    def _handle_key_up(self, vk: int, ts: float) -> KeyDecision:
        if vk == VK_LCONTROL and self._altgr_synthetic_ctrl and VK_LCONTROL not in self._pressed_vks:
            self._altgr_synthetic_ctrl = False
            return KeyDecision()

        self._pressed_vks.discard(vk)
        active_mods = pressed_modifiers(self._pressed_vks)

        suppress = vk in self._suppressed_trigger_vks
        if suppress:
            self._suppressed_trigger_vks.discard(vk)

        # Ensure Start Menu / Alt menu bar stays masked when Win or Alt is released after a chord
        mask_on_release = False
        if self._win_menu_masked and (
            (vk in (VK_LWIN, VK_RWIN) and "win" not in active_mods)
            or (vk in (VK_LMENU, VK_RMENU, VK_MENU) and "alt" not in active_mods)
        ):
            self._win_menu_masked = False
            mask_on_release = True

        action: ActionType | None = None
        if self._dictation_chord_held and not self.dictation_hotkey.is_held(active_mods, self._pressed_vks):
            self._dictation_chord_held = False
            if self.hotkey_mode == "push_to_talk" and self._dictation_active:
                self._dictation_active = False
                action = "dictate_stop"
            elif self.hotkey_mode == "hybrid" and self._dictation_active:
                if self._stop_on_release:
                    self._stop_on_release = False
                    self._dictation_active = False
                    action = "dictate_stop"
                elif not self._hands_free_locked:
                    held_s = max(0.0, ts - self._press_started_at)
                    if held_s >= HOLD_THRESHOLD_S:
                        self._dictation_active = False
                        self._double_tap_deadline = 0.0
                        action = "dictate_stop"
                    else:
                        self._double_tap_deadline = ts + DOUBLE_TAP_WINDOW_S

        return KeyDecision(
            suppress=suppress,
            mask_start_menu=mask_on_release,
            action=action,
        )


# ---------------------------------------------------------------------------
# Windows Low-Level Keyboard Hook & Start Menu Suppression Helper
# ---------------------------------------------------------------------------


if sys.platform == "win32":
    LRESULT = wintypes.LPARAM
    ULONG_PTR = ctypes.c_size_t

    class KBDLLHOOKSTRUCT(ctypes.Structure):
        _fields_ = [
            ("vkCode", wintypes.DWORD),
            ("scanCode", wintypes.DWORD),
            ("flags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", wintypes.DWORD),
            ("wParamL", wintypes.WORD),
            ("wParamH", wintypes.WORD),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [
            ("mi", MOUSEINPUT),
            ("ki", KEYBDINPUT),
            ("hi", HARDWAREINPUT),
        ]

    class INPUT(ctypes.Structure):
        _anonymous_ = ("_union",)
        _fields_ = [
            ("type", wintypes.DWORD),
            ("_union", _INPUT_UNION),
        ]

    HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    _user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
    _user32.SetWindowsHookExW.restype = wintypes.HHOOK

    _user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
    _user32.CallNextHookEx.restype = LRESULT

    _user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
    _user32.UnhookWindowsHookEx.restype = wintypes.BOOL

    _user32.GetMessageW.argtypes = [
        ctypes.POINTER(wintypes.MSG),
        wintypes.HWND,
        wintypes.UINT,
        wintypes.UINT,
    ]
    _user32.GetMessageW.restype = wintypes.BOOL

    _user32.PostThreadMessageW.argtypes = [
        wintypes.DWORD,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    _user32.PostThreadMessageW.restype = wintypes.BOOL

    _user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
    _user32.SendInput.restype = wintypes.UINT

    _kernel32.GetCurrentThreadId.argtypes = []
    _kernel32.GetCurrentThreadId.restype = wintypes.DWORD


def send_start_menu_mask_key() -> None:
    """Inject an unassigned virtual key (0xE8) to suppress Windows Start Menu on Win release."""
    if sys.platform != "win32":
        return
    try:
        inputs = (INPUT * 2)()
        inputs[0].type = INPUT_KEYBOARD
        inputs[0].ki = KEYBDINPUT(
            wVk=VK_START_MENU_MASK,
            wScan=0,
            dwFlags=0,
            time=0,
            dwExtraInfo=XOPROSE_INJECTED_EXTRA_INFO,
        )
        inputs[1].type = INPUT_KEYBOARD
        inputs[1].ki = KEYBDINPUT(
            wVk=VK_START_MENU_MASK,
            wScan=0,
            dwFlags=KEYEVENTF_KEYUP,
            time=0,
            dwExtraInfo=XOPROSE_INJECTED_EXTRA_INFO,
        )
        _user32.SendInput(2, inputs, ctypes.sizeof(INPUT))
    except Exception as exc:
        logger.debug("send_start_menu_mask_key failed: %s", exc)


class GlobalHotkeyManager:
    """Manages Windows WH_KEYBOARD_LL hook thread, live SQLite bindings, and non-blocking callbacks."""

    def __init__(
        self,
        *,
        db_path: Path | str | None = None,
        on_dictate_start: Callable[[], None] | None = None,
        on_dictate_stop: Callable[[], None] | None = None,
        on_transform_trigger: Callable[[str], None] | None = None,
        on_cancel: Callable[[], None] | None = None,
        mask_key_sender: Callable[[], None] | None = None,
        async_key_state_fn: Callable[[int], bool] | None = None,
        load_from_db: bool = True,
    ) -> None:
        self.db_path = db_path
        self.on_dictate_start = on_dictate_start
        self.on_dictate_stop = on_dictate_stop
        self.on_transform_trigger = on_transform_trigger
        self.on_cancel = on_cancel
        self._mask_key_sender = mask_key_sender or send_start_menu_mask_key
        self._explicit_async_key_state = async_key_state_fn is not None
        if async_key_state_fn is not None:
            self._async_key_state_fn: Callable[[int], bool] | None = async_key_state_fn
        elif sys.platform == "win32":
            self._async_key_state_fn = lambda vk: bool(_user32.GetAsyncKeyState(int(vk)) & 0x8000)
        else:
            self._async_key_state_fn = None

        self._lock = threading.Lock()
        self.state_machine = HotkeyStateMachine()

        self._hook_thread: threading.Thread | None = None
        self._dispatch_thread: threading.Thread | None = None
        self._double_tap_timer: threading.Timer | None = None
        self._callback_queue: queue.SimpleQueue[tuple[ActionType, str | None] | None] = queue.SimpleQueue()
        self._ready_event = threading.Event()
        self._hook_thread_id: int | None = None
        self._hook_handle: Any = None
        self._hook_proc: Any = None
        self._start_error: BaseException | None = None
        self._running = False

        if load_from_db:
            self.reload_from_db()

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._running

    @property
    def is_dictating(self) -> bool:
        with self._lock:
            return self.state_machine.is_dictating

    def set_dictation_active(self, active: bool) -> None:
        """Synchronize dictation active state from external controllers (HUD/tray)."""
        with self._lock:
            self.state_machine.set_dictation_active(active)

    def update_bindings(
        self,
        *,
        dictation_hotkey: str | HotkeySpec | None = None,
        hotkey_mode: HotkeyMode | None = None,
        transform_hotkeys: dict[str, str | HotkeySpec] | None = None,
    ) -> None:
        """Live-update hotkey bindings without restarting the hook thread."""
        with self._lock:
            self.state_machine.update_bindings(
                dictation_hotkey=dictation_hotkey,
                hotkey_mode=hotkey_mode,
                transform_hotkeys=transform_hotkeys,
            )

    def reload_from_db(self) -> None:
        """Load dictation hotkey, mode, and enabled Transform hotkeys from SQLite."""
        try:
            settings = database.get_all_settings(self.db_path)
        except Exception as exc:
            logger.debug("Using default hotkey settings (DB unavailable): %s", exc)
            settings = dict(database.DEFAULT_SETTINGS)

        dictation_spec = str(settings.get("hotkey") or "ctrl+win")
        hotkey_mode: HotkeyMode = _normalize_hotkey_mode(settings.get("hotkey_mode"))

        transforms: dict[str, str] = {}
        try:
            with database.get_connection(self.db_path) as conn:
                rows = conn.execute(
                    "SELECT name, hotkey FROM transforms WHERE enabled = 1 AND TRIM(hotkey) != ''"
                ).fetchall()
            for row in rows:
                name = str(row["name"]).strip()
                hk = str(row["hotkey"]).strip()
                if name and hk:
                    try:
                        parse_hotkey(hk)
                        transforms[name] = hk
                    except ValueError as err:
                        logger.warning("Skipping invalid transform hotkey %r (%s): %s", hk, name, err)
        except Exception as exc:
            logger.debug("Could not load transforms from DB: %s", exc)
            for t in database.DEFAULT_TRANSFORMS:
                if t.get("enabled") and t.get("hotkey"):
                    transforms[str(t["name"])] = str(t["hotkey"])

        try:
            parsed_dictation = parse_hotkey(dictation_spec)
        except ValueError as exc:
            logger.warning("Invalid dictation hotkey %r, falling back to ctrl+win: %s", dictation_spec, exc)
            parsed_dictation = parse_hotkey("ctrl+win")

        self.update_bindings(
            dictation_hotkey=parsed_dictation,
            hotkey_mode=hotkey_mode,
            transform_hotkeys=transforms,
        )

    def _dispatch_action(self, action: ActionType, transform_name: str | None) -> None:
        try:
            if action == "dictate_start" and self.on_dictate_start is not None:
                self.on_dictate_start()
            elif action == "dictate_stop" and self.on_dictate_stop is not None:
                self.on_dictate_stop()
            elif action == "transform" and transform_name and self.on_transform_trigger is not None:
                self.on_transform_trigger(transform_name)
            elif action == "cancel" and self.on_cancel is not None:
                self.on_cancel()
        except Exception as exc:
            logger.exception("Error in hotkey callback (%s): %s", action, exc)

    def _dispatcher_loop(self) -> None:
        while True:
            item = self._callback_queue.get()
            if item is None:
                break
            action, transform_name = item
            self._dispatch_action(action, transform_name)

    def _on_double_tap_timeout(self, dispatch_sync: bool = False) -> None:
        with self._lock:
            self._double_tap_timer = None
            expired_action = self.state_machine.expire_pending_tap()
        if expired_action is not None:
            if dispatch_sync:
                self._dispatch_action(expired_action, None)
            else:
                self._callback_queue.put((expired_action, None))

    def process_key_event(self, event: KeyEvent, *, dispatch_sync: bool = False) -> KeyDecision:
        """Process a KeyEvent through the state machine, send Start-Menu mask if needed, and dispatch."""
        now_ts = float(event.timestamp) if event.timestamp > 0.0 else time.monotonic()
        with self._lock:
            if (
                event.is_key_down
                and self._async_key_state_fn is not None
                and (self._explicit_async_key_state or self._hook_handle is not None)
            ):
                self.state_machine.prune_stale_modifiers(
                    self._async_key_state_fn,
                    exclude_vk=int(event.vk_code),
                )
            decision = self.state_machine.process_event(event)
            remaining = self.state_machine.pending_double_tap_remaining(now_ts)
            old_timer = self._double_tap_timer
            self._double_tap_timer = None
            if old_timer is not None:
                old_timer.cancel()
            if remaining > 0.0 and not (event.timestamp > 0.0 and dispatch_sync):
                t = threading.Timer(remaining + 0.01, self._on_double_tap_timeout)
                t.daemon = True
                self._double_tap_timer = t
                t.start()

        if decision.mask_start_menu:
            self._mask_key_sender()

        if decision.action is not None:
            if dispatch_sync:
                self._dispatch_action(decision.action, decision.transform_name)
            else:
                self._callback_queue.put((decision.action, decision.transform_name))

        return decision

    def _run_hook_loop(self) -> None:
        assert sys.platform == "win32"
        self._hook_thread_id = int(_kernel32.GetCurrentThreadId())

        def _low_level_keyboard_proc(n_code: int, w_param: int, l_param: int) -> int:
            if n_code >= 0 and l_param:
                is_down = w_param in (WM_KEYDOWN, WM_SYSKEYDOWN)
                is_up = w_param in (WM_KEYUP, WM_SYSKEYUP)
                if is_down or is_up:
                    kb = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                    event = KeyEvent(
                        vk_code=int(kb.vkCode),
                        is_key_down=is_down,
                        is_injected=bool(kb.flags & LLKHF_INJECTED),
                        extra_info=int(kb.dwExtraInfo),
                        timestamp=time.monotonic(),
                        scan_code=int(kb.scanCode),
                        flags=int(kb.flags),
                    )
                    decision = self.process_key_event(event, dispatch_sync=False)
                    if decision.suppress:
                        return 1
            return int(_user32.CallNextHookEx(self._hook_handle, n_code, w_param, l_param))

        self._hook_proc = HOOKPROC(_low_level_keyboard_proc)
        hook = _user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._hook_proc, None, 0)
        if not hook:
            err = ctypes.get_last_error()
            self._start_error = OSError(err, f"SetWindowsHookExW(WH_KEYBOARD_LL) failed with error {err}")
            self._ready_event.set()
            return

        self._hook_handle = hook
        self._ready_event.set()

        msg = wintypes.MSG()
        try:
            while _user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                pass
        finally:
            if self._hook_handle:
                _user32.UnhookWindowsHookEx(self._hook_handle)
                self._hook_handle = None
            self._hook_proc = None
            self._hook_thread_id = None

    def start(self, timeout_s: float = 3.0) -> None:
        """Start the Windows WH_KEYBOARD_LL hook thread and async callback dispatcher."""
        if sys.platform != "win32":
            raise RuntimeError("GlobalHotkeyManager requires Windows (win32)")

        with self._lock:
            if self._running:
                return
            self._running = True
            self._start_error = None
            self._ready_event.clear()
            self._callback_queue = queue.SimpleQueue()

            self._dispatch_thread = threading.Thread(
                target=self._dispatcher_loop,
                name="xoprose-hotkey-dispatch",
                daemon=True,
            )
            self._dispatch_thread.start()

            self._hook_thread = threading.Thread(
                target=self._run_hook_loop,
                name="xoprose-keyboard-hook",
                daemon=True,
            )
            self._hook_thread.start()

        if not self._ready_event.wait(timeout=timeout_s):
            self.stop()
            raise TimeoutError("Timed out waiting for Windows keyboard hook thread to initialize")

        if self._start_error is not None:
            err = self._start_error
            self.stop()
            raise err

    def stop(self) -> None:
        """Unhook WH_KEYBOARD_LL, stop message loop & dispatcher, and reset key state."""
        with self._lock:
            if not self._running and self._hook_thread is None and self._dispatch_thread is None:
                self.state_machine.reset()
                return
            self._running = False
            tid = self._hook_thread_id
            hook_thread = self._hook_thread
            dispatch_thread = self._dispatch_thread
            dt_timer = self._double_tap_timer
            self._hook_thread = None
            self._dispatch_thread = None
            self._double_tap_timer = None
            if dt_timer is not None:
                dt_timer.cancel()

        if sys.platform == "win32" and tid is not None:
            _user32.PostThreadMessageW(tid, WM_QUIT, 0, 0)

        if hook_thread is not None and hook_thread.is_alive():
            hook_thread.join(timeout=2.0)

        self._callback_queue.put(None)
        if dispatch_thread is not None and dispatch_thread.is_alive():
            dispatch_thread.join(timeout=2.0)

        with self._lock:
            self.state_machine.reset()

    def __enter__(self) -> GlobalHotkeyManager:
        self.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.stop()
