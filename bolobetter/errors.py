"""Documented Sarvam AI API error mapping without exposing credentials, model IDs, or headers."""

from __future__ import annotations

from typing import Dict, Sequence

from sarvamai.core.api_error import ApiError

from .sarvam_client import PUBLIC_TTS_DISPLAY_LABEL, get_sensitive_redaction_values

SARVAM_ERROR_GUIDE: Dict[int, Dict[str, str]] = {
    400: {
        "code": "invalid_request_error",
        "guidance": "Invalid parameters, text over request char limit, tags-only input, or incompatible codec/sample rate. Fix inputs before retrying.",
    },
    401: {
        "code": "unauthorized",
        "guidance": "Missing, expired, or invalid SARVAM_API_KEY in backend .env.",
    },
    403: {
        "code": "forbidden",
        "guidance": "Authentication or permission rejected for SARVAM_API_KEY.",
    },
    402: {
        "code": "insufficient_quota_error",
        "guidance": "Sarvam free/account credits exhausted. Check balance on dashboard.sarvam.ai before retrying.",
    },
    404: {
        "code": "not_found_error",
        "guidance": "Requested resource or pronunciation dictionary ID was not found.",
    },
    422: {
        "code": "unprocessable_entity_error",
        "guidance": f"Request failed Sarvam validation rules or account access for {PUBLIC_TTS_DISPLAY_LABEL} is not enabled yet.",
    },
    429: {
        "code": "rate_limit_exceeded_error",
        "guidance": "Rate limit or model capacity reached. Wait briefly (honoring Retry-After if sent) before retrying.",
    },
    500: {
        "code": "internal_server_error",
        "guidance": "Sarvam upstream error. Safe to retry after a short pause.",
    },
    503: {
        "code": "service_unavailable",
        "guidance": "Service temporarily busy or slow. Wait briefly (honoring Retry-After if sent) before retrying.",
    },
    504: {
        "code": "gateway_timeout",
        "guidance": "Upstream synthesis timed out. Retry after a pause or use shorter text chunks.",
    },
}


def redact_sensitive_text(text: str, *, extra_secrets: Sequence[str] = ()) -> str:
    """Scrub configured API keys and private model IDs from any outbound string or error detail."""
    sanitized = text
    candidates = list(get_sensitive_redaction_values()) + [s for s in extra_secrets if s]
    for secret in sorted(set(candidates), key=len, reverse=True):
        if len(secret) >= 4:
            sanitized = sanitized.replace(secret, "[redacted]")
    return sanitized


def _extract_retry_after(headers: object) -> str:
    if not isinstance(headers, dict):
        return ""
    for k, v in headers.items():
        if str(k).lower() == "retry-after" and v is not None:
            return str(v).strip()
    return ""


def format_safe_sarvam_error(
    exc: ApiError,
    *,
    extra_secrets: Sequence[str] = (),
) -> str:
    """Return a sanitized error string for HTTP responses without leaking headers, keys, or private model IDs."""
    body = exc.body
    detail = ""
    error_code = ""
    request_id = ""

    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, dict):
            detail = str(err.get("message") or err.get("code") or "")
            error_code = str(err.get("code") or "")
            request_id = str(err.get("request_id") or "")
        elif err:
            detail = str(err)
        elif body.get("message"):
            detail = str(body.get("message"))
        elif body.get("detail"):
            detail = str(body.get("detail"))
    elif isinstance(body, str):
        detail = body

    status = exc.status_code
    guide = SARVAM_ERROR_GUIDE.get(status or 0)
    parts = [f"Sarvam AI error ({status})" if status is not None else "Sarvam AI error"]

    if error_code:
        parts.append(f"[{error_code}]")
    elif guide:
        parts.append(f"[{guide['code']}]")

    clean_detail = redact_sensitive_text(detail.strip(), extra_secrets=extra_secrets)
    if clean_detail:
        parts.append(clean_detail)
    elif guide:
        parts.append(guide["guidance"])
    else:
        parts.append("Request rejected by Sarvam AI.")

    if guide and clean_detail and guide["guidance"] not in clean_detail:
        parts.append(f"({guide['guidance']})")

    retry_after = _extract_retry_after(getattr(exc, "headers", None))
    if retry_after:
        parts.append(f"[retry_after={retry_after}]")
    if request_id:
        parts.append(f"[request_id={request_id}]")

    return redact_sensitive_text(" ".join(parts), extra_secrets=extra_secrets)
