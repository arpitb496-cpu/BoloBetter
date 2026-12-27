"""Durable, atomic, fail-closed Upstash Redis REST quota guard for public custom testing.

Zero in-memory fallback is provided in production: if Upstash credentials are missing,
malformed, unreachable, or return unexpected payloads, callers fail closed (HTTP 503)
before executing any upstream Sarvam request.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, List, Optional, Protocol, Sequence

DEFAULT_UPSTASH_TIMEOUT_SECONDS = 4.0
DEDICATED_SUPABASE_HOST = "rdavumhknphotgfdhchv.supabase.co"
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")


def is_valid_sha256_hex(value: str) -> bool:
    return bool(isinstance(value, str) and _HEX64_RE.match(value))


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Fail closed if a quota storage endpoint attempts an HTTP redirect."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise QuotaUnavailableError(f"Quota storage attempted an unauthorized HTTP {code} redirect.")

KEY_GLOBAL_REQS = "bolo:p7:global:reqs"
KEY_GLOBAL_105B = "bolo:p7:global:105b"
KEY_PREFIX_CODE = "bolo:p7:code:"
KEY_PREFIX_IP = "bolo:p7:ip:"
KEY_PREFIX_AUTHFAIL = "bolo:p7:authfail:"
KEY_PREFIX_DEDUP = "bolo:p7:dedup:"

_RESERVE_REQUEST_LUA = """
if redis.call("EXISTS", KEYS[4]) == 1 then
    return {"DUP"}
end
local g = tonumber(redis.call("GET", KEYS[1]) or "0")
if g >= tonumber(ARGV[1]) then
    return {"GLOBAL_CAP", g}
end
local c = tonumber(redis.call("GET", KEYS[2]) or "0")
if c >= tonumber(ARGV[2]) then
    return {"CODE_CAP", c}
end
local ip = tonumber(redis.call("GET", KEYS[3]) or "0")
if ip >= tonumber(ARGV[3]) then
    return {"IP_CAP", ip}
end
local ng = redis.call("INCR", KEYS[1])
local nc = redis.call("INCR", KEYS[2])
local nip = redis.call("INCR", KEYS[3])
if nip == 1 or redis.call("TTL", KEYS[3]) < 0 then
    redis.call("EXPIRE", KEYS[3], tonumber(ARGV[4]))
end
redis.call("SET", KEYS[4], "1", "EX", tonumber(ARGV[5]))
return {"OK", ng, nc, nip}
"""

_RESERVE_105B_LUA = """
local cur = tonumber(redis.call("GET", KEYS[1]) or "0")
if cur >= tonumber(ARGV[1]) then
    return 0
end
redis.call("INCR", KEYS[1])
return 1
"""

_RECORD_AUTH_FAIL_LUA = """
local fails = redis.call("INCR", KEYS[1])
if fails == 1 or redis.call("TTL", KEYS[1]) < 0 then
    redis.call("EXPIRE", KEYS[1], tonumber(ARGV[2]))
end
if fails > tonumber(ARGV[1]) then
    return 0
end
return 1
"""


class QuotaUnavailableError(RuntimeError):
    """Raised whenever durable quota storage cannot be verified (must fail closed)."""


class QuotaExceededError(RuntimeError):
    """Raised when global, access-code, or client IP quota limits have been exhausted."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "quota_exceeded",
        retry_after_seconds: Optional[int] = None,
    ) -> None:
        self.code = code
        self.retry_after_seconds = retry_after_seconds
        super().__init__(message)


class DuplicateSubmissionError(RuntimeError):
    """Raised when an identical custom audio submission is already active or recently handled."""


@dataclass(frozen=True)
class QuotaReservation:
    """Atomic quota slot granted before invoking upstream Sarvam transcription."""

    fingerprint_key: str
    global_used: int
    code_used: int
    ip_used: int


def hmac_identifier(secret: str, namespace: str, value: str) -> str:
    """Derive an irreversible keyed digest so Redis never stores raw IPs, codes, or text."""
    key_bytes = secret.encode("utf-8")
    msg_bytes = f"{namespace}:{value}".encode("utf-8")
    return hmac.new(key_bytes, msg_bytes, hashlib.sha256).hexdigest()


def make_submission_fingerprint(
    *,
    secret: str,
    code_digest: str,
    audio_sha256: str,
    script_sha256: str,
    language_code: str,
    mode: str,
) -> str:
    """Build deterministic idempotency key for duplicate & double-click request deduplication."""
    raw = f"{code_digest}|{audio_sha256}|{script_sha256}|{language_code}|{mode}"
    return hmac_identifier(secret, "dedup", raw)


