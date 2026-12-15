"""AT-0202-04..09: the rights of each skill, by origin (acceptance.md)."""

import pytest

from scriptfy import declarations, policy
from tests.provenance_helpers import fake_report, holders, manifest, stored
from tests.rights_helpers import (
    APACHE_TEXT,
    MIT_TEXT,
    NOTICE_TEXT,
    NOW,
    PROPRIETARY_TEXT,
    build,
    license_files,
    record_of,
    skill,
    third_party_skill,
)

ALL = ("local_analysis", "local_modify", "redistribute", "commercial_use")


def items(record: dict) -> dict:
    return record["rights"]["items"]


def test_an_unmarked_skill_has_no_rights_and_needs_review():
    rec = record_of(skill())
    assert rec["origin"] == "unknown"
    assert rec["rights"]["status"] == "review_required"
    assert items(rec) == dict.fromkeys(ALL, "unknown")
    assert rec["rights"]["reasons"] == ["origin_unknown", "license_missing"]


def test_self_authored_skills_are_confirmed_with_their_own_rights():
    rec = record_of(skill(), "self_authored")
    assert rec["rights"]["status"] == "confirmed"
    assert items(rec) == {
        "local_analysis": "allowed",
        "local_modify": "allowed",
        "redistribute": "not_applicable",
        "commercial_use": "not_applicable",
    }
    assert rec["rights"]["reasons"] == []


def test_a_bundled_license_makes_even_a_self_authored_skill_need_review():
    rec = record_of(skill(files=["SKILL.md", "lib/LICENSE"]), "self_authored")
    assert rec["rights"]["status"] == "review_required"
    assert rec["rights"]["reasons"] == ["bundled_license_present"]
    assert rec["license"]["bundled_files"] == ["lib/LICENSE"]
    assert items(rec)["local_modify"] == "allowed"  # the gate still asks for an approval


def test_a_self_authored_skill_with_unlisted_files_is_still_confirmed():
    assert record_of(skill(files=None), "self_authored")["rights"]["status"] == "confirmed"


def test_the_users_word_does_not_make_a_third_party_skill_confirmed():
    third = third_party_skill(LICENSE=MIT_TEXT)
    third_party_declared = record_of(third, "third_party")
    assert third_party_declared["rights"]["status"] == "review_required"
    over = record_of(third, "self_authored")  # the user overrides the evidence: not recorded here
    assert over["review_status"] == "declaration_conflict"  # no confirmation was stored
    assert over["rights"]["status"] == "denied"
    assert over["rights"]["reasons"] == ["declaration_conflict"]


def test_declared_over_evidence_gets_the_rights_of_its_license_and_a_review():
    third = third_party_skill(LICENSE=MIT_TEXT)
    declared = [stored(third, "self_authored", overridden=["license_file"])]
    rec = build([third], declared)["skills"][0]
    assert rec["review_status"] == "declared_over_evidence"
    assert rec["rights"]["status"] == "review_required"
    assert items(rec) == dict.fromkeys(ALL, "allowed")
    assert "rights_review_required" in rec["rights"]["reasons"]


@pytest.mark.parametrize(
    ("evidence", "reason"),
    [
        ([manifest("anthropic")], "official_individual_review"),
        ([holders("Example Vendor")], "third_party_individual_review"),
        ([], "origin_unknown"),
    ],
)
def test_permissive_licenses_still_need_an_individual_review(evidence, reason):
    scope = "synced" if evidence and evidence[0]["kind"] == "synced_manifest" else "project"
    rec = record_of(
        skill(scope=scope, evidence=evidence, license_terms=license_files(LICENSE=MIT_TEXT))
    )
    assert rec["rights"]["status"] == "review_required"
    assert items(rec) == dict.fromkeys(ALL, "allowed")
    assert rec["rights"]["reasons"] == [reason]


def test_a_known_prohibition_on_analysis_or_modification_is_denied():
    official = skill(
        "mock-official-docs",
        "synced",
        evidence=[manifest("anthropic")],
        license_terms=license_files(LICENSE_TXT=PROPRIETARY_TEXT),
    )
    rec = record_of(official)
    assert rec["origin"] == "official"
    assert rec["rights"]["status"] == "denied"
    assert items(rec) == {
        "local_analysis": "unknown",
        "local_modify": "denied",
        "redistribute": "denied",
        "commercial_use": "unknown",
    }
    assert rec["rights"]["reasons"] == ["official_individual_review", "restrictions_found"]
    assert rec["license"]["restrictions"] == ["no_modification", "no_redistribution"]


def test_a_ban_on_commercial_use_alone_leaves_the_status_at_review():
    text = MIT_TEXT + "\nNon-commercial use only.\n"
    rec = record_of(third_party_skill(LICENSE=text))
    assert items(rec)["commercial_use"] == "denied"
    assert rec["rights"]["status"] == "review_required"


def test_a_ban_on_analysis_denies_the_status():
    rec = record_of(third_party_skill(LICENSE=MIT_TEXT, NOTICE="You may not analyze this.\n"))
    assert items(rec)["local_analysis"] == "denied"
    assert rec["rights"]["status"] == "denied"


