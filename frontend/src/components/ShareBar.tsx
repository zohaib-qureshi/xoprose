import { useEffect, useRef, useState } from 'react';
import { Check, Link2, Mail, Share2 } from 'lucide-react';

interface ShareChannelOptions {
  title?: string;
  text?: string;
  tweetText?: string;
}

interface ShareBarProps extends ShareChannelOptions {
  variant?: 'compact' | 'prominent';
  className?: string;
}

interface ShareMenuButtonProps extends ShareChannelOptions {
  label?: string;
  size?: 'sm' | 'md';
  align?: 'left' | 'right';
  ariaLabel?: string;
  className?: string;
}

const CANONICAL_SHARE_URL = 'https://xoprose.co.uk';
const DEFAULT_SHARE_TITLE = 'XoProse - Free, open-source voice-to-text for Windows';
const DEFAULT_SHARE_TEXT =
  'Thought you might like XoProse: free, open-source voice-to-text for Windows. Runs offline with Whisper or with your own API key, no subscription.';
const DEFAULT_TWEET_TEXT =
  'XoProse: free, open-source voice-to-text for Windows. Offline Whisper + optional BYOK, no subscription.';

function getShareUrl(): string {
  if (typeof window === 'undefined') return CANONICAL_SHARE_URL;
  const host = window.location.hostname.toLowerCase();
  if (
    host === 'localhost' ||
    host === '127.0.0.1' ||
    host === '[::1]' ||
    host.endsWith('.local')
  ) {
    return CANONICAL_SHARE_URL;
  }
  return window.location.origin;
}

function buildShareLinks({ title, text, tweetText }: ShareChannelOptions) {
  const shareUrl = getShareUrl();
  const resolvedTitle = title ?? DEFAULT_SHARE_TITLE;
  const resolvedText = text ?? DEFAULT_SHARE_TEXT;
  const resolvedTweet = tweetText ?? DEFAULT_TWEET_TEXT;

  const encodedUrl = encodeURIComponent(shareUrl);
  const encodedTextWithUrl = encodeURIComponent(`${resolvedText} ${shareUrl}`);
  const encodedTweetText = encodeURIComponent(resolvedTweet);
  const encodedSubject = encodeURIComponent(resolvedTitle);
  const encodedBody = encodeURIComponent(
    `${resolvedText}\n\nDownload free on GitHub or try it in your browser:\n${shareUrl}`,
  );

  return {
    shareUrl,
    resolvedTitle,
    resolvedText,
    whatsappHref: `https://wa.me/?text=${encodedTextWithUrl}`,
    emailHref: `mailto:?subject=${encodedSubject}&body=${encodedBody}`,
    xHref: `https://twitter.com/intent/tweet?text=${encodedTweetText}&url=${encodedUrl}`,
    linkedInHref: `https://www.linkedin.com/sharing/share-offsite/?url=${encodedUrl}`,
  };
}

function WhatsAppIcon({ className = 'h-4 w-4' }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      <path d="M3 21l1.65-3.8a9 9 0 1 1 3.4 2.9L3 21" />
      <path d="M9 10a.5.5 0 0 0 1 0V9a.5.5 0 0 0-1 0v1a5 5 0 0 0 5 5h1a.5.5 0 0 0 0-1h-1a.5.5 0 0 0 0 1" />
    </svg>
  );
}

function XBrandIcon({ className = 'h-3.5 w-3.5' }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.9"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      <path d="M4 4l11.733 16h4.267l-11.733 -16z" />
      <path d="M4 20l6.768 -6.768m2.46 -2.46l6.772 -6.772" />
    </svg>
  );
}

function LinkedInIcon({ className = 'h-4 w-4' }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      <path d="M16 8a6 6 0 0 1 6 6v7h-4v-7a2 2 0 0 0-2-2 2 2 0 0 0-2 2v7h-4v-7a6 6 0 0 1 6-6z" />
      <rect width="4" height="12" x="2" y="9" />
      <circle cx="4" cy="4" r="2" />
    </svg>
  );
}

