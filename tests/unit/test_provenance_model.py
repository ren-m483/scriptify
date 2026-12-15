"""STEP 02-01 / AT-0201-02..10: the provenance model, on hand-made inventory records.

See docs/evidence/STEP-02-01/acceptance.md. The inventory records are built by hand so that
every branch of the rules is reached, including ones a scan cannot produce yet (enterprise).
"""

import pytest

from scriptfy import declarations, provenance
from tests.provenance_helpers import (
    by_id,
    fake_report,
    fake_skill,
    holders,
    manifest,
    ok_store,
    plugin_author,
    stored,
)


def assess_one(skill: dict, store=None, plugin_names=None) -> dict:
    report = fake_report([skill], plugin_names)
    result = provenance.assess(report, store or ok_store())
    (record,) = result["skills"]
    return record


# --- AT-0201-01..04: what the evidence alone says


@pytest.mark.parametrize(
    ("scope", "evidence", "origin", "basis"),
    [
        ("personal", [], "unknown", []),
        ("project", [], "unknown", []),
        ("added", [], "unknown", []),
        ("plugin", [], "unknown", []),
        ("synced", [manifest("anthropic")], "official", ["synced_manifest"]),
        ("synced", [manifest("anthropic-example")], "official", ["synced_manifest"]),
        ("synced", [manifest("someone-else")], "unknown", []),
        ("synced", [manifest("Anthropic")], "unknown", []),  # exact values only
        ("synced", [], "unknown", []),
        ("plugin", [plugin_author("Example Vendor")], "third_party", ["plugin_manifest"]),
        ("project", [holders("Example Vendor")], "third_party", ["license_file"]),
        ("personal", [holders()], "unknown", []),  # a license file without a holder
        (
            "plugin",
            [plugin_author("Example Vendor"), holders("Example Vendor")],
            "third_party",
            ["plugin_manifest", "license_file"],
        ),
        # official wins over third party: both mean "review individually, never automatic"
        (
            "synced",
            [manifest("anthropic"), holders("Anthropic PBC")],
            "official",
            ["synced_manifest"],
        ),
    ],
)
def test_detected_origin_comes_from_evidence_only(scope, evidence, origin, basis):
    record = assess_one(fake_skill("a-skill", scope, evidence=evidence))
    assert record["detected_origin"] == origin
    assert record["origin"] == origin
    assert record["basis"] == basis
    assert record["evidence"] == evidence  # nothing is dropped
    assert record["declaration"] is None
    assert record["review_status"] == "evidence_only"
    assert record["origin"] != "self_authored"  # no evidence path ever leads here


def test_notes_explain_a_synced_skill_that_is_not_official():
    unrecognized = assess_one(fake_skill("s", "synced", evidence=[manifest("someone-else")]))
    assert unrecognized["notes"] == ["synced_source_unrecognized"]
    absent = assess_one(fake_skill("s", "synced"))
    assert absent["notes"] == ["synced_without_source"]
    assert assess_one(fake_skill("s", "synced", evidence=[manifest("anthropic")]))["notes"] == []
    assert assess_one(fake_skill("s", "personal"))["notes"] == []


def test_the_storage_location_is_kept_apart_from_the_origin():
    record = assess_one(fake_skill("s", "synced", root_id="synced:0123456789ab"))
    assert record["storage"] == {"scope": "synced", "root_id": "synced:0123456789ab"}
    assert record["origin"] == "unknown"
    assert "scope" not in record  # the record has no single "scope" that could be read as origin


def test_enterprise_skills_are_enterprise_managed_and_not_convertible():
    record = assess_one(fake_skill("s", "enterprise"))
    assert record["detected_origin"] == "enterprise_managed"
    assert record["initial_decision"] == "not_convertible"


def test_detection_order_is_generated_before_official():
    generated = {"by": "scriptfy", "manifest_status": "ok"}
    record = assess_one(
        fake_skill("s", "synced", generated=generated, evidence=[manifest("anthropic")])
    )
    assert record["detected_origin"] == "generated"


# --- AT-0201-05 / 06: exclusions


@pytest.mark.parametrize("manifest_status", ["ok", "invalid", "too_large", "not_read"])
def test_generated_skills_are_excluded_whatever_their_manifest_says(manifest_status):
    generated = {"by": "scriptfy", "manifest_status": manifest_status}
    skill = fake_skill("csv-sales-summary-scriptfy", generated=generated)
    record = assess_one(skill)
    assert record["origin"] == "generated"
    assert record["exclusion"] == "generated"
    assert record["initial_decision"] == "excluded"


