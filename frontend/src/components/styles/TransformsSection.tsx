import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Check,
  Copy,
  Edit3,
  Eye,
  Keyboard,
  Loader2,
  Lock,
  Play,
  Plus,
  ShieldAlert,
  Sparkles,
  Trash2,
  Wand2,
  X,
} from 'lucide-react';
import { api } from '../../lib/api';
import type {
  SettingsMap,
  StyleModeItem,
  TransformCreateRequest,
  TransformItem,
  TransformPreviewResponse,
  TransformUpdateRequest,
} from '../../types/api';
import { copyTextToClipboard } from '../history/diffUtils';

interface TransformDraft {
  name: string;
  hotkey: string;
  description: string;
  system_prompt: string;
  enabled: boolean;
}

const EMPTY_TRANSFORM_DRAFT: TransformDraft = {
  name: '',
  hotkey: '',
  description: '',
  system_prompt: '',
  enabled: true,
};

const SAMPLE_PRESETS = [
  {
    id: 'british-en',
    label: 'British EN',
    text: 'um so we should actually finalize the color theme before uh Tuesday, actually Wednesday morning, and organize the behavior notes.',
  },
  {
    id: 'urdu-en',
    label: 'Urdu + EN',
    text: 'um آج کی meeting organize کرنی ہے اور color theme finalize کرنی ہے۔',
  },
  {
    id: 'ai-prompt',
    label: 'AI Prompt',
    text: 'uh I need a python script that reads a csv file, removes duplicate rows, and uh saves a summary report in markdown',
  },
] as const;

export interface TransformsSectionProps {
  transforms: TransformItem[];
  modes: StyleModeItem[];
  settings: SettingsMap;
  onCreateTransform: (payload: TransformCreateRequest) => Promise<TransformItem>;
  onUpdateTransform: (id: number, payload: TransformUpdateRequest) => Promise<TransformItem>;
  onDeleteTransform: (id: number) => Promise<void>;
  onPatchSettings: (updates: Partial<SettingsMap>) => Promise<void>;
  onError: (message: string) => void;
}

