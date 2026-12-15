"""AT-0203-09..13, 15..17: the rules that turn analysis documents into types, scores and ranks.

See docs/evidence/STEP-02-03/acceptance.md. Everything here is derived by Scriptfy; the analysis
documents only supply units, three scores and blockers.
"""

import pytest

from scriptfy import classification, declarations
from tests.analysis_helpers import blocker, doc, ref, technique, unit
from tests.provenance_helpers import fake_report, ok_store, stored
from tests.rights_helpers import NOW, approval, approvals_of, build, skill


def units_of(*kinds: str) -> list[dict]:
    return [unit(f"u{i}", kind) for i, kind in enumerate(kinds, start=1)]


D, J, U = "deterministic", "judgment", "unclear"


# --- the type is derived from the units (AT-0203-11)


@pytest.mark.parametrize(
    ("kinds", "expected", "reasons"),
    [
        ((D,), "A", ["all_deterministic"]),
        ((D, D, D, D, D), "A", ["all_deterministic"]),
        ((D, D, J), "B", ["deterministic_and_judgment"]),
        ((J, D), "B", ["deterministic_and_judgment"]),
        ((D, J, J, J, J), "B", ["deterministic_and_judgment"]),
        ((J,), "C", ["judgment_centered"]),
        ((J, J, J), "C", ["judgment_centered"]),
        ((U,), "C", ["spec_insufficient"]),
        ((D, D, U), "C", ["spec_insufficient"]),
        ((D, J, U), "C", ["spec_insufficient"]),
        ((J, U), "C", ["spec_insufficient"]),
    ],
)
def test_the_type_comes_from_the_units(kinds, expected, reasons):
    assert classification.derive_type(units_of(*kinds)) == (expected, reasons)


def test_one_unclear_unit_is_enough_to_keep_the_skill_as_it_is():
    many = [D] * 9 + [U]
    assert classification.derive_type(units_of(*many))[0] == "C"


# --- the determinism score is a share of the units (AT-0203-12)


@pytest.mark.parametrize(
    ("kinds", "expected"),
    [
        ((D,), 5),
        ((J,), 0),
        ((U,), 0),
        ((D, J), 3),  # 1 of 2 = 2.5 rounds up
        ((D, D, J), 3),  # 2 of 3 = 3.33
        ((D, J, J), 2),  # 1 of 3 = 1.67
        ((D, D, D, D, J), 4),
        ((D, J, J, J, J), 1),
        ((D, D, D, D, U), 4),
        ((J, J, J, J, J), 0),
        ((D,) * 40, 5),
        ((D,) + (J,) * 39, 0),  # 1 of 40 = 0.125
    ],
)
def test_the_determinism_value_is_the_share_of_deterministic_units_out_of_five(kinds, expected):
    assert classification.determinism_value(units_of(*kinds)) == expected


def test_unclear_and_judgment_units_never_count_as_deterministic():
    assert classification.determinism_value(
        units_of(U, U, U, D)
    ) == classification.determinism_value(units_of(J, J, J, D))


# --- the points (AT-0203-12)


def test_the_weights_are_six_four_four_four_and_two_per_step():
    assert classification.POINTS_PER_STEP == {
        "determinism": 6, "frequency": 4, "effect": 4, "verifiability": 4, "maintainability": 2,
    }  # fmt: skip
    assert sum(w * 5 for w in classification.POINTS_PER_STEP.values()) == 100


@pytest.mark.parametrize(
    ("values", "total"),
    [
        ((0, 0, 0, 0, 0), 0),
        ((5, 5, 5, 5, 5), 100),
        ((5, 0, 0, 0, 0), 30),
        ((0, 5, 0, 0, 0), 20),
        ((0, 0, 5, 0, 0), 20),
        ((0, 0, 0, 5, 0), 20),
        ((0, 0, 0, 0, 5), 10),
        ((3, 2, 4, 5, 1), 18 + 8 + 16 + 20 + 2),
    ],
)
def test_the_points_are_a_weighted_sum(values, total):
    names = ("determinism", "frequency", "effect", "verifiability", "maintainability")
    assert classification.total(dict(zip(names, values, strict=True))) == total


# --- the bands, at the edges (AT-0203-10)


