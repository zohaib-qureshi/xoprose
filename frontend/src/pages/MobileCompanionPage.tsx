import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertCircle,
  Check,
  CheckCircle2,
  Clipboard,
  ClipboardPaste,
  CloudLightning,
  Copy,
  Download,
  Eye,
  EyeOff,
  FileJson,
  Globe,
  Infinity as InfinityIcon,
  KeyRound,
  Laptop,
  Link2,
  Lock,
  Mic,
  Monitor,
  QrCode,
  RefreshCw,
  Send,
  Share2,
  ShieldCheck,
  Smartphone,
  Sparkles,
  SunMedium,
  Trash2,
  Upload,
  Wand2,
  Wifi,
  WifiOff,
  X,
} from 'lucide-react';
import { useWakeLock } from '../hooks/useWakeLock';
import { XoProseLogo3D } from '../components/brand/XoProseLogo3D';
import { api } from '../lib/api';
import {
  IDLE_LEVELS,
  startMobileAudioCapture,
  type ActiveMobileRecorder,
} from '../lib/mobileAudio';
import {
  appendStandaloneHistory,
  cleanTranscriptClientSide,
  clearBrowserContextPack,
  clearStandaloneHistory,
  loadBrowserContextPack,
  loadByokConfig,
  loadStandaloneHistory,
  maskApiKey,
  saveBrowserContextPack,
  saveByokConfig,
  transcribeWithStandaloneByok,
  verifyByokApiKey,
  type BrowserContextPack,
  type ByokConfig,
  type ByokProvider,
  type ByokVerifyResult,
  type MobileLanguageMode,
  type MobileTransformPreset,
  type StandaloneHistoryEntry,
} from '../lib/standaloneByok';
import type {
  ConnectionState,
  DaemonStatusPayload,
  DesktopAction,
  HealthResponse,
  HistoryEntry,
  InsightsResponse,
  PairingInfo,
  PairingVerifyResponse,
} from '../types/api';

export interface MobileCompanionPageProps {
  daemon: DaemonStatusPayload;
  connectionState: ConnectionState;
  health: HealthResponse | null;
  syncRevision: number;
  lastCompletedEntry: HistoryEntry | null;
  defaultMode?: CompanionMode;
}

type CompanionMode = 'paired' | 'standalone';
type OrbStage = 'idle' | 'recording' | 'processing';
type HistoryScopeFilter = 'mobile' | 'all';

interface BeforeInstallPromptEvent extends Event {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: 'accepted' | 'dismissed'; platform: string }>;
}

interface LatestOutcome {
  id: number | string | null;
  rawText: string;
  cleanedText: string;
  language: string;
  engine: string;
  transformUsed: string;
  fixesCount: number;
  dictFixesCount: number;
  latencyMs: number;
  desktopMethod?: string;
  desktopRequested?: DesktopAction;
  mode: CompanionMode;
}

const PAIRING_TOKEN_KEY = 'xoprose.mobile.pairingToken';
const PAIRED_API_URL_KEY = 'xoprose.mobile.pairedApiUrl';
const DESKTOP_ACTION_KEY = 'xoprose.mobile.desktopAction';

const LANGUAGE_CHOICES: Array<{ id: MobileLanguageMode; label: string; badge: string }> = [
  { id: 'multilingual', label: 'Multilingual', badge: 'Auto' },
  { id: 'en-GB', label: 'English', badge: 'EN' },
  { id: 'ur', label: 'Urdu', badge: 'اردو' },
];

const TRANSFORM_CHOICES: Array<{ id: MobileTransformPreset; label: string }> = [
  { id: '', label: 'Clean Dictation' },
  { id: 'Polish', label: 'Polish' },
  { id: 'Prompt Engineer', label: 'Prompt Engineer' },
];

const DESKTOP_ACTION_CHOICES: Array<{
  id: DesktopAction;
  label: string;
  hint: string;
}> = [
  { id: 'paste', label: 'Live Paste to PC', hint: 'Auto-types into active desktop window' },
  { id: 'clipboard', label: 'PC Clipboard', hint: 'Copies onto desktop clipboard' },
  { id: 'none', label: 'Phone Only', hint: 'Syncs history without touching PC clipboard' },
];

function readStoredString(key: string, fallback = ''): string {
  try {
    return window.localStorage.getItem(key) ?? fallback;
  } catch {
    return fallback;
  }
}

function writeStoredString(key: string, value: string): void {
  try {
    if (value) {
      window.localStorage.setItem(key, value);
    } else {
      window.localStorage.removeItem(key);
    }
  } catch {
    // ignore
  }
}

function readInitialDesktopAction(): DesktopAction {
  const saved = readStoredString(DESKTOP_ACTION_KEY, 'paste');
  if (saved === 'clipboard' || saved === 'none' || saved === 'paste') {
    return saved;
  }
  return 'paste';
}

