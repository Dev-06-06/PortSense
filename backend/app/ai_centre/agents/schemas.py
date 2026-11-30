"""Typed agent contracts for the 4-agent PortSense LangGraph topology."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import Field

from app.ai_centre.retrieval.schemas import RetrievedDocumentReference
from app.ai_centre.schemas.common import StrictModel
from app.ai_centre.tools.schemas import ToolExecutionResult


class AgentRole(StrEnum):
    """Logical roles in the PortSense 4-agent topology."""

    SUPERVISOR = "supervisor"
    PORTFOLIO_RISK = "portfolio_risk"
    MARKET_RESEARCH = "market_research"
    REBALANCING = "rebalancing"


class SpecialistReport(StrictModel):
    """Structured output produced by a specialist agent node."""

    agent: AgentRole
    summary: str = ""
    tool_results: list[ToolExecutionResult] = Field(default_factory=list, max_length=20)
    retrieved_documents: list[RetrievedDocumentReference] = Field(
        default_factory=list, max_length=50
    )
    provenance: list[dict[str, Any]] = Field(default_factory=list, max_length=50)
    warnings: list[str] = Field(default_factory=list, max_length=20)


class ApprovalProposal(StrictModel):
    """Human-in-the-loop confirmation payload surfaced via LangGraph interrupt()."""

    proposal_id: str = Field(min_length=1, max_length=120)
    action_type: str = Field(min_length=1, max_length=80)
    summary: str = Field(min_length=1, max_length=2000)
    proposed_changes: list[dict[str, Any]] = Field(default_factory=list, max_length=20)
    disclaimer: str = (
        "PortSense does not execute trades autonomously. Confirm only to save this "
        "advisory plan or requested non-trading change."
    )
    session_id: str | None = Field(default=None, max_length=100)


class ApprovalDecision(StrictModel):
    """Validated user decision returned when resuming an interrupted advisory graph."""

    approved: bool
    note: str | None = Field(default=None, max_length=500)
