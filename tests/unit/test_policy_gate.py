"""AT-0202-10..15: the gate that decides whether an operation may go ahead (acceptance.md)."""

from datetime import timedelta

import pytest

from scriptfy import declarations, policy
from tests.provenance_helpers import fake_report, manifest
from tests.rights_helpers import (
    APACHE_TEXT,
    MIT_TEXT,
    NOW,
    PROPRIETARY_TEXT,
    approval,
    approvals_of,
    build,
    license_files,
    record_of,
    self_authored,
    skill,
    third_party_skill,
)

HASH_A = "sha256:" + "a" * 64
HASH_B = "sha256:" + "b" * 64


def gate(rec, operation, *records, now=NOW, status="ok", **kwargs):
    store = declarations.Store(status, None if status == "ok" else "x", list(records))
    return policy.authorize(rec, operation, store, now, **kwargs)


@pytest.fixture
def mine():
    return self_authored()


@pytest.fixture
def vendor():
    return record_of(third_party_skill(LICENSE=MIT_TEXT))


def test_decision_shape(mine):
    decision = gate(mine, "analyze")
    assert decision == {
        "skill_id": mine["skill_id"],
        "operation": "analyze",
        "allowed": True,
        "reason": None,
        "needs_warning": False,
        "needs_approval": False,
        "approval_id": None,
    }


# --- what needs a warning and an approval


def test_the_users_own_skill_may_be_analysed_without_asking(mine):
    decision = gate(mine, "analyze")
    assert decision["allowed"] and not decision["needs_approval"]


@pytest.mark.parametrize("operation", ["plan", "convert"])
def test_planning_and_converting_always_need_an_approval(mine, operation):
    decision = gate(mine, operation)
    assert not decision["allowed"]
    assert decision["reason"] == ("no_approval")
    assert decision["needs_approval"] and not decision["needs_warning"]


@pytest.mark.parametrize("operation", ["analyze", "plan"])
def test_anything_not_confirmed_as_the_users_own_needs_a_warning_and_an_approval(vendor, operation):
    decision = gate(vendor, operation)
    assert decision["reason"] == "no_approval"
    assert decision["needs_warning"] and decision["needs_approval"]


def test_a_valid_approval_lets_the_operation_through(vendor):
    grant = approval(vendor, "analyze")
    decision = gate(vendor, "analyze", grant)
    assert decision["allowed"] and decision["reason"] is None
    assert decision["approval_id"] == grant["record_id"]
    assert decision["needs_approval"] and decision["needs_warning"]


def test_the_approval_binds_all_of_its_fields(vendor):
    grant = approval(vendor, "analyze")
    assert {
        "skill_id", "source_hash", "plan_hash", "candidate_hash", "basis_hash", "operation",
        "scope", "expires_at", "actor", "decision",
    } <= set(grant)  # fmt: skip
    assert grant["scope"] == "once" and grant["decision"] == "approved"


# --- the refusals, one by one (AT-0202-14)


def test_an_unknown_operation_is_refused(mine):
    assert gate(mine, "schedule")["reason"] == "unknown_operation"


def test_generated_skills_and_scriptfy_itself_are_excluded():
    generated = record_of(
        skill("x-scriptfy", generated={"by": "scriptfy", "manifest_status": "ok"})
    )
    itself = self_authored("scriptfy")
    for rec in (generated, itself):
        assert gate(rec, "analyze", approval(rec, "analyze"))["reason"] == "excluded"


def test_enterprise_policy_is_not_overridden_by_an_approval():
    rec = record_of(skill(scope="enterprise"))
    decision = gate(rec, "analyze", approval(rec, "analyze"))
    assert decision["reason"] == "enterprise_policy" and not decision["allowed"]


def test_a_stopped_declaration_is_refused():
    official = skill("docs", "synced", evidence=[manifest("anthropic")])
    rec = record_of(official, "self_authored")
    assert gate(rec, "analyze", approval(rec, "analyze"))["reason"] == "declaration_conflict"


