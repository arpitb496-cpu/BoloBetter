"""Isolated Vercel Hobby Python serverless endpoint for Phase 7 public custom audio checks.

Disabled by default (`BOLOBETTER_PUBLIC_CUSTOM_ENABLED` must be explicitly enabled).
Processes audio ephemerally in memory with strict byte/duration caps, fail-closed durable
Upstash Redis quota enforcement, zero transcript/audio logging, and zero persistent storage.
"""

from __future__ import annotations

import json
import os
import sys
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any, BinaryIO, Callable, Dict, Mapping, Optional, Tuple
from urllib.parse import urlparse

from python_multipart.multipart import MultipartParser, parse_options_header
from sarvamai import SarvamAI

# Ensure repository root is importable when Vercel executes api/*.py directly.
_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from bolobetter.audio import PUBLIC_MAX_AUDIO_BYTES
from bolobetter.public_custom import (
    PUBLIC_MAX_MULTIPART_BYTES,
    PublicCustomConfig,
    PublicCustomError,
    get_public_custom_policy,
    run_public_custom_check,
)
from bolobetter.public_quota import QuotaStoreProtocol

_MAX_MULTIPART_PARTS = 12
_MAX_TEXT_FIELD_BYTES = 16 * 1024
_READ_CHUNK_BYTES = 64 * 1024

SECURITY_HEADERS: Dict[str, str] = {
    "Cache-Control": "no-store",
    "Pragma": "no-cache",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}


def _header_get(headers: Mapping[str, str], name: str, default: str = "") -> str:
    target = name.lower()
    for key, value in headers.items():
        if str(key).lower() == target and value is not None:
            return str(value)
    return default


def _is_cross_site_request(headers: Mapping[str, str]) -> bool:
    sec_fetch = _header_get(headers, "sec-fetch-site").strip().lower()
    if sec_fetch == "cross-site":
        return True
    origin = _header_get(headers, "origin").strip()
    if origin:
        host = (_header_get(headers, "x-forwarded-host") or _header_get(headers, "host")).strip().lower()
        parsed = urlparse(origin)
        origin_host = parsed.netloc.lower()
        if not host or origin_host != host:
            return True
    return False


