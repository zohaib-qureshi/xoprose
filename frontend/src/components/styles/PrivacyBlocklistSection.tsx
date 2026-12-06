import { useMemo, useState } from 'react';
import {
  Eye,
  Lock,
  Plus,
  RotateCcw,
  Shield,
  ShieldCheck,
  X,
} from 'lucide-react';
import type { DaemonStatusPayload, SettingsMap } from '../../types/api';

const DEFAULT_PRIVACY_BLOCKLIST = [
  '1password',
  'bitwarden',
  'keepass',
  'incognito',
  'inprivate',
  'private browsing',
];

const SUGGESTED_KEYWORDS = [
  'banking',
  'proton pass',
  'dashlane',
  'lastpass',
  'tor',
];

export interface PrivacyBlocklistSectionProps {
  settings: SettingsMap;
  daemon: DaemonStatusPayload;
  onPatchSettings: (updates: Partial<SettingsMap>) => Promise<void>;
  onError: (message: string) => void;
}

export function PrivacyBlocklistSection({
  settings,
  daemon,
  onPatchSettings,
  onError,
}: PrivacyBlocklistSectionProps) {
  const [keywordInput, setKeywordInput] = useState<string>('');
  const [inputFeedback, setInputFeedback] = useState<string | null>(null);
  const [isUpdating, setIsUpdating] = useState<boolean>(false);

  const blocklist = useMemo<string[]>(() => {
    return Array.isArray(settings.privacy_blocklist)
      ? settings.privacy_blocklist.map((item) => String(item).trim()).filter(Boolean)
      : [];
  }, [settings.privacy_blocklist]);

  const blocklistLower = useMemo(
    () => new Set(blocklist.map((k) => k.toLowerCase())),
    [blocklist],
  );

  const localOnlyMode = Boolean(settings.local_only_mode ?? daemon.local_only_mode);
  const contextAwareness = Boolean(settings.context_awareness ?? daemon.context_awareness);

  const persistBlocklist = async (nextList: string[]) => {
    setIsUpdating(true);
    setInputFeedback(null);
    try {
      await onPatchSettings({ privacy_blocklist: nextList });
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Unable to update privacy blocklist.');
    } finally {
      setIsUpdating(false);
    }
  };

  const handleAddKeyword = async (rawKeyword?: string) => {
    const token = (rawKeyword ?? keywordInput).trim();
    if (!token) {
      setInputFeedback('Enter an app name or window title keyword first.');
      return;
    }
    if (blocklistLower.has(token.toLowerCase())) {
      setInputFeedback(`"${token}" is already in your Privacy Blocklist.`);
      return;
    }
    const nextList = [...blocklist, token];
    if (!rawKeyword) {
      setKeywordInput('');
    }
    await persistBlocklist(nextList);
  };

  const handleRemoveKeyword = async (tokenToRemove: string) => {
    const nextList = blocklist.filter((k) => k.toLowerCase() !== tokenToRemove.toLowerCase());
    await persistBlocklist(nextList);
  };

  const handleRestoreDefaults = async () => {
    const seen = new Set(blocklist.map((k) => k.toLowerCase()));
    const merged = [...blocklist];
    for (const def of DEFAULT_PRIVACY_BLOCKLIST) {
      if (!seen.has(def.toLowerCase())) {
        seen.add(def.toLowerCase());
        merged.push(def);
      }
    }
    await persistBlocklist(merged);
  };

  const handleToggleLocalOnlyMode = async () => {
    setIsUpdating(true);
    try {
      await onPatchSettings({ local_only_mode: !localOnlyMode });
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Unable to toggle 100% Local-Only Mode.');
    } finally {
      setIsUpdating(false);
    }
  };

  const remainingSuggestions = SUGGESTED_KEYWORDS.filter(
    (s) => !blocklistLower.has(s.toLowerCase()),
  );

  return (
    <section
      id="privacy-blocklist"
      data-testid="privacy-blocklist-section"
      className="space-y-5 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-5 shadow-xs sm:p-6"
    >
      {/* Header */}
      <div className="flex flex-col justify-between gap-4 border-b border-[var(--xo-border)] pb-4 sm:flex-row sm:items-center">
        <div className="space-y-1">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-teal-700 dark:text-teal-300">
            <ShieldCheck className="h-3.5 w-3.5" />
            <span>Zero-Cloud Guardrails</span>
          </div>
          <h2 className="font-serif text-2xl font-semibold tracking-tight text-[var(--xo-ink)]">
            Privacy Blocklist &amp; Local-Only Enforcement
          </h2>
          <p className="text-sm text-[var(--xo-ink-muted)]">
            Matching apps or window titles immediately bypass all cloud BYOK LLM calls and force
            100% on-device Whisper &amp; deterministic cleanup.
          </p>
        </div>

        {/* Context Awareness Status Pill */}
        <div
          data-testid="context-awareness-indicator"
          className={`inline-flex shrink-0 items-center gap-2 rounded-full border px-3 py-1.5 text-xs font-medium ${
            contextAwareness
              ? 'border-teal-700/25 bg-[var(--xo-accent-soft)] text-teal-900 dark:border-teal-400/25 dark:text-teal-200'
              : 'border-amber-600/30 bg-amber-500/10 text-amber-800 dark:text-amber-300'
          }`}
        >
          <Eye className="h-3.5 w-3.5" />
          <span>
            Context Awareness: {contextAwareness ? 'Active (App & Window Title)' : 'Paused'}
          </span>
        </div>
      </div>

      {/* Master 100% Local-Only Mode Switch */}
      <div
        data-testid="local-only-mode-card"
        className={`flex flex-col justify-between gap-4 rounded-2xl border p-4 transition sm:flex-row sm:items-center ${
          localOnlyMode
            ? 'border-emerald-600/35 bg-emerald-600/8 dark:border-emerald-400/35 dark:bg-emerald-400/10'
            : 'border-[var(--xo-border)] bg-[var(--xo-surface-subtle)]'
        }`}
      >
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <Lock
              className={`h-4 w-4 ${
                localOnlyMode
                  ? 'text-emerald-700 dark:text-emerald-300'
                  : 'text-[var(--xo-ink-muted)]'
              }`}
            />
            <h3 className="text-sm font-semibold text-[var(--xo-ink)]">
              100% Local-Only Mode (Master Override)
            </h3>
            <span
              className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                localOnlyMode
                  ? 'bg-emerald-600/15 text-emerald-800 dark:text-emerald-300'
                  : 'bg-[var(--xo-surface)] text-[var(--xo-ink-muted)]'
              }`}
            >
              {localOnlyMode ? 'On · Air-Gapped' : 'Off · Hybrid / Per-Rule'}
            </span>
          </div>
          <p className="text-xs leading-relaxed text-[var(--xo-ink-muted)]">
            When enabled, XoProse never sends audio or text to any external LLM across every app and
            transform, even if an API key is configured.
          </p>
        </div>

        <button
          type="button"
          disabled={isUpdating}
          onClick={() => void handleToggleLocalOnlyMode()}
          data-testid="local-only-mode-toggle"
          role="switch"
          aria-checked={localOnlyMode}
          className={`inline-flex shrink-0 items-center gap-2.5 rounded-xl border px-3.5 py-2 text-xs font-semibold transition ${
            localOnlyMode
              ? 'border-emerald-600/40 bg-emerald-700 text-white hover:bg-emerald-800 dark:bg-emerald-500 dark:text-stone-950'
              : 'border-[var(--xo-border)] bg-[var(--xo-surface)] text-[var(--xo-ink)] hover:border-teal-700/40'
          }`}
        >
          <span
            className={`inline-flex h-4 w-7 items-center rounded-full p-0.5 transition ${
              localOnlyMode
                ? 'justify-end bg-white/30 dark:bg-stone-950/25'
                : 'justify-start bg-stone-300 dark:bg-stone-700'
            }`}
          >
            <span className="h-3 w-3 rounded-full bg-white shadow-xs" />
          </span>
          <span>{localOnlyMode ? 'Local-Only Enabled' : 'Enable Local-Only'}</span>
        </button>
      </div>

      {/* Blocklist Keyword Chips & Add Rule Input */}
      <div className="space-y-4 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] p-4 sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="font-serif text-lg font-semibold text-[var(--xo-ink)]">
              Blocked App &amp; Window Keywords
            </h3>
            <p className="text-xs text-[var(--xo-ink-muted)]">
              Case-insensitive substrings matched against the active process name or window title.
            </p>
          </div>

          <button
            type="button"
            disabled={isUpdating}
            onClick={() => void handleRestoreDefaults()}
            data-testid="restore-blocklist-defaults-btn"
            className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-1.5 text-xs font-medium text-[var(--xo-ink)] transition hover:border-teal-700/40"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            <span>Restore Defaults</span>
          </button>
        </div>

        {/* Add Keyword Form */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void handleAddKeyword();
          }}
          className="flex flex-col gap-2 sm:flex-row"
        >
          <input
            type="text"
            value={keywordInput}
            onChange={(e) => {
              setKeywordInput(e.target.value);
              if (inputFeedback) setInputFeedback(null);
            }}
            placeholder="Add app or window keyword (e.g. banking, signal, incognito)…"
            data-testid="blocklist-keyword-input"
            aria-label="Add privacy blocklist keyword"
            className="flex-1 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3.5 py-2 text-sm text-[var(--xo-ink)] placeholder:text-[var(--xo-ink-muted)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
          />

          <button
            type="submit"
            disabled={isUpdating}
            data-testid="add-blocklist-btn"
            className="inline-flex shrink-0 items-center justify-center gap-1.5 rounded-xl bg-teal-700 px-4 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-teal-800 disabled:opacity-50 dark:bg-teal-500 dark:text-stone-950 dark:hover:bg-teal-400"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>Add Rule</span>
          </button>
        </form>

        {inputFeedback && (
          <p
            role="status"
            data-testid="blocklist-input-feedback"
            className="text-xs font-medium text-amber-700 dark:text-amber-300"
          >
            {inputFeedback}
          </p>
        )}

        {/* Active Chips */}
        <div
          data-testid="privacy-blocklist-chips"
          className="flex flex-wrap items-center gap-2 pt-1"
        >
          {blocklist.length === 0 ? (
            <span className="text-xs italic text-[var(--xo-ink-muted)]">
              No privacy blocklist keywords configured. Add a keyword or click Restore Defaults.
            </span>
          ) : (
            blocklist.map((kw) => (
              <span
                key={kw}
                data-testid={`blocklist-chip-${kw.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`}
                className="inline-flex items-center gap-1.5 rounded-full border border-teal-700/25 bg-[var(--xo-surface)] px-3 py-1 font-mono text-xs text-[var(--xo-ink)] shadow-2xs dark:border-teal-400/25"
              >
                <Shield className="h-3 w-3 text-teal-700 dark:text-teal-300" />
                <span>{kw}</span>
                <button
                  type="button"
                  disabled={isUpdating}
                  onClick={() => void handleRemoveKeyword(kw)}
                  data-testid={`remove-blocklist-${kw.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`}
                  aria-label={`Remove ${kw} from privacy blocklist`}
                  className="rounded-full p-0.5 text-[var(--xo-ink-muted)] transition hover:bg-rose-500/15 hover:text-rose-600 dark:hover:text-rose-400"
                >
                  <X className="h-3 w-3" />
                </button>
              </span>
            ))
          )}
        </div>

        {/* 1-Click Suggested Keywords */}
        {remainingSuggestions.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5 border-t border-[var(--xo-border)] pt-3">
            <span className="mr-1 text-[11px] font-medium text-[var(--xo-ink-muted)]">
              Quick add suggestions:
            </span>
            {remainingSuggestions.map((sug) => (
              <button
                key={sug}
                type="button"
                disabled={isUpdating}
                onClick={() => void handleAddKeyword(sug)}
                data-testid={`suggest-blocklist-${sug.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`}
                className="inline-flex items-center gap-1 rounded-full border border-dashed border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-0.5 font-mono text-[11px] text-[var(--xo-ink-muted)] transition hover:border-teal-700/40 hover:text-[var(--xo-ink)]"
              >
                <Plus className="h-3 w-3" />
                <span>{sug}</span>
              </button>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
