"""Central async orchestration for routing, retrieval, tools, and generation."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping, Sequence
import logging
import re
from typing import Any

from app.ai_centre.generation.generator import GenerationError, ProviderAnswerGenerator
from app.ai_centre.generation.schemas import GeneratedAnswer, GenerationContext
from app.ai_centre.orchestration.schemas import (
    ExecutionContext,
    OrchestrationResponse,
    RetrievalEvidenceStatus,
    SourceReference,
)
from app.ai_centre.retrieval.schemas import (
    RetrievalRequest,
    RetrievalSource,
    RetrievedDocumentReference,
    RetrievalService,
)
from app.ai_centre.routing.schemas import QueryIntent, QueryRouter
from app.ai_centre.schemas.common import (
    AuthenticatedUserContext,
    QueryContext,
    QueryFilters,
    RecentSessionTurn,
    UserDocumentSummary,
)
from app.rag.vector_search import list_user_document_inventory
from app.ai_centre.tools.executor import BusinessToolExecutor
from app.ai_centre.tools.schemas import (
    ToolCall,
    ToolExecutionResult,
    ToolName,
    _is_market_ticker,
)
from app.news.providers import COMPANY_SEARCH_NAMES
from app.rag.ticker_utils import (
    DOCUMENT_PLACEHOLDER_LABELS,
    EXCHANGE_OR_INDEX_IDENTIFIERS,
    EXCHANGE_SUFFIXES,
    LISTED_EXCHANGE_COMPANY_BASES,
    normalize_ticker,
    strip_exchange_suffix,
)


logger = logging.getLogger(__name__)

_SECRET_REDACTION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"AIza[0-9A-Za-z_-]{10,}"), "[REDACTED]"),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]+"), r"\1[REDACTED]"),
    (
        re.compile(r"(?i)(authorization\s*[:=]\s*)[^\s,;'\"]+"),
        r"\1[REDACTED]",
    ),
    (
        re.compile(r"(?i)((?:api[_-]?key|token|secret|password)\s*[:=]\s*)[^\s,;'\"]+"),
        r"\1[REDACTED]",
    ),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{10,}\b"), "[REDACTED]"),
)


def sanitize_error_detail(message: str, *, max_length: int = 500) -> str:
    """Redact credential-like patterns and bound length before logging."""
    sanitized = " ".join(message.split())
    for pattern, replacement in _SECRET_REDACTION_PATTERNS:
        sanitized = pattern.sub(replacement, sanitized)
    if len(sanitized) > max_length:
        return f"{sanitized[: max_length - 3]}..."
    return sanitized


def classify_routing_error_message(exc: Exception) -> str:
    """Map an exception cause chain to a user-facing routing error message."""
    current: BaseException | None = exc
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        type_name = type(current).__name__.lower()
        msg = str(current).lower()
        if (
            "quota" in type_name
            or "ratelimit" in type_name
            or "resource_exhausted" in msg
            or "quota exceeded" in msg
        ):
            return (
                "Gemini API quota exceeded (429 RESOURCE_EXHAUSTED). "
                "Please check your Gemini API key quota or try again later."
            )
        if "credentials" in type_name or "api_key_invalid" in msg or "api key not valid" in msg:
            return "LLM provider credentials are missing or invalid."
        current = current.__cause__ or current.__context__
    return "Query routing failed"


def log_routing_failure(
    exc: Exception,
    *,
    orchestrator_name: str,
    session_id: str | None = None,
    user_id: str | None = None,
) -> None:
    """Log query routing failures with sanitized cause chain and correlation metadata."""
    causes: list[str] = []
    current: BaseException | None = exc
    seen: set[int] = set()
    while current is not None and id(current) not in seen and len(causes) < 5:
        seen.add(id(current))
        detail = sanitize_error_detail(str(current))
        causes.append(f"{type(current).__name__}: {detail}" if detail else type(current).__name__)
        current = current.__cause__

    logger.error(
        "AI Centre query routing failed orchestrator=%s session_id=%s user_id=%s error_type=%s cause_chain=%s",
        orchestrator_name,
        session_id or "-",
        user_id or "-",
        type(exc).__name__,
        " <- ".join(causes),
    )

_PERSONAL_DOC_CUE_PHRASES: tuple[str, ...] = (
    "my document",
    "my documents",
    "my pdf",
    "my file",
    "my files",
    "uploaded",
    "my faq",
    "my policy",
    "my report",
    "my notes",
)
_RELEVANCE_STOP_WORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "what",
        "should",
        "include",
        "from",
        "that",
        "this",
        "your",
        "about",
        "into",
        "have",
        "pdf",
        "txt",
        "doc",
        "file",
        "files",
        "document",
        "documents",
        "how",
        "why",
        "who",
        "when",
        "where",
        "which",
        "can",
        "could",
        "would",
        "does",
        "did",
        "are",
        "was",
        "were",
        "will",
        "not",
        "but",
        "all",
        "any",
        "its",
        "our",
    }
)


def _relevance_tokens(text: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-z0-9]+", text.lower())
        if len(token) >= 3 and token not in _RELEVANCE_STOP_WORDS
    }


def _is_personal_document_relevant(
    original_query: str,
    rewritten_query: str,
    user_documents: Sequence[UserDocumentSummary],
    decision,
) -> bool:
    if not user_documents:
        return False
    if decision.intent is QueryIntent.DOCUMENT_QA:
        return True
    combined_lower = f"{original_query} {rewritten_query}".lower()
    if any(phrase in combined_lower for phrase in _PERSONAL_DOC_CUE_PHRASES):
        return True

    query_tokens = _relevance_tokens(original_query) | _relevance_tokens(rewritten_query)
    if not query_tokens:
        return False
    doc_tokens: set[str] = set()
    for doc in user_documents:
        doc_tokens |= _relevance_tokens(doc.doc_name)
        doc_tokens |= _relevance_tokens(doc.document_type.replace("_", " "))
    return bool(query_tokens & doc_tokens)


def should_fallback_to_user_documents(
    decision,
    query_context: QueryContext,
    retrieved_documents: Sequence[RetrievedDocumentReference],
) -> bool:
    """Return whether empty market retrieval should fall back to user_documents."""
    sources = set(decision.retrieval_sources)
    if RetrievalSource.MARKET_KNOWLEDGE not in sources:
        return False
    if RetrievalSource.USER_DOCUMENTS in sources:
        return False
    if retrieved_documents:
        return False
    return _is_personal_document_relevant(
        query_context.original_query,
        query_context.rewritten_query,
        query_context.user_documents,
        decision,
    )


async def load_user_document_summaries(
    user_id: str,
    *,
    user_document_loader: Callable[[str], Sequence[UserDocumentSummary | Mapping[str, Any]]] | None = None,
    retrieval: RetrievalService | None = None,
    timeout_seconds: float = 30.0,
) -> list[UserDocumentSummary]:
    """Load bounded metadata for the authenticated user's personal documents."""
    loader = user_document_loader
    if loader is None:
        collection = getattr(retrieval, "_collection", None)
        if collection is None:
            return []
        loader = lambda uid: list_user_document_inventory(uid, limit=10, collection=collection)

    try:
        raw_items = await asyncio.wait_for(
            asyncio.to_thread(loader, user_id),
            timeout=timeout_seconds,
        )
    except Exception:
        logger.warning("Failed to load user document inventory; continuing without it")
        return []

    summaries: list[UserDocumentSummary] = []
    seen_ids: set[str] = set()
    for item in raw_items or ():
        try:
            summary = (
                item
                if isinstance(item, UserDocumentSummary)
                else UserDocumentSummary.model_validate(item)
            )
        except Exception:
            continue
        if summary.document_id in seen_ids:
            continue
        seen_ids.add(summary.document_id)
        summaries.append(summary)
        if len(summaries) >= 10:
            break
    return summaries


