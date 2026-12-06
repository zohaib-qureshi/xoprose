import { useState } from 'react';
import { motion } from 'motion/react';
import {
  ArrowRight,
  Check,
  Cpu,
  ExternalLink,
  Globe,
  Keyboard,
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
  const activeSample = SAMPLES[sampleLang];

  return (
    <div className="xo-canvas-pattern min-h-screen bg-[var(--xo-canvas)] text-[var(--xo-ink)] selection:bg-[var(--xo-accent-soft)] selection:text-[var(--xo-accent)]">
      {/* Translucent Frosted Navigation */}
      <header className="sticky top-0 z-30 border-b border-[var(--xo-border-subtle)] bg-[var(--xo-glass-bg)] backdrop-blur-lg">
        <div className="mx-auto flex max-w-[1040px] items-center justify-between gap-4 px-5 py-3.5 sm:px-8">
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

      <main id="top" className="mx-auto max-w-[1040px] px-5 pb-20 pt-8 sm:px-8 sm:pt-12">
        {/* Hero Banner Section */}
        <motion.section
          initial={{ opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.28, ease: [0.16, 1, 0.3, 1] }}
          className="relative overflow-hidden rounded-3xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-6 shadow-[var(--xo-shadow-sheet)] sm:p-10"
          style={{
            backgroundImage:
              'linear-gradient(to right, var(--xo-border-subtle) 1px, transparent 1px), linear-gradient(to bottom, var(--xo-border-subtle) 1px, transparent 1px)',
            backgroundSize: '36px 36px',
          }}
        >
          {/* Subtle top-right ambient teal glow */}
          <div
            aria-hidden="true"
            className="pointer-events-none absolute -right-24 -top-24 h-72 w-72 rounded-full bg-[var(--xo-accent)]/10 blur-3xl"
          />

          <div className="relative">
            {/* Top Meta Row */}
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="xo-eyebrow text-[var(--xo-accent)]">
                Windows &amp; Mobile PWA · Local-First
              </p>
              <span className="rounded-full border border-[var(--xo-border)] bg-[var(--xo-accent-soft)]/70 px-3 py-1 font-mono text-[10px] font-medium uppercase tracking-wider text-[var(--xo-ink-secondary)]">
                Local-First · Apache-2.0 · Open Source
              </span>
            </div>

            {/* Two-Column Hero Content */}
            <div className="mt-7 grid gap-8 lg:grid-cols-[1.12fr_0.88fr] lg:items-center lg:gap-10">
              <div>
                <h1 className="xo-h1">
                  Raw speech goes in.{' '}
                  <span className="block italic text-[var(--xo-accent)] sm:inline">
                    Finished prose
                  </span>{' '}
                  comes out.
                </h1>

                <p className="xo-lead mt-4 max-w-[52ch]">
                  Local-first Windows &amp; Mobile voice agent with offline{' '}
                  <code className="rounded bg-[var(--xo-surface-subtle)] px-1.5 py-0.5 font-mono text-[0.88em]">
                    faster-whisper
                  </code>
                  , optional BYOK, and a non-focus-stealing floating HUD.
                </p>

                <div className="mt-7 flex flex-wrap items-center gap-3">
                  <a
                    href={GITHUB_URL}
                    target="_blank"
                    rel="noreferrer"
                    className="xo-pressable inline-flex cursor-pointer items-center gap-2 rounded-xl bg-[var(--xo-accent)] px-5 py-3 text-sm font-semibold text-white shadow-[var(--xo-shadow-card)] transition-opacity hover:opacity-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--xo-accent)] focus-visible:ring-offset-2 dark:text-[#0d0f11]"
                  >
                    <span>Download on GitHub</span>
                    <ArrowRight className="h-4 w-4" aria-hidden="true" />
                  </a>

                  <button
                    type="button"
                    onClick={onOpenMobile}
                    className="xo-pressable inline-flex cursor-pointer items-center gap-2 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-canvas)] px-5 py-3 text-sm font-medium text-[var(--xo-ink)] shadow-[var(--xo-shadow-card)] transition-colors hover:bg-[var(--xo-surface-subtle)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--xo-accent)]"
                  >
                    <Smartphone className="h-4 w-4 text-[var(--xo-accent)]" aria-hidden="true" />
                    <span>Try Standalone Web Mic</span>
                  </button>
                </div>
              </div>

              {/* Inline Transformation Card + Floating Pill HUD */}
              <div
                className="rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-canvas)] p-5 shadow-[var(--xo-shadow-sheet)]"
                style={{ boxShadow: 'var(--xo-shadow-sheet), var(--xo-specular-edge)' }}
              >
                <div className="flex items-center justify-between gap-2 border-b border-[var(--xo-border-subtle)] pb-3">
                  <span className="inline-flex items-center gap-2 font-mono text-[10px] font-semibold uppercase tracking-wider text-[var(--xo-accent)]">
                    <span className="h-2 w-2 rounded-full bg-[var(--xo-accent)]" aria-hidden="true" />
                    Local Whisper · English
                  </span>
                  <kbd className="rounded border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2 py-0.5 font-mono text-[10px] text-[var(--xo-ink-muted)]">
                    CTRL + WIN
                  </kbd>
                </div>

                <p className="mt-4 text-[15px] leading-relaxed">
                  <span className="text-[var(--xo-ink-muted)] line-through decoration-[var(--xo-ink-muted)]/55">
                    um let’s meet at 3, actually 4:30
                  </span>{' '}
                  <span className="font-medium text-[var(--xo-ink)]">
                    Let’s meet at 4:30 to finalise the colour palette.
                  </span>
                </p>

                {/* Non-focus-stealing Floating Pill HUD representation */}
                <div className="mt-5 flex justify-center">
                  <div
                    aria-label="XoProse floating pill HUD preview"
                    className="inline-flex items-center gap-4 rounded-full border border-white/10 bg-[#111417] px-2.5 py-2 shadow-lg"
                  >
                    <span className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-white/10 text-zinc-400">
                      <X className="h-3.5 w-3.5" aria-hidden="true" />
                    </span>

                    <div className="flex items-center gap-1" aria-hidden="true">
                      {[10, 16, 22, 14, 24, 18, 12, 20, 11].map((height, idx) => (
                        <span
                          key={idx}
                          className="w-[2.5px] rounded-full bg-white/90"
                          style={{ height: `${height}px` }}
                        />
                      ))}
                    </div>

                    <span className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-white text-[#111417]">
                      <Check className="h-3.5 w-3.5 stroke-[2.5]" aria-hidden="true" />
                    </span>
                  </div>
                </div>
              </div>
            </div>

            {/* Hero Footer Capability Pills */}
            <div className="mt-8 flex flex-wrap items-center justify-between gap-4 border-t border-[var(--xo-border-subtle)] pt-5">
              <div className="flex flex-wrap items-center gap-2">
                {[
                  'Offline Whisper + BYOK',
                  'Zero Telemetry · Local SQLite',
                  'LAN Phone Remote Mic',
                ].map((pill) => (
                  <span
                    key={pill}
                    className="rounded-full border border-[var(--xo-border)] bg-[var(--xo-canvas)]/90 px-3 py-1 text-xs font-medium text-[var(--xo-ink-secondary)]"
                  >
                    {pill}
                  </span>
                ))}
              </div>

              <span className="inline-flex items-center gap-1.5 text-xs text-[var(--xo-ink-muted)]">
                <Keyboard className="h-3.5 w-3.5 text-[var(--xo-accent)]" aria-hidden="true" />
                Default Hotkey:{' '}
                <kbd className="rounded border border-[var(--xo-border)] bg-[var(--xo-canvas)] px-1.5 py-0.5 font-mono text-[11px] text-[var(--xo-ink)]">
                  Ctrl + Win
                </kbd>
              </span>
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
              text is pasted into your active app—preserving British English spelling or natural Urdu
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
          <div className="flex items-center gap-2.5">
            <Terminal className="h-5 w-5 text-[var(--xo-accent)]" aria-hidden="true" />
            <h2 className="xo-section-h2">
              Run Locally on Windows
            </h2>
          </div>
          <p className="xo-body mt-2">
            The desktop engine runs locally on port <code className="xo-tabular font-mono text-xs">8765</code> and
            stores all history in <code className="font-mono text-xs">backend/data/xoprose.db</code>.
          </p>

          <pre className="mt-4 overflow-x-auto rounded-xl border border-[var(--xo-border-subtle)] bg-[var(--xo-canvas)] p-4 font-mono text-xs leading-relaxed text-[var(--xo-ink)]">
{`git clone https://github.com/zohaib-qureshi/xoprose.git
cd xoprose
powershell -ExecutionPolicy Bypass -File .\\setup_windows.ps1 -Launch`}
          </pre>
        </section>
      </main>

      <footer className="border-t border-[var(--xo-border-subtle)] bg-[var(--xo-surface)]/60">
        <div className="mx-auto flex max-w-[1040px] flex-wrap items-center justify-between gap-4 px-5 py-6 text-xs text-[var(--xo-ink-muted)] sm:px-8">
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
