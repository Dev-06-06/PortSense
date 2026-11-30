"""Contracts for provider-independent retrieval."""

from __future__ import annotations

from enum import StrEnum
from datetime import date, datetime
from typing import Protocol

from pydantic import Field, field_validator

from app.ai_centre.schemas.common import QueryContext, QueryFilters, StrictModel


class RetrievalSource(StrEnum):
    """Explicit retrieval backends allowed by the AI Centre."""

    USER_DOCUMENTS = "user_documents"
    MARKET_KNOWLEDGE = "market_knowledge"


class RetrievedDocumentReference(StrictModel):
    """Ranked reference to a retrieved chunk and its available metadata."""

    source: RetrievalSource
    document_id: str = Field(min_length=1, max_length=200)
    chunk_id: str = Field(min_length=1, max_length=300)
    text: str | None = Field(default=None, max_length=20000)
    title: str | None = Field(default=None, max_length=500)
    filename: str | None = Field(default=None, max_length=500)
    ticker: str | None = Field(default=None, max_length=30)
    publication_date: date | datetime | str | None = None
    page: int | None = Field(default=None, ge=1)
    section: str | None = Field(default=None, max_length=500)
    r2_key: str | None = Field(default=None, max_length=500)
    page_image_r2_key: str | None = Field(default=None, max_length=500)
    citation: str | None = Field(default=None, max_length=1000)
    vector_rank: int | None = Field(default=None, ge=1)
    keyword_rank: int | None = Field(default=None, ge=1)
    rrf_score: float | None = Field(default=None, ge=0)


class RetrievalRequest(StrictModel):
    """Inputs accepted by a retrieval implementation."""

    context: QueryContext
    sources: list[RetrievalSource] = Field(min_length=1, max_length=2)
    filters: QueryFilters = Field(default_factory=QueryFilters)

    @field_validator("sources")
    @classmethod
    def unique_sources(
        cls, values: list[RetrievalSource]
    ) -> list[RetrievalSource]:
        if len(set(values)) != len(values):
            raise ValueError("sources must be unique")
        return values


class RetrievalResponse(StrictModel):
    """Bounded retrieval result containing ranked references."""

    documents: list[RetrievedDocumentReference] = Field(
        default_factory=list, max_length=50
    )


class RetrievalService(Protocol):
    """Component contract for retrieval implementations."""

    def retrieve(self, request: RetrievalRequest) -> RetrievalResponse:
        """Retrieve references using authenticated context and safe filters."""
