from __future__ import annotations

import json
from collections.abc import Sequence

from pydantic import ValidationError

from app.ai_centre.routing.prompts import build_router_prompt
from app.ai_centre.routing.schemas import QueryRouter, RouterDecision
from app.ai_centre.schemas.common import (
    AuthenticatedUserContext,
    QueryContext,
    RecentSessionTurn,
)
from app.llm.model_factory import get_text_provider
from app.llm.providers.base import (
    GenerationRequest,
    StructuredOutputConfig,
    TextGenerationProvider,
)


class RoutingError(RuntimeError):
    """Raised when a provider response cannot satisfy the routing contract."""


class LLMQueryRouter(QueryRouter):
    """Route queries through the configured provider and validate its output."""

    def __init__(self, provider: TextGenerationProvider | None = None) -> None:
        self._provider = provider

    def route(self, context: QueryContext) -> RouterDecision:
        """Return a validated decision; selected actions are never executed."""
        provider = self._provider or get_text_provider()
        
        try:
            response = provider.generate(
                GenerationRequest(
                    prompt=build_router_prompt(context),
                    structured_output=StructuredOutputConfig(
                        name="portsense_router_decision",
                        schema=RouterDecision.model_json_schema(),
                        strict=False,
                    ),
                )
            )
        except Exception as exc:
            raise RoutingError("Router provider generation failed") from exc

        payload = response.structured_output
        if payload is None and response.text.strip():
            try:
                payload = json.loads(response.text)
            except json.JSONDecodeError as exc:
                raise RoutingError(
                    "Router provider returned malformed structured output"
                ) from exc

        if not isinstance(payload, dict):
            raise RoutingError("Router provider returned no structured decision")

        try:
            return RouterDecision.model_validate(payload)
        except ValidationError as exc:
            raise RoutingError("Router provider returned an invalid decision") from exc


def route_query(
    original_query: str,
    *,
    authenticated_user: AuthenticatedUserContext | dict[str, object],
    recent_session_turns: Sequence[RecentSessionTurn | dict[str, object]] = (),
    provider: TextGenerationProvider | None = None,
) -> RouterDecision:
    """Convenience entry point that preserves the original query separately."""
    context = QueryContext(
        original_query=original_query,
        rewritten_query=original_query,
        authenticated_user=(
            authenticated_user
            if isinstance(authenticated_user, AuthenticatedUserContext)
            else AuthenticatedUserContext.model_validate(authenticated_user)
        ),
        recent_session_turns=[
            turn
            if isinstance(turn, RecentSessionTurn)
            else RecentSessionTurn.model_validate(turn)
            for turn in recent_session_turns
        ],
    )
    return LLMQueryRouter(provider=provider).route(context)