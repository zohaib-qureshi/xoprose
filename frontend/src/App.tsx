import { Suspense, lazy, useCallback, useEffect, useState } from 'react';
import { motion } from 'motion/react';
import { ArrowLeft, Moon, Sun } from 'lucide-react';
import { XoProseLogo3D } from './components/brand/XoProseLogo3D';
import { Sidebar } from './components/Sidebar';
import { TopBar } from './components/TopBar';
import { DEFAULT_STATUS, useDaemonSocket } from './hooks/useDaemonSocket';
import { useRoute } from './hooks/useRoute';
import { useTheme } from './hooks/useTheme';
import { api } from './lib/api';
import { getRouteById } from './pages/routes';
import type { HealthResponse, HistoryEntry } from './types/api';

const HistoryPage = lazy(() => import('./pages/HistoryPage').then((m) => ({ default: m.HistoryPage })));
const HomeInsightsPage = lazy(() => import('./pages/HomeInsightsPage').then((m) => ({ default: m.HomeInsightsPage })));
const LandingPage = lazy(() => import('./pages/LandingPage').then((m) => ({ default: m.LandingPage })));
const LibraryMigrationPage = lazy(() => import('./pages/LibraryMigrationPage').then((m) => ({ default: m.LibraryMigrationPage })));
const MobileCompanionPage = lazy(() => import('./pages/MobileCompanionPage').then((m) => ({ default: m.MobileCompanionPage })));
const SettingsPage = lazy(() => import('./pages/SettingsPage').then((m) => ({ default: m.SettingsPage })));
const StylesPrivacyPage = lazy(() => import('./pages/StylesPrivacyPage').then((m) => ({ default: m.StylesPrivacyPage })));

const SIDEBAR_COLLAPSED_KEY = 'xoprose.sidebar.collapsed';

function isLocalHostname(host: string): boolean {
  const h = host.toLowerCase();
  if (h === 'localhost' || h === '127.0.0.1' || h === '[::1]' || h.endsWith('.local')) {
    return true;
  }
  if (/^192\.168\.\d+\.\d+$/.test(h) || /^10\.\d+\.\d+\.\d+$/.test(h)) {
    return true;
  }
  const m172 = h.match(/^172\.(\d+)\.\d+\.\d+$/);
  if (m172) {
    const second = Number(m172[1]);
    if (second >= 16 && second <= 31) return true;
  }
  return false;
}

function isHostedWeb(): boolean {
  try {
    const params = new URLSearchParams(window.location.search);
    if (params.get('landing') === '1') return true;
    if (params.get('app') === '1') return false;
    return !isLocalHostname(window.location.hostname);
  } catch {
    return false;
  }
}

function readSidebarCollapsed(): boolean {
  try {
    return window.localStorage.getItem(SIDEBAR_COLLAPSED_KEY) === 'true';
  } catch {
    return false;
  }
}

