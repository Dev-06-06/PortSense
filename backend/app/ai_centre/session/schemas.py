"""Typed schemas for AI Centre conversational session persistence."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import Field, field_validator

from app.ai_centre.schemas.common import StrictModel


class SessionRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class CreateSessionRequest(StrictModel):
    """Optional metadata accepted when creating a new AI Centre session."""

    title: str | None = Field(default=None, max_length=120)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = " ".join(value.strip().split())
        return normalized or None


class SessionSummary(StrictModel):
    """User-visible metadata for one AI Centre conversation session."""

    session_id: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=120)
    created_at: datetime
    updated_at: datetime


class SessionMessage(StrictModel):
    """One persisted user or assistant message in a session."""

    session_id: str = Field(min_length=1, max_length=100)
    role: SessionRole
    content: str = Field(min_length=1, max_length=20000)
    created_at: datetime


class SessionListResponse(StrictModel):
    """List of sessions owned by the authenticated user."""

    sessions: list[SessionSummary] = Field(default_factory=list, max_length=100)


class SessionMessagesResponse(StrictModel):
    """Ordered messages for one owned session."""

    session: SessionSummary
    messages: list[SessionMessage] = Field(default_factory=list, max_length=500)


class DeleteSessionResponse(StrictModel):
    """Confirmation payload for deleting a session."""

    success: bool
    session_id: str = Field(min_length=1, max_length=100)