@pytest.mark.parametrize(
    ("points", "band"),
    [(100, "priority"), (71, "priority"), (70, "priority"), (69, "individual"), (51, "individual"),
     (50, "individual"), (49, "hold"), (1, "hold"), (0, "hold")],
)  # fmt: skip
def test_the_bands_change_at_70_and_50(points, band):
    assert classification.band(points) == band


def test_a_known_frequency_gives_one_number():
    result = classification.score(
        determinism=5, effect=4, verifiability=4, maintainability=4, frequency=5
    )
    assert (result["min"], result["max"], result["band"]) == (90, 90, "priority")
    assert result["frequency"] == 5 and result["possible_bands"] == ["priority"]
    assert result["points"] == {
        "determinism": 30, "frequency": 20, "effect": 16, "verifiability": 16, "maintainability": 8,
    }  # fmt: skip


def test_an_unknown_frequency_gives_a_range_and_no_invented_value():
    result = classification.score(
        determinism=5, effect=4, verifiability=4, maintainability=4, frequency=None
    )
    assert result["frequency"] == "unknown"
    assert result["points"]["frequency"] is None
    assert (result["min"], result["max"]) == (70, 90)
    assert result["band"] == "priority"


def test_a_range_that_spans_bands_is_undetermined_and_lists_the_possible_bands():
    result = classification.score(
        determinism=3, effect=3, verifiability=3, maintainability=3, frequency=None
    )
    assert (result["min"], result["max"]) == (18 + 12 + 12 + 6, 18 + 12 + 12 + 6 + 20)  # 48..68
    assert result["band"] == "undetermined"
    assert result["possible_bands"] == ["hold", "individual"]


@pytest.mark.parametrize(
    ("low", "high", "band", "possible"),
    [
        (30, 50, "undetermined", ["hold", "individual"]),
        (29, 49, "hold", ["hold"]),
        (49, 69, "undetermined", ["hold", "individual"]),
        (49, 50, "undetermined", ["hold", "individual"]),
        (50, 70, "undetermined", ["individual", "priority"]),
        (50, 69, "individual", ["individual"]),
        (69, 89, "undetermined", ["individual", "priority"]),
        (70, 90, "priority", ["priority"]),
        (0, 20, "hold", ["hold"]),
        (40, 90, "undetermined", ["hold", "individual", "priority"]),
    ],
)
def test_a_range_is_one_band_only_if_both_ends_are_in_it(low, high, band, possible):
    assert classification.band_of_range(low, high) == (band, possible)


def test_the_frequency_words_are_the_users_and_map_to_zero_to_five():
    assert classification.parse_frequency("p:x/y=daily") == ("p:x/y", 5)
    assert classification.parse_frequency("p:x/y=weekly") == ("p:x/y", 4)
    assert classification.parse_frequency("p:x/y=monthly") == ("p:x/y", 3)
    assert classification.parse_frequency("p:x/y=quarterly") == ("p:x/y", 2)
    assert classification.parse_frequency("p:x/y=yearly") == ("p:x/y", 1)
    assert classification.parse_frequency("p:x/y=rarely") == ("p:x/y", 0)
    assert classification.parse_frequency("p:x/y=unknown") == ("p:x/y", None)


@pytest.mark.parametrize(
    "text", ["p:x/y", "=daily", "p:x/y=", "p:x/y=often", "p:x/y=5", "p:x/y=Daily", "p:x/y=daily=1"]
)
def test_other_frequency_words_are_refused(text):
    with pytest.raises(ValueError):
        classification.parse_frequency(text)


# --- the whole result for in-memory skills


def declared(one: dict) -> dict:
    return stored(one, "self_authored")


def classify(
    skills, docs=(), *, declared_skills=(), approvals=None, frequencies=None, only=None, now=NOW
):
    report = fake_report(skills)
    store = ok_store(*(declared(s) for s in declared_skills))
    result = classification.build(
        report, store, approvals or declarations.Store("absent", None), now,
        analyses=list(docs), frequencies=frequencies or {}, only=only,
    )  # fmt: skip
    return {s["skill_id"].split("/", 1)[1]: s for s in result["skills"]}, result


def mine(rel="my-skill", **fields):
    return skill(rel, "personal", **fields)


