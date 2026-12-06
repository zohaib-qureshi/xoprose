import { useState } from 'react';
import {
  CheckCircle2,
  Download,
  Loader2,
  Package,
  ShieldCheck,
  Upload,
} from 'lucide-react';
import { api } from '../../lib/api';
import type { ContextPackImportRequest, ContextPackImportResponse } from '../../types/api';

export interface ContextPackSectionProps {
  onDataImported: (toastMessage: string) => void;
  onError: (message: string) => void;
}

export function ContextPackSection({ onDataImported, onError }: ContextPackSectionProps) {
  // Export options
  const [exportScope, setExportScope] = useState<'all' | 'personal' | 'shared'>('all');
  const [packName, setPackName] = useState<string>('XoProse Context Pack');
  const [includeModes, setIncludeModes] = useState<boolean>(true);
  const [includeTransforms, setIncludeTransforms] = useState<boolean>(true);
  const [isExporting, setIsExporting] = useState<boolean>(false);

  // Import options
  const [overwriteExisting, setOverwriteExisting] = useState<boolean>(false);
  const [isImporting, setIsImporting] = useState<boolean>(false);
  const [importResult, setImportResult] = useState<ContextPackImportResponse | null>(null);

  const handleExportPack = async () => {
    setIsExporting(true);
    try {
      const data = await api.exportContextPack({
        scope: exportScope,
        include_modes: includeModes,
        include_transforms: includeTransforms,
        name: packName.trim() || 'XoProse Context Pack',
      });

      const blob = new Blob([JSON.stringify(data, null, 2)], {
        type: 'application/json;charset=utf-8',
      });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = 'xoprose-context-pack.json';
      document.body.appendChild(anchor);
      anchor.click();
      document.body.removeChild(anchor);
      URL.revokeObjectURL(url);

      onDataImported(
        `Exported Context Pack (${data.dictionary.length} terms, ${data.snippets.length} snippets, ${data.modes.length} modes, ${data.transforms.length} transforms).`,
      );
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Unable to export Context Pack.');
    } finally {
      setIsExporting(false);
    }
  };

  const handleImportFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    setIsImporting(true);
    setImportResult(null);
    try {
      const rawText = await file.text();
      let parsed: unknown;
      try {
        parsed = JSON.parse(rawText);
      } catch {
        throw new Error('Selected file is not valid JSON.');
      }

      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
        throw new Error('Context Pack JSON must be an object containing dictionary, snippets, modes, or transforms.');
      }

      const obj = parsed as Record<string, unknown>;
      const payload: ContextPackImportRequest = {
        dictionary: Array.isArray(obj.dictionary)
          ? (obj.dictionary as ContextPackImportRequest['dictionary'])
          : [],
        snippets: Array.isArray(obj.snippets)
          ? (obj.snippets as ContextPackImportRequest['snippets'])
          : [],
        modes: Array.isArray(obj.modes)
          ? (obj.modes as ContextPackImportRequest['modes'])
          : [],
        transforms: Array.isArray(obj.transforms)
          ? (obj.transforms as ContextPackImportRequest['transforms'])
          : [],
        overwrite_existing: overwriteExisting,
        include_dictionary: true,
        include_snippets: true,
        include_modes: true,
        include_transforms: true,
      };

      const res = await api.importContextPack(payload);
      setImportResult(res);
      onDataImported(
        `Context Pack imported: ${res.total_imported} added, ${res.total_updated} updated, ${res.total_skipped} skipped.`,
      );
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Unable to import Context Pack.');
    } finally {
      setIsImporting(false);
      e.target.value = '';
    }
  };

  return (
    <section
      id="context-packs"
      data-testid="context-pack-section"
      className="space-y-5 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-5 shadow-xs sm:p-6"
    >
      {/* Header */}
      <div className="flex flex-col justify-between gap-4 border-b border-[var(--xo-border)] pb-4 sm:flex-row sm:items-center">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-teal-700 dark:text-teal-300">
              <Package className="h-3.5 w-3.5" />
              <span>Team &amp; Device Sharing</span>
            </span>
            <span className="inline-flex items-center gap-1 rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-2.5 py-0.5 text-[10px] font-medium text-[var(--xo-ink-muted)]">
              <ShieldCheck className="h-3 w-3 text-teal-700 dark:text-teal-300" />
              <span>No API keys or private history included</span>
            </span>
          </div>
          <h2 className="font-serif text-2xl font-semibold tracking-tight text-[var(--xo-ink)]">
            Shareable Context Packs
          </h2>
          <p className="text-sm text-[var(--xo-ink-muted)]">
            Bundle your Dictionary, Snippets, Style Modes, and Transforms into a clean{' '}
            <code className="font-mono text-xs">.json</code> file for teammates or another machine.
          </p>
        </div>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        {/* Export Card */}
        <div className="flex flex-col justify-between gap-4 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] p-4">
          <div className="space-y-3">
            <h3 className="font-serif text-lg font-semibold text-[var(--xo-ink)]">
              Export Context Pack
            </h3>

            <div className="grid gap-2.5 sm:grid-cols-2">
              <label className="space-y-1 text-xs">
                <span className="font-medium text-[var(--xo-ink)]">Scope</span>
                <select
                  value={exportScope}
                  onChange={(e) =>
                    setExportScope(
                      e.target.value === 'personal' || e.target.value === 'shared'
                        ? e.target.value
                        : 'all',
                    )
                  }
                  data-testid="context-pack-export-scope"
                  className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-xs text-[var(--xo-ink)]"
                >
                  <option value="all">All (Personal + Shared)</option>
                  <option value="personal">Personal only</option>
                  <option value="shared">Shared only</option>
                </select>
              </label>

              <label className="space-y-1 text-xs">
                <span className="font-medium text-[var(--xo-ink)]">Pack Name</span>
                <input
                  type="text"
                  value={packName}
                  onChange={(e) => setPackName(e.target.value)}
                  data-testid="context-pack-export-name"
                  className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-xs text-[var(--xo-ink)]"
                />
              </label>
            </div>

            <div className="flex flex-wrap items-center gap-4 text-xs text-[var(--xo-ink)]">
              <label className="inline-flex cursor-pointer items-center gap-2">
                <input
                  type="checkbox"
                  checked={includeModes}
                  onChange={(e) => setIncludeModes(e.target.checked)}
                  data-testid="context-pack-include-modes"
                  className="h-4 w-4 accent-teal-700"
                />
                <span>Include Style Modes</span>
              </label>

              <label className="inline-flex cursor-pointer items-center gap-2">
                <input
                  type="checkbox"
                  checked={includeTransforms}
                  onChange={(e) => setIncludeTransforms(e.target.checked)}
                  data-testid="context-pack-include-transforms"
                  className="h-4 w-4 accent-teal-700"
                />
                <span>Include Transforms</span>
              </label>
            </div>
          </div>

          <button
            type="button"
            disabled={isExporting}
            onClick={() => void handleExportPack()}
            data-testid="context-pack-export-btn"
            className="inline-flex items-center justify-center gap-2 rounded-xl bg-teal-700 px-4 py-2 text-xs font-semibold text-white transition hover:bg-teal-800 disabled:opacity-50 dark:bg-teal-500 dark:text-stone-950 dark:hover:bg-teal-400"
          >
            {isExporting ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Download className="h-3.5 w-3.5" />
            )}
            <span>{isExporting ? 'Exporting…' : 'Export .json'}</span>
          </button>
        </div>

        {/* Import Card */}
        <div className="flex flex-col justify-between gap-4 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] p-4">
          <div className="space-y-3">
            <h3 className="font-serif text-lg font-semibold text-[var(--xo-ink)]">
              Import Context Pack
            </h3>
            <p className="text-xs leading-relaxed text-[var(--xo-ink-muted)]">
              Upload a <code className="font-mono">.json</code> Context Pack exported from XoProse.
              Existing entries are safely skipped unless overwrite is enabled.
            </p>

            <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-[var(--xo-ink)]">
              <input
                type="checkbox"
                checked={overwriteExisting}
                onChange={(e) => setOverwriteExisting(e.target.checked)}
                data-testid="context-pack-overwrite-checkbox"
                className="h-4 w-4 accent-teal-700"
              />
              <span>Overwrite matching Snippets, Modes &amp; Transforms</span>
            </label>
          </div>

          <label
            data-testid="context-pack-import-label"
            className={`inline-flex cursor-pointer items-center justify-center gap-2 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-4 py-2 text-xs font-semibold text-[var(--xo-ink)] transition hover:border-teal-700/40 ${
              isImporting ? 'pointer-events-none opacity-60' : ''
            }`}
          >
            {isImporting ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Upload className="h-3.5 w-3.5 text-teal-700 dark:text-teal-300" />
            )}
            <span>{isImporting ? 'Importing…' : 'Import .json'}</span>
            <input
              type="file"
              accept=".json,application/json"
              disabled={isImporting}
              onChange={(e) => void handleImportFile(e)}
              data-testid="context-pack-import-input"
              className="hidden"
            />
          </label>
        </div>
      </div>

      {/* Import Result Summary */}
      {importResult && (
        <div
          data-testid="context-pack-import-summary"
          className="space-y-2 rounded-2xl border border-teal-700/30 bg-[var(--xo-accent-soft)] p-4 text-xs text-teal-900 dark:border-teal-400/30 dark:text-teal-200"
        >
          <div className="flex items-center gap-2 font-semibold">
            <CheckCircle2 className="h-4 w-4 shrink-0" />
            <span>
              Pack applied: {importResult.total_imported} imported · {importResult.total_updated}{' '}
              updated · {importResult.total_skipped} skipped
            </span>
          </div>
          <p className="opacity-85">
            Dictionary: +{importResult.imported.dictionary} · Snippets: +
            {importResult.imported.snippets} (↻{importResult.updated.snippets}) · Modes: +
            {importResult.imported.modes} (↻{importResult.updated.modes}) · Transforms: +
            {importResult.imported.transforms} (↻{importResult.updated.transforms})
          </p>
          {importResult.warnings.length > 0 && (
            <p className="rounded-lg bg-[var(--xo-surface)]/70 px-2.5 py-1.5 text-amber-800 dark:text-amber-200">
              Warnings: {importResult.warnings.join(' · ')}
            </p>
          )}
        </div>
      )}
    </section>
  );
}
