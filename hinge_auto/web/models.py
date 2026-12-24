"""Pydantic response models for the stats dashboard API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str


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


class ProfileRecord(BaseModel):
    sequence: int
    profile_name: str
    vitals: list[Vital] = Field(default_factory=list)
    extraction: Extraction
    qualification: Qualification | None = None
    ranking: Ranking | None = None
    selected_prompt: SelectedPrompt | None = None
    opener: str | None = None
    status: str


class RunCounts(BaseModel):
    profiles_seen: int = 0
    qualified: int = 0
    skipped: int = 0
    likes_sent: int = 0


class RunSummary(BaseModel):
    run_id: str
    log_file: str
    start_time: str | None = None
    stop_time: str | None = None
    duration_seconds: float | None = None
    state: Literal["completed", "in_progress"]
    stop_reason: str | None = None
    summary: RunCounts | None = None
    screenshot_path: str | None = None
    log_path: str | None = None
    profile_counts: RunCounts
    summary_mismatch: bool


class RunDetail(RunSummary):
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


class ExtractionStats(BaseModel):
    complete: int
    incomplete: int
    complete_rate: float | None = None
    average_scrolls: float | None = None


class Breakdowns(BaseModel):
    run_states: dict[str, int] = Field(default_factory=dict)
    stop_reasons: dict[str, int] = Field(default_factory=dict)
    profile_statuses: dict[str, int] = Field(default_factory=dict)
    qualification_verdicts: dict[str, int] = Field(default_factory=dict)
    prompt_kinds: dict[str, int] = Field(default_factory=dict)


class StatsResponse(BaseModel):
    generated_at: str
    totals: Totals
    extraction: ExtractionStats
    breakdowns: Breakdowns
    runs: list[RunSummary] = Field(default_factory=list)
