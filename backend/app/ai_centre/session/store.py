"""MongoDB-backed, user-scoped session and message store for the AI Centre."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from pymongo.errors import DuplicateKeyError

from app.ai_centre.schemas.common import (
    RecentSessionTurn,
    require_user_id as _require_user_id,
)
from app.ai_centre.session.schemas import (
    SessionMessage,
    SessionRole,
    SessionSummary,
)

DEFAULT_SESSION_TITLE = "New Chat"
DEFAULT_MAX_HISTORY_TURNS = 6
MAX_SESSION_TITLE_LENGTH = 80
SESSIONS_COLLECTION = "ai_centre_sessions"
MESSAGES_COLLECTION = "ai_centre_messages"


class SessionNotFoundError(LookupError):
    """Raised when a session does not exist or is not owned by the user."""


def build_session_title(first_question: str, *, max_length: int = MAX_SESSION_TITLE_LENGTH) -> str:
    """Build a bounded, single-line title from the user's first question."""
    collapsed = " ".join(str(first_question or "").strip().split())
    if not collapsed:
        return DEFAULT_SESSION_TITLE
    if len(collapsed) <= max_length:
        return collapsed
    truncated = collapsed[: max_length - 1].rstrip()
    return f"{truncated}…"


def _require_session_id(session_id: str) -> str:
    normalized = str(session_id or "").strip()
    if not normalized:
        raise ValueError("session_id is required")
    return normalized


