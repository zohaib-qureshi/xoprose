"""Unified single-process silent launcher for XoProse (FastAPI + WebSocket + System Tray + Floating Pill HUD)."""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import io
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import signal
import sys
import threading
import time
from typing import Any, Callable
import webbrowser

from PySide6 import QtCore, QtWidgets
import uvicorn

from app import database
from app.hotkeys import GlobalHotkeyManager
from app.hud import FloatingPillHUD, format_hotkey_display
from app.main import app as fastapi_app
from app.tray import (
    DesktopPipelineCoordinator,
    LaunchAtLoginManager,
    XoProseSystemTray,
    create_tray_icon,
    open_desktop_app_window,
)
from app.ws_hub import ws_hub

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LOG_PATH = database.DEFAULT_DB_PATH.parent / "xoprose_launcher.log"
DEFAULT_MUTEX_NAME = r"Local\XoProseUnifiedDaemonMutex"
ERROR_ALREADY_EXISTS = 183

_STDIO_STREAMS: list[io.TextIOBase] = []


def configure_silent_runtime(log_path: Path | str | None = None) -> Path:
    """Configure file-backed logging and safe stdio streams when running under windowless `pythonw.exe`."""
    resolved_log = Path(log_path) if log_path is not None else DEFAULT_LOG_PATH
    resolved_log.parent.mkdir(parents=True, exist_ok=True)

    # Under pythonw.exe on Windows, sys.stdout and sys.stderr are None.
    if sys.stdout is None or sys.stderr is None:
        try:
            stream = open(resolved_log, mode="a", encoding="utf-8", buffering=1)
        except OSError:
            stream = open(os.devnull, mode="w", encoding="utf-8")
        _STDIO_STREAMS.append(stream)
        if sys.stdout is None:
            sys.stdout = stream
        if sys.stderr is None:
            sys.stderr = stream

    root_logger = logging.getLogger()
    has_file_handler = any(
        isinstance(h, RotatingFileHandler)
        and Path(getattr(h, "baseFilename", "")).resolve() == resolved_log.resolve()
        for h in root_logger.handlers
    )
    if not has_file_handler:
        try:
            file_handler = RotatingFileHandler(
                resolved_log,
                maxBytes=2_000_000,
                backupCount=2,
                encoding="utf-8",
            )
            file_handler.setFormatter(
                logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
            )
            root_logger.addHandler(file_handler)
            if root_logger.level == logging.NOTSET or root_logger.level > logging.INFO:
                root_logger.setLevel(logging.INFO)
        except OSError:
            pass

    return resolved_log


class SingleInstanceMutex:
    """Named Win32 mutex preventing duplicate background tray/HUD/API instances."""

    def __init__(self, name: str = DEFAULT_MUTEX_NAME, *, enabled: bool = True) -> None:
        self.name = name
        self.enabled = bool(enabled) and sys.platform == "win32"
        self._handle: int = 0
        self.already_running: bool = False

    def acquire(self) -> bool:
        """Return True if this process owns the primary instance slot, False if already running."""
        if not self.enabled:
            return True

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.CreateMutexW.restype = wintypes.HANDLE

        handle = kernel32.CreateMutexW(None, False, self.name)
        last_err = ctypes.get_last_error()
        if not handle:
            return True

        self._handle = int(handle)
        if last_err == ERROR_ALREADY_EXISTS:
            self.already_running = True
            self.release()
            return False
        return True

    def release(self) -> None:
        if self._handle and sys.platform == "win32":
            try:
                kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
                kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
                kernel32.CloseHandle.restype = wintypes.BOOL
                kernel32.CloseHandle(wintypes.HANDLE(self._handle))
            except Exception:
                pass
            finally:
                self._handle = 0

    def __enter__(self) -> SingleInstanceMutex:
        self.acquire()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.release()


def _resolve_ssl_kwargs() -> dict[str, str]:
    """Resolve optional LAN TLS certificates when XOPROSE_API_TLS is enabled."""
    if os.environ.get("XOPROSE_API_TLS", "").strip().lower() not in {"1", "true", "yes", "on"}:
        return {}
    certs_dir = REPO_ROOT / "certs"
    cert_file = Path(os.environ.get("XOPROSE_SSL_CERTFILE", str(certs_dir / "xoprose-lan.pem")))
    key_file = Path(os.environ.get("XOPROSE_SSL_KEYFILE", str(certs_dir / "xoprose-lan-key.pem")))
    if cert_file.is_file() and key_file.is_file():
        return {"ssl_certfile": str(cert_file), "ssl_keyfile": str(key_file)}
    return {}