def doc_for(one: dict, units=None, **kwargs):
    kwargs.setdefault("source_hash", one["content_hash"])
    return doc(units, skill_id=one["skill_id"], **kwargs)


def test_a_declared_skill_with_a_deterministic_analysis_is_type_a_and_eligible():
    one = mine()
    records, result = classify([one], [doc_for(one)], declared_skills=[one])
    rec = records["my-skill"]
    assert (rec["technical_type"], rec["display_type"]) == ("A", "A")
    assert rec["eligibility"] == {"status": "eligible", "blockers": []}
    assert rec["type_reasons"] == ["all_deterministic"]
    assert rec["analysis"]["status"] == "accepted"
    assert result["ranking"] == [one["skill_id"]]


def test_an_undeclared_skill_is_held_as_d_with_a_rights_blocker_and_no_type():
    one = mine()
    rec = classify([one])[0]["my-skill"]
    assert (rec["technical_type"], rec["display_type"]) == (None, "D")
    assert rec["eligibility"]["status"] == "held"
    (blocking,) = rec["eligibility"]["blockers"]
    assert blocking["category"] == "rights" and blocking["code"] == "external_conversion_closed"
    assert rec["analysis"]["status"] == "not_provided"
    assert rec["score"] is None and rec["rank"] is None
    assert rec["not_ranked_reason"] == "held"


def test_a_declared_skill_without_an_analysis_is_eligible_and_not_yet_analyzed():
    one = mine()
    rec = classify([one], declared_skills=[one])[0]["my-skill"]
    assert rec["eligibility"]["status"] == "eligible"
    assert rec["display_type"] is None and rec["technical_type"] is None
    assert rec["analysis"]["status"] == "not_provided"
    assert rec["not_ranked_reason"] == "not_analyzed"


def test_type_c_is_kept_as_it_is_and_never_ranked():
    one = mine()
    rec = classify([one], [doc_for(one, units_of(J, J, J))], declared_skills=[one])[0]["my-skill"]
    assert (rec["technical_type"], rec["display_type"]) == ("C", "C")
    assert rec["not_ranked_reason"] == "type_c" and rec["rank"] is None


def test_the_type_is_derived_from_the_units_not_from_the_claim():
    one = mine()
    lie = doc_for(one, units_of(J, J, J), claimed="A")
    rec = classify([one], [lie], declared_skills=[one])[0]["my-skill"]
    assert rec["technical_type"] == "C"
    assert "claimed_type_differs" in rec["analysis"]["flags"]
    assert rec["analysis"]["review_required"] is True
    assert rec["rank"] is None and rec["not_ranked_reason"] == "review_required"


def test_a_matching_claim_raises_no_flag():
    one = mine()
    rec = classify([one], [doc_for(one, units_of(D, J))], declared_skills=[one])[0]["my-skill"]
    assert rec["analysis"]["flags"] == [] and rec["analysis"]["review_required"] is False


# --- eligibility and the order of the gates (AT-0203-13)


def test_a_perfect_score_does_not_lift_a_hold():
    one = mine()
    freq = {one["skill_id"]: 5}
    perfect = doc_for(one, effect=5, verifiability=5, maintainability=5)
    rec = classify([one], [perfect], declared_skills=[one], frequencies=freq)[0]["my-skill"]
    assert rec["score"]["min"] == 100 and rec["rank"] == 1
    blocked = doc_for(
        one, effect=5, verifiability=5, maintainability=5, blockers=[blocker("environment")]
    )
    rec = classify([one], [blocked], declared_skills=[one], frequencies=freq)[0]["my-skill"]
    assert rec["score"]["min"] == 100  # the points are still shown ...
    assert (
        rec["display_type"] == "D" and rec["eligibility"]["status"] == "held"
    )  # ... and change nothing
    assert rec["rank"] is None and rec["not_ranked_reason"] == "held"
    assert rec["technical_type"] == "A"  # the technical type is kept apart from eligibility


@pytest.mark.parametrize("category", ["safety", "environment", "spec_unclear"])
def test_a_blocker_in_the_analysis_makes_the_skill_d(category):
    one = mine()
    rec = classify(
        [one], [doc_for(one, blockers=[blocker(category, "Needs X.")])], declared_skills=[one]
    )[0]["my-skill"]
    assert rec["display_type"] == "D"
    (found,) = rec["eligibility"]["blockers"]
    assert found == {"category": category, "code": f"analyst_{category}", "detail": "Needs X."}