async def retrieve_with_personal_fallback(
    execution: ExecutionContext,
    *,
    retrieval: RetrievalService | None,
    timeout_seconds: float,
) -> tuple[list[RetrievedDocumentReference], RetrievalEvidenceStatus, str | None]:
    """Run primary retrieval and targeted personal-doc fallback when market search is empty."""
    documents, status, error = await retrieve_for_execution(
        execution,
        retrieval=retrieval,
        timeout_seconds=timeout_seconds,
    )
    if not should_fallback_to_user_documents(
        execution.router_decision,
        execution.query,
        documents,
    ):
        return documents, status, error

    fallback_decision = execution.router_decision.model_copy(
        update={"retrieval_sources": [RetrievalSource.USER_DOCUMENTS]}
    )
    fallback_execution = execution.model_copy(update={"router_decision": fallback_decision})
    fallback_docs, fallback_status, fallback_error = await retrieve_for_execution(
        fallback_execution,
        retrieval=retrieval,
        timeout_seconds=timeout_seconds,
    )
    if not fallback_docs:
        return documents, status if error is None else fallback_status, error or fallback_error

    merged: list[RetrievedDocumentReference] = []
    seen_chunk_ids: set[str] = set()
    for doc in [*documents, *fallback_docs]:
        if doc.chunk_id in seen_chunk_ids:
            continue
        seen_chunk_ids.add(doc.chunk_id)
        merged.append(doc)
    return merged, RetrievalEvidenceStatus.SUCCEEDED, None


