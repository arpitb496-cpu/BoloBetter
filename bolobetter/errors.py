"""Documented Sarvam AI API error mapping without exposing credentials or raw headers."""

from __future__ import annotations

from typing import Dict

from sarvamai.core.api_error import ApiError

SARVAM_ERROR_GUIDE: Dict[int, Dict[str, str]] = {
    400: {
        "code": "invalid_request_error",
        "guidance": "Invalid parameters or unsupported audio/schema input. Fix the request before retrying.",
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
    422: {
        "code": "unprocessable_entity_error",
        "guidance": "Request failed Sarvam validation rules or structured schema constraints.",
    },
    429: {
        "code": "rate_limit_exceeded_error",
        "guidance": "Rate limit or model capacity reached. Wait briefly before retrying.",
    },
    500: {
        "code": "internal_server_error",
        "guidance": "Sarvam upstream error. Safe to retry after a short pause.",
    },
}


def format_safe_sarvam_error(exc: ApiError) -> str:
    """Return a sanitized error string for HTTP responses without leaking headers or secrets."""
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

    clean_detail = detail.strip()
    if clean_detail:
        parts.append(clean_detail)
    elif guide:
        parts.append(guide["guidance"])
    else:
        parts.append("Request rejected by Sarvam AI.")

    if guide and clean_detail and guide["guidance"] not in clean_detail:
        parts.append(f"({guide['guidance']})")
    if request_id:
        parts.append(f"[request_id={request_id}]")

    return " ".join(parts)
