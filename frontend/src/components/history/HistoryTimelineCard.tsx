import { memo, useEffect, useRef, useState } from 'react';
import {
  Briefcase,
  Check,
  ChevronDown,
  ChevronUp,
  ClipboardPaste,
  Copy,
  FileDiff,
  FileText,
  Layers,
  Loader2,
  Lock,
  Mail,
  MessageCircle,
  Monitor,
  Smartphone,
  Terminal,
  Trash2,
  Wand2,
  type LucideIcon,
} from 'lucide-react';
import type { DictionaryItem, HistoryEntry, TransformItem } from '../../types/api';
import { TranscriptDiffInspector } from './TranscriptDiffInspector';
import {
  buildInsightsTableRows,
  computeEntryWpm,
  formatEntryTime,
  hasUrduScript,
} from './diffUtils';

const CATEGORY_ICON_MAP: Record<string, LucideIcon> = {
  'AI Prompts': Terminal,
  'Coding / AI Prompts': Terminal,
  Documents: FileText,
  'Personal Messages': MessageCircle,
  'Personal messages': MessageCircle,
  'Work Messages': Briefcase,
  'Work messages': Briefcase,
  Email: Mail,
  Other: Layers,
};

export interface HistoryTimelineCardProps {
  entry: HistoryEntry;
  isExpanded: boolean;
  isCopied: boolean;
  repasteStatus: string | null;
  isRepasting: boolean;
  isRetransforming: boolean;
  isDeleting: boolean;
  dictionaryItems: DictionaryItem[];
  transforms: TransformItem[];
  onToggleExpand: (id: number) => void;
  onCopy: (entry: HistoryEntry) => void;
  onRepaste: (id: number) => void;
  onRetransform: (id: number, transformName: string) => Promise<void>;
  onDelete: (id: number) => Promise<void>;
  onDictionaryAdded: (item: DictionaryItem) => void;
}

