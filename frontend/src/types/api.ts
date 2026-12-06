export type DaemonStatus = 'idle' | 'recording' | 'processing';
export type ConnectionState = 'connecting' | 'connected' | 'reconnecting' | 'disconnected';
export type ThemePreference = 'light' | 'dark' | 'system';

export interface HealthResponse {
  status: string;
  app_name: string;
  version: string;
  database: {
    status: string;
    path: string;
    tables: Record<string, number>;
  };
  defaults: {
    app_name: string;
    hotkey: string;
    hotkey_mode: string;
    languages: string[];
    engine: string;
    local_whisper_model: string;
    theme: string;
    show_flow_bar: boolean;
    mute_audio_while_dictating: boolean;
    privacy_blocklist_count: number;
  };
}

export interface HistoryEntry {
  id: number;
  raw_text: string;
  cleaned_text: string;
  app_name: string;
  window_title: string;
  category: string;
  mode_name: string;
  transform_used: string;
  intent: string;
  engine: string;
  language: string;
  word_count: number;
  duration_ms: number;
  latency_ms: number;
  source_device: string;
  fixes_count: number;
  dict_fixes_count: number;
  created_at: string;
}

export interface DaemonStatusPayload {
  status: DaemonStatus;
  context_badge: string;
  audio_levels: number[];
  pending_transform: string | null;
  engine: string;
  configured_engine: string;
  local_whisper_model: string;
  local_only_mode: boolean;
  context_awareness: boolean;
  languages: string[];
  hotkey: string;
  hotkey_mode: string;
  theme: string;
  auto_apply_transform?: string;
  usage_tier: 'unlimited';
  connected_clients: number;
  coordinator_attached: boolean;
  last_dictation: HistoryEntry | null;
  updated_at: string;
}

export interface SettingsMap {
  app_name?: string;
  hotkey?: string;
  hotkey_mode?: string;
  languages?: string[];
  engine?: string;
  cleanup_engine?: string;
  local_whisper_model?: string;
  microphone_device?: string;
  theme?: string;
  ui_zoom?: number;
  history_retention_days?: number;
  groq_api_key?: string;
  grok_api_key?: string;
  gemini_api_key?: string;
  openai_api_key?: string;
  privacy_blocklist?: string[];
  launch_at_login?: boolean;
  show_flow_bar?: boolean;
  notification_sounds?: boolean;
  sound_preset?: 'crisp_glass' | 'warm_marimba' | 'minimal_pop';
  sound_volume?: number;
  mute_audio_while_dictating?: boolean;
  context_awareness?: boolean;
  local_only_mode?: boolean;
  filler_removal?: boolean;
  self_correction_cleanup?: boolean;
  smart_layout?: boolean;
  select_and_speak?: boolean;
  quiet_room_boost?: boolean;
  restore_clipboard?: boolean;
  auto_apply_transform?: string;
  [key: string]: unknown;
}

export interface PairingInfo {
  app_name: string;
  lan_ip: string;
  api_port: number;
  frontend_port: number;
  api_url: string;
  ws_url: string;
  companion_url: string;
  pair_url?: string;
  token: string;
  created_at: string;
  qr_payload: string;
  qr_data_url: string;
  connected_clients: number;
}

export interface PairingVerifyResponse {
  app_name: string;
  valid: boolean;
  token_supplied: boolean;
  lan_ip: string;
  api_url: string;
  ws_url: string;
  languages: string[];
  engine: string;
  local_only_mode: boolean;
  connected_clients: number;
}

export type DesktopAction = 'none' | 'clipboard' | 'paste';

export interface DesktopDeliveryInfo {
  requested: DesktopAction;
  method_used: string;
  delivered: boolean;
}

export interface AudioTranscribeResponse {
  raw_text: string;
  cleaned_text: string;
  intent: string;
  engine: string;
  language: string;
  duration_ms: number;
  latency_ms: number;
  fixes_count: number;
  dict_fixes_count: number;
  transform_used: string;
  snippet_triggered: string;
  fallback_used: boolean;
  entry: HistoryEntry | null;
  desktop_delivery?: DesktopDeliveryInfo;
  token_verified?: boolean | null;
}

