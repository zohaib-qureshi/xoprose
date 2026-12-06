"""Phase 7 acceptance tests for Style Modes, Transforms, Live Preview, and Privacy Rules."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest

from app import database
from app.cleanup import CleanupEngine
from app.context_engine import ActiveWindowInfo, ContextEngine, resolve_category_and_mode
from app.hotkeys import GlobalHotkeyManager
from app.main import app
from app.ws_hub import ws_hub


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Isolated TestClient backed by a fresh temporary SQLite DB and reset WS/app state."""
    db_path = tmp_path / "phase7_xoprose.db"
    monkeypatch.setattr(database, "DEFAULT_DB_PATH", db_path)
    ws_hub.reset()
    app.state.stt_engine = None
    app.state.cleanup_engine = None
    app.state.context_engine = None
    app.state.pairing_session = None

    with TestClient(app) as test_client:
        yield test_client

    ws_hub.reset()
    app.state.stt_engine = None
    app.state.cleanup_engine = None
    app.state.context_engine = None
    app.state.pairing_session = None


def _drain_ws_until(ws: Any, target_type: str, max_events: int = 8) -> dict[str, Any]:
    """Receive WebSocket JSON messages until `target_type` is observed."""
    seen: list[str] = []
    for _ in range(max_events):
        msg = ws.receive_json()
        seen.append(str(msg.get("type")))
        if msg.get("type") == target_type:
            return msg
    raise AssertionError(f"Expected WS event {target_type!r}; saw {seen!r}")


# ---------------------------------------------------------------------------
# 1. Settings & auto_apply_transform Validation, WS Broadcast & Dictation Stop
# ---------------------------------------------------------------------------


def test_settings_auto_apply_transform_validation_ws_and_dictation_stop(client: TestClient) -> None:
    """auto_apply_transform validates against transforms, broadcasts on /ws, and applies on dictation stop."""
    assert database.DEFAULT_SETTINGS.get("auto_apply_transform") == ""

    settings_resp = client.get("/api/settings")
    assert settings_resp.status_code == 200
    assert settings_resp.json()["auto_apply_transform"] == ""

    status_resp = client.get("/api/status")
    assert status_resp.status_code == 200
    assert status_resp.json()["auto_apply_transform"] == ""

    # Reject explicit null and unknown transform names
    assert client.patch("/api/settings", json={"auto_apply_transform": None}).status_code == 422
    assert client.patch("/api/settings", json={"auto_apply_transform": "NonExistentTransform"}).status_code == 422

    # Reject disabled transform
    transforms = client.get("/api/transforms").json()["items"]
    prompt_eng = next(t for t in transforms if t["name"] == "Prompt Engineer")
    assert client.patch(f"/api/transforms/{prompt_eng['id']}", json={"enabled": False}).status_code == 200
    assert client.patch("/api/settings", json={"auto_apply_transform": "Prompt Engineer"}).status_code == 422
    assert client.patch(f"/api/transforms/{prompt_eng['id']}", json={"enabled": True}).status_code == 200

    # Valid case-insensitive transform canonicalizes & broadcasts over /ws
    with client.websocket_connect("/ws") as ws:
        snapshot = ws.receive_json()
        assert snapshot["type"] == "status_snapshot"
        assert snapshot["payload"]["auto_apply_transform"] == ""

        patch_resp = client.patch("/api/settings", json={"auto_apply_transform": "polish"})
        assert patch_resp.status_code == 200
        patch_data = patch_resp.json()
        assert patch_data["updated_keys"] == ["auto_apply_transform"]
        assert patch_data["settings"]["auto_apply_transform"] == "Polish"

        ev_settings = _drain_ws_until(ws, "settings_updated")
        assert ev_settings["payload"]["settings"]["auto_apply_transform"] == "Polish"

        ev_status = _drain_ws_until(ws, "daemon_status")
        assert ev_status["payload"]["auto_apply_transform"] == "Polish"

    # Subsequent dictation/stop without explicit transform_name auto-applies Polish
    stop_resp = client.post(
        "/api/dictation/stop",
        json={
            "raw_text": "um we should organize the color theme soon",
            "app_name": "Notepad",
            "category": "Other",
        },
    )
    assert stop_resp.status_code == 200
    entry = stop_resp.json()["entry"]
    assert entry["transform_used"] == "Polish"
    assert entry["cleaned_text"] == "We should organise the colour theme soon."

    # Whitespace clears auto_apply_transform back to ""
    clear_resp = client.patch("/api/settings", json={"auto_apply_transform": "   "})
    assert clear_resp.status_code == 200
    assert clear_resp.json()["settings"]["auto_apply_transform"] == ""