export function ShareBar({
  variant = 'prominent',
  className = '',
  title,
  text,
  tweetText,
}: ShareBarProps) {
  const [copiedLink, setCopiedLink] = useState(false);

  const {
    shareUrl,
    resolvedTitle,
    resolvedText,
    whatsappHref,
    emailHref,
    xHref,
    linkedInHref,
  } = buildShareLinks({ title, text, tweetText });

  const supportsNativeShare =
    typeof navigator !== 'undefined' && typeof navigator.share === 'function';

  async function handleCopyLink() {
    try {
      await navigator.clipboard.writeText(shareUrl);
      setCopiedLink(true);
      window.setTimeout(() => setCopiedLink(false), 2200);
    } catch {
      setCopiedLink(false);
    }
  }

  async function handleNativeShare() {
    if (!supportsNativeShare) return;
    try {
      await navigator.share({
        title: resolvedTitle,
        text: resolvedText,
        url: shareUrl,
      });
    } catch {
      // User cancelled native share sheet; no action needed.
    }
  }

  if (variant === 'compact') {
    const iconBtnClass =
      'xo-pressable inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-1.5 text-xs font-medium text-[var(--xo-ink-secondary)] transition-colors hover:border-[var(--xo-accent)]/40 hover:bg-[var(--xo-surface-subtle)] hover:text-[var(--xo-ink)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--xo-accent)]';

    return (
      <div className={`flex flex-wrap items-center gap-2 ${className}`}>
        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--xo-ink-muted)]">
          <Share2 className="h-3.5 w-3.5 text-[var(--xo-accent)]" aria-hidden="true" />
          <span>Share:</span>
        </span>

        <a
          href={whatsappHref}
          target="_blank"
          rel="noreferrer"
          aria-label="Share XoProse on WhatsApp"
          className={iconBtnClass}
        >
          <WhatsAppIcon className="h-3.5 w-3.5 text-[var(--xo-accent)]" />
          <span>WhatsApp</span>
        </a>

        <a
          href={emailHref}
          aria-label="Share XoProse via Email"
          className={iconBtnClass}
        >
          <Mail className="h-3.5 w-3.5 text-[var(--xo-accent)]" aria-hidden="true" />
          <span>Email</span>
        </a>

        <a
          href={xHref}
          target="_blank"
          rel="noreferrer"
          aria-label="Share XoProse on X"
          className={iconBtnClass}
        >
          <XBrandIcon className="h-3 w-3" />
          <span className="sr-only sm:not-sr-only">X</span>
        </a>

        <a
          href={linkedInHref}
          target="_blank"
          rel="noreferrer"
          aria-label="Share XoProse on LinkedIn"
          className={iconBtnClass}
        >
          <LinkedInIcon className="h-3.5 w-3.5" />
          <span className="sr-only sm:not-sr-only">LinkedIn</span>
        </a>

        <button
          type="button"
          onClick={handleCopyLink}
          aria-label="Copy XoProse link"
          className={iconBtnClass}
        >
          {copiedLink ? (
            <>
              <Check className="h-3.5 w-3.5 text-[var(--xo-accent)]" aria-hidden="true" />
              <span className="text-[var(--xo-accent)]">Copied</span>
            </>
          ) : (
            <>
              <Link2 className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Copy link</span>
            </>
          )}
        </button>

        {supportsNativeShare && (
          <button
            type="button"
            onClick={handleNativeShare}
            aria-label="Share XoProse using device share menu"
            className={iconBtnClass}
          >
            <Share2 className="h-3.5 w-3.5" aria-hidden="true" />
            <span>More</span>
          </button>
        )}
      </div>
    );
  }

  const cardBtnClass =
    'xo-pressable inline-flex cursor-pointer items-center justify-center gap-2 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-canvas)] px-4 py-2.5 text-sm font-medium text-[var(--xo-ink)] transition-colors hover:border-[var(--xo-accent)]/45 hover:bg-[var(--xo-surface-subtle)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--xo-accent)]';

  return (
    <div className={`flex flex-wrap items-center gap-2.5 ${className}`}>
      <a
        href={whatsappHref}
        target="_blank"
        rel="noreferrer"
        aria-label="Share XoProse on WhatsApp"
        className="xo-pressable inline-flex cursor-pointer items-center justify-center gap-2 rounded-xl border border-[var(--xo-accent)]/35 bg-[var(--xo-accent-soft)]/70 px-4 py-2.5 text-sm font-semibold text-[var(--xo-accent)] transition-colors hover:bg-[var(--xo-accent-soft)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--xo-accent)]"
      >
        <WhatsAppIcon className="h-4 w-4" />
        <span>WhatsApp</span>
      </a>

      <a
        href={emailHref}
        aria-label="Share XoProse via Email"
        className={cardBtnClass}
      >
        <Mail className="h-4 w-4 text-[var(--xo-accent)]" aria-hidden="true" />
        <span>Email</span>
      </a>

      <a
        href={xHref}
        target="_blank"
        rel="noreferrer"
        aria-label="Share XoProse on X"
        className={cardBtnClass}
      >
        <XBrandIcon className="h-3.5 w-3.5 text-[var(--xo-ink-secondary)]" />
        <span>Post on X</span>
      </a>

      <a
        href={linkedInHref}
        target="_blank"
        rel="noreferrer"
        aria-label="Share XoProse on LinkedIn"
        className={cardBtnClass}
      >
        <LinkedInIcon className="h-4 w-4 text-[var(--xo-ink-secondary)]" />
        <span>LinkedIn</span>
      </a>

      <button
        type="button"
        onClick={handleCopyLink}
        aria-label="Copy XoProse link"
        className={cardBtnClass}
      >
        {copiedLink ? (
          <>
            <Check className="h-4 w-4 text-[var(--xo-accent)]" aria-hidden="true" />
            <span className="text-[var(--xo-accent)]">Link copied</span>
          </>
        ) : (
          <>
            <Link2 className="h-4 w-4 text-[var(--xo-ink-secondary)]" aria-hidden="true" />
            <span>Copy link</span>
          </>
        )}
      </button>

      {supportsNativeShare && (
        <button
          type="button"
          onClick={handleNativeShare}
          aria-label="Share XoProse using device share menu"
          className={cardBtnClass}
        >
          <Share2 className="h-4 w-4 text-[var(--xo-ink-secondary)]" aria-hidden="true" />
          <span>More apps</span>
        </button>
      )}
    </div>
  );
}

