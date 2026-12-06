import { useCallback, useEffect, useRef, useState } from 'react';
import { api, resolveWsUrl } from '../lib/api';
import type {
  ConnectionState,
  DaemonStatusPayload,
  HistoryEntry,
  SettingsMap,
  WsEventMessage,
} from '../types/api';

export const DEFAULT_STATUS: DaemonStatusPayload = {
  status: 'idle',
  context_badge: '',
  audio_levels: [0, 0, 0, 0, 0, 0, 0, 0, 0],
  pending_transform: null,
  engine: 'hybrid',
  configured_engine: 'hybrid',
  local_whisper_model: 'base',
  local_only_mode: false,
  context_awareness: true,
  languages: ['en-GB', 'ur'],
  hotkey: 'ctrl+win',
  hotkey_mode: 'push_to_talk',
  theme: 'light',
  usage_tier: 'unlimited',
  connected_clients: 0,
  coordinator_attached: false,
  last_dictation: null,
  updated_at: '',
};

export interface UseDaemonSocketOptions {
  onStatusSnapshot?: (status: DaemonStatusPayload) => void;
  onSettingsUpdated?: (settings: SettingsMap, updatedKeys: string[]) => void;
  onDataChanged?: (entity: string, action: string, id: number | null) => void;
  onDictationCompleted?: (entry: HistoryEntry) => void;
}

export interface UseDaemonSocketReturn {
  connectionState: ConnectionState;
  daemon: DaemonStatusPayload;
  lastEventAt: string | null;
  startDictation: () => Promise<void>;
  stopDictation: () => Promise<void>;
  cancelDictation: () => Promise<void>;
  reconnect: () => void;
}