def test_a_name_ending_in_scriptfy_alone_is_not_generated():
    record = assess_one(fake_skill("csv-sales-summary-scriptfy", warnings=["x"]))
    assert record["origin"] == "unknown"
    assert record["exclusion"] is None
    assert record["initial_decision"] == "hold"


@pytest.mark.parametrize(
    "skill",
    [
        fake_skill("scriptfy"),
        fake_skill("Scriptfy"),
        fake_skill("\uff53\uff43\uff52\uff49\uff50\uff54\uff46\uff59"),  # full-width letters
        fake_skill("renamed-folder", name="scriptfy"),
        fake_skill("renamed-folder", name="x", invocation_name="scriptfy"),
        fake_skill("renamed-folder", name="x", invocation_name="anthropic-skills:scriptfy"),
        fake_skill("inventory", "plugin", root_id="plugin:111111111111"),  # plugin named scriptfy
    ],
)
def test_scriptfy_itself_is_excluded(skill):
    record = assess_one(skill, plugin_names={"plugin:111111111111": "scriptfy"})
    assert record["exclusion"] == "scriptfy_self"
    assert record["initial_decision"] == "excluded"
    assert record["origin"] == "unknown"  # exclusion is not an origin


@pytest.mark.parametrize(
    "skill",
    [
        fake_skill("scriptify"),  # the old, unrelated tool
        fake_skill("scriptfy-helper"),
        fake_skill("my-scriptfy"),
        fake_skill("scripts"),
        fake_skill("inventory", "plugin", invocation_name="other:inventory"),
    ],
)
def test_other_names_are_not_scriptfy(skill):
    record = assess_one(skill, plugin_names={skill["root_id"]: "other"})
    assert record["exclusion"] is None


# --- AT-0201-07: initial decisions and declarations


@pytest.mark.parametrize(
    ("scope", "evidence", "decision"),
    [
        ("personal", [], "hold"),
        ("synced", [manifest("anthropic")], "individual_review"),
        ("project", [holders("Example Vendor")], "individual_review"),
    ],
)
def test_initial_decision_without_a_declaration(scope, evidence, decision):
    assert assess_one(fake_skill("s", scope, evidence=evidence))["initial_decision"] == decision


def test_a_valid_declaration_makes_the_skill_self_authored_and_a_candidate():
    skill = fake_skill("my-skill")
    record = assess_one(skill, ok_store(stored(skill, "self_authored")))
    assert record["origin"] == "self_authored"
    assert record["detected_origin"] == "unknown"
    assert record["review_status"] == "declared"
    assert record["initial_decision"] == "candidate"
    assert record["rights_review_required"] is False
    assert record["evidence"] == skill["evidence"]  # the declaration is not evidence
    assert record["basis"] == []
    declaration = record["declaration"]
    assert declaration["state"] == "applied"
    assert declaration["origin"] == "self_authored"
    assert declaration["source_hash"] == skill["content_hash"]
    assert declaration["declared_at"] == "2026-12-15T00:00:00Z"
    assert set(declaration) >= {"declaration_id", "evidence_overridden", "conflict"}


def test_declaring_third_party_is_applied_and_needs_individual_review():
    skill = fake_skill("downloaded-tool", "project")
    record = assess_one(skill, ok_store(stored(skill, "third_party")))
    assert record["origin"] == "third_party"
    assert record["review_status"] == "declared"
    assert record["initial_decision"] == "individual_review"


def test_the_latest_record_wins_and_unknown_withdraws():
    skill = fake_skill("my-skill")
    first = stored(skill, "self_authored", declaration_id="a" * 32)
    second = stored(skill, "third_party", declaration_id="b" * 32)
    withdrawn = stored(skill, "unknown", declaration_id="c" * 32)
    assert assess_one(skill, ok_store(first, second))["origin"] == "third_party"
    record = assess_one(skill, ok_store(first, withdrawn))
    assert record["origin"] == "unknown"
    assert record["declaration"] is None
    assert record["review_status"] == "evidence_only"
    assert declarations.current([first, withdrawn]) == {}
    assert declarations.current([first, withdrawn, first])[skill["skill_id"]] is first


def test_a_declaration_for_another_skill_does_not_apply():
    skill, other = fake_skill("mine"), fake_skill("other")
    record = assess_one(skill, ok_store(stored(other, "self_authored")))
    assert record["origin"] == "unknown"
    assert record["declaration"] is None


# --- AT-0201-08: official evidence and a declaration contradict each other