DEFAULT_MAX_TOOL_TICKERS = 5
SINGLE_TICKER_TOOLS = frozenset(
    {
        ToolName.STOCK_FUNDAMENTALS,
        ToolName.TECHNICAL_INDICATORS,
        ToolName.MARKET_NEWS,
    }
)


_QUERY_TOKEN_RE = re.compile(r"[A-Z0-9]+(?:[._&-][A-Z0-9]+)*")


def _build_company_aliases() -> dict[str, tuple[str, ...]]:
    """Build deterministic company-name aliases from COMPANY_SEARCH_NAMES keyed by base ticker."""
    aliases: dict[str, tuple[str, ...]] = {}
    for raw_ticker, search_phrase in COMPANY_SEARCH_NAMES.items():
        base = strip_exchange_suffix(raw_ticker)
        cleaned = re.sub(r"\bstock\s+NSE\b", "", str(search_phrase), flags=re.IGNORECASE)
        cleaned = " ".join(cleaned.strip().upper().split())
        if not base or not cleaned:
            continue
        candidates: list[str] = [cleaned]
        # Handle entries with short alias suffixes/prefixes in COMPANY_SEARCH_NAMES
        if cleaned == "TCS TATA CONSULTANCY":
            candidates.extend(["TATA CONSULTANCY", "TATA CONSULTANCY SERVICES"])
        elif cleaned == "STATE BANK INDIA SBI":
            candidates.extend(["STATE BANK OF INDIA", "STATE BANK INDIA", "SBI"])
        elif cleaned == "LARSEN TOUBRO L&T":
            candidates.extend(["LARSEN & TOUBRO", "LARSEN TOUBRO", "L&T"])
        elif cleaned == "RELIANCE INDUSTRIES":
            candidates.append("RELIANCE")
        aliases[base] = tuple(dict.fromkeys(candidates))
    return aliases


_COMPANY_ALIASES_BY_BASE: dict[str, tuple[str, ...]] = _build_company_aliases()


