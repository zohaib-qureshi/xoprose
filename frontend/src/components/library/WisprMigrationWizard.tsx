import { useState } from 'react';
import {
  AlertTriangle,
  ArrowRightLeft,
  CheckCircle2,
  Database,
  FileSpreadsheet,
  FolderSearch,
  Loader2,
  Lock,
  Sparkles,
  Upload,
  Wand2,
} from 'lucide-react';
import { api } from '../../lib/api';
import type {
  BootstrapStyleResponse,
  DictionaryBulkImportResponse,
  SnippetBulkImportResponse,
  WisprImportApplyResponse,
  WisprImportPreviewResponse,
} from '../../types/api';

type WizardTab = 'wispr' | 'bulk' | 'bootstrap';
type BulkTarget = 'dictionary' | 'snippets';
type BulkFormat = 'auto' | 'csv' | 'json' | 'lines';
type ScopeChoice = 'personal' | 'shared';

const CATEGORY_OPTIONS = [
  'Email',
  'Work Messages',
  'Personal Messages',
  'Documents',
  'Coding / AI Prompts',
  'Other',
] as const;

export interface WisprMigrationWizardProps {
  onDataImported: (toastMessage: string) => void;
  onError: (message: string) => void;
}

export function WisprMigrationWizard({
  onDataImported,
  onError,
}: WisprMigrationWizardProps) {
  const [activeTab, setActiveTab] = useState<WizardTab>('wispr');

  // Tab 1: 1-Click Read-Only Wispr Flow
  const [customPath, setCustomPath] = useState<string>('');
  const [isScanningWispr, setIsScanningWispr] = useState<boolean>(false);
  const [isApplyingWispr, setIsApplyingWispr] = useState<boolean>(false);
  const [wisprPreview, setWisprPreview] = useState<WisprImportPreviewResponse | null>(null);
  const [wisprResult, setWisprResult] = useState<WisprImportApplyResponse | null>(null);
  const [includeDictionary, setIncludeDictionary] = useState<boolean>(true);
  const [includeSnippets, setIncludeSnippets] = useState<boolean>(true);
  const [includeTransforms, setIncludeTransforms] = useState<boolean>(true);
  const [includeScratchpad, setIncludeScratchpad] = useState<boolean>(true);
  const [includeHistory, setIncludeHistory] = useState<boolean>(true);

  // Tab 2: Smart Paste / CSV / JSON
  const [bulkTarget, setBulkTarget] = useState<BulkTarget>('dictionary');
  const [bulkScope, setBulkScope] = useState<ScopeChoice>('personal');
  const [bulkFormat, setBulkFormat] = useState<BulkFormat>('auto');
  const [bulkText, setBulkText] = useState<string>('');
  const [isPreviewingBulk, setIsPreviewingBulk] = useState<boolean>(false);
  const [isImportingBulk, setIsImportingBulk] = useState<boolean>(false);
  const [bulkDictResult, setBulkDictResult] = useState<DictionaryBulkImportResponse | null>(null);
  const [bulkSnippetResult, setBulkSnippetResult] = useState<SnippetBulkImportResponse | null>(
    null,
  );

  // Tab 3: Bootstrap My Style
  const [samplesText, setSamplesText] = useState<string>('');
  const [targetCategory, setTargetCategory] = useState<string>('Email');
  const [bootstrapModeName, setBootstrapModeName] = useState<string>('');
  const [isAnalysingStyle, setIsAnalysingStyle] = useState<boolean>(false);
  const [isApplyingDictFromStyle, setIsApplyingDictFromStyle] = useState<boolean>(false);
  const [isApplyingModeFromStyle, setIsApplyingModeFromStyle] = useState<boolean>(false);
  const [bootstrapResult, setBootstrapResult] = useState<BootstrapStyleResponse | null>(null);

  const buildWisprPathPayload = () => {
    const trimmed = customPath.trim();
    if (!trimmed) return {};
    if (/\.(sqlite3?|db)$/i.test(trimmed)) {
      return { db_path: trimmed };
    }
    return { wispr_dir: trimmed };
  };

  const handleScanWispr = async () => {
    setIsScanningWispr(true);
    setWisprResult(null);
    try {
      const res = await api.previewWisprImport({
        ...buildWisprPathPayload(),
        max_history: 500,
      });
      setWisprPreview(res);
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Unable to scan Wispr Flow directory.');
    } finally {
      setIsScanningWispr(false);
    }
  };

  const handleApplyWispr = async () => {
    setIsApplyingWispr(true);
    try {
      const res = await api.applyWisprImport({
        ...buildWisprPathPayload(),
        include_dictionary: includeDictionary,
        include_snippets: includeSnippets,
        include_transforms: includeTransforms,
        include_scratchpad: includeScratchpad,
        include_history: includeHistory,
        max_history: 500,
      });
      setWisprResult(res);
      onDataImported(
        `Wispr Flow import finished: ${res.total_imported} imported, ${res.total_skipped} duplicates skipped.`,
      );
      // Refresh preview counts so badges reflect imported items
      try {
        const refreshed = await api.previewWisprImport({
          ...buildWisprPathPayload(),
          max_history: 500,
        });
        setWisprPreview(refreshed);
      } catch {
        // Ignore follow-up preview refresh errors
      }
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Unable to apply Wispr Flow import.');
    } finally {
      setIsApplyingWispr(false);
    }
  };

  const handleBulkFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const text = await file.text();
      setBulkText(text);
      if (file.name.toLowerCase().endsWith('.json')) {
        setBulkFormat('json');
      } else if (file.name.toLowerCase().endsWith('.csv')) {
        setBulkFormat('csv');
      }
      setBulkDictResult(null);
      setBulkSnippetResult(null);
    } catch {
      onError('Could not read the selected file.');
    } finally {
      e.target.value = '';
    }
  };

  const handleBulkAction = async (dryRun: boolean) => {
    if (!bulkText.trim()) {
      onError('Paste terms or upload a .txt / .csv / .json file first.');
      return;
    }

    if (dryRun) {
      setIsPreviewingBulk(true);
    } else {
      setIsImportingBulk(true);
    }

    try {
      if (bulkTarget === 'dictionary') {
        const res = await api.bulkImportDictionary({
          raw_text: bulkText,
          format: bulkFormat,
          default_scope: bulkScope,
          dry_run: dryRun,
        });
        setBulkDictResult(res);
        setBulkSnippetResult(null);
        if (!dryRun) {
          onDataImported(
            `Imported ${res.imported} dictionary term${res.imported === 1 ? '' : 's'} (${res.skipped_duplicates} duplicates skipped).`,
          );
        }
      } else {
        const res = await api.bulkImportSnippets({
          raw_text: bulkText,
          format: bulkFormat,
          default_scope: bulkScope,
          dry_run: dryRun,
        });
        setBulkSnippetResult(res);
        setBulkDictResult(null);
        if (!dryRun) {
          onDataImported(
            `Imported ${res.imported} snippet${res.imported === 1 ? '' : 's'} (${res.skipped_duplicates} duplicates skipped).`,
          );
        }
      }
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Bulk import failed.');
    } finally {
      setIsPreviewingBulk(false);
      setIsImportingBulk(false);
    }
  };

  const handleBootstrapAnalyse = async (options?: {
    applyDictionary?: boolean;
    applyMode?: boolean;
  }) => {
    if (!samplesText.trim()) {
      onError('Paste at least one email, message, or note sample to analyse.');
      return;
    }

    const applyDict = Boolean(options?.applyDictionary);
    const applyMode = Boolean(options?.applyMode);

    if (applyDict) setIsApplyingDictFromStyle(true);
    else if (applyMode) setIsApplyingModeFromStyle(true);
    else setIsAnalysingStyle(true);

    try {
      const res = await api.bootstrapStyle({
        samples_text: samplesText,
        target_category: targetCategory,
        mode_name: bootstrapModeName.trim() || null,
        apply_dictionary: applyDict,
        apply_mode: applyMode,
      });
      setBootstrapResult(res);

      if (applyDict) {
        onDataImported(
          `Bootstrapped ${res.applied_dictionary_count} term${res.applied_dictionary_count === 1 ? '' : 's'} into your Dictionary.`,
        );
      } else if (applyMode && res.applied_mode) {
        onDataImported(
          `Applied writing style guidance to mode "${res.applied_mode.name}" (${res.applied_mode.tone}).`,
        );
      }
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Unable to analyse writing style.');
    } finally {
      setIsAnalysingStyle(false);
      setIsApplyingDictFromStyle(false);
      setIsApplyingModeFromStyle(false);
    }
  };

  const wisprCategories = wisprPreview
    ? [
        {
          key: 'dictionary',
          label: 'Dictionary',
          checked: includeDictionary,
          setChecked: setIncludeDictionary,
          preview: wisprPreview.categories.dictionary,
        },
        {
          key: 'snippets',
          label: 'Snippets',
          checked: includeSnippets,
          setChecked: setIncludeSnippets,
          preview: wisprPreview.categories.snippets,
        },
        {
          key: 'transforms',
          label: 'Transforms (Polish)',
          checked: includeTransforms,
          setChecked: setIncludeTransforms,
          preview: wisprPreview.categories.transforms,
        },
        {
          key: 'scratchpad',
          label: 'Scratchpad (Notes)',
          checked: includeScratchpad,
          setChecked: setIncludeScratchpad,
          preview: wisprPreview.categories.scratchpad,
        },
        {
          key: 'history',
          label: 'History & Stats',
          checked: includeHistory,
          setChecked: setIncludeHistory,
          preview: wisprPreview.categories.history,
        },
      ]
    : [];

  const activeBulkResult = bulkDictResult ?? bulkSnippetResult;

  return (
    <section
      id="wispr-migration"
      data-testid="wispr-migration-wizard"
      className="space-y-5 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-5 shadow-xs sm:p-6"
    >
      {/* Header */}
      <div className="flex flex-col justify-between gap-4 border-b border-[var(--xo-border)] pb-4 sm:flex-row sm:items-center">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-teal-700 dark:text-teal-300">
              <ArrowRightLeft className="h-3.5 w-3.5" />
              <span>Migration &amp; Onboarding</span>
            </span>
            <span
              data-testid="wispr-readonly-badge"
              className="inline-flex items-center gap-1 rounded-full border border-teal-700/25 bg-[var(--xo-accent-soft)] px-2.5 py-0.5 font-mono text-[10px] font-semibold text-teal-900 dark:border-teal-400/25 dark:text-teal-200"
            >
              <Lock className="h-2.5 w-2.5" />
              <span>?mode=ro · Read-Only Safe</span>
            </span>
          </div>
          <h2 className="font-serif text-2xl font-semibold tracking-tight text-[var(--xo-ink)]">
            1-Click Migrate from Wispr Flow &amp; Smart Import
          </h2>
          <p className="text-sm text-[var(--xo-ink-muted)]">
            Import your existing vocabulary, snippets, Polish prompts, notes, and history safely
            without touching original Wispr Flow files, or bootstrap from writing samples.
          </p>
          <p className="text-xs text-[var(--xo-ink-muted)]/80">
            Data portability utility only — XoProse is an independent open-source project and is not
            affiliated with or endorsed by Wispr Flow.
          </p>
        </div>
      </div>

      {/* 3-Tab Switcher */}
      <div
        role="tablist"
        aria-label="Migration options"
        className="flex flex-wrap gap-2 border-b border-[var(--xo-border)] pb-3"
      >
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'wispr'}
          onClick={() => setActiveTab('wispr')}
          data-testid="wizard-tab-wispr"
          className={`inline-flex items-center gap-1.5 rounded-xl border px-3.5 py-2 text-xs font-medium transition ${
            activeTab === 'wispr'
              ? 'border-teal-700/35 bg-[var(--xo-accent-soft)] text-teal-900 dark:border-teal-400/35 dark:text-teal-200'
              : 'border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]'
          }`}
        >
          <Database className="h-3.5 w-3.5" />
          <span>1. 1-Click Read-Only Wispr Flow</span>
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'bulk'}
          onClick={() => setActiveTab('bulk')}
          data-testid="wizard-tab-bulk"
          className={`inline-flex items-center gap-1.5 rounded-xl border px-3.5 py-2 text-xs font-medium transition ${
            activeTab === 'bulk'
              ? 'border-teal-700/35 bg-[var(--xo-accent-soft)] text-teal-900 dark:border-teal-400/35 dark:text-teal-200'
              : 'border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]'
          }`}
        >
          <FileSpreadsheet className="h-3.5 w-3.5" />
          <span>2. Smart Paste / CSV / JSON</span>
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'bootstrap'}
          onClick={() => setActiveTab('bootstrap')}
          data-testid="wizard-tab-bootstrap"
          className={`inline-flex items-center gap-1.5 rounded-xl border px-3.5 py-2 text-xs font-medium transition ${
            activeTab === 'bootstrap'
              ? 'border-teal-700/35 bg-[var(--xo-accent-soft)] text-teal-900 dark:border-teal-400/35 dark:text-teal-200'
              : 'border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]'
          }`}
        >
          <Sparkles className="h-3.5 w-3.5" />
          <span>3. Bootstrap My Style</span>
        </button>
      </div>

      {/* TAB 1: Wispr Flow Read-Only */}
      {activeTab === 'wispr' && (
        <div className="space-y-4" data-testid="wizard-panel-wispr">
          <div className="flex flex-col gap-3 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] p-4 sm:flex-row sm:items-end">
            <label className="flex-1 space-y-1 text-xs">
              <span className="font-medium text-[var(--xo-ink)]">
                Wispr Flow Folder or <code className="font-mono">flow.sqlite</code> Path{' '}
                <span className="text-[var(--xo-ink-muted)]">(optional, auto-detects %APPDATA%\Wispr Flow)</span>
              </span>
              <input
                type="text"
                value={customPath}
                onChange={(e) => setCustomPath(e.target.value)}
                placeholder="Leave blank for %APPDATA%\Wispr Flow\flow.sqlite"
                data-testid="wispr-path-input"
                className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 font-mono text-xs text-[var(--xo-ink)] focus:border-teal-700 focus:outline-none dark:focus:border-teal-400"
              />
            </label>

            <button
              type="button"
              disabled={isScanningWispr}
              onClick={() => void handleScanWispr()}
              data-testid="wispr-scan-btn"
              className="inline-flex shrink-0 items-center justify-center gap-2 rounded-xl bg-teal-700 px-4 py-2 text-xs font-semibold text-white transition hover:bg-teal-800 disabled:opacity-50 dark:bg-teal-500 dark:text-stone-950 dark:hover:bg-teal-400"
            >
              {isScanningWispr ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <FolderSearch className="h-3.5 w-3.5" />
              )}
              <span>{isScanningWispr ? 'Scanning…' : 'Scan Wispr Flow'}</span>
            </button>
          </div>

          {wisprPreview && !wisprPreview.detected && (
            <div
              data-testid="wispr-not-found"
              className="space-y-3 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] p-4"
            >
              <div className="flex items-start gap-2.5 text-sm text-[var(--xo-ink)]">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600 dark:text-amber-400" />
                <div className="space-y-1">
                  <p className="font-medium">Wispr Flow database not detected</p>
                  <p className="text-xs text-[var(--xo-ink-muted)]">{wisprPreview.message}</p>
                </div>
              </div>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => setActiveTab('bulk')}
                  className="rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-1.5 text-xs font-medium text-[var(--xo-ink)] hover:border-teal-700/40"
                >
                  Use Smart Paste / CSV / JSON
                </button>
                <button
                  type="button"
                  onClick={() => setActiveTab('bootstrap')}
                  className="rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-1.5 text-xs font-medium text-[var(--xo-ink)] hover:border-teal-700/40"
                >
                  Bootstrap My Style from Samples
                </button>
              </div>
            </div>
          )}

          {wisprPreview && wisprPreview.detected && (
            <div className="space-y-4" data-testid="wispr-preview-results">
              {/* Detected Metadata */}
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-teal-700/25 bg-[var(--xo-accent-soft)] px-3.5 py-2.5 text-xs text-teal-900 dark:border-teal-400/25 dark:text-teal-200">
                <div className="flex flex-wrap items-center gap-2">
                  <CheckCircle2 className="h-4 w-4 shrink-0" />
                  <span className="font-semibold">Read-only scan complete</span>
                  {wisprPreview.tables_found.length > 0 && (
                    <span className="opacity-80">
                      · Tables: {wisprPreview.tables_found.join(', ')}
                    </span>
                  )}
                </div>
                {wisprPreview.config_summary.config_loaded &&
                  wisprPreview.config_summary.languages.length > 0 && (
                    <span className="font-mono text-[11px]">
                      Languages: {wisprPreview.config_summary.languages.join(', ')}
                    </span>
                  )}
              </div>

              {wisprPreview.warnings.length > 0 && (
                <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 px-3.5 py-2 text-xs text-amber-800 dark:text-amber-200">
                  {wisprPreview.warnings.join(' · ')}
                </div>
              )}

              {/* 5-Category Checklist */}
              <div className="grid gap-3 md:grid-cols-2">
                {wisprCategories.map((cat) => (
                  <label
                    key={cat.key}
                    data-testid={`wispr-category-${cat.key}`}
                    className="flex cursor-pointer flex-col justify-between gap-2 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] p-3.5 transition hover:border-teal-700/40"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <input
                          type="checkbox"
                          checked={cat.checked}
                          onChange={(e) => cat.setChecked(e.target.checked)}
                          data-testid={`wispr-check-${cat.key}`}
                          className="h-4 w-4 accent-teal-700"
                        />
                        <span className="text-sm font-semibold text-[var(--xo-ink)]">
                          {cat.label}
                        </span>
                      </div>

                      <div className="flex items-center gap-1.5 text-[11px]">
                        <span className="rounded-full border border-teal-700/25 bg-[var(--xo-accent-soft)] px-2 py-0.5 font-semibold text-teal-900 dark:border-teal-400/25 dark:text-teal-200">
                          {cat.preview.new_count} new
                        </span>
                        {cat.preview.duplicate_count > 0 && (
                          <span className="rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2 py-0.5 text-[var(--xo-ink-muted)]">
                            {cat.preview.duplicate_count} dup
                          </span>
                        )}
                      </div>
                    </div>

                    {cat.preview.samples.length > 0 ? (
                      <div className="space-y-1 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-2 text-[11px] text-[var(--xo-ink-muted)]">
                        {cat.preview.samples.slice(0, 2).map((sample, idx) => (
                          <div key={idx} dir="auto" className="truncate font-mono">
                            {Object.entries(sample)
                              .slice(0, 2)
                              .map(([k, v]) => `${k}: ${String(v)}`)
                              .join(' · ')}
                          </div>
                        ))}
                      </div>
                    ) : (
                      <p className="text-[11px] text-[var(--xo-ink-muted)]">
                        {cat.preview.total_found === 0
                          ? 'No entries found in this category.'
                          : `${cat.preview.total_found} total entries detected.`}
                      </p>
                    )}
                  </label>
                ))}
              </div>

              <div className="flex flex-wrap items-center justify-end gap-2">
                <button
                  type="button"
                  disabled={
                    isApplyingWispr ||
                    (!includeDictionary &&
                      !includeSnippets &&
                      !includeTransforms &&
                      !includeScratchpad &&
                      !includeHistory)
                  }
                  onClick={() => void handleApplyWispr()}
                  data-testid="wispr-apply-btn"
                  className="inline-flex items-center gap-2 rounded-xl bg-teal-700 px-4 py-2 text-xs font-semibold text-white transition hover:bg-teal-800 disabled:opacity-50 dark:bg-teal-500 dark:text-stone-950 dark:hover:bg-teal-400"
                >
                  {isApplyingWispr ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <CheckCircle2 className="h-3.5 w-3.5" />
                  )}
                  <span>{isApplyingWispr ? 'Importing…' : 'Import Selected'}</span>
                </button>
              </div>
            </div>
          )}

          {wisprResult && (
            <div
              data-testid="wispr-apply-summary"
              className="rounded-2xl border border-teal-700/30 bg-[var(--xo-accent-soft)] p-4 text-xs text-teal-900 dark:border-teal-400/30 dark:text-teal-200"
            >
              <p className="font-semibold">
                Import summary: {wisprResult.total_imported} imported · {wisprResult.total_skipped}{' '}
                duplicates skipped
              </p>
              <p className="mt-1 opacity-85">
                Dictionary: +{wisprResult.imported.dictionary} · Snippets: +
                {wisprResult.imported.snippets} · Transforms: +{wisprResult.imported.transforms} ·
                Scratchpad: +{wisprResult.imported.scratchpad} · History: +
                {wisprResult.imported.history}
              </p>
            </div>
          )}
        </div>
      )}

      {/* TAB 2: Smart Paste / CSV / JSON */}
      {activeTab === 'bulk' && (
        <div className="space-y-4" data-testid="wizard-panel-bulk">
          <div className="grid gap-3 sm:grid-cols-4">
            <label className="space-y-1 text-xs">
              <span className="font-medium text-[var(--xo-ink)]">Target Library</span>
              <select
                value={bulkTarget}
                onChange={(e) => {
                  setBulkTarget(e.target.value === 'snippets' ? 'snippets' : 'dictionary');
                  setBulkDictResult(null);
                  setBulkSnippetResult(null);
                }}
                data-testid="bulk-target-select"
                className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-3 py-2 text-xs text-[var(--xo-ink)]"
              >
                <option value="dictionary">Dictionary</option>
                <option value="snippets">Snippets</option>
              </select>
            </label>

            <label className="space-y-1 text-xs">
              <span className="font-medium text-[var(--xo-ink)]">Default Scope</span>
              <select
                value={bulkScope}
                onChange={(e) =>
                  setBulkScope(e.target.value === 'shared' ? 'shared' : 'personal')
                }
                data-testid="bulk-scope-select"
                className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-3 py-2 text-xs text-[var(--xo-ink)]"
              >
                <option value="personal">Personal</option>
                <option value="shared">Shared</option>
              </select>
            </label>

            <label className="space-y-1 text-xs">
              <span className="font-medium text-[var(--xo-ink)]">Format</span>
              <select
                value={bulkFormat}
                onChange={(e) => setBulkFormat(e.target.value as BulkFormat)}
                data-testid="bulk-format-select"
                className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-3 py-2 text-xs text-[var(--xo-ink)]"
              >
                <option value="auto">Auto-detect</option>
                <option value="csv">CSV</option>
                <option value="json">JSON</option>
                <option value="lines">Lines (Smart Paste)</option>
              </select>
            </label>

            <div className="flex items-end">
              <label className="inline-flex w-full cursor-pointer items-center justify-center gap-1.5 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-3 py-2 text-xs font-medium text-[var(--xo-ink)] transition hover:border-teal-700/40">
                <Upload className="h-3.5 w-3.5" />
                <span>Upload .txt/.csv/.json</span>
                <input
                  type="file"
                  accept=".txt,.csv,.json"
                  onChange={(e) => void handleBulkFileUpload(e)}
                  data-testid="bulk-file-input"
                  className="hidden"
                />
              </label>
            </div>
          </div>

          <textarea
            dir="auto"
            rows={6}
            value={bulkText}
            onChange={(e) => {
              setBulkText(e.target.value);
              setBulkDictResult(null);
              setBulkSnippetResult(null);
            }}
            placeholder={
              bulkTarget === 'dictionary'
                ? 'Paste lines (e.g. xo prose -> XoProse), CSV (spoken_alias,canonical), or JSON…'
                : 'Paste snippets (e.g. my sign off -> Kind regards,\\nAlex), CSV, or JSON…'
            }
            data-testid="bulk-raw-textarea"
            className="w-full rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-3.5 py-2.5 font-mono text-xs text-[var(--xo-ink)] focus:border-teal-700 focus:bg-[var(--xo-surface)] focus:outline-none dark:focus:border-teal-400"
          />

          <div className="flex flex-wrap items-center justify-end gap-2">
            <button
              type="button"
              disabled={isPreviewingBulk || isImportingBulk || !bulkText.trim()}
              onClick={() => void handleBulkAction(true)}
              data-testid="bulk-preview-btn"
              className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-3.5 py-2 text-xs font-medium text-[var(--xo-ink)] hover:border-teal-700/40 disabled:opacity-50"
            >
              {isPreviewingBulk && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              <span>Preview</span>
            </button>

            <button
              type="button"
              disabled={isPreviewingBulk || isImportingBulk || !bulkText.trim()}
              onClick={() => void handleBulkAction(false)}
              data-testid="bulk-import-btn"
              className="inline-flex items-center gap-1.5 rounded-xl bg-teal-700 px-4 py-2 text-xs font-semibold text-white transition hover:bg-teal-800 disabled:opacity-50 dark:bg-teal-500 dark:text-stone-950 dark:hover:bg-teal-400"
            >
              {isImportingBulk && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              <span>Import</span>
            </button>
          </div>

          {activeBulkResult && (
            <div
              data-testid="bulk-result-box"
              className="space-y-3 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] p-4 text-xs"
            >
              <div className="flex flex-wrap items-center gap-3 font-medium text-[var(--xo-ink)]">
                <span>
                  {activeBulkResult.dry_run ? 'Dry-run preview:' : 'Import complete:'}
                </span>
                <span className="rounded-full border border-teal-700/25 bg-[var(--xo-accent-soft)] px-2.5 py-0.5 text-teal-900 dark:border-teal-400/25 dark:text-teal-200">
                  {activeBulkResult.imported} {activeBulkResult.dry_run ? 'ready' : 'imported'}
                </span>
                <span className="text-[var(--xo-ink-muted)]">
                  {activeBulkResult.skipped_duplicates} duplicates ·{' '}
                  {activeBulkResult.skipped_invalid} invalid
                </span>
              </div>

              {activeBulkResult.warnings.length > 0 && (
                <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-amber-800 dark:text-amber-200">
                  {activeBulkResult.warnings.join(' · ')}
                </div>
              )}

              {activeBulkResult.preview_items.length > 0 && (
                <div className="max-h-44 space-y-1 overflow-y-auto rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-2.5">
                  {activeBulkResult.preview_items.slice(0, 20).map((row, idx) => (
                    <div
                      key={idx}
                      dir="auto"
                      className="flex items-center justify-between gap-2 text-[11px]"
                    >
                      <span className="truncate font-mono text-[var(--xo-ink)]">
                        {'spoken_alias' in row
                          ? `${row.spoken_alias} → ${row.canonical}`
                          : `"${row.trigger_phrase}" → ${row.content}`}
                      </span>
                      <span
                        className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] ${
                          row.duplicate
                            ? 'bg-[var(--xo-surface-subtle)] text-[var(--xo-ink-muted)]'
                            : 'bg-[var(--xo-accent-soft)] text-teal-900 dark:text-teal-200'
                        }`}
                      >
                        {row.duplicate ? 'Duplicate' : row.scope}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* TAB 3: Bootstrap My Style */}
      {activeTab === 'bootstrap' && (
        <div className="space-y-4" data-testid="wizard-panel-bootstrap">
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="space-y-1 text-xs">
              <span className="font-medium text-[var(--xo-ink)]">Target Category</span>
              <select
                value={targetCategory}
                onChange={(e) => setTargetCategory(e.target.value)}
                data-testid="bootstrap-category-select"
                className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-3 py-2 text-xs text-[var(--xo-ink)]"
              >
                {CATEGORY_OPTIONS.map((cat) => (
                  <option key={cat} value={cat}>
                    {cat}
                  </option>
                ))}
              </select>
            </label>

            <label className="space-y-1 text-xs">
              <span className="font-medium text-[var(--xo-ink)]">
                Mode Name <span className="text-[var(--xo-ink-muted)]">(optional)</span>
              </span>
              <input
                type="text"
                value={bootstrapModeName}
                onChange={(e) => setBootstrapModeName(e.target.value)}
                placeholder="Defaults to matching category mode"
                data-testid="bootstrap-mode-name"
                className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-3 py-2 text-xs text-[var(--xo-ink)]"
              />
            </label>
          </div>

          <textarea
            dir="auto"
            rows={5}
            value={samplesText}
            onChange={(e) => setSamplesText(e.target.value)}
            placeholder="Paste 2–5 representative emails, Slack messages, or notes in British English or Urdu…"
            data-testid="bootstrap-samples-textarea"
            className="w-full rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-3.5 py-2.5 text-sm text-[var(--xo-ink)] focus:border-teal-700 focus:bg-[var(--xo-surface)] focus:outline-none dark:focus:border-teal-400"
          />

          <div className="flex flex-wrap items-center justify-end gap-2">
            <button
              type="button"
              disabled={isAnalysingStyle || !samplesText.trim()}
              onClick={() => void handleBootstrapAnalyse()}
              data-testid="bootstrap-analyse-btn"
              className="inline-flex items-center gap-1.5 rounded-xl bg-teal-700 px-4 py-2 text-xs font-semibold text-white transition hover:bg-teal-800 disabled:opacity-50 dark:bg-teal-500 dark:text-stone-950 dark:hover:bg-teal-400"
            >
              {isAnalysingStyle ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Wand2 className="h-3.5 w-3.5" />
              )}
              <span>{isAnalysingStyle ? 'Analysing…' : 'Analyse Writing Style'}</span>
            </button>
          </div>

          {bootstrapResult && (
            <div
              data-testid="bootstrap-analysis-result"
              className="space-y-4 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] p-4"
            >
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="rounded-full border border-teal-700/25 bg-[var(--xo-accent-soft)] px-2.5 py-0.5 font-semibold text-teal-900 dark:border-teal-400/25 dark:text-teal-200">
                  Tone: {bootstrapResult.recommended_tone}
                </span>
                <span className="rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-0.5 text-[var(--xo-ink)]">
                  {bootstrapResult.sample_stats.word_count} words ·{' '}
                  {bootstrapResult.sample_stats.sentence_count} sentences
                </span>
                {bootstrapResult.sample_stats.british_english && (
                  <span className="rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-0.5 text-[var(--xo-ink)]">
                    British English
                  </span>
                )}
                {bootstrapResult.sample_stats.urdu_script && (
                  <span className="rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-0.5 text-[var(--xo-ink)]">
                    Urdu (<span dir="rtl">اردو</span>) detected
                  </span>
                )}
              </div>

              <div className="space-y-1">
                <p className="text-xs font-semibold text-[var(--xo-ink)]">
                  Suggested Style System Prompt ({bootstrapResult.recommended_category})
                </p>
                <p
                  dir="auto"
                  className="rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-3 text-xs leading-relaxed text-[var(--xo-ink)]"
                >
                  {bootstrapResult.suggested_system_prompt}
                </p>
              </div>

              <div className="grid gap-3 md:grid-cols-2">
                <div className="space-y-1.5">
                  <p className="text-xs font-semibold text-[var(--xo-ink)]">
                    Candidate Dictionary Terms ({bootstrapResult.dictionary_candidates.length})
                  </p>
                  <div className="max-h-36 space-y-1 overflow-y-auto rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-2.5 text-[11px]">
                    {bootstrapResult.dictionary_candidates.length === 0 ? (
                      <span className="text-[var(--xo-ink-muted)]">
                        No special proper nouns or domain terms detected.
                      </span>
                    ) : (
                      bootstrapResult.dictionary_candidates.map((cand, idx) => (
                        <div key={idx} dir="auto" className="flex items-center justify-between gap-2">
                          <span className="font-mono text-[var(--xo-ink)]">
                            {cand.spoken_alias} → {cand.canonical} ({cand.occurrences}×)
                          </span>
                          {cand.already_exists && (
                            <span className="text-[10px] text-[var(--xo-ink-muted)]">Exists</span>
                          )}
                        </div>
                      ))
                    )}
                  </div>
                </div>

                <div className="space-y-1.5">
                  <p className="text-xs font-semibold text-[var(--xo-ink)]">
                    Candidate Snippets ({bootstrapResult.snippet_candidates.length})
                  </p>
                  <div className="max-h-36 space-y-1 overflow-y-auto rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-2.5 text-[11px]">
                    {bootstrapResult.snippet_candidates.length === 0 ? (
                      <span className="text-[var(--xo-ink-muted)]">
                        No repeated sign-offs or templates detected.
                      </span>
                    ) : (
                      bootstrapResult.snippet_candidates.map((snip, idx) => (
                        <div key={idx} dir="auto" className="flex items-center justify-between gap-2">
                          <span className="truncate font-mono text-[var(--xo-ink)]">
                            “{snip.trigger_phrase}” → {snip.content}
                          </span>
                          {snip.already_exists && (
                            <span className="text-[10px] text-[var(--xo-ink-muted)]">Exists</span>
                          )}
                        </div>
                      ))
                    )}
                  </div>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-end gap-2">
                <button
                  type="button"
                  disabled={
                    isApplyingDictFromStyle ||
                    bootstrapResult.dictionary_candidates.every((c) => c.already_exists)
                  }
                  onClick={() => void handleBootstrapAnalyse({ applyDictionary: true })}
                  data-testid="bootstrap-import-terms-btn"
                  className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3.5 py-2 text-xs font-medium text-[var(--xo-ink)] hover:border-teal-700/40 disabled:opacity-50"
                >
                  {isApplyingDictFromStyle && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                  <span>Import Terms</span>
                </button>

                <button
                  type="button"
                  disabled={isApplyingModeFromStyle}
                  onClick={() => void handleBootstrapAnalyse({ applyMode: true })}
                  data-testid="bootstrap-apply-style-btn"
                  className="inline-flex items-center gap-1.5 rounded-xl bg-teal-700 px-4 py-2 text-xs font-semibold text-white transition hover:bg-teal-800 disabled:opacity-50 dark:bg-teal-500 dark:text-stone-950 dark:hover:bg-teal-400"
                >
                  {isApplyingModeFromStyle && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                  <span>Apply Style Guidance</span>
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