@pytest.mark.parametrize("declared", ["self_authored", "third_party"])
def test_a_declaration_that_official_evidence_contradicts_stops(declared):
    skill = fake_skill("docs", "synced", evidence=[manifest("anthropic")])
    record = assess_one(skill, ok_store(stored(skill, declared)))
    assert record["review_status"] == "declaration_conflict"
    assert record["initial_decision"] == "stop"
    assert record["origin"] == "official"  # the declaration is not used
    assert record["declaration"]["state"] == "conflict"
    assert record["declaration"]["conflict"] == "official_evidence"


@pytest.mark.parametrize(
    ("skill", "reason"),
    [
        (
            fake_skill("x-scriptfy", generated={"by": "scriptfy", "manifest_status": "ok"}),
            "excluded",
        ),
        (fake_skill("scriptfy"), "excluded"),
        (fake_skill("s", "enterprise"), "enterprise_managed"),
    ],
)
def test_a_declaration_on_an_excluded_skill_stops_if_it_is_found_in_the_store(skill, reason):
    record = assess_one(skill, ok_store(stored(skill, "self_authored")))
    assert record["review_status"] == "declaration_conflict"
    assert record["initial_decision"] == "stop"
    assert record["declaration"]["conflict"] == reason
    assert record["origin"] != "self_authored"


# --- AT-0201-09: third-party evidence and a self-authored declaration


def test_self_authored_over_third_party_evidence_is_individual_review():
    skill = fake_skill("vendor-formatter", "project", evidence=[holders("Example Vendor")])
    record = assess_one(skill, ok_store(stored(skill, "self_authored", ["license_file"])))
    assert record["origin"] == "self_authored"
    assert record["detected_origin"] == "third_party"
    assert record["review_status"] == "declared_over_evidence"
    assert record["initial_decision"] == "individual_review"
    assert record["rights_review_required"] is True
    assert record["declaration"]["state"] == "applied"
    assert record["declaration"]["evidence_overridden"] == ["license_file"]


def test_third_party_evidence_that_appeared_after_the_declaration_stops():
    skill = fake_skill("vendor-formatter", "plugin", evidence=[plugin_author("Example Vendor")])
    old = stored(skill, "self_authored")  # made when the evidence was not there
    record = assess_one(skill, ok_store(old))
    assert record["review_status"] == "declaration_conflict"
    assert record["declaration"]["conflict"] == "third_party_evidence_unconfirmed"
    assert record["initial_decision"] == "stop"
    assert record["origin"] == "third_party"


def test_evidence_the_confirmation_did_not_name_stops():
    skill = fake_skill("s", "plugin", evidence=[plugin_author("A"), holders("A")])
    partial = stored(skill, "self_authored", ["license_file"])  # plugin_manifest not named
    record = assess_one(skill, ok_store(partial))
    assert record["review_status"] == "declaration_conflict"


def test_declaring_third_party_over_third_party_evidence_is_plain():
    skill = fake_skill("vendor-formatter", "project", evidence=[holders("Example Vendor")])
    record = assess_one(skill, ok_store(stored(skill, "third_party")))
    assert record["review_status"] == "declared"
    assert record["origin"] == "third_party"


# --- AT-0201-10: a changed skill


def test_a_declaration_for_other_content_is_stale_and_ignored():
    skill = fake_skill("my-skill")
    record_for_old = stored(skill, "self_authored")
    changed = skill | {"content_hash": "sha256:" + "f" * 64}
    record = assess_one(changed, ok_store(record_for_old))
    assert record["origin"] == "unknown"
    assert record["review_status"] == "declaration_stale"
    assert record["initial_decision"] == "hold"
    assert record["declaration"]["state"] == "stale"
    assert record["declaration"]["source_hash"] == skill["content_hash"]
    assert assess_one(skill, ok_store(record_for_old))["review_status"] == "declared"


def test_a_skill_that_cannot_be_read_never_matches_a_declaration():
    skill = fake_skill("my-skill")
    unreadable = skill | {"status": "unreadable", "content_hash": None}
    record = assess_one(unreadable, ok_store(stored(skill, "self_authored")))
    assert record["origin"] == "unknown"
    assert record["review_status"] == "declaration_stale"


# --- AT-0201-12 (model side): a store that cannot be trusted applies nothing


@pytest.mark.parametrize("status", ["invalid", "insecure", "rejected", "unreadable"])
def test_an_untrusted_store_applies_no_declaration(status):
    skill = fake_skill("my-skill")
    store = declarations.Store(status, "reason", [stored(skill, "self_authored")])
    result = provenance.assess(fake_report([skill]), store)
    (record,) = result["skills"]
    assert record["origin"] == "unknown"
    assert record["review_status"] == "not_assessable"
    assert record["initial_decision"] == "hold"
    assert record["declaration"] is None
    assert result["store"]["status"] == status
    assert result["store"]["reason"] == "reason"


