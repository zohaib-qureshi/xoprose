import type { DictionaryItem } from '../../types/api';

export type DiffTokenKind = 'equal' | 'removed' | 'added';

export interface DiffToken {
  kind: DiffTokenKind;
  text: string;
  isWhitespace: boolean;
  isFiller: boolean;
  matchedDictionary?: DictionaryItem;
}

export interface WordDiffResult {
  tokens: DiffToken[];
  removedFillers: string[];
  matchedDictionaryItems: DictionaryItem[];
  rawWordCount: number;
  cleanedWordCount: number;
  wordDelta: number;
  charDelta: number;
  hasChanges: boolean;
}

const URDU_SCRIPT_RE = /[\u0600-\u06FF]/;

const FILLER_PHRASES = new Set([
  'um',
  'uh',
  'erm',
  'er',
  'ah',
  'eh',
  'hmm',
  'like',
  'basically',
  'literally',
  'actually',
  'honestly',
  'right',
  'so',
  'well',
  'you know',
  'i mean',
  'kind of',
  'sort of',
]);

export function hasUrduScript(text: string): boolean {
  return URDU_SCRIPT_RE.test(text);
}

/**
 * Tokenise text into words (including Unicode/Urdu letters & contractions),
 * punctuation, and whitespace runs so LCS diff preserves layout & RTL tokens.
 */
