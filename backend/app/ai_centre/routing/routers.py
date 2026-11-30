from __future__ import annotations

from copy import deepcopy
import json
from collections.abc import Mapping, Sequence
from typing import Any

from langchain_core.messages import HumanMessage
from pydantic import ValidationError

from app.ai_centre.routing.prompts import build_router_prompt
from app.ai_centre.routing.schemas import QueryRouter, RouterDecision
from app.ai_centre.schemas.common import (
    AuthenticatedUserContext,
    QueryContext,
    RecentSessionTurn,
    UserDocumentSummary,
)
from app.llm.model_factory import get_chat_adapter, get_text_provider
from app.llm.providers.base import (
    ChatModelAdapter,
    GenerationRequest,
    ModelTask,
    StructuredOutputConfig,
    TextGenerationProvider,
)

_DEFAULT_GET_TEXT_PROVIDER = get_text_provider


_UNSUPPORTED_SCHEMA_KEYS = frozenset(
    {"$defs", "$schema", "additionalProperties", "default", "title"}
)


def _resolve_schema_node(
    node: Mapping[str, Any],
    defs: Mapping[str, Any],
    *,
    seen_refs: frozenset[str] = frozenset(),
) -> dict[str, Any]:
    working = deepcopy(dict(node))

    while "$ref" in working:
        ref = str(working.pop("$ref"))
        ref_name = ref.rsplit("/", 1)[-1]
        if ref_name in seen_refs:
            raise ValueError(f"Circular $ref detected in schema: {ref}")
        if ref_name not in defs:
            raise ValueError(f"Unresolved $ref in schema: {ref}")
        seen_refs = seen_refs | {ref_name}
        target = deepcopy(dict(defs[ref_name]))
        # Sibling metadata overrides target metadata when present.
        merged = {**target, **working}
        working = merged

    for key in _UNSUPPORTED_SCHEMA_KEYS:
        working.pop(key, None)

    if "anyOf" in working and isinstance(working["anyOf"], list):
        sanitized_branches: list[dict[str, Any]] = []
        has_null = False
        for branch in working["anyOf"]:
            if not isinstance(branch, Mapping):
                continue
            resolved_branch = _resolve_schema_node(
                branch, defs, seen_refs=seen_refs
            )
            if resolved_branch.get("type") == "null" and len(resolved_branch) == 1:
                has_null = True
                continue
            sanitized_branches.append(resolved_branch)

        if has_null and len(sanitized_branches) == 1:
            working.pop("anyOf")
            single = sanitized_branches[0]
            working = {**single, **working, "nullable": True}
        elif has_null and sanitized_branches:
            working["anyOf"] = sanitized_branches
            working["nullable"] = True
        else:
            working["anyOf"] = sanitized_branches

    if "properties" in working and isinstance(working["properties"], Mapping):
        working["properties"] = {
            prop_name: _resolve_schema_node(
                prop_schema, defs, seen_refs=seen_refs
            )
            for prop_name, prop_schema in working["properties"].items()
            if isinstance(prop_schema, Mapping)
        }

    if "items" in working:
        items = working["items"]
        if isinstance(items, Mapping):
            working["items"] = _resolve_schema_node(
                items, defs, seen_refs=seen_refs
            )
        elif isinstance(items, list):
            working["items"] = [
                _resolve_schema_node(item, defs, seen_refs=seen_refs)
                for item in items
                if isinstance(item, Mapping)
            ]

    if "prefixItems" in working and isinstance(working["prefixItems"], list):
        working["prefixItems"] = [
            _resolve_schema_node(item, defs, seen_refs=seen_refs)
            for item in working["prefixItems"]
            if isinstance(item, Mapping)
        ]

    return working


def build_gemini_compatible_schema(schema: Mapping[str, Any]) -> dict[str, Any]:
    """Inline $defs/$ref and strip constructs unsupported by Gemini structured output."""
    defs = schema.get("$defs")
    defs_map = defs if isinstance(defs, Mapping) else {}
    return _resolve_schema_node(schema, defs_map)