def test_an_untrusted_declaration_store_is_refused():
    result = policy.build(
        fake_report([skill()]),
        declarations.Store("invalid", "chain_broken"),
        declarations.Store("absent", None),
        NOW,
    )
    assert gate(result["skills"][0], "analyze")["reason"] == "provenance_untrusted"


def test_a_skill_that_could_not_be_read_completely_is_refused():
    rec = record_of(skill(status="incomplete", content_hash=None), "self_authored")
    assert gate(rec, "analyze")["reason"] == "no_content_hash"


def test_a_known_prohibition_is_refused_even_with_an_approval():
    official = skill(
        "docs",
        "synced",
        evidence=[manifest("anthropic")],
        license_terms=license_files(LICENSE_TXT=PROPRIETARY_TEXT),
    )
    rec = record_of(official)
    decision = gate(rec, "plan", approval(rec, "plan"))
    assert decision["reason"] == "rights_denied" and not decision["allowed"]


def test_an_unknown_right_is_refused_even_with_an_approval():
    rec = record_of(skill("downloaded-tool", "project"))
    for operation in ("analyze", "plan"):
        decision = gate(rec, operation, approval(rec, operation))
        assert decision["reason"] == "rights_unknown", operation


def test_only_the_rights_an_operation_needs_can_stop_it():
    text = MIT_TEXT + "\nNon-commercial use only.\n"
    rec = record_of(third_party_skill(LICENSE=text))
    assert rec["rights"]["items"]["commercial_use"] == "denied"
    # The text is no longer a clean grant, so analysis and modification are unknown...
    assert gate(rec, "analyze")["reason"] == "rights_unknown"
    clean = record_of(third_party_skill(LICENSE=MIT_TEXT, NOTICE="Not for commercial use.\n"))
    assert clean["rights"]["items"]["commercial_use"] == "denied"
    assert (
        gate(clean, "analyze")["reason"] == "no_approval"
    )  # ...but a clean one only bans commerce
    assert gate(clean, "plan")["reason"] == "no_approval"


def test_a_prohibition_that_is_not_needed_does_not_stop_analysis():
    rec = record_of(third_party_skill(LICENSE=MIT_TEXT, NOTICE="No redistribution.\n"))
    assert gate(rec, "analyze", approval(rec, "analyze"))["allowed"]
    assert gate(rec, "plan", approval(rec, "plan"))["allowed"]


def test_denied_analysis_stops_analysis_and_plan():
    rec = record_of(third_party_skill(LICENSE=MIT_TEXT, NOTICE="You may not analyze this.\n"))
    for operation in ("analyze", "plan"):
        assert gate(rec, operation, approval(rec, operation))["reason"] == "rights_denied"


def test_an_unreadable_or_tampered_approval_store_is_refused(vendor):
    for status in ("invalid", "insecure", "rejected", "unreadable"):
        decision = gate(vendor, "analyze", approval(vendor, "analyze"), status=status)
        assert decision["reason"] == "approvals_untrusted", status
    # nothing needs the store when no approval is needed
    mine = self_authored()
    assert gate(mine, "analyze", status="invalid")["allowed"]


def test_a_missing_store_means_no_approval(vendor):
    decision = policy.authorize(vendor, "analyze", declarations.Store("absent", None), NOW)
    assert decision["reason"] == "no_approval"


# --- an approval is for one operation, one skill, one content (AT-0202-10, 11)


def test_an_approval_for_one_operation_is_not_good_for_another(vendor):
    grant = approval(vendor, "analyze")
    assert gate(vendor, "plan", grant)["reason"] == "approval_for_other_operation"
    assert gate(vendor, "convert", grant)["reason"] in ("external_conversion_closed",)


def test_an_approval_for_another_skill_is_not_good_here(vendor, mine):
    others = approval(mine, "plan")
    assert gate(vendor, "analyze", others)["reason"] == "no_approval"
    assert gate(mine, "plan", approval(vendor, "plan"))["reason"] == "no_approval"


def test_a_changed_skill_invalidates_the_approval(vendor):
    grant = approval(vendor, "analyze", source_hash=HASH_A)
    assert gate(vendor, "analyze", grant)["reason"] == "source_changed"


