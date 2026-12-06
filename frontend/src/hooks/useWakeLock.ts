import { useCallback, useEffect, useRef, useState } from 'react';

const KEEP_AWAKE_STORAGE_KEY = 'xoprose.mobile.keepAwake';
const LEGACY_KEEP_AWAKE_STORAGE_KEY = 'xoflow.mobile.keepAwake';

interface WakeLockSentinelLike {
  released: boolean;
  release: () => Promise<void>;
  addEventListener?: (type: string, listener: () => void) => void;
  removeEventListener?: (type: string, listener: () => void) => void;
}

interface WakeLockNavigator {
  wakeLock?: {
    request: (type: 'screen') => Promise<WakeLockSentinelLike>;
  };
}

function readInitialPreference(): boolean {
  try {
    const stored =
      window.localStorage.getItem(KEEP_AWAKE_STORAGE_KEY) ??
      window.localStorage.getItem(LEGACY_KEEP_AWAKE_STORAGE_KEY);
    return stored === null ? true : stored === 'true';
  } catch {
    return true;
  }
}

export interface UseWakeLockReturn {
  supported: boolean;
  active: boolean;
  keepAwakeEnabled: boolean;
  setKeepAwakeEnabled: (next: boolean) => void;
}

/**
 * Manages the Screen Wake Lock API (`navigator.wakeLock`) so phone screens stay
 * awake during hands-free Remote Mic or Standalone BYOK dictation sessions.
 */
export function useWakeLock(forceActive = false): UseWakeLockReturn {
  const supported =
    typeof navigator !== 'undefined' &&
    Boolean((navigator as unknown as WakeLockNavigator).wakeLock?.request);

  const [keepAwakeEnabled, setKeepAwakeState] = useState<boolean>(readInitialPreference);
  const [active, setActive] = useState<boolean>(false);
  const sentinelRef = useRef<WakeLockSentinelLike | null>(null);
  const shouldHold = keepAwakeEnabled || forceActive;

  const releaseLock = useCallback(async () => {
    const current = sentinelRef.current;
    sentinelRef.current = null;
    setActive(false);
    if (current && !current.released) {
      try {
        await current.release();
      } catch {
        // Ignore release race conditions
      }
    }
  }, []);

  const acquireLock = useCallback(async () => {
    if (!supported || typeof document === 'undefined' || document.visibilityState !== 'visible') {
      return;
    }
    if (sentinelRef.current && !sentinelRef.current.released) {
      setActive(true);
      return;
    }
    try {
      const nav = navigator as unknown as WakeLockNavigator;
      const sentinel = await nav.wakeLock!.request('screen');
      sentinelRef.current = sentinel;
      setActive(!sentinel.released);
      sentinel.addEventListener?.('release', () => {
        if (sentinelRef.current === sentinel) {
          sentinelRef.current = null;
          setActive(false);
        }
      });
    } catch {
      // Browser may decline wakeLock if battery saver is active or tab lacks gesture
      setActive(false);
    }
  }, [supported]);

  useEffect(() => {
    if (!supported) return;

    if (shouldHold) {
      void acquireLock();
    } else {
      void releaseLock();
    }

    const handleVisibility = () => {
      if (document.visibilityState === 'visible' && shouldHold) {
        void acquireLock();
      }
    };

    document.addEventListener('visibilitychange', handleVisibility);
    return () => {
      document.removeEventListener('visibilitychange', handleVisibility);
    };
  }, [acquireLock, releaseLock, shouldHold, supported]);

  useEffect(() => {
    return () => {
      void releaseLock();
    };
  }, [releaseLock]);

  const setKeepAwakeEnabled = useCallback((next: boolean) => {
    setKeepAwakeState(next);
    try {
      window.localStorage.setItem(KEEP_AWAKE_STORAGE_KEY, String(next));
    } catch {
      // ignore storage quota errors
    }
  }, []);

  return {
    supported,
    active,
    keepAwakeEnabled,
    setKeepAwakeEnabled,
  };
}
