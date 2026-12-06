import { useState } from 'react';
import { motion, useReducedMotion } from 'motion/react';
import {
  ArrowDown,
  Check,
  Copy,
  Cpu,
  Download,
  ExternalLink,
  Globe,
  Keyboard,
  Lock,
  Mic,
  Moon,
  ShieldCheck,
  Smartphone,
  Sun,
  Terminal,
  X,
} from 'lucide-react';
import { XoProseLogo3D } from '../components/brand/XoProseLogo3D';

interface LandingPageProps {
  isDark: boolean;
  onToggleTheme: () => void;
  onOpenMobile: () => void;
}

const GITHUB_URL = 'https://github.com/zohaib-qureshi/xoprose';
const INSTALL_CMD = `git clone https://github.com/zohaib-qureshi/xoprose.git
cd xoprose
powershell -ExecutionPolicy Bypass -File .\\setup_windows.ps1 -Launch`;

const SAMPLES = {
  en: {
    label: 'English (UK)',
    dir: 'ltr' as const,
    raw: 'Um, let’s meet at 3, actually make it 4:30, uh, and organise the colour palette for the review.',
    clean: 'Let’s meet at 4:30 and organise the colour palette for the review.',
    notes: ['Filler words stripped', 'Self-correction resolved', 'UK spelling preserved'],
  },
  ur: {
    label: 'اردو · Urdu',
    dir: 'rtl' as const,
    raw: 'مطلب ہم کل صبح دس بجے، نہیں ساڑھے دس بجے میٹنگ رکھ لیتے ہیں تاکہ سب تیار ہوں۔',
    clean: 'ہم کل صبح ساڑھے دس بجے میٹنگ رکھ لیتے ہیں تاکہ سب تیار ہوں۔',
    notes: ['90+ Whisper languages', 'Natural script flow', 'Zero cloud lock-in'],
  },
};

