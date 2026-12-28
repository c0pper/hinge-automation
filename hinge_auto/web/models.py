"""Pydantic response models for the stats dashboard API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_serializer


class HealthResponse(BaseModel):
    status: str


class LoginRequest(BaseModel):
    password: str


class SessionResponse(BaseModel):
    authenticated: bool
    configured: bool
    missing: list[str] = Field(default_factory=list)


class Vital(BaseModel):
    label: str
    value: str


class Extraction(BaseModel):
    complete: bool
    scrolls: int


class Qualification(BaseModel):
    source: str
    verdict: str
    cues: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    reason: str


class Compatibility(BaseModel):
    source: str
    verdict: str
    evidence: list[str] | None = None
    reason: str | None = None

    @model_serializer(mode="plain")
    def _serialize(self) -> dict[str, object]:
        data: dict[str, object] = {
            "source": self.source,
            "verdict": self.verdict,
        }
        if self.evidence is not None:
            data["evidence"] = self.evidence
        if self.reason is not None:
            data["reason"] = self.reason
        return data


class RoseSelection(BaseModel):
    selected_id: str
    order: list[str] = Field(default_factory=list)
    evidence: list[str] | None = None
    reason: str | None = None
    candidate_count: int = 0

    @model_serializer(mode="plain")
    def _serialize(self) -> dict[str, object]:
        data: dict[str, object] = {
            "selected_id": self.selected_id,
            "order": list(self.order),
            "candidate_count": self.candidate_count,
        }
        if self.evidence is not None:
            data["evidence"] = self.evidence
        if self.reason is not None:
            data["reason"] = self.reason
        return data


class RankingItem(BaseModel):
    id: str
    kind: str
    topic: str
    answer: str | None = None
    options: list[str] = Field(default_factory=list)
    photo_description: str | None = None


class Ranking(BaseModel):
    order: list[RankingItem] = Field(default_factory=list)
    reason: str


class SelectedPrompt(BaseModel):
    kind: str
    topic: str
    answer: str | None = None
    options: list[str] = Field(default_factory=list)
    photo_description: str | None = None


class ProfilePrompt(BaseModel):
    kind: str
    topic: str
    answer: str | None = None
    options: list[str] = Field(default_factory=list)


class RoseRecord(BaseModel):
    sequence: int = 1
    profile_name: str
    card_index: int | None = None
    status: str
    extraction: Extraction
    vitals: list[Vital] = Field(default_factory=list)
    prompts: list[ProfilePrompt] = Field(default_factory=list)
    qualification: Qualification | None = None
    selection: RoseSelection | None = None
    ranking: Ranking | None = None
    selected_prompt: SelectedPrompt | None = None
    opener: str | None = None


class ProfileRecord(BaseModel):
    sequence: int
    profile_name: str
    vitals: list[Vital] = Field(default_factory=list)
    prompts: list[ProfilePrompt] = Field(default_factory=list)
    extraction: Extraction
    qualification: Qualification | None = None
    compatibility: Compatibility | None = None
    ranking: Ranking | None = None
    selected_prompt: SelectedPrompt | None = None
    opener: str | None = None
    status: str
    photo_url: str | None = None


class RunCounts(BaseModel):
    profiles_seen: int = 0
    qualified: int = 0
    skipped: int = 0
    likes_sent: int = 0


class RunSummary(BaseModel):
    run_id: str
    log_file: str | None = None
    start_time: str | None = None
    stop_time: str | None = None
    duration_seconds: float | None = None
    state: Literal["completed", "in_progress"]
    stop_reason: str | None = None
    summary: RunCounts | None = None
    roses_sent: int = 0
    rose_status: str = "not_attempted"
    rose_remaining: int | None = None
    rose_candidates_scanned: int = 0
    rose_candidates_eligible: int = 0
    screenshot_path: str | None = None
    log_path: str | None = None
    profile_counts: RunCounts
    summary_mismatch: bool


class RunDetail(RunSummary):
    rose: RoseRecord | None = None
    profiles: list[ProfileRecord] = Field(default_factory=list)


class RunListResponse(BaseModel):
    generated_at: str
    runs: list[RunSummary] = Field(default_factory=list)


class Totals(BaseModel):
    runs: int
    completed_runs: int
    in_progress_runs: int
    profiles_seen: int
    qualified: int
    skipped: int
    likes_sent: int
    summary_profiles_seen: int
    summary_qualified: int
    summary_skipped: int
    summary_likes_sent: int
    roses_sent: int = 0
    summary_roses_sent: int = 0


class ExtractionStats(BaseModel):
    complete: int
    incomplete: int
    complete_rate: float | None = None
    average_scrolls: float | None = None


class OutcomeCounts(BaseModel):
    seen: int = 0
    qualified: int = 0
    sent: int = 0


class VitalBucket(BaseModel):
    value: str
    seen: int = 0
    qualified: int = 0
    sent: int = 0


class VitalDimension(BaseModel):
    label: str
    kind: str
    total: int = 0
    buckets: list[VitalBucket] = Field(default_factory=list)


class NumericSummary(BaseModel):
    count: int = 0
    median: float | None = None
    mean: float | None = None
    min: float | None = None
    max: float | None = None
    unknown: int = 0


class JobStats(BaseModel):
    values: list[VitalBucket] = Field(default_factory=list)
    keywords: list[VitalBucket] = Field(default_factory=list)


class CoverageEntry(BaseModel):
    count: int = 0
    total: int = 0
    rate: float = 0.0


class LabelCount(BaseModel):
    label: str
    count: int


class CompletenessEntry(BaseModel):
    vitals_count: int
    profiles: int


class PerRunCoverage(BaseModel):
    run_id: str
    profiles: int
    average_vitals: float
    coverage_rate: float


class VitalsQuality(BaseModel):
    raw_labels: list[LabelCount] = Field(default_factory=list)
    unmapped_labels: list[LabelCount] = Field(default_factory=list)
    invalid_values: dict[str, int] = Field(default_factory=dict)
    completeness: list[CompletenessEntry] = Field(default_factory=list)
    per_run: list[PerRunCoverage] = Field(default_factory=list)


class CooccurrenceCell(BaseModel):
    first: str
    second: str
    count: int
    qualified: int = 0
    sent: int = 0


class CooccurrencePair(BaseModel):
    first_vital: str
    second_vital: str
    cells: list[CooccurrenceCell] = Field(default_factory=list)


class DriftEntry(BaseModel):
    run_id: str
    profiles: int
    median_age: float | None = None
    top_dating_intention: str | None = None
    top_relationship_type: str | None = None
    average_vitals: float
    coverage_rate: float


class SenderAgeGap(BaseModel):
    sender_age: int
    summary: NumericSummary = Field(default_factory=NumericSummary)
    buckets: list[VitalBucket] = Field(default_factory=list)


class SenderSharedLanguages(BaseModel):
    sender_languages: list[str] = Field(default_factory=list)
    profiles_with_languages: int = 0
    matched_profiles: int = 0
    rate: float = 0.0
    matches: list[VitalBucket] = Field(default_factory=list)


class SenderIntentOverlap(BaseModel):
    sender_looking_for: str
    profiles_with_intentions: int = 0
    matched_profiles: int = 0
    rate: float = 0.0
    matched_options: list[VitalBucket] = Field(default_factory=list)


class SenderStats(BaseModel):
    available: bool = False
    age_gap: SenderAgeGap | None = None
    shared_languages: SenderSharedLanguages | None = None
    intent_overlap: SenderIntentOverlap | None = None


class VitalsRedaction(BaseModel):
    redacted: bool = False
    omitted_dimensions: list[str] = Field(default_factory=list)
    hidden_buckets: int = 0
    hidden_profiles: int = 0


class VitalsStats(BaseModel):
    available: bool = False
    profile_count: int = 0
    outcome_counts: OutcomeCounts = Field(default_factory=OutcomeCounts)
    distributions: dict[str, VitalDimension] = Field(default_factory=dict)
    age_summary: NumericSummary = Field(default_factory=NumericSummary)
    height_summary: NumericSummary = Field(default_factory=NumericSummary)
    jobs: JobStats = Field(default_factory=JobStats)
    coverage: dict[str, CoverageEntry] = Field(default_factory=dict)
    quality: VitalsQuality = Field(default_factory=VitalsQuality)
    cooccurrence: list[CooccurrencePair] = Field(default_factory=list)
    drift: list[DriftEntry] = Field(default_factory=list)
    sender: SenderStats = Field(default_factory=SenderStats)
    redaction: VitalsRedaction = Field(default_factory=VitalsRedaction)


class Breakdowns(BaseModel):
    run_states: dict[str, int] = Field(default_factory=dict)
    stop_reasons: dict[str, int] = Field(default_factory=dict)
    profile_statuses: dict[str, int] = Field(default_factory=dict)
    qualification_verdicts: dict[str, int] = Field(default_factory=dict)
    compatibility_verdicts: dict[str, int] = Field(default_factory=dict)
    compatibility_sources: dict[str, int] = Field(default_factory=dict)
    rose_statuses: dict[str, int] = Field(default_factory=dict)
    prompt_kinds: dict[str, int] = Field(default_factory=dict)


class StatsResponse(BaseModel):
    generated_at: str
    delete_enabled: bool = False
    totals: Totals
    extraction: ExtractionStats
    vitals: VitalsStats = Field(default_factory=VitalsStats)
    breakdowns: Breakdowns
    runs: list[RunSummary] = Field(default_factory=list)


class ProfileRunOption(BaseModel):
    run_id: str
    start_time: str | None = None


class ProfileFilterOptions(BaseModel):
    runs: list[ProfileRunOption] = Field(default_factory=list)
    statuses: list[str] = Field(default_factory=list)
    verdicts: list[str] = Field(default_factory=list)
    genders: list[str] = Field(default_factory=list)
    compatibility_verdicts: list[str] = Field(default_factory=list)
    compatibility_sources: list[str] = Field(default_factory=list)


class ProfileSummary(BaseModel):
    run_id: str
    run_start_time: str | None = None
    run_state: str
    sequence: int
    profile_name: str
    status: str
    qualification_verdict: str | None = None
    qualification_source: str | None = None
    compatibility_verdict: str | None = None
    compatibility_source: str | None = None
    extraction: Extraction
    vitals: list[Vital] = Field(default_factory=list)
    photo_url: str | None = None


class ProfileListResponse(BaseModel):
    generated_at: str
    revision: str
    total: int
    limit: int
    next_cursor: str | None = None
    options: ProfileFilterOptions = Field(default_factory=ProfileFilterOptions)
    profiles: list[ProfileSummary] = Field(default_factory=list)


class ProfileDetailResponse(BaseModel):
    revision: str
    run: RunSummary
    profile: ProfileRecord