export interface MobileRemoteMicPushRequest {
  raw_text: string;
  cleaned_text?: string | null;
  source_device?: string;
  app_name?: string;
  window_title?: string;
  category?: string;
  mode_name?: string;
  transform_name?: string | null;
  language?: string;
  engine?: string;
  duration_ms?: number;
  latency_ms?: number;
  desktop_action?: DesktopAction;
  skip_cleanup?: boolean;
  save_history?: boolean;
  force_local?: boolean;
  pairing_token?: string | null;
  require_valid_token?: boolean;
}

export interface MobileRemoteMicPushResponse {
  ok: boolean;
  raw_text: string;
  cleaned_text: string;
  intent: string;
  engine: string;
  language: string;
  fixes_count: number;
  dict_fixes_count: number;
  transform_used: string;
  entry: HistoryEntry | null;
  desktop_delivery: DesktopDeliveryInfo;
  token_verified: boolean | null;
  forced_local: boolean;
}

export interface HistoryFacets {
  categories: string[];
  apps: string[];
  intents: string[];
  source_devices: string[];
  transforms: string[];
}

export interface HistoryListResponse {
  items: HistoryEntry[];
  total: number;
  limit: number;
  offset: number;
  facets?: HistoryFacets;
}

export interface HistoryDeleteResponse {
  deleted: boolean;
  id: number;
}

export interface HistoryClearResponse {
  deleted: number;
}

export interface HistoryRetransformRequest {
  transform_name?: string | null;
  mode_name?: string | null;
  persist?: boolean;
}

export interface HistoryRetransformResponse {
  entry: HistoryEntry;
  previous_cleaned_text: string;
  previous_transform_used: string;
  forced_local: boolean;
  persisted: boolean;
}

export interface HistoryRepasteRequest {
  mode?: 'clipboard' | 'paste';
}

export interface HistoryRepasteResponse {
  ok: boolean;
  id: number;
  mode: 'clipboard' | 'paste';
  method_used: string;
  text: string;
  char_count: number;
}

export interface TransformItem {
  id: number;
  name: string;
  hotkey: string;
  description: string;
  system_prompt: string;
  is_default: boolean;
  enabled: boolean;
  created_at?: string;
}

export interface TransformListResponse {
  items: TransformItem[];
  total: number;
}

export interface TransformCreateRequest {
  name: string;
  hotkey?: string;
  description?: string;
  system_prompt: string;
  enabled?: boolean;
}

export type TransformUpdateRequest = Partial<TransformCreateRequest>;

export interface TransformPreviewRequest {
  text: string;
  transform_id?: number;
  transform_name?: string | null;
  system_prompt?: string | null;
  mode_name?: string | null;
  app_name?: string;
  window_title?: string;
  force_local?: boolean;
}

export interface TransformPreviewResponse {
  raw_text: string;
  cleaned_text: string;
  transform_used: string;
  mode_used: string;
  used_llm: boolean;
  forced_local: boolean;
  privacy_blocked: boolean;
  fixes_count: number;
  dict_fixes_count: number;
  preview_note: string;
}

export interface StyleModeItem {
  id: number;
  name: string;
  category: string;
  app_match: string;
  tone: string;
  system_prompt: string;
  local_only: boolean;
  enabled: boolean;
}

export interface StyleModeListResponse {
  items: StyleModeItem[];
  total: number;
}

export interface StyleModeCreateRequest {
  name: string;
  category: string;
  app_match?: string;
  tone?: string;
  system_prompt?: string;
  local_only?: boolean;
  enabled?: boolean;
}

export type StyleModeUpdateRequest = Partial<StyleModeCreateRequest>;

export interface DictionaryItem {
  id: number;
  spoken_alias: string;
  canonical: string;
  scope: 'personal' | 'shared' | string;
  auto_learned: boolean;
  created_at: string;
}

export interface DictionaryListResponse {
  items: DictionaryItem[];
  total: number;
}

export interface DictionaryCreateRequest {
  spoken_alias: string;
  canonical: string;
  scope?: 'personal' | 'shared';
  auto_learned?: boolean;
}

export interface DictionaryUpdateRequest {
  spoken_alias?: string;
  canonical?: string;
  scope?: 'personal' | 'shared';
  auto_learned?: boolean;
}

export interface DictionaryBulkImportRequest {
  items?: DictionaryCreateRequest[];
  raw_text?: string | null;
  format?: 'auto' | 'csv' | 'json' | 'lines';
  default_scope?: 'personal' | 'shared';
  auto_learned?: boolean;
  dry_run?: boolean;
}

