"""Verification tests for XoProse unified 1-click launcher, static SPA serving, HUD hover actions, and clean Quit."""

from __future__ import annotations

import os
from pathlib import Path
import sys
import uuid

from fastapi.testclient import TestClient
import httpx
from PySide6 import QtCore, QtGui, QtWidgets
import pytest
import websockets.sync.client as ws_sync_client

from app import database, launcher, tray
from app.main import FRONTEND_DIST_DIR, app
from app.ws_hub import ws_hub

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def qapp() -> QtWidgets.QApplication:
    existing = QtWidgets.QApplication.instance()
    if existing is not None:
        assert isinstance(existing, QtWidgets.QApplication)
        return existing
    return QtWidgets.QApplication([])


def _send_left_click(widget: QtWidgets.QWidget, local_point: QtCore.QPoint) -> None:
    local_pos = QtCore.QPointF(local_point)
    global_pos = QtCore.QPointF(widget.mapToGlobal(local_point))
    press = QtGui.QMouseEvent(
        QtCore.QEvent.Type.MouseButtonPress,
        local_pos,
        global_pos,
        QtCore.Qt.MouseButton.LeftButton,
        QtCore.Qt.MouseButton.LeftButton,
        QtCore.Qt.KeyboardModifier.NoModifier,
    )
    release = QtGui.QMouseEvent(
        QtCore.QEvent.Type.MouseButtonRelease,
        local_pos,
        global_pos,
        QtCore.Qt.MouseButton.LeftButton,
        QtCore.Qt.MouseButton.NoButton,
        QtCore.Qt.KeyboardModifier.NoModifier,
    )
    QtWidgets.QApplication.sendEvent(widget, press)
    QtWidgets.QApplication.sendEvent(widget, release)