@pytest.mark.parametrize(
    "warning", ["dynamic_command", "hooks", "broad_allowed_tools", "instruction_in_filename"]
)
def test_each_safety_warning_of_the_scan_holds_the_skill_even_if_declared(warning):
    one = mine(warnings=[warning])
    rec = classify([one], declared_skills=[one])[0]["my-skill"]
    assert rec["display_type"] == "D"
    assert {"category": "safety", "code": warning} == {
        k: v for k, v in rec["eligibility"]["blockers"][0].items() if k != "detail"
    }


def test_a_warning_that_is_not_about_safety_does_not_hold():
    one = mine(warnings=["frontmatter"])
    rec = classify([one], declared_skills=[one])[0]["my-skill"]
    assert rec["eligibility"]["status"] == "eligible"


def test_blockers_are_listed_in_the_order_rights_safety_then_the_analysis():
    one = mine(warnings=["hooks"])
    two = doc_for(one, blockers=[blocker("environment"), blocker("spec_unclear")])
    rec = classify([one], [two], declared_skills=[one])[0]["my-skill"]
    assert [b["category"] for b in rec["eligibility"]["blockers"]] == [
        "safety",
        "environment",
        "spec_unclear",
    ]


def test_the_analysis_cannot_remove_a_blocker_scriptfy_found():
    one = mine(warnings=["dynamic_command"])
    clean = doc_for(one)  # says nothing about safety
    rec = classify([one], [clean], declared_skills=[one])[0]["my-skill"]
    assert rec["display_type"] == "D" and rec["technical_type"] == "A"


def test_an_enterprise_skill_is_held_and_a_generated_skill_is_excluded():
    org = skill("org-tool", "enterprise")
    generated = mine("gen", generated={"kind": "scriptfy"})
    records, _ = classify([org, generated])
    assert records["org-tool"]["display_type"] == "D"
    assert records["org-tool"]["eligibility"]["blockers"][0]["code"] == "enterprise_policy"
    assert records["gen"]["display_type"] == "excluded"
    assert records["gen"]["eligibility"]["status"] == "excluded"
    assert records["gen"]["not_ranked_reason"] == "excluded"


# --- the analysis is accepted only through the rights gate (AT-0203-14)


def refused(skills, docs, reason, **kwargs):
    with pytest.raises(classification.NotAccepted) as caught:
        classify(skills, docs, **kwargs)
    assert caught.value.reason == reason
    return caught.value


def test_an_analysis_of_an_unconfirmed_skill_needs_an_approval():
    one = mine()
    error = refused([one], [doc_for(one)], "rights_unknown")  # no rights evidence at all
    assert error.skill_id == one["skill_id"]


def test_an_approved_third_party_skill_may_be_analyzed_and_stays_held_for_conversion():
    from tests.rights_helpers import MIT_TEXT, third_party_skill

    one = third_party_skill("vendor", "project", LICENSE=MIT_TEXT)
    rec0 = build([one])["skills"][0]
    given = approvals_of(approval(rec0, "analyze"))
    records, _ = classify([one], [doc_for(one)], approvals=given)
    rec = records["vendor"]
    assert rec["technical_type"] == "A" and rec["display_type"] == "D"
    assert rec["eligibility"]["blockers"][0]["code"] == "external_conversion_closed"
    assert rec["rank"] is None