def test_a_changed_judgement_invalidates_the_approval(vendor):
    grant = approval(vendor, "analyze", basis_hash=HASH_A)
    assert gate(vendor, "analyze", grant)["reason"] == "policy_changed"


def test_plan_and_candidate_hashes_must_match(vendor):
    grant = approval(vendor, "plan", plan_hash=HASH_A, candidate_hash=HASH_B)
    assert gate(vendor, "plan", grant, plan_hash=HASH_A, candidate_hash=HASH_B)["allowed"]
    assert gate(vendor, "plan", grant, plan_hash=HASH_B, candidate_hash=HASH_B)["reason"] == (
        "plan_changed"
    )
    assert gate(vendor, "plan", grant, plan_hash=HASH_A, candidate_hash=HASH_A)["reason"] == (
        "candidate_changed"
    )
    assert gate(vendor, "plan", grant)["reason"] == "plan_changed"  # a bound plan must be named
    plain = approval(vendor, "plan")
    assert gate(vendor, "plan", plain, plan_hash=HASH_A)["reason"] == "plan_changed"


def test_problems_are_reported_in_a_fixed_order(vendor):
    grant = approval(
        vendor, "plan", source_hash=HASH_A, plan_hash=HASH_A, basis_hash=HASH_A,
        ttl=timedelta(seconds=1),
    )  # fmt: skip
    later = NOW + timedelta(days=1)
    assert gate(vendor, "plan", grant, now=later, plan_hash=HASH_B)["reason"] == "source_changed"


# --- time (AT-0202-12)


def test_an_approval_lasts_until_its_expiry_time(vendor):
    grant = approval(vendor, "analyze", ttl=timedelta(hours=1))
    last = NOW + timedelta(hours=1) - timedelta(seconds=1)
    assert gate(vendor, "analyze", grant, now=last)["allowed"]
    assert gate(vendor, "analyze", grant, now=NOW + timedelta(hours=1))["reason"] == (
        "approval_expired"
    )
    assert gate(vendor, "analyze", grant, now=NOW + timedelta(days=2))["reason"] == (
        "approval_expired"
    )


def test_a_once_only_approval_is_used_up(vendor):
    grant = approval(vendor, "analyze", record_id="1" * 32)
    used = approval(vendor, "analyze", kind="consumption", decision="consumed", ref="1" * 32)
    used["record_id"] = "2" * 32
    assert gate(vendor, "analyze", grant)["allowed"]
    assert gate(vendor, "analyze", grant, used)["reason"] == "approval_used"


def test_a_new_approval_after_the_old_one_was_used_works_again(vendor):
    first = approval(vendor, "analyze", record_id="1" * 32)
    used = approval(
        vendor, "analyze", kind="consumption", decision="consumed", ref="1" * 32, record_id="2" * 32
    )
    second = approval(vendor, "analyze", record_id="3" * 32)
    decision = gate(vendor, "analyze", first, used, second)
    assert decision["allowed"] and decision["approval_id"] == "3" * 32


def test_the_newest_approval_is_the_one_that_counts(vendor):
    long_ago = approval(vendor, "analyze", record_id="1" * 32, ttl=timedelta(hours=24))
    newer = approval(
        vendor, "analyze", record_id="2" * 32, created=NOW - timedelta(hours=2),
        ttl=timedelta(hours=1),
    )  # fmt: skip
    assert gate(vendor, "analyze", long_ago, newer)["reason"] == "approval_expired"


# --- the user's own "exclude"


def exclusion(rec, **fields):
    return approval(
        rec, "all", decision="excluded", scope="until_changed", expires_at=None, **fields
    )


def test_a_user_exclusion_stops_the_skill_until_they_approve_again(vendor):
    leave_out = exclusion(vendor, record_id="1" * 32)
    assert gate(vendor, "analyze", leave_out)["reason"] == "excluded_by_user"
    again = approval(vendor, "analyze", record_id="2" * 32)
    assert gate(vendor, "analyze", leave_out, again)["allowed"]
    later = exclusion(vendor, record_id="3" * 32)
    assert gate(vendor, "analyze", leave_out, again, later)["reason"] == "excluded_by_user"


