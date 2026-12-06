import type { SVGProps } from 'react';

export interface NavIconProps extends SVGProps<SVGSVGElement> {
  active?: boolean;
}

/**
 * Custom 2-layer duotone SVG icon set for XoProse's primary navigation.
 * Each icon pairs a subtle duotone fill layer with crisp 1.75px rounded strokes.
 */
export function NavHomeIcon({ active = false, className = 'h-[18px] w-[18px]', ...props }: NavIconProps) {
  const fillOpacity = active ? 0.22 : 0.09;
  return (
    <svg viewBox="0 0 24 24" fill="none" aria-hidden="true" className={className} {...props}>
      <path
        d="M4.5 10.25L12 4l7.5 6.25V19a1.5 1.5 0 0 1-1.5 1.5H6A1.5 1.5 0 0 1 4.5 19v-8.75Z"
        fill="currentColor"
        fillOpacity={fillOpacity}
      />
      <path
        d="M4.5 10.25L12 4l7.5 6.25V19a1.5 1.5 0 0 1-1.5 1.5H6A1.5 1.5 0 0 1 4.5 19v-8.75Z"
        stroke="currentColor"
        strokeWidth="1.75"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        d="M9.5 15.5v-2.25M12 16.5v-4.5M14.5 15.5v-2.25"
        stroke="currentColor"
        strokeWidth="1.75"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function NavInsightsIcon({ active = false, className = 'h-[18px] w-[18px]', ...props }: NavIconProps) {
  const fillOpacity = active ? 0.22 : 0.09;
  return (
    <svg viewBox="0 0 24 24" fill="none" aria-hidden="true" className={className} {...props}>
      <rect
        x="3.75"
        y="4.5"
        width="16.5"
        height="15"
        rx="3.25"
        fill="currentColor"
        fillOpacity={fillOpacity}
      />
      <rect
        x="3.75"
        y="4.5"
        width="16.5"
        height="15"
        rx="3.25"
        stroke="currentColor"
        strokeWidth="1.75"
      />
      <path
        d="M8.25 15.5v-3.25M12 15.5v-6.5M15.75 15.5v-4.5"
        stroke="currentColor"
        strokeWidth="1.75"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function NavHistoryIcon({ active = false, className = 'h-[18px] w-[18px]', ...props }: NavIconProps) {
  const fillOpacity = active ? 0.22 : 0.09;
  return (
    <svg viewBox="0 0 24 24" fill="none" aria-hidden="true" className={className} {...props}>
      <rect
        x="4.5"
        y="4.5"
        width="15"
        height="15"
        rx="3.5"
        fill="currentColor"
        fillOpacity={fillOpacity}
      />
      <rect
        x="4.5"
        y="4.5"
        width="15"
        height="15"
        rx="3.5"
        stroke="currentColor"
        strokeWidth="1.75"
      />
      <path
        d="M8.5 9.25h7M8.5 12.5h4.5M8.5 15.75h5.5"
        stroke="currentColor"
        strokeWidth="1.75"
        strokeLinecap="round"
      />
      <circle cx="15.75" cy="12.5" r="1.15" fill="currentColor" />
    </svg>
  );
}

export function NavLibraryIcon({ active = false, className = 'h-[18px] w-[18px]', ...props }: NavIconProps) {
  const fillOpacity = active ? 0.22 : 0.09;
  return (
    <svg viewBox="0 0 24 24" fill="none" aria-hidden="true" className={className} {...props}>
      <path
        d="M4.5 6.25A2.25 2.25 0 0 1 6.75 4H11a1 1 0 0 1 1 1v14.5a.5.5 0 0 1-.8.4 3.5 3.5 0 0 0-2.1-.7H6.25A1.75 1.75 0 0 1 4.5 17.45V6.25Z"
        fill="currentColor"
        fillOpacity={fillOpacity}
      />
      <path
        d="M19.5 6.25A2.25 2.25 0 0 0 17.25 4H13a1 1 0 0 0-1 1v14.5a.5.5 0 0 0 .8.4 3.5 3.5 0 0 1 2.1-.7h2.85a1.75 1.75 0 0 0 1.75-1.75V6.25Z"
        fill="currentColor"
        fillOpacity={fillOpacity}
      />
      <path
        d="M12 5.25C10.9 4.45 9.55 4 8 4H5.75A1.25 1.25 0 0 0 4.5 5.25v12.5A1.25 1.25 0 0 0 5.75 19H8.5c1.45 0 2.65.4 3.5 1.1.85-.7 2.05-1.1 3.5-1.1h2.75a1.25 1.25 0 0 0 1.25-1.25V5.25A1.25 1.25 0 0 0 18.25 4H16c-1.55 0-2.9.45-4 1.25ZM12 5.25V19.5"
        stroke="currentColor"
        strokeWidth="1.75"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function NavStylesIcon({ active = false, className = 'h-[18px] w-[18px]', ...props }: NavIconProps) {
  const fillOpacity = active ? 0.22 : 0.09;
  return (
    <svg viewBox="0 0 24 24" fill="none" aria-hidden="true" className={className} {...props}>
      <path
        d="M12 3.5l7 2.75v5.35c0 4.35-2.95 8.15-7 9.4-4.05-1.25-7-5.05-7-9.4V6.25L12 3.5Z"
        fill="currentColor"
        fillOpacity={fillOpacity}
      />
      <path
        d="M12 3.5l7 2.75v5.35c0 4.35-2.95 8.15-7 9.4-4.05-1.25-7-5.05-7-9.4V6.25L12 3.5Z"
        stroke="currentColor"
        strokeWidth="1.75"
        strokeLinejoin="round"
      />
      <path
        d="M9.25 10.5h5.5M9.25 14h5.5"
        stroke="currentColor"
        strokeWidth="1.75"
        strokeLinecap="round"
      />
      <circle cx="10.75" cy="10.5" r="1.25" fill="currentColor" />
      <circle cx="13.5" cy="14" r="1.25" fill="currentColor" />
    </svg>
  );
}

export function NavMobileIcon({ active = false, className = 'h-[18px] w-[18px]', ...props }: NavIconProps) {
  const fillOpacity = active ? 0.22 : 0.09;
  return (
    <svg viewBox="0 0 24 24" fill="none" aria-hidden="true" className={className} {...props}>
      <rect
        x="7"
        y="3.5"
        width="10"
        height="17"
        rx="2.5"
        fill="currentColor"
        fillOpacity={fillOpacity}
      />
      <rect
        x="7"
        y="3.5"
        width="10"
        height="17"
        rx="2.5"
        stroke="currentColor"
        strokeWidth="1.75"
      />
      <path
        d="M10.75 6.5h2.5M12 17.5h.01"
        stroke="currentColor"
        strokeWidth="1.75"
        strokeLinecap="round"
      />
      <path
        d="M10.25 11.75a2.25 2.25 0 0 1 3.5 0M9.25 13.75h5.5"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        opacity="0.85"
      />
    </svg>
  );
}

export function NavSettingsIcon({ active = false, className = 'h-[18px] w-[18px]', ...props }: NavIconProps) {
  const fillOpacity = active ? 0.22 : 0.09;
  return (
    <svg viewBox="0 0 24 24" fill="none" aria-hidden="true" className={className} {...props}>
      <circle cx="12" cy="12" r="7.5" fill="currentColor" fillOpacity={fillOpacity} />
      <path
        d="M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z"
        stroke="currentColor"
        strokeWidth="1.75"
      />
      <path
        d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1.08-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1.08 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.6.85 1 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1Z"
        stroke="currentColor"
        strokeWidth="1.65"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