class EmbeddedApiServer:
    """In-process Uvicorn HTTP + WebSocket server running in a managed background thread."""

    def __init__(
        self,
        *,
        app_obj: Any = fastapi_app,
        host: str = "0.0.0.0",
        port: int = 8765,
        ssl_kwargs: dict[str, str] | None = None,
    ) -> None:
        self.app_obj = app_obj
        self.host = host
        self.port = int(port)
        self.ssl_kwargs = dict(ssl_kwargs) if ssl_kwargs is not None else _resolve_ssl_kwargs()

        config = uvicorn.Config(
            self.app_obj,
            host=self.host,
            port=self.port,
            reload=False,
            log_config=None,
            access_log=False,
            timeout_graceful_shutdown=2,
            ws_ping_interval=30.0,
            ws_ping_timeout=60.0,
            **self.ssl_kwargs,
        )
        self.server = uvicorn.Server(config)
        # Signal handlers belong to the main Qt thread, not the background Uvicorn thread.
        self.server.install_signal_handlers = lambda: None  # type: ignore[method-assign]
        self._thread: threading.Thread | None = None
        self._startup_error: BaseException | None = None

    @property
    def is_running(self) -> bool:
        return (
            self._thread is not None
            and self._thread.is_alive()
            and bool(getattr(self.server, "started", False))
            and not bool(getattr(self.server, "should_exit", False))
        )

    @property
    def bound_port(self) -> int:
        servers = getattr(self.server, "servers", None) or []
        for srv in servers:
            sockets = getattr(srv, "sockets", None) or []
            for sock in sockets:
                try:
                    addr = sock.getsockname()
                    if isinstance(addr, tuple) and len(addr) >= 2:
                        return int(addr[1])
                except OSError:
                    continue
        return self.port

    def _thread_main(self) -> None:
        try:
            self.server.run()
        except BaseException as exc:  # pragma: no cover - defensive capture
            self._startup_error = exc
            logger.exception("Embedded Uvicorn server terminated with error: %s", exc)

    def start(self, *, timeout: float = 10.0) -> int:
        """Start Uvicorn in a background thread and wait until its socket is bound and listening."""
        if self._thread is not None and self._thread.is_alive():
            return self.bound_port

        self._startup_error = None
        self.server.started = False
        self.server.should_exit = False
        self._thread = threading.Thread(
            target=self._thread_main,
            name="xoprose-uvicorn-server",
            daemon=True,
        )
        self._thread.start()

        deadline = time.monotonic() + max(0.5, float(timeout))
        while time.monotonic() < deadline:
            if getattr(self.server, "started", False):
                return self.bound_port
            if not self._thread.is_alive():
                break
            time.sleep(0.02)

        if self._startup_error is not None:
            raise RuntimeError(
                f"XoProse API server failed to start on {self.host}:{self.port}: {self._startup_error}"
            ) from self._startup_error
        raise RuntimeError(
            f"XoProse API server failed to bind {self.host}:{self.port} (port may already be in use)."
        )

    def stop(self, *, timeout: float = 3.0) -> None:
        """Close active WebSockets and stop Uvicorn cleanly."""
        if self._thread is None:
            return
        ws_hub.close_all_threadsafe()
        self.server.should_exit = True
        if self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(timeout=max(0.2, float(timeout)))


@dataclass
class UnifiedRuntimeHandle:
    """Live component references exposed to `on_ready` hooks and integration tests."""

    api_server: EmbeddedApiServer
    coordinator: DesktopPipelineCoordinator
    hud: FloatingPillHUD
    tray: XoProseSystemTray
    hotkey_manager: GlobalHotkeyManager | None
    dashboard_url: str
    bound_port: int


