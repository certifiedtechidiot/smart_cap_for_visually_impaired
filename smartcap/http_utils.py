"""HTTP response checking and clean error classification across API providers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

import requests


@dataclass(frozen=True)
class HttpResult:
    """Normalized outcome of an HTTP request."""

    ok: bool
    status_code: Optional[int] = None
    error_kind: str = ""  # "", "network", "timeout", "auth", "rate_limit", "client", "server", "http", "parse"
    error_message: str = ""
    json_data: Optional[Dict[str, Any]] = None
    raw_bytes: bytes = b""

    @property
    def is_network_failure(self) -> bool:
        return self.error_kind in ("network", "timeout")


def is_2xx(status_code: int) -> bool:
    """Return True strictly for 2xx HTTP responses."""
    return 200 <= int(status_code) < 300


def classify_status_code(status_code: int) -> str:
    """Categorize non-2xx HTTP status codes cleanly."""
    if status_code in (401, 403):
        return "auth"
    if status_code == 402:
        return "billing"
    if status_code == 429:
        return "rate_limit"
    if 400 <= status_code < 500:
        return "client"
    if 500 <= status_code < 600:
        return "server"
    return "http"


def extract_http_error_message(response: requests.Response, limit: int = 300) -> str:
    """Extract a concise diagnostic message from a non-2xx HTTP response without leaking secrets."""
    try:
        payload = response.json()
        if isinstance(payload, dict):
            err = payload.get("error")
            if isinstance(err, dict):
                msg = err.get("message") or err.get("status") or str(err)
                return str(msg).strip()[:limit]
            if isinstance(err, str) and err.strip():
                return err.strip()[:limit]
            for key in ("message", "detail", "error_description"):
                val = payload.get(key)
                if val:
                    return str(val).strip()[:limit]
    except Exception:
        pass

    try:
        text = (response.text or "").strip().replace("\n", " ")
        if text:
            return text[:limit]
    except Exception:
        pass

    return f"HTTP {response.status_code}"


def check_json_response(response: requests.Response) -> HttpResult:
    """Validate strictly 2xx status and parse JSON cleanly."""
    if not is_2xx(response.status_code):
        return HttpResult(
            ok=False,
            status_code=response.status_code,
            error_kind=classify_status_code(response.status_code),
            error_message=extract_http_error_message(response),
        )

    try:
        data = response.json()
    except Exception as exc:
        return HttpResult(
            ok=False,
            status_code=response.status_code,
            error_kind="parse",
            error_message=f"Invalid JSON response: {exc}",
        )

    if not isinstance(data, dict):
        return HttpResult(
            ok=False,
            status_code=response.status_code,
            error_kind="parse",
            error_message="Unexpected non-object JSON payload.",
        )

    return HttpResult(ok=True, status_code=response.status_code, json_data=data)


def check_binary_response(
    response: requests.Response,
    expected_content_prefix: Optional[Tuple[str, ...]] = None,
) -> HttpResult:
    """Validate strictly 2xx status and non-empty binary payload."""
    if not is_2xx(response.status_code):
        return HttpResult(
            ok=False,
            status_code=response.status_code,
            error_kind=classify_status_code(response.status_code),
            error_message=extract_http_error_message(response),
        )

    content = response.content or b""
    if not content:
        return HttpResult(
            ok=False,
            status_code=response.status_code,
            error_kind="parse",
            error_message="Empty binary response body.",
        )

    content_type = (response.headers.get("Content-Type") or "").lower()
    if expected_content_prefix and content_type:
        if not any(content_type.startswith(prefix) for prefix in expected_content_prefix):
            return HttpResult(
                ok=False,
                status_code=response.status_code,
                error_kind="parse",
                error_message=f"Unexpected Content-Type: {content_type}",
            )

    return HttpResult(ok=True, status_code=response.status_code, raw_bytes=content)
