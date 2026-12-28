"""Offline mocked contract and privacy tests for Phase11 Managed Agents."""
import copy
import json
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor

import pytest

from bolobetter import managed_agent as ma


ENV = {"BOLOBETTER_MANAGED_AGENT_ENABLED": "true",
       "SARVAM_MANAGED_AGENT_ID": "agent_123", "SARVAM_MANAGED_AGENT_VERSION": "1"}


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(ma, "get_sarvam_api_key", lambda: "fake-offline-key")
    monkeypatch.setattr(ma, "redact_sensitive_text", lambda x: x)
    monkeypatch.setattr(ma, "_default_http_json", lambda *a: pytest.fail("network prohibited"))


def sample(count=3):
    analysis = SimpleNamespace(
        duration_seconds=25.89, language_code="hi-IN",
        alignment=SimpleNamespace(wer=.04, potential_issues=[
            SimpleNamespace(intended="Private script sk_SECRET", observed="Private transcript",
                            start=0, end=1) for _ in range(count)]))
    meaning = {"items": [{"issue_index": i,
                           "category": ["numeric_currency_mismatch", "orthographic_variant", "lexical_wording_change"][i % 3],
                           "severity": ["critical", "low", "warning"][i % 3]} for i in range(count)]}
    return ma.build_public_safe_review_summary(analysis=analysis, decisions={0: "accepted"}, meaning_assessment=meaning)


def output():
    item = lambda evidence: {"label": "Review", "action": "Listen before publishing", "evidence": evidence}
    return {"critical_issues": [item("issue-0")], "harmless_variants": [item("issue-1")],
            "untested_checks": [item("human-ear-check"), item("creator-signoff"), item("issue-2")],
            "recommended_next_step": "Listen before publishing", "confidence_note": "Not proof of pronunciation"}


class MockHTTP:
    def __init__(self, **kw):
        self.calls = []
        self.result = kw.get("result", {"structuredOutput": output()})
        self.settings = kw.get("settings", ma.managed_agent_definition()["settings"])
        self.statuses = iter(kw.get("statuses", ["in_progress", "completed"]))
        self.fail = kw.get("fail")

    def __call__(self, method, url, headers, body, timeout):
        path = url.removeprefix(ma.MANAGED_AGENTS_BASE_URL) if hasattr(url, "removeprefix") else url[len(ma.MANAGED_AGENTS_BASE_URL):]
        self.calls.append((method, path, headers, body))
        assert headers["Authorization"] == "Bearer fake-offline-key"
        assert headers["X-Panja-Origin"] == "managed_agents"
        assert 0 < timeout <= 10
        if method == "POST":
            assert headers["Idempotency-Key"]
        if self.fail == path:
            raise RuntimeError("private token fake-offline-key")
        if path.endswith("/versions/1"):
            definition = ma.managed_agent_definition()
            return {"version": 1, "files": [
                {"path": "AGENT.md", "data": definition["instructions"]},
                {"path": "agent.json", "data": json.dumps(self.settings)},
            ], **{k: [] for k in ("appIds", "collectionIds", "pluginIds", "skillFiles", "skillIds", "subagents", "userGroups")}}
        if path == "/v2/agents/agent_123":
            return {"versionState": "live", "liveVersion": 1,
                    "scope": "user", "globalAudience": None, "isOwnedByMe": True,
                    "channels": [{"id": "dummy", "name": "web", "type": "web"}]}
        if path == "/v1/conversations":
            assert method == "POST" and body == {"agentId": "agent_123", "agentVersion": 1}
            return {"id": "conv_123"}
        if path == "/v1/responses":
            assert method == "POST" and body["id"] == "conv_123" and body["stream"] is False
            assert body["message"]["id"] and body["message"]["role"] == "user"
            actual = json.loads(body["message"]["parts"][0]["text"].split("\n", 1)[1])
            assert actual == sample()
            assert "Private" not in json.dumps(body)
            return {"responseId": "turn_123"}
        if path.endswith("/status"):
            return {"status": next(self.statuses)}
        if path.endswith("/responses/turn_123"):
            return self.result
        pytest.fail("unexpected API path")


