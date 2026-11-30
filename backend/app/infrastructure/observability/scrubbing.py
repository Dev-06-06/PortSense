"""Strict secret, PII, chat, and document scrubbing helpers for logs and Sentry."""

from __future__ import annotations

from collections.abc import Mapping
import copy
import json
import re
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


REDACTED = "[REDACTED]"
_MAX_DEPTH = 12

# Header names that must always be redacted regardless of casing.
SENSITIVE_HEADER_NAMES: frozenset[str] = frozenset(
    {
        "authorization",
        "proxy-authorization",
        "cookie",
        "set-cookie",
        "x-csrf-token",
        "x-xsrf-token",
        "x-api-key",
        "x-auth-token",
    }
)

# Query parameter names that carry tokens, keys, or credentials.
SENSITIVE_QUERY_KEYS: frozenset[str] = frozenset(
    {
        "token",
        "id_token",
        "access_token",
        "refresh_token",
        "apikey",
        "api_key",
        "key",
        "secret",
        "password",
        "otp",
        "code",
        "authorization",
        "csrf",
        "csrf_token",
        "x-csrf-token",
    }
)

# Dictionary keys representing secrets, credentials, private chat text, or raw document content.
SENSITIVE_PAYLOAD_KEYS: frozenset[str] = frozenset(
    {
        "authorization",
        "proxy-authorization",
        "cookie",
        "cookies",
        "set-cookie",
        "x-csrf-token",
        "x-xsrf-token",
        "csrf_token",
        "csrftoken",
        "api_key",
        "apikey",
        "x-api-key",
        "token",
        "access_token",
        "refresh_token",
        "id_token",
        "idtoken",
        "jwt",
        "jwt_secret",
        "secret",
        "password",
        "current_password",
        "new_password",
        "newpassword",
        "otp",
        "emailotp",
        "passwordresetotp",
        "mongo_uri",
        "mail_pass",
        "sentry_dsn",
        "hf_api_key",
        "gemini_api_key",
        "gnews_student_key",
        "gnews_personal_key",
        "gnews_api_key",
        "bharatstock_api_key",
        "indianapi_key",
        "indian_api_key",
        "newsdata_api_key",
        "google_client_id",
        # Private chat text
        "question",
        "answer",
        "user_query",
        "assistant_response",
        "prompt",
        "message",
        "messages",
        "chat_history",
        "recent_session_turns",
        "clarification_question",
        "rewritten_query",
        "system_prompt",
        # Raw document contents
        "text",
        "chunks",
        "chunk_text",
        "raw_text",
        "document_text",
        "file_bytes",
        "file_content",
        "retrieved_context",
        "retrieved_documents",
        "doc_content",
        "page_text",
        "content",
    }
)

# Request paths whose body carries private chat text or raw document uploads.
PRIVATE_BODY_PATH_PREFIXES: tuple[str, ...] = (
    "/api/ai-centre",
    "/api/user/ask-ai",
    "/user/ask-ai",
    "/api/user/upload-doc",
    "/user/upload-doc",
    "/api/admin/upload-doc",
    "/admin/upload-doc",
    "/api/genai",
    "/api/auth",
)

# User object fields considered PII (opaque user ID is retained for correlation).
SENSITIVE_USER_KEYS: frozenset[str] = frozenset(
    {
        "email",
        "username",
        "name",
        "ip_address",
        "phone",
        "photoUrl",
        "photourl",
    }
)

_SECRET_TEXT_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"AIza[0-9A-Za-z_-]{10,}"), REDACTED),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{10,}\b"), REDACTED),
    (re.compile(r"\bhf_[A-Za-z0-9]{10,}\b"), REDACTED),
    (re.compile(r"\bgsk_[A-Za-z0-9_-]{10,}\b"), REDACTED),
    (re.compile(r"\bbsk_(?:live|test)?_?[A-Za-z0-9_-]{8,}\b"), REDACTED),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]+"), rf"\1{REDACTED}"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"), REDACTED),
    (re.compile(r"(?i)(mongodb(?:\+srv)?://)[^:\s/@]+:[^@\s/]+@"), rf"\1{REDACTED}:{REDACTED}@"),
    (
        re.compile(
            r"(?i)((?:authorization|x-csrf-token|cookie|set-cookie|api[_-]?key|apikey|token|secret|password|otp)\s*[:=]\s*)[^\s,;'\"]+"
        ),
        rf"\1{REDACTED}",
    ),
)


def scrub_text(value: str) -> str:
    """Redact inline API keys, Bearer tokens, JWTs, and connection credentials from text."""
    sanitized = str(value)
    for pattern, replacement in _SECRET_TEXT_PATTERNS:
        sanitized = pattern.sub(replacement, sanitized)
    return sanitized


