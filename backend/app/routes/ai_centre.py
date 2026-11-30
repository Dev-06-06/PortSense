"""HTTP boundary for the 4-agent LangGraph AI Centre, SSE streaming, HITL resume, and user_memory."""

from __future__ import annotations

import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
import json
import logging
import os
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import Field, field_validator

from app.ai_centre.memory import (
    AddMemoryNoteRequest,
    MemoryLimitExceededError,
    MemoryNoteNotFoundError,
    UpdateUserMemoryRequest,
    UserMemoryResponse,
    UserMemoryStore,
)
from app.ai_centre.memory.schemas import DeleteMemoryResponse
from app.ai_centre.orchestration.orchestrators import AICentreOrchestrator
from app.ai_centre.orchestration.schemas import (
    AICentreOrchestratorProtocol,
    OrchestrationResponse,
)
from app.ai_centre.retrieval.service import HybridRetrievalService
from app.ai_centre.routing.routers import LLMQueryRouter
from app.ai_centre.schemas.common import (
    AuthenticatedUserContext,
    QueryFilters,
    StrictModel,
)
from app.ai_centre.session import (
    AICentreSessionStore,
    CreateSessionRequest,
    DeleteSessionResponse,
    SessionListResponse,
    SessionMessagesResponse,
    SessionNotFoundError,
    SessionSummary,
)
from app.auth.verify_token import get_current_user
from app.core.security.rbac import user_roles_set
from app.database.db import get_mongo_client
from app.database.dependencies import (
    get_ai_centre_messages_collection,
    get_ai_centre_sessions_collection,
    get_rebalance_plans_collection,
    get_user_memory_collection,
)
from app.infrastructure.observability.audit import emit_audit_event
from app.rag import embeddings
from app.rag.vector_search import list_user_document_inventory


logger = logging.getLogger(__name__)
router = APIRouter()


@dataclass
class _SessionLockEntry:
    lock: asyncio.Lock
    waiters: int = 0


class SessionLockManager:
    """In-process per-(user_id, session_id) asyncio.Lock registry.

    Coordinates concurrent requests within a single backend worker process only;
    multi-worker deployments would require an external distributed lock.
    """

    def __init__(self) -> None:
        self._entries: dict[tuple[str, str], _SessionLockEntry] = {}

    def active_lock_count(self) -> int:
        return len(self._entries)

    @asynccontextmanager
    async def acquire(self, user_id: str, session_id: str):
        key = (user_id, session_id)
        entry = self._entries.get(key)
        if entry is None:
            entry = _SessionLockEntry(lock=asyncio.Lock())
            self._entries[key] = entry
        entry.waiters += 1
        try:
            async with entry.lock:
                yield
        finally:
            entry.waiters -= 1
            if entry.waiters == 0 and self._entries.get(key) is entry:
                del self._entries[key]


_session_locks = SessionLockManager()


def get_session_lock_manager() -> SessionLockManager:
    """Return the shared in-process per-session lock manager."""

    return _session_locks


