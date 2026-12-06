import { useEffect, useMemo, useState } from 'react';
import {
  AlertCircle,
  BookPlus,
  Check,
  Columns2,
  Copy,
  FileDiff,
  Loader2,
  Sparkles,
  Table2,
  Wand2,
  X,
} from 'lucide-react';
import { ApiRequestError, api } from '../../lib/api';
import type { DictionaryItem, HistoryEntry, TransformItem } from '../../types/api';
import {
  buildInsightsTableRows,
  computeWordDiff,
  copyTextToClipboard,
  extractSelectableWords,
  hasUrduScript,
} from './diffUtils';

type DiffViewMode = 'table' | 'inline' | 'side-by-side';

export interface TranscriptDiffInspectorProps {
  entry: HistoryEntry;
  dictionaryItems: DictionaryItem[];
  transforms: TransformItem[];
  isRetransforming: boolean;
  onRetransform: (entryId: number, transformName: string) => Promise<void>;
  onDictionaryAdded: (item: DictionaryItem) => void;
}

export function TranscriptDiffInspector({
  entry,
  dictionaryItems,
  transforms,
  isRetransforming,
  onRetransform,
  onDictionaryAdded,
}: TranscriptDiffInspectorProps) {
  const [viewMode, setViewMode] = useState<DiffViewMode>('table');
  const [copiedTarget, setCopiedTarget] = useState<'raw' | 'cleaned' | null>(null);

  // Add-to-dictionary inline panel state
  const [showDictForm, setShowDictForm] = useState<boolean>(false);
  const [spokenAlias, setSpokenAlias] = useState<string>('');
  const [canonical, setCanonical] = useState<string>('');
  const [scope, setScope] = useState<'personal' | 'shared'>('personal');
  const [dictSubmitting, setDictSubmitting] = useState<boolean>(false);
  const [dictFeedback, setDictFeedback] = useState<{
    kind: 'success' | 'error';
    message: string;
  } | null>(null);

  useEffect(() => {
    if (!copiedTarget) return;
    const timer = window.setTimeout(() => setCopiedTarget(null), 1600);
    return () => window.clearTimeout(timer);
  }, [copiedTarget]);

  const diff = useMemo(
    () => computeWordDiff(entry.raw_text || '', entry.cleaned_text || '', dictionaryItems),
    [entry.raw_text, entry.cleaned_text, dictionaryItems],
  );

  const insightRows = useMemo(
    () => buildInsightsTableRows(entry.raw_text || '', entry.cleaned_text || '', dictionaryItems),
    [entry.raw_text, entry.cleaned_text, dictionaryItems],
  );

  const selectableWords = useMemo(
    () => extractSelectableWords(entry.raw_text || '', entry.cleaned_text || ''),
    [entry.raw_text, entry.cleaned_text],
  );

  const isRtl = hasUrduScript(entry.raw_text) || hasUrduScript(entry.cleaned_text);

  const handleCopy = (target: 'raw' | 'cleaned', text: string) => {
    void copyTextToClipboard(text).then((ok) => {
      if (ok) setCopiedTarget(target);
    });
  };

  const handlePickWordChip = (word: string) => {
    setShowDictForm(true);
    setDictFeedback(null);
    if (!spokenAlias.trim()) {
      setSpokenAlias(word.toLowerCase());
      setCanonical(word);
    } else {
      setCanonical(word);
    }
  };

  const handleSubmitDictionary = async (e: React.FormEvent) => {
    e.preventDefault();
    const alias = spokenAlias.trim();
    const canon = canonical.trim();
    if (!alias || !canon) {
      setDictFeedback({
        kind: 'error',
        message: 'Enter both a spoken phrase/alias and the canonical spelling.',
      });
      return;
    }

    setDictSubmitting(true);
    setDictFeedback(null);
    try {
      const created = await api.createDictionaryItem({
        spoken_alias: alias,
        canonical: canon,
        scope,
        auto_learned: false,
      });
      onDictionaryAdded(created);
      setDictFeedback({
        kind: 'success',
        message: `Saved "${created.spoken_alias}" → "${created.canonical}" (${created.scope})`,
      });
      setSpokenAlias('');
      setCanonical('');
    } catch (err) {
      if (err instanceof ApiRequestError && err.status === 409) {
        setDictFeedback({
          kind: 'error',
          message: `"${alias}" is already in your Dictionary.`,
        });
      } else {
        setDictFeedback({
          kind: 'error',
          message: err instanceof Error ? err.message : 'Could not save dictionary term.',
        });
      }
    } finally {
      setDictSubmitting(false);
    }
  };

  const availableTransforms = useMemo(() => {
    const map = new Map<string, TransformItem>();
    for (const t of transforms) {
      if (t.enabled) {
        map.set(t.name.toLowerCase(), t);
      }
    }
    // Ensure built-ins are always available even if transforms haven't loaded
    if (!map.has('polish')) {
      map.set('polish', {
        id: -1,
        name: 'Polish',
        hotkey: 'win+alt+1',
        description: 'Refine grammar, flow, and clarity.',
        system_prompt: '',
        is_default: true,
        enabled: true,
        created_at: '',
      });
    }
    if (!map.has('prompt engineer')) {
      map.set('prompt engineer', {
        id: -2,
        name: 'Prompt Engineer',
        hotkey: 'win+alt+2',
        description: 'Structure dictation into a crisp AI prompt.',
        system_prompt: '',
        is_default: true,
        enabled: true,
        created_at: '',
      });
    }
    return Array.from(map.values());
  }, [transforms]);

  const wordDeltaLabel =
    diff.wordDelta === 0
      ? '0 words'
      : diff.wordDelta > 0
        ? `+${diff.wordDelta} words`
        : `${diff.wordDelta} words`;

  const charDeltaLabel =
    diff.charDelta === 0
      ? '0 chars'
      : diff.charDelta > 0
        ? `+${diff.charDelta} chars`
        : `${diff.charDelta} chars`;

  return (
    <div
      data-testid={`diff-inspector-${entry.id}`}
      className="mt-4 space-y-4 border-t border-[var(--xo-border)] pt-4"
    >
      {/* Inspector Header: Summary Chips & View Toggle */}
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <span className="inline-flex items-center gap-1 rounded-full border border-emerald-600/25 bg-emerald-600/10 px-2.5 py-0.5 font-medium text-emerald-800 dark:border-emerald-400/25 dark:text-emerald-300">
            <Sparkles className="h-3 w-3" />
            <span>
              {entry.fixes_count} {entry.fixes_count === 1 ? 'fix' : 'fixes'} made
            </span>
          </span>

          <span className="inline-flex items-center gap-1 rounded-full border border-teal-700/25 bg-[var(--xo-accent-soft)] px-2.5 py-0.5 font-medium text-teal-800 dark:border-teal-400/25 dark:text-teal-300">
            <span>
              {entry.dict_fixes_count} dictionary {entry.dict_fixes_count === 1 ? 'fix' : 'fixes'}
            </span>
          </span>

          <span className="rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-2.5 py-0.5 font-mono text-[11px] text-[var(--xo-ink-muted)]">
            {wordDeltaLabel} · {charDeltaLabel}
          </span>

          {diff.removedFillers.length > 0 && (
            <span className="inline-flex items-center gap-1 rounded-full border border-amber-600/25 bg-amber-500/10 px-2.5 py-0.5 text-[11px] font-medium text-amber-800 dark:border-amber-400/25 dark:text-amber-300">
              Fillers stripped: {diff.removedFillers.slice(0, 4).join(', ')}
              {diff.removedFillers.length > 4 ? ` +${diff.removedFillers.length - 4}` : ''}
            </span>
          )}
        </div>

        <div className="flex items-center gap-2">
          <div
            role="group"
            aria-label="Diff display mode"
            className="inline-flex rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] p-0.5"
          >
            <button
              type="button"
              onClick={() => setViewMode('table')}
              data-testid={`diff-mode-table-${entry.id}`}
              className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-medium transition ${
                viewMode === 'table'
                  ? 'bg-[var(--xo-surface)] text-[var(--xo-ink)] shadow-xs'
                  : 'text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]'
              }`}
            >
              <Table2 className="h-3.5 w-3.5" />
              <span>Insights Table</span>
            </button>
            <button
              type="button"
              onClick={() => setViewMode('inline')}
              data-testid={`diff-mode-inline-${entry.id}`}
              className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-medium transition ${
                viewMode === 'inline'
                  ? 'bg-[var(--xo-surface)] text-[var(--xo-ink)] shadow-xs'
                  : 'text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]'
              }`}
            >
              <FileDiff className="h-3.5 w-3.5" />
              <span>Inline Diff</span>
            </button>
            <button
              type="button"
              onClick={() => setViewMode('side-by-side')}
              data-testid={`diff-mode-split-${entry.id}`}
              className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-medium transition ${
                viewMode === 'side-by-side'
                  ? 'bg-[var(--xo-surface)] text-[var(--xo-ink)] shadow-xs'
                  : 'text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]'
              }`}
            >
              <Columns2 className="h-3.5 w-3.5" />
              <span>Side-by-Side</span>
            </button>
          </div>
        </div>
      </div>

      {/* Matched Dictionary Terms Highlight */}
      {diff.matchedDictionaryItems.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 rounded-xl border border-teal-700/20 bg-[var(--xo-accent-soft)]/55 px-3 py-2 text-xs">
          <span className="font-medium text-teal-800 dark:text-teal-300">
            Dictionary matches:
          </span>
          {diff.matchedDictionaryItems.map((item) => (
            <span
              key={item.id}
              className="inline-flex items-center gap-1 rounded-full border border-teal-700/25 bg-[var(--xo-surface)] px-2 py-0.5 font-mono text-[11px] text-[var(--xo-ink)]"
            >
              <span className="text-[var(--xo-ink-muted)]">{item.spoken_alias}</span>
              <span aria-hidden="true">→</span>
              <span className="font-semibold text-teal-700 dark:text-teal-300">
                {item.canonical}
              </span>
            </span>
          ))}
        </div>
      )}

      {/* Diff Canvas */}
      {viewMode === 'table' ? (
        <div
          data-testid={`insights-table-${entry.id}`}
          className="overflow-hidden rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)]/60"
        >
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs sm:text-[13px]">
              <thead>
                <tr className="border-b border-[var(--xo-border)] bg-[var(--xo-surface)] text-[11px] font-semibold uppercase tracking-wider text-[var(--xo-ink-muted)]">
                  <th className="w-[30%] px-3.5 py-2.5">Your Statement (Before)</th>
                  <th className="w-[30%] px-3.5 py-2.5">Recommendation (After)</th>
                  <th className="w-[40%] px-3.5 py-2.5">Rationale (Why)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--xo-border)]/70">
                {insightRows.map((row, idx) => (
                  <tr key={idx} className="align-top transition hover:bg-[var(--xo-surface)]/70">
                    <td
                      dir={isRtl ? 'auto' : 'ltr'}
                      className="px-3.5 py-2.5 leading-relaxed text-[var(--xo-ink-muted)]"
                    >
                      {row.statement}
                    </td>
                    <td
                      dir={isRtl ? 'auto' : 'ltr'}
                      className="px-3.5 py-2.5 font-medium leading-relaxed text-teal-800 dark:text-teal-300"
                    >
                      {row.recommendation}
                    </td>
                    <td className="px-3.5 py-2.5 leading-relaxed text-[var(--xo-ink)]">
                      {row.rationale}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex flex-wrap items-center justify-end gap-2 border-t border-[var(--xo-border)]/70 bg-[var(--xo-surface)]/60 px-3.5 py-2">
            <button
              type="button"
              onClick={() => handleCopy('raw', entry.raw_text)}
              className="inline-flex items-center gap-1 rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-1 text-xs font-medium text-[var(--xo-ink-muted)] transition hover:text-[var(--xo-ink)]"
            >
              {copiedTarget === 'raw' ? (
                <>
                  <Check className="h-3 w-3 text-emerald-600 dark:text-emerald-400" />
                  <span>Raw Copied</span>
                </>
              ) : (
                <>
                  <Copy className="h-3 w-3" />
                  <span>Copy Raw</span>
                </>
              )}
            </button>
            <button
              type="button"
              onClick={() => handleCopy('cleaned', entry.cleaned_text)}
              className="inline-flex items-center gap-1 rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-1 text-xs font-medium text-[var(--xo-ink)] transition hover:border-teal-700/40"
            >
              {copiedTarget === 'cleaned' ? (
                <>
                  <Check className="h-3 w-3 text-emerald-600 dark:text-emerald-400" />
                  <span>Cleaned Copied</span>
                </>
              ) : (
                <>
                  <Copy className="h-3 w-3" />
                  <span>Copy Cleaned</span>
                </>
              )}
            </button>
          </div>
        </div>
      ) : viewMode === 'inline' ? (
        <div className="rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)]/70 p-4">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--xo-ink-muted)]">
            <span className="font-medium uppercase tracking-wider">
              Raw → Cleaned Word Diff
            </span>
            <div className="flex items-center gap-3">
              <span className="inline-flex items-center gap-1">
                <span className="h-2 w-2 rounded-full bg-rose-500/80" />
                Removed / Filler
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="h-2 w-2 rounded-full bg-teal-600 dark:bg-teal-400" />
                Cleaned / Dictionary
              </span>
            </div>
          </div>

          {!diff.hasChanges ? (
            <p
              dir={isRtl ? 'auto' : 'ltr'}
              className="whitespace-pre-wrap text-sm leading-relaxed text-[var(--xo-ink)]"
            >
              {entry.cleaned_text || entry.raw_text}
            </p>
          ) : (
            <div
              dir={isRtl ? 'auto' : 'ltr'}
              className="whitespace-pre-wrap text-sm leading-7 text-[var(--xo-ink)]"
            >
              {diff.tokens.map((tok, idx) => {
                if (tok.kind === 'equal') {
                  if (tok.matchedDictionary) {
                    return (
                      <span
                        key={idx}
                        title={`Dictionary: ${tok.matchedDictionary.spoken_alias} → ${tok.matchedDictionary.canonical}`}
                        className="rounded px-0.5 underline decoration-teal-600/60 decoration-dotted underline-offset-4 dark:decoration-teal-400/60"
                      >
                        {tok.text}
                      </span>
                    );
                  }
                  return <span key={idx}>{tok.text}</span>;
                }

                if (tok.kind === 'removed') {
                  if (tok.isWhitespace) {
                    return <span key={idx}>{tok.text}</span>;
                  }
                  return (
                    <del
                      key={idx}
                      title={tok.isFiller ? 'Filler word removed' : 'Removed from raw speech'}
                      className={
                        tok.isFiller
                          ? 'mx-0.5 rounded bg-amber-500/18 px-1 py-0.5 text-amber-900 line-through decoration-amber-700/70 dark:bg-amber-400/20 dark:text-amber-200'
                          : 'mx-0.5 rounded bg-rose-500/15 px-1 py-0.5 text-rose-800 line-through decoration-rose-600/70 dark:bg-rose-400/18 dark:text-rose-200'
                      }
                    >
                      {tok.text}
                    </del>
                  );
                }

                // added
                if (tok.isWhitespace) {
                  return <span key={idx}>{tok.text}</span>;
                }
                return (
                  <ins
                    key={idx}
                    title={
                      tok.matchedDictionary
                        ? `Dictionary canonical: ${tok.matchedDictionary.canonical}`
                        : 'Cleaned / refined text'
                    }
                    className="mx-0.5 rounded bg-teal-600/15 px-1 py-0.5 font-medium text-teal-900 no-underline dark:bg-teal-400/20 dark:text-teal-200"
                  >
                    {tok.text}
                  </ins>
                );
              })}
            </div>
          )}

          <div className="mt-3 flex flex-wrap items-center justify-end gap-2 border-t border-[var(--xo-border)]/70 pt-2.5">
            <button
              type="button"
              onClick={() => handleCopy('raw', entry.raw_text)}
              className="inline-flex items-center gap-1 rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-1 text-xs font-medium text-[var(--xo-ink-muted)] transition hover:text-[var(--xo-ink)]"
            >
              {copiedTarget === 'raw' ? (
                <>
                  <Check className="h-3 w-3 text-emerald-600 dark:text-emerald-400" />
                  <span>Raw Copied</span>
                </>
              ) : (
                <>
                  <Copy className="h-3 w-3" />
                  <span>Copy Raw</span>
                </>
              )}
            </button>
            <button
              type="button"
              onClick={() => handleCopy('cleaned', entry.cleaned_text)}
              className="inline-flex items-center gap-1 rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-1 text-xs font-medium text-[var(--xo-ink)] transition hover:border-teal-700/40"
            >
              {copiedTarget === 'cleaned' ? (
                <>
                  <Check className="h-3 w-3 text-emerald-600 dark:text-emerald-400" />
                  <span>Cleaned Copied</span>
                </>
              ) : (
                <>
                  <Copy className="h-3 w-3" />
                  <span>Copy Cleaned</span>
                </>
              )}
            </button>
          </div>
        </div>
      ) : (
        <div className="grid gap-3 md:grid-cols-2">
          <div className="flex flex-col justify-between rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)]/70 p-3.5">
            <div>
              <div className="mb-2 flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-[var(--xo-ink-muted)]">
                <span>Raw Speech</span>
                <span className="font-mono">{diff.rawWordCount}w</span>
              </div>
              <p
                dir="auto"
                className="whitespace-pre-wrap text-sm leading-relaxed text-[var(--xo-ink-muted)]"
              >
                {entry.raw_text || '-'}
              </p>
            </div>
            <div className="mt-3 flex justify-end">
              <button
                type="button"
                onClick={() => handleCopy('raw', entry.raw_text)}
                className="inline-flex items-center gap-1 rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2 py-1 text-[11px] font-medium text-[var(--xo-ink-muted)] transition hover:text-[var(--xo-ink)]"
              >
                {copiedTarget === 'raw' ? <Check className="h-3 w-3" /> : <Copy className="h-3 w-3" />}
                <span>{copiedTarget === 'raw' ? 'Copied' : 'Copy Raw'}</span>
              </button>
            </div>
          </div>

          <div className="flex flex-col justify-between rounded-xl border border-teal-700/25 bg-[var(--xo-accent-soft)]/35 p-3.5">
            <div>
              <div className="mb-2 flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-teal-800 dark:text-teal-300">
                <span>Cleaned Transcript</span>
                <span className="font-mono">{diff.cleanedWordCount}w</span>
              </div>
              <p
                dir="auto"
                className="whitespace-pre-wrap text-sm leading-relaxed text-[var(--xo-ink)]"
              >
                {entry.cleaned_text || '-'}
              </p>
            </div>
            <div className="mt-3 flex justify-end">
              <button
                type="button"
                onClick={() => handleCopy('cleaned', entry.cleaned_text)}
                className="inline-flex items-center gap-1 rounded-lg border border-teal-700/25 bg-[var(--xo-surface)] px-2 py-1 text-[11px] font-medium text-teal-800 transition hover:border-teal-700/50 dark:text-teal-300"
              >
                {copiedTarget === 'cleaned' ? (
                  <Check className="h-3 w-3" />
                ) : (
                  <Copy className="h-3 w-3" />
                )}
                <span>{copiedTarget === 'cleaned' ? 'Copied' : 'Copy Cleaned'}</span>
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Re-run Transform Action Bar + Add Word to Dictionary Trigger */}
      <div className="flex flex-wrap items-center justify-between gap-2.5 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3.5 py-2.5">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="inline-flex items-center gap-1 text-xs font-medium text-[var(--xo-ink-muted)]">
            {isRetransforming ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin text-teal-700 dark:text-teal-300" />
            ) : (
              <Wand2 className="h-3.5 w-3.5 text-teal-700 dark:text-teal-300" />
            )}
            <span>Re-run Transform:</span>
          </span>

          {availableTransforms.map((t) => {
            const isActive =
              entry.transform_used.trim().toLowerCase() === t.name.trim().toLowerCase();
            return (
              <button
                key={t.name}
                type="button"
                disabled={isRetransforming}
                onClick={() => void onRetransform(entry.id, t.name)}
                data-testid={`retransform-btn-${entry.id}-${t.name.toLowerCase().replace(/\s+/g, '-')}`}
                className={`rounded-lg border px-2.5 py-1 text-xs font-medium transition disabled:opacity-50 ${
                  isActive
                    ? 'border-amber-600/35 bg-amber-500/12 text-amber-800 dark:border-amber-400/35 dark:text-amber-300'
                    : 'border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] text-[var(--xo-ink)] hover:border-teal-700/40 hover:text-teal-800 dark:hover:text-teal-300'
                }`}
              >
                {t.name}
              </button>
            );
          })}

          <button
            type="button"
            disabled={isRetransforming}
            onClick={() => void onRetransform(entry.id, '')}
            data-testid={`retransform-btn-${entry.id}-standard`}
            className={`rounded-lg border px-2.5 py-1 text-xs font-medium transition disabled:opacity-50 ${
              !entry.transform_used
                ? 'border-teal-700/30 bg-[var(--xo-accent-soft)] text-teal-800 dark:border-teal-400/30 dark:text-teal-300'
                : 'border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]'
            }`}
          >
            Standard Cleanup (No Transform)
          </button>
        </div>

        <button
          type="button"
          onClick={() => {
            setShowDictForm((prev) => !prev);
            setDictFeedback(null);
          }}
          data-testid={`add-dict-toggle-${entry.id}`}
          className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium transition ${
            showDictForm
              ? 'border-teal-700/35 bg-[var(--xo-accent-soft)] text-teal-800 dark:border-teal-400/35 dark:text-teal-300'
              : 'border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] text-[var(--xo-ink)] hover:border-teal-700/40'
          }`}
        >
          <BookPlus className="h-3.5 w-3.5" />
          <span>Add Word to Dictionary</span>
        </button>
      </div>

      {/* Inline Add Word to Dictionary Panel */}
      {showDictForm && (
        <div
          data-testid={`add-dict-panel-${entry.id}`}
          className="rounded-xl border border-teal-700/25 bg-[var(--xo-surface-subtle)]/80 p-4"
        >
          <div className="mb-2.5 flex items-center justify-between gap-2">
            <div>
              <h4 className="text-xs font-semibold uppercase tracking-wider text-teal-800 dark:text-teal-300">
                Teach XoProse Vocabulary
              </h4>
              <p className="text-xs text-[var(--xo-ink-muted)]">
                Click a word chip below or enter a spoken phrase and its canonical spelling.
              </p>
            </div>
            <button
              type="button"
              onClick={() => setShowDictForm(false)}
              aria-label="Close dictionary form"
              className="rounded-lg p-1 text-[var(--xo-ink-muted)] hover:bg-[var(--xo-surface)] hover:text-[var(--xo-ink)]"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          {selectableWords.length > 0 && (
            <div className="mb-3 flex flex-wrap gap-1.5">
              {selectableWords.map((word) => (
                <button
                  key={word}
                  type="button"
                  onClick={() => handlePickWordChip(word)}
                  className="rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-0.5 text-xs text-[var(--xo-ink)] transition hover:border-teal-700/45 hover:bg-[var(--xo-accent-soft)]"
                >
                  {word}
                </button>
              ))}
            </div>
          )}

          <form onSubmit={(e) => void handleSubmitDictionary(e)} className="grid gap-2.5 sm:grid-cols-12">
            <label className="sm:col-span-4">
              <span className="mb-1 block text-[11px] font-medium text-[var(--xo-ink-muted)]">
                Spoken Alias
              </span>
              <input
                type="text"
                value={spokenAlias}
                onChange={(e) => setSpokenAlias(e.target.value)}
                placeholder="e.g. xo flow"
                data-testid={`dict-alias-input-${entry.id}`}
                className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-1.5 text-xs text-[var(--xo-ink)] placeholder:text-[var(--xo-ink-muted)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
              />
            </label>

            <label className="sm:col-span-4">
              <span className="mb-1 block text-[11px] font-medium text-[var(--xo-ink-muted)]">
                Canonical Spelling
              </span>
              <input
                type="text"
                value={canonical}
                onChange={(e) => setCanonical(e.target.value)}
                placeholder="e.g. XoProse"
                data-testid={`dict-canonical-input-${entry.id}`}
                className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-1.5 text-xs text-[var(--xo-ink)] placeholder:text-[var(--xo-ink-muted)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
              />
            </label>

            <label className="sm:col-span-2">
              <span className="mb-1 block text-[11px] font-medium text-[var(--xo-ink-muted)]">
                Scope
              </span>
              <select
                value={scope}
                onChange={(e) => setScope(e.target.value as 'personal' | 'shared')}
                data-testid={`dict-scope-select-${entry.id}`}
                className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-1.5 text-xs text-[var(--xo-ink)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
              >
                <option value="personal">Personal</option>
                <option value="shared">Shared</option>
              </select>
            </label>

            <div className="flex items-end sm:col-span-2">
              <button
                type="submit"
                disabled={dictSubmitting}
                data-testid={`dict-submit-btn-${entry.id}`}
                className="inline-flex w-full items-center justify-center gap-1.5 rounded-xl bg-teal-700 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-teal-800 disabled:opacity-50 dark:bg-teal-500 dark:text-stone-950 dark:hover:bg-teal-400"
              >
                {dictSubmitting ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Check className="h-3.5 w-3.5" />
                )}
                <span>Save</span>
              </button>
            </div>
          </form>

          {dictFeedback && (
            <div
              data-testid={`dict-feedback-${entry.id}`}
              className={`mt-2.5 flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium ${
                dictFeedback.kind === 'success'
                  ? 'bg-emerald-600/12 text-emerald-800 dark:bg-emerald-400/15 dark:text-emerald-300'
                  : 'bg-rose-500/12 text-rose-700 dark:bg-rose-400/15 dark:text-rose-300'
              }`}
            >
              {dictFeedback.kind === 'success' ? (
                <Check className="h-3.5 w-3.5 shrink-0" />
              ) : (
                <AlertCircle className="h-3.5 w-3.5 shrink-0" />
              )}
              <span>{dictFeedback.message}</span>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
