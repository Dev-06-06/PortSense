"""Typed context exchanged by AI Centre orchestration."""

from __future__ import annotations

from collections.abc import Sequence
from enum import StrEnum
from typing import Any, Protocol

from pydantic import Field

from app.ai_centre.retrieval.schemas import RetrievedDocumentReference
from app.ai_centre.routing.schemas import RouterDecision
from app.ai_centre.schemas.common import (
    AuthenticatedUserContext,
    QueryContext,
    QueryFilters,
    RecentSessionTurn,
    StrictModel,
)
from app.ai_centre.tools.schemas import ToolExecutionResult


class RetrievalEvidenceStatus(StrEnum):
    NOT_REQUESTED = "not_requested"
    SUCCEEDED = "succeeded"
    EMPTY = "empty"
    FAILED = "failed"


class ExecutionContext(StrictModel):
    """Complete non-sensitive orchestration state for one request."""

    query: QueryContext
    router_decision: RouterDecision
    retrieved_documents: list[RetrievedDocumentReference] = Field(
        default_factory=list, max_length=50
    )
    tool_results: list[ToolExecutionResult] = Field(default_factory=list, max_length=20)
    retrieval_status: RetrievalEvidenceStatus = RetrievalEvidenceStatus.NOT_REQUESTED
    retrieval_error: str | None = Field(default=None, max_length=200)
    evidence_truncated: bool = False
    truncation_details: list[str] = Field(default_factory=list, max_length=10)
    user_memory: dict[str, Any] = Field(default_factory=dict)
    advisory_notes: str | None = Field(default=None, max_length=6000)


class SourceReference(StrictModel):
    """Safe source metadata exposed with an orchestration response."""

    document_id: str = Field(min_length=1, max_length=200)
    chunk_id: str = Field(min_length=1, max_length=300)
    source: str = Field(min_length=1, max_length=50)
    ticker: str | None = Field(default=None, max_length=30)
    publication_date: str | None = Field(default=None, max_length=100)
    citation: str | None = Field(default=None, max_length=1000)
    page: int | None = Field(default=None, ge=1)


class OrchestrationResponse(StrictModel):
    """Typed response returned by the AI Centre orchestration boundary."""

    success: bool
    session_id: str | None = Field(default=None, max_length=100)
    answer: str | None = Field(default=None, max_length=20000)
    intent: str | None = Field(default=None, max_length=100)
    needs_clarification: bool = False
    clarification_question: str | None = Field(default=None, max_length=1000)
    sources: list[SourceReference] = Field(default_factory=list, max_length=50)
    available_sources: list[str] = Field(default_factory=list, max_length=50)
    tool_results: list[ToolExecutionResult] = Field(default_factory=list, max_length=20)
    provenance: list[dict[str, Any]] = Field(default_factory=list, max_length=50)
    agents_invoked: list[str] = Field(default_factory=list, max_length=10)
    memory_applied: bool = False
    interrupted: bool = False
    pending_approval: dict[str, Any] | None = None
    approval_status: str | None = Field(default=None, max_length=40)
    saved_plan_id: str | None = Field(default=None, max_length=120)
    error: str | None = Field(default=None, max_length=1000)


class AICentreOrchestratorProtocol(Protocol):
    """Shared async orchestration contract implemented by legacy and LangGraph engines."""

    async def run(
        self,
        original_query: str,
        *,
        authenticated_user: AuthenticatedUserContext,
        recent_session_turns: Sequence[RecentSessionTurn] = (),
        query_filters: QueryFilters | None = None,
    ) -> OrchestrationResponse:
        """Execute one authenticated query and return a typed OrchestrationResponse."""