def test_an_exclusion_of_other_content_does_not_apply(vendor):
    leave_out = exclusion(vendor, source_hash=HASH_A)
    assert gate(vendor, "analyze", leave_out)["reason"] == "no_approval"


# --- the closed door for outside skills (AT-0202-15)


def test_converting_an_outside_skill_is_closed_whatever_was_approved(vendor):
    assert policy.EXTERNAL_CONVERSION_OPEN is False
    grant = approval(vendor, "convert")
    assert gate(vendor, "convert", grant)["reason"] == "external_conversion_closed"
    assert gate(vendor, "convert")["reason"] == "external_conversion_closed"


def test_the_flag_only_changes_what_comes_after_it(vendor, monkeypatch):
    monkeypatch.setattr(policy, "EXTERNAL_CONVERSION_OPEN", True)
    assert gate(vendor, "convert")["reason"] == "no_approval"
    assert gate(vendor, "convert", approval(vendor, "convert"))["allowed"]


def test_converting_the_users_own_skill_is_not_closed_but_needs_an_approval(mine):
    assert gate(mine, "convert")["reason"] == "no_approval"


def test_the_flag_applies_to_official_skills_too():
    official = skill(
        "docs", "synced", evidence=[manifest("anthropic")],
        license_terms=license_files(LICENSE_TXT=APACHE_TEXT),
    )  # fmt: skip
    rec = record_of(official)
    assert gate(rec, "convert")["reason"] == "external_conversion_closed"


# --- the preview the rights report shows


def test_gate_preview_in_the_record():
    mine_rec = self_authored()
    assert mine_rec["gate"]["analyze"] == {"result": "allowed", "reason": None}
    assert mine_rec["gate"]["plan"] == {"result": "approval_required", "reason": "no_approval"}
    third = third_party_skill(LICENSE=MIT_TEXT)
    rec = record_of(third)
    assert rec["gate"]["analyze"] == {"result": "approval_required", "reason": "no_approval"}
    grant = approval(rec, "analyze")
    approved = build([third], approvals=approvals_of(grant))["skills"][0]
    assert approved["gate"]["analyze"] == {"result": "approved", "reason": None}
    assert approved["gate"]["plan"] == {
        "result": "refused", "reason": "approval_for_other_operation",
    }  # fmt: skip
    unknown = record_of(skill("downloaded-tool", "project"))
    assert unknown["gate"]["analyze"] == {"result": "refused", "reason": "rights_unknown"}


# --- STEP 04-03: ``deploy``


def test_deploy_needs_an_approval_even_for_the_users_own_skill(mine):
    decision = gate(mine, "deploy")
    assert decision["reason"] == "no_approval" and decision["needs_approval"]


def test_deploy_needs_the_right_to_modify(vendor):
    assert policy.REQUIRED_RIGHTS["deploy"] == ("local_modify",)
    assert "deploy" in policy.CONVERSION_OPERATIONS and "deploy" in policy.ALWAYS_APPROVED
    assert gate(vendor, "deploy")["reason"] == "external_conversion_closed"


def deploy_approval(rec, **fields):
    return approval(rec, "deploy", plan_hash=HASH_A, candidate_hash=HASH_B, ref=HASH_A, **fields)


def test_a_deploy_approval_is_used_for_the_exact_binding_only(mine):
    given = deploy_approval(mine)
    ok = gate(mine, "deploy", given, plan_hash=HASH_A, candidate_hash=HASH_B, binding_hash=HASH_A)
    assert ok["allowed"] and ok["approval_id"] == given["record_id"]
    for binding in (HASH_B, None):
        other = gate(
            mine, "deploy", given, plan_hash=HASH_A, candidate_hash=HASH_B, binding_hash=binding
        )
        assert other["reason"] == "binding_changed" and not other["allowed"]


def test_the_order_of_the_reasons_puts_the_plan_and_the_candidate_before_the_binding(mine):
    given = deploy_approval(mine)
    assert gate(mine, "deploy", given, plan_hash=HASH_B, candidate_hash=HASH_B,
                binding_hash=HASH_B)["reason"] == "plan_changed"  # fmt: skip
    assert gate(mine, "deploy", given, plan_hash=HASH_A, candidate_hash=HASH_A,
                binding_hash=HASH_B)["reason"] == "candidate_changed"  # fmt: skip


