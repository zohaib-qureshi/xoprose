"""Real-time WebSocket hub and daemon state bridge for XoProse."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import logging
import threading
from typing import Any, Literal, Protocol

from fastapi import WebSocket

from app import database

logger = logging.getLogger(__name__)

DaemonStatus = Literal["idle", "recording", "processing"]


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class CoordinatorProtocol(Protocol):
    """Minimal protocol satisfied by DesktopPipelineCoordinator."""

    @property
    def pipeline_state(self) -> DaemonStatus: ...

    def start_dictation(self, pending_transform: str | None = None) -> bool: ...
    def stop_dictation(self) -> bool: ...
    def cancel_dictation(self) -> None: ...


class DaemonStateHub:
    """Thread-safe daemon state holder and async WebSocket broadcaster."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._connections: set[WebSocket] = set()
        self._loop: asyncio.AbstractEventLoop | None = None

        self._status: DaemonStatus = "idle"
        self._context_badge: str = ""
        self._audio_levels: list[float] = [0.0] * 9
        self._pending_transform: str | None = None
        self._last_dictation: dict[str, Any] | None = None
        self._updated_at: str = utc_now_iso()
        self._coordinator: CoordinatorProtocol | None = None
        self._prev_coord_state_cb: Any = None
        self._has_wrapped_coord_cb: bool = False

    def set_event_loop(self, loop: asyncio.AbstractEventLoop | None) -> None:
        with self._lock:
            self._loop = loop

    def _detach_coordinator_locked(self) -> None:
        if self._coordinator is not None and self._has_wrapped_coord_cb:
            try:
                setattr(self._coordinator, "on_state_change", self._prev_coord_state_cb)
            except Exception:
                pass
        self._coordinator = None
        self._prev_coord_state_cb = None
        self._has_wrapped_coord_cb = False

    def _on_coordinator_state_change(self, state: str) -> None:
        normalized: DaemonStatus = state if state in ("idle", "recording", "processing") else "idle"
        payload = self.update_state(normalized, clear_pending=(normalized == "idle"))
        self.broadcast_threadsafe("daemon_status", payload)

    def attach_coordinator(self, coordinator: CoordinatorProtocol | None) -> None:
        """Attach (or detach) a live DesktopPipelineCoordinator and bridge state changes to /ws."""
        with self._lock:
            self._detach_coordinator_locked()
            self._coordinator = coordinator
            if coordinator is not None:
                self._status = coordinator.pipeline_state
                self._updated_at = utc_now_iso()
                if hasattr(coordinator, "on_state_change"):
                    prev_cb = getattr(coordinator, "on_state_change", None)
                    self._prev_coord_state_cb = prev_cb

                    def _bridged_state_change(new_state: str) -> None:
                        if callable(prev_cb):
                            try:
                                prev_cb(new_state)
                            except Exception as exc:
                                logger.debug("Previous coordinator on_state_change failed: %s", exc)
                        self._on_coordinator_state_change(new_state)

                    try:
                        setattr(coordinator, "on_state_change", _bridged_state_change)
                        self._has_wrapped_coord_cb = True
                    except Exception:
                        self._prev_coord_state_cb = None
                        self._has_wrapped_coord_cb = False

    @property
    def coordinator(self) -> CoordinatorProtocol | None:
        with self._lock:
            return self._coordinator

    def reload_coordinator_hotkeys(self) -> bool:
        """Reload GlobalHotkeyManager bindings on an attached coordinator, if present."""
        coord = self.coordinator
        if coord is None:
            return False
        hotkey_manager = getattr(coord, "hotkey_manager", None)
        reload_fn = getattr(hotkey_manager, "reload_from_db", None)
        if not callable(reload_fn):
            return False
        try:
            reload_fn()
            return True
        except Exception as exc:
            logger.warning("Failed to reload coordinator hotkeys: %s", exc)
            return False

    def reload_coordinator_settings(
        self,
        updated_keys: list[str],
        settings: dict[str, Any],
    ) -> dict[str, bool]:
        """Propagate live settings updates to attached coordinator subsystems."""
        reloaded: dict[str, bool] = {
            "hotkeys": False,
            "hud": False,
            "audio": False,
            "startup": False,
        }
        coord = self.coordinator
        if coord is None:
            return reloaded

        updated_set = set(updated_keys)
        if "hotkey" in updated_set or "hotkey_mode" in updated_set:
            reloaded["hotkeys"] = self.reload_coordinator_hotkeys()

        if "show_flow_bar" in updated_set:
            hud = getattr(coord, "hud", None)
            post_show = getattr(hud, "post_show_flow_bar", None)
            if callable(post_show):
                try:
                    post_show(bool(settings.get("show_flow_bar", True)))
                    reloaded["hud"] = True
                except Exception as exc:
                    logger.warning("Failed to reload HUD show_flow_bar: %s", exc)

        if any(k in updated_set for k in ("microphone_device", "mute_audio_while_dictating", "notification_sounds")):
            recorder = getattr(coord, "audio_recorder", None)
            if recorder is not None:
                try:
                    if "microphone_device" in updated_set:
                        raw_dev = settings.get("microphone_device", "auto")
                        if raw_dev in (None, "", "auto"):
                            recorder.device = None
                        elif isinstance(raw_dev, int):
                            recorder.device = raw_dev
                        elif str(raw_dev).isdigit():
                            recorder.device = int(str(raw_dev))
                        else:
                            recorder.device = str(raw_dev)
                    if "mute_audio_while_dictating" in updated_set and hasattr(recorder, "mute_while_recording"):
                        recorder.mute_while_recording = bool(settings.get("mute_audio_while_dictating", True))
                    if "notification_sounds" in updated_set and hasattr(recorder, "play_chimes"):
                        recorder.play_chimes = bool(settings.get("notification_sounds", True))
                    reloaded["audio"] = True
                except Exception as exc:
                    logger.warning("Failed to reload audio recorder settings: %s", exc)

        if "launch_at_login" in updated_set:
            startup_mgr = getattr(coord, "startup_manager", None)
            set_enabled = getattr(startup_mgr, "set_enabled", None)
            if callable(set_enabled):
                try:
                    set_enabled(bool(settings.get("launch_at_login", False)), sync_db=False)
                    reloaded["startup"] = True
                except Exception as exc:
                    logger.warning("Failed to reload launch_at_login startup registration: %s", exc)

        return reloaded

    @property
    def connected_clients(self) -> int:
        with self._lock:
            return len(self._connections)

    def reset(self) -> None:
        """Reset transient daemon state (useful for clean test isolation)."""
        with self._lock:
            self._detach_coordinator_locked()
            self._status = "idle"
            self._context_badge = ""
            self._audio_levels = [0.0] * 9
            self._pending_transform = None
            self._last_dictation = None
            self._updated_at = utc_now_iso()

    def get_status_payload(self) -> dict[str, Any]:
        """Build the canonical daemon status snapshot combining live state and SQLite settings."""
        try:
            settings = database.get_all_settings()
        except Exception:
            settings = dict(database.DEFAULT_SETTINGS)

        with self._lock:
            status = self._coordinator.pipeline_state if self._coordinator is not None else self._status
            context_badge = self._context_badge
            audio_levels = list(self._audio_levels)
            pending_transform = self._pending_transform
            last_dictation = dict(self._last_dictation) if self._last_dictation else None
            connected_clients = len(self._connections)
            coordinator_attached = self._coordinator is not None
            updated_at = self._updated_at

        local_only = bool(settings.get("local_only_mode", False))
        raw_engine = settings.get("engine") or "hybrid"
        engine = "local" if local_only else str(raw_engine)
        raw_languages = settings.get("languages")
        languages = (
            [str(item) for item in raw_languages if str(item).strip()]
            if isinstance(raw_languages, list) and raw_languages
            else ["en-GB", "ur"]
        )

        return {
            "status": status,
            "context_badge": context_badge,
            "audio_levels": audio_levels,
            "pending_transform": pending_transform,
            "engine": engine,
            "configured_engine": str(raw_engine),
            "local_whisper_model": str(settings.get("local_whisper_model") or "base"),
            "local_only_mode": local_only,
            "context_awareness": bool(settings.get("context_awareness", True)),
            "languages": languages,
            "hotkey": str(settings.get("hotkey") or "ctrl+win"),
            "hotkey_mode": str(settings.get("hotkey_mode") or "push_to_talk"),
            "auto_apply_transform": str(settings.get("auto_apply_transform") or ""),
            "theme": str(settings.get("theme") or "light"),
            "usage_tier": "unlimited",
            "connected_clients": connected_clients,
            "coordinator_attached": coordinator_attached,
            "last_dictation": last_dictation,
            "updated_at": updated_at,
        }

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        try:
            loop = asyncio.get_running_loop()
            self.set_event_loop(loop)
        except RuntimeError:
            pass

        with self._lock:
            self._connections.add(websocket)

        snapshot = {
            "type": "status_snapshot",
            "timestamp": utc_now_iso(),
            "payload": self.get_status_payload(),
        }
        await websocket.send_json(snapshot)

    def disconnect(self, websocket: WebSocket) -> None:
        with self._lock:
            self._connections.discard(websocket)

    async def broadcast(self, event_type: str, payload: dict[str, Any]) -> None:
        """Broadcast a structured JSON event to all connected WebSocket clients."""
        message = {
            "type": event_type,
            "timestamp": utc_now_iso(),
            "payload": payload,
        }
        with self._lock:
            targets = list(self._connections)

        if not targets:
            return

        stale: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_json(message)
            except Exception:
                stale.append(ws)

        if stale:
            with self._lock:
                for ws in stale:
                    self._connections.discard(ws)

    def broadcast_threadsafe(self, event_type: str, payload: dict[str, Any]) -> None:
        """Schedule a broadcast safely from a background desktop thread."""
        with self._lock:
            loop = self._loop
        if loop is None or loop.is_closed():
            return
        try:
            asyncio.run_coroutine_threadsafe(self.broadcast(event_type, payload), loop)
        except Exception as exc:
            logger.debug("broadcast_threadsafe skipped: %s", exc)

    def update_state(
        self,
        status: DaemonStatus,
        *,
        context_badge: str | None = None,
        pending_transform: str | None = None,
        clear_pending: bool = False,
        audio_levels: list[float] | None = None,
    ) -> dict[str, Any]:
        """Update internal daemon state and return the fresh status payload."""
        with self._lock:
            self._status = status
            if context_badge is not None:
                self._context_badge = context_badge
            elif status == "idle":
                self._context_badge = ""
            if clear_pending:
                self._pending_transform = None
            elif pending_transform is not None:
                self._pending_transform = pending_transform
            if audio_levels is not None:
                self._audio_levels = [float(max(0.0, min(1.0, v))) for v in audio_levels[:9]]
                while len(self._audio_levels) < 9:
                    self._audio_levels.append(0.0)
            elif status == "idle":
                self._audio_levels = [0.0] * 9
            self._updated_at = utc_now_iso()
        return self.get_status_payload()

    async def set_state_and_broadcast(
        self,
        status: DaemonStatus,
        *,
        context_badge: str | None = None,
        pending_transform: str | None = None,
        clear_pending: bool = False,
    ) -> dict[str, Any]:
        payload = self.update_state(
            status,
            context_badge=context_badge,
            pending_transform=pending_transform,
            clear_pending=clear_pending,
        )
        await self.broadcast("daemon_status", payload)
        return payload

    async def emit_audio_levels(self, levels: list[float]) -> None:
        normalized = [round(float(max(0.0, min(1.0, v))), 4) for v in levels[:9]]
        while len(normalized) < 9:
            normalized.append(0.0)
        with self._lock:
            self._audio_levels = normalized
        await self.broadcast("audio_levels", {"levels": normalized})

    def emit_audio_levels_threadsafe(self, levels: list[float]) -> None:
        """Normalize and broadcast 9-bar audio levels safely from an audio capture thread."""
        normalized = [round(float(max(0.0, min(1.0, v))), 4) for v in levels[:9]]
        while len(normalized) < 9:
            normalized.append(0.0)
        with self._lock:
            self._audio_levels = normalized
        self.broadcast_threadsafe("audio_levels", {"levels": normalized})

    async def record_dictation_completed(self, entry: dict[str, Any]) -> None:
        with self._lock:
            self._last_dictation = dict(entry)
            self._updated_at = utc_now_iso()
        await self.broadcast("dictation_completed", {"entry": entry})

    def record_dictation_completed_threadsafe(self, entry: dict[str, Any]) -> None:
        """Record a desktop dictation/transform completion and broadcast from worker threads."""
        snapshot = dict(entry)
        with self._lock:
            self._last_dictation = snapshot
            self._updated_at = utc_now_iso()
        self.broadcast_threadsafe("dictation_completed", {"entry": snapshot})
        self.broadcast_threadsafe(
            "data_changed",
            {"entity": "history", "action": "created", "id": snapshot.get("id")},
        )

    async def close_all(self, code: int = 1001) -> None:
        """Close all active WebSocket connections cleanly for graceful server shutdown."""
        with self._lock:
            targets = list(self._connections)
            self._connections.clear()
        for ws in targets:
            try:
                await ws.close(code=code)
            except Exception:
                pass

    def close_all_threadsafe(self, code: int = 1001) -> None:
        """Schedule closing all active WebSocket connections from the GUI/main thread."""
        with self._lock:
            loop = self._loop
        if loop is None or loop.is_closed():
            with self._lock:
                self._connections.clear()
            return
        try:
            fut = asyncio.run_coroutine_threadsafe(self.close_all(code=code), loop)
            fut.result(timeout=1.5)
        except Exception as exc:
            logger.debug("close_all_threadsafe skipped: %s", exc)

    async def start_dictation(
        self,
        *,
        pending_transform: str | None = None,
        context_badge: str | None = None,
    ) -> tuple[bool, dict[str, Any]]:
        coord = self.coordinator
        if coord is not None:
            started = bool(coord.start_dictation(pending_transform=pending_transform))
            if not started:
                return False, self.get_status_payload()
            payload = await self.set_state_and_broadcast(
                "recording",
                context_badge=context_badge or "Desktop • Active",
                pending_transform=pending_transform,
            )
            return True, payload

        with self._lock:
            is_idle = self._status == "idle"
        if not is_idle:
            return False, self.get_status_payload()

        badge = context_badge or (f"{pending_transform} • Dashboard" if pending_transform else "Dashboard • Local")
        payload = await self.set_state_and_broadcast(
            "recording",
            context_badge=badge,
            pending_transform=pending_transform,
        )
        return True, payload

    async def stop_dictation(self) -> tuple[bool, dict[str, Any]]:
        coord = self.coordinator
        if coord is not None:
            stopped = bool(coord.stop_dictation())
            if not stopped:
                return False, self.get_status_payload()
            payload = await self.set_state_and_broadcast("processing")
            return True, payload

        with self._lock:
            is_recording = self._status == "recording"
        if not is_recording:
            return False, self.get_status_payload()

        await self.set_state_and_broadcast("processing")
        payload = await self.set_state_and_broadcast("idle", clear_pending=True)
        return True, payload

    async def cancel_dictation(self) -> dict[str, Any]:
        coord = self.coordinator
        if coord is not None:
            coord.cancel_dictation()
        return await self.set_state_and_broadcast("idle", context_badge="", clear_pending=True)


# Singleton hub shared across FastAPI routes and optional desktop tray bridge
ws_hub = DaemonStateHub()