def test_the_four_rights_are_judged_separately():
    rec = record_of(third_party_skill(LICENSE=MIT_TEXT, NOTICE="No redistribution.\n"))
    assert items(rec) == {
        "local_analysis": "allowed",
        "local_modify": "allowed",
        "redistribute": "denied",
        "commercial_use": "allowed",
    }


def test_excluded_skills_are_denied_and_have_no_rights_to_speak_of():
    generated = skill("tool-scriptfy", generated={"by": "scriptfy", "manifest_status": "valid"})
    rec = record_of(generated)
    assert rec["rights"]["status"] == "denied"
    assert items(rec) == dict.fromkeys(ALL, "not_applicable")
    assert rec["rights"]["reasons"] == ["excluded"]
    assert record_of(skill("scriptfy"), "self_authored")["rights"]["reasons"] == ["excluded"]


def test_enterprise_skills_are_denied_under_the_administrators_policy():
    rec = record_of(skill(scope="enterprise"))
    assert rec["rights"]["status"] == "denied"
    assert items(rec) == dict.fromkeys(ALL, "denied")
    assert rec["rights"]["reasons"] == ["enterprise_policy"]


def test_a_declaration_the_evidence_contradicts_stops_the_skill():
    official = skill("docs", "synced", evidence=[manifest("anthropic")])
    rec = record_of(official, "self_authored")
    assert rec["initial_decision"] == "stop"
    assert rec["rights"]["status"] == "denied"
    assert items(rec) == dict.fromkeys(ALL, "unknown")
    assert rec["rights"]["reasons"] == ["declaration_conflict"]


def test_an_untrusted_store_makes_every_skill_unassessable():
    mine = skill()
    result = policy.build(
        fake_report([mine]),
        declarations.Store("invalid", "chain_broken"),
        declarations.Store("absent", None),
        NOW,
    )
    rec = result["skills"][0]
    assert rec["rights"]["status"] == "review_required"
    assert rec["rights"]["reasons"] == ["provenance_not_assessable"]
    assert items(rec) == dict.fromkeys(ALL, "unknown")


def test_a_skill_that_could_not_be_read_has_no_rights():
    rec = record_of(skill(status="incomplete", content_hash=None), "self_authored")
    assert rec["source_hash"] is None
    assert rec["rights"]["status"] == "review_required"
    assert rec["rights"]["reasons"] == ["content_not_readable"]
    assert items(rec) == dict.fromkeys(ALL, "unknown")


def test_license_details_are_reported_without_the_license_text():
    third = third_party_skill(LICENSE=MIT_TEXT, NOTICE=NOTICE_TEXT)
    rec = record_of(third)
    assert rec["license"]["ids"] == ["MIT"]
    assert rec["license"]["restrictions"] == []
    assert [f["file"] for f in rec["license"]["files"]] == ["LICENSE", "NOTICE"]
    assert rec["license"]["conditions"]
    assert "Permission is hereby granted" not in str(rec)


def test_a_skill_with_apache_text_is_recognised_in_a_synced_folder():
    mock = skill(
        "mock-example-skill",
        "synced",
        evidence=[manifest("anthropic-example")],
        license_terms=license_files(LICENSE_TXT=APACHE_TEXT),
    )
    rec = record_of(mock)
    assert rec["license"]["ids"] == ["Apache-2.0"]
    assert rec["rights"]["status"] == "review_required"
    assert items(rec) == dict.fromkeys(ALL, "allowed")


# --- the basis hash


def test_the_basis_hash_follows_the_judgement_not_the_noise():
    base = record_of(third_party_skill(LICENSE=MIT_TEXT))
    again = record_of(third_party_skill(LICENSE=MIT_TEXT))
    assert base["basis_hash"] == again["basis_hash"]
    assert base["basis_hash"].startswith("sha256:") and len(base["basis_hash"]) == 71
    other_license = record_of(third_party_skill(LICENSE=APACHE_TEXT))
    restricted = record_of(third_party_skill(LICENSE=MIT_TEXT + "\nNo redistribution.\n"))
    assert len({base["basis_hash"], other_license["basis_hash"], restricted["basis_hash"]}) == 3


def test_the_basis_hash_changes_when_the_origin_judgement_changes():
    mine = skill()
    undeclared = record_of(mine)
    declared = record_of(mine, "self_authored")
    assert undeclared["basis_hash"] != declared["basis_hash"]


def test_result_shape():
    result = build([skill(), third_party_skill(LICENSE=MIT_TEXT)])
    assert result["schema_version"] == 1
    assert result["counts"]["skills"] == 2
    assert result["counts"]["by_rights_status"] == {"review_required": 2}
    assert result["approvals"] == {"status": "absent", "reason": None, "records": 0}
    assert "license_terms" not in result["not_collected"]
    for rec in result["skills"]:
        assert {"rights", "license", "basis_hash", "gate", "origin", "review_status"} <= set(rec)
