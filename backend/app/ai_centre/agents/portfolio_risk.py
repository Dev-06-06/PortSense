"""Portfolio & Risk Specialist Agent bound to deterministic user-scoped @tools."""

from __future__ import annotations

import asyncio
from typing import Any

from langchain_core.runnables import RunnableConfig

from app.ai_centre.agents.schemas import AgentRole, SpecialistReport
from app.ai_centre.orchestration.orchestrators import execute_tools_for_execution
from app.ai_centre.orchestration.schemas import ExecutionContext
from app.ai_centre.prompts import PORTFOLIO_RISK_SYSTEM_PROMPT
from app.ai_centre.tools.executor import BusinessToolExecutor
from app.ai_centre.tools.langchain_tools import get_portfolio_risk_langchain_tools
from app.ai_centre.tools.schemas import ToolExecutionResult, ToolName


PORTFOLIO_RISK_TOOLS = frozenset(
    {
        ToolName.PORTFOLIO_SUMMARY,
        ToolName.SECTOR_ALLOCATION,
        ToolName.CORRELATION_ANALYSIS,
        ToolName.RISK_DECOMPOSITION,
        ToolName.STRESS_TEST,
    }
)


def extract_tool_provenance(results: list[ToolExecutionResult]) -> list[dict[str, Any]]:
    """Collect source, as_of, fetched_at, and freshness provenance from tool outputs."""
    provenance: list[dict[str, Any]] = []
    for res in results:
        if not res.success or res.output is None:
            continue
        out = res.output.model_dump(mode="json") if hasattr(res.output, "model_dump") else dict(res.output)
        entry = {
            "kind": "tool",
            "tool": res.name.value,
            "ticker": res.ticker,
            "source": out.get("source") or res.name.value,
            "as_of": out.get("as_of"),
            "fetched_at": out.get("fetched_at"),
            "freshness": out.get("freshness") or "delayed",
            "delay_label": out.get("delay_label"),
        }
        provenance.append({k: v for k, v in entry.items() if v is not None})
    return provenance


class PortfolioRiskAgent:
    """Executes deterministic portfolio, correlation, volatility, and stress-test @tools."""

    role = AgentRole.PORTFOLIO_RISK
    system_prompt = PORTFOLIO_RISK_SYSTEM_PROMPT

    def __init__(
        self,
        *,
        tool_executor: BusinessToolExecutor | None = None,
        max_concurrent_tools: int = 3,
        max_tool_tickers: int = 5,
    ) -> None:
        self._tool_executor = tool_executor if tool_executor is not None else BusinessToolExecutor()
        self._semaphore = asyncio.Semaphore(max_concurrent_tools)
        self._max_tool_tickers = max_tool_tickers
        self._langchain_tools = get_portfolio_risk_langchain_tools()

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
        """Invoke one bound @tool via RunnableConfig carrying trusted authenticated_user."""
        tool_map = {t.name: t for t in self._langchain_tools}
        selected = tool_map.get(tool_name.value)
        if selected is None:
            raise ValueError(f"Unsupported PortfolioRiskAgent tool: {tool_name}")
        config: RunnableConfig = {
            "configurable": {
                "authenticated_user": execution.query.authenticated_user,
                "query_context": execution.query,
                "tool_executor": self._tool_executor,
            }
        }
        raw = await selected.ainvoke(arguments, config=config)
        return ToolExecutionResult.model_validate(raw)

    async def run(self, execution: ExecutionContext) -> SpecialistReport:
        """Run all portfolio/risk tools selected by the router with strict tenant isolation."""
        selected_tools = [
            name for name in execution.router_decision.tools if name in PORTFOLIO_RISK_TOOLS
        ]
        if not selected_tools:
            return SpecialistReport(agent=self.role)

        scoped_decision = execution.router_decision.model_copy(update={"tools": selected_tools})
        scoped_execution = execution.model_copy(update={"router_decision": scoped_decision})
        results = await execute_tools_for_execution(
            scoped_execution,
            tool_executor=self._tool_executor,
            tool_semaphore=self._semaphore,
            max_tool_tickers=self._max_tool_tickers,
        )
        warnings = [
            f"{r.name.value}: {r.error}"
            for r in results
            if not r.success and r.error
        ]
        succeeded = sum(1 for r in results if r.success)
        summary = (
            f"Executed {len(results)} portfolio/risk tool(s); {succeeded} succeeded."
        )
        return SpecialistReport(
            agent=self.role,
            summary=summary,
            tool_results=results,
            provenance=extract_tool_provenance(results),
            warnings=warnings,
        )
