import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowRight,
  Bookmark,
  BookOpen,
  Briefcase,
  Check,
  Clock,
  Copy,
  FileText,
  Keyboard,
  Layers,
  Lock,
  Mail,
  MessageCircle,
  MessageSquareQuote,
  Mic,
  Monitor,
  Pin,
  Search,
  Share2,
  ShieldCheck,
  Smartphone,
  Sparkles,
  Square,
  Terminal,
  Wand2,
  X,
  type LucideIcon,
} from 'lucide-react';
import type { PageId } from '../hooks/useRoute';
import { PhraseCoachingSection } from '../components/insights/PhraseCoachingSection';
import { SegmentedControl } from '../components/ui/SegmentedControl';
import { api } from '../lib/api';
import type {
  ConnectionState,
  DaemonStatusPayload,
  HistoryEntry,
  InsightsCategoryItem,
  InsightsDailyActivity,
  InsightsResponse,
  PhraseCoachingResponse,
  WeeklyDigestResponse,
} from '../types/api';

type PrimaryTab = 'home' | 'insights';
type InsightsSubTab = 'usage' | 'voice' | 'digest';

const HEATMAP_DAYS = 140; // 20 full 7-day weeks (within 90–180 day window)
const DEFAULT_WAVEFORM = [0.24, 0.44, 0.62, 0.82, 0.96, 0.82, 0.62, 0.44, 0.24];
const WEEKDAY_LABELS = ['Mon', '', 'Wed', '', 'Fri', '', 'Sun'];

const EMPTY_INSIGHTS: InsightsResponse = {
  usage_tier: 'unlimited',
  total_words: 0,
  total_dictations: 0,
  today_words: 0,
  today_dictations: 0,
  average_wpm: 0,
  total_fixes: 0,
  total_dict_fixes: 0,
  dictionary_count: 0,
  snippets_count: 0,
  scratchpad_count: 0,
  current_streak_days: 0,
  longest_streak_days: 0,
  device_split: {
    desktop_words: 0,
    mobile_words: 0,
    other_words: 0,
    desktop_count: 0,
    mobile_count: 0,
    other_count: 0,
    desktop_percent: 0,
    mobile_percent: 0,
  },
  category_breakdown: [],
  desktop_category_breakdown: [
    { category: 'AI Prompts', count: 0, words: 0, percent: 0 },
    { category: 'Documents', count: 0, words: 0, percent: 0 },
    { category: 'Personal Messages', count: 0, words: 0, percent: 0 },
    { category: 'Work Messages', count: 0, words: 0, percent: 0 },
    { category: 'Email', count: 0, words: 0, percent: 0 },
    { category: 'Other', count: 0, words: 0, percent: 0 },
  ],
  daily_activity: [],
  voice_profile: {
    has_data: false,
    catchphrase: { value: null, count: 0 },
    most_used_word: { value: null, count: 0 },
    most_corrected_word: { value: null, from_word: null, to_word: null, count: 0 },
    peak_flow_time: {
      value: null,
      hour: null,
      period_label: null,
      words: 0,
      count: 0,
      hourly_words: new Array<number>(24).fill(0),
    },
  },
};

const CATEGORY_ICON_MAP: Record<string, LucideIcon> = {
  'AI Prompts': Terminal,
  'Coding / AI Prompts': Terminal,
  Documents: FileText,
  'Personal Messages': MessageCircle,
  'Personal messages': MessageCircle,
  'Work Messages': Briefcase,
  'Work messages': Briefcase,
  Email: Mail,
  Other: Layers,
};

function getTimeGreeting(now: Date): string {
  const hour = now.getHours();
  if (hour < 12) return 'Good morning';
  if (hour < 17) return 'Good afternoon';
  return 'Good evening';
}

function formatEditorialDate(now: Date): string {
  return now.toLocaleDateString('en-GB', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
  });
}

function formatEntryTime(iso: string): string {
  if (!iso) return '';
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso.slice(11, 16);
  return parsed.toLocaleTimeString('en-GB', {
    hour: '2-digit',
    minute: '2-digit',
  });
}

function formatShortDate(isoDate: string): string {
  const [y, m, d] = isoDate.split('-').map(Number);
  if (!y || !m || !d) return isoDate;
  const utcDate = new Date(Date.UTC(y, m - 1, d));
  return utcDate.toLocaleDateString('en-GB', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    timeZone: 'UTC',
  });
}

function isEntryFromToday(iso: string, now: Date): boolean {
  if (!iso) return false;
  const utcDayPrefix = now.toISOString().slice(0, 10);
  if (iso.slice(0, 10) === utcDayPrefix) {
    return true;
  }
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return false;
  return (
    parsed.getFullYear() === now.getFullYear() &&
    parsed.getMonth() === now.getMonth() &&
    parsed.getDate() === now.getDate()
  );
}

async function copyTextToClipboard(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // Fallback to temporary textarea below
  }

  try {
    const textarea = document.createElement('textarea');
    textarea.value = text;
    textarea.setAttribute('readonly', 'true');
    textarea.style.position = 'fixed';
    textarea.style.opacity = '0';
    document.body.appendChild(textarea);
    textarea.select();
    const ok = document.execCommand('copy');
    document.body.removeChild(textarea);
    return ok;
  } catch {
    return false;
  }
}

function getWpmPaceBadge(wpm: number): { label: string; detail: string } {
  if (wpm <= 0) {
    return {
      label: 'Awaiting Timed Audio',
      detail: 'Speak with Ctrl + Win to measure live words per minute',
    };
  }
  if (wpm >= 150) {
    return {
      label: 'Peak Flow State',
      detail: `${(wpm / 45).toFixed(1)}× faster than average 45 WPM keyboard typing`,
    };
  }
  if (wpm >= 110) {
    return {
      label: 'Natural Voice Pace',
      detail: `${(wpm / 45).toFixed(1)}× faster than average 45 WPM keyboard typing`,
    };
  }
  return {
    label: 'Measured Dictation',
    detail: 'Calm, deliberate dictation cadence',
  };
}

interface DiffToken {
  text: string;
  kind: 'equal' | 'removed' | 'added';
}

function computeWordDiff(beforeText: string, afterText: string): {
  beforeTokens: DiffToken[];
  afterTokens: DiffToken[];
} {
  const a = beforeText.trim().split(/\s+/).filter(Boolean);
  const b = afterText.trim().split(/\s+/).filter(Boolean);
  if (a.length === 0 && b.length === 0) {
    return { beforeTokens: [], afterTokens: [] };
  }
  // Guard against very long transcripts: fall back to simple display
  if (a.length > 90 || b.length > 90) {
    return {
      beforeTokens: [{ text: beforeText, kind: 'equal' }],
      afterTokens: [{ text: afterText, kind: 'equal' }],
    };
  }

  const m = a.length;
  const n = b.length;
  const dp: number[][] = Array.from({ length: m + 1 }, () => new Array<number>(n + 1).fill(0));
  for (let i = m - 1; i >= 0; i -= 1) {
    for (let j = n - 1; j >= 0; j -= 1) {
      if (a[i].toLowerCase() === b[j].toLowerCase()) {
        dp[i][j] = 1 + dp[i + 1][j + 1];
      } else {
        dp[i][j] = Math.max(dp[i + 1][j], dp[i][j + 1]);
      }
    }
  }

  const beforeTokens: DiffToken[] = [];
  const afterTokens: DiffToken[] = [];
  let i = 0;
  let j = 0;
  while (i < m && j < n) {
    if (a[i].toLowerCase() === b[j].toLowerCase()) {
      beforeTokens.push({ text: a[i], kind: 'equal' });
      afterTokens.push({ text: b[j], kind: 'equal' });
      i += 1;
      j += 1;
    } else if (dp[i + 1][j] >= dp[i][j + 1]) {
      beforeTokens.push({ text: a[i], kind: 'removed' });
      i += 1;
    } else {
      afterTokens.push({ text: b[j], kind: 'added' });
      j += 1;
    }
  }
  while (i < m) {
    beforeTokens.push({ text: a[i], kind: 'removed' });
    i += 1;
  }
  while (j < n) {
    afterTokens.push({ text: b[j], kind: 'added' });
    j += 1;
  }
  return { beforeTokens, afterTokens };
}

const PRACTICE_FILLER_RE = /\b(um|uh|erm|er|ah|like|basically|literally|actually|honestly|you know|i mean|kind of|sort of)\b/gi;

interface PracticeTakeResult {
  entryId: number;
  wpm: number;
  wordCount: number;
  fillersCaught: string[];
  fixesCount: number;
  cleanedText: string;
}

function evaluatePracticeTake(entry: HistoryEntry): PracticeTakeResult {
  const wpm =
    entry.duration_ms > 0
      ? Math.round((entry.word_count / (entry.duration_ms / 60000)) * 10) / 10
      : 0;
  const matches = entry.raw_text.match(PRACTICE_FILLER_RE) ?? [];
  const fillersCaught = Array.from(new Set(matches.map((m) => m.toLowerCase())));
  return {
    entryId: entry.id,
    wpm,
    wordCount: entry.word_count,
    fillersCaught,
    fixesCount: entry.fixes_count + entry.dict_fixes_count,
    cleanedText: entry.cleaned_text,
  };
}

interface HeatmapCell {
  date: string;
  words: number;
  count: number;
  isPadding: boolean;
}

interface HeatmapWeek {
  monthLabel: string;
  days: HeatmapCell[];
}

function buildHeatmapWeeks(dailyActivity: InsightsDailyActivity[]): HeatmapWeek[] {
  let sourceDays = dailyActivity;
  if (sourceDays.length === 0) {
    const fallback: InsightsDailyActivity[] = [];
    const today = new Date();
    for (let i = HEATMAP_DAYS - 1; i >= 0; i -= 1) {
      const d = new Date(today.getFullYear(), today.getMonth(), today.getDate() - i);
      const yyyy = d.getFullYear();
      const mm = String(d.getMonth() + 1).padStart(2, '0');
      const dd = String(d.getDate()).padStart(2, '0');
      fallback.push({ date: `${yyyy}-${mm}-${dd}`, words: 0, count: 0 });
    }
    sourceDays = fallback;
  }

  const firstParts = sourceDays[0].date.split('-').map(Number);
  const firstDate = new Date(Date.UTC(firstParts[0], firstParts[1] - 1, firstParts[2]));
  // Convert JS getUTCDay() (0=Sun..6=Sat) into Monday-first index (0=Mon..6=Sun)
  const leadingPadCount = (firstDate.getUTCDay() + 6) % 7;

  const cells: HeatmapCell[] = [];
  for (let p = 0; p < leadingPadCount; p += 1) {
    cells.push({ date: `pad-start-${p}`, words: 0, count: 0, isPadding: true });
  }
  for (const item of sourceDays) {
    cells.push({
      date: item.date,
      words: item.words,
      count: item.count,
      isPadding: false,
    });
  }
  while (cells.length % 7 !== 0) {
    cells.push({ date: `pad-end-${cells.length}`, words: 0, count: 0, isPadding: true });
  }

  const weeks: HeatmapWeek[] = [];
  let lastMonthSeen = -1;
  for (let w = 0; w < cells.length; w += 7) {
    const slice = cells.slice(w, w + 7);
    const firstReal = slice.find((c) => !c.isPadding);
    let monthLabel = '';
    if (firstReal) {
      const [y, m, d] = firstReal.date.split('-').map(Number);
      if (m !== lastMonthSeen && d <= 14) {
        const dt = new Date(Date.UTC(y, m - 1, d));
        monthLabel = dt.toLocaleDateString('en-GB', { month: 'short', timeZone: 'UTC' });
        lastMonthSeen = m;
      } else if (lastMonthSeen === -1) {
        lastMonthSeen = m;
      }
    }
    weeks.push({ monthLabel, days: slice });
  }

  return weeks;
}