export function useDaemonSocket(options?: UseDaemonSocketOptions): UseDaemonSocketReturn {
  const [connectionState, setConnectionState] = useState<ConnectionState>('connecting');
  const [daemon, setDaemon] = useState<DaemonStatusPayload>(DEFAULT_STATUS);
  const [lastEventAt, setLastEventAt] = useState<string | null>(null);

  const callbacksRef = useRef<UseDaemonSocketOptions | undefined>(options);
  callbacksRef.current = options;

  const wsRef = useRef<WebSocket | null>(null);
  const reconnectTimerRef = useRef<number | null>(null);
  const uiGraceTimerRef = useRef<number | null>(null);
  const pingTimerRef = useRef<number | null>(null);
  const attemptRef = useRef<number>(0);
  const disposedRef = useRef<boolean>(false);

  const clearTimers = useCallback(() => {
    if (reconnectTimerRef.current !== null) {
      window.clearTimeout(reconnectTimerRef.current);
      reconnectTimerRef.current = null;
    }
    if (uiGraceTimerRef.current !== null) {
      window.clearTimeout(uiGraceTimerRef.current);
      uiGraceTimerRef.current = null;
    }
    if (pingTimerRef.current !== null) {
      window.clearInterval(pingTimerRef.current);
      pingTimerRef.current = null;
    }
  }, []);

  const connect = useCallback(() => {
    if (disposedRef.current) return;

    clearTimers();
    if (wsRef.current && wsRef.current.readyState <= WebSocket.OPEN) {
      try {
        wsRef.current.close();
      } catch {
        // ignore
      }
    }

    setConnectionState((prev) =>
      prev === 'connected' && attemptRef.current <= 1
        ? prev
        : attemptRef.current >= 4
          ? 'disconnected'
          : attemptRef.current > 0
            ? 'reconnecting'
            : 'connecting',
    );

    let socket: WebSocket;
    try {
      socket = new WebSocket(resolveWsUrl());
    } catch {
      setConnectionState('disconnected');
      return;
    }

    wsRef.current = socket;

    socket.onopen = () => {
      if (disposedRef.current || wsRef.current !== socket) return;
      attemptRef.current = 0;
      setConnectionState('connected');

      pingTimerRef.current = window.setInterval(() => {
        if (wsRef.current === socket && socket.readyState === WebSocket.OPEN) {
          socket.send(JSON.stringify({ type: 'ping' }));
        }
      }, 15000);
    };

    socket.onmessage = (event: MessageEvent<string>) => {
      if (disposedRef.current || wsRef.current !== socket) return;
      try {
        const msg = JSON.parse(event.data) as WsEventMessage;
        if (msg.timestamp) {
          setLastEventAt(msg.timestamp);
        }

        switch (msg.type) {
          case 'status_snapshot': {
            const payload = msg.payload as unknown as DaemonStatusPayload;
            if (payload && typeof payload.status === 'string') {
              setDaemon((prev) => ({ ...prev, ...payload }));
              callbacksRef.current?.onStatusSnapshot?.(payload);
            }
            break;
          }
          case 'daemon_status': {
            const payload = msg.payload as unknown as DaemonStatusPayload;
            if (payload && typeof payload.status === 'string') {
              setDaemon((prev) => ({ ...prev, ...payload }));
            }
            break;
          }
          case 'audio_levels': {
            const levels = msg.payload?.levels;
            if (Array.isArray(levels)) {
              setDaemon((prev) => ({
                ...prev,
                audio_levels: levels.map((n) => Number(n) || 0),
              }));
            }
            break;
          }
          case 'dictation_completed': {
            const entry = msg.payload?.entry as HistoryEntry | undefined;
            if (entry) {
              setDaemon((prev) => ({ ...prev, last_dictation: entry }));
              callbacksRef.current?.onDictationCompleted?.(entry);
            }
            break;
          }
          case 'settings_updated': {
            const settings = msg.payload?.settings as SettingsMap | undefined;
            const keys = (msg.payload?.updated_keys as string[] | undefined) ?? [];
            if (settings) {
              callbacksRef.current?.onSettingsUpdated?.(settings, keys);
            }
            break;
          }
          case 'data_changed': {
            const entity = String(msg.payload?.entity ?? '');
            const action = String(msg.payload?.action ?? '');
            const id =
              typeof msg.payload?.id === 'number' ? msg.payload.id : null;
            callbacksRef.current?.onDataChanged?.(entity, action, id);
            break;
          }
          case 'pong':
            break;
        }
      } catch {
        // Ignore malformed payloads
      }
    };

    socket.onerror = () => {
      // onclose handles reconnect cleanly
    };

    socket.onclose = () => {
      if (disposedRef.current || wsRef.current !== socket) return;
      clearTimers();
      attemptRef.current += 1;
      const delayMs = Math.min(10000, 1000 * Math.pow(2, Math.min(attemptRef.current - 1, 3)));
      // Avoid flashing "Reconnecting" on brief 1-2s background/wakeups; show it if still down after 1.5s,
      // and transition to "disconnected" (Offline) after 4 failed attempts while still retrying in background.
      if (attemptRef.current >= 4) {
        setConnectionState('disconnected');
      } else if (attemptRef.current >= 2) {
        setConnectionState('reconnecting');
      } else {
        uiGraceTimerRef.current = window.setTimeout(() => {
          if (!disposedRef.current && wsRef.current?.readyState !== WebSocket.OPEN) {
            setConnectionState('reconnecting');
          }
        }, 1500);
      }
      reconnectTimerRef.current = window.setTimeout(() => {
        connect();
      }, delayMs);
    };
  }, [clearTimers]);

  useEffect(() => {
    disposedRef.current = false;
    // Hydrate initial status over HTTP as a fast fallback if WS takes a tick
    void api
      .getStatus()
      .then((status) => {
        if (!disposedRef.current) {
          setDaemon(status);
        }
      })
      .catch(() => {
        // WS reconnect loop will keep trying
      });

    connect();

    const wakeReconnect = () => {
      if (disposedRef.current) return;
      if (document.visibilityState === 'hidden') return;
      const ws = wsRef.current;
      if (!ws || ws.readyState === WebSocket.CLOSED || ws.readyState === WebSocket.CLOSING) {
        attemptRef.current = 0;
        connect();
      }
    };

    window.addEventListener('focus', wakeReconnect);
    window.addEventListener('online', wakeReconnect);
    document.addEventListener('visibilitychange', wakeReconnect);

    return () => {
      disposedRef.current = true;
      window.removeEventListener('focus', wakeReconnect);
      window.removeEventListener('online', wakeReconnect);
      document.removeEventListener('visibilitychange', wakeReconnect);
      clearTimers();
      if (wsRef.current) {
        try {
          wsRef.current.close();
        } catch {
          // ignore
        }
        wsRef.current = null;
      }
    };
  }, [clearTimers, connect]);

  const startDictation = useCallback(async () => {
    try {
      const res = await api.startDictation();
      setDaemon(res.status);
    } catch {
      // Backend temporarily unavailable; WS reconnect badge reflects status
    }
  }, []);

  const stopDictation = useCallback(async () => {
    try {
      const res = await api.stopDictation();
      setDaemon(res.status);
    } catch {
      // Backend temporarily unavailable
    }
  }, []);

  const cancelDictation = useCallback(async () => {
    try {
      const res = await api.cancelDictation();
      setDaemon(res.status);
    } catch {
      // Backend temporarily unavailable
    }
  }, []);

  const reconnect = useCallback(() => {
    attemptRef.current = 0;
    connect();
  }, [connect]);

  return {
    connectionState,
    daemon,
    lastEventAt,
    startDictation,
    stopDictation,
    cancelDictation,
    reconnect,
  };
}