export function TransformsSection({
  transforms,
  modes,
  settings,
  onCreateTransform,
  onUpdateTransform,
  onDeleteTransform,
  onPatchSettings,
  onError,
}: TransformsSectionProps) {
  // Create/Edit form state
  const [isFormOpen, setIsFormOpen] = useState<boolean>(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [draft, setDraft] = useState<TransformDraft>(EMPTY_TRANSFORM_DRAFT);
  const [formError, setFormError] = useState<string | null>(null);
  const [isSavingForm, setIsSavingForm] = useState<boolean>(false);
  const [busyTransformId, setBusyTransformId] = useState<number | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<number | null>(null);
  const [isSavingAutoApply, setIsSavingAutoApply] = useState<boolean>(false);

  // Interactive Live Preview Tester state (never reset on syncRevision)
  const [previewTarget, setPreviewTarget] = useState<string>(() => {
    const polish = transforms.find((t) => t.name.toLowerCase() === 'polish');
    return polish ? `id:${polish.id}` : '__standard__';
  });
  const [standaloneDraftPrompt, setStandaloneDraftPrompt] = useState<string>(
    'Format as crisp British English bullet points while preserving any Urdu script verbatim.',
  );
  const [previewText, setPreviewText] = useState<string>(SAMPLE_PRESETS[0].text);
  const [previewAppName, setPreviewAppName] = useState<string>('Code');
  const [previewWindowTitle, setPreviewWindowTitle] = useState<string>(
    'app.py - Visual Studio Code',
  );
  const [previewModeName, setPreviewModeName] = useState<string>('');
  const [previewForceLocal, setPreviewForceLocal] = useState<boolean>(false);
  const [isRunningPreview, setIsRunningPreview] = useState<boolean>(false);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [previewResult, setPreviewResult] = useState<TransformPreviewResponse | null>(null);
  const [copiedOutput, setCopiedOutput] = useState<boolean>(false);

  const previewSectionRef = useRef<HTMLDivElement | null>(null);
  const copyTimerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
    };
  }, []);

  // Ensure initial previewTarget picks Polish once transforms finish initial load if still default
  useEffect(() => {
    if (previewTarget.startsWith('id:')) {
      const idNum = Number(previewTarget.slice(3));
      if (!transforms.some((t) => t.id === idNum)) {
        const polish = transforms.find((t) => t.name.toLowerCase() === 'polish');
        setPreviewTarget(polish ? `id:${polish.id}` : '__standard__');
      }
    }
  }, [transforms, previewTarget]);

  const enabledTransforms = useMemo(() => transforms.filter((t) => t.enabled), [transforms]);
  const enabledModes = useMemo(() => modes.filter((m) => m.enabled), [modes]);
  const autoApplyValue = String(settings.auto_apply_transform ?? '');

  useEffect(() => {
    if (previewModeName && !enabledModes.some((m) => m.name === previewModeName)) {
      setPreviewModeName('');
    }
  }, [enabledModes, previewModeName]);

  const editingTransform = useMemo(
    () => (editingId !== null ? transforms.find((t) => t.id === editingId) ?? null : null),
    [transforms, editingId],
  );
  const editingIsBuiltIn = Boolean(editingTransform?.is_default);

  const isPrivacySimBlocked = useMemo(() => {
    const blocklist = Array.isArray(settings.privacy_blocklist) ? settings.privacy_blocklist : [];
    const haystack = `${previewAppName} ${previewWindowTitle}`.toLowerCase();
    return blocklist.some((kw) => kw.trim() && haystack.includes(kw.trim().toLowerCase()));
  }, [settings.privacy_blocklist, previewAppName, previewWindowTitle]);

  const openCreateForm = () => {
    setEditingId(null);
    setDraft(EMPTY_TRANSFORM_DRAFT);
    setFormError(null);
    setIsFormOpen(true);
  };

  const openEditForm = (item: TransformItem) => {
    setEditingId(item.id);
    setDraft({
      name: item.name,
      hotkey: item.hotkey,
      description: item.description,
      system_prompt: item.system_prompt,
      enabled: item.enabled,
    });
    setFormError(null);
    setIsFormOpen(true);
  };

  const closeForm = () => {
    setIsFormOpen(false);
    setEditingId(null);
    setFormError(null);
  };

  const handleAutoApplyChange = async (nextTransformName: string) => {
    setIsSavingAutoApply(true);
    try {
      await onPatchSettings({ auto_apply_transform: nextTransformName });
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Unable to update auto-apply transform.');
    } finally {
      setIsSavingAutoApply(false);
    }
  };

  const handleToggleTransformEnabled = async (item: TransformItem) => {
    setBusyTransformId(item.id);
    try {
      await onUpdateTransform(item.id, { enabled: !item.enabled });
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Unable to toggle transform.');
    } finally {
      setBusyTransformId(null);
    }
  };

  const handleSaveForm = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleanName = draft.name.trim();
    const cleanPrompt = draft.system_prompt.trim();
    if (!cleanName) {
      setFormError('Transform name is required.');
      return;
    }
    if (!cleanPrompt) {
      setFormError('Transform system prompt cannot be blank.');
      return;
    }

    setIsSavingForm(true);
    setFormError(null);
    try {
      if (editingTransform) {
        const payload: TransformUpdateRequest = {
          hotkey: draft.hotkey.trim(),
          description: draft.description.trim(),
          system_prompt: cleanPrompt,
          enabled: draft.enabled,
        };
        if (!editingIsBuiltIn) {
          payload.name = cleanName;
        }
        const updated = await onUpdateTransform(editingTransform.id, payload);
        setPreviewTarget(`id:${updated.id}`);
      } else {
        const created = await onCreateTransform({
          name: cleanName,
          hotkey: draft.hotkey.trim(),
          description: draft.description.trim(),
          system_prompt: cleanPrompt,
          enabled: draft.enabled,
        });
        setPreviewTarget(`id:${created.id}`);
      }
      closeForm();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Unable to save transform.');
    } finally {
      setIsSavingForm(false);
    }
  };

  const handleConfirmDelete = async (id: number) => {
    setBusyTransformId(id);
    try {
      await onDeleteTransform(id);
      setConfirmDeleteId(null);
      if (editingId === id) closeForm();
      if (previewTarget === `id:${id}`) setPreviewTarget('__standard__');
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Unable to delete transform.');
    } finally {
      setBusyTransformId(null);
    }
  };

  const handleJumpToPreview = (item: TransformItem) => {
    setPreviewTarget(`id:${item.id}`);
    previewSectionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  };

  const handleTestDraftInPreview = () => {
    setPreviewTarget('__draft__');
    previewSectionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  };

  const handleRunPreview = async () => {
    const cleanInput = previewText.trim();
    if (!cleanInput) {
      setPreviewError('Enter sample dictation text to preview.');
      return;
    }

    setIsRunningPreview(true);
    setPreviewError(null);
    try {
      const activeDraftPrompt = isFormOpen ? draft.system_prompt.trim() : standaloneDraftPrompt.trim();

      let payload: Parameters<typeof api.previewTransform>[0] = {
        text: cleanInput,
        app_name: previewAppName.trim(),
        window_title: previewWindowTitle.trim(),
        mode_name: previewModeName || null,
        force_local: previewForceLocal,
      };

      if (previewTarget === '__draft__') {
        if (!activeDraftPrompt) {
          setPreviewError('Enter a draft system prompt to run Draft Prompt preview.');
          setIsRunningPreview(false);
          return;
        }
        payload = {
          ...payload,
          transform_id: editingTransform?.id,
          transform_name: (isFormOpen ? draft.name.trim() : '') || 'Custom Preview',
          system_prompt: activeDraftPrompt,
        };
      } else if (previewTarget.startsWith('id:')) {
        const tid = Number(previewTarget.slice(3));
        payload = {
          ...payload,
          transform_id: tid,
        };
      }

      const res = await api.previewTransform(payload);
      setPreviewResult(res);
    } catch (err) {
      setPreviewError(err instanceof Error ? err.message : 'Preview request failed.');
    } finally {
      setIsRunningPreview(false);
    }
  };

  const handleCopyPreviewOutput = () => {
    if (!previewResult?.cleaned_text) return;
    void copyTextToClipboard(previewResult.cleaned_text).then((ok) => {
      if (!ok) return;
      setCopiedOutput(true);
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
      copyTimerRef.current = window.setTimeout(() => setCopiedOutput(false), 1800);
    });
  };

  const effectiveDraftPrompt = isFormOpen ? draft.system_prompt : standaloneDraftPrompt;

  return (
    <section
      id="transforms"
      data-testid="transforms-section"
      className="space-y-5 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-5 shadow-xs sm:p-6"
    >
      {/* Header */}
      <div className="flex flex-col justify-between gap-4 border-b border-[var(--xo-border)] pb-4 sm:flex-row sm:items-center">
        <div className="space-y-1">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-teal-700 dark:text-teal-300">
            <Wand2 className="h-3.5 w-3.5" />
            <span>1-Hotkey Transforms &amp; Preview</span>
          </div>
          <h2 className="font-serif text-2xl font-semibold tracking-tight text-[var(--xo-ink)]">
            Transforms &amp; Live Preview Tester
          </h2>
          <p className="text-sm text-[var(--xo-ink-muted)]">
            Configure built-in hotkeys (<span className="font-mono">Win+Alt+1</span>,{' '}
            <span className="font-mono">Win+Alt+2</span>), add custom transforms, or auto-apply a
            transform after every dictation.
          </p>
        </div>

        <button
          type="button"
          onClick={openCreateForm}
          data-testid="new-transform-btn"
          className="inline-flex shrink-0 items-center gap-2 rounded-xl bg-teal-700 px-4 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-teal-800 dark:bg-teal-500 dark:text-stone-950 dark:hover:bg-teal-400"
        >
          <Plus className="h-3.5 w-3.5" />
          <span>New Transform</span>
        </button>
      </div>

      {/* Auto Apply After Dictation Card */}
      <div
        data-testid="auto-apply-transform-card"
        className="flex flex-col justify-between gap-4 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] p-4 sm:flex-row sm:items-center"
      >
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-teal-700 dark:text-teal-300" />
            <h3 className="text-sm font-semibold text-[var(--xo-ink)]">
              Auto Apply After Dictation
            </h3>
            {autoApplyValue ? (
              <span
                data-testid="auto-apply-active-badge"
                className="rounded-full border border-teal-700/25 bg-[var(--xo-accent-soft)] px-2.5 py-0.5 text-[11px] font-medium text-teal-900 dark:border-teal-400/25 dark:text-teal-200"
              >
                Active: {autoApplyValue}
              </span>
            ) : (
              <span className="rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-0.5 text-[11px] text-[var(--xo-ink-muted)]">
                Off (Standard Cleanup)
              </span>
            )}
          </div>
          <p className="text-xs text-[var(--xo-ink-muted)]">
            Automatically pass every completed dictation through a selected transform before pasting.
            Explicit history re-transforms still respect your chosen target.
          </p>
        </div>

        <div className="flex shrink-0 items-center gap-2">
          <select
            value={autoApplyValue}
            disabled={isSavingAutoApply}
            onChange={(e) => void handleAutoApplyChange(e.target.value)}
            data-testid="auto-apply-transform-select"
            aria-label="Auto apply transform after dictation"
            className="rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-xs font-medium text-[var(--xo-ink)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
          >
            <option value="">Off (Standard Cleanup)</option>
            {enabledTransforms.map((t) => (
              <option key={t.id} value={t.name}>
                {t.name}
                {t.hotkey ? ` (${t.hotkey})` : ''}
              </option>
            ))}
          </select>

          {autoApplyValue && (
            <button
              type="button"
              disabled={isSavingAutoApply}
              onClick={() => void handleAutoApplyChange('')}
              data-testid="auto-apply-clear-btn"
              className="rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-xs text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]"
            >
              Turn Off
            </button>
          )}
        </div>
      </div>

      {/* Create / Edit Transform Form */}
      {isFormOpen && (
        <form
          onSubmit={(e) => void handleSaveForm(e)}
          data-testid="transform-form"
          className="space-y-4 rounded-2xl border border-teal-700/30 bg-[var(--xo-surface-subtle)] p-4 sm:p-5 dark:border-teal-400/30"
        >
          <div className="flex items-center justify-between gap-2">
            <div>
              <h3 className="font-serif text-lg font-semibold text-[var(--xo-ink)]">
                {editingTransform
                  ? `Edit Transform: ${editingTransform.name}`
                  : 'Create Custom Transform'}
              </h3>
              {editingIsBuiltIn && (
                <p className="text-xs text-[var(--xo-ink-muted)]">
                  Built-in transforms keep their protected name, while hotkey, description, prompt,
                  and enabled state can be customised.
                </p>
              )}
            </div>
            <button
              type="button"
              onClick={closeForm}
              aria-label="Close transform form"
              className="rounded-lg p-1 text-[var(--xo-ink-muted)] hover:bg-[var(--xo-surface)] hover:text-[var(--xo-ink)]"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          {formError && (
            <div
              role="alert"
              data-testid="transform-form-error"
              className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-700 dark:text-rose-300"
            >
              {formError}
            </div>
          )}

          <div className="grid gap-4 md:grid-cols-2">
            <label className="space-y-1.5 text-xs">
              <span className="font-medium text-[var(--xo-ink)]">Transform Name</span>
              <input
                type="text"
                value={draft.name}
                disabled={editingIsBuiltIn}
                onChange={(e) => setDraft((prev) => ({ ...prev, name: e.target.value }))}
                placeholder="e.g. Executive Summary"
                data-testid="transform-form-name"
                className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-sm text-[var(--xo-ink)] disabled:cursor-not-allowed disabled:opacity-65 focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
              />
            </label>

            <label className="space-y-1.5 text-xs">
              <span className="font-medium text-[var(--xo-ink)]">
                Global Hotkey (optional)
              </span>
              <input
                type="text"
                value={draft.hotkey}
                onChange={(e) => setDraft((prev) => ({ ...prev, hotkey: e.target.value }))}
                placeholder="e.g. win+alt+3 (leave blank for menu-only)"
                data-testid="transform-form-hotkey"
                className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 font-mono text-xs text-[var(--xo-ink)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
              />
            </label>
          </div>

          <label className="block space-y-1.5 text-xs">
            <span className="font-medium text-[var(--xo-ink)]">Short Description</span>
            <input
              type="text"
              value={draft.description}
              onChange={(e) => setDraft((prev) => ({ ...prev, description: e.target.value }))}
              placeholder="Summarise what this transform does"
              data-testid="transform-form-description"
              className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-sm text-[var(--xo-ink)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
            />
          </label>

          <label className="block space-y-1.5 text-xs">
            <span className="font-medium text-[var(--xo-ink)]">Transform System Prompt</span>
            <textarea
              dir="auto"
              rows={3}
              value={draft.system_prompt}
              onChange={(e) => setDraft((prev) => ({ ...prev, system_prompt: e.target.value }))}
              placeholder="e.g. Summarise into 3 concise British English bullet points while preserving Urdu terms..."
              data-testid="transform-form-system-prompt"
              className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-sm text-[var(--xo-ink)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
            />
          </label>

          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-[var(--xo-ink)]">
              <input
                type="checkbox"
                checked={draft.enabled}
                onChange={(e) => setDraft((prev) => ({ ...prev, enabled: e.target.checked }))}
                data-testid="transform-form-enabled"
                className="h-4 w-4 accent-teal-700"
              />
              <span>Enabled for hotkeys &amp; auto-apply</span>
            </label>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={handleTestDraftInPreview}
                data-testid="test-draft-in-preview-btn"
                className="inline-flex items-center gap-1.5 rounded-xl border border-teal-700/30 bg-[var(--xo-accent-soft)] px-3 py-2 text-xs font-medium text-teal-900 dark:border-teal-400/30 dark:text-teal-200"
              >
                <Eye className="h-3.5 w-3.5" />
                <span>Test Draft in Preview</span>
              </button>

              <button
                type="button"
                onClick={closeForm}
                className="rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3.5 py-2 text-xs font-medium text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]"
              >
                Cancel
              </button>

              <button
                type="submit"
                disabled={isSavingForm}
                data-testid="transform-form-submit"
                className="rounded-xl bg-teal-700 px-4 py-2 text-xs font-semibold text-white transition hover:bg-teal-800 disabled:opacity-50 dark:bg-teal-500 dark:text-stone-950 dark:hover:bg-teal-400"
              >
                {isSavingForm
                  ? 'Saving…'
                  : editingTransform
                    ? 'Save Transform'
                    : 'Create Transform'}
              </button>
            </div>
          </div>
        </form>
      )}

      {/* Transforms Cards Grid */}
      <div className="grid gap-3 md:grid-cols-2" data-testid="transforms-list">
        {transforms.map((item) => {
          const isBusy = busyTransformId === item.id;
          const isConfirmingDelete = confirmDeleteId === item.id;

          return (
            <article
              key={item.id}
              data-testid={`transform-card-${item.id}`}
              className={`flex flex-col justify-between gap-4 rounded-2xl border p-4 transition ${
                item.enabled
                  ? 'border-[var(--xo-border)] bg-[var(--xo-surface-subtle)]'
                  : 'border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] opacity-75'
              }`}
            >
              <div className="space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="font-serif text-lg font-semibold text-[var(--xo-ink)]">
                      {item.name}
                    </h3>

                    {item.is_default ? (
                      <span
                        data-testid={`builtin-transform-badge-${item.id}`}
                        className="rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-0.5 text-[11px] font-medium text-[var(--xo-ink-muted)]"
                      >
                        Built-in
                      </span>
                    ) : (
                      <span className="rounded-full border border-teal-700/25 bg-[var(--xo-accent-soft)] px-2.5 py-0.5 text-[11px] font-medium text-teal-800 dark:border-teal-400/25 dark:text-teal-200">
                        Custom
                      </span>
                    )}
                  </div>

                  {item.hotkey ? (
                    <kbd className="inline-flex items-center gap-1 rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2 py-0.5 font-mono text-[11px] text-[var(--xo-ink)]">
                      <Keyboard className="h-3 w-3 text-[var(--xo-ink-muted)]" />
                      <span>{item.hotkey}</span>
                    </kbd>
                  ) : (
                    <span className="text-[11px] text-[var(--xo-ink-muted)]">No hotkey</span>
                  )}
                </div>

                {item.description && (
                  <p className="text-xs leading-relaxed text-[var(--xo-ink)]">{item.description}</p>
                )}

                <p
                  dir="auto"
                  className="line-clamp-2 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-[11px] leading-relaxed text-[var(--xo-ink-muted)]"
                >
                  {item.system_prompt}
                </p>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--xo-border)] pt-3">
                <button
                  type="button"
                  disabled={isBusy}
                  onClick={() => void handleToggleTransformEnabled(item)}
                  data-testid={`transform-enabled-toggle-${item.id}`}
                  aria-pressed={item.enabled}
                  className={`rounded-xl border px-3 py-1.5 text-xs font-medium transition ${
                    item.enabled
                      ? 'border-teal-700/30 bg-[var(--xo-accent-soft)] text-teal-900 dark:border-teal-400/30 dark:text-teal-200'
                      : 'border-[var(--xo-border)] bg-[var(--xo-surface)] text-[var(--xo-ink-muted)]'
                  }`}
                >
                  {item.enabled ? 'Enabled' : 'Disabled'}
                </button>

                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => handleJumpToPreview(item)}
                    data-testid={`preview-transform-btn-${item.id}`}
                    className="inline-flex items-center gap-1 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-1.5 text-xs font-medium text-[var(--xo-ink)] hover:border-teal-700/40"
                  >
                    <Eye className="h-3.5 w-3.5" />
                    <span>Preview</span>
                  </button>

                  <button
                    type="button"
                    onClick={() => openEditForm(item)}
                    data-testid={`edit-transform-btn-${item.id}`}
                    className="inline-flex items-center gap-1 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-1.5 text-xs font-medium text-[var(--xo-ink)] hover:border-teal-700/40"
                  >
                    <Edit3 className="h-3.5 w-3.5" />
                    <span>Edit</span>
                  </button>

                  {!item.is_default &&
                    (isConfirmingDelete ? (
                      <div className="inline-flex items-center gap-1">
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => void handleConfirmDelete(item.id)}
                          data-testid={`confirm-delete-transform-${item.id}`}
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
                        data-testid={`delete-transform-btn-${item.id}`}
                        className="inline-flex items-center gap-1 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-1.5 text-xs font-medium text-[var(--xo-ink-muted)] hover:border-rose-500/40 hover:text-rose-600 dark:hover:text-rose-400"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                        <span>Delete</span>
                      </button>
                    ))}
                </div>
              </div>
            </article>
          );
        })}
      </div>

      {/* Interactive Live Preview Tester */}
      <div
        ref={previewSectionRef}
        data-testid="transform-preview-tester"
        className="space-y-4 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] p-4 sm:p-5"
      >
        <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
          <div>
            <h3 className="font-serif text-lg font-semibold text-[var(--xo-ink)]">
              Interactive Live Preview Tester
            </h3>
            <p className="text-xs text-[var(--xo-ink-muted)]">
              Test cleanup, British English spelling, Urdu script preservation, and Privacy
              Blocklist enforcement without saving to History.
            </p>
          </div>

          {/* Sample Presets */}
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[11px] font-medium text-[var(--xo-ink-muted)]">Samples:</span>
            {SAMPLE_PRESETS.map((sample) => (
              <button
                key={sample.id}
                type="button"
                onClick={() => setPreviewText(sample.text)}
                data-testid={`preview-sample-${sample.id}`}
                className="rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-1 text-[11px] font-medium text-[var(--xo-ink)] transition hover:border-teal-700/40"
              >
                {sample.label}
              </button>
            ))}
          </div>
        </div>

        {/* Transform & Context Simulation Controls */}
        <div className="grid gap-3 md:grid-cols-12">
          <label className="space-y-1 text-xs md:col-span-4">
            <span className="font-medium text-[var(--xo-ink)]">Transform Target</span>
            <select
              value={previewTarget}
              onChange={(e) => setPreviewTarget(e.target.value)}
              data-testid="preview-transform-select"
              className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-xs font-medium text-[var(--xo-ink)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
            >
              <option value="__standard__">Standard Cleanup (No Transform)</option>
              {transforms.map((t) => (
                <option key={t.id} value={`id:${t.id}`}>
                  {t.name}
                  {!t.enabled ? ' (Disabled)' : ''}
                </option>
              ))}
              <option value="__draft__">
                {isFormOpen ? 'Unsaved Form Draft Prompt' : 'Draft Prompt'}
              </option>
            </select>
          </label>

          <label className="space-y-1 text-xs md:col-span-3">
            <span className="font-medium text-[var(--xo-ink)]">Style Mode (Optional)</span>
            <select
              value={previewModeName}
              onChange={(e) => setPreviewModeName(e.target.value)}
              data-testid="preview-mode-select"
              className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-xs text-[var(--xo-ink)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
            >
              <option value="">Auto / Default</option>
              {enabledModes.map((m) => (
                <option key={m.id} value={m.name}>
                  {m.name} ({m.tone})
                </option>
              ))}
            </select>
          </label>

          <div className="space-y-1 text-xs md:col-span-5">
            <span className="font-medium text-[var(--xo-ink)]">Context Simulation</span>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => {
                  setPreviewAppName('Code');
                  setPreviewWindowTitle('app.py - Visual Studio Code');
                }}
                data-testid="preview-context-normal"
                className={`rounded-xl border px-3 py-2 text-xs font-medium transition ${
                  !isPrivacySimBlocked
                    ? 'border-teal-700/35 bg-[var(--xo-accent-soft)] text-teal-900 dark:border-teal-400/35 dark:text-teal-200'
                    : 'border-[var(--xo-border)] bg-[var(--xo-surface)] text-[var(--xo-ink-muted)]'
                }`}
              >
                Normal (VS Code)
              </button>

              <button
                type="button"
                onClick={() => {
                  setPreviewAppName('chrome');
                  setPreviewWindowTitle('Bank Login - Incognito');
                }}
                data-testid="preview-context-blocked"
                className={`rounded-xl border px-3 py-2 text-xs font-medium transition ${
                  isPrivacySimBlocked
                    ? 'border-amber-600/40 bg-amber-500/12 text-amber-900 dark:border-amber-400/35 dark:text-amber-200'
                    : 'border-[var(--xo-border)] bg-[var(--xo-surface)] text-[var(--xo-ink-muted)]'
                }`}
              >
                Blocked (Chrome Incognito)
              </button>
            </div>
          </div>
        </div>

        {/* Editable App/Window Title + Force Local */}
        <div className="grid gap-3 md:grid-cols-12">
          <label className="space-y-1 text-xs md:col-span-4">
            <span className="text-[var(--xo-ink-muted)]">Simulated App Name</span>
            <input
              type="text"
              value={previewAppName}
              onChange={(e) => setPreviewAppName(e.target.value)}
              data-testid="preview-app-input"
              className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-1.5 font-mono text-xs text-[var(--xo-ink)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
            />
          </label>

          <label className="space-y-1 text-xs md:col-span-5">
            <span className="text-[var(--xo-ink-muted)]">Simulated Window Title</span>
            <input
              type="text"
              value={previewWindowTitle}
              onChange={(e) => setPreviewWindowTitle(e.target.value)}
              data-testid="preview-window-input"
              className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-1.5 font-mono text-xs text-[var(--xo-ink)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
            />
          </label>

          <div className="flex items-end md:col-span-3">
            <label className="inline-flex cursor-pointer items-center gap-2 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-1.5 text-xs text-[var(--xo-ink)]">
              <input
                type="checkbox"
                checked={previewForceLocal}
                onChange={(e) => setPreviewForceLocal(e.target.checked)}
                data-testid="preview-force-local"
                className="h-3.5 w-3.5 accent-teal-700"
              />
              <span>Force 100% Local</span>
            </label>
          </div>
        </div>

        {/* Draft Prompt Box when Draft Prompt target is active */}
        {previewTarget === '__draft__' && (
          <label className="block space-y-1 text-xs">
            <span className="font-medium text-[var(--xo-ink)]">
              Draft Prompt {isFormOpen ? '(synced with form above)' : ''}
            </span>
            <textarea
              dir="auto"
              rows={2}
              value={effectiveDraftPrompt}
              onChange={(e) => {
                if (isFormOpen) {
                  setDraft((prev) => ({ ...prev, system_prompt: e.target.value }));
                } else {
                  setStandaloneDraftPrompt(e.target.value);
                }
              }}
              data-testid="preview-draft-prompt-input"
              className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-xs text-[var(--xo-ink)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
            />
          </label>
        )}

        {/* Input Textarea + Run Preview */}
        <div className="grid gap-4 lg:grid-cols-2">
          <div className="space-y-2">
            <div className="flex items-center justify-between text-xs">
              <span className="font-medium text-[var(--xo-ink)]">Sample Dictation Input</span>
              <button
                type="button"
                disabled={isRunningPreview}
                onClick={() => void handleRunPreview()}
                data-testid="run-preview-btn"
                className="inline-flex items-center gap-1.5 rounded-xl bg-teal-700 px-3.5 py-1.5 text-xs font-semibold text-white shadow-xs transition hover:bg-teal-800 disabled:opacity-50 dark:bg-teal-500 dark:text-stone-950 dark:hover:bg-teal-400"
              >
                {isRunningPreview ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Play className="h-3.5 w-3.5" />
                )}
                <span>{isRunningPreview ? 'Running…' : 'Run Preview'}</span>
              </button>
            </div>

            <textarea
              dir="auto"
              rows={5}
              value={previewText}
              onChange={(e) => setPreviewText(e.target.value)}
              placeholder="Type or pick a British English / Urdu sample above..."
              data-testid="preview-input-textarea"
              className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3.5 py-2.5 text-sm leading-relaxed text-[var(--xo-ink)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
            />
          </div>

          {/* Output Card */}
          <div
            data-testid="preview-output-card"
            className="flex flex-col justify-between rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-3.5"
          >
            <div className="space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-xs font-medium text-[var(--xo-ink)]">Preview Output</span>

                {previewResult && (
                  <button
                    type="button"
                    onClick={handleCopyPreviewOutput}
                    data-testid="preview-copy-btn"
                    className="inline-flex items-center gap-1 rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-2.5 py-1 text-[11px] font-medium text-[var(--xo-ink)] hover:border-teal-700/40"
                  >
                    {copiedOutput ? (
                      <>
                        <Check className="h-3 w-3 text-emerald-600" />
                        <span>Copied</span>
                      </>
                    ) : (
                      <>
                        <Copy className="h-3 w-3" />
                        <span>Copy</span>
                      </>
                    )}
                  </button>
                )}
              </div>

              {previewError && (
                <div
                  role="alert"
                  data-testid="preview-error"
                  className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-700 dark:text-rose-300"
                >
                  {previewError}
                </div>
              )}

              {previewResult ? (
                <>
                  <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                    <span
                      data-testid="preview-transform-badge"
                      className="rounded-full border border-teal-700/25 bg-[var(--xo-accent-soft)] px-2 py-0.5 font-medium text-teal-900 dark:border-teal-400/25 dark:text-teal-200"
                    >
                      {previewResult.transform_used || 'Standard Cleanup'}
                    </span>

                    <span className="rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-2 py-0.5 text-[var(--xo-ink-muted)]">
                      {previewResult.fixes_count}{' '}
                      {previewResult.fixes_count === 1 ? 'fix' : 'fixes'}
                    </span>

                    {previewResult.dict_fixes_count > 0 && (
                      <span className="rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-2 py-0.5 text-[var(--xo-ink-muted)]">
                        {previewResult.dict_fixes_count} dict
                      </span>
                    )}

                    {previewResult.privacy_blocked ? (
                      <span
                        data-testid="preview-privacy-badge"
                        className="inline-flex items-center gap-1 rounded-full border border-amber-600/35 bg-amber-500/12 px-2 py-0.5 font-medium text-amber-900 dark:border-amber-400/35 dark:text-amber-200"
                      >
                        <ShieldAlert className="h-3 w-3" />
                        <span>Privacy Blocked · 🔒 Local</span>
                      </span>
                    ) : previewResult.forced_local || !previewResult.used_llm ? (
                      <span
                        data-testid="preview-local-badge"
                        className="inline-flex items-center gap-1 rounded-full border border-emerald-600/30 bg-emerald-600/10 px-2 py-0.5 font-medium text-emerald-800 dark:border-emerald-400/30 dark:text-emerald-300"
                      >
                        <Lock className="h-3 w-3" />
                        <span>🔒 Local</span>
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 rounded-full border border-teal-700/25 bg-[var(--xo-accent-soft)] px-2 py-0.5 font-medium text-teal-800 dark:text-teal-200">
                        <Sparkles className="h-3 w-3" />
                        <span>BYOK LLM</span>
                      </span>
                    )}
                  </div>

                  <p
                    dir="auto"
                    data-testid="preview-output-text"
                    className="min-h-[4.5rem] whitespace-pre-wrap text-sm leading-relaxed text-[var(--xo-ink)]"
                  >
                    {previewResult.cleaned_text}
                  </p>
                </>
              ) : (
                <p className="py-8 text-center text-xs text-[var(--xo-ink-muted)]">
                  Click <strong>Run Preview</strong> to inspect the cleaned and transformed output
                  in real time.
                </p>
              )}
            </div>

            {previewResult?.preview_note && (
              <p
                data-testid="preview-note"
                className="mt-3 border-t border-[var(--xo-border)] pt-2 text-[11px] text-[var(--xo-ink-muted)]"
              >
                {previewResult.preview_note}
              </p>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
