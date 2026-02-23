"""Pydantic models for Claude Code data."""

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field


class HistoryEntry(BaseModel):
    """A single entry from history.jsonl."""

    display: str
    project: str
    timestamp: int  # Unix timestamp in milliseconds


class SessionSummary(BaseModel):
    """Summary of sessions grouped by project (legacy)."""

    project: str
    last_prompt: str
    timestamp: datetime
    session_count: int


class IndividualSession(BaseModel):
    """A single session with metadata."""

    session_id: str
    project: str
    last_prompt: str
    timestamp: datetime  # Last activity timestamp
    message_count: int
    is_agent: bool = False  # True if session_id starts with 'agent-'


class DailyActivity(BaseModel):
    """Daily activity metrics."""

    date: str
    message_count: int = Field(alias="messageCount", default=0)
    session_count: int = Field(alias="sessionCount", default=0)

    class Config:
        populate_by_name = True


class ModelUsage(BaseModel):
    """Token usage for a specific model."""

    output_tokens: int = Field(alias="outputTokens", default=0)
    input_tokens: int = Field(alias="inputTokens", default=0)
    cache_read_tokens: int = Field(alias="cacheReadTokens", default=0)
    cache_creation_tokens: int = Field(alias="cacheCreationTokens", default=0)

    class Config:
        populate_by_name = True


class Stats(BaseModel):
    """Overall statistics from stats-cache.json."""

    total_sessions: int = Field(alias="totalSessions", default=0)
    total_messages: int = Field(alias="totalMessages", default=0)
    daily_activity: list[DailyActivity] = Field(alias="dailyActivity", default_factory=list)
    model_usage: dict[str, ModelUsage] = Field(alias="modelUsage", default_factory=dict)

    class Config:
        populate_by_name = True


class StatsResponse(BaseModel):
    """API response for stats endpoint."""

    total_sessions: int
    total_messages: int
    total_output_tokens: int
    models: list[str]


class SessionListResponse(BaseModel):
    """API response for sessions endpoint."""

    sessions: list[IndividualSession]
    total: int


# Phase 2 Models


class ToolCall(BaseModel):
    """A tool call from an assistant message."""

    tool_name: str
    tool_id: str
    input: dict


class Message(BaseModel):
    """A single message in a conversation."""

    role: Literal["user", "assistant"]
    content: str
    timestamp: datetime
    uuid: str
    tool_calls: list[ToolCall] = []
    model: Optional[str] = None
    has_thinking: bool = False


class SessionDetail(BaseModel):
    """Full session details with messages."""

    session_id: str
    project: str
    slug: Optional[str] = None
    messages: list[Message]
    created_at: datetime
    updated_at: datetime
    message_count: int


class SessionDetailResponse(BaseModel):
    """API response for session detail endpoint."""

    session: SessionDetail


class SummaryRequest(BaseModel):
    """Request body for summary generation."""

    force_regenerate: bool = False


class SummaryResponse(BaseModel):
    """API response for summary endpoint."""

    session_id: str
    summary: str
    cached: bool
    error: Optional[str] = None


class Project(BaseModel):
    """A project with session statistics."""

    path: str
    display_name: str
    session_count: int
    last_activity: datetime
    total_messages: int


class ProjectListResponse(BaseModel):
    """API response for projects endpoint."""

    projects: list[Project]
    total: int


# Phase 3: Analysis Models


class SuggestedSkill(BaseModel):
    """A suggested skill generated from pattern analysis."""

    name: str
    scope: Literal["project", "global"]
    content: str


class PatternResult(BaseModel):
    """A detected pattern in a session."""

    id: str
    type: Literal["user_correction", "rework"]
    description: str
    conversation_turn: int
    confidence: str  # "keyword_match", "verified", or "detected"
    user_message: Optional[str] = None
    assistant_message: Optional[str] = None
    suggested_skill: Optional[SuggestedSkill] = None


class AnalyzeRequest(BaseModel):
    """Request body for session analysis."""

    force_reanalyze: bool = False
    verify_with_llm: bool = True


class AnalyzeResponse(BaseModel):
    """API response for session analysis."""

    session_id: str
    patterns: list[PatternResult]
    cached: bool
    error: Optional[str] = None


# Phase 3.3: Skill Creation Models


class SkillCreateRequest(BaseModel):
    """Request body for skill creation."""

    session_id: str
    pattern_id: str
    skill_name: str
    skill_content: str
    scope: Literal["project", "global"]
    project_path: Optional[str] = None
    overwrite: bool = False


class SkillConflict(BaseModel):
    """Details about an existing skill conflict."""

    existing_content: str


class SkillCreateResponse(BaseModel):
    """Response for skill creation."""

    created: bool
    path: str
    merged: bool = False
    conflict: Optional[SkillConflict] = None
    error: Optional[str] = None


# Prompt Coach Models


class CoachSignal(BaseModel):
    """A detected signal indicating a prompt could be improved."""

    message_index: int
    original_prompt: str
    signal_type: str  # 'correction', 'ambiguity', 'inefficiency'
    keywords: list[str] = []


class CoachAnalyzeRequest(BaseModel):
    """Request body for coach analysis."""

    force_reanalyze: bool = False
    run_llm: bool = False  # Whether to run LLM analysis on flagged prompts


class CoachIssue(BaseModel):
    """A prompt issue with LLM-generated improvement."""

    id: int
    turn: int
    original: str
    improved: Optional[str] = None
    explanation: Optional[str] = None
    pattern: Optional[str] = None
    suggested_rule: Optional[str] = None


class CoachPatternCount(BaseModel):
    """Aggregated pattern count."""

    category: str
    count: int


class CoachAnalyzeResponse(BaseModel):
    """Response for coach analysis endpoint."""

    session_id: str
    signals: list[CoachSignal]
    cached: bool
    error: Optional[str] = None
    # Extended fields for LLM analysis
    flagged_count: int = 0
    analyzed_count: int = 0
    patterns: list[CoachPatternCount] = []
    issues: list[CoachIssue] = []
    cost_estimate: Optional[str] = None


class CoachFeedbackRequest(BaseModel):
    """Request body for feedback submission."""

    analysis_id: int
    helpful: bool


class CoachFeedbackResponse(BaseModel):
    """Response for feedback endpoint."""

    success: bool
    feedback_id: Optional[int] = None
    error: Optional[str] = None


# Phase 4: Rule Application Models


class ClaudeMdRequest(BaseModel):
    """Request body for getting CLAUDE.md content."""

    project_path: str


class ClaudeMdResponse(BaseModel):
    """Response for CLAUDE.md content."""

    exists: bool
    content: Optional[str] = None
    path: str
    error: Optional[str] = None


class ApplyRuleRequest(BaseModel):
    """Request body for applying a rule to CLAUDE.md."""

    session_id: str
    rule_content: str
    project_path: str


class ApplyRuleResponse(BaseModel):
    """Response for apply-rule endpoint."""

    applied: bool
    claude_md_path: str
    backup_created: bool = False
    created_new: bool = False
    error: Optional[str] = None
