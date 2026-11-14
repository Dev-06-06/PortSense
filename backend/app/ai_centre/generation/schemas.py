"""Contracts for provider-independent answer generation."""

from __future__ import annotations

from typing import Protocol

from pydantic import Field

from app.ai_centre.orchestration.schemas import ExecutionContext
from app.ai_centre.schemas.common import StrictModel


class GenerationContext(StrictModel):
    """Minimal context supplied to a future answer generator."""

    original_query: str = Field(min_length=1, max_length=4000)
    rewritten_query: str = Field(min_length=1, max_length=4000)
    execution: ExecutionContext


class GeneratedAnswer(StrictModel):
    """Provider-neutral generated answer result."""

    answer: str = Field(min_length=1, max_length=20000)
    available_sources: list[str] = Field(default_factory=list, max_length=50)


class AnswerGenerator(Protocol):
    """Component contract for answer generation."""

    def generate(self, context: GenerationContext) -> GeneratedAnswer:
        """Generate an answer from validated orchestration context."""
