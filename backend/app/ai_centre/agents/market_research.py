"""Market & Research Specialist Agent bound to NSE market @tools and Hybrid RAG."""

from __future__ import annotations

import asyncio
from typing import Any

from langchain_core.runnables import RunnableConfig

from app.ai_centre.agents.portfolio_risk import extract_tool_provenance
from app.ai_centre.agents.schemas import AgentRole, SpecialistReport
from app.ai_centre.orchestration.orchestrators import (
    execute_tools_for_execution,
    retrieve_with_personal_fallback,
)
from app.ai_centre.orchestration.schemas import (
    ExecutionContext,
    RetrievalEvidenceStatus,
)
from app.ai_centre.prompts import MARKET_RESEARCH_SYSTEM_PROMPT
from app.ai_centre.retrieval.schemas import RetrievalService, RetrievedDocumentReference
from app.ai_centre.tools.executor import BusinessToolExecutor
from app.ai_centre.tools.langchain_tools import get_market_research_langchain_tools
from app.ai_centre.tools.schemas import ToolExecutionResult, ToolName


MARKET_RESEARCH_TOOLS = frozenset(
    {
        ToolName.STOCK_FUNDAMENTALS,
        ToolName.TECHNICAL_INDICATORS,
        ToolName.MARKET_NEWS,
        ToolName.WEB_SEARCH,
    }
)


def extract_retrieval_provenance(
    documents: list[RetrievedDocumentReference],
) -> list[dict[str, Any]]:
    """Build provenance metadata entries for retrieved RAG document chunks."""
    provenance: list[dict[str, Any]] = []
    for doc in documents:
        entry = {
            "kind": "retrieval",
            "document_id": doc.document_id,
            "chunk_id": doc.chunk_id,
            "source": doc.source.value,
            "ticker": doc.ticker,
            "as_of": (
                doc.publication_date.isoformat()
                if hasattr(doc.publication_date, "isoformat")
                else str(doc.publication_date)
                if doc.publication_date is not None
                else None
            ),
            "citation": doc.citation,
        }
        provenance.append({k: v for k, v in entry.items() if v is not None})
    return provenance


class MarketResearchAgent:
    """Executes Hybrid RAG retrieval alongside NSE fundamentals, technicals, and news @tools."""

    role = AgentRole.MARKET_RESEARCH
    system_prompt = MARKET_RESEARCH_SYSTEM_PROMPT

    def __init__(
        self,
        *,
        retrieval: RetrievalService | None = None,
        tool_executor: BusinessToolExecutor | None = None,
        timeout_seconds: float = 30.0,
        max_concurrent_tools: int = 3,
        max_tool_tickers: int = 5,
    ) -> None:
        self._retrieval = retrieval
        self._tool_executor = tool_executor if tool_executor is not None else BusinessToolExecutor()
        self._timeout_seconds = timeout_seconds
        self._semaphore = asyncio.Semaphore(max_concurrent_tools)
        self._max_tool_tickers = max_tool_tickers
        self._langchain_tools = get_market_research_langchain_tools()

    @property
    def langchain_tools(self) -> tuple[Any, ...]:
        """Return the read-only LangChain @tool definitions owned by this specialist."""
        return self._langchain_tools

    async def invoke_langchain_tool(
        self,
        tool_name: ToolName,
        arguments: dict[str, Any],
        *,
        execution: ExecutionContext,
    ) -> ToolExecutionResult:
        """Invoke one market/research @tool via RunnableConfig."""
        tool_map = {t.name: t for t in self._langchain_tools}
        selected = tool_map.get(tool_name.value)
        if selected is None:
            raise ValueError(f"Unsupported MarketResearchAgent tool: {tool_name}")
        config: RunnableConfig = {
            "configurable": {
                "authenticated_user": execution.query.authenticated_user,
                "query_context": execution.query,
                "tool_executor": self._tool_executor,
            }
        }
        raw = await selected.ainvoke(arguments, config=config)
        return ToolExecutionResult.model_validate(raw)

    async def run(
        self,
        execution: ExecutionContext,
    ) -> tuple[
        SpecialistReport,
        list[RetrievedDocumentReference],
        RetrievalEvidenceStatus,
        str | None,
    ]:
        """Run Hybrid RAG and market-research @tools concurrently."""
        selected_tools = [
            name for name in execution.router_decision.tools if name in MARKET_RESEARCH_TOOLS
        ]
        wants_retrieval = bool(execution.router_decision.retrieval_sources)

        async def _run_retrieval():
            if not wants_retrieval:
                return [], RetrievalEvidenceStatus.NOT_REQUESTED, None
            return await retrieve_with_personal_fallback(
                execution,
                retrieval=self._retrieval,
                timeout_seconds=self._timeout_seconds,
            )

        async def _run_tools():
            if not selected_tools:
                return []
            scoped_decision = execution.router_decision.model_copy(update={"tools": selected_tools})
            scoped_execution = execution.model_copy(update={"router_decision": scoped_decision})
            return await execute_tools_for_execution(
                scoped_execution,
                tool_executor=self._tool_executor,
                tool_semaphore=self._semaphore,
                max_tool_tickers=self._max_tool_tickers,
            )

        (docs, ret_status, ret_error), tool_results = await asyncio.gather(
            _run_retrieval(),
            _run_tools(),
        )

        warnings = [
            f"{r.name.value}: {r.error}"
            for r in tool_results
            if not r.success and r.error
        ]
        if ret_error:
            warnings.append(ret_error)

        provenance = [
            *extract_retrieval_provenance(docs),
            *extract_tool_provenance(tool_results),
        ]
        summary = (
            f"Retrieved {len(docs)} document chunk(s) and executed "
            f"{len(tool_results)} market tool(s)."
        )
        report = SpecialistReport(
            agent=self.role,
            summary=summary,
            tool_results=tool_results,
            retrieved_documents=docs,
            provenance=provenance,
            warnings=warnings,
        )
        return report, docs, ret_status, ret_error