def test_a_used_approval_still_covers_the_analysis_that_was_done_with_it():
    from tests.rights_helpers import MIT_TEXT, third_party_skill

    one = third_party_skill("vendor", "project", LICENSE=MIT_TEXT)
    rec0 = build([one])["skills"][0]
    first = approval(rec0, "analyze")
    used = approval(
        rec0,
        "analyze",
        kind="consumption",
        decision="consumed",
        ref=first["record_id"],
        record_id="c" * 32,
    )
    records, _ = classify([one], [doc_for(one)], approvals=approvals_of(first, used))
    assert records["vendor"]["analysis"]["status"] == "accepted"


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ("expired", "approval_expired"),
        ("source", "source_changed"),
        ("other_operation", "approval_for_other_operation"),
        ("none", "no_approval"),
    ],
)
def test_an_approval_that_does_not_cover_the_skill_does_not_open_the_analysis(change, reason):
    from datetime import timedelta

    from tests.rights_helpers import MIT_TEXT, third_party_skill

    one = third_party_skill("vendor", "project", LICENSE=MIT_TEXT)
    rec0 = build([one])["skills"][0]
    given = {
        "expired": approvals_of(approval(rec0, "analyze", created=NOW - timedelta(hours=2))),
        "source": approvals_of(approval(rec0, "analyze", source_hash="sha256:" + "b" * 64)),
        "other_operation": approvals_of(approval(rec0, "plan")),
        "none": declarations.Store("absent", None),
    }[change]
    refused([one], [doc_for(one)], reason, approvals=given)


def test_an_untrusted_approvals_ledger_does_not_open_the_analysis():
    from tests.rights_helpers import MIT_TEXT, third_party_skill

    one = third_party_skill("vendor", "project", LICENSE=MIT_TEXT)
    refused(
        [one],
        [doc_for(one)],
        "approvals_untrusted",
        approvals=declarations.Store("invalid", "chain", []),
    )


def test_an_analysis_of_a_skill_that_forbids_changes_is_not_accepted_even_if_approved():
    from tests.rights_helpers import PROPRIETARY_TEXT, third_party_skill

    one = third_party_skill("vendor", "project", LICENSE=PROPRIETARY_TEXT)
    rec0 = build([one])["skills"][0]
    refused(
        [one], [doc_for(one)], "rights_unknown", approvals=approvals_of(approval(rec0, "analyze"))
    )


def test_an_analysis_of_a_generated_skill_is_not_accepted():
    one = mine("gen", generated={"kind": "scriptfy"})
    refused([one], [doc_for(one)], "excluded")


def test_a_stale_analysis_is_not_accepted():
    one = mine()
    old = doc_for(one, source_hash="sha256:" + "0" * 64)
    refused([one], [old], "analysis_stale", declared_skills=[one])


def test_an_analysis_of_a_skill_that_was_not_scanned_is_refused():
    one = mine()
    other = doc(skill_id="personal:aaaaaaaaaaaa/other", source_hash=one["content_hash"])
    refused([one], [other], "unknown_skill", declared_skills=[one])


def test_only_limits_the_skills_but_not_what_an_analysis_may_name():
    one, two = mine("one"), mine("two")
    records, _ = classify(
        [one, two], [doc_for(one)], declared_skills=[one, two], only={one["skill_id"]}
    )
    assert list(records) == ["one"]


# --- the user's frequency (AT-0203-09)


def test_without_a_stated_frequency_the_score_is_a_range():
    one = mine()
    rec = classify([one], [doc_for(one)], declared_skills=[one])[0]["my-skill"]
    score = rec["score"]
    assert score["frequency"] == "unknown" and score["points"]["frequency"] is None
    assert score["max"] - score["min"] == 20


def test_a_stated_frequency_makes_it_one_number():
    one = mine()
    rec = classify([one], [doc_for(one)], declared_skills=[one], frequencies={one["skill_id"]: 3})[
        0
    ]["my-skill"]
    assert rec["score"]["frequency"] == 3 and rec["score"]["min"] == rec["score"]["max"]


def test_unknown_stated_by_the_user_is_the_same_as_not_stated():
    one = mine()
    a = classify([one], [doc_for(one)], declared_skills=[one], frequencies={one["skill_id"]: None})[
        0
    ]["my-skill"]
    b = classify([one], [doc_for(one)], declared_skills=[one])[0]["my-skill"]
    assert a["score"] == b["score"]


def test_a_frequency_for_a_skill_that_was_not_scanned_is_refused():
    one = mine()
    with pytest.raises(classification.NotAccepted) as caught:
        classify([one], declared_skills=[one], frequencies={"personal:aaaaaaaaaaaa/none": 5})
    assert caught.value.reason == "unknown_skill"


def test_without_an_analysis_a_stated_frequency_changes_nothing():
    one = mine()
    rec = classify([one], declared_skills=[one], frequencies={one["skill_id"]: 5})[0]["my-skill"]
    assert rec["score"] is None


# --- comparing different analyses (AT-0203-15)


