"""Owner-local, consent-gated Sarvam Managed Agents release checklist.

REST contract: https://docs.sarvam.ai/managed-agents/sdks/rest-api
A draft or a saved version alone is never sufficient. Never provision, publish,
detach connectors, or deploy from the adapter. Block unresolved references.
Set SARVAM_MANAGED_AGENT_ID and SARVAM_MANAGED_AGENT_VERSION explicitly.
Only the pinned, verified settings version can receive a review summary.
The provider may retain conversations; no raw script, transcript or audio is sent.
"""
from __future__ import annotations

import json
import math
import os
import re
import threading
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Mapping, Optional

import pydantic

from .errors import redact_sensitive_text
from .meaning_check import assess_alignment_meaning
from .sarvam_client import get_sarvam_api_key
from .stt import TranscriptionAnalysis

MANAGED_AGENTS_BASE_URL = "https://chat.sarvamclaw.sarvam.ai"
MANAGED_AGENTS_ORIGIN_HEADER = "managed_agents"
MANAGED_AGENT_MAX_TURNS = 1
MANAGED_AGENT_MAX_INPUT_CHARS = 1800
MANAGED_AGENT_TIMEOUT_SECONDS = 30.0
MAX_POLLS = 15
MAX_ISSUES = 8
TOOLS = ("web_search", "sandbox", "code_mode", "todo", "schedules", "clarify", "subagents")
CATEGORIES = {"negation_mismatch", "date_mismatch", "numeric_currency_mismatch",
              "orthographic_variant", "lexical_wording_change"}
DECISIONS = {"pending", "accepted", "rejected", "script", "transcript"}
SEVERITIES = {"critical", "warning", "low"}
LANGUAGES = {"hi-IN", "en-IN", "unknown"}
UNTESTED = ["Human ear check for pronunciation and tone", "Final creator sign-off before subtitle export"]
ID_RE = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")


class ManagedAgentValidationError(ValueError):
    """Consent, local configuration or input is invalid."""


class ManagedAgentUpstreamError(RuntimeError):
    """Provider failure; never include remote body, URL or credentials."""


class ChecklistItem(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra="forbid", strict=True)
    label: str = pydantic.Field(min_length=1, max_length=200)
    evidence: str = pydantic.Field(min_length=1, max_length=250)
    action: str = pydantic.Field(min_length=1, max_length=200)


class ReleaseChecklistSchema(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra="forbid", strict=True)
    critical_issues: List[ChecklistItem] = pydantic.Field(max_length=10)
    harmless_variants: List[ChecklistItem] = pydantic.Field(max_length=10)
    untested_checks: List[ChecklistItem] = pydantic.Field(max_length=10)
    recommended_next_step: str = pydantic.Field(min_length=1, max_length=300)
    confidence_note: str = pydantic.Field(min_length=1, max_length=300)


@dataclass(frozen=True)
class ManagedReleaseChecklistResult:
    critical_issues: List[Dict[str, str]]
    harmless_variants: List[Dict[str, str]]
    untested_checks: List[Dict[str, str]]
    recommended_next_step: str
    confidence_note: str
    can_auto_edit: bool = False
    can_auto_publish: bool = False
    max_turns: int = MANAGED_AGENT_MAX_TURNS

    def to_dict(self) -> Dict[str, Any]:
        return dict(self.__dict__)


def is_managed_agent_enabled(environ: Optional[Mapping[str, str]] = None) -> bool:
    env = os.environ if environ is None else environ
    return env.get("BOLOBETTER_MANAGED_AGENT_ENABLED", "").strip().lower() == "true"


def _number(value: Any, low: float, high: float, digits: int) -> Optional[float]:
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        return None
    return round(value, digits)


