import { useMemo, useState } from 'react';
import {
  ArrowDownRight,
  ArrowRight,
  ArrowUpRight,
  BookOpenCheck,
  BookPlus,
  Check,
  ChevronDown,
  ChevronRight,
  EyeOff,
  Minus,
  Pin,
  RotateCcw,
  Search,
  Sparkles,
  Trophy,
} from 'lucide-react';
import { api } from '../../lib/api';
import type {
  PhraseCoachingCategory,
  PhraseCoachingItem,
  PhraseCoachingResponse,
  PhraseCoachingStatus,
  PhraseCoachingTrend,
} from '../../types/api';
import { computeWordDiff } from '../history/diffUtils';

interface PhraseCoachingSectionProps {
  report: PhraseCoachingResponse | null;
  onRefresh: () => void;
}

const CATEGORY_LABELS: Record<PhraseCoachingCategory, string> = {
  word_choice: 'Word Choice',
  conciseness: 'Conciseness',
  grammar_flow: 'Grammar & Flow',
  filler: 'Filler / Habit',
  locale: 'Locale & Spelling',
};

const CATEGORY_FILTERS: Array<{ value: 'all' | PhraseCoachingCategory; label: string }> = [
  { value: 'all', label: 'All' },
  { value: 'word_choice', label: 'Word Choice' },
  { value: 'conciseness', label: 'Conciseness' },
  { value: 'grammar_flow', label: 'Grammar & Flow' },
  { value: 'filler', label: 'Fillers' },
  { value: 'locale', label: 'Locale & Spelling' },
];

function TrendBadge({ trend }: { trend: PhraseCoachingTrend }) {
  if (trend === 'improving') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-emerald-600/25 bg-emerald-500/10 px-2 py-0.5 text-[11px] font-medium text-emerald-800 dark:text-emerald-300">
        <ArrowDownRight className="h-3 w-3" />
        Improving
      </span>
    );
  }
  if (trend === 'rising') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-rose-500/25 bg-rose-500/10 px-2 py-0.5 text-[11px] font-medium text-rose-700 dark:text-rose-300">
        <ArrowUpRight className="h-3 w-3" />
        Rising
      </span>
    );
  }
  if (trend === 'new') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-amber-600/25 bg-amber-500/10 px-2 py-0.5 text-[11px] font-medium text-amber-800 dark:text-amber-300">
        <Sparkles className="h-3 w-3" />
        New
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-2 py-0.5 text-[11px] font-medium text-[var(--xo-ink-muted)]">
      <Minus className="h-3 w-3" />
      Steady
    </span>
  );
}

