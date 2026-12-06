import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertCircle,
  Calendar,
  Filter,
  History as HistoryIcon,
  Loader2,
  RotateCcw,
  Search,
  Trash2,
  X,
} from 'lucide-react';
import { api } from '../lib/api';
import type {
  ConnectionState,
  DaemonStatusPayload,
  DictionaryItem,
  HistoryEntry,
  HistoryFacets,
  TransformItem,
} from '../types/api';
import { HistoryTimelineCard } from '../components/history/HistoryTimelineCard';
import { copyTextToClipboard, formatDayGroupHeading } from '../components/history/diffUtils';

const PAGE_SIZE = 25;
const DEFAULT_CATEGORY_PILLS = [
  'AI Prompts',
  'Documents',
  'Personal Messages',
  'Work Messages',
  'Email',
  'Other',
];
const INTENT_OPTIONS = [
  { value: '', label: 'All intents' },
  { value: 'dictate', label: 'Dictate' },
  { value: 'edit', label: 'Inline Edit' },
  { value: 'snippet', label: 'Snippet' },
  { value: 'quick_ask', label: 'Quick Ask' },
];

export interface HistoryPageProps {
  daemon: DaemonStatusPayload;
  connectionState: ConnectionState;
  syncRevision: number;
  lastCompletedEntry: HistoryEntry | null;
}