export default function App() {
  const { page, navigate } = useRoute();
  const { theme, isDark, setTheme, toggleTheme, applyExternalTheme } = useTheme();

  if (isHostedWeb()) {
    if (page === 'mobile') {
      return (
        <div className="xo-canvas-pattern min-h-screen bg-[var(--xo-canvas)] text-[var(--xo-ink)]">
          <header className="sticky top-0 z-30 border-b border-[var(--xo-border-subtle)] bg-[var(--xo-glass-bg)] backdrop-blur-lg">
            <div className="mx-auto flex max-w-[1040px] items-center justify-between gap-4 px-5 py-3 sm:px-8">
              <div className="flex items-center gap-3">
                <button
                  type="button"
                  onClick={() => navigate('home')}
                  className="xo-pressable inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-1.5 text-xs font-medium text-[var(--xo-ink-secondary)] transition-colors hover:bg-[var(--xo-surface-subtle)] hover:text-[var(--xo-ink)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--xo-accent)]"
                >
                  <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Home</span>
                </button>
                <div className="flex items-center gap-2">
                  <XoProseLogo3D size="sm" status="idle" />
                  <span className="font-serif text-lg font-semibold tracking-tight text-[var(--xo-ink)]">
                    XoProse
                  </span>
                  <span className="hidden font-mono text-[11px] text-[var(--xo-ink-muted)] sm:inline">
                    Standalone Web Mic
                  </span>
                </div>
              </div>

              <button
                type="button"
                onClick={toggleTheme}
                aria-label={isDark ? 'Switch to light mode' : 'Switch to dark mode'}
                className="xo-pressable inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] text-[var(--xo-ink-secondary)] transition-colors hover:bg-[var(--xo-surface-subtle)] hover:text-[var(--xo-ink)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--xo-accent)]"
              >
                {isDark ? <Sun className="h-4 w-4" aria-hidden="true" /> : <Moon className="h-4 w-4" aria-hidden="true" />}
              </button>
            </div>
          </header>

          <main className="mx-auto max-w-[1040px] px-5 py-7 sm:px-8 sm:py-9">
            <Suspense fallback={<div className="text-sm text-[var(--xo-ink-muted)]" role="status">Loading…</div>}>
              <MobileCompanionPage
                daemon={DEFAULT_STATUS}
                connectionState="disconnected"
                health={null}
                syncRevision={0}
                lastCompletedEntry={null}
                defaultMode="standalone"
              />
            </Suspense>
          </main>
        </div>
      );
    }

    return (
      <Suspense fallback={<div className="min-h-screen bg-[var(--xo-canvas)]" role="status" />}>
        <LandingPage
          isDark={isDark}
          onToggleTheme={toggleTheme}
          onOpenMobile={() => navigate('mobile')}
        />
      </Suspense>
    );
  }

  return (
    <DashboardApp
      page={page}
      navigate={navigate}
      theme={theme}
      isDark={isDark}
      setTheme={setTheme}
      toggleTheme={toggleTheme}
      applyExternalTheme={applyExternalTheme}
    />
  );
}

interface DashboardAppProps {
  page: ReturnType<typeof useRoute>['page'];
  navigate: ReturnType<typeof useRoute>['navigate'];
  theme: ReturnType<typeof useTheme>['theme'];
  isDark: boolean;
  setTheme: ReturnType<typeof useTheme>['setTheme'];
  toggleTheme: () => void;
  applyExternalTheme: ReturnType<typeof useTheme>['applyExternalTheme'];
}