export function PhraseCoachingSection({ report, onRefresh }: PhraseCoachingSectionProps) {
  const [statusTab, setStatusTab] = useState<PhraseCoachingStatus>('active');
  const [categoryFilter, setCategoryFilter] = useState<'all' | PhraseCoachingCategory>('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [expandedKey, setExpandedKey] = useState<string | null>(null);
  const [busyKey, setBusyKey] = useState<string | null>(null);

  const items = report?.items ?? [];

  const filteredItems = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return items.filter((item) => {
      if (item.status !== statusTab) return false;
      if (categoryFilter !== 'all' && item.category !== categoryFilter) return false;
      if (q) {
        const hay = `${item.spoken_phrase} ${item.recommended_phrase}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [items, statusTab, categoryFilter, searchQuery]);

  const handleStatusUpdate = async (
    item: PhraseCoachingItem,
    patch: { status?: PhraseCoachingStatus; pinned?: boolean },
  ) => {
    setBusyKey(item.phrase_key);
    try {
      await api.updatePhraseCoachingStatus({
        phrase_key: item.phrase_key,
        spoken_phrase: item.spoken_phrase,
        recommended_phrase: item.recommended_phrase,
        status: patch.status,
        pinned: patch.pinned,
      });
      onRefresh();
    } finally {
      setBusyKey(null);
    }
  };

  const handlePromote = async (item: PhraseCoachingItem) => {
    if (!item.recommended_phrase.trim()) return;
    setBusyKey(item.phrase_key);
    try {
      await api.promotePhraseToDictionary({
        phrase_key: item.phrase_key,
        spoken_phrase: item.spoken_phrase,
        recommended_phrase: item.recommended_phrase,
        scope: 'global',
      });
      onRefresh();
    } finally {
      setBusyKey(null);
    }
  };

  if (!report || items.length === 0) {
    return (
      <section
        data-testid="phrase-coaching-section"
        className="rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-5"
      >
        <div className="flex items-center gap-2">
          <BookOpenCheck className="h-4 w-4 text-teal-700 dark:text-teal-300" />
          <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--xo-ink-muted)]">
            Speech Coaching Dictionary (Spoken → Recommended)
          </h3>
        </div>
        <p className="mt-2 text-sm text-[var(--xo-ink-muted)]">
          Dictate a few more sentences and XoProse will automatically group recurring phrasing habits,
          filler words, and stronger alternatives into your personal learning table.
        </p>
      </section>
    );
  }

  return (
    <section data-testid="phrase-coaching-section" className="space-y-4">
      {/* Top 3 Focus Swaps */}
      {report.focus_swaps.length > 0 ? (
        <article
          data-testid="phrase-coaching-focus-swaps"
          className="rounded-2xl border border-teal-700/20 bg-[var(--xo-accent-soft)]/35 p-5"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-teal-700 dark:text-teal-300" />
              <h3 className="text-xs font-semibold uppercase tracking-wider text-teal-800 dark:text-teal-300">
                This Week&apos;s Top {report.focus_swaps.length} Focus Swaps
              </h3>
            </div>
            <span className="text-[11px] text-[var(--xo-ink-muted)]">
              Highest-impact wording habits to practice right now
            </span>
          </div>

          <div className="mt-3 grid gap-3 md:grid-cols-3">
            {report.focus_swaps.map((swap) => (
              <div
                key={swap.phrase_key}
                className="flex flex-col justify-between gap-2 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-3.5"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-[var(--xo-ink-muted)]">
                    {CATEGORY_LABELS[swap.category]}
                  </span>
                  <span className="xo-tabular text-[11px] font-medium text-[var(--xo-ink-muted)]">
                    {swap.total_count}× in {report.days}d
                  </span>
                </div>

                <div className="flex flex-wrap items-center gap-1.5 text-xs sm:text-[13px]">
                  <span
                    dir="auto"
                    className="rounded bg-rose-500/12 px-1.5 py-0.5 text-rose-700 line-through dark:text-rose-300"
                  >
                    {swap.spoken_phrase}
                  </span>
                  <ArrowRight className="h-3.5 w-3.5 shrink-0 text-[var(--xo-ink-muted)]" />
                  {swap.recommended_phrase ? (
                    <span
                      dir="auto"
                      className="rounded bg-[var(--xo-accent-soft)] px-1.5 py-0.5 font-medium text-teal-800 dark:text-teal-300"
                    >
                      {swap.recommended_phrase}
                    </span>
                  ) : (
                    <span className="italic text-[var(--xo-ink-muted)]">(drop filler)</span>
                  )}
                </div>
              </div>
            ))}
          </div>
        </article>
      ) : null}

      {/* Main Coaching Phrasebook Table */}
      <article className="rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-5">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="flex items-center gap-2">
              <BookOpenCheck className="h-4 w-4 text-teal-700 dark:text-teal-300" />
              <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--xo-ink-muted)]">
                Speech Coaching Dictionary · Last {report.days} Days
              </h3>
            </div>
            <p className="mt-1 text-xs text-[var(--xo-ink-muted)]">
              Click any row to inspect real sentences, pin habits to practice, mark them mastered, or promote to auto-replace.
            </p>
          </div>

          {/* Status Tabs: Active / Mastered / Ignored */}
          <div className="inline-flex rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] p-1 text-xs">
            <button
              type="button"
              onClick={() => setStatusTab('active')}
              className={`cursor-pointer rounded-lg px-2.5 py-1 font-medium transition ${
                statusTab === 'active'
                  ? 'bg-[var(--xo-surface)] text-[var(--xo-ink)] shadow-xs'
                  : 'text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]'
              }`}
            >
              Active ({report.total_active})
            </button>
            <button
              type="button"
              onClick={() => setStatusTab('mastered')}
              className={`inline-flex cursor-pointer items-center gap-1 rounded-lg px-2.5 py-1 font-medium transition ${
                statusTab === 'mastered'
                  ? 'bg-[var(--xo-surface)] text-emerald-700 shadow-xs dark:text-emerald-300'
                  : 'text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]'
              }`}
            >
              <Trophy className="h-3 w-3" />
              Mastered ({report.total_mastered})
            </button>
            <button
              type="button"
              onClick={() => setStatusTab('ignored')}
              className={`cursor-pointer rounded-lg px-2.5 py-1 font-medium transition ${
                statusTab === 'ignored'
                  ? 'bg-[var(--xo-surface)] text-[var(--xo-ink)] shadow-xs'
                  : 'text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]'
              }`}
            >
              Ignored ({report.total_ignored})
            </button>
          </div>
        </div>

        {/* Filter Bar */}
        <div className="mt-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex flex-wrap gap-1.5">
            {CATEGORY_FILTERS.map((cat) => (
              <button
                key={cat.value}
                type="button"
                onClick={() => setCategoryFilter(cat.value)}
                className={`cursor-pointer rounded-full border px-2.5 py-1 text-[11px] font-medium transition ${
                  categoryFilter === cat.value
                    ? 'border-teal-700/35 bg-[var(--xo-accent-soft)] text-teal-800 dark:border-teal-400/35 dark:text-teal-300'
                    : 'border-[var(--xo-border)] bg-[var(--xo-surface-subtle)]/60 text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]'
                }`}
              >
                {cat.label}
              </button>
            ))}
          </div>

          <div className="relative w-full sm:w-64">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-[var(--xo-ink-muted)]" />
            <input
              type="search"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Filter spoken or better phrase…"
              aria-label="Filter coaching phrases"
              className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)]/50 py-1.5 pr-3 pl-8 text-xs text-[var(--xo-ink)] placeholder:text-[var(--xo-ink-muted)] focus:border-teal-700/50 focus:outline-none"
            />
          </div>
        </div>

        {/* Table */}
        {filteredItems.length === 0 ? (
          <div className="mt-4 rounded-xl border border-dashed border-[var(--xo-border)] p-6 text-center text-xs text-[var(--xo-ink-muted)]">
            No {statusTab} phrase habits match the current filter.
          </div>
        ) : (
          <div className="mt-4 overflow-x-auto rounded-xl border border-[var(--xo-border)]">
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-[var(--xo-border)] bg-[var(--xo-surface-subtle)]/70 text-[10px] font-semibold uppercase tracking-wider text-[var(--xo-ink-muted)]">
                  <th className="py-2.5 pr-2 pl-3">Spoken (Your Habit)</th>
                  <th className="px-2 py-2.5">Recommended Alternative</th>
                  <th className="px-2 py-2.5">Category</th>
                  <th className="px-2 py-2.5">Count &amp; Trend</th>
                  <th className="py-2.5 pr-3 pl-2 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--xo-border)]">
                {filteredItems.map((item) => {
                  const isExpanded = expandedKey === item.phrase_key;
                  const isBusy = busyKey === item.phrase_key;
                  return (
                    <>
                      <tr
                        key={item.phrase_key}
                        data-testid={`phrase-row-${item.phrase_key}`}
                        onClick={() =>
                          setExpandedKey(isExpanded ? null : item.phrase_key)
                        }
                        className="cursor-pointer transition hover:bg-[var(--xo-surface-subtle)]/40"
                      >
                        <td className="py-2.5 pr-2 pl-3 align-middle">
                          <div className="flex items-center gap-1.5">
                            {isExpanded ? (
                              <ChevronDown className="h-3.5 w-3.5 shrink-0 text-[var(--xo-ink-muted)]" />
                            ) : (
                              <ChevronRight className="h-3.5 w-3.5 shrink-0 text-[var(--xo-ink-muted)]" />
                            )}
                            <span
                              dir="auto"
                              className="rounded bg-rose-500/12 px-1.5 py-0.5 text-rose-700 line-through dark:text-rose-300"
                            >
                              {item.spoken_phrase}
                            </span>
                            {item.pinned ? (
                              <Pin className="h-3 w-3 shrink-0 text-teal-700 dark:text-teal-300" />
                            ) : null}
                          </div>
                        </td>

                        <td className="px-2 py-2.5 align-middle">
                          {item.recommended_phrase ? (
                            <span
                              dir="auto"
                              className="rounded bg-[var(--xo-accent-soft)] px-1.5 py-0.5 font-medium text-teal-800 dark:text-teal-300"
                            >
                              {item.recommended_phrase}
                            </span>
                          ) : (
                            <span className="italic text-[var(--xo-ink-muted)]">
                              (omit filler)
                            </span>
                          )}
                        </td>

                        <td className="px-2 py-2.5 align-middle">
                          <span className="rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-2 py-0.5 text-[10px] font-medium text-[var(--xo-ink-muted)]">
                            {CATEGORY_LABELS[item.category]}
                          </span>
                        </td>

                        <td className="px-2 py-2.5 align-middle">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="xo-tabular font-semibold text-[var(--xo-ink)]">
                              {item.total_count}×
                            </span>
                            <span className="xo-tabular text-[11px] text-[var(--xo-ink-muted)]">
                              ({item.current_7d_count}w / {item.previous_7d_count}p)
                            </span>
                            <TrendBadge trend={item.trend} />
                          </div>
                        </td>

                        <td
                          className="py-2.5 pr-3 pl-2 text-right align-middle"
                          onClick={(e) => e.stopPropagation()}
                        >
                          <div className="inline-flex items-center justify-end gap-1">
                            {item.status === 'active' ? (
                              <>
                                <button
                                  type="button"
                                  disabled={isBusy}
                                  onClick={() =>
                                    void handleStatusUpdate(item, { pinned: !item.pinned })
                                  }
                                  title={item.pinned ? 'Unpin focus' : 'Pin to Top Focus'}
                                  className={`cursor-pointer rounded-lg border p-1.5 transition ${
                                    item.pinned
                                      ? 'border-teal-700/35 bg-[var(--xo-accent-soft)] text-teal-800 dark:text-teal-300'
                                      : 'border-[var(--xo-border)] text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]'
                                  }`}
                                >
                                  <Pin className="h-3 w-3" />
                                </button>
                                <button
                                  type="button"
                                  disabled={isBusy}
                                  onClick={() =>
                                    void handleStatusUpdate(item, { status: 'mastered' })
                                  }
                                  title="Mark as mastered"
                                  className="cursor-pointer rounded-lg border border-[var(--xo-border)] p-1.5 text-[var(--xo-ink-muted)] transition hover:border-emerald-600/40 hover:text-emerald-700 dark:hover:text-emerald-300"
                                >
                                  <Check className="h-3 w-3" />
                                </button>
                                {item.recommended_phrase ? (
                                  <button
                                    type="button"
                                    disabled={isBusy || item.promoted_to_dict}
                                    onClick={() => void handlePromote(item)}
                                    title={
                                      item.promoted_to_dict
                                        ? 'Already in auto-replace Dictionary'
                                        : 'Promote to auto-replace Dictionary'
                                    }
                                    className={`cursor-pointer rounded-lg border p-1.5 transition ${
                                      item.promoted_to_dict
                                        ? 'border-teal-700/30 bg-[var(--xo-accent-soft)]/60 text-teal-700 dark:text-teal-300'
                                        : 'border-[var(--xo-border)] text-[var(--xo-ink-muted)] hover:border-teal-700/40 hover:text-teal-800 dark:hover:text-teal-300'
                                    }`}
                                  >
                                    <BookPlus className="h-3 w-3" />
                                  </button>
                                ) : null}
                                <button
                                  type="button"
                                  disabled={isBusy}
                                  onClick={() =>
                                    void handleStatusUpdate(item, { status: 'ignored' })
                                  }
                                  title="Ignore this phrase"
                                  className="cursor-pointer rounded-lg border border-[var(--xo-border)] p-1.5 text-[var(--xo-ink-muted)] transition hover:text-[var(--xo-ink)]"
                                >
                                  <EyeOff className="h-3 w-3" />
                                </button>
                              </>
                            ) : (
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() =>
                                  void handleStatusUpdate(item, { status: 'active' })
                                }
                                title="Move back to Active"
                                className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-[var(--xo-border)] px-2 py-1 text-[11px] font-medium text-[var(--xo-ink-muted)] transition hover:text-[var(--xo-ink)]"
                              >
                                <RotateCcw className="h-3 w-3" />
                                Reactivate
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>

                      {/* Expandable Real-Sentence Context Drawer */}
                      {isExpanded ? (
                        <tr key={`${item.phrase_key}-examples`} className="bg-[var(--xo-surface-subtle)]/35">
                          <td colSpan={5} className="p-3.5">
                            <div className="space-y-2.5">
                              <div className="text-[10px] font-semibold uppercase tracking-wider text-[var(--xo-ink-muted)]">
                                Recent Context From Your Dictations ({item.examples.length})
                              </div>
                              {item.examples.map((ex) => {
                                const diff = computeWordDiff(ex.statement, ex.recommendation);
                                return (
                                  <div
                                    key={ex.history_id}
                                    className="grid gap-2.5 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-3 md:grid-cols-2"
                                  >
                                    <div>
                                      <div className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-[var(--xo-ink-muted)]">
                                        Spoken (Raw) · {ex.app_category}
                                      </div>
                                      <p dir="auto" className="text-xs leading-relaxed text-[var(--xo-ink-muted)]">
                                        {diff.tokens
                                          .filter((t) => t.kind !== 'added')
                                          .map((tok, idx) =>
                                            tok.kind === 'removed' && !tok.isWhitespace ? (
                                              <span
                                                key={idx}
                                                className="rounded bg-rose-500/12 px-1 text-rose-700 line-through dark:text-rose-300"
                                              >
                                                {tok.text}
                                              </span>
                                            ) : (
                                              <span key={idx}>{tok.text}</span>
                                            ),
                                          )}
                                      </p>
                                    </div>
                                    <div className="border-t border-[var(--xo-border)] pt-2 md:border-t-0 md:border-l md:pt-0 md:pl-3">
                                      <div className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-teal-700 dark:text-teal-300">
                                        Refined (After)
                                      </div>
                                      <p dir="auto" className="text-xs leading-relaxed text-[var(--xo-ink)]">
                                        {diff.tokens
                                          .filter((t) => t.kind !== 'removed')
                                          .map((tok, idx) =>
                                            tok.kind === 'added' && !tok.isWhitespace ? (
                                              <span
                                                key={idx}
                                                className="rounded bg-[var(--xo-accent-soft)] px-1 font-medium text-teal-800 dark:text-teal-300"
                                              >
                                                {tok.text}
                                              </span>
                                            ) : (
                                              <span key={idx}>{tok.text}</span>
                                            ),
                                          )}
                                      </p>
                                    </div>
                                  </div>
                                );
                              })}
                            </div>
                          </td>
                        </tr>
                      ) : null}
                    </>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </article>
    </section>
  );
}
