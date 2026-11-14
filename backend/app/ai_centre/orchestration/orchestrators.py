"""Central async orchestration for routing, retrieval, tools, and generation."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence

from app.ai_centre.generation.generator import GenerationError, ProviderAnswerGenerator
from app.ai_centre.generation.schemas import GenerationContext
from app.ai_centre.orchestration.schemas import (
    ExecutionContext,
    OrchestrationResponse,
    RetrievalEvidenceStatus,
    SourceReference,
)
from app.ai_centre.retrieval.schemas import (
    RetrievalRequest,
    RetrievedDocumentReference,
    RetrievalService,
)
from app.ai_centre.routing.schemas import QueryRouter
from app.ai_centre.schemas.common import (
    AuthenticatedUserContext,
    QueryContext,
    RecentSessionTurn,
)
from app.ai_centre.tools.executor import BusinessToolExecutor
from app.ai_centre.tools.schemas import (
    ToolCall,
    ToolExecutionResult,
    ToolName,
)


class AICentreOrchestrator:
    """Coordinate validated AI Centre components without business logic."""

    def __init__(
        self,
        *,
        router: QueryRouter,
        retrieval: RetrievalService | None = None,
        tool_executor: BusinessToolExecutor | None = None,
        generator: ProviderAnswerGenerator | None = None,
        timeout_seconds: float = 30.0,
        max_concurrent_tools: int = 3,
    ) -> None:
        if timeout_seconds <= 0 or max_concurrent_tools <= 0:
            raise ValueError("Orchestration limits must be positive")
        self._router = router
        self._retrieval = retrieval
        self._tool_executor = (
            tool_executor if tool_executor is not None else BusinessToolExecutor()
        )
        self._generator = (
            generator if generator is not None else ProviderAnswerGenerator()
        )
        self._timeout_seconds = timeout_seconds
        self._tool_semaphore = asyncio.Semaphore(max_concurrent_tools)

    async def run(
        self,
        original_query: str,
        *,
        authenticated_user: AuthenticatedUserContext,
        recent_session_turns: Sequence[RecentSessionTurn] = (),
    ) -> OrchestrationResponse:
        try:
            query = QueryContext(
                original_query=original_query,
                rewritten_query=original_query,
                authenticated_user=authenticated_user,
                recent_session_turns=list(recent_session_turns),
            )
        except Exception:
            return OrchestrationResponse(
                success=False,
                error="Invalid query context",
            )

        try:
            decision = await asyncio.wait_for(
                asyncio.to_thread(self._router.route, query),
                timeout=self._timeout_seconds,
            )
        except Exception:
            return OrchestrationResponse(
                success=False,
                error="Query routing failed",
            )

        if decision.needs_clarification:
            return OrchestrationResponse(
                success=True,
                intent=decision.intent.value,
                needs_clarification=True,
                clarification_question=decision.clarification_question,
            )

        execution = ExecutionContext(query=query.model_copy(
            update={"rewritten_query": decision.rewritten_query}
        ), router_decision=decision)

        retrieval_task = asyncio.create_task(self._retrieve(execution))
        tools_task = asyncio.create_task(self._execute_tools(execution))
        retrieval_result, tool_results = await asyncio.gather(
            retrieval_task, tools_task, return_exceptions=True
        )
        if isinstance(retrieval_result, Exception):
            retrieved = []
            retrieval_status = RetrievalEvidenceStatus.FAILED
            retrieval_error = "Retrieval failed"
        else:
            retrieved, retrieval_status, retrieval_error = retrieval_result
        if isinstance(tool_results, Exception):
            tool_results = [
                ToolExecutionResult(
                    name=name,
                    success=False,
                    error="Tool execution failed",
                )
                for name in decision.tools
            ]
        execution = execution.model_copy(
            update={
                "retrieved_documents": retrieved,
                "tool_results": tool_results,
                "retrieval_status": retrieval_status,
                "retrieval_error": retrieval_error,
            }
        )

        requested_evidence = bool(decision.retrieval_sources or decision.tools)
        successful_evidence = bool(retrieved) or any(
            result.success and result.output is not None for result in tool_results
        )
        if requested_evidence and not successful_evidence:
            error = retrieval_error or "No usable evidence was returned"
            return OrchestrationResponse(
                success=False,
                intent=decision.intent.value,
                tool_results=tool_results,
                error=error,
            )

        try:
            generated = await asyncio.wait_for(
                asyncio.to_thread(
                    self._generator.generate,
                    GenerationContext(
                        original_query=original_query,
                        rewritten_query=decision.rewritten_query,
                        execution=execution,
                    ),
                ),
                timeout=self._timeout_seconds,
            )
        except (GenerationError, asyncio.TimeoutError):
            return OrchestrationResponse(
                success=False,
                intent=decision.intent.value,
                tool_results=tool_results,
                error="Answer generation failed",
            )
        except Exception:
            return OrchestrationResponse(
                success=False,
                intent=decision.intent.value,
                tool_results=tool_results,
                error="Answer generation failed",
            )

        valid_citations = {
            document.citation
            for document in execution.retrieved_documents
            if document.citation
        }
        if any(
            citation not in valid_citations
            for citation in generated.available_sources
        ):
            return OrchestrationResponse(
                success=False,
                intent=decision.intent.value,
                tool_results=tool_results,
                error="Answer generation returned invalid source references",
            )

        return OrchestrationResponse(
            success=True,
            answer=generated.answer,
            intent=decision.intent.value,
            sources=[
                SourceReference(
                    document_id=document.document_id,
                    chunk_id=document.chunk_id,
                    source=document.source.value,
                    ticker=document.ticker,
                    publication_date=(
                        document.publication_date.isoformat()
                        if hasattr(document.publication_date, "isoformat")
                        else str(document.publication_date)
                        if document.publication_date is not None
                        else None
                    ),
                    citation=document.citation,
                )
                for document in execution.retrieved_documents
            ],
            available_sources=generated.available_sources,
            tool_results=tool_results,
        )

    async def _retrieve(
        self, execution: ExecutionContext
    ) -> tuple[list[RetrievedDocumentReference], RetrievalEvidenceStatus, str | None]:
        if not execution.router_decision.retrieval_sources:
            return [], RetrievalEvidenceStatus.NOT_REQUESTED, None
        if self._retrieval is None:
            return [], RetrievalEvidenceStatus.FAILED, "Retrieval service is unavailable"
        request = RetrievalRequest(
            context=execution.query,
            sources=execution.router_decision.retrieval_sources,
            filters=execution.router_decision.filters,
        )
        try:
            response = await asyncio.wait_for(
                asyncio.to_thread(self._retrieval.retrieve, request),
                timeout=self._timeout_seconds,
            )
            status = (
                RetrievalEvidenceStatus.SUCCEEDED
                if response.documents
                else RetrievalEvidenceStatus.EMPTY
            )
            return response.documents, status, None
        except Exception:
            return [], RetrievalEvidenceStatus.FAILED, "Retrieval failed"

    async def _execute_tools(
        self, execution: ExecutionContext
    ) -> list[ToolExecutionResult]:
        async def run_tool(name: ToolName) -> ToolExecutionResult:
            async with self._tool_semaphore:
                arguments: dict[str, object] = {}
                if name is ToolName.CORRELATION_ANALYSIS:
                    arguments["tickers"] = execution.router_decision.filters.tickers
                elif name in {
                    ToolName.STOCK_FUNDAMENTALS,
                    ToolName.TECHNICAL_INDICATORS,
                    ToolName.MARKET_NEWS,
                }:
                    tickers = execution.router_decision.filters.tickers
                    if len(tickers) == 1:
                        arguments["ticker"] = tickers[0]
                try:
                    return await self._tool_executor.execute(
                        ToolCall(name=name, arguments=arguments),
                        context=execution.query,
                        authenticated_user=execution.query.authenticated_user,
                    )
                except Exception:
                    return ToolExecutionResult(
                        name=name,
                        success=False,
                        error="Tool execution failed",
                    )

        return list(
            await asyncio.gather(
                *(run_tool(name) for name in execution.router_decision.tools)
            )
        )