def test_auto_apply_transform_referential_sync_and_retransform_reset(client: TestClient) -> None:
    """Disabling/deleting clears auto_apply_transform; retransform reset stays Standard Cleanup."""
    created = client.post(
        "/api/transforms",
        json={
            "name": "Brief Summary",
            "hotkey": "win+alt+7",
            "description": "Concise bullet summary.",
            "system_prompt": "Summarise concisely in British English.",
        },
    )
    assert created.status_code == 201
    tid = created.json()["id"]

    # Reference custom transform case-insensitively
    p1 = client.patch("/api/settings", json={"auto_apply_transform": "brief summary"})
    assert p1.status_code == 200
    assert p1.json()["settings"]["auto_apply_transform"] == "Brief Summary"

    # Renaming referenced custom transform updates auto_apply_transform
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "status_snapshot"
        rename_resp = client.patch(f"/api/transforms/{tid}", json={"name": "Concise Summary"})
        assert rename_resp.status_code == 200
        assert client.get("/api/settings").json()["auto_apply_transform"] == "Concise Summary"

        ev_settings = _drain_ws_until(ws, "settings_updated")
        assert ev_settings["payload"]["settings"]["auto_apply_transform"] == "Concise Summary"

    # Disabling referenced transform clears auto_apply_transform
    disable_resp = client.patch(f"/api/transforms/{tid}", json={"enabled": False})
    assert disable_resp.status_code == 200
    assert client.get("/api/settings").json()["auto_apply_transform"] == ""
    assert client.get("/api/status").json()["auto_apply_transform"] == ""

    # Re-enable, re-link, then delete -> auto_apply_transform clears to ""
    assert client.patch(f"/api/transforms/{tid}", json={"enabled": True}).status_code == 200
    assert client.patch("/api/settings", json={"auto_apply_transform": "Concise Summary"}).status_code == 200
    assert client.delete(f"/api/transforms/{tid}").status_code == 200
    assert client.get("/api/settings").json()["auto_apply_transform"] == ""

    # Enable auto_apply_transform="Polish", create history entry, then verify retransform reset
    assert client.patch("/api/settings", json={"auto_apply_transform": "Polish"}).status_code == 200
    stop_resp = client.post(
        "/api/dictation/stop",
        json={"raw_text": "um please organize the color guide", "app_name": "VS Code"},
    )
    assert stop_resp.status_code == 200
    entry_id = stop_resp.json()["entry"]["id"]
    assert stop_resp.json()["entry"]["transform_used"] == "Polish"

    # Reset with empty string must run Standard Cleanup (NOT auto-apply Polish)
    reset_empty = client.post(
        f"/api/history/{entry_id}/retransform",
        json={"transform_name": "", "persist": True},
    )
    assert reset_empty.status_code == 200
    assert reset_empty.json()["entry"]["transform_used"] == ""
    assert "organise" in reset_empty.json()["entry"]["cleaned_text"]

    # Re-apply Polish, then omit transform_name / pass null -> still resets to Standard Cleanup
    assert (
        client.post(f"/api/history/{entry_id}/retransform", json={"transform_name": "Polish", "persist": True})
        .json()["entry"]["transform_used"]
        == "Polish"
    )
    reset_omitted = client.post(f"/api/history/{entry_id}/retransform", json={"persist": True})
    assert reset_omitted.status_code == 200
    assert reset_omitted.json()["entry"]["transform_used"] == ""

    assert (
        client.post(f"/api/history/{entry_id}/retransform", json={"transform_name": "Polish", "persist": True})
        .json()["entry"]["transform_used"]
        == "Polish"
    )
    reset_null = client.post(
        f"/api/history/{entry_id}/retransform",
        json={"transform_name": None, "persist": True},
    )
    assert reset_null.status_code == 200
    assert reset_null.json()["entry"]["transform_used"] == ""


# ---------------------------------------------------------------------------
# 2. Style Modes CRUD, Default Protection & Custom Precedence
# ---------------------------------------------------------------------------


