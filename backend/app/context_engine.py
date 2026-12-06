"""Phase 2 Situational Context Engine, Privacy Blocklist, and Safe Clipboard / Auto-Paste."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import asdict, dataclass
import logging
from pathlib import Path
import re
import sys
import time
from typing import Any, Callable, Protocol

from app import database
from app.hotkeys import (
    INPUT_KEYBOARD,
    KEYEVENTF_KEYUP,
    VK_CONTROL,
    VK_LCONTROL,
    VK_LMENU,
    VK_LSHIFT,
    VK_LWIN,
    VK_RCONTROL,
    VK_RMENU,
    VK_RSHIFT,
    VK_RWIN,
    VK_SHIFT,
    VK_START_MENU_MASK,
    XOPROSE_INJECTED_EXTRA_INFO,
)

logger = logging.getLogger(__name__)

# Friendly display names for common Windows executable names
FRIENDLY_APP_NAMES: dict[str, str] = {
    "code.exe": "VS Code",
    "cursor.exe": "Cursor",
    "antigravity.exe": "Antigravity",
    "windsurf.exe": "Windsurf",
    "pycharm64.exe": "PyCharm",
    "idea64.exe": "IntelliJ IDEA",
    "devenv.exe": "Visual Studio",
    "windowsterminal.exe": "Windows Terminal",
    "wt.exe": "Windows Terminal",
    "powershell.exe": "PowerShell",
    "pwsh.exe": "PowerShell",
    "cmd.exe": "Command Prompt",
    "slack.exe": "Slack",
    "teams.exe": "Microsoft Teams",
    "ms-teams.exe": "Microsoft Teams",
    "zoom.exe": "Zoom",
    "whatsapp.exe": "WhatsApp",
    "telegram.exe": "Telegram",
    "signal.exe": "Signal",
    "discord.exe": "Discord",
    "outlook.exe": "Outlook",
    "olk.exe": "Outlook",
    "thunderbird.exe": "Thunderbird",
    "hxoutlook.exe": "Outlook",
    "winword.exe": "Microsoft Word",
    "notion.exe": "Notion",
    "obsidian.exe": "Obsidian",
    "notepad.exe": "Notepad",
    "notepad++.exe": "Notepad++",
    "chrome.exe": "Google Chrome",
    "msedge.exe": "Microsoft Edge",
    "firefox.exe": "Firefox",
    "brave.exe": "Brave",
    "1password.exe": "1Password",
    "bitwarden.exe": "Bitwarden",
    "keepass.exe": "KeePass",
    "keepassxc.exe": "KeePassXC",
}

PROCESS_ALIASES: dict[str, tuple[str, ...]] = {
    "olk": ("outlook",),
    "hxoutlook": ("outlook",),
    "pwsh": ("powershell",),
    "wt": ("windowsterminal", "wt"),
    "vscode": ("code",),
    "whatsapp.root": ("whatsapp",),
}

# Tokens that are too generic to match arbitrary window titles via substring/word boundary alone
TITLE_ONLY_EXCLUDED_TOKENS: frozenset[str] = frozenset({"code", "wt", "mail"})

BUILTIN_CATEGORY_RULES: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "Coding / AI Prompts",
        (
            "code",
            "cursor",
            "antigravity",
            "windsurf",
            "windowsterminal",
            "wt",
            "powershell",
            "pwsh",
            "cmd",
            "pycharm64",
            "idea64",
            "devenv",
            "claude",
            "chatgpt",
        ),
        (
            "visual studio code",
            "vs code",
            "cursor",
            "antigravity",
            "windsurf",
            "chatgpt",
            "claude",
            "gemini",
            "copilot",
            "github",
            "gitlab",
            "powershell",
            "windows terminal",
        ),
    ),
    (
        "Email",
        ("outlook", "olk", "hxoutlook", "thunderbird"),
        ("gmail", "outlook", "thunderbird", "proton mail", "fastmail", "yahoo mail"),
    ),
    (
        "Work messages",
        ("slack", "teams", "ms-teams", "zoom"),
        ("slack", "microsoft teams", "zoom"),
    ),
    (
        "Personal messages",
        ("whatsapp", "telegram", "signal", "discord", "messages"),
        ("whatsapp", "telegram", "signal", "discord"),
    ),
    (
        "Documents",
        ("winword", "notion", "obsidian", "notepad", "notepad++", "wordpad"),
        ("google docs", "notion", "obsidian", "microsoft word", "confluence", "dropbox paper"),
    ),
)

_BROWSER_PROCESSES = frozenset({"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "arc.exe"})


@dataclass(slots=True)
class ActiveWindowInfo:
    """Snapshot of the active Windows foreground window."""

    hwnd: int
    process_name: str
    window_title: str
    app_name: str


@dataclass(slots=True)
class ClipboardSnapshot:
    """Captured clipboard state used for non-destructive snapshot & restore."""

    text: str | None
    is_empty: bool
    had_non_text: bool = False
    sequence_number: int = 0


@dataclass(slots=True)
class ContextEnvelope:
    """Situational context package passed into HybridSTTEngine and CleanupEngine."""

    app_name: str
    process_name: str
    window_title: str
    category: str
    mode_name: str
    selected_text: str
    is_private: bool
    force_local: bool
    capture_ms: float
    hwnd: int = 0

    def badge_label(self) -> str:
        """Compact label suitable for the Phase 3 Floating Pill micro-badge."""
        if self.is_private:
            return "🔒 Local"
        if self.selected_text:
            return "Edit Selection"
        if self.mode_name and self.mode_name != self.app_name:
            return f"{self.app_name} • {self.mode_name}"
        return self.app_name

    def to_dict(self) -> dict[str, Any]:
        """Serialize envelope fields to a JSON-friendly dictionary."""
        return asdict(self)


class ClipboardBackend(Protocol):
    """Protocol for safe clipboard snapshot, write, and restore."""

    def get_sequence_number(self) -> int: ...
    def get_text(self) -> str | None: ...
    def snapshot(self) -> ClipboardSnapshot: ...
    def set_text(self, text: str) -> bool: ...
    def restore(self, snapshot: ClipboardSnapshot) -> bool: ...


class InputSender(Protocol):
    """Protocol for injecting Ctrl+C and Ctrl+V keystrokes."""

    def send_ctrl_c(self) -> None: ...
    def send_ctrl_v(self) -> None: ...


# ---------------------------------------------------------------------------
# Fast Windows Active Window Resolution (<5ms)
# ---------------------------------------------------------------------------

if sys.platform == "win32":
    _PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    _kernel32_ctx = ctypes.WinDLL("kernel32", use_last_error=True)
    _user32_ctx = ctypes.WinDLL("user32", use_last_error=True)

    _kernel32_ctx.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32_ctx.OpenProcess.restype = wintypes.HANDLE

    _kernel32_ctx.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    _kernel32_ctx.QueryFullProcessImageNameW.restype = wintypes.BOOL

    _kernel32_ctx.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32_ctx.CloseHandle.restype = wintypes.BOOL

    _user32_ctx.GetClipboardSequenceNumber.argtypes = []
    _user32_ctx.GetClipboardSequenceNumber.restype = wintypes.DWORD

    _user32_ctx.GetAsyncKeyState.argtypes = [ctypes.c_int]
    _user32_ctx.GetAsyncKeyState.restype = ctypes.c_short

    _user32_ctx.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
    _user32_ctx.MapVirtualKeyW.restype = wintypes.UINT

    _user32_ctx.GetForegroundWindow.argtypes = []
    _user32_ctx.GetForegroundWindow.restype = wintypes.HWND

    _user32_ctx.SetForegroundWindow.argtypes = [wintypes.HWND]
    _user32_ctx.SetForegroundWindow.restype = wintypes.BOOL

    _user32_ctx.IsWindow.argtypes = [wintypes.HWND]
    _user32_ctx.IsWindow.restype = wintypes.BOOL


def _query_process_name_fast(pid: int) -> str:
    """Resolve executable basename from PID in <0.2ms using Win32 QueryFullProcessImageNameW."""
    if pid <= 0:
        return ""

    if sys.platform == "win32":
        handle = _kernel32_ctx.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if handle:
            try:
                buf_len = wintypes.DWORD(512)
                buf = ctypes.create_unicode_buffer(buf_len.value)
                if _kernel32_ctx.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(buf_len)):
                    image_path = buf.value
                    if image_path:
                        return Path(image_path).name
            finally:
                _kernel32_ctx.CloseHandle(handle)

    try:
        import psutil

        return psutil.Process(pid).name()
    except Exception:
        return ""


def _resolve_friendly_app_name(process_name: str, window_title: str) -> str:
    proc_lower = (process_name or "").strip().lower()
    if proc_lower in FRIENDLY_APP_NAMES:
        # For browsers, surface well-known web apps when visible in title
        if proc_lower in _BROWSER_PROCESSES and window_title:
            title_lower = window_title.lower()
            for web_kw, web_name in (
                ("gmail", "Gmail"),
                ("google docs", "Google Docs"),
                ("chatgpt", "ChatGPT"),
                ("claude", "Claude"),
                ("notion", "Notion"),
                ("whatsapp", "WhatsApp Web"),
                ("slack", "Slack"),
            ):
                if web_kw in title_lower:
                    return web_name
        return FRIENDLY_APP_NAMES[proc_lower]

    if proc_lower == "applicationframehost.exe" and window_title:
        # UWP host window: use last title segment or known name
        parts = [p.strip() for p in window_title.split(" - ") if p.strip()]
        return parts[-1] if parts else window_title.strip()

    if process_name:
        stem = Path(process_name).stem
        if stem:
            return stem.replace("_", " ").title() if stem.islower() else stem

    return "Unknown"


def get_active_window_info() -> ActiveWindowInfo:
    """Capture foreground HWND, process name, window title, and friendly app name in <5ms."""
    if sys.platform != "win32":
        return ActiveWindowInfo(hwnd=0, process_name="", window_title="", app_name="Unknown")

    try:
        import win32gui
        import win32process

        hwnd = int(win32gui.GetForegroundWindow() or 0)
        if hwnd == 0:
            return ActiveWindowInfo(hwnd=0, process_name="", window_title="", app_name="Unknown")

        window_title = str(win32gui.GetWindowText(hwnd) or "")
        _tid, pid = win32process.GetWindowThreadProcessId(hwnd)
        process_name = _query_process_name_fast(int(pid))
        app_name = _resolve_friendly_app_name(process_name, window_title)
        return ActiveWindowInfo(
            hwnd=hwnd,
            process_name=process_name,
            window_title=window_title,
            app_name=app_name,
        )
    except Exception as exc:
        logger.debug("get_active_window_info failed: %s", exc)
        return ActiveWindowInfo(hwnd=0, process_name="", window_title="", app_name="Unknown")


# ---------------------------------------------------------------------------
# Privacy Blocklist, Categorization & SQLite Style Mode Resolution
# ---------------------------------------------------------------------------


def is_privacy_blocked(
    process_name: str,
    window_title: str,
    app_name: str = "",
    blocklist: list[str] | None = None,
) -> bool:
    """Return True if process name, app name, or window title matches any Privacy Blocklist keyword."""
    entries = blocklist if blocklist is not None else database.DEFAULT_SETTINGS["privacy_blocklist"]
    proc_lower = (process_name or "").lower()
    stem_lower = Path(proc_lower).stem if proc_lower else ""
    app_lower = (app_name or "").lower()
    title_lower = (window_title or "").lower()

    haystacks = (proc_lower, stem_lower, app_lower, title_lower)
    for raw_kw in entries:
        kw = str(raw_kw or "").strip().lower()
        if not kw:
            continue
        if any(kw in hay for hay in haystacks if hay):
            return True
    return False


def _word_match(token: str, text: str) -> bool:
    if not token or not text:
        return False
    pattern = re.compile(r"(?<![a-z0-9])" + re.escape(token) + r"(?![a-z0-9])", re.IGNORECASE)
    return pattern.search(text) is not None


def _categorize_builtin(process_stem: str, app_name: str, window_title: str) -> str:
    stem_candidates = {process_stem} | set(PROCESS_ALIASES.get(process_stem, ()))
    title_and_app = f"{app_name} {window_title}".lower()

    for category, proc_tokens, title_tokens in BUILTIN_CATEGORY_RULES:
        if any(tok in stem_candidates for tok in proc_tokens):
            return category
        if any(_word_match(tok, title_and_app) for tok in title_tokens):
            return category
    return "Other"


def _load_enabled_modes(db_path: Path | str | None = None) -> list[dict[str, Any]]:
    try:
        with database.get_connection(db_path) as conn:
            rows = conn.execute(
                """
                SELECT name, category, app_match, tone, local_only
                FROM modes
                WHERE enabled = 1
                ORDER BY id ASC
                """
            ).fetchall()
        return [dict(r) for r in rows]
    except Exception as exc:
        logger.debug("Using DEFAULT_MODES fallback (DB unavailable): %s", exc)
        return [dict(m) for m in database.DEFAULT_MODES if m.get("enabled", 1)]


def resolve_category_and_mode(
    *,
    process_name: str,
    window_title: str,
    app_name: str = "",
    db_path: Path | str | None = None,
) -> tuple[str, str, bool]:
    """Resolve (category, mode_name, mode_local_only) from SQLite `modes` + category heuristics."""
    proc_stem = Path((process_name or "").strip().lower()).stem
    stem_candidates = {proc_stem} | set(PROCESS_ALIASES.get(proc_stem, ()))
    title_and_app = f"{app_name} {window_title}".strip()

    modes = _load_enabled_modes(db_path=db_path)
    fallback_mode: dict[str, Any] | None = None
    specific_modes: list[tuple[dict[str, Any], list[str]]] = []

    for mode in modes:
        tokens = [t.strip().lower() for t in str(mode.get("app_match") or "").split(",") if t.strip()]
        if "*" in tokens:
            if fallback_mode is None:
                fallback_mode = mode
            continue
        if tokens:
            specific_modes.append((mode, tokens))

    # Custom/non-default modes take precedence over seeded default modes while preserving id ASC order
    specific_modes.sort(key=lambda item: str(item[0].get("name") or "") in database.DEFAULT_MODE_NAMES)

    # Pass 1: exact process-stem match
    if proc_stem:
        for mode, tokens in specific_modes:
            if any(tok in stem_candidates for tok in tokens):
                return (
                    str(mode["category"]),
                    str(mode["name"]),
                    bool(mode.get("local_only", 0)),
                )

    # Pass 2: word-boundary match in app_name / window_title (e.g., Gmail in Chrome, UWP WhatsApp)
    if title_and_app:
        for mode, tokens in specific_modes:
            for tok in tokens:
                if tok in TITLE_ONLY_EXCLUDED_TOKENS:
                    if tok == "code" and (
                        "visual studio code" in title_and_app.lower()
                        or "vs code" in title_and_app.lower()
                    ):
                        return (
                            str(mode["category"]),
                            str(mode["name"]),
                            bool(mode.get("local_only", 0)),
                        )
                    continue
                if _word_match(tok, title_and_app):
                    return (
                        str(mode["category"]),
                        str(mode["name"]),
                        bool(mode.get("local_only", 0)),
                    )

    # Pass 3: built-in 6-category heuristics (handles Documents apps such as Word/Notepad/Notion)
    inferred_category = _categorize_builtin(proc_stem, app_name, window_title)
    if inferred_category != "Other":
        for mode in modes:
            if str(mode.get("category", "")).lower() == inferred_category.lower():
                return (
                    inferred_category,
                    str(mode["name"]),
                    bool(mode.get("local_only", 0)),
                )
        fallback_name = str(fallback_mode["name"]) if fallback_mode else "Other"
        fallback_local = bool(fallback_mode.get("local_only", 0)) if fallback_mode else False
        return inferred_category, fallback_name, fallback_local

    if fallback_mode is not None:
        return (
            str(fallback_mode["category"]),
            str(fallback_mode["name"]),
            bool(fallback_mode.get("local_only", 0)),
        )
    return "Other", "Other", False


# ---------------------------------------------------------------------------
# Safe Windows Clipboard & SendInput Helpers
# ---------------------------------------------------------------------------


class WindowsClipboardBackend:
    """Retry-safe win32clipboard backend with non-destructive snapshot & restore."""

    def __init__(self, open_retries: int = 5, retry_delay_s: float = 0.01) -> None:
        self.open_retries = open_retries
        self.retry_delay_s = retry_delay_s

    def _open(self) -> bool:
        import win32clipboard

        for attempt in range(self.open_retries):
            try:
                win32clipboard.OpenClipboard()
                return True
            except Exception:
                if attempt + 1 < self.open_retries:
                    time.sleep(self.retry_delay_s)
        return False

    def get_sequence_number(self) -> int:
        if sys.platform != "win32":
            return 0
        return int(_user32_ctx.GetClipboardSequenceNumber())

    def get_text(self) -> str | None:
        if sys.platform != "win32":
            return None
        import win32clipboard
        import win32con

        if not self._open():
            return None
        try:
            if not win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
                return None
            data = win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT)
            return str(data) if data is not None else None
        except Exception as exc:
            logger.debug("Clipboard get_text failed: %s", exc)
            return None
        finally:
            try:
                win32clipboard.CloseClipboard()
            except Exception:
                pass

    def snapshot(self) -> ClipboardSnapshot:
        if sys.platform != "win32":
            return ClipboardSnapshot(text=None, is_empty=True, had_non_text=False, sequence_number=0)
        import win32clipboard
        import win32con

        seq = self.get_sequence_number()
        if not self._open():
            return ClipboardSnapshot(text=None, is_empty=True, had_non_text=False, sequence_number=seq)
        try:
            has_text = bool(win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT))
            if has_text:
                text = win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT)
                return ClipboardSnapshot(
                    text=str(text) if text is not None else "",
                    is_empty=False,
                    had_non_text=False,
                    sequence_number=seq,
                )
            first_fmt = win32clipboard.EnumClipboardFormats(0)
            is_empty = first_fmt == 0
            return ClipboardSnapshot(
                text=None,
                is_empty=is_empty,
                had_non_text=not is_empty,
                sequence_number=seq,
            )
        except Exception as exc:
            logger.debug("Clipboard snapshot failed: %s", exc)
            return ClipboardSnapshot(text=None, is_empty=True, had_non_text=False, sequence_number=seq)
        finally:
            try:
                win32clipboard.CloseClipboard()
            except Exception:
                pass

    def set_text(self, text: str) -> bool:
        if sys.platform != "win32":
            return False
        import win32clipboard
        import win32con

        if not self._open():
            return False
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, text)
            return True
        except Exception as exc:
            logger.debug("Clipboard set_text failed: %s", exc)
            return False
        finally:
            try:
                win32clipboard.CloseClipboard()
            except Exception:
                pass

    def restore(self, snapshot: ClipboardSnapshot) -> bool:
        if sys.platform != "win32":
            return False
        import win32clipboard
        import win32con

        if snapshot.had_non_text and snapshot.text is None:
            # Leave non-text clipboard untouched if sequence did not change, or avoid inventing data
            return self.get_sequence_number() == snapshot.sequence_number

        if not self._open():
            return False
        try:
            win32clipboard.EmptyClipboard()
            if snapshot.text is not None:
                win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, snapshot.text)
            return True
        except Exception as exc:
            logger.debug("Clipboard restore failed: %s", exc)
            return False
        finally:
            try:
                win32clipboard.CloseClipboard()
            except Exception:
                pass


class WindowsInputSender:
    """Injects Ctrl+C / Ctrl+V via SendInput while cleanly masking held Win/Alt/Shift modifiers."""

    _VK_C = 0x43
    _VK_V = 0x56
    _VK_SPACE = 0x20
    _WATCHED_RELEASE_VKS = (
        VK_LWIN,
        VK_RWIN,
        VK_LMENU,
        VK_RMENU,
        VK_SHIFT,
        VK_LSHIFT,
        VK_RSHIFT,
        VK_CONTROL,
        VK_LCONTROL,
        VK_RCONTROL,
        _VK_SPACE,
    )

    def _is_pressed(self, vk: int) -> bool:
        return bool(_user32_ctx.GetAsyncKeyState(vk) & 0x8000)

    def wait_for_keys_released(self, max_wait_ms: int = 450, poll_ms: int = 10) -> None:
        """Wait briefly for physical hotkey modifiers to be released so Ctrl+V never collides."""
        if sys.platform != "win32" or max_wait_ms <= 0:
            return
        deadline = time.perf_counter() + (max_wait_ms / 1000.0)
        while time.perf_counter() < deadline:
            if not any(self._is_pressed(vk) for vk in self._WATCHED_RELEASE_VKS):
                return
            time.sleep(max(0.005, poll_ms / 1000.0))

    def _send_chord_with_ctrl(self, key_vk: int, *, wait_release: bool = False) -> None:
        if sys.platform != "win32":
            return
        from app.hotkeys import INPUT, KEYBDINPUT, _user32

        if wait_release:
            self.wait_for_keys_released()

        events: list[tuple[int, int]] = []

        # Temporarily release held Win/Alt/Shift modifiers (masking Win first so Start Menu won't pop)
        win_held = self._is_pressed(VK_LWIN) or self._is_pressed(VK_RWIN)
        if win_held:
            events.append((VK_START_MENU_MASK, 0))
            events.append((VK_START_MENU_MASK, KEYEVENTF_KEYUP))

        interfering: list[int] = []
        for mod_vk in (VK_LWIN, VK_RWIN, VK_LMENU, VK_RMENU, VK_LSHIFT, VK_RSHIFT):
            if self._is_pressed(mod_vk):
                interfering.append(mod_vk)
                events.append((mod_vk, KEYEVENTF_KEYUP))

        ctrl_already_down = (
            self._is_pressed(VK_CONTROL)
            or self._is_pressed(VK_LCONTROL)
            or self._is_pressed(VK_RCONTROL)
        )
        if not ctrl_already_down:
            events.append((VK_LCONTROL, 0))

        events.append((key_vk, 0))
        events.append((key_vk, KEYEVENTF_KEYUP))

        if not ctrl_already_down:
            events.append((VK_LCONTROL, KEYEVENTF_KEYUP))

        # Restore interfering modifiers only when NOT pasting (e.g., Ctrl+C check)
        if not wait_release:
            for mod_vk in interfering:
                if mod_vk not in (VK_LWIN, VK_RWIN):
                    events.append((mod_vk, 0))

        arr = (INPUT * len(events))()
        for idx, (vk, flags) in enumerate(events):
            scan = int(_user32_ctx.MapVirtualKeyW(vk, 0)) if vk != VK_START_MENU_MASK else 0
            arr[idx].type = INPUT_KEYBOARD
            arr[idx].ki = KEYBDINPUT(
                wVk=vk,
                wScan=scan,
                dwFlags=flags,
                time=0,
                dwExtraInfo=XOPROSE_INJECTED_EXTRA_INFO,
            )

        if wait_release and len(events) >= 4 and not ctrl_already_down:
            # Send modifier-down, key-press, and modifier-up in separate micro-steps (~24ms total)
            # so Electron, VS Code, and Win11 Notepad reliably register Ctrl+V.
            prefix_count = len(events) - 4
            if prefix_count > 0:
                _user32.SendInput(prefix_count, arr, ctypes.sizeof(INPUT))
                time.sleep(0.008)
            ctrl_down = (INPUT * 1)(arr[prefix_count])
            _user32.SendInput(1, ctrl_down, ctypes.sizeof(INPUT))
            time.sleep(0.012)
            key_pair = (INPUT * 2)(arr[prefix_count + 1], arr[prefix_count + 2])
            _user32.SendInput(2, key_pair, ctypes.sizeof(INPUT))
            time.sleep(0.012)
            ctrl_up = (INPUT * 1)(arr[prefix_count + 3])
            sent = int(_user32.SendInput(1, ctrl_up, ctypes.sizeof(INPUT)))
        else:
            sent = int(_user32.SendInput(len(events), arr, ctypes.sizeof(INPUT)))

        if sent == 0:
            logger.warning("SendInput returned 0 (target window may be elevated/UIPI-protected)")

    def send_ctrl_c(self) -> None:
        self._send_chord_with_ctrl(self._VK_C, wait_release=False)

    def send_ctrl_v(self) -> None:
        self._send_chord_with_ctrl(self._VK_V, wait_release=True)


# ---------------------------------------------------------------------------
# Situational Context Engine
# ---------------------------------------------------------------------------


class ContextEngine:
    """Captures active app context, enforces Privacy Blocklist, and handles Select-and-Speak / Auto-Paste."""

    def __init__(
        self,
        *,
        db_path: Path | str | None = None,
        window_provider: Callable[[], ActiveWindowInfo] | None = None,
        clipboard_backend: ClipboardBackend | None = None,
        input_sender: InputSender | None = None,
        copy_wait_ms: int = 80,
        copy_poll_ms: int = 10,
        paste_settle_ms: int = 350,
    ) -> None:
        self.db_path = db_path
        self._window_provider = window_provider or get_active_window_info
        self._clipboard: ClipboardBackend = clipboard_backend or WindowsClipboardBackend()
        self._input_sender: InputSender = input_sender or WindowsInputSender()
        self.copy_wait_ms = max(0, int(copy_wait_ms))
        self.copy_poll_ms = max(1, int(copy_poll_ms))
        self.paste_settle_ms = max(0, int(paste_settle_ms))

    def _get_settings(self) -> dict[str, Any]:
        try:
            return database.get_all_settings(self.db_path)
        except Exception:
            return dict(database.DEFAULT_SETTINGS)

    def capture_selected_text(self) -> str:
        """Safely snapshot clipboard, send Ctrl+C to read highlighted text, and restore clipboard."""
        prior = self._clipboard.snapshot()
        seq_before = prior.sequence_number or self._clipboard.get_sequence_number()

        try:
            self._input_sender.send_ctrl_c()
        except Exception as exc:
            logger.debug("send_ctrl_c failed: %s", exc)
            return ""

        deadline = time.perf_counter() + (self.copy_wait_ms / 1000.0)
        changed = False
        while True:
            if self._clipboard.get_sequence_number() != seq_before:
                changed = True
                break
            if time.perf_counter() >= deadline:
                break
            time.sleep(self.copy_poll_ms / 1000.0)

        if not changed:
            return ""

        try:
            selected = self._clipboard.get_text()
            return str(selected) if selected else ""
        finally:
            self._clipboard.restore(prior)

    def auto_paste(
        self,
        text: str,
        *,
        restore_clipboard: bool | None = None,
        target_hwnd: int = 0,
    ) -> bool:
        """Inject `text` at cursor via clipboard + Ctrl+V, then restore original clipboard if enabled."""
        if not text:
            return False

        if restore_clipboard is None:
            settings = self._get_settings()
            should_restore = bool(settings.get("restore_clipboard", True))
        else:
            should_restore = bool(restore_clipboard)

        prior = self._clipboard.snapshot() if should_restore else None

        if not self._clipboard.set_text(text):
            return False

        # Ensure original target window (e.g., Notepad) still holds keyboard focus before Ctrl+V
        if (
            sys.platform == "win32"
            and target_hwnd > 0
            and isinstance(self._input_sender, WindowsInputSender)
        ):
            try:
                fg = int(_user32_ctx.GetForegroundWindow() or 0)
                if fg != target_hwnd and _user32_ctx.IsWindow(wintypes.HWND(target_hwnd)):
                    fg_tid = int(_user32_ctx.GetWindowThreadProcessId(wintypes.HWND(fg), None) or 0) if fg else 0
                    cur_tid = int(ctypes.windll.kernel32.GetCurrentThreadId())
                    attached = False
                    if fg_tid and fg_tid != cur_tid:
                        attached = bool(_user32_ctx.AttachThreadInput(cur_tid, fg_tid, True))
                    try:
                        _user32_ctx.SetForegroundWindow(wintypes.HWND(target_hwnd))
                    finally:
                        if attached:
                            _user32_ctx.AttachThreadInput(cur_tid, fg_tid, False)
                    time.sleep(0.035)
            except Exception as exc:
                logger.debug("SetForegroundWindow before paste skipped: %s", exc)

        seq_after_write = self._clipboard.get_sequence_number()
        try:
            self._input_sender.send_ctrl_v()
        except Exception as exc:
            logger.debug("send_ctrl_v failed: %s", exc)
            if prior is not None:
                self._clipboard.restore(prior)
            return False

        if prior is not None:
            if self.paste_settle_ms > 0:
                time.sleep(self.paste_settle_ms / 1000.0)
            if self._clipboard.get_sequence_number() == seq_after_write:
                self._clipboard.restore(prior)

        return True

    def capture_context(self, *, include_selection: bool | None = None) -> ContextEnvelope:
        """Capture situational context (<5ms window lookup), enforce Privacy Blocklist, and optionally read selection."""
        t0 = time.perf_counter()
        settings = self._get_settings()

        context_awareness = bool(settings.get("context_awareness", True))
        local_only_mode = bool(settings.get("local_only_mode", False))
        raw_blocklist = settings.get("privacy_blocklist")
        blocklist = (
            list(raw_blocklist)
            if isinstance(raw_blocklist, list)
            else list(database.DEFAULT_SETTINGS["privacy_blocklist"])
        )
        select_enabled = (
            bool(include_selection)
            if include_selection is not None
            else bool(settings.get("select_and_speak", True))
        )

        if not context_awareness:
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
            return ContextEnvelope(
                app_name="Unknown",
                process_name="",
                window_title="",
                category="Other",
                mode_name="Other",
                selected_text="",
                is_private=False,
                force_local=local_only_mode,
                capture_ms=elapsed_ms,
                hwnd=0,
            )

        win = self._window_provider()

        if is_privacy_blocked(win.process_name, win.window_title, win.app_name, blocklist=blocklist):
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
            return ContextEnvelope(
                app_name="Private",
                process_name="",
                window_title="",
                category="Other",
                mode_name="Other",
                selected_text="",
                is_private=True,
                force_local=True,
                capture_ms=elapsed_ms,
                hwnd=win.hwnd,
            )

        category, mode_name, mode_local_only = resolve_category_and_mode(
            process_name=win.process_name,
            window_title=win.window_title,
            app_name=win.app_name,
            db_path=self.db_path,
        )
        capture_ms = round((time.perf_counter() - t0) * 1000.0, 3)

        selected_text = ""
        if select_enabled:
            selected_text = self.capture_selected_text()

        return ContextEnvelope(
            app_name=win.app_name,
            process_name=win.process_name,
            window_title=win.window_title,
            category=category,
            mode_name=mode_name,
            selected_text=selected_text,
            is_private=False,
            force_local=local_only_mode or mode_local_only,
            capture_ms=capture_ms,
            hwnd=win.hwnd,
        )
