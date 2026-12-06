import {
  CheckCircle2,
  Database,
  Globe,
  Infinity as InfinityIcon,
  Keyboard,
  Radio,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import type {
  ConnectionState,
  DaemonStatusPayload,
  HealthResponse,
} from '../types/api';
import type { RouteDefinition } from './routes';

interface PagePlaceholderProps {
  route: RouteDefinition;
  health: HealthResponse | null;
  daemon: DaemonStatusPayload;
  connectionState: ConnectionState;
}

export function PagePlaceholder({
  route,
  health,
  daemon,
  connectionState,
}: PagePlaceholderProps) {
  const Icon = route.icon;
  const tableCount =
    route.tableKey && health?.database.tables
      ? health.database.tables[route.tableKey]
      : undefined;

  return (
    <div className="mx-auto w-full max-w-4xl space-y-6">
      {/* Editorial page header */}
      <header className="space-y-3">
        <div className="inline-flex items-center gap-2 rounded-full border border-teal-700/20 bg-teal-700/8 px-3 py-1 text-xs font-medium text-teal-800 dark:border-teal-400/25 dark:bg-teal-400/10 dark:text-teal-300">
          <Sparkles className="h-3.5 w-3.5" />
          <span>{route.phaseLabel}</span>
          <span className="opacity-45">·</span>
          <span>Shell Ready</span>
        </div>

        <div className="flex items-start gap-4">
          <div className="mt-1 flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] text-teal-700 shadow-xs dark:text-teal-300">
            <Icon className="h-5 w-5" />
          </div>
          <div>
            <h1 className="font-serif text-3xl font-semibold tracking-tight text-[var(--xo-ink)] sm:text-4xl">
              {route.title}
            </h1>
            <p className="mt-2 max-w-2xl text-sm leading-relaxed text-[var(--xo-ink-muted)] sm:text-base">
              {route.description}
            </p>
          </div>
        </div>
      </header>

      {/* Main editorial placeholder card */}
      <section className="rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-6 shadow-xs sm:p-7">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--xo-border)] pb-4">
          <div>
            <h2 className="text-sm font-semibold tracking-wide text-[var(--xo-ink)]">
              Planned for {route.phaseLabel.split('·')[0].trim()}
            </h2>
            <p className="mt-0.5 text-xs text-[var(--xo-ink-muted)]">
              Phase 4 wires the navigation shell, theme persistence, local REST APIs, and live WebSocket sync.
            </p>
          </div>
          {tableCount !== undefined && (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-3 py-1 text-xs font-medium text-[var(--xo-ink)]">
              <Database className="h-3.5 w-3.5 text-teal-700 dark:text-teal-300" />
              <span>
                SQLite <code className="font-mono">{route.tableKey}</code>: {tableCount}
              </span>
            </span>
          )}
        </div>

        <ul className="mt-5 space-y-3">
          {route.upcomingItems.map((item) => (
            <li key={item} className="flex items-start gap-3 text-sm text-[var(--xo-ink)]">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-teal-700 dark:text-teal-400" />
              <span>{item}</span>
            </li>
          ))}
        </ul>

        <div className="mt-6 flex flex-wrap items-center gap-2 border-t border-[var(--xo-border)] pt-4">
          <span className="text-xs font-medium text-[var(--xo-ink-muted)]">
            Backed by local endpoints:
          </span>
          {route.apiEndpoints.map((ep) => (
            <code
              key={ep}
              className="rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-2.5 py-1 font-mono text-[11px] text-[var(--xo-ink)]"
            >
              {ep}
            </code>
          ))}
        </div>
      </section>

      {/* Compact live shell readiness strip */}
      <section className="grid gap-4 sm:grid-cols-3">
        <div className="rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-4">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-teal-700 dark:text-teal-400">
            <InfinityIcon className="h-4 w-4" />
            <span>Usage Plan</span>
          </div>
          <p className="mt-2 font-serif text-xl font-semibold text-[var(--xo-ink)]">
            Unlimited
          </p>
          <p className="mt-1 text-xs text-[var(--xo-ink-muted)]">
            {daemon.local_only_mode
              ? '100% Local-Only Whisper'
              : `${daemon.engine.charAt(0).toUpperCase() + daemon.engine.slice(1)} (${daemon.local_whisper_model}) · Zero word caps`}
          </p>
        </div>

        <div className="rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-4">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-teal-700 dark:text-teal-400">
            <Radio className="h-4 w-4" />
            <span>Daemon Sync</span>
          </div>
          <p className="mt-2 font-serif text-xl font-semibold capitalize text-[var(--xo-ink)]">
            {daemon.status}
          </p>
          <p className="mt-1 text-xs text-[var(--xo-ink-muted)]">
            WebSocket:{' '}
            <span className="font-medium capitalize text-[var(--xo-ink)]">
              {connectionState}
            </span>
            {daemon.context_badge ? ` · ${daemon.context_badge}` : ''}
          </p>
        </div>

        <div className="rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-4">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-teal-700 dark:text-teal-400">
            <ShieldCheck className="h-4 w-4" />
            <span>Local Context</span>
          </div>
          <div className="mt-2 flex items-center gap-2 text-sm font-medium text-[var(--xo-ink)]">
            <Keyboard className="h-4 w-4 text-[var(--xo-ink-muted)]" />
            <span className="font-mono text-xs">{daemon.hotkey}</span>
          </div>
          <div className="mt-1.5 flex items-center gap-1.5 text-xs text-[var(--xo-ink-muted)]">
            <Globe className="h-3.5 w-3.5 text-teal-700 dark:text-teal-400" />
            <span>{daemon.languages.join(' · ')}</span>
          </div>
        </div>
      </section>
    </div>
  );
}