export function HistoryPage({
  daemon: _daemon,
  connectionState: _connectionState,
  syncRevision,
  lastCompletedEntry,
}: HistoryPageProps) {
  const [items, setItems] = useState<HistoryEntry[]>([]);
  const [totalFiltered, setTotalFiltered] = useState<number>(0);
  const [totalAll, setTotalAll] = useState<number | null>(null);
  const [facets, setFacets] = useState<HistoryFacets>({
    categories: [],
    apps: [],
    intents: [],
    source_devices: [],
    transforms: [],
  });

  const [dictionaryItems, setDictionaryItems] = useState<DictionaryItem[]>([]);
  const [transforms, setTransforms] = useState<TransformItem[]>([]);

  // Filters & Pagination
  const [searchInput, setSearchInput] = useState<string>('');
  const [debouncedQuery, setDebouncedQuery] = useState<string>('');
  const [selectedCategory, setSelectedCategory] = useState<string>('');
  const [selectedApp, setSelectedApp] = useState<string>('');
  const [selectedDevice, setSelectedDevice] = useState<string>('');
  const [selectedIntent, setSelectedIntent] = useState<string>('');
  const [offset, setOffset] = useState<number>(0);

  // UI & Action State
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isLoadingMore, setIsLoadingMore] = useState<boolean>(false);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [toastMessage, setToastMessage] = useState<string | null>(null);

  const [expandedIds, setExpandedIds] = useState<Set<number>>(() => new Set());
  const [copiedId, setCopiedId] = useState<number | null>(null);
  const [repastingId, setRepastingId] = useState<number | null>(null);
  const [repasteFeedbackById, setRepasteFeedbackById] = useState<Record<number, string>>({});
  const [retransformingId, setRetransformingId] = useState<number | null>(null);
  const [deletingId, setDeletingId] = useState<number | null>(null);
  const [confirmClearAll, setConfirmClearAll] = useState<boolean>(false);
  const [isClearingAll, setIsClearingAll] = useState<boolean>(false);

  const copyTimerRef = useRef<number | null>(null);
  const toastTimerRef = useRef<number | null>(null);
  const clearConfirmTimerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
      if (toastTimerRef.current !== null) window.clearTimeout(toastTimerRef.current);
      if (clearConfirmTimerRef.current !== null) window.clearTimeout(clearConfirmTimerRef.current);
    };
  }, []);

  // Debounce search input
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedQuery(searchInput.trim());
      setOffset(0);
    }, 220);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  const showToast = useCallback((msg: string) => {
    setToastMessage(msg);
    if (toastTimerRef.current !== null) window.clearTimeout(toastTimerRef.current);
    toastTimerRef.current = window.setTimeout(() => {
      setToastMessage(null);
    }, 2800);
  }, []);

  const hasActiveFilters = Boolean(
    debouncedQuery || selectedCategory || selectedApp || selectedDevice || selectedIntent,
  );

  // Load dictionary + enabled transforms for diff highlighting & re-transform menu
  const loadSupportingData = useCallback(async () => {
    try {
      const [dictRes, transformRes] = await Promise.all([
        api.getDictionary(),
        api.getTransforms({ enabled: true }),
      ]);
      setDictionaryItems(dictRes.items);
      setTransforms(transformRes.items);
    } catch {
      // Non-fatal; fallback built-in transforms remain available
    }
  }, []);

  useEffect(() => {
    void loadSupportingData();
  }, [loadSupportingData, syncRevision]);

  // Fetch history page
  const fetchHistory = useCallback(
    async (targetOffset: number, append: boolean) => {
      if (append) {
        setIsLoadingMore(true);
      } else {
        setIsLoading(true);
      }
      setErrorBanner(null);

      try {
        const res = await api.getHistory({
          q: debouncedQuery || undefined,
          category: selectedCategory || undefined,
          app_name: selectedApp || undefined,
          source_device: selectedDevice || undefined,
          intent: selectedIntent || undefined,
          limit: PAGE_SIZE,
          offset: targetOffset,
        });

        setItems((prev) => {
          if (!append) return res.items;
          const existingIds = new Set(prev.map((i) => i.id));
          const merged = [...prev];
          for (const item of res.items) {
            if (!existingIds.has(item.id)) {
              merged.push(item);
            }
          }
          return merged;
        });

        setTotalFiltered(res.total);
        if (
          !debouncedQuery &&
          !selectedCategory &&
          !selectedApp &&
          !selectedDevice &&
          !selectedIntent
        ) {
          setTotalAll(res.total);
        }
        if (res.facets) {
          setFacets(res.facets);
        }
      } catch (err) {
        setErrorBanner(
          err instanceof Error ? err.message : 'Unable to load transcript history.',
        );
      } finally {
        setIsLoading(false);
        setIsLoadingMore(false);
      }
    },
    [debouncedQuery, selectedCategory, selectedApp, selectedDevice, selectedIntent],
  );

  useEffect(() => {
    void fetchHistory(0, false);
  }, [fetchHistory, syncRevision]);

  // Optimistically prepend newly completed dictation if it matches current filters
  useEffect(() => {
    if (!lastCompletedEntry) return;
    if (hasActiveFilters) return;
    setItems((prev) => {
      if (prev.some((i) => i.id === lastCompletedEntry.id)) return prev;
      setTotalFiltered((t) => t + 1);
      setTotalAll((t) => (t !== null ? t + 1 : 1));
      return [lastCompletedEntry, ...prev];
    });
  }, [lastCompletedEntry, hasActiveFilters]);

  const handleLoadMore = () => {
    const nextOffset = offset + PAGE_SIZE;
    setOffset(nextOffset);
    void fetchHistory(nextOffset, true);
  };

  const handleResetFilters = () => {
    setSearchInput('');
    setDebouncedQuery('');
    setSelectedCategory('');
    setSelectedApp('');
    setSelectedDevice('');
    setSelectedIntent('');
    setOffset(0);
  };

  const handleToggleExpand = useCallback((id: number) => {
    setExpandedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) {
        next.delete(id);
      } else {
        next.add(id);
      }
      return next;
    });
  }, []);

  const handleCopy = useCallback((entry: HistoryEntry) => {
    const text = entry.cleaned_text || entry.raw_text;
    void copyTextToClipboard(text).then((ok) => {
      if (!ok) return;
      setCopiedId(entry.id);
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
      copyTimerRef.current = window.setTimeout(() => setCopiedId(null), 1800);
    });
  }, []);

  const handleRepaste = useCallback(
    async (id: number) => {
      setRepastingId(id);
      try {
        const res = await api.repasteHistoryEntry(id, { mode: 'paste' });
        const label =
          res.method_used === 'auto_paste'
            ? 'Pasted to cursor'
            : res.method_used === 'clipboard'
              ? 'Sent to clipboard'
              : 'Ready (headless)';
        setRepasteFeedbackById((prev) => ({ ...prev, [id]: label }));
        showToast(`${label} (${res.char_count} chars)`);
        window.setTimeout(() => {
          setRepasteFeedbackById((prev) => {
            const copy = { ...prev };
            delete copy[id];
            return copy;
          });
        }, 2200);
      } catch (err) {
        showToast(err instanceof Error ? err.message : 'Re-paste failed.');
      } finally {
        setRepastingId(null);
      }
    },
    [showToast],
  );

  const handleRetransform = useCallback(
    async (id: number, transformName: string) => {
      setRetransformingId(id);
      try {
        const res = await api.retransformHistoryEntry(id, {
          transform_name: transformName,
          persist: true,
        });
        setItems((prev) => prev.map((item) => (item.id === id ? res.entry : item)));
        // Auto-open the Diff Inspector so the user immediately sees what changed
        setExpandedIds((prev) => {
          const next = new Set(prev);
          next.add(id);
          return next;
        });
        const label = res.entry.transform_used
          ? `Applied "${res.entry.transform_used}"`
          : 'Re-ran Standard Cleanup';
        showToast(res.forced_local ? `${label} (🔒 Local)` : label);
      } catch (err) {
        showToast(err instanceof Error ? err.message : 'Re-transform failed.');
      } finally {
        setRetransformingId(null);
      }
    },
    [showToast],
  );

  const handleDelete = useCallback(
    async (id: number) => {
      setDeletingId(id);
      try {
        await api.deleteHistoryEntry(id);
        setItems((prev) => prev.filter((item) => item.id !== id));
        setTotalFiltered((t) => Math.max(0, t - 1));
        setTotalAll((t) => (t !== null ? Math.max(0, t - 1) : null));
        setExpandedIds((prev) => {
          if (!prev.has(id)) return prev;
          const next = new Set(prev);
          next.delete(id);
          return next;
        });
        showToast('Transcript deleted.');
      } catch (err) {
        showToast(err instanceof Error ? err.message : 'Delete failed.');
      } finally {
        setDeletingId(null);
      }
    },
    [showToast],
  );

  const handleClearAll = async () => {
    if (!confirmClearAll) {
      setConfirmClearAll(true);
      if (clearConfirmTimerRef.current !== null) {
        window.clearTimeout(clearConfirmTimerRef.current);
      }
      clearConfirmTimerRef.current = window.setTimeout(() => {
        setConfirmClearAll(false);
      }, 4000);
      return;
    }

    setIsClearingAll(true);
    try {
      const res = await api.clearHistory();
      setItems([]);
      setTotalFiltered(0);
      setTotalAll(0);
      setExpandedIds(new Set());
      setConfirmClearAll(false);
      showToast(`Cleared ${res.deleted} transcript${res.deleted === 1 ? '' : 's'}.`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to clear history.');
    } finally {
      setIsClearingAll(false);
    }
  };

  const handleDictionaryAdded = useCallback(
    (created: DictionaryItem) => {
      setDictionaryItems((prev) => [created, ...prev]);
      showToast(`Added "${created.canonical}" to Dictionary`);
    },
    [showToast],
  );

  // Prefer backend facets when available to avoid duplicate/overlapping default labels
  const categoryPills = useMemo(() => {
    if (facets.categories.length > 0) {
      return facets.categories.filter(Boolean);
    }
    return DEFAULT_CATEGORY_PILLS;
  }, [facets.categories]);

  // Group timeline entries by day
  const groupedTimeline = useMemo(() => {
    const now = new Date();
    const groups: Array<{ key: string; label: string; entries: HistoryEntry[] }> = [];
    const byKey = new Map<string, { key: string; label: string; entries: HistoryEntry[] }>();

    for (const entry of items) {
      const { key, label } = formatDayGroupHeading(entry.created_at, now);
      let group = byKey.get(key);
      if (!group) {
        group = { key, label, entries: [] };
        byKey.set(key, group);
        groups.push(group);
      }
      group.entries.push(entry);
    }

    return groups;
  }, [items]);

  const hasMore = items.length < totalFiltered;

  return (
    <div className="mx-auto w-full max-w-5xl space-y-6" data-testid="history-page">
      {/* Editorial Header & Quick Summary Strip */}
      <header className="flex flex-col justify-between gap-5 border-b border-[var(--xo-border)] pb-6 lg:flex-row lg:items-end">
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--xo-ink-muted)]">
            <span data-testid="history-total-count">
              {totalAll !== null
                ? `${totalAll.toLocaleString()} transcripts`
                : `${totalFiltered.toLocaleString()} transcripts`}
            </span>
            <span aria-hidden="true">·</span>
            <span>100% local SQLite</span>
            {hasActiveFilters && (
              <>
                <span aria-hidden="true">·</span>
                <span data-testid="history-filtered-count" className="font-medium text-teal-700 dark:text-teal-300">
                  {totalFiltered.toLocaleString()} matching
                </span>
              </>
            )}
          </div>

          <h1 className="font-serif text-[28px] leading-[1.15] font-medium tracking-[-0.02em] text-[var(--xo-ink)] sm:text-[32px]">
            History
          </h1>

          <p className="max-w-[65ch] text-sm leading-[1.55] text-[var(--xo-ink-muted)]">
            Search transcripts, inspect raw vs. cleaned diffs, re-run{' '}
            <span className="font-medium text-[var(--xo-ink)]">Polish</span> or{' '}
            <span className="font-medium text-[var(--xo-ink)]">Prompt Engineer</span>, and add British English or{' '}
            <span className="font-medium text-[var(--xo-ink)]" dir="rtl">
              اردو
            </span>{' '}
            terms to your dictionary.
          </p>
        </div>

        {/* Safe 2-step Clear History (dictation trigger lives in TopBar) */}
        <div className="flex shrink-0 flex-wrap items-center gap-2.5">
          {(totalAll === null ? items.length > 0 : totalAll > 0) && (
            <div className="inline-flex items-center gap-1.5">
              <button
                type="button"
                disabled={isClearingAll}
                onClick={() => void handleClearAll()}
                data-testid="clear-history-btn"
                className={`inline-flex cursor-pointer items-center gap-1.5 rounded-2xl border px-3.5 py-2 text-xs font-medium transition disabled:opacity-50 ${
                  confirmClearAll
                    ? 'border-rose-600/50 bg-rose-600 text-white hover:bg-rose-700'
                    : 'border-[var(--xo-border)] bg-[var(--xo-surface)] text-[var(--xo-ink-muted)] hover:border-rose-500/40 hover:text-rose-600 dark:hover:text-rose-400'
                }`}
              >
                {isClearingAll ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Trash2 className="h-3.5 w-3.5" />
                )}
                <span>{confirmClearAll ? 'Click again to clear all' : 'Clear History'}</span>
              </button>

              {confirmClearAll && (
                <button
                  type="button"
                  onClick={() => setConfirmClearAll(false)}
                  className="cursor-pointer rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-2 text-xs text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]"
                >
                  Cancel
                </button>
              )}
            </div>
          )}
        </div>
      </header>

      {/* Instant Search & Multi-Facet Filter Bar */}
      <section
        aria-label="Search and filter transcripts"
        className="space-y-3 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-4 shadow-xs"
      >
        <div className="grid gap-3 md:grid-cols-12">
          {/* Search Input */}
          <div className="relative md:col-span-5">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--xo-ink-muted)]" />
            <input
              type="search"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search raw, cleaned, app, or window title…"
              data-testid="history-search-input"
              aria-label="Search transcripts"
              className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] py-2 pl-9 pr-8 text-sm text-[var(--xo-ink)] placeholder:text-[var(--xo-ink-muted)] focus:border-teal-700 focus:bg-[var(--xo-surface)] focus:outline-none dark:focus:border-teal-400"
            />
            {searchInput && (
              <button
                type="button"
                onClick={() => setSearchInput('')}
                aria-label="Clear search"
                data-testid="history-search-clear"
                className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-md p-0.5 text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            )}
          </div>

          {/* App Filter */}
          <div className="md:col-span-3">
            <select
              value={selectedApp}
              onChange={(e) => {
                setSelectedApp(e.target.value);
                setOffset(0);
              }}
              data-testid="history-app-filter"
              aria-label="Filter by application"
              className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-3 py-2 text-sm text-[var(--xo-ink)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
            >
              <option value="">All apps</option>
              {facets.apps.map((app) => (
                <option key={app} value={app}>
                  {app}
                </option>
              ))}
            </select>
          </div>

          {/* Source Device Filter */}
          <div className="md:col-span-2">
            <select
              value={selectedDevice}
              onChange={(e) => {
                setSelectedDevice(e.target.value);
                setOffset(0);
              }}
              data-testid="history-device-filter"
              aria-label="Filter by device"
              className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-3 py-2 text-sm text-[var(--xo-ink)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
            >
              <option value="">All devices</option>
              <option value="desktop">Desktop</option>
              <option value="mobile">Mobile</option>
            </select>
          </div>

          {/* Intent Filter */}
          <div className="md:col-span-2">
            <select
              value={selectedIntent}
              onChange={(e) => {
                setSelectedIntent(e.target.value);
                setOffset(0);
              }}
              data-testid="history-intent-filter"
              aria-label="Filter by intent"
              className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-3 py-2 text-sm text-[var(--xo-ink)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
            >
              {INTENT_OPTIONS.map((opt) => (
                <option key={opt.value || 'all'} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>
        </div>

        {/* Category Tabs + Reset Chip */}
        <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5">
          <div className="flex flex-wrap items-center gap-1" role="group" aria-label="Category filter">
            <span className="mr-1.5 inline-flex items-center gap-1 text-xs font-medium text-[var(--xo-ink-muted)]">
              <Filter className="h-3.5 w-3.5" />
              <span>Category:</span>
            </span>

            <button
              type="button"
              onClick={() => {
                setSelectedCategory('');
                setOffset(0);
              }}
              data-testid="history-category-all"
              className={`cursor-pointer rounded-lg px-2.5 py-1 text-xs font-medium transition ${
                selectedCategory === ''
                  ? 'bg-[var(--xo-accent-soft)] text-teal-800 dark:text-teal-300'
                  : 'text-[var(--xo-ink-muted)] hover:bg-[var(--xo-surface-subtle)] hover:text-[var(--xo-ink)]'
              }`}
            >
              All
            </button>

            {categoryPills.map((cat) => {
              const active = selectedCategory === cat;
              return (
                <button
                  key={cat}
                  type="button"
                  onClick={() => {
                    setSelectedCategory(active ? '' : cat);
                    setOffset(0);
                  }}
                  data-testid={`history-category-${cat.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`}
                  className={`cursor-pointer rounded-lg px-2.5 py-1 text-xs font-medium transition ${
                    active
                      ? 'bg-[var(--xo-accent-soft)] text-teal-800 dark:text-teal-300'
                      : 'text-[var(--xo-ink-muted)] hover:bg-[var(--xo-surface-subtle)] hover:text-[var(--xo-ink)]'
                  }`}
                >
                  {cat}
                </button>
              );
            })}
          </div>

          {hasActiveFilters && (
            <button
              type="button"
              onClick={handleResetFilters}
              data-testid="history-reset-filters"
              className="inline-flex items-center gap-1 rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-3 py-1 text-xs font-medium text-[var(--xo-ink)] transition hover:border-teal-700/40"
            >
              <RotateCcw className="h-3 w-3" />
              <span>Reset filters</span>
            </button>
          )}
        </div>
      </section>

      {/* Subtle Toast Notification */}
      {toastMessage && (
        <div
          role="status"
          data-testid="history-toast"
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

      {/* Error State */}
      {errorBanner && (
        <div
          role="alert"
          className="flex items-center justify-between gap-3 rounded-2xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-700 dark:text-rose-300"
        >
          <div className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{errorBanner}</span>
          </div>
          <button
            type="button"
            onClick={() => void fetchHistory(0, false)}
            className="rounded-xl border border-rose-500/30 bg-[var(--xo-surface)] px-3 py-1 text-xs font-medium text-[var(--xo-ink)]"
          >
            Retry
          </button>
        </div>
      )}

      {/* Timeline Content */}
      {isLoading ? (
        <div className="space-y-3" aria-busy="true">
          {[0, 1, 2].map((skeleton) => (
            <div
              key={skeleton}
              className="h-28 animate-pulse rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)]"
            />
          ))}
        </div>
      ) : groupedTimeline.length === 0 ? (
        <div
          data-testid="history-empty-state"
          className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-[var(--xo-border)] bg-[var(--xo-surface)] px-6 py-14 text-center"
        >
          <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-[var(--xo-accent-soft)] text-teal-700 dark:text-teal-300">
            <HistoryIcon className="h-6 w-6" />
          </div>
          <h2 className="font-serif text-xl font-semibold text-[var(--xo-ink)]">
            {hasActiveFilters ? 'No transcripts match these filters' : 'No dictation history yet'}
          </h2>
          <p className="mt-1.5 max-w-md text-sm text-[var(--xo-ink-muted)]">
            {hasActiveFilters
              ? 'Try clearing your search query or resetting the category, app, and device filters.'
              : 'Press Start Dictation or hold Ctrl + Win anywhere on Windows to record your first British English or Urdu transcript.'}
          </p>
          {hasActiveFilters && (
            <button
              type="button"
              onClick={handleResetFilters}
              className="mt-4 inline-flex items-center gap-1.5 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-4 py-2 text-xs font-medium text-[var(--xo-ink)] hover:border-teal-700/40"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              <span>Reset filters</span>
            </button>
          )}
        </div>
      ) : (
        <div className="space-y-7" data-testid="history-timeline">
          {groupedTimeline.map((group) => (
            <section key={group.key} className="space-y-3">
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[var(--xo-ink-muted)]">
                <Calendar className="h-3.5 w-3.5 text-teal-700 dark:text-teal-300" />
                <span>{group.label}</span>
                <span className="rounded-full bg-[var(--xo-surface-subtle)] px-2 py-0.5 font-mono text-[10px]">
                  {group.entries.length}
                </span>
              </div>

              <div className="space-y-3">
                {group.entries.map((entry) => (
                  <HistoryTimelineCard
                    key={entry.id}
                    entry={entry}
                    isExpanded={expandedIds.has(entry.id)}
                    isCopied={copiedId === entry.id}
                    repasteStatus={repasteFeedbackById[entry.id] ?? null}
                    isRepasting={repastingId === entry.id}
                    isRetransforming={retransformingId === entry.id}
                    isDeleting={deletingId === entry.id}
                    dictionaryItems={dictionaryItems}
                    transforms={transforms}
                    onToggleExpand={handleToggleExpand}
                    onCopy={handleCopy}
                    onRepaste={(id) => void handleRepaste(id)}
                    onRetransform={handleRetransform}
                    onDelete={handleDelete}
                    onDictionaryAdded={handleDictionaryAdded}
                  />
                ))}
              </div>
            </section>
          ))}

          {/* Pagination */}
          {hasMore && (
            <div className="flex justify-center pt-2">
              <button
                type="button"
                disabled={isLoadingMore}
                onClick={handleLoadMore}
                data-testid="history-load-more"
                className="inline-flex items-center gap-2 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-5 py-2.5 text-sm font-medium text-[var(--xo-ink)] shadow-xs transition hover:border-teal-700/40 disabled:opacity-50"
              >
                {isLoadingMore && <Loader2 className="h-4 w-4 animate-spin" />}
                <span>
                  Load more ({totalFiltered - items.length} remaining)
                </span>
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