def test_style_modes_crud_filtering_tone_presets_and_uniqueness(client: TestClient) -> None:
    """Create, filter, update, and delete custom modes across categories and tones."""
    initial = client.get("/api/modes").json()
    assert initial["total"] == 5

    categories_and_tones = [
        ("Personal Mode", "Personal messages", "very_casual", " whatsapp , signal , "),
        ("Work Mode", "Work messages", "casual", " slack , teams "),
        ("Email Mode", "Email", "formal", " outlook , gmail "),
        ("Coding Mode", "Coding / AI Prompts", "technical", " cursor , code "),
        ("Other Mode", "Other", "casual", " notion "),
        ("Auto Cleanup Rule", "Auto cleanup", "", " obsidian "),
    ]

    created_ids: list[int] = []
    for idx, (name, category, tone, app_match) in enumerate(categories_and_tones):
        resp = client.post(
            "/api/modes",
            json={
                "name": name,
                "category": category,
                "tone": tone,
                "app_match": app_match,
                "system_prompt": f"Prompt for {name}",
                "local_only": idx % 2 == 0,
                "enabled": True,
            },
        )
        assert resp.status_code == 201, resp.text
        item = resp.json()
        created_ids.append(item["id"])
        assert item["name"] == name
        assert item["category"] == category
        expected_tone = tone if tone else "casual"
        assert item["tone"] == expected_tone
        assert item["app_match"] == ",".join(t.strip() for t in app_match.split(",") if t.strip())

    # Blank name or category -> 422
    assert client.post("/api/modes", json={"name": "   ", "category": "Email"}).status_code == 422
    assert client.post("/api/modes", json={"name": "Valid", "category": "   "}).status_code == 422

    # Case-insensitive name uniqueness on POST and PATCH -> 409
    assert (
        client.post("/api/modes", json={"name": "personal mode", "category": "Personal messages"}).status_code
        == 409
    )
    assert (
        client.post("/api/modes", json={"name": "PERSONAL MESSAGES", "category": "Personal messages"}).status_code
        == 409
    )
    assert client.patch(f"/api/modes/{created_ids[1]}", json={"name": "EMAIL MODE"}).status_code == 409

    # Filtering by category and enabled
    auto_filtered = client.get("/api/modes", params={"category": "auto cleanup"}).json()
    assert auto_filtered["total"] == 1
    assert auto_filtered["items"][0]["name"] == "Auto Cleanup Rule"

    assert client.patch(f"/api/modes/{created_ids[0]}", json={"enabled": False}).status_code == 200
    disabled_list = client.get("/api/modes", params={"enabled": False}).json()
    assert disabled_list["total"] == 1
    assert disabled_list["items"][0]["id"] == created_ids[0]

    # Update & WS broadcast
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "status_snapshot"
        upd = client.patch(
            f"/api/modes/{created_ids[0]}",
            json={
                "app_match": " telegram , discord , ",
                "tone": "formal",
                "system_prompt": "Updated prompt",
                "local_only": False,
                "enabled": True,
            },
        )
        assert upd.status_code == 200
        u_data = upd.json()
        assert u_data["app_match"] == "telegram,discord"
        assert u_data["tone"] == "formal"
        assert u_data["local_only"] is False
        assert u_data["enabled"] is True

        ev = _drain_ws_until(ws, "data_changed")
        assert ev["payload"] == {"entity": "modes", "action": "updated", "id": created_ids[0]}

    # Delete custom modes
    for mid in created_ids:
        assert client.delete(f"/api/modes/{mid}").status_code == 200
    assert client.get("/api/modes").json()["total"] == 5


def test_default_style_modes_protection(client: TestClient) -> None:
    """Default 5 seeded modes reject delete, rename, and category change (409) while allowing edits."""
    modes = client.get("/api/modes").json()["items"]
    assert len(modes) == 5

    for mode in modes:
        mid = mode["id"]
        # Delete forbidden
        del_resp = client.delete(f"/api/modes/{mid}")
        assert del_resp.status_code == 409

        # Rename forbidden
        ren_resp = client.patch(f"/api/modes/{mid}", json={"name": f"{mode['name']} Custom"})
        assert ren_resp.status_code == 409

        # Category change forbidden
        alt_cat = "Other" if mode["category"] != "Other" else "Email"
        cat_resp = client.patch(f"/api/modes/{mid}", json={"category": alt_cat})
        assert cat_resp.status_code == 409

    # Editing app_match, tone, system_prompt, local_only, enabled on a default mode succeeds and persists
    work_mode = next(m for m in modes if m["name"] == "Work messages")
    patch_resp = client.patch(
        f"/api/modes/{work_mode['id']}",
        json={
            "app_match": "slack,teams,linear",
            "tone": "formal",
            "system_prompt": "Formal workplace British English.",
            "local_only": True,
            "enabled": False,
        },
    )
    assert patch_resp.status_code == 200
    patched = patch_resp.json()
    assert patched["name"] == "Work messages"
    assert patched["category"] == "Work messages"
    assert patched["app_match"] == "slack,teams,linear"
    assert patched["tone"] == "formal"
    assert patched["system_prompt"] == "Formal workplace British English."
    assert patched["local_only"] is True
    assert patched["enabled"] is False

    # Re-verify persistence from fresh GET
    reloaded = next(m for m in client.get("/api/modes").json()["items"] if m["id"] == work_mode["id"])
    assert reloaded == patched


