import { useId } from 'react';
import { motion, useReducedMotion } from 'motion/react';

export interface SegmentedOption<T extends string> {
  value: T;
  label: string;
  badge?: string | number;
}

interface SegmentedControlProps<T extends string> {
  options: SegmentedOption<T>[];
  value: T;
  onChange: (value: T) => void;
  size?: 'sm' | 'md';
  ariaLabel?: string;
  className?: string;
  layoutId?: string;
}

/**
 * Apple iOS-inspired segmented control with spring-animated sliding pill
 * and hairline specular elevation.
 */
export function SegmentedControl<T extends string>({
  options,
  value,
  onChange,
  size = 'md',
  ariaLabel,
  className = '',
  layoutId,
}: SegmentedControlProps<T>) {
  const autoId = useId();
  const groupLayoutId = layoutId ?? `xo-seg-${autoId}`;
  const prefersReducedMotion = useReducedMotion();

  const handleKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    const idx = options.findIndex((o) => o.value === value);
    if (idx === -1) return;
    if (e.key === 'ArrowRight') {
      e.preventDefault();
      onChange(options[(idx + 1) % options.length].value);
    } else if (e.key === 'ArrowLeft') {
      e.preventDefault();
      onChange(options[(idx - 1 + options.length) % options.length].value);
    }
  };

  const padClass = size === 'sm' ? 'p-[3px]' : 'p-1';
  const itemClass =
    size === 'sm' ? 'px-3 py-1 text-xs' : 'px-3.5 py-1.5 text-[13px]';

  return (
    <div
      role="tablist"
      aria-label={ariaLabel}
      onKeyDown={handleKeyDown}
      className={`inline-flex items-center gap-0.5 rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] ${padClass} shadow-[inset_0_1px_2px_rgba(28,25,23,0.05)] dark:shadow-[inset_0_1px_2px_rgba(0,0,0,0.35)] ${className}`}
    >
      {options.map((opt) => {
        const selected = opt.value === value;
        return (
          <button
            key={opt.value}
            type="button"
            role="tab"
            aria-selected={selected}
            tabIndex={selected ? 0 : -1}
            onClick={() => onChange(opt.value)}
            className={`xo-pressable relative inline-flex cursor-pointer items-center gap-1.5 rounded-full font-medium whitespace-nowrap focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600 ${itemClass} ${
              selected
                ? 'text-[var(--xo-ink)]'
                : 'text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink-secondary)]'
            }`}
          >
            {selected && (
              <motion.span
                layoutId={groupLayoutId}
                transition={
                  prefersReducedMotion
                    ? { duration: 0.01 }
                    : { type: 'spring', stiffness: 460, damping: 34 }
                }
                aria-hidden="true"
                className="absolute inset-0 rounded-full bg-[var(--xo-surface)] shadow-[0_1px_3px_rgba(28,25,23,0.08),inset_0_1px_0_rgba(255,255,255,0.85)] dark:shadow-[0_1px_4px_rgba(0,0,0,0.45),inset_0_1px_0_rgba(255,255,255,0.08)]"
              />
            )}
            <span className="relative z-10">{opt.label}</span>
            {opt.badge !== undefined && (
              <span
                className={`relative z-10 rounded-full px-1.5 py-0.5 font-mono text-[10px] leading-none ${
                  selected
                    ? 'bg-[var(--xo-accent-soft)] text-[var(--xo-accent)]'
                    : 'bg-[var(--xo-surface-hover)] text-[var(--xo-ink-muted)]'
                }`}
              >
                {opt.badge}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}