def scrub_url(url: str) -> str:
    """Return a URL with credentials and sensitive query parameters redacted."""
    raw = str(url or "").strip()
    if not raw:
        return raw
    try:
        parsed = urlsplit(raw)
    except Exception:
        return scrub_text(raw)

    netloc = parsed.netloc
    if parsed.username is not None or parsed.password is not None:
        host_part = parsed.hostname or ""
        if ":" in host_part:
            host_part = f"[{host_part}]"
        port_part = f":{parsed.port}" if parsed.port else ""
        netloc = f"{REDACTED}@{host_part}{port_part}"

    scrubbed_query = parsed.query
    if parsed.query:
        pairs = parse_qsl(parsed.query, keep_blank_values=True)
        cleaned_pairs = [
            (k, REDACTED if k.strip().lower() in SENSITIVE_QUERY_KEYS else scrub_text(v))
            for k, v in pairs
        ]
        scrubbed_query = urlencode(cleaned_pairs)

    return urlunsplit((parsed.scheme, netloc, parsed.path, scrubbed_query, ""))


def mask_email(email: str | None) -> str | None:
    """Mask an email local-part before logging so raw PII is not emitted."""
    raw = str(email or "").strip().lower()
    if not raw or "@" not in raw:
        return None
    local, domain = raw.split("@", 1)
    if not local:
        return f"***@{domain}"
    prefix = local[0]
    return f"{prefix}***@{domain}"


def _is_sensitive_key(key: str) -> bool:
    """Return whether a mapping key matches a sensitive secret, chat, or document field."""
    normalized = str(key or "").strip().lower()
    return normalized in SENSITIVE_HEADER_NAMES or normalized in SENSITIVE_PAYLOAD_KEYS


def scrub_mapping_value(
    value: Any,
    *,
    key_name: str | None = None,
    depth: int = 0,
    seen: set[int] | None = None,
) -> Any:
    """Recursively redact sensitive keys and secret patterns in nested Python structures."""
    if key_name is not None and _is_sensitive_key(key_name):
        return REDACTED

    if depth >= _MAX_DEPTH:
        return "[TRUNCATED]"

    if value is None or isinstance(value, (bool, int, float)):
        return value

    if isinstance(value, bytes):
        return f"<bytes:{len(value)}>"

    if isinstance(value, str):
        if key_name and key_name.strip().lower() == "url":
            return scrub_url(value)
        return scrub_text(value)

    active_seen = seen if seen is not None else set()
    obj_id = id(value)
    if obj_id in active_seen:
        return "[CYCLE]"

    if isinstance(value, Mapping):
        active_seen.add(obj_id)
        try:
            out: dict[Any, Any] = {}
            for k, v in value.items():
                key_str = str(k)
                if _is_sensitive_key(key_str):
                    out[k] = REDACTED
                else:
                    out[k] = scrub_mapping_value(
                        v,
                        key_name=key_str,
                        depth=depth + 1,
                        seen=active_seen,
                    )
            return out
        finally:
            active_seen.discard(obj_id)

    if isinstance(value, (list, tuple, set, frozenset)):
        active_seen.add(obj_id)
        try:
            cleaned = [
                scrub_mapping_value(item, depth=depth + 1, seen=active_seen)
                for item in value
            ]
            return tuple(cleaned) if isinstance(value, tuple) else cleaned
        finally:
            active_seen.discard(obj_id)

    return scrub_text(str(value))


def _scrub_headers_mapping(headers: Mapping[str, Any]) -> dict[str, Any]:
    """Redact sensitive HTTP headers while scrubbing secret patterns in remaining header values."""
    cleaned: dict[str, Any] = {}
    for k, v in headers.items():
        lowered = str(k).strip().lower()
        if lowered in SENSITIVE_HEADER_NAMES:
            cleaned[str(k)] = REDACTED
        else:
            cleaned[str(k)] = scrub_mapping_value(v, key_name=lowered)
    return cleaned


def _scrub_query_string(raw_qs: Any) -> Any:
    """Scrub sensitive query string parameters from string or list-pair formats."""
    if isinstance(raw_qs, str):
        pairs = parse_qsl(raw_qs, keep_blank_values=True)
        if not pairs:
            return scrub_text(raw_qs)
        cleaned = [
            (k, REDACTED if k.strip().lower() in SENSITIVE_QUERY_KEYS else scrub_text(v))
            for k, v in pairs
        ]
        return urlencode(cleaned)
    return scrub_mapping_value(raw_qs)


