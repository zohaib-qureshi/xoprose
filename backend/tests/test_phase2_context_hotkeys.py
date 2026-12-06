"""Phase 2 verification tests: Global Hotkeys (Ctrl+Win), Context Engine, Privacy Blocklist & Safe Clipboard."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from app import cleanup, context_engine, database, hotkeys, stt


# ---------------------------------------------------------------------------
# Fakes for Headless / CI-Safe Verification
# ---------------------------------------------------------------------------


class FakeClipboardBackend:
    """In-memory clipboard simulator implementing ClipboardBackend."""

    def __init__(self, initial_text: str | None = None, *, had_non_text: bool = False) -> None:
        self._text: str | None = initial_text
        self._had_non_text = had_non_text and initial_text is None
        self._seq: int = 100

    @property
    def text(self) -> str | None:
        return self._text

    @property
    def had_non_text(self) -> bool:
        return self._had_non_text

    def get_sequence_number(self) -> int:
        return self._seq

    def get_text(self) -> str | None:
        return self._text

    def snapshot(self) -> context_engine.ClipboardSnapshot:
        return context_engine.ClipboardSnapshot(
            text=self._text,
            is_empty=(self._text is None and not self._had_non_text),
            had_non_text=self._had_non_text,
            sequence_number=self._seq,
        )

    def set_text(self, text: str) -> bool:
        self._text = text
        self._had_non_text = False
        self._seq += 1
        return True

    def restore(self, snapshot: context_engine.ClipboardSnapshot) -> bool:
        if snapshot.had_non_text and snapshot.text is None:
            return self._seq == snapshot.sequence_number
        self._text = snapshot.text
        self._had_non_text = snapshot.had_non_text
        self._seq += 1
        return True


class FakeInputSender:
    """Records Ctrl+C / Ctrl+V calls and optionally simulates copying highlighted text."""

    def __init__(
        self,
        clipboard: FakeClipboardBackend,
        *,
        selection_to_copy: str | None = None,
    ) -> None:
        self.clipboard = clipboard
        self.selection_to_copy = selection_to_copy
        self.ctrl_c_calls = 0
        self.ctrl_v_calls = 0
        self.pasted_texts: list[str] = []

    def send_ctrl_c(self) -> None:
        self.ctrl_c_calls += 1
        if self.selection_to_copy is not None:
            self.clipboard.set_text(self.selection_to_copy)

    def send_ctrl_v(self) -> None:
        self.ctrl_v_calls += 1
        self.pasted_texts.append(self.clipboard.get_text() or "")


# ---------------------------------------------------------------------------
# 1. Hotkey Parsing & State Machine Tests
# ---------------------------------------------------------------------------


def test_parse_hotkey_canonicalization_and_validation() -> None:
    spec1 = hotkeys.parse_hotkey("Ctrl + Win")
    assert spec1.modifiers == frozenset({"ctrl", "win"})
    assert spec1.trigger_vk is None
    assert spec1.canonical == "ctrl+win"

    spec2 = hotkeys.parse_hotkey("WIN + alt + 1")
    assert spec2.modifiers == frozenset({"win", "alt"})
    assert spec2.trigger_vk == ord("1")
    assert spec2.canonical == "win+alt+1"

    spec3 = hotkeys.parse_hotkey("ctrl+shift+space")
    assert spec3.modifiers == frozenset({"ctrl", "shift"})
    assert spec3.trigger_vk == 0x20
    assert spec3.canonical == "ctrl+shift+space"

    spec4 = hotkeys.parse_hotkey("F9")
    assert spec4.modifiers == frozenset()
    assert spec4.trigger_vk == 0x78
    assert spec4.canonical == "f9"

    for bad in ("", "   ", "ctrl+", "ctrl+unknownkey", "a+b"):
        with pytest.raises(ValueError):
            hotkeys.parse_hotkey(bad)


def test_ctrl_win_push_to_talk_both_orders_and_start_menu_mask() -> None:
    sm = hotkeys.HotkeyStateMachine(dictation_hotkey="ctrl+win", hotkey_mode="push_to_talk")

    # Order 1: Ctrl down -> Win down -> auto-repeat Win down -> Win up -> Ctrl up
    d1 = sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LCONTROL, is_key_down=True))
    assert d1.action is None
    assert d1.suppress is False

    d2 = sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LWIN, is_key_down=True))
    assert d2.action == "dictate_start"
    assert d2.mask_start_menu is True
    assert d2.suppress is False  # Never swallow modifier keys so they don't stick
    assert sm.is_dictating is True

    # OS key auto-repeat while holding Ctrl+Win must NOT re-trigger dictate_start
    d_repeat = sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LWIN, is_key_down=True))
    assert d_repeat.action is None

    # Release Win first: stops dictation and ensures Start Menu mask fires on Win release
    d3 = sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LWIN, is_key_down=False))
    assert d3.action == "dictate_stop"
    assert d3.mask_start_menu is True
    assert d3.suppress is False
    assert sm.is_dictating is False

    d4 = sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LCONTROL, is_key_down=False))
    assert d4.action is None

    # Order 2: Win down -> Ctrl down -> Ctrl up -> Win up
    assert sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_RWIN, is_key_down=True)).action is None
    d_start2 = sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_RCONTROL, is_key_down=True))
    assert d_start2.action == "dictate_start"
    assert d_start2.mask_start_menu is True

    d_stop2 = sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_RCONTROL, is_key_down=False))
    assert d_stop2.action == "dictate_stop"
    d_win_up2 = sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_RWIN, is_key_down=False))
    assert d_win_up2.mask_start_menu is True
    assert d_win_up2.action is None


def test_ctrl_win_toggle_mode_and_esc_cancel() -> None:
    sm = hotkeys.HotkeyStateMachine(dictation_hotkey="ctrl+win", hotkey_mode="toggle")

    # 1st press + release starts and stays active
    sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LCONTROL, is_key_down=True))
    d_start = sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LWIN, is_key_down=True))
    assert d_start.action == "dictate_start"
    assert sm.is_dictating is True

    d_win_up = sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LWIN, is_key_down=False))
    assert d_win_up.action is None
    assert d_win_up.mask_start_menu is True
    sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LCONTROL, is_key_down=False))
    assert sm.is_dictating is True

    # 2nd press + release stops
    sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LCONTROL, is_key_down=True))
    d_stop = sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LWIN, is_key_down=True))
    assert d_stop.action == "dictate_stop"
    assert sm.is_dictating is False
    sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LWIN, is_key_down=False))
    sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LCONTROL, is_key_down=False))

    # Esc cancels active dictation cleanly in Push-to-Talk without firing dictate_stop afterwards
    sm.update_bindings(hotkey_mode="push_to_talk")
    sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LCONTROL, is_key_down=True))
    assert sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LWIN, is_key_down=True)).action == "dictate_start"

    d_esc = sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_ESCAPE, is_key_down=True))
    assert d_esc.action == "cancel"
    assert d_esc.suppress is True
    assert sm.is_dictating is False
    assert sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_ESCAPE, is_key_down=False)).suppress is True
    assert sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LWIN, is_key_down=False)).action is None
    sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LCONTROL, is_key_down=False))


def test_transform_hotkeys_sqlite_reload_and_injected_ignore(tmp_path: Path) -> None:
    db_path = tmp_path / "xoprose_hk.db"
    database.init_db(db_path)

    events: list[tuple[str, str | None]] = []
    mask_calls: list[int] = []

    mgr = hotkeys.GlobalHotkeyManager(
        db_path=db_path,
        on_dictate_start=lambda: events.append(("start", None)),
        on_dictate_stop=lambda: events.append(("stop", None)),
        on_transform_trigger=lambda name: events.append(("transform", name)),
        on_cancel=lambda: events.append(("cancel", None)),
        mask_key_sender=lambda: mask_calls.append(1),
    )

    # Injected events (including XoProse's own SendInput) must be ignored
    ignored1 = mgr.process_key_event(
        hotkeys.KeyEvent(vk_code=hotkeys.VK_LCONTROL, is_key_down=True, is_injected=True),
        dispatch_sync=True,
    )
    ignored2 = mgr.process_key_event(
        hotkeys.KeyEvent(
            vk_code=hotkeys.VK_LWIN,
            is_key_down=True,
            extra_info=hotkeys.XOPROSE_INJECTED_EXTRA_INFO,
        ),
        dispatch_sync=True,
    )
    assert ignored1.action is None and ignored2.action is None
    assert events == []

    # Win+Alt+1 -> Polish, Win+Alt+2 -> Prompt Engineer
    mgr.process_key_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LWIN, is_key_down=True), dispatch_sync=True)
    mgr.process_key_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LMENU, is_key_down=True), dispatch_sync=True)

    d_t1 = mgr.process_key_event(hotkeys.KeyEvent(vk_code=ord("1"), is_key_down=True), dispatch_sync=True)
    assert d_t1.action == "transform"
    assert d_t1.transform_name == "Polish"
    assert d_t1.suppress is True
    assert d_t1.mask_start_menu is True
    assert mgr.process_key_event(hotkeys.KeyEvent(vk_code=ord("1"), is_key_down=False), dispatch_sync=True).suppress is True

    d_t2 = mgr.process_key_event(hotkeys.KeyEvent(vk_code=ord("2"), is_key_down=True), dispatch_sync=True)
    assert d_t2.action == "transform"
    assert d_t2.transform_name == "Prompt Engineer"
    assert d_t2.suppress is True
    mgr.process_key_event(hotkeys.KeyEvent(vk_code=ord("2"), is_key_down=False), dispatch_sync=True)
    mgr.process_key_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LMENU, is_key_down=False), dispatch_sync=True)
    mgr.process_key_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LWIN, is_key_down=False), dispatch_sync=True)

    assert events == [("transform", "Polish"), ("transform", "Prompt Engineer")]
    assert len(mask_calls) >= 3  # Trigger down(s) + Win key release

    # Live reload after changing settings to ctrl+shift+space + toggle
    database.set_setting("hotkey", "ctrl+shift+space", db_path=db_path)
    database.set_setting("hotkey_mode", "toggle", db_path=db_path)
    mgr.reload_from_db()

    events.clear()
    mgr.process_key_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LCONTROL, is_key_down=True), dispatch_sync=True)
    mgr.process_key_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LSHIFT, is_key_down=True), dispatch_sync=True)
    d_space = mgr.process_key_event(hotkeys.KeyEvent(vk_code=0x20, is_key_down=True), dispatch_sync=True)
    assert d_space.action == "dictate_start"
    assert d_space.suppress is True
    assert events == [("start", None)]


# ---------------------------------------------------------------------------
# 2. Situational Context Engine, Style Modes & Privacy Blocklist Tests
# ---------------------------------------------------------------------------


def test_app_categorization_and_sqlite_style_mode_matching(tmp_path: Path) -> None:
    db_path = tmp_path / "xoprose_ctx.db"
    database.init_db(db_path)

    cases = [
        ("Code.exe", "context_engine.py - XoProse - Visual Studio Code", "VS Code", "Coding / AI Prompts", "Coding / AI Prompts"),
        ("slack.exe", "Slack | #engineering", "Slack", "Work messages", "Work messages"),
        ("OUTLOOK.EXE", "Inbox - Outlook", "Outlook", "Email", "Email"),
        ("chrome.exe", "Inbox (2) - Gmail - Google Chrome", "Gmail", "Email", "Email"),
        ("WhatsApp.exe", "WhatsApp", "WhatsApp", "Personal messages", "Personal messages"),
        ("ApplicationFrameHost.exe", "WhatsApp", "WhatsApp", "Personal messages", "Personal messages"),
        ("WINWORD.EXE", "Proposal.docx - Word", "Microsoft Word", "Documents", "Other"),
        ("notepad.exe", "notes.txt - Notepad", "Notepad", "Documents", "Other"),
        ("mspaint.exe", "Untitled - Paint", "Mspaint", "Other", "Other"),
    ]

    for proc, title, friendly, expected_cat, expected_mode in cases:
        engine = context_engine.ContextEngine(
            db_path=db_path,
            window_provider=lambda p=proc, t=title, f=friendly: context_engine.ActiveWindowInfo(
                hwnd=1234, process_name=p, window_title=t, app_name=f
            ),
        )
        env = engine.capture_context(include_selection=False)
        assert env.category == expected_cat, f"{proc} / {title}"
        assert env.mode_name == expected_mode, f"{proc} / {title}"
        assert env.is_private is False
        assert env.force_local is False
        assert env.capture_ms < 100.0

    # Custom SQLite mode with local_only=1 should set force_local=True
    with database.get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO modes (name, category, app_match, tone, system_prompt, local_only, enabled)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            ("Private Journal", "Documents", "obsidian", "casual", "Local only journal.", 1, 1),
        )
        conn.commit()

    obs_engine = context_engine.ContextEngine(
        db_path=db_path,
        window_provider=lambda: context_engine.ActiveWindowInfo(
            hwnd=55, process_name="Obsidian.exe", window_title="Daily Note - Obsidian", app_name="Obsidian"
        ),
    )
    obs_env = obs_engine.capture_context(include_selection=False)
    assert obs_env.mode_name == "Private Journal"
    assert obs_env.force_local is True


def test_privacy_blocklist_strips_context_forces_local_and_skips_clipboard(tmp_path: Path) -> None:
    db_path = tmp_path / "xoprose_priv.db"
    database.init_db(db_path)

    clip = FakeClipboardBackend("super-secret-password")
    sender = FakeInputSender(clip, selection_to_copy="copied-secret")

    blocked_windows = [
        ("1Password.exe", "Personal Vault - 1Password", "1Password"),
        ("Bitwarden.exe", "Bitwarden", "Bitwarden"),
        ("KeePassXC.exe", "passwords.kdbx - KeePassXC", "KeePassXC"),
        ("chrome.exe", "Bank Login - Google Chrome (Incognito)", "Google Chrome"),
        ("msedge.exe", "Private Portal - [InPrivate] - Microsoft Edge", "Microsoft Edge"),
    ]

    for proc, title, friendly in blocked_windows:
        engine = context_engine.ContextEngine(
            db_path=db_path,
            window_provider=lambda p=proc, t=title, f=friendly: context_engine.ActiveWindowInfo(
                hwnd=99, process_name=p, window_title=t, app_name=f
            ),
            clipboard_backend=clip,
            input_sender=sender,
        )
        env = engine.capture_context(include_selection=True)
        assert env.is_private is True
        assert env.force_local is True
        assert env.window_title == ""
        assert env.process_name == ""
        assert env.app_name == "Private"
        assert env.selected_text == ""
        assert env.badge_label() == "🔒 Local"

    # Must NEVER fire Ctrl+C inside privacy-blocked windows
    assert sender.ctrl_c_calls == 0
    assert clip.text == "super-secret-password"


def test_context_awareness_disabled_sanitizes_envelope(tmp_path: Path) -> None:
    db_path = tmp_path / "xoprose_nocontext.db"
    database.init_db(db_path)
    database.set_setting("context_awareness", False, db_path=db_path)

    clip = FakeClipboardBackend("keep-me")
    sender = FakeInputSender(clip, selection_to_copy="should-not-copy")
    engine = context_engine.ContextEngine(
        db_path=db_path,
        window_provider=lambda: context_engine.ActiveWindowInfo(
            hwnd=1, process_name="Code.exe", window_title="secret.py", app_name="VS Code"
        ),
        clipboard_backend=clip,
        input_sender=sender,
    )
    env = engine.capture_context()
    assert env.app_name == "Unknown"
    assert env.window_title == ""
    assert env.selected_text == ""
    assert sender.ctrl_c_calls == 0


# ---------------------------------------------------------------------------
# 3. Safe Clipboard Snapshot / Restore & Auto-Paste Tests
# ---------------------------------------------------------------------------


def test_select_and_speak_clipboard_snapshot_and_restore(tmp_path: Path) -> None:
    db_path = tmp_path / "xoprose_sel.db"
    database.init_db(db_path)

    # Case A: Highlighted text present -> captured and original clipboard restored
    clip = FakeClipboardBackend("user-original-clipboard")
    sender = FakeInputSender(clip, selection_to_copy="make this shorter please")
    engine = context_engine.ContextEngine(
        db_path=db_path,
        window_provider=lambda: context_engine.ActiveWindowInfo(
            hwnd=7, process_name="Code.exe", window_title="notes.md - VS Code", app_name="VS Code"
        ),
        clipboard_backend=clip,
        input_sender=sender,
        copy_wait_ms=20,
        copy_poll_ms=2,
        paste_settle_ms=0,
    )
    env = engine.capture_context(include_selection=True)
    assert env.selected_text == "make this shorter please"
    assert env.badge_label() == "Edit Selection"
    assert sender.ctrl_c_calls == 1
    assert clip.text == "user-original-clipboard"

    # Case B: No text highlighted (Ctrl+C does not update clipboard) -> returns "" and keeps non-text clipboard
    nontext_clip = FakeClipboardBackend(None, had_non_text=True)
    noop_sender = FakeInputSender(nontext_clip, selection_to_copy=None)
    engine2 = context_engine.ContextEngine(
        db_path=db_path,
        window_provider=lambda: context_engine.ActiveWindowInfo(
            hwnd=8, process_name="notepad.exe", window_title="Untitled - Notepad", app_name="Notepad"
        ),
        clipboard_backend=nontext_clip,
        input_sender=noop_sender,
        copy_wait_ms=15,
        copy_poll_ms=5,
    )
    env2 = engine2.capture_context(include_selection=True)
    assert env2.selected_text == ""
    assert nontext_clip.had_non_text is True


def test_auto_paste_restores_clipboard_and_respects_toggle(tmp_path: Path) -> None:
    db_path = tmp_path / "xoprose_paste.db"
    database.init_db(db_path)

    clip = FakeClipboardBackend("prior-clipboard-item")
    sender = FakeInputSender(clip)
    engine = context_engine.ContextEngine(
        db_path=db_path,
        clipboard_backend=clip,
        input_sender=sender,
        paste_settle_ms=0,
    )

    # Default restore_clipboard=True: pastes cleaned text and restores prior clipboard
    ok = engine.auto_paste("Hello from XoProse.")
    assert ok is True
    assert sender.ctrl_v_calls == 1
    assert sender.pasted_texts == ["Hello from XoProse."]
    assert clip.text == "prior-clipboard-item"

    # restore_clipboard=False: keeps pasted text on clipboard
    database.set_setting("restore_clipboard", False, db_path=db_path)
    ok2 = engine.auto_paste("Second paste.")
    assert ok2 is True
    assert sender.pasted_texts[-1] == "Second paste."
    assert clip.text == "Second paste."

    # Empty string should be a no-op
    assert engine.auto_paste("") is False


# ---------------------------------------------------------------------------
# 4. End-to-End Phase 1 + Phase 2 Integration Verification
# ---------------------------------------------------------------------------


@dataclass
class _FakeSeg:
    text: str


@dataclass
class _FakeInfo:
    language: str


class _FakeWhisper:
    def __init__(self, text: str) -> None:
        self.text = text

    def transcribe(self, _audio: np.ndarray, **_kwargs: Any) -> tuple[list[_FakeSeg], _FakeInfo]:
        return [_FakeSeg(self.text)], _FakeInfo("en")


def test_context_envelope_integrates_with_stt_and_cleanup(tmp_path: Path) -> None:
    db_path = tmp_path / "xoprose_e2e.db"
    database.init_db(db_path)
    database.set_setting("groq_api_key", "gsk_should_not_be_used_in_private", db_path=db_path)

    # Privacy-blocked window forces local STT & Cleanup even with Groq key configured
    priv_engine = context_engine.ContextEngine(
        db_path=db_path,
        window_provider=lambda: context_engine.ActiveWindowInfo(
            hwnd=10, process_name="1Password.exe", window_title="Vault - 1Password", app_name="1Password"
        ),
    )
    priv_env = priv_engine.capture_context(include_selection=True)
    assert priv_env.force_local is True

    stt_engine = stt.HybridSTTEngine(
        db_path=db_path,
        model_factory=lambda _m: _FakeWhisper("um we should color the center button"),
    )
    stt_res = stt_engine.transcribe(
        np.ones(1600, dtype=np.float32) * 0.2,
        force_local=priv_env.force_local,
    )
    assert stt_res.engine.startswith("local:")

    clean_engine = cleanup.CleanupEngine(db_path=db_path)
    clean_res = clean_engine.process(
        stt_res.raw_text,
        selected_text=priv_env.selected_text or None,
        mode_name=priv_env.mode_name,
        force_local=priv_env.force_local,
    )
    assert clean_res.intent == "dictate"
    assert clean_res.used_llm is False
    assert "colour" in clean_res.cleaned_text
    assert "centre" in clean_res.cleaned_text

    # Select-and-Speak context envelope drives inline edit intent + auto-paste
    clip = FakeClipboardBackend("original-clip")
    sender = FakeInputSender(clip, selection_to_copy="First point. Second point.")
    edit_ctx_engine = context_engine.ContextEngine(
        db_path=db_path,
        window_provider=lambda: context_engine.ActiveWindowInfo(
            hwnd=11, process_name="Code.exe", window_title="README.md - VS Code", app_name="VS Code"
        ),
        clipboard_backend=clip,
        input_sender=sender,
        copy_wait_ms=20,
        copy_poll_ms=2,
        paste_settle_ms=0,
    )
    edit_env = edit_ctx_engine.capture_context(include_selection=True)
    edit_res = clean_engine.process(
        "make this bulleted",
        selected_text=edit_env.selected_text,
        mode_name=edit_env.mode_name,
        force_local=True,
    )
    assert edit_res.intent == "edit"
    assert edit_res.cleaned_text.startswith("- First point.")
    assert edit_ctx_engine.auto_paste(edit_res.cleaned_text) is True
    assert sender.pasted_texts[-1] == edit_res.cleaned_text
    assert clip.text == "original-clip"


def test_hybrid_hold_and_double_tap_hands_free_mode() -> None:
    sm = hotkeys.HotkeyStateMachine(dictation_hotkey="ctrl+win", hotkey_mode="hybrid")

    # 1. Hold-to-Talk (>= 0.32s): starts on press, stops & pastes immediately on release
    sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LCONTROL, is_key_down=True, timestamp=10.0))
    d_start = sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LWIN, is_key_down=True, timestamp=10.02))
    assert d_start.action == "dictate_start"
    assert sm.is_dictating is True

    d_release = sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LWIN, is_key_down=False, timestamp=11.50))
    assert d_release.action == "dictate_stop"
    assert sm.is_dictating is False
    sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LCONTROL, is_key_down=False, timestamp=11.52))

    # 2. Double-Tap (< 0.32s tap + 2nd tap within 0.50s) -> locks hands-free -> single tap stops on release
    sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LCONTROL, is_key_down=True, timestamp=20.00))
    assert (
        sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LWIN, is_key_down=True, timestamp=20.02)).action
        == "dictate_start"
    )
    # Quick release of 1st tap (< 0.32s) arms double-tap window instead of stopping
    d_tap1_up = sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LWIN, is_key_down=False, timestamp=20.12))
    assert d_tap1_up.action is None
    assert sm.is_dictating is True
    sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LCONTROL, is_key_down=False, timestamp=20.14))

    # 2nd tap within 0.50s locks hands-free mode
    sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LCONTROL, is_key_down=True, timestamp=20.28))
    d_tap2_down = sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LWIN, is_key_down=True, timestamp=20.30))
    assert d_tap2_down.action is None
    assert sm.is_hands_free_locked is True
    d_tap2_up = sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LWIN, is_key_down=False, timestamp=20.40))
    assert d_tap2_up.action is None
    sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LCONTROL, is_key_down=False, timestamp=20.42))
    assert sm.is_dictating is True

    # Speak hands-free for 10 seconds, then press ONCE -> stops cleanly on release
    sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LCONTROL, is_key_down=True, timestamp=30.00))
    d_stop_down = sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LWIN, is_key_down=True, timestamp=30.02))
    assert d_stop_down.action is None
    d_stop_up = sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LWIN, is_key_down=False, timestamp=30.12))
    assert d_stop_up.action == "dictate_stop"
    assert sm.is_dictating is False
    sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LCONTROL, is_key_down=False, timestamp=30.14))


def test_alt_space_masks_menu_bar_on_press_and_release() -> None:
    sm = hotkeys.HotkeyStateMachine(dictation_hotkey="alt+space", hotkey_mode="toggle")

    d_alt_down = sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LMENU, is_key_down=True, timestamp=1.0))
    assert d_alt_down.suppress is False

    d_space_down = sm.process_event(hotkeys.KeyEvent(vk_code=0x20, is_key_down=True, timestamp=1.02))
    assert d_space_down.suppress is True
    assert d_space_down.mask_start_menu is True
    assert d_space_down.action == "dictate_start"

    d_space_up = sm.process_event(hotkeys.KeyEvent(vk_code=0x20, is_key_down=False, timestamp=1.06))
    assert d_space_up.suppress is True

    d_alt_up = sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LMENU, is_key_down=False, timestamp=1.10))
    assert d_alt_up.mask_start_menu is True
    assert sm.win_menu_masked is False


def test_uk_layout_altgr_space_works_as_alt_space() -> None:
    sm = hotkeys.HotkeyStateMachine(dictation_hotkey="alt+space", hotkey_mode="push_to_talk")

    # 1) Windows UK AltGr synthetic LCtrl (scanCode 0x21D) + RMENU + Space
    sm.process_event(
        hotkeys.KeyEvent(
            vk_code=hotkeys.VK_LCONTROL,
            is_key_down=True,
            timestamp=10.000,
            scan_code=hotkeys.ALTGR_LCONTROL_SCANCODE,
        )
    )
    sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_RMENU, is_key_down=True, timestamp=10.001))
    d_start = sm.process_event(hotkeys.KeyEvent(vk_code=0x20, is_key_down=True, timestamp=10.050))
    assert d_start.action == "dictate_start"
    assert d_start.suppress is True

    d_stop = sm.process_event(hotkeys.KeyEvent(vk_code=0x20, is_key_down=False, timestamp=10.300))
    assert d_stop.action == "dictate_stop"
    sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_RMENU, is_key_down=False, timestamp=10.320))
    sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LCONTROL, is_key_down=False, timestamp=10.321))

    # 2) Fallback when keyboard driver emits scanCode 0x1D within 25ms before VK_RMENU
    sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LCONTROL, is_key_down=True, timestamp=20.000, scan_code=0x1D))
    sm.process_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_RMENU, is_key_down=True, timestamp=20.002))
    d_start_2 = sm.process_event(hotkeys.KeyEvent(vk_code=0x20, is_key_down=True, timestamp=20.040))
    assert d_start_2.action == "dictate_start"


def test_stale_modifier_is_pruned_so_alt_space_never_gets_stuck() -> None:
    physical_state: dict[int, bool] = {hotkeys.VK_LMENU: True}
    mgr = hotkeys.GlobalHotkeyManager(
        load_from_db=False,
        mask_key_sender=lambda: None,
        async_key_state_fn=lambda vk: physical_state.get(vk, False),
    )
    mgr.update_bindings(dictation_hotkey="alt+space", hotkey_mode="toggle")

    # Simulate a missed key-up for VK_LWIN from an earlier elevated/UAC window
    mgr.state_machine._pressed_vks.add(hotkeys.VK_LWIN)

    mgr.process_key_event(hotkeys.KeyEvent(vk_code=hotkeys.VK_LMENU, is_key_down=True, timestamp=1.0), dispatch_sync=True)
    decision = mgr.process_key_event(hotkeys.KeyEvent(vk_code=0x20, is_key_down=True, timestamp=1.05), dispatch_sync=True)
    assert decision.action == "dictate_start"
    assert hotkeys.VK_LWIN not in mgr.state_machine._pressed_vks
