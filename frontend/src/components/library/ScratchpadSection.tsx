import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Check,
  Copy,
  Edit3,
  Loader2,
  Lock,
  Pin,
  Plus,
  Search,
  Sparkles,
  StickyNote,
  Trash2,
  Wand2,
  X,
} from 'lucide-react';
import { api } from '../../lib/api';
import type {
  ScratchpadCreateRequest,
  ScratchpadNote,
  ScratchpadTransformResponse,
  ScratchpadUpdateRequest,
  TransformItem,
} from '../../types/api';
import { copyTextToClipboard } from '../history/diffUtils';

export interface ScratchpadSectionProps {
  notes: ScratchpadNote[];
  transforms: TransformItem[];
  onCreate: (payload: ScratchpadCreateRequest) => Promise<ScratchpadNote>;
  onUpdate: (id: number, payload: ScratchpadUpdateRequest) => Promise<ScratchpadNote>;
  onDelete: (id: number) => Promise<void>;
  onNoteTransformed: (note: ScratchpadNote, message: string) => void;
  onError: (message: string) => void;
}

export function ScratchpadSection({
  notes,
  transforms,
  onCreate,
  onUpdate,
  onDelete,
  onNoteTransformed,
  onError,
}: ScratchpadSectionProps) {
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [pinnedOnly, setPinnedOnly] = useState<boolean>(false);

  // Quick capture composer
  const [newTitle, setNewTitle] = useState<string>('');
  const [newContent, setNewContent] = useState<string>('');
  const [newPinned, setNewPinned] = useState<boolean>(false);
  const [isCreating, setIsCreating] = useState<boolean>(false);
  const [composerError, setComposerError] = useState<string | null>(null);

  // Inline edit
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editTitle, setEditTitle] = useState<string>('');
  const [editContent, setEditContent] = useState<string>('');
  const [isSavingEdit, setIsSavingEdit] = useState<boolean>(false);

  // Card states
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<number | null>(null);

  // Transform preview state per note
  const [selectedTransformByNote, setSelectedTransformByNote] = useState<Record<number, string>>({});
  const [transformingId, setTransformingId] = useState<number | null>(null);
  const [applyingTransformId, setApplyingTransformId] = useState<number | null>(null);
  const [previewByNote, setPreviewByNote] = useState<Record<number, ScratchpadTransformResponse>>(
    {},
  );

  const copyTimerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
    };
  }, []);

  const transformOptions = useMemo(() => {
    const names = new Set<string>(['Polish', 'Prompt Engineer']);
    const ordered = ['Polish', 'Prompt Engineer'];
    for (const t of transforms) {
      if (t.enabled && t.name && !names.has(t.name)) {
        names.add(t.name);
        ordered.push(t.name);
      }
    }
    return ordered;
  }, [transforms]);

  const pinnedCount = useMemo(() => notes.filter((n) => n.pinned).length, [notes]);

  const filteredNotes = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return notes.filter((note) => {
      if (pinnedOnly && !note.pinned) return false;
      if (!q) return true;
      return (
        note.title.toLowerCase().includes(q) ||
        note.content.toLowerCase().includes(q)
      );
    });
  }, [notes, pinnedOnly, searchQuery]);

  const markCopied = (key: string) => {
    setCopiedKey(key);
    if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
    copyTimerRef.current = window.setTimeout(() => setCopiedKey(null), 1800);
  };

  const handleCreateSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleanTitle = newTitle.trim();
    const cleanContent = newContent.trim();
    if (!cleanTitle && !cleanContent) {
      setComposerError('Enter a note title or brain-dump content.');
      return;
    }

    setIsCreating(true);
    setComposerError(null);
    try {
      await onCreate({
        title: cleanTitle,
        content: newContent,
        pinned: newPinned,
      });
      setNewTitle('');
      setNewContent('');
      setNewPinned(false);
    } catch (err) {
      setComposerError(err instanceof Error ? err.message : 'Unable to save note.');
    } finally {
      setIsCreating(false);
    }
  };

  const handleTogglePin = async (note: ScratchpadNote) => {
    setBusyId(note.id);
    try {
      await onUpdate(note.id, { pinned: !note.pinned });
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Unable to update pin status.');
    } finally {
      setBusyId(null);
    }
  };

  const startEdit = (note: ScratchpadNote) => {
    setEditingId(note.id);
    setEditTitle(note.title);
    setEditContent(note.content);
    setConfirmDeleteId(null);
  };

  const handleSaveEdit = async (id: number) => {
    if (!editTitle.trim() && !editContent.trim()) {
      onError('Note cannot be completely empty.');
      return;
    }
    setIsSavingEdit(true);
    try {
      await onUpdate(id, {
        title: editTitle.trim(),
        content: editContent,
      });
      setEditingId(null);
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Unable to save note changes.');
    } finally {
      setIsSavingEdit(false);
    }
  };

  const handleConfirmDelete = async (id: number) => {
    setBusyId(id);
    try {
      await onDelete(id);
      setConfirmDeleteId(null);
      if (editingId === id) setEditingId(null);
      setPreviewByNote((prev) => {
        const next = { ...prev };
        delete next[id];
        return next;
      });
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Unable to delete note.');
    } finally {
      setBusyId(null);
    }
  };

  const handleRunTransformPreview = async (note: ScratchpadNote, overrideTransform?: string) => {
    if (!note.content.trim()) {
      onError('Scratchpad note content must not be blank to run a transform.');
      return;
    }
    const targetTransform =
      overrideTransform ?? selectedTransformByNote[note.id] ?? transformOptions[0] ?? 'Polish';

    setSelectedTransformByNote((prev) => ({ ...prev, [note.id]: targetTransform }));
    setTransformingId(note.id);
    try {
      const res = await api.transformScratchpadNote(note.id, {
        transform_name: targetTransform,
        persist: false,
      });
      setPreviewByNote((prev) => ({ ...prev, [note.id]: res }));
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Unable to transform scratchpad note.');
    } finally {
      setTransformingId(null);
    }
  };

  const handleApplyTransformToNote = async (noteId: number, transformName: string) => {
    setApplyingTransformId(noteId);
    try {
      const res = await api.transformScratchpadNote(noteId, {
        transform_name: transformName,
        persist: true,
      });
      setPreviewByNote((prev) => {
        const next = { ...prev };
        delete next[noteId];
        return next;
      });
      onNoteTransformed(
        res.note,
        `Applied "${res.transform_used || transformName}" to scratchpad note.`,
      );
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Unable to apply transform to note.');
    } finally {
      setApplyingTransformId(null);
    }
  };

  const handleDiscardPreview = (noteId: number) => {
    setPreviewByNote((prev) => {
      const next = { ...prev };
      delete next[noteId];
      return next;
    });
  };

  return (
    <section
      id="scratchpad"
      data-testid="scratchpad-section"
      className="space-y-5 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-5 shadow-xs sm:p-6"
    >
      {/* Header */}
      <div className="flex flex-col justify-between gap-4 border-b border-[var(--xo-border)] pb-4 sm:flex-row sm:items-center">
        <div className="space-y-1">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-teal-700 dark:text-teal-300">
            <StickyNote className="h-3.5 w-3.5" />
            <span>Voice-First Brain Dumps</span>
          </div>
          <h2 className="font-serif text-2xl font-semibold tracking-tight text-[var(--xo-ink)]">
            Scratchpad
          </h2>
          <p className="text-sm text-[var(--xo-ink-muted)]">
            Jot down rough thoughts in English or{' '}
            <span dir="rtl" className="font-medium text-[var(--xo-ink)]">
              اردو
            </span>
            , pin priority notes, and refine them with 1-click{' '}
            <span className="font-medium text-[var(--xo-ink)]">Polish</span> or{' '}
            <span className="font-medium text-[var(--xo-ink)]">Prompt Engineer</span> without
            polluting dictation History.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setPinnedOnly((prev) => !prev)}
            data-testid="scratchpad-filter-pinned"
            aria-pressed={pinnedOnly}
            className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium transition ${
              pinnedOnly
                ? 'border-teal-700/35 bg-[var(--xo-accent-soft)] text-teal-800 dark:border-teal-400/35 dark:text-teal-300'
                : 'border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]'
            }`}
          >
            <Pin className="h-3 w-3" />
            <span>Pinned ({pinnedCount})</span>
          </button>

          <div className="relative w-56">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--xo-ink-muted)]" />
            <input
              type="search"
              dir="auto"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search notes…"
              data-testid="scratchpad-search-input"
              aria-label="Search scratchpad notes"
              className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] py-1.5 pl-8 pr-7 text-xs text-[var(--xo-ink)] placeholder:text-[var(--xo-ink-muted)] focus:border-teal-700 focus:bg-[var(--xo-surface)] focus:outline-none dark:focus:border-teal-400"
            />
            {searchQuery && (
              <button
                type="button"
                onClick={() => setSearchQuery('')}
                aria-label="Clear scratchpad search"
                className="absolute right-2 top-1/2 -translate-y-1/2 text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]"
              >
                <X className="h-3 w-3" />
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Quick Capture Composer */}
      <form
        onSubmit={(e) => void handleCreateSubmit(e)}
        data-testid="scratchpad-composer"
        className="space-y-3 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] p-4"
      >
        {composerError && (
          <div
            role="alert"
            className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-700 dark:text-rose-300"
          >
            {composerError}
          </div>
        )}

        <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
          <input
            type="text"
            dir="auto"
            value={newTitle}
            onChange={(e) => setNewTitle(e.target.value)}
            placeholder="Quick note title (optional)…"
            data-testid="scratchpad-new-title"
            className="flex-1 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-sm font-medium text-[var(--xo-ink)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
          />

          <button
            type="button"
            onClick={() => setNewPinned((prev) => !prev)}
            data-testid="scratchpad-new-pin-toggle"
            aria-pressed={newPinned}
            className={`inline-flex shrink-0 items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-medium transition ${
              newPinned
                ? 'border-teal-700/35 bg-[var(--xo-accent-soft)] text-teal-800 dark:border-teal-400/35 dark:text-teal-300'
                : 'border-[var(--xo-border)] bg-[var(--xo-surface)] text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]'
            }`}
          >
            <Pin className="h-3.5 w-3.5" />
            <span>{newPinned ? 'Pinned' : 'Pin Note'}</span>
          </button>
        </div>

        <textarea
          dir="auto"
          rows={3}
          value={newContent}
          onChange={(e) => setNewContent(e.target.value)}
          placeholder="Capture a quick note, outline, or rough voice draft…"
          data-testid="scratchpad-new-content"
          className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-sm text-[var(--xo-ink)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
        />

        <div className="flex items-center justify-end">
          <button
            type="submit"
            disabled={isCreating}
            data-testid="scratchpad-new-submit"
            className="inline-flex items-center gap-1.5 rounded-xl bg-teal-700 px-4 py-2 text-xs font-semibold text-white transition hover:bg-teal-800 disabled:opacity-50 dark:bg-teal-500 dark:text-stone-950 dark:hover:bg-teal-400"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>{isCreating ? 'Saving…' : 'Save Note'}</span>
          </button>
        </div>
      </form>

      {/* Notes Grid */}
      {filteredNotes.length === 0 ? (
        <div
          data-testid="scratchpad-empty-state"
          className="rounded-2xl border border-dashed border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-5 py-10 text-center"
        >
          <p className="font-serif text-base font-medium text-[var(--xo-ink)]">
            {notes.length === 0
              ? 'Your Scratchpad is clear'
              : 'No notes match your search or pin filter'}
          </p>
          <p className="mt-1 text-xs text-[var(--xo-ink-muted)]">
            Capture thoughts above or import your Wispr Flow Notes in the migration wizard below.
          </p>
        </div>
      ) : (
        <div className="grid gap-3 md:grid-cols-2" data-testid="scratchpad-list">
          {filteredNotes.map((note) => {
            const isEditing = editingId === note.id;
            const isConfirmingDelete = confirmDeleteId === note.id;
            const isBusy = busyId === note.id;
            const preview = previewByNote[note.id];
            const selectedTransform =
              selectedTransformByNote[note.id] ?? transformOptions[0] ?? 'Polish';
            const isTransforming = transformingId === note.id;
            const isApplyingTransform = applyingTransformId === note.id;

            return (
              <article
                key={note.id}
                data-testid={`scratchpad-card-${note.id}`}
                className={`flex flex-col justify-between gap-3 rounded-2xl border p-4 transition ${
                  note.pinned
                    ? 'border-teal-700/35 bg-[var(--xo-surface-subtle)] dark:border-teal-400/30'
                    : 'border-[var(--xo-border)] bg-[var(--xo-surface-subtle)]'
                }`}
              >
                {isEditing ? (
                  <div className="space-y-2.5" data-testid={`scratchpad-edit-form-${note.id}`}>
                    <input
                      type="text"
                      dir="auto"
                      value={editTitle}
                      onChange={(e) => setEditTitle(e.target.value)}
                      placeholder="Note title"
                      data-testid={`scratchpad-edit-title-${note.id}`}
                      className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-1.5 text-sm font-semibold text-[var(--xo-ink)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
                    />
                    <textarea
                      dir="auto"
                      rows={4}
                      value={editContent}
                      onChange={(e) => setEditContent(e.target.value)}
                      data-testid={`scratchpad-edit-content-${note.id}`}
                      className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-xs leading-relaxed text-[var(--xo-ink)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
                    />
                    <div className="flex items-center justify-end gap-2">
                      <button
                        type="button"
                        onClick={() => setEditingId(null)}
                        className="rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-1.5 text-xs text-[var(--xo-ink-muted)]"
                      >
                        Cancel
                      </button>
                      <button
                        type="button"
                        disabled={isSavingEdit}
                        onClick={() => void handleSaveEdit(note.id)}
                        data-testid={`scratchpad-save-edit-${note.id}`}
                        className="inline-flex items-center gap-1 rounded-xl bg-teal-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-teal-800 disabled:opacity-50 dark:bg-teal-500 dark:text-stone-950"
                      >
                        <Check className="h-3.5 w-3.5" />
                        <span>{isSavingEdit ? 'Saving…' : 'Save'}</span>
                      </button>
                    </div>
                  </div>
                ) : (
                  <>
                    <div className="space-y-2">
                      <div className="flex items-start justify-between gap-2">
                        <h3
                          dir="auto"
                          className="font-serif text-base font-semibold text-[var(--xo-ink)]"
                        >
                          {note.title || 'Untitled Note'}
                        </h3>

                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => void handleTogglePin(note)}
                          aria-label={note.pinned ? 'Unpin note' : 'Pin note'}
                          data-testid={`scratchpad-pin-btn-${note.id}`}
                          className={`inline-flex shrink-0 items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium transition ${
                            note.pinned
                              ? 'border-teal-700/30 bg-[var(--xo-accent-soft)] text-teal-800 dark:border-teal-400/30 dark:text-teal-200'
                              : 'border-[var(--xo-border)] bg-[var(--xo-surface)] text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]'
                          }`}
                        >
                          <Pin className="h-3 w-3" />
                          <span>{note.pinned ? 'Pinned' : 'Pin'}</span>
                        </button>
                      </div>

                      <p
                        dir="auto"
                        className="whitespace-pre-wrap rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2.5 text-xs leading-relaxed text-[var(--xo-ink)]"
                      >
                        {note.content || '-'}
                      </p>
                    </div>

                    {/* Inline Transform Preview */}
                    {preview && (
                      <div
                        data-testid={`scratchpad-transform-preview-${note.id}`}
                        className="space-y-2 rounded-xl border border-teal-700/30 bg-[var(--xo-accent-soft)]/50 p-3 dark:border-teal-400/30"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                          <span className="inline-flex items-center gap-1 font-semibold text-teal-900 dark:text-teal-200">
                            <Sparkles className="h-3 w-3" />
                            <span>Preview · {preview.transform_used || selectedTransform}</span>
                          </span>
                          {preview.forced_local && (
                            <span className="inline-flex items-center gap-1 rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2 py-0.5 text-[10px] text-[var(--xo-ink-muted)]">
                              <Lock className="h-2.5 w-2.5" />
                              <span>Local</span>
                            </span>
                          )}
                        </div>

                        <p
                          dir="auto"
                          className="whitespace-pre-wrap rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-2 text-xs leading-relaxed text-[var(--xo-ink)]"
                        >
                          {preview.transformed_content}
                        </p>

                        <div className="flex flex-wrap items-center justify-end gap-1.5">
                          <button
                            type="button"
                            onClick={() => handleDiscardPreview(note.id)}
                            data-testid={`scratchpad-preview-discard-${note.id}`}
                            className="rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-1 text-[11px] font-medium text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]"
                          >
                            Discard
                          </button>

                          <button
                            type="button"
                            onClick={() => {
                              void copyTextToClipboard(preview.transformed_content).then((ok) => {
                                if (ok) markCopied(`preview:${note.id}`);
                              });
                            }}
                            data-testid={`scratchpad-preview-copy-${note.id}`}
                            className="inline-flex items-center gap-1 rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-1 text-[11px] font-medium text-[var(--xo-ink)]"
                          >
                            {copiedKey === `preview:${note.id}` ? (
                              <>
                                <Check className="h-3 w-3 text-teal-700 dark:text-teal-300" />
                                <span>Copied</span>
                              </>
                            ) : (
                              <>
                                <Copy className="h-3 w-3" />
                                <span>Copy</span>
                              </>
                            )}
                          </button>

                          <button
                            type="button"
                            disabled={isApplyingTransform}
                            onClick={() =>
                              void handleApplyTransformToNote(
                                note.id,
                                preview.transform_used || selectedTransform,
                              )
                            }
                            data-testid={`scratchpad-preview-apply-${note.id}`}
                            className="inline-flex items-center gap-1 rounded-lg bg-teal-700 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-teal-800 disabled:opacity-50 dark:bg-teal-500 dark:text-stone-950"
                          >
                            {isApplyingTransform ? (
                              <Loader2 className="h-3 w-3 animate-spin" />
                            ) : (
                              <Check className="h-3 w-3" />
                            )}
                            <span>Apply to Note</span>
                          </button>
                        </div>
                      </div>
                    )}

                    {/* Card Footer Controls */}
                    <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--xo-border)] pt-2.5">
                      {/* 1-Click Transform Controls */}
                      <div className="flex flex-wrap items-center gap-1.5">
                        <select
                          value={selectedTransform}
                          onChange={(e) =>
                            setSelectedTransformByNote((prev) => ({
                              ...prev,
                              [note.id]: e.target.value,
                            }))
                          }
                          aria-label={`Choose transform for note ${note.title || note.id}`}
                          data-testid={`scratchpad-transform-select-${note.id}`}
                          className="rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2 py-1 text-[11px] text-[var(--xo-ink)]"
                        >
                          {transformOptions.map((name) => (
                            <option key={name} value={name}>
                              {name}
                            </option>
                          ))}
                        </select>

                        <button
                          type="button"
                          disabled={isTransforming || !note.content.trim()}
                          onClick={() => void handleRunTransformPreview(note)}
                          data-testid={`scratchpad-transform-btn-${note.id}`}
                          className="inline-flex items-center gap-1 rounded-lg border border-teal-700/30 bg-[var(--xo-accent-soft)] px-2.5 py-1 text-[11px] font-medium text-teal-900 transition hover:border-teal-700/50 disabled:opacity-50 dark:border-teal-400/30 dark:text-teal-200"
                        >
                          {isTransforming ? (
                            <Loader2 className="h-3 w-3 animate-spin" />
                          ) : (
                            <Wand2 className="h-3 w-3" />
                          )}
                          <span>Transform</span>
                        </button>
                      </div>

                      {/* Copy / Edit / Delete */}
                      <div className="flex flex-wrap items-center gap-1">
                        <button
                          type="button"
                          onClick={() => {
                            void copyTextToClipboard(note.content || note.title).then((ok) => {
                              if (ok) markCopied(`note:${note.id}`);
                            });
                          }}
                          data-testid={`scratchpad-copy-btn-${note.id}`}
                          className="inline-flex items-center gap-1 rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-1 text-[11px] font-medium text-[var(--xo-ink)] hover:border-teal-700/40"
                        >
                          {copiedKey === `note:${note.id}` ? (
                            <>
                              <Check className="h-3 w-3 text-teal-700 dark:text-teal-300" />
                              <span>Copied</span>
                            </>
                          ) : (
                            <>
                              <Copy className="h-3 w-3" />
                              <span>Copy</span>
                            </>
                          )}
                        </button>

                        <button
                          type="button"
                          onClick={() => startEdit(note)}
                          data-testid={`scratchpad-edit-btn-${note.id}`}
                          className="inline-flex items-center gap-1 rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-1 text-[11px] font-medium text-[var(--xo-ink)] hover:border-teal-700/40"
                        >
                          <Edit3 className="h-3 w-3" />
                          <span>Edit</span>
                        </button>

                        {isConfirmingDelete ? (
                          <div className="inline-flex items-center gap-1">
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() => void handleConfirmDelete(note.id)}
                              data-testid={`scratchpad-confirm-delete-${note.id}`}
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
                            onClick={() => setConfirmDeleteId(note.id)}
                            aria-label={`Delete note ${note.title || note.id}`}
                            data-testid={`scratchpad-delete-btn-${note.id}`}
                            className="rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] p-1.5 text-[var(--xo-ink-muted)] hover:border-rose-500/40 hover:text-rose-600 dark:hover:text-rose-400"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        )}
                      </div>
                    </div>
                  </>
                )}
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