export const HistoryTimelineCard = memo(function HistoryTimelineCard({
  entry,
  isExpanded,
  isCopied,
  repasteStatus,
  isRepasting,
  isRetransforming,
  isDeleting,
  dictionaryItems,
  transforms,
  onToggleExpand,
  onCopy,
  onRepaste,
  onRetransform,
  onDelete,
  onDictionaryAdded,
}: HistoryTimelineCardProps) {
  const [confirmDelete, setConfirmDelete] = useState<boolean>(false);
  const [showTransformMenu, setShowTransformMenu] = useState<boolean>(false);
  const menuRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!confirmDelete) return;
    const timer = window.setTimeout(() => setConfirmDelete(false), 3500);
    return () => window.clearTimeout(timer);
  }, [confirmDelete]);

  useEffect(() => {
    if (!showTransformMenu) return;
    const handleClickOutside = (event: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(event.target as Node)) {
        setShowTransformMenu(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, [showTransformMenu]);

  const CategoryIcon = CATEGORY_ICON_MAP[entry.category] ?? Layers;
  const isMobile = ['mobile', 'phone', 'pwa'].includes((entry.source_device || '').toLowerCase());
  const isPrivateOrLocal =
    entry.app_name === 'Private' || (entry.engine || '').toLowerCase() === 'local';
  const totalFixes = (entry.fixes_count || 0) + (entry.dict_fixes_count || 0);
  const wpm = computeEntryWpm(entry.word_count, entry.duration_ms);
  const isUrdu =
    hasUrduScript(entry.cleaned_text) ||
    hasUrduScript(entry.raw_text) ||
    (entry.language || '').toLowerCase().startsWith('ur');

  const enabledTransforms = transforms.filter((t) => t.enabled);
  const quickTransformNames =
    enabledTransforms.length > 0
      ? enabledTransforms.map((t) => t.name)
      : ['Polish', 'Prompt Engineer'];

  const showModeName =
    Boolean(entry.mode_name) &&
    entry.mode_name.trim().toLowerCase() !== (entry.category || '').trim().toLowerCase();

  return (
    <article
      data-testid={`history-card-${entry.id}`}
      className={`group rounded-2xl border bg-[var(--xo-surface)] p-4 transition sm:p-5 ${
        isExpanded
          ? 'border-teal-700/45 shadow-sm dark:border-teal-400/40'
          : 'border-[var(--xo-border)] hover:border-teal-700/30 dark:hover:border-teal-400/30'
      }`}
    >
      {/* Top Row: Compact Context + Ghost Actions */}
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <div className="flex min-w-0 flex-wrap items-center gap-x-2.5 gap-y-1 text-xs">
          <span className="font-mono text-[11px] font-medium text-[var(--xo-ink-muted)]">
            {formatEntryTime(entry.created_at)}
          </span>

          {entry.app_name && (
            <span
              title={entry.window_title || entry.app_name}
              className="inline-flex items-center gap-1.5 font-medium text-[var(--xo-ink)]"
            >
              {isMobile ? (
                <Smartphone className="h-3.5 w-3.5 text-teal-700 dark:text-teal-300" />
              ) : (
                <Monitor className="h-3.5 w-3.5 text-[var(--xo-ink-muted)]" />
              )}
              <span>{entry.app_name}</span>
            </span>
          )}

          <span className="inline-flex items-center gap-1 rounded-md bg-[var(--xo-accent-soft)] px-2 py-0.5 text-[11px] font-medium text-teal-800 dark:text-teal-300">
            <CategoryIcon className="h-3 w-3" />
            <span>{entry.category || 'Other'}</span>
          </span>

          {showModeName && (
            <span className="text-[11px] text-[var(--xo-ink-muted)]">{entry.mode_name}</span>
          )}

          {entry.transform_used && (
            <span className="inline-flex items-center gap-1 rounded-md bg-amber-500/10 px-2 py-0.5 text-[11px] font-medium text-amber-800 dark:text-amber-300">
              <Wand2 className="h-3 w-3" />
              <span>{entry.transform_used}</span>
            </span>
          )}
        </div>

        {/* Action Buttons (Ghost style, single row) */}
        <div className="flex shrink-0 flex-wrap items-center gap-1">
          <button
            type="button"
            onClick={() => onCopy(entry)}
            data-testid={`history-copy-${entry.id}`}
            aria-label="Copy transcript"
            className={`inline-flex cursor-pointer items-center gap-1 rounded-lg px-2 py-1 text-xs font-medium transition ${
              isCopied
                ? 'bg-emerald-600/12 text-emerald-800 dark:text-emerald-300'
                : 'text-[var(--xo-ink-muted)] hover:bg-[var(--xo-surface-subtle)] hover:text-[var(--xo-ink)]'
            }`}
          >
            {isCopied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
            <span>{isCopied ? 'Copied' : 'Copy'}</span>
          </button>

          <button
            type="button"
            disabled={isRepasting}
            onClick={() => onRepaste(entry.id)}
            data-testid={`history-repaste-${entry.id}`}
            title="Send transcript to desktop cursor or clipboard"
            className={`inline-flex cursor-pointer items-center gap-1 rounded-lg px-2 py-1 text-xs font-medium transition disabled:opacity-50 ${
              repasteStatus
                ? 'bg-[var(--xo-accent-soft)] text-teal-800 dark:text-teal-300'
                : 'text-[var(--xo-ink-muted)] hover:bg-[var(--xo-surface-subtle)] hover:text-[var(--xo-ink)]'
            }`}
          >
            {isRepasting ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <ClipboardPaste className="h-3.5 w-3.5" />
            )}
            <span>{repasteStatus || 'Re-paste'}</span>
          </button>

          {/* Quick Re-transform Dropdown */}
          <div className="relative" ref={menuRef}>
            <button
              type="button"
              disabled={isRetransforming}
              onClick={() => setShowTransformMenu((prev) => !prev)}
              data-testid={`history-retransform-menu-${entry.id}`}
              className="inline-flex cursor-pointer items-center gap-1 rounded-lg px-2 py-1 text-xs font-medium text-[var(--xo-ink-muted)] transition hover:bg-[var(--xo-surface-subtle)] hover:text-[var(--xo-ink)] disabled:opacity-50"
            >
              {isRetransforming ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Wand2 className="h-3.5 w-3.5" />
              )}
              <span>Transform</span>
              <ChevronDown className="h-3 w-3 opacity-70" />
            </button>

            {showTransformMenu && (
              <div
                role="menu"
                className="absolute right-0 z-20 mt-1.5 w-52 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-1.5 shadow-lg"
              >
                {quickTransformNames.map((name) => (
                  <button
                    key={name}
                    type="button"
                    role="menuitem"
                    onClick={() => {
                      setShowTransformMenu(false);
                      void onRetransform(entry.id, name);
                    }}
                    className="flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-xs font-medium text-[var(--xo-ink)] transition hover:bg-[var(--xo-surface-subtle)]"
                  >
                    <span>{name}</span>
                    {entry.transform_used.toLowerCase() === name.toLowerCase() && (
                      <Check className="h-3.5 w-3.5 text-teal-700 dark:text-teal-300" />
                    )}
                  </button>
                ))}
                <div className="my-1 border-t border-[var(--xo-border)]" />
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setShowTransformMenu(false);
                    void onRetransform(entry.id, '');
                  }}
                  className="flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-xs text-[var(--xo-ink-muted)] transition hover:bg-[var(--xo-surface-subtle)] hover:text-[var(--xo-ink)]"
                >
                  <span>Standard Cleanup</span>
                  {!entry.transform_used && (
                    <Check className="h-3.5 w-3.5 text-teal-700 dark:text-teal-300" />
                  )}
                </button>
              </div>
            )}
          </div>

          <button
            type="button"
            onClick={() => onToggleExpand(entry.id)}
            data-testid={`history-inspect-${entry.id}`}
            aria-expanded={isExpanded}
            className={`inline-flex cursor-pointer items-center gap-1 rounded-lg px-2 py-1 text-xs font-medium transition ${
              isExpanded
                ? 'bg-[var(--xo-accent-soft)] text-teal-800 dark:text-teal-300'
                : 'text-[var(--xo-ink-muted)] hover:bg-[var(--xo-surface-subtle)] hover:text-[var(--xo-ink)]'
            }`}
          >
            <FileDiff className="h-3.5 w-3.5" />
            <span>
              {isExpanded
                ? 'Hide Insights'
                : totalFixes > 0
                  ? `Insights · ${totalFixes}`
                  : 'Insights'}
            </span>
            {isExpanded ? (
              <ChevronUp className="h-3 w-3" />
            ) : (
              <ChevronDown className="h-3 w-3" />
            )}
          </button>

          {confirmDelete ? (
            <div className="inline-flex items-center gap-1">
              <button
                type="button"
                disabled={isDeleting}
                onClick={() => void onDelete(entry.id)}
                data-testid={`history-delete-confirm-${entry.id}`}
                className="inline-flex cursor-pointer items-center gap-1 rounded-lg bg-rose-600 px-2 py-1 text-xs font-medium text-white transition hover:bg-rose-700 disabled:opacity-50"
              >
                {isDeleting ? (
                  <Loader2 className="h-3 w-3 animate-spin" />
                ) : (
                  <Trash2 className="h-3 w-3" />
                )}
                <span>Confirm</span>
              </button>
              <button
                type="button"
                onClick={() => setConfirmDelete(false)}
                className="cursor-pointer rounded-lg px-2 py-1 text-xs text-[var(--xo-ink-muted)] hover:bg-[var(--xo-surface-subtle)] hover:text-[var(--xo-ink)]"
              >
                Cancel
              </button>
            </div>
          ) : (
            <button
              type="button"
              onClick={() => setConfirmDelete(true)}
              data-testid={`history-delete-${entry.id}`}
              aria-label="Delete transcript"
              title="Delete transcript"
              className="inline-flex cursor-pointer items-center justify-center rounded-lg p-1.5 text-[var(--xo-ink-muted)] opacity-100 transition hover:bg-rose-500/10 hover:text-rose-600 sm:opacity-0 sm:group-hover:opacity-100 sm:focus-visible:opacity-100 dark:hover:text-rose-400"
            >
              <Trash2 className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      </div>

      {/* Main Cleaned Transcript Body */}
      <div className="mt-3">
        <p
          dir={isUrdu ? 'auto' : 'ltr'}
          className={`max-w-[65ch] whitespace-pre-wrap text-[15px] leading-[1.6] text-[var(--xo-ink)] ${
            isUrdu ? 'leading-loose' : ''
          }`}
        >
          {entry.cleaned_text || entry.raw_text}
        </p>

        {!isExpanded &&
          entry.raw_text.trim() &&
          entry.cleaned_text.trim() &&
          entry.raw_text.trim() !== entry.cleaned_text.trim() && (
            <div className="mt-2.5 overflow-hidden rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)]/65">
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left text-xs">
                  <thead>
                    <tr className="border-b border-[var(--xo-border)] bg-[var(--xo-surface)]/90 text-[10px] font-semibold uppercase tracking-wider text-[var(--xo-ink-muted)]">
                      <th className="w-[32%] px-3 py-2">Your Statement (Before)</th>
                      <th className="w-[32%] px-3 py-2">Recommendation (After)</th>
                      <th className="w-[36%] px-3 py-2">Rationale (Why)</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--xo-border)]/70">
                    {buildInsightsTableRows(
                      entry.raw_text,
                      entry.cleaned_text,
                      dictionaryItems,
                    ).map((row, idx) => (
                      <tr key={idx} className="align-top">
                        <td
                          dir={isUrdu ? 'auto' : 'ltr'}
                          className="px-3 py-2 leading-relaxed text-[var(--xo-ink-muted)]"
                        >
                          {row.statement}
                        </td>
                        <td
                          dir={isUrdu ? 'auto' : 'ltr'}
                          className="px-3 py-2 font-medium leading-relaxed text-teal-800 dark:text-teal-300"
                        >
                          {row.recommendation}
                        </td>
                        <td className="px-3 py-2 leading-relaxed text-[var(--xo-ink)]">
                          {row.rationale}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

        {/* Secondary Metadata Footer */}
        <div className="mt-2.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-[var(--xo-ink-muted)]">
          <span>
            {entry.word_count} {entry.word_count === 1 ? 'word' : 'words'}
          </span>
          {wpm !== null && <span>{wpm} WPM</span>}
          {entry.duration_ms > 0 && <span>{(entry.duration_ms / 1000).toFixed(1)}s audio</span>}
          {entry.latency_ms > 0 && <span>{entry.latency_ms}ms latency</span>}
          <span
            className={`inline-flex items-center gap-1 ${
              isPrivateOrLocal ? 'text-emerald-700 dark:text-emerald-300' : ''
            }`}
          >
            {isPrivateOrLocal && <Lock className="h-2.5 w-2.5" />}
            <span>
              {entry.app_name === 'Private'
                ? 'Local Private'
                : entry.engine || 'local'}
            </span>
          </span>
          {entry.language && <span className="font-mono text-[10px]">{entry.language}</span>}
          {entry.intent && entry.intent !== 'dictate' && (
            <span className="capitalize">intent: {entry.intent.replace('_', ' ')}</span>
          )}
          {entry.window_title && entry.app_name !== 'Private' && (
            <span className="max-w-xs truncate" title={entry.window_title}>
              {entry.window_title}
            </span>
          )}
        </div>
      </div>

      {/* Expandable Raw vs. Cleaned Diff Inspector */}
      {isExpanded && (
        <TranscriptDiffInspector
          entry={entry}
          dictionaryItems={dictionaryItems}
          transforms={transforms}
          isRetransforming={isRetransforming}
          onRetransform={onRetransform}
          onDictionaryAdded={onDictionaryAdded}
        />
      )}
    </article>
  );
});
