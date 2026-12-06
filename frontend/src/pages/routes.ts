import type { ComponentType } from 'react';
import {
  NavHistoryIcon,
  NavHomeIcon,
  NavInsightsIcon,
  NavLibraryIcon,
  NavMobileIcon,
  NavSettingsIcon,
  NavStylesIcon,
  type NavIconProps,
} from '../components/NavIcons';
import type { PageId } from '../hooks/useRoute';

export type RouteGroup = 'workspace' | 'configure';

export interface RouteDefinition {
  id: PageId;
  path: string;
  label: string;
  shortLabel: string;
  group: RouteGroup;
  phaseLabel: string;
  title: string;
  description: string;
  icon: ComponentType<NavIconProps>;
  apiEndpoints: string[];
  tableKey?: string;
  upcomingItems: string[];
}

export const ROUTES: RouteDefinition[] = [
  {
    id: 'home',
    path: '/',
    label: 'Home',
    shortLabel: 'Home',
    group: 'workspace',
    phaseLabel: 'Phase 5 · Dashboard Page 1',
    title: 'Home',
    description:
      'Your calm daily overview: today’s dictations, WPM pace, streak summary, and 100% local voice status.',
    icon: NavHomeIcon,
    apiEndpoints: ['GET /api/insights', 'GET /api/history', 'WS /ws'],
    tableKey: 'history',
    upcomingItems: [
      'Live Today’s Dictations feed with instant copy & search',
      'WPM gauge, Fixes Made counter, and Unlimited Local/Hybrid card',
    ],
  },
  {
    id: 'history',
    path: '/history',
    label: 'History',
    shortLabel: 'History',
    group: 'workspace',
    phaseLabel: 'Phase 6 · Dashboard Page 2',
    title: 'History',
    description:
      'Searchable transcript timeline with expandable raw vs. cleaned diffs, context badges, and 1-click re-transforms.',
    icon: NavHistoryIcon,
    apiEndpoints: [
      'GET /api/history',
      'POST /api/history/{id}/retransform',
      'POST /api/history/{id}/repaste',
      'DELETE /api/history/{id}',
      'POST /api/dictionary',
    ],
    tableKey: 'history',
    upcomingItems: [
      'Filterable timeline by app, category, intent, and source device',
      'Expandable Raw vs. Cleaned diff showing filler & dictionary fixes',
      '1-click Copy, Re-paste, Re-run Transform, and Add to Dictionary',
    ],
  },
  {
    id: 'insights',
    path: '/insights',
    label: 'Insights',
    shortLabel: 'Insights',
    group: 'workspace',
    phaseLabel: 'Phase 5 · Analytics',
    title: 'Insights',
    description:
      '100% locally computed voice analytics: WPM pace, streak heatmap, desktop vs. mobile split, and weekly digest.',
    icon: NavInsightsIcon,
    apiEndpoints: ['GET /api/insights', 'GET /api/insights/digest'],
    tableKey: 'history',
    upcomingItems: [
      'GitHub-style daily streak heatmap & category breakdown',
      'Local Voice Profile & Weekly Speaking Digest',
    ],
  },
  {
    id: 'library',
    path: '/library',
    label: 'Library',
    shortLabel: 'Library',
    group: 'workspace',
    phaseLabel: 'Phase 8 · Dashboard Page 4',
    title: 'Library',
    description:
      'Teach XoProse your vocabulary, build instant <5ms voice snippets, capture voice notes, and import read-only from Wispr Flow in one click.',
    icon: NavLibraryIcon,
    apiEndpoints: [
      'GET/POST/PATCH/DELETE /api/dictionary',
      'GET/POST/PATCH/DELETE /api/snippets',
      'GET/POST/PATCH/DELETE /api/scratchpad',
    ],
    tableKey: 'snippets',
    upcomingItems: [
      'Custom Dictionary with phonetic aliases & auto-learned terms',
      'Voice Snippets macro editor & pinned Scratchpad notes',
      '1-Click read-only Wispr Flow Importer & shareable JSON Context Packs',
    ],
  },
  {
    id: 'styles',
    path: '/styles',
    label: 'Styles & Privacy',
    shortLabel: 'Styles & Privacy',
    group: 'configure',
    phaseLabel: 'Phase 7 · Dashboard Page 3',
    title: 'Styles & Privacy',
    description:
      'Configure per-app writing tones, 1-hotkey Transforms (Polish & Prompt Engineer), and the local-only Privacy Blocklist.',
    icon: NavStylesIcon,
    apiEndpoints: ['GET/POST/PATCH/DELETE /api/modes', 'GET/POST/PATCH/DELETE /api/transforms'],
    tableKey: 'modes',
    upcomingItems: [
      'Category tabs & 3-card tone presets (Formal, Casual, Very casual)',
      'Built-in & custom Transform editor with Auto Apply toggle',
      'Visual Privacy Blocklist manager forcing 100% local processing',
    ],
  },
  {
    id: 'mobile',
    path: '/mobile',
    label: 'Phone Companion',
    shortLabel: 'Phone Companion',
    group: 'configure',
    phaseLabel: 'Phase 10 · Dashboard Page 6',
    title: 'Phone Companion',
    description:
      'Pair your phone over local Wi-Fi as a live Remote Mic or share the standalone BYOK Mobile PWA with teammates and friends.',
    icon: NavMobileIcon,
    apiEndpoints: ['GET /api/pairing', 'POST /api/audio/transcribe', 'WS /ws'],
    upcomingItems: [
      'Instant LAN QR code pairing with zero cloud transcript storage',
      'Thumb-friendly mobile record orb with British English + Urdu support',
      'Remote Mic handoff to desktop clipboard/cursor + Standalone BYOK mode',
    ],
  },
  {
    id: 'settings',
    path: '/settings',
    label: 'Settings',
    shortLabel: 'Settings',
    group: 'configure',
    phaseLabel: 'Phase 9 · Dashboard Page 5',
    title: 'Settings',
    description:
      'Control hotkeys (Ctrl + Win), microphones, British English + Urdu languages, Hybrid/Local engines, BYOK keys, and privacy switches.',
    icon: NavSettingsIcon,
    apiEndpoints: ['GET/PATCH /api/settings', 'GET /api/audio/devices'],
    tableKey: 'settings',
    upcomingItems: [
      'Shortcut picker (Push-to-Talk & Toggle), microphone & language selector',
      'System switches: Launch at login, Flow Bar visibility, auto-mute audio',
      'Hybrid/Local Whisper model picker, BYOK API keys & 100% Local-Only Mode',
    ],
  },
];

export function getRouteById(id: PageId): RouteDefinition {
  return ROUTES.find((r) => r.id === id) ?? ROUTES[0];
}
