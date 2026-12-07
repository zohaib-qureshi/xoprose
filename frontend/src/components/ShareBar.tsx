import { useEffect, useRef, useState } from 'react';
import { Check, Link2, Mail, Share2 } from 'lucide-react';

interface ShareButtonProps {
  title?: string;
  text?: string;
  ariaLabel?: string;
  align?: 'left' | 'right';
  size?: 'sm' | 'md' | 'lg';
  className?: string;
}

const CANONICAL_SHARE_URL = 'https://xoprose.co.uk';
const DEFAULT_SHARE_TITLE = 'XoProse - Free, open-source voice-to-text for Windows';
const DEFAULT_SHARE_TEXT =
  'Thought you might like XoProse: free, open-source voice-to-text for Windows. Runs offline with Whisper or with your own API key, no subscription.';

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

function WhatsAppIcon({ className = 'h-3.5 w-3.5' }: { className?: string }) {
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

export function ShareButton({
  title = DEFAULT_SHARE_TITLE,
  text = DEFAULT_SHARE_TEXT,
  ariaLabel = 'Share XoProse',
  align = 'right',
  size = 'sm',
  className = '',
}: ShareButtonProps) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [copiedLink, setCopiedLink] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  const shareUrl = getShareUrl();
  const whatsappHref = `https://wa.me/?text=${encodeURIComponent(`${text} ${shareUrl}`)}`;
  const emailHref = `mailto:?subject=${encodeURIComponent(title)}&body=${encodeURIComponent(
    `${text}\n\n${shareUrl}`,
  )}`;

  useEffect(() => {
    if (!menuOpen) return;

    function handlePointerDown(event: PointerEvent) {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setMenuOpen(false);
      }
    }

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        setMenuOpen(false);
      }
    }

    document.addEventListener('pointerdown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('pointerdown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [menuOpen]);

  async function handleShareClick() {
    if (typeof navigator !== 'undefined' && typeof navigator.share === 'function') {
      try {
        await navigator.share({
          title,
          text,
          url: shareUrl,
        });
        return;
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') {
          return;
        }
      }
    }
    setMenuOpen((prev) => !prev);
  }

  async function handleCopyLink() {
    try {
      await navigator.clipboard.writeText(shareUrl);
      setCopiedLink(true);
      window.setTimeout(() => {
        setCopiedLink(false);
        setMenuOpen(false);
      }, 1300);
    } catch {
      setCopiedLink(false);
    }
  }

  const sizeClass =
    size === 'lg'
      ? 'h-12 w-12 rounded-xl'
      : size === 'md'
        ? 'h-[44px] w-[44px] rounded-xl'
        : 'h-8 w-8 rounded-lg';

  const iconClass = size === 'sm' ? 'h-4 w-4' : 'h-[18px] w-[18px]';

  const menuItemClass =
    'flex w-full cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-xs font-medium text-[var(--xo-ink)] transition-colors hover:bg-[var(--xo-surface-subtle)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--xo-accent)]';

  return (
    <div ref={containerRef} className={`relative inline-flex ${className}`}>
      <button
        type="button"
        onClick={handleShareClick}
        aria-label={ariaLabel}
        title={ariaLabel}
        aria-expanded={menuOpen}
        className={`xo-pressable inline-flex cursor-pointer items-center justify-center border border-[var(--xo-border)] bg-[var(--xo-surface)] text-[var(--xo-ink-secondary)] transition-colors hover:border-[var(--xo-accent)]/45 hover:bg-[var(--xo-surface-subtle)] hover:text-[var(--xo-accent)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--xo-accent)] ${sizeClass}`}
      >
        <Share2 className={iconClass} aria-hidden="true" />
      </button>

      {menuOpen && (
        <div
          role="menu"
          aria-label="Share options"
          className={`absolute top-full z-40 mt-2 w-44 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-1.5 shadow-[var(--xo-shadow-sheet)] ${
            align === 'right' ? 'right-0' : 'left-0'
          }`}
        >
          <a
            role="menuitem"
            href={whatsappHref}
            target="_blank"
            rel="noreferrer"
            onClick={() => setMenuOpen(false)}
            className={menuItemClass}
          >
            <WhatsAppIcon className="h-3.5 w-3.5 text-[var(--xo-accent)]" />
            <span>WhatsApp</span>
          </a>

          <a
            role="menuitem"
            href={emailHref}
            onClick={() => setMenuOpen(false)}
            className={menuItemClass}
          >
            <Mail className="h-3.5 w-3.5 text-[var(--xo-accent)]" aria-hidden="true" />
            <span>Email</span>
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
        </div>
      )}
    </div>
  );
}