function getHeatmapIntensityLevel(words: number, maxWords: number): 0 | 1 | 2 | 3 | 4 {
  if (words <= 0) return 0;
  if (maxWords <= 20) {
    return words >= 12 ? 3 : 2;
  }
  const ratio = words / Math.max(maxWords, 60);
  if (ratio >= 0.75) return 4;
  if (ratio >= 0.42) return 3;
  if (ratio >= 0.16) return 2;
  return 1;
}

const HEATMAP_CELL_CLASSES: Record<0 | 1 | 2 | 3 | 4, string> = {
  0: 'bg-[var(--xo-surface-subtle)] border-[var(--xo-border)]/70',
  1: 'bg-teal-600/25 border-teal-700/25 dark:bg-teal-400/22 dark:border-teal-400/25',
  2: 'bg-teal-600/50 border-teal-700/35 dark:bg-teal-400/45 dark:border-teal-400/40',
  3: 'bg-teal-700/78 border-teal-800/45 dark:bg-teal-400/72 dark:border-teal-300/50',
  4: 'bg-teal-800 border-teal-900/60 dark:bg-teal-300 dark:border-teal-200/70',
};

interface WpmGaugeProps {
  wpm: number;
}

function WpmGauge({ wpm }: WpmGaugeProps) {
  const maxGaugeWpm = 220;
  const clamped = Math.max(0, Math.min(maxGaugeWpm, wpm));
  const ratio = clamped / maxGaugeWpm;
  const radius = 78;
  const circumference = Math.PI * radius; // Semi-circle arc length (~245.04)
  const dashOffset = circumference * (1 - ratio);
  const pace = getWpmPaceBadge(wpm);

  return (
    <div
      data-testid="wpm-gauge-card"
      className="flex flex-col justify-between rounded-2xl border border-[var(--xo-border-subtle)] bg-[var(--xo-canvas)]/70 p-6"
    >
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[var(--xo-ink-muted)]">
            Words per minute
          </div>
          <div
            data-testid="wpm-gauge-value"
            className="xo-tabular mt-1.5 text-[32px] leading-none font-bold tracking-[-0.025em] text-[var(--xo-ink)]"
          >
            {wpm > 0 ? Math.round(wpm) : 0}
          </div>
        </div>
        <span className="rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-0.5 text-[11px] font-medium text-[var(--xo-ink-muted)]">
          {pace.label}
        </span>
      </div>

      <div className="relative mx-auto mt-5 flex w-full max-w-[205px] flex-col items-center">
        <svg
          viewBox="0 0 200 112"
          className="w-full overflow-visible"
          role="img"
          aria-label={`Average speaking speed ${wpm} words per minute`}
        >
          {/* Subtle background track */}
          <path
            d="M 22 96 A 78 78 0 0 1 178 96"
            fill="none"
            stroke="var(--xo-border)"
            strokeWidth="14"
            strokeLinecap="round"
          />
          {/* Target articulation zone band (120–160 WPM) */}
          <path
            d="M 111.1 18.8 A 78 78 0 0 1 151.1 37.1"
            fill="none"
            stroke="var(--xo-accent)"
            strokeOpacity="0.26"
            strokeWidth="18"
            strokeLinecap="butt"
          />
          {/* Active progress arc */}
          <path
            d="M 22 96 A 78 78 0 0 1 178 96"
            fill="none"
            stroke="var(--xo-accent)"
            strokeWidth="14"
            strokeLinecap="round"
            strokeDasharray={circumference}
            strokeDashoffset={dashOffset}
            style={{ transition: 'stroke-dashoffset 450ms cubic-bezier(0.22, 1, 0.36, 1)' }}
          />
        </svg>

        <div className="-mt-12 text-center">
          <div className="text-[11px] font-medium text-[var(--xo-ink-muted)]">Target Zone</div>
          <div className="xo-tabular text-sm font-semibold text-[var(--xo-ink)]">
            {wpm > 0 ? '120–160 wpm' : 'Ready'}
          </div>
        </div>
        <div className="mt-2 flex w-full justify-between px-2 font-mono text-[10px] text-[var(--xo-ink-muted)]">
          <span>0</span>
          <span>Target 120–160</span>
          <span>220</span>
        </div>
      </div>

      <p className="mt-4 text-center text-xs leading-relaxed text-[var(--xo-ink-muted)]">
        {pace.detail}
      </p>
    </div>
  );
}

interface DictationFeedItemProps {
  entry: HistoryEntry;
  copiedId: number | null;
  onCopy: (entry: HistoryEntry) => void;
}

function DictationFeedItem({ entry, copiedId, onCopy }: DictationFeedItemProps) {
  const isCopied = copiedId === entry.id;
  const isMobile = ['mobile', 'phone', 'pwa'].includes(entry.source_device.toLowerCase());
  const totalItemFixes = entry.fixes_count + entry.dict_fixes_count;
  const CategoryIcon = CATEGORY_ICON_MAP[entry.category] ?? Layers;

  return (
    <article
      data-testid="today-dictation-item"
      className="group rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-4 transition hover:border-teal-700/35 dark:hover:border-teal-400/35 sm:p-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="font-mono text-[11px] font-medium text-[var(--xo-ink-muted)]">
            {formatEntryTime(entry.created_at)}
          </span>

          <span className="inline-flex items-center gap-1.5 rounded-full border border-teal-700/20 bg-[var(--xo-accent-soft)] px-2.5 py-0.5 text-[11px] font-medium text-teal-800 dark:border-teal-400/25 dark:text-teal-300">
            <CategoryIcon className="h-3 w-3" />
            <span>{entry.category || 'Other'}</span>
          </span>

          {entry.app_name ? (
            <span className="inline-flex items-center gap-1 rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-2.5 py-0.5 text-[11px] font-medium text-[var(--xo-ink)]">
              {isMobile ? (
                <Smartphone className="h-3 w-3 text-teal-700 dark:text-teal-300" />
              ) : (
                <Monitor className="h-3 w-3 text-[var(--xo-ink-muted)]" />
              )}
              <span>{entry.app_name}</span>
            </span>
          ) : (
            <span className="inline-flex items-center gap-1 rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-2.5 py-0.5 text-[11px] text-[var(--xo-ink-muted)]">
              {isMobile ? <Smartphone className="h-3 w-3" /> : <Monitor className="h-3 w-3" />}
              <span className="capitalize">{entry.source_device || 'desktop'}</span>
            </span>
          )}

          {entry.transform_used ? (
            <span className="inline-flex items-center gap-1 rounded-full border border-amber-600/25 bg-amber-500/10 px-2 py-0.5 text-[11px] font-medium text-amber-800 dark:border-amber-400/25 dark:text-amber-300">
              <Wand2 className="h-3 w-3" />
              <span>{entry.transform_used}</span>
            </span>
          ) : null}

          {totalItemFixes > 0 ? (
            <span className="inline-flex items-center gap-1 rounded-full border border-emerald-600/20 bg-emerald-600/8 px-2 py-0.5 text-[11px] font-medium text-emerald-800 dark:border-emerald-400/25 dark:bg-emerald-400/10 dark:text-emerald-300">
              <Sparkles className="h-3 w-3" />
              <span>
                {totalItemFixes} {totalItemFixes === 1 ? 'fix' : 'fixes'}
              </span>
            </span>
          ) : null}
        </div>

        <div className="flex items-center gap-2">
          <span className="xo-tabular text-[11px] text-[var(--xo-ink-muted)]">
            {entry.word_count} {entry.word_count === 1 ? 'word' : 'words'}
          </span>

          <button
            type="button"
            onClick={() => onCopy(entry)}
            data-testid="copy-dictation-btn"
            aria-label="Copy transcript to clipboard"
            className={`inline-flex cursor-pointer items-center gap-1.5 rounded-xl border px-2.5 py-1 text-xs font-medium transition ${
              isCopied
                ? 'border-emerald-600/35 bg-emerald-600/12 text-emerald-800 dark:border-emerald-400/35 dark:bg-emerald-400/15 dark:text-emerald-300'
                : 'border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] text-[var(--xo-ink)] hover:border-teal-700/40 hover:text-teal-800 dark:hover:border-teal-400/40 dark:hover:text-teal-300'
            }`}
          >
            {isCopied ? (
              <>
                <Check className="h-3.5 w-3.5" />
                <span>Copied</span>
              </>
            ) : (
              <>
                <Copy className="h-3.5 w-3.5" />
                <span>Copy</span>
              </>
            )}
          </button>
        </div>
      </div>

      <p
        dir="auto"
        className="mt-3 max-w-[65ch] whitespace-pre-wrap text-[15px] leading-[1.6] text-[var(--xo-ink)]"
      >
        {entry.cleaned_text}
      </p>
    </article>
  );
}

export interface HomeInsightsPageProps {
  view?: 'home' | 'insights';
  onNavigate?: (page: PageId) => void;
  daemon: DaemonStatusPayload;
  connectionState: ConnectionState;
  syncRevision: number;
  lastCompletedEntry: HistoryEntry | null;
  onStartDictation: () => void;
  onStopDictation: () => void;
  onCancelDictation: () => void;
}