def _is_non_financial_ticker_label(raw: str) -> bool:
    """Return whether a label represents a generic/document tag rather than an equity symbol."""
    normalized = normalize_ticker(raw)
    if not normalized or normalized.startswith("^"):
        return True
    base = strip_exchange_suffix(normalized)
    if normalized in DOCUMENT_PLACEHOLDER_LABELS or base in DOCUMENT_PLACEHOLDER_LABELS:
        return True
    has_exchange_suffix = normalized.endswith(EXCHANGE_SUFFIXES)
    if base in EXCHANGE_OR_INDEX_IDENTIFIERS:
        # Allow explicitly exchange-qualified listed tickers such as BSE.NS / BSE.BO,
        # while still rejecting bare exchange names ("BSE") and non-equity index tags.
        if has_exchange_suffix and base in LISTED_EXCHANGE_COMPANY_BASES:
            return False
        return True
    return False


def _query_mentions_ticker(original_query: str, ticker: str) -> bool:
    """Return whether the current query names the ticker symbol or a known company alias."""
    if not original_query or not ticker:
        return False
    normalized = normalize_ticker(ticker)
    if not normalized:
        return False
    base = strip_exchange_suffix(normalized)
    upper_query = " ".join(original_query.upper().split())
    tokens = set(_QUERY_TOKEN_RE.findall(upper_query))
    if normalized in tokens or base in tokens:
        return True
    for alias in _COMPANY_ALIASES_BY_BASE.get(base, ()):
        if re.search(rf"(?<![A-Z0-9]){re.escape(alias)}(?![A-Z0-9])", upper_query):
            return True
    return False


def _merge_query_filters(
    router_filters: QueryFilters,
    explicit_filters: QueryFilters | None,
    *,
    original_query: str = "",
) -> QueryFilters:
    """Merge explicit API filters onto router-inferred filters with ticker precedence.

    Precedence:
    1. An explicit valid ticker identified in the current user query (original_query)
       must never be overridden by an unrelated manually supplied or stale scope.
    2. A valid equity ticker extracted by the router also wins over non-financial
       document labels (e.g. GENERAL, GENRAL) in explicit_filters.
    3. Otherwise, an explicit ticker scope from the request is used when the query
       does not specify a different ticker.
    """
    if explicit_filters is None:
        return router_filters

    router_tickers = router_filters.tickers
    explicit_tickers = explicit_filters.tickers

    router_has_query_ticker = any(
        _query_mentions_ticker(original_query, ticker)
        and not _is_non_financial_ticker_label(ticker)
        for ticker in router_tickers
    )
    explicit_only_non_financial = bool(explicit_tickers) and all(
        _is_non_financial_ticker_label(ticker) for ticker in explicit_tickers
    )
    router_has_valid_equity = any(
        not _is_non_financial_ticker_label(ticker) for ticker in router_tickers
    )

    if explicit_tickers and not (
        router_has_query_ticker
        or (explicit_only_non_financial and router_has_valid_equity)
    ):
        tickers = explicit_tickers
    else:
        tickers = router_tickers or explicit_tickers
    date_from = (
        explicit_filters.date_from
        if explicit_filters.date_from is not None
        else router_filters.date_from
    )
    date_to = (
        explicit_filters.date_to
        if explicit_filters.date_to is not None
        else router_filters.date_to
    )
    if date_from is not None and date_to is not None and date_from > date_to:
        if explicit_filters.date_from is not None and explicit_filters.date_to is None:
            date_to = None
        elif explicit_filters.date_to is not None and explicit_filters.date_from is None:
            date_from = None

    max_results = (
        explicit_filters.max_results
        if "max_results" in explicit_filters.model_fields_set
        else router_filters.max_results
    )
    return QueryFilters(
        tickers=tickers,
        date_from=date_from,
        date_to=date_to,
        max_results=max_results,
    )


def _normalize_market_tool_ticker(raw: str) -> str | None:
    """Normalize a bare NSE symbol to .NS for market tools, or return None if invalid."""
    normalized = raw.strip().upper()
    if not normalized or _is_non_financial_ticker_label(normalized):
        return None
    if _is_market_ticker(normalized):
        return normalized
    if "." not in normalized:
        candidate = f"{normalized}.NS"
        if _is_market_ticker(candidate):
            return candidate
    return None