export interface DictionaryBulkPreviewItem {
  spoken_alias: string;
  canonical: string;
  scope: 'personal' | 'shared' | string;
  auto_learned: boolean;
  duplicate: boolean;
}

export interface DictionaryBulkImportResponse {
  dry_run: boolean;
  parsed_count: number;
  imported: number;
  skipped_duplicates: number;
  skipped_invalid: number;
  items: DictionaryItem[];
  preview_items: DictionaryBulkPreviewItem[];
  warnings: string[];
}

export interface SnippetItem {
  id: number;
  trigger_phrase: string;
  content: string;
  scope: 'personal' | 'shared' | string;
  created_at: string;
}

export interface SnippetListResponse {
  items: SnippetItem[];
  total: number;
}

export interface SnippetCreateRequest {
  trigger_phrase: string;
  content: string;
  scope?: 'personal' | 'shared';
}

export interface SnippetUpdateRequest {
  trigger_phrase?: string;
  content?: string;
  scope?: 'personal' | 'shared';
}

export interface SnippetBulkImportRequest {
  items?: SnippetCreateRequest[];
  raw_text?: string | null;
  format?: 'auto' | 'csv' | 'json' | 'lines';
  default_scope?: 'personal' | 'shared';
  dry_run?: boolean;
}

export interface SnippetBulkPreviewItem {
  trigger_phrase: string;
  content: string;
  scope: 'personal' | 'shared' | string;
  duplicate: boolean;
}

export interface SnippetBulkImportResponse {
  dry_run: boolean;
  parsed_count: number;
  imported: number;
  skipped_duplicates: number;
  skipped_invalid: number;
  items: SnippetItem[];
  preview_items: SnippetBulkPreviewItem[];
  warnings: string[];
}

export interface ScratchpadNote {
  id: number;
  title: string;
  content: string;
  pinned: boolean;
  created_at: string;
  updated_at: string;
}

export interface ScratchpadListResponse {
  items: ScratchpadNote[];
  total: number;
}

export interface ScratchpadCreateRequest {
  title?: string;
  content: string;
  pinned?: boolean;
}

export interface ScratchpadUpdateRequest {
  title?: string;
  content?: string;
  pinned?: boolean;
}

export interface ScratchpadTransformRequest {
  transform_name?: string;
  mode_name?: string | null;
  persist?: boolean;
  force_local?: boolean;
}

export interface ScratchpadTransformResponse {
  note: ScratchpadNote;
  original_content: string;
  transformed_content: string;
  transform_used: string;
  used_llm: boolean;
  forced_local: boolean;
  persisted: boolean;
}

export interface WisprCategoryPreview {
  total_found: number;
  new_count: number;
  duplicate_count: number;
  samples: Array<Record<string, unknown>>;
}

export interface WisprConfigSummary {
  config_loaded: boolean;
  languages: string[];
  personalization_styles: Record<string, unknown>;
  auto_polish_after_dictation: boolean | null;
}

export interface WisprImportPreviewRequest {
  wispr_dir?: string | null;
  db_path?: string | null;
  config_path?: string | null;
  max_history?: number;
}

export interface WisprImportPreviewResponse {
  detected: boolean;
  status: 'ready' | 'not_found' | string;
  message: string;
  read_only: boolean;
  wispr_dir: string;
  db_path: string;
  config_path: string;
  tables_found: string[];
  categories: {
    dictionary: WisprCategoryPreview;
    snippets: WisprCategoryPreview;
    transforms: WisprCategoryPreview;
    scratchpad: WisprCategoryPreview;
    history: WisprCategoryPreview;
  };
  config_summary: WisprConfigSummary;
  warnings: string[];
}

export interface WisprImportApplyRequest {
  wispr_dir?: string | null;
  db_path?: string | null;
  config_path?: string | null;
  include_dictionary?: boolean;
  include_snippets?: boolean;
  include_transforms?: boolean;
  include_scratchpad?: boolean;
  include_history?: boolean;
  max_history?: number;
}

export interface WisprImportApplyResponse {
  ok: boolean;
  read_only: boolean;
  imported: {
    dictionary: number;
    snippets: number;
    transforms: number;
    scratchpad: number;
    history: number;
  };
  skipped_duplicates: {
    dictionary: number;
    snippets: number;
    transforms: number;
    scratchpad: number;
    history: number;
  };
  total_imported: number;
  total_skipped: number;
  warnings: string[];
}