def run(http, **kw):
    args = {"summary": sample(), "consent_confirmed": True, "environ": ENV,
            "http_json_fn": http, "coordinator": ma.ManagedAgentCoordinator(), "sleep_fn": lambda _: None}
    args.update(kw)
    return ma.run_managed_release_assistant(**args)


def test_private_content_is_never_in_summary_and_critical_priority():
    summary = sample(12)
    assert "Private" not in json.dumps(summary)
    assert "sk_SECRET" not in json.dumps(summary)
    assert summary["pending_decisions"] == 11
    assert summary["omitted_findings"] == 4
    assert len(summary["critical_candidates"]) == 4
    assert len(summary["harmless_or_wording_candidates"]) == 4


def test_documented_nonstreaming_pinned_contract():
    http = MockHTTP()
    result = run(http).to_dict()
    assert result["critical_issues"][0]["evidence"] == "issue-0"
    assert not result["can_auto_edit"] and not result["can_auto_publish"]
    assert result["max_turns"] == 1
    assert [p for m, p, _, _ in http.calls if m == "POST"] == ["/v1/conversations", "/v1/responses"]
    assert len(http.calls) == 7


@pytest.mark.parametrize("override", [
    {"environ": {}}, {"consent_confirmed": False}, {"consent_confirmed": "true"},
    {"environ": {**ENV, "SARVAM_MANAGED_AGENT_VERSION": ""}},
    {"environ": {**ENV, "SARVAM_MANAGED_AGENT_ID": "../fake"}},
    {"summary": {**sample(), "script": "private"}},
])
def test_refuse_without_explicit_gate_or_valid_summary(override):
    http = MockHTTP()
    with pytest.raises(ma.ManagedAgentValidationError):
        run(http, **override)
    assert not http.calls


@pytest.mark.parametrize("field, value", [
    ("tool_choice", "auto"), ("builtin_tools", {"web_search": True}),
    ("limits", {"max_turns": 2}), ("output_schema", {}),
    ("max_output_tokens", 1201), ("fallback", ["any"]),
])
def test_fail_closed_on_agent_drift(field, value):
    settings = ma.managed_agent_definition()["settings"]
    settings[field] = value
    http = MockHTTP(settings=settings)
    with pytest.raises(ma.ManagedAgentValidationError):
        run(http)
    assert all(m == "GET" for m, *_ in http.calls)


@pytest.mark.parametrize("statuses", [["failed"], ["requires_action"], ["stopped"], ["in_progress"] * ma.MAX_POLLS])
def test_no_approval_followup_or_retry(statuses):
    http = MockHTTP(statuses=statuses)
    coord = ma.ManagedAgentCoordinator()
    with pytest.raises(ma.ManagedAgentUpstreamError):
        run(http, coordinator=coord)
    with pytest.raises(ma.ManagedAgentValidationError):
        run(http, coordinator=coord)
    assert sum(path == "/v1/responses" for _, path, *_ in http.calls) == 1


def test_ambiguous_error_consumes_reservation_and_redacts():
    coord = ma.ManagedAgentCoordinator()
    http = MockHTTP(fail="/v1/responses")
    with pytest.raises(ma.ManagedAgentUpstreamError) as error:
        run(http, coordinator=coord)
    assert "fake-offline-key" not in str(error.value)
    with pytest.raises(ma.ManagedAgentValidationError):
        run(http, coordinator=coord)
    assert sum(path == "/v1/responses" for _, path, *_ in http.calls) == 1


def test_concurrent_duplicate_reservation():
    coord = ma.ManagedAgentCoordinator()
    def attempt(_):
        try:
            coord.reserve()
            return True
        except ma.ManagedAgentValidationError:
            return False
    with ThreadPoolExecutor(max_workers=8) as executor:
        assert sum(executor.map(attempt, range(8))) == 1