class AICentreQueryRequest(StrictModel):
    """Public, bounded input accepted by the AI Centre API."""

    question: str = Field(min_length=1, max_length=4000)
    ticker: str | None = Field(default=None, max_length=30)
    session_id: str | None = Field(default=None, max_length=100)

    @field_validator("question")
    @classmethod
    def validate_question(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Question cannot be empty")
        return normalized

    @field_validator("ticker")
    @classmethod
    def normalize_ticker(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().upper()
        return normalized or None

    @field_validator("session_id")
    @classmethod
    def normalize_session_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None


class AICentreResumeRequest(StrictModel):
    """Human confirmation payload for resuming an interrupted advisory checkpoint."""

    session_id: str = Field(min_length=1, max_length=100)
    approved: bool
    note: str | None = Field(default=None, max_length=500)

    @field_validator("session_id")
    @classmethod
    def normalize_session_id(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("session_id is required")
        return normalized


def _use_langgraph_orchestrator() -> bool:
    raw = os.getenv("AI_CENTRE_USE_LANGGRAPH", "true").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _default_optional_memory_store() -> UserMemoryStore | None:
    if get_mongo_client() is None:
        return None
    return UserMemoryStore(collection=get_user_memory_collection())


async def _default_plan_saver(user_id: str, record: dict[str, Any]) -> str:
    plan_id = str(record.get("proposal_id") or uuid4())
    if get_mongo_client() is None:
        return plan_id
    col = get_rebalance_plans_collection()
    doc = {
        **record,
        "plan_id": plan_id,
        "user_id": user_id,
    }
    await col.insert_one(doc)
    return plan_id


def get_ai_centre_orchestrator() -> AICentreOrchestratorProtocol:
    """Build the production AI Centre orchestrator (4-agent LangGraph by default)."""

    router_component = LLMQueryRouter()
    retrieval_component = HybridRetrievalService(embed_query=embeddings.embed_query)
    if _use_langgraph_orchestrator():
        try:
            from app.ai_centre.orchestration.graph import (
                LangGraphAICentreOrchestrator,
            )

            return LangGraphAICentreOrchestrator(
                router=router_component,
                retrieval=retrieval_component,
                memory_store=_default_optional_memory_store(),
                plan_saver=_default_plan_saver,
                user_document_loader=list_user_document_inventory,
                include_agent_trace=True,
            )
        except Exception:
            logger.exception(
                "Failed to initialize LangGraphAICentreOrchestrator; falling back to AICentreOrchestrator"
            )

    return AICentreOrchestrator(
        router=router_component,
        retrieval=retrieval_component,
        user_document_loader=list_user_document_inventory,
    )


def get_ai_centre_session_store() -> AICentreSessionStore:
    """Build the MongoDB-backed session store for the AI Centre."""

    return AICentreSessionStore(
        sessions_collection=get_ai_centre_sessions_collection(),
        messages_collection=get_ai_centre_messages_collection(),
    )


def get_optional_session_store(request: Request) -> AICentreSessionStore | None:
    """Resolve the session store when overridden in tests or when MongoDB is connected."""

    override = request.app.dependency_overrides.get(get_ai_centre_session_store)
    if override is not None:
        return override()
    if get_mongo_client() is None:
        return None
    return get_ai_centre_session_store()


def get_user_memory_store() -> UserMemoryStore:
    """Build the MongoDB-backed user_memory store for the AI Centre."""

    return UserMemoryStore(collection=get_user_memory_collection())


def _authenticated_user_context(current_user: dict) -> AuthenticatedUserContext:
    """Build a trusted AI Centre identity context with normalized DB roles."""
    user_id = current_user.get("_id") or current_user.get("id")
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid token",
        )

    roles = user_roles_set(current_user)
    return AuthenticatedUserContext(user_id=str(user_id), roles=roles)


@router.post("/sessions", response_model=SessionSummary, status_code=status.HTTP_201_CREATED)
async def create_session(
    payload: CreateSessionRequest | None = None,
    current_user: dict = Depends(get_current_user),
    session_store: AICentreSessionStore = Depends(get_ai_centre_session_store),
) -> SessionSummary:
    """Create a new conversation session owned by the authenticated user."""

    authenticated_user = _authenticated_user_context(current_user)
    return await session_store.create_session(
        user_id=authenticated_user.user_id,
        title=payload.title if payload is not None else None,
    )


@router.get("/sessions", response_model=SessionListResponse)
async def list_sessions(
    current_user: dict = Depends(get_current_user),
    session_store: AICentreSessionStore = Depends(get_ai_centre_session_store),
) -> SessionListResponse:
    """List conversation sessions belonging to the authenticated user."""

    authenticated_user = _authenticated_user_context(current_user)
    sessions = await session_store.list_sessions(user_id=authenticated_user.user_id)
    return SessionListResponse(sessions=sessions)


@router.get("/sessions/{session_id}/messages", response_model=SessionMessagesResponse)
async def get_session_messages(
    session_id: str,
    request: Request = None,  # type: ignore[assignment]
    current_user: dict = Depends(get_current_user),
    session_store: AICentreSessionStore = Depends(get_ai_centre_session_store),
) -> SessionMessagesResponse:
    """Retrieve ordered messages for one owned conversation session."""

    authenticated_user = _authenticated_user_context(current_user)
    try:
        session, messages = await session_store.list_messages(
            user_id=authenticated_user.user_id,
            session_id=session_id,
        )
    except SessionNotFoundError as exc:
        emit_audit_event(
            "ownership.denied",
            outcome="denied",
            actor_user_id=authenticated_user.user_id,
            target_type="ai_centre_session",
            target_id=session_id,
            reason="session_not_found_or_not_owned",
            request=request,
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Session not found",
        ) from exc
    return SessionMessagesResponse(session=session, messages=messages)


@router.delete("/sessions/{session_id}", response_model=DeleteSessionResponse)
async def delete_session(
    session_id: str,
    request: Request = None,  # type: ignore[assignment]
    current_user: dict = Depends(get_current_user),
    session_store: AICentreSessionStore = Depends(get_ai_centre_session_store),
) -> DeleteSessionResponse:
    """Delete one conversation session and its messages for the authenticated user."""

    authenticated_user = _authenticated_user_context(current_user)
    try:
        await session_store.delete_session(
            user_id=authenticated_user.user_id,
            session_id=session_id,
        )
    except SessionNotFoundError as exc:
        emit_audit_event(
            "ownership.denied",
            outcome="denied",
            actor_user_id=authenticated_user.user_id,
            target_type="ai_centre_session",
            target_id=session_id,
            reason="session_not_found_or_not_owned",
            request=request,
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Session not found",
        ) from exc
    return DeleteSessionResponse(success=True, session_id=session_id)


@router.get("/memory", response_model=UserMemoryResponse)
async def get_user_memory(
    current_user: dict = Depends(get_current_user),
    memory_store: UserMemoryStore = Depends(get_user_memory_store),
) -> UserMemoryResponse:
    """Return the authenticated user's durable investor memory profile."""

    authenticated_user = _authenticated_user_context(current_user)
    profile = await memory_store.get_memory(user_id=authenticated_user.user_id)
    return memory_store.to_response(profile)


@router.put("/memory", response_model=UserMemoryResponse)
async def update_user_memory(
    payload: UpdateUserMemoryRequest,
    current_user: dict = Depends(get_current_user),
    memory_store: UserMemoryStore = Depends(get_user_memory_store),
) -> UserMemoryResponse:
    """Update the authenticated user's durable investor preferences."""

    authenticated_user = _authenticated_user_context(current_user)
    updated = await memory_store.update_memory(
        user_id=authenticated_user.user_id,
        payload=payload,
    )
    return memory_store.to_response(updated)


@router.post("/memory/notes", response_model=UserMemoryResponse, status_code=status.HTTP_201_CREATED)
async def add_user_memory_note(
    payload: AddMemoryNoteRequest,
    current_user: dict = Depends(get_current_user),
    memory_store: UserMemoryStore = Depends(get_user_memory_store),
) -> UserMemoryResponse:
    """Add one bounded durable note to the authenticated user's memory."""

    authenticated_user = _authenticated_user_context(current_user)
    try:
        updated = await memory_store.add_note(
            user_id=authenticated_user.user_id,
            payload=payload,
        )
    except MemoryLimitExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    return memory_store.to_response(updated)


@router.delete("/memory/notes/{note_id}", response_model=UserMemoryResponse)
async def delete_user_memory_note(
    note_id: str,
    current_user: dict = Depends(get_current_user),
    memory_store: UserMemoryStore = Depends(get_user_memory_store),
) -> UserMemoryResponse:
    """Delete one stored note belonging to the authenticated user."""

    authenticated_user = _authenticated_user_context(current_user)
    try:
        updated = await memory_store.delete_note(
            user_id=authenticated_user.user_id,
            note_id=note_id,
        )
    except MemoryNoteNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Memory note not found",
        ) from exc
    return memory_store.to_response(updated)


@router.delete("/memory", response_model=DeleteMemoryResponse)
async def clear_user_memory(
    current_user: dict = Depends(get_current_user),
    memory_store: UserMemoryStore = Depends(get_user_memory_store),
) -> DeleteMemoryResponse:
    """Clear all stored durable preferences and notes for the authenticated user."""

    authenticated_user = _authenticated_user_context(current_user)
    await memory_store.clear_memory(user_id=authenticated_user.user_id)
    return DeleteMemoryResponse(success=True, cleared=True)


@router.post("/query", response_model=OrchestrationResponse)
async def query_ai_centre(
    payload: AICentreQueryRequest,
    request: Request = None,  # type: ignore[assignment]
    current_user: dict = Depends(get_current_user),
    orchestrator: AICentreOrchestratorProtocol = Depends(get_ai_centre_orchestrator),
    session_store: AICentreSessionStore | None = Depends(get_optional_session_store),
) -> OrchestrationResponse:
    """Run one authenticated query through the central AI Centre orchestrator."""

    authenticated_user = _authenticated_user_context(current_user)
    filters = (
        QueryFilters(tickers=[payload.ticker])
        if payload.ticker is not None
        else None
    )

    async def _run_orchestration(recent_turns=()) -> OrchestrationResponse:
        try:
            kwargs: dict[str, Any] = {
                "authenticated_user": authenticated_user,
                "recent_session_turns": recent_turns,
                "query_filters": filters,
            }
            if payload.session_id is not None and hasattr(orchestrator, "_graph"):
                kwargs["session_id"] = payload.session_id
            return await orchestrator.run(payload.question, **kwargs)
        except Exception as exc:
            logger.error("Unexpected AI Centre orchestration failure")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="AI Centre request failed",
            ) from exc

    if payload.session_id is None:
        return await _run_orchestration()

    if session_store is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database connection not available",
        )

    async with _session_locks.acquire(authenticated_user.user_id, payload.session_id):
        try:
            recent_turns = await session_store.load_recent_turns(
                user_id=authenticated_user.user_id,
                session_id=payload.session_id,
            )
        except SessionNotFoundError as exc:
            emit_audit_event(
                "ownership.denied",
                outcome="denied",
                actor_user_id=authenticated_user.user_id,
                target_type="ai_centre_session",
                target_id=payload.session_id,
                reason="session_not_found_or_not_owned",
                request=request,
            )
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Session not found",
            ) from exc

        response = await _run_orchestration(recent_turns)

        if response.success and not response.interrupted:
            assistant_text = (
                response.clarification_question
                if response.needs_clarification
                else response.answer
            )
            if assistant_text and assistant_text.strip():
                await session_store.append_turn(
                    user_id=authenticated_user.user_id,
                    session_id=payload.session_id,
                    user_query=payload.question,
                    assistant_response=assistant_text,
                )
        if response.session_id is None:
            response = response.model_copy(update={"session_id": payload.session_id})

        return response


