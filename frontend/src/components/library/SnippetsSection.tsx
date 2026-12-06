import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Check,
  Copy,
  Edit3,
  Plus,
  Search,
  Trash2,
  X,
  Zap,
} from 'lucide-react';
import type {
  SnippetCreateRequest,
  SnippetItem,
  SnippetUpdateRequest,
} from '../../types/api';
import { copyTextToClipboard } from '../history/diffUtils';

type ScopeFilter = 'all' | 'personal' | 'shared';

export interface SnippetsSectionProps {
  items: SnippetItem[];
  onCreate: (payload: SnippetCreateRequest) => Promise<SnippetItem>;
  onUpdate: (id: number, payload: SnippetUpdateRequest) => Promise<SnippetItem>;
  onDelete: (id: number) => Promise<void>;
  onError: (message: string) => void;
}

export function SnippetsSection({
  items,
  onCreate,
  onUpdate,
  onDelete,
  onError,
}: SnippetsSectionProps) {
  const [scopeFilter, setScopeFilter] = useState<ScopeFilter>('all');
  const [searchQuery, setSearchQuery] = useState<string>('');

  // Form state (shared Create / Edit panel)
  const [isFormOpen, setIsFormOpen] = useState<boolean>(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [triggerDraft, setTriggerDraft] = useState<string>('');
  const [contentDraft, setContentDraft] = useState<string>('');
  const [scopeDraft, setScopeDraft] = useState<'personal' | 'shared'>('personal');
  const [formError, setFormError] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState<boolean>(false);

  // Card actions
  const [copiedId, setCopiedId] = useState<number | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<number | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);
  const copyTimerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
    };
  }, []);

  const counts = useMemo(() => {
    let personal = 0;
    let shared = 0;
    for (const item of items) {
      if (item.scope === 'shared') shared += 1;
      else personal += 1;
    }
    return { all: items.length, personal, shared };
  }, [items]);

  const filteredItems = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return items.filter((item) => {
      if (scopeFilter !== 'all' && item.scope !== scopeFilter) return false;
      if (!q) return true;
      return (
        item.trigger_phrase.toLowerCase().includes(q) ||
        item.content.toLowerCase().includes(q)
      );
    });
  }, [items, scopeFilter, searchQuery]);

  const openCreateForm = () => {
    setEditingId(null);
    setTriggerDraft('');
    setContentDraft('');
    setScopeDraft('personal');
    setFormError(null);
    setIsFormOpen(true);
  };

  const openEditForm = (item: SnippetItem) => {
    setEditingId(item.id);
    setTriggerDraft(item.trigger_phrase);
    setContentDraft(item.content);
    setScopeDraft(item.scope === 'shared' ? 'shared' : 'personal');
    setFormError(null);
    setIsFormOpen(true);
  };

  const closeForm = () => {
    setIsFormOpen(false);
    setEditingId(null);
    setFormError(null);
  };

  const handleSaveForm = async (e: React.FormEvent) => {
    e.preventDefault();
    const trigger = triggerDraft.trim();
    const content = contentDraft;
    if (!trigger) {
      setFormError('Trigger phrase is required.');
      return;
    }
    if (!content.trim()) {
      setFormError('Snippet expansion content cannot be blank.');
      return;
    }

    setIsSaving(true);
    setFormError(null);
    try {
      if (editingId !== null) {
        await onUpdate(editingId, {
          trigger_phrase: trigger,
          content,
          scope: scopeDraft,
        });
      } else {
        await onCreate({
          trigger_phrase: trigger,
          content,
          scope: scopeDraft,
        });
      }
      closeForm();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Unable to save voice snippet.');
    } finally {
      setIsSaving(false);
    }
  };

  const handleCopy = (item: SnippetItem) => {
    void copyTextToClipboard(item.content).then((ok) => {
      if (!ok) return;
      setCopiedId(item.id);
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
      copyTimerRef.current = window.setTimeout(() => setCopiedId(null), 1800);
    });
  };

  const handleConfirmDelete = async (id: number) => {
    setBusyId(id);
    try {
      await onDelete(id);
      setConfirmDeleteId(null);
      if (editingId === id) closeForm();
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Unable to delete snippet.');
    } finally {
      setBusyId(null);
    }
  };

  return (
    <section
      id="snippets"
      data-testid="snippets-section"
      className="space-y-5 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-5 shadow-xs sm:p-6"
    >
      {/* Header */}
      <div className="flex flex-col justify-between gap-4 border-b border-[var(--xo-border)] pb-4 sm:flex-row sm:items-center">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-teal-700 dark:text-teal-300">
              <Zap className="h-3.5 w-3.5" />
              <span>Voice Macros</span>
            </span>
            <span
              data-testid="snippets-latency-badge"
              className="rounded-full border border-teal-700/25 bg-[var(--xo-accent-soft)] px-2 py-0.5 font-mono text-[10px] font-semibold text-teal-800 dark:border-teal-400/25 dark:text-teal-300"
            >
              &lt;5ms local match
            </span>
          </div>
          <h2 className="font-serif text-2xl font-semibold tracking-tight text-[var(--xo-ink)]">
            Voice Snippets
          </h2>
          <p className="text-sm text-[var(--xo-ink-muted)]">
            Say a short trigger phrase like{' '}
            <span className="font-mono text-xs text-[var(--xo-ink)]">my sign off</span> or{' '}
            <span className="font-mono text-xs text-[var(--xo-ink)]">meeting follow up</span> to
            expand full templates instantly with zero cloud latency.
          </p>
        </div>

        <button
          type="button"
          onClick={() => (isFormOpen && editingId === null ? closeForm() : openCreateForm())}
          data-testid="snippet-add-btn"
          className="inline-flex shrink-0 items-center gap-2 rounded-xl bg-teal-700 px-4 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-teal-800 dark:bg-teal-500 dark:text-stone-950 dark:hover:bg-teal-400"
        >
          {isFormOpen && editingId === null ? (
            <X className="h-3.5 w-3.5" />
          ) : (
            <Plus className="h-3.5 w-3.5" />
          )}
          <span>{isFormOpen && editingId === null ? 'Close' : 'New Snippet'}</span>
        </button>
      </div>

      {/* Create / Edit Snippet Form */}
      {isFormOpen && (
        <form
          onSubmit={(e) => void handleSaveForm(e)}
          data-testid="snippet-form"
          className="space-y-3 rounded-2xl border border-teal-700/30 bg-[var(--xo-surface-subtle)] p-4 sm:p-5 dark:border-teal-400/30"
        >
          <div className="flex items-center justify-between gap-2">
            <h3 className="font-serif text-lg font-semibold text-[var(--xo-ink)]">
              {editingId !== null ? 'Edit Voice Snippet' : 'Create Voice Snippet'}
            </h3>
            <button
              type="button"
              onClick={closeForm}
              aria-label="Close snippet form"
              className="rounded-lg p-1 text-[var(--xo-ink-muted)] hover:bg-[var(--xo-surface)] hover:text-[var(--xo-ink)]"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          {formError && (
            <div
              role="alert"
              className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-700 dark:text-rose-300"
            >
              {formError}
            </div>
          )}

          <div className="grid gap-3 md:grid-cols-12">
            <label className="space-y-1 text-xs md:col-span-8">
              <span className="font-medium text-[var(--xo-ink)]">Spoken Trigger Phrase</span>
              <input
                type="text"
                dir="auto"
                value={triggerDraft}
                onChange={(e) => setTriggerDraft(e.target.value)}
                placeholder="e.g. my sign off"
                data-testid="snippet-form-trigger"
                className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-sm text-[var(--xo-ink)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
              />
            </label>

            <label className="space-y-1 text-xs md:col-span-4">
              <span className="font-medium text-[var(--xo-ink)]">Scope</span>
              <select
                value={scopeDraft}
                onChange={(e) =>
                  setScopeDraft(e.target.value === 'shared' ? 'shared' : 'personal')
                }
                data-testid="snippet-form-scope"
                className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-sm text-[var(--xo-ink)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
              >
                <option value="personal">Personal</option>
                <option value="shared">Shared</option>
              </select>
            </label>
          </div>

          <label className="block space-y-1 text-xs">
            <span className="font-medium text-[var(--xo-ink)]">Expanded Content</span>
            <textarea
              dir="auto"
              rows={4}
              value={contentDraft}
              onChange={(e) => setContentDraft(e.target.value)}
              placeholder="Full text or multi-line template inserted when you speak the trigger phrase…"
              data-testid="snippet-form-content"
              className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-sm text-[var(--xo-ink)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
            />
          </label>

          <div className="flex items-center justify-end gap-2">
            <button
              type="button"
              onClick={closeForm}
              className="rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3.5 py-2 text-xs font-medium text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isSaving}
              data-testid="snippet-form-submit"
              className="rounded-xl bg-teal-700 px-4 py-2 text-xs font-semibold text-white transition hover:bg-teal-800 disabled:opacity-50 dark:bg-teal-500 dark:text-stone-950 dark:hover:bg-teal-400"
            >
              {isSaving ? 'Saving…' : editingId !== null ? 'Save Snippet' : 'Create Snippet'}
            </button>
          </div>
        </form>
      )}

      {/* Filter Pills + Search */}
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Snippet scope filters">
          {(
            [
              { id: 'all', label: `All (${counts.all})` },
              { id: 'personal', label: `Personal (${counts.personal})` },
              { id: 'shared', label: `Shared (${counts.shared})` },
            ] as const
          ).map((pill) => {
            const active = scopeFilter === pill.id;
            return (
              <button
                key={pill.id}
                type="button"
                onClick={() => setScopeFilter(pill.id)}
                data-testid={`snippet-filter-${pill.id}`}
                className={`rounded-full border px-3 py-1 text-xs font-medium transition ${
                  active
                    ? 'border-teal-700/35 bg-[var(--xo-accent-soft)] text-teal-800 dark:border-teal-400/35 dark:text-teal-300'
                    : 'border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]'
                }`}
              >
                {pill.label}
              </button>
            );
          })}
        </div>

        <div className="relative w-full sm:w-64">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--xo-ink-muted)]" />
          <input
            type="search"
            dir="auto"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search trigger or expansion…"
            data-testid="snippet-search-input"
            aria-label="Search voice snippets"
            className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] py-1.5 pl-8 pr-7 text-xs text-[var(--xo-ink)] placeholder:text-[var(--xo-ink-muted)] focus:border-teal-700 focus:bg-[var(--xo-surface)] focus:outline-none dark:focus:border-teal-400"
          />
          {searchQuery && (
            <button
              type="button"
              onClick={() => setSearchQuery('')}
              aria-label="Clear snippets search"
              className="absolute right-2 top-1/2 -translate-y-1/2 text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]"
            >
              <X className="h-3 w-3" />
            </button>
          )}
        </div>
      </div>

      {/* Snippets Cards Grid */}
      {filteredItems.length === 0 ? (
        <div
          data-testid="snippets-empty-state"
          className="rounded-2xl border border-dashed border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-5 py-10 text-center"
        >
          <p className="font-serif text-base font-medium text-[var(--xo-ink)]">
            {items.length === 0
              ? 'No voice snippets yet'
              : 'No snippets match your current filter'}
          </p>
          <p className="mt-1 text-xs text-[var(--xo-ink-muted)]">
            Create reusable templates triggered by voice phrases such as sign-offs, prompts, or
            follow-up replies.
          </p>
        </div>
      ) : (
        <div className="grid gap-3 md:grid-cols-2" data-testid="snippets-list">
          {filteredItems.map((item) => {
            const isCopied = copiedId === item.id;
            const isConfirmingDelete = confirmDeleteId === item.id;
            const isBusy = busyId === item.id;

            return (
              <article
                key={item.id}
                data-testid={`snippet-card-${item.id}`}
                className="flex flex-col justify-between gap-3 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] p-4"
              >
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span
                      dir="auto"
                      className="inline-flex items-center gap-1.5 rounded-lg border border-teal-700/25 bg-[var(--xo-accent-soft)] px-2.5 py-1 font-mono text-xs font-semibold text-teal-900 dark:border-teal-400/25 dark:text-teal-200"
                    >
                      “{item.trigger_phrase}”
                    </span>

                    <span className="rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-0.5 text-[11px] font-medium capitalize text-[var(--xo-ink-muted)]">
                      {item.scope}
                    </span>
                  </div>

                  <pre
                    dir="auto"
                    className="max-h-32 overflow-y-auto whitespace-pre-wrap rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 font-sans text-xs leading-relaxed text-[var(--xo-ink)]"
                  >
                    {item.content}
                  </pre>
                </div>

                <div className="flex flex-wrap items-center justify-end gap-1.5 border-t border-[var(--xo-border)] pt-2.5">
                  <button
                    type="button"
                    onClick={() => handleCopy(item)}
                    data-testid={`snippet-copy-btn-${item.id}`}
                    className="inline-flex items-center gap-1 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-1.5 text-xs font-medium text-[var(--xo-ink)] transition hover:border-teal-700/40"
                  >
                    {isCopied ? (
                      <>
                        <Check className="h-3.5 w-3.5 text-teal-700 dark:text-teal-300" />
                        <span>Copied</span>
                      </>
                    ) : (
                      <>
                        <Copy className="h-3.5 w-3.5" />
                        <span>Copy</span>
                      </>
                    )}
                  </button>

                  <button
                    type="button"
                    onClick={() => openEditForm(item)}
                    data-testid={`snippet-edit-btn-${item.id}`}
                    className="inline-flex items-center gap-1 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-1.5 text-xs font-medium text-[var(--xo-ink)] hover:border-teal-700/40"
                  >
                    <Edit3 className="h-3.5 w-3.5" />
                    <span>Edit</span>
                  </button>

                  {isConfirmingDelete ? (
                    <div className="inline-flex items-center gap-1">
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => void handleConfirmDelete(item.id)}
                        data-testid={`snippet-confirm-delete-${item.id}`}
                        className="rounded-xl bg-rose-600 px-2.5 py-1.5 text-xs font-semibold text-white hover:bg-rose-700"
                      >
                        Confirm
                      </button>
                      <button
                        type="button"
                        onClick={() => setConfirmDeleteId(null)}
                        className="rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-1.5 text-xs text-[var(--xo-ink-muted)]"
                      >
                        Cancel
                      </button>
                    </div>
                  ) : (
                    <button
                      type="button"
                      onClick={() => setConfirmDeleteId(item.id)}
                      data-testid={`snippet-delete-btn-${item.id}`}
                      className="inline-flex items-center gap-1 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-1.5 text-xs font-medium text-[var(--xo-ink-muted)] hover:border-rose-500/40 hover:text-rose-600 dark:hover:text-rose-400"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                      <span>Delete</span>
                    </button>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
