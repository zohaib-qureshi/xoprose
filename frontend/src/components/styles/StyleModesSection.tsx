import { useMemo, useState } from 'react';
import {
  Check,
  Edit3,
  Globe,
  Layers,
  Lock,
  Plus,
  Shield,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react';
import type {
  SettingsMap,
  StyleModeCreateRequest,
  StyleModeItem,
  StyleModeUpdateRequest,
} from '../../types/api';

export const CANONICAL_CATEGORIES = [
  'Personal messages',
  'Work messages',
  'Email',
  'Coding / AI Prompts',
  'Other',
  'Auto cleanup',
] as const;

export const DEFAULT_MODE_NAMES = new Set([
  'personal messages',
  'work messages',
  'email',
  'coding / ai prompts',
  'other',
]);

interface TonePreset {
  id: 'formal' | 'casual' | 'very_casual';
  title: string;
  summary: string;
  example: string;
}

const TONE_PRESETS: TonePreset[] = [
  {
    id: 'formal',
    title: 'Formal',
    summary: 'Polished, structured British English suited to clients, leadership, and emails.',
    example:
      '“I would be grateful if you could review the updated colour palette before tomorrow’s meeting.”',
  },
  {
    id: 'casual',
    title: 'Casual',
    summary: 'Clear, collegial, and natural; keeps structure crisp without sounding stiff.',
    example:
      '“Hey team, could you take a quick look at the updated colour theme before tomorrow’s sync?”',
  },
  {
    id: 'very_casual',
    title: 'Very casual',
    summary: 'Warm, conversational phrasing for chats with friends, family, and quick DMs.',
    example: '“hey! mind checking the new colour theme when you get a sec?”',
  },
];

const TONE_LABELS: Record<string, string> = {
  formal: 'Formal',
  casual: 'Casual',
  very_casual: 'Very casual',
  technical: 'Technical',
};

interface ModeDraft {
  name: string;
  category: string;
  app_match: string;
  tone: string;
  system_prompt: string;
  local_only: boolean;
  enabled: boolean;
}

function makeEmptyDraft(category: string): ModeDraft {
  return {
    name: '',
    category,
    app_match: '',
    tone: category === 'Coding / AI Prompts' ? 'technical' : 'casual',
    system_prompt:
      'Clean up filler words and self-corrections while preserving British English spelling and Urdu script.',
    local_only: false,
    enabled: true,
  };
}

function parseAppTokens(appMatch: string): string[] {
  return appMatch
    .split(',')
    .map((t) => t.trim())
    .filter(Boolean);
}

function isDefaultMode(mode: StyleModeItem): boolean {
  return DEFAULT_MODE_NAMES.has(mode.name.trim().toLowerCase());
}

function slugifyTestId(value: string): string {
  return value.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
}

export interface StyleModesSectionProps {
  modes: StyleModeItem[];
  settings: SettingsMap;
  onCreateMode: (payload: StyleModeCreateRequest) => Promise<StyleModeItem>;
  onUpdateMode: (id: number, payload: StyleModeUpdateRequest) => Promise<StyleModeItem>;
  onDeleteMode: (id: number) => Promise<void>;
  onPatchSettings: (updates: Partial<SettingsMap>) => Promise<void>;
  onError: (message: string) => void;
}

export function StyleModesSection({
  modes,
  settings,
  onCreateMode,
  onUpdateMode,
  onDeleteMode,
  onPatchSettings,
  onError,
}: StyleModesSectionProps) {
  const [activeCategory, setActiveCategory] = useState<string>(CANONICAL_CATEGORIES[0]);
  const [selectedModeId, setSelectedModeId] = useState<number | null>(null);
  const [isFormOpen, setIsFormOpen] = useState<boolean>(false);
  const [editingModeId, setEditingModeId] = useState<number | null>(null);
  const [draft, setDraft] = useState<ModeDraft>(() => makeEmptyDraft(CANONICAL_CATEGORIES[0]));
  const [appTokenInput, setAppTokenInput] = useState<string>('');
  const [formError, setFormError] = useState<string | null>(null);
  const [isSavingForm, setIsSavingForm] = useState<boolean>(false);
  const [busyModeId, setBusyModeId] = useState<number | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<number | null>(null);
  const [busySettingKey, setBusySettingKey] = useState<string | null>(null);

  const canonicalLower = useMemo(
    () => new Set(CANONICAL_CATEGORIES.map((c) => c.toLowerCase())),
    [],
  );

  // Any extra categories created via API/custom modes (e.g. "Documents")
  const extraCategories = useMemo(() => {
    const seen = new Set<string>();
    const extras: string[] = [];
    for (const mode of modes) {
      const cat = mode.category.trim();
      const low = cat.toLowerCase();
      if (cat && !canonicalLower.has(low) && !seen.has(low)) {
        seen.add(low);
        extras.push(cat);
      }
    }
    return extras;
  }, [modes, canonicalLower]);

  const categoryModes = useMemo(() => {
    const targetLow = activeCategory.toLowerCase();
    return modes.filter((m) => m.category.trim().toLowerCase() === targetLow);
  }, [modes, activeCategory]);

  const activePresetMode = useMemo(() => {
    if (categoryModes.length === 0) return null;
    if (selectedModeId !== null) {
      const explicit = categoryModes.find((m) => m.id === selectedModeId);
      if (explicit) return explicit;
    }
    return categoryModes.find((m) => m.enabled) ?? categoryModes[0];
  }, [categoryModes, selectedModeId]);

  const editingMode = useMemo(
    () => (editingModeId !== null ? modes.find((m) => m.id === editingModeId) ?? null : null),
    [modes, editingModeId],
  );
  const editingIsDefault = editingMode ? isDefaultMode(editingMode) : false;

  const openCreateForm = (categoryOverride?: string) => {
    const cat = categoryOverride ?? activeCategory;
    setEditingModeId(null);
    setDraft(makeEmptyDraft(cat));
    setAppTokenInput('');
    setFormError(null);
    setIsFormOpen(true);
  };

  const openEditForm = (mode: StyleModeItem) => {
    setEditingModeId(mode.id);
    setDraft({
      name: mode.name,
      category: mode.category,
      app_match: mode.app_match,
      tone: mode.tone || 'casual',
      system_prompt: mode.system_prompt,
      local_only: mode.local_only,
      enabled: mode.enabled,
    });
    setAppTokenInput('');
    setFormError(null);
    setIsFormOpen(true);
  };

  const closeForm = () => {
    setIsFormOpen(false);
    setEditingModeId(null);
    setFormError(null);
  };

  const handleAddAppToken = () => {
    const raw = appTokenInput.trim();
    if (!raw) return;
    const incoming = raw
      .split(',')
      .map((t) => t.trim())
      .filter(Boolean);
    const existing = parseAppTokens(draft.app_match);
    const seen = new Set(existing.map((t) => t.toLowerCase()));
    const merged = [...existing];
    for (const token of incoming) {
      if (!seen.has(token.toLowerCase())) {
        seen.add(token.toLowerCase());
        merged.push(token);
      }
    }
    setDraft((prev) => ({ ...prev, app_match: merged.join(',') }));
    setAppTokenInput('');
  };

  const handleRemoveAppToken = (tokenToRemove: string) => {
    const remaining = parseAppTokens(draft.app_match).filter(
      (t) => t.toLowerCase() !== tokenToRemove.toLowerCase(),
    );
    setDraft((prev) => ({ ...prev, app_match: remaining.join(',') }));
  };

  const handleSelectTonePreset = async (toneId: TonePreset['id']) => {
    if (!activePresetMode) return;
    setBusyModeId(activePresetMode.id);
    try {
      await onUpdateMode(activePresetMode.id, { tone: toneId });
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Unable to update tone preset.');
    } finally {
      setBusyModeId(null);
    }
  };

  const handleToggleModeEnabled = async (mode: StyleModeItem) => {
    setBusyModeId(mode.id);
    try {
      await onUpdateMode(mode.id, { enabled: !mode.enabled });
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Unable to toggle style mode.');
    } finally {
      setBusyModeId(null);
    }
  };

  const handleToggleModeLocalOnly = async (mode: StyleModeItem) => {
    setBusyModeId(mode.id);
    try {
      await onUpdateMode(mode.id, { local_only: !mode.local_only });
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Unable to update local-only setting.');
    } finally {
      setBusyModeId(null);
    }
  };

  const handleSaveForm = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleanName = draft.name.trim();
    const cleanCategory = draft.category.trim();
    if (!cleanName) {
      setFormError('Mode name is required.');
      return;
    }
    if (!cleanCategory) {
      setFormError('Category is required.');
      return;
    }

    setIsSavingForm(true);
    setFormError(null);
    try {
      if (editingMode) {
        const payload: StyleModeUpdateRequest = {
          app_match: draft.app_match.trim(),
          tone: draft.tone || 'casual',
          system_prompt: draft.system_prompt.trim(),
          local_only: draft.local_only,
          enabled: draft.enabled,
        };
        if (!editingIsDefault) {
          payload.name = cleanName;
          payload.category = cleanCategory;
        }
        const updated = await onUpdateMode(editingMode.id, payload);
        setSelectedModeId(updated.id);
      } else {
        const created = await onCreateMode({
          name: cleanName,
          category: cleanCategory,
          app_match: draft.app_match.trim(),
          tone: draft.tone || 'casual',
          system_prompt: draft.system_prompt.trim(),
          local_only: draft.local_only,
          enabled: draft.enabled,
        });
        setActiveCategory(created.category);
        setSelectedModeId(created.id);
      }
      closeForm();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Unable to save style mode.');
    } finally {
      setIsSavingForm(false);
    }
  };

  const handleConfirmDelete = async (id: number) => {
    setBusyModeId(id);
    try {
      await onDeleteMode(id);
      setConfirmDeleteId(null);
      if (selectedModeId === id) setSelectedModeId(null);
      if (editingModeId === id) closeForm();
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Unable to delete style mode.');
    } finally {
      setBusyModeId(null);
    }
  };

  const handleToggleCleanupSetting = async (
    key: 'filler_removal' | 'self_correction_cleanup' | 'smart_layout',
    currentValue: boolean,
  ) => {
    setBusySettingKey(key);
    try {
      await onPatchSettings({ [key]: !currentValue });
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Unable to update cleanup setting.');
    } finally {
      setBusySettingKey(null);
    }
  };

  const fillerRemoval = Boolean(settings.filler_removal ?? true);
  const selfCorrection = Boolean(settings.self_correction_cleanup ?? true);
  const smartLayout = Boolean(settings.smart_layout ?? true);

  const isAutoCleanupTab = activeCategory.toLowerCase() === 'auto cleanup';

  return (
    <section
      id="style-modes"
      data-testid="style-modes-section"
      className="space-y-5 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-5 shadow-xs sm:p-6"
    >
      {/* Section Header */}
      <div className="flex flex-col justify-between gap-4 border-b border-[var(--xo-border)] pb-4 sm:flex-row sm:items-center">
        <div className="space-y-1">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-teal-700 dark:text-teal-300">
            <Layers className="h-3.5 w-3.5" />
            <span>Situational Writing Styles</span>
          </div>
          <h2 className="font-serif text-2xl font-semibold tracking-tight text-[var(--xo-ink)]">
            Style Modes &amp; Per-App Tone Rules
          </h2>
          <p className="text-sm text-[var(--xo-ink-muted)]">
            Tailor how XoProse formats dictations per app category, or add custom per-app rules with
            local-only guarantees.
          </p>
        </div>

        <button
          type="button"
          onClick={() => openCreateForm(activeCategory)}
          data-testid="add-style-mode-btn"
          className="inline-flex shrink-0 items-center gap-2 rounded-xl bg-teal-700 px-4 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-teal-800 dark:bg-teal-500 dark:text-stone-950 dark:hover:bg-teal-400"
        >
          <Plus className="h-3.5 w-3.5" />
          <span>{isAutoCleanupTab ? 'Add Auto Cleanup Mode' : 'New Style Mode'}</span>
        </button>
      </div>

      {/* 6 Canonical Category Tabs + Any Custom Category Chips */}
      <div className="space-y-2">
        <div
          role="tablist"
          aria-label="Style mode categories"
          className="flex flex-wrap items-center gap-2"
        >
          {CANONICAL_CATEGORIES.map((category) => {
            const isActive = activeCategory.toLowerCase() === category.toLowerCase();
            const count = modes.filter(
              (m) => m.category.trim().toLowerCase() === category.toLowerCase(),
            ).length;

            return (
              <button
                key={category}
                type="button"
                role="tab"
                aria-selected={isActive}
                data-testid={`mode-tab-${slugifyTestId(category)}`}
                onClick={() => {
                  setActiveCategory(category);
                  setSelectedModeId(null);
                  setConfirmDeleteId(null);
                }}
                className={`inline-flex items-center gap-2 rounded-xl border px-3.5 py-2 text-xs font-medium transition ${
                  isActive
                    ? 'border-teal-700/40 bg-[var(--xo-accent-soft)] text-teal-900 shadow-2xs dark:border-teal-400/45 dark:text-teal-200'
                    : 'border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] text-[var(--xo-ink-muted)] hover:border-teal-700/25 hover:text-[var(--xo-ink)]'
                }`}
              >
                <span>{category}</span>
                {count > 0 && (
                  <span
                    className={`rounded-full px-1.5 py-0.5 font-mono text-[10px] ${
                      isActive
                        ? 'bg-teal-700/15 text-teal-800 dark:bg-teal-400/20 dark:text-teal-200'
                        : 'bg-[var(--xo-surface)] text-[var(--xo-ink-muted)]'
                    }`}
                  >
                    {count}
                  </span>
                )}
              </button>
            );
          })}

          {extraCategories.map((extra) => {
            const isActive = activeCategory.toLowerCase() === extra.toLowerCase();
            const count = modes.filter(
              (m) => m.category.trim().toLowerCase() === extra.toLowerCase(),
            ).length;
            return (
              <button
                key={extra}
                type="button"
                role="tab"
                aria-selected={isActive}
                data-testid={`mode-tab-custom-${slugifyTestId(extra)}`}
                onClick={() => {
                  setActiveCategory(extra);
                  setSelectedModeId(null);
                  setConfirmDeleteId(null);
                }}
                className={`inline-flex items-center gap-2 rounded-xl border px-3 py-2 text-xs font-medium transition ${
                  isActive
                    ? 'border-teal-700/40 bg-[var(--xo-accent-soft)] text-teal-900 dark:border-teal-400/45 dark:text-teal-200'
                    : 'border-dashed border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]'
                }`}
              >
                <span>{extra}</span>
                <span className="rounded-full bg-[var(--xo-surface)] px-1.5 py-0.5 font-mono text-[10px]">
                  {count}
                </span>
              </button>
            );
          })}
        </div>
      </div>

      {/* Auto Cleanup Global Rules (shown under Auto cleanup tab) */}
      {isAutoCleanupTab && (
        <div
          data-testid="auto-cleanup-global-rules"
          className="space-y-4 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] p-4 sm:p-5"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="font-serif text-lg font-semibold text-[var(--xo-ink)]">
                Global Auto Cleanup Rules
              </h3>
              <p className="text-xs text-[var(--xo-ink-muted)]">
                Deterministic local rules applied automatically across every dictation before any
                optional transform.
              </p>
            </div>

            <span
              data-testid="active-languages-preservation-badge"
              className="inline-flex items-center gap-1.5 rounded-full border border-teal-700/25 bg-[var(--xo-accent-soft)] px-3 py-1 text-xs font-medium text-teal-900 dark:border-teal-400/30 dark:text-teal-200"
            >
              <Globe className="h-3.5 w-3.5" />
              <span>English (British) + </span>
              <span dir="rtl" className="font-semibold">
                اردو
              </span>
              <span>Preserved</span>
            </span>
          </div>

          <div className="grid gap-3 md:grid-cols-3">
            {/* Filler Removal */}
            <button
              type="button"
              disabled={busySettingKey === 'filler_removal'}
              onClick={() => void handleToggleCleanupSetting('filler_removal', fillerRemoval)}
              data-testid="toggle-filler-removal"
              aria-pressed={fillerRemoval}
              className={`flex flex-col justify-between gap-3 rounded-xl border p-4 text-left transition ${
                fillerRemoval
                  ? 'border-teal-700/35 bg-[var(--xo-surface)] shadow-2xs dark:border-teal-400/35'
                  : 'border-[var(--xo-border)] bg-[var(--xo-surface)]/65 opacity-80'
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <span className="text-sm font-semibold text-[var(--xo-ink)]">
                  Remove fillers &amp; stutters
                </span>
                <span
                  className={`inline-flex h-5 w-9 shrink-0 items-center rounded-full p-0.5 transition ${
                    fillerRemoval
                      ? 'justify-end bg-teal-700 dark:bg-teal-500'
                      : 'justify-start bg-stone-300 dark:bg-stone-700'
                  }`}
                >
                  <span className="h-4 w-4 rounded-full bg-white shadow-xs" />
                </span>
              </div>
              <p className="text-xs leading-relaxed text-[var(--xo-ink-muted)]">
                Strips <span className="font-mono">um, uh, er, like, you know</span> and repeated
                stutters while keeping Urdu &amp; British phrasing intact.
              </p>
            </button>

            {/* Self Correction */}
            <button
              type="button"
              disabled={busySettingKey === 'self_correction_cleanup'}
              onClick={() =>
                void handleToggleCleanupSetting('self_correction_cleanup', selfCorrection)
              }
              data-testid="toggle-self-correction"
              aria-pressed={selfCorrection}
              className={`flex flex-col justify-between gap-3 rounded-xl border p-4 text-left transition ${
                selfCorrection
                  ? 'border-teal-700/35 bg-[var(--xo-surface)] shadow-2xs dark:border-teal-400/35'
                  : 'border-[var(--xo-border)] bg-[var(--xo-surface)]/65 opacity-80'
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <span className="text-sm font-semibold text-[var(--xo-ink)]">
                  Resolve self-corrections
                </span>
                <span
                  className={`inline-flex h-5 w-9 shrink-0 items-center rounded-full p-0.5 transition ${
                    selfCorrection
                      ? 'justify-end bg-teal-700 dark:bg-teal-500'
                      : 'justify-start bg-stone-300 dark:bg-stone-700'
                  }`}
                >
                  <span className="h-4 w-4 rounded-full bg-white shadow-xs" />
                </span>
              </div>
              <p className="text-xs leading-relaxed text-[var(--xo-ink-muted)]">
                Turns mid-sentence revisions like <em>“meet at 3, actually make it 4:30”</em> into
                clean final intent.
              </p>
            </button>

            {/* Smart Layout */}
            <button
              type="button"
              disabled={busySettingKey === 'smart_layout'}
              onClick={() => void handleToggleCleanupSetting('smart_layout', smartLayout)}
              data-testid="toggle-smart-layout"
              aria-pressed={smartLayout}
              className={`flex flex-col justify-between gap-3 rounded-xl border p-4 text-left transition ${
                smartLayout
                  ? 'border-teal-700/35 bg-[var(--xo-surface)] shadow-2xs dark:border-teal-400/35'
                  : 'border-[var(--xo-border)] bg-[var(--xo-surface)]/65 opacity-80'
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <span className="text-sm font-semibold text-[var(--xo-ink)]">
                  Smart list &amp; paragraph layout
                </span>
                <span
                  className={`inline-flex h-5 w-9 shrink-0 items-center rounded-full p-0.5 transition ${
                    smartLayout
                      ? 'justify-end bg-teal-700 dark:bg-teal-500'
                      : 'justify-start bg-stone-300 dark:bg-stone-700'
                  }`}
                >
                  <span className="h-4 w-4 rounded-full bg-white shadow-xs" />
                </span>
              </div>
              <p className="text-xs leading-relaxed text-[var(--xo-ink-muted)]">
                Formats spoken numbered cues (<em>“first…, second…”</em>) and paragraph breaks
                automatically.
              </p>
            </button>
          </div>
        </div>
      )}

      {/* Visual 3-Card Tone Presets when a mode exists in the active category */}
      {activePresetMode && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-semibold uppercase tracking-wider text-[var(--xo-ink-muted)]">
                Tone Preset for <span className="text-[var(--xo-ink)]">{activePresetMode.name}</span>
              </span>
              {activePresetMode.tone === 'technical' && (
                <span
                  data-testid="tone-technical-badge"
                  className="inline-flex items-center gap-1 rounded-full border border-teal-700/30 bg-[var(--xo-accent-soft)] px-2.5 py-0.5 text-[11px] font-medium text-teal-800 dark:border-teal-400/30 dark:text-teal-200"
                >
                  <Sparkles className="h-3 w-3" />
                  <span>Technical (Coding default)</span>
                </span>
              )}
            </div>

            {categoryModes.length > 1 && (
              <span className="text-xs text-[var(--xo-ink-muted)]">
                Click any rule card below to switch target mode
              </span>
            )}
          </div>

          <div className="grid gap-3 md:grid-cols-3" data-testid="tone-preset-cards">
            {TONE_PRESETS.map((preset) => {
              const isSelected = activePresetMode.tone === preset.id;
              const isBusy = busyModeId === activePresetMode.id;
              return (
                <button
                  key={preset.id}
                  type="button"
                  disabled={isBusy}
                  onClick={() => void handleSelectTonePreset(preset.id)}
                  data-testid={`tone-card-${preset.id}`}
                  aria-pressed={isSelected}
                  className={`flex flex-col justify-between gap-3 rounded-2xl border p-4 text-left transition ${
                    isSelected
                      ? 'border-teal-700 bg-[var(--xo-accent-soft)] shadow-xs dark:border-teal-400'
                      : 'border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] hover:border-teal-700/35 dark:hover:border-teal-400/35'
                  }`}
                >
                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-serif text-base font-semibold text-[var(--xo-ink)]">
                        {preset.title}
                      </span>
                      {isSelected ? (
                        <span className="inline-flex items-center gap-1 rounded-full bg-teal-700 px-2 py-0.5 text-[10px] font-semibold text-white dark:bg-teal-400 dark:text-stone-950">
                          <Check className="h-3 w-3" />
                          <span>Active</span>
                        </span>
                      ) : (
                        <span className="text-[11px] text-[var(--xo-ink-muted)]">Select</span>
                      )}
                    </div>
                    <p className="text-xs leading-relaxed text-[var(--xo-ink-muted)]">
                      {preset.summary}
                    </p>
                  </div>

                  <p className="rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-xs italic leading-relaxed text-[var(--xo-ink)]">
                    {preset.example}
                  </p>
                </button>
              );
            })}
          </div>
        </div>
      )}

      {/* Inline Create / Edit Style Mode Form */}
      {isFormOpen && (
        <form
          onSubmit={(e) => void handleSaveForm(e)}
          data-testid="style-mode-form"
          className="space-y-4 rounded-2xl border border-teal-700/30 bg-[var(--xo-surface-subtle)] p-4 sm:p-5 dark:border-teal-400/30"
        >
          <div className="flex items-center justify-between gap-2">
            <div>
              <h3 className="font-serif text-lg font-semibold text-[var(--xo-ink)]">
                {editingMode ? `Edit Style Mode: ${editingMode.name}` : 'Create Custom Style Mode'}
              </h3>
              {editingIsDefault && (
                <p className="text-xs text-[var(--xo-ink-muted)]">
                  Default mode name and category are protected; you can customise app matches,
                  tone, prompt, and local-only enforcement.
                </p>
              )}
            </div>
            <button
              type="button"
              onClick={closeForm}
              aria-label="Close style mode form"
              className="rounded-lg p-1 text-[var(--xo-ink-muted)] hover:bg-[var(--xo-surface)] hover:text-[var(--xo-ink)]"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          {formError && (
            <div
              role="alert"
              data-testid="style-mode-form-error"
              className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-700 dark:text-rose-300"
            >
              {formError}
            </div>
          )}

          <div className="grid gap-4 md:grid-cols-3">
            <label className="space-y-1.5 text-xs">
              <span className="font-medium text-[var(--xo-ink)]">Mode Name</span>
              <input
                type="text"
                value={draft.name}
                disabled={editingIsDefault}
                onChange={(e) => setDraft((prev) => ({ ...prev, name: e.target.value }))}
                placeholder="e.g. Legal Briefs"
                data-testid="mode-form-name"
                className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-sm text-[var(--xo-ink)] disabled:cursor-not-allowed disabled:opacity-65 focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
              />
            </label>

            <label className="space-y-1.5 text-xs">
              <span className="font-medium text-[var(--xo-ink)]">Category</span>
              <select
                value={draft.category}
                disabled={editingIsDefault}
                onChange={(e) => setDraft((prev) => ({ ...prev, category: e.target.value }))}
                data-testid="mode-form-category"
                className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-sm text-[var(--xo-ink)] disabled:cursor-not-allowed disabled:opacity-65 focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
              >
                {CANONICAL_CATEGORIES.map((cat) => (
                  <option key={cat} value={cat}>
                    {cat}
                  </option>
                ))}
                {!canonicalLower.has(draft.category.trim().toLowerCase()) && draft.category.trim() && (
                  <option value={draft.category}>{draft.category}</option>
                )}
              </select>
            </label>

            <label className="space-y-1.5 text-xs">
              <span className="font-medium text-[var(--xo-ink)]">Tone</span>
              <select
                value={draft.tone}
                onChange={(e) => setDraft((prev) => ({ ...prev, tone: e.target.value }))}
                data-testid="mode-form-tone"
                className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-sm text-[var(--xo-ink)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
              >
                <option value="formal">Formal</option>
                <option value="casual">Casual</option>
                <option value="very_casual">Very casual</option>
                <option value="technical">Technical</option>
              </select>
            </label>
          </div>

          {/* Per-App Match Chip Editor */}
          <div className="space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <span className="font-medium text-[var(--xo-ink)]">
                App Match Keywords (process/app substrings)
              </span>
              <span className="text-[var(--xo-ink-muted)]">
                Custom modes take priority over defaults for overlapping apps
              </span>
            </div>

            <div className="flex flex-wrap gap-1.5">
              {parseAppTokens(draft.app_match).map((token) => (
                <span
                  key={token}
                  className="inline-flex items-center gap-1 rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-1 font-mono text-xs text-[var(--xo-ink)]"
                >
                  <span>{token}</span>
                  <button
                    type="button"
                    onClick={() => handleRemoveAppToken(token)}
                    aria-label={`Remove app match ${token}`}
                    className="rounded-full p-0.5 text-[var(--xo-ink-muted)] hover:text-rose-600"
                  >
                    <X className="h-3 w-3" />
                  </button>
                </span>
              ))}
              {parseAppTokens(draft.app_match).length === 0 && (
                <span className="text-xs italic text-[var(--xo-ink-muted)]">
                  No app keywords yet (add e.g. slack, notion, obsidian)
                </span>
              )}
            </div>

            <div className="grid gap-2 sm:grid-cols-12">
              <div className="flex gap-2 sm:col-span-6">
                <input
                  type="text"
                  value={appTokenInput}
                  onChange={(e) => setAppTokenInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      e.preventDefault();
                      handleAddAppToken();
                    }
                  }}
                  placeholder="Add app keyword (e.g. notion, obsidian)"
                  data-testid="mode-form-app-chip-input"
                  className="flex-1 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-1.5 text-xs text-[var(--xo-ink)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
                />
                <button
                  type="button"
                  onClick={handleAddAppToken}
                  data-testid="mode-form-app-chip-add"
                  className="rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-1.5 text-xs font-medium text-[var(--xo-ink)] hover:border-teal-700/40"
                >
                  Add App
                </button>
              </div>

              <input
                type="text"
                value={draft.app_match}
                onChange={(e) => setDraft((prev) => ({ ...prev, app_match: e.target.value }))}
                placeholder="Comma-separated list: code,cursor,powershell"
                data-testid="mode-form-app-match"
                aria-label="App match comma-separated list"
                className="rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-1.5 font-mono text-xs text-[var(--xo-ink)] sm:col-span-6 focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
              />
            </div>
          </div>

          <label className="block space-y-1.5 text-xs">
            <span className="font-medium text-[var(--xo-ink)]">Style System Prompt</span>
            <textarea
              dir="auto"
              rows={3}
              value={draft.system_prompt}
              onChange={(e) => setDraft((prev) => ({ ...prev, system_prompt: e.target.value }))}
              placeholder="Describe formatting, tone, and British English / Urdu preservation rules..."
              data-testid="mode-form-system-prompt"
              className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-sm text-[var(--xo-ink)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
            />
          </label>

          <div className="flex flex-wrap items-center justify-between gap-4 pt-1">
            <div className="flex flex-wrap items-center gap-4 text-xs">
              <label className="inline-flex cursor-pointer items-center gap-2 text-[var(--xo-ink)]">
                <input
                  type="checkbox"
                  checked={draft.local_only}
                  onChange={(e) => setDraft((prev) => ({ ...prev, local_only: e.target.checked }))}
                  data-testid="mode-form-local-only"
                  className="h-4 w-4 accent-teal-700"
                />
                <span className="inline-flex items-center gap-1 font-medium">
                  <Lock className="h-3.5 w-3.5 text-teal-700 dark:text-teal-300" />
                  <span>Force 100% Local-Only for this mode</span>
                </span>
              </label>

              <label className="inline-flex cursor-pointer items-center gap-2 text-[var(--xo-ink)]">
                <input
                  type="checkbox"
                  checked={draft.enabled}
                  onChange={(e) => setDraft((prev) => ({ ...prev, enabled: e.target.checked }))}
                  data-testid="mode-form-enabled"
                  className="h-4 w-4 accent-teal-700"
                />
                <span>Enabled</span>
              </label>
            </div>

            <div className="flex items-center gap-2">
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
                data-testid="mode-form-submit"
                className="rounded-xl bg-teal-700 px-4 py-2 text-xs font-semibold text-white transition hover:bg-teal-800 disabled:opacity-50 dark:bg-teal-500 dark:text-stone-950 dark:hover:bg-teal-400"
              >
                {isSavingForm
                  ? 'Saving…'
                  : editingMode
                    ? 'Save Mode Changes'
                    : 'Create Style Mode'}
              </button>
            </div>
          </div>
        </form>
      )}

      {/* Per-App Rule Cards for Active Category */}
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--xo-ink-muted)]">
            {isAutoCleanupTab
              ? 'Custom Auto Cleanup Modes'
              : `Rules in ${activeCategory}`}
          </h3>
          <span className="text-xs text-[var(--xo-ink-muted)]">
            {categoryModes.length} {categoryModes.length === 1 ? 'mode' : 'modes'}
          </span>
        </div>

        {categoryModes.length === 0 ? (
          <div
            data-testid="mode-category-empty"
            className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-5 py-8 text-center"
          >
            <p className="text-sm font-medium text-[var(--xo-ink)]">
              {isAutoCleanupTab
                ? 'No custom Auto Cleanup modes yet'
                : `No style modes in "${activeCategory}" yet`}
            </p>
            <p className="mt-1 max-w-md text-xs text-[var(--xo-ink-muted)]">
              {isAutoCleanupTab
                ? 'Global Auto Cleanup rules above run everywhere. Create a custom Auto Cleanup mode if you want app-specific cleanup prompts.'
                : 'Add a custom style mode to define specific apps, tone, and local-only rules for this category.'}
            </p>
            <button
              type="button"
              onClick={() => openCreateForm(activeCategory)}
              className="mt-3 inline-flex items-center gap-1.5 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3.5 py-1.5 text-xs font-medium text-[var(--xo-ink)] hover:border-teal-700/40"
            >
              <Plus className="h-3.5 w-3.5" />
              <span>Create Mode</span>
            </button>
          </div>
        ) : (
          <div className="grid gap-3">
            {categoryModes.map((mode) => {
              const modeIsDefault = isDefaultMode(mode);
              const isSelectedForTone = activePresetMode?.id === mode.id;
              const appTokens = parseAppTokens(mode.app_match);
              const isConfirmingDelete = confirmDeleteId === mode.id;
              const isBusy = busyModeId === mode.id;

              return (
                <article
                  key={mode.id}
                  data-testid={`style-mode-card-${mode.id}`}
                  onClick={() => setSelectedModeId(mode.id)}
                  className={`cursor-pointer rounded-2xl border p-4 transition ${
                    isSelectedForTone
                      ? 'border-teal-700/35 bg-[var(--xo-surface)] shadow-2xs dark:border-teal-400/35'
                      : 'border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] hover:border-teal-700/25'
                  } ${!mode.enabled ? 'opacity-75' : ''}`}
                >
                  <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-start">
                    <div className="space-y-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <h4 className="font-serif text-lg font-semibold text-[var(--xo-ink)]">
                          {mode.name}
                        </h4>

                        {modeIsDefault ? (
                          <span
                            data-testid={`default-mode-badge-${mode.id}`}
                            className="inline-flex items-center gap-1 rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-2.5 py-0.5 text-[11px] font-medium text-[var(--xo-ink-muted)]"
                          >
                            <Shield className="h-3 w-3" />
                            <span>Default Mode</span>
                          </span>
                        ) : (
                          <span className="rounded-full border border-teal-700/25 bg-[var(--xo-accent-soft)] px-2.5 py-0.5 text-[11px] font-medium text-teal-800 dark:border-teal-400/25 dark:text-teal-200">
                            Custom Rule
                          </span>
                        )}

                        <span className="rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-0.5 text-[11px] font-medium text-[var(--xo-ink)]">
                          Tone: {TONE_LABELS[mode.tone] ?? mode.tone}
                        </span>

                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={(e) => {
                            e.stopPropagation();
                            void handleToggleModeLocalOnly(mode);
                          }}
                          data-testid={`mode-local-toggle-${mode.id}`}
                          className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium transition ${
                            mode.local_only
                              ? 'border-emerald-600/30 bg-emerald-600/12 text-emerald-800 dark:border-emerald-400/35 dark:text-emerald-300'
                              : 'border-[var(--xo-border)] bg-[var(--xo-surface)] text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]'
                          }`}
                        >
                          <Lock className="h-3 w-3" />
                          <span>{mode.local_only ? 'Local-Only Enforced' : 'Follows Global'}</span>
                        </button>
                      </div>

                      {/* App Match Chips */}
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="text-[11px] font-medium text-[var(--xo-ink-muted)]">
                          Apps:
                        </span>
                        {appTokens.length > 0 ? (
                          appTokens.map((token) => (
                            <span
                              key={token}
                              className="rounded-md border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2 py-0.5 font-mono text-[11px] text-[var(--xo-ink)]"
                            >
                              {token === '*' ? '* (all fallback apps)' : token}
                            </span>
                          ))
                        ) : (
                          <span className="text-xs italic text-[var(--xo-ink-muted)]">
                            No app filter set
                          </span>
                        )}
                      </div>

                      <p
                        dir="auto"
                        className="text-xs leading-relaxed text-[var(--xo-ink-muted)]"
                      >
                        {mode.system_prompt || 'Uses standard local cleanup rules.'}
                      </p>
                    </div>

                    {/* Actions */}
                    <div
                      className="flex shrink-0 flex-wrap items-center gap-2"
                      onClick={(e) => e.stopPropagation()}
                    >
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => void handleToggleModeEnabled(mode)}
                        data-testid={`mode-enabled-toggle-${mode.id}`}
                        aria-pressed={mode.enabled}
                        className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium transition ${
                          mode.enabled
                            ? 'border-teal-700/30 bg-[var(--xo-accent-soft)] text-teal-900 dark:border-teal-400/30 dark:text-teal-200'
                            : 'border-[var(--xo-border)] bg-[var(--xo-surface)] text-[var(--xo-ink-muted)]'
                        }`}
                      >
                        <span>{mode.enabled ? 'Enabled' : 'Disabled'}</span>
                      </button>

                      <button
                        type="button"
                        onClick={() => openEditForm(mode)}
                        data-testid={`edit-mode-btn-${mode.id}`}
                        className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-1.5 text-xs font-medium text-[var(--xo-ink)] hover:border-teal-700/40"
                      >
                        <Edit3 className="h-3.5 w-3.5" />
                        <span>Edit</span>
                      </button>

                      {!modeIsDefault &&
                        (isConfirmingDelete ? (
                          <div className="inline-flex items-center gap-1">
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() => void handleConfirmDelete(mode.id)}
                              data-testid={`confirm-delete-mode-${mode.id}`}
                              className="rounded-xl bg-rose-600 px-2.5 py-1.5 text-xs font-semibold text-white hover:bg-rose-700"
                            >
                              Confirm
                            </button>
                            <button
                              type="button"
                              onClick={() => setConfirmDeleteId(null)}
                              data-testid={`cancel-delete-mode-${mode.id}`}
                              className="rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-1.5 text-xs text-[var(--xo-ink-muted)]"
                            >
                              Cancel
                            </button>
                          </div>
                        ) : (
                          <button
                            type="button"
                            onClick={() => setConfirmDeleteId(mode.id)}
                            data-testid={`delete-mode-btn-${mode.id}`}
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
        )}
      </div>
    </section>
  );
}