def pair(one, first, second, **kwargs):
    return classify([one], [first, second], declared_skills=[one], **kwargs)[0]["my-skill"]


def test_two_analyses_that_agree_are_used_once():
    one = mine()
    rec = pair(one, doc_for(one, label="model-a"), doc_for(one, label="model-b"))
    assert rec["analysis"]["agreement"] == "agree" and rec["analysis"]["count"] == 2
    assert rec["analysis"]["review_required"] is False
    assert rec["analysis"]["analysts"] == [
        {"kind": "llm", "label": "model-a"},
        {"kind": "llm", "label": "model-b"},
    ]
    assert rec["display_type"] == "A" and rec["rank"] == 1 and rec["differences"] == []


@pytest.mark.parametrize(
    ("second", "field"),
    [
        (dict(units=units_of(D, J)), "technical_type"),
        (dict(effect=2), "effect"),
        (dict(verifiability=1), "verifiability"),
        (dict(maintainability=0), "maintainability"),
        (dict(blockers=[blocker("environment")]), "blockers"),
    ],
)
def test_one_difference_is_enough_to_ask_a_person(second, field):
    one = mine()
    rec = pair(one, doc_for(one, label="model-a"), doc_for(one, label="model-b", **second))
    assert rec["analysis"]["agreement"] == "disagree"
    assert rec["analysis"]["review_required"] is True
    assert field in [d["field"] for d in rec["differences"]]
    assert (
        rec["score"] is None
        and rec["rank"] is None
        and rec["not_ranked_reason"] == "review_required"
    )
    assert rec["display_type"] is None and rec["technical_type"] is None


def test_the_differences_show_each_analysts_value_and_reason():
    one = mine()
    rec = pair(
        one, doc_for(one, label="model-a", effect=4), doc_for(one, label="model-b", effect=1)
    )
    (difference,) = [d for d in rec["differences"] if d["field"] == "effect"]
    assert difference["values"] == [
        {"analyst": "model-a", "value": 4, "rationale": "effect is 4 of 5."},
        {"analyst": "model-b", "value": 1, "rationale": "effect is 1 of 5."},
    ]


def test_neither_analysis_is_chosen_and_nothing_is_averaged():
    one = mine()
    rec = pair(
        one, doc_for(one, effect=5), doc_for(one, effect=1), frequencies={one["skill_id"]: 5}
    )
    assert rec["score"] is None and rec["analysis"]["flags"] == []


def test_the_order_of_the_files_does_not_change_the_answer():
    one = mine()
    a, b = doc_for(one, label="model-a", effect=4), doc_for(one, label="model-b", effect=1)
    first, second = pair(one, a, b), pair(one, b, a)
    assert [d["field"] for d in first["differences"]] == [d["field"] for d in second["differences"]]
    assert first["analysis"]["agreement"] == second["analysis"]["agreement"] == "disagree"
    assert first["score"] is None and second["score"] is None


def test_a_block_found_by_one_analyst_only_makes_the_answer_a_disagreement_not_a_hold_for_free():
    one = mine()
    rec = pair(one, doc_for(one), doc_for(one, blockers=[blocker("safety")]))
    assert rec["analysis"]["agreement"] == "disagree"
    assert rec["eligibility"]["status"] == "eligible"  # a person decides; nothing was settled
    assert rec["display_type"] is None


def test_more_than_four_analyses_of_one_skill_are_refused():
    one = mine()
    with pytest.raises(classification.NotAccepted) as caught:
        classify([one], [doc_for(one, label=f"m{i}") for i in range(5)], declared_skills=[one])
    assert caught.value.reason == "too_many_analyses"


def test_one_analysis_passed_again_after_review_is_used_normally():
    one = mine()
    rec = classify([one], [doc_for(one, label="model-b", effect=1)], declared_skills=[one])[0][
        "my-skill"
    ]
    assert rec["analysis"]["agreement"] == "single" and rec["analysis"]["review_required"] is False


# --- the ranking (AT-0203-16)