function DashboardApp({
  page,
  navigate,
  theme,
  isDark,
  setTheme,
  toggleTheme,
  applyExternalTheme,
}: DashboardAppProps) {
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(readSidebarCollapsed);
  const [mobileMenuOpen, setMobileMenuOpen] = useState<boolean>(false);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [syncRevision, setSyncRevision] = useState<number>(0);
  const [lastCompletedEntry, setLastCompletedEntry] = useState<HistoryEntry | null>(null);

  const fetchHealth = useCallback(() => {
    void api
      .getHealth()
      .then((data) => setHealth(data))
      .catch(() => {
        // Keep last known health snapshot if backend temporarily restarts
      });
  }, []);

  useEffect(() => {
    fetchHealth();
    void api
      .getSettings()
      .then((s) => {
        if (typeof s.ui_zoom === 'number' && s.ui_zoom >= 75 && s.ui_zoom <= 150) {
          document.documentElement.style.zoom = `${s.ui_zoom}%`;
        }
      })
      .catch(() => {
        // ignore
      });
  }, [fetchHealth]);

  const {
    connectionState,
    daemon,
    startDictation,
    stopDictation,
    cancelDictation,
    reconnect,
  } = useDaemonSocket({
    onStatusSnapshot: (status) => {
      if (typeof status.theme === 'string') {
        applyExternalTheme(status.theme, { onlyIfUntouched: true });
      }
      setSyncRevision((r) => r + 1);
      fetchHealth();
    },
    onSettingsUpdated: (settings, updatedKeys) => {
      if (updatedKeys.includes('theme') && typeof settings.theme === 'string') {
        applyExternalTheme(settings.theme);
      }
      if (updatedKeys.includes('ui_zoom') && typeof settings.ui_zoom === 'number') {
        document.documentElement.style.zoom = `${settings.ui_zoom}%`;
      }
      setSyncRevision((r) => r + 1);
      fetchHealth();
    },
    onDataChanged: () => {
      setSyncRevision((r) => r + 1);
      fetchHealth();
    },
    onDictationCompleted: (entry) => {
      setLastCompletedEntry(entry);
      setSyncRevision((r) => r + 1);
      fetchHealth();
    },
  });

  const handleToggleSidebar = useCallback(() => {
    setSidebarCollapsed((prev) => {
      const next = !prev;
      try {
        window.localStorage.setItem(SIDEBAR_COLLAPSED_KEY, String(next));
      } catch {
        // ignore
      }
      return next;
    });
  }, []);

  const activeRoute = getRouteById(page);

  return (
    <div className="flex h-screen w-full overflow-hidden bg-[var(--xo-canvas)] text-[var(--xo-ink)]">
      <Sidebar
        activePage={page}
        onNavigate={navigate}
        collapsed={sidebarCollapsed}
        onToggleCollapse={handleToggleSidebar}
        mobileOpen={mobileMenuOpen}
        onCloseMobile={() => setMobileMenuOpen(false)}
        daemon={daemon}
        connectionState={connectionState}
      />

      <div className="flex min-w-0 flex-1 flex-col overflow-hidden md:pr-2.5 md:pb-2.5">
        <TopBar
          route={activeRoute}
          daemon={daemon}
          connectionState={connectionState}
          isDark={isDark}
          onToggleTheme={toggleTheme}
          onOpenMobileMenu={() => setMobileMenuOpen(true)}
          onStartDictation={() => void startDictation()}
          onStopDictation={() => void stopDictation()}
          onCancelDictation={() => void cancelDictation()}
          onReconnect={reconnect}
        />

        <main className="xo-canvas-pattern flex-1 overflow-y-auto bg-[var(--xo-surface)] px-5 py-7 shadow-[var(--xo-shadow-sheet)] ring-1 ring-[var(--xo-border-subtle)] sm:px-9 sm:py-9 md:rounded-2xl">
          <Suspense fallback={<div className="text-sm text-[var(--xo-ink-muted,inherit)]" role="status">Loading…</div>}>
          <motion.div
            key={page}
            initial={{ opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.18, ease: [0.16, 1, 0.3, 1] }}
          >
          {page === 'home' || page === 'insights' ? (
            <HomeInsightsPage
              view={page === 'insights' ? 'insights' : 'home'}
              onNavigate={navigate}
              daemon={daemon}
              connectionState={connectionState}
              syncRevision={syncRevision}
              lastCompletedEntry={lastCompletedEntry}
              onStartDictation={() => void startDictation()}
              onStopDictation={() => void stopDictation()}
              onCancelDictation={() => void cancelDictation()}
            />
          ) : page === 'history' ? (
            <HistoryPage
              daemon={daemon}
              connectionState={connectionState}
              syncRevision={syncRevision}
              lastCompletedEntry={lastCompletedEntry}
            />
          ) : page === 'styles' ? (
            <StylesPrivacyPage
              daemon={daemon}
              connectionState={connectionState}
              syncRevision={syncRevision}
            />
          ) : page === 'library' ? (
            <LibraryMigrationPage
              daemon={daemon}
              connectionState={connectionState}
              syncRevision={syncRevision}
            />
          ) : page === 'settings' ? (
            <SettingsPage
              daemon={daemon}
              connectionState={connectionState}
              health={health}
              syncRevision={syncRevision}
              theme={theme}
              onSetTheme={setTheme}
              onNavigate={navigate}
            />
          ) : (
            <MobileCompanionPage
              daemon={daemon}
              connectionState={connectionState}
              health={health}
              syncRevision={syncRevision}
              lastCompletedEntry={lastCompletedEntry}
            />
          )}
          </motion.div>
          </Suspense>
        </main>
      </div>
    </div>
  );
}
