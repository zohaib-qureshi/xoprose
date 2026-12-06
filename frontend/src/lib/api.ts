import type {
  ApiKeyTestResponse,
  AudioDevicesResponse,
  AudioTranscribeResponse,
  BootstrapStyleRequest,
  BootstrapStyleResponse,
  ContextPackExportResponse,
  ContextPackImportRequest,
  ContextPackImportResponse,
  DaemonStatusPayload,
  DictionaryBulkImportRequest,
  DictionaryBulkImportResponse,
  DictionaryCreateRequest,
  DictionaryItem,
  DictionaryListResponse,
  DictionaryUpdateRequest,
  HealthResponse,
  HistoryClearResponse,
  HistoryDeleteResponse,
  HistoryEntry,
  HistoryListResponse,
  HistoryPruneResponse,
  HistoryRepasteRequest,
  HistoryRepasteResponse,
  HistoryRetransformRequest,
  HistoryRetransformResponse,
  InsightsResponse,
  MobileRemoteMicPushRequest,
  MobileRemoteMicPushResponse,
  PairingInfo,
  PairingVerifyResponse,
  PhraseCoachingResponse,
  PhraseCoachingStatus,
  ScratchpadCreateRequest,
  ScratchpadListResponse,
  ScratchpadNote,
  ScratchpadTransformRequest,
  ScratchpadTransformResponse,
  ScratchpadUpdateRequest,
  SettingsMap,
  SnippetBulkImportRequest,
  SnippetBulkImportResponse,
  SnippetCreateRequest,
  SnippetItem,
  SnippetListResponse,
  SnippetUpdateRequest,
  StyleModeCreateRequest,
  StyleModeItem,
  StyleModeListResponse,
  StyleModeUpdateRequest,
  TransformCreateRequest,
  TransformItem,
  TransformListResponse,
  TransformPreviewRequest,
  TransformPreviewResponse,
  TransformUpdateRequest,
  WeeklyDigestResponse,
  WisprImportApplyRequest,
  WisprImportApplyResponse,
  WisprImportPreviewRequest,
  WisprImportPreviewResponse,
} from '../types/api';

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '');

export class ApiRequestError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = 'ApiRequestError';
    this.status = status;
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {}),
    },
    ...init,
  });

  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const body = (await response.json()) as { detail?: string };
      if (body?.detail) {
        detail = body.detail;
      }
    } catch {
      // ignore non-JSON error body
    }
    throw new ApiRequestError(detail, response.status);
  }

  return (await response.json()) as T;
}

export function resolveWsUrl(): string {
  const configured = import.meta.env.VITE_WS_URL as string | undefined;
  if (configured) {
    return configured;
  }
  if (API_BASE) {
    return `${API_BASE.replace(/^http/i, 'ws')}/ws`;
  }
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${protocol}//${window.location.host}/ws`;
}

