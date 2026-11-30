"""Shared, provider-independent AI Centre boundary models."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class StrictModel(BaseModel):
    """Base model that rejects fields not present in the contract."""

    model_config = ConfigDict(extra="forbid")


class AuthenticatedUserContext(StrictModel):
    """Trusted identity context supplied by backend authentication."""

    user_id: str = Field(min_length=1)
    roles: frozenset[str] = frozenset()

    @field_validator("user_id")
    @classmethod
    def validate_user_id(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("user_id cannot be empty or whitespace")
        return normalized


class QueryFilters(StrictModel):
    """Safe, bounded filters understood by later retrieval/tool adapters."""

    tickers: list[str] = Field(default_factory=list, max_length=50)
    date_from: date | None = None
    date_to: date | None = None
    max_results: int = Field(default=10, ge=1, le=50)

    @field_validator("tickers")
    @classmethod
    def normalize_tickers(cls, values: list[str]) -> list[str]:
        normalized = [value.strip().upper() for value in values]
        if any(not value or len(value) > 30 for value in normalized):
            raise ValueError("Tickers must be non-empty values of at most 30 characters")
        if len(set(normalized)) != len(normalized):
            raise ValueError("Tickers must be unique")
        return normalized

    @model_validator(mode="after")
    def validate_date_range(self) -> QueryFilters:
        if self.date_from is not None and self.date_to is not None:
            if self.date_from > self.date_to:
                raise ValueError("date_from must not be after date_to")
        return self


class RecentSessionTurn(StrictModel):
    """Untrusted, bounded context from the current session only."""

    user_query: str = Field(min_length=1, max_length=4000)
    assistant_response: str = Field(min_length=1, max_length=8000)


class UserDocumentSummary(StrictModel):
    """Bounded, non-sensitive metadata for one uploaded personal document."""

    document_id: str = Field(min_length=1, max_length=200)
    doc_name: str = Field(min_length=1, max_length=500)
    document_type: str = Field(min_length=1, max_length=100)
    created_at: datetime | str | None = None


class QueryContext(StrictModel):
    """Original and rewritten query plus trusted backend identity."""

    original_query: str = Field(min_length=1, max_length=4000)
    rewritten_query: str = Field(min_length=1, max_length=4000)
    authenticated_user: AuthenticatedUserContext
    recent_session_turns: list[RecentSessionTurn] = Field(
        default_factory=list, max_length=6
    )
    user_documents: list[UserDocumentSummary] = Field(
        default_factory=list, max_length=10
    )


def require_user_id(user_id: str | None, *, context: str | None = None) -> str:
    """Validate and return a non-empty authenticated user_id."""
    normalized = str(user_id or "").strip()
    if not normalized:
        suffix = f" for {context}" if context else ""
        raise ValueError(f"Authenticated user_id is required{suffix}")
    return normalized