export interface BootstrapStyleRequest {
  samples_text: string;
  target_category?: string;
  mode_name?: string | null;
  apply_dictionary?: boolean;
  apply_mode?: boolean;
}

export interface BootstrapStyleSampleStats {
  word_count: number;
  sentence_count: number;
  avg_sentence_words: number;
  british_english: boolean;
  urdu_script: boolean;
}

export interface BootstrapDictionaryCandidate {
  spoken_alias: string;
  canonical: string;
  scope: 'personal' | 'shared' | string;
  auto_learned: boolean;
  occurrences: number;
  already_exists: boolean;
}

export interface BootstrapSnippetCandidate {
  trigger_phrase: string;
  content: string;
  already_exists: boolean;
}

export interface BootstrapStyleResponse {
  sample_stats: BootstrapStyleSampleStats;
  recommended_category: string;
  recommended_tone: string;
  suggested_system_prompt: string;
  dictionary_candidates: BootstrapDictionaryCandidate[];
  snippet_candidates: BootstrapSnippetCandidate[];
  applied_dictionary_count: number;
  applied_mode: StyleModeItem | null;
}

export interface ContextPackDictionaryEntry {
  spoken_alias: string;
  canonical: string;
  scope: 'personal' | 'shared' | string;
  auto_learned: boolean;
}

export interface ContextPackSnippetEntry {
  trigger_phrase: string;
  content: string;
  scope: 'personal' | 'shared' | string;
}

export interface ContextPackModeEntry {
  name: string;
  category: string;
  app_match: string;
  tone: string;
  system_prompt: string;
  local_only: boolean;
  enabled: boolean;
}

export interface ContextPackTransformEntry {
  name: string;
  hotkey: string;
  description: string;
  system_prompt: string;
  is_default: boolean;
  enabled: boolean;
}

export interface ContextPackExportResponse {
  schema_version: number;
  app: string;
  name: string;
  exported_at: string;
  scope: 'all' | 'personal' | 'shared' | string;
  dictionary: ContextPackDictionaryEntry[];
  snippets: ContextPackSnippetEntry[];
  modes: ContextPackModeEntry[];
  transforms: ContextPackTransformEntry[];
}

export interface ContextPackImportRequest {
  dictionary?: Array<Partial<ContextPackDictionaryEntry> & Record<string, unknown>>;
  snippets?: Array<Partial<ContextPackSnippetEntry> & Record<string, unknown>>;
  modes?: Array<Partial<ContextPackModeEntry> & Record<string, unknown>>;
  transforms?: Array<Partial<ContextPackTransformEntry> & Record<string, unknown>>;
  overwrite_existing?: boolean;
  include_dictionary?: boolean;
  include_snippets?: boolean;
  include_modes?: boolean;
  include_transforms?: boolean;
}

export interface ContextPackImportResponse {
  ok: boolean;
  imported: {
    dictionary: number;
    snippets: number;
    modes: number;
    transforms: number;
  };
  updated: {
    dictionary: number;
    snippets: number;
    modes: number;
    transforms: number;
  };
  skipped_duplicates: {
    dictionary: number;
    snippets: number;
    modes: number;
    transforms: number;
  };
  total_imported: number;
  total_updated: number;
  total_skipped: number;
  warnings: string[];
}

export interface InsightsCategoryItem {
  category: string;
  count: number;
  words: number;
  percent: number;
}

export interface InsightsDailyActivity {
  date: string;
  words: number;
  count: number;
}

export interface VoiceProfileStat {
  value: string | null;
  count: number;
}

export interface VoiceProfileCorrectionStat {
  value: string | null;
  from_word: string | null;
  to_word: string | null;
  count: number;
  source?: 'dictionary' | 'locale_spelling' | 'speech_habit' | null;
}

export interface VoiceProfilePeakTimeStat {
  value: string | null;
  hour: number | null;
  period_label: string | null;
  words: number;
  count: number;
  hourly_words: number[];
}

export interface LocalVoiceProfile {
  has_data: boolean;
  catchphrase: VoiceProfileStat;
  most_used_word: VoiceProfileStat;
  most_corrected_word: VoiceProfileCorrectionStat;
  peak_flow_time: VoiceProfilePeakTimeStat;
}

