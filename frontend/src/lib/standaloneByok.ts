/**
 * Standalone BYOK Engine for XoProse Mobile & Browser PWA.
 *
 * Privacy guarantee:
 * - API keys (Groq / Gemini) are stored strictly in this browser's `window.localStorage`
 *   and are NEVER transmitted to any XoProse server or telemetry endpoint.
 */

export type ByokProvider = 'groq' | 'gemini';
export type MobileLanguageMode = 'multilingual' | 'en-GB' | 'ur';
export type MobileTransformPreset = '' | 'Polish' | 'Prompt Engineer';

export interface ByokConfig {
  provider: ByokProvider;
  groqApiKey: string;
  geminiApiKey: string;
  languageMode: MobileLanguageMode;
  transformName: MobileTransformPreset;
  useLlmCleanup: boolean;
}

export interface StandaloneHistoryEntry {
  id: string;
  raw_text: string;
  cleaned_text: string;
  provider: ByokProvider;
  language: string;
  transform_used: string;
  fixes_count: number;
  dict_fixes_count: number;
  word_count: number;
  duration_ms: number;
  latency_ms: number;
  created_at: string;
}

export interface BrowserContextPack {
  name: string;
  dictionary: Array<{ spoken_alias: string; canonical: string }>;
  snippets: Array<{ trigger_phrase: string; content: string }>;
}

const BYOK_CONFIG_KEY = 'xoprose.byok.config.v1';
const LEGACY_BYOK_CONFIG_KEY = 'xoflow.byok.config.v1';
const BYOK_HISTORY_KEY = 'xoprose.byok.history.v1';
const LEGACY_BYOK_HISTORY_KEY = 'xoflow.byok.history.v1';
const BYOK_CONTEXT_PACK_KEY = 'xoprose.byok.contextPack.v1';
const LEGACY_BYOK_CONTEXT_PACK_KEY = 'xoflow.byok.contextPack.v1';
const MAX_LOCAL_HISTORY = 50;

const GROQ_MODELS_URL = 'https://api.groq.com/openai/v1/models';
const GROQ_STT_URL = 'https://api.groq.com/openai/v1/audio/transcriptions';
const GROQ_CHAT_URL = 'https://api.groq.com/openai/v1/chat/completions';
const GEMINI_BASE_URL = 'https://generativelanguage.googleapis.com/v1beta/models';
const GROQ_STT_MODEL = 'whisper-large-v3-turbo';
const GROQ_CHAT_MODEL = 'llama-3.3-70b-versatile';
const GEMINI_MODEL = 'gemini-2.5-flash';

const DEFAULT_BYOK_CONFIG: ByokConfig = {
  provider: 'groq',
  groqApiKey: '',
  geminiApiKey: '',
  languageMode: 'multilingual',
  transformName: '',
  useLlmCleanup: true,
};

// Unambiguous US -> British English spelling pairs matching backend/app/cleanup.py
const US_TO_UK_SPELLING: Record<string, string> = {
  color: 'colour',
  colors: 'colours',
  colored: 'coloured',
  favorite: 'favourite',
  favorites: 'favourites',
  favor: 'favour',
  behavior: 'behaviour',
  honor: 'honour',
  humor: 'humour',
  flavor: 'flavour',
  labor: 'labour',
  neighbor: 'neighbour',
  neighbors: 'neighbours',
  organize: 'organise',
  organizes: 'organises',
  organized: 'organised',
  organizing: 'organising',
  organization: 'organisation',
  realize: 'realise',
  realized: 'realised',
  realizing: 'realising',
  optimize: 'optimise',
  optimized: 'optimised',
  optimizing: 'optimising',
  optimization: 'optimisation',
  summarize: 'summarise',
  summarized: 'summarised',
  analyze: 'analyse',
  analyzed: 'analysed',
  analyzing: 'analysing',
  prioritize: 'prioritise',
  prioritized: 'prioritised',
  customize: 'customise',
  customized: 'customised',
  finalize: 'finalise',
  finalized: 'finalised',
  utilize: 'utilise',
  utilized: 'utilised',
  recognize: 'recognise',
  recognized: 'recognised',
  center: 'centre',
  centers: 'centres',
  centered: 'centred',
  theater: 'theatre',
  catalog: 'catalogue',
  dialog: 'dialogue',
  gray: 'grey',
  canceled: 'cancelled',
  canceling: 'cancelling',
  traveling: 'travelling',
  traveled: 'travelled',
  labeled: 'labelled',
  modeling: 'modelling',
  defense: 'defence',
  offense: 'offence',
};