export function ShareMenuButton({
  label = 'Share',
  size = 'sm',
  align = 'right',
  ariaLabel = 'Share XoProse',
  className = '',
  title,
  text,
  tweetText,
}: ShareMenuButtonProps) {
  const [open, setOpen] = useState(false);
  const [copiedLink, setCopiedLink] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  const {
    shareUrl,
    resolvedTitle,
    resolvedText,
    whatsappHref,
    emailHref,
    xHref,
    linkedInHref,
  } = buildShareLinks({ title, text, tweetText });

  const supportsNativeShare =
    typeof navigator !== 'undefined' && typeof navigator.share === 'function';

  useEffect(() => {
    if (!open) return;

    function handlePointerDown(event: PointerEvent) {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    }

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        setOpen(false);
      }
    }

    document.addEventListener('pointerdown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('pointerdown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [open]);

  async function handleCopyLink() {
    try {
      await navigator.clipboard.writeText(shareUrl);
      setCopiedLink(true);
      window.setTimeout(() => {
        setCopiedLink(false);
        setOpen(false);
      }, 1400);
    } catch {
      setCopiedLink(false);
    }
  }

  async function handleNativeShare() {
    if (!supportsNativeShare) return;
    try {
      await navigator.share({
        title: resolvedTitle,
        text: resolvedText,
        url: shareUrl,
      });
      setOpen(false);
    } catch {
      // User cancelled native share sheet; keep menu state clean.
    }
  }

  const triggerClass =
    size === 'md'
      ? 'xo-pressable inline-flex cursor-pointer items-center gap-2 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-4 py-3 text-sm font-medium text-[var(--xo-ink)] transition-colors hover:bg-[var(--xo-surface-hover)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--xo-accent)]'
      : 'xo-pressable inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-1.5 text-xs font-medium text-[var(--xo-ink-secondary)] transition-colors hover:border-[var(--xo-accent)]/40 hover:bg-[var(--xo-surface-subtle)] hover:text-[var(--xo-ink)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--xo-accent)]';

  const menuItemClass =
    'flex w-full cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-xs font-medium text-[var(--xo-ink)] transition-colors hover:bg-[var(--xo-surface-subtle)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--xo-accent)]';

  return (
    <div ref={containerRef} className={`relative inline-block ${className}`}>
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        aria-label={ariaLabel}
        aria-expanded={open}
        aria-haspopup="menu"
        className={triggerClass}
      >
        <Share2 className="h-3.5 w-3.5 text-[var(--xo-accent)]" aria-hidden="true" />
        <span>{label}</span>
      </button>

      {open && (
        <div
          role="menu"
          aria-label="Share options"
          className={`absolute z-40 mt-2 w-48 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-1.5 shadow-[var(--xo-shadow-sheet)] ${
            align === 'right' ? 'right-0' : 'left-0'
          }`}
        >
          <a
            role="menuitem"
            href={whatsappHref}
            target="_blank"
            rel="noreferrer"
            onClick={() => setOpen(false)}
            className={menuItemClass}
          >
            <WhatsAppIcon className="h-3.5 w-3.5 text-[var(--xo-accent)]" />
            <span>WhatsApp</span>
          </a>

          <a
            role="menuitem"
            href={emailHref}
            onClick={() => setOpen(false)}
            className={menuItemClass}
          >
            <Mail className="h-3.5 w-3.5 text-[var(--xo-accent)]" aria-hidden="true" />
            <span>Email</span>
          </a>

          <a
            role="menuitem"
            href={xHref}
            target="_blank"
            rel="noreferrer"
            onClick={() => setOpen(false)}
            className={menuItemClass}
          >
            <XBrandIcon className="h-3.5 w-3.5 text-[var(--xo-ink-secondary)]" />
            <span>Post on X</span>
          </a>

          <a
            role="menuitem"
            href={linkedInHref}
            target="_blank"
            rel="noreferrer"
            onClick={() => setOpen(false)}
            className={menuItemClass}
          >
            <LinkedInIcon className="h-3.5 w-3.5 text-[var(--xo-ink-secondary)]" />
            <span>LinkedIn</span>
          </a>

          <div className="my-1 border-t border-[var(--xo-border-subtle)]" />

          <button
            type="button"
            role="menuitem"
            onClick={handleCopyLink}
            className={menuItemClass}
          >
            {copiedLink ? (
              <>
                <Check className="h-3.5 w-3.5 text-[var(--xo-accent)]" aria-hidden="true" />
                <span className="text-[var(--xo-accent)]">Link copied</span>
              </>
            ) : (
              <>
                <Link2 className="h-3.5 w-3.5 text-[var(--xo-ink-secondary)]" aria-hidden="true" />
                <span>Copy link</span>
              </>
            )}
          </button>

          {supportsNativeShare && (
            <button
              type="button"
              role="menuitem"
              onClick={handleNativeShare}
              className={menuItemClass}
            >
              <Share2 className="h-3.5 w-3.5 text-[var(--xo-ink-secondary)]" aria-hidden="true" />
              <span>More apps</span>
            </button>
          )}
        </div>
      )}
    </div>
  );
}
