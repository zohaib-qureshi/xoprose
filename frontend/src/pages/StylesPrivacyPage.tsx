import { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  Layers,
  Lock,
  ShieldCheck,
  Wand2,
  X,
} from 'lucide-react';
import { api } from '../lib/api';
import type {
  ConnectionState,
  DaemonStatusPayload,
  SettingsMap,
  StyleModeCreateRequest,
  StyleModeItem,
  StyleModeUpdateRequest,
  TransformCreateRequest,
  TransformItem,
  TransformUpdateRequest,
} from '../types/api';
import { StyleModesSection } from '../components/styles/StyleModesSection';
import { TransformsSection } from '../components/styles/TransformsSection';
import { PrivacyBlocklistSection } from '../components/styles/PrivacyBlocklistSection';

export interface StylesPrivacyPageProps {
  daemon: DaemonStatusPayload;
  connectionState: ConnectionState;
  syncRevision: number;
}

export function StylesPrivacyPage({
  daemon,
  connectionState,
  syncRevision,
}: StylesPrivacyPageProps) {
  const [modes, setModes] = useState<StyleModeItem[]>([]);
  const [transforms, setTransforms] = useState<TransformItem[]>([]);
  const [settings, setSettings] = useState<SettingsMap>({});

  const [isInitialLoading, setIsInitialLoading] = useState<boolean>(true);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [toastMessage, setToastMessage] = useState<string | null>(null);

  const hasLoadedRef = useRef<boolean>(false);
  const toastTimerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (toastTimerRef.current !== null) window.clearTimeout(toastTimerRef.current);
    };
  }, []);

  const showToast = useCallback((message: string) => {
    setToastMessage(message);
    if (toastTimerRef.current !== null) window.clearTimeout(toastTimerRef.current);
    toastTimerRef.current = window.setTimeout(() => {
      setToastMessage(null);
    }, 3000);
  }, []);

  const fetchAllData = useCallback(async (isInitial: boolean) => {
    if (isInitial) {
      setIsInitialLoading(true);
      setErrorBanner(null);
    }

    try {
      const [modesRes, transformsRes, settingsRes] = await Promise.all([
        api.getModes(),
        api.getTransforms(),
        api.getSettings(),
      ]);
      setModes(modesRes.items);
      setTransforms(transformsRes.items);
      setSettings(settingsRes);
      hasLoadedRef.current = true;
      if (isInitial) {
        setErrorBanner(null);
      }
    } catch (err) {
      if (isInitial || !hasLoadedRef.current) {
        setErrorBanner(
          err instanceof Error
            ? err.message
            : 'Unable to load Style Modes, Transforms, and Privacy settings.',
        );
      }
    } finally {
      if (isInitial) {
        setIsInitialLoading(false);
      }
    }
  }, []);

  // Concurrent load on mount + silent background refresh on WebSocket syncRevision
  useEffect(() => {
    void fetchAllData(!hasLoadedRef.current);
  }, [fetchAllData, syncRevision]);

  const handleCreateMode = useCallback(
    async (payload: StyleModeCreateRequest): Promise<StyleModeItem> => {
      const created = await api.createMode(payload);
      setModes((prev) => [...prev, created]);
      setErrorBanner(null);
      showToast(`Created style mode "${created.name}".`);
      return created;
    },
    [showToast],
  );

  const handleUpdateMode = useCallback(
    async (id: number, payload: StyleModeUpdateRequest): Promise<StyleModeItem> => {
      const updated = await api.updateMode(id, payload);
      setModes((prev) => prev.map((m) => (m.id === id ? updated : m)));
      setErrorBanner(null);
      showToast(`Updated "${updated.name}".`);
      return updated;
    },
    [showToast],
  );

  const handleDeleteMode = useCallback(
    async (id: number): Promise<void> => {
      await api.deleteMode(id);
      setModes((prev) => prev.filter((m) => m.id !== id));
      setErrorBanner(null);
      showToast('Style mode deleted.');
    },
    [showToast],
  );

  const handleCreateTransform = useCallback(
    async (payload: TransformCreateRequest): Promise<TransformItem> => {
      const created = await api.createTransform(payload);
      setTransforms((prev) => [...prev, created]);
      setErrorBanner(null);
      showToast(`Created transform "${created.name}".`);
      return created;
    },
    [showToast],
  );

  const handleUpdateTransform = useCallback(
    async (id: number, payload: TransformUpdateRequest): Promise<TransformItem> => {
      const updated = await api.updateTransform(id, payload);
      setTransforms((prev) => prev.map((t) => (t.id === id ? updated : t)));
      setErrorBanner(null);
      showToast(`Updated transform "${updated.name}".`);
      return updated;
    },
    [showToast],
  );

  const handleDeleteTransform = useCallback(
    async (id: number): Promise<void> => {
      await api.deleteTransform(id);
      setTransforms((prev) => prev.filter((t) => t.id !== id));
      setErrorBanner(null);
      showToast('Custom transform deleted.');
    },
    [showToast],
  );

  const handlePatchSettings = useCallback(
    async (updates: Partial<SettingsMap>): Promise<void> => {
      try {
        const res = await api.patchSettings(updates);
        setSettings(res.settings);
        setErrorBanner(null);
        // Keep transforms/settings synced if auto_apply_transform or privacy changed
        if (res.updated_keys.includes('auto_apply_transform')) {
          const val = String(res.settings.auto_apply_transform ?? '');
          showToast(
            val
              ? `Auto-apply set to "${val}".`
              : 'Auto-apply turned off (Standard Cleanup).',
          );
        } else if (res.updated_keys.includes('privacy_blocklist')) {
          showToast('Privacy Blocklist updated.');
        } else if (res.updated_keys.includes('local_only_mode')) {
          showToast(
            res.settings.local_only_mode
              ? '100% Local-Only Mode enabled.'
              : '100% Local-Only Mode disabled.',
          );
        } else {
          showToast('Cleanup & privacy preferences saved.');
        }
      } catch (err) {
        setErrorBanner(err instanceof Error ? err.message : 'Failed to save settings.');
        throw err;
      }
    },
    [showToast],
  );

  const blockedCount = Array.isArray(settings.privacy_blocklist)
    ? settings.privacy_blocklist.length
    : 0;

  return (
    <div className="mx-auto w-full max-w-5xl space-y-6" data-testid="styles-privacy-page">
      {/* Editorial Header */}
      <header className="flex flex-col justify-between gap-5 border-b border-[var(--xo-border)] pb-6 lg:flex-row lg:items-end">
        <div className="space-y-2.5">
          <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--xo-ink-muted)]">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-teal-700/20 bg-[var(--xo-accent-soft)] px-2.5 py-0.5 font-medium text-teal-800 dark:border-teal-400/25 dark:text-teal-300">
              <ShieldCheck className="h-3.5 w-3.5" />
              <span>Situational Styles · Local-First Privacy</span>
            </span>
            <span aria-hidden="true">·</span>
            <span data-testid="styles-modes-count">
              {modes.length} {modes.length === 1 ? 'mode' : 'modes'}
            </span>
            <span aria-hidden="true">·</span>
            <span data-testid="styles-transforms-count">
              {transforms.length} {transforms.length === 1 ? 'transform' : 'transforms'}
            </span>
            <span aria-hidden="true">·</span>
            <span data-testid="styles-blocklist-count">
              {blockedCount} blocked {blockedCount === 1 ? 'keyword' : 'keywords'}
            </span>
            <span aria-hidden="true">·</span>
            <span className="capitalize">{connectionState}</span>
          </div>

          <h1 className="font-serif text-[28px] leading-[1.15] font-medium tracking-[-0.02em] text-[var(--xo-ink)] sm:text-[32px]">
            Styles &amp; Privacy
          </h1>

          <p className="max-w-2xl text-sm leading-relaxed text-[var(--xo-ink-muted)]">
            Shape writing tone per app in{' '}
            <span className="font-medium text-[var(--xo-ink)]">English (British)</span> and{' '}
            <span className="font-medium text-[var(--xo-ink)]" dir="rtl">
              اردو
            </span>
            , preview 1-hotkey Transforms live, and enforce local-only rules on sensitive apps.
          </p>
        </div>

        {/* Quick Section Anchor Pills */}
        <nav
          aria-label="Page sections"
          className="flex shrink-0 flex-wrap items-center gap-2"
        >
          <a
            href="#style-modes"
            className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-xs font-medium text-[var(--xo-ink)] transition hover:border-teal-700/40"
          >
            <Layers className="h-3.5 w-3.5 text-teal-700 dark:text-teal-300" />
            <span>Style Modes</span>
          </a>
          <a
            href="#transforms"
            className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-xs font-medium text-[var(--xo-ink)] transition hover:border-teal-700/40"
          >
            <Wand2 className="h-3.5 w-3.5 text-teal-700 dark:text-teal-300" />
            <span>Transforms</span>
          </a>
          <a
            href="#privacy-blocklist"
            className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-xs font-medium text-[var(--xo-ink)] transition hover:border-teal-700/40"
          >
            <Lock className="h-3.5 w-3.5 text-teal-700 dark:text-teal-300" />
            <span>Privacy Blocklist</span>
          </a>
        </nav>
      </header>

      {/* Dismissible Toast Banner */}
      {toastMessage && (
        <div
          role="status"
          data-testid="styles-toast"
          className="flex items-center justify-between gap-2 rounded-xl border border-teal-700/25 bg-[var(--xo-accent-soft)] px-4 py-2.5 text-xs font-medium text-teal-900 dark:border-teal-400/25 dark:text-teal-200"
        >
          <span>{toastMessage}</span>
          <button
            type="button"
            onClick={() => setToastMessage(null)}
            aria-label="Dismiss notification"
            className="rounded p-0.5 opacity-70 hover:opacity-100"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Dismissible Error Banner */}
      {errorBanner && (
        <div
          role="alert"
          data-testid="styles-error-banner"
          className="flex items-center justify-between gap-3 rounded-2xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-700 dark:text-rose-300"
        >
          <div className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{errorBanner}</span>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => void fetchAllData(true)}
              className="rounded-xl border border-rose-500/30 bg-[var(--xo-surface)] px-3 py-1 text-xs font-medium text-[var(--xo-ink)]"
            >
              Retry
            </button>
            <button
              type="button"
              onClick={() => setErrorBanner(null)}
              aria-label="Dismiss error"
              className="rounded p-1 opacity-75 hover:opacity-100"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      )}

      {/* Initial Loading Skeleton vs Live Sections */}
      {isInitialLoading ? (
        <div className="space-y-5" aria-busy="true" data-testid="styles-loading-skeleton">
          <div className="h-72 animate-pulse rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)]" />
          <div className="h-80 animate-pulse rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)]" />
          <div className="h-56 animate-pulse rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)]" />
        </div>
      ) : (
        <div className="space-y-6">
          <StyleModesSection
            modes={modes}
            settings={settings}
            onCreateMode={handleCreateMode}
            onUpdateMode={handleUpdateMode}
            onDeleteMode={handleDeleteMode}
            onPatchSettings={handlePatchSettings}
            onError={setErrorBanner}
          />

          <TransformsSection
            transforms={transforms}
            modes={modes}
            settings={settings}
            onCreateTransform={handleCreateTransform}
            onUpdateTransform={handleUpdateTransform}
            onDeleteTransform={handleDeleteTransform}
            onPatchSettings={handlePatchSettings}
            onError={setErrorBanner}
          />

          <PrivacyBlocklistSection
            settings={settings}
            daemon={daemon}
            onPatchSettings={handlePatchSettings}
            onError={setErrorBanner}
          />
        </div>
      )}
    </div>
  );
}
