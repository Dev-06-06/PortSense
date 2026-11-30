"""Centralized SSRF-protected outbound HTTP client for PortSense."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping, Sequence
import ipaddress
import logging
import socket
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx

from app.core.config import OutboundHTTPSettings, get_settings
from app.infrastructure.observability.audit import emit_audit_event
from app.infrastructure.observability.scrubbing import scrub_url


logger = logging.getLogger(__name__)

REDIRECT_STATUS_CODES = frozenset({301, 302, 303, 307, 308})
SENSITIVE_REDIRECT_HEADERS = frozenset(
    {"authorization", "proxy-authorization", "cookie", "x-api-key", "x-csrf-token"}
)
BLOCKED_HOSTNAMES = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "metadata.google.internal",
        "metadata",
    }
)
_EXTRA_BLOCKED_NETWORKS = (
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.0.0.0/24"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("198.18.0.0/15"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
)


class SafeHTTPClientError(RuntimeError):
    """Base error raised when an outbound HTTP request fails safety or transport checks."""


class SSRFBlockedError(SafeHTTPClientError):
    """Raised when an outbound URL or redirect violates SSRF policy."""


class ResponseTooLargeError(SafeHTTPClientError):
    """Raised when an upstream response exceeds the configured byte limit."""


class UpstreamTimeoutError(SafeHTTPClientError):
    """Raised when an upstream HTTP request exceeds the configured timeout."""


class UpstreamRequestError(SafeHTTPClientError):
    """Raised when an upstream HTTP transport error occurs."""


def _is_forbidden_ip(raw_ip: str) -> bool:
    """Return whether an IP address string belongs to a private, loopback, or restricted range."""
    cleaned = str(raw_ip or "").strip().split("%", 1)[0]
    if not cleaned:
        return True
    try:
        parsed = ipaddress.ip_address(cleaned)
    except ValueError:
        return True

    candidates = [parsed]
    if isinstance(parsed, ipaddress.IPv6Address) and parsed.ipv4_mapped is not None:
        candidates.append(parsed.ipv4_mapped)

    for candidate in candidates:
        if (
            candidate.is_private
            or candidate.is_loopback
            or candidate.is_link_local
            or candidate.is_reserved
            or candidate.is_multicast
            or candidate.is_unspecified
            or not candidate.is_global
        ):
            return True
        if any(candidate in net for net in _EXTRA_BLOCKED_NETWORKS):
            return True
    return False


def _audit_ssrf_block(url: str, reason: str) -> None:
    """Emit a scrubbed security audit event whenever SafeHTTPClient blocks a request."""
    emit_audit_event(
        "outbound_http.blocked",
        outcome="blocked",
        target_type="outbound_url",
        target_id=scrub_url(url),
        reason=reason,
    )


def _validate_url_syntax(
    url: str,
    *,
    allow_http: bool = False,
    allowed_hosts: frozenset[str] | None = None,
) -> tuple[str, str, int]:
    """Validate URL scheme, credentials, port, and hostname before DNS resolution."""
    raw = str(url or "").strip()
    if not raw or any(ch.isspace() or ord(ch) < 32 for ch in raw):
        _audit_ssrf_block(raw, "invalid_url_format")
        raise SSRFBlockedError("Invalid outbound URL")

    try:
        parsed = urlsplit(raw)
    except Exception as exc:
        _audit_ssrf_block(raw, "url_parse_failed")
        raise SSRFBlockedError("Invalid outbound URL") from exc

    scheme = parsed.scheme.lower()
    allowed_schemes = {"https", "http"} if allow_http else {"https"}
    if scheme not in allowed_schemes:
        _audit_ssrf_block(raw, f"disallowed_scheme:{scheme or 'missing'}")
        raise SSRFBlockedError(f"Outbound URL scheme '{scheme or 'missing'}' is not allowed")

    if parsed.username is not None or parsed.password is not None:
        _audit_ssrf_block(raw, "embedded_credentials_blocked")
        raise SSRFBlockedError("Outbound URLs with embedded credentials are not allowed")

    hostname = (parsed.hostname or "").strip().lower()
    if not hostname:
        _audit_ssrf_block(raw, "missing_hostname")
        raise SSRFBlockedError("Outbound URL must include a hostname")

    if (
        hostname in BLOCKED_HOSTNAMES
        or hostname.endswith(".localhost")
        or hostname.endswith(".local")
        or hostname.endswith(".internal")
    ):
        _audit_ssrf_block(raw, "blocked_internal_hostname")
        raise SSRFBlockedError(f"Outbound host '{hostname}' is blocked")

    if allowed_hosts is not None and hostname not in allowed_hosts:
        _audit_ssrf_block(raw, "host_not_in_allowlist")
        raise SSRFBlockedError(f"Outbound host '{hostname}' is not in the allowlist")

    try:
        port = parsed.port
    except ValueError as exc:
        _audit_ssrf_block(raw, "invalid_port")
        raise SSRFBlockedError("Outbound URL has an invalid port") from exc

    effective_port = port if port is not None else (443 if scheme == "https" else 80)
    if effective_port < 1 or effective_port > 65535:
        _audit_ssrf_block(raw, "port_out_of_range")
        raise SSRFBlockedError("Outbound URL port out of range")

    # Catch literal IPv4/IPv6 as well as non-canonical integer/octal/hex IPv4 hosts.
    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        try:
            packed = socket.inet_aton(hostname)
        except OSError:
            packed = None
        if packed is not None:
            canonical_ip = str(ipaddress.IPv4Address(packed))
            if _is_forbidden_ip(canonical_ip):
                _audit_ssrf_block(raw, "blocked_ip_literal")
                raise SSRFBlockedError("Outbound target IP address is blocked")
    else:
        if _is_forbidden_ip(hostname):
            _audit_ssrf_block(raw, "blocked_ip_literal")
            raise SSRFBlockedError("Outbound target IP address is blocked")

    return scheme, hostname, effective_port


def resolve_host_ips(hostname: str, port: int) -> list[str]:
    """Resolve all TCP IP addresses for a hostname using the system DNS resolver."""
    infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    ips: list[str] = []
    for info in infos:
        sockaddr = info[4]
        if sockaddr and sockaddr[0]:
            ip_str = str(sockaddr[0]).split("%", 1)[0]
            if ip_str not in ips:
                ips.append(ip_str)
    return ips


def _validate_resolved_ips(url: str, ips: Sequence[str]) -> list[str]:
    """Verify every resolved IP address is globally routable and non-internal."""
    if not ips:
        _audit_ssrf_block(url, "dns_returned_no_ips")
        raise SSRFBlockedError("DNS resolution returned no addresses")
    for ip_str in ips:
        if _is_forbidden_ip(ip_str):
            _audit_ssrf_block(url, "blocked_resolved_ip")
            raise SSRFBlockedError("Outbound target resolved to a blocked IP range")
    return list(ips)


def validate_outbound_url_sync(
    url: str,
    *,
    allow_http: bool = False,
    allowed_hosts: frozenset[str] | None = None,
    resolver: Callable[[str, int], Sequence[str]] | None = None,
) -> tuple[str, str, int, list[str]]:
    """Synchronously validate URL syntax, DNS resolution, and all resolved IP addresses."""
    scheme, hostname, port = _validate_url_syntax(
        url,
        allow_http=allow_http,
        allowed_hosts=allowed_hosts,
    )
    active_resolver = resolver or resolve_host_ips
    try:
        resolved = active_resolver(hostname, port)
    except SSRFBlockedError:
        raise
    except OSError as exc:
        _audit_ssrf_block(url, "dns_resolution_failed")
        raise SSRFBlockedError("Unable to resolve outbound host") from exc
    return scheme, hostname, port, _validate_resolved_ips(url, resolved)


async def validate_outbound_url(
    url: str,
    *,
    allow_http: bool = False,
    allowed_hosts: frozenset[str] | None = None,
    resolver: Callable[[str, int], Sequence[str]] | None = None,
) -> tuple[str, str, int, list[str]]:
    """Asynchronously validate URL syntax, DNS resolution, and all resolved IP addresses."""
    scheme, hostname, port = _validate_url_syntax(
        url,
        allow_http=allow_http,
        allowed_hosts=allowed_hosts,
    )
    active_resolver = resolver or resolve_host_ips
    try:
        resolved = await asyncio.to_thread(active_resolver, hostname, port)
    except SSRFBlockedError:
        raise
    except OSError as exc:
        _audit_ssrf_block(url, "dns_resolution_failed")
        raise SSRFBlockedError("Unable to resolve outbound host") from exc
    return scheme, hostname, port, _validate_resolved_ips(url, resolved)


def _strip_sensitive_redirect_headers(
    headers: dict[str, str],
    *,
    same_origin: bool,
    drop_body_headers: bool,
) -> dict[str, str]:
    """Strip sensitive auth headers across origins and body headers on 301/302/303 redirects."""
    cleaned: dict[str, str] = {}
    for k, v in headers.items():
        lowered = k.lower()
        if not same_origin and lowered in SENSITIVE_REDIRECT_HEADERS:
            continue
        if drop_body_headers and lowered in {"content-length", "content-type"}:
            continue
        cleaned[k] = v
    return cleaned


def _check_content_length_header(url: str, headers: httpx.Headers, max_bytes: int) -> None:
    """Reject responses advertising a Content-Length larger than max_bytes."""
    raw_len = headers.get("content-length")
    if raw_len is None:
        return
    try:
        declared = int(raw_len.strip())
    except ValueError:
        return
    if declared > max_bytes:
        _audit_ssrf_block(url, f"content_length_exceeded:{declared}")
        raise ResponseTooLargeError(
            f"Response size {declared} bytes exceeds maximum {max_bytes} bytes"
        )


def _verify_peer_ip(url: str, stream_resp: httpx.Response) -> None:
    """Verify the connected peer socket IP (when available) is not a restricted range."""
    network_stream = stream_resp.extensions.get("network_stream")
    if network_stream is None or not hasattr(network_stream, "get_extra_info"):
        return
    server_addr = network_stream.get_extra_info("server_addr")
    if isinstance(server_addr, tuple) and server_addr:
        peer_ip = str(server_addr[0])
        if _is_forbidden_ip(peer_ip):
            _audit_ssrf_block(url, "blocked_connected_peer_ip")
            raise SSRFBlockedError("Outbound connection peer IP is blocked")


def _build_buffered_response(
    stream_resp: httpx.Response,
    body: bytes,
) -> httpx.Response:
    """Construct a complete httpx.Response from streamed status, headers, and bounded body."""
    headers = httpx.Headers(stream_resp.headers)
    # Remove encoding/length headers since httpx already decoded chunks into body bytes.
    if "content-encoding" in headers or "transfer-encoding" in headers:
        for hdr in ("content-encoding", "transfer-encoding", "content-length"):
            if hdr in headers:
                del headers[hdr]
    return httpx.Response(
        status_code=stream_resp.status_code,
        headers=headers,
        content=body,
        request=stream_resp.request,
    )


class SafeHTTPClient:
    """Centralized SSRF-safe HTTP client enforcing DNS/IP checks, redirect caps, timeouts, and size limits."""

    def __init__(
        self,
        *,
        settings: OutboundHTTPSettings | None = None,
        timeout_seconds: float | None = None,
        max_redirects: int | None = None,
        max_response_bytes: int | None = None,
        allow_http: bool | None = None,
        allowed_hosts: Sequence[str] | None = None,
        resolver: Callable[[str, int], Sequence[str]] | None = None,
        async_transport: httpx.AsyncBaseTransport | None = None,
        sync_transport: httpx.BaseTransport | None = None,
    ) -> None:
        """Configure SSRF, redirect, timeout, and response size limits for outbound requests."""
        base = settings or get_settings().outbound_http
        base.validate()

        self.timeout_seconds = (
            float(timeout_seconds) if timeout_seconds is not None else base.timeout_seconds
        )
        self.max_redirects = (
            int(max_redirects) if max_redirects is not None else base.max_redirects
        )
        self.max_response_bytes = (
            int(max_response_bytes) if max_response_bytes is not None else base.max_response_bytes
        )
        self.allow_http = bool(allow_http) if allow_http is not None else base.allow_http
        self.allowed_hosts = (
            frozenset(h.strip().lower() for h in allowed_hosts if h.strip())
            if allowed_hosts is not None
            else None
        )
        self._resolver = resolver
        self._async_transport = async_transport
        self._sync_transport = sync_transport

        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if self.max_redirects < 0:
            raise ValueError("max_redirects cannot be negative")
        if self.max_response_bytes <= 0:
            raise ValueError("max_response_bytes must be positive")

    async def request(
        self,
        method: str,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
        json: Any = None,
        data: Any = None,
        content: bytes | str | None = None,
        timeout: float | None = None,
        max_response_bytes: int | None = None,
        allow_http: bool | None = None,
    ) -> httpx.Response:
        """Execute an async HTTP request with SSRF validation, manual redirects, and size capping."""
        effective_timeout = float(timeout) if timeout is not None else self.timeout_seconds
        effective_max_bytes = (
            int(max_response_bytes)
            if max_response_bytes is not None
            else self.max_response_bytes
        )
        effective_allow_http = (
            bool(allow_http) if allow_http is not None else self.allow_http
        )

        current_method = method.strip().upper()
        current_url = str(url or "").strip()
        current_params = params
        current_headers = dict(headers or {})
        current_json = json
        current_data = data
        current_content = content

        client_kwargs: dict[str, Any] = {
            "timeout": httpx.Timeout(effective_timeout),
            "follow_redirects": False,
            "trust_env": False,
        }
        if self._async_transport is not None:
            client_kwargs["transport"] = self._async_transport

        async with httpx.AsyncClient(**client_kwargs) as client:
            for hop in range(self.max_redirects + 1):
                scheme, host, port, _ = await validate_outbound_url(
                    current_url,
                    allow_http=effective_allow_http,
                    allowed_hosts=self.allowed_hosts,
                    resolver=self._resolver,
                )

                try:
                    async with client.stream(
                        current_method,
                        current_url,
                        params=current_params,
                        headers=current_headers or None,
                        json=current_json,
                        data=current_data,
                        content=current_content,
                        follow_redirects=False,
                    ) as resp:
                        _verify_peer_ip(current_url, resp)
                        if resp.status_code in REDIRECT_STATUS_CODES:
                            location = resp.headers.get("location")
                            if location:
                                if hop >= self.max_redirects:
                                    _audit_ssrf_block(current_url, "max_redirects_exceeded")
                                    raise SSRFBlockedError(
                                        f"Exceeded maximum redirects ({self.max_redirects})"
                                    )
                                base_url = str(resp.url) if resp.url else current_url
                                next_url = urljoin(base_url, location)
                                next_scheme, next_host, next_port = _validate_url_syntax(
                                    next_url,
                                    allow_http=effective_allow_http,
                                    allowed_hosts=self.allowed_hosts,
                                )
                                same_origin = (
                                    (next_scheme, next_host, next_port)
                                    == (scheme, host, port)
                                )
                                drop_body = resp.status_code in {301, 302, 303} and current_method not in {"GET", "HEAD"}
                                current_headers = _strip_sensitive_redirect_headers(
                                    current_headers,
                                    same_origin=same_origin,
                                    drop_body_headers=drop_body,
                                )
                                if drop_body:
                                    current_method = "GET"
                                    current_json = None
                                    current_data = None
                                    current_content = None
                                current_params = None
                                current_url = next_url
                                continue

                        _check_content_length_header(
                            current_url, resp.headers, effective_max_bytes
                        )

                        buf = bytearray()
                        async for chunk in resp.aiter_bytes():
                            buf.extend(chunk)
                            if len(buf) > effective_max_bytes:
                                _audit_ssrf_block(current_url, "response_size_exceeded")
                                raise ResponseTooLargeError(
                                    f"Response exceeded maximum size of {effective_max_bytes} bytes"
                                )
                        return _build_buffered_response(resp, bytes(buf))

                except (SSRFBlockedError, ResponseTooLargeError):
                    raise
                except httpx.TimeoutException as exc:
                    raise UpstreamTimeoutError(
                        f"Upstream request timed out after {effective_timeout}s"
                    ) from exc
                except httpx.HTTPError as exc:
                    raise UpstreamRequestError(
                        f"Upstream HTTP request failed: {type(exc).__name__}"
                    ) from exc

        raise SSRFBlockedError(f"Exceeded maximum redirects ({self.max_redirects})")

    def request_sync(
        self,
        method: str,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
        json: Any = None,
        data: Any = None,
        content: bytes | str | None = None,
        timeout: float | None = None,
        max_response_bytes: int | None = None,
        allow_http: bool | None = None,
    ) -> httpx.Response:
        """Execute a synchronous HTTP request with SSRF validation, manual redirects, and size capping."""
        effective_timeout = float(timeout) if timeout is not None else self.timeout_seconds
        effective_max_bytes = (
            int(max_response_bytes)
            if max_response_bytes is not None
            else self.max_response_bytes
        )
        effective_allow_http = (
            bool(allow_http) if allow_http is not None else self.allow_http
        )

        current_method = method.strip().upper()
        current_url = str(url or "").strip()
        current_params = params
        current_headers = dict(headers or {})
        current_json = json
        current_data = data
        current_content = content

        client_kwargs: dict[str, Any] = {
            "timeout": httpx.Timeout(effective_timeout),
            "follow_redirects": False,
            "trust_env": False,
        }
        if self._sync_transport is not None:
            client_kwargs["transport"] = self._sync_transport

        with httpx.Client(**client_kwargs) as client:
            for hop in range(self.max_redirects + 1):
                scheme, host, port, _ = validate_outbound_url_sync(
                    current_url,
                    allow_http=effective_allow_http,
                    allowed_hosts=self.allowed_hosts,
                    resolver=self._resolver,
                )

                try:
                    with client.stream(
                        current_method,
                        current_url,
                        params=current_params,
                        headers=current_headers or None,
                        json=current_json,
                        data=current_data,
                        content=current_content,
                        follow_redirects=False,
                    ) as resp:
                        _verify_peer_ip(current_url, resp)
                        if resp.status_code in REDIRECT_STATUS_CODES:
                            location = resp.headers.get("location")
                            if location:
                                if hop >= self.max_redirects:
                                    _audit_ssrf_block(current_url, "max_redirects_exceeded")
                                    raise SSRFBlockedError(
                                        f"Exceeded maximum redirects ({self.max_redirects})"
                                    )
                                base_url = str(resp.url) if resp.url else current_url
                                next_url = urljoin(base_url, location)
                                next_scheme, next_host, next_port = _validate_url_syntax(
                                    next_url,
                                    allow_http=effective_allow_http,
                                    allowed_hosts=self.allowed_hosts,
                                )
                                same_origin = (
                                    (next_scheme, next_host, next_port)
                                    == (scheme, host, port)
                                )
                                drop_body = resp.status_code in {301, 302, 303} and current_method not in {"GET", "HEAD"}
                                current_headers = _strip_sensitive_redirect_headers(
                                    current_headers,
                                    same_origin=same_origin,
                                    drop_body_headers=drop_body,
                                )
                                if drop_body:
                                    current_method = "GET"
                                    current_json = None
                                    current_data = None
                                    current_content = None
                                current_params = None
                                current_url = next_url
                                continue

                        _check_content_length_header(
                            current_url, resp.headers, effective_max_bytes
                        )

                        buf = bytearray()
                        for chunk in resp.iter_bytes():
                            buf.extend(chunk)
                            if len(buf) > effective_max_bytes:
                                _audit_ssrf_block(current_url, "response_size_exceeded")
                                raise ResponseTooLargeError(
                                    f"Response exceeded maximum size of {effective_max_bytes} bytes"
                                )
                        return _build_buffered_response(resp, bytes(buf))

                except (SSRFBlockedError, ResponseTooLargeError):
                    raise
                except httpx.TimeoutException as exc:
                    raise UpstreamTimeoutError(
                        f"Upstream request timed out after {effective_timeout}s"
                    ) from exc
                except httpx.HTTPError as exc:
                    raise UpstreamRequestError(
                        f"Upstream HTTP request failed: {type(exc).__name__}"
                    ) from exc

        raise SSRFBlockedError(f"Exceeded maximum redirects ({self.max_redirects})")

    async def get(self, url: str, **kwargs: Any) -> httpx.Response:
        """Issue an async SSRF-safe HTTP GET request."""
        return await self.request("GET", url, **kwargs)

    async def post(self, url: str, **kwargs: Any) -> httpx.Response:
        """Issue an async SSRF-safe HTTP POST request."""
        return await self.request("POST", url, **kwargs)

    def get_sync(self, url: str, **kwargs: Any) -> httpx.Response:
        """Issue a synchronous SSRF-safe HTTP GET request."""
        return self.request_sync("GET", url, **kwargs)

    def post_sync(self, url: str, **kwargs: Any) -> httpx.Response:
        """Issue a synchronous SSRF-safe HTTP POST request."""
        return self.request_sync("POST", url, **kwargs)


def get_safe_http_client(**overrides: Any) -> SafeHTTPClient:
    """Create a SafeHTTPClient configured from current application settings."""
    return SafeHTTPClient(**overrides)