def build_public_safe_review_summary(
    *, analysis: TranscriptionAnalysis, decisions: Mapping[int, str],
    meaning_assessment: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Only machine-defined categories, counts and timing, not user text."""
    assessment = meaning_assessment or assess_alignment_meaning(analysis.alignment)
    items = {m.get("issue_index"): m for m in assessment.get("items", []) if isinstance(m, dict)}
    issues = list(analysis.alignment.potential_issues)
    decision = lambda i: decisions.get(i) if decisions.get(i) in DECISIONS else "pending"
    critical, other = [], []
    for idx, issue in enumerate(issues):
        m = items.get(idx, {})
        category = m.get("category")
        severity = m.get("final_severity", m.get("severity"))
        if category not in CATEGORIES:
            category = "lexical_wording_change"
        expected = "critical" if category in {"negation_mismatch", "date_mismatch", "numeric_currency_mismatch"} else (
            "low" if category == "orthographic_variant" else "warning")
        severity = expected if severity != expected else severity
        entry = {"issue_index": idx, "decision": decision(idx), "category": category, "severity": severity}
        (critical if severity == "critical" else other).append(entry)
    # Prioritize critical candidates. Explicitly report omitted findings.
    critical = critical[:MAX_ISSUES]
    other = other[:MAX_ISSUES-len(critical)]
    summary = {
        "duration_seconds": _number(analysis.duration_seconds, 0, 86400, 2),
        "language_code": analysis.language_code if analysis.language_code in LANGUAGES else "unknown",
        "wer": _number(analysis.alignment.wer, 0, 100, 4),
        "total_flagged": len(issues),
        "pending_decisions": sum(decision(i) == "pending" for i in range(len(issues))),
        "critical_candidates": critical,
        "harmless_or_wording_candidates": other,
        "omitted_findings": len(issues) - len(critical) - len(other),
        "untested_by_asr": list(UNTESTED),
    }
    _validate_summary(summary)
    return summary


def _validate_summary(summary: Dict[str, Any]) -> str:
    """Fail closed for direct callers too; never forward arbitrary extra fields."""
    def require(condition: bool) -> None:
        if not condition:
            raise ManagedAgentValidationError("Invalid metadata-only review summary.")
    require(isinstance(summary, dict) and set(summary) == {
        "duration_seconds", "language_code", "wer", "total_flagged", "pending_decisions",
        "critical_candidates", "harmless_or_wording_candidates", "omitted_findings", "untested_by_asr"})
    for field, high in (("duration_seconds", 86400), ("wer", 100)):
        value = summary[field]
        require(value is None or _number(value, 0, high, 4) is not None)
    require(isinstance(summary["language_code"], str) and summary["language_code"] in LANGUAGES and summary["untested_by_asr"] == UNTESTED)
    for field in ("total_flagged", "pending_decisions", "omitted_findings"):
        require(type(summary[field]) is int and 0 <= summary[field] <= 100000)
    total = summary["total_flagged"]
    require(summary["pending_decisions"] <= total)
    indices = set()
    for group, allowed in (("critical_candidates", {"critical"}),
                           ("harmless_or_wording_candidates", {"low", "warning"})):
        require(isinstance(summary[group], list) and len(summary[group]) <= MAX_ISSUES)
        for item in summary[group]:
            require(isinstance(item, dict) and set(item) == {"issue_index", "category", "severity", "decision"})
            idx = item["issue_index"]
            require(type(idx) is int and 0 <= idx < total and idx not in indices)
            require(all(isinstance(item[k], str) for k in ("category", "decision", "severity")) and item["category"] in CATEGORIES and item["decision"] in DECISIONS and item["severity"] in allowed)
            severity = {"orthographic_variant": "low", "lexical_wording_change": "warning"}.get(item["category"], "critical")
            require(item["severity"] == severity)
            indices.add(idx)
    require(len(indices) <= MAX_ISSUES and len(indices) + summary["omitted_findings"] == total)
    encoded = json.dumps(summary, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    require(len(encoded) <= MANAGED_AGENT_MAX_INPUT_CHARS)
    return encoded


def _inline_local_schema(schema: Dict[str, Any]) -> Dict[str, Any]:
    """Sarvam REST rejects $ref/$defs; inline the local, acyclic Pydantic definitions."""
    definitions = schema.get("$defs", {})
    if not isinstance(definitions, dict):
        raise ManagedAgentValidationError("Invalid structured checklist schema definitions.")

    def resolve(node: Any, active: tuple = ()) -> Any:
        if isinstance(node, list):
            return [resolve(item, active) for item in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            ref = node["$ref"]
            if (not isinstance(ref, str) or not ref.startswith("#/$defs/")
                    or len(node) != 1):
                raise ManagedAgentValidationError("Unsupported structured checklist schema reference.")
            name = ref[len("#/$defs/"):]
            if name not in definitions or name in active or not isinstance(definitions[name], dict):
                raise ManagedAgentValidationError("Unresolved or recursive structured checklist schema reference.")
            return resolve(definitions[name], active + (name,))
        return {key: resolve(value, active) for key, value in node.items() if key != "$defs"}

    result = resolve(schema)
    if result.get("type") != "object":
        raise ManagedAgentValidationError("Checklist schema must have an object root.")
    encoded = json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(encoded) > 16 * 1024:
        raise ManagedAgentValidationError("Checklist schema exceeds the Managed Agents REST schema limit.")
    return result


def managed_agent_output_schema() -> Dict[str, Any]:
    # See https://docs.sarvam.ai/managed-agents/features/structured-outputs#schema-rules
    return _inline_local_schema(ReleaseChecklistSchema.model_json_schema())


def managed_agent_definition() -> Dict[str, Any]:
    """Reviewable REST create body; calling this function performs no network action."""
    return {
        "name": "bolobetter-release-assistant",
        "instructions": (
            "Return a short release checklist using only metadata provided. Never edit or publish. "
            "Use evidence issue-N exactly for listed issue_index N; critical_issues only critical, "
            "harmless_variants only low. In untested_checks use human-ear-check and creator-signoff, "
            "and issue-N for warning findings; never call a wording warning harmless. "
            "For omitted findings use omitted-findings. Do not infer pronunciation, private text, "
            "or publish readiness. Ask for human review, not credentials or additional data. "
            "Advice only. Include two required untested checks and all critical findings."
        ),
        "settings": {
            "version": 1, "model": "sarvam-105b", "reasoning": "none",
            "tool_choice": "none", "fallback": [],
            "max_output_tokens": 1200,
            "limits": {"max_turns": 1, "max_tool_calls_per_turn": 1, "max_tokens_per_turn": 4000},
            "builtin_tools": {tool: False for tool in TOOLS},
            "output_schema": managed_agent_output_schema(),
        },
    }


class ManagedAgentCoordinator:
    """Single-process owner quota; never retry an ambiguous provider submission."""
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._spent = False

    @property
    def spent(self) -> bool:
        with self._lock:
            return self._spent

    def reserve(self) -> None:
        with self._lock:
            if self._spent:
                raise ManagedAgentValidationError("The single Managed Agents turn is already reserved.")
            self._spent = True


_COORDINATOR = ManagedAgentCoordinator()


def managed_agent_status(environ: Optional[Mapping[str, str]] = None) -> Dict[str, bool]:
    """No-network, no-secret local readiness; agent version is verified only at run."""
    env = os.environ if environ is None else environ
    return {
        "enabled": is_managed_agent_enabled(env),
        "configured": bool(ID_RE.fullmatch(env.get("SARVAM_MANAGED_AGENT_ID", ""))
                           and re.fullmatch(r"[1-9][0-9]{0,8}", env.get("SARVAM_MANAGED_AGENT_VERSION", ""))),
        "turn_reserved": _COORDINATOR.spent,
    }


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _default_http_json(method: str, url: str, headers: Dict[str, str], body: Optional[Dict[str, Any]], timeout: float) -> Dict[str, Any]:
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Accept": "application/json", **headers}, method=method)
    try:
        with urllib.request.build_opener(_NoRedirect()).open(req, timeout=timeout) as response:
            raw = response.read(256001)
            if len(raw) > 256000:
                raise ValueError("response too large")
            output = json.loads(raw)
            if not isinstance(output, dict):
                raise ValueError("expected object")
            return output
    except urllib.error.HTTPError as exc:
        raise ManagedAgentUpstreamError(f"Managed Agents HTTP {exc.code}.") from None
    except Exception:
        raise ManagedAgentUpstreamError("Managed Agents request failed.") from None


def _verify_owner_and_pin(agent: Dict[str, Any], pinned: int) -> None:
    """Refuse unintended scope or an inactive pin before requesting files."""
    if (agent.get("isOwnedByMe") is not True or agent.get("scope") != "user"
            or "globalAudience" not in agent or agent["globalAudience"] is not None):
        raise ManagedAgentValidationError("Managed Agents owner-only scope is unverified.")
    channels = agent.get("channels")
    if (not isinstance(channels, list) or len(channels) != 1
            or not isinstance(channels[0], dict) or channels[0].get("type") != "web"
            or set(channels[0]) != {"id", "name", "type"}):
        raise ManagedAgentValidationError("Managed Agents channel configuration is unverified.")
    if any(agent.get(k) not in (None, False, [], {}) for k in (
            "isPublished", "isPublic", "published", "public", "sharedWith", "publishedChannels",
            "slackChannelName", "slackUrl", "slackWorkspaceName", "triggerTokens", "webhookWarnings")):
        raise ManagedAgentValidationError("Managed Agents external sharing or automation is configured.")
    if agent.get("versionState") != "live" or type(agent.get("liveVersion")) is not int or agent["liveVersion"] != pinned:
        raise ManagedAgentValidationError("Dedicated agent version is not live.")


def saved_attachment_counts(version: Dict[str, Any]) -> Dict[str, int]:
    """Local evidence only. Never infer a saved snapshot from a catalog or draft diff."""
    counts = {}
    for field in ("appIds", "collectionIds", "pluginIds", "skillFiles", "skillIds", "subagents", "userGroups"):
        if not isinstance(version.get(field), list):
            raise ManagedAgentValidationError("Saved attachment state is unverified.")
        counts[field] = len(version[field])
    return counts


def _verify_agent(agent: Dict[str, Any], version: Dict[str, Any], pinned: int) -> None:
    """Check both owner scope and the immutable two-file snapshot, never a draft."""
    _verify_owner_and_pin(agent, pinned)
    if type(version.get("version")) is not int or version["version"] != pinned:
        raise ManagedAgentValidationError("Managed Agents saved version does not match pinned version.")
    if any(saved_attachment_counts(version).values()) or any(
            key in version and version[key] != [] for key in
            ("credentialIds", "customApiIds", "triggerIds", "triggers", "webhooks", "tools")):
        raise ManagedAgentValidationError("Pinned agent has attachments or attachment state is unverified.")
    files = version.get("files")
    if not isinstance(files, list) or len(files) != 2:
        raise ManagedAgentValidationError("Pinned agent file snapshot is unverified.")
    by_path: Dict[str, str] = {}
    for item in files:
        if (not isinstance(item, dict) or set(item) != {"path", "data"}
                or item.get("path") not in ("AGENT.md", "agent.json")
                or not isinstance(item.get("data"), str)
                or item["path"] in by_path or len(item["data"].encode("utf-8")) > 64 * 1024):
            raise ManagedAgentValidationError("Pinned agent file snapshot is unverified.")
        by_path[item["path"]] = item["data"]
    definition = managed_agent_definition()
    if by_path["AGENT.md"].strip() != definition["instructions"].strip():
        raise ManagedAgentValidationError("Pinned agent instructions do not match the dedicated checklist.")
    try:
        settings = json.loads(by_path["agent.json"])
    except (ValueError, TypeError):
        raise ManagedAgentValidationError("Pinned agent JSON settings are invalid.") from None
    required = definition["settings"]
    # Python considers False == 0 and True == 1. Require the JSON types too.
    keys = ("version", "model", "reasoning", "tool_choice", "builtin_tools", "limits", "output_schema")
    if not isinstance(settings, dict) or any(
            json.dumps(settings.get(k), sort_keys=True) != json.dumps(required[k], sort_keys=True)
            for k in keys):
        raise ManagedAgentValidationError("Pinned agent lacks verified checklist safety settings.")
    if (settings.get("fallback", []) != [] or not (type(settings.get("max_output_tokens")) is int
            and 0 < settings["max_output_tokens"] <= 1200)):
        raise ManagedAgentValidationError("Pinned agent has an unsafe output or fallback configuration.")
    if set(settings) - (set(required) | {"temperature", "top_p"}) or any(
            settings.get(key) for key in ("triggers", "webhooks", "function_tools", "functions", "tools")):
        raise ManagedAgentValidationError("Pinned agent settings include unverified configuration.")


def _safe_output(raw: dict, summary: dict, api_key: str) -> ManagedReleaseChecklistResult:
    # No arbitrary text fallback: the configured output schema must really be used.
    if raw.get("outputSkipped") or raw.get("outputErrors") or raw.get("output_skipped") or raw.get("output_errors"):
        raise ManagedAgentUpstreamError("Managed Agents did not return a complete structured checklist.")
    parsed = raw.get("structuredOutput", raw.get("structured_output"))
    try:
        validated = ReleaseChecklistSchema.model_validate(parsed)
    except pydantic.ValidationError:
        raise ManagedAgentUpstreamError("Managed Agents checklist failed schema validation.") from None
    critical = {"issue-" + str(i["issue_index"]) for i in summary["critical_candidates"]}
    harmless = {"issue-" + str(i["issue_index"]) for i in summary["harmless_or_wording_candidates"] if i["severity"] == "low"}
    untested = {"human-ear-check", "creator-signoff"}
    allowed_untested = untested | {"issue-" + str(i["issue_index"]) for i in summary["harmless_or_wording_candidates"] if i["severity"] == "warning"}
    if summary["omitted_findings"]:
        allowed_untested.add("omitted-findings")
    for entries, allowed, mandatory in (
        (validated.critical_issues, critical, critical),
        (validated.harmless_variants, harmless, set()),
        (validated.untested_checks, allowed_untested, untested | ({"omitted-findings"} if summary["omitted_findings"] else set())),
    ):
        evidence = [x.evidence for x in entries]
        if not set(evidence) <= allowed or not mandatory <= set(evidence) or len(evidence) != len(set(evidence)):
            raise ManagedAgentUpstreamError("Managed Agents checklist has unsupported evidence references.")
    serialized = validated.model_dump_json()
    if (api_key and api_key in serialized) or redact_sensitive_text(serialized) != serialized or re.search(r"https?://|<[/!?a-z]", serialized, re.I):
        raise ManagedAgentUpstreamError("Managed Agents checklist contains disallowed content.")
    return ManagedReleaseChecklistResult(**validated.model_dump())


def run_managed_release_assistant(
    *, summary: Dict[str, Any], consent_confirmed: bool,
    environ: Optional[Mapping[str, str]] = None,
    http_json_fn: Optional[Callable] = None,
    coordinator: Optional[ManagedAgentCoordinator] = None,
    sleep_fn: Callable = time.sleep,
) -> ManagedReleaseChecklistResult:
    """One bounded, nonstreaming REST turn; no provisioning, tools or automatic publishing."""
    env = os.environ if environ is None else environ
    if not is_managed_agent_enabled(env):
        raise ManagedAgentValidationError("Creator Release Assistant is disabled by default.")
    if consent_confirmed is not True:
        raise ManagedAgentValidationError("Explicit consent is required before sending review metadata to Managed Agents.")
    body_text = _validate_summary(summary)
    agent_id = env.get("SARVAM_MANAGED_AGENT_ID", "")
    version = env.get("SARVAM_MANAGED_AGENT_VERSION", "")
    if not ID_RE.fullmatch(agent_id) or not re.fullmatch(r"[1-9][0-9]{0,8}", version):
        raise ManagedAgentValidationError("A dedicated, pinned Managed Agents ID and version are required.")
    try:
        api_key = get_sarvam_api_key()
    except (ValueError, RuntimeError):
        raise ManagedAgentValidationError("Local Managed Agents credentials are not configured.") from None
    http = http_json_fn or _default_http_json
    headers = {"Authorization": f"Bearer {api_key}", "X-Panja-Origin": MANAGED_AGENTS_ORIGIN_HEADER}
    deadline = time.monotonic() + MANAGED_AGENT_TIMEOUT_SECONDS
    def call(method: str, path: str, body: Optional[dict] = None) -> dict:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ManagedAgentUpstreamError("Managed Agents deadline exceeded; no retry was sent.")
        request_headers = dict(headers)
        if method != "GET":
            request_headers["Idempotency-Key"] = str(uuid.uuid4())
        try:
            response = http(method, MANAGED_AGENTS_BASE_URL + path, request_headers, body, min(10.0, remaining))
            if not isinstance(response, dict) or time.monotonic() >= deadline:
                raise ValueError()
            return response
        except ManagedAgentUpstreamError:
            raise ManagedAgentUpstreamError("Managed Agents request failed; no retry was sent.") from None
        except Exception:
            raise ManagedAgentUpstreamError("Managed Agents request failed; no retry was sent.") from None
    pinned = int(version)
    agent = call("GET", f"/v2/agents/{agent_id}")
    _verify_owner_and_pin(agent, pinned)
    _verify_agent(agent, call("GET", f"/v2/agents/{agent_id}/versions/{pinned}"), pinned)
    (coordinator or _COORDINATOR).reserve()
    conv_id = call("POST", "/v1/conversations", {"agentId": agent_id, "agentVersion": pinned}).get("id")
    if not isinstance(conv_id, str) or not ID_RE.fullmatch(conv_id):
        raise ManagedAgentUpstreamError("Managed Agents returned an invalid session identifier.")
    turn_id = call("POST", "/v1/responses", {
        "id": conv_id, "stream": False,
        "message": {"id": str(uuid.uuid4()), "role": "user",
                    "parts": [{"type": "text", "text": "PUBLIC_SAFE_REVIEW_SUMMARY:\n" + body_text}]},
    }).get("responseId")
    if not isinstance(turn_id, str) or not ID_RE.fullmatch(turn_id):
        raise ManagedAgentUpstreamError("Managed Agents returned an invalid response identifier.")
    path = f"/v1/conversations/{conv_id}/responses/{turn_id}"
    for _ in range(MAX_POLLS):
        status = call("GET", path + "/status").get("status")
        if status == "completed":
            return _safe_output(call("GET", path), summary, api_key)
        if status != "in_progress":
            raise ManagedAgentUpstreamError("Managed Agents turn did not complete; no follow-up was sent.")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        sleep_fn(min(1.0, remaining))
    raise ManagedAgentUpstreamError("Managed Agents polling limit reached; no retry was sent.")