class QuotaStoreProtocol(Protocol):
    """Minimal contract shared by the Upstash Redis REST client and test harnesses."""

    def eval_command(self, command: Sequence[Any], *, timeout: Optional[float] = None) -> Any: ...


class PostgresRpcProtocol(Protocol):
    """Minimal contract shared by the Supabase PostgREST RPC client and test harnesses."""

    def call_rpc(self, fn_name: str, params: dict[str, Any], *, timeout: Optional[float] = None) -> Any: ...


class QuotaGuardProtocol(Protocol):
    """Backend-agnostic durable quota guard contract implemented by Redis and Postgres."""

    def is_global_exhausted(self, *, global_max: int, timeout: Optional[float] = None) -> bool: ...

    def record_auth_failure(
        self,
        *,
        ip_digest: str,
        max_failures: int,
        window_seconds: int,
        timeout: Optional[float] = None,
    ) -> None: ...

    def reserve_custom_request(
        self,
        *,
        code_digest: str,
        ip_digest: str,
        fingerprint_digest: str,
        global_max: int,
        code_max: int,
        ip_max: int,
        ip_window_seconds: int,
        dedup_ttl_seconds: int,
        timeout: Optional[float] = None,
    ) -> QuotaReservation: ...

    def reserve_105b_review(self, *, global_max_105b: int, timeout: Optional[float] = None) -> str: ...

    def release_dedup_key(self, fingerprint_key: str, *, timeout: Optional[float] = None) -> None: ...


class RedisRestQuotaClient:
    """Stateless Upstash Redis REST HTTP client requiring zero persistent TCP sockets."""

    def __init__(
        self,
        rest_url: str,
        rest_token: str,
        *,
        timeout: float = DEFAULT_UPSTASH_TIMEOUT_SECONDS,
        allow_insecure_local: bool = False,
        transport: Optional[Callable[[str, dict[str, str], bytes, float], tuple[int, bytes]]] = None,
    ) -> None:
        clean_url = (rest_url or "").strip().rstrip("/")
        clean_token = (rest_token or "").strip()
        if not clean_url or not clean_token:
            raise QuotaUnavailableError(
                "Durable quota store (UPSTASH_REDIS_REST_URL / UPSTASH_REDIS_REST_TOKEN) is not configured."
            )
        parsed = urllib.parse.urlparse(clean_url)
        is_local = parsed.hostname in {"127.0.0.1", "localhost", "::1"}
        if parsed.scheme != "https" and not (allow_insecure_local and parsed.scheme == "http" and is_local):
            raise QuotaUnavailableError("Quota store URL must use HTTPS.")
        self._url = clean_url
        self._token = clean_token
        self._timeout = timeout
        self._transport = transport

    def eval_command(self, command: Sequence[Any], *, timeout: Optional[float] = None) -> Any:
        payload = json.dumps(list(command)).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        effective_timeout = max(0.25, min(self._timeout, timeout)) if timeout is not None else self._timeout
        try:
            if self._transport is not None:
                status, raw_body = self._transport(self._url, headers, payload, effective_timeout)
            else:
                req = urllib.request.Request(
                    self._url,
                    data=payload,
                    headers=headers,
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=effective_timeout) as resp:
                    status = int(resp.status)
                    raw_body = resp.read()
        except urllib.error.HTTPError as exc:
            raise QuotaUnavailableError(
                f"Quota storage returned HTTP {exc.code}."
            ) from exc
        except Exception as exc:
            raise QuotaUnavailableError(
                f"Quota storage unavailable ({type(exc).__name__})."
            ) from exc

        if status < 200 or status >= 300:
            raise QuotaUnavailableError(f"Quota storage returned HTTP {status}.")

        try:
            parsed = json.loads(raw_body.decode("utf-8"))
        except Exception as exc:
            raise QuotaUnavailableError("Quota storage returned invalid JSON.") from exc

        if not isinstance(parsed, dict) or parsed.get("error"):
            raise QuotaUnavailableError("Quota storage returned an error response.")
        if "result" not in parsed:
            raise QuotaUnavailableError("Quota storage omitted command result.")
        return parsed["result"]