const US_WORDS_REGEX = new RegExp(
  `\\b(${Object.keys(US_TO_UK_SPELLING)
    .sort((a, b) => b.length - a.length)
    .join('|')})\\b`,
  'gi',
);

export function maskApiKey(secret: string): string {
  const trimmed = secret.trim();
  if (!trimmed) return '';
  if (trimmed.length <= 8) return '•'.repeat(trimmed.length);
  return `${trimmed.slice(0, 4)}••••${trimmed.slice(-4)}`;
}

export function loadByokConfig(): ByokConfig {
  try {
    const raw =
      window.localStorage.getItem(BYOK_CONFIG_KEY) ??
      window.localStorage.getItem(LEGACY_BYOK_CONFIG_KEY);
    if (!raw) return { ...DEFAULT_BYOK_CONFIG };
    const parsed = JSON.parse(raw) as Partial<ByokConfig>;
    return {
      provider: parsed.provider === 'gemini' ? 'gemini' : 'groq',
      groqApiKey: typeof parsed.groqApiKey === 'string' ? parsed.groqApiKey : '',
      geminiApiKey: typeof parsed.geminiApiKey === 'string' ? parsed.geminiApiKey : '',
      languageMode:
        parsed.languageMode === 'en-GB' || parsed.languageMode === 'ur'
          ? parsed.languageMode
          : 'multilingual',
      transformName:
        parsed.transformName === 'Polish' || parsed.transformName === 'Prompt Engineer'
          ? parsed.transformName
          : '',
      useLlmCleanup: parsed.useLlmCleanup !== false,
    };
  } catch {
    return { ...DEFAULT_BYOK_CONFIG };
  }
}

export function saveByokConfig(config: ByokConfig): ByokConfig {
  const normalized: ByokConfig = {
    ...config,
    groqApiKey: config.groqApiKey.trim(),
    geminiApiKey: config.geminiApiKey.trim(),
  };
  try {
    window.localStorage.setItem(BYOK_CONFIG_KEY, JSON.stringify(normalized));
  } catch {
    // ignore storage quota errors
  }
  return normalized;
}

export function loadStandaloneHistory(): StandaloneHistoryEntry[] {
  try {
    const raw =
      window.localStorage.getItem(BYOK_HISTORY_KEY) ??
      window.localStorage.getItem(LEGACY_BYOK_HISTORY_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw) as unknown;
    return Array.isArray(parsed) ? (parsed as StandaloneHistoryEntry[]) : [];
  } catch {
    return [];
  }
}

export function appendStandaloneHistory(entry: StandaloneHistoryEntry): StandaloneHistoryEntry[] {
  const current = loadStandaloneHistory();
  const updated = [entry, ...current].slice(0, MAX_LOCAL_HISTORY);
  try {
    window.localStorage.setItem(BYOK_HISTORY_KEY, JSON.stringify(updated));
  } catch {
    // ignore
  }
  return updated;
}

export function clearStandaloneHistory(): void {
  try {
    window.localStorage.removeItem(BYOK_HISTORY_KEY);
  } catch {
    // ignore
  }
}

