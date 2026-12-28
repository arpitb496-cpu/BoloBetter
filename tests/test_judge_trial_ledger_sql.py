"""Pure static checks of the SQL proposal; not a database execution test."""
from pathlib import Path
import re

SQL_PATH = Path(__file__).resolve().parents[1] / "docs" / "guarded-judge-trial-ledger.sql"


def sql_body() -> str:
    # Comments include manual test scenarios; only inspect proposal statements.
    return re.sub(r"(?m)^\s*--.*$", "", SQL_PATH.read_text(encoding="utf-8")).lower()


def test_proposal_does_not_install_or_seed_a_campaign():
    sql = sql_body()
    assert SQL_PATH.parent.name == "docs"
    assert "proposal only" in SQL_PATH.read_text(encoding="utf-8").lower()
    assert "create schema bb_judge_trial_private;" in sql
    assert "bolo_quota" not in sql
    assert "insert into bb_judge_trial_private.campaign_grants" not in sql
    assert "expires_at <= created_at + interval '24 hours'" in sql


def test_hard_one_per_operation_and_matching_translation_foreign_key():
    sql = sql_body()
    assert "operation text not null check (operation in ('stt', 'translation'))" in sql
    assert "primary key (campaign_id, operation)" in sql
    assert "code_digest text not null unique" in sql
    assert "foreign key (campaign_id, code_digest)" in sql
    assert "foreign key (campaign_id, requires_operation, code_digest, ip_digest, fingerprint_digest)" in sql
    assert "case when operation = 'translation' then 'stt'::text else null::text end" in sql
    assert "on conflict (campaign_id, operation) do nothing" in sql


def test_role_and_privilege_boundaries_are_explicit():
    sql = sql_body()
    assert sql.count("enable row level security") == 2
    assert "revoke all on table bb_judge_trial_private.campaign_grants from public, anon, authenticated, service_role;" in sql
    assert "revoke all on table bb_judge_trial_private.reservations from public, anon, authenticated, service_role;" in sql
    assert not re.search(r"\bgrant\s+(?:all|select|insert|update|delete|truncate)\b", sql)
    for function_name in ("reserve", "status"):
        assert f"revoke all on function public.bb_judge_trial_{function_name}" in sql
        assert f"grant execute on function public.bb_judge_trial_{function_name}" in sql
    assert sql.count("security definer") == 2
    assert sql.count("security invoker") == 3
    assert sql.count("set search_path = ''") == 5
    assert sql.count("current_user is distinct from 'service_role'") == 2
    assert sql.count("pg_catalog.current_setting('role', true) is distinct from 'service_role'") == 2


def test_fail_closed_reservation_timing_identity_and_no_reset():
    sql = sql_body()
    assert "pg_catalog.pg_advisory_xact_lock" in sql
    assert sql.index("pg_catalog.pg_advisory_xact_lock") < sql.index("select * into grant_row")
    assert "if not found then\n    return false;" in sql
    assert "grant_row.code_digest is distinct from p_code_digest" in sql
    assert "now_at < grant_row.created_at or now_at >= grant_row.expires_at" in sql
    assert "operation = 'stt'\n      and code_digest = p_code_digest\n      and ip_digest = p_ip_digest\n      and fingerprint_digest = p_fingerprint_digest" in sql
    assert "return 'unavailable';" in sql
    assert "return 'available';" in sql
    assert "return 'exhausted';" in sql
    assert sql.count("before update or delete or truncate on") == 2
    assert not re.search(r"\b(?:update|delete\s+from|truncate\s+table)\s+bb_judge_trial_private\.", sql)