export function HomeInsightsPage({
  view,
  onNavigate,
  daemon,
  connectionState,
  syncRevision,
  lastCompletedEntry,
  onStartDictation,
  onStopDictation,
  onCancelDictation,
}: HomeInsightsPageProps) {
  const [activeTab, setActiveTab] = useState<PrimaryTab>(view ?? 'home');
  const [insightsSubTab, setInsightsSubTab] = useState<InsightsSubTab>('usage');

  useEffect(() => {
    if (view) {
      setActiveTab(view);
    }
  }, [view]);
  const [insights, setInsights] = useState<InsightsResponse>(EMPTY_INSIGHTS);
  const [digest, setDigest] = useState<WeeklyDigestResponse | null>(null);
  const [phraseCoaching, setPhraseCoaching] = useState<PhraseCoachingResponse | null>(null);
  const [historyItems, setHistoryItems] = useState<HistoryEntry[]>([]);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [copiedId, setCopiedId] = useState<number | null>(null);
  const [copiedProfile, setCopiedProfile] = useState<boolean>(false);
  const [hoveredDay, setHoveredDay] = useState<InsightsDailyActivity | null>(null);
  const [pinnedDrill, setPinnedDrill] = useState<string | null>(null);
  const [activePracticeDrill, setActivePracticeDrill] = useState<number | null>(null);
  const [practiceSecondsLeft, setPracticeSecondsLeft] = useState<number>(30);
  const [practiceResults, setPracticeResults] = useState<Record<number, PracticeTakeResult>>({});

  const copyTimerRef = useRef<number | null>(null);
  const profileCopyTimerRef = useRef<number | null>(null);
  const practiceBaselineEntryIdRef = useRef<number | null>(null);

  useEffect(() => {
    if (!digest?.week_id) return;
    try {
      const saved = window.localStorage.getItem(`xoprose_weekly_focus_${digest.week_id}`);
      setPinnedDrill(saved);
    } catch {
      // Ignore storage errors
    }
  }, [digest?.week_id]);

  const handleTogglePinDrill = useCallback(
    (drillText: string) => {
      const next = pinnedDrill === drillText ? null : drillText;
      setPinnedDrill(next);
      if (digest?.week_id) {
        try {
          if (next) {
            window.localStorage.setItem(`xoprose_weekly_focus_${digest.week_id}`, next);
          } else {
            window.localStorage.removeItem(`xoprose_weekly_focus_${digest.week_id}`);
          }
        } catch {
          // Ignore storage errors
        }
      }
    },
    [digest?.week_id, pinnedDrill],
  );

  const handleStartPracticeDrill = useCallback(
    (drillIdx: number) => {
      practiceBaselineEntryIdRef.current = lastCompletedEntry?.id ?? null;
      setActivePracticeDrill(drillIdx);
      setPracticeSecondsLeft(30);
      onStartDictation();
    },
    [lastCompletedEntry?.id, onStartDictation],
  );

  const handleCancelPracticeDrill = useCallback(() => {
    setActivePracticeDrill(null);
    setPracticeSecondsLeft(30);
    onCancelDictation();
  }, [onCancelDictation]);

  useEffect(() => {
    if (activePracticeDrill === null || daemon.status !== 'recording') {
      return;
    }
    const timer = window.setInterval(() => {
      setPracticeSecondsLeft((prev) => (prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [activePracticeDrill, daemon.status]);

  useEffect(() => {
    if (activePracticeDrill === null || !lastCompletedEntry) return;
    if (lastCompletedEntry.id === practiceBaselineEntryIdRef.current) return;
    setPracticeResults((prev) => ({
      ...prev,
      [activePracticeDrill]: evaluatePracticeTake(lastCompletedEntry),
    }));
    setActivePracticeDrill(null);
    setPracticeSecondsLeft(30);
  }, [activePracticeDrill, lastCompletedEntry]);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
      if (profileCopyTimerRef.current !== null) window.clearTimeout(profileCopyTimerRef.current);
    };
  }, []);

  const refreshDashboardData = useCallback(async () => {
    try {
      const [insightsRes, historyRes, digestRes, phraseRes] = await Promise.all([
        api.getInsights(HEATMAP_DAYS),
        api.getHistory({ limit: 120, offset: 0 }),
        api.getWeeklyDigest().catch(() => null),
        api.getPhraseCoaching(30).catch(() => null),
      ]);
      setInsights(insightsRes);
      setHistoryItems(historyRes.items);
      if (digestRes) setDigest(digestRes);
      if (phraseRes) setPhraseCoaching(phraseRes);
    } catch {
      // Retain last known snapshot smoothly if daemon briefly restarts
    } finally {
      setIsLoading(false);
    }
  }, []);

  const handleDismissDigest = useCallback(async () => {
    setDigest((prev) => (prev ? { ...prev, should_prompt: false } : prev));
    try {
      await api.dismissWeeklyDigest();
    } catch {
      // Ignore transient network errors
    }
  }, []);

  const handleOpenDigest = useCallback(() => {
    if (onNavigate) {
      onNavigate('insights');
    } else {
      setActiveTab('insights');
    }
    setInsightsSubTab('digest');
    void handleDismissDigest();
  }, [handleDismissDigest, onNavigate]);

  useEffect(() => {
    void refreshDashboardData();
  }, [refreshDashboardData, syncRevision]);

  // Optimistically prepend newly completed dictation immediately before HTTP refresh settles
  useEffect(() => {
    if (!lastCompletedEntry) return;
    setHistoryItems((prev) => {
      if (prev.some((item) => item.id === lastCompletedEntry.id)) {
        return prev;
      }
      return [lastCompletedEntry, ...prev];
    });
  }, [lastCompletedEntry]);

  const now = new Date();
  const greeting = getTimeGreeting(now);
  const editorialDate = formatEditorialDate(now);

  const isRecording = daemon.status === 'recording';
  const isProcessing = daemon.status === 'processing';
  const hasLiveLevels = daemon.audio_levels.some((v) => v > 0.02);
  const waveformBars = hasLiveLevels ? daemon.audio_levels : DEFAULT_WAVEFORM;

  const engineModeSummary = daemon.local_only_mode
    ? `100% Local-Only Whisper (${daemon.local_whisper_model})`
    : `${daemon.engine.charAt(0).toUpperCase() + daemon.engine.slice(1)} (${daemon.local_whisper_model})`;

  const todaysAllItems = useMemo(() => {
    const refNow = new Date();
    return historyItems.filter((item) => isEntryFromToday(item.created_at, refNow));
  }, [historyItems]);

  const filteredTodaysItems = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return todaysAllItems;
    return todaysAllItems.filter(
      (item) =>
        item.cleaned_text.toLowerCase().includes(q) ||
        item.raw_text.toLowerCase().includes(q) ||
        item.app_name.toLowerCase().includes(q) ||
        item.category.toLowerCase().includes(q) ||
        item.window_title.toLowerCase().includes(q),
    );
  }, [todaysAllItems, searchQuery]);

  const sortedDesktopCategories = useMemo<InsightsCategoryItem[]>(() => {
    const list =
      insights.desktop_category_breakdown && insights.desktop_category_breakdown.length > 0
        ? insights.desktop_category_breakdown
        : EMPTY_INSIGHTS.desktop_category_breakdown;
    return [...list].sort((a, b) => b.words - a.words || b.count - a.count);
  }, [insights.desktop_category_breakdown]);

  const maxCategoryWords = useMemo(() => {
    return sortedDesktopCategories.reduce((acc, item) => Math.max(acc, item.words), 0);
  }, [sortedDesktopCategories]);

  const heatmapWeeks = useMemo(
    () => buildHeatmapWeeks(insights.daily_activity),
    [insights.daily_activity],
  );

  const maxDailyWords = useMemo(() => {
    return insights.daily_activity.reduce((acc, d) => Math.max(acc, d.words), 0);
  }, [insights.daily_activity]);

  const defaultTooltipDay = useMemo<InsightsDailyActivity | null>(() => {
    if (hoveredDay) return hoveredDay;
    if (insights.daily_activity.length > 0) {
      return insights.daily_activity[insights.daily_activity.length - 1];
    }
    return null;
  }, [hoveredDay, insights.daily_activity]);

  const handleCopyEntry = useCallback((entry: HistoryEntry) => {
    void copyTextToClipboard(entry.cleaned_text).then((ok) => {
      if (!ok) return;
      setCopiedId(entry.id);
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
      copyTimerRef.current = window.setTimeout(() => {
        setCopiedId(null);
      }, 1800);
    });
  }, []);

  const handleCopyVoiceProfile = useCallback(() => {
    const vp = insights.voice_profile;
    const lines = [
      'XoProse: Local Voice Profile (100% On-Device)',
      `• Total Words Dictated: ${insights.total_words.toLocaleString()} (Unlimited Local/Hybrid)`,
      `• Speaking Speed: ${insights.average_wpm.toFixed(1)} WPM · Current Streak: ${insights.current_streak_days}d`,
      `• Signature Catchphrase: ${vp.catchphrase.value ? `"${vp.catchphrase.value}" (${vp.catchphrase.count}×)` : 'Building history…'}`,
      `• Most Used Word: ${vp.most_used_word.value ? `${vp.most_used_word.value} (${vp.most_used_word.count}×)` : 'Building history…'}`,
      `• Most Corrected Word: ${vp.most_corrected_word.value ? `${vp.most_corrected_word.value} (${vp.most_corrected_word.count}×)` : 'None yet'}`,
      `• Peak Flow Time: ${vp.peak_flow_time.value ? `${vp.peak_flow_time.value} (${vp.peak_flow_time.period_label} Flow)` : 'Building history…'}`,
    ];
    void copyTextToClipboard(lines.join('\n')).then((ok) => {
      if (!ok) return;
      setCopiedProfile(true);
      if (profileCopyTimerRef.current !== null) window.clearTimeout(profileCopyTimerRef.current);
      profileCopyTimerRef.current = window.setTimeout(() => {
        setCopiedProfile(false);
      }, 2000);
    });
  }, [insights]);

  const totalCombinedFixes = insights.total_fixes + insights.total_dict_fixes;
  const cleanupSharePct =
    totalCombinedFixes > 0 ? Math.round((insights.total_fixes / totalCombinedFixes) * 100) : 0;
  const dictSharePct =
    totalCombinedFixes > 0 ? Math.round((insights.total_dict_fixes / totalCombinedFixes) * 100) : 0;

  const desktopBarPct =
    insights.total_words > 0
      ? Math.max(
          insights.device_split.desktop_words > 0 ? 6 : 0,
          insights.device_split.desktop_percent,
        )
      : 0;
  const mobileBarPct =
    insights.total_words > 0
      ? Math.max(
          insights.device_split.mobile_words > 0 ? 6 : 0,
          Math.min(100 - desktopBarPct, insights.device_split.mobile_percent),
        )
      : 0;

  const vp = insights.voice_profile;
  const maxHourlyWords = Math.max(1, ...(vp.peak_flow_time.hourly_words ?? [0]));

  return (
    <div className="mx-auto w-full max-w-[1040px] space-y-6" data-testid="home-insights-page">
      {/* Calm Editorial Header & Quick Dictation CTA */}
      <header className="flex flex-col justify-between gap-4 lg:flex-row lg:items-center">
        <div className="space-y-1">
          <h1 className="font-serif text-[28px] leading-[1.15] font-medium tracking-[-0.02em] text-[var(--xo-ink)] sm:text-[32px]">
            {activeTab === 'insights' ? 'Insights' : `${greeting}. Ready to flow?`}
          </h1>
          <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-[var(--xo-ink-muted)]">
            <span>
              {activeTab === 'insights'
                ? '100% locally computed voice analytics, pace & speaking habits'
                : editorialDate}
            </span>
            <span aria-hidden="true">·</span>
            <span className="inline-flex items-center gap-1 text-[var(--xo-ink-secondary)]">
              <ShieldCheck className="h-3.5 w-3.5 text-[var(--xo-accent)]" />
              <span>100% local · Zero telemetry</span>
            </span>
            <span aria-hidden="true">·</span>
            <span>
              English (UK) &{' '}
              <span className="font-medium text-[var(--xo-ink)]" dir="rtl">
                اردو
              </span>
            </span>
          </p>
        </div>

        {/* Live Start / Stop / Cancel Dictation Action */}
        <div className="flex shrink-0 flex-wrap items-center gap-2.5">
          {isRecording ? (
            <div
              data-testid="home-recording-controls"
              className="inline-flex items-center gap-3 rounded-2xl border border-stone-800 bg-[#121316] px-4 py-2.5 text-xs font-medium text-white shadow-sm"
            >
              <button
                type="button"
                onClick={onCancelDictation}
                data-testid="home-cancel-dictation"
                aria-label="Cancel dictation"
                title="Cancel dictation"
                className="flex h-7 w-7 cursor-pointer items-center justify-center rounded-full bg-white/12 text-stone-200 transition hover:bg-white/25"
              >
                <X className="h-3.5 w-3.5" />
              </button>

              <div className="flex items-center gap-2.5">
                <span className="flex h-5 items-center gap-[2.5px]" aria-hidden="true">
                  {waveformBars.slice(0, 9).map((lvl, idx) => (
                    <span
                      key={idx}
                      className="w-[3px] rounded-full bg-white transition-all duration-100"
                      style={{ height: `${Math.max(4, Math.round(lvl * 18))}px` }}
                    />
                  ))}
                </span>
                <span className="text-xs font-medium text-stone-100">Listening…</span>
              </div>

              <button
                type="button"
                onClick={onStopDictation}
                data-testid="home-stop-dictation"
                aria-label="Stop dictation"
                title="Finish & transcribe"
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-full bg-white px-3 py-1 text-xs font-semibold text-stone-950 transition hover:bg-stone-200"
              >
                <Square className="h-2.5 w-2.5 fill-current" />
                <span>Stop</span>
              </button>
            </div>
          ) : isProcessing ? (
            <div
              data-testid="home-processing-indicator"
              className="inline-flex items-center gap-2.5 rounded-2xl border border-teal-700/40 bg-[#142023] px-4 py-2.5 text-xs font-medium text-teal-200 shadow-sm"
            >
              <span className="flex h-4 items-center gap-[2.5px]" aria-hidden="true">
                {DEFAULT_WAVEFORM.slice(0, 7).map((lvl, idx) => (
                  <span
                    key={idx}
                    className="xo-bar-shimmer w-[2.5px] rounded-full bg-teal-300"
                    style={{
                      height: `${Math.max(4, Math.round(lvl * 16))}px`,
                      animationDelay: `${idx * 85}ms`,
                    }}
                  />
                ))}
              </span>
              <span>Cleaning transcript…</span>
            </div>
          ) : (
            <button
              type="button"
              onClick={onStartDictation}
              data-testid="home-start-dictation"
              className="xo-pressable inline-flex cursor-pointer items-center gap-2.5 rounded-2xl bg-teal-700 px-4 py-2.5 text-sm font-medium text-white shadow-xs transition hover:bg-teal-800 focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600 dark:bg-teal-500 dark:text-stone-950 dark:hover:bg-teal-400"
            >
              <Mic className="h-4 w-4" />
              <span>Start Dictation</span>
              <span className="rounded-md bg-white/18 px-1.5 py-0.5 font-mono text-[11px] uppercase dark:bg-stone-950/15">
                {daemon.hotkey}
              </span>
            </button>
          )}
        </div>
      </header>

      {/* Sub-tabs when Insights view is active (or segmented switcher if rendered standalone) */}
      {(!view || activeTab === 'insights') ? (
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--xo-border)] pb-3.5">
          {!view ? (
            <SegmentedControl<PrimaryTab>
              ariaLabel="Home and Insights views"
              layoutId="xo-home-primary-tabs"
              value={activeTab}
              onChange={setActiveTab}
              options={[
                { value: 'home', label: 'Home Overview' },
                { value: 'insights', label: 'Insights' },
              ]}
            />
          ) : null}

          {/* Sub-tabs when Insights view is active */}
          {activeTab === 'insights' ? (
            <SegmentedControl<InsightsSubTab>
              ariaLabel="Insights sections"
              layoutId="xo-insights-subtabs"
              size="sm"
              value={insightsSubTab}
              onChange={setInsightsSubTab}
              options={[
                { value: 'usage', label: 'Your usage' },
                { value: 'voice', label: 'Your voice' },
                {
                  value: 'digest',
                  label: 'Weekly Digest',
                  badge: digest?.should_prompt ? 'New' : undefined,
                },
              ]}
            />
          ) : null}
        </div>
      ) : null}

      {/* Weekly Speaking Digest Auto-Prompt on App Open */}
      {digest?.should_prompt && !(activeTab === 'insights' && insightsSubTab === 'digest') ? (
        <section
          data-testid="weekly-digest-prompt"
          className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-teal-700/25 bg-[var(--xo-accent-soft)]/70 p-4 shadow-xs sm:px-5"
        >
          <div className="min-w-0 flex-1 space-y-1">
            <div className="flex flex-wrap items-center gap-2 text-xs font-semibold uppercase tracking-wider text-teal-800 dark:text-teal-300">
              <Sparkles className="h-3.5 w-3.5" />
              <span>Weekly Speaking Digest · {digest.period_label}</span>
            </div>
            <p className="text-sm font-medium text-[var(--xo-ink)]">
              You spoke {digest.current.words.toLocaleString()} words across {digest.current.dictations}{' '}
              dictations ({digest.current.avg_wpm} WPM). Review what improved and what needs work this week.
            </p>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <button
              type="button"
              onClick={handleOpenDigest}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl bg-teal-700 px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-teal-800 dark:bg-teal-500 dark:text-slate-950 dark:hover:bg-teal-400"
            >
              <span>Review Digest</span>
              <ArrowRight className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              onClick={() => void handleDismissDigest()}
              aria-label="Dismiss weekly digest for this week"
              className="cursor-pointer rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-xs font-medium text-[var(--xo-ink-muted)] transition hover:text-[var(--xo-ink)]"
            >
              Later
            </button>
          </div>
        </section>
      ) : null}

      {/* ================================================================= */}
      {/* HOME VIEW                                                         */}
      {/* ================================================================= */}
      {activeTab === 'home' ? (
        <div className="space-y-7" data-testid="home-view-panel">
          {/* 4-Metric Editorial Summary Card */}
          <section
            data-testid="home-summary-card"
            aria-label="Daily dictation summary"
            className="rounded-2xl border border-[var(--xo-border-subtle)] bg-[var(--xo-canvas)]/70 p-5 sm:p-6"
          >
            <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
              {/* Total Words */}
              <div className="space-y-1.5 border-b border-[var(--xo-border)] pb-4 sm:border-b-0 sm:border-r sm:pb-0 sm:pr-4">
                <div className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[var(--xo-ink-muted)]">
                  Total Words
                </div>
                <p
                  data-testid="summary-total-words"
                  className="xo-tabular text-[30px] leading-none font-bold tracking-[-0.025em] text-[var(--xo-ink)]"
                >
                  {insights.total_words.toLocaleString()}
                </p>
                <p className="pt-0.5 text-xs text-[var(--xo-ink-muted)]">
                  +{insights.today_words.toLocaleString()} ({insights.today_dictations}{' '}
                  {insights.today_dictations === 1 ? 'dictation' : 'dictations'}) today
                </p>
              </div>

              {/* Average WPM */}
              <div className="space-y-1.5 border-b border-[var(--xo-border)] pb-4 sm:border-b-0 lg:border-r lg:pb-0 lg:pr-4">
                <div className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[var(--xo-ink-muted)]">
                  Speaking Speed
                </div>
                <p
                  data-testid="summary-wpm"
                  className="xo-tabular text-[30px] leading-none font-bold tracking-[-0.025em] text-[var(--xo-ink)]"
                >
                  {insights.average_wpm > 0 ? insights.average_wpm.toFixed(1) : '0.0'}{' '}
                  <span className="text-sm font-medium text-[var(--xo-ink-muted)]">WPM</span>
                </p>
                <p className="pt-0.5 text-xs text-[var(--xo-ink-muted)]">
                  {totalCombinedFixes.toLocaleString()} smart & dictionary fixes
                </p>
              </div>

              {/* Day Streak */}
              <div className="space-y-1.5 border-b border-[var(--xo-border)] pb-4 sm:border-b-0 sm:border-r sm:pb-0 sm:pr-4">
                <div className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[var(--xo-ink-muted)]">
                  Day Streak
                </div>
                <p
                  data-testid="summary-streak"
                  className="xo-tabular text-[30px] leading-none font-bold tracking-[-0.025em] text-[var(--xo-ink)]"
                >
                  {insights.current_streak_days}{' '}
                  <span className="text-sm font-medium text-[var(--xo-ink-muted)]">
                    {insights.current_streak_days === 1 ? 'day' : 'days'}
                  </span>
                </p>
                <p className="pt-0.5 text-xs text-[var(--xo-ink-muted)]">
                  Longest: {insights.longest_streak_days}{' '}
                  {insights.longest_streak_days === 1 ? 'day' : 'days'}
                </p>
              </div>

              {/* Unlimited Local/Hybrid Status */}
              <div className="space-y-1.5" data-testid="summary-unlimited-status">
                <div className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[var(--xo-ink-muted)]">
                  Engine & Limits
                </div>
                <p className="text-[30px] leading-none font-bold tracking-[-0.025em] text-[var(--xo-ink)]">
                  Unlimited
                </p>
                <p className="flex items-center gap-1 pt-0.5 text-xs text-[var(--xo-ink-muted)]">
                  {daemon.local_only_mode ? <Lock className="h-3 w-3 shrink-0" /> : null}
                  <span className="truncate">{engineModeSummary} · Zero caps</span>
                </p>
              </div>
            </div>

            <div className="mt-5 flex flex-wrap items-center justify-between gap-3 border-t border-[var(--xo-border)] pt-4 text-xs">
              <span className="text-[var(--xo-ink-muted)]">
                Active Vocabulary:{' '}
                <strong className="xo-tabular font-medium text-[var(--xo-ink)]">
                  {insights.dictionary_count} terms
                </strong>{' '}
                ·{' '}
                <strong className="xo-tabular font-medium text-[var(--xo-ink)]">
                  {insights.snippets_count} voice snippets
                </strong>
              </span>

              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => {
                    if (onNavigate) onNavigate('insights');
                    else setActiveTab('insights');
                    setInsightsSubTab('usage');
                  }}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-1 font-medium text-[var(--xo-accent)] transition hover:border-teal-700/40 hover:bg-[var(--xo-accent-soft)]"
                >
                  <span>Explore usage heatmap</span>
                  <ArrowRight className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => {
                    if (onNavigate) onNavigate('insights');
                    else setActiveTab('insights');
                    setInsightsSubTab('voice');
                  }}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-1 font-medium text-[var(--xo-accent)] transition hover:border-teal-700/40 hover:bg-[var(--xo-accent-soft)]"
                >
                  <span>Your Voice Profile</span>
                  <ArrowRight className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          </section>

          {/* Today's Dictations Live Feed */}
          <section className="space-y-4" data-testid="todays-dictations-section">
            <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
              <div className="flex items-center gap-2.5">
                <h2 className="font-serif text-2xl font-semibold tracking-tight text-[var(--xo-ink)]">
                  Today’s Dictations
                </h2>
                <span
                  data-testid="today-count-badge"
                  className="rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-0.5 text-xs font-medium text-[var(--xo-ink-muted)]"
                >
                  {todaysAllItems.length}
                </span>
                {connectionState === 'connected' ? (
                  <span className="inline-flex items-center gap-1.5 text-[11px] font-medium text-emerald-700 dark:text-emerald-300">
                    <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
                    <span>Live</span>
                  </span>
                ) : null}
              </div>

              {/* Instant Search Input */}
              <div className="relative w-full sm:max-w-xs">
                <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-[var(--xo-ink-muted)]" />
                <input
                  type="search"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  data-testid="today-search-input"
                  placeholder="Search today’s dictations…"
                  aria-label="Search today's dictations"
                  className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] py-2 pr-8 pl-9 text-sm text-[var(--xo-ink)] placeholder:text-[var(--xo-ink-muted)] focus:border-teal-600 focus:outline-none dark:focus:border-teal-400"
                />
                {searchQuery ? (
                  <button
                    type="button"
                    onClick={() => setSearchQuery('')}
                    aria-label="Clear search"
                    className="absolute top-1/2 right-2.5 -translate-y-1/2 rounded-md p-0.5 text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                ) : null}
              </div>
            </div>

            {isLoading ? (
              <div className="rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-8 text-center text-sm text-[var(--xo-ink-muted)]">
                Loading your local transcripts…
              </div>
            ) : todaysAllItems.length === 0 ? (
              <div
                data-testid="today-empty-state"
                className="rounded-2xl border border-dashed border-[var(--xo-border)] bg-[var(--xo-surface)] p-8 text-center sm:p-10"
              >
                <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-2xl bg-[var(--xo-accent-soft)] text-teal-700 dark:text-teal-300">
                  <Mic className="h-5 w-5" />
                </div>
                <h3 className="mt-3 font-serif text-xl font-semibold text-[var(--xo-ink)]">
                  No dictations yet today
                </h3>
                <p className="mx-auto mt-1.5 max-w-md text-sm leading-relaxed text-[var(--xo-ink-muted)]">
                  Hold{' '}
                  <kbd className="rounded border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-1.5 py-0.5 font-mono text-xs text-[var(--xo-ink)]">
                    {daemon.hotkey}
                  </kbd>{' '}
                  in any window or click <strong>Start Dictation</strong> above. Every cleaned
                  transcript appears here live over WebSocket.
                </p>
              </div>
            ) : filteredTodaysItems.length === 0 ? (
              <div
                data-testid="today-search-empty"
                className="rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-8 text-center text-sm text-[var(--xo-ink-muted)]"
              >
                No dictations today matched <strong className="text-[var(--xo-ink)]">“{searchQuery}”</strong>.
              </div>
            ) : (
              <div className="space-y-3" data-testid="todays-dictations-list">
                {filteredTodaysItems.map((entry) => (
                  <DictationFeedItem
                    key={entry.id}
                    entry={entry}
                    copiedId={copiedId}
                    onCopy={handleCopyEntry}
                  />
                ))}
              </div>
            )}
          </section>
        </div>
      ) : null}

      {/* ================================================================= */}
      {/* INSIGHTS VIEW — SUB-TAB 1: YOUR USAGE                             */}
      {/* ================================================================= */}
      {activeTab === 'insights' && insightsSubTab === 'usage' ? (
        <div
          id="insights-panel-usage"
          role="tabpanel"
          aria-labelledby="insights-tab-usage"
          className="space-y-6"
          data-testid="insights-usage-panel"
        >
          {/* Top 3 Hero Analytics Cards */}
          <div className="grid gap-5 lg:grid-cols-3">
            {/* 1. WPM Gauge */}
            <WpmGauge wpm={insights.average_wpm} />

            {/* 2. Fixes Made by XoProse */}
            <div
              data-testid="fixes-card"
              className="flex flex-col justify-between rounded-2xl border border-[var(--xo-border-subtle)] bg-[var(--xo-canvas)]/70 p-6"
            >
              <div>
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div
                      data-testid="fixes-total-value"
                      className="xo-tabular text-[32px] leading-none font-bold tracking-[-0.025em] text-[var(--xo-ink)]"
                    >
                      {totalCombinedFixes.toLocaleString()}
                    </div>
                    <div className="mt-1.5 text-[11px] font-semibold uppercase tracking-[0.06em] text-[var(--xo-ink-muted)]">
                      Fixes made by XoProse
                    </div>
                  </div>
                  <span className="rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-0.5 text-[11px] font-medium text-[var(--xo-ink-muted)]">
                    Auto-polished
                  </span>
                </div>
              </div>

              <div className="mt-6 space-y-3 border-t border-[var(--xo-border)] pt-4">
                <div>
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-medium text-[var(--xo-ink)]">
                      Speech &amp; phrasing cleanup
                    </span>
                    <span className="xo-tabular font-semibold text-[var(--xo-ink)]">
                      {insights.total_fixes.toLocaleString()}
                    </span>
                  </div>
                  <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-[var(--xo-border)]/70">
                    <div
                      className="h-full rounded-full bg-[var(--xo-accent)] transition-all duration-300"
                      style={{ width: `${cleanupSharePct}%` }}
                    />
                  </div>
                </div>

                <div>
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-medium text-[var(--xo-ink)]">
                      Dictionary &amp; locale rules
                    </span>
                    <span className="xo-tabular font-semibold text-[var(--xo-ink)]">
                      {insights.total_dict_fixes.toLocaleString()}
                    </span>
                  </div>
                  <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-[var(--xo-border)]/70">
                    <div
                      className="h-full rounded-full bg-amber-600 transition-all duration-300 dark:bg-amber-400"
                      style={{ width: `${dictSharePct}%` }}
                    />
                  </div>
                </div>
              </div>
            </div>

            {/* 3. Total Words Dictated + Desktop vs Mobile Split */}
            <div
              data-testid="device-split-card"
              className="flex flex-col justify-between rounded-2xl border border-[var(--xo-border-subtle)] bg-[var(--xo-canvas)]/70 p-6"
            >
              <div>
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div
                      data-testid="insights-total-words"
                      className="xo-tabular text-[32px] leading-none font-bold tracking-[-0.025em] text-[var(--xo-ink)]"
                    >
                      {insights.total_words.toLocaleString()}
                    </div>
                    <div className="mt-1.5 text-[11px] font-semibold uppercase tracking-[0.06em] text-[var(--xo-ink-muted)]">
                      Total words dictated
                    </div>
                  </div>
                  <span className="rounded-full border border-teal-700/20 bg-[var(--xo-accent-soft)] px-2.5 py-0.5 text-[11px] font-semibold text-teal-800 dark:border-teal-400/25 dark:text-teal-300">
                    Unlimited
                  </span>
                </div>

                <p className="mt-3 text-xs text-[var(--xo-ink-muted)]">
                  Across {insights.total_dictations.toLocaleString()} total{' '}
                  {insights.total_dictations === 1 ? 'dictation' : 'dictations'}
                </p>
              </div>

              <div className="mt-5 space-y-3 border-t border-[var(--xo-border)] pt-4">
                <div className="text-xs font-medium text-[var(--xo-ink)]">
                  Desktop vs. Mobile Split
                </div>

                <div
                  data-testid="device-split-bar"
                  className="flex h-3 w-full overflow-hidden rounded-full bg-[var(--xo-surface-subtle)]"
                >
                  {desktopBarPct > 0 ? (
                    <div
                      className="h-full bg-teal-700 transition-all duration-300 dark:bg-teal-400"
                      style={{ width: `${desktopBarPct}%` }}
                      title={`Desktop: ${insights.device_split.desktop_words.toLocaleString()} words (${insights.device_split.desktop_percent}%)`}
                    />
                  ) : null}
                  {mobileBarPct > 0 ? (
                    <div
                      className="h-full bg-amber-500 transition-all duration-300 dark:bg-amber-400"
                      style={{ width: `${mobileBarPct}%` }}
                      title={`Mobile: ${insights.device_split.mobile_words.toLocaleString()} words (${insights.device_split.mobile_percent}%)`}
                    />
                  ) : null}
                </div>

                <div className="grid grid-cols-2 gap-2 text-xs">
                  <div className="flex items-center gap-2">
                    <span className="h-2.5 w-2.5 shrink-0 rounded-full bg-teal-700 dark:bg-teal-400" />
                    <div className="min-w-0">
                      <div className="flex items-center gap-1 font-medium text-[var(--xo-ink)]">
                        <Monitor className="h-3 w-3 text-[var(--xo-ink-muted)]" />
                        <span>Desktop</span>
                      </div>
                      <div className="text-[11px] text-[var(--xo-ink-muted)]">
                        {insights.device_split.desktop_words.toLocaleString()}w (
                        {insights.device_split.desktop_percent}%)
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center gap-2">
                    <span className="h-2.5 w-2.5 shrink-0 rounded-full bg-amber-500 dark:bg-amber-400" />
                    <div className="min-w-0">
                      <div className="flex items-center gap-1 font-medium text-[var(--xo-ink)]">
                        <Smartphone className="h-3 w-3 text-[var(--xo-ink-muted)]" />
                        <span>Mobile</span>
                      </div>
                      <div className="text-[11px] text-[var(--xo-ink-muted)]">
                        {insights.device_split.mobile_words.toLocaleString()}w (
                        {insights.device_split.mobile_percent}%)
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>

          {/* Bottom 2-Column Row: Desktop Usage + Streak Heatmap (Wispr Flow layout) */}
          <div className="grid gap-5 lg:grid-cols-2">
            {/* Desktop Usage Breakdown by Category */}
            <section
              data-testid="desktop-breakdown-card"
              className="flex flex-col justify-between rounded-2xl border border-[var(--xo-border-subtle)] bg-[var(--xo-canvas)]/70 p-6"
            >
              <div className="flex items-baseline justify-between gap-2">
                <h2 className="text-[22px] font-bold tracking-[-0.02em] text-[var(--xo-ink)]">
                  Desktop usage
                </h2>
                <span className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[var(--xo-ink-muted)]">
                  6 Categories
                </span>
              </div>

              <div className="mt-5 space-y-3.5">
                {sortedDesktopCategories.map((catItem) => {
                  const Icon = CATEGORY_ICON_MAP[catItem.category] ?? Layers;
                  const barWidth =
                    maxCategoryWords > 0 && catItem.words > 0
                      ? Math.max(8, Math.round((catItem.words / maxCategoryWords) * 100))
                      : 0;

                  return (
                    <div
                      key={catItem.category}
                      data-testid={`desktop-category-${catItem.category.toLowerCase().replace(/\s+/g, '-')}`}
                      className="flex items-center gap-3"
                    >
                      <span
                        title={catItem.category}
                        className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-[var(--xo-ink-muted)]"
                      >
                        <Icon className="h-4 w-4" />
                      </span>

                      <div className="flex min-w-0 flex-1 items-center gap-3">
                        <div className="relative h-7 flex-1 overflow-hidden rounded-lg bg-[var(--xo-surface)]/80">
                          {catItem.words > 0 ? (
                            <div
                              className="flex h-full items-center rounded-lg bg-[var(--xo-accent)] px-2.5 text-[11px] font-semibold text-white transition-all duration-300 dark:text-stone-950"
                              style={{ width: `${Math.max(barWidth, 12)}%` }}
                            >
                              <span className="xo-tabular">{Math.round(catItem.percent)}%</span>
                            </div>
                          ) : (
                            <div className="flex h-full items-center px-2.5 text-[11px] font-medium text-[var(--xo-ink-muted)]">
                              <span className="xo-tabular">0%</span>
                            </div>
                          )}
                        </div>

                        <div className="w-36 shrink-0 truncate text-right text-[11px] font-medium uppercase tracking-[0.04em] text-[var(--xo-ink-muted)]">
                          <span className="xo-tabular font-semibold text-[var(--xo-ink)]">
                            {catItem.words.toLocaleString()}w
                          </span>{' '}
                          · {catItem.category}
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>

            {/* GitHub-Style Activity Streak Heatmap */}
            <section
              data-testid="streak-heatmap-card"
              className="flex flex-col justify-between rounded-2xl border border-[var(--xo-border-subtle)] bg-[var(--xo-canvas)]/70 p-6"
            >
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h2 className="xo-tabular text-[22px] font-bold tracking-[-0.02em] text-[var(--xo-ink)]">
                  {insights.current_streak_days} day streak
                </h2>
                <span className="xo-tabular text-[11px] font-semibold uppercase tracking-[0.06em] text-[var(--xo-ink-muted)]">
                  Longest streak · {insights.longest_streak_days}{' '}
                  {insights.longest_streak_days === 1 ? 'day' : 'days'}
                </span>
              </div>

            {/* Heatmap Grid */}
            <div className="mt-5 overflow-x-auto pb-2">
              <div className="inline-flex min-w-full flex-col gap-1.5">
                {/* Month header row */}
                <div className="flex items-center gap-1.5 pl-8">
                  {heatmapWeeks.map((week, wIdx) => (
                    <div
                      key={wIdx}
                      className="w-3.5 shrink-0 text-[10px] font-medium text-[var(--xo-ink-muted)]"
                    >
                      {week.monthLabel}
                    </div>
                  ))}
                </div>

                {/* Weekday rows + week columns */}
                <div className="flex items-start gap-1.5">
                  <div className="flex w-6.5 shrink-0 flex-col gap-1.5 pt-0.5 text-[10px] text-[var(--xo-ink-muted)]">
                    {WEEKDAY_LABELS.map((lbl, idx) => (
                      <div key={idx} className="flex h-3.5 items-center leading-none">
                        {lbl}
                      </div>
                    ))}
                  </div>

                  <div className="flex items-center gap-1.5" data-testid="heatmap-grid">
                    {heatmapWeeks.map((week, wIdx) => (
                      <div key={wIdx} className="flex flex-col gap-1.5">
                        {week.days.map((cell) => {
                          if (cell.isPadding) {
                            return <span key={cell.date} className="h-3.5 w-3.5 shrink-0" />;
                          }
                          const level = getHeatmapIntensityLevel(cell.words, maxDailyWords);
                          const tooltipText = `${formatShortDate(cell.date)} · ${cell.words.toLocaleString()} words · ${cell.count} ${cell.count === 1 ? 'dictation' : 'dictations'}`;
                          return (
                            <button
                              key={cell.date}
                              type="button"
                              data-testid={`heatmap-day-${cell.date}`}
                              data-intensity={level}
                              title={tooltipText}
                              aria-label={tooltipText}
                              onMouseEnter={() =>
                                setHoveredDay({
                                  date: cell.date,
                                  words: cell.words,
                                  count: cell.count,
                                })
                              }
                              onFocus={() =>
                                setHoveredDay({
                                  date: cell.date,
                                  words: cell.words,
                                  count: cell.count,
                                })
                              }
                              onMouseLeave={() => setHoveredDay(null)}
                              className={`h-3.5 w-3.5 shrink-0 cursor-pointer rounded-[4px] border transition hover:ring-2 hover:ring-[var(--xo-accent)] focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600 ${HEATMAP_CELL_CLASSES[level]}`}
                            />
                          );
                        })}
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </div>

            {/* Live Tooltip Readout + Legend */}
            <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-[var(--xo-border)] pt-3 text-xs">
              <div
                data-testid="heatmap-tooltip"
                className="text-[var(--xo-ink-muted)]"
                aria-live="polite"
              >
                {defaultTooltipDay ? (
                  <>
                    <strong className="font-medium text-[var(--xo-ink)]">
                      {formatShortDate(defaultTooltipDay.date)}
                    </strong>
                    {' · '}
                    <span>{defaultTooltipDay.words.toLocaleString()} words</span>
                    {' · '}
                    <span>
                      {defaultTooltipDay.count}{' '}
                      {defaultTooltipDay.count === 1 ? 'dictation' : 'dictations'}
                    </span>
                  </>
                ) : (
                  <span>Hover any square to inspect daily dictation volume</span>
                )}
              </div>

              <div className="flex items-center gap-1.5 text-[11px] text-[var(--xo-ink-muted)]">
                <span>Less</span>
                {([0, 1, 2, 3, 4] as const).map((lvl) => (
                  <span
                    key={lvl}
                    className={`h-3 w-3 rounded-[3px] border ${HEATMAP_CELL_CLASSES[lvl]}`}
                  />
                ))}
                <span>More</span>
              </div>
            </div>
            </section>
          </div>
        </div>
      ) : null}

      {/* ================================================================= */}
      {/* INSIGHTS VIEW — SUB-TAB 2: YOUR VOICE                             */}
      {/* ================================================================= */}
      {activeTab === 'insights' && insightsSubTab === 'voice' ? (
        <div
          id="insights-panel-voice"
          role="tabpanel"
          aria-labelledby="insights-tab-voice"
          className="space-y-6"
          data-testid="insights-voice-panel"
        >
          {/* Editorial Voice Profile Banner + Shareable Copy Summary Action */}
          <section className="flex flex-col justify-between gap-4 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-5 shadow-xs sm:flex-row sm:items-center sm:p-6">
            <div className="space-y-1">
              <div className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-teal-700 dark:text-teal-300">
                <ShieldCheck className="h-3.5 w-3.5" />
                <span>Private On-Device Voice Fingerprint</span>
              </div>
              <h2 className="font-serif text-2xl font-semibold text-[var(--xo-ink)]">
                Your Voice, Analysed 100% Locally
              </h2>
              <p className="max-w-xl text-xs leading-relaxed text-[var(--xo-ink-muted)] sm:text-sm">
                Computed directly from your local SQLite history and custom dictionary, never
                uploaded or used to train external models.
              </p>
            </div>

            <button
              type="button"
              onClick={handleCopyVoiceProfile}
              data-testid="copy-voice-profile-btn"
              className={`inline-flex shrink-0 cursor-pointer items-center gap-2 rounded-xl border px-4 py-2.5 text-xs font-semibold transition ${
                copiedProfile
                  ? 'border-emerald-600/35 bg-emerald-600/12 text-emerald-800 dark:border-emerald-400/35 dark:bg-emerald-400/15 dark:text-emerald-300'
                  : 'border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] text-[var(--xo-ink)] hover:border-teal-700/40 hover:text-teal-800 dark:hover:border-teal-400/40 dark:hover:text-teal-300'
              }`}
            >
              {copiedProfile ? (
                <>
                  <Check className="h-4 w-4" />
                  <span>Copied Voice Summary!</span>
                </>
              ) : (
                <>
                  <Share2 className="h-4 w-4" />
                  <span>Copy Shareable Summary</span>
                </>
              )}
            </button>
          </section>

          {/* 4 Local Voice Profile Cards */}
          <div className="grid gap-5 md:grid-cols-2" data-testid="voice-profile-grid">
            {/* Card 1: Catchphrase */}
            <article
              data-testid="vp-catchphrase"
              className="flex flex-col justify-between rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-5 shadow-xs sm:p-6"
            >
              <div>
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-teal-700 dark:text-teal-300">
                    <MessageSquareQuote className="h-4 w-4" />
                    <span>Signature Catchphrase</span>
                  </div>
                  {vp.catchphrase.count > 0 ? (
                    <span className="rounded-full border border-teal-700/20 bg-[var(--xo-accent-soft)] px-2.5 py-0.5 text-[11px] font-medium text-teal-800 dark:border-teal-400/25 dark:text-teal-300">
                      {vp.catchphrase.count}× spoken
                    </span>
                  ) : null}
                </div>

                {vp.catchphrase.value ? (
                  <p
                    dir="auto"
                    className="mt-4 font-serif text-2xl font-semibold italic tracking-tight text-[var(--xo-ink)] sm:text-3xl"
                  >
                    “{vp.catchphrase.value}”
                  </p>
                ) : (
                  <p className="mt-4 font-serif text-xl font-medium text-[var(--xo-ink-muted)]">
                    No repeated phrase yet
                  </p>
                )}
              </div>

              <p className="mt-4 border-t border-[var(--xo-border)] pt-3 text-xs text-[var(--xo-ink-muted)]">
                {vp.catchphrase.value
                  ? 'Your most repeated meaningful 2–4 word expression across cleaned dictations.'
                  : 'Keep dictating naturally. Once a meaningful 2–4 word phrase repeats, it surfaces here.'}
              </p>
            </article>

            {/* Card 2: Most Used Word */}
            <article
              data-testid="vp-most-used-word"
              className="flex flex-col justify-between rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-5 shadow-xs sm:p-6"
            >
              <div>
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-teal-700 dark:text-teal-300">
                    <BookOpen className="h-4 w-4" />
                    <span>Most Used Word</span>
                  </div>
                  {vp.most_used_word.count > 0 ? (
                    <span className="rounded-full border border-teal-700/20 bg-[var(--xo-accent-soft)] px-2.5 py-0.5 text-[11px] font-medium text-teal-800 dark:border-teal-400/25 dark:text-teal-300">
                      {vp.most_used_word.count}× used
                    </span>
                  ) : null}
                </div>

                {vp.most_used_word.value ? (
                  <p
                    dir="auto"
                    className="mt-4 font-serif text-3xl font-semibold tracking-tight text-[var(--xo-ink)]"
                  >
                    {vp.most_used_word.value}
                  </p>
                ) : (
                  <p className="mt-4 font-serif text-xl font-medium text-[var(--xo-ink-muted)]">
                    Awaiting vocabulary
                  </p>
                )}
              </div>

              <p className="mt-4 border-t border-[var(--xo-border)] pt-3 text-xs text-[var(--xo-ink-muted)]">
                {vp.most_used_word.value
                  ? 'Top recurring content word in English (British) or Urdu, excluding stop words and fillers.'
                  : 'Dictate a few thoughts to discover your signature vocabulary.'}
              </p>
            </article>

            {/* Card 3: Most Corrected Word */}
            <article
              data-testid="vp-most-corrected-word"
              className="flex flex-col justify-between rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-5 shadow-xs sm:p-6"
            >
              <div>
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-teal-700 dark:text-teal-300">
                    <Wand2 className="h-4 w-4" />
                    <span>Most Corrected Word</span>
                  </div>
                  <div className="flex items-center gap-1.5">
                    {vp.most_corrected_word.source ? (
                      <span className="rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-[var(--xo-ink-muted)]">
                        {vp.most_corrected_word.source === 'locale_spelling'
                          ? 'UK Spelling'
                          : vp.most_corrected_word.source === 'dictionary'
                            ? 'Dictionary'
                            : 'Speech Habit'}
                      </span>
                    ) : null}
                    {vp.most_corrected_word.count > 0 ? (
                      <span className="rounded-full border border-emerald-600/25 bg-emerald-600/10 px-2.5 py-0.5 text-[11px] font-medium text-emerald-800 dark:border-emerald-400/25 dark:text-emerald-300">
                        {vp.most_corrected_word.count}× fixed
                      </span>
                    ) : null}
                  </div>
                </div>

                {vp.most_corrected_word.from_word && vp.most_corrected_word.to_word ? (
                  <div className="mt-4 flex flex-wrap items-center gap-2.5">
                    <span className="rounded-xl border border-rose-500/25 bg-rose-500/8 px-3 py-1 font-mono text-sm text-rose-700 line-through dark:text-rose-300">
                      {vp.most_corrected_word.from_word}
                    </span>
                    <ArrowRight className="h-4 w-4 text-[var(--xo-ink-muted)]" />
                    <span className="rounded-xl border border-teal-700/25 bg-[var(--xo-accent-soft)] px-3 py-1 font-serif text-xl font-semibold text-teal-800 dark:border-teal-400/30 dark:text-teal-300">
                      {vp.most_corrected_word.to_word}
                    </span>
                  </div>
                ) : (
                  <p className="mt-4 font-serif text-xl font-medium text-[var(--xo-ink-muted)]">
                    No word substitutions yet
                  </p>
                )}
              </div>

              <p className="mt-4 border-t border-[var(--xo-border)] pt-3 text-xs text-[var(--xo-ink-muted)]">
                {vp.most_corrected_word.value
                  ? vp.most_corrected_word.source === 'locale_spelling'
                    ? 'Automatic US → British English spelling normalization applied by XoProse (not a speaking error).'
                    : vp.most_corrected_word.source === 'dictionary'
                      ? 'Matched your Custom Dictionary alias automatically during local transcription.'
                      : 'Detected locally from Raw vs. Cleaned transcript diffs where phrasing was tightened.'
                  : 'Automatic British English spelling & custom dictionary replacements appear here once triggered.'}
              </p>
            </article>

            {/* Card 4: Peak Flow Time */}
            <article
              data-testid="vp-peak-flow-time"
              className="flex flex-col justify-between rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-5 shadow-xs sm:p-6"
            >
              <div>
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-teal-700 dark:text-teal-300">
                    <Clock className="h-4 w-4" />
                    <span>Peak Flow Time</span>
                  </div>
                  {vp.peak_flow_time.period_label ? (
                    <span className="rounded-full border border-teal-700/20 bg-[var(--xo-accent-soft)] px-2.5 py-0.5 text-[11px] font-medium text-teal-800 dark:border-teal-400/25 dark:text-teal-300">
                      {vp.peak_flow_time.period_label} Flow
                    </span>
                  ) : null}
                </div>

                {vp.peak_flow_time.value ? (
                  <div className="mt-4">
                    <p className="font-serif text-2xl font-semibold tracking-tight text-[var(--xo-ink)] sm:text-3xl">
                      {vp.peak_flow_time.value}
                    </p>
                    <p className="mt-1 text-xs text-[var(--xo-ink-muted)]">
                      {vp.peak_flow_time.words.toLocaleString()} words across{' '}
                      {vp.peak_flow_time.count}{' '}
                      {vp.peak_flow_time.count === 1 ? 'dictation' : 'dictations'} (local time)
                    </p>
                  </div>
                ) : (
                  <p className="mt-4 font-serif text-xl font-medium text-[var(--xo-ink-muted)]">
                    No hourly rhythm yet
                  </p>
                )}

                {/* 24-hour rhythm sparkline */}
                <div
                  className="mt-4 flex h-10 items-end gap-1"
                  aria-label="24-hour dictation volume distribution"
                >
                  {(vp.peak_flow_time.hourly_words ?? new Array<number>(24).fill(0)).map(
                    (wordsInHour, hr) => {
                      const isPeak = vp.peak_flow_time.hour === hr && wordsInHour > 0;
                      const barHeightPct =
                        wordsInHour > 0
                          ? Math.max(18, Math.round((wordsInHour / maxHourlyWords) * 100))
                          : 10;
                      return (
                        <div
                          key={hr}
                          title={`${String(hr).padStart(2, '0')}:00 · ${wordsInHour.toLocaleString()} words`}
                          className={`flex-1 rounded-t-xs transition-all duration-300 ${
                            isPeak
                              ? 'bg-teal-700 dark:bg-teal-400'
                              : wordsInHour > 0
                                ? 'bg-teal-600/40 dark:bg-teal-400/35'
                                : 'bg-[var(--xo-surface-subtle)]'
                          }`}
                          style={{ height: `${barHeightPct}%` }}
                        />
                      );
                    },
                  )}
                </div>
              </div>

              <div className="mt-3 flex items-center justify-between border-t border-[var(--xo-border)] pt-3 text-[11px] text-[var(--xo-ink-muted)]">
                <span className="inline-flex items-center gap-1">
                  <Keyboard className="h-3 w-3" />
                  <span>00:00</span>
                </span>
                <span>12:00</span>
                <span>23:00</span>
              </div>
            </article>
          </div>
        </div>
      ) : null}

      {/* ================================================================= */}
      {/* INSIGHTS VIEW — SUB-TAB 3: WEEKLY SPEAKING DIGEST                 */}
      {/* ================================================================= */}
      {activeTab === 'insights' && insightsSubTab === 'digest' ? (
        <div
          id="insights-panel-digest"
          role="tabpanel"
          aria-labelledby="insights-tab-digest"
          className="space-y-6"
          data-testid="insights-digest-panel"
        >
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-5 shadow-xs">
            <div>
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-teal-700 dark:text-teal-300">
                <Sparkles className="h-4 w-4" />
                <span>Weekly Speaking Tutor · {digest?.period_label || 'Last 7 days'}</span>
              </div>
              <h2 className="mt-1 font-serif text-2xl font-semibold tracking-tight text-[var(--xo-ink)]">
                Your Weekly Speaking Digest
              </h2>
              <p className="mt-1 text-xs text-[var(--xo-ink-muted)]">
                Compares your past 7 days against the prior week to highlight strengths, habits to refine, and real before-and-after examples.
              </p>
            </div>
            {digest?.should_prompt ? (
              <button
                type="button"
                onClick={() => void handleDismissDigest()}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-3 py-1.5 text-xs font-medium text-[var(--xo-ink)] transition hover:border-teal-700/40"
              >
                <Check className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
                <span>Mark Week Reviewed</span>
              </button>
            ) : null}
          </div>

          {!digest || !digest.has_data ? (
            <div className="rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-6 text-sm text-[var(--xo-ink-muted)]">
              Dictate a few times this week to unlock your Weekly Speaking Digest.
            </div>
          ) : (
            <>
              {pinnedDrill ? (
                <div
                  data-testid="pinned-weekly-focus"
                  className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-teal-700/25 bg-[var(--xo-accent-soft)]/60 px-4 py-3 text-xs"
                >
                  <div className="flex min-w-0 items-center gap-2">
                    <Pin className="h-3.5 w-3.5 shrink-0 text-teal-700 dark:text-teal-300" />
                    <span className="font-semibold uppercase tracking-wider text-teal-800 dark:text-teal-300">
                      This Week’s Focus:
                    </span>
                    <span className="truncate font-medium text-[var(--xo-ink)]">{pinnedDrill}</span>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleTogglePinDrill(pinnedDrill)}
                    className="cursor-pointer rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-1 text-[11px] font-medium text-[var(--xo-ink-muted)] transition hover:text-[var(--xo-ink)]"
                  >
                    Unpin
                  </button>
                </div>
              ) : null}

              {/* 4 Weekly KPI Cards */}
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <div className="rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-4">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--xo-ink-muted)]">
                    Weekly Volume
                  </div>
                  <div className="mt-1.5 font-serif text-2xl font-semibold text-[var(--xo-ink)]">
                    {digest.current.words.toLocaleString()} words
                  </div>
                  <div className="mt-1 text-xs text-[var(--xo-ink-muted)]">
                    {digest.current.dictations} dictations (prev: {digest.previous.dictations})
                  </div>
                </div>

                <div className="rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-4">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--xo-ink-muted)]">
                    Speaking Pace
                  </div>
                  <div className="mt-1.5 font-serif text-2xl font-semibold text-[var(--xo-ink)]">
                    {digest.current.avg_wpm} WPM
                  </div>
                  <div className="mt-1 text-xs text-[var(--xo-ink-muted)]">
                    {digest.wpm_delta !== null
                      ? `${digest.wpm_delta >= 0 ? '+' : ''}${digest.wpm_delta} vs last week`
                      : 'Target zone: 120–155 WPM'}
                  </div>
                </div>

                <div className="rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-4">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--xo-ink-muted)]">
                    Fixes / Dictation
                  </div>
                  <div className="mt-1.5 font-serif text-2xl font-semibold text-[var(--xo-ink)]">
                    {digest.current.fixes_per_dictation}
                  </div>
                  <div className="mt-1 text-xs text-[var(--xo-ink-muted)]">
                    {digest.fixes_delta !== null
                      ? `${digest.fixes_delta >= 0 ? '+' : ''}${digest.fixes_delta} vs last week`
                      : `${digest.current.fixes} total fixes this week`}
                  </div>
                </div>

                <div className="rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-4">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--xo-ink-muted)]">
                    Vocabulary Richness
                  </div>
                  <div className="mt-1.5 font-serif text-2xl font-semibold text-teal-700 dark:text-teal-300">
                    {digest.current.vocab_diversity_pct}%
                  </div>
                  <div className="mt-1 text-xs text-[var(--xo-ink-muted)]">
                    Unique content words ratio
                  </div>
                </div>
              </div>

              {/* Strengths vs. Needs Work */}
              <div className="grid gap-4 md:grid-cols-2">
                <article className="rounded-2xl border border-emerald-600/25 bg-[var(--xo-surface)] p-5">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-emerald-700 dark:text-emerald-300">
                    What’s Working Well
                  </h3>
                  <ul className="mt-3 space-y-2 text-sm text-[var(--xo-ink)]">
                    {digest.strengths.length > 0 ? (
                      digest.strengths.map((item, i) => (
                        <li key={i} className="flex items-start gap-2">
                          <Check className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600 dark:text-emerald-400" />
                          <span>{item}</span>
                        </li>
                      ))
                    ) : (
                      <li className="text-[var(--xo-ink-muted)]">
                        Keep dictating to establish your baseline strengths.
                      </li>
                    )}
                  </ul>
                </article>

                <article className="rounded-2xl border border-amber-600/25 bg-[var(--xo-surface)] p-5">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-amber-800 dark:text-amber-300">
                    Areas That Need Work
                  </h3>
                  <ul className="mt-3 space-y-2 text-sm text-[var(--xo-ink)]">
                    {digest.improvements.length > 0 ? (
                      digest.improvements.map((item, i) => (
                        <li key={i} className="flex items-start gap-2">
                          <ArrowRight className="mt-0.5 h-4 w-4 shrink-0 text-amber-600 dark:text-amber-400" />
                          <span>{item}</span>
                        </li>
                      ))
                    ) : (
                      <li className="text-[var(--xo-ink-muted)]">
                        No major weak spots detected this week. Great consistency!
                      </li>
                    )}
                  </ul>
                </article>
              </div>

              {/* Top Fillers + Interactive Practice Drills */}
              <div className="grid gap-4 lg:grid-cols-5">
                <article className="rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-5 lg:col-span-2">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--xo-ink-muted)]">
                    Top Filler Words Detected
                  </h3>
                  {digest.current.top_fillers.length > 0 ? (
                    <div className="mt-3 flex flex-wrap gap-2">
                      {digest.current.top_fillers.map((f) => (
                        <span
                          key={f.word}
                          className="inline-flex items-center gap-1.5 rounded-full border border-amber-600/25 bg-amber-500/10 px-3 py-1 text-xs font-medium text-amber-900 dark:text-amber-200"
                        >
                          <span>“{f.word}”</span>
                          <span className="font-mono text-[11px] opacity-80">{f.count}×</span>
                        </span>
                      ))}
                    </div>
                  ) : (
                    <p className="mt-3 text-sm text-[var(--xo-ink-muted)]">
                      Zero common filler words caught in raw speech this week.
                    </p>
                  )}

                  {(digest.current.habit_fixes !== undefined ||
                    digest.current.system_fixes !== undefined) ? (
                    <div className="mt-4 border-t border-[var(--xo-border)] pt-3 text-xs text-[var(--xo-ink-muted)]">
                      <span className="font-medium text-[var(--xo-ink)]">
                        {digest.current.habit_fixes ?? 0}
                      </span>{' '}
                      speech &amp; phrasing cleanups ·{' '}
                      <span className="font-medium text-[var(--xo-ink)]">
                        {digest.current.system_fixes ?? 0}
                      </span>{' '}
                      dictionary &amp; locale rules
                    </div>
                  ) : null}
                </article>

                <article className="rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-5 lg:col-span-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-teal-700 dark:text-teal-300">
                      Interactive Drills for Next Week
                    </h3>
                    <span className="text-[11px] text-[var(--xo-ink-muted)]">
                      Rehearse 30s or pin 1 focus
                    </span>
                  </div>

                  <div className="mt-3 space-y-3">
                    {digest.drills.map((drill, i) => {
                      const isPinned = pinnedDrill === drill;
                      const isPracticing = activePracticeDrill === i;
                      const take = practiceResults[i];
                      return (
                        <div
                          key={i}
                          data-testid={`digest-drill-card-${i}`}
                          className={`rounded-xl border p-3.5 transition ${
                            isPinned
                              ? 'border-teal-700/35 bg-[var(--xo-accent-soft)]/35'
                              : 'border-[var(--xo-border)] bg-[var(--xo-surface-subtle)]/50'
                          }`}
                        >
                          <div className="flex flex-col justify-between gap-2.5 sm:flex-row sm:items-start">
                            <div className="flex items-start gap-2 text-sm text-[var(--xo-ink)]">
                              <span className="mt-0.5 font-mono text-xs font-semibold text-teal-700 dark:text-teal-300">
                                {i + 1}.
                              </span>
                              <span className="leading-snug">{drill}</span>
                            </div>

                            <div className="flex shrink-0 items-center gap-1.5">
                              <button
                                type="button"
                                onClick={() => handleTogglePinDrill(drill)}
                                aria-pressed={isPinned}
                                className={`inline-flex cursor-pointer items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-medium transition ${
                                  isPinned
                                    ? 'border-teal-700/35 bg-[var(--xo-accent-soft)] text-teal-800 dark:border-teal-400/35 dark:text-teal-300'
                                    : 'border-[var(--xo-border)] bg-[var(--xo-surface)] text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]'
                                }`}
                              >
                                <Bookmark className="h-3 w-3" />
                                <span>{isPinned ? 'Pinned' : 'Pin'}</span>
                              </button>

                              {!isPracticing ? (
                                <button
                                  type="button"
                                  disabled={isRecording || isProcessing}
                                  onClick={() => handleStartPracticeDrill(i)}
                                  data-testid={`practice-drill-btn-${i}`}
                                  className="inline-flex cursor-pointer items-center gap-1 rounded-lg bg-teal-700 px-2.5 py-1 text-[11px] font-semibold text-white transition hover:bg-teal-800 disabled:cursor-not-allowed disabled:opacity-50 dark:bg-teal-500 dark:text-stone-950 dark:hover:bg-teal-400"
                                >
                                  <Mic className="h-3 w-3" />
                                  <span>{take ? 'Retry 30s' : 'Practice 30s'}</span>
                                </button>
                              ) : null}
                            </div>
                          </div>

                          {isPracticing ? (
                            <div
                              data-testid={`practice-live-panel-${i}`}
                              className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-stone-800 bg-[#121316] px-3 py-2 text-xs text-white"
                            >
                              <div className="flex items-center gap-2.5">
                                <span className="flex h-4 items-center gap-[2px]" aria-hidden="true">
                                  {waveformBars.slice(0, 7).map((lvl, idx) => (
                                    <span
                                      key={idx}
                                      className="w-[2.5px] rounded-full bg-teal-300 transition-all duration-100"
                                      style={{ height: `${Math.max(4, Math.round(lvl * 14))}px` }}
                                    />
                                  ))}
                                </span>
                                <span className="xo-tabular font-mono text-[11px] text-teal-300">
                                  {isProcessing ? 'Analysing…' : `${practiceSecondsLeft}s`}
                                </span>
                                <span className="text-[11px] text-stone-300">
                                  {isProcessing
                                    ? 'Checking pace & fillers'
                                    : 'Speak naturally for 1–2 sentences'}
                                </span>
                              </div>

                              {isRecording ? (
                                <div className="flex items-center gap-1.5">
                                  <button
                                    type="button"
                                    onClick={handleCancelPracticeDrill}
                                    className="cursor-pointer rounded-md bg-white/12 px-2 py-1 text-[11px] text-stone-200 transition hover:bg-white/20"
                                  >
                                    Cancel
                                  </button>
                                  <button
                                    type="button"
                                    onClick={onStopDictation}
                                    className="inline-flex cursor-pointer items-center gap-1 rounded-md bg-white px-2.5 py-1 text-[11px] font-semibold text-stone-950 transition hover:bg-stone-200"
                                  >
                                    <Square className="h-2.5 w-2.5 fill-current" />
                                    <span>Finish</span>
                                  </button>
                                </div>
                              ) : null}
                            </div>
                          ) : null}

                          {take && !isPracticing ? (
                            <div
                              data-testid={`practice-feedback-${i}`}
                              className="mt-3 space-y-1.5 rounded-xl border border-teal-700/20 bg-[var(--xo-surface)] p-3 text-xs"
                            >
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <span className="font-semibold text-teal-800 dark:text-teal-300">
                                  Latest Practice Take
                                </span>
                                <div className="flex flex-wrap items-center gap-2 font-mono text-[11px]">
                                  <span className="rounded-md bg-[var(--xo-surface-subtle)] px-2 py-0.5 text-[var(--xo-ink)]">
                                    {take.wpm > 0 ? `${take.wpm} WPM` : `${take.wordCount} words`}
                                  </span>
                                  <span
                                    className={`rounded-md px-2 py-0.5 ${
                                      take.fillersCaught.length === 0
                                        ? 'bg-emerald-600/12 text-emerald-800 dark:text-emerald-300'
                                        : 'bg-amber-500/12 text-amber-800 dark:text-amber-300'
                                    }`}
                                  >
                                    {take.fillersCaught.length === 0
                                      ? '0 fillers'
                                      : `${take.fillersCaught.length} filler (${take.fillersCaught.join(', ')})`}
                                  </span>
                                </div>
                              </div>
                              <p dir="auto" className="text-[var(--xo-ink-muted)]">
                                “{take.cleanedText}”
                              </p>
                            </div>
                          ) : null}
                        </div>
                      );
                    })}
                  </div>
                </article>
              </div>

              {/* Inline Before -> After Diff Cards */}
              {digest.current.examples.length > 0 ? (
                <section
                  data-testid="digest-inline-diffs"
                  className="space-y-3 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--xo-ink-muted)]">
                      Key Examples From This Week (Before → After)
                    </h3>
                    <span className="text-[11px] text-[var(--xo-ink-muted)]">
                      Removed words in rose · refined phrasing in teal
                    </span>
                  </div>

                  <div className="space-y-3">
                    {digest.current.examples.map((ex, i) => {
                      const diff = computeWordDiff(ex.statement, ex.recommendation);
                      const categoryLabel =
                        ex.fix_category === 'filler_cleanup'
                          ? 'Speaking Habit'
                          : ex.fix_category === 'locale_spelling'
                            ? 'Locale & Dictionary'
                            : 'Clarity Polish';
                      return (
                        <article
                          key={i}
                          data-testid={`digest-example-card-${i}`}
                          className="rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)]/40 p-4"
                        >
                          <div className="mb-2.5 flex items-center justify-between gap-2">
                            <span className="rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-[var(--xo-ink-muted)]">
                              {categoryLabel}
                            </span>
                            <span className="text-[11px] text-[var(--xo-ink-muted)]">
                              {ex.rationale}
                            </span>
                          </div>

                          <div className="grid gap-3 md:grid-cols-2">
                            <div className="rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] p-3">
                              <div className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-[var(--xo-ink-muted)]">
                                Spoken (Raw)
                              </div>
                              <p dir="auto" className="text-xs leading-relaxed text-[var(--xo-ink-muted)] sm:text-[13px]">
                                {diff.beforeTokens.map((tok, idx) => (
                                  <span key={idx}>
                                    {idx > 0 ? ' ' : ''}
                                    {tok.kind === 'removed' ? (
                                      <span className="rounded bg-rose-500/12 px-1 text-rose-700 line-through dark:text-rose-300">
                                        {tok.text}
                                      </span>
                                    ) : (
                                      tok.text
                                    )}
                                  </span>
                                ))}
                              </p>
                            </div>

                            <div className="rounded-lg border border-teal-700/20 bg-[var(--xo-surface)] p-3">
                              <div className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-teal-700 dark:text-teal-300">
                                Refined (After)
                              </div>
                              <p dir="auto" className="text-xs leading-relaxed text-[var(--xo-ink)] sm:text-[13px]">
                                {diff.afterTokens.map((tok, idx) => (
                                  <span key={idx}>
                                    {idx > 0 ? ' ' : ''}
                                    {tok.kind === 'added' ? (
                                      <span className="rounded bg-[var(--xo-accent-soft)] px-1 font-medium text-teal-800 dark:text-teal-300">
                                        {tok.text}
                                      </span>
                                    ) : (
                                      tok.text
                                    )}
                                  </span>
                                ))}
                              </p>
                            </div>
                          </div>
                        </article>
                      );
                    })}
                  </div>
                </section>
              ) : null}
            </>
          )}

          <PhraseCoachingSection
            report={phraseCoaching}
            onRefresh={() => void refreshDashboardData()}
          />
        </div>
      ) : null}
    </div>
  );
}