async def retrieve_for_execution(
    execution: ExecutionContext,
    *,
    retrieval: RetrievalService | None,
    timeout_seconds: float,
) -> tuple[list[RetrievedDocumentReference], RetrievalEvidenceStatus, str | None]:
    """Execute hybrid retrieval for an execution context without raising."""
    if not execution.router_decision.retrieval_sources:
        return [], RetrievalEvidenceStatus.NOT_REQUESTED, None
    if retrieval is None:
        return [], RetrievalEvidenceStatus.FAILED, "Retrieval service is unavailable"
    request = RetrievalRequest(
        context=execution.query,
        sources=execution.router_decision.retrieval_sources,
        filters=execution.router_decision.filters,
    )
    try:
        response = await asyncio.wait_for(
            asyncio.to_thread(retrieval.retrieve, request),
            timeout=timeout_seconds,
        )
        status = (
            RetrievalEvidenceStatus.SUCCEEDED
            if response.documents
            else RetrievalEvidenceStatus.EMPTY
        )
        return response.documents, status, None
    except Exception:
        return [], RetrievalEvidenceStatus.FAILED, "Retrieval failed"


async def execute_tools_for_execution(
    execution: ExecutionContext,
    *,
    tool_executor: BusinessToolExecutor,
    tool_semaphore: asyncio.Semaphore,
    max_tool_tickers: int,
) -> list[ToolExecutionResult]:
    """Execute router-selected tools with bounded concurrency and multi-ticker fan-out."""
    raw_tickers = execution.router_decision.filters.tickers

    async def execute_call(
        name: ToolName,
        arguments: dict[str, object],
        *,
        ticker_label: str | None = None,
    ) -> ToolExecutionResult:
        async with tool_semaphore:
            try:
                result = await tool_executor.execute(
                    ToolCall(name=name, arguments=arguments),
                    context=execution.query,
                    authenticated_user=execution.query.authenticated_user,
                )
                if ticker_label is not None and result.ticker is None:
                    return result.model_copy(update={"ticker": ticker_label})
                return result
            except Exception:
                error = (
                    f"Tool execution failed for {ticker_label}"
                    if ticker_label is not None
                    else "Tool execution failed"
                )
                return ToolExecutionResult(
                    name=name,
                    ticker=ticker_label,
                    success=False,
                    error=error,
                )

    async def immediate_result(result: ToolExecutionResult) -> ToolExecutionResult:
        return result

    tasks = []
    for name in execution.router_decision.tools:
        if name is ToolName.WEB_SEARCH:
            tasks.append(
                execute_call(
                    name,
                    {"query": execution.router_decision.rewritten_query},
                )
            )
            continue

        if name is ToolName.CORRELATION_ANALYSIS:
            normalized_tickers: list[str] = []
            invalid_correlation = False
            for ticker in raw_tickers:
                normalized = _normalize_market_tool_ticker(ticker)
                if normalized is None:
                    tasks.append(
                        immediate_result(
                            ToolExecutionResult(
                                name=name,
                                success=False,
                                error="Invalid stock ticker for correlation analysis",
                            )
                        )
                    )
                    invalid_correlation = True
                    break
                if normalized not in normalized_tickers:
                    normalized_tickers.append(normalized)
            if not invalid_correlation:
                tasks.append(execute_call(name, {"tickers": normalized_tickers}))
            continue

        if name in SINGLE_TICKER_TOOLS:
            if not raw_tickers:
                tasks.append(
                    immediate_result(
                        ToolExecutionResult(
                            name=name,
                            success=False,
                            error="A single stock ticker is required",
                        )
                    )
                )
                continue

            deduped_tickers: list[tuple[str, str | None]] = []
            seen_keys: set[str] = set()
            for raw_ticker in raw_tickers:
                normalized = _normalize_market_tool_ticker(raw_ticker)
                dedupe_key = normalized or raw_ticker.strip().upper()
                if dedupe_key in seen_keys:
                    continue
                seen_keys.add(dedupe_key)
                deduped_tickers.append((raw_ticker, normalized))

            if len(deduped_tickers) > max_tool_tickers:
                tasks.append(
                    immediate_result(
                        ToolExecutionResult(
                            name=name,
                            success=False,
                            error=(
                                f"Too many tickers ({len(deduped_tickers)}); "
                                f"at most {max_tool_tickers} tickers are supported per tool call"
                            ),
                        )
                    )
                )
                continue

            for raw_ticker, normalized in deduped_tickers:
                if normalized is None:
                    tasks.append(
                        immediate_result(
                            ToolExecutionResult(
                                name=name,
                                ticker=raw_ticker.strip().upper() or None,
                                success=False,
                                error=f"Invalid stock ticker: {raw_ticker}",
                            )
                        )
                    )
                else:
                    tasks.append(
                        execute_call(
                            name,
                            {"ticker": normalized},
                            ticker_label=normalized,
                        )
                    )
            continue

        tasks.append(execute_call(name, {}))

    return list(await asyncio.gather(*tasks))