function formatDurationClock(ms: number): string {
  const totalSec = Math.max(0, Math.floor(ms / 1000));
  const mins = Math.floor(totalSec / 60);
  const secs = totalSec % 60;
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

function formatRelativeTimestamp(iso: string): string {
  if (!iso) return 'Just now';
  const parsed = Date.parse(iso);
  if (Number.isNaN(parsed)) return iso;
  const diffSec = Math.max(0, Math.round((Date.now() - parsed) / 1000));
  if (diffSec < 45) return 'Just now';
  if (diffSec < 3600) return `${Math.floor(diffSec / 60)}m ago`;
  if (diffSec < 86400) return `${Math.floor(diffSec / 3600)}h ago`;
  return new Date(parsed).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
}

function resolveFrontendPort(): number | undefined {
  if (typeof window === 'undefined') return undefined;
  const portNum = Number(window.location.port);
  if (Number.isInteger(portNum) && portNum > 0 && portNum <= 65535) {
    return portNum;
  }
  return undefined;
}

export function MobileCompanionPage({
  daemon,
  connectionState,
  syncRevision,
  lastCompletedEntry,
  defaultMode = 'paired',
}: MobileCompanionPageProps) {
  // Parse ?pair=, ?token=, ?api=, ?mode= from companion QR / URL
  const initialQuery = useMemo(() => {
    if (typeof window === 'undefined') {
      return { pairToken: '', apiOverride: '', requestedMode: null as CompanionMode | null };
    }
    const params = new URLSearchParams(window.location.search);
    const pairToken = (params.get('pair') || params.get('token') || '').trim();
    const apiOverride = (params.get('api') || '').trim();
    const rawMode = (params.get('mode') || '').trim().toLowerCase();
    const requestedMode: CompanionMode | null =
      rawMode === 'standalone' || rawMode === 'byok'
        ? 'standalone'
        : rawMode === 'paired'
          ? 'paired'
          : null;
    return { pairToken, apiOverride, requestedMode };
  }, []);

  const [companionMode, setCompanionMode] = useState<CompanionMode>(
    () => initialQuery.requestedMode ?? (initialQuery.pairToken ? 'paired' : defaultMode),
  );
  const [userChoseMode, setUserChoseMode] = useState<boolean>(
    Boolean(initialQuery.requestedMode || initialQuery.pairToken),
  );

  // Paired LAN state
  const [pairingToken, setPairingToken] = useState<string>(() => {
    if (initialQuery.pairToken) {
      writeStoredString(PAIRING_TOKEN_KEY, initialQuery.pairToken);
      return initialQuery.pairToken;
    }
    return readStoredString(PAIRING_TOKEN_KEY, '');
  });
  const [customApiBase, setCustomApiBase] = useState<string>(() =>
    readStoredString(PAIRED_API_URL_KEY, ''),
  );
  const [pairingInfo, setPairingInfo] = useState<PairingInfo | null>(null);
  const [pairingVerify, setPairingVerify] = useState<PairingVerifyResponse | null>(null);
  const [loadingPairing, setLoadingPairing] = useState<boolean>(false);
  const [desktopAction, setDesktopAction] = useState<DesktopAction>(readInitialDesktopAction);
  const [showManualHostConfig, setShowManualHostConfig] = useState<boolean>(false);

  // Synced History & Insights (Paired mode)
  const [syncedHistory, setSyncedHistory] = useState<HistoryEntry[]>([]);
  const [historyFilter, setHistoryFilter] = useState<HistoryScopeFilter>('mobile');
  const [insights, setInsights] = useState<InsightsResponse | null>(null);

  // Record Orb & Audio state
  const [orbStage, setOrbStage] = useState<OrbStage>('idle');
  const [orbLevels, setOrbLevels] = useState<number[]>(IDLE_LEVELS);
  const [elapsedMs, setElapsedMs] = useState<number>(0);
  const recorderRef = useRef<ActiveMobileRecorder | null>(null);
  const timerRef = useRef<number | null>(null);

  // Shared Dictation Options (Paired & Standalone)
  const [byokConfig, setByokConfig] = useState<ByokConfig>(loadByokConfig);
  const [languageMode, setLanguageMode] = useState<MobileLanguageMode>(
    () => loadByokConfig().languageMode,
  );
  const [transformPreset, setTransformPreset] = useState<MobileTransformPreset>(
    () => loadByokConfig().transformName,
  );

  // Quick Text / Keyboard Voice Handoff input
  const [quickText, setQuickText] = useState<string>('');
  const [submittingQuickText, setSubmittingQuickText] = useState<boolean>(false);

  // Standalone BYOK state
  const [draftApiKey, setDraftApiKey] = useState<string>(() => {
    const cfg = loadByokConfig();
    return cfg.provider === 'groq' ? cfg.groqApiKey : cfg.geminiApiKey;
  });
  const [showSecretKey, setShowSecretKey] = useState<boolean>(false);
  const [verifyingKey, setVerifyingKey] = useState<boolean>(false);
  const [keyVerifyResult, setKeyVerifyResult] = useState<ByokVerifyResult | null>(null);
  const [standaloneHistory, setStandaloneHistory] =
    useState<StandaloneHistoryEntry[]>(loadStandaloneHistory);
  const [contextPack, setContextPack] = useState<BrowserContextPack | null>(loadBrowserContextPack);
  const packInputRef = useRef<HTMLInputElement | null>(null);

  // Feedback, Copy, PWA Install & Wake Lock
  const [latestOutcome, setLatestOutcome] = useState<LatestOutcome | null>(null);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [toastMessage, setToastMessage] = useState<string | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [installPromptEvent, setInstallPromptEvent] = useState<BeforeInstallPromptEvent | null>(
    null,
  );
  const [isInstalledPwa, setIsInstalledPwa] = useState<boolean>(() => {
    if (typeof window === 'undefined') return false;
    return (
      window.matchMedia?.('(display-mode: standalone)').matches ||
      Boolean((window.navigator as unknown as { standalone?: boolean }).standalone)
    );
  });
  const [swReady, setSwReady] = useState<boolean>(false);
  const [showInstallSheet, setShowInstallSheet] = useState<boolean>(false);

  const wakeLock = useWakeLock(orbStage === 'recording' || orbStage === 'processing');

  const showToast = useCallback((msg: string) => {
    setToastMessage(msg);
    window.setTimeout(() => {
      setToastMessage((curr) => (curr === msg ? null : curr));
    }, 3200);
  }, []);

  const markCopied = useCallback((tag: string) => {
    setCopiedId(tag);
    window.setTimeout(() => {
      setCopiedId((curr) => (curr === tag ? null : curr));
    }, 1800);
  }, []);

  // Detect PWA install prompt & service worker registration
  useEffect(() => {
    const onBeforeInstall = (e: Event) => {
      e.preventDefault();
      setInstallPromptEvent(e as BeforeInstallPromptEvent);
    };
    const onAppInstalled = () => {
      setIsInstalledPwa(true);
      setInstallPromptEvent(null);
      showToast('XoProse installed to your device.');
    };

    window.addEventListener('beforeinstallprompt', onBeforeInstall);
    window.addEventListener('appinstalled', onAppInstalled);

    if ('serviceWorker' in navigator) {
      navigator.serviceWorker
        .getRegistration()
        .then((reg) => {
          if (reg) setSwReady(true);
        })
        .catch(() => undefined);
      navigator.serviceWorker.ready
        .then(() => setSwReady(true))
        .catch(() => undefined);
    }

    return () => {
      window.removeEventListener('beforeinstallprompt', onBeforeInstall);
      window.removeEventListener('appinstalled', onAppInstalled);
    };
  }, [showToast]);

  // Auto-fallback to Standalone BYOK if desktop daemon is completely unreachable and user hasn't chosen a mode
  useEffect(() => {
    if (!userChoseMode && connectionState === 'disconnected' && !pairingInfo) {
      // Static deploys (Vercel / Pages) have no daemon: default to Standalone BYOK.
      setCompanionMode('standalone');
    }
  }, [connectionState, pairingInfo, userChoseMode]);

  const effectiveBaseOverride = useMemo(() => {
    if (customApiBase.trim()) return customApiBase.trim();
    if (connectionState !== 'connected' && initialQuery.apiOverride) {
      return initialQuery.apiOverride;
    }
    return undefined;
  }, [connectionState, customApiBase, initialQuery.apiOverride]);

  const loadPairedData = useCallback(async () => {
    setLoadingPairing(true);
    try {
      const port = resolveFrontendPort();
      const [pairRes, histRes, insRes] = await Promise.all([
        api.getPairing(port, effectiveBaseOverride),
        api.getHistory({
          source_device: historyFilter === 'mobile' ? 'mobile' : undefined,
          limit: 12,
        }),
        api.getInsights(30),
      ]);
      setPairingInfo(pairRes);
      setSyncedHistory(histRes.items);
      setInsights(insRes);

      const tokenToVerify = pairingToken || pairRes.token;
      if (tokenToVerify) {
        const verifyRes = await api.verifyPairing(
          { pair: tokenToVerify },
          effectiveBaseOverride,
        );
        setPairingVerify(verifyRes);
        if (!pairingToken && pairRes.token) {
          setPairingToken(pairRes.token);
          writeStoredString(PAIRING_TOKEN_KEY, pairRes.token);
        }
      }
    } catch {
      // Paired backend may be offline when running purely as a static BYOK PWA
    } finally {
      setLoadingPairing(false);
    }
  }, [effectiveBaseOverride, historyFilter, pairingToken]);

  useEffect(() => {
    void loadPairedData();
  }, [loadPairedData, syncRevision, lastCompletedEntry?.id]);

  // Cleanup active recording timer/stream on unmount
  useEffect(() => {
    return () => {
      if (timerRef.current !== null) {
        window.clearInterval(timerRef.current);
      }
      if (recorderRef.current) {
        void recorderRef.current.cancel();
      }
    };
  }, []);

  const handleSelectMode = (next: CompanionMode) => {
    setUserChoseMode(true);
    setCompanionMode(next);
    setErrorBanner(null);
  };

  const handleLanguageChange = (next: MobileLanguageMode) => {
    setLanguageMode(next);
    const nextCfg = saveByokConfig({ ...byokConfig, languageMode: next });
    setByokConfig(nextCfg);
  };

  const handleTransformChange = (next: MobileTransformPreset) => {
    setTransformPreset(next);
    const nextCfg = saveByokConfig({ ...byokConfig, transformName: next });
    setByokConfig(nextCfg);
  };

  const handleDesktopActionChange = (next: DesktopAction) => {
    setDesktopAction(next);
    writeStoredString(DESKTOP_ACTION_KEY, next);
  };

  const handleCopyText = async (text: string, tag: string, toastLabel = 'Copied to clipboard.') => {
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      markCopied(tag);
      showToast(toastLabel);
    } catch {
      showToast('Clipboard copy requires browser permission.');
    }
  };

  const handleShareText = async (text: string, title = 'XoProse Transcript') => {
    if (!text) return;
    if (typeof navigator !== 'undefined' && typeof navigator.share === 'function') {
      try {
        await navigator.share({ title, text });
        return;
      } catch {
        // User cancelled native share sheet; do not show error
        return;
      }
    }
    await handleCopyText(text, `share-${Date.now()}`, 'Copied text to share.');
  };

  const handleRotatePairingToken = async () => {
    try {
      const port = resolveFrontendPort();
      const refreshed = await api.refreshPairing(port, effectiveBaseOverride);
      setPairingInfo(refreshed);
      setPairingToken(refreshed.token);
      writeStoredString(PAIRING_TOKEN_KEY, refreshed.token);
      const verified = await api.verifyPairing({ pair: refreshed.token }, effectiveBaseOverride);
      setPairingVerify(verified);
      showToast('Pairing token rotated and QR code refreshed.');
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : 'Unable to rotate pairing token.');
    }
  };

  const handleStartRecording = async () => {
    if (orbStage !== 'idle') return;
    setErrorBanner(null);

    if (companionMode === 'standalone') {
      const activeKey =
        byokConfig.provider === 'groq' ? byokConfig.groqApiKey : byokConfig.geminiApiKey;
      if (!activeKey.trim()) {
        setErrorBanner(
          `Save your ${byokConfig.provider === 'groq' ? 'Groq' : 'Gemini'} API key below before recording in Standalone BYOK mode.`,
        );
        return;
      }
    }

    try {
      setOrbLevels(IDLE_LEVELS);
      setElapsedMs(0);
      const activeRecorder = await startMobileAudioCapture({
        onLevels: (levels) => setOrbLevels(levels),
      });
      recorderRef.current = activeRecorder;
      setOrbStage('recording');

      const startedAt = Date.now();
      timerRef.current = window.setInterval(() => {
        setElapsedMs(Date.now() - startedAt);
      }, 200);
    } catch (err) {
      setOrbStage('idle');
      setErrorBanner(
        err instanceof Error
          ? err.message
          : 'Could not access microphone. Allow microphone permissions in your browser.',
      );
    }
  };

  const handleCancelRecording = async () => {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
    const activeRecorder = recorderRef.current;
    recorderRef.current = null;
    setOrbStage('idle');
    setOrbLevels(IDLE_LEVELS);
    setElapsedMs(0);
    if (activeRecorder) {
      await activeRecorder.cancel();
    }
  };

  const handleFinishRecording = async () => {
    if (orbStage !== 'recording' || !recorderRef.current) return;
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
    const activeRecorder = recorderRef.current;
    recorderRef.current = null;
    setOrbStage('processing');

    try {
      const recorded = await activeRecorder.stop();

      if (companionMode === 'paired') {
        const form = new FormData();
        form.append('file', recorded.wavBlob, 'mobile-dictation.wav');
        form.append('source_device', 'mobile');
        form.append('app_name', 'XoProse Mobile PWA');
        form.append('category', 'Other');
        form.append('desktop_action', desktopAction);
        if (transformPreset) {
          form.append('transform_name', transformPreset);
        }
        if (languageMode !== 'multilingual') {
          form.append('language_hint', languageMode);
        }
        if (pairingToken) {
          form.append('pairing_token', pairingToken);
        }

        const res = await api.transcribeAudio(form, effectiveBaseOverride);
        const outcome: LatestOutcome = {
          id: res.entry?.id ?? null,
          rawText: res.raw_text,
          cleanedText: res.cleaned_text,
          language: res.language,
          engine: res.engine,
          transformUsed: res.transform_used,
          fixesCount: res.fixes_count,
          dictFixesCount: res.dict_fixes_count,
          latencyMs: res.latency_ms,
          desktopMethod: res.desktop_delivery?.method_used,
          desktopRequested: res.desktop_delivery?.requested ?? desktopAction,
          mode: 'paired',
        };
        if (res.entry) {
          setSyncedHistory((prev) =>
            [res.entry!, ...prev.filter((item) => item.id !== res.entry!.id)].slice(0, 12),
          );
        }
        setLatestOutcome(outcome);
        void loadPairedData();

        if (desktopAction === 'paste' && res.desktop_delivery?.delivered) {
          showToast('Transcribed & live-pasted to Desktop PC.');
        } else if (desktopAction === 'clipboard' && res.desktop_delivery?.delivered) {
          showToast('Transcribed & copied to Desktop PC clipboard.');
        } else {
          showToast('Mobile dictation synced to XoProse history.');
        }
      } else {
        const currentCfg: ByokConfig = {
          ...byokConfig,
          languageMode,
          transformName: transformPreset,
        };
        const result = await transcribeWithStandaloneByok({
          audioBlob: recorded.wavBlob,
          durationMs: recorded.durationMs,
          config: currentCfg,
          contextPack,
        });
        const updatedList = appendStandaloneHistory(result.entry);
        setStandaloneHistory(updatedList);
        setLatestOutcome({
          id: result.entry.id,
          rawText: result.entry.raw_text,
          cleanedText: result.entry.cleaned_text,
          language: result.entry.language,
          engine: `byok:${result.entry.provider}`,
          transformUsed: result.entry.transform_used,
          fixesCount: result.entry.fixes_count,
          dictFixesCount: result.entry.dict_fixes_count,
          latencyMs: result.entry.latency_ms,
          mode: 'standalone',
        });
        showToast(`Transcribed directly in browser via ${result.entry.provider.toUpperCase()}.`);
      }
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : 'Unable to transcribe recorded audio clip.',
      );
    } finally {
      setOrbStage('idle');
      setOrbLevels(IDLE_LEVELS);
      setElapsedMs(0);
    }
  };

  const handleQuickPushSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const raw = quickText.trim();
    if (!raw || submittingQuickText) return;

    setSubmittingQuickText(true);
    setErrorBanner(null);

    try {
      if (companionMode === 'paired') {
        const res = await api.pushMobileTranscript(
          {
            raw_text: raw,
            source_device: 'mobile',
            app_name: 'XoProse Mobile PWA',
            category: 'Other',
            transform_name: transformPreset || null,
            language: languageMode === 'multilingual' ? '' : languageMode,
            desktop_action: desktopAction,
            pairing_token: pairingToken || null,
          },
          effectiveBaseOverride,
        );
        setLatestOutcome({
          id: res.entry?.id ?? null,
          rawText: res.raw_text,
          cleanedText: res.cleaned_text,
          language: res.language,
          engine: res.engine,
          transformUsed: res.transform_used,
          fixesCount: res.fixes_count,
          dictFixesCount: res.dict_fixes_count,
          latencyMs: 12,
          desktopMethod: res.desktop_delivery.method_used,
          desktopRequested: res.desktop_delivery.requested,
          mode: 'paired',
        });
        if (res.entry) {
          setSyncedHistory((prev) =>
            [res.entry!, ...prev.filter((item) => item.id !== res.entry!.id)].slice(0, 12),
          );
        }
        setQuickText('');
        void loadPairedData();
        showToast(
          desktopAction === 'paste'
            ? 'Cleaned & live-pasted into Desktop PC.'
            : desktopAction === 'clipboard'
              ? 'Cleaned & copied onto Desktop PC clipboard.'
              : 'Saved mobile transcript to history.',
        );
      } else {
        const cleaned = cleanTranscriptClientSide(raw, { languageMode, contextPack });
        const finalStr = cleaned.cleanedText || raw;
        const entry: StandaloneHistoryEntry = {
          id: `byok-local-${Date.now()}`,
          raw_text: raw,
          cleaned_text: finalStr,
          provider: byokConfig.provider,
          language: languageMode === 'ur' ? 'ur' : 'en-GB',
          transform_used: transformPreset,
          fixes_count: cleaned.fixesCount,
          dict_fixes_count: cleaned.dictFixesCount,
          word_count: finalStr.split(/\s+/).filter(Boolean).length,
          duration_ms: 0,
          latency_ms: 4,
          created_at: new Date().toISOString(),
        };
        setStandaloneHistory(appendStandaloneHistory(entry));
        setLatestOutcome({
          id: entry.id,
          rawText: entry.raw_text,
          cleanedText: entry.cleaned_text,
          language: entry.language,
          engine: 'browser-cleanup',
          transformUsed: entry.transform_used,
          fixesCount: entry.fixes_count,
          dictFixesCount: entry.dict_fixes_count,
          latencyMs: 4,
          mode: 'standalone',
        });
        setQuickText('');
        showToast('Cleaned locally in browser.');
      }
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : 'Unable to send mobile transcript.');
    } finally {
      setSubmittingQuickText(false);
    }
  };

  const handleRepasteOnDesktop = async (entryId: number, mode: 'paste' | 'clipboard') => {
    try {
      const res = await api.repasteHistoryEntry(entryId, { mode });
      showToast(
        mode === 'paste'
          ? `Sent to PC (${res.method_used === 'auto_paste' ? 'Live Cursor Paste' : 'PC Clipboard'}).`
          : 'Copied onto Desktop PC clipboard.',
      );
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : 'Desktop handoff failed.');
    }
  };

  const handleRetransformMobileEntry = async (entryId: number, transformName: string) => {
    try {
      await api.retransformHistoryEntry(entryId, { transform_name: transformName, persist: true });
      void loadPairedData();
      showToast(`Applied ${transformName} transform.`);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : 'Could not apply transform.');
    }
  };

  // Standalone BYOK handlers
  const handleSelectByokProvider = (provider: ByokProvider) => {
    const nextCfg = saveByokConfig({ ...byokConfig, provider });
    setByokConfig(nextCfg);
    setDraftApiKey(provider === 'groq' ? nextCfg.groqApiKey : nextCfg.geminiApiKey);
    setKeyVerifyResult(null);
  };

  const handleSaveByokKey = () => {
    const updated: ByokConfig =
      byokConfig.provider === 'groq'
        ? { ...byokConfig, groqApiKey: draftApiKey.trim() }
        : { ...byokConfig, geminiApiKey: draftApiKey.trim() };
    const saved = saveByokConfig(updated);
    setByokConfig(saved);
    showToast(
      `${saved.provider === 'groq' ? 'Groq' : 'Gemini'} API key saved strictly in browser localStorage.`,
    );
  };

  const handleClearByokKey = () => {
    setDraftApiKey('');
    const updated: ByokConfig =
      byokConfig.provider === 'groq'
        ? { ...byokConfig, groqApiKey: '' }
        : { ...byokConfig, geminiApiKey: '' };
    setByokConfig(saveByokConfig(updated));
    setKeyVerifyResult(null);
    showToast('Removed API key from browser localStorage.');
  };

  const handleVerifyByokKey = async () => {
    const keyToTest = draftApiKey.trim();
    if (keyToTest) {
      handleSaveByokKey();
    }
    setVerifyingKey(true);
    try {
      const res = await verifyByokApiKey(byokConfig.provider, keyToTest);
      setKeyVerifyResult(res);
    } finally {
      setVerifyingKey(false);
    }
  };

  const handleToggleByokLlm = (enabled: boolean) => {
    const saved = saveByokConfig({ ...byokConfig, useLlmCleanup: enabled });
    setByokConfig(saved);
  };

  const handleContextPackFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    try {
      const rawText = await file.text();
      const parsed = JSON.parse(rawText) as unknown;
      const savedPack = saveBrowserContextPack(parsed);
      setContextPack(savedPack);
      showToast(
        `Loaded "${savedPack.name}" (${savedPack.dictionary.length} terms, ${savedPack.snippets.length} snippets) in browser.`,
      );
    } catch {
      setErrorBanner('Invalid Context Pack JSON file.');
    }
  };

  const handleTriggerInstallPwa = async () => {
    if (installPromptEvent) {
      try {
        await installPromptEvent.prompt();
        const choice = await installPromptEvent.userChoice;
        if (choice.outcome === 'accepted') {
          setInstallPromptEvent(null);
        }
        return;
      } catch {
        // Fall through to manual install sheet
      }
    }
    setShowInstallSheet((prev) => !prev);
  };

  const activeSavedByokKey =
    byokConfig.provider === 'groq' ? byokConfig.groqApiKey : byokConfig.geminiApiKey;

  const isPairedOnline = connectionState === 'connected' || Boolean(pairingInfo);
  const deviceSplit = insights?.device_split ?? {
    desktop_words: 0,
    mobile_words: 0,
    other_words: 0,
    desktop_count: 0,
    mobile_count: 0,
    other_count: 0,
    desktop_percent: 0,
    mobile_percent: 0,
  };

  const standaloneTotalWords = useMemo(
    () => standaloneHistory.reduce((acc, item) => acc + (item.word_count || 0), 0),
    [standaloneHistory],
  );

  const shareableStandaloneUrl = useMemo(() => {
    if (typeof window === 'undefined') return '/mobile?mode=standalone';
    return `${window.location.origin}/mobile?mode=standalone`;
  }, []);

  return (
    <div data-testid="mobile-companion-page" className="mx-auto max-w-6xl space-y-7 pb-12">
      {/* Top Editorial Header + Paired / Standalone Mode Switcher */}
      <section className="flex flex-col gap-5 border-b border-[var(--xo-border)] pb-6 lg:flex-row lg:items-end lg:justify-between">
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-teal-700/25 bg-[var(--xo-accent-soft)] px-3 py-1 text-xs font-semibold text-teal-800 dark:border-teal-400/30 dark:text-teal-300">
              <Smartphone className="h-3.5 w-3.5" />
              <span>Installable Mobile PWA</span>
            </span>

            <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-1 text-xs text-[var(--xo-ink-muted)]">
              <Globe className="h-3.5 w-3.5 text-teal-700 dark:text-teal-400" />
              <span>English &amp; Multilingual</span>
            </span>

            {initialQuery.pairToken && (
              <span
                data-testid="qr-paired-badge"
                className="inline-flex items-center gap-1.5 rounded-full border border-emerald-600/30 bg-emerald-500/10 px-2.5 py-1 text-xs font-medium text-emerald-800 dark:text-emerald-300"
              >
                <CheckCircle2 className="h-3.5 w-3.5" />
                <span>
                  {pairingVerify?.valid === false ? 'Token Rotated · Re-synced' : 'Paired via Link'}
                </span>
              </span>
            )}
          </div>

          <div className="flex items-center gap-3.5">
            <XoProseLogo3D
              size="md"
              status={
                orbStage === 'recording'
                  ? 'recording'
                  : orbStage === 'processing'
                    ? 'processing'
                    : 'idle'
              }
              audioLevels={orbLevels}
            />
            <div>
              <h1 className="font-serif text-[28px] leading-[1.15] font-medium tracking-[-0.02em] text-[var(--xo-ink)] sm:text-[32px]">
                Phone Companion
              </h1>
            </div>
          </div>
          <p className="max-w-2xl text-sm leading-relaxed text-[var(--xo-ink-muted)]">
            Dictate on your phone over local Wi-Fi to live-paste straight into your PC, or switch to{' '}
            <strong className="font-medium text-[var(--xo-ink)]">Standalone BYOK</strong> to use and
            share XoProse anywhere on 4G/5G with keys stored strictly in your browser.
          </p>
        </div>

        {/* Mode Segmented Control + PWA / Wake Lock Action Pills */}
        <div className="flex flex-col items-stretch gap-2.5 sm:items-end">
          <div
            data-testid="mobile-mode-switcher"
            role="tablist"
            aria-label="Mobile Companion operating mode"
            className="inline-grid grid-cols-2 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] p-1"
          >
            <button
              type="button"
              role="tab"
              aria-selected={companionMode === 'paired'}
              data-testid="mode-paired-btn"
              onClick={() => handleSelectMode('paired')}
              className={`inline-flex items-center justify-center gap-2 rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
                companionMode === 'paired'
                  ? 'bg-[var(--xo-surface)] text-teal-800 shadow-xs dark:text-teal-300'
                  : 'text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]'
              }`}
            >
              {isPairedOnline ? (
                <Wifi className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
              ) : (
                <WifiOff className="h-3.5 w-3.5 text-amber-600 dark:text-amber-400" />
              )}
              <span>Paired Desktop (LAN)</span>
            </button>

            <button
              type="button"
              role="tab"
              aria-selected={companionMode === 'standalone'}
              data-testid="mode-standalone-btn"
              onClick={() => handleSelectMode('standalone')}
              className={`inline-flex items-center justify-center gap-2 rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
                companionMode === 'standalone'
                  ? 'bg-[var(--xo-surface)] text-teal-800 shadow-xs dark:text-teal-300'
                  : 'text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]'
              }`}
            >
              <CloudLightning className="h-3.5 w-3.5 text-teal-700 dark:text-teal-400" />
              <span>Standalone BYOK</span>
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {/* Screen Wake Lock Toggle */}
            <button
              type="button"
              data-testid="wake-lock-toggle"
              onClick={() => wakeLock.setKeepAwakeEnabled(!wakeLock.keepAwakeEnabled)}
              title={
                wakeLock.supported
                  ? 'Keep phone screen awake while dictating (navigator.wakeLock)'
                  : 'Screen Wake Lock preference saved (API inactive in this browser)'
              }
              className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium transition ${
                wakeLock.keepAwakeEnabled
                  ? 'border-teal-700/30 bg-[var(--xo-accent-soft)] text-teal-800 dark:border-teal-400/30 dark:text-teal-300'
                  : 'border-[var(--xo-border)] bg-[var(--xo-surface)] text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]'
              }`}
            >
              <SunMedium className="h-3.5 w-3.5" />
              <span>
                {wakeLock.keepAwakeEnabled
                  ? wakeLock.active
                    ? 'Screen Awake • Active'
                    : 'Keep Screen Awake'
                  : 'Screen Auto-Lock'}
              </span>
            </button>

            {/* Install Mobile PWA Button */}
            <button
              type="button"
              data-testid="pwa-install-btn"
              onClick={() => void handleTriggerInstallPwa()}
              className="inline-flex items-center gap-1.5 rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-1.5 text-xs font-medium text-[var(--xo-ink)] transition hover:bg-[var(--xo-surface-subtle)]"
            >
              <Download className="h-3.5 w-3.5 text-teal-700 dark:text-teal-400" />
              <span>
                {isInstalledPwa
                  ? 'PWA Installed'
                  : installPromptEvent
                    ? 'Install XoProse App'
                    : swReady
                      ? 'Install PWA · Ready'
                      : 'Add to Home Screen'}
              </span>
            </button>
          </div>
        </div>
      </section>

      {/* Optional Add-to-Home-Screen Helper Banner */}
      {showInstallSheet && (
        <div
          data-testid="pwa-install-sheet"
          className="rounded-2xl border border-teal-700/25 bg-[var(--xo-accent-soft)] p-4 text-xs text-[var(--xo-ink)]"
        >
          <div className="flex items-start justify-between gap-3">
            <div className="space-y-1">
              <p className="font-semibold text-teal-900 dark:text-teal-200">
                Install XoProse on Your Phone Home Screen
              </p>
              <p className="text-[var(--xo-ink-muted)]">
                <strong>iOS (Safari):</strong> Tap the <strong>Share</strong> icon in the bottom bar
                and choose <strong>Add to Home Screen</strong>.{' '}
                <strong>Android (Chrome/Edge):</strong> Tap the browser menu (<strong>⋮</strong>)
                and choose <strong>Install app</strong>. Launches full-screen into this Record Orb
                with offline shell caching.
              </p>
            </div>
            <button
              type="button"
              onClick={() => setShowInstallSheet(false)}
              aria-label="Close install instructions"
              className="rounded-lg p-1 text-[var(--xo-ink-muted)] hover:bg-black/5 hover:text-[var(--xo-ink)]"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>
      )}

      {/* Toast & Error Notifications */}
      {toastMessage && (
        <div
          role="status"
          data-testid="mobile-toast"
          className="flex items-center gap-2 rounded-2xl border border-emerald-600/30 bg-emerald-500/10 px-4 py-3 text-xs font-medium text-emerald-900 dark:text-emerald-200"
        >
          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600 dark:text-emerald-400" />
          <span>{toastMessage}</span>
        </div>
      )}

      {errorBanner && (
        <div
          role="alert"
          data-testid="mobile-error-banner"
          className="flex items-start justify-between gap-3 rounded-2xl border border-rose-600/30 bg-rose-500/10 px-4 py-3 text-xs text-rose-800 dark:text-rose-200"
        >
          <div className="flex items-start gap-2">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{errorBanner}</span>
          </div>
          <button
            type="button"
            onClick={() => setErrorBanner(null)}
            aria-label="Dismiss error"
            className="rounded p-0.5 opacity-75 hover:opacity-100"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Main Responsive Two-Column Layout */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* LEFT COLUMN (7 cols): Thumb-Friendly Record Orb + Latest Transcript + Quick Handoff */}
        <div className="space-y-6 lg:col-span-7">
          {/* Thumb-Friendly Mobile Record Orb Card */}
          <div
            data-testid="record-orb-card"
            className="overflow-hidden rounded-3xl border border-[var(--xo-border)] bg-[var(--xo-surface)] shadow-xs"
          >
            {/* Controls Header: Language + Transform */}
            <div className="space-y-3 border-b border-[var(--xo-border)] bg-[var(--xo-surface-subtle)]/65 p-4 sm:p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-xs font-semibold tracking-wide text-[var(--xo-ink-muted)] uppercase">
                  {companionMode === 'paired'
                    ? 'Phone-as-Remote-Mic'
                    : `Standalone BYOK · ${byokConfig.provider === 'groq' ? 'Groq' : 'Gemini'}`}
                </span>

                <span className="inline-flex items-center gap-1.5 text-xs text-[var(--xo-ink-muted)]">
                  {companionMode === 'paired' ? (
                    <>
                      <Lock className="h-3.5 w-3.5 text-teal-700 dark:text-teal-400" />
                      <span>
                        {daemon.local_only_mode
                          ? '100% Local Whisper'
                          : `Desktop ${daemon.engine.toUpperCase()}`}
                      </span>
                    </>
                  ) : (
                    <>
                      <ShieldCheck className="h-3.5 w-3.5 text-teal-700 dark:text-teal-400" />
                      <span>Browser localStorage Only</span>
                    </>
                  )}
                </span>
              </div>

              {/* Language Selector Pills */}
              <div
                data-testid="mobile-lang-selector"
                className="flex flex-wrap items-center gap-1.5"
              >
                {LANGUAGE_CHOICES.map((choice) => {
                  const selected = languageMode === choice.id;
                  return (
                    <button
                      key={choice.id}
                      type="button"
                      data-testid={`lang-pill-${choice.id}`}
                      onClick={() => handleLanguageChange(choice.id)}
                      className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium transition ${
                        selected
                          ? 'border-teal-700 bg-teal-700 text-white dark:border-teal-400 dark:bg-teal-400 dark:text-stone-950'
                          : 'border-[var(--xo-border)] bg-[var(--xo-surface)] text-[var(--xo-ink)] hover:bg-[var(--xo-surface-subtle)]'
                      }`}
                    >
                      <span>{choice.label}</span>
                      <span
                        className={`rounded-full px-1.5 py-0.2 text-[10px] ${
                          selected
                            ? 'bg-white/20 text-current dark:bg-stone-950/15'
                            : 'bg-[var(--xo-surface-subtle)] text-[var(--xo-ink-muted)]'
                        }`}
                      >
                        {choice.badge}
                      </span>
                    </button>
                  );
                })}
              </div>

              {/* Transform Selector Pills */}
              <div
                data-testid="mobile-transform-selector"
                className="flex flex-wrap items-center gap-1.5"
              >
                <Wand2 className="mr-1 h-3.5 w-3.5 text-[var(--xo-ink-muted)]" />
                {TRANSFORM_CHOICES.map((tr) => {
                  const selected = transformPreset === tr.id;
                  return (
                    <button
                      key={tr.label}
                      type="button"
                      onClick={() => handleTransformChange(tr.id)}
                      className={`rounded-full border px-3 py-1 text-xs font-medium transition ${
                        selected
                          ? 'border-teal-700/40 bg-[var(--xo-accent-soft)] text-teal-800 dark:border-teal-400/40 dark:text-teal-300'
                          : 'border-[var(--xo-border)] bg-[var(--xo-surface)] text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]'
                      }`}
                    >
                      {tr.label}
                    </button>
                  );
                })}
              </div>

              {/* Paired Mode Desktop Handoff Target Selector */}
              {companionMode === 'paired' && (
                <div
                  data-testid="desktop-action-selector"
                  className="grid grid-cols-1 gap-2 pt-1 sm:grid-cols-3"
                >
                  {DESKTOP_ACTION_CHOICES.map((opt) => {
                    const active = desktopAction === opt.id;
                    return (
                      <button
                        key={opt.id}
                        type="button"
                        data-testid={`desktop-action-${opt.id}`}
                        onClick={() => handleDesktopActionChange(opt.id)}
                        className={`flex flex-col items-start rounded-xl border px-3 py-2 text-left transition ${
                          active
                            ? 'border-teal-700/45 bg-[var(--xo-accent-soft)] text-teal-900 dark:border-teal-400/45 dark:text-teal-200'
                            : 'border-[var(--xo-border)] bg-[var(--xo-surface)] text-[var(--xo-ink)] hover:bg-[var(--xo-surface-subtle)]'
                        }`}
                      >
                        <span className="inline-flex items-center gap-1.5 text-xs font-semibold">
                          {opt.id === 'paste' ? (
                            <ClipboardPaste className="h-3.5 w-3.5" />
                          ) : opt.id === 'clipboard' ? (
                            <Clipboard className="h-3.5 w-3.5" />
                          ) : (
                            <Smartphone className="h-3.5 w-3.5" />
                          )}
                          <span>{opt.label}</span>
                        </span>
                        <span className="mt-0.5 text-[11px] leading-snug text-[var(--xo-ink-muted)]">
                          {opt.hint}
                        </span>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>

            {/*Sleek Dark Record Orb Stage (matching XoProse Floating Pill aesthetic) */}
            <div className="flex flex-col items-center justify-center bg-[#111417] px-6 py-10 text-white">
              {orbStage === 'idle' ? (
                <div className="flex flex-col items-center text-center">
                  <button
                    type="button"
                    data-testid="record-orb-btn"
                    onClick={() => void handleStartRecording()}
                    aria-label="Start mobile voice dictation"
                    className="group relative flex h-24 w-24 items-center justify-center rounded-full border border-teal-400/35 bg-gradient-to-b from-teal-500 to-teal-700 text-white shadow-[0_0_40px_rgba(20,184,166,0.32)] transition duration-200 hover:scale-105 active:scale-95 focus:outline-none focus-visible:ring-4 focus-visible:ring-teal-400/50"
                  >
                    <span
                      aria-hidden="true"
                      className="pointer-events-none absolute -inset-2.5 rounded-full border border-teal-400/20 transition group-hover:scale-105"
                    />
                    <Mic className="h-10 w-10" />
                  </button>

                  {/* Subtle 9-bar idle signature */}
                  <div className="mt-5 flex h-5 items-center gap-1.5" aria-hidden="true">
                    {IDLE_LEVELS.map((lvl, idx) => (
                      <span
                        key={idx}
                        className="w-1 rounded-full bg-teal-400/45"
                        style={{ height: `${Math.max(4, Math.round(lvl * 18))}px` }}
                      />
                    ))}
                  </div>

                  <p className="mt-3 text-sm font-medium text-stone-100">
                    Tap Orb to Speak ({languageMode === 'multilingual' ? 'Multilingual' : languageMode})
                  </p>
                  <p className="mt-1 max-w-sm text-xs text-stone-400">
                    {companionMode === 'paired'
                      ? desktopAction === 'paste'
                        ? 'Your cleaned words will auto-paste straight into your active PC window.'
                        : desktopAction === 'clipboard'
                          ? 'Your cleaned words will copy directly onto your PC clipboard.'
                          : 'Saves to synced XoProse history with 1-tap phone copy.'
                      : activeSavedByokKey
                        ? `Direct browser dictation via ${byokConfig.provider.toUpperCase()}, zero server middlemen.`
                        : `Paste a free ${byokConfig.provider === 'groq' ? 'Groq' : 'Gemini'} key in the card on the right to start.`}
                  </p>
                </div>
              ) : orbStage === 'recording' ? (
                <div className="flex w-full max-w-sm flex-col items-center">
                  <div className="mb-3 inline-flex items-center gap-2 rounded-full border border-teal-400/25 bg-teal-500/10 px-3 py-1 text-xs font-medium text-teal-300">
                    <span className="h-2 w-2 animate-pulse rounded-full bg-rose-400" />
                    <span>Listening · {formatDurationClock(elapsedMs)}</span>
                  </div>

                  {/* Active Floating-Pill-inspired Mobile Capsule */}
                  <div className="flex w-full items-center justify-between gap-4 rounded-full border border-white/15 bg-[#191d22] px-4 py-3.5 shadow-xl">
                    <button
                      type="button"
                      data-testid="record-cancel-btn"
                      onClick={() => void handleCancelRecording()}
                      aria-label="Cancel recording"
                      className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-white/10 text-stone-200 transition hover:bg-white/20 active:scale-95"
                    >
                      <X className="h-5 w-5" />
                    </button>

                    <div
                      className="flex h-10 flex-1 items-center justify-center gap-1.5"
                      aria-label="Live microphone waveform"
                    >
                      {orbLevels.slice(0, 9).map((lvl, idx) => (
                        <span
                          key={idx}
                          className="w-1.5 rounded-full bg-white transition-all duration-75"
                          style={{ height: `${Math.max(6, Math.round(lvl * 36))}px` }}
                        />
                      ))}
                    </div>

                    <button
                      type="button"
                      data-testid="record-stop-btn"
                      onClick={() => void handleFinishRecording()}
                      aria-label="Finish recording and transcribe"
                      className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-white text-stone-950 shadow-md transition hover:bg-teal-100 active:scale-95"
                    >
                      <Check className="h-6 w-6 stroke-[2.5]" />
                    </button>
                  </div>

                  <p className="mt-3 text-xs text-stone-400">
                    Tap <strong className="text-white">✓</strong> to finish &amp; clean, or{' '}
                    <strong className="text-stone-300">×</strong> to discard.
                  </p>
                </div>
              ) : (
                <div className="flex flex-col items-center py-3">
                  <div className="flex items-center gap-1.5 rounded-full border border-teal-500/30 bg-[#182427] px-6 py-4">
                    {IDLE_LEVELS.map((lvl, idx) => (
                      <span
                        key={idx}
                        className="xo-bar-shimmer w-1.5 rounded-full bg-teal-300"
                        style={{
                          height: `${Math.max(6, Math.round(lvl * 30))}px`,
                          animationDelay: `${idx * 85}ms`,
                        }}
                      />
                    ))}
                  </div>
                  <p className="mt-3 text-sm font-medium text-teal-200">
                    Transcribing &amp; cleaning your voice…
                  </p>
                </div>
              )}
            </div>

            {/* Quick Voice / Keyboard Handoff Input */}
            <form
              onSubmit={(e) => void handleQuickPushSubmit(e)}
              data-testid="quick-push-form"
              className="border-t border-[var(--xo-border)] bg-[var(--xo-surface)] p-4"
            >
              <label
                htmlFor="mobile-quick-push-input"
                className="mb-1.5 block text-xs font-medium text-[var(--xo-ink-muted)]"
              >
                Quick Handoff (type or use phone keyboard mic to clean &amp; push):
              </label>
              <div className="flex items-center gap-2">
                <input
                  id="mobile-quick-push-input"
                  data-testid="quick-push-input"
                  type="text"
                  dir="auto"
                  value={quickText}
                  onChange={(e) => setQuickText(e.target.value)}
                  placeholder="e.g. um let's organize the colour palette · یا اردو میں لکھیں"
                  className="min-w-0 flex-1 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-3.5 py-2.5 text-sm text-[var(--xo-ink)] placeholder:text-[var(--xo-ink-muted)]/70 focus:border-teal-600 focus:outline-none"
                />
                <button
                  type="submit"
                  data-testid="quick-push-submit"
                  disabled={!quickText.trim() || submittingQuickText}
                  className="inline-flex shrink-0 items-center gap-1.5 rounded-xl border border-transparent bg-teal-700 px-4 py-2.5 text-xs font-semibold text-white transition hover:bg-teal-800 disabled:cursor-not-allowed disabled:border-[var(--xo-border)] disabled:bg-[var(--xo-surface-subtle)] disabled:text-[var(--xo-ink-muted)] dark:bg-teal-400 dark:text-stone-950 dark:hover:bg-teal-300"
                >
                  <Send className="h-3.5 w-3.5" />
                  <span>{companionMode === 'paired' ? 'Send to PC' : 'Clean'}</span>
                </button>
              </div>
            </form>
          </div>

          {/* Latest Transcript Result Card */}
          {latestOutcome && (
            <div
              data-testid="latest-mobile-result"
              className="rounded-3xl border border-teal-700/30 bg-[var(--xo-surface)] p-5 shadow-xs dark:border-teal-400/30"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="inline-flex items-center gap-1 rounded-full bg-[var(--xo-accent-soft)] px-2.5 py-0.5 text-xs font-semibold text-teal-800 dark:text-teal-300">
                    <Sparkles className="h-3 w-3" />
                    <span>Latest Transcript</span>
                  </span>
                  <span className="rounded-full border border-[var(--xo-border)] px-2 py-0.5 text-[11px] text-[var(--xo-ink-muted)]">
                    {latestOutcome.language}
                  </span>
                  <span className="rounded-full border border-[var(--xo-border)] px-2 py-0.5 text-[11px] text-[var(--xo-ink-muted)]">
                    {latestOutcome.engine}
                  </span>
                  {(latestOutcome.fixesCount > 0 || latestOutcome.dictFixesCount > 0) && (
                    <span className="rounded-full border border-emerald-600/25 bg-emerald-500/10 px-2 py-0.5 text-[11px] font-medium text-emerald-800 dark:text-emerald-300">
                      {latestOutcome.fixesCount + latestOutcome.dictFixesCount} fixes
                    </span>
                  )}
                  {latestOutcome.desktopRequested && latestOutcome.desktopRequested !== 'none' && (
                    <span
                      data-testid="latest-desktop-delivery-badge"
                      className="rounded-full border border-teal-700/25 bg-teal-600/10 px-2 py-0.5 text-[11px] font-medium text-teal-800 dark:text-teal-300"
                    >
                      PC: {latestOutcome.desktopMethod || latestOutcome.desktopRequested}
                    </span>
                  )}
                </div>

                <span className="text-[11px] text-[var(--xo-ink-muted)]">
                  {latestOutcome.latencyMs} ms
                </span>
              </div>

              <p
                dir="auto"
                data-testid="latest-cleaned-text"
                className="mt-3 whitespace-pre-wrap text-base leading-relaxed text-[var(--xo-ink)]"
              >
                {latestOutcome.cleanedText}
              </p>

              <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-[var(--xo-border)] pt-3">
                <button
                  type="button"
                  onClick={() => void handleCopyText(latestOutcome.cleanedText, 'latest')}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-3 py-1.5 text-xs font-medium text-[var(--xo-ink)] transition hover:bg-[var(--xo-accent-soft)]"
                >
                  {copiedId === 'latest' ? (
                    <Check className="h-3.5 w-3.5 text-emerald-600" />
                  ) : (
                    <Copy className="h-3.5 w-3.5" />
                  )}
                  <span>{copiedId === 'latest' ? 'Copied' : 'Copy on Phone'}</span>
                </button>

                {latestOutcome.mode === 'paired' && typeof latestOutcome.id === 'number' && (
                  <>
                    <button
                      type="button"
                      onClick={() => void handleRepasteOnDesktop(latestOutcome.id as number, 'paste')}
                      className="inline-flex items-center gap-1.5 rounded-xl bg-teal-700 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-teal-800 dark:bg-teal-500 dark:text-stone-950"
                    >
                      <ClipboardPaste className="h-3.5 w-3.5" />
                      <span>Live Paste to PC</span>
                    </button>

                    <button
                      type="button"
                      onClick={() =>
                        void handleRepasteOnDesktop(latestOutcome.id as number, 'clipboard')
                      }
                      className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-1.5 text-xs font-medium text-[var(--xo-ink)] transition hover:bg-[var(--xo-surface-subtle)]"
                    >
                      <Laptop className="h-3.5 w-3.5" />
                      <span>PC Clipboard</span>
                    </button>
                  </>
                )}

                <button
                  type="button"
                  onClick={() => void handleShareText(latestOutcome.cleanedText)}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-1.5 text-xs font-medium text-[var(--xo-ink)] transition hover:bg-[var(--xo-surface-subtle)]"
                >
                  <Share2 className="h-3.5 w-3.5" />
                  <span>Share</span>
                </button>
              </div>
            </div>
          )}

          {/* History Feed: Paired Synced History OR Standalone Browser History */}
          {companionMode === 'paired' ? (
            <div
              data-testid="mobile-history-feed"
              className="rounded-3xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-5 shadow-xs"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="font-serif text-lg font-semibold text-[var(--xo-ink)]">
                    Synced Companion Transcripts
                  </h2>
                  <p className="text-xs text-[var(--xo-ink-muted)]">
                    Real-time WebSocket sync across Phone &amp; Desktop SQLite
                  </p>
                </div>

                <div className="inline-flex rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] p-0.5 text-xs">
                  <button
                    type="button"
                    onClick={() => setHistoryFilter('mobile')}
                    className={`rounded-lg px-2.5 py-1 font-medium transition ${
                      historyFilter === 'mobile'
                        ? 'bg-[var(--xo-surface)] text-[var(--xo-ink)] shadow-2xs'
                        : 'text-[var(--xo-ink-muted)]'
                    }`}
                  >
                    Phone Only
                  </button>
                  <button
                    type="button"
                    onClick={() => setHistoryFilter('all')}
                    className={`rounded-lg px-2.5 py-1 font-medium transition ${
                      historyFilter === 'all'
                        ? 'bg-[var(--xo-surface)] text-[var(--xo-ink)] shadow-2xs'
                        : 'text-[var(--xo-ink-muted)]'
                    }`}
                  >
                    All Devices
                  </button>
                </div>
              </div>

              {syncedHistory.length === 0 ? (
                <div className="mt-4 rounded-2xl border border-dashed border-[var(--xo-border)] bg-[var(--xo-surface-subtle)]/50 px-4 py-7 text-center text-xs text-[var(--xo-ink-muted)]">
                  No {historyFilter === 'mobile' ? 'mobile ' : ''}transcripts yet. Tap the Record
                  Orb above or send a quick handoff phrase to test live PC sync.
                </div>
              ) : (
                <ul className="mt-4 space-y-3">
                  {syncedHistory.map((item) => {
                    const isMobileRow = ['mobile', 'phone', 'pwa'].includes(
                      (item.source_device || '').toLowerCase(),
                    );
                    return (
                      <li
                        key={item.id}
                        className="rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)]/40 p-3.5"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--xo-ink-muted)]">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="inline-flex items-center gap-1 rounded-full border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2 py-0.5 font-medium text-[var(--xo-ink)]">
                              {isMobileRow ? (
                                <Smartphone className="h-3 w-3 text-teal-700 dark:text-teal-400" />
                              ) : (
                                <Monitor className="h-3 w-3 text-[var(--xo-ink-muted)]" />
                              )}
                              <span>{isMobileRow ? 'Mobile' : 'Desktop'}</span>
                            </span>
                            <span>{item.language}</span>
                            {item.transform_used && (
                              <span className="rounded-full bg-[var(--xo-accent-soft)] px-2 py-0.5 font-medium text-teal-800 dark:text-teal-300">
                                {item.transform_used}
                              </span>
                            )}
                          </div>
                          <span>{formatRelativeTimestamp(item.created_at)}</span>
                        </div>

                        <p
                          dir="auto"
                          className="mt-2 whitespace-pre-wrap text-sm leading-relaxed text-[var(--xo-ink)]"
                        >
                          {item.cleaned_text}
                        </p>

                        <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => void handleCopyText(item.cleaned_text, `hist-${item.id}`)}
                            className="inline-flex items-center gap-1 rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-1 text-[11px] font-medium text-[var(--xo-ink)] hover:bg-[var(--xo-surface-subtle)]"
                          >
                            {copiedId === `hist-${item.id}` ? (
                              <Check className="h-3 w-3 text-emerald-600" />
                            ) : (
                              <Copy className="h-3 w-3" />
                            )}
                            <span>Copy</span>
                          </button>

                          <button
                            type="button"
                            onClick={() => void handleRepasteOnDesktop(item.id, 'paste')}
                            className="inline-flex items-center gap-1 rounded-lg border border-teal-700/30 bg-[var(--xo-accent-soft)] px-2.5 py-1 text-[11px] font-medium text-teal-800 hover:opacity-90 dark:border-teal-400/30 dark:text-teal-300"
                          >
                            <ClipboardPaste className="h-3 w-3" />
                            <span>Paste to PC</span>
                          </button>

                          <button
                            type="button"
                            onClick={() => void handleRetransformMobileEntry(item.id, 'Polish')}
                            className="inline-flex items-center gap-1 rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-1 text-[11px] font-medium text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]"
                          >
                            <Wand2 className="h-3 w-3" />
                            <span>Polish</span>
                          </button>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          ) : (
            <div
              data-testid="byok-history-feed"
              className="rounded-3xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-5 shadow-xs"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="font-serif text-lg font-semibold text-[var(--xo-ink)]">
                    Browser-Local Transcripts ({standaloneHistory.length})
                  </h2>
                  <p className="text-xs text-[var(--xo-ink-muted)]">
                    {standaloneTotalWords.toLocaleString()} words stored solely in this device&apos;s
                    localStorage
                  </p>
                </div>

                {standaloneHistory.length > 0 && (
                  <button
                    type="button"
                    onClick={() => {
                      clearStandaloneHistory();
                      setStandaloneHistory([]);
                      showToast('Cleared browser-local BYOK history.');
                    }}
                    className="inline-flex items-center gap-1 rounded-xl border border-[var(--xo-border)] px-2.5 py-1.5 text-xs text-[var(--xo-ink-muted)] hover:text-rose-600"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    <span>Clear</span>
                  </button>
                )}
              </div>

              {standaloneHistory.length === 0 ? (
                <div className="mt-4 rounded-2xl border border-dashed border-[var(--xo-border)] bg-[var(--xo-surface-subtle)]/50 px-4 py-7 text-center text-xs text-[var(--xo-ink-muted)]">
                  Dictations recorded in Standalone BYOK mode appear here and never leave your
                  browser except directly to your chosen provider.
                </div>
              ) : (
                <ul className="mt-4 space-y-3">
                  {standaloneHistory.map((item) => (
                    <li
                      key={item.id}
                      className="rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)]/40 p-3.5"
                    >
                      <div className="flex items-center justify-between text-[11px] text-[var(--xo-ink-muted)]">
                        <span className="font-medium uppercase">{item.provider} · {item.language}</span>
                        <span>{formatRelativeTimestamp(item.created_at)}</span>
                      </div>
                      <p
                        dir="auto"
                        className="mt-1.5 whitespace-pre-wrap text-sm leading-relaxed text-[var(--xo-ink)]"
                      >
                        {item.cleaned_text}
                      </p>
                      <div className="mt-2.5 flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => void handleCopyText(item.cleaned_text, item.id)}
                          className="inline-flex items-center gap-1 rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-1 text-[11px] font-medium text-[var(--xo-ink)]"
                        >
                          <Copy className="h-3 w-3" />
                          <span>Copy</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleShareText(item.cleaned_text)}
                          className="inline-flex items-center gap-1 rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-1 text-[11px] font-medium text-[var(--xo-ink)]"
                        >
                          <Share2 className="h-3 w-3" />
                          <span>Share</span>
                        </button>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>

        {/* RIGHT COLUMN (5 cols): QR Pairing + Usage Split OR Standalone BYOK Key Studio */}
        <div className="space-y-6 lg:col-span-5">
          {companionMode === 'paired' ? (
            <>
              {/* LAN QR Pairing Card */}
              <div
                data-testid="lan-qr-card"
                className="rounded-3xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-5 shadow-xs"
              >
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <div className="inline-flex items-center gap-1.5 text-xs font-semibold text-teal-800 dark:text-teal-300">
                      <QrCode className="h-4 w-4" />
                      <span>Direct LAN Wi-Fi Pairing</span>
                    </div>
                    <h2 className="mt-1 font-serif text-xl font-semibold text-[var(--xo-ink)]">
                      Scan on Phone to Pair
                    </h2>
                    <p className="mt-0.5 text-xs leading-relaxed text-[var(--xo-ink-muted)]">
                      Connects over your local Wi-Fi network with zero cloud transcript servers.
                    </p>
                  </div>

                  <button
                    type="button"
                    data-testid="refresh-pairing-btn"
                    onClick={() => void handleRotatePairingToken()}
                    disabled={loadingPairing}
                    title="Rotate pairing token and regenerate QR code"
                    className="inline-flex items-center gap-1 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-2.5 py-1.5 text-xs font-medium text-[var(--xo-ink)] transition hover:bg-[var(--xo-accent-soft)]"
                  >
                    <RefreshCw className={`h-3.5 w-3.5 ${loadingPairing ? 'animate-spin' : ''}`} />
                    <span>Rotate</span>
                  </button>
                </div>

                {pairingInfo ? (
                  <div className="mt-4 space-y-4">
                    <div className="flex flex-col items-center rounded-2xl border border-[var(--xo-border)] bg-white p-4 shadow-2xs">
                      <img
                        data-testid="pairing-qr-img"
                        src={pairingInfo.qr_data_url}
                        alt="XoProse LAN Wi-Fi Companion QR Code"
                        className="h-44 w-44 rounded-lg object-contain"
                      />
                      <span className="mt-2 font-mono text-[11px] text-stone-600">
                        {pairingInfo.lan_ip}:{pairingInfo.frontend_port} · {pairingInfo.connected_clients}{' '}
                        live WS {pairingInfo.connected_clients === 1 ? 'client' : 'clients'}
                      </span>
                    </div>

                    <div className="space-y-2">
                      <label className="block text-[11px] font-semibold tracking-wide text-[var(--xo-ink-muted)] uppercase">
                        Companion Pairing URL (?pair=…)
                      </label>
                      <div className="flex items-center gap-2">
                        <input
                          type="text"
                          readOnly
                          data-testid="companion-url-input"
                          value={pairingInfo.companion_url}
                          className="min-w-0 flex-1 truncate rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-3 py-2 font-mono text-xs text-[var(--xo-ink)]"
                        />
                        <button
                          type="button"
                          data-testid="copy-companion-link-btn"
                          onClick={() =>
                            void handleCopyText(
                              pairingInfo.companion_url,
                              'companion-url',
                              'Copied LAN companion URL.',
                            )
                          }
                          className="inline-flex shrink-0 items-center gap-1 rounded-xl bg-teal-700 px-3 py-2 text-xs font-semibold text-white transition hover:bg-teal-800 dark:bg-teal-500 dark:text-stone-950"
                        >
                          {copiedId === 'companion-url' ? (
                            <Check className="h-3.5 w-3.5" />
                          ) : (
                            <Link2 className="h-3.5 w-3.5" />
                          )}
                          <span>{copiedId === 'companion-url' ? 'Copied' : 'Copy'}</span>
                        </button>
                      </div>
                    </div>

                    <div className="grid grid-cols-2 gap-2 text-xs">
                      <div className="rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)]/60 px-3 py-2">
                        <span className="block text-[10px] uppercase text-[var(--xo-ink-muted)]">
                          API Host
                        </span>
                        <span className="font-mono text-[11px] text-[var(--xo-ink)]">
                          {pairingInfo.api_url}
                        </span>
                      </div>
                      <div className="rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)]/60 px-3 py-2">
                        <span className="block text-[10px] uppercase text-[var(--xo-ink-muted)]">
                          Session Token
                        </span>
                        <span className="font-mono text-[11px] text-[var(--xo-ink)]">
                          {maskApiKey(pairingInfo.token)}
                        </span>
                      </div>
                    </div>
                  </div>
                ) : (
                  <div className="mt-4 rounded-2xl border border-dashed border-[var(--xo-border)] bg-[var(--xo-surface-subtle)]/60 p-4 text-xs text-[var(--xo-ink-muted)]">
                    <p className="font-medium text-[var(--xo-ink)]">
                      Desktop Daemon Not Detected on This Network
                    </p>
                    <p className="mt-1 leading-relaxed">
                      Start the XoProse backend on your Windows PC for LAN Remote Mic, or switch to{' '}
                      <button
                        type="button"
                        onClick={() => handleSelectMode('standalone')}
                        className="font-semibold text-teal-700 underline dark:text-teal-400"
                      >
                        Standalone BYOK Mode
                      </button>{' '}
                      to dictate anywhere on 4G/5G.
                    </p>
                  </div>
                )}

                {/* Optional Manual LAN Host Override */}
                <div className="mt-4 border-t border-[var(--xo-border)] pt-3">
                  <button
                    type="button"
                    onClick={() => setShowManualHostConfig((v) => !v)}
                    className="text-xs font-medium text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]"
                  >
                    {showManualHostConfig
                      ? 'Hide manual LAN host override'
                      : 'Connect to a custom LAN Desktop URL…'}
                  </button>

                  {showManualHostConfig && (
                    <div className="mt-2.5 flex items-center gap-2">
                      <input
                        type="url"
                        value={customApiBase}
                        onChange={(e) => {
                          setCustomApiBase(e.target.value);
                          writeStoredString(PAIRED_API_URL_KEY, e.target.value.trim());
                        }}
                        placeholder="http://192.168.1.42:8765"
                        className="min-w-0 flex-1 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-3 py-1.5 font-mono text-xs text-[var(--xo-ink)]"
                      />
                      <button
                        type="button"
                        onClick={() => void loadPairedData()}
                        className="rounded-xl border border-[var(--xo-border)] px-3 py-1.5 text-xs font-medium text-[var(--xo-ink)] hover:bg-[var(--xo-surface-subtle)]"
                      >
                        Connect
                      </button>
                    </div>
                  )}
                </div>
              </div>

              {/* Desktop vs. Mobile Usage Split Card */}
              <div
                data-testid="device-split-card"
                className="rounded-3xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-5 shadow-xs"
              >
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <h3 className="font-serif text-lg font-semibold text-[var(--xo-ink)]">
                      Desktop vs. Mobile Split
                    </h3>
                    <p className="text-xs text-[var(--xo-ink-muted)]">
                      100% locally computed cross-device word count
                    </p>
                  </div>

                  <span className="inline-flex items-center gap-1 rounded-full bg-[var(--xo-accent-soft)] px-2.5 py-1 text-[11px] font-semibold text-teal-800 dark:text-teal-300">
                    <InfinityIcon className="h-3.5 w-3.5" />
                    <span>Unlimited</span>
                  </span>
                </div>

                {/* Split Bar */}
                <div className="mt-4 h-3 w-full overflow-hidden rounded-full bg-[var(--xo-surface-subtle)]">
                  <div className="flex h-full w-full">
                    <div
                      className="h-full bg-teal-700 transition-all duration-300 dark:bg-teal-500"
                      style={{
                        width: `${
                          deviceSplit.desktop_words + deviceSplit.mobile_words > 0
                            ? deviceSplit.desktop_percent
                            : 50
                        }%`,
                      }}
                    />
                    <div
                      className="h-full bg-amber-500/85 transition-all duration-300 dark:bg-amber-400"
                      style={{
                        width: `${
                          deviceSplit.desktop_words + deviceSplit.mobile_words > 0
                            ? deviceSplit.mobile_percent
                            : 50
                        }%`,
                      }}
                    />
                  </div>
                </div>

                <div className="mt-3.5 grid grid-cols-2 gap-3">
                  <div className="rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)]/55 p-3">
                    <div className="flex items-center gap-1.5 text-xs font-medium text-[var(--xo-ink-muted)]">
                      <span className="h-2 w-2 rounded-full bg-teal-700 dark:bg-teal-400" />
                      <Monitor className="h-3.5 w-3.5" />
                      <span>Desktop</span>
                    </div>
                    <p
                      data-testid="desktop-split-words"
                      className="mt-1 font-serif text-xl font-semibold text-[var(--xo-ink)]"
                    >
                      {deviceSplit.desktop_words.toLocaleString()}
                    </p>
                    <p className="text-[11px] text-[var(--xo-ink-muted)]">
                      {deviceSplit.desktop_count} dictations ({deviceSplit.desktop_percent}%)
                    </p>
                  </div>

                  <div className="rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)]/55 p-3">
                    <div className="flex items-center gap-1.5 text-xs font-medium text-[var(--xo-ink-muted)]">
                      <span className="h-2 w-2 rounded-full bg-amber-500 dark:bg-amber-400" />
                      <Smartphone className="h-3.5 w-3.5" />
                      <span>Mobile PWA</span>
                    </div>
                    <p
                      data-testid="mobile-split-words"
                      className="mt-1 font-serif text-xl font-semibold text-[var(--xo-ink)]"
                    >
                      {deviceSplit.mobile_words.toLocaleString()}
                    </p>
                    <p className="text-[11px] text-[var(--xo-ink-muted)]">
                      {deviceSplit.mobile_count} dictations ({deviceSplit.mobile_percent}%)
                    </p>
                  </div>
                </div>
              </div>
            </>
          ) : (
            <>
              {/* Standalone BYOK Key Studio */}
              <div
                data-testid="standalone-byok-panel"
                className="rounded-3xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-5 shadow-xs"
              >
                <div className="inline-flex items-center gap-1.5 text-xs font-semibold text-teal-800 dark:text-teal-300">
                  <KeyRound className="h-4 w-4" />
                  <span>Standalone Browser BYOK</span>
                </div>
                <h2 className="mt-1 font-serif text-xl font-semibold text-[var(--xo-ink)]">
                  Dictate Anywhere on 4G / 5G
                </h2>
                <p className="mt-1 text-xs leading-relaxed text-[var(--xo-ink-muted)]">
                  No desktop daemon required. Your API key stays strictly inside this browser&apos;s{' '}
                  <code className="rounded bg-[var(--xo-surface-subtle)] px-1 py-0.5 font-mono">
                    localStorage
                  </code>{' '}
                  and calls Groq or Gemini directly over HTTPS.
                </p>

                {/* Provider Cards */}
                <div className="mt-4 grid grid-cols-2 gap-2.5">
                  <button
                    type="button"
                    data-testid="byok-provider-groq"
                    onClick={() => handleSelectByokProvider('groq')}
                    className={`rounded-2xl border p-3 text-left transition ${
                      byokConfig.provider === 'groq'
                        ? 'border-teal-700/50 bg-[var(--xo-accent-soft)] text-teal-900 dark:border-teal-400/50 dark:text-teal-200'
                        : 'border-[var(--xo-border)] bg-[var(--xo-surface-subtle)]/50 text-[var(--xo-ink)]'
                    }`}
                  >
                    <span className="block text-xs font-semibold">Groq Cloud</span>
                    <span className="mt-0.5 block text-[11px] text-[var(--xo-ink-muted)]">
                      Whisper v3 Turbo + Llama 3.3
                    </span>
                  </button>

                  <button
                    type="button"
                    data-testid="byok-provider-gemini"
                    onClick={() => handleSelectByokProvider('gemini')}
                    className={`rounded-2xl border p-3 text-left transition ${
                      byokConfig.provider === 'gemini'
                        ? 'border-teal-700/50 bg-[var(--xo-accent-soft)] text-teal-900 dark:border-teal-400/50 dark:text-teal-200'
                        : 'border-[var(--xo-border)] bg-[var(--xo-surface-subtle)]/50 text-[var(--xo-ink)]'
                    }`}
                  >
                    <span className="block text-xs font-semibold">Google Gemini</span>
                    <span className="mt-0.5 block text-[11px] text-[var(--xo-ink-muted)]">
                      Gemini 2.5 Flash Multimodal
                    </span>
                  </button>
                </div>

                {/* API Key Input */}
                <div className="mt-4 space-y-2">
                  <div className="flex items-center justify-between text-xs">
                    <label
                      htmlFor="byok-key-input"
                      className="font-medium text-[var(--xo-ink)]"
                    >
                      {byokConfig.provider === 'groq' ? 'Groq API Key' : 'Gemini API Key'}
                    </label>
                    {activeSavedByokKey && (
                      <span
                        data-testid="byok-saved-mask"
                        className="font-mono text-[11px] text-emerald-700 dark:text-emerald-300"
                      >
                        Saved: {maskApiKey(activeSavedByokKey)}
                      </span>
                    )}
                  </div>

                  <div className="relative flex items-center">
                    <input
                      id="byok-key-input"
                      data-testid="byok-api-key-input"
                      type={showSecretKey ? 'text' : 'password'}
                      autoComplete="off"
                      spellCheck={false}
                      value={draftApiKey}
                      onChange={(e) => setDraftApiKey(e.target.value)}
                      placeholder={
                        byokConfig.provider === 'groq' ? 'gsk_...' : 'AIzaSy...'
                      }
                      className="w-full rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] py-2.5 pr-10 pl-3.5 font-mono text-xs text-[var(--xo-ink)] focus:border-teal-600 focus:outline-none"
                    />
                    <button
                      type="button"
                      onClick={() => setShowSecretKey((s) => !s)}
                      aria-label={showSecretKey ? 'Hide API key' : 'Show API key'}
                      className="absolute right-2.5 rounded p-1 text-[var(--xo-ink-muted)] hover:text-[var(--xo-ink)]"
                    >
                      {showSecretKey ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                    </button>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <button
                      type="button"
                      data-testid="byok-save-key-btn"
                      onClick={handleSaveByokKey}
                      disabled={!draftApiKey.trim()}
                      className="inline-flex items-center gap-1.5 rounded-xl border border-transparent bg-teal-700 px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-teal-800 disabled:cursor-not-allowed disabled:border-[var(--xo-border)] disabled:bg-[var(--xo-surface-subtle)] disabled:text-[var(--xo-ink-muted)] dark:bg-teal-400 dark:text-stone-950 dark:hover:bg-teal-300"
                    >
                      <Lock className="h-3.5 w-3.5" />
                      <span>Save in Browser</span>
                    </button>

                    <button
                      type="button"
                      data-testid="byok-verify-key-btn"
                      onClick={() => void handleVerifyByokKey()}
                      disabled={!draftApiKey.trim() || verifyingKey}
                      className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-xs font-medium text-[var(--xo-ink)] hover:bg-[var(--xo-surface-subtle)] disabled:cursor-not-allowed disabled:bg-[var(--xo-surface-subtle)] disabled:text-[var(--xo-ink-muted)]"
                    >
                      <RefreshCw className={`h-3.5 w-3.5 ${verifyingKey ? 'animate-spin' : ''}`} />
                      <span>Verify Key</span>
                    </button>

                    {activeSavedByokKey && (
                      <button
                        type="button"
                        data-testid="byok-clear-key-btn"
                        onClick={handleClearByokKey}
                        className="inline-flex items-center gap-1 rounded-xl px-2.5 py-2 text-xs text-[var(--xo-ink-muted)] hover:text-rose-600"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                        <span>Forget</span>
                      </button>
                    )}
                  </div>

                  {keyVerifyResult && (
                    <div
                      data-testid="byok-verify-status"
                      className={`mt-2 rounded-xl border px-3 py-2 text-xs ${
                        keyVerifyResult.ok
                          ? 'border-emerald-600/30 bg-emerald-500/10 text-emerald-800 dark:text-emerald-300'
                          : 'border-rose-600/30 bg-rose-500/10 text-rose-800 dark:text-rose-300'
                      }`}
                    >
                      {keyVerifyResult.message}
                    </div>
                  )}
                </div>

                {/* LLM Smart Cleanup Switch */}
                <div className="mt-4 flex items-center justify-between gap-3 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)]/55 px-3.5 py-3">
                  <div>
                    <p className="text-xs font-medium text-[var(--xo-ink)]">
                      AI Polish &amp; Layout Pass
                    </p>
                    <p className="text-[11px] text-[var(--xo-ink-muted)]">
                      Refine longer transcripts with {byokConfig.provider === 'groq' ? 'Llama 3.3' : 'Gemini'} after deterministic cleanup
                    </p>
                  </div>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={byokConfig.useLlmCleanup}
                    onClick={() => handleToggleByokLlm(!byokConfig.useLlmCleanup)}
                    className={`relative inline-flex h-6 w-11 shrink-0 rounded-full transition ${
                      byokConfig.useLlmCleanup
                        ? 'bg-teal-700 dark:bg-teal-500'
                        : 'bg-stone-300 dark:bg-stone-700'
                    }`}
                  >
                    <span
                      className={`inline-block h-5 w-5 translate-y-0.5 rounded-full bg-white shadow transition ${
                        byokConfig.useLlmCleanup ? 'translate-x-5.5' : 'translate-x-0.5'
                      }`}
                    />
                  </button>
                </div>

                {/* Optional Team Context Pack Loader */}
                <div className="mt-4 rounded-2xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)]/40 p-3.5">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 text-xs font-semibold text-[var(--xo-ink)]">
                      <FileJson className="h-3.5 w-3.5 text-teal-700 dark:text-teal-400" />
                      <span>Team Context Pack (Optional)</span>
                    </div>

                    <input
                      ref={packInputRef}
                      type="file"
                      accept=".json,application/json"
                      onChange={(e) => void handleContextPackFile(e)}
                      className="hidden"
                    />
                    <button
                      type="button"
                      onClick={() => packInputRef.current?.click()}
                      className="inline-flex items-center gap-1 rounded-lg border border-[var(--xo-border)] bg-[var(--xo-surface)] px-2.5 py-1 text-[11px] font-medium text-[var(--xo-ink)] hover:bg-[var(--xo-surface-subtle)]"
                    >
                      <Upload className="h-3 w-3" />
                      <span>Load .json</span>
                    </button>
                  </div>

                  {contextPack ? (
                    <div className="mt-2 flex items-center justify-between text-xs text-[var(--xo-ink-muted)]">
                      <span>
                        <strong>{contextPack.name}:</strong> {contextPack.dictionary.length} terms ·{' '}
                        {contextPack.snippets.length} snippets
                      </span>
                      <button
                        type="button"
                        onClick={() => {
                          clearBrowserContextPack();
                          setContextPack(null);
                        }}
                        className="text-[11px] text-rose-600 hover:underline"
                      >
                        Remove
                      </button>
                    </div>
                  ) : (
                    <p className="mt-1 text-[11px] text-[var(--xo-ink-muted)]">
                      Import a shared XoProse Context Pack `.json` for custom jargon &amp; &lt;5ms
                      voice snippets on mobile.
                    </p>
                  )}
                </div>
              </div>

              {/* Zero-Friction Sharing Card */}
              <div
                data-testid="share-companion-card"
                className="rounded-3xl border border-[var(--xo-border)] bg-[var(--xo-surface)] p-5 shadow-xs"
              >
                <div className="flex items-center gap-1.5 text-xs font-semibold text-teal-800 dark:text-teal-300">
                  <Share2 className="h-4 w-4" />
                  <span>Share With Friends &amp; Colleagues</span>
                </div>
                <h3 className="mt-1 font-serif text-lg font-semibold text-[var(--xo-ink)]">
                  60-Second Zero-Server Setup
                </h3>
                <p className="mt-1 text-xs leading-relaxed text-[var(--xo-ink-muted)]">
                  Deploy <code className="font-mono">frontend/dist</code> statically to Vercel,
                  Cloudflare Pages, or GitHub Pages. Teammates open the link, install the PWA, and
                  paste their own free Groq or Gemini key.
                </p>

                <div className="mt-3 flex items-center gap-2">
                  <input
                    type="text"
                    readOnly
                    value={shareableStandaloneUrl}
                    className="min-w-0 flex-1 truncate rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface-subtle)] px-3 py-2 font-mono text-xs text-[var(--xo-ink)]"
                  />
                  <button
                    type="button"
                    onClick={() =>
                      void handleCopyText(
                        shareableStandaloneUrl,
                        'share-byok-url',
                        'Copied Standalone BYOK companion link.',
                      )
                    }
                    className="inline-flex shrink-0 items-center gap-1 rounded-xl border border-[var(--xo-border)] bg-[var(--xo-surface)] px-3 py-2 text-xs font-semibold text-[var(--xo-ink)] hover:bg-[var(--xo-surface-subtle)]"
                  >
                    <Copy className="h-3.5 w-3.5" />
                    <span>Copy Link</span>
                  </button>
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
