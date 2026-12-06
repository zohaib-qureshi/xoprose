import { useEffect } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import {
  Infinity as InfinityIcon,
  Lock,
  PanelLeftClose,
  PanelLeftOpen,
  X,
} from 'lucide-react';
import { XoProseLogo3D } from './brand/XoProseLogo3D';
import type { PageId } from '../hooks/useRoute';
import { ROUTES, type RouteGroup } from '../pages/routes';
import type { ConnectionState, DaemonStatusPayload } from '../types/api';

interface SidebarProps {
  activePage: PageId;
  onNavigate: (page: PageId) => void;
  collapsed: boolean;
  onToggleCollapse: () => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
  daemon: DaemonStatusPayload;
  connectionState: ConnectionState;
}

const NAV_GROUPS: { id: RouteGroup; label: string }[] = [
  { id: 'workspace', label: 'Workspace' },
  { id: 'configure', label: 'Configure' },
];

export function Sidebar({
  activePage,
  onNavigate,
  collapsed,
  onToggleCollapse,
  mobileOpen,
  onCloseMobile,
  daemon,
  connectionState,
}: SidebarProps) {
  const statusDotClass =
    daemon.status === 'recording'
      ? 'bg-rose-500 animate-pulse'
      : daemon.status === 'processing'
        ? 'bg-teal-400 animate-pulse'
        : connectionState === 'connected'
          ? 'bg-emerald-500'
          : connectionState === 'disconnected'
            ? 'bg-rose-500'
            : 'bg-amber-500';

  const statusLabel =
    daemon.status === 'recording'
      ? 'Recording'
      : daemon.status === 'processing'
        ? 'Processing'
        : connectionState === 'connected'
          ? 'Ready'
          : connectionState === 'reconnecting'
            ? 'Reconnecting'
            : connectionState === 'disconnected'
              ? 'Offline'
              : 'Connecting';

  const engineLabel = daemon.local_only_mode
    ? '100% Local'
    : `${daemon.engine.charAt(0).toUpperCase() + daemon.engine.slice(1)} Local`;

  useEffect(() => {
    if (!mobileOpen) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        onCloseMobile();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [mobileOpen, onCloseMobile]);

  const handleNav = (id: PageId) => {
    onNavigate(id);
    onCloseMobile();
  };

  const renderSidebar = (isMobileDrawer: boolean) => {
    const isCollapsed = isMobileDrawer ? false : collapsed;

    return (
      <aside
        data-testid={isMobileDrawer ? 'mobile-sidebar' : 'sidebar'}
        data-collapsed={isCollapsed ? 'true' : 'false'}
        className={`flex h-full flex-col bg-[var(--xo-canvas)] transition-[width] duration-200 ease-out ${
          isCollapsed ? 'w-[64px]' : 'w-[240px]'
        }`}
      >
        {/* Brand header */}
        <div
          className={`flex h-14 shrink-0 items-center px-3 ${
            isCollapsed ? 'justify-center' : 'justify-between'
          }`}
        >
          <button
            type="button"
            onClick={() => handleNav('home')}
            title="XoProse - Home"
            className="xo-pressable flex items-center gap-2.5 rounded-xl text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600"
          >
            <XoProseLogo3D
              size="sm"
              status={daemon.status}
              audioLevels={daemon.audio_levels}
            />
            {!isCollapsed && (
              <span className="leading-tight">
                <span className="block font-serif text-[17px] font-semibold tracking-tight text-[var(--xo-ink)]">
                  XoProse
                </span>
              </span>
            )}
          </button>

          {isMobileDrawer ? (
            <button
              type="button"
              onClick={onCloseMobile}
              aria-label="Close navigation menu"
              title="Close menu"
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-[var(--xo-ink-muted)] transition hover:bg-[var(--xo-surface-hover)] hover:text-[var(--xo-ink)]"
            >
              <X className="h-4 w-4" />
            </button>
          ) : (
            !isCollapsed && (
              <button
                type="button"
                onClick={onToggleCollapse}
                aria-label="Collapse sidebar"
                title="Collapse sidebar"
                className="hidden h-7 w-7 items-center justify-center rounded-lg text-[var(--xo-ink-muted)] transition hover:bg-[var(--xo-surface-hover)] hover:text-[var(--xo-ink)] md:inline-flex"
              >
                <PanelLeftClose className="h-4 w-4" />
              </button>
            )
          )}
        </div>

        {/* Expand toggle when collapsed (desktop only) */}
        {!isMobileDrawer && isCollapsed && (
          <div className="hidden justify-center pt-1.5 pb-1 md:flex">
            <button
              type="button"
              onClick={onToggleCollapse}
              aria-label="Expand sidebar"
              title="Expand sidebar"
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-[var(--xo-ink-muted)] transition hover:bg-[var(--xo-surface-hover)] hover:text-[var(--xo-ink)]"
            >
              <PanelLeftOpen className="h-4 w-4" />
            </button>
          </div>
        )}

        {/* Navigation links (grouped) */}
        <nav aria-label="Primary navigation" className="flex-1 space-y-5 overflow-y-auto px-3 py-3">
          {NAV_GROUPS.map((group, groupIdx) => {
            const groupRoutes = ROUTES.filter((r) => r.group === group.id);
            return (
              <div key={group.id}>
                {!isCollapsed ? (
                  <div className="px-2.5 pb-1.5 text-[10.5px] font-semibold uppercase tracking-[0.08em] text-[var(--xo-ink-muted)]/75">
                    {group.label}
                  </div>
                ) : (
                  groupIdx > 0 && (
                    <div
                      aria-hidden="true"
                      className="mx-2 mb-3 border-t border-[var(--xo-border-subtle)]"
                    />
                  )
                )}
                <div className="space-y-1">
                  {groupRoutes.map((route) => {
                    const Icon = route.icon;
                    const active = activePage === route.id;
                    return (
                      <button
                        key={route.id}
                        type="button"
                        onClick={() => handleNav(route.id)}
                        title={isCollapsed ? route.label : undefined}
                        aria-current={active ? 'page' : undefined}
                        className={`xo-pressable group relative flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-[13.5px] ${
                          isCollapsed ? 'justify-center px-0' : ''
                        } ${
                          active
                            ? 'font-semibold text-[var(--xo-accent)]'
                            : 'font-medium text-[var(--xo-ink-muted)] hover:bg-[var(--xo-surface-subtle)] hover:text-[var(--xo-ink)]'
                        }`}
                      >
                        {active && (
                          <motion.span
                            layoutId={isMobileDrawer ? 'xo-nav-pill-mobile' : 'xo-nav-pill-desktop'}
                            transition={{ type: 'spring', stiffness: 420, damping: 34 }}
                            aria-hidden="true"
                            className="absolute inset-0 rounded-xl bg-[var(--xo-accent-soft)] shadow-[inset_0_1px_0_rgba(255,255,255,0.45)] dark:shadow-[inset_0_1px_0_rgba(45,212,191,0.12)]"
                          />
                        )}
                        {active && !isCollapsed && (
                          <motion.span
                            layoutId={isMobileDrawer ? 'xo-nav-bar-mobile' : 'xo-nav-bar-desktop'}
                            transition={{ type: 'spring', stiffness: 420, damping: 34 }}
                            aria-hidden="true"
                            className="relative z-10 -ml-2.5 mr-0.5 h-4 w-[3px] rounded-r-full bg-[var(--xo-accent)]"
                          />
                        )}
                        <Icon
                          active={active}
                          className={`relative z-10 h-[18px] w-[18px] shrink-0 transition ${
                            active
                              ? 'text-[var(--xo-accent)]'
                              : 'text-[var(--xo-ink-muted)] group-hover:text-[var(--xo-ink)]'
                          }`}
                        />
                        {!isCollapsed && <span className="relative z-10 truncate">{route.label}</span>}
                      </button>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </nav>

        {/* Footer: Unlimited Status Badge */}
        <div className="p-3">
          {!isCollapsed ? (
            <div
              data-testid={isMobileDrawer ? 'mobile-unlimited-badge' : 'unlimited-badge'}
              className="rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] p-3"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-teal-800 dark:text-teal-300">
                  <InfinityIcon className="h-3.5 w-3.5" />
                  <span>Unlimited</span>
                </span>
                <span className="inline-flex items-center gap-1.5 text-[11px] font-medium text-[var(--xo-ink-muted)]">
                  <span className={`h-2 w-2 rounded-full ${statusDotClass}`} />
                  <span>{statusLabel}</span>
                </span>
              </div>
              <div className="mt-1.5 flex items-center justify-between text-[11px] text-[var(--xo-ink-muted)]">
                <span className="inline-flex items-center gap-1 truncate">
                  {daemon.local_only_mode && <Lock className="h-3 w-3 shrink-0" />}
                  {engineLabel}
                </span>
                <span className="font-mono text-[10px] uppercase opacity-80">
                  {daemon.hotkey}
                </span>
              </div>
            </div>
          ) : (
            <div
              data-testid="unlimited-badge"
              title={`Unlimited · ${engineLabel} · ${statusLabel}`}
              className="mx-auto flex h-10 w-10 flex-col items-center justify-center rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] text-teal-700 dark:text-teal-300"
            >
              <InfinityIcon className="h-4 w-4" />
              <span className={`mt-0.5 h-1.5 w-1.5 rounded-full ${statusDotClass}`} />
            </div>
          )}
        </div>
      </aside>
    );
  };

  return (
    <>
      {/* Desktop persistent sidebar */}
      <div className="hidden h-full shrink-0 md:block">{renderSidebar(false)}</div>

      {/* Mobile slide-over drawer (always expanded with labels + close button) */}
      <AnimatePresence>
        {mobileOpen && (
          <div className="fixed inset-0 z-40 flex md:hidden" role="dialog" aria-modal="true" aria-label="Navigation menu">
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.2 }}
              className="fixed inset-0 bg-black/40 backdrop-blur-[3px]"
              onClick={onCloseMobile}
              aria-hidden="true"
            />
            <motion.div
              initial={{ x: '-100%' }}
              animate={{ x: 0 }}
              exit={{ x: '-100%' }}
              transition={{ type: 'spring', stiffness: 380, damping: 36 }}
              className="relative z-10 h-full shadow-2xl"
            >
              {renderSidebar(true)}
            </motion.div>
          </div>
        )}
      </AnimatePresence>
    </>
  );
}