@router.post("/query/stream")
async def stream_ai_centre_query(
    payload: AICentreQueryRequest,
    request: Request = None,  # type: ignore[assignment]
    current_user: dict = Depends(get_current_user),
    orchestrator: AICentreOrchestratorProtocol = Depends(get_ai_centre_orchestrator),
    session_store: AICentreSessionStore | None = Depends(get_optional_session_store),
):
    """Stream AI Centre orchestration status, tokens, interrupt proposals, and final payload over SSE."""

    authenticated_user = _authenticated_user_context(current_user)
    filters = (
        QueryFilters(tickers=[payload.ticker])
        if payload.ticker is not None
        else None
    )

    recent_turns = ()
    if payload.session_id is not None:
        if session_store is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Database connection not available",
            )
        try:
            recent_turns = await session_store.load_recent_turns(
                user_id=authenticated_user.user_id,
                session_id=payload.session_id,
            )
        except SessionNotFoundError as exc:
            emit_audit_event(
                "ownership.denied",
                outcome="denied",
                actor_user_id=authenticated_user.user_id,
                target_type="ai_centre_session",
                target_id=payload.session_id,
                reason="session_not_found_or_not_owned",
                request=request,
            )
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Session not found",
            ) from exc

    async def event_generator():
        yield ": ping\n\n"
        try:
            async with AsyncExitStack() as stack:
                if payload.session_id is not None:
                    await stack.enter_async_context(
                        _session_locks.acquire(
                            authenticated_user.user_id,
                            payload.session_id,
                        )
                    )
                if hasattr(orchestrator, "astream_run"):
                    final_payload: dict[str, Any] | None = None
                    async for event in orchestrator.astream_run(
                        payload.question,
                        authenticated_user=authenticated_user,
                        recent_session_turns=recent_turns,
                        query_filters=filters,
                        session_id=payload.session_id,
                    ):
                        if event.get("type") in {"done", "interrupt"}:
                            final_payload = event.get("data")
                        yield f"data: {json.dumps(event, default=str)}\n\n"

                    if (
                        payload.session_id is not None
                        and session_store is not None
                        and isinstance(final_payload, dict)
                        and final_payload.get("success")
                        and not final_payload.get("interrupted")
                    ):
                        assistant_text = (
                            final_payload.get("clarification_question")
                            if final_payload.get("needs_clarification")
                            else final_payload.get("answer")
                        )
                        if isinstance(assistant_text, str) and assistant_text.strip():
                            await session_store.append_turn(
                                user_id=authenticated_user.user_id,
                                session_id=payload.session_id,
                                user_query=payload.question,
                                assistant_response=assistant_text,
                            )
                else:
                    response = await orchestrator.run(
                        payload.question,
                        authenticated_user=authenticated_user,
                        recent_session_turns=recent_turns,
                        query_filters=filters,
                    )
                    if response.session_id is None:
                        response = response.model_copy(update={"session_id": payload.session_id})
                    if response.success and response.answer:
                        yield f"data: {json.dumps({'type': 'token', 'text': response.answer})}\n\n"
                        if payload.session_id is not None and session_store is not None:
                            await session_store.append_turn(
                                user_id=authenticated_user.user_id,
                                session_id=payload.session_id,
                                user_query=payload.question,
                                assistant_response=response.answer,
                            )
                    yield f"data: {json.dumps({'type': 'done', 'data': response.model_dump(mode='json')})}\n\n"
        except Exception:
            logger.error("Unexpected AI Centre SSE streaming failure")
            yield f"data: {json.dumps({'type': 'error', 'error': 'AI Centre streaming failed'})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Content-Type": "text/event-stream",
            "Connection": "keep-alive",
        },
    )


