"""MongoDB-backed, strictly user-scoped durable investor memory store."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from app.ai_centre.memory.schemas import (
    AddMemoryNoteRequest,
    InvestmentHorizon,
    MemoryNote,
    RiskTolerance,
    UpdateUserMemoryRequest,
    UserMemoryProfile,
    UserMemoryResponse,
)
from app.ai_centre.schemas.common import require_user_id as _require_user_id


USER_MEMORY_COLLECTION = "user_memory"
MAX_MEMORY_NOTES = 20


class MemoryNoteNotFoundError(LookupError):
    """Raised when a memory note does not exist or is not owned by the user."""


class MemoryLimitExceededError(ValueError):
    """Raised when adding a note would exceed the bounded per-user memory cap."""


class UserMemoryStore:
    """Persist, query, update, and delete bounded user_memory records in MongoDB."""

    def __init__(self, *, collection: Any, max_notes: int = MAX_MEMORY_NOTES) -> None:
        if max_notes <= 0:
            raise ValueError("max_notes must be positive")
        self._collection = collection
        self._max_notes = max_notes

    @staticmethod
    def _from_doc(user_id: str, doc: dict[str, Any] | None) -> UserMemoryProfile:
        if not doc:
            return UserMemoryProfile(user_id=user_id)
        notes = []
        for raw in doc.get("notes") or []:
            try:
                notes.append(MemoryNote.model_validate(raw))
            except Exception:
                continue
        return UserMemoryProfile(
            user_id=user_id,
            risk_tolerance=RiskTolerance(
                doc.get("risk_tolerance") or RiskTolerance.UNSPECIFIED.value
            ),
            investment_horizon=InvestmentHorizon(
                doc.get("investment_horizon") or InvestmentHorizon.UNSPECIFIED.value
            ),
            preferred_sectors=list(doc.get("preferred_sectors") or [])[:15],
            excluded_sectors=list(doc.get("excluded_sectors") or [])[:15],
            investment_goals=list(doc.get("investment_goals") or [])[:10],
            notes=notes[:MAX_MEMORY_NOTES],
            updated_at=doc.get("updated_at"),
        )

    @staticmethod
    def to_response(profile: UserMemoryProfile) -> UserMemoryResponse:
        return UserMemoryResponse(
            risk_tolerance=profile.risk_tolerance,
            investment_horizon=profile.investment_horizon,
            preferred_sectors=profile.preferred_sectors,
            excluded_sectors=profile.excluded_sectors,
            investment_goals=profile.investment_goals,
            notes=profile.notes,
            updated_at=profile.updated_at,
        )

    async def get_memory(self, *, user_id: str) -> UserMemoryProfile:
        owner_id = _require_user_id(user_id)
        doc = await self._collection.find_one({"user_id": owner_id}, {"_id": 0})
        return self._from_doc(owner_id, doc)

    async def update_memory(
        self,
        *,
        user_id: str,
        payload: UpdateUserMemoryRequest,
    ) -> UserMemoryProfile:
        owner_id = _require_user_id(user_id)
        existing = await self.get_memory(user_id=owner_id)
        now = datetime.now(timezone.utc)

        updated = existing.model_copy(
            update={
                "risk_tolerance": (
                    payload.risk_tolerance
                    if payload.risk_tolerance is not None
                    else existing.risk_tolerance
                ),
                "investment_horizon": (
                    payload.investment_horizon
                    if payload.investment_horizon is not None
                    else existing.investment_horizon
                ),
                "preferred_sectors": (
                    payload.preferred_sectors
                    if payload.preferred_sectors is not None
                    else existing.preferred_sectors
                ),
                "excluded_sectors": (
                    payload.excluded_sectors
                    if payload.excluded_sectors is not None
                    else existing.excluded_sectors
                ),
                "investment_goals": (
                    payload.investment_goals
                    if payload.investment_goals is not None
                    else existing.investment_goals
                ),
                "updated_at": now,
            }
        )
        await self._collection.update_one(
            {"user_id": owner_id},
            {"$set": updated.model_dump(mode="python")},
            upsert=True,
        )
        return updated

    async def add_note(
        self,
        *,
        user_id: str,
        payload: AddMemoryNoteRequest,
    ) -> UserMemoryProfile:
        owner_id = _require_user_id(user_id)
        existing = await self.get_memory(user_id=owner_id)
        if len(existing.notes) >= self._max_notes:
            raise MemoryLimitExceededError(
                f"Maximum of {self._max_notes} memory notes reached"
            )
        now = datetime.now(timezone.utc)
        note = MemoryNote(
            note_id=str(uuid4()),
            content=payload.content,
            category=payload.category,
            created_at=now,
            updated_at=now,
        )
        updated = existing.model_copy(
            update={
                "notes": [*existing.notes, note],
                "updated_at": now,
            }
        )
        await self._collection.update_one(
            {"user_id": owner_id},
            {"$set": updated.model_dump(mode="python")},
            upsert=True,
        )
        return updated

    async def delete_note(
        self,
        *,
        user_id: str,
        note_id: str,
    ) -> UserMemoryProfile:
        owner_id = _require_user_id(user_id)
        cleaned_note_id = str(note_id or "").strip()
        if not cleaned_note_id:
            raise MemoryNoteNotFoundError("Memory note not found")
        existing = await self.get_memory(user_id=owner_id)
        remaining = [n for n in existing.notes if n.note_id != cleaned_note_id]
        if len(remaining) == len(existing.notes):
            raise MemoryNoteNotFoundError("Memory note not found")
        now = datetime.now(timezone.utc)
        updated = existing.model_copy(
            update={
                "notes": remaining,
                "updated_at": now,
            }
        )
        await self._collection.update_one(
            {"user_id": owner_id},
            {"$set": updated.model_dump(mode="python")},
            upsert=True,
        )
        return updated

    async def clear_memory(self, *, user_id: str) -> bool:
        owner_id = _require_user_id(user_id)
        result = await self._collection.delete_one({"user_id": owner_id})
        return bool(getattr(result, "deleted_count", 0))


def summarize_user_memory(profile: UserMemoryProfile | None) -> dict[str, Any]:
    """Return a bounded, non-authoritative preference dictionary for prompt injection."""
    if profile is None:
        return {}
    summary: dict[str, Any] = {}
    if profile.risk_tolerance is not RiskTolerance.UNSPECIFIED:
        summary["risk_tolerance"] = profile.risk_tolerance.value
    if profile.investment_horizon is not InvestmentHorizon.UNSPECIFIED:
        summary["investment_horizon"] = profile.investment_horizon.value
    if profile.preferred_sectors:
        summary["preferred_sectors"] = list(profile.preferred_sectors[:15])
    if profile.excluded_sectors:
        summary["excluded_sectors"] = list(profile.excluded_sectors[:15])
    if profile.investment_goals:
        summary["investment_goals"] = list(profile.investment_goals[:10])
    if profile.notes:
        summary["notes"] = [
            {"category": n.category.value, "content": n.content}
            for n in profile.notes[-10:]
        ]
    return summary
