import { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  Cpu,
  Database,
  Eye,
  EyeOff,
  Globe,
  KeyRound,
  Keyboard,
  Lock,
  Mic,
  Monitor,
  Moon,
  RefreshCw,
  Shield,
  Sliders,
  Sparkles,
  Sun,
  Trash2,
  Volume2,
} from 'lucide-react';
import { api } from '../lib/api';
import type { PageId } from '../hooks/useRoute';
import type {
  ApiKeyTestResponse,
  AudioDevice,
  ConnectionState,
  DaemonStatusPayload,
  HealthResponse,
  SettingsMap,
  ThemePreference,
} from '../types/api';

export interface SettingsPageProps {
  daemon: DaemonStatusPayload;
  connectionState: ConnectionState;
  health: HealthResponse | null;
  syncRevision: number;
  theme: ThemePreference;
  onSetTheme: (next: ThemePreference) => void;
  onNavigate: (page: PageId) => void;
}

type SettingsTabId = 'general' | 'system' | 'engines' | 'privacy';

const HOTKEY_PRESETS: Array<{ label: string; value: string }> = [
  { label: 'Ctrl + Win (Default)', value: 'ctrl+win' },
  { label: 'Ctrl + Shift + Space', value: 'ctrl+shift+space' },
  { label: 'Alt + Space', value: 'alt+space' },
  { label: 'F9', value: 'f9' },
];

const LANGUAGE_OPTIONS: Array<{ code: string; label: string; native: string }> = [
  { code: 'en-GB', label: 'English (British)', native: 'UK' },
  { code: 'ur', label: 'Urdu', native: 'اردو' },
  { code: 'en-US', label: 'English (US)', native: 'US' },
  { code: 'ar', label: 'Arabic', native: 'العربية' },
  { code: 'hi', label: 'Hindi', native: 'हिन्दी' },
  { code: 'fr', label: 'French', native: 'Français' },
  { code: 'de', label: 'German', native: 'Deutsch' },
  { code: 'es', label: 'Spanish', native: 'Español' },
];

const ENGINE_OPTIONS: Array<{ value: string; label: string; hint: string }> = [
  { value: 'hybrid', label: 'Hybrid', hint: 'Cloud BYOK + automatic local fallback' },
  { value: 'local', label: 'Local', hint: '100% offline on-device processing' },
  { value: 'groq', label: 'Groq', hint: 'Ultra-fast Whisper / GPT-OSS BYOK' },
  { value: 'grok', label: 'Grok (xAI)', hint: 'xAI Grok LLM cleanup & transforms BYOK' },
  { value: 'gemini', label: 'Gemini', hint: 'Multimodal Google Gemini BYOK' },
  { value: 'openai', label: 'OpenAI', hint: 'OpenAI Whisper / GPT BYOK' },
];

const WHISPER_MODELS: Array<{ value: string; label: string; hint: string }> = [
  { value: 'base', label: 'Base (Fast)', hint: '~140 MB · Multilingual int8 CPU' },
  { value: 'small', label: 'Small (Balanced)', hint: '~460 MB · Higher Urdu & accent accuracy' },
  { value: 'turbo', label: 'Turbo (Best)', hint: '~1.5 GB · Highest local multilingual quality' },
];

const ZOOM_OPTIONS = [90, 100, 110, 125];

const RETENTION_OPTIONS: Array<{ value: number; label: string }> = [
  { value: 0, label: 'Keep forever' },
  { value: 7, label: '7 days' },
  { value: 30, label: '30 days' },
  { value: 90, label: '90 days' },
];

interface ToggleRowProps {
  id: string;
  label: string;
  description: string;
  checked: boolean;
  disabled?: boolean;
  onToggle: (next: boolean) => void;
}