export interface InsightsResponse {
  usage_tier: 'unlimited';
  total_words: number;
  total_dictations: number;
  today_words: number;
  today_dictations: number;
  average_wpm: number;
  total_fixes: number;
  total_dict_fixes: number;
  dictionary_count: number;
  snippets_count: number;
  scratchpad_count: number;
  current_streak_days: number;
  longest_streak_days: number;
  device_split: {
    desktop_words: number;
    mobile_words: number;
    other_words: number;
    desktop_count: number;
    mobile_count: number;
    other_count: number;
    desktop_percent: number;
    mobile_percent: number;
  };
  category_breakdown: InsightsCategoryItem[];
  desktop_category_breakdown: InsightsCategoryItem[];
  daily_activity: InsightsDailyActivity[];
  voice_profile: LocalVoiceProfile;
}

export interface WeeklyDigestFiller {
  word: string;
  count: number;
}

export interface WeeklyDigestExample {
  statement: string;
  recommendation: string;
  rationale: string;
  fix_category?: 'filler_cleanup' | 'locale_spelling' | 'clarity_rewrite';
}

export interface WeeklyDigestWindow {
  dictations: number;
  words: number;
  avg_wpm: number;
  fixes: number;
  habit_fixes?: number;
  system_fixes?: number;
  fixes_per_dictation: number;
  vocab_diversity_pct: number;
  top_fillers: WeeklyDigestFiller[];
  examples: WeeklyDigestExample[];
}

export interface WeeklyDigestResponse {
  week_id: string;
  period_label: string;
  has_data: boolean;
  should_prompt: boolean;
  current: WeeklyDigestWindow;
  previous: WeeklyDigestWindow;
  wpm_delta: number | null;
  fixes_delta: number | null;
  strengths: string[];
  improvements: string[];
  drills: string[];
}

export type PhraseCoachingCategory =
  | 'word_choice'
  | 'conciseness'
  | 'grammar_flow'
  | 'filler'
  | 'locale';

export type PhraseCoachingTrend = 'new' | 'rising' | 'improving' | 'steady';
export type PhraseCoachingStatus = 'active' | 'mastered' | 'ignored';

export interface PhraseCoachingExample {
  history_id: number;
  statement: string;
  recommendation: string;
  app_category: string;
  created_at: string;
}

export interface PhraseCoachingItem {
  phrase_key: string;
  spoken_phrase: string;
  recommended_phrase: string;
  category: PhraseCoachingCategory;
  total_count: number;
  current_7d_count: number;
  previous_7d_count: number;
  trend: PhraseCoachingTrend;
  status: PhraseCoachingStatus;
  auto_mastered: boolean;
  pinned: boolean;
  promoted_to_dict: boolean;
  last_seen_at: string;
  examples: PhraseCoachingExample[];
}

export interface PhraseCoachingFocusSwap {
  phrase_key: string;
  spoken_phrase: string;
  recommended_phrase: string;
  category: PhraseCoachingCategory;
  current_7d_count: number;
  total_count: number;
  pinned: boolean;
}

export interface PhraseCoachingResponse {
  days: number;
  total_active: number;
  total_mastered: number;
  total_ignored: number;
  focus_swaps: PhraseCoachingFocusSwap[];
  items: PhraseCoachingItem[];
}

export interface WsEventMessage {
  type:
    | 'status_snapshot'
    | 'daemon_status'
    | 'audio_levels'
    | 'dictation_completed'
    | 'remote_mic_delivered'
    | 'remote_mic_ack'
    | 'settings_updated'
    | 'data_changed'
    | 'pong'
    | 'error';
  timestamp: string;
  payload: Record<string, unknown>;
}

export interface AudioDevice {
  index: number;
  name: string;
  channels: number;
  default_samplerate: number;
  is_default: boolean;
}

export interface AudioDevicesResponse {
  devices: AudioDevice[];
  total: number;
}

export interface ApiKeyTestResponse {
  ok: boolean;
  provider: 'groq' | 'grok' | 'gemini' | 'openai';
  configured: boolean;
  blocked_by_local_only: boolean;
  status_code: number | null;
  latency_ms: number;
  masked_key: string;
  message: string;
}

export interface HistoryPruneResponse {
  deleted: number;
  retention_days: number;
  message: string;
}