def ranked(specs, frequencies=None):
    """specs: rel -> (units, scores dict). Returns ({rel: record}, ranking as rels)."""
    skills = [mine(rel) for rel in specs]
    docs = [
        doc_for(s, units, **values)
        for s, (units, values) in zip(skills, specs.values(), strict=True)
    ]
    records, result = classify(skills, docs, declared_skills=skills, frequencies=frequencies or {})
    return records, [i.split("/", 1)[1] for i in result["ranking"]]


def test_skills_are_ranked_by_their_lowest_possible_points():
    specs = {
        "low": (units_of(D, D), dict(effect=2, verifiability=2, maintainability=2)),
        "high": (units_of(D, D), dict(effect=5, verifiability=5, maintainability=5)),
        "mid": (units_of(D, D), dict(effect=4, verifiability=3, maintainability=3)),
    }
    records, order = ranked(specs)
    assert order == ["high", "mid", "low"]
    assert [records[r]["rank"] for r in order] == [1, 2, 3]
    assert [records[r]["score"]["min"] for r in order] == [80, 64, 50]


def test_skills_below_the_hold_line_are_not_ranked():
    specs = {"weak": (units_of(D, J, J, J, J), dict(effect=0, verifiability=0, maintainability=0))}
    records, order = ranked(specs)
    assert order == [] and records["weak"]["not_ranked_reason"] == "below_threshold"
    assert records["weak"]["score"]["band"] == "hold"


def test_ties_are_broken_by_the_highest_possible_points_then_by_id():
    specs = {
        "b-skill": (units_of(D, D), dict(effect=4, verifiability=4, maintainability=4)),
        "a-skill": (units_of(D, D), dict(effect=4, verifiability=4, maintainability=4)),
    }
    _, order = ranked(specs)
    assert order == ["a-skill", "b-skill"]


def test_the_order_is_certain_only_when_the_ranges_do_not_overlap():
    specs = {
        "top": (units_of(D, D), dict(effect=5, verifiability=5, maintainability=5)),
        "second": (units_of(D, D), dict(effect=3, verifiability=3, maintainability=3)),
    }
    records, order = ranked(specs)  # unknown frequency: 80..100 and 60..80 touch at 80
    assert order == ["top", "second"]
    assert records["top"]["order_certain"] is True  # 80 >= 80
    close = {
        "top": (units_of(D, D), dict(effect=5, verifiability=5, maintainability=5)),
        "next": (units_of(D, D), dict(effect=4, verifiability=5, maintainability=5)),
    }
    records, _ = ranked(close)
    assert records["top"]["order_certain"] is False and records["next"]["order_certain"] is True


def test_a_stated_frequency_can_settle_the_order():
    specs = {
        "x": (units_of(D, D), dict(effect=4, verifiability=4, maintainability=4)),
        "y": (units_of(D, D), dict(effect=3, verifiability=4, maintainability=4)),
    }
    records, _ = ranked(specs)
    assert records["x"]["order_certain"] is False  # 70..90 against 66..86
    skills = [mine("x"), mine("y")]
    docs = [
        doc_for(s, specs[s["relative_path"]][0], **specs[s["relative_path"]][1]) for s in skills
    ]
    freq = {s["skill_id"]: 4 for s in skills}
    records, _ = classify(skills, docs, declared_skills=skills, frequencies=freq)
    assert records["x"]["order_certain"] is True  # 86 against 82


def test_not_ranked_entries_say_why():
    skills = {
        "plain": mine("plain"),
        "essay": mine("essay"),
        "held": mine("held", warnings=["hooks"]),
        "todo": mine("todo"),
        "gen": mine("gen", generated={"kind": "scriptfy"}),
        "review": mine("review"),
    }
    docs = [
        doc_for(skills["plain"]),
        doc_for(skills["essay"], units_of(J, J)),
        doc_for(skills["review"], units_of(J), claimed="A"),
    ]
    records, result = classify(
        [s for k, s in skills.items() if k != "gen"] + [skills["gen"]],
        docs, declared_skills=[s for k, s in skills.items() if k != "gen"],
    )  # fmt: skip
    assert records["plain"]["rank"] == 1 and records["plain"]["not_ranked_reason"] is None
    assert records["essay"]["not_ranked_reason"] == "type_c"
    assert records["held"]["not_ranked_reason"] == "held"
    assert records["todo"]["not_ranked_reason"] == "not_analyzed"
    assert records["gen"]["not_ranked_reason"] == "excluded"
    assert records["review"]["not_ranked_reason"] == "review_required"
    assert result["ranking"] == [skills["plain"]["skill_id"]]