class RoutingError(RuntimeError):
    """Raised when a provider response cannot satisfy the routing contract."""


class LLMQueryRouter(QueryRouter):
    """Route queries through the configured provider-independent chat adapter and validate output."""

    def __init__(
        self,
        provider: TextGenerationProvider | None = None,
        *,
        chat_adapter: ChatModelAdapter | None = None,
        max_validation_retries: int = 1,
    ) -> None:
        if max_validation_retries < 0:
            raise ValueError("max_validation_retries cannot be negative")
        self._provider = provider
        self._chat_adapter = chat_adapter
        self._max_validation_retries = max_validation_retries
        self._router_schema = build_gemini_compatible_schema(
            RouterDecision.model_json_schema()
        )

    def _route_via_langchain(self, prompt: str, adapter: ChatModelAdapter) -> RouterDecision:
        max_attempts = self._max_validation_retries + 1
        last_error: RoutingError | None = None
        structured_runnable = adapter.with_structured_output(RouterDecision)

        for _ in range(max_attempts):
            try:
                raw_result = structured_runnable.invoke([HumanMessage(content=prompt)])
            except ValidationError as exc:
                last_error = RoutingError("Router provider returned an invalid decision")
                last_error.__cause__ = exc
                continue
            except Exception as exc:
                raise RoutingError("Router provider generation failed") from exc

            if isinstance(raw_result, RouterDecision):
                return raw_result
            if isinstance(raw_result, Mapping):
                try:
                    return RouterDecision.model_validate(dict(raw_result))
                except ValidationError as exc:
                    last_error = RoutingError("Router provider returned an invalid decision")
                    last_error.__cause__ = exc
                    continue
            last_error = RoutingError("Router provider returned no structured decision")

        assert last_error is not None
        raise last_error

    def route(self, context: QueryContext) -> RouterDecision:
        """Return a validated decision; selected actions are never executed."""
        prompt = build_router_prompt(context)
        if self._chat_adapter is not None:
            return self._route_via_langchain(prompt, self._chat_adapter)

        if self._provider is None and get_text_provider is _DEFAULT_GET_TEXT_PROVIDER:
            adapter = get_chat_adapter(ModelTask.ROUTER)
            return self._route_via_langchain(prompt, adapter)

        provider = self._provider or get_text_provider()
        max_attempts = self._max_validation_retries + 1
        last_error: RoutingError | None = None

        for _ in range(max_attempts):
            try:
                response = provider.generate(
                    GenerationRequest(
                        prompt=prompt,
                        structured_output=StructuredOutputConfig(
                            name="portsense_router_decision",
                            schema=self._router_schema,
                            strict=False,
                        ),
                    )
                )
            except Exception as exc:
                raise RoutingError("Router provider generation failed") from exc

            payload = response.structured_output
            if payload is None and isinstance(response.text, str) and response.text.strip():
                try:
                    payload = json.loads(response.text)
                except json.JSONDecodeError as exc:
                    last_error = RoutingError(
                        "Router provider returned malformed structured output"
                    )
                    last_error.__cause__ = exc
                    continue

            if not isinstance(payload, dict):
                last_error = RoutingError(
                    "Router provider returned no structured decision"
                )
                continue

            try:
                return RouterDecision.model_validate(payload)
            except ValidationError as exc:
                last_error = RoutingError(
                    "Router provider returned an invalid decision"
                )
                last_error.__cause__ = exc
                continue

        assert last_error is not None
        raise last_error


def route_query(
    original_query: str,
    *,
    authenticated_user: AuthenticatedUserContext | dict[str, object],
    recent_session_turns: Sequence[RecentSessionTurn | dict[str, object]] = (),
    user_documents: Sequence[UserDocumentSummary | dict[str, object]] = (),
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
        user_documents=[
            doc
            if isinstance(doc, UserDocumentSummary)
            else UserDocumentSummary.model_validate(doc)
            for doc in user_documents
        ],
    )
    return LLMQueryRouter(provider=provider).route(context)