def run_unified_app(
    *,
    host: str = "0.0.0.0",
    port: int = 8765,
    db_path: Path | str | None = None,
    log_path: Path | str | None = None,
    enable_hotkeys: bool = True,
    open_dashboard_on_start: bool = False,
    open_on_duplicate: bool = True,
    single_instance: bool = True,
    mutex_name: str = DEFAULT_MUTEX_NAME,
    startup_manager: LaunchAtLoginManager | None = None,
    url_opener: Callable[[str], Any] | None = None,
    on_ready: Callable[[UnifiedRuntimeHandle], None] | None = None,
    smoke_exit_ms: int | None = None,
) -> int:
    """Start unified FastAPI + WebSocket (`0.0.0.0:8765`) + Native System Tray + Floating Pill HUD."""
    configure_silent_runtime(log_path)
    opener = url_opener or open_desktop_app_window

    with SingleInstanceMutex(mutex_name, enabled=single_instance) as instance_lock:
        if instance_lock.already_running:
            scheme = "https" if _resolve_ssl_kwargs() else "http"
            existing_url = os.environ.get("XOPROSE_DASHBOARD_URL", f"{scheme}://localhost:{port}")
            logger.info("XoProse is already running; exiting duplicate launcher instance.")
            if open_on_duplicate:
                try:
                    opener(existing_url)
                except Exception as exc:
                    logger.debug("Could not open dashboard on duplicate launch: %s", exc)
            return 0

        database.init_db(db_path)

        ssl_kwargs = _resolve_ssl_kwargs()
        scheme = "https" if ssl_kwargs else "http"

        api_server = EmbeddedApiServer(
            app_obj=fastapi_app,
            host=host,
            port=port,
            ssl_kwargs=ssl_kwargs,
        )
        bound_port = api_server.start()

        prev_frontend_port = os.environ.get("XOPROSE_FRONTEND_PORT")
        os.environ["XOPROSE_FRONTEND_PORT"] = str(bound_port)
        dashboard_url = os.environ.get("XOPROSE_DASHBOARD_URL", f"{scheme}://localhost:{bound_port}")

        qapp = QtWidgets.QApplication.instance()
        if qapp is None:
            qapp = QtWidgets.QApplication(sys.argv)
        qapp.setQuitOnLastWindowClosed(False)
        qapp.setApplicationName(database.APP_NAME)
        qapp.setWindowIcon(create_tray_icon("idle", size=64))

        hud = FloatingPillHUD(db_path=db_path)
        hotkey_manager: GlobalHotkeyManager | None = None
        if enable_hotkeys and sys.platform == "win32":
            hotkey_manager = GlobalHotkeyManager(db_path=db_path)

        coordinator = DesktopPipelineCoordinator(
            hud=hud,
            hotkey_manager=hotkey_manager,
            db_path=db_path,
        )

        # Share initialized engines with FastAPI routes so desktop & web/mobile share state cleanly
        fastapi_app.state.stt_engine = coordinator.stt_engine
        fastapi_app.state.cleanup_engine = coordinator.cleanup_engine
        fastapi_app.state.context_engine = coordinator.context_engine

        # Forward 30fps microphone levels to both the native 60fps HUD and WebSocket clients
        def _bridged_audio_levels(levels: list[float]) -> None:
            coordinator._handle_audio_levels(levels)
            ws_hub.emit_audio_levels_threadsafe(levels)

        coordinator.audio_recorder.on_levels = _bridged_audio_levels

        shutdown_lock = threading.Lock()
        has_shut_down = False

        def _shutdown() -> None:
            nonlocal has_shut_down
            with shutdown_lock:
                if has_shut_down:
                    return
                has_shut_down = True

            logger.info("Shutting down unified XoProse daemon...")
            ws_hub.attach_coordinator(None)
            if hotkey_manager is not None:
                try:
                    hotkey_manager.stop()
                except Exception as exc:
                    logger.debug("hotkey_manager.stop error: %s", exc)
            try:
                coordinator.cancel_dictation()
            except Exception as exc:
                logger.debug("coordinator.cancel_dictation error: %s", exc)
            try:
                tray.hide()
            except Exception:
                pass
            try:
                hud.set_state("hidden")
                hud.close()
            except Exception:
                pass
            api_server.stop(timeout=3.0)
            qapp.quit()

        tray = XoProseSystemTray(
            coordinator=coordinator,
            hud=hud,
            db_path=db_path,
            startup_manager=startup_manager,
            dashboard_url=dashboard_url,
            url_opener=opener,
            on_quit=_shutdown,
        )

        # Attach coordinator AFTER XoProseSystemTray sets coordinator.on_state_change so both
        # the System Tray icon/tooltip and WebSocket `/ws` clients receive live status updates.
        ws_hub.attach_coordinator(coordinator)

        tray.show()
        if hotkey_manager is not None:
            hotkey_manager.start()

        qapp.aboutToQuit.connect(_shutdown)

        # Handle Ctrl+C / SIGTERM cleanly if invoked interactively
        prev_sigint = signal.getsignal(signal.SIGINT)
        prev_sigterm = signal.getsignal(signal.SIGTERM)

        def _handle_signal(_signum: int, _frame: Any) -> None:
            QtCore.QTimer.singleShot(0, tray.quit_app)

        try:
            signal.signal(signal.SIGINT, _handle_signal)
            signal.signal(signal.SIGTERM, _handle_signal)
        except ValueError:
            pass

        sig_pump_timer = QtCore.QTimer()
        sig_pump_timer.setInterval(400)
        sig_pump_timer.timeout.connect(lambda: None)
        sig_pump_timer.start()

        hk_desc = (
            f"{format_hotkey_display(hotkey_manager.state_machine.dictation_hotkey.canonical)} "
            f"({hotkey_manager.state_machine.hotkey_mode})"
            if hotkey_manager is not None
            else "disabled"
        )
        ready_msg = (
            f"[XoProse] Unified Ready | API+SPA: {dashboard_url} ({host}:{bound_port}) | "
            f"Hotkey: {hk_desc} | "
            f"Tray visible={tray.tray_icon.isVisible()} | "
            f"HUD state={hud.hud_state} visible={hud.isVisible()} geo={hud.geometry().getRect()}"
        )
        logger.info(ready_msg)
        print(ready_msg, flush=True)

        if open_dashboard_on_start:
            QtCore.QTimer.singleShot(150, tray.open_dashboard)

        runtime_handle = UnifiedRuntimeHandle(
            api_server=api_server,
            coordinator=coordinator,
            hud=hud,
            tray=tray,
            hotkey_manager=hotkey_manager,
            dashboard_url=dashboard_url,
            bound_port=bound_port,
        )
        if on_ready is not None:
            QtCore.QTimer.singleShot(0, lambda: on_ready(runtime_handle))

        if smoke_exit_ms is not None:
            QtCore.QTimer.singleShot(max(10, int(smoke_exit_ms)), tray.quit_app)

        try:
            return int(qapp.exec())
        finally:
            sig_pump_timer.stop()
            _shutdown()
            if prev_frontend_port is None:
                os.environ.pop("XOPROSE_FRONTEND_PORT", None)
            else:
                os.environ["XOPROSE_FRONTEND_PORT"] = prev_frontend_port
            try:
                signal.signal(signal.SIGINT, prev_sigint)
                signal.signal(signal.SIGTERM, prev_sigterm)
            except (ValueError, TypeError):
                pass


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run XoProse unified single-process daemon (FastAPI + WebSocket + System Tray + Floating Pill HUD)"
    )
    parser.add_argument("--host", default="0.0.0.0", help="API bind host (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8765, help="API & Dashboard port (default: 8765)")
    parser.add_argument("--no-hotkeys", action="store_true", help="Disable global keyboard hook")
    parser.add_argument(
        "--open-dashboard",
        action="store_true",
        help="Open XoProse Dashboard in default browser after startup",
    )
    parser.add_argument(
        "--no-open-on-duplicate",
        action="store_true",
        help="Do not open browser if an instance of XoProse is already running",
    )
    parser.add_argument(
        "--no-single-instance",
        action="store_true",
        help="Bypass named Win32 single-instance mutex check",
    )
    parser.add_argument(
        "--smoke-exit-ms",
        type=int,
        default=None,
        help="Automatically quit after N milliseconds (for smoke testing)",
    )
    return parser.parse_args(argv)


if __name__ == "__main__":
    configure_silent_runtime()
    try:
        args = _parse_args()
        raise SystemExit(
            run_unified_app(
                host=args.host,
                port=args.port,
                enable_hotkeys=not args.no_hotkeys,
                open_dashboard_on_start=args.open_dashboard,
                open_on_duplicate=not args.no_open_on_duplicate,
                single_instance=not args.no_single_instance,
                smoke_exit_ms=args.smoke_exit_ms,
            )
        )
    except BaseException as exc:
        if not isinstance(exc, SystemExit):
            logger.exception("Fatal error in XoProse unified launcher: %s", exc)
        raise