export function LandingPage({ isDark, onToggleTheme, onOpenMobile }: LandingPageProps) {
  const [sampleLang, setSampleLang] = useState<'en' | 'ur'>('en');
  const [copiedCmd, setCopiedCmd] = useState(false);
  const shouldReduceMotion = useReducedMotion();
  const activeSample = SAMPLES[sampleLang];

  async function handleCopyInstall() {
    try {
      await navigator.clipboard.writeText(INSTALL_CMD);
      setCopiedCmd(true);
      window.setTimeout(() => setCopiedCmd(false), 2000);
    } catch {
      setCopiedCmd(false);
    }
  }

  return (
    <div className="xo-canvas-pattern min-h-screen bg-[var(--xo-canvas)] text-[var(--xo-ink)] selection:bg-[var(--xo-accent-soft)] selection:text-[var(--xo-accent)]">
      {/* Translucent Frosted Navigation */}
      <header className="sticky top-0 z-30 border-b border-[var(--xo-border-subtle)] bg-[var(--xo-glass-bg)] backdrop-blur-lg">
        <div className="mx-auto flex max-w-[1140px] items-center justify-between gap-4 px-5 py-3.5 sm:px-8">
          <a
            href="#top"
            className="flex cursor-pointer items-center gap-3 rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--xo-accent)]"
          >
            <XoProseLogo3D size="sm" status="idle" />
            <div className="flex items-baseline gap-2">
              <span className="font-serif text-xl font-semibold tracking-tight text-[var(--xo-ink)]">
                XoProse
              </span>
              <span className="hidden font-mono text-[11px] text-[var(--xo-ink-muted)] sm:inline">
                v0.1 · Apache-2.0
              </span>
            </div>
          </a>

          <nav aria-label="Primary" className="hidden items-center gap-6 text-sm text-[var(--xo-ink-secondary)] md:flex">
            <a href="#features" className="cursor-pointer transition-colors hover:text-[var(--xo-ink)]">
              Features
            </a>
            <a href="#quickstart" className="cursor-pointer transition-colors hover:text-[var(--xo-ink)]">
              Quick Start
            </a>
            <a
              href={GITHUB_URL}
              target="_blank"
              rel="noreferrer"
              className="inline-flex cursor-pointer items-center gap-1.5 transition-colors hover:text-[var(--xo-ink)]"
            >
              GitHub
              <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
            </a>
          </nav>

          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={onOpenMobile}
              className="xo-pressable inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-1.5 text-xs font-medium text-[var(--xo-ink)] shadow-[var(--xo-shadow-card)] transition-colors hover:bg-[var(--xo-surface-subtle)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--xo-accent)] sm:text-sm"
            >
              <Mic className="h-3.5 w-3.5 text-[var(--xo-accent)]" aria-hidden="true" />
              <span>Web Mic</span>
            </button>

            <button
              type="button"
              onClick={onToggleTheme}
              aria-label={isDark ? 'Switch to light mode' : 'Switch to dark mode'}
              className="xo-pressable inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] text-[var(--xo-ink-secondary)] transition-colors hover:bg-[var(--xo-surface-subtle)] hover:text-[var(--xo-ink)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--xo-accent)]"
            >
              {isDark ? <Sun className="h-4 w-4" aria-hidden="true" /> : <Moon className="h-4 w-4" aria-hidden="true" />}
            </button>
          </div>
        </div>
      </header>

      <main id="top" className="mx-auto max-w-[1140px] px-5 pb-20 pt-8 sm:px-8 sm:pt-14">
        {/* Open Editorial Hero — sits directly on the warm canvas without a boxed white slab */}
        <motion.section
          initial={shouldReduceMotion ? false : { opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.28, ease: [0.16, 1, 0.3, 1] }}
          className="relative border-b border-[var(--xo-border)] pb-12 sm:pb-16"
        >
          <div className="grid gap-10 lg:grid-cols-[0.92fr_1.08fr] lg:items-center lg:gap-12">
            {/* Left Column: Value Proposition & Conversion-Focused Download CTA */}
            <div>
              <p className="xo-eyebrow text-[var(--xo-accent)]">
                Windows 10 &amp; 11 · Open Source · Apache-2.0
              </p>

              <h1 className="xo-h1 mt-4">
                Raw speech goes in.{' '}
                <span className="block italic text-[var(--xo-accent)] sm:inline">
                  Finished prose
                </span>{' '}
                comes out.
              </h1>

              <p className="xo-lead mt-4 max-w-[48ch]">
                A local-first Windows voice agent powered by offline{' '}
                <code className="rounded border border-[var(--xo-border-subtle)] bg-[var(--xo-surface-subtle)] px-1.5 py-0.5 font-mono text-[0.86em] text-[var(--xo-ink)]">
                  faster-whisper
                </code>
                , optional BYOK cleanup, and a floating HUD that never steals focus.
              </p>

              <div className="mt-7 flex flex-wrap items-center gap-3">
                <a
                  href={GITHUB_URL}
                  target="_blank"
                  rel="noreferrer"
                  className="xo-pressable inline-flex cursor-pointer items-center gap-2.5 rounded-xl bg-[var(--xo-accent)] px-6 py-3.5 text-sm font-semibold text-white shadow-[0_2px_10px_rgba(19,93,88,0.24)] transition-all hover:bg-[var(--xo-accent-bright)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--xo-accent)] focus-visible:ring-offset-2 dark:text-[#0d0f11] dark:shadow-[0_2px_14px_rgba(45,212,191,0.2)]"
                >
                  <Download className="h-4 w-4" aria-hidden="true" />
                  <span>Download for Windows</span>
                </a>

                <button
                  type="button"
                  onClick={onOpenMobile}
                  className="xo-pressable inline-flex cursor-pointer items-center gap-2 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)]/80 px-5 py-3.5 text-sm font-medium text-[var(--xo-ink)] transition-colors hover:bg-[var(--xo-surface-hover)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--xo-accent)]"
                >
                  <Smartphone className="h-4 w-4 text-[var(--xo-accent)]" aria-hidden="true" />
                  <span>Try Web Mic</span>
                </button>
              </div>

              <div className="mt-3.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-[var(--xo-ink-muted)]">
                <span>v0.1 · Windows 10/11 (x64) · No account required</span>
                <a
                  href="#quickstart"
                  className="inline-flex cursor-pointer items-center gap-1 font-medium text-[var(--xo-accent)] transition-colors hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--xo-accent)]"
                >
                  <span>Quick PowerShell install</span>
                  <ArrowDown className="h-3 w-3" aria-hidden="true" />
                </a>
              </div>

              {/* Quiet, scannable trust strip */}
              <dl className="mt-7 flex flex-wrap items-center gap-x-6 gap-y-2.5 border-t border-[var(--xo-border-subtle)] pt-5 text-xs text-[var(--xo-ink-secondary)]">
                <div className="flex items-center gap-1.5">
                  <Cpu className="h-3.5 w-3.5 text-[var(--xo-accent)]" aria-hidden="true" />
                  <dd>Offline Whisper + BYOK</dd>
                </div>
                <div className="flex items-center gap-1.5">
                  <Lock className="h-3.5 w-3.5 text-[var(--xo-accent)]" aria-hidden="true" />
                  <dd>100% local SQLite</dd>
                </div>
                <div className="flex items-center gap-1.5">
                  <Keyboard className="h-3.5 w-3.5 text-[var(--xo-accent)]" aria-hidden="true" />
                  <dd>
                    Hotkey{' '}
                    <kbd className="rounded border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-1.5 py-0.5 font-mono text-[11px] text-[var(--xo-ink)]">
                      Ctrl + Win
                    </kbd>
                  </dd>
                </div>
              </dl>
            </div>

            {/* Right Column: Prominent USP Showcase Card + Signature Floating Pill HUD */}
            <div className="relative">
              <div
                aria-hidden="true"
                className="pointer-events-none absolute -inset-5 rounded-3xl bg-[radial-gradient(circle_at_65%_25%,var(--xo-accent-soft),transparent_70%)] opacity-90"
              />
              <div
                className="relative rounded-2xl border border-[var(--xo-border)] bg-[#fcfaf6] p-6 shadow-[0_14px_38px_rgba(28,25,23,0.08)] sm:p-7 dark:bg-[#15181c] dark:shadow-[0_18px_44px_rgba(0,0,0,0.45)]"
                style={{ boxShadow: '0 14px 38px rgba(28, 25, 23, 0.08), var(--xo-specular-edge)' }}
              >
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--xo-border-subtle)] pb-4">
                  <span className="inline-flex items-center gap-2 font-mono text-[11px] font-semibold uppercase tracking-wider text-[var(--xo-accent)]">
                    <span className="h-2.5 w-2.5 rounded-full bg-[var(--xo-accent)]" aria-hidden="true" />
                    Local Whisper · English (UK)
                  </span>
                  <div className="flex items-center gap-2">
                    <span className="hidden font-mono text-[10px] text-[var(--xo-ink-muted)] sm:inline">
                      Active app: Outlook
                    </span>
                    <kbd className="rounded border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-2 py-0.5 font-mono text-[11px] font-medium text-[var(--xo-ink)]">
                      CTRL + WIN
                    </kbd>
                  </div>
                </div>

                <div className="mt-5 space-y-3.5">
                  <div className="rounded-xl border border-[var(--xo-border-subtle)] bg-[var(--xo-surface-subtle)]/80 px-4 py-3">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[10px] uppercase tracking-wider text-[var(--xo-ink-muted)]">
                        Spoken raw speech
                      </span>
                      <span className="font-mono text-[10px] text-[var(--xo-ink-muted)]">
                        Fillers &amp; false starts
                      </span>
                    </div>
                    <p className="mt-1.5 text-[15px] leading-relaxed text-[var(--xo-ink-muted)] line-through decoration-[var(--xo-ink-muted)]/50">
                      um let’s meet at 3, actually 4:30, uh, to finalise the colour palette
                    </p>
                  </div>

                  <div className="rounded-xl border border-[var(--xo-accent)]/30 bg-[var(--xo-accent-soft)]/55 px-4 py-4">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[10px] font-semibold uppercase tracking-wider text-[var(--xo-accent)]">
                        Pasted into your app
                      </span>
                      <span className="font-mono text-[10px] text-[var(--xo-accent)]">
                        100% local · UK spelling
                      </span>
                    </div>
                    <p className="mt-1.5 text-[17px] font-medium leading-relaxed text-[var(--xo-ink)] sm:text-[18px]">
                      Let’s meet at 4:30 to finalise the colour palette.
                    </p>
                  </div>
                </div>

                {/* Non-focus-stealing Floating Pill HUD representation */}
                <div className="mt-6 flex flex-col items-center gap-2.5">
                  <div
                    aria-label="XoProse floating pill HUD preview"
                    className="inline-flex items-center gap-5 rounded-full border border-white/12 bg-[#111417] px-3.5 py-2.5 shadow-[0_14px_34px_rgba(17,20,23,0.34)]"
                  >
                    <span className="inline-flex h-8 w-8 items-center justify-center rounded-full bg-white/10 text-zinc-400">
                      <X className="h-4 w-4" aria-hidden="true" />
                    </span>

                    <div className="flex items-center gap-1.5" aria-hidden="true">
                      {[12, 20, 28, 18, 32, 24, 16, 26, 14].map((height, idx) => (
                        <span
                          key={idx}
                          className="w-[3px] rounded-full bg-white/90"
                          style={{ height: `${height}px` }}
                        />
                      ))}
                    </div>

                    <span className="inline-flex h-8 w-8 items-center justify-center rounded-full bg-white text-[#111417]">
                      <Check className="h-4 w-4 stroke-[2.5]" aria-hidden="true" />
                    </span>
                  </div>
                  <span className="font-mono text-[11px] text-[var(--xo-ink-muted)]">
                    Non-focus-stealing floating HUD · works in any Windows app
                  </span>
                </div>

                <div className="mt-5 grid grid-cols-3 gap-2 border-t border-[var(--xo-border-subtle)] pt-4 text-center">
                  <div>
                    <div className="xo-tabular font-mono text-xs font-semibold text-[var(--xo-ink)]">
                      0 bytes
                    </div>
                    <div className="text-[11px] text-[var(--xo-ink-muted)]">Sent to cloud</div>
                  </div>
                  <div>
                    <div className="xo-tabular font-mono text-xs font-semibold text-[var(--xo-ink)]">
                      &lt;5 ms
                    </div>
                    <div className="text-[11px] text-[var(--xo-ink-muted)]">App privacy check</div>
                  </div>
                  <div>
                    <div className="xo-tabular font-mono text-xs font-semibold text-[var(--xo-ink)]">
                      90+
                    </div>
                    <div className="text-[11px] text-[var(--xo-ink-muted)]">Languages offline</div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </motion.section>

        {/* Multilingual & Live Cleanup Preview (Moved below Hero) */}
        <section className="mt-16 grid gap-8 lg:grid-cols-[0.9fr_1.1fr] lg:items-center">
          <div>
            <p className="xo-eyebrow text-[var(--xo-accent)]">Multilingual Cleanup</p>
            <h2 className="xo-section-h2 mt-2">
              Built for British English, Urdu, and <span className="xo-tabular">90+</span> languages
            </h2>
            <p className="xo-body mt-3">
              Spoken fillers, hesitations, and mid-sentence self-corrections are stripped locally before
              text is pasted into your active app, preserving British English spelling or natural Urdu
              script without cloud lock-in.
            </p>
          </div>

          <div
            className="rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-5 shadow-[var(--xo-shadow-sheet)]"
            style={{ boxShadow: 'var(--xo-shadow-sheet), var(--xo-specular-edge)' }}
          >
            <div className="flex items-center justify-between gap-2 border-b border-[var(--xo-border-subtle)] pb-3">
              <span className="xo-eyebrow font-mono">
                Live Cleanup Preview
              </span>
              <div className="inline-flex rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] p-0.5">
                {(['en', 'ur'] as const).map((key) => (
                  <button
                    key={key}
                    type="button"
                    onClick={() => setSampleLang(key)}
                    className={`cursor-pointer rounded-md px-2.5 py-1 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--xo-accent)] ${
                      sampleLang === key
                        ? 'bg-[var(--xo-surface)] text-[var(--xo-ink)] shadow-xs'
                        : 'text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]'
                    }`}
                  >
                    {SAMPLES[key].label}
                  </button>
                ))}
              </div>
            </div>

            <div className="mt-4 space-y-3.5">
              <div className="rounded-xl border border-[var(--xo-border-subtle)] bg-[var(--xo-surface-subtle)] p-3.5">
                <div className="font-mono text-[11px] uppercase tracking-wide text-[var(--xo-ink-muted)]">
                  Spoken Input
                </div>
                <p
                  dir="auto"
                  className="mt-1.5 text-sm leading-relaxed text-[var(--xo-ink-secondary)] line-through decoration-rose-500/45"
                >
                  {activeSample.raw}
                </p>
              </div>

              <div className="rounded-xl border border-[var(--xo-accent)]/30 bg-[var(--xo-accent-soft)]/50 p-3.5">
                <div className="font-mono text-[11px] uppercase tracking-wide text-[var(--xo-accent)]">
                  Finished Prose
                </div>
                <p dir="auto" className="mt-1.5 text-sm font-medium leading-relaxed text-[var(--xo-ink)]">
                  {activeSample.clean}
                </p>
              </div>
            </div>

            <ul className="mt-4 flex flex-wrap gap-2">
              {activeSample.notes.map((note) => (
                <li
                  key={note}
                  className="inline-flex items-center gap-1 rounded-full border border-[var(--xo-border)] bg-[var(--xo-canvas)] px-2.5 py-1 text-[11px] text-[var(--xo-ink-secondary)]"
                >
                  <Check className="h-3 w-3 text-[var(--xo-accent)]" aria-hidden="true" />
                  <span>{note}</span>
                </li>
              ))}
            </ul>
          </div>
        </section>

        {/* Bento Feature Grid */}
        <section id="features" className="mt-16">
          <div className="max-w-[65ch]">
            <p className="xo-eyebrow mb-2">Architecture</p>
            <h2 className="xo-section-h2">
              Built for fast, private desktop dictation
            </h2>
            <p className="xo-body mt-2.5">
              Run completely offline on your PC or pair with your own API keys, with no word caps,
              no subscriptions, and no cloud database.
            </p>
          </div>

          <div className="mt-7 grid gap-4 md:grid-cols-2 lg:grid-cols-3">
            <article className="xo-hairline-card rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-5 lg:col-span-2">
              <div className="inline-flex h-9 w-9 items-center justify-center rounded-lg bg-[var(--xo-accent-soft)] text-[var(--xo-accent)]">
                <Cpu className="h-4 w-4" aria-hidden="true" />
              </div>
              <h3 className="xo-h3 mt-3.5">
                Unlimited Hybrid Engine
              </h3>
              <p className="mt-1.5 text-sm leading-relaxed text-[var(--xo-ink-secondary)]">
                Transcribe offline using local <code className="font-mono text-xs">faster-whisper</code>{' '}
                (<code className="font-mono text-xs">int8</code> CPU) or connect your own BYOK keys for{' '}
                <strong>Groq</strong>, <strong>Grok</strong>, <strong>Gemini</strong>, or{' '}
                <strong>OpenAI</strong> with automatic offline fallback.
              </p>
            </article>

            <article className="xo-hairline-card rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-5">
              <div className="inline-flex h-9 w-9 items-center justify-center rounded-lg bg-[var(--xo-accent-soft)] text-[var(--xo-accent)]">
                <ShieldCheck className="h-4 w-4" aria-hidden="true" />
              </div>
              <h3 className="xo-h3 mt-3.5">
                Privacy Blocklist
              </h3>
              <p className="mt-1.5 text-sm leading-relaxed text-[var(--xo-ink-secondary)]">
                Detects the active Windows app in <span className="xo-tabular">&lt;5ms</span> and forces
                Local-Only Mode inside password managers and private browser windows.
              </p>
            </article>

            <article className="xo-hairline-card rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-5">
              <div className="inline-flex h-9 w-9 items-center justify-center rounded-lg bg-[var(--xo-accent-soft)] text-[var(--xo-accent)]">
                <Globe className="h-4 w-4" aria-hidden="true" />
              </div>
              <h3 className="xo-h3 mt-3.5">
                English &amp; Multilingual
              </h3>
              <p className="mt-1.5 text-sm leading-relaxed text-[var(--xo-ink-secondary)]">
                Preserves British English spelling by default while supporting Urdu (<span dir="auto">اردو</span>)
                and <span className="xo-tabular">90+</span> Whisper languages.
              </p>
            </article>

            <article className="xo-hairline-card rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-5 lg:col-span-2">
              <div className="inline-flex h-9 w-9 items-center justify-center rounded-lg bg-[var(--xo-accent-soft)] text-[var(--xo-accent)]">
                <Smartphone className="h-4 w-4" aria-hidden="true" />
              </div>
              <h3 className="xo-h3 mt-3.5">
                Cross-Device Mobile Remote Mic &amp; Standalone PWA
              </h3>
              <p className="mt-1.5 text-sm leading-relaxed text-[var(--xo-ink-secondary)]">
                Scan a LAN QR code from your Windows dashboard to dictate straight into your PC from your
                phone over Wi-Fi, or open <code className="font-mono text-xs">/mobile</code> anywhere on
                4G/5G in Standalone BYOK mode.
              </p>
            </article>
          </div>
        </section>

        {/* Quick Start */}
        <section
          id="quickstart"
          className="xo-hairline-card mt-16 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-6 sm:p-8"
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <Terminal className="h-5 w-5 text-[var(--xo-accent)]" aria-hidden="true" />
              <h2 className="xo-section-h2">
                Run Locally on Windows
              </h2>
            </div>

            <button
              type="button"
              onClick={handleCopyInstall}
              className="xo-pressable inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[var(--xo-border)] bg-[var(--xo-canvas)] px-3 py-1.5 text-xs font-medium text-[var(--xo-ink-secondary)] transition-colors hover:bg-[var(--xo-surface-subtle)] hover:text-[var(--xo-ink)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--xo-accent)]"
            >
              {copiedCmd ? (
                <>
                  <Check className="h-3.5 w-3.5 text-[var(--xo-accent)]" aria-hidden="true" />
                  <span>Copied</span>
                </>
              ) : (
                <>
                  <Copy className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Copy command</span>
                </>
              )}
            </button>
          </div>
          <p className="xo-body mt-2">
            The desktop engine runs locally on port <code className="xo-tabular font-mono text-xs">8765</code> and
            stores all history in <code className="font-mono text-xs">backend/data/xoprose.db</code>.
          </p>

          <pre className="mt-4 overflow-x-auto rounded-xl border border-[var(--xo-border-subtle)] bg-[var(--xo-canvas)] p-4 font-mono text-xs leading-relaxed text-[var(--xo-ink)]">
            {INSTALL_CMD}
          </pre>
        </section>

        {/* Bottom Conversion Band */}
        <section className="mt-14 flex flex-col items-start justify-between gap-6 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)]/75 p-6 sm:flex-row sm:items-center sm:p-8">
          <div>
            <h2 className="xo-h3">Ready to dictate without the cloud?</h2>
            <p className="mt-1 text-sm text-[var(--xo-ink-secondary)]">
              Free, Apache-2.0 open source, and built for Windows 10 &amp; 11.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <a
              href={GITHUB_URL}
              target="_blank"
              rel="noreferrer"
              className="xo-pressable inline-flex cursor-pointer items-center gap-2 rounded-xl bg-[var(--xo-accent)] px-5 py-3 text-sm font-semibold text-white shadow-[0_2px_10px_rgba(19,93,88,0.22)] transition-all hover:bg-[var(--xo-accent-bright)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--xo-accent)] dark:text-[#0d0f11]"
            >
              <Download className="h-4 w-4" aria-hidden="true" />
              <span>Download for Windows</span>
            </a>
            <button
              type="button"
              onClick={onOpenMobile}
              className="xo-pressable inline-flex cursor-pointer items-center gap-2 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-4 py-3 text-sm font-medium text-[var(--xo-ink)] transition-colors hover:bg-[var(--xo-surface-hover)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--xo-accent)]"
            >
              <span>Try Web Mic</span>
            </button>
          </div>
        </section>
      </main>

      <footer className="border-t border-[var(--xo-border-subtle)] bg-[var(--xo-surface)]/60">
        <div className="mx-auto flex max-w-[1140px] flex-wrap items-center justify-between gap-4 px-5 py-6 text-xs text-[var(--xo-ink-muted)] sm:px-8">
          <span>XoProse · Local-First Voice Engine · Apache-2.0</span>
          <div className="flex items-center gap-4">
            <button
              type="button"
              onClick={onOpenMobile}
              className="cursor-pointer transition-colors hover:text-[var(--xo-ink)]"
            >
              Standalone Web Mic
            </button>
            <a
              href={GITHUB_URL}
              target="_blank"
              rel="noreferrer"
              className="cursor-pointer transition-colors hover:text-[var(--xo-ink)]"
            >
              GitHub Repository
            </a>
          </div>
        </div>
      </footer>
    </div>
  );
}
