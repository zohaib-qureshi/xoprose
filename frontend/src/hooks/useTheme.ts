import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../lib/api';
import type { ThemePreference } from '../types/api';

const STORAGE_KEY = 'xoprose.theme';
const LEGACY_STORAGE_KEY = 'xoflow.theme';

function isValidTheme(raw: unknown): raw is ThemePreference {
  return raw === 'light' || raw === 'dark' || raw === 'system';
}

function resolveEffectiveDark(pref: ThemePreference): boolean {
  if (pref === 'dark') return true;
  if (pref === 'light') return false;
  if (typeof window !== 'undefined' && typeof window.matchMedia === 'function') {
    return window.matchMedia('(prefers-color-scheme: dark)').matches;
  }
  return false;
}

function readStoredTheme(): ThemePreference {
  try {
    const stored =
      window.localStorage.getItem(STORAGE_KEY) ?? window.localStorage.getItem(LEGACY_STORAGE_KEY);
    if (isValidTheme(stored)) {
      return stored;
    }
  } catch {
    // ignore storage restrictions
  }
  return 'light';
}

function applyThemeToDocument(theme: ThemePreference): boolean {
  const isDark = resolveEffectiveDark(theme);
  const root = document.documentElement;
  if (isDark) {
    root.classList.add('dark');
    root.style.colorScheme = 'dark';
  } else {
    root.classList.remove('dark');
    root.style.colorScheme = 'light';
  }
  try {
    window.localStorage.setItem(STORAGE_KEY, theme);
  } catch {
    // ignore
  }
  return isDark;
}

export interface UseThemeReturn {
  theme: ThemePreference;
  isDark: boolean;
  setTheme: (next: ThemePreference, options?: { syncBackend?: boolean }) => void;
  toggleTheme: () => void;
  applyExternalTheme: (rawTheme: string | undefined, options?: { onlyIfUntouched?: boolean }) => void;
}

export function useTheme(): UseThemeReturn {
  const userInteractedRef = useRef<boolean>(false);

  const [theme, setThemeState] = useState<ThemePreference>(() => {
    const initial = readStoredTheme();
    applyThemeToDocument(initial);
    return initial;
  });

  const [isDark, setIsDark] = useState<boolean>(() => resolveEffectiveDark(theme));

  // Keep effective dark mode in sync with OS preference when theme === 'system'
  useEffect(() => {
    setIsDark(applyThemeToDocument(theme));
    if (theme !== 'system' || typeof window.matchMedia !== 'function') {
      return;
    }
    const mq = window.matchMedia('(prefers-color-scheme: dark)');
    const handleChange = () => {
      setIsDark(applyThemeToDocument('system'));
    };
    mq.addEventListener('change', handleChange);
    return () => mq.removeEventListener('change', handleChange);
  }, [theme]);

  // Hydrate persisted theme preference from SQLite backend on startup
  useEffect(() => {
    let active = true;
    void api
      .getSettings()
      .then((settings) => {
        if (!active || userInteractedRef.current) return;
        const remote = settings.theme;
        if (isValidTheme(remote)) {
          setThemeState(remote);
          setIsDark(applyThemeToDocument(remote));
        }
      })
      .catch(() => {
        // Keep localStorage fallback when offline
      });
    return () => {
      active = false;
    };
  }, []);

  const setTheme = useCallback(
    (next: ThemePreference, options?: { syncBackend?: boolean }) => {
      userInteractedRef.current = true;
      setThemeState(next);
      setIsDark(applyThemeToDocument(next));
      if (options?.syncBackend !== false) {
        void api.patchSettings({ theme: next }).catch(() => {
          // Persisted locally even if backend is temporarily offline
        });
      }
    },
    [],
  );

  const toggleTheme = useCallback(() => {
    setTheme(isDark ? 'light' : 'dark', { syncBackend: true });
  }, [isDark, setTheme]);

  const applyExternalTheme = useCallback(
    (rawTheme: string | undefined, options?: { onlyIfUntouched?: boolean }) => {
      if (options?.onlyIfUntouched && userInteractedRef.current) {
        return;
      }
      if (isValidTheme(rawTheme)) {
        setThemeState(rawTheme);
        setIsDark(applyThemeToDocument(rawTheme));
      }
    },
    [],
  );

  return {
    theme,
    isDark,
    setTheme,
    toggleTheme,
    applyExternalTheme,
  };
}