def evaluate_evidence(
    decision,
    retrieved_documents: Sequence[RetrievedDocumentReference],
    tool_results: Sequence[ToolExecutionResult],
    retrieval_error: str | None,
) -> tuple[bool, str | None]:
    """Return whether available evidence satisfies the intent's grounding requirements."""
    successful_evidence = bool(retrieved_documents) or any(
        result.success and result.output is not None for result in tool_results
    )
    if decision.intent is QueryIntent.GENERAL_QA and not decision.tools:
        if retrieval_error and not retrieved_documents:
            return False, retrieval_error
        return True, None
    if not successful_evidence:
        return False, retrieval_error or "No usable evidence was returned"
    return True, None


def citations_are_valid(
    retrieved_documents: Sequence[RetrievedDocumentReference],
    available_sources: Sequence[str],
) -> bool:
    """Return whether every cited source exists in retrieved_documents."""
    valid_citations = {
        document.citation
        for document in retrieved_documents
        if document.citation
    }
    return not any(citation not in valid_citations for citation in available_sources)


def collect_provenance(
    *,
    retrieved_documents: Sequence[RetrievedDocumentReference],
    tool_results: Sequence[ToolExecutionResult],
) -> list[dict[str, Any]]:
    """Collect normalized source, as_of, and freshness metadata across evidence items."""
    provenance: list[dict[str, Any]] = []
    for document in retrieved_documents:
        entry: dict[str, Any] = {
            "kind": "retrieval",
            "document_id": document.document_id,
            "chunk_id": document.chunk_id,
            "source": document.source.value,
            "ticker": document.ticker,
            "as_of": (
                document.publication_date.isoformat()
                if hasattr(document.publication_date, "isoformat")
                else str(document.publication_date)
                if document.publication_date is not None
                else None
            ),
            "citation": document.citation,
        }
        provenance.append({k: v for k, v in entry.items() if v is not None})

    for result in tool_results:
        if not result.success or result.output is None:
            continue
        out = (
            result.output.model_dump(mode="json")
            if hasattr(result.output, "model_dump")
            else dict(result.output)
        )
        entry = {
            "kind": "tool",
            "tool": result.name.value,
            "ticker": result.ticker,
            "source": out.get("source") or result.name.value,
            "as_of": out.get("as_of"),
            "fetched_at": out.get("fetched_at"),
            "freshness": out.get("freshness"),
            "delay_label": out.get("delay_label"),
        }
        provenance.append({k: v for k, v in entry.items() if v is not None})
    return provenance