def test_fastapi_serves_frontend_dist_and_spa_fallback(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(database, "DEFAULT_DB_PATH", tmp_path / "spa_test.db")
    assert (FRONTEND_DIST_DIR / "index.html").is_file(), "frontend/dist/index.html must exist"

    with TestClient(app) as client:
        for spa_route in ("/", "/library", "/history", "/styles", "/settings", "/mobile?pair=tok123"):
            resp = client.get(spa_route)
            assert resp.status_code == 200, f"Failed for route {spa_route}"
            assert "text/html" in resp.headers.get("content-type", "")
            assert '<div id="root"></div>' in resp.text

        manifest_resp = client.get("/manifest.webmanifest")
        assert manifest_resp.status_code == 200
        assert "manifest+json" in manifest_resp.headers.get("content-type", "")

        sw_resp = client.get("/sw.js")
        assert sw_resp.status_code == 200
        assert "javascript" in sw_resp.headers.get("content-type", "")

        icon_resp = client.get("/icons/favicon.svg")
        assert icon_resp.status_code == 200
        assert "svg" in icon_resp.headers.get("content-type", "")

        js_assets = list((FRONTEND_DIST_DIR / "assets").glob("*.js"))
        assert js_assets, "Expected hashed JS chunks in frontend/dist/assets"
        asset_resp = client.get(f"/assets/{js_assets[0].name}")
        assert asset_resp.status_code == 200
        assert "javascript" in asset_resp.headers.get("content-type", "")

        # Unknown /api/* paths must still return JSON 404 rather than SPA index.html
        missing_api = client.get("/api/unknown-endpoint-xyz")
        assert missing_api.status_code == 404
        assert missing_api.json() == {"detail": "Not Found"}


def test_silent_stdio_configuration_handles_none_streams(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    log_file = tmp_path / "silent_pythonw.log"
    orig_out, orig_err = sys.stdout, sys.stderr
    try:
        monkeypatch.setattr(sys, "stdout", None)
        monkeypatch.setattr(sys, "stderr", None)
        resolved = launcher.configure_silent_runtime(log_file)
        assert resolved == log_file
        assert sys.stdout is not None
        assert sys.stderr is not None
        print("[XoProse] Windowless stdio check", flush=True)
        assert log_file.is_file()
        assert "Windowless stdio check" in log_file.read_text(encoding="utf-8")
    finally:
        sys.stdout = orig_out
        sys.stderr = orig_err


@pytest.mark.skipif(sys.platform != "win32", reason="Win32 named mutex test")
def test_single_instance_mutex_blocks_duplicate_launch(tmp_path: Path) -> None:
    mutex_name = rf"Local\XoProseTestMutex_{os.getpid()}_{uuid.uuid4().hex[:8]}"
    opened_urls: list[str] = []

    with launcher.SingleInstanceMutex(mutex_name, enabled=True) as primary:
        assert primary.already_running is False
        rc = launcher.run_unified_app(
            host="127.0.0.1",
            port=8765,
            db_path=tmp_path / "dup.db",
            log_path=tmp_path / "dup.log",
            enable_hotkeys=False,
            single_instance=True,
            mutex_name=mutex_name,
            open_on_duplicate=True,
            url_opener=opened_urls.append,
        )
        assert rc == 0
        assert opened_urls == ["http://localhost:8765"]


def test_start_xoprose_vbs_and_startup_command() -> None:
    vbs_path = REPO_ROOT / "start_xoprose.vbs"
    assert vbs_path.is_file()
    vbs_text = vbs_path.read_text(encoding="utf-8")
    assert r".venv\Scripts\pythonw.exe" in vbs_text
    assert "-m app.launcher" in vbs_text
    assert "shell.Run cmd, 0, False" in vbs_text

    startup_cmd = tray.default_startup_command()
    assert "wscript.exe" in startup_cmd.lower()
    assert "start_xoprose.vbs" in startup_cmd
    assert tray.DASHBOARD_URL == "http://localhost:8765"


def test_unified_launcher_end_to_end_startup_hud_notes_and_quit(
    qapp: QtWidgets.QApplication,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "unified_e2e.db"
    log_path = tmp_path / "unified_e2e.log"
    monkeypatch.setattr(database, "DEFAULT_DB_PATH", db_path)
    ws_hub.reset()

    opened_urls: list[str] = []
    observed: dict[str, object] = {}

    class NoOpRegistry:
        def get_value(self, key_path: str, name: str) -> str | None:
            return None

        def set_value(self, key_path: str, name: str, value: str) -> None:
            pass

        def delete_value(self, key_path: str, name: str) -> bool:
            return False

    startup_mgr = tray.LaunchAtLoginManager(db_path=db_path, registry=NoOpRegistry())

    def _on_ready(handle: launcher.UnifiedRuntimeHandle) -> None:
        port = handle.bound_port
        observed["port"] = port
        observed["server_ref"] = handle.api_server
        base_url = f"http://127.0.0.1:{port}"

        # 1. Verify HTTP API + live coordinator bridge + QR pairing frontend_port + built SPA
        health = httpx.get(f"{base_url}/api/health", timeout=5.0)
        assert health.status_code == 200
        assert health.json()["app_name"] == "XoProse"

        status = httpx.get(f"{base_url}/api/status", timeout=5.0).json()
        assert status["coordinator_attached"] is True
        assert status["status"] == "idle"

        pairing = httpx.get(f"{base_url}/api/pairing", timeout=5.0).json()
        assert pairing["frontend_port"] == port

        spa_home = httpx.get(f"{base_url}/", timeout=5.0)
        assert spa_home.status_code == 200
        assert '<div id="root"></div>' in spa_home.text

        # 2. Verify HUD hover 3-button dock -> Open Scratchpad & Notes opens #/library on :port
        handle.hud.set_hovered(True, "hover_notes")
        for _ in range(20):
            handle.hud._on_animation_tick()
        assert handle.hud.hover_progress == pytest.approx(1.0, abs=0.02)
        _send_left_click(handle.hud, handle.hud.notes_button_rect.center())
        assert opened_urls[-1] == f"http://localhost:{port}/#/library"

        # 3. Keep an active WebSocket connected when triggering `Quit XoProse` to prove graceful close
        ws = ws_sync_client.connect(f"ws://127.0.0.1:{port}/ws", open_timeout=5.0, legacy=True)
        snap_raw = ws.recv(timeout=5.0)
        assert "status_snapshot" in str(snap_raw)
        observed["ws_client"] = ws

        # 4. Trigger Quit XoProse action cleanly
        QtCore.QTimer.singleShot(30, handle.tray.quit_action.trigger)

    exit_code = launcher.run_unified_app(
        host="127.0.0.1",
        port=0,
        db_path=db_path,
        log_path=log_path,
        enable_hotkeys=False,
        single_instance=False,
        startup_manager=startup_mgr,
        url_opener=opened_urls.append,
        on_ready=_on_ready,
    )

    ws_client_obj = observed.get("ws_client")
    if ws_client_obj is not None:
        try:
            ws_client_obj.close()  # type: ignore[attr-defined]
        except Exception:
            pass

    assert exit_code == 0
    assert "port" in observed
    server_ref = observed["server_ref"]
    assert isinstance(server_ref, launcher.EmbeddedApiServer)
    assert not server_ref.is_running
    assert ws_hub.coordinator is None

    # Port must be completely closed after Quit XoProse
    with pytest.raises((httpx.ConnectError, httpx.ConnectTimeout)):
        httpx.get(f"http://127.0.0.1:{observed['port']}/api/health", timeout=0.5)