function ToggleRow({
  id,
  label,
  description,
  checked,
  disabled = false,
  onToggle,
}: ToggleRowProps) {
  return (
    <div className="flex items-start justify-between gap-4 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-muted)]/45 px-4 py-3.5">
      <div className="min-w-0">
        <label
          htmlFor={id}
          className="block cursor-pointer text-sm font-medium text-[var(--xo-ink)]"
        >
          {label}
        </label>
        <p className="mt-0.5 text-xs leading-relaxed text-[var(--xo-ink-muted)]">{description}</p>
      </div>
      <button
        id={id}
        type="button"
        role="switch"
        aria-checked={checked}
        disabled={disabled}
        onClick={() => onToggle(!checked)}
        className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full border transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--xo-accent)] ${
          checked
            ? 'border-[var(--xo-accent)] bg-[var(--xo-accent)]'
            : 'border-[var(--xo-border)] bg-[var(--xo-surface)]'
        } ${disabled ? 'cursor-not-allowed opacity-50' : ''}`}
      >
        <span
          className={`inline-block h-4 w-4 transform rounded-full bg-white shadow-sm transition-transform ${
            checked ? 'translate-x-5' : 'translate-x-1'
          }`}
        />
      </button>
    </div>
  );
}

export function SettingsPage({
  daemon,
  connectionState,
  health,
  syncRevision,
  theme,
  onSetTheme,
  onNavigate,
}: SettingsPageProps) {
  const [activeTab, setActiveTab] = useState<SettingsTabId>('general');
  const [settings, setSettings] = useState<SettingsMap>({});
  const [audioDevices, setAudioDevices] = useState<AudioDevice[]>([]);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isRefreshingDevices, setIsRefreshingDevices] = useState<boolean>(false);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [toastMessage, setToastMessage] = useState<string | null>(null);

  // Controlled inputs for hotkey & BYOK keys
  const [hotkeyDraft, setHotkeyDraft] = useState<string>('ctrl+win');
  const [groqKeyDraft, setGroqKeyDraft] = useState<string>('');
  const [grokKeyDraft, setGrokKeyDraft] = useState<string>('');
  const [geminiKeyDraft, setGeminiKeyDraft] = useState<string>('');
  const [openaiKeyDraft, setOpenaiKeyDraft] = useState<string>('');
  const [visibleKeys, setVisibleKeys] = useState<Record<'groq' | 'grok' | 'gemini' | 'openai', boolean>>({
    groq: false,
    grok: false,
    gemini: false,
    openai: false,
  });
  const [testingProvider, setTestingProvider] = useState<'groq' | 'grok' | 'gemini' | 'openai' | null>(null);
  const [keyTestResults, setKeyTestResults] = useState<
    Partial<Record<'groq' | 'grok' | 'gemini' | 'openai', ApiKeyTestResponse>>
  >({});

  // Clear / prune history confirmation state
  const [confirmClearHistory, setConfirmClearHistory] = useState<boolean>(false);
  const [isClearingHistory, setIsClearingHistory] = useState<boolean>(false);
  const [isPruningHistory, setIsPruningHistory] = useState<boolean>(false);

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

  const loadSettingsAndDevices = useCallback(async (isInitial: boolean) => {
    if (isInitial) {
      setIsLoading(true);
      setErrorBanner(null);
    }
    try {
      const [settingsRes, devicesRes] = await Promise.all([
        api.getSettings(),
        api.getAudioDevices().catch(() => ({ devices: [], total: 0 })),
      ]);
      setSettings(settingsRes);
      setHotkeyDraft(String(settingsRes.hotkey || 'ctrl+win'));
      setGroqKeyDraft(String(settingsRes.groq_api_key || ''));
      setGrokKeyDraft(String(settingsRes.grok_api_key || ''));
      setGeminiKeyDraft(String(settingsRes.gemini_api_key || ''));
      setOpenaiKeyDraft(String(settingsRes.openai_api_key || ''));
      setAudioDevices(devicesRes.devices);
      hasLoadedRef.current = true;
    } catch (err) {
      if (isInitial || !hasLoadedRef.current) {
        setErrorBanner(err instanceof Error ? err.message : 'Failed to load settings.');
      }
    } finally {
      if (isInitial) {
        setIsLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    void loadSettingsAndDevices(!hasLoadedRef.current);
  }, [loadSettingsAndDevices, syncRevision]);

  const patchSetting = useCallback(
    async (updates: Partial<SettingsMap>, successMsg?: string) => {
      setErrorBanner(null);
      try {
        const res = await api.patchSettings(updates);
        setSettings(res.settings);
        if (typeof res.settings.hotkey === 'string') {
          setHotkeyDraft(res.settings.hotkey);
        }
        if (successMsg) {
          showToast(successMsg);
        }
      } catch (err) {
        setErrorBanner(err instanceof Error ? err.message : 'Unable to save setting.');
      }
    },
    [showToast],
  );

  const handleRefreshDevices = useCallback(async () => {
    setIsRefreshingDevices(true);
    try {
      const res = await api.getAudioDevices();
      setAudioDevices(res.devices);
      showToast(`Detected ${res.total} audio input ${res.total === 1 ? 'device' : 'devices'}.`);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : 'Failed to query audio devices.');
    } finally {
      setIsRefreshingDevices(false);
    }
  }, [showToast]);

  const handleToggleLanguage = useCallback(
    (code: string) => {
      const current = Array.isArray(settings.languages) ? settings.languages : ['en-GB', 'ur'];
      const exists = current.includes(code);
      if (exists && current.length <= 1) {
        setErrorBanner('At least one dictation language must remain active.');
        return;
      }
      const next = exists ? current.filter((c) => c !== code) : [...current, code];
      void patchSetting({ languages: next }, 'Updated dictation languages.');
    },
    [patchSetting, settings.languages],
  );

  const handleSaveAndTestKey = useCallback(
    async (provider: 'groq' | 'grok' | 'gemini' | 'openai', action: 'save' | 'test') => {
      const rawValue =
        provider === 'groq'
          ? groqKeyDraft
          : provider === 'grok'
            ? grokKeyDraft
            : provider === 'gemini'
              ? geminiKeyDraft
              : openaiKeyDraft;
      const trimmed = rawValue.trim();

      if (action === 'save') {
        await patchSetting(
          { [`${provider}_api_key`]: trimmed } as Partial<SettingsMap>,
          trimmed ? `Saved ${provider.toUpperCase()} API key locally.` : `Cleared ${provider.toUpperCase()} API key.`,
        );
        return;
      }

      setTestingProvider(provider);
      setErrorBanner(null);
      try {
        const result = await api.testApiKey({
          provider,
          api_key: trimmed || undefined,
        });
        setKeyTestResults((prev) => ({ ...prev, [provider]: result }));
        if (result.ok) {
          showToast(result.message);
        }
      } catch (err) {
        setErrorBanner(err instanceof Error ? err.message : `Failed to test ${provider} key.`);
      } finally {
        setTestingProvider(null);
      }
    },
    [geminiKeyDraft, grokKeyDraft, groqKeyDraft, openaiKeyDraft, patchSetting, showToast],
  );

  const handleClearHistory = useCallback(async () => {
    setIsClearingHistory(true);
    setErrorBanner(null);
    try {
      const res = await api.clearHistory();
      setConfirmClearHistory(false);
      showToast(`Cleared ${res.deleted} transcript${res.deleted === 1 ? '' : 's'} from local SQLite.`);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : 'Failed to clear history.');
    } finally {
      setIsClearingHistory(false);
    }
  }, [showToast]);

  const handlePruneHistory = useCallback(async () => {
    setIsPruningHistory(true);
    setErrorBanner(null);
    try {
      const days =
        typeof settings.history_retention_days === 'number' ? settings.history_retention_days : 0;
      const res = await api.pruneHistory(days);
      showToast(res.message);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : 'Failed to prune old history.');
    } finally {
      setIsPruningHistory(false);
    }
  }, [settings.history_retention_days, showToast]);

  const activeLanguages = Array.isArray(settings.languages) ? settings.languages : ['en-GB', 'ur'];
  const activeZoom = typeof settings.ui_zoom === 'number' ? settings.ui_zoom : 100;
  const activeRetention =
    typeof settings.history_retention_days === 'number' ? settings.history_retention_days : 0;
  const localOnlyMode = Boolean(settings.local_only_mode);
  const blocklistCount = Array.isArray(settings.privacy_blocklist)
    ? settings.privacy_blocklist.length
    : 0;

  const tabs: Array<{ id: SettingsTabId; label: string; icon: typeof Sliders }> = [
    { id: 'general', label: 'General', icon: Sliders },
    { id: 'system', label: 'System', icon: Monitor },
    { id: 'engines', label: 'Hybrid Engine & Cleanup', icon: Cpu },
    { id: 'privacy', label: 'Data & Privacy', icon: Shield },
  ];

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      {/* Header */}
      <header className="flex flex-col gap-4 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-6 shadow-sm sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-[var(--xo-accent-soft)] px-2.5 py-0.5 text-xs font-medium text-[var(--xo-accent-ink)]">
              <Sparkles className="h-3.5 w-3.5" />
              Live Reload Enabled
            </span>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface-muted)] px-2.5 py-0.5 text-xs text-[var(--xo-ink-muted)]">
              {connectionState === 'connected' ? 'WebSocket Synced' : connectionState}
            </span>
            {localOnlyMode && (
              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-xs font-medium text-emerald-700 dark:text-emerald-300">
                <Lock className="h-3 w-3" />
                100% Local-Only Active
              </span>
            )}
          </div>
          <h1 className="mt-2.5 font-serif text-[28px] leading-[1.15] font-medium tracking-[-0.02em] text-[var(--xo-ink)] sm:text-[32px]">
            Settings
          </h1>
          <p className="mt-1 text-sm text-[var(--xo-ink-muted)]">
            Configure hotkeys, British English & Urdu languages, audio devices, hybrid BYOK engines, and local privacy; changes apply immediately without restarting.
          </p>
        </div>

        <div className="shrink-0 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-muted)]/60 px-4 py-3 text-xs">
          <div className="font-medium text-[var(--xo-ink)]">Active Pipeline</div>
          <div className="mt-1 text-[var(--xo-ink-muted)]">
            Engine: <span className="font-semibold text-[var(--xo-ink)]">{daemon.engine}</span> ·{' '}
            Whisper: <span className="font-semibold text-[var(--xo-ink)]">{daemon.local_whisper_model}</span>
          </div>
          <div className="mt-0.5 text-[var(--xo-ink-muted)]">
            Hotkey: <code className="rounded bg-[var(--xo-surface)] px-1.5 py-0.5 text-[var(--xo-ink)]">{daemon.hotkey}</code>
          </div>
        </div>
      </header>

      {/* Banners */}
      {errorBanner && (
        <div
          role="alert"
          className="flex items-center gap-2.5 rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-700 dark:text-rose-300"
        >
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span className="flex-1">{errorBanner}</span>
          <button
            type="button"
            onClick={() => setErrorBanner(null)}
            className="text-xs font-medium underline"
          >
            Dismiss
          </button>
        </div>
      )}

      {toastMessage && (
        <div
          role="status"
          className="flex items-center gap-2.5 rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-700 dark:text-emerald-300"
        >
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{toastMessage}</span>
        </div>
      )}

      {/* Section Tabs */}
      <nav
        aria-label="Settings sections"
        className="flex flex-wrap gap-2 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-2 shadow-sm"
      >
        {tabs.map((tab) => {
          const Icon = tab.icon;
          const isActive = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              className={`inline-flex flex-1 items-center justify-center gap-2 rounded-xl px-4 py-2.5 text-sm font-medium transition-colors sm:flex-initial ${
                isActive
                  ? 'bg-[var(--xo-accent)] text-white shadow-sm'
                  : 'text-[var(--xo-ink-muted)] hover:bg-[var(--xo-surface-muted)] hover:text-[var(--xo-ink)]'
              }`}
            >
              <Icon className="h-4 w-4" />
              <span>{tab.label}</span>
            </button>
          );
        })}
      </nav>

      {isLoading ? (
        <div className="rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-10 text-center text-sm text-[var(--xo-ink-muted)]">
          Loading local settings…
        </div>
      ) : (
        <>
          {/* TAB 1: GENERAL */}
          {activeTab === 'general' && (
            <div className="space-y-6">
              {/* Hotkey & Mode */}
              <section className="rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-6 shadow-sm">
                <div className="flex items-center gap-2.5">
                  <Keyboard className="h-5 w-5 text-[var(--xo-accent)]" />
                  <h2 className="text-lg font-semibold text-[var(--xo-ink)]">Dictation Shortcut</h2>
                </div>
                <p className="mt-1 text-xs text-[var(--xo-ink-muted)]">
                  Default <code className="rounded bg-[var(--xo-surface-muted)] px-1 py-0.5">ctrl+win</code> intercepts without opening the Windows Start Menu.
                </p>

                <div className="mt-4 flex flex-wrap gap-2">
                  {HOTKEY_PRESETS.map((preset) => {
                    const active = (settings.hotkey || 'ctrl+win') === preset.value;
                    return (
                      <button
                        key={preset.value}
                        type="button"
                        onClick={() => {
                          setHotkeyDraft(preset.value);
                          void patchSetting({ hotkey: preset.value }, `Hotkey set to ${preset.value}.`);
                        }}
                        className={`rounded-xl border px-3 py-1.5 text-xs font-medium transition-colors ${
                          active
                            ? 'border-[var(--xo-accent)] bg-[var(--xo-accent-soft)] text-[var(--xo-accent-ink)]'
                            : 'border-[var(--xo-border)] bg-[var(--xo-surface-muted)]/60 text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]'
                        }`}
                      >
                        {preset.label}
                      </button>
                    );
                  })}
                </div>

                <div className="mt-4 grid gap-4 sm:grid-cols-2">
                  <div>
                    <label
                      htmlFor="hotkey-input"
                      className="block text-xs font-medium text-[var(--xo-ink-muted)]"
                    >
                      Custom Hotkey Combination
                    </label>
                    <div className="mt-1.5 flex gap-2">
                      <input
                        id="hotkey-input"
                        type="text"
                        value={hotkeyDraft}
                        onChange={(e) => setHotkeyDraft(e.target.value)}
                        placeholder="ctrl+win"
                        className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-canvas)] px-3 py-2 text-sm text-[var(--xo-ink)] focus:border-[var(--xo-accent)] focus:outline-none"
                      />
                      <button
                        type="button"
                        onClick={() => {
                          const trimmed = hotkeyDraft.trim();
                          if (!trimmed) {
                            setErrorBanner('Hotkey cannot be blank.');
                            return;
                          }
                          void patchSetting({ hotkey: trimmed }, `Hotkey updated to ${trimmed}.`);
                        }}
                        className="shrink-0 rounded-xl bg-[var(--xo-accent)] px-4 py-2 text-xs font-medium text-white hover:opacity-95"
                      >
                        Apply
                      </button>
                    </div>
                  </div>

                  <div>
                    <span className="block text-xs font-medium text-[var(--xo-ink-muted)]">
                      Trigger Mode
                    </span>
                    <div className="mt-1.5 grid grid-cols-1 gap-2 sm:grid-cols-3">
                      {[
                        { value: 'hybrid', label: 'Smart (Hold or 2× Tap)' },
                        { value: 'push_to_talk', label: 'Push-to-Talk (Hold)' },
                        { value: 'toggle', label: 'Toggle (Press Once)' },
                      ].map((modeOpt) => {
                        const active = (settings.hotkey_mode || 'push_to_talk') === modeOpt.value;
                        return (
                          <button
                            key={modeOpt.value}
                            type="button"
                            onClick={() =>
                              void patchSetting(
                                { hotkey_mode: modeOpt.value },
                                `Trigger mode set to ${modeOpt.label}.`,
                              )
                            }
                            className={`rounded-xl border px-3 py-2 text-xs font-medium transition-colors ${
                              active
                                ? 'border-[var(--xo-accent)] bg-[var(--xo-accent-soft)] text-[var(--xo-accent-ink)]'
                                : 'border-[var(--xo-border)] bg-[var(--xo-canvas)] text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]'
                            }`}
                          >
                            {modeOpt.label}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                </div>
              </section>

              {/* Microphone */}
              <section className="rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-6 shadow-sm">
                <div className="flex items-center justify-between gap-4">
                  <div className="flex items-center gap-2.5">
                    <Mic className="h-5 w-5 text-[var(--xo-accent)]" />
                    <div>
                      <h2 className="text-lg font-semibold text-[var(--xo-ink)]">Microphone</h2>
                      <p className="text-xs text-[var(--xo-ink-muted)]">
                        Choose Auto-detect or pin a specific Windows audio input device.
                      </p>
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => void handleRefreshDevices()}
                    disabled={isRefreshingDevices}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-muted)] px-3 py-1.5 text-xs font-medium text-[var(--xo-ink)] hover:bg-[var(--xo-surface-muted)]/80"
                  >
                    <RefreshCw className={`h-3.5 w-3.5 ${isRefreshingDevices ? 'animate-spin' : ''}`} />
                    Refresh
                  </button>
                </div>

                <div className="mt-4">
                  <label htmlFor="mic-select" className="sr-only">
                    Microphone Input Device
                  </label>
                  <select
                    id="mic-select"
                    value={String(settings.microphone_device || 'auto')}
                    onChange={(e) =>
                      void patchSetting(
                        { microphone_device: e.target.value },
                        'Microphone device updated.',
                      )
                    }
                    className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-canvas)] px-3.5 py-2.5 text-sm text-[var(--xo-ink)] focus:border-[var(--xo-accent)] focus:outline-none"
                  >
                    <option value="auto">Auto-detect (System Default Microphone)</option>
                    {audioDevices.map((dev) => (
                      <option key={dev.index} value={String(dev.index)}>
                        {dev.name} {dev.is_default ? '(System Default)' : ''} · {dev.channels}ch
                      </option>
                    ))}
                  </select>
                </div>
              </section>

              {/* My Languages */}
              <section className="rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-6 shadow-sm">
                <div className="flex items-center gap-2.5">
                  <Globe className="h-5 w-5 text-[var(--xo-accent)]" />
                  <div>
                    <h2 className="text-lg font-semibold text-[var(--xo-ink)]">My Languages</h2>
                    <p className="text-xs text-[var(--xo-ink-muted)]">
                      Multilingual by default: English (British) + Urdu (اردو) without restricting Whisper to English-only models.
                    </p>
                  </div>
                </div>

                <div className="mt-4 grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
                  {LANGUAGE_OPTIONS.map((lang) => {
                    const selected = activeLanguages.includes(lang.code);
                    return (
                      <button
                        key={lang.code}
                        type="button"
                        onClick={() => handleToggleLanguage(lang.code)}
                        aria-pressed={selected}
                        className={`flex items-center justify-between rounded-xl border px-3.5 py-2.5 text-left text-sm transition-colors ${
                          selected
                            ? 'border-[var(--xo-accent)] bg-[var(--xo-accent-soft)] text-[var(--xo-accent-ink)]'
                            : 'border-[var(--xo-border)] bg-[var(--xo-canvas)] text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]'
                        }`}
                      >
                        <div>
                          <div className="font-medium">{lang.label}</div>
                          <div className="text-xs opacity-75">{lang.code}</div>
                        </div>
                        <span className="text-xs font-semibold">{lang.native}</span>
                      </button>
                    );
                  })}
                </div>
              </section>

              {/* Appearance: Theme & UI Zoom */}
              <section className="rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-6 shadow-sm">
                <div className="grid gap-6 sm:grid-cols-2">
                  <div>
                    <h2 className="text-base font-semibold text-[var(--xo-ink)]">Theme</h2>
                    <p className="mt-0.5 text-xs text-[var(--xo-ink-muted)]">
                      Warm Editorial Light, Dark Mode, or follow Windows System preference.
                    </p>
                    <div className="mt-3 grid grid-cols-3 gap-2">
                      {(
                        [
                          { value: 'light', label: 'Light', icon: Sun },
                          { value: 'dark', label: 'Dark', icon: Moon },
                          { value: 'system', label: 'System', icon: Monitor },
                        ] as const
                      ).map((opt) => {
                        const Icon = opt.icon;
                        const active = theme === opt.value;
                        return (
                          <button
                            key={opt.value}
                            type="button"
                            onClick={() => {
                              onSetTheme(opt.value);
                              showToast(`Theme set to ${opt.label}.`);
                            }}
                            className={`inline-flex items-center justify-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-medium transition-colors ${
                              active
                                ? 'border-[var(--xo-accent)] bg-[var(--xo-accent-soft)] text-[var(--xo-accent-ink)]'
                                : 'border-[var(--xo-border)] bg-[var(--xo-canvas)] text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]'
                            }`}
                          >
                            <Icon className="h-3.5 w-3.5" />
                            {opt.label}
                          </button>
                        );
                      })}
                    </div>
                  </div>

                  <div>
                    <h2 className="text-base font-semibold text-[var(--xo-ink)]">UI Zoom</h2>
                    <p className="mt-0.5 text-xs text-[var(--xo-ink-muted)]">
                      Adjust dashboard density ({activeZoom}%).
                    </p>
                    <div className="mt-3 grid grid-cols-4 gap-2">
                      {ZOOM_OPTIONS.map((zoomVal) => {
                        const active = activeZoom === zoomVal;
                        return (
                          <button
                            key={zoomVal}
                            type="button"
                            onClick={() =>
                              void patchSetting(
                                { ui_zoom: zoomVal },
                                `UI zoom set to ${zoomVal}%.`,
                              )
                            }
                            className={`rounded-xl border px-3 py-2 text-xs font-medium transition-colors ${
                              active
                                ? 'border-[var(--xo-accent)] bg-[var(--xo-accent-soft)] text-[var(--xo-accent-ink)]'
                                : 'border-[var(--xo-border)] bg-[var(--xo-canvas)] text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]'
                            }`}
                          >
                            {zoomVal}%
                          </button>
                        );
                      })}
                    </div>
                  </div>
                </div>
              </section>
            </div>
          )}

          {/* TAB 2: SYSTEM */}
          {activeTab === 'system' && (
            <section className="space-y-3 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-6 shadow-sm">
              <div className="mb-2 flex items-center gap-2.5">
                <Volume2 className="h-5 w-5 text-[var(--xo-accent)]" />
                <div>
                  <h2 className="text-lg font-semibold text-[var(--xo-ink)]">
                    System & Flow Bar Behaviour
                  </h2>
                  <p className="text-xs text-[var(--xo-ink-muted)]">
                    Control Windows startup, floating pill HUD visibility, chimes, and automatic audio muting.
                  </p>
                </div>
              </div>

              <ToggleRow
                id="toggle-launch-login"
                label="Launch app at login"
                description="Start the lightweight XoProse daemon and system tray icon automatically when you sign in to Windows."
                checked={Boolean(settings.launch_at_login)}
                onToggle={(next) =>
                  void patchSetting(
                    { launch_at_login: next },
                    next ? 'Launch at login enabled.' : 'Launch at login disabled.',
                  )
                }
              />

              <ToggleRow
                id="toggle-flow-bar"
                label="Show Flow Bar at all times"
                description="Keep the compact floating pill visible in idle mode for 1-click dictation, or hide it until your hotkey is pressed."
                checked={settings.show_flow_bar !== false}
                onToggle={(next) =>
                  void patchSetting(
                    { show_flow_bar: next },
                    next ? 'Flow Bar always visible.' : 'Flow Bar hidden when idle.',
                  )
                }
              />

              <ToggleRow
                id="toggle-sounds"
                label="Dictation and notification sounds"
                description="Play subtle start, completion, and cancel chimes when dictating."
                checked={settings.notification_sounds !== false}
                onToggle={(next) =>
                  void patchSetting(
                    { notification_sounds: next },
                    next ? 'Notification sounds enabled.' : 'Notification sounds muted.',
                  )
                }
              />

              {settings.notification_sounds !== false && (
                <div className="rounded-xl border border-[var(--xo-border)] bg-[var(--xo-bg)]/60 p-4 space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <p className="text-xs font-semibold uppercase tracking-wider text-[var(--xo-ink-muted)]">
                        Feedback Sound Pack
                      </p>
                      <p className="text-xs text-[var(--xo-ink-muted)]">
                        Click a preset to hear it immediately.
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() =>
                          void api.previewSound({
                            preset: settings.sound_preset ?? 'crisp_glass',
                            kind: 'start',
                            volume: typeof settings.sound_volume === 'number' ? settings.sound_volume : 0.7,
                          })
                        }
                        className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-1.5 text-xs font-medium text-[var(--xo-ink)] transition hover:border-[var(--xo-accent)] hover:text-[var(--xo-accent)]"
                      >
                        <Volume2 className="h-3.5 w-3.5" />
                        Test Start
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          void api.previewSound({
                            preset: settings.sound_preset ?? 'crisp_glass',
                            kind: 'complete',
                            volume: typeof settings.sound_volume === 'number' ? settings.sound_volume : 0.7,
                          })
                        }
                        className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-1.5 text-xs font-medium text-[var(--xo-ink)] transition hover:border-[var(--xo-accent)] hover:text-[var(--xo-accent)]"
                      >
                        <Volume2 className="h-3.5 w-3.5" />
                        Test Done
                      </button>
                    </div>
                  </div>

                  <div className="grid gap-2.5 sm:grid-cols-3">
                    {(
                      [
                        {
                          id: 'crisp_glass',
                          name: 'Crisp Glass',
                          desc: 'Airy Wispr-style chime',
                        },
                        {
                          id: 'warm_marimba',
                          name: 'Warm Marimba',
                          desc: 'Soft woody resonance',
                        },
                        {
                          id: 'minimal_pop',
                          name: 'Minimal Pop',
                          desc: 'Ultra-subtle bubble click',
                        },
                      ] as const
                    ).map((preset) => {
                      const active = (settings.sound_preset ?? 'crisp_glass') === preset.id;
                      const currentVol =
                        typeof settings.sound_volume === 'number' ? settings.sound_volume : 0.7;
                      return (
                        <button
                          key={preset.id}
                          type="button"
                          onClick={() => {
                            void patchSetting(
                              { sound_preset: preset.id },
                              `Sound pack set to ${preset.name}.`,
                            );
                            void api.previewSound({
                              preset: preset.id,
                              kind: 'start',
                              volume: currentVol,
                            });
                          }}
                          className={`rounded-xl border px-3 py-2.5 text-left transition ${
                            active
                              ? 'border-[var(--xo-accent)] bg-[var(--xo-accent)]/10 text-[var(--xo-ink)]'
                              : 'border-[var(--xo-border)] bg-[var(--xo-surface)] text-[var(--xo-ink-muted)] hover:border-[var(--xo-ink-muted)]'
                          }`}
                        >
                          <div className="flex items-center justify-between">
                            <span className="text-xs font-semibold text-[var(--xo-ink)]">
                              {preset.name}
                            </span>
                            {active && (
                              <span className="h-2 w-2 rounded-full bg-[var(--xo-accent)]" />
                            )}
                          </div>
                          <p className="mt-0.5 text-[11px] text-[var(--xo-ink-muted)]">
                            {preset.desc}
                          </p>
                        </button>
                      );
                    })}
                  </div>

                  <div className="flex items-center gap-4 pt-1">
                    <label
                      htmlFor="sound-volume-slider"
                      className="text-xs font-medium text-[var(--xo-ink-muted)] whitespace-nowrap"
                    >
                      Chime Volume
                    </label>
                    <input
                      id="sound-volume-slider"
                      type="range"
                      min={10}
                      max={100}
                      step={5}
                      value={Math.round(
                        (typeof settings.sound_volume === 'number' ? settings.sound_volume : 0.7) * 100,
                      )}
                      onChange={(e) => {
                        const nextVol = Number(e.target.value) / 100;
                        void patchSetting({ sound_volume: nextVol });
                      }}
                      className="h-1.5 flex-1 cursor-pointer accent-[var(--xo-accent)]"
                    />
                    <span className="w-10 text-right text-xs font-mono text-[var(--xo-ink)]">
                      {Math.round(
                        (typeof settings.sound_volume === 'number' ? settings.sound_volume : 0.7) * 100,
                      )}
                      %
                    </span>
                  </div>
                </div>
              )}

              <ToggleRow
                id="toggle-mute-audio"
                label="Mute all audio while dictating"
                description="Temporarily mute Windows media/system playback during dictation and restore it cleanly afterwards."
                checked={settings.mute_audio_while_dictating !== false}
                onToggle={(next) =>
                  void patchSetting(
                    { mute_audio_while_dictating: next },
                    next ? 'Auto-mute while dictating enabled.' : 'Auto-mute while dictating disabled.',
                  )
                }
              />
            </section>
          )}

          {/* TAB 3: HYBRID ENGINE & CLEANUP */}
          {activeTab === 'engines' && (
            <div className="space-y-6">
              {/* Engine Selectors */}
              <section className="rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-6 shadow-sm">
                <div className="flex items-center gap-2.5">
                  <Cpu className="h-5 w-5 text-[var(--xo-accent)]" />
                  <div>
                    <h2 className="text-lg font-semibold text-[var(--xo-ink)]">
                      Hybrid STT & Cleanup Engines
                    </h2>
                    <p className="text-xs text-[var(--xo-ink-muted)]">
                      Choose between on-device local Whisper, Hybrid cloud+fallback, or a specific BYOK provider.
                    </p>
                  </div>
                </div>

                <div className="mt-5 grid gap-5 sm:grid-cols-2">
                  <div>
                    <label
                      htmlFor="stt-engine-select"
                      className="block text-xs font-medium text-[var(--xo-ink-muted)]"
                    >
                      Speech-to-Text (STT) Engine
                    </label>
                    <select
                      id="stt-engine-select"
                      value={String(settings.engine || 'hybrid')}
                      onChange={(e) =>
                        void patchSetting(
                          { engine: e.target.value },
                          `STT engine set to ${e.target.value}.`,
                        )
                      }
                      className="mt-1.5 w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-canvas)] px-3.5 py-2.5 text-sm text-[var(--xo-ink)] focus:border-[var(--xo-accent)] focus:outline-none"
                    >
                      {ENGINE_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {opt.label} · {opt.hint}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label
                      htmlFor="cleanup-engine-select"
                      className="block text-xs font-medium text-[var(--xo-ink-muted)]"
                    >
                      Smart Cleanup & Transform Engine
                    </label>
                    <select
                      id="cleanup-engine-select"
                      value={String(settings.cleanup_engine || settings.engine || 'hybrid')}
                      onChange={(e) =>
                        void patchSetting(
                          { cleanup_engine: e.target.value },
                          `Cleanup engine set to ${e.target.value}.`,
                        )
                      }
                      className="mt-1.5 w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-canvas)] px-3.5 py-2.5 text-sm text-[var(--xo-ink)] focus:border-[var(--xo-accent)] focus:outline-none"
                    >
                      {ENGINE_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {opt.label} · {opt.hint}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                <div className="mt-5">
                  <span className="block text-xs font-medium text-[var(--xo-ink-muted)]">
                    Local Whisper Model (Offline & Privacy Blocklist Fallback)
                  </span>
                  <div className="mt-2 grid gap-2.5 sm:grid-cols-3">
                    {WHISPER_MODELS.map((m) => {
                      const active = (settings.local_whisper_model || 'base') === m.value;
                      return (
                        <button
                          key={m.value}
                          type="button"
                          onClick={() =>
                            void patchSetting(
                              { local_whisper_model: m.value },
                              `Local Whisper model set to ${m.value}.`,
                            )
                          }
                          className={`rounded-xl border p-3 text-left transition-colors ${
                            active
                              ? 'border-[var(--xo-accent)] bg-[var(--xo-accent-soft)] text-[var(--xo-accent-ink)]'
                              : 'border-[var(--xo-border)] bg-[var(--xo-canvas)] text-[var(--xo-ink)] hover:bg-[var(--xo-surface-muted)]/60'
                          }`}
                        >
                          <div className="text-sm font-semibold">{m.label}</div>
                          <div className="mt-0.5 text-xs opacity-75">{m.hint}</div>
                        </button>
                      );
                    })}
                  </div>
                </div>
              </section>

              {/* BYOK API Keys */}
              <section className="rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-6 shadow-sm">
                <div className="flex items-center gap-2.5">
                  <KeyRound className="h-5 w-5 text-[var(--xo-accent)]" />
                  <div>
                    <h2 className="text-lg font-semibold text-[var(--xo-ink)]">
                      BYOK Cloud API Keys
                    </h2>
                    <p className="text-xs text-[var(--xo-ink-muted)]">
                      Stored locally in <code className="rounded bg-[var(--xo-surface-muted)] px-1 py-0.5">xoprose.db</code>. Never sent anywhere except the provider you test or select.
                    </p>
                  </div>
                </div>

                <div className="mt-4 space-y-4">
                  {(
                    [
                      {
                        id: 'groq',
                        label: 'Groq API Key',
                        placeholder: 'gsk_...',
                        value: groqKeyDraft,
                        setValue: setGroqKeyDraft,
                      },
                      {
                        id: 'grok',
                        label: 'xAI Grok API Key',
                        placeholder: 'xai-...',
                        value: grokKeyDraft,
                        setValue: setGrokKeyDraft,
                      },
                      {
                        id: 'gemini',
                        label: 'Google Gemini API Key',
                        placeholder: 'AIza...',
                        value: geminiKeyDraft,
                        setValue: setGeminiKeyDraft,
                      },
                      {
                        id: 'openai',
                        label: 'OpenAI API Key',
                        placeholder: 'sk-...',
                        value: openaiKeyDraft,
                        setValue: setOpenaiKeyDraft,
                      },
                    ] as const
                  ).map((provider) => {
                    const isVisible = visibleKeys[provider.id];
                    const testResult = keyTestResults[provider.id];
                    const isTesting = testingProvider === provider.id;

                    return (
                      <div
                        key={provider.id}
                        className="rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-muted)]/40 p-4"
                      >
                        <label
                          htmlFor={`key-${provider.id}`}
                          className="block text-xs font-semibold text-[var(--xo-ink)]"
                        >
                          {provider.label}
                        </label>
                        <div className="mt-2 flex flex-col gap-2 sm:flex-row">
                          <div className="relative flex-1">
                            <input
                              id={`key-${provider.id}`}
                              type={isVisible ? 'text' : 'password'}
                              value={provider.value}
                              onChange={(e) => provider.setValue(e.target.value)}
                              placeholder={provider.placeholder}
                              autoComplete="off"
                              className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-canvas)] py-2 pl-3 pr-10 text-sm text-[var(--xo-ink)] focus:border-[var(--xo-accent)] focus:outline-none"
                            />
                            <button
                              type="button"
                              aria-label={isVisible ? `Hide ${provider.label}` : `Show ${provider.label}`}
                              onClick={() =>
                                setVisibleKeys((prev) => ({
                                  ...prev,
                                  [provider.id]: !prev[provider.id],
                                }))
                              }
                              className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]"
                            >
                              {isVisible ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                            </button>
                          </div>

                          <div className="flex gap-2">
                            <button
                              type="button"
                              onClick={() => void handleSaveAndTestKey(provider.id, 'save')}
                              className="rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3.5 py-2 text-xs font-medium text-[var(--xo-ink)] hover:bg-[var(--xo-surface-muted)]"
                            >
                              Save
                            </button>
                            <button
                              type="button"
                              disabled={isTesting}
                              onClick={() => void handleSaveAndTestKey(provider.id, 'test')}
                              className="rounded-xl bg-[var(--xo-accent)] px-3.5 py-2 text-xs font-medium text-white hover:opacity-95 disabled:opacity-50"
                            >
                              {isTesting ? 'Testing…' : 'Test Key'}
                            </button>
                          </div>
                        </div>

                        {testResult && (
                          <div
                            className={`mt-2 text-xs ${
                              testResult.ok
                                ? 'text-emerald-700 dark:text-emerald-300'
                                : 'text-rose-700 dark:text-rose-300'
                            }`}
                          >
                            {testResult.message}
                            {testResult.masked_key ? ` (${testResult.masked_key})` : ''}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </section>

              {/* Cleanup & Pipeline Toggles */}
              <section className="space-y-3 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-6 shadow-sm">
                <h2 className="text-lg font-semibold text-[var(--xo-ink)]">
                  Cleanup & Audio Pipeline Toggles
                </h2>

                <ToggleRow
                  id="toggle-filler"
                  label="Filler word removal"
                  description="Strip conversational fillers (um, uh, like, you know) and stutters automatically."
                  checked={settings.filler_removal !== false}
                  onToggle={(next) =>
                    void patchSetting({ filler_removal: next }, 'Updated filler removal.')
                  }
                />

                <ToggleRow
                  id="toggle-self-correction"
                  label="Self-correction cleanup"
                  description="Resolve mid-sentence corrections (e.g. 'meet at 3, actually make it 4:30') cleanly."
                  checked={settings.self_correction_cleanup !== false}
                  onToggle={(next) =>
                    void patchSetting(
                      { self_correction_cleanup: next },
                      'Updated self-correction cleanup.',
                    )
                  }
                />

                <ToggleRow
                  id="toggle-smart-layout"
                  label="Smart layout formatting"
                  description="Automatically structure spoken lists, numbered items, and paragraph breaks."
                  checked={settings.smart_layout !== false}
                  onToggle={(next) =>
                    void patchSetting({ smart_layout: next }, 'Updated smart layout.')
                  }
                />

                <ToggleRow
                  id="toggle-select-speak"
                  label="Select-and-Speak inline edit"
                  description="When text is highlighted in any app, spoken instructions edit the selection directly."
                  checked={settings.select_and_speak !== false}
                  onToggle={(next) =>
                    void patchSetting({ select_and_speak: next }, 'Updated Select-and-Speak.')
                  }
                />

                <ToggleRow
                  id="toggle-quiet-boost"
                  label="Quiet-room boost (RMS gain)"
                  description="Normalize soft speech in quiet environments before Silero VAD & Whisper transcription."
                  checked={settings.quiet_room_boost !== false}
                  onToggle={(next) =>
                    void patchSetting({ quiet_room_boost: next }, 'Updated quiet-room boost.')
                  }
                />

                <ToggleRow
                  id="toggle-restore-clipboard"
                  label="Restore clipboard after paste"
                  description="Snapshot your previous clipboard before auto-pasting and restore it right afterwards."
                  checked={settings.restore_clipboard !== false}
                  onToggle={(next) =>
                    void patchSetting({ restore_clipboard: next }, 'Updated clipboard restore.')
                  }
                />
              </section>
            </div>
          )}

          {/* TAB 4: DATA & PRIVACY */}
          {activeTab === 'privacy' && (
            <div className="space-y-6">
              <section className="space-y-3 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-6 shadow-sm">
                <div className="mb-2 flex items-center gap-2.5">
                  <Shield className="h-5 w-5 text-[var(--xo-accent)]" />
                  <div>
                    <h2 className="text-lg font-semibold text-[var(--xo-ink)]">
                      Privacy & Context Controls
                    </h2>
                    <p className="text-xs text-[var(--xo-ink-muted)]">
                      Zero telemetry, zero model training, and instant local-only enforcement.
                    </p>
                  </div>
                </div>

                <ToggleRow
                  id="toggle-context-awareness"
                  label="Master Context Awareness"
                  description="Detect active app, window title, and highlighted text to adapt tone and enable Select-and-Speak."
                  checked={settings.context_awareness !== false}
                  onToggle={(next) =>
                    void patchSetting(
                      { context_awareness: next },
                      next ? 'Context Awareness enabled.' : 'Context Awareness paused.',
                    )
                  }
                />

                <ToggleRow
                  id="toggle-local-only"
                  label="100% Local-Only Mode"
                  description="Block all outbound cloud API calls (Groq, Gemini, OpenAI) and process everything offline on your PC."
                  checked={localOnlyMode}
                  onToggle={(next) =>
                    void patchSetting(
                      { local_only_mode: next },
                      next ? '100% Local-Only Mode enabled.' : 'Hybrid cloud fallback re-enabled.',
                    )
                  }
                />

                <div className="flex flex-col justify-between gap-3 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-muted)]/45 px-4 py-3.5 sm:flex-row sm:items-center">
                  <div>
                    <div className="text-sm font-medium text-[var(--xo-ink)]">
                      Privacy Blocklist ({blocklistCount} {blocklistCount === 1 ? 'rule' : 'rules'})
                    </div>
                    <p className="mt-0.5 text-xs text-[var(--xo-ink-muted)]">
                      Apps or window titles (e.g. 1Password, Incognito) that strip context and force local-only processing.
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => onNavigate('styles')}
                    className="shrink-0 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3.5 py-2 text-xs font-medium text-[var(--xo-ink)] hover:bg-[var(--xo-surface-muted)]"
                  >
                    Manage Blocklist →
                  </button>
                </div>
              </section>

              {/* Local SQLite Storage & Retention */}
              <section className="rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-6 shadow-sm">
                <div className="flex items-center gap-2.5">
                  <Database className="h-5 w-5 text-[var(--xo-accent)]" />
                  <div>
                    <h2 className="text-lg font-semibold text-[var(--xo-ink)]">
                      Local SQLite Storage & Retention
                    </h2>
                    <p className="text-xs text-[var(--xo-ink-muted)]">
                      Zero telemetry · Zero cloud transcript storage · Direct LAN Wi-Fi phone sync only.
                    </p>
                  </div>
                </div>

                <div className="mt-4 grid gap-3 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-muted)]/45 p-4 text-xs sm:grid-cols-3">
                  <div>
                    <div className="text-[var(--xo-ink-muted)]">Database Path</div>
                    <div className="mt-1 truncate font-mono text-[var(--xo-ink)]">
                      {health?.database.path || 'backend/data/xoprose.db'}
                    </div>
                  </div>
                  <div>
                    <div className="text-[var(--xo-ink-muted)]">Stored Transcripts</div>
                    <div className="mt-1 font-semibold text-[var(--xo-ink)]">
                      {health?.database.tables?.history ?? 0} entries
                    </div>
                  </div>
                  <div>
                    <div className="text-[var(--xo-ink-muted)]">Telemetry & Training</div>
                    <div className="mt-1 font-semibold text-emerald-700 dark:text-emerald-300">
                      0% (Disabled)
                    </div>
                  </div>
                </div>

                <div className="mt-5 flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
                  <div className="flex-1">
                    <label
                      htmlFor="retention-select"
                      className="block text-xs font-medium text-[var(--xo-ink-muted)]"
                    >
                      Transcript Retention Window
                    </label>
                    <div className="mt-1.5 flex gap-2">
                      <select
                        id="retention-select"
                        value={activeRetention}
                        onChange={(e) =>
                          void patchSetting(
                            { history_retention_days: Number(e.target.value) },
                            'Updated history retention policy.',
                          )
                        }
                        className="rounded-xl border border-[var(--xo-border)] bg-[var(--xo-canvas)] px-3.5 py-2 text-sm text-[var(--xo-ink)] focus:border-[var(--xo-accent)] focus:outline-none"
                      >
                        {RETENTION_OPTIONS.map((opt) => (
                          <option key={opt.value} value={opt.value}>
                            {opt.label}
                          </option>
                        ))}
                      </select>
                      <button
                        type="button"
                        disabled={isPruningHistory || activeRetention <= 0}
                        onClick={() => void handlePruneHistory()}
                        className="rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-muted)] px-3.5 py-2 text-xs font-medium text-[var(--xo-ink)] hover:bg-[var(--xo-surface-muted)]/80 disabled:opacity-50"
                      >
                        {isPruningHistory ? 'Pruning…' : 'Prune Now'}
                      </button>
                    </div>
                  </div>

                  <div>
                    {!confirmClearHistory ? (
                      <button
                        type="button"
                        onClick={() => setConfirmClearHistory(true)}
                        className="inline-flex items-center gap-1.5 rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-2 text-xs font-medium text-rose-700 hover:bg-rose-500/20 dark:text-rose-300"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                        Clear All History
                      </button>
                    ) : (
                      <div className="flex items-center gap-2">
                        <span className="text-xs text-rose-700 dark:text-rose-300">
                          Delete all transcripts?
                        </span>
                        <button
                          type="button"
                          disabled={isClearingHistory}
                          onClick={() => void handleClearHistory()}
                          className="rounded-xl bg-rose-600 px-3.5 py-2 text-xs font-medium text-white hover:bg-rose-700 disabled:opacity-50"
                        >
                          {isClearingHistory ? 'Clearing…' : 'Confirm'}
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmClearHistory(false)}
                          className="rounded-xl border border-[var(--xo-border)] px-3 py-2 text-xs font-medium text-[var(--xo-ink-muted)]"
                        >
                          Cancel
                        </button>
                      </div>
                    )}
                  </div>
                </div>
              </section>
            </div>
          )}
        </>
      )}
    </div>
  );
}
