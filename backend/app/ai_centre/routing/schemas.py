"""Contracts for selecting AI Centre intent, sources, and tools."""

from __future__ import annotations

from enum import StrEnum
from typing import Protocol

from pydantic import Field, field_validator, model_validator

from app.ai_centre.schemas.common import QueryContext, QueryFilters, StrictModel
from app.ai_centre.retrieval.schemas import RetrievalSource
from app.ai_centre.tools.registry import get_tool_definition
from app.ai_centre.tools.schemas import ToolName


class QueryIntent(StrEnum):
    """Supported high-level query intents."""

    DOCUMENT_QA = "document_qa"
    PORTFOLIO_ANALYSIS = "portfolio_analysis"
    STOCK_RESEARCH = "stock_research"
    MARKET_NEWS = "market_news"
    REBALANCING_ADVISORY = "rebalancing_advisory"
    GENERAL_QA = "general_qa"
    HYBRID = "hybrid"


class RouterDecision(StrictModel):
    """Validated, non-executable output from a query router."""

    intent: QueryIntent
    rewritten_query: str = Field(min_length=1, max_length=4000)
    retrieval_sources: list[RetrievalSource] = Field(default_factory=list, max_length=2)
    tools: list[ToolName] = Field(default_factory=list, max_length=8)
    filters: QueryFilters = Field(default_factory=QueryFilters)
    needs_clarification: bool = False
    clarification_question: str | None = Field(default=None, max_length=1000)
    requires_approval: bool = False
    proposed_action_type: str | None = Field(default=None, max_length=80)

    @field_validator("retrieval_sources")
    @classmethod
    def unique_sources(
        cls, values: list[RetrievalSource]
    ) -> list[RetrievalSource]:
        if len(set(values)) != len(values):
            raise ValueError("retrieval_sources must be unique")
        return values

    @field_validator("tools")
    @classmethod
    def unique_tools(cls, values: list[ToolName]) -> list[ToolName]:
        if len(set(values)) != len(values):
            raise ValueError("tools must be unique")
        for value in values:
            get_tool_definition(value)
        return values

    @model_validator(mode="after")
    def validate_clarification(self) -> RouterDecision:
        question = self.clarification_question
        if self.needs_clarification and not question:
            raise ValueError(
                "clarification_question is required when needs_clarification is true"
            )
        if not self.needs_clarification and question is not None:
            raise ValueError(
                "clarification_question must be omitted when clarification is not needed"
            )
        return self


class QueryRouter(Protocol):
    """Component contract for intent routing."""

    def route(self, context: QueryContext) -> RouterDecision:
        """Return a validated decision without executing any selected action."""
