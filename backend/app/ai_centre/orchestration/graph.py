"""Four-agent LangGraph StateGraph orchestration with MongoDBSaver and interrupt() approval."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from threading import Lock
from typing import Any, TypedDict
from uuid import uuid4

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from app.ai_centre.agents import (
    ApprovalDecision,
    ApprovalProposal,
    MARKET_RESEARCH_TOOLS,
    MarketResearchAgent,
    PORTFOLIO_RISK_TOOLS,
    PortfolioRiskAgent,
    RebalancePlanSaver,
    RebalancingAdvisoryAgent,
    SupervisorAgent,
    build_advisory_notes,
)
from app.ai_centre.generation.generator import GenerationError, ProviderAnswerGenerator
from app.ai_centre.generation.schemas import GeneratedAnswer, GenerationContext
from app.ai_centre.memory import UserMemoryStore
from app.ai_centre.memory.store import summarize_user_memory
from app.ai_centre.orchestration.checkpointer import (
    build_tenant_thread_id,
    get_langgraph_checkpointer,
    verify_thread_ownership,
)
from app.ai_centre.orchestration.orchestrators import (
    DEFAULT_MAX_TOOL_TICKERS,
    _merge_query_filters,
    build_success_response,
    citations_are_valid,
    classify_routing_error_message,
    evaluate_evidence,
    execute_tools_for_execution,
    load_user_document_summaries,
    log_routing_failure,
    retrieve_with_personal_fallback,
)
from app.ai_centre.orchestration.schemas import (
    ExecutionContext,
    OrchestrationResponse,
    RetrievalEvidenceStatus,
)
from app.ai_centre.retrieval.schemas import (
    RetrievalService,
    RetrievedDocumentReference,
)
from app.ai_centre.routing.schemas import QueryIntent, QueryRouter, RouterDecision
from app.ai_centre.schemas.common import (
    AuthenticatedUserContext,
    QueryContext,
    QueryFilters,
    RecentSessionTurn,
    UserDocumentSummary,
)
from app.ai_centre.tools.executor import BusinessToolExecutor
from app.ai_centre.tools.schemas import ToolExecutionResult
from app.database.db import get_mongo_client
from app.infrastructure.observability.audit import emit_audit_event


class NoPendingApprovalError(LookupError):
    """Raised when resuming a session that has no pending human-approval interrupt."""


class AICentreGraphState(TypedDict, total=False):
    """Typed LangGraph state for one 4-agent AI Centre orchestration turn."""

    # Server-derived request inputs (never populated from client/LLM output)
    original_query: str
    authenticated_user: AuthenticatedUserContext
    session_id: str | None
    recent_session_turns: list[RecentSessionTurn]
    explicit_filters: QueryFilters | None
    stream_defer_generation: bool

    # User-scoped durable preferences (non-authoritative)
    user_memory: dict[str, Any]
    memory_applied: bool

    # Supervisor / Router outputs
    query_context: QueryContext
    router_decision: RouterDecision | None
    routing_error: str | None

    # Disjoint Portfolio & Risk specialist outputs
    portfolio_tool_results: list[ToolExecutionResult]
    portfolio_agent_ran: bool

    # Disjoint Market & Research specialist outputs
    market_tool_results: list[ToolExecutionResult]
    retrieved_documents: list[RetrievedDocumentReference]
    retrieval_status: RetrievalEvidenceStatus
    retrieval_error: str | None
    market_agent_ran: bool

    # Merged tool results (populated in evaluate_evidence or execute_tools_node)
    tool_results: list[ToolExecutionResult]

    # Evidence evaluation
    evidence_usable: bool
    evidence_error: str | None

    # Rebalancing / Advisory + HITL interrupt outputs
    advisory_notes: str | None
    advisory_ran: bool
    approval_status: str | None
    saved_plan_id: str | None

    # Generation & citation validation
    generated_answer: GeneratedAnswer | None
    generation_error: str | None
    citations_valid: bool

    # Final response
    response: OrchestrationResponse


_compiled_ai_centre_graph: Any | None = None
_compiled_graph_lock = Lock()


def _require_orchestrator(config: RunnableConfig) -> LangGraphAICentreOrchestrator:
    configurable = config.get("configurable") if isinstance(config, dict) else None
    orchestrator = configurable.get("orchestrator") if isinstance(configurable, dict) else None
    if orchestrator is None:
        raise RuntimeError("Missing orchestrator instance in LangGraph RunnableConfig")
    return orchestrator


async def _dispatch_route(state: AICentreGraphState, config: RunnableConfig) -> dict:
    return await _require_orchestrator(config).route_node(state)


async def _dispatch_clarify(state: AICentreGraphState, config: RunnableConfig) -> dict:
    return await _require_orchestrator(config).clarify_node(state)


async def _dispatch_portfolio_risk(state: AICentreGraphState, config: RunnableConfig) -> dict:
    return await _require_orchestrator(config).portfolio_risk_node(state)


async def _dispatch_market_research(state: AICentreGraphState, config: RunnableConfig) -> dict:
    return await _require_orchestrator(config).market_research_node(state)


async def _dispatch_evaluate_evidence(state: AICentreGraphState, config: RunnableConfig) -> dict:
    return await _require_orchestrator(config).evaluate_evidence_node(state)


async def _dispatch_rebalancing_advisory(state: AICentreGraphState, config: RunnableConfig) -> dict:
    return await _require_orchestrator(config).rebalancing_advisory_node(state)


async def _dispatch_generate(state: AICentreGraphState, config: RunnableConfig) -> dict:
    return await _require_orchestrator(config).generate_node(state)


async def _dispatch_validate_citations(state: AICentreGraphState, config: RunnableConfig) -> dict:
    return await _require_orchestrator(config).validate_citations_node(state)


async def _dispatch_finalize_response(state: AICentreGraphState, config: RunnableConfig) -> dict:
    return await _require_orchestrator(config).finalize_response_node(state)


def _route_edge(state: AICentreGraphState) -> str | list[str]:
    if state.get("routing_error"):
        return "finalize_response"
    decision = state.get("router_decision")
    if decision is None:
        return "finalize_response"
    if decision.needs_clarification:
        return "clarify"

    branches = SupervisorAgent.select_specialist_branches(decision)
    return branches


def _evidence_edge(state: AICentreGraphState) -> str:
    if not state.get("evidence_usable"):
        return "finalize_response"
    decision = state.get("router_decision")
    if decision is not None and (
        decision.intent is QueryIntent.REBALANCING_ADVISORY or decision.requires_approval
    ):
        return "rebalancing_advisory"
    if state.get("stream_defer_generation"):
        return "finalize_response"
    return "generate"


def _rebalancing_edge(state: AICentreGraphState) -> str:
    if state.get("stream_defer_generation"):
        return "finalize_response"
    return "generate"


def _generation_edge(state: AICentreGraphState) -> str:
    if state.get("generation_error") or state.get("generated_answer") is None:
        return "finalize_response"
    return "validate_citations"


def build_ai_centre_compiled_graph(checkpointer: Any | None = None):
    """Compile the 4-agent StateGraph topology with optional durable checkpointer."""
    builder = StateGraph(AICentreGraphState)
    builder.add_node("route", _dispatch_route)
    builder.add_node("clarify", _dispatch_clarify)
    builder.add_node("portfolio_risk", _dispatch_portfolio_risk)
    builder.add_node("market_research", _dispatch_market_research)
    builder.add_node("evaluate_evidence", _dispatch_evaluate_evidence)
    builder.add_node("rebalancing_advisory", _dispatch_rebalancing_advisory)
    builder.add_node("generate", _dispatch_generate)
    builder.add_node("validate_citations", _dispatch_validate_citations)
    builder.add_node("finalize_response", _dispatch_finalize_response)

    builder.add_edge(START, "route")
    builder.add_conditional_edges(
        "route",
        _route_edge,
        {
            "clarify": "clarify",
            "portfolio_risk": "portfolio_risk",
            "market_research": "market_research",
            "evaluate_evidence": "evaluate_evidence",
            "finalize_response": "finalize_response",
        },
    )
    builder.add_edge("clarify", "finalize_response")
    builder.add_edge("portfolio_risk", "evaluate_evidence")
    builder.add_edge("market_research", "evaluate_evidence")
    builder.add_conditional_edges(
        "evaluate_evidence",
        _evidence_edge,
        {
            "rebalancing_advisory": "rebalancing_advisory",
            "generate": "generate",
            "finalize_response": "finalize_response",
        },
    )
    builder.add_conditional_edges(
        "rebalancing_advisory",
        _rebalancing_edge,
        {
            "generate": "generate",
            "finalize_response": "finalize_response",
        },
    )
    builder.add_conditional_edges(
        "generate",
        _generation_edge,
        {
            "validate_citations": "validate_citations",
            "finalize_response": "finalize_response",
        },
    )
    builder.add_edge("validate_citations", "finalize_response")
    builder.add_edge("finalize_response", END)
    active_checkpointer = (
        checkpointer
        if checkpointer is not None
        else get_langgraph_checkpointer(prefer_mongodb=get_mongo_client() is not None)
    )
    return builder.compile(checkpointer=active_checkpointer)


def get_compiled_ai_centre_graph(checkpointer: Any | None = None):
    """Return the process-wide cached compiled 4-agent StateGraph."""
    if checkpointer is not None:
        return build_ai_centre_compiled_graph(checkpointer=checkpointer)
    global _compiled_ai_centre_graph
    cached = _compiled_ai_centre_graph
    if cached is not None:
        return cached
    with _compiled_graph_lock:
        if _compiled_ai_centre_graph is None:
            _compiled_ai_centre_graph = build_ai_centre_compiled_graph()
        return _compiled_ai_centre_graph


def reset_compiled_ai_centre_graph_cache() -> None:
    """Clear the cached compiled StateGraph (for tests)."""
    global _compiled_ai_centre_graph
    with _compiled_graph_lock:
        _compiled_ai_centre_graph = None


def _agents_list(state: AICentreGraphState) -> list[str]:
    agents = ["supervisor"]
    if state.get("portfolio_agent_ran"):
        agents.append("portfolio_risk")
    if state.get("market_agent_ran"):
        agents.append("market_research")
    if state.get("advisory_ran"):
        agents.append("rebalancing")
    return agents


class LangGraphAICentreOrchestrator:
    """Four-agent LangGraph orchestrator with MongoDBSaver, user_memory, interrupt(), and streaming."""

    def __init__(
        self,
        *,
        router: QueryRouter,
        retrieval: RetrievalService | None = None,
        tool_executor: BusinessToolExecutor | None = None,
        generator: ProviderAnswerGenerator | None = None,
        memory_store: UserMemoryStore | None = None,
        plan_saver: RebalancePlanSaver | None = None,
        timeout_seconds: float = 30.0,
        max_concurrent_tools: int = 3,
        max_tool_tickers: int = DEFAULT_MAX_TOOL_TICKERS,
        compiled_graph: Any | None = None,
        checkpointer: Any | None = None,
        user_document_loader: Callable[[str], Sequence[UserDocumentSummary | Mapping[str, Any]]] | None = None,
        include_agent_trace: bool = False,
    ) -> None:
        if timeout_seconds <= 0 or max_concurrent_tools <= 0 or max_tool_tickers <= 0:
            raise ValueError("Orchestration limits must be positive")
        self._router = router
        self._retrieval = retrieval
        self._tool_executor = (
            tool_executor if tool_executor is not None else BusinessToolExecutor()
        )
        self._generator = (
            generator if generator is not None else ProviderAnswerGenerator()
        )
        self._memory_store = memory_store
        self._plan_saver = plan_saver
        self._timeout_seconds = timeout_seconds
        self._tool_semaphore = asyncio.Semaphore(max_concurrent_tools)
        self._max_tool_tickers = max_tool_tickers
        self._user_document_loader = user_document_loader
        self._include_agent_trace = include_agent_trace

        self._supervisor = SupervisorAgent(router=self._router, generator=self._generator)
        self._portfolio_agent = PortfolioRiskAgent(
            tool_executor=self._tool_executor,
            max_concurrent_tools=max_concurrent_tools,
            max_tool_tickers=max_tool_tickers,
        )
        self._market_agent = MarketResearchAgent(
            retrieval=self._retrieval,
            tool_executor=self._tool_executor,
            timeout_seconds=timeout_seconds,
            max_concurrent_tools=max_concurrent_tools,
            max_tool_tickers=max_tool_tickers,
        )
        self._rebalancing_agent = RebalancingAdvisoryAgent(plan_saver=self._plan_saver)

        self._graph = (
            compiled_graph
            if compiled_graph is not None
            else get_compiled_ai_centre_graph(checkpointer=checkpointer)
        )

    async def _load_user_memory_summary(self, user_id: str) -> dict[str, Any]:
        if self._memory_store is None:
            return {}
        try:
            profile = await asyncio.wait_for(
                self._memory_store.get_memory(user_id=user_id),
                timeout=min(5.0, self._timeout_seconds),
            )
            return summarize_user_memory(profile)
        except Exception:
            return {}

    async def route_node(self, state: AICentreGraphState) -> dict:
        user_id = state["authenticated_user"].user_id
        try:
            user_documents, user_memory = await asyncio.gather(
                load_user_document_summaries(
                    user_id,
                    user_document_loader=self._user_document_loader,
                    retrieval=self._retrieval,
                    timeout_seconds=self._timeout_seconds,
                ),
                self._load_user_memory_summary(user_id),
            )
            query = QueryContext(
                original_query=state["original_query"],
                rewritten_query=state["original_query"],
                authenticated_user=state["authenticated_user"],
                recent_session_turns=list(state.get("recent_session_turns") or ()),
                user_documents=user_documents,
            )
        except Exception:
            return {"routing_error": "Invalid query context"}

        try:
            decision = await asyncio.wait_for(
                asyncio.to_thread(self._supervisor.route, query),
                timeout=self._timeout_seconds,
            )
        except Exception as exc:
            log_routing_failure(
                exc,
                orchestrator_name="LangGraphAICentreOrchestrator",
                session_id=state.get("session_id"),
                user_id=user_id,
            )
            return {"routing_error": classify_routing_error_message(exc)}

        if decision.needs_clarification:
            return {
                "query_context": query,
                "router_decision": decision,
                "routing_error": None,
                "user_memory": user_memory,
                "memory_applied": bool(user_memory),
            }

        merged_filters = _merge_query_filters(
            decision.filters,
            state.get("explicit_filters"),
            original_query=state["original_query"],
        )
        if merged_filters != decision.filters:
            decision = decision.model_copy(update={"filters": merged_filters})

        updated_query = query.model_copy(
            update={"rewritten_query": decision.rewritten_query}
        )
        return {
            "query_context": updated_query,
            "router_decision": decision,
            "routing_error": None,
            "user_memory": user_memory,
            "memory_applied": bool(user_memory),
        }

    async def clarify_node(self, state: AICentreGraphState) -> dict:
        decision = state["router_decision"]
        assert decision is not None
        return {
            "response": OrchestrationResponse(
                success=True,
                session_id=state.get("session_id"),
                intent=decision.intent.value,
                needs_clarification=True,
                clarification_question=decision.clarification_question,
                agents_invoked=_agents_list(state) if self._include_agent_trace else [],
                memory_applied=bool(state.get("memory_applied", False)),
            )
        }

    def _execution_context(
        self,
        state: AICentreGraphState,
        *,
        tool_results_override: list[ToolExecutionResult] | None = None,
    ) -> ExecutionContext:
        decision = state["router_decision"]
        query = state["query_context"]
        assert decision is not None
        resolved_tools = (
            tool_results_override
            if tool_results_override is not None
            else self._merged_tool_results(state)
        )
        return ExecutionContext(
            query=query,
            router_decision=decision,
            retrieved_documents=list(state.get("retrieved_documents") or ()),
            tool_results=resolved_tools,
            retrieval_status=state.get(
                "retrieval_status", RetrievalEvidenceStatus.NOT_REQUESTED
            ),
            retrieval_error=state.get("retrieval_error"),
            user_memory=dict(state.get("user_memory") or {}),
            advisory_notes=state.get("advisory_notes"),
        )

    @staticmethod
    def _merged_tool_results(state: AICentreGraphState) -> list[ToolExecutionResult]:
        direct = list(state.get("tool_results") or ())
        if direct:
            return direct
        portfolio_res = list(state.get("portfolio_tool_results") or ())
        market_res = list(state.get("market_tool_results") or ())
        if not portfolio_res and not market_res:
            return []
        decision = state.get("router_decision")
        if decision is None or not decision.tools:
            return [*portfolio_res, *market_res]
        ordered: list[ToolExecutionResult] = []
        by_name: dict[str, list[ToolExecutionResult]] = {}
        for item in [*portfolio_res, *market_res]:
            by_name.setdefault(item.name.value, []).append(item)
        for tool_name in decision.tools:
            ordered.extend(by_name.pop(tool_name.value, []))
        for leftover in by_name.values():
            ordered.extend(leftover)
        return ordered

    async def portfolio_risk_node(self, state: AICentreGraphState) -> dict:
        execution = self._execution_context(state, tool_results_override=[])
        report = await self._portfolio_agent.run(execution)
        return {
            "portfolio_tool_results": report.tool_results,
            "portfolio_agent_ran": True,
        }

    async def market_research_node(self, state: AICentreGraphState) -> dict:
        execution = self._execution_context(state, tool_results_override=[])
        report, docs, status, error = await self._market_agent.run(execution)
        return {
            "market_tool_results": report.tool_results,
            "retrieved_documents": docs,
            "retrieval_status": status,
            "retrieval_error": error,
            "market_agent_ran": True,
        }

    async def retrieve_node(self, state: AICentreGraphState) -> dict:
        execution = self._execution_context(state, tool_results_override=[])
        documents, status, error = await retrieve_with_personal_fallback(
            execution,
            retrieval=self._retrieval,
            timeout_seconds=self._timeout_seconds,
        )
        return {
            "retrieved_documents": documents,
            "retrieval_status": status,
            "retrieval_error": error,
            "market_agent_ran": True,
        }

    async def execute_tools_node(self, state: AICentreGraphState) -> dict:
        execution = self._execution_context(state, tool_results_override=[])
        results = await execute_tools_for_execution(
            execution,
            tool_executor=self._tool_executor,
            tool_semaphore=self._tool_semaphore,
            max_tool_tickers=self._max_tool_tickers,
        )
        return {"tool_results": results}

    async def evaluate_evidence_node(self, state: AICentreGraphState) -> dict:
        decision = state["router_decision"]
        assert decision is not None
        merged_tools = self._merged_tool_results(state)
        usable, error = evaluate_evidence(
            decision,
            state.get("retrieved_documents") or (),
            merged_tools,
            state.get("retrieval_error"),
        )
        return {
            "tool_results": merged_tools,
            "evidence_usable": usable,
            "evidence_error": error,
        }

    async def rebalancing_advisory_node(self, state: AICentreGraphState) -> dict:
        execution = self._execution_context(state)
        decision = state["router_decision"]
        assert decision is not None

        advisory_notes, proposed_changes = build_advisory_notes(
            tool_results=execution.tool_results,
            user_memory=dict(state.get("user_memory") or {}),
        )
        if not decision.requires_approval:
            return {
                "advisory_notes": advisory_notes,
                "advisory_ran": True,
            }

        proposal = self._rebalancing_agent.build_proposal(
            execution=execution,
            advisory_notes=advisory_notes,
            proposed_changes=proposed_changes,
            session_id=state.get("session_id"),
        )
        user_id = state["authenticated_user"].user_id
        emit_audit_event(
            "ai_advisory.interrupt_requested",
            outcome="success",
            actor_user_id=user_id,
            target_type="rebalance_proposal",
            target_id=proposal.proposal_id,
            metadata={"action_type": proposal.action_type, "session_id": state.get("session_id")},
        )
        human_input = interrupt(proposal.model_dump(mode="json"))
        approval = ApprovalDecision.model_validate(
            human_input if isinstance(human_input, Mapping) else {"approved": bool(human_input)}
        )

        if approval.approved:
            plan_id = await self._rebalancing_agent.apply_approved_proposal(
                user_id=user_id,
                proposal=proposal,
                decision=approval,
            )
            emit_audit_event(
                "ai_advisory.approved",
                outcome="success",
                actor_user_id=user_id,
                target_type="rebalance_proposal",
                target_id=plan_id or proposal.proposal_id,
            )
            updated_notes = (
                f"{advisory_notes}\nHuman approval confirmed (plan saved id={plan_id or proposal.proposal_id})."
            )
            return {
                "advisory_notes": updated_notes,
                "advisory_ran": True,
                "approval_status": "approved",
                "saved_plan_id": plan_id or proposal.proposal_id,
            }

        emit_audit_event(
            "ai_advisory.rejected",
            outcome="denied",
            actor_user_id=user_id,
            target_type="rebalance_proposal",
            target_id=proposal.proposal_id,
            reason="user_declined",
        )
        return {
            "advisory_notes": f"{advisory_notes}\nUser declined saving/applying the proposed plan; no changes were made.",
            "advisory_ran": True,
            "approval_status": "rejected",
            "saved_plan_id": None,
        }

    async def generate_node(self, state: AICentreGraphState) -> dict:
        execution = self._execution_context(state)
        decision = state["router_decision"]
        assert decision is not None
        try:
            generated = await asyncio.wait_for(
                asyncio.to_thread(
                    self._supervisor.synthesize,
                    GenerationContext(
                        original_query=state["original_query"],
                        rewritten_query=decision.rewritten_query,
                        execution=execution,
                    ),
                ),
                timeout=self._timeout_seconds,
            )
            return {
                "generated_answer": generated,
                "generation_error": None,
            }
        except (GenerationError, asyncio.TimeoutError):
            return {
                "generated_answer": None,
                "generation_error": "Answer generation failed",
            }
        except Exception:
            return {
                "generated_answer": None,
                "generation_error": "Answer generation failed",
            }

    async def validate_citations_node(self, state: AICentreGraphState) -> dict:
        generated = state.get("generated_answer")
        if generated is None:
            return {
                "citations_valid": False,
                "generation_error": state.get("generation_error")
                or "Answer generation failed",
            }
        retrieved = state.get("retrieved_documents") or ()
        if not citations_are_valid(retrieved, generated.available_sources):
            return {
                "citations_valid": False,
                "generation_error": "Answer generation returned invalid source references",
            }
        return {
            "citations_valid": True,
            "generation_error": None,
        }

    async def finalize_response_node(self, state: AICentreGraphState) -> dict:
        existing_response = state.get("response")
        if existing_response is not None:
            return {"response": existing_response}

        session_id = state.get("session_id")
        routing_error = state.get("routing_error")
        if routing_error:
            return {
                "response": OrchestrationResponse(
                    success=False,
                    session_id=session_id,
                    error=routing_error,
                )
            }

        decision = state.get("router_decision")
        assert decision is not None
        tool_results = self._merged_tool_results(state)

        if not state.get("evidence_usable", False):
            return {
                "response": OrchestrationResponse(
                    success=False,
                    session_id=session_id,
                    intent=decision.intent.value,
                    tool_results=tool_results,
                    error=state.get("evidence_error") or "No usable evidence was returned",
                )
            }

        if state.get("stream_defer_generation"):
            return {"response": None}

        generation_error = state.get("generation_error")
        generated = state.get("generated_answer")
        if generation_error or generated is None or not state.get("citations_valid", False):
            return {
                "response": OrchestrationResponse(
                    success=False,
                    session_id=session_id,
                    intent=decision.intent.value,
                    tool_results=tool_results,
                    error=generation_error or "Answer generation failed",
                )
            }

        return {
            "response": build_success_response(
                intent=decision.intent.value,
                retrieved_documents=state.get("retrieved_documents") or (),
                tool_results=tool_results,
                generated=generated,
                session_id=session_id,
                agents_invoked=_agents_list(state) if self._include_agent_trace else [],
                memory_applied=bool(state.get("memory_applied", False)),
                approval_status=state.get("approval_status"),
                saved_plan_id=state.get("saved_plan_id"),
            )
        }

    @staticmethod
    def _route_edge(state: AICentreGraphState) -> str | list[str]:
        return _route_edge(state)

    @staticmethod
    def _evidence_edge(state: AICentreGraphState) -> str:
        return _evidence_edge(state)

    @staticmethod
    def _generation_edge(state: AICentreGraphState) -> str:
        return _generation_edge(state)

    def _build_initial_state(
        self,
        original_query: str,
        *,
        authenticated_user: AuthenticatedUserContext,
        recent_session_turns: Sequence[RecentSessionTurn],
        query_filters: QueryFilters | None,
        session_id: str | None,
        stream_defer_generation: bool = False,
    ) -> AICentreGraphState:
        return {
            "original_query": original_query,
            "authenticated_user": authenticated_user,
            "session_id": session_id,
            "recent_session_turns": list(recent_session_turns),
            "explicit_filters": query_filters,
            "stream_defer_generation": stream_defer_generation,
            "user_memory": {},
            "memory_applied": False,
            "router_decision": None,
            "routing_error": None,
            "portfolio_tool_results": [],
            "portfolio_agent_ran": False,
            "market_tool_results": [],
            "retrieved_documents": [],
            "retrieval_status": RetrievalEvidenceStatus.NOT_REQUESTED,
            "retrieval_error": None,
            "market_agent_ran": False,
            "tool_results": [],
            "evidence_usable": False,
            "evidence_error": None,
            "advisory_notes": None,
            "advisory_ran": False,
            "approval_status": None,
            "saved_plan_id": None,
            "generated_answer": None,
            "generation_error": None,
            "citations_valid": False,
            "response": None,  # type: ignore[typeddict-item]
        }

    def _run_config(
        self,
        *,
        authenticated_user: AuthenticatedUserContext,
        session_id: str | None,
    ) -> dict[str, Any]:
        thread_key = session_id or f"ephemeral-{uuid4().hex}"
        return {
            "recursion_limit": self._supervisor.max_recursion_limit,
            "configurable": {
                "orchestrator": self,
                "authenticated_user": authenticated_user,
                "thread_id": build_tenant_thread_id(authenticated_user.user_id, thread_key),
            },
        }

    @staticmethod
    def _extract_interrupt_response(
        final_state: Mapping[str, Any],
        *,
        session_id: str | None,
    ) -> OrchestrationResponse | None:
        interrupts = final_state.get("__interrupt__")
        if not interrupts:
            return None
        first = interrupts[0]
        proposal = getattr(first, "value", first)
        proposal_dict = dict(proposal) if isinstance(proposal, Mapping) else {"summary": str(proposal)}
        decision = final_state.get("router_decision")
        intent_val = decision.intent.value if decision is not None else QueryIntent.REBALANCING_ADVISORY.value
        return OrchestrationResponse(
            success=True,
            session_id=session_id,
            intent=intent_val,
            answer=str(proposal_dict.get("summary") or "Confirmation required to continue."),
            tool_results=list(final_state.get("tool_results") or ()),
            agents_invoked=_agents_list(final_state),  # type: ignore[arg-type]
            memory_applied=bool(final_state.get("memory_applied", False)),
            interrupted=True,
            pending_approval=proposal_dict,
        )

    async def run(
        self,
        original_query: str,
        *,
        authenticated_user: AuthenticatedUserContext,
        recent_session_turns: Sequence[RecentSessionTurn] = (),
        query_filters: QueryFilters | None = None,
        session_id: str | None = None,
    ) -> OrchestrationResponse:
        initial_state = self._build_initial_state(
            original_query,
            authenticated_user=authenticated_user,
            recent_session_turns=recent_session_turns,
            query_filters=query_filters,
            session_id=session_id,
            stream_defer_generation=False,
        )
        config = self._run_config(
            authenticated_user=authenticated_user,
            session_id=session_id,
        )
        final_state = await self._graph.ainvoke(initial_state, config=config)
        interrupted_resp = self._extract_interrupt_response(final_state, session_id=session_id)
        if interrupted_resp is not None:
            return interrupted_resp
        return final_state["response"]

    async def resume(
        self,
        *,
        session_id: str,
        authenticated_user: AuthenticatedUserContext,
        approved: bool,
        note: str | None = None,
    ) -> OrchestrationResponse:
        """Resume an interrupted rebalancing/advisory graph checkpoint for an owned session."""
        config = self._run_config(
            authenticated_user=authenticated_user,
            session_id=session_id,
        )
        thread_id = config["configurable"]["thread_id"]
        if not verify_thread_ownership(thread_id, authenticated_user.user_id):
            raise NoPendingApprovalError("Thread ownership mismatch")

        snapshot = await self._graph.aget_state(config)
        pending_interrupts = getattr(snapshot, "interrupts", None) or ()
        if not pending_interrupts:
            tasks = getattr(snapshot, "tasks", None) or ()
            has_task_interrupt = any(getattr(t, "interrupts", None) for t in tasks)
            if not has_task_interrupt:
                raise NoPendingApprovalError("No pending approval for this session")

        final_state = await self._graph.ainvoke(
            Command(resume={"approved": approved, "note": note}),
            config=config,
        )
        interrupted_resp = self._extract_interrupt_response(final_state, session_id=session_id)
        if interrupted_resp is not None:
            return interrupted_resp
        return final_state["response"]

    async def astream_run(
        self,
        original_query: str,
        *,
        authenticated_user: AuthenticatedUserContext,
        recent_session_turns: Sequence[RecentSessionTurn] = (),
        query_filters: QueryFilters | None = None,
        session_id: str | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Stream specialist status updates, tokens, interrupt proposals, and final response."""
        initial_state = self._build_initial_state(
            original_query,
            authenticated_user=authenticated_user,
            recent_session_turns=recent_session_turns,
            query_filters=query_filters,
            session_id=session_id,
            stream_defer_generation=True,
        )
        config = self._run_config(
            authenticated_user=authenticated_user,
            session_id=session_id,
        )

        _NODE_STATUS_LABELS: dict[str, tuple[str, str]] = {
            "route": (
                "Supervisor is analyzing your query & delegating...",
                "Supervisor routed query",
            ),
            "clarify": (
                "Preparing clarifying question...",
                "Clarification requested",
            ),
            "portfolio_risk": (
                "Portfolio & Risk Agent is analyzing holdings & risk metrics...",
                "Portfolio & Risk Agent completed",
            ),
            "market_research": (
                "Market & Research Agent is searching documents & market data...",
                "Market & Research Agent completed",
            ),
            "evaluate_evidence": (
                "Supervisor is evaluating gathered evidence & tool outputs...",
                "Evidence evaluation completed",
            ),
            "rebalancing_advisory": (
                "Rebalancing Advisory Agent is computing allocation recommendations...",
                "Rebalancing Advisory Agent completed",
            ),
            "generate": (
                "Supervisor is synthesizing final answer...",
                "Answer synthesis completed",
            ),
            "validate_citations": (
                "Validating citations & sources...",
                "Citations validated",
            ),
            "finalize_response": (
                "Finalizing response...",
                "Response ready",
            ),
        }

        yield {
            "type": "status",
            "node": "route",
            "state": "running",
            "label": _NODE_STATUS_LABELS["route"][0],
        }

        last_response: OrchestrationResponse | None = None
        async for update in self._graph.astream(
            initial_state,
            config=config,
            stream_mode="updates",
        ):
            if "__interrupt__" in update:
                interrupted_resp = self._extract_interrupt_response(
                    {"__interrupt__": update["__interrupt__"], "session_id": session_id},
                    session_id=session_id,
                )
                if interrupted_resp is not None:
                    yield {"type": "interrupt", "data": interrupted_resp.model_dump(mode="json")}
                    return
            for node_name, node_delta in update.items():
                if node_name == "__interrupt__":
                    continue
                done_label = _NODE_STATUS_LABELS.get(node_name, (node_name, node_name))[1]
                detail: str | None = None
                if node_name == "route" and isinstance(node_delta, Mapping):
                    decision = node_delta.get("router_decision")
                    if decision is not None:
                        tools_list = [t.value for t in (decision.tools or ())]
                        if tools_list:
                            detail = f"Supervisor delegating tools: {', '.join(tools_list)}"
                        else:
                            detail = f"Intent: {decision.intent.value}"
                elif node_name in {"portfolio_risk", "market_research"} and isinstance(node_delta, Mapping):
                    res_key = "portfolio_tool_results" if node_name == "portfolio_risk" else "market_tool_results"
                    tool_runs = node_delta.get(res_key) or []
                    if tool_runs:
                        summary_parts = [
                            f"{tr.name.value} ({'ok' if tr.success else 'failed'})"
                            for tr in tool_runs
                        ]
                        detail = f"Executed tools: {', '.join(summary_parts)}"
                yield {
                    "type": "status",
                    "node": node_name,
                    "state": "done",
                    "label": done_label,
                    **({"detail": detail} if detail else {}),
                }

                if node_name == "route" and isinstance(node_delta, Mapping):
                    decision = node_delta.get("router_decision")
                    if decision is not None and not decision.needs_clarification and not node_delta.get("routing_error"):
                        branches = SupervisorAgent.select_specialist_branches(decision)
                        if isinstance(branches, str):
                            branches = [branches]
                        for branch in branches:
                            if branch in _NODE_STATUS_LABELS:
                                branch_label = _NODE_STATUS_LABELS[branch][0]
                                if branch == "market_research":
                                    mr_tools = [t.value for t in (decision.tools or ()) if t in MARKET_RESEARCH_TOOLS]
                                    if mr_tools:
                                        branch_label = f"Market & Research Agent is calling {', '.join(mr_tools)}..."
                                elif branch == "portfolio_risk":
                                    pr_tools = [t.value for t in (decision.tools or ()) if t in PORTFOLIO_RISK_TOOLS]
                                    if pr_tools:
                                        branch_label = f"Portfolio & Risk Agent is calling {', '.join(pr_tools)}..."
                                yield {
                                    "type": "status",
                                    "node": branch,
                                    "state": "running",
                                    "label": branch_label,
                                }
                elif node_name == "evaluate_evidence" and isinstance(node_delta, Mapping):
                    if node_delta.get("evidence_usable"):
                        snapshot_now = await self._graph.aget_state(config)
                        snap_values = getattr(snapshot_now, "values", None) or {}
                        decision = snap_values.get("router_decision")
                        if decision is not None and (
                            decision.intent is QueryIntent.REBALANCING_ADVISORY
                            or decision.requires_approval
                        ):
                            yield {
                                "type": "status",
                                "node": "rebalancing_advisory",
                                "state": "running",
                                "label": _NODE_STATUS_LABELS["rebalancing_advisory"][0],
                            }
                        else:
                            yield {
                                "type": "status",
                                "node": "generate",
                                "state": "running",
                                "label": _NODE_STATUS_LABELS["generate"][0],
                            }

                if isinstance(node_delta, Mapping) and node_delta.get("response") is not None:
                    last_response = node_delta["response"]

        if last_response is not None:
            yield {"type": "done", "data": last_response.model_dump(mode="json")}
            return

        snapshot = await self._graph.aget_state(config)
        values = getattr(snapshot, "values", None) or {}
        decision = values.get("router_decision")
        if decision is None:
            yield {
                "type": "done",
                "data": OrchestrationResponse(
                    success=False,
                    session_id=session_id,
                    error=str(values.get("routing_error") or "Query routing failed"),
                ).model_dump(mode="json"),
            }
            return

        yield {
            "type": "status",
            "node": "generate",
            "state": "running",
            "label": _NODE_STATUS_LABELS["generate"][0],
        }

        execution = self._execution_context(values)
        gen_ctx = GenerationContext(
            original_query=original_query,
            rewritten_query=decision.rewritten_query,
            execution=execution,
        )
        chunks: list[str] = []
        try:
            async for token in self._supervisor.astream_synthesize(gen_ctx):
                if token:
                    chunks.append(token)
                    yield {"type": "token", "text": token}
        except Exception as exc:
            log_routing_failure(
                exc,
                orchestrator_name="LangGraphAICentreOrchestrator.astream_synthesize",
                session_id=session_id,
                user_id=authenticated_user.user_id,
            )
            err_msg = classify_routing_error_message(exc)
            if err_msg == "Query routing failed":
                err_msg = "Answer generation failed"
            err_resp = OrchestrationResponse(
                success=False,
                session_id=session_id,
                intent=decision.intent.value,
                tool_results=execution.tool_results,
                error=err_msg,
            )
            yield {"type": "done", "data": err_resp.model_dump(mode="json")}
            return

        full_text = "".join(chunks).strip()
        if not full_text:
            err_resp = OrchestrationResponse(
                success=False,
                session_id=session_id,
                intent=decision.intent.value,
                tool_results=execution.tool_results,
                error="Answer generation returned empty output",
            )
            yield {"type": "done", "data": err_resp.model_dump(mode="json")}
            return

        available_sources = sorted({
            doc.citation for doc in execution.retrieved_documents if doc.citation
        })
        if not citations_are_valid(execution.retrieved_documents, available_sources):
            err_resp = OrchestrationResponse(
                success=False,
                session_id=session_id,
                intent=decision.intent.value,
                tool_results=execution.tool_results,
                error="Answer generation returned invalid source references",
            )
            yield {"type": "done", "data": err_resp.model_dump(mode="json")}
            return

        generated = GeneratedAnswer(answer=full_text, available_sources=available_sources)
        final_resp = build_success_response(
            intent=decision.intent.value,
            retrieved_documents=execution.retrieved_documents,
            tool_results=execution.tool_results,
            generated=generated,
            session_id=session_id,
            agents_invoked=_agents_list(values) if self._include_agent_trace else [],
            memory_applied=bool(values.get("memory_applied", False)),
            approval_status=values.get("approval_status"),
            saved_plan_id=values.get("saved_plan_id"),
        )
        yield {"type": "done", "data": final_resp.model_dump(mode="json")}