def build_success_response(
    *,
    intent: str,
    retrieved_documents: Sequence[RetrievedDocumentReference],
    tool_results: Sequence[ToolExecutionResult],
    generated: GeneratedAnswer,
    session_id: str | None = None,
    agents_invoked: Sequence[str] = (),
    memory_applied: bool = False,
    approval_status: str | None = None,
    saved_plan_id: str | None = None,
) -> OrchestrationResponse:
    """Assemble the standard successful OrchestrationResponse."""
    return OrchestrationResponse(
        success=True,
        session_id=session_id,
        answer=generated.answer,
        intent=intent,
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
                page=document.page,
            )
            for document in retrieved_documents
        ],
        available_sources=generated.available_sources,
        tool_results=list(tool_results),
        provenance=collect_provenance(
            retrieved_documents=retrieved_documents,
            tool_results=tool_results,
        ),
        agents_invoked=list(agents_invoked),
        memory_applied=memory_applied,
        approval_status=approval_status,
        saved_plan_id=saved_plan_id,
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
        max_tool_tickers: int = DEFAULT_MAX_TOOL_TICKERS,
        user_document_loader: Callable[[str], Sequence[UserDocumentSummary | Mapping[str, Any]]] | None = None,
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
        self._timeout_seconds = timeout_seconds
        self._tool_semaphore = asyncio.Semaphore(max_concurrent_tools)
        self._max_tool_tickers = max_tool_tickers
        self._user_document_loader = user_document_loader

    async def run(
        self,
        original_query: str,
        *,
        authenticated_user: AuthenticatedUserContext,
        recent_session_turns: Sequence[RecentSessionTurn] = (),
        query_filters: QueryFilters | None = None,
    ) -> OrchestrationResponse:
        try:
            user_documents = await load_user_document_summaries(
                authenticated_user.user_id,
                user_document_loader=self._user_document_loader,
                retrieval=self._retrieval,
                timeout_seconds=self._timeout_seconds,
            )
            query = QueryContext(
                original_query=original_query,
                rewritten_query=original_query,
                authenticated_user=authenticated_user,
                recent_session_turns=list(recent_session_turns),
                user_documents=user_documents,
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
        except Exception as exc:
            log_routing_failure(
                exc,
                orchestrator_name="AICentreOrchestrator",
                user_id=authenticated_user.user_id,
            )
            return OrchestrationResponse(
                success=False,
                error=classify_routing_error_message(exc),
            )

        if decision.needs_clarification:
            return OrchestrationResponse(
                success=True,
                intent=decision.intent.value,
                needs_clarification=True,
                clarification_question=decision.clarification_question,
            )

        merged_filters = _merge_query_filters(
            decision.filters, query_filters, original_query=original_query
        )
        if merged_filters != decision.filters:
            decision = decision.model_copy(update={"filters": merged_filters})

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

        usable, evidence_error = evaluate_evidence(
            decision, retrieved, tool_results, retrieval_error
        )
        if not usable:
            return OrchestrationResponse(
                success=False,
                intent=decision.intent.value,
                tool_results=tool_results,
                error=evidence_error,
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

        if not citations_are_valid(
            execution.retrieved_documents, generated.available_sources
        ):
            return OrchestrationResponse(
                success=False,
                intent=decision.intent.value,
                tool_results=tool_results,
                error="Answer generation returned invalid source references",
            )

        return build_success_response(
            intent=decision.intent.value,
            retrieved_documents=execution.retrieved_documents,
            tool_results=tool_results,
            generated=generated,
        )

    async def _retrieve(
        self, execution: ExecutionContext
    ) -> tuple[list[RetrievedDocumentReference], RetrievalEvidenceStatus, str | None]:
        return await retrieve_with_personal_fallback(
            execution,
            retrieval=self._retrieval,
            timeout_seconds=self._timeout_seconds,
        )

    async def _execute_tools(
        self, execution: ExecutionContext
    ) -> list[ToolExecutionResult]:
        return await execute_tools_for_execution(
            execution,
            tool_executor=self._tool_executor,
            tool_semaphore=self._tool_semaphore,
            max_tool_tickers=self._max_tool_tickers,
        )