def _scrub_request_section(request_data: dict[str, Any]) -> dict[str, Any]:
    """Scrub headers, cookies, query string, env, and private request payloads in Sentry events."""
    cleaned = dict(request_data)
    url = str(cleaned.get("url") or "")
    if url:
        cleaned["url"] = scrub_url(url)

    path = urlsplit(url).path if url else ""
    if isinstance(cleaned.get("headers"), Mapping):
        cleaned["headers"] = _scrub_headers_mapping(cleaned["headers"])

    if "cookies" in cleaned:
        cleaned["cookies"] = REDACTED

    if "query_string" in cleaned and cleaned["query_string"] is not None:
        cleaned["query_string"] = _scrub_query_string(cleaned["query_string"])

    if isinstance(cleaned.get("env"), Mapping):
        env_out: dict[str, Any] = {}
        for k, v in cleaned["env"].items():
            lowered = str(k).strip().lower()
            if lowered in {
                "remote_addr",
                "http_cookie",
                "http_authorization",
                "http_x_csrf_token",
                "http_x_api_key",
            }:
                env_out[k] = REDACTED
            else:
                env_out[k] = scrub_mapping_value(v, key_name=lowered)
        cleaned["env"] = env_out

    if "data" in cleaned and cleaned["data"] is not None:
        if any(path.startswith(prefix) for prefix in PRIVATE_BODY_PATH_PREFIXES):
            cleaned["data"] = REDACTED
        elif isinstance(cleaned["data"], str):
            raw_body = cleaned["data"].strip()
            if raw_body.startswith("{") or raw_body.startswith("["):
                try:
                    parsed_body = json.loads(raw_body)
                    cleaned["data"] = scrub_mapping_value(parsed_body)
                except Exception:
                    cleaned["data"] = scrub_text(cleaned["data"])
            else:
                cleaned["data"] = scrub_text(cleaned["data"])
        else:
            cleaned["data"] = scrub_mapping_value(cleaned["data"])

    return cleaned


def _scrub_user_section(user_data: dict[str, Any]) -> dict[str, Any]:
    """Retain only non-PII opaque user identifiers in Sentry user context."""
    cleaned: dict[str, Any] = {}
    for k, v in user_data.items():
        lowered = str(k).strip().lower()
        if lowered in SENSITIVE_USER_KEYS or _is_sensitive_key(lowered):
            cleaned[k] = REDACTED
        else:
            cleaned[k] = scrub_mapping_value(v, key_name=lowered)
    return cleaned


def scrub_sentry_breadcrumb(
    breadcrumb: dict[str, Any],
    hint: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Scrub secrets, headers, URLs, chat text, and document data from Sentry breadcrumbs."""
    _ = hint
    if not isinstance(breadcrumb, dict):
        return breadcrumb

    cleaned = copy.deepcopy(breadcrumb)
    if isinstance(cleaned.get("message"), str):
        cleaned["message"] = scrub_text(cleaned["message"])

    data = cleaned.get("data")
    if isinstance(data, dict):
        if isinstance(data.get("headers"), Mapping):
            data["headers"] = _scrub_headers_mapping(data["headers"])
        for url_key in ("url", "from", "to"):
            if isinstance(data.get(url_key), str):
                data[url_key] = scrub_url(data[url_key])
        cleaned["data"] = scrub_mapping_value(data)

    return cleaned


def scrub_sentry_event(
    event: dict[str, Any],
    hint: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Scrub headers, cookies, API keys, PII, chat text, and document contents from Sentry events."""
    _ = hint
    if not isinstance(event, dict):
        return event

    cleaned = copy.deepcopy(event)

    if isinstance(cleaned.get("message"), str):
        cleaned["message"] = scrub_text(cleaned["message"])

    if isinstance(cleaned.get("logentry"), dict):
        if isinstance(cleaned["logentry"].get("message"), str):
            cleaned["logentry"]["message"] = scrub_text(cleaned["logentry"]["message"])
        if isinstance(cleaned["logentry"].get("formatted"), str):
            cleaned["logentry"]["formatted"] = scrub_text(cleaned["logentry"]["formatted"])
        if "params" in cleaned["logentry"]:
            cleaned["logentry"]["params"] = scrub_mapping_value(cleaned["logentry"]["params"])

    if isinstance(cleaned.get("request"), dict):
        cleaned["request"] = _scrub_request_section(cleaned["request"])

    if isinstance(cleaned.get("user"), dict):
        cleaned["user"] = _scrub_user_section(cleaned["user"])

    for section_key in ("extra", "contexts", "tags"):
        if isinstance(cleaned.get(section_key), Mapping):
            cleaned[section_key] = scrub_mapping_value(cleaned[section_key])

    breadcrumbs = cleaned.get("breadcrumbs")
    if isinstance(breadcrumbs, dict) and isinstance(breadcrumbs.get("values"), list):
        breadcrumbs["values"] = [
            scrub_sentry_breadcrumb(item) if isinstance(item, dict) else scrub_mapping_value(item)
            for item in breadcrumbs["values"]
        ]
    elif isinstance(breadcrumbs, list):
        cleaned["breadcrumbs"] = [
            scrub_sentry_breadcrumb(item) if isinstance(item, dict) else scrub_mapping_value(item)
            for item in breadcrumbs
        ]

    exception_block = cleaned.get("exception")
    if isinstance(exception_block, dict) and isinstance(exception_block.get("values"), list):
        for exc_val in exception_block["values"]:
            if not isinstance(exc_val, dict):
                continue
            if isinstance(exc_val.get("value"), str):
                exc_val["value"] = scrub_text(exc_val["value"])
            stacktrace = exc_val.get("stacktrace")
            if isinstance(stacktrace, dict) and isinstance(stacktrace.get("frames"), list):
                for frame in stacktrace["frames"]:
                    if isinstance(frame, dict) and isinstance(frame.get("vars"), Mapping):
                        frame["vars"] = scrub_mapping_value(frame["vars"])

    return cleaned