class PublicQuotaGuard:
    """High-level atomic quota coordinator backed exclusively by a durable Redis REST store."""

    def __init__(self, store: QuotaStoreProtocol) -> None:
        self._store = store

    def _run_eval(self, command: Sequence[Any], *, timeout: Optional[float] = None) -> Any:
        if timeout is None:
            return self._store.eval_command(command)
        try:
            return self._store.eval_command(command, timeout=timeout)
        except TypeError:
            return self._store.eval_command(command)

    def is_global_exhausted(self, *, global_max: int, timeout: Optional[float] = None) -> bool:
        """Read global counter atomically without mutation; fails closed on store error."""
        raw = self._run_eval(["GET", KEY_GLOBAL_REQS], timeout=timeout)
        used = int(raw) if raw is not None else 0
        return used >= global_max

    def record_auth_failure(
        self,
        *,
        ip_digest: str,
        max_failures: int,
        window_seconds: int,
        timeout: Optional[float] = None,
    ) -> None:
        """Throttle repeated invalid access code attempts by hashed IP."""
        res = self._run_eval(
            [
                "EVAL",
                _RECORD_AUTH_FAIL_LUA,
                1,
                f"{KEY_PREFIX_AUTHFAIL}{ip_digest}",
                int(max_failures),
                int(window_seconds),
            ],
            timeout=timeout,
        )
        if res == 0:
            raise QuotaExceededError(
                "Too many invalid access code attempts. Wait before trying again.",
                code="auth_rate_limited",
                retry_after_seconds=int(window_seconds),
            )
        if res != 1:
            raise QuotaUnavailableError("Unexpected auth-throttle response from quota storage.")

    def reserve_custom_request(
        self,
        *,
        code_digest: str,
        ip_digest: str,
        fingerprint_digest: str,
        global_max: int,
        code_max: int,
        ip_max: int,
        ip_window_seconds: int,
        dedup_ttl_seconds: int,
        timeout: Optional[float] = None,
    ) -> QuotaReservation:
        """Atomically enforce dedup, global cap, code cap, and IP window in one Lua call."""
        dedup_key = f"{KEY_PREFIX_DEDUP}{fingerprint_digest}"
        res = self._run_eval(
            [
                "EVAL",
                _RESERVE_REQUEST_LUA,
                4,
                KEY_GLOBAL_REQS,
                f"{KEY_PREFIX_CODE}{code_digest}",
                f"{KEY_PREFIX_IP}{ip_digest}",
                dedup_key,
                int(global_max),
                int(code_max),
                int(ip_max),
                int(ip_window_seconds),
                int(dedup_ttl_seconds),
            ],
            timeout=timeout,
        )
        if not isinstance(res, list) or not res:
            raise QuotaUnavailableError("Unexpected quota reservation payload.")

        tag = str(res[0])
        if tag == "DUP":
            raise DuplicateSubmissionError(
                "Duplicate or in-flight request already submitted for this audio and script. Wait before resubmitting."
            )
        if tag == "GLOBAL_CAP":
            raise QuotaExceededError(
                "Public custom testing global budget is exhausted for this deployment. Use the recorded demo instead.",
                code="global_cap_reached",
            )
        if tag == "CODE_CAP":
            raise QuotaExceededError(
                "This access code has reached its public custom testing limit.",
                code="code_cap_reached",
            )
        if tag == "IP_CAP":
            raise QuotaExceededError(
                "Too many custom audio checks from this connection recently. Wait before trying again.",
                code="ip_rate_limited",
                retry_after_seconds=int(ip_window_seconds),
            )
        if tag == "OK" and len(res) >= 4:
            return QuotaReservation(
                fingerprint_key=dedup_key,
                global_used=int(res[1]),
                code_used=int(res[2]),
                ip_used=int(res[3]),
            )
        raise QuotaUnavailableError("Malformed quota reservation status.")

    def reserve_105b_review(
        self,
        *,
        global_max_105b: int,
        timeout: Optional[float] = None,
    ) -> str:
        """Atomically reserve one conditional 105B slot: 'reserved', 'cap_reached', or 'unavailable'."""
        if global_max_105b <= 0:
            return "cap_reached"
        try:
            res = self._run_eval(
                ["EVAL", _RESERVE_105B_LUA, 1, KEY_GLOBAL_105B, int(global_max_105b)],
                timeout=timeout,
            )
        except Exception:
            return "unavailable"
        return "reserved" if res == 1 else "cap_reached"

    def release_dedup_key(self, fingerprint_key: str, *, timeout: Optional[float] = None) -> None:
        """Release temporary dedup lock after transient upstream error without restoring spend count."""
        try:
            self._run_eval(["DEL", fingerprint_key], timeout=timeout)
        except Exception:
            pass