def test_custom_mode_precedence_and_tone_in_llm_cleanup(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Custom app-matching modes override seeded defaults, and mode.tone is passed to _call_llm."""
    # Create custom modes matching apps already present in seeded defaults ('slack' and 'code')
    c1 = client.post(
        "/api/modes",
        json={
            "name": "Slack Strict Local",
            "category": "Work messages",
            "app_match": "slack",
            "tone": "formal",
            "system_prompt": "Write crisp formal Slack updates.",
            "local_only": True,
            "enabled": True,
        },
    )
    assert c1.status_code == 201

    c2 = client.post(
        "/api/modes",
        json={
            "name": "VS Code Executive",
            "category": "Coding / AI Prompts",
            "app_match": "code",
            "tone": "technical",
            "system_prompt": "Keep identifiers exact and concise.",
            "local_only": False,
            "enabled": True,
        },
    )
    assert c2.status_code == 201

    cat1, mode1, local1 = resolve_category_and_mode(
        process_name="slack.exe",
        window_title="Slack | #engineering",
        app_name="Slack",
        db_path=database.DEFAULT_DB_PATH,
    )
    assert (cat1, mode1, local1) == ("Work messages", "Slack Strict Local", True)

    cat2, mode2, local2 = resolve_category_and_mode(
        process_name="Code.exe",
        window_title="routes.py - Visual Studio Code",
        app_name="VS Code",
        db_path=database.DEFAULT_DB_PATH,
    )
    assert (cat2, mode2, local2) == ("Coding / AI Prompts", "VS Code Executive", False)

    # Verify CleanupEngine includes Target tone in LLM system prompt
    client.patch(
        "/api/settings",
        json={
            "local_only_mode": False,
            "llm_cleanup_enabled": True,
            "groq_api_key": "gsk_test_key",
        },
    )

    c3 = client.post(
        "/api/modes",
        json={
            "name": "Client Brief",
            "category": "Email",
            "app_match": "fastmail",
            "tone": "formal",
            "system_prompt": "Draft a polite client note in British English.",
            "local_only": False,
            "enabled": True,
        },
    )
    assert c3.status_code == 201

    captured_prompts: list[tuple[str, str]] = []
    engine = CleanupEngine(db_path=database.DEFAULT_DB_PATH)

    def _fake_llm(system_prompt: str, user_prompt: str, _settings: dict[str, Any]) -> str:
        captured_prompts.append((system_prompt, user_prompt))
        return "Dear client, please find the finalised schedule attached."

    monkeypatch.setattr(engine, "_call_llm", _fake_llm)
    res = engine.process(
        "um send the finalized schedule",
        mode_name="Client Brief",
        force_local=False,
    )
    assert res.used_llm is True
    assert len(captured_prompts) == 1
    sys_prompt, _user_prompt = captured_prompts[0]
    assert "Draft a polite client note in British English." in sys_prompt
    assert "Target tone: formal" in sys_prompt


# ---------------------------------------------------------------------------
# 3. Transforms CRUD, Hotkey Validation, Built-in Protection & Live Reload
# ---------------------------------------------------------------------------


def test_transforms_crud_hotkey_validation_builtin_protection_and_live_reload(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Transforms enforce built-in protection, hotkey canonicalization/conflicts, and live reload."""
    transforms = client.get("/api/transforms").json()["items"]
    assert len(transforms) == 2
    polish = next(t for t in transforms if t["name"] == "Polish")
    assert polish["is_default"] is True

    # Built-in protection: delete, rename, and is_default=False all return 409
    assert client.delete(f"/api/transforms/{polish['id']}").status_code == 409
    assert client.patch(f"/api/transforms/{polish['id']}", json={"name": "Super Polish"}).status_code == 409
    assert client.patch(f"/api/transforms/{polish['id']}", json={"is_default": False}).status_code == 409

    # Built-in allows updating hotkey, description, system_prompt, enabled
    upd_builtin = client.patch(
        f"/api/transforms/{polish['id']}",
        json={
            "description": "Updated Polish description.",
            "hotkey": "Win + Alt + 8",
            "system_prompt": "Updated Polish prompt preserving British English.",
        },
    )
    assert upd_builtin.status_code == 200
    assert upd_builtin.json()["description"] == "Updated Polish description."
    assert upd_builtin.json()["hotkey"] == "win+alt+8"
    assert upd_builtin.json()["system_prompt"] == "Updated Polish prompt preserving British English."
    # Restore Polish hotkey to win+alt+1 so duplicate hotkey check against win+alt+1 below tests built-in conflict
    assert client.patch(f"/api/transforms/{polish['id']}", json={"hotkey": "win+alt+1"}).status_code == 200

    # Blank name / system_prompt -> 422
    assert client.post("/api/transforms", json={"name": "  ", "system_prompt": "Hi"}).status_code == 422
    assert client.post("/api/transforms", json={"name": "Valid", "system_prompt": "  "}).status_code == 422

    # Case-insensitive name uniqueness -> 409
    assert (
        client.post(
            "/api/transforms",
            json={"name": "polish", "system_prompt": "Duplicate built-in name"},
        ).status_code
        == 409
    )

    # Hotkey validation: invalid -> 422, duplicate -> 409
    assert (
        client.post(
            "/api/transforms",
            json={"name": "Bad Key", "hotkey": "ctrl+notarealkey", "system_prompt": "Clean up."},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/transforms",
            json={"name": "Dup Key", "hotkey": "Win + Alt + 1", "system_prompt": "Clean up."},
        ).status_code
        == 409
    )

    # Attach coordinator with real GlobalHotkeyManager + reload spy
    hotkey_mgr = GlobalHotkeyManager(db_path=database.DEFAULT_DB_PATH, load_from_db=True)
    reload_calls: list[int] = []
    orig_reload = hotkey_mgr.reload_from_db

    def _spy_reload() -> None:
        reload_calls.append(1)
        orig_reload()

    monkeypatch.setattr(hotkey_mgr, "reload_from_db", _spy_reload)

    class HotkeyCoordinator:
        pipeline_state = "idle"

        def __init__(self, hm: GlobalHotkeyManager) -> None:
            self.hotkey_manager = hm

        def start_dictation(self, pending_transform: str | None = None) -> bool:
            return True

        def stop_dictation(self) -> bool:
            return True

        def cancel_dictation(self) -> None:
            return None

    ws_hub.attach_coordinator(HotkeyCoordinator(hotkey_mgr))

    # POST forces is_default=False even if client sends is_default=True, and canonicalizes hotkey
    created = client.post(
        "/api/transforms",
        json={
            "name": "Bullet Summary",
            "hotkey": "Win + Alt + 3",
            "description": "Turn dictation into bullets.",
            "system_prompt": "Convert into concise bullet points.",
            "is_default": True,
            "enabled": True,
        },
    )
    assert created.status_code == 201
    c_item = created.json()
    assert c_item["is_default"] is False
    assert c_item["hotkey"] == "win+alt+3"
    assert len(reload_calls) == 1
    assert "Bullet Summary" in hotkey_mgr.state_machine.transform_hotkeys
    assert hotkey_mgr.state_machine.transform_hotkeys["Bullet Summary"].canonical == "win+alt+3"

    # Second custom transform with empty hotkey is allowed (multiple empty hotkeys never conflict)
    no_hk_1 = client.post(
        "/api/transforms",
        json={"name": "Email Tightener", "hotkey": "", "system_prompt": "Tighten email."},
    )
    no_hk_2 = client.post(
        "/api/transforms",
        json={"name": "Meeting Notes", "hotkey": "   ", "system_prompt": "Format meeting notes."},
    )
    assert no_hk_1.status_code == 201
    assert no_hk_2.status_code == 201

    # PATCH hotkey canonicalizes & triggers live reload
    patched = client.patch(
        f"/api/transforms/{c_item['id']}",
        json={"hotkey": "Ctrl + Shift + 9"},
    )
    assert patched.status_code == 200
    assert patched.json()["hotkey"] == "ctrl+shift+9"
    assert hotkey_mgr.state_machine.transform_hotkeys["Bullet Summary"].canonical == "ctrl+shift+9"

    # PATCH duplicate hotkey against existing transform -> 409
    assert (
        client.patch(
            f"/api/transforms/{no_hk_1.json()['id']}",
            json={"hotkey": "ctrl+shift+9"},
        ).status_code
        == 409
    )

    # PATCH /api/settings hotkey & hotkey_mode triggers live reload
    prev_reloads = len(reload_calls)
    s_patch = client.patch(
        "/api/settings",
        json={"hotkey": "Ctrl + Shift + Space", "hotkey_mode": "toggle"},
    )
    assert s_patch.status_code == 200
    assert len(reload_calls) == prev_reloads + 1
    assert hotkey_mgr.state_machine.dictation_hotkey.canonical == "ctrl+shift+space"
    assert hotkey_mgr.state_machine.hotkey_mode == "toggle"

    # Filter enabled=false
    assert client.patch(f"/api/transforms/{no_hk_1.json()['id']}", json={"enabled": False}).status_code == 200
    disabled = client.get("/api/transforms", params={"enabled": False}).json()
    assert disabled["total"] == 1
    assert disabled["items"][0]["id"] == no_hk_1.json()["id"]

    # DELETE triggers live reload and removes hotkey binding
    prev_reloads = len(reload_calls)
    assert client.delete(f"/api/transforms/{c_item['id']}").status_code == 200
    assert len(reload_calls) == prev_reloads + 1
    assert "Bullet Summary" not in hotkey_mgr.state_machine.transform_hotkeys

    assert client.delete(f"/api/transforms/{no_hk_1.json()['id']}").status_code == 200
    assert client.delete(f"/api/transforms/{no_hk_2.json()['id']}").status_code == 200


# ---------------------------------------------------------------------------
# 4. Transform Live Preview (POST /api/transforms/preview)
# ---------------------------------------------------------------------------


def test_transform_preview_saved_draft_disabled_quick_ask_and_multilingual(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Preview works for saved, disabled, draft, and Standard Cleanup without writing history."""
    # Validation & 404 checks
    assert client.post("/api/transforms/preview", json={"text": "   "}).status_code == 422
    assert client.post("/api/transforms/preview", json={"text": "Hello", "transform_id": 999999}).status_code == 404
    assert (
        client.post("/api/transforms/preview", json={"text": "Hello", "transform_name": "MissingTransform"})
        .status_code
        == 404
    )

    # 1. Standard Cleanup (no transform) with British English + Urdu
    std_resp = client.post(
        "/api/transforms/preview",
        json={"text": "um آج کی meeting organize کرنی ہے اور color theme finalize کرنی ہے۔"},
    )
    assert std_resp.status_code == 200
    std_data = std_resp.json()
    assert std_data["transform_used"] == ""
    assert "organise" in std_data["cleaned_text"]
    assert "colour" in std_data["cleaned_text"]
    assert "finalise" in std_data["cleaned_text"]
    assert "آج کی" in std_data["cleaned_text"]
    assert "کرنی ہے۔" in std_data["cleaned_text"]

    # 2. Saved disabled custom transform can still be previewed
    custom_t = client.post(
        "/api/transforms",
        json={
            "name": "Disabled Prompt Transform",
            "hotkey": "",
            "system_prompt": "Convert into bulleted list.",
            "enabled": False,
        },
    ).json()
    dis_resp = client.post(
        "/api/transforms/preview",
        json={
            "text": "um organize the color guide and finalize the roadmap",
            "transform_id": custom_t["id"],
        },
    )
    assert dis_resp.status_code == 200
    assert dis_resp.json()["transform_used"] == "Disabled Prompt Transform"
    assert "organise" in dis_resp.json()["cleaned_text"].lower()

    # 3. Draft system_prompt overrides an existing transform_id without saving to DB
    transforms = client.get("/api/transforms").json()["items"]
    polish = next(t for t in transforms if t["name"] == "Polish")

    engine = CleanupEngine(db_path=database.DEFAULT_DB_PATH)
    llm_prompts: list[str] = []

    def _spy_llm(system_prompt: str, user_prompt: str, _settings: dict[str, Any]) -> str:
        llm_prompts.append(system_prompt)
        return f"[DRAFT] {user_prompt}"

    monkeypatch.setattr(engine, "_call_llm", _spy_llm)
    app.state.cleanup_engine = engine
    client.patch("/api/settings", json={"groq_api_key": "gsk_preview_test", "local_only_mode": False})

    override_resp = client.post(
        "/api/transforms/preview",
        json={
            "text": "um organize the color theme",
            "transform_id": polish["id"],
            "system_prompt": "MY UNSAVED DRAFT PROMPT FOR POLISH",
        },
    )
    assert override_resp.status_code == 200
    o_data = override_resp.json()
    assert o_data["used_llm"] is True
    assert o_data["cleaned_text"].startswith("[DRAFT]")
    assert llm_prompts[-1] == "MY UNSAVED DRAFT PROMPT FOR POLISH"

    # Standalone unsaved draft without transform_id
    standalone_resp = client.post(
        "/api/transforms/preview",
        json={
            "text": "first check color second organize layout",
            "transform_name": "Unsaved Draft",
            "system_prompt": "Format as a bullet list.",
            "force_local": True,
        },
    )
    assert standalone_resp.status_code == 200
    assert standalone_resp.json()["transform_used"] == "Unsaved Draft"
    assert standalone_resp.json()["forced_local"] is True
    assert standalone_resp.json()["used_llm"] is False

    # 4. "Ask AI: ..." / "Quick ask: ..." must NOT be hijacked into quick_ask during preview
    ask_resp = client.post(
        "/api/transforms/preview",
        json={
            "text": "Ask AI: organize the color system in اردو",
            "transform_name": "Polish",
            "force_local": True,
        },
    )
    assert ask_resp.status_code == 200
    ask_data = ask_resp.json()
    assert "[Local-only Quick Ask]" not in ask_data["cleaned_text"]
    assert "organise" in ask_data["cleaned_text"]
    assert "colour" in ask_data["cleaned_text"]
    assert "اردو" in ask_data["cleaned_text"]

    # Confirm zero history rows were written by any preview call
    assert client.get("/api/history").json()["total"] == 0


def test_transform_preview_enforces_privacy_blocklist_and_local_only(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Privacy Blocklist, Private app, mode local_only, and local_only_mode forbid _call_llm."""
    llm_calls: list[str] = []

    def _forbid_or_record(system_prompt: str, user_prompt: str, _settings: dict[str, Any]) -> str:
        llm_calls.append(system_prompt)
        return f"LLM: {user_prompt}"

    engine = CleanupEngine(db_path=database.DEFAULT_DB_PATH)
    monkeypatch.setattr(engine, "_call_llm", _forbid_or_record)
    app.state.cleanup_engine = engine

    client.patch(
        "/api/settings",
        json={
            "groq_api_key": "gsk_test_key",
            "local_only_mode": False,
            "llm_cleanup_enabled": True,
        },
    )

    # 1. Privacy-blocked window_title
    r_incognito = client.post(
        "/api/transforms/preview",
        json={
            "text": "um organize اردو notes",
            "transform_name": "Polish",
            "app_name": "Google Chrome",
            "window_title": "Vault Login - Incognito",
        },
    )
    assert r_incognito.status_code == 200
    d_inc = r_incognito.json()
    assert d_inc["privacy_blocked"] is True
    assert d_inc["forced_local"] is True
    assert d_inc["used_llm"] is False
    assert "organise" in d_inc["cleaned_text"].lower()
    assert "اردو" in d_inc["cleaned_text"]
    assert llm_calls == []

    # 2. Privacy-blocked app_name ("1Password") and "Private"
    for blocked_app in ("1Password", "Private"):
        r_app = client.post(
            "/api/transforms/preview",
            json={
                "text": "um check color",
                "transform_name": "Polish",
                "app_name": blocked_app,
            },
        )
        assert r_app.status_code == 200
        assert r_app.json()["privacy_blocked"] is True
        assert r_app.json()["forced_local"] is True
        assert r_app.json()["used_llm"] is False
    assert llm_calls == []

    # 3. Mode with local_only=True
    local_mode = client.post(
        "/api/modes",
        json={
            "name": "Local Secure Mode",
            "category": "Other",
            "app_match": "notepad",
            "local_only": True,
        },
    ).json()
    r_mode = client.post(
        "/api/transforms/preview",
        json={
            "text": "um color test",
            "transform_name": "Polish",
            "mode_name": local_mode["name"],
            "app_name": "Notepad",
        },
    )
    assert r_mode.status_code == 200
    assert r_mode.json()["forced_local"] is True
    assert r_mode.json()["used_llm"] is False
    assert llm_calls == []

    # 4. Global local_only_mode=True
    client.patch("/api/settings", json={"local_only_mode": True})
    r_global_local = client.post(
        "/api/transforms/preview",
        json={
            "text": "um favorite color",
            "transform_name": "Polish",
            "app_name": "VS Code",
            "window_title": "readme.md",
        },
    )
    assert r_global_local.status_code == 200
    assert r_global_local.json()["forced_local"] is True
    assert r_global_local.json()["used_llm"] is False
    assert r_global_local.json()["cleaned_text"] == "Favourite colour."
    assert llm_calls == []

    # 5. Non-blocked context when local_only_mode=False calls _call_llm
    client.patch("/api/settings", json={"local_only_mode": False})
    r_llm = client.post(
        "/api/transforms/preview",
        json={
            "text": "um organize the color guide",
            "transform_name": "Polish",
            "app_name": "VS Code",
            "window_title": "readme.md",
        },
    )
    assert r_llm.status_code == 200
    assert r_llm.json()["privacy_blocked"] is False
    assert r_llm.json()["forced_local"] is False
    assert r_llm.json()["used_llm"] is True
    assert len(llm_calls) == 1

    assert client.get("/api/history").json()["total"] == 0


# ---------------------------------------------------------------------------
# 5. Privacy Blocklist Persistence, Deduplication & Empty List Handling
# ---------------------------------------------------------------------------


def test_privacy_blocklist_dedup_persistence_and_empty_list_handling(client: TestClient) -> None:
    """PATCH /api/settings trims & deduplicates privacy_blocklist, and [] is never overridden by defaults."""
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "status_snapshot"

        patch_resp = client.patch(
            "/api/settings",
            json={
                "privacy_blocklist": [
                    "  1Password ",
                    "bitwarden",
                    "BITWARDEN",
                    "   ",
                    "keepass",
                    "Keepass",
                ]
            },
        )
        assert patch_resp.status_code == 200
        saved_list = patch_resp.json()["settings"]["privacy_blocklist"]
        assert saved_list == ["1Password", "bitwarden", "keepass"]

        ev_settings = _drain_ws_until(ws, "settings_updated")
        assert ev_settings["payload"]["settings"]["privacy_blocklist"] == ["1Password", "bitwarden", "keepass"]
        _drain_ws_until(ws, "daemon_status")

    # Clearing privacy_blocklist to [] persists and is respected everywhere
    clear_resp = client.patch("/api/settings", json={"privacy_blocklist": []})
    assert clear_resp.status_code == 200
    assert clear_resp.json()["settings"]["privacy_blocklist"] == []
    assert client.get("/api/settings").json()["privacy_blocklist"] == []

    # Preview with "Incognito" must NOT be privacy-blocked when blocklist is []
    prev_resp = client.post(
        "/api/transforms/preview",
        json={
            "text": "um organize color",
            "app_name": "Google Chrome",
            "window_title": "Tab - Incognito",
        },
    )
    assert prev_resp.status_code == 200
    assert prev_resp.json()["privacy_blocked"] is False

    # Dictation stop with "Incognito" must keep window_title when blocklist is []
    stop_resp = client.post(
        "/api/dictation/stop",
        json={
            "raw_text": "um hello world",
            "app_name": "Google Chrome",
            "window_title": "Tab - Incognito",
        },
    )
    assert stop_resp.status_code == 200
    assert stop_resp.json()["entry"]["window_title"] == "Tab - Incognito"

    # ContextEngine.capture_context must respect privacy_blocklist == [] (not fall back to defaults)
    ctx_engine = ContextEngine(
        db_path=database.DEFAULT_DB_PATH,
        window_provider=lambda: ActiveWindowInfo(
            hwnd=123,
            process_name="chrome.exe",
            window_title="Vault - Incognito",
            app_name="Google Chrome",
        ),
    )
    env = ctx_engine.capture_context(include_selection=False)
    assert env.is_private is False
    assert env.app_name == "Google Chrome"


# ---------------------------------------------------------------------------
# 6. Gate 2 Challenger Regression Tests
# ---------------------------------------------------------------------------


def test_draft_prompt_override_on_prompt_engineer_uses_draft_locally(client: TestClient) -> None:
    """Draft bullet system_prompt overriding Prompt Engineer must format bullets, not _prompt_engineer_local."""
    transforms = client.get("/api/transforms").json()["items"]
    prompt_eng = next(t for t in transforms if t["name"] == "Prompt Engineer")

    resp = client.post(
        "/api/transforms/preview",
        json={
            "text": "first organize color palette, second finalize deployment checklist",
            "transform_id": prompt_eng["id"],
            "system_prompt": "Format as a bulleted list.",
            "force_local": True,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["forced_local"] is True
    assert data["used_llm"] is False
    assert "**Goal:**" not in data["cleaned_text"]
    assert "- " in data["cleaned_text"]


def test_transform_hotkey_semantic_and_primary_collision_validation(client: TestClient) -> None:
    """Bare keys and modifier-only hotkeys return 422; primary dictation hotkey collision returns 409."""
    # Bare single key and modifier-only rejected with 422 on POST
    for bad_hk in ("a", "ctrl+ctrl", "ctrl"):
        r = client.post(
            "/api/transforms",
            json={"name": f"BadHK_{bad_hk}", "hotkey": bad_hk, "system_prompt": "Clean up."},
        )
        assert r.status_code == 422, f"Expected 422 for {bad_hk!r}, got {r.status_code}"

    # Collision with primary dictation hotkey ("ctrl+win") returns 409 on POST
    c_resp = client.post(
        "/api/transforms",
        json={"name": "PrimaryConflict", "hotkey": "Ctrl + Win", "system_prompt": "Clean up."},
    )
    assert c_resp.status_code == 409

    # Create valid custom transform, then verify PATCH rejects 422 / 409 identically
    valid = client.post(
        "/api/transforms",
        json={"name": "ValidHK", "hotkey": "win+alt+9", "system_prompt": "Clean up."},
    )
    assert valid.status_code == 201
    tid = valid.json()["id"]

    assert client.patch(f"/api/transforms/{tid}", json={"hotkey": "a"}).status_code == 422
    assert client.patch(f"/api/transforms/{tid}", json={"hotkey": "ctrl+ctrl"}).status_code == 422
    assert client.patch(f"/api/transforms/{tid}", json={"hotkey": "ctrl+win"}).status_code == 409


def test_atomic_auto_apply_sync_on_concurrent_delete_and_settings_patch(client: TestClient) -> None:
    """Concurrent PATCH /api/settings and DELETE /api/transforms/{id} never leaves dangling auto_apply_transform."""
    from concurrent.futures import ThreadPoolExecutor

    for idx in range(5):
        created = client.post(
            "/api/transforms",
            json={
                "name": f"RaceTransform_{idx}",
                "hotkey": "",
                "system_prompt": "Polish cleanly.",
            },
        )
        assert created.status_code == 201
        tid = created.json()["id"]
        tname = created.json()["name"]

        def _set_auto(name: str = tname) -> int:
            return client.patch("/api/settings", json={"auto_apply_transform": name}).status_code

        def _delete(item_id: int = tid) -> int:
            return client.delete(f"/api/transforms/{item_id}").status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            f_set = pool.submit(_set_auto)
            f_del = pool.submit(_delete)
            set_code = f_set.result()
            del_code = f_del.result()

        assert del_code == 200
        assert set_code in (200, 422)
        # Regardless of thread scheduling order, final auto_apply_transform must never dangle
        assert client.get("/api/settings").json()["auto_apply_transform"] == ""


def test_dictation_stop_private_app_enforces_local_even_with_empty_blocklist(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """POST /api/dictation/stop with app_name='Private' forces local-only and strips window_title even when blocklist=[]."""
    engine = CleanupEngine(db_path=database.DEFAULT_DB_PATH)

    def _forbid_llm(*_args: Any, **_kwargs: Any) -> str:
        raise AssertionError("LLM must never be called for Private app")

    monkeypatch.setattr(engine, "_call_llm", _forbid_llm)
    app.state.cleanup_engine = engine

    client.patch(
        "/api/settings",
        json={
            "privacy_blocklist": [],
            "local_only_mode": False,
            "llm_cleanup_enabled": True,
            "groq_api_key": "gsk_test_key",
            "engine": "hybrid",
        },
    )

    resp = client.post(
        "/api/dictation/stop",
        json={
            "raw_text": "um organize the color guide",
            "app_name": "Private",
            "window_title": "Sensitive Secret Window",
        },
    )
    assert resp.status_code == 200
    entry = resp.json()["entry"]
    assert entry["engine"] == "local"
    assert entry["window_title"] == ""
    assert entry["cleaned_text"] == "Organise the colour guide"
