"""Supervisor / Router Agent coordinating routing, budget checks, and final synthesis."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence

from app.ai_centre.agents.market_research import MARKET_RESEARCH_TOOLS
from app.ai_centre.agents.portfolio_risk import PORTFOLIO_RISK_TOOLS
from app.ai_centre.agents.schemas import AgentRole
from app.ai_centre.generation.generator import ProviderAnswerGenerator
from app.ai_centre.generation.schemas import GeneratedAnswer, GenerationContext
from app.ai_centre.prompts import SUPERVISOR_SYSTEM_PROMPT
from app.ai_centre.routing.schemas import QueryIntent, QueryRouter, RouterDecision
from app.ai_centre.schemas.common import QueryContext


class SupervisorAgent:
    """Central supervisor classifying queries, dispatching specialists, and synthesizing answers."""

    role = AgentRole.SUPERVISOR
    system_prompt = SUPERVISOR_SYSTEM_PROMPT

    def __init__(
        self,
        *,
        router: QueryRouter,
        generator: ProviderAnswerGenerator | None = None,
        max_recursion_limit: int = 12,
    ) -> None:
        self._router = router
        self._generator = generator if generator is not None else ProviderAnswerGenerator()
        self._max_recursion_limit = max_recursion_limit

    @property
    def max_recursion_limit(self) -> int:
        return self._max_recursion_limit

    def route(self, context: QueryContext) -> RouterDecision:
        """Classify user intent and assign specialist sources/tools."""
        return self._router.route(context)

    @staticmethod
    def select_specialist_branches(decision: RouterDecision) -> list[str]:
        """Choose disjoint parallel specialist graph branches for a RouterDecision."""
        branches: list[str] = []
        has_portfolio_tools = any(t in PORTFOLIO_RISK_TOOLS for t in decision.tools)
        has_market_tools = any(t in MARKET_RESEARCH_TOOLS for t in decision.tools)
        has_retrieval = bool(decision.retrieval_sources)

        if has_portfolio_tools:
            branches.append("portfolio_risk")
        if has_retrieval or has_market_tools:
            branches.append("market_research")
        return branches or ["evaluate_evidence"]

    def synthesize(self, context: GenerationContext) -> GeneratedAnswer:
        """Synthesize final grounded response from specialist evidence."""
        return self._generator.generate(context)

    async def astream_synthesize(self, context: GenerationContext) -> AsyncIterator[str]:
        """Stream synthesized answer tokens from the configured provider-independent generator."""
        async for chunk in self._generator.astream_answer(context):
            yield chunk
