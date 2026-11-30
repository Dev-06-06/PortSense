"""Versioned system prompts with untrusted-content isolation boundaries."""

from app.ai_centre.prompts.templates import (
    MARKET_RESEARCH_SYSTEM_PROMPT,
    PORTFOLIO_RISK_SYSTEM_PROMPT,
    PROMPT_VERSION,
    REBALANCING_ADVISORY_SYSTEM_PROMPT,
    SUPERVISOR_SYSTEM_PROMPT,
    UNTRUSTED_DATA_BOUNDARY,
    wrap_untrusted_section,
)

__all__ = [
    "MARKET_RESEARCH_SYSTEM_PROMPT",
    "PORTFOLIO_RISK_SYSTEM_PROMPT",
    "PROMPT_VERSION",
    "REBALANCING_ADVISORY_SYSTEM_PROMPT",
    "SUPERVISOR_SYSTEM_PROMPT",
    "UNTRUSTED_DATA_BOUNDARY",
    "wrap_untrusted_section",
]
