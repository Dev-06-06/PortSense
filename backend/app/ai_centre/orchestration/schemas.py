"""Typed context exchanged by AI Centre orchestration."""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field

from app.ai_centre.retrieval.schemas import RetrievedDocumentReference
from app.ai_centre.routing.schemas import RouterDecision
from app.ai_centre.schemas.common import QueryContext, StrictModel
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


class SourceReference(StrictModel):
    """Safe source metadata exposed with an orchestration response."""

    document_id: str = Field(min_length=1, max_length=200)
    chunk_id: str = Field(min_length=1, max_length=300)
    source: str = Field(min_length=1, max_length=50)
    ticker: str | None = Field(default=None, max_length=30)
    publication_date: str | None = Field(default=None, max_length=100)
    citation: str | None = Field(default=None, max_length=1000)


class OrchestrationResponse(StrictModel):
    """Typed response returned by the AI Centre orchestration boundary."""

    success: bool
    answer: str | None = Field(default=None, max_length=20000)
    intent: str | None = Field(default=None, max_length=100)
    needs_clarification: bool = False
    clarification_question: str | None = Field(default=None, max_length=1000)
    sources: list[SourceReference] = Field(default_factory=list, max_length=50)
    available_sources: list[str] = Field(default_factory=list, max_length=50)
    tool_results: list[ToolExecutionResult] = Field(default_factory=list, max_length=20)
    error: str | None = Field(default=None, max_length=1000)