@pytest.mark.parametrize("result", [
    {"output": [{"parts": [{"type": "text", "text": json.dumps(output())}]}]},
    {"structuredOutput": {**output(), "can_auto_publish": True}},
    {"structuredOutput": {**output(), "critical_issues": []}},
    {"structuredOutput": {**output(), "recommended_next_step": "fake-offline-key"}},
    {"structuredOutput": output(), "outputSkipped": "budget"},
    {"structuredOutput": {**output(), "untested_checks": []}},
    {"structuredOutput": {**output(), "harmless_variants": [{"label":"Review","action":"Listen","evidence":"issue-2"}]}},
])
def test_reject_unverified_or_leaking_structured_results(result):
    with pytest.raises(ma.ManagedAgentUpstreamError):
        run(MockHTTP(result=result))


def test_rest_schema_inlines_pydantic_references_without_losing_validation():
    schema = ma.managed_agent_definition()["settings"]["output_schema"]
    encoded = json.dumps(schema, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    assert b'"$ref"' not in encoded and b'"$defs"' not in encoded
    assert len(encoded) <= 16 * 1024
    assert schema["type"] == "object" and schema["additionalProperties"] is False
    assert set(schema["required"]) == {
        "critical_issues", "harmless_variants", "untested_checks",
        "recommended_next_step", "confidence_note",
    }
    for field in ("critical_issues", "harmless_variants", "untested_checks"):
        array = schema["properties"][field]
        assert array["type"] == "array" and array["maxItems"] == 10
        item = array["items"]
        assert item["type"] == "object" and item["additionalProperties"] is False
        assert set(item["required"]) == {"label", "evidence", "action"}
        assert item["properties"]["evidence"]["maxLength"] == 250
    ma.ReleaseChecklistSchema.model_validate(output())


@pytest.mark.parametrize("schema", [
    {"type": "object", "items": {"$ref": "https://example.invalid/schema"}},
    {"type": "object", "items": {"$ref": "#/$defs/missing"}},
    {"type": "object", "$defs": {"loop": {"$ref": "#/$defs/loop"}}, "items": {"$ref": "#/$defs/loop"}},
    {"type": "object", "$defs": {"a": {"type": "object"}}, "items": {"$ref": "#/$defs/a", "minLength": 10}},
    {"type": "object", "description": "x" * 20000},
])
def test_rest_schema_rejects_unsupported_or_recursive_references_and_oversize(schema):
    with pytest.raises(ma.ManagedAgentValidationError):
        ma._inline_local_schema(schema)


def _actual_rest_saved_version():
    definition = ma.managed_agent_definition()
    return {"version": 1, "files": [
        {"path": "AGENT.md", "data": definition["instructions"]},
        {"path": "agent.json", "data": json.dumps(definition["settings"])},
    ], **{k: [] for k in ("appIds", "collectionIds", "pluginIds", "skillFiles", "skillIds", "subagents", "userGroups")}}


def _owner_only_active():
    return {"versionState": "live", "liveVersion": 1,
            "scope": "user", "globalAudience": None, "isOwnedByMe": True,
            "channels": [{"id": "dummy", "name": "web", "type": "web"}]}


def test_observed_rest_private_web_and_file_snapshot_contract():
    ma._verify_agent(_owner_only_active(), _actual_rest_saved_version(), 1)


@pytest.mark.parametrize("field", ["appIds", "collectionIds", "pluginIds", "skillFiles", "skillIds", "subagents", "userGroups"])
def test_refuse_even_one_snapshot_attachment(field):
    version = _actual_rest_saved_version()
    version[field] = ["dummy-untrusted-attachment"]
    with pytest.raises(ma.ManagedAgentValidationError):
        ma._verify_agent(_owner_only_active(), version, 1)
    del version[field]
    with pytest.raises(ma.ManagedAgentValidationError):
        ma._verify_agent(_owner_only_active(), version, 1)


@pytest.mark.parametrize("override", [
    {"scope": "workspace"}, {"globalAudience": "public"}, {"isOwnedByMe": False},
    {"channels": []}, {"channels": [{"id": "x", "name": "mail", "type": "slack"}]},
    {"triggerTokens": ["not-a-real-token"]}, {"slackUrl": "https://example.invalid"},
])
def test_refuse_unverified_owner_scope_or_external_channel(override):
    with pytest.raises(ma.ManagedAgentValidationError):
        ma._verify_agent({**_owner_only_active(), **override}, _actual_rest_saved_version(), 1)


@pytest.mark.parametrize("bad", [
    {"settings": ma.managed_agent_definition()["settings"]},
    {"version": 1, "files": []},
])
def test_refuse_old_guessed_snapshot_shapes(bad):
    with pytest.raises(ma.ManagedAgentValidationError):
        ma._verify_agent(_owner_only_active(), bad, 1)


def test_refuse_changed_snapshot_instructions_and_models():
    snapshot = _actual_rest_saved_version()
    snapshot["files"][0]["data"] = "different instructions"
    with pytest.raises(ma.ManagedAgentValidationError):
        ma._verify_agent(_owner_only_active(), snapshot, 1)
    snapshot = _actual_rest_saved_version()
    settings = json.loads(snapshot["files"][1]["data"])
    settings["model"] = "different-model"
    snapshot["files"][1]["data"] = json.dumps(settings)
    with pytest.raises(ma.ManagedAgentValidationError):
        ma._verify_agent(_owner_only_active(), snapshot, 1)


def test_saved_counts_never_resolve_opaque_refs_or_expose_ids():
    version = _actual_rest_saved_version()
    version["appIds"] = ["opaque-x", "opaque-y", "opaque-z"]
    counts = ma.saved_attachment_counts(version)
    assert counts["appIds"] == 3 and "opaque" not in str(counts)
    with pytest.raises(ma.ManagedAgentValidationError):
        ma.saved_attachment_counts({"hasChanges": True, "appIds": []})
    with pytest.raises(ma.ManagedAgentValidationError):
        ma._verify_agent(_owner_only_active(), version, 1)


@pytest.mark.parametrize("change", [
    {"appIds": ["a", "b", "c"]}, {"skillIds": ["s"]},
    {"customApiIds": ["custom"]}, {"credentialIds": ["extra"]}, {"triggers": [1]},
])
def test_no_turn_or_reservation_for_unresolved_attachments(change):
    class Unsafe(MockHTTP):
        def __call__(self, method, url, *args):
            response = super().__call__(method, url, *args)
            if url.endswith("/versions/1"):
                response.update(change)
            return response

    http = Unsafe()
    coordinator = ma.ManagedAgentCoordinator()
    with pytest.raises(ma.ManagedAgentValidationError):
        run(http, coordinator=coordinator)
    assert [c[0] for c in http.calls] == ["GET", "GET"]
    assert not coordinator.spent


@pytest.mark.parametrize("change", [{"scope": "workspace"}, {"versionState": "not_live"}])
def test_blocked_agent_stops_before_snapshot(change):
    class Unsafe(MockHTTP):
        def __call__(self, method, url, *args):
            return {**super().__call__(method, url, *args), **change}
    http = Unsafe()
    with pytest.raises(ma.ManagedAgentValidationError):
        run(http)
    assert len(http.calls) == 1 and http.calls[0][0] == "GET"


def test_false_and_zero_are_different_safety_settings():
    settings = ma.managed_agent_definition()["settings"]
    settings["builtin_tools"]["web_search"] = 0
    with pytest.raises(ma.ManagedAgentValidationError):
        run(MockHTTP(settings=settings))


def test_last_response_past_deadline_is_not_accepted(monkeypatch):
    clock = SimpleNamespace(now=0)
    monkeypatch.setattr(ma, "time", SimpleNamespace(monotonic=lambda: clock.now))
    class Late(MockHTTP):
        def __call__(self, method, url, *args):
            result = super().__call__(method, url, *args)
            if url.endswith("/responses/turn_123"):
                clock.now = ma.MANAGED_AGENT_TIMEOUT_SECONDS
            return result
    http = Late()
    with pytest.raises(ma.ManagedAgentUpstreamError):
        run(http)
    assert len(http.calls) == 7