class SupabasePostgresRpcClient:
    """Stateless HTTPS PostgREST RPC client for dedicated Supabase Postgres quota functions."""

    def __init__(
        self,
        supabase_url: str,
        service_role_key: str,
        *,
        timeout: float = DEFAULT_UPSTASH_TIMEOUT_SECONDS,
        allow_insecure_local: bool = False,
        transport: Optional[Callable[[str, dict[str, str], bytes, float], tuple[int, bytes]]] = None,
    ) -> None:
        clean_url = (supabase_url or "").strip().rstrip("/")
        clean_key = (service_role_key or "").strip()
        if not clean_url or not clean_key:
            raise QuotaUnavailableError(
                "Durable Postgres quota store (SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY) is not configured."
            )
        parsed = urllib.parse.urlparse(clean_url)
        if (
            parsed.scheme != "https"
            or parsed.hostname != DEDICATED_SUPABASE_HOST
            or parsed.port is not None
            or parsed.path not in ("", "/")
            or parsed.query
            or parsed.fragment
            or parsed.username is not None
            or parsed.password is not None
        ):
            raise QuotaUnavailableError(
                f"Supabase URL must be exact HTTPS origin https://{DEDICATED_SUPABASE_HOST}."
            )
        self._base_url = clean_url
        self._key = clean_key
        self._timeout = timeout
        self._transport = transport
        self._opener = urllib.request.build_opener(_NoRedirectHandler())

    def call_rpc(self, fn_name: str, params: dict[str, Any], *, timeout: Optional[float] = None) -> Any:
        endpoint = f"{self._base_url}/rest/v1/rpc/{fn_name}"
        payload = json.dumps(params).encode("utf-8")
        headers = {
            "apikey": self._key,
            "Authorization": f"Bearer {self._key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        effective_timeout = max(0.25, min(self._timeout, timeout)) if timeout is not None else self._timeout
        try:
            if self._transport is not None:
                status, raw_body = self._transport(endpoint, headers, payload, effective_timeout)
            else:
                req = urllib.request.Request(
                    endpoint,
                    data=payload,
                    headers=headers,
                    method="POST",
                )
                with self._opener.open(req, timeout=effective_timeout) as resp:
                    status = int(resp.status)
                    raw_body = resp.read()
        except QuotaUnavailableError:
            raise
        except urllib.error.HTTPError as exc:
            raise QuotaUnavailableError(f"Postgres quota RPC returned HTTP {exc.code}.") from exc
        except Exception as exc:
            raise QuotaUnavailableError(
                f"Postgres quota storage unavailable ({type(exc).__name__})."
            ) from exc

        if 300 <= status < 400:
            raise QuotaUnavailableError(f"Postgres quota RPC returned forbidden HTTP {status} redirect.")
        if status < 200 or status >= 300:
            raise QuotaUnavailableError(f"Postgres quota RPC returned HTTP {status}.")

        if not raw_body:
            return None
        try:
            return json.loads(raw_body.decode("utf-8"))
        except Exception as exc:
            raise QuotaUnavailableError("Postgres quota RPC returned invalid JSON.") from exc


class PostgresQuotaGuard:
    """High-level atomic quota coordinator backed by Supabase Postgres RPCs."""

    def __init__(self, rpc_client: PostgresRpcProtocol) -> None:
        self._rpc = rpc_client

    def _run_rpc(self, fn_name: str, params: dict[str, Any], *, timeout: Optional[float] = None) -> Any:
        if timeout is None:
            return self._rpc.call_rpc(fn_name, params)
        try:
            return self._rpc.call_rpc(fn_name, params, timeout=timeout)
        except TypeError:
            return self._rpc.call_rpc(fn_name, params)

    def is_global_exhausted(self, *, global_max: int, timeout: Optional[float] = None) -> bool:
        """Read global counter without mutation; fails closed on DB/RPC error."""
        res = self._run_rpc("bb_p7_is_global_exhausted", {"p_global_max": int(global_max)}, timeout=timeout)
        if not isinstance(res, bool):
            raise QuotaUnavailableError("Unexpected global quota status from Postgres.")
        return res

    def record_auth_failure(
        self,
        *,
        ip_digest: str,
        max_failures: int,
        window_seconds: int,
        timeout: Optional[float] = None,
    ) -> None:
        """Throttle repeated invalid access code attempts by hashed IP."""
        if not is_valid_sha256_hex(ip_digest):
            raise QuotaUnavailableError("Invalid HMAC ip digest format.")
        res = self._run_rpc(
            "bb_p7_record_auth_failure",
            {
                "p_ip_digest": ip_digest,
                "p_max_failures": int(max_failures),
                "p_window_seconds": int(window_seconds),
            },
            timeout=timeout,
        )
        if res == 0:
            raise QuotaExceededError(
                "Too many invalid access code attempts. Wait before trying again.",
                code="auth_rate_limited",
                retry_after_seconds=int(window_seconds),
            )
        if res != 1:
            raise QuotaUnavailableError("Unexpected auth-throttle response from Postgres quota storage.")

    def reserve_custom_request(
        self,
        *,
        code_digest: str,
        ip_digest: str,
        fingerprint_digest: str,
        global_max: int,
        code_max: int,
        ip_max: int,
        ip_window_seconds: int,
        dedup_ttl_seconds: int,
        timeout: Optional[float] = None,
    ) -> QuotaReservation:
        """Atomically enforce dedup, global cap, code cap, and IP window in one DB transaction."""
        if (
            not is_valid_sha256_hex(code_digest)
            or not is_valid_sha256_hex(ip_digest)
            or not is_valid_sha256_hex(fingerprint_digest)
        ):
            raise QuotaUnavailableError("Invalid HMAC digest parameter format.")
        if int(global_max) != 1 or int(code_max) != 1 or int(ip_max) != 1:
            raise QuotaUnavailableError("Owner-mode Postgres quota requires explicit 1-request caps.")

        res = self._run_rpc(
            "bb_p7_reserve_custom_request",
            {
                "p_code_digest": code_digest,
                "p_ip_digest": ip_digest,
                "p_fingerprint_digest": fingerprint_digest,
                "p_global_max": int(global_max),
                "p_code_max": int(code_max),
                "p_ip_max": int(ip_max),
                "p_ip_window_seconds": int(ip_window_seconds),
                "p_dedup_ttl_seconds": int(dedup_ttl_seconds),
            },
            timeout=timeout,
        )
        if not isinstance(res, dict) or "status" not in res:
            raise QuotaUnavailableError("Unexpected Postgres quota reservation payload.")

        tag = str(res["status"])
        if tag == "DUP":
            raise DuplicateSubmissionError(
                "Duplicate or in-flight request already submitted for this audio and script. Wait before resubmitting."
            )
        if tag == "GLOBAL_CAP":
            raise QuotaExceededError(
                "Public custom testing global budget is exhausted for this deployment. Use the recorded demo instead.",
                code="global_cap_reached",
            )
        if tag == "CODE_CAP":
            raise QuotaExceededError(
                "This access code has reached its public custom testing limit.",
                code="code_cap_reached",
            )
        if tag == "IP_CAP":
            raise QuotaExceededError(
                "Too many custom audio checks from this connection recently. Wait before trying again.",
                code="ip_rate_limited",
                retry_after_seconds=int(ip_window_seconds),
            )
        if tag == "OK":
            g_used = res.get("global_used")
            c_used = res.get("code_used")
            i_used = res.get("ip_used")
            fp_key = str(res.get("fingerprint_key") or "")
            if (
                isinstance(g_used, bool)
                or isinstance(c_used, bool)
                or isinstance(i_used, bool)
                or not isinstance(g_used, int)
                or not isinstance(c_used, int)
                or not isinstance(i_used, int)
                or not (1 <= g_used <= int(global_max))
                or not (1 <= c_used <= int(code_max))
                or not (1 <= i_used <= int(ip_max))
                or fp_key != f"dedup:{fingerprint_digest}"
            ):
                raise QuotaUnavailableError("Invalid or out-of-bounds reservation counters from Postgres.")
            return QuotaReservation(
                fingerprint_key=fp_key,
                global_used=g_used,
                code_used=c_used,
                ip_used=i_used,
            )
        raise QuotaUnavailableError("Malformed Postgres quota reservation status.")

    def reserve_105b_review(self, *, global_max_105b: int, timeout: Optional[float] = None) -> str:
        """Atomically reserve one conditional 105B slot: 'reserved', 'cap_reached', or 'unavailable'."""
        if global_max_105b <= 0:
            return "cap_reached"
        try:
            res = self._run_rpc(
                "bb_p7_reserve_105b_review",
                {"p_global_max_105b": int(global_max_105b)},
                timeout=timeout,
            )
        except Exception:
            return "unavailable"
        return "reserved" if res == 1 else "cap_reached"

    def release_dedup_key(self, fingerprint_key: str, *, timeout: Optional[float] = None) -> None:
        """Release temporary dedup lock after transient upstream error without restoring spend count."""
        try:
            self._run_rpc("bb_p7_release_dedup_key", {"p_fingerprint_key": fingerprint_key}, timeout=timeout)
        except Exception:
            pass