export const api = {
  getHealth: () => requestJson<HealthResponse>('/api/health'),
  getStatus: () => requestJson<DaemonStatusPayload>('/api/status'),
  getSettings: () => requestJson<SettingsMap>('/api/settings'),
  patchSettings: (updates: Partial<SettingsMap>) =>
    requestJson<{ updated_keys: string[]; settings: SettingsMap; reloaded?: Record<string, boolean> }>(
      '/api/settings',
      {
        method: 'PATCH',
        body: JSON.stringify(updates),
      },
    ),
  previewSound: (payload: {
    preset: 'crisp_glass' | 'warm_marimba' | 'minimal_pop';
    kind?: 'start' | 'stop' | 'complete' | 'cancel' | 'error';
    volume?: number;
  }) =>
    requestJson<{ ok: boolean; preset: string; kind: string; volume: number }>('/api/sounds/preview', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getAudioDevices: () => requestJson<AudioDevicesResponse>('/api/audio/devices'),
  testApiKey: (payload: { provider: 'groq' | 'grok' | 'gemini' | 'openai'; api_key?: string }) =>
    requestJson<ApiKeyTestResponse>('/api/settings/test-api-key', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  pruneHistory: (retentionDays?: number) =>
    requestJson<HistoryPruneResponse>('/api/history/prune', {
      method: 'POST',
      body: JSON.stringify(retentionDays !== undefined ? { retention_days: retentionDays } : {}),
    }),
  getInsights: (days = 140) => {
    const tzOffset = -new Date().getTimezoneOffset();
    return requestJson<InsightsResponse>(
      `/api/insights?days=${encodeURIComponent(String(days))}&tz_offset_minutes=${encodeURIComponent(String(tzOffset))}`,
    );
  },
  getWeeklyDigest: () => {
    const tzOffset = -new Date().getTimezoneOffset();
    return requestJson<WeeklyDigestResponse>(
      `/api/insights/weekly-digest?tz_offset_minutes=${encodeURIComponent(String(tzOffset))}`,
    );
  },
  dismissWeeklyDigest: () =>
    requestJson<{ dismissed_week: string }>('/api/insights/weekly-digest/dismiss', {
      method: 'POST',
    }),
  getPhraseCoaching: (days = 30) => {
    const tzOffset = -new Date().getTimezoneOffset();
    return requestJson<PhraseCoachingResponse>(
      `/api/insights/phrase-coaching?days=${encodeURIComponent(String(days))}&tz_offset_minutes=${encodeURIComponent(String(tzOffset))}`,
    );
  },
  updatePhraseCoachingStatus: (payload: {
    phrase_key: string;
    spoken_phrase: string;
    recommended_phrase: string;
    status?: PhraseCoachingStatus;
    pinned?: boolean;
    promoted_to_dict?: boolean;
  }) =>
    requestJson<{
      phrase_key: string;
      status: PhraseCoachingStatus;
      pinned: boolean;
      promoted_to_dict: boolean;
    }>('/api/insights/phrase-coaching/status', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  promotePhraseToDictionary: (payload: {
    phrase_key: string;
    spoken_phrase: string;
    recommended_phrase: string;
    scope?: string;
  }) =>
    requestJson<{
      phrase_key: string;
      promoted_to_dict: boolean;
      created: boolean;
    }>('/api/insights/phrase-coaching/promote', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getHistory: (params?: {
    q?: string;
    category?: string;
    app_name?: string;
    source_device?: string;
    intent?: string;
    transform_used?: string;
    limit?: number;
    offset?: number;
  }) => {
    const search = new URLSearchParams();
    if (params?.q) search.set('q', params.q);
    if (params?.category) search.set('category', params.category);
    if (params?.app_name) search.set('app_name', params.app_name);
    if (params?.source_device) search.set('source_device', params.source_device);
    if (params?.intent) search.set('intent', params.intent);
    if (params?.transform_used) search.set('transform_used', params.transform_used);
    if (params?.limit !== undefined) search.set('limit', String(params.limit));
    if (params?.offset !== undefined) search.set('offset', String(params.offset));
    const qs = search.toString();
    return requestJson<HistoryListResponse>(`/api/history${qs ? `?${qs}` : ''}`);
  },
  deleteHistoryEntry: (id: number) =>
    requestJson<HistoryDeleteResponse>(`/api/history/${encodeURIComponent(String(id))}`, {
      method: 'DELETE',
    }),
  clearHistory: () =>
    requestJson<HistoryClearResponse>('/api/history', {
      method: 'DELETE',
    }),
  retransformHistoryEntry: (id: number, payload: HistoryRetransformRequest) =>
    requestJson<HistoryRetransformResponse>(
      `/api/history/${encodeURIComponent(String(id))}/retransform`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
    ),
  repasteHistoryEntry: (id: number, payload?: HistoryRepasteRequest) =>
    requestJson<HistoryRepasteResponse>(
      `/api/history/${encodeURIComponent(String(id))}/repaste`,
      {
        method: 'POST',
        body: JSON.stringify(payload ?? { mode: 'paste' }),
      },
    ),
  getModes: (params?: { category?: string; enabled?: boolean }) => {
    const search = new URLSearchParams();
    if (params?.category) search.set('category', params.category);
    if (params?.enabled !== undefined) search.set('enabled', String(params.enabled));
    const qs = search.toString();
    return requestJson<StyleModeListResponse>(`/api/modes${qs ? `?${qs}` : ''}`);
  },
  createMode: (payload: StyleModeCreateRequest) =>
    requestJson<StyleModeItem>('/api/modes', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateMode: (id: number, payload: StyleModeUpdateRequest) =>
    requestJson<StyleModeItem>(`/api/modes/${encodeURIComponent(String(id))}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  deleteMode: (id: number) =>
    requestJson<{ deleted: boolean; id: number }>(`/api/modes/${encodeURIComponent(String(id))}`, {
      method: 'DELETE',
    }),
  getTransforms: (params?: { enabled?: boolean }) => {
    const search = new URLSearchParams();
    if (params?.enabled !== undefined) search.set('enabled', String(params.enabled));
    const qs = search.toString();
    return requestJson<TransformListResponse>(`/api/transforms${qs ? `?${qs}` : ''}`);
  },
  createTransform: (payload: TransformCreateRequest) =>
    requestJson<TransformItem>('/api/transforms', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateTransform: (id: number, payload: TransformUpdateRequest) =>
    requestJson<TransformItem>(`/api/transforms/${encodeURIComponent(String(id))}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  deleteTransform: (id: number) =>
    requestJson<{ deleted: boolean; id: number }>(
      `/api/transforms/${encodeURIComponent(String(id))}`,
      {
        method: 'DELETE',
      },
    ),
  previewTransform: (payload: TransformPreviewRequest) =>
    requestJson<TransformPreviewResponse>('/api/transforms/preview', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getDictionary: (params?: { scope?: string; q?: string; auto_learned?: boolean }) => {
    const search = new URLSearchParams();
    if (params?.scope) search.set('scope', params.scope);
    if (params?.q) search.set('q', params.q);
    if (params?.auto_learned !== undefined) search.set('auto_learned', String(params.auto_learned));
    const qs = search.toString();
    return requestJson<DictionaryListResponse>(`/api/dictionary${qs ? `?${qs}` : ''}`);
  },
  createDictionaryItem: (payload: DictionaryCreateRequest) =>
    requestJson<DictionaryItem>('/api/dictionary', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateDictionaryItem: (id: number, payload: DictionaryUpdateRequest) =>
    requestJson<DictionaryItem>(`/api/dictionary/${encodeURIComponent(String(id))}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  deleteDictionaryItem: (id: number) =>
    requestJson<{ deleted: boolean; id: number }>(`/api/dictionary/${encodeURIComponent(String(id))}`, {
      method: 'DELETE',
    }),
  bulkImportDictionary: (payload: DictionaryBulkImportRequest) =>
    requestJson<DictionaryBulkImportResponse>('/api/dictionary/bulk', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getSnippets: (params?: { scope?: string; q?: string }) => {
    const search = new URLSearchParams();
    if (params?.scope) search.set('scope', params.scope);
    if (params?.q) search.set('q', params.q);
    const qs = search.toString();
    return requestJson<SnippetListResponse>(`/api/snippets${qs ? `?${qs}` : ''}`);
  },
  createSnippet: (payload: SnippetCreateRequest) =>
    requestJson<SnippetItem>('/api/snippets', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateSnippet: (id: number, payload: SnippetUpdateRequest) =>
    requestJson<SnippetItem>(`/api/snippets/${encodeURIComponent(String(id))}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  deleteSnippet: (id: number) =>
    requestJson<{ deleted: boolean; id: number }>(`/api/snippets/${encodeURIComponent(String(id))}`, {
      method: 'DELETE',
    }),
  bulkImportSnippets: (payload: SnippetBulkImportRequest) =>
    requestJson<SnippetBulkImportResponse>('/api/snippets/bulk', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getScratchpad: (params?: { q?: string; pinned?: boolean }) => {
    const search = new URLSearchParams();
    if (params?.q) search.set('q', params.q);
    if (params?.pinned !== undefined) search.set('pinned', String(params.pinned));
    const qs = search.toString();
    return requestJson<ScratchpadListResponse>(`/api/scratchpad${qs ? `?${qs}` : ''}`);
  },
  createScratchpadNote: (payload: ScratchpadCreateRequest) =>
    requestJson<ScratchpadNote>('/api/scratchpad', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateScratchpadNote: (id: number, payload: ScratchpadUpdateRequest) =>
    requestJson<ScratchpadNote>(`/api/scratchpad/${encodeURIComponent(String(id))}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  deleteScratchpadNote: (id: number) =>
    requestJson<{ deleted: boolean; id: number }>(`/api/scratchpad/${encodeURIComponent(String(id))}`, {
      method: 'DELETE',
    }),
  transformScratchpadNote: (id: number, payload?: ScratchpadTransformRequest) =>
    requestJson<ScratchpadTransformResponse>(
      `/api/scratchpad/${encodeURIComponent(String(id))}/transform`,
      {
        method: 'POST',
        body: JSON.stringify(payload ?? {}),
      },
    ),
  previewWisprImport: (payload?: WisprImportPreviewRequest) =>
    requestJson<WisprImportPreviewResponse>('/api/import/wispr/preview', {
      method: 'POST',
      body: JSON.stringify(payload ?? {}),
    }),
  applyWisprImport: (payload: WisprImportApplyRequest) =>
    requestJson<WisprImportApplyResponse>('/api/import/wispr/apply', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  bootstrapStyle: (payload: BootstrapStyleRequest) =>
    requestJson<BootstrapStyleResponse>('/api/import/bootstrap-style', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  exportContextPack: (params?: {
    scope?: 'all' | 'personal' | 'shared';
    include_modes?: boolean;
    include_transforms?: boolean;
    name?: string;
  }) => {
    const search = new URLSearchParams();
    if (params?.scope) search.set('scope', params.scope);
    if (params?.include_modes !== undefined) search.set('include_modes', String(params.include_modes));
    if (params?.include_transforms !== undefined) {
      search.set('include_transforms', String(params.include_transforms));
    }
    if (params?.name) search.set('name', params.name);
    const qs = search.toString();
    return requestJson<ContextPackExportResponse>(`/api/context-pack/export${qs ? `?${qs}` : ''}`);
  },
  importContextPack: (payload: ContextPackImportRequest) =>
    requestJson<ContextPackImportResponse>('/api/context-pack/import', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getPairing: (frontendPort?: number, baseOverride?: string) => {
    const qs =
      typeof frontendPort === 'number' && frontendPort > 0
        ? `?frontend_port=${encodeURIComponent(String(frontendPort))}`
        : '';
    const base = baseOverride ? baseOverride.replace(/\/$/, '') : API_BASE;
    return fetch(`${base}/api/pairing${qs}`).then(async (res) => {
      if (!res.ok) throw new ApiRequestError(`HTTP ${res.status}`, res.status);
      return (await res.json()) as PairingInfo;
    });
  },
  refreshPairing: (frontendPort?: number, baseOverride?: string) => {
    const qs =
      typeof frontendPort === 'number' && frontendPort > 0
        ? `?frontend_port=${encodeURIComponent(String(frontendPort))}`
        : '';
    const base = baseOverride ? baseOverride.replace(/\/$/, '') : API_BASE;
    return fetch(`${base}/api/pairing/refresh${qs}`, { method: 'POST' }).then(async (res) => {
      if (!res.ok) throw new ApiRequestError(`HTTP ${res.status}`, res.status);
      return (await res.json()) as PairingInfo;
    });
  },
  verifyPairing: (params: { pair?: string; token?: string }, baseOverride?: string) => {
    const search = new URLSearchParams();
    if (params.pair) search.set('pair', params.pair);
    if (params.token) search.set('token', params.token);
    const qs = search.toString();
    const base = baseOverride ? baseOverride.replace(/\/$/, '') : API_BASE;
    return fetch(`${base}/api/pairing/verify${qs ? `?${qs}` : ''}`).then(async (res) => {
      if (!res.ok) throw new ApiRequestError(`HTTP ${res.status}`, res.status);
      return (await res.json()) as PairingVerifyResponse;
    });
  },
  transcribeAudio: async (formData: FormData, baseOverride?: string): Promise<AudioTranscribeResponse> => {
    const base = baseOverride ? baseOverride.replace(/\/$/, '') : API_BASE;
    const response = await fetch(`${base}/api/audio/transcribe`, {
      method: 'POST',
      body: formData,
    });
    if (!response.ok) {
      let detail = `HTTP ${response.status}`;
      try {
        const body = (await response.json()) as { detail?: string };
        if (body?.detail) detail = body.detail;
      } catch {
        // ignore
      }
      throw new ApiRequestError(detail, response.status);
    }
    return (await response.json()) as AudioTranscribeResponse;
  },
  pushMobileTranscript: async (
    payload: MobileRemoteMicPushRequest,
    baseOverride?: string,
  ): Promise<MobileRemoteMicPushResponse> => {
    const base = baseOverride ? baseOverride.replace(/\/$/, '') : API_BASE;
    const response = await fetch(`${base}/api/mobile/push`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!response.ok) {
      let detail = `HTTP ${response.status}`;
      try {
        const body = (await response.json()) as { detail?: string };
        if (body?.detail) detail = body.detail;
      } catch {
        // ignore
      }
      throw new ApiRequestError(detail, response.status);
    }
    return (await response.json()) as MobileRemoteMicPushResponse;
  },
  startDictation: (payload?: { pending_transform?: string; context_badge?: string }) =>
    requestJson<{ started: boolean; status: DaemonStatusPayload }>('/api/dictation/start', {
      method: 'POST',
      body: JSON.stringify(payload ?? {}),
    }),
  stopDictation: (payload?: {
    raw_text?: string;
    app_name?: string;
    window_title?: string;
    category?: string;
    mode_name?: string;
    transform_name?: string;
    source_device?: string;
    duration_ms?: number;
  }) =>
    requestJson<{ stopped: boolean; status: DaemonStatusPayload; entry?: HistoryEntry | null }>(
      '/api/dictation/stop',
      {
        method: 'POST',
        body: JSON.stringify(payload ?? {}),
      },
    ),
  cancelDictation: () =>
    requestJson<{ cancelled: boolean; status: DaemonStatusPayload }>('/api/dictation/cancel', {
      method: 'POST',
    }),
};
