import { useMemo, useState } from 'react';
import {
  ArrowRight,
  BookOpen,
  Check,
  Edit3,
  Plus,
  Search,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react';
import type {
  DictionaryCreateRequest,
  DictionaryItem,
  DictionaryUpdateRequest,
} from '../../types/api';

type ScopeFilter = 'all' | 'personal' | 'shared';

export interface DictionarySectionProps {
  items: DictionaryItem[];
  onCreate: (payload: DictionaryCreateRequest) => Promise<DictionaryItem>;
  onUpdate: (id: number, payload: DictionaryUpdateRequest) => Promise<DictionaryItem>;
  onDelete: (id: number) => Promise<void>;
  onError: (message: string) => void;
}

export function DictionarySection({
  items,
  onCreate,
  onUpdate,
  onDelete,
  onError,
}: DictionarySectionProps) {
  const [scopeFilter, setScopeFilter] = useState<ScopeFilter>('all');
  const [autoLearnedOnly, setAutoLearnedOnly] = useState<boolean>(false);
  const [searchQuery, setSearchQuery] = useState<string>('');

  // Add form state
  const [isAddOpen, setIsAddOpen] = useState<boolean>(false);
  const [newAlias, setNewAlias] = useState<string>('');
  const [newCanonical, setNewCanonical] = useState<string>('');
  const [newScope, setNewScope] = useState<'personal' | 'shared'>('personal');
  const [formError, setFormError] = useState<string | null>(null);
  const [isCreating, setIsCreating] = useState<boolean>(false);

  // Inline edit state
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editAlias, setEditAlias] = useState<string>('');
  const [editCanonical, setEditCanonical] = useState<string>('');
  const [editScope, setEditScope] = useState<'personal' | 'shared'>('personal');
  const [isSavingEdit, setIsSavingEdit] = useState<boolean>(false);

  // Delete state
  const [confirmDeleteId, setConfirmDeleteId] = useState<number | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);

  const counts = useMemo(() => {
    let personal = 0;
    let shared = 0;
    let autoLearned = 0;
    for (const item of items) {
      if (item.scope === 'shared') shared += 1;
      else personal += 1;
      if (item.auto_learned) autoLearned += 1;
    }
    return { all: items.length, personal, shared, autoLearned };
  }, [items]);

  const filteredItems = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return items.filter((item) => {
      if (scopeFilter !== 'all' && item.scope !== scopeFilter) return false;
      if (autoLearnedOnly && !item.auto_learned) return false;
      if (!q) return true;
      return (
        item.spoken_alias.toLowerCase().includes(q) ||
        item.canonical.toLowerCase().includes(q)
      );
    });
  }, [items, scopeFilter, autoLearnedOnly, searchQuery]);

  const handleCreateSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const canonical = newCanonical.trim();
    const spokenAlias = newAlias.trim() || canonical;
    if (!canonical && !spokenAlias) {
      setFormError('Enter a canonical term (and optional spoken alias).');
      return;
    }

    setIsCreating(true);
    setFormError(null);
    try {
      await onCreate({
        spoken_alias: spokenAlias,
        canonical: canonical || spokenAlias,
        scope: newScope,
        auto_learned: false,
      });
      setNewAlias('');
      setNewCanonical('');
      setNewScope('personal');
      setIsAddOpen(false);
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Unable to add dictionary term.');
    } finally {
      setIsCreating(false);
    }
  };

  const startEdit = (item: DictionaryItem) => {
    setEditingId(item.id);
    setEditAlias(item.spoken_alias);
    setEditCanonical(item.canonical);
    setEditScope(item.scope === 'shared' ? 'shared' : 'personal');
    setConfirmDeleteId(null);
  };

  const cancelEdit = () => {
    setEditingId(null);
    setEditAlias('');
    setEditCanonical('');
  };

  const handleSaveEdit = async (id: number) => {
    const cleanAlias = editAlias.trim();
    const cleanCanonical = editCanonical.trim();
    if (!cleanAlias || !cleanCanonical) {
      onError('Both spoken alias and canonical term are required.');
      return;
    }

    setIsSavingEdit(true);
    try {
      await onUpdate(id, {
        spoken_alias: cleanAlias,
        canonical: cleanCanonical,
        scope: editScope,
      });
      setEditingId(null);
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Unable to update dictionary term.');
    } finally {
      setIsSavingEdit(false);
    }
  };

  const handleConfirmDelete = async (id: number) => {
    setBusyId(id);
    try {
      await onDelete(id);
      setConfirmDeleteId(null);
      if (editingId === id) cancelEdit();
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Unable to delete dictionary term.');
    } finally {
      setBusyId(null);
    }
  };

  return (
    <section
      id="dictionary"
      data-testid="dictionary-section"
      className="space-y-5 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-5 shadow-xs sm:p-6"
    >
      {/* Header */}
      <div className="flex flex-col justify-between gap-4 border-b border-[var(--xo-border)] pb-4 sm:flex-row sm:items-center">
        <div className="space-y-1">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-teal-700 dark:text-teal-300">
            <BookOpen className="h-3.5 w-3.5" />
            <span>Whisper Initial Prompt &amp; Phonetic Replacements</span>
          </div>
          <h2 className="font-serif text-2xl font-semibold tracking-tight text-[var(--xo-ink)]">
            Custom Dictionary
          </h2>
          <p className="text-sm text-[var(--xo-ink-muted)]">
            Teach XoProse names, British English spellings, Urdu (<span dir="rtl">اردو</span>)
            vocabulary, and spoken aliases so transcripts land accurately on the first pass.
          </p>
        </div>

        <button
          type="button"
          onClick={() => {
            setIsAddOpen((prev) => !prev);
            setFormError(null);
          }}
          data-testid="dict-add-toggle-btn"
          className="inline-flex shrink-0 items-center gap-2 rounded-xl bg-teal-700 px-4 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-teal-800 dark:bg-teal-500 dark:text-stone-950 dark:hover:bg-teal-400"
        >
          {isAddOpen ? <X className="h-3.5 w-3.5" /> : <Plus className="h-3.5 w-3.5" />}
          <span>{isAddOpen ? 'Close' : 'Add Term'}</span>
        </button>
      </div>

      {/* Add Term Form */}
      {isAddOpen && (
        <form
          onSubmit={(e) => void handleCreateSubmit(e)}
          data-testid="dict-add-form"
          className="space-y-3 rounded-2xl border border-teal-700/30 bg-[var(--xo-surface-subtle)] p-4 dark:border-teal-400/30"
        >
          {formError && (
            <div
              role="alert"
              className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-700 dark:text-rose-300"
            >
              {formError}
            </div>
          )}

          <div className="grid gap-3 md:grid-cols-12">
            <label className="space-y-1 text-xs md:col-span-4">
              <span className="font-medium text-[var(--xo-ink)]">
                Spoken Alias <span className="text-[var(--xo-ink-muted)]">(optional)</span>
              </span>
              <input
                type="text"
                dir="auto"
                value={newAlias}
                onChange={(e) => setNewAlias(e.target.value)}
                placeholder="e.g. xo flow (or defaults to canonical)"
                data-testid="dict-new-alias"
                className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-sm text-[var(--xo-ink)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
              />
            </label>

            <label className="space-y-1 text-xs md:col-span-5">
              <span className="font-medium text-[var(--xo-ink)]">Canonical Output</span>
              <input
                type="text"
                dir="auto"
                value={newCanonical}
                onChange={(e) => setNewCanonical(e.target.value)}
                placeholder="e.g. XoProse or السلام علیکم"
                data-testid="dict-new-canonical"
                className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-sm text-[var(--xo-ink)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
              />
            </label>

            <label className="space-y-1 text-xs md:col-span-3">
              <span className="font-medium text-[var(--xo-ink)]">Scope</span>
              <select
                value={newScope}
                onChange={(e) =>
                  setNewScope(e.target.value === 'shared' ? 'shared' : 'personal')
                }
                data-testid="dict-new-scope"
                className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-sm text-[var(--xo-ink)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
              >
                <option value="personal">Personal</option>
                <option value="shared">Shared</option>
              </select>
            </label>
          </div>

          <div className="flex items-center justify-end gap-2">
            <button
              type="button"
              onClick={() => setIsAddOpen(false)}
              className="rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-1.5 text-xs font-medium text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isCreating}
              data-testid="dict-add-submit"
              className="rounded-xl bg-teal-700 px-4 py-1.5 text-xs font-semibold text-white transition hover:bg-teal-800 disabled:opacity-50 dark:bg-teal-500 dark:text-stone-950 dark:hover:bg-teal-400"
            >
              {isCreating ? 'Saving…' : 'Save Term'}
            </button>
          </div>
        </form>
      )}

      {/* Filter Pills + Search */}
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Dictionary filters">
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
                data-testid={`dict-filter-${pill.id}`}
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

          <button
            type="button"
            onClick={() => setAutoLearnedOnly((prev) => !prev)}
            data-testid="dict-filter-auto-learned"
            aria-pressed={autoLearnedOnly}
            className={`inline-flex items-center gap-1 rounded-full border px-3 py-1 text-xs font-medium transition ${
              autoLearnedOnly
                ? 'border-amber-600/40 bg-amber-500/15 text-amber-800 dark:border-amber-400/40 dark:text-amber-300'
                : 'border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]'
            }`}
          >
            <span>✨ Auto-learned ({counts.autoLearned})</span>
          </button>
        </div>

        <div className="relative w-full sm:w-64">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--xo-ink-muted)]" />
          <input
            type="search"
            dir="auto"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search alias or term…"
            data-testid="dict-search-input"
            aria-label="Search custom dictionary"
            className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] py-1.5 pl-8 pr-7 text-xs text-[var(--xo-ink)] placeholder:text-[var(--xo-ink-muted)] focus:border-teal-700 focus:bg-[var(--xo-surface)] focus:outline-none dark:focus:border-teal-400"
          />
          {searchQuery && (
            <button
              type="button"
              onClick={() => setSearchQuery('')}
              aria-label="Clear dictionary search"
              className="absolute right-2 top-1/2 -translate-y-1/2 text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]"
            >
              <X className="h-3 w-3" />
            </button>
          )}
        </div>
      </div>

      {/* Entries List */}
      {filteredItems.length === 0 ? (
        <div
          data-testid="dict-empty-state"
          className="rounded-2xl border border-dashed border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-5 py-10 text-center"
        >
          <p className="font-serif text-base font-medium text-[var(--xo-ink)]">
            {items.length === 0
              ? 'No custom dictionary terms yet'
              : 'No dictionary entries match your current filter'}
          </p>
          <p className="mt-1 text-xs text-[var(--xo-ink-muted)]">
            {items.length === 0
              ? 'Add names, acronyms, or Urdu phrases above, or import them from Wispr Flow below.'
              : 'Try switching scope pills or clearing your search query.'}
          </p>
        </div>
      ) : (
        <div className="grid gap-2.5 sm:grid-cols-2" data-testid="dict-list">
          {filteredItems.map((item) => {
            const isEditing = editingId === item.id;
            const isConfirmingDelete = confirmDeleteId === item.id;
            const isBusy = busyId === item.id;

            if (isEditing) {
              return (
                <div
                  key={item.id}
                  data-testid={`dict-edit-row-${item.id}`}
                  className="space-y-2.5 rounded-2xl border border-teal-700/35 bg-[var(--xo-surface-subtle)] p-3.5 dark:border-teal-400/35"
                >
                  <div className="grid gap-2 sm:grid-cols-2">
                    <input
                      type="text"
                      dir="auto"
                      value={editAlias}
                      onChange={(e) => setEditAlias(e.target.value)}
                      placeholder="Spoken alias"
                      aria-label="Edit spoken alias"
                      data-testid={`dict-edit-alias-${item.id}`}
                      className="rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-1.5 text-xs text-[var(--xo-ink)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
                    />
                    <input
                      type="text"
                      dir="auto"
                      value={editCanonical}
                      onChange={(e) => setEditCanonical(e.target.value)}
                      placeholder="Canonical term"
                      aria-label="Edit canonical term"
                      data-testid={`dict-edit-canonical-${item.id}`}
                      className="rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-1.5 text-xs text-[var(--xo-ink)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
                    />
                  </div>
                  <div className="flex items-center justify-between gap-2">
                    <select
                      value={editScope}
                      onChange={(e) =>
                        setEditScope(e.target.value === 'shared' ? 'shared' : 'personal')
                      }
                      aria-label="Edit dictionary scope"
                      className="rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-1 text-xs text-[var(--xo-ink)]"
                    >
                      <option value="personal">Personal</option>
                      <option value="shared">Shared</option>
                    </select>
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={cancelEdit}
                        className="rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-1 text-xs text-[var(--xo-ink-muted)]"
                      >
                        Cancel
                      </button>
                      <button
                        type="button"
                        disabled={isSavingEdit}
                        onClick={() => void handleSaveEdit(item.id)}
                        data-testid={`dict-save-edit-${item.id}`}
                        className="inline-flex items-center gap-1 rounded-xl bg-teal-700 px-3 py-1 text-xs font-semibold text-white hover:bg-teal-800 disabled:opacity-50 dark:bg-teal-500 dark:text-stone-950"
                      >
                        <Check className="h-3 w-3" />
                        <span>Save</span>
                      </button>
                    </div>
                  </div>
                </div>
              );
            }

            return (
              <div
                key={item.id}
                data-testid={`dict-item-${item.id}`}
                className="flex items-center justify-between gap-3 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-3.5 py-2.5"
              >
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-1.5 text-sm">
                    <span
                      dir="auto"
                      className="truncate font-mono text-xs text-[var(--xo-ink-muted)]"
                    >
                      {item.spoken_alias}
                    </span>
                    <ArrowRight className="h-3 w-3 shrink-0 text-[var(--xo-ink-muted)]" />
                    <span
                      dir="auto"
                      className="truncate font-semibold text-[var(--xo-ink)]"
                    >
                      {item.canonical}
                    </span>
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2 py-0.5 text-[10px] font-medium capitalize text-[var(--xo-ink-muted)]">
                      {item.scope}
                    </span>
                    {item.auto_learned && (
                      <span
                        data-testid={`dict-auto-badge-${item.id}`}
                        className="inline-flex items-center gap-1 rounded-full border border-amber-600/30 bg-amber-500/10 px-2 py-0.5 text-[10px] font-medium text-amber-800 dark:border-amber-400/30 dark:text-amber-300"
                      >
                        <Sparkles className="h-2.5 w-2.5" />
                        <span>✨ Auto-learned</span>
                      </span>
                    )}
                  </div>
                </div>

                <div className="flex shrink-0 items-center gap-1">
                  <button
                    type="button"
                    onClick={() => startEdit(item)}
                    aria-label={`Edit ${item.canonical}`}
                    data-testid={`dict-edit-btn-${item.id}`}
                    className="rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] p-1.5 text-[var(--xo-ink-muted)] transition hover:border-teal-700/40 hover:text-[var(--xo-ink)]"
                  >
                    <Edit3 className="h-3.5 w-3.5" />
                  </button>

                  {isConfirmingDelete ? (
                    <div className="inline-flex items-center gap-1">
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => void handleConfirmDelete(item.id)}
                        data-testid={`dict-confirm-delete-${item.id}`}
                        className="rounded-lg bg-rose-600 px-2 py-1 text-[11px] font-semibold text-white hover:bg-rose-700"
                      >
                        Delete
                      </button>
                      <button
                        type="button"
                        onClick={() => setConfirmDeleteId(null)}
                        className="rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2 py-1 text-[11px] text-[var(--xo-ink-muted)]"
                      >
                        No
                      </button>
                    </div>
                  ) : (
                    <button
                      type="button"
                      onClick={() => setConfirmDeleteId(item.id)}
                      aria-label={`Delete ${item.canonical}`}
                      data-testid={`dict-delete-btn-${item.id}`}
                      className="rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] p-1.5 text-[var(--xo-ink-muted)] transition hover:border-rose-500/40 hover:text-rose-600 dark:hover:text-rose-400"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
