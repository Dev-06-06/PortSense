"""Rebalancing / Advisory Specialist Agent with read-only default and interrupt() gating."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Awaitable, Callable
from uuid import uuid4

from app.ai_centre.agents.schemas import (
    AgentRole,
    ApprovalDecision,
    ApprovalProposal,
    SpecialistReport,
)
from app.ai_centre.orchestration.schemas import ExecutionContext
from app.ai_centre.prompts import REBALANCING_ADVISORY_SYSTEM_PROMPT
from app.ai_centre.tools.schemas import ToolExecutionResult, ToolName


RebalancePlanSaver = Callable[[str, dict[str, Any]], Awaitable[str]]


def build_advisory_notes(
    *,
    tool_results: list[ToolExecutionResult],
    user_memory: dict[str, Any],
) -> tuple[str, list[dict[str, Any]]]:
    """Synthesize deterministic portfolio/risk signals and user preferences into advisory notes."""
    observations: list[str] = []
    proposed_changes: list[dict[str, Any]] = []

    for res in tool_results:
        if not res.success or res.output is None:
            continue
        out = res.output.model_dump(mode="json") if hasattr(res.output, "model_dump") else dict(res.output)
        if res.name is ToolName.SECTOR_ALLOCATION:
            allocs = out.get("allocations") or []
            overweight = [
                item
                for item in allocs
                if float(item.get("weight_percent") or 0.0) > 30.0
                and str(item.get("sector") or "") not in {"Fixed Deposit", "Mutual Fund"}
            ]
            for item in overweight:
                sector = item.get("sector")
                weight = round(float(item.get("weight_percent") or 0.0), 1)
                observations.append(
                    f"Overweight sector detected: {sector} at {weight}% (>30% threshold)."
                )
                proposed_changes.append(
                    {
                        "type": "sector_rebalance_review",
                        "sector": sector,
                        "current_weight_pct": weight,
                        "target_band_pct": "20-25%",
                        "rationale": f"Reduce concentration in {sector} to improve diversification.",
                    }
                )
        elif res.name is ToolName.RISK_DECOMPOSITION:
            vol = out.get("portfolio_vol_pct")
            verdict = out.get("verdict")
            if vol is not None:
                observations.append(f"Annualised portfolio volatility: {vol}% ({verdict}).")
        elif res.name is ToolName.PORTFOLIO_SUMMARY:
            val = out.get("total_value")
            pnl = out.get("pnl_percent")
            if val is not None:
                observations.append(
                    f"Current portfolio value: INR {float(val):,.2f} (P&L {pnl}%)."
                )
        elif res.name is ToolName.CORRELATION_ANALYSIS:
            pairs = out.get("pairs") or []
            high_pairs = [
                p for p in pairs if abs(float(p.get("correlation") or 0.0)) >= 0.7
            ]
            for pair in high_pairs[:2]:
                observations.append(
                    f"High correlation pair: {pair.get('ticker1')} / {pair.get('ticker2')} "
                    f"({pair.get('correlation')})."
                )

    if user_memory:
        prefs: list[str] = []
        if user_memory.get("risk_tolerance"):
            prefs.append(f"risk_tolerance={user_memory['risk_tolerance']}")
        if user_memory.get("investment_horizon"):
            prefs.append(f"horizon={user_memory['investment_horizon']}")
        if user_memory.get("preferred_sectors"):
            prefs.append(f"preferred={','.join(user_memory['preferred_sectors'])}")
        if user_memory.get("excluded_sectors"):
            prefs.append(f"excluded={','.join(user_memory['excluded_sectors'])}")
        if prefs:
            observations.append(f"User memory preferences considered: {'; '.join(prefs)}.")

    if not proposed_changes and observations:
        proposed_changes.append(
            {
                "type": "advisory_snapshot",
                "rationale": "Save current portfolio & risk diagnostic plan for review.",
            }
        )

    advisory_text = "\n".join(observations) if observations else (
        "Advisory synthesis ready based on current portfolio and research evidence."
    )
    return advisory_text, proposed_changes


class RebalancingAdvisoryAgent:
    """Synthesizes Portfolio/Risk + Research + user_memory and gates mutations behind interrupt()."""

    role = AgentRole.REBALANCING
    system_prompt = REBALANCING_ADVISORY_SYSTEM_PROMPT

    def __init__(self, *, plan_saver: RebalancePlanSaver | None = None) -> None:
        self._plan_saver = plan_saver

    def build_proposal(
        self,
        *,
        execution: ExecutionContext,
        advisory_notes: str,
        proposed_changes: list[dict[str, Any]],
        session_id: str | None,
    ) -> ApprovalProposal:
        """Create a human-approval proposal for saving a rebalancing plan or requested action."""
        action_type = (
            execution.router_decision.proposed_action_type
            or "save_rebalance_plan"
        )
        return ApprovalProposal(
            proposal_id=str(uuid4()),
            action_type=action_type,
            summary=advisory_notes,
            proposed_changes=proposed_changes,
            session_id=session_id,
        )

    async def apply_approved_proposal(
        self,
        *,
        user_id: str,
        proposal: ApprovalProposal,
        decision: ApprovalDecision,
    ) -> str | None:
        """Persist a non-trading advisory plan only after explicit human approval."""
        if not decision.approved or self._plan_saver is None:
            return None
        record = {
            "proposal_id": proposal.proposal_id,
            "action_type": proposal.action_type,
            "summary": proposal.summary,
            "proposed_changes": proposal.proposed_changes,
            "session_id": proposal.session_id,
            "approval_note": decision.note,
            "created_at": datetime.now(timezone.utc),
        }
        return await self._plan_saver(user_id, record)

    def report(
        self,
        *,
        advisory_notes: str,
        warnings: list[str] | None = None,
    ) -> SpecialistReport:
        return SpecialistReport(
            agent=self.role,
            summary=advisory_notes,
            warnings=warnings or [],
        )
