import { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  ArrowRightLeft,
  BookOpen,
  Package,
  ShieldCheck,
  StickyNote,
  X,
  Zap,
} from 'lucide-react';
import { api } from '../lib/api';
import type {
  ConnectionState,
  DaemonStatusPayload,
  DictionaryCreateRequest,
  DictionaryItem,
  DictionaryUpdateRequest,
  ScratchpadCreateRequest,
  ScratchpadNote,
  ScratchpadUpdateRequest,
  SnippetCreateRequest,
  SnippetItem,
  SnippetUpdateRequest,
  TransformItem,
} from '../types/api';
import { DictionarySection } from '../components/library/DictionarySection';
import { SnippetsSection } from '../components/library/SnippetsSection';
import { ScratchpadSection } from '../components/library/ScratchpadSection';
import { WisprMigrationWizard } from '../components/library/WisprMigrationWizard';
import { ContextPackSection } from '../components/library/ContextPackSection';

export interface LibraryMigrationPageProps {
  daemon: DaemonStatusPayload;
  connectionState: ConnectionState;
  syncRevision: number;
}

export function LibraryMigrationPage({
  daemon,
  connectionState,
  syncRevision,
}: LibraryMigrationPageProps) {
  const [dictionary, setDictionary] = useState<DictionaryItem[]>([]);
  const [snippets, setSnippets] = useState<SnippetItem[]>([]);
  const [notes, setNotes] = useState<ScratchpadNote[]>([]);
  const [transforms, setTransforms] = useState<TransformItem[]>([]);

  const [isInitialLoading, setIsInitialLoading] = useState<boolean>(true);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [toastMessage, setToastMessage] = useState<string | null>(null);

  const hasLoadedRef = useRef<boolean>(false);
  const didAutoScrollScratchpadRef = useRef<boolean>(false);
  const toastTimerRef = useRef<number | null>(null);

  useEffect(() => {
    if (isInitialLoading || didAutoScrollScratchpadRef.current) return;
    const hash = window.location.hash.toLowerCase();
    if (hash === '#/library' || hash.includes('scratchpad')) {
      didAutoScrollScratchpadRef.current = true;
      window.requestAnimationFrame(() => {
        document.getElementById('scratchpad')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      });
    }
  }, [isInitialLoading]);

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
    }, 3400);
  }, []);

  const fetchAllData = useCallback(async (isInitial: boolean) => {
    if (isInitial) {
      setIsInitialLoading(true);
      setErrorBanner(null);
    }

    try {
      const [dictRes, snippetsRes, scratchpadRes, transformsRes] = await Promise.all([
        api.getDictionary(),
        api.getSnippets(),
        api.getScratchpad(),
        api.getTransforms({ enabled: true }),
      ]);
      setDictionary(dictRes.items);
      setSnippets(snippetsRes.items);
      setNotes(scratchpadRes.items);
      setTransforms(transformsRes.items);
      hasLoadedRef.current = true;
      if (isInitial) {
        setErrorBanner(null);
      }
    } catch (err) {
      if (isInitial || !hasLoadedRef.current) {
        setErrorBanner(
          err instanceof Error
            ? err.message
            : 'Unable to load Dictionary, Snippets, and Scratchpad.',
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

  // Dictionary handlers
  const handleCreateDictionary = useCallback(
    async (payload: DictionaryCreateRequest): Promise<DictionaryItem> => {
      const created = await api.createDictionaryItem(payload);
      setDictionary((prev) => [created, ...prev]);
      setErrorBanner(null);
      showToast(`Added "${created.canonical}" to Dictionary.`);
      return created;
    },
    [showToast],
  );

  const handleUpdateDictionary = useCallback(
    async (id: number, payload: DictionaryUpdateRequest): Promise<DictionaryItem> => {
      const updated = await api.updateDictionaryItem(id, payload);
      setDictionary((prev) => prev.map((d) => (d.id === id ? updated : d)));
      setErrorBanner(null);
      showToast(`Updated dictionary term "${updated.canonical}".`);
      return updated;
    },
    [showToast],
  );

  const handleDeleteDictionary = useCallback(
    async (id: number): Promise<void> => {
      await api.deleteDictionaryItem(id);
      setDictionary((prev) => prev.filter((d) => d.id !== id));
      setErrorBanner(null);
      showToast('Dictionary term deleted.');
    },
    [showToast],
  );

  // Snippets handlers
  const handleCreateSnippet = useCallback(
    async (payload: SnippetCreateRequest): Promise<SnippetItem> => {
      const created = await api.createSnippet(payload);
      setSnippets((prev) => [created, ...prev]);
      setErrorBanner(null);
      showToast(`Created snippet "${created.trigger_phrase}".`);
      return created;
    },
    [showToast],
  );

  const handleUpdateSnippet = useCallback(
    async (id: number, payload: SnippetUpdateRequest): Promise<SnippetItem> => {
      const updated = await api.updateSnippet(id, payload);
      setSnippets((prev) => prev.map((s) => (s.id === id ? updated : s)));
      setErrorBanner(null);
      showToast(`Updated snippet "${updated.trigger_phrase}".`);
      return updated;
    },
    [showToast],
  );

  const handleDeleteSnippet = useCallback(
    async (id: number): Promise<void> => {
      await api.deleteSnippet(id);
      setSnippets((prev) => prev.filter((s) => s.id !== id));
      setErrorBanner(null);
      showToast('Voice snippet deleted.');
    },
    [showToast],
  );

  // Scratchpad handlers (keep pinned DESC, updated_at DESC ordering locally)
  const sortNotes = (list: ScratchpadNote[]) =>
    [...list].sort((a, b) => {
      if (a.pinned !== b.pinned) return a.pinned ? -1 : 1;
      if (a.updated_at !== b.updated_at) return b.updated_at.localeCompare(a.updated_at);
      return b.id - a.id;
    });

  const handleCreateNote = useCallback(
    async (payload: ScratchpadCreateRequest): Promise<ScratchpadNote> => {
      const created = await api.createScratchpadNote(payload);
      setNotes((prev) => sortNotes([created, ...prev]));
      setErrorBanner(null);
      showToast('Scratchpad note saved.');
      return created;
    },
    [showToast],
  );

  const handleUpdateNote = useCallback(
    async (id: number, payload: ScratchpadUpdateRequest): Promise<ScratchpadNote> => {
      const updated = await api.updateScratchpadNote(id, payload);
      setNotes((prev) => sortNotes(prev.map((n) => (n.id === id ? updated : n))));
      setErrorBanner(null);
      showToast(
        payload.pinned !== undefined
          ? updated.pinned
            ? 'Note pinned.'
            : 'Note unpinned.'
          : 'Scratchpad note updated.',
      );
      return updated;
    },
    [showToast],
  );

  const handleDeleteNote = useCallback(
    async (id: number): Promise<void> => {
      await api.deleteScratchpadNote(id);
      setNotes((prev) => prev.filter((n) => n.id !== id));
      setErrorBanner(null);
      showToast('Scratchpad note deleted.');
    },
    [showToast],
  );

  const handleNoteTransformed = useCallback(
    (updatedNote: ScratchpadNote, message: string) => {
      setNotes((prev) => sortNotes(prev.map((n) => (n.id === updatedNote.id ? updatedNote : n))));
      setErrorBanner(null);
      showToast(message);
    },
    [showToast],
  );

  const handleWizardOrPackImported = useCallback(
    (message: string) => {
      setErrorBanner(null);
      showToast(message);
      void fetchAllData(false);
    },
    [fetchAllData, showToast],
  );

  return (
    <div className="mx-auto w-full max-w-5xl space-y-6" data-testid="library-migration-page">
      {/* Editorial Header */}
      <header className="flex flex-col justify-between gap-5 border-b border-[var(--xo-border)] pb-6 lg:flex-row lg:items-end">
        <div className="space-y-2.5">
          <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--xo-ink-muted)]">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-teal-700/20 bg-[var(--xo-accent-soft)] px-2.5 py-0.5 font-medium text-teal-800 dark:border-teal-400/25 dark:text-teal-300">
              <ShieldCheck className="h-3.5 w-3.5" />
              <span>Local Library · Read-Only Migration</span>
            </span>
            <span aria-hidden="true">·</span>
            <span data-testid="library-terms-count">
              {dictionary.length} {dictionary.length === 1 ? 'term' : 'terms'}
            </span>
            <span aria-hidden="true">·</span>
            <span data-testid="library-snippets-count">
              {snippets.length} {snippets.length === 1 ? 'snippet' : 'snippets'}
            </span>
            <span aria-hidden="true">·</span>
            <span data-testid="library-notes-count">
              {notes.length} {notes.length === 1 ? 'note' : 'notes'}
            </span>
            <span aria-hidden="true">·</span>
            <span className="capitalize">
              {daemon.status} ({connectionState})
            </span>
          </div>

          <h1 className="font-serif text-[28px] leading-[1.15] font-medium tracking-[-0.02em] text-[var(--xo-ink)] sm:text-[32px]">
            Library
          </h1>

          <p className="max-w-2xl text-sm leading-relaxed text-[var(--xo-ink-muted)]">
            Teach XoProse your{' '}
            <span className="font-medium text-[var(--xo-ink)]">British English</span> and{' '}
            <span className="font-medium text-[var(--xo-ink)]" dir="rtl">
              اردو
            </span>{' '}
            vocabulary, build &lt;5ms voice snippets, capture scratchpad notes, and migrate safely
            from Wispr Flow.
          </p>
        </div>

        {/* Quick Section Anchor Pills */}
        <nav aria-label="Library page sections" className="flex shrink-0 flex-wrap items-center gap-2">
          <a
            href="#dictionary"
            className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-xs font-medium text-[var(--xo-ink)] transition hover:border-teal-700/40"
          >
            <BookOpen className="h-3.5 w-3.5 text-teal-700 dark:text-teal-300" />
            <span>Dictionary</span>
          </a>
          <a
            href="#snippets"
            className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-xs font-medium text-[var(--xo-ink)] transition hover:border-teal-700/40"
          >
            <Zap className="h-3.5 w-3.5 text-teal-700 dark:text-teal-300" />
            <span>Snippets</span>
          </a>
          <a
            href="#scratchpad"
            className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-xs font-medium text-[var(--xo-ink)] transition hover:border-teal-700/40"
          >
            <StickyNote className="h-3.5 w-3.5 text-teal-700 dark:text-teal-300" />
            <span>Scratchpad</span>
          </a>
          <a
            href="#wispr-migration"
            className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-xs font-medium text-[var(--xo-ink)] transition hover:border-teal-700/40"
          >
            <ArrowRightLeft className="h-3.5 w-3.5 text-teal-700 dark:text-teal-300" />
            <span>Wispr Migration</span>
          </a>
          <a
            href="#context-packs"
            className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-xs font-medium text-[var(--xo-ink)] transition hover:border-teal-700/40"
          >
            <Package className="h-3.5 w-3.5 text-teal-700 dark:text-teal-300" />
            <span>Context Packs</span>
          </a>
        </nav>
      </header>

      {/* Dismissible Toast Banner */}
      {toastMessage && (
        <div
          role="status"
          data-testid="library-toast"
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
          data-testid="library-error-banner"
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
        <div className="space-y-5" aria-busy="true" data-testid="library-loading-skeleton">
          <div className="h-64 animate-pulse rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)]" />
          <div className="h-64 animate-pulse rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)]" />
          <div className="h-64 animate-pulse rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)]" />
          <div className="h-64 animate-pulse rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)]" />
        </div>
      ) : (
        <div className="space-y-6">
          <DictionarySection
            items={dictionary}
            onCreate={handleCreateDictionary}
            onUpdate={handleUpdateDictionary}
            onDelete={handleDeleteDictionary}
            onError={setErrorBanner}
          />

          <SnippetsSection
            items={snippets}
            onCreate={handleCreateSnippet}
            onUpdate={handleUpdateSnippet}
            onDelete={handleDeleteSnippet}
            onError={setErrorBanner}
          />

          <ScratchpadSection
            notes={notes}
            transforms={transforms}
            onCreate={handleCreateNote}
            onUpdate={handleUpdateNote}
            onDelete={handleDeleteNote}
            onNoteTransformed={handleNoteTransformed}
            onError={setErrorBanner}
          />

          <WisprMigrationWizard
            onDataImported={handleWizardOrPackImported}
            onError={setErrorBanner}
          />

          <ContextPackSection
            onDataImported={handleWizardOrPackImported}
            onError={setErrorBanner}
          />
        </div>
      )}
    </div>
  );
}