export function tokenizeForDiff(text: string): string[] {
  if (!text) return [];
  const matches = text.match(/[\p{L}\p{N}\p{M}'’_-]+|\s+|[^\p{L}\p{N}\p{M}\s]+/gu);
  return matches ?? [text];
}

function normalizeWord(token: string): string {
  return token.toLowerCase().replace(/^['".,!?;:()[\]{}]+|['".,!?;:()[\]{}]+$/g, '');
}

function isWhitespaceToken(token: string): boolean {
  return /^\s+$/.test(token);
}

function isFillerToken(token: string): boolean {
  const norm = normalizeWord(token);
  return norm.length > 0 && FILLER_PHRASES.has(norm);
}

/**
 * Compute an LCS-based word & punctuation diff between raw_text and cleaned_text.
 * Falls back to a coarse line/chunk diff only for extreme lengths (> 600 tokens) to keep UI instant.
 */
export function computeWordDiff(
  rawText: string,
  cleanedText: string,
  dictionaryItems: DictionaryItem[] = [],
): WordDiffResult {
  const rawTokens = tokenizeForDiff(rawText);
  const cleanTokens = tokenizeForDiff(cleanedText);

  const dictionaryByCanonical = new Map<string, DictionaryItem>();
  for (const item of dictionaryItems) {
    const key = item.canonical.trim().toLowerCase();
    if (key && !dictionaryByCanonical.has(key)) {
      dictionaryByCanonical.set(key, item);
    }
  }

  const rawWordCount = rawTokens.filter((t) => !isWhitespaceToken(t) && /[\p{L}\p{N}]/u.test(t)).length;
  const cleanedWordCount = cleanTokens.filter((t) => !isWhitespaceToken(t) && /[\p{L}\p{N}]/u.test(t)).length;

  let ops: Array<{ kind: DiffTokenKind; text: string }> = [];

  if (rawTokens.length === 0 && cleanTokens.length === 0) {
    ops = [];
  } else if (rawTokens.length === 0) {
    ops = cleanTokens.map((text) => ({ kind: 'added', text }));
  } else if (cleanTokens.length === 0) {
    ops = rawTokens.map((text) => ({ kind: 'removed', text }));
  } else if (rawTokens.length * cleanTokens.length > 360_000) {
    // Prefix/suffix trim + middle replacement for very long transcripts
    let prefix = 0;
    while (
      prefix < rawTokens.length &&
      prefix < cleanTokens.length &&
      rawTokens[prefix] === cleanTokens[prefix]
    ) {
      prefix += 1;
    }
    let suffix = 0;
    while (
      suffix < rawTokens.length - prefix &&
      suffix < cleanTokens.length - prefix &&
      rawTokens[rawTokens.length - 1 - suffix] === cleanTokens[cleanTokens.length - 1 - suffix]
    ) {
      suffix += 1;
    }

    for (let i = 0; i < prefix; i += 1) ops.push({ kind: 'equal', text: rawTokens[i] });
    for (let i = prefix; i < rawTokens.length - suffix; i += 1) {
      ops.push({ kind: 'removed', text: rawTokens[i] });
    }
    for (let j = prefix; j < cleanTokens.length - suffix; j += 1) {
      ops.push({ kind: 'added', text: cleanTokens[j] });
    }
    for (let s = 0; s < suffix; s += 1) {
      ops.push({ kind: 'equal', text: rawTokens[rawTokens.length - suffix + s] });
    }
  } else {
    // Standard DP LCS over tokens
    const m = rawTokens.length;
    const n = cleanTokens.length;
    const width = n + 1;
    const dp = new Uint32Array((m + 1) * width);

    for (let i = m - 1; i >= 0; i -= 1) {
      const rowOffset = i * width;
      const nextRowOffset = (i + 1) * width;
      const rTok = rawTokens[i];
      for (let j = n - 1; j >= 0; j -= 1) {
        if (rTok === cleanTokens[j]) {
          dp[rowOffset + j] = dp[nextRowOffset + j + 1] + 1;
        } else {
          const down = dp[nextRowOffset + j];
          const right = dp[rowOffset + j + 1];
          dp[rowOffset + j] = down >= right ? down : right;
        }
      }
    }

    let i = 0;
    let j = 0;
    while (i < m && j < n) {
      if (rawTokens[i] === cleanTokens[j]) {
        ops.push({ kind: 'equal', text: rawTokens[i] });
        i += 1;
        j += 1;
      } else if (dp[(i + 1) * width + j] >= dp[i * width + (j + 1)]) {
        ops.push({ kind: 'removed', text: rawTokens[i] });
        i += 1;
      } else {
        ops.push({ kind: 'added', text: cleanTokens[j] });
        j += 1;
      }
    }
    while (i < m) {
      ops.push({ kind: 'removed', text: rawTokens[i] });
      i += 1;
    }
    while (j < n) {
      ops.push({ kind: 'added', text: cleanTokens[j] });
      j += 1;
    }
  }

  const removedFillerSet = new Set<string>();
  const matchedDictMap = new Map<number, DictionaryItem>();

  const tokens: DiffToken[] = ops.map((op) => {
    const ws = isWhitespaceToken(op.text);
    const filler = op.kind === 'removed' && !ws && isFillerToken(op.text);
    if (filler) {
      removedFillerSet.add(normalizeWord(op.text));
    }

    let matchedDictionary: DictionaryItem | undefined;
    if (!ws && op.kind !== 'removed') {
      const norm = normalizeWord(op.text);
      const dictMatch = dictionaryByCanonical.get(norm);
      if (dictMatch) {
        matchedDictionary = dictMatch;
        matchedDictMap.set(dictMatch.id, dictMatch);
      }
    }

    return {
      kind: op.kind,
      text: op.text,
      isWhitespace: ws,
      isFiller: filler,
      matchedDictionary,
    };
  });

  // Also check multi-word canonical dictionary terms present in cleanedText
  const cleanedLower = cleanedText.toLowerCase();
  const rawLower = rawText.toLowerCase();
  for (const item of dictionaryItems) {
    const canonLow = item.canonical.trim().toLowerCase();
    const aliasLow = item.spoken_alias.trim().toLowerCase();
    if (!canonLow) continue;
    if (cleanedLower.includes(canonLow) && (aliasLow === canonLow || rawLower.includes(aliasLow))) {
      matchedDictMap.set(item.id, item);
    }
  }

  return {
    tokens,
    removedFillers: Array.from(removedFillerSet),
    matchedDictionaryItems: Array.from(matchedDictMap.values()),
    rawWordCount,
    cleanedWordCount,
    wordDelta: cleanedWordCount - rawWordCount,
    charDelta: cleanedText.length - rawText.length,
    hasChanges: rawText.trim() !== cleanedText.trim(),
  };
}

/**
 * Extract unique clickable word chips from a transcript for 1-click "Add to Dictionary".
 */
export function extractSelectableWords(rawText: string, cleanedText: string): string[] {
  const combined = `${cleanedText} ${rawText}`;
  const matches = combined.match(/[\p{L}\p{N}][\p{L}\p{N}'’_-]{1,}/gu) ?? [];
  const seen = new Set<string>();
  const words: string[] = [];
  for (const w of matches) {
    const clean = w.replace(/^['’_-]+|['’_-]+$/g, '');
    if (clean.length < 2) continue;
    const key = clean.toLowerCase();
    if (FILLER_PHRASES.has(key) || seen.has(key)) continue;
    seen.add(key);
    words.push(clean);
    if (words.length >= 24) break;
  }
  return words;
}

export async function copyTextToClipboard(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // Fallback to temporary textarea
  }

  try {
    const textarea = document.createElement('textarea');
    textarea.value = text;
    textarea.setAttribute('readonly', 'true');
    textarea.style.position = 'fixed';
    textarea.style.opacity = '0';
    document.body.appendChild(textarea);
    textarea.select();
    const ok = document.execCommand('copy');
    document.body.removeChild(textarea);
    return ok;
  } catch {
    return false;
  }
}

export function formatEntryTime(iso: string): string {
  if (!iso) return '';
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso.slice(11, 16);
  return parsed.toLocaleTimeString('en-GB', {
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function formatDayGroupHeading(iso: string, now: Date = new Date()): {
  key: string;
  label: string;
} {
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) {
    const rawKey = iso.slice(0, 10) || 'unknown';
    return { key: rawKey, label: rawKey };
  }

  const entryYear = parsed.getFullYear();
  const entryMonth = parsed.getMonth();
  const entryDay = parsed.getDate();

  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const yesterday = new Date(today);
  yesterday.setDate(today.getDate() - 1);
  const entryDate = new Date(entryYear, entryMonth, entryDay);

  const key = `${entryYear}-${String(entryMonth + 1).padStart(2, '0')}-${String(entryDay).padStart(2, '0')}`;

  if (entryDate.getTime() === today.getTime()) {
    return { key, label: 'Today' };
  }
  if (entryDate.getTime() === yesterday.getTime()) {
    return { key, label: 'Yesterday' };
  }

  return {
    key,
    label: parsed.toLocaleDateString('en-GB', {
      day: 'numeric',
      month: 'short',
      year: 'numeric',
    }),
  };
}

export function computeEntryWpm(wordCount: number, durationMs: number): number | null {
  if (wordCount <= 0 || durationMs <= 0) return null;
  const minutes = durationMs / 60_000;
  if (minutes <= 0) return null;
  return Math.round(wordCount / minutes);
}

export interface InsightTableRow {
  statement: string;
  recommendation: string;
  rationale: string;
  category: 'filler' | 'dictionary' | 'british' | 'clarity' | 'punctuation' | 'unchanged';
}

const US_TO_UK_HINTS = new Map<string, string>([
  ['color', 'colour'],
  ['colors', 'colours'],
  ['favor', 'favour'],
  ['favorite', 'favourite'],
  ['honor', 'honour'],
  ['behavior', 'behaviour'],
  ['organize', 'organise'],
  ['organized', 'organised'],
  ['organizing', 'organising'],
  ['optimize', 'optimise'],
  ['optimized', 'optimised'],
  ['optimizing', 'optimising'],
  ['realize', 'realise'],
  ['realized', 'realised'],
  ['recognize', 'recognise'],
  ['customize', 'customise'],
  ['customized', 'customised'],
  ['center', 'centre'],
  ['canceled', 'cancelled'],
  ['analyze', 'analyse'],
  ['summarize', 'summarise'],
]);

function explainChangeRationale(
  beforeChunk: string,
  afterChunk: string,
  dictionaryItems: DictionaryItem[],
): { rationale: string; category: InsightTableRow['category'] } {
  const bTrim = beforeChunk.trim();
  const aTrim = afterChunk.trim();
  const bLow = bTrim.toLowerCase();
  const aLow = aTrim.toLowerCase();

  for (const item of dictionaryItems) {
    if (
      bLow.includes(item.spoken_alias.trim().toLowerCase()) &&
      aLow.includes(item.canonical.trim().toLowerCase())
    ) {
      return {
        category: 'dictionary',
        rationale: `Applied your personal dictionary rule (“${item.spoken_alias}” → “${item.canonical}”) for consistent spelling.`,
      };
    }
  }

  const bWords = bLow.split(/\s+/).map((w) => w.replace(/^['".,!?;:]+|['".,!?;:]+$/g, '')).filter(Boolean);
  const aWords = aLow.split(/\s+/).map((w) => w.replace(/^['".,!?;:]+|['".,!?;:]+$/g, '')).filter(Boolean);

  if (!aTrim && bWords.length > 0 && bWords.every((w) => FILLER_PHRASES.has(w))) {
    return {
      category: 'filler',
      rationale: 'Removed hesitation/filler word to tighten pacing and make your point more direct.',
    };
  }

  for (const bw of bWords) {
    const uk = US_TO_UK_HINTS.get(bw);
    if (uk && aWords.includes(uk)) {
      return {
        category: 'british',
        rationale: `Normalised “${bw}” to British English (“${uk}”) to match your en-GB language preference.`,
      };
    }
  }

  if (bWords.join(' ') === aWords.join(' ')) {
    return {
      category: 'punctuation',
      rationale: 'Refined punctuation or capitalisation so the sentence reads cleanly at a glance.',
    };
  }

  const removedFillers = bWords.filter((w) => FILLER_PHRASES.has(w) && !aWords.includes(w));
  if (removedFillers.length > 0) {
    return {
      category: 'filler',
      rationale: `Stripped filler phrasing (${removedFillers.slice(0, 2).join(', ')}) and smoothed wording for clarity.`,
    };
  }

  if (!bTrim && aTrim) {
    return {
      category: 'clarity',
      rationale: 'Added connecting structure or punctuation to complete the thought cleanly.',
    };
  }

  return {
    category: 'clarity',
    rationale: 'Refined phrasing and grammar for natural flow while preserving your original meaning.',
  };
}

function splitIntoSentences(text: string): string[] {
  const normalized = (text || '').trim();
  if (!normalized) return [];
  // Split on sentence-ending punctuation followed by whitespace, or newlines
  const parts = normalized
    .split(/(?<=[.!?؟۔])\s+|\n+/)
    .map((s) => s.trim())
    .filter(Boolean);
  return parts.length > 0 ? parts : [normalized];
}

/**
 * Build a 3-column (Statement | Recommendation | Rationale) table from raw_text vs cleaned_text.
 * Aligns full sentences/clauses so neither column ever shows broken mid-phrase fragments.
 */
export function buildInsightsTableRows(
  rawText: string,
  cleanedText: string,
  dictionaryItems: DictionaryItem[] = [],
): InsightTableRow[] {
  const raw = (rawText || '').trim();
  const clean = (cleanedText || '').trim();
  if (!raw && !clean) return [];

  if (raw === clean) {
    return [
      {
        statement: raw,
        recommendation: clean,
        rationale: 'Your spoken phrasing was already clear and concise; no fillers or corrections needed.',
        category: 'unchanged',
      },
    ];
  }

  const rawSentences = splitIntoSentences(raw);
  const cleanSentences = splitIntoSentences(clean);

  // If sentence counts match, pair them 1-to-1 and include only sentences that changed
  if (rawSentences.length === cleanSentences.length && rawSentences.length > 1) {
    const rows: InsightTableRow[] = [];
    for (let idx = 0; idx < rawSentences.length; idx += 1) {
      const sBefore = rawSentences[idx];
      const sAfter = cleanSentences[idx];
      if (sBefore === sAfter) continue;
      const { rationale, category } = explainChangeRationale(sBefore, sAfter, dictionaryItems);
      rows.push({
        statement: sBefore,
        recommendation: sAfter,
        rationale,
        category,
      });
    }
    if (rows.length > 0) return rows;
  }

  // Otherwise show the complete, coherent Before vs. After statement pair
  const { rationale, category } = explainChangeRationale(raw, clean, dictionaryItems);
  return [
    {
      statement: raw,
      recommendation: clean,
      rationale,
      category,
    },
  ];
}
