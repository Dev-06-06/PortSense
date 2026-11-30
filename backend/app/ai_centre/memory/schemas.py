"""Typed schemas for bounded, user-scoped long-term investor memory."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import Field, field_validator

from app.ai_centre.schemas.common import StrictModel


class RiskTolerance(StrEnum):
    CONSERVATIVE = "conservative"
    MODERATE = "moderate"
    AGGRESSIVE = "aggressive"
    UNSPECIFIED = "unspecified"


class InvestmentHorizon(StrEnum):
    SHORT_TERM = "short_term"
    MEDIUM_TERM = "medium_term"
    LONG_TERM = "long_term"
    UNSPECIFIED = "unspecified"


class MemoryNoteCategory(StrEnum):
    PREFERENCE = "preference"
    GOAL = "goal"
    CONSTRAINT = "constraint"
    NOTE = "note"


class MemoryNote(StrictModel):
    """One bounded durable investor preference or constraint note."""

    note_id: str = Field(min_length=1, max_length=100)
    content: str = Field(min_length=1, max_length=500)
    category: MemoryNoteCategory = MemoryNoteCategory.NOTE
    created_at: datetime
    updated_at: datetime


class UserMemoryProfile(StrictModel):
    """Complete user-scoped memory record stored in MongoDB user_memory."""

    user_id: str = Field(min_length=1, max_length=120)
    risk_tolerance: RiskTolerance = RiskTolerance.UNSPECIFIED
    investment_horizon: InvestmentHorizon = InvestmentHorizon.UNSPECIFIED
    preferred_sectors: list[str] = Field(default_factory=list, max_length=15)
    excluded_sectors: list[str] = Field(default_factory=list, max_length=15)
    investment_goals: list[str] = Field(default_factory=list, max_length=10)
    notes: list[MemoryNote] = Field(default_factory=list, max_length=20)
    updated_at: datetime | None = None


def _normalize_string_list(values: list[str] | None, *, max_item_length: int) -> list[str] | None:
    if values is None:
        return None
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in values:
        item = " ".join(str(raw or "").strip().split())
        if not item:
            continue
        if len(item) > max_item_length:
            raise ValueError(f"Item exceeds maximum length of {max_item_length} characters")
        lowered = item.lower()
        if lowered not in seen:
            seen.add(lowered)
            cleaned.append(item)
    return cleaned


class UpdateUserMemoryRequest(StrictModel):
    """Partial update payload for user-editable investment preferences."""

    risk_tolerance: RiskTolerance | None = None
    investment_horizon: InvestmentHorizon | None = None
    preferred_sectors: list[str] | None = Field(default=None, max_length=15)
    excluded_sectors: list[str] | None = Field(default=None, max_length=15)
    investment_goals: list[str] | None = Field(default=None, max_length=10)

    @field_validator("preferred_sectors", "excluded_sectors")
    @classmethod
    def validate_sectors(cls, values: list[str] | None) -> list[str] | None:
        return _normalize_string_list(values, max_item_length=60)

    @field_validator("investment_goals")
    @classmethod
    def validate_goals(cls, values: list[str] | None) -> list[str] | None:
        return _normalize_string_list(values, max_item_length=160)


class AddMemoryNoteRequest(StrictModel):
    """Request payload for appending one bounded durable note to user_memory."""

    content: str = Field(min_length=1, max_length=500)
    category: MemoryNoteCategory = MemoryNoteCategory.NOTE

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str) -> str:
        normalized = " ".join(value.strip().split())
        if not normalized:
            raise ValueError("Memory note content cannot be empty")
        return normalized


class UserMemoryResponse(StrictModel):
    """Public response exposing only the authenticated user's memory profile."""

    risk_tolerance: RiskTolerance = RiskTolerance.UNSPECIFIED
    investment_horizon: InvestmentHorizon = InvestmentHorizon.UNSPECIFIED
    preferred_sectors: list[str] = Field(default_factory=list, max_length=15)
    excluded_sectors: list[str] = Field(default_factory=list, max_length=15)
    investment_goals: list[str] = Field(default_factory=list, max_length=10)
    notes: list[MemoryNote] = Field(default_factory=list, max_length=20)
    updated_at: datetime | None = None


class DeleteMemoryResponse(StrictModel):
    """Confirmation payload for clearing or deleting user memory."""

    success: bool
    cleared: bool = True