def _extract_client_ip(headers: Mapping[str, str], fallback: str = "") -> str:
    vercel_ip = _header_get(headers, "x-vercel-forwarded-for")
    if vercel_ip:
        return vercel_ip.split(",")[0].strip()
    real_ip = _header_get(headers, "x-real-ip")
    if real_ip:
        return real_ip.strip()
    fwd = _header_get(headers, "x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return fallback or "unknown-ip"


def _parse_bounded_multipart(content_type: str, body: bytes) -> Dict[str, Tuple[Optional[str], Optional[str], bytes]]:
    """Parse multipart/form-data strictly within memory, part-count, and payload size caps."""
    ct_bytes, ct_params = parse_options_header(content_type or "")
    ct_str = ct_bytes.decode("latin1", errors="replace").lower() if isinstance(ct_bytes, bytes) else str(ct_bytes).lower()
    if ct_str != "multipart/form-data":
        raise PublicCustomError(
            400,
            "Requests must use multipart/form-data.",
            code="invalid_content_type",
        )

    boundary = ct_params.get(b"boundary") or ct_params.get("boundary")  # type: ignore[arg-type]
    if not boundary:
        raise PublicCustomError(400, "Missing multipart boundary.", code="malformed_multipart")
    if isinstance(boundary, str):
        boundary = boundary.encode("latin1")

    fields: Dict[str, Tuple[Optional[str], Optional[str], bytes]] = {}
    state: Dict[str, Any] = {
        "parts": 0,
        "hdrs": {},
        "key": bytearray(),
        "val": bytearray(),
        "chunks": [],
        "bytes": 0,
        "is_file": False,
        "name": "",
        "filename": None,
    }

    def _flush_header() -> None:
        if state["key"]:
            key_str = bytes(state["key"]).decode("latin1", errors="replace").lower()
            val_str = bytes(state["val"]).decode("utf-8", errors="replace")
            state["hdrs"][key_str] = val_str
            state["key"].clear()
            state["val"].clear()

    def on_part_begin() -> None:
        state["parts"] += 1
        if state["parts"] > _MAX_MULTIPART_PARTS:
            raise PublicCustomError(400, "Too many multipart form fields.", code="too_many_fields")
        state["hdrs"] = {}
        state["key"].clear()
        state["val"].clear()
        state["chunks"] = []
        state["bytes"] = 0
        state["is_file"] = False
        state["name"] = ""
        state["filename"] = None

    def on_header_field(data: bytes, start: int, end: int) -> None:
        if state["val"]:
            _flush_header()
        state["key"].extend(data[start:end])

    def on_header_value(data: bytes, start: int, end: int) -> None:
        state["val"].extend(data[start:end])

    def on_headers_finished() -> None:
        _flush_header()
        disp = state["hdrs"].get("content-disposition", "")
        _, params = parse_options_header(disp)
        raw_name = params.get(b"name") or params.get("name") or b""  # type: ignore[arg-type]
        name = raw_name.decode("utf-8", errors="replace") if isinstance(raw_name, bytes) else str(raw_name)
        raw_fname = params.get(b"filename") or params.get("filename")  # type: ignore[arg-type]
        filename = (
            raw_fname.decode("utf-8", errors="replace")
            if isinstance(raw_fname, bytes)
            else (str(raw_fname) if raw_fname is not None else None)
        )
        state["name"] = name
        state["filename"] = filename
        state["is_file"] = filename is not None or name == "audio_file"

    def on_part_data(data: bytes, start: int, end: int) -> None:
        size = end - start
        state["bytes"] += size
        if state["is_file"]:
            if state["bytes"] > PUBLIC_MAX_AUDIO_BYTES:
                raise PublicCustomError(
                    413,
                    "Audio file exceeds the 3 MB upload limit.",
                    code="payload_too_large",
                )
        else:
            if state["bytes"] > _MAX_TEXT_FIELD_BYTES:
                raise PublicCustomError(
                    400,
                    "Form field exceeds maximum allowed length.",
                    code="field_too_large",
                )
        state["chunks"].append(data[start:end])

    def on_part_end() -> None:
        name = state["name"]
        if name:
            fields[name] = (
                state["filename"],
                state["hdrs"].get("content-type"),
                b"".join(state["chunks"]),
            )
        state["chunks"] = []

    parser = MultipartParser(
        boundary,
        {
            "on_part_begin": on_part_begin,
            "on_header_field": on_header_field,
            "on_header_value": on_header_value,
            "on_headers_finished": on_headers_finished,
            "on_part_data": on_part_data,
            "on_part_end": on_part_end,
        },
    )
    try:
        parser.write(body)
        parser.finalize()
    except PublicCustomError:
        raise
    except Exception as exc:
        raise PublicCustomError(400, "Malformed multipart upload payload.", code="malformed_multipart") from exc

    return fields


def _read_bounded_stream(rfile: BinaryIO, content_length_header: str) -> bytes:
    """Read request stream safely up to `PUBLIC_MAX_MULTIPART_BYTES` before rejecting with 413."""
    if not content_length_header.strip():
        raise PublicCustomError(411, "Content-Length header is required.", code="length_required")
    try:
        declared_length = int(content_length_header.strip())
    except ValueError as exc:
        raise PublicCustomError(400, "Invalid Content-Length header.", code="invalid_content_length") from exc

    if declared_length < 0:
        raise PublicCustomError(400, "Invalid Content-Length header.", code="invalid_content_length")
    if declared_length > PUBLIC_MAX_MULTIPART_BYTES:
        raise PublicCustomError(
            413,
            "Upload payload exceeds the 3 MB public testing limit.",
            code="payload_too_large",
        )

    chunks = []
    remaining = declared_length
    while remaining > 0:
        chunk = rfile.read(min(_READ_CHUNK_BYTES, remaining))
        if not chunk:
            break
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def dispatch_public_custom_get(
    *,
    environ: Optional[Mapping[str, str]] = None,
    quota_store: Optional[QuotaStoreProtocol] = None,
    has_injected_client: bool = False,
) -> Tuple[int, Dict[str, str], Dict[str, Any]]:
    config = PublicCustomConfig.from_env(environ if environ is not None else os.environ)
    policy = get_public_custom_policy(
        config,
        quota_store=quota_store,
        has_injected_client=has_injected_client,
    )
    return 200, dict(SECURITY_HEADERS), policy


def dispatch_public_custom_post(
    *,
    headers: Mapping[str, str],
    body: bytes,
    client_ip: str = "",
    environ: Optional[Mapping[str, str]] = None,
    quota_store: Optional[QuotaStoreProtocol] = None,
    sarvam_client_factory: Optional[Callable[[], SarvamAI]] = None,
) -> Tuple[int, Dict[str, str], Dict[str, Any]]:
    resp_headers = dict(SECURITY_HEADERS)
    if _is_cross_site_request(headers):
        return 403, resp_headers, {"detail": "Cross-origin requests are not allowed.", "code": "forbidden_origin"}

    config = PublicCustomConfig.from_env(environ if environ is not None else os.environ)
    if not config.enabled:
        return (
            503,
            resp_headers,
            {
                "detail": "Public custom audio testing is disabled by default on this deployment.",
                "code": "feature_disabled",
            },
        )

    if config.weak_access_codes_rejected:
        return (
            503,
            resp_headers,
            {
                "detail": "Public custom audio testing is disabled due to insufficient access-code entropy.",
                "code": "weak_access_code_config",
            },
        )

    if not config.is_ready(
        has_injected_store=quota_store is not None,
        has_injected_client=sarvam_client_factory is not None,
    ):
        return (
            503,
            resp_headers,
            {
                "detail": "Public custom audio testing is unavailable: required server configuration is missing.",
                "code": "server_unconfigured",
            },
        )

    if len(body) > PUBLIC_MAX_MULTIPART_BYTES:
        return (
            413,
            resp_headers,
            {"detail": "Upload payload exceeds the 3 MB public testing limit.", "code": "payload_too_large"},
        )

    try:
        fields = _parse_bounded_multipart(_header_get(headers, "content-type"), body)
        script_val = fields.get("intended_script", (None, None, b""))[2].decode("utf-8", errors="replace")
        consent_val = fields.get("consent", (None, None, b""))[2].decode("utf-8", errors="replace")
        lang_val = fields.get("language_code", (None, None, b"hi-IN"))[2].decode("utf-8", errors="replace").strip() or "hi-IN"
        mode_val = fields.get("mode", (None, None, b"transcribe"))[2].decode("utf-8", errors="replace").strip() or "transcribe"
        code_val = (
            fields.get("access_code", (None, None, b""))[2].decode("utf-8", errors="replace")
            or _header_get(headers, "x-bolobetter-access-code")
        )
        audio_part = fields.get("audio_file")
        if audio_part is None:
            raise PublicCustomError(400, "Missing uploaded audio_file.", code="missing_audio")
        audio_filename, audio_ct, audio_bytes = audio_part
        resolved_ip = _extract_client_ip(headers, fallback=client_ip)
        payload = run_public_custom_check(
            config=config,
            intended_script=script_val,
            audio_bytes=audio_bytes,
            filename=audio_filename or "audio.wav",
            content_type=audio_ct,
            language_code=lang_val,
            mode=mode_val,
            consent=consent_val,
            access_code=code_val,
            client_ip=resolved_ip,
            quota_store=quota_store,
            sarvam_client_factory=sarvam_client_factory,
        )
        return 200, resp_headers, payload
    except PublicCustomError as exc:
        merged_headers = {**resp_headers, **exc.headers}
        return exc.status_code, merged_headers, {"detail": exc.detail, "code": exc.code}


class handler(BaseHTTPRequestHandler):
    """Vercel Python serverless HTTP handler for `/api/public_custom_test`."""

    def log_message(self, format: str, *args: Any) -> None:
        # Never log user requests, filenames, transcripts, IPs, or headers.
        return

    def _send_json(self, status_code: int, headers: Mapping[str, str], payload: Mapping[str, Any]) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:  # noqa: N802
        status, hdrs, payload = dispatch_public_custom_get()
        self._send_json(status, hdrs, payload)

    def do_POST(self) -> None:  # noqa: N802
        headers = {k: v for k, v in self.headers.items()}
        try:
            body = _read_bounded_stream(self.rfile, _header_get(headers, "content-length"))
        except PublicCustomError as exc:
            self._send_json(exc.status_code, SECURITY_HEADERS, {"detail": exc.detail, "code": exc.code})
            return

        client_ip = self.client_address[0] if self.client_address else ""
        status, hdrs, payload = dispatch_public_custom_post(
            headers=headers,
            body=body,
            client_ip=client_ip,
        )
        self._send_json(status, hdrs, payload)
