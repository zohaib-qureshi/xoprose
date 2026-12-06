import { useCallback, useId, useMemo, useRef } from 'react';
import {
  motion,
  useMotionTemplate,
  useMotionValue,
  useReducedMotion,
  useSpring,
} from 'motion/react';
import type { DaemonStatus } from '../../types/api';

export type XoProseLogoSize = 'sm' | 'md' | 'lg';

interface XoProseLogo3DProps {
  size?: XoProseLogoSize;
  status?: DaemonStatus;
  audioLevels?: number[];
  className?: string;
  interactive?: boolean;
}

const SIZE_MAP: Record<XoProseLogoSize, number> = {
  sm: 34,
  md: 48,
  lg: 76,
};

/**
 * XoProse "Kinetic Flow" 3D Emblem.
 *
 * Visual meaning:
 * - Sweeping diagonal S-ribbon: raw spoken voice transforming into effortless, polished flow
 *   (with a subtle calligraphic nod to English + Urdu script).
 * - Interlocking counter-arc + central aperture: forms the "X" crossing and "O" acoustic core.
 * - Multi-plane 3D parallax: sculpted ribbon floats above a brushed monolith housing.
 */
export function XoProseLogo3D({
  size = 'sm',
  status = 'idle',
  audioLevels,
  className = '',
  interactive = true,
}: XoProseLogo3DProps) {
  const uid = useId().replace(/:/g, '');
  const containerRef = useRef<HTMLDivElement>(null);
  const prefersReducedMotion = useReducedMotion();
  const px = SIZE_MAP[size];

  const rawRotateX = useMotionValue(0);
  const rawRotateY = useMotionValue(0);
  const rawShiftX = useMotionValue(0);
  const rawShiftY = useMotionValue(0);
  const rawSheenX = useMotionValue(35);
  const rawSheenY = useMotionValue(20);

  const springCfg = { stiffness: 300, damping: 24, mass: 0.65 };
  const rotateX = useSpring(rawRotateX, springCfg);
  const rotateY = useSpring(rawRotateY, springCfg);
  const shiftX = useSpring(rawShiftX, springCfg);
  const shiftY = useSpring(rawShiftY, springCfg);
  const sheenX = useSpring(rawSheenX, { stiffness: 240, damping: 26 });
  const sheenY = useSpring(rawSheenY, { stiffness: 240, damping: 26 });

  const sheenGradient = useMotionTemplate`radial-gradient(circle at ${sheenX}% ${sheenY}%, rgba(255,255,255,0.28) 0%, rgba(255,255,255,0.05) 42%, transparent 72%)`;

  const handlePointerMove = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      if (!interactive || prefersReducedMotion || !containerRef.current) return;
      const rect = containerRef.current.getBoundingClientRect();
      const nx = (e.clientX - rect.left) / rect.width - 0.5;
      const ny = (e.clientY - rect.top) / rect.height - 0.5;
      const maxTilt = size === 'lg' ? 14 : 16;
      rawRotateY.set(nx * maxTilt * 2);
      rawRotateX.set(-ny * maxTilt * 2);
      rawShiftX.set(nx * 3.5);
      rawShiftY.set(ny * 3.5);
      rawSheenX.set(50 + nx * 70);
      rawSheenY.set(50 + ny * 70);
    },
    [interactive, prefersReducedMotion, rawRotateX, rawRotateY, rawShiftX, rawShiftY, rawSheenX, rawSheenY, size]
  );

  const handlePointerLeave = useCallback(() => {
    rawRotateX.set(0);
    rawRotateY.set(0);
    rawShiftX.set(0);
    rawShiftY.set(0);
    rawSheenX.set(35);
    rawSheenY.set(20);
  }, [rawRotateX, rawRotateY, rawShiftX, rawShiftY, rawSheenX, rawSheenY]);

  const isRecording = status === 'recording';
  const isProcessing = status === 'processing';

  const voiceEnergy = useMemo(() => {
    if (!isRecording || !audioLevels || audioLevels.length === 0) return 0;
    const avg = audioLevels.reduce((acc, v) => acc + v, 0) / audioLevels.length;
    return Math.max(0.08, Math.min(1, avg));
  }, [isRecording, audioLevels]);

  return (
    <div
      ref={containerRef}
      onPointerMove={handlePointerMove}
      onPointerLeave={handlePointerLeave}
      style={{ width: px, height: px, perspective: 520 }}
      className={`relative inline-flex shrink-0 select-none items-center justify-center ${className}`}
      aria-hidden="true"
    >
      <motion.div
        style={{
          width: px,
          height: px,
          rotateX: prefersReducedMotion ? 0 : rotateX,
          rotateY: prefersReducedMotion ? 0 : rotateY,
          transformStyle: 'preserve-3d',
        }}
        whileHover={interactive && !prefersReducedMotion ? { scale: 1.05 } : undefined}
        whileTap={interactive && !prefersReducedMotion ? { scale: 0.94 } : undefined}
        transition={{ type: 'spring', stiffness: 420, damping: 28 }}
        className="relative h-full w-full rounded-[28%] shadow-[0_8px_18px_-5px_rgba(19,93,88,0.36),0_2px_5px_-1px_rgba(28,25,23,0.16)] dark:shadow-[0_10px_24px_-6px_rgba(0,0,0,0.72),0_0_0_1px_rgba(45,212,191,0.18)]"
      >
        {/* Base Layer: Brushed Monolith Housing */}
        <svg
          viewBox="0 0 120 120"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
          className="h-full w-full"
        >
          <defs>
            <linearGradient id={`xo-bg-${uid}`} x1="14" y1="8" x2="106" y2="112" gradientUnits="userSpaceOnUse">
              <stop offset="0%" className="[stop-color:#19736c] dark:[stop-color:#1b2027]" />
              <stop offset="55%" className="[stop-color:#11534f] dark:[stop-color:#11151a]" />
              <stop offset="100%" className="[stop-color:#093330] dark:[stop-color:#07090b]" />
            </linearGradient>

            <linearGradient id={`xo-rim-${uid}`} x1="10" y1="6" x2="110" y2="114" gradientUnits="userSpaceOnUse">
              <stop offset="0%" className="[stop-color:rgba(255,252,245,0.55)] dark:[stop-color:rgba(45,212,191,0.62)]" />
              <stop offset="48%" className="[stop-color:rgba(255,255,255,0.12)] dark:[stop-color:rgba(255,255,255,0.08)]" />
              <stop offset="100%" className="[stop-color:rgba(6,28,26,0.5)] dark:[stop-color:rgba(0,0,0,0.85)]" />
            </linearGradient>

            <radialGradient id={`xo-ambient-${uid}`} cx="50%" cy="50%" r="50%">
              <stop offset="0%" className="[stop-color:rgba(153,246,228,0.22)] dark:[stop-color:rgba(45,212,191,0.22)]" />
              <stop offset="100%" stopColor="transparent" />
            </radialGradient>
          </defs>

          {/* Subtle 3D plinth */}
          <rect
            x="4"
            y="6.5"
            width="112"
            height="112"
            rx="32"
            className="fill-[#062220] dark:fill-[#030405]"
          />

          {/* Primary sculpted housing */}
          <rect
            x="4"
            y="4"
            width="112"
            height="112"
            rx="32"
            fill={`url(#xo-bg-${uid})`}
            stroke={`url(#xo-rim-${uid})`}
            strokeWidth="2.2"
          />

          {/* Soft internal radial glow behind the symbol */}
          <circle cx="60" cy="60" r="42" fill={`url(#xo-ambient-${uid})`} />
        </svg>

        {/* Floating 3D Symbol Layer (Parallax-shifted relative to housing) */}
        <motion.svg
          viewBox="0 0 120 120"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
          style={{
            x: prefersReducedMotion ? 0 : shiftX,
            y: prefersReducedMotion ? 0 : shiftY,
            transform: 'translateZ(10px)',
          }}
          className="pointer-events-none absolute inset-0 h-full w-full"
        >
          <defs>
            {/* Under-arc with subtle ambient occlusion where it dips beneath the upper ribbon */}
            <linearGradient id={`xo-arc-under-${uid}`} x1="31" y1="35" x2="92" y2="84" gradientUnits="userSpaceOnUse">
              <stop offset="0%" className="[stop-color:#99f6e4] dark:[stop-color:#5eead4]" />
              <stop offset="32%" className="[stop-color:#2dd4bf] dark:[stop-color:#14b8a6]" />
              <stop offset="48%" className="[stop-color:#0b4f4a] dark:[stop-color:#0b5550]" />
              <stop offset="68%" className="[stop-color:#2dd4bf] dark:[stop-color:#14b8a6]" />
              <stop offset="100%" className="[stop-color:#5eead4] dark:[stop-color:#2dd4bf]" />
            </linearGradient>

            {/* Primary sculpted 3D Flow Ribbon */}
            <linearGradient id={`xo-ribbon-${uid}`} x1="25" y1="83" x2="95" y2="37" gradientUnits="userSpaceOnUse">
              <stop offset="0%" className="[stop-color:#ccfbf1] dark:[stop-color:#5eead4]" />
              <stop offset="48%" stopColor="#ffffff" />
              <stop offset="100%" className="[stop-color:#f0fdfa] dark:[stop-color:#ccfbf1]" />
            </linearGradient>

            {/* Subtle specular crest along the upper ribbon */}
            <linearGradient id={`xo-crest-${uid}`} x1="25" y1="83" x2="95" y2="37" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stopColor="rgba(255,255,255,0.18)" />
              <stop offset="50%" stopColor="rgba(255,255,255,0.85)" />
              <stop offset="100%" stopColor="rgba(255,255,255,0.18)" />
            </linearGradient>

            {/* Soft 3D cast shadow where upper ribbon lifts over the lower arc */}
            <filter id={`xo-depth-${uid}`} x="-25%" y="-25%" width="150%" height="150%">
              <feDropShadow dx="0" dy="3.5" stdDeviation="3" floodColor="#031211" floodOpacity="0.62" />
            </filter>
          </defs>

          {/* Organic Lower Arc (tucks smoothly beneath the Flow Ribbon) */}
          <path
            d="M31 35 C42 26, 61 31, 69 49 C76 66, 85 77, 92 84"
            stroke={`url(#xo-arc-under-${uid})`}
            strokeWidth="12.5"
            strokeLinecap="round"
          />

          {/* Primary Organic 3D Flow Ribbon with soft cast shadow */}
          <path
            d="M25 83 C36 93, 52 84, 60 61 C68 38, 84 27, 95 37"
            stroke={`url(#xo-ribbon-${uid})`}
            strokeWidth="13.5"
            strokeLinecap="round"
            filter={`url(#xo-depth-${uid})`}
          />

          {/* Subtle 3D specular crest along the upper ribbon */}
          <path
            d="M27 81 C37 90, 52 82, 60 61 C68 40, 83 30, 93 38"
            stroke={`url(#xo-crest-${uid})`}
            strokeWidth="2.2"
            strokeLinecap="round"
          />

          {/* Processing flow pulse traveling smoothly along the ribbon */}
          {isProcessing && !prefersReducedMotion && (
            <motion.path
              d="M25 83 C36 93, 52 84, 60 61 C68 38, 84 27, 95 37"
              stroke="#ffffff"
              strokeWidth="13.5"
              strokeLinecap="round"
              strokeDasharray="26 110"
              animate={{ strokeDashoffset: [136, -136] }}
              transition={{ duration: 1.25, repeat: Infinity, ease: 'easeInOut' }}
            />
          )}

          {/* Live Voice Pearl & Ripple Ring (only illuminated during active recording) */}
          {isRecording && (
            <>
              <motion.circle
                cx="60"
                cy="60"
                fill="#fb7185"
                initial={{ r: 5 }}
                animate={{ r: 5.5 + voiceEnergy * 3.5 }}
                transition={{ type: 'spring', stiffness: 420, damping: 24 }}
              />
              {!prefersReducedMotion && (
                <motion.circle
                  cx="60"
                  cy="60"
                  fill="none"
                  stroke="#fb7185"
                  strokeWidth="2"
                  initial={{ r: 9, opacity: 0.75 }}
                  animate={{ r: 22 + voiceEnergy * 10, opacity: 0 }}
                  transition={{ duration: 1.1, repeat: Infinity, ease: 'easeOut' }}
                />
              )}
            </>
          )}
        </motion.svg>

        {/* Dynamic pointer-tracked specular sheen overlay */}
        {interactive && !prefersReducedMotion && (
          <motion.div
            style={{ background: sheenGradient }}
            className="pointer-events-none absolute inset-0 rounded-[28%]"
          />
        )}
      </motion.div>
    </div>
  );
}