export function loadBrowserContextPack(): BrowserContextPack | null {
  try {
    const raw =
      window.localStorage.getItem(BYOK_CONTEXT_PACK_KEY) ??
      window.localStorage.getItem(LEGACY_BYOK_CONTEXT_PACK_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<BrowserContextPack>;
    if (!parsed || typeof parsed !== 'object') return null;
    return {
      name: typeof parsed.name === 'string' && parsed.name.trim() ? parsed.name.trim() : 'Context Pack',
      dictionary: Array.isArray(parsed.dictionary)
        ? parsed.dictionary.filter(
            (d) =>
              d &&
              typeof d.spoken_alias === 'string' &&
              d.spoken_alias.trim() &&
              typeof d.canonical === 'string' &&
              d.canonical.trim(),
          )
        : [],
      snippets: Array.isArray(parsed.snippets)
        ? parsed.snippets.filter(
            (s) =>
              s &&
              typeof s.trigger_phrase === 'string' &&
              s.trigger_phrase.trim() &&
              typeof s.content === 'string' &&
              s.content.trim(),
          )
        : [],
    };
  } catch {
    return null;
  }
}

export function saveBrowserContextPack(rawJson: unknown): BrowserContextPack {
  const obj = (rawJson && typeof rawJson === 'object' ? rawJson : {}) as Record<string, unknown>;
  const rawDict = Array.isArray(obj.dictionary) ? obj.dictionary : [];
  const rawSnippets = Array.isArray(obj.snippets) ? obj.snippets : [];

  const pack: BrowserContextPack = {
    name: typeof obj.name === 'string' && obj.name.trim() ? obj.name.trim() : 'Team Context Pack',
    dictionary: rawDict
      .map((item) => {
        const rec = (item && typeof item === 'object' ? item : {}) as Record<string, unknown>;
        return {
          spoken_alias: String(rec.spoken_alias ?? '').trim(),
          canonical: String(rec.canonical ?? '').trim(),
        };
      })
      .filter((d) => d.spoken_alias && d.canonical),
    snippets: rawSnippets
      .map((item) => {
        const rec = (item && typeof item === 'object' ? item : {}) as Record<string, unknown>;
        return {
          trigger_phrase: String(rec.trigger_phrase ?? '').trim(),
          content: String(rec.content ?? '').trim(),
        };
      })
      .filter((s) => s.trigger_phrase && s.content),
  };

  try {
    window.localStorage.setItem(BYOK_CONTEXT_PACK_KEY, JSON.stringify(pack));
  } catch {
    // ignore
  }
  return pack;
}

export function clearBrowserContextPack(): void {
  try {
    window.localStorage.removeItem(BYOK_CONTEXT_PACK_KEY);
  } catch {
    // ignore
  }
}

export function hasUrduScript(text: string): boolean {
  return /[\u0600-\u06FF]/.test(text);
}

function matchWordCase(source: string, replacement: string): string {
  if (source === source.toUpperCase()) return replacement.toUpperCase();
  if (source[0] && source[0] === source[0].toUpperCase()) {
    return replacement.charAt(0).toUpperCase() + replacement.slice(1);
  }
  return replacement;
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

/**
 * Deterministic <5ms client-side cleanup: snippet triggers, filler/stutter eradication,
 * self-correction resolution, dictionary fixes, and British English spelling preservation.
 */
export function cleanTranscriptClientSide(
  rawText: string,
  options?: {
    languageMode?: MobileLanguageMode;
    contextPack?: BrowserContextPack | null;
  },
): {
  cleanedText: string;
  fixesCount: number;
  dictFixesCount: number;
  snippetTriggered: string;
} {
  const trimmed = rawText.trim();
  if (!trimmed) {
    return { cleanedText: '', fixesCount: 0, dictFixesCount: 0, snippetTriggered: '' };
  }

  const pack = options?.contextPack ?? null;

  // 1. Instant <5ms Voice Snippet check
  if (pack && pack.snippets.length > 0) {
    const normalizedCandidate = trimmed
      .replace(/^\s*(?:insert|paste|use|expand)\s+/i, '')
      .replace(/[.!?۔؟]+$/g, '')
      .trim()
      .toLowerCase();
    for (const snippet of pack.snippets) {
      if (snippet.trigger_phrase.trim().toLowerCase() === normalizedCandidate) {
        return {
          cleanedText: snippet.content,
          fixesCount: 1,
          dictFixesCount: 0,
          snippetTriggered: snippet.trigger_phrase,
        };
      }
    }
  }

  let out = trimmed;
  let fixesCount = 0;
  let dictFixesCount = 0;

  // 2. Hesitation fillers & conversational fillers
  const fillerPatterns: RegExp[] = [
    /(?:^|(?<=[\s,.;:!?—–-]))(?:u+h+m*|u+m+|e+r+m*|a+h+h*)\b[,]?\s*/gi,
    /(?:^|(?<=[\s,.;:!?—–-]))(?:you know|i mean|kind of like|sort of like)(?:\s*,)?\s*/gi,
    /,\s*\blike\b\s*,/gi,
    /(?:^|(?<=[.!?]\s))\blike,\s+/gi,
  ];
  for (const regex of fillerPatterns) {
    out = out.replace(regex, (match) => {
      fixesCount += 1;
      return match.startsWith(',') && match.endsWith(',') ? ',' : '';
    });
  }

  // Repeated "so" & immediate word stutters
  out = out.replace(/\bso(?:\s*,\s*|\s+)so\b/gi, () => {
    fixesCount += 1;
    return 'so';
  });
  for (let pass = 0; pass < 2; pass += 1) {
    let passFixes = 0;
    out = out.replace(/\b([A-Za-z\u0600-\u06FF']+)(?:\s*,\s*|\s+)\1\b/giu, (_m, word: string) => {
      passFixes += 1;
      return word;
    });
    fixesCount += passFixes;
    if (passFixes === 0) break;
  }

  // 3. Mid-sentence self-corrections ("at 3, actually make it 4:30" -> "at 4:30")
  out = out.replace(
    /[^.!?\n]*?(?:[—–-]|,\s*|\s+)(?:scratch\s+that|never\s+mind|ignore\s+that)\s*[:,]?\s+/gi,
    () => {
      fixesCount += 1;
      return '';
    },
  );
  out = out.replace(
    /\b(?:\d{1,2}(?::\d{2})?(?:\s*(?:am|pm))?|\w+)\s*(?:[—–-]|,\s*|\s+)(?:actually\s+make\s+it|make\s+it|make\s+that|actually|no\s+wait|wait\s+no|sorry|rather)\s*[:,]?\s+(?=(?:\d{1,2}(?::\d{2})?(?:\s*(?:am|pm))?|\w+))/gi,
    () => {
      fixesCount += 1;
      return '';
    },
  );

  // 4. Custom Dictionary aliases from Context Pack
  if (pack && pack.dictionary.length > 0) {
    for (const entry of pack.dictionary) {
      const aliasRegex = new RegExp(`\\b${escapeRegExp(entry.spoken_alias)}\\b`, 'gi');
      out = out.replace(aliasRegex, (matched) => {
        if (matched === entry.canonical) return matched;
        dictFixesCount += 1;
        return entry.canonical;
      });
    }
  }

  // 5. Preserve British English spelling (unless strictly Urdu-only)
  if (options?.languageMode !== 'ur') {
    out = out.replace(US_WORDS_REGEX, (matched) => {
      const uk = US_TO_UK_SPELLING[matched.toLowerCase()];
      if (!uk) return matched;
      const cased = matchWordCase(matched, uk);
      if (cased !== matched) {
        fixesCount += 1;
      }
      return cased;
    });
  }

  // 6. Clean whitespace, sentence capitalisation, and terminal punctuation
  out = out
    .replace(/[ \t]{2,}/g, ' ')
    .replace(/\s+([,.;:!?])/g, '$1')
    .replace(/^\s*[,;:\-–—]+\s*/, '')
    .trim();

  if (out && !hasUrduScript(out)) {
    out = out.charAt(0).toUpperCase() + out.slice(1);
    if (!/[.!?…:;)\]]$/.test(out)) {
      out += '.';
    }
  }

  return {
    cleanedText: out,
    fixesCount,
    dictFixesCount,
    snippetTriggered: '',
  };
}

function buildSttPrompt(languageMode: MobileLanguageMode, pack: BrowserContextPack | null): string {
  const parts: string[] = [];
  if (languageMode === 'multilingual') {
    parts.push('Multilingual British English and Urdu (اردو) dictation.');
  } else if (languageMode === 'en-GB') {
    parts.push('British English dictation.');
  } else {
    parts.push('Urdu (اردو) dictation.');
  }
  if (pack && pack.dictionary.length > 0) {
    const terms = pack.dictionary
      .slice(0, 50)
      .map((d) => d.canonical)
      .join(', ');
    parts.push(`Vocabulary: ${terms}.`);
  }
  return parts.join(' ');
}

function buildCleanupSystemPrompt(
  languageMode: MobileLanguageMode,
  transformName: MobileTransformPreset,
): string {
  const langRule =
    languageMode === 'ur'
      ? 'Preserve Urdu (اردو) script and natural phrasing.'
      : 'Use British English spelling (e.g. organise, colour, centre, optimise) for English words and preserve any Urdu (اردو) script naturally.';

  if (transformName === 'Polish') {
    return (
      `You are XoProse's Polish Transform. Refine the spoken transcript into crisp, articulate, natural prose while preserving the speaker's exact meaning and tone. ` +
      `Remove any remaining filler words or false starts. ${langRule} Return ONLY the final polished text with no preamble or quotes.`
    );
  }
  if (transformName === 'Prompt Engineer') {
    return (
      `You are XoProse's Prompt Engineer Transform. Turn the spoken request into a clear, structured, high-signal AI coding or assistant prompt with explicit goal, context, and constraints where helpful. ` +
      `${langRule} Return ONLY the engineered prompt with no meta commentary.`
    );
  }
  return (
    `Clean this voice dictation transcript: remove hesitations/fillers, resolve mid-sentence self-corrections, and format lists or paragraphs cleanly without changing the speaker's voice. ` +
    `${langRule} Return ONLY the cleaned transcript.`
  );
}

async function blobToBase64(blob: Blob): Promise<string> {
  const buf = await blob.arrayBuffer();
  const bytes = new Uint8Array(buf);
  let binary = '';
  const chunkSize = 0x8000;
  for (let i = 0; i < bytes.length; i += chunkSize) {
    const slice = bytes.subarray(i, i + chunkSize);
    binary += String.fromCharCode(...slice);
  }
  return btoa(binary);
}

export interface ByokVerifyResult {
  ok: boolean;
  provider: ByokProvider;
  maskedKey: string;
  latencyMs: number;
  message: string;
}

export async function verifyByokApiKey(
  provider: ByokProvider,
  rawKey: string,
): Promise<ByokVerifyResult> {
  const key = rawKey.trim();
  if (!key) {
    return {
      ok: false,
      provider,
      maskedKey: '',
      latencyMs: 0,
      message: `Paste a ${provider === 'groq' ? 'Groq' : 'Gemini'} API key first.`,
    };
  }

  const maskedKey = maskApiKey(key);
  const t0 = performance.now();
  try {
    const response =
      provider === 'groq'
        ? await fetch(GROQ_MODELS_URL, {
            headers: { Authorization: `Bearer ${key}` },
          })
        : await fetch(`${GEMINI_BASE_URL}?key=${encodeURIComponent(key)}`);

    const latencyMs = Math.max(1, Math.round(performance.now() - t0));
    if (response.ok) {
      return {
        ok: true,
        provider,
        maskedKey,
        latencyMs,
        message: `${provider === 'groq' ? 'Groq' : 'Gemini'} key verified directly from browser (${latencyMs} ms).`,
      };
    }
    return {
      ok: false,
      provider,
      maskedKey,
      latencyMs,
      message: `${provider === 'groq' ? 'Groq' : 'Gemini'} returned HTTP ${response.status}. Check your API key.`,
    };
  } catch (err) {
    const latencyMs = Math.max(1, Math.round(performance.now() - t0));
    const msg = err instanceof Error ? err.message : 'Network error';
    return {
      ok: false,
      provider,
      maskedKey,
      latencyMs,
      message: `Browser connection check failed (${msg.replace(key, maskedKey)}).`,
    };
  }
}

export interface ByokTranscriptionOutcome {
  entry: StandaloneHistoryEntry;
  snippetTriggered: string;
  usedLlm: boolean;
}

export async function transcribeWithStandaloneByok(params: {
  audioBlob: Blob;
  durationMs: number;
  config: ByokConfig;
  contextPack?: BrowserContextPack | null;
}): Promise<ByokTranscriptionOutcome> {
  const { audioBlob, durationMs, config, contextPack = null } = params;
  const provider = config.provider;
  const apiKey = (provider === 'groq' ? config.groqApiKey : config.geminiApiKey).trim();
  if (!apiKey) {
    throw new Error(
      `No ${provider === 'groq' ? 'Groq' : 'Gemini'} API key saved in browser localStorage.`,
    );
  }

  const t0 = performance.now();
  const sttPrompt = buildSttPrompt(config.languageMode, contextPack);
  let rawText = '';
  let detectedLanguage = config.languageMode === 'ur' ? 'ur' : 'en-GB';

  if (provider === 'groq') {
    const ext = audioBlob.type.includes('mp4')
      ? 'm4a'
      : audioBlob.type.includes('webm')
        ? 'webm'
        : 'wav';
    const form = new FormData();
    form.append('file', audioBlob, `dictation.${ext}`);
    form.append('model', GROQ_STT_MODEL);
    form.append('response_format', 'verbose_json');
    if (sttPrompt) {
      form.append('prompt', sttPrompt);
    }
    if (config.languageMode === 'en-GB') {
      form.append('language', 'en');
    } else if (config.languageMode === 'ur') {
      form.append('language', 'ur');
    }

    const sttRes = await fetch(GROQ_STT_URL, {
      method: 'POST',
      headers: { Authorization: `Bearer ${apiKey}` },
      body: form,
    });
    if (!sttRes.ok) {
      let detail = `Groq STT HTTP ${sttRes.status}`;
      try {
        const errJson = (await sttRes.json()) as { error?: { message?: string } };
        if (errJson?.error?.message) detail = errJson.error.message;
      } catch {
        // ignore
      }
      throw new Error(detail);
    }
    const sttPayload = (await sttRes.json()) as { text?: string; language?: string };
    rawText = String(sttPayload.text ?? '').trim();
    const rawLang = String(sttPayload.language ?? '').toLowerCase();
    if (rawLang.startsWith('ur') || hasUrduScript(rawText)) {
      detectedLanguage = 'ur';
    } else {
      detectedLanguage = 'en-GB';
    }
  } else {
    const base64Audio = await blobToBase64(audioBlob);
    const mimeType = audioBlob.type ? audioBlob.type.split(';')[0] : 'audio/wav';
    const instruction =
      `Transcribe this audio accurately. Support British English (en-GB) and Urdu (اردو) naturally, including code-switching. ` +
      `Return ONLY the verbatim transcript with no extra commentary. ${sttPrompt}`;

    const sttRes = await fetch(
      `${GEMINI_BASE_URL}/${GEMINI_MODEL}:generateContent?key=${encodeURIComponent(apiKey)}`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          contents: [
            {
              parts: [
                { text: instruction },
                { inline_data: { mime_type: mimeType, data: base64Audio } },
              ],
            },
          ],
          generationConfig: { temperature: 0.0 },
        }),
      },
    );
    if (!sttRes.ok) {
      let detail = `Gemini STT HTTP ${sttRes.status}`;
      try {
        const errJson = (await sttRes.json()) as { error?: { message?: string } };
        if (errJson?.error?.message) detail = errJson.error.message;
      } catch {
        // ignore
      }
      throw new Error(detail);
    }
    const sttPayload = (await sttRes.json()) as {
      candidates?: Array<{ content?: { parts?: Array<{ text?: string }> } }>;
    };
    const parts = sttPayload.candidates?.[0]?.content?.parts ?? [];
    rawText = parts
      .map((p) => String(p.text ?? '').trim())
      .filter(Boolean)
      .join(' ')
      .trim();
    detectedLanguage = hasUrduScript(rawText) ? 'ur' : 'en-GB';
  }

  const deterministic = cleanTranscriptClientSide(rawText, {
    languageMode: config.languageMode,
    contextPack,
  });

  let cleanedText = deterministic.cleanedText;
  let usedLlm = false;
  const shouldCallLlm =
    !deterministic.snippetTriggered &&
    Boolean(cleanedText) &&
    (Boolean(config.transformName) || (config.useLlmCleanup && cleanedText.split(/\s+/).length >= 6));

  if (shouldCallLlm) {
    const sysPrompt = buildCleanupSystemPrompt(config.languageMode, config.transformName);
    try {
      if (provider === 'groq') {
        const chatRes = await fetch(GROQ_CHAT_URL, {
          method: 'POST',
          headers: {
            Authorization: `Bearer ${apiKey}`,
            'Content-Type': 'application/json',
          },
          body: JSON.stringify({
            model: GROQ_CHAT_MODEL,
            temperature: 0.1,
            messages: [
              { role: 'system', content: sysPrompt },
              { role: 'user', content: deterministic.cleanedText },
            ],
          }),
        });
        if (chatRes.ok) {
          const chatJson = (await chatRes.json()) as {
            choices?: Array<{ message?: { content?: string } }>;
          };
          const llmOut = String(chatJson.choices?.[0]?.message?.content ?? '').trim();
          if (llmOut) {
            cleanedText = llmOut;
            usedLlm = true;
          }
        }
      } else {
        const chatRes = await fetch(
          `${GEMINI_BASE_URL}/${GEMINI_MODEL}:generateContent?key=${encodeURIComponent(apiKey)}`,
          {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              systemInstruction: { parts: [{ text: sysPrompt }] },
              contents: [{ parts: [{ text: deterministic.cleanedText }] }],
              generationConfig: { temperature: 0.1 },
            }),
          },
        );
        if (chatRes.ok) {
          const chatJson = (await chatRes.json()) as {
            candidates?: Array<{ content?: { parts?: Array<{ text?: string }> } }>;
          };
          const parts = chatJson.candidates?.[0]?.content?.parts ?? [];
          const llmOut = parts
            .map((p) => String(p.text ?? '').trim())
            .filter(Boolean)
            .join(' ')
            .trim();
          if (llmOut) {
            cleanedText = llmOut;
            usedLlm = true;
          }
        }
      }
    } catch {
      // Graceful deterministic fallback if LLM pass fails
    }
  }

  const latencyMs = Math.max(1, Math.round(performance.now() - t0));
  const wordCount = cleanedText ? cleanedText.split(/\s+/).filter(Boolean).length : 0;

  const entry: StandaloneHistoryEntry = {
    id: `byok-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
    raw_text: rawText,
    cleaned_text: cleanedText,
    provider,
    language: detectedLanguage,
    transform_used: config.transformName,
    fixes_count: deterministic.fixesCount,
    dict_fixes_count: deterministic.dictFixesCount,
    word_count: wordCount,
    duration_ms: durationMs,
    latency_ms: latencyMs,
    created_at: new Date().toISOString(),
  };

  return {
    entry,
    snippetTriggered: deterministic.snippetTriggered,
    usedLlm,
  };
}
