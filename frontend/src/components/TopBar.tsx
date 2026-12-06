import {
  Menu,
  Mic,
  Moon,
  RefreshCw,
  Square,
  Sun,
  Wifi,
  WifiOff,
  X,
} from 'lucide-react';
import type { RouteDefinition } from '../pages/routes';
import type { ConnectionState, DaemonStatusPayload } from '../types/api';

interface TopBarProps {
  route: RouteDefinition;
  daemon: DaemonStatusPayload;
  connectionState: ConnectionState;
  isDark: boolean;
  onToggleTheme: () => void;
  onOpenMobileMenu: () => void;
  onStartDictation: () => void;
  onStopDictation: () => void;
  onCancelDictation: () => void;
  onReconnect: () => void;
}

const DEFAULT_BARS = [0.22, 0.4, 0.58, 0.75, 0.9, 0.75, 0.58, 0.4, 0.22];

export function TopBar({
  route,
  daemon,
  connectionState,
  isDark,
  onToggleTheme,
  onOpenMobileMenu,
  onStartDictation,
  onStopDictation,
  onCancelDictation,
  onReconnect,
}: TopBarProps) {
  const isRecording = daemon.status === 'recording';
  const isProcessing = daemon.status === 'processing';
  const hasLiveLevels = daemon.audio_levels.some((v) => v > 0.02);
  const bars = hasLiveLevels ? daemon.audio_levels : DEFAULT_BARS;

  return (
    <header className="xo-glass-header sticky top-0 z-20 flex h-14 shrink-0 items-center justify-between gap-3 px-4 sm:px-6">
      {/* Left: Mobile menu + subtle route breadcrumb */}
      <div className="flex min-w-0 items-center gap-2.5">
        <button
          type="button"
          onClick={onOpenMobileMenu}
          aria-label="Open navigation menu"
          className="xo-pressable inline-flex h-8 w-8 items-center justify-center rounded-lg text-[var(--xo-ink)] hover:bg-[var(--xo-surface-hover)] md:hidden"
        >
          <Menu className="h-4 w-4" />
        </button>

        <div className="hidden items-center gap-2 text-xs sm:flex">
          <span className="font-medium text-[var(--xo-ink-secondary)]">{route.label}</span>
          <span aria-hidden="true" className="text-[var(--xo-ink-muted)]/50">·</span>
          <span className="font-mono text-[11px] text-[var(--xo-ink-muted)]">{daemon.hotkey}</span>
        </div>
      </div>

      {/* Right: Live daemon pill + WS sync indicator + Theme toggle */}
      <div className="flex items-center gap-2 sm:gap-2.5">
        {/* Live recording / processing state pill */}
        <div
          data-testid="daemon-status-pill"
          className={`inline-flex items-center gap-2 rounded-full border px-3 py-1.5 text-xs font-medium transition ${
            isRecording
              ? 'border-stone-800 bg-[#121316] text-white shadow-sm'
              : isProcessing
                ? 'border-teal-700/40 bg-[#142023] text-teal-200 shadow-sm'
                : 'border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] text-[var(--xo-ink)]'
          }`}
        >
          {isRecording ? (
            <>
              <button
                type="button"
                onClick={onCancelDictation}
                title="Cancel dictation"
                aria-label="Cancel dictation"
                className="flex h-5 w-5 items-center justify-center rounded-full bg-white/12 text-stone-200 transition hover:bg-white/25"
              >
                <X className="h-3 w-3" />
              </button>

              <span className="flex h-4 items-center gap-[2px]" aria-hidden="true">
                {bars.slice(0, 9).map((level, idx) => (
                  <span
                    key={idx}
                    className="w-[2.5px] rounded-full bg-white transition-all duration-100"
                    style={{ height: `${Math.max(4, Math.round(level * 15))}px` }}
                  />
                ))}
              </span>

              <span className="hidden sm:inline">Recording</span>

              <button
                type="button"
                onClick={onStopDictation}
                title="Stop dictation"
                aria-label="Stop dictation"
                className="flex h-5 w-5 items-center justify-center rounded-full bg-white text-stone-950 transition hover:bg-stone-200"
              >
                <Square className="h-2.5 w-2.5 fill-current" />
              </button>
            </>
          ) : isProcessing ? (
            <>
              <span className="flex h-4 items-center gap-[2px]" aria-hidden="true">
                {DEFAULT_BARS.slice(0, 7).map((level, idx) => (
                  <span
                    key={idx}
                    className="xo-bar-shimmer w-[2.5px] rounded-full bg-teal-300"
                    style={{
                      height: `${Math.max(4, Math.round(level * 14))}px`,
                      animationDelay: `${idx * 90}ms`,
                    }}
                  />
                ))}
              </span>
              <span>Processing…</span>
            </>
          ) : (
            <>
              <span className="h-2 w-2 rounded-full bg-teal-600 dark:bg-teal-400" />
              <span className="hidden sm:inline">Idle</span>
              <button
                type="button"
                onClick={onStartDictation}
                title="Test dictation state"
                aria-label="Start dictation"
                className="inline-flex items-center gap-1 rounded-full bg-teal-700 px-2 py-0.5 text-[11px] font-medium text-white transition hover:bg-teal-800 dark:bg-teal-500 dark:text-stone-950 dark:hover:bg-teal-400"
              >
                <Mic className="h-3 w-3" />
                <span className="hidden md:inline">Dictate</span>
              </button>
            </>
          )}
        </div>

        {/* Active context badge chip when present */}
        {daemon.context_badge && (
          <span
            data-testid="context-badge"
            title={daemon.context_badge}
            className="hidden max-w-[220px] items-center truncate rounded-full border border-teal-700/20 bg-teal-700/8 px-2.5 py-1 text-[11px] font-medium text-teal-800 dark:border-teal-400/25 dark:bg-teal-400/10 dark:text-teal-300 md:inline-flex"
          >
            {daemon.context_badge}
          </span>
        )}

        {/* WebSocket connection status */}
        <button
          type="button"
          onClick={connectionState !== 'connected' ? onReconnect : undefined}
          data-testid="ws-status-badge"
          title={
            connectionState === 'connected'
              ? 'Live WebSocket sync connected (/ws)'
              : 'Click to reconnect WebSocket (/ws)'
          }
          className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1.5 text-xs font-medium transition ${
            connectionState === 'connected'
              ? 'cursor-default border-emerald-600/25 bg-emerald-600/10 text-emerald-800 dark:border-emerald-400/25 dark:bg-emerald-400/10 dark:text-emerald-300'
              : connectionState === 'reconnecting' || connectionState === 'connecting'
                ? 'cursor-pointer border-amber-600/25 bg-amber-500/10 text-amber-800 dark:border-amber-400/25 dark:text-amber-300'
                : 'cursor-pointer border-rose-600/25 bg-rose-500/10 text-rose-700 dark:border-rose-400/25 dark:text-rose-300'
          }`}
        >
          {connectionState === 'connected' ? (
            <Wifi className="h-3.5 w-3.5" />
          ) : connectionState === 'reconnecting' || connectionState === 'connecting' ? (
            <RefreshCw className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <WifiOff className="h-3.5 w-3.5" />
          )}
          <span className="hidden sm:inline">
            {connectionState === 'connected'
              ? 'Live Sync'
              : connectionState === 'reconnecting'
                ? 'Reconnecting'
                : connectionState === 'connecting'
                  ? 'Connecting'
                  : 'Offline'}
          </span>
        </button>

        {/* Theme toggle button */}
        <button
          type="button"
          onClick={onToggleTheme}
          data-testid="theme-toggle"
          aria-label={isDark ? 'Switch to Warm Editorial Light theme' : 'Switch to Dark Mode theme'}
          title={isDark ? 'Warm Editorial Light' : 'Dark Mode'}
          className="inline-flex h-9 w-9 items-center justify-center rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface)] text-[var(--xo-ink)] transition hover:bg-[var(--xo-surface-subtle)]"
        >
          {isDark ? <Sun className="h-4 w-4 text-amber-400" /> : <Moon className="h-4 w-4 text-teal-700" />}
        </button>
      </div>
    </header>
  );
}