@router.post("/resume", response_model=OrchestrationResponse)
async def resume_ai_centre(
    payload: AICentreResumeRequest,
    request: Request = None,  # type: ignore[assignment]
    current_user: dict = Depends(get_current_user),
    orchestrator: AICentreOrchestratorProtocol = Depends(get_ai_centre_orchestrator),
    session_store: AICentreSessionStore | None = Depends(get_optional_session_store),
) -> OrchestrationResponse:
    """Resume a human-approval interrupt on an owned AI Centre session."""

    authenticated_user = _authenticated_user_context(current_user)
    if session_store is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database connection not available",
        )

    async with _session_locks.acquire(authenticated_user.user_id, payload.session_id):
        try:
            await session_store.get_session(
                user_id=authenticated_user.user_id,
                session_id=payload.session_id,
            )
        except SessionNotFoundError as exc:
            emit_audit_event(
                "ownership.denied",
                outcome="denied",
                actor_user_id=authenticated_user.user_id,
                target_type="ai_centre_session",
                target_id=payload.session_id,
                reason="session_not_found_or_not_owned",
                request=request,
            )
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Session not found",
            ) from exc

        if not hasattr(orchestrator, "resume"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Active orchestrator does not support checkpoint resume",
            )

        from app.ai_centre.orchestration.graph import NoPendingApprovalError

        try:
            response = await orchestrator.resume(
                session_id=payload.session_id,
                authenticated_user=authenticated_user,
                approved=payload.approved,
                note=payload.note,
            )
        except NoPendingApprovalError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="No pending approval found for this session",
            ) from exc
        except Exception as exc:
            logger.error("Unexpected AI Centre resume failure")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="AI Centre resume failed",
            ) from exc

        if response.success and not response.interrupted and response.answer:
            action_label = "Approved" if payload.approved else "Declined"
            user_prompt = f"[{action_label} advisory action]"
            if payload.note:
                user_prompt = f"{user_prompt} {payload.note}"
            await session_store.append_turn(
                user_id=authenticated_user.user_id,
                session_id=payload.session_id,
                user_query=user_prompt,
                assistant_response=response.answer,
            )
        return response
