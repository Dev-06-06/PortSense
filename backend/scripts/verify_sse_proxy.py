"""Live Vercel -> Render SSE proxy verification probe for PortSense Phase 6.

Usage:
    python scripts/verify_sse_proxy.py --base-url https://<app>.vercel.app --email user@example.com --password "..."
"""

from __future__ import annotations

import argparse
import json
import sys
import time

import httpx


def verify_sse_proxy(
    *,
    base_url: str,
    email: str,
    password: str,
    question: str = "What is portfolio diversification?",
    timeout_seconds: float = 60.0,
) -> int:
    base = base_url.rstrip("/")
    with httpx.Client(base_url=base, timeout=timeout_seconds) as client:
        login_resp = client.post(
            "/api/auth/login",
            json={"email": email, "password": password},
            headers={"Origin": base},
        )
        if login_resp.status_code != 200:
            print(f"Login failed: HTTP {login_resp.status_code} {login_resp.text}", file=sys.stderr)
            return 1

        csrf_token = client.cookies.get("portsense_csrf_token")
        if not csrf_token:
            print("Missing portsense_csrf_token cookie after login", file=sys.stderr)
            return 1

        started = time.perf_counter()
        first_byte_ms: float | None = None
        event_types: list[str] = []
        keepalives = 0

        with client.stream(
            "POST",
            "/api/ai-centre/query/stream",
            json={"question": question},
            headers={
                "Origin": base,
                "X-CSRF-Token": csrf_token,
                "Accept-Encoding": "gzip",
            },
        ) as resp:
            if resp.status_code != 200:
                print(f"Stream failed: HTTP {resp.status_code}", file=sys.stderr)
                return 1

            content_type = resp.headers.get("content-type", "")
            content_encoding = resp.headers.get("content-encoding", "")
            cache_control = resp.headers.get("cache-control", "")
            if not content_type.startswith("text/event-stream"):
                print(f"Unexpected Content-Type: {content_type}", file=sys.stderr)
                return 1
            if "gzip" in content_encoding.lower():
                print(f"SSE response was compressed: Content-Encoding={content_encoding}", file=sys.stderr)
                return 1

            for line in resp.iter_lines():
                if first_byte_ms is None:
                    first_byte_ms = (time.perf_counter() - started) * 1000.0
                if line.startswith(":"):
                    keepalives += 1
                elif line.startswith("data: "):
                    payload = json.loads(line[6:])
                    event_types.append(str(payload.get("type", "unknown")))

        total_ms = (time.perf_counter() - started) * 1000.0
        print(
            json.dumps(
                {
                    "ok": bool(event_types) and event_types[-1] in {"done", "interrupt"},
                    "first_byte_ms": round(first_byte_ms or 0.0, 2),
                    "total_ms": round(total_ms, 2),
                    "keepalives": keepalives,
                    "event_types": event_types,
                    "cache_control": cache_control,
                },
                indent=2,
            )
        )
        return 0 if event_types and event_types[-1] in {"done", "interrupt"} else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify PortSense SSE streaming through Vercel proxy")
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument("--question", default="What is portfolio diversification?")
    parser.add_argument("--timeout", type=float, default=60.0)
    args = parser.parse_args()
    return verify_sse_proxy(
        base_url=args.base_url,
        email=args.email,
        password=args.password,
        question=args.question,
        timeout_seconds=args.timeout,
    )


if __name__ == "__main__":
    raise SystemExit(main())