def test_an_absent_store_is_normal():
    result = provenance.assess(
        fake_report([fake_skill("s")]), declarations.Store("absent", None, [])
    )
    assert result["store"] == {"status": "absent", "reason": None, "records": 0}
    assert result["skills"][0]["review_status"] == "evidence_only"


# --- check_declaration: what may be declared


def checked(skill: dict, origin: str, confirmed: bool = False, store=None) -> str | None:
    (record,) = provenance.assess(fake_report([skill]), store or ok_store())["skills"]
    return provenance.check_declaration(record, origin, override_confirmed=confirmed)


def test_declarable_origins_are_the_user_ones_only():
    assert provenance.DECLARABLE == ("self_authored", "third_party", "unknown")
    for origin in ("official", "generated", "enterprise_managed", "nonsense", ""):
        assert checked(fake_skill("s"), origin) == "origin_not_declarable"


def test_check_declaration_allows_the_plain_cases():
    assert checked(fake_skill("s"), "self_authored") is None
    assert checked(fake_skill("s"), "third_party") is None
    assert (
        checked(fake_skill("s", "synced", evidence=[manifest("someone-else")]), "self_authored")
        is None
    )
    assert checked(fake_skill("s", "project", evidence=[holders("A")]), "third_party") is None


@pytest.mark.parametrize("origin", ["self_authored", "third_party"])
def test_check_declaration_refuses_official_evidence(origin):
    skill = fake_skill("s", "synced", evidence=[manifest("anthropic")])
    assert checked(skill, origin) == "official_evidence"
    assert checked(skill, origin, confirmed=True) == "official_evidence"  # no override for this


def test_check_declaration_refuses_unreadable_skills():
    for status in ("missing", "unreadable", "rejected", "incomplete"):
        skill = fake_skill("s", status=status, content_hash=None)
        assert checked(skill, "self_authored") == "no_content_hash"
        assert checked(skill, "third_party") == "no_content_hash"


def test_check_declaration_refuses_excluded_and_enterprise_skills():
    generated = fake_skill("s-scriptfy", generated={"by": "scriptfy", "manifest_status": "invalid"})
    assert checked(generated, "self_authored") == "excluded"
    assert checked(fake_skill("scriptfy"), "self_authored") == "excluded"
    assert checked(fake_skill("s", "enterprise"), "self_authored") == "enterprise_managed"


def test_check_declaration_needs_the_extra_confirmation_over_third_party_evidence():
    skill = fake_skill("s", "project", evidence=[holders("Example Vendor")])
    assert checked(skill, "self_authored") == "third_party_evidence_unconfirmed"
    assert checked(skill, "self_authored", confirmed=True) is None
    assert provenance.overridden_evidence(assess_one(skill), "self_authored") == ["license_file"]
    assert provenance.overridden_evidence(assess_one(skill), "third_party") == []
    plain = assess_one(fake_skill("s"))
    assert provenance.overridden_evidence(plain, "self_authored") == []


def test_withdrawing_is_always_accepted():
    for skill in (
        fake_skill("s"),
        fake_skill("s", status="missing", content_hash=None),
        fake_skill("scriptfy"),
        fake_skill("s", "synced", evidence=[manifest("anthropic")]),
    ):
        assert checked(skill, "unknown") is None


# --- report shape and counts


def test_counts_summarise_the_records():
    a = fake_skill("a")
    b = fake_skill("b", "synced", evidence=[manifest("anthropic")])
    c = fake_skill("c-scriptfy", generated={"by": "scriptfy", "manifest_status": "ok"})
    d = fake_skill("d", "project", evidence=[holders("X")])
    result = provenance.assess(fake_report([a, b, c, d]), ok_store(stored(a, "self_authored")))
    assert result["counts"] == {
        "skills": 4,
        "by_origin": {"generated": 1, "official": 1, "self_authored": 1, "third_party": 1},
        "by_decision": {"candidate": 1, "excluded": 1, "individual_review": 2},
        "by_review_status": {"declared": 1, "evidence_only": 3},
        "stopped": 0,
    }
    assert [s["skill_id"] for s in result["skills"]] == [s["skill_id"] for s in (a, b, c, d)]
    assert by_id(result)[a["skill_id"]]["origin"] == "self_authored"
    assert result["not_collected"] == ["license_terms", "git_remote", "installed_plugin_metadata"]
    assert result["coverage"] == {"status": "complete", "not_scanned_count": 0}
    assert result["scan_id"] == "0" * 32