def test_the_counts_add_up():
    skills = [mine("a"), mine("b"), mine("c")]
    records, result = classify(skills, [doc_for(skills[0])], declared_skills=skills[:2])
    assert result["counts"]["skills"] == 3
    assert result["counts"]["by_display_type"] == {"A": 1, "D": 1, "none": 1}
    assert result["counts"]["ranked"] == 1


# --- the techniques are carried to the result (AT-0203-17)


def test_the_result_lists_the_techniques_and_what_stays_with_the_ai():
    one = mine()
    units = [unit("u1"), unit("u2"), unit("u3", "judgment")]
    techniques = [technique(["u1", "u2"], "python"), technique(["u3"], "claude")]
    rec = classify([one], [doc_for(one, units, techniques=techniques)], declared_skills=[one])[0][
        "my-skill"
    ]
    assert rec["technical_type"] == "B"
    assert rec["analysis"]["units"] == {"total": 3, "deterministic": 2, "judgment": 1, "unclear": 0}
    assert rec["techniques"] == [
        {"technique": "python", "unit_ids": ["u1", "u2"]},
        {"technique": "claude", "unit_ids": ["u3"]},
    ]
    assert rec["remaining_ai_judgment"] == [{"unit_id": "u3", "note": "Write a polite reply."}]


def test_a_skill_without_an_accepted_analysis_has_no_techniques():
    one = mine()
    rec = classify([one], declared_skills=[one])[0]["my-skill"]
    assert rec["techniques"] == [] and rec["remaining_ai_judgment"] == []


def test_source_refs_are_not_copied_into_the_result():
    one = mine()
    rec = classify(
        [one],
        [doc_for(one, [unit(source_refs=[ref("SKILL.md", "very specific")])])],
        declared_skills=[one],
    )[0]["my-skill"]
    assert "very specific" not in repr(rec)


def test_a_stated_frequency_is_ranked_by_its_one_number_against_a_range_by_its_lowest():
    skills = [mine("known"), mine("unstated")]
    docs = [
        doc_for(
            skills[0], effect=4, verifiability=4, maintainability=4
        ),  # 70 without the frequency
        doc_for(
            skills[1], effect=5, verifiability=5, maintainability=5
        ),  # 80 without the frequency
    ]
    records, result = classify(
        skills, docs, declared_skills=skills, frequencies={skills[0]["skill_id"]: 5}
    )
    assert records["known"]["score"]["min"] == records["known"]["score"]["max"] == 90
    assert (records["unstated"]["score"]["min"], records["unstated"]["score"]["max"]) == (80, 100)
    assert [i.split("/")[1] for i in result["ranking"]] == ["known", "unstated"]  # 90 over 80
    assert records["known"]["order_certain"] is False  # 90 < 100: the other may still be higher


# --- what the user is shown is escaped (AT-0203-18)


def test_the_table_escapes_control_characters_in_every_text_it_prints():
    from scriptfy import reporting

    evil = "bad\x1b[31m‮name"
    one = mine(evil)
    document = doc_for(one, label="x\x1b[2Jy", blockers=[blocker("environment", "d\x1b[0m‮")])
    document["units"][0]["source_refs"] = [ref("SKILL.md", "l")]
    _, result = classify([one], [document], declared_skills=[one])
    text = reporting.classification_table(result)
    assert "\x1b" not in text and "‮" not in text
    other = mine("other")
    pair = [doc_for(other, label="a\x1b[1m", effect=4), doc_for(other, label="b‮", effect=1)]
    _, result = classify([other], pair, declared_skills=[other])
    text = reporting.classification_table(result)
    assert "\x1b" not in text and "‮" not in text and "REVIEW" in text


def test_a_ranked_skill_with_control_characters_in_its_name_is_escaped_in_the_ranking():
    from scriptfy import reporting

    one = mine("bad\x1b[31m‮name")
    _, result = classify([one], [doc_for(one)], declared_skills=[one])
    assert result["ranking"] == [one["skill_id"]]
    text = reporting.classification_table(result)
    assert "Conversion ranking" in text
    assert "\x1b" not in text and "‮" not in text
