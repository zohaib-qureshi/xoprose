"""Pydantic request and response schemas for the XoProse local HTTP + WebSocket API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


DaemonStatusType = Literal["idle", "recording", "processing"]
ThemeType = Literal["light", "dark", "system"]
EngineType = Literal["hybrid", "local", "groq", "grok", "gemini", "openai"]
HotkeyModeType = Literal["push_to_talk", "toggle", "hybrid"]
ScopeType = Literal["personal", "shared"]
SoundPresetType = Literal["crisp_glass", "warm_marimba", "minimal_pop"]
SoundKindType = Literal["start", "stop", "complete", "cancel", "error"]


class SoundPreviewRequest(BaseModel):
    preset: SoundPresetType = "crisp_glass"
    kind: SoundKindType = "start"
    volume: float = Field(default=0.7, ge=0.0, le=1.0)


class DictationStartRequest(BaseModel):
    pending_transform: str | None = None
    context_badge: str | None = None


class DictationStopRequest(BaseModel):
    raw_text: str | None = None
    source_device: str = "desktop"
    app_name: str = ""
    window_title: str = ""
    category: str = "Other"
    mode_name: str = ""
    transform_name: str | None = None
    duration_ms: int = Field(default=0, ge=0)


class HistoryRetransformRequest(BaseModel):
    transform_name: str | None = Field(default=None, max_length=120)
    mode_name: str | None = Field(default=None, max_length=120)
    persist: bool = True


class HistoryRepasteRequest(BaseModel):
    mode: Literal["clipboard", "paste"] = "clipboard"


class DictionaryCreate(BaseModel):
    spoken_alias: str = Field(..., min_length=1, max_length=200)
    canonical: str = Field(..., min_length=1, max_length=200)
    scope: ScopeType = "personal"
    auto_learned: bool = False


class DictionaryUpdate(BaseModel):
    spoken_alias: str | None = Field(default=None, min_length=1, max_length=200)
    canonical: str | None = Field(default=None, min_length=1, max_length=200)
    scope: ScopeType | None = None
    auto_learned: bool | None = None


class SnippetCreate(BaseModel):
    trigger_phrase: str = Field(..., min_length=1, max_length=200)
    content: str = Field(..., min_length=1, max_length=10000)
    scope: ScopeType = "personal"


class SnippetUpdate(BaseModel):
    trigger_phrase: str | None = Field(default=None, min_length=1, max_length=200)
    content: str | None = Field(default=None, min_length=1, max_length=10000)
    scope: ScopeType | None = None


class ScratchpadCreate(BaseModel):
    title: str = Field(default="", max_length=200)
    content: str = Field(default="", max_length=50000)
    pinned: bool = False


class ScratchpadUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    content: str | None = Field(default=None, max_length=50000)
    pinned: bool | None = None


class ModeCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    category: str = Field(..., min_length=1, max_length=120)
    app_match: str = Field(default="", max_length=500)
    tone: str = Field(default="casual", max_length=60)
    system_prompt: str = Field(default="", max_length=5000)
    local_only: bool = False
    enabled: bool = True


class ModeUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    category: str | None = Field(default=None, min_length=1, max_length=120)
    app_match: str | None = Field(default=None, max_length=500)
    tone: str | None = Field(default=None, max_length=60)
    system_prompt: str | None = Field(default=None, max_length=5000)
    local_only: bool | None = None
    enabled: bool | None = None


class TransformCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    hotkey: str = Field(default="", max_length=60)
    description: str = Field(default="", max_length=500)
    system_prompt: str = Field(..., min_length=1, max_length=5000)
    is_default: bool = False
    enabled: bool = True


class TransformUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    hotkey: str | None = Field(default=None, max_length=60)
    description: str | None = Field(default=None, max_length=500)
    system_prompt: str | None = Field(default=None, min_length=1, max_length=5000)
    is_default: bool | None = None
    enabled: bool | None = None


class TransformPreviewRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=20000)
    transform_id: int | None = None
    transform_name: str | None = Field(default=None, max_length=120)
    system_prompt: str | None = Field(default=None, max_length=5000)
    mode_name: str | None = Field(default=None, max_length=120)
    app_name: str = Field(default="", max_length=200)
    window_title: str = Field(default="", max_length=500)
    force_local: bool = False


class SettingsPatchPayload(BaseModel):
    """Flexible settings patch allowing known validated keys and future phase settings."""

    model_config = ConfigDict(extra="allow")

    theme: ThemeType | None = None
    engine: EngineType | None = None
    cleanup_engine: EngineType | None = None
    hotkey: str | None = None
    hotkey_mode: HotkeyModeType | None = None
    local_whisper_model: str | None = None
    microphone_device: str | None = Field(default=None, max_length=300)
    ui_zoom: int | None = Field(default=None, ge=75, le=150)
    history_retention_days: int | None = Field(default=None, ge=0, le=3650)
    groq_api_key: str | None = Field(default=None, max_length=500)
    grok_api_key: str | None = Field(default=None, max_length=500)
    gemini_api_key: str | None = Field(default=None, max_length=500)
    openai_api_key: str | None = Field(default=None, max_length=500)
    languages: list[str] | None = None
    local_only_mode: bool | None = None
    context_awareness: bool | None = None
    privacy_blocklist: list[str] | None = None
    launch_at_login: bool | None = None
    show_flow_bar: bool | None = None
    notification_sounds: bool | None = None
    sound_preset: SoundPresetType | None = None
    sound_volume: float | None = Field(default=None, ge=0.0, le=1.0)
    mute_audio_while_dictating: bool | None = None
    filler_removal: bool | None = None
    self_correction_cleanup: bool | None = None
    smart_layout: bool | None = None
    select_and_speak: bool | None = None
    quiet_room_boost: bool | None = None
    restore_clipboard: bool | None = None
    auto_apply_transform: str | None = Field(default=None, max_length=120)
    last_digest_dismissed_week: str | None = Field(default=None, max_length=32)

    def to_updates(self) -> dict[str, Any]:
        """Return only explicitly supplied fields (including extra settings keys)."""
        updates: dict[str, Any] = {}
        for field_name in self.model_fields_set:
            if field_name in type(self).model_fields:
                updates[field_name] = getattr(self, field_name)
        if self.model_extra:
            updates.update(self.model_extra)
        return updates


class ScratchpadTransformRequest(BaseModel):
    transform_name: str = Field(default="Polish", max_length=120)
    mode_name: str | None = Field(default=None, max_length=120)
    persist: bool = False
    force_local: bool = False


class DictionaryBulkImportRequest(BaseModel):
    items: list[DictionaryCreate] = Field(default_factory=list)
    raw_text: str | None = Field(default=None, max_length=200000)
    format: Literal["auto", "csv", "json", "lines"] = "auto"
    default_scope: ScopeType = "personal"
    auto_learned: bool = False
    dry_run: bool = False


class SnippetBulkImportRequest(BaseModel):
    items: list[SnippetCreate] = Field(default_factory=list)
    raw_text: str | None = Field(default=None, max_length=200000)
    format: Literal["auto", "csv", "json", "lines"] = "auto"
    default_scope: ScopeType = "personal"
    dry_run: bool = False


class BootstrapStyleRequest(BaseModel):
    samples_text: str = Field(..., min_length=1, max_length=100000)
    target_category: str = Field(default="Email", max_length=120)
    mode_name: str | None = Field(default=None, max_length=120)
    apply_dictionary: bool = False
    apply_mode: bool = False


class WisprImportPreviewRequest(BaseModel):
    wispr_dir: str | None = Field(default=None, max_length=1000)
    db_path: str | None = Field(default=None, max_length=1000)
    config_path: str | None = Field(default=None, max_length=1000)
    max_history: int = Field(default=500, ge=1, le=10000)


class WisprImportApplyRequest(BaseModel):
    wispr_dir: str | None = Field(default=None, max_length=1000)
    db_path: str | None = Field(default=None, max_length=1000)
    config_path: str | None = Field(default=None, max_length=1000)
    include_dictionary: bool = True
    include_snippets: bool = True
    include_transforms: bool = True
    include_scratchpad: bool = True
    include_history: bool = True
    max_history: int = Field(default=500, ge=1, le=10000)


class ContextPackDictionaryEntry(BaseModel):
    model_config = ConfigDict(extra="ignore")

    spoken_alias: str = Field(..., min_length=1, max_length=200)
    canonical: str = Field(..., min_length=1, max_length=200)
    scope: ScopeType = "personal"
    auto_learned: bool = False


class ContextPackSnippetEntry(BaseModel):
    model_config = ConfigDict(extra="ignore")

    trigger_phrase: str = Field(..., min_length=1, max_length=200)
    content: str = Field(..., min_length=1, max_length=10000)
    scope: ScopeType = "personal"


class ContextPackModeEntry(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = Field(..., min_length=1, max_length=120)
    category: str = Field(default="Other", min_length=1, max_length=120)
    app_match: str = Field(default="", max_length=500)
    tone: str = Field(default="casual", max_length=60)
    system_prompt: str = Field(default="", max_length=5000)
    local_only: bool = False
    enabled: bool = True


class ContextPackTransformEntry(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = Field(..., min_length=1, max_length=120)
    hotkey: str = Field(default="", max_length=60)
    description: str = Field(default="", max_length=500)
    system_prompt: str = Field(..., min_length=1, max_length=5000)
    is_default: bool = False
    enabled: bool = True


class ContextPackImportRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    dictionary: list[dict[str, Any]] = Field(default_factory=list)
    snippets: list[dict[str, Any]] = Field(default_factory=list)
    modes: list[dict[str, Any]] = Field(default_factory=list)
    transforms: list[dict[str, Any]] = Field(default_factory=list)
    overwrite_existing: bool = False
    include_dictionary: bool = True
    include_snippets: bool = True
    include_modes: bool = True
    include_transforms: bool = True


class ApiKeyTestRequest(BaseModel):
    provider: Literal["groq", "grok", "gemini", "openai"]
    api_key: str | None = Field(default=None, max_length=500)


class HistoryRetentionPruneRequest(BaseModel):
    retention_days: int | None = Field(default=None, ge=0, le=3650)


DesktopActionType = Literal["none", "clipboard", "paste"]


class MobileRemoteMicPushRequest(BaseModel):
    """Payload for Phone-as-Remote-Mic transcript push & live PC clipboard/auto-paste."""

    raw_text: str = Field(..., min_length=1, max_length=20000)
    cleaned_text: str | None = Field(default=None, max_length=20000)
    source_device: str = Field(default="mobile", max_length=60)
    app_name: str = Field(default="XoProse Mobile", max_length=200)
    window_title: str = Field(default="", max_length=500)
    category: str = Field(default="Other", max_length=120)
    mode_name: str = Field(default="", max_length=120)
    transform_name: str | None = Field(default=None, max_length=120)
    language: str = Field(default="", max_length=32)
    engine: str = Field(default="", max_length=60)
    duration_ms: int = Field(default=0, ge=0)
    latency_ms: int = Field(default=0, ge=0)
    desktop_action: DesktopActionType = "none"
    skip_cleanup: bool = False
    save_history: bool = True
    force_local: bool = False
    pairing_token: str | None = Field(default=None, max_length=200)
    require_valid_token: bool = False


class FeedbackCorrectionCaptureRequest(BaseModel):
    """Payload for capturing correction pairs from an edited transcript."""

    pasted_text: str = Field(..., min_length=1, max_length=20000)
    edited_text: str = Field(..., min_length=1, max_length=20000)
    history_id: int | None = Field(default=None, ge=1)
    app_name: str = Field(default="", max_length=200)
    category: str = Field(default="Other", max_length=120)
    language: str = Field(default="en-GB", max_length=32)
    source: str = Field(default="history_diff", max_length=40)


class CoachingPhraseStatusUpdate(BaseModel):
    """Upsert user coaching state (active/mastered/ignored, pinned) for a phrase habit."""

    phrase_key: str = Field(..., min_length=1, max_length=500)
    spoken_phrase: str = Field(..., min_length=1, max_length=250)
    recommended_phrase: str = Field(default="", max_length=250)
    status: Literal["active", "mastered", "ignored"] | None = None
    pinned: bool | None = None
    promoted_to_dict: bool | None = None


class CoachingPhrasePromoteRequest(BaseModel):
    """Promote a coaching phrase pair into the auto-replace Dictionary."""

    phrase_key: str = Field(..., min_length=1, max_length=500)
    spoken_phrase: str = Field(..., min_length=1, max_length=250)
    recommended_phrase: str = Field(..., min_length=1, max_length=250)
    scope: str = Field(default="global", max_length=60)