class AICentreSessionStore:
    """Persist and load user-scoped AI Centre conversations in MongoDB."""

    def __init__(
        self,
        *,
        sessions_collection: Any,
        messages_collection: Any,
        max_history_turns: int = DEFAULT_MAX_HISTORY_TURNS,
    ) -> None:
        if max_history_turns <= 0:
            raise ValueError("max_history_turns must be positive")
        self._sessions = sessions_collection
        self._messages = messages_collection
        self._max_history_turns = max_history_turns

    async def create_session(
        self,
        *,
        user_id: str,
        title: str | None = None,
    ) -> SessionSummary:
        owner_id = _require_user_id(user_id)
        normalized_title = build_session_title(title) if title else DEFAULT_SESSION_TITLE
        now = datetime.now(timezone.utc)

        for _ in range(3):
            session_id = str(uuid4())
            document = {
                "session_id": session_id,
                "user_id": owner_id,
                "title": normalized_title,
                "created_at": now,
                "updated_at": now,
            }
            try:
                await self._sessions.insert_one(document)
                return SessionSummary(
                    session_id=session_id,
                    title=normalized_title,
                    created_at=now,
                    updated_at=now,
                )
            except DuplicateKeyError:
                continue

        raise RuntimeError("Failed to generate a unique session_id")

    async def list_sessions(
        self,
        *,
        user_id: str,
        limit: int = 50,
    ) -> list[SessionSummary]:
        owner_id = _require_user_id(user_id)
        bounded_limit = max(1, min(limit, 100))
        cursor = self._sessions.find(
            {"user_id": owner_id},
            {"_id": 0, "session_id": 1, "title": 1, "created_at": 1, "updated_at": 1},
        ).sort("updated_at", -1)
        docs = await cursor.to_list(length=bounded_limit)
        return [
            SessionSummary(
                session_id=doc["session_id"],
                title=doc.get("title") or DEFAULT_SESSION_TITLE,
                created_at=doc["created_at"],
                updated_at=doc["updated_at"],
            )
            for doc in docs
        ]

    async def get_session(
        self,
        *,
        user_id: str,
        session_id: str,
    ) -> SessionSummary:
        owner_id = _require_user_id(user_id)
        sid = _require_session_id(session_id)
        doc = await self._sessions.find_one(
            {"session_id": sid, "user_id": owner_id},
            {"_id": 0, "session_id": 1, "title": 1, "created_at": 1, "updated_at": 1},
        )
        if doc is None:
            raise SessionNotFoundError("Session not found")
        return SessionSummary(
            session_id=doc["session_id"],
            title=doc.get("title") or DEFAULT_SESSION_TITLE,
            created_at=doc["created_at"],
            updated_at=doc["updated_at"],
        )

    async def list_messages(
        self,
        *,
        user_id: str,
        session_id: str,
        limit: int = 200,
    ) -> tuple[SessionSummary, list[SessionMessage]]:
        owner_id = _require_user_id(user_id)
        sid = _require_session_id(session_id)
        session = await self.get_session(user_id=owner_id, session_id=sid)
        bounded_limit = max(1, min(limit, 500))
        cursor = self._messages.find(
            {"session_id": sid, "user_id": owner_id},
            {"_id": 0, "session_id": 1, "role": 1, "content": 1, "created_at": 1},
        ).sort([("created_at", 1), ("message_order", 1), ("_id", 1)])
        docs = await cursor.to_list(length=bounded_limit)
        messages = [
            SessionMessage(
                session_id=doc["session_id"],
                role=SessionRole(doc["role"]),
                content=doc["content"],
                created_at=doc["created_at"],
            )
            for doc in docs
        ]
        return session, messages

    async def load_recent_turns(
        self,
        *,
        user_id: str,
        session_id: str,
        max_turns: int | None = None,
    ) -> list[RecentSessionTurn]:
        owner_id = _require_user_id(user_id)
        sid = _require_session_id(session_id)
        await self.get_session(user_id=owner_id, session_id=sid)

        effective_max = max_turns if max_turns is not None else self._max_history_turns
        if effective_max <= 0:
            raise ValueError("max_turns must be positive")

        # Fetch only the most recent bounded window of messages (newest first),
        # then reverse into chronological order to pair user/assistant turns.
        fetch_limit = effective_max * 2 + 2
        cursor = self._messages.find(
            {"session_id": sid, "user_id": owner_id},
            {"_id": 0, "role": 1, "content": 1, "created_at": 1},
        ).sort([("created_at", -1), ("message_order", -1), ("_id", -1)])
        recent_desc = await cursor.to_list(length=fetch_limit)
        recent_asc = list(reversed(recent_desc))

        turns: list[RecentSessionTurn] = []
        pending_user: str | None = None
        for msg in recent_asc:
            role = msg.get("role")
            content = str(msg.get("content") or "").strip()
            if not content:
                continue
            if role == SessionRole.USER.value:
                pending_user = content
            elif role == SessionRole.ASSISTANT.value and pending_user is not None:
                turns.append(
                    RecentSessionTurn(
                        user_query=pending_user[:4000],
                        assistant_response=content[:8000],
                    )
                )
                pending_user = None

        return turns[-effective_max:]

    async def append_turn(
        self,
        *,
        user_id: str,
        session_id: str,
        user_query: str,
        assistant_response: str,
    ) -> SessionSummary:
        owner_id = _require_user_id(user_id)
        sid = _require_session_id(session_id)
        session = await self.get_session(user_id=owner_id, session_id=sid)

        user_text = str(user_query or "").strip()
        assistant_text = str(assistant_response or "").strip()
        if not user_text or not assistant_text:
            raise ValueError("Both user_query and assistant_response must be non-empty")

        user_time = datetime.now(timezone.utc)
        assistant_time = user_time + timedelta(milliseconds=1)
        turn_id = str(uuid4())

        await self._messages.insert_many(
            [
                {
                    "session_id": sid,
                    "user_id": owner_id,
                    "turn_id": turn_id,
                    "message_order": 0,
                    "role": SessionRole.USER.value,
                    "content": user_text,
                    "created_at": user_time,
                },
                {
                    "session_id": sid,
                    "user_id": owner_id,
                    "turn_id": turn_id,
                    "message_order": 1,
                    "role": SessionRole.ASSISTANT.value,
                    "content": assistant_text,
                    "created_at": assistant_time,
                },
            ]
        )

        candidate_title = build_session_title(user_text)
        title_update = await self._sessions.update_one(
            {
                "session_id": sid,
                "user_id": owner_id,
                "title": DEFAULT_SESSION_TITLE,
            },
            {"$set": {"title": candidate_title, "updated_at": assistant_time}},
        )
        if getattr(title_update, "matched_count", 0) == 0:
            await self._sessions.update_one(
                {"session_id": sid, "user_id": owner_id},
                {"$set": {"updated_at": assistant_time}},
            )
            refreshed = await self.get_session(user_id=owner_id, session_id=sid)
            new_title = refreshed.title
        else:
            new_title = candidate_title

        return SessionSummary(
            session_id=sid,
            title=new_title,
            created_at=session.created_at,
            updated_at=assistant_time,
        )

    async def delete_session(
        self,
        *,
        user_id: str,
        session_id: str,
    ) -> bool:
        owner_id = _require_user_id(user_id)
        sid = _require_session_id(session_id)
        await self.get_session(user_id=owner_id, session_id=sid)
        await self._messages.delete_many(
            {"session_id": sid, "user_id": owner_id}
        )
        result = await self._sessions.delete_one(
            {"session_id": sid, "user_id": owner_id}
        )
        if getattr(result, "deleted_count", 0) == 0:
            raise SessionNotFoundError("Session not found")
        return True