def test_a_binding_matters_only_to_deploy(mine):
    given = approval(mine, "validate", plan_hash=HASH_A, candidate_hash=HASH_B)
    ok = gate(mine, "validate", given, plan_hash=HASH_A, candidate_hash=HASH_B)
    assert ok["allowed"]


def test_binding_changed_has_a_message_that_says_what_it_is():
    assert "approved" in policy.REFUSALS["binding_changed"]
    assert policy.PRODUCT["deploy"] and policy.DATA_HANDLING["deploy"]


# --- STEP 04-04: ``rollback`` (AT-0404-09)


def test_rollback_needs_an_approval_even_for_the_users_own_skill(mine):
    decision = gate(mine, "rollback")
    assert decision["reason"] == "no_approval" and decision["needs_approval"]
    assert "rollback" in policy.ALWAYS_APPROVED and "rollback" not in policy.CONVERSION_OPERATIONS


def test_rollback_needs_no_license_right_as_it_only_takes_away_what_scriptfy_put(vendor):
    assert policy.REQUIRED_RIGHTS["rollback"] == ()
    # a skill that may not be converted may still have its derivative taken away
    assert gate(vendor, "deploy")["reason"] == "external_conversion_closed"
    assert gate(vendor, "rollback")["reason"] == "no_approval"


def test_a_prohibition_is_still_said_before_a_rollback_approval_is_looked_at():
    rec = record_of(skill(scope="enterprise"))
    given = approval(rec, "rollback", plan_hash=HASH_A, candidate_hash=HASH_B, ref=HASH_A)
    found = gate(rec, "rollback", given, plan_hash=HASH_A, candidate_hash=HASH_B,
                 binding_hash=HASH_A)  # fmt: skip
    assert found["reason"] == "enterprise_policy" and not found["allowed"]


def rollback_approval(rec, **fields):
    return approval(rec, "rollback", plan_hash=HASH_A, candidate_hash=HASH_B, ref=HASH_A, **fields)


def test_a_rollback_approval_is_used_for_the_exact_binding_only(mine):
    given = rollback_approval(mine)
    ok = gate(mine, "rollback", given, plan_hash=HASH_A, candidate_hash=HASH_B, binding_hash=HASH_A)
    assert ok["allowed"] and ok["approval_id"] == given["record_id"]
    for binding in (HASH_B, None):
        other = gate(
            mine, "rollback", given, plan_hash=HASH_A, candidate_hash=HASH_B, binding_hash=binding
        )
        assert other["reason"] == "binding_changed" and not other["allowed"]


def test_a_rollback_approval_does_not_serve_a_deploy_and_a_deploy_one_does_not_serve_it(mine):
    given = rollback_approval(mine)
    other = gate(mine, "deploy", given, plan_hash=HASH_A, candidate_hash=HASH_B,
                 binding_hash=HASH_A)  # fmt: skip
    assert other["reason"] == "approval_for_other_operation"
    deploy = approval(mine, "deploy", plan_hash=HASH_A, candidate_hash=HASH_B, ref=HASH_A)
    other = gate(mine, "rollback", deploy, plan_hash=HASH_A, candidate_hash=HASH_B,
                 binding_hash=HASH_A)  # fmt: skip
    assert other["reason"] == "approval_for_other_operation"


def test_a_rollback_approval_stops_serving_when_the_origin_or_rights_judgement_changed(mine):
    given = rollback_approval(mine, basis_hash=HASH_B)
    found = gate(mine, "rollback", given, plan_hash=HASH_A, candidate_hash=HASH_B,
                 binding_hash=HASH_A)  # fmt: skip
    assert found["reason"] == "policy_changed"


def test_rollback_has_texts_for_what_it_creates_and_what_it_keeps():
    assert "rollback" in policy.PRODUCT and "rollback" in policy.DATA_HANDLING
    assert "original" in policy.PRODUCT["rollback"]
    assert "quarantine" in policy.DATA_HANDLING["rollback"]
