"""AT-0203-01, 02, 17: the analysis document is validated before anything is derived from it.

See docs/evidence/STEP-02-03/acceptance.md. The document is data from an AI: every defect is
refused with the place of the defect, and nothing in it can state a right, a frequency or a type.
"""

import copy
import json
import os

import pytest

from scriptfy import analysis
from tests.analysis_helpers import blocker, changed, doc, raw, scores, technique, unit


def rejects(document, *words: str):
    """``parse`` refuses ``document``; the message names each of ``words``."""
    data = document if isinstance(document, bytes) else raw(document)
    with pytest.raises(analysis.AnalysisError) as caught:
        analysis.parse(data)
    for word in words:
        assert word in str(caught.value), str(caught.value)


def test_a_valid_document_is_accepted_and_returned_unchanged():
    document = doc([unit("u1"), unit("u2", "judgment")])
    assert analysis.parse(raw(document)) == document


@pytest.mark.parametrize("count", [1, 40])
def test_the_number_of_units_may_be_one_to_forty(count):
    assert analysis.parse(raw(doc([unit(f"u{i}") for i in range(1, count + 1)])))


@pytest.mark.parametrize("count", [0, 41])
def test_zero_or_too_many_units_are_refused(count):
    rejects(doc([unit(f"u{i}") for i in range(1, count + 1)], techniques=[]), "units")


# --- the shape


@pytest.mark.parametrize(
    "data",
    [b"", b"not json", b"[]", b"1", b"null", b'{"a": 1,}', b"\xff\xfe{}", b'{"a": NaN}'],
    ids=["empty", "text", "list", "number", "null", "trailing-comma", "not-utf8", "nan"],
)
def test_unreadable_documents_are_refused(data):
    rejects(data)


def test_duplicate_keys_are_refused():
    text = (
        raw(doc())
        .decode()
        .replace('"schema_version": 1', '"schema_version": 1, "schema_version": 1')
    )
    rejects(text.encode(), "duplicate")


def test_a_document_over_64_kib_is_refused():
    big = doc()
    big["units"][0]["purpose"] = "x" * 300
    padded = json.dumps(big) + " " * analysis.MAX_BYTES
    rejects(padded.encode(), "64 KiB")


def test_the_top_level_keys_are_exactly_the_documented_ones():
    document = doc()
    for key in list(document):
        rejects({k: v for k, v in document.items() if k != key}, key)
    rejects(changed(document, extra=1), "extra")


@pytest.mark.parametrize("version", [0, 2, "1", True, None])
def test_only_schema_version_one_is_accepted(version):
    rejects(changed(doc(), schema_version=version), "schema_version")


@pytest.mark.parametrize(
    "source_hash",
    ["", "sha256:abc", "SHA256:" + "a" * 64, "sha256:" + "A" * 64, "sha256:" + "g" * 64, 5],
)
def test_the_source_hash_must_be_a_sha256(source_hash):
    rejects(changed(doc(), source_hash=source_hash), "source_hash")


def test_the_analyst_is_an_llm_or_a_human_with_a_short_label():
    rejects(doc(kind="robot"), "analyst")
    rejects(doc(label=""), "analyst")
    rejects(doc(label="x" * 65), "analyst")
    assert analysis.parse(raw(doc(kind="human", label="x" * 64)))
    rejects(changed(doc(), analyst={"kind": "llm", "label": "a", "model": "b"}), "analyst")


@pytest.mark.parametrize("claimed", ["D", "a", "", None, 1, "AB"])
def test_the_claimed_type_is_a_b_or_c(claimed):
    rejects(changed(doc(), claimed_type=claimed), "claimed_type")


# --- units


def test_unit_ids_are_u_and_a_number_and_not_repeated():
    rejects(doc([unit("u1"), unit("u1")], techniques=[technique(["u1"])]), "u1")
    for bad in ["x1", "u", "u001", "U1", "u1 ", "u100"]:
        rejects(doc([unit(bad)], techniques=[technique([bad])]), "unit_id")


@pytest.mark.parametrize("key", ["title", "purpose", "verification"])
def test_the_text_of_a_unit_is_one_to_a_limit_of_characters(key):
    limit = {"title": 80, "purpose": 300, "verification": 200}[key]
    for value in ["", "x" * (limit + 1), 5, None]:
        rejects(doc([unit(**{key: value})], techniques=[technique(["u1"])]), key)
    assert analysis.parse(raw(doc([unit(**{key: "x" * limit})], techniques=[technique(["u1"])])))


@pytest.mark.parametrize(
    "key",
    ["inputs", "outputs", "conditions", "exceptions", "external_dependencies", "side_effects"],
)
def test_the_lists_of_a_unit_hold_ten_short_strings(key):
    one = doc([unit(**{key: ["x"] * 10})], techniques=[technique(["u1"])])
    assert analysis.parse(raw(one))
    for value in [["x"] * 11, ["x" * 201], [""], [1], "x", None]:
        rejects(doc([unit(**{key: value})], techniques=[technique(["u1"])]), key)


def test_the_determinism_of_a_unit_is_one_of_three_words():
    for bad in ["yes", "partial", "", None, True, "Deterministic"]:
        rejects(doc([unit(determinism=bad)], techniques=[technique(["u1"])]), "determinism")


def test_a_judgment_unit_says_what_judgment_stays_with_the_ai():
    judged = unit("u1", "judgment")
    rejects(
        doc([{**judged, "judgment_note": None}], techniques=[technique(["u1"], "claude")]),
        "judgment_note",
    )
    rejects(
        doc([{**judged, "judgment_note": ""}], techniques=[technique(["u1"], "claude")]),
        "judgment_note",
    )
    rejects(
        doc([unit("u1", judgment_note="not needed")], techniques=[technique(["u1"])]),
        "judgment_note",
    )


def test_an_unclear_unit_needs_no_note_and_is_not_deterministic():
    one = doc([unit("u1", "unclear")], techniques=[technique(["u1"], "claude")])
    assert analysis.parse(raw(one))


def test_a_unit_has_one_to_five_references_to_its_source():
    one = {"file": "SKILL.md", "locator": "x"}
    for refs in [[], [one] * 6, [{"file": "SKILL.md"}], [{"file": "", "locator": "x"}],
                 [{"file": "SKILL.md", "locator": "x" * 81}], ["SKILL.md"], None]:  # fmt: skip
        rejects(doc([unit(source_refs=refs)], techniques=[technique(["u1"])]), "source_refs")


@pytest.mark.parametrize("file", ["/etc/passwd", "../x", "a/../b", "a//b", "./a", "a\\b", "a/"])
def test_a_reference_names_a_relative_path_inside_the_skill(file):
    refs = [{"file": file, "locator": "x"}]
    rejects(doc([unit(source_refs=refs)], techniques=[technique(["u1"])]), "source_refs")


def test_a_unit_has_exactly_the_documented_keys():
    one = unit()
    for key in list(one):
        rejects(
            doc([{k: v for k, v in one.items() if k != key}], techniques=[technique(["u1"])]), key
        )
    rejects(doc([{**one, "rank": 1}], techniques=[technique(["u1"])]), "rank")


# --- text that cannot be shown safely


@pytest.mark.parametrize(
    "bad",
    ["a\x00b", "a\x1bb", "a\nb", "a\tb", "a\x7fb", "a‮b", "a​b", "a⁦b", "a\x85b"],
    ids=["nul", "esc", "newline", "tab", "del", "rlo", "zwsp", "isolate", "nel"],
)
def test_control_and_format_characters_are_refused_in_every_text(bad):
    rejects(doc([unit(title=bad)], techniques=[technique(["u1"])]), "title")
    rejects(doc([unit(inputs=[bad])], techniques=[technique(["u1"])]), "inputs")
    rejects(doc(label=bad), "analyst")
    rejects(
        changed(doc(), scores={**scores(), "effect": {"value": 1, "rationale": bad}}), "rationale"
    )
    rejects(doc(blockers=[blocker(detail=bad)]), "detail")
    rejects(doc(techniques=[technique(["u1", "u2"], rationale=bad)]), "rationale")


def test_ordinary_unicode_text_is_accepted():
    text = "売上のCSVを読む — ä é ñ 日本語 😀"
    assert analysis.parse(
        raw(doc([unit(title="手順 1", purpose=text)], techniques=[technique(["u1"])]))
    )


# --- techniques


def test_every_unit_appears_in_exactly_one_technique():
    two = [unit("u1"), unit("u2")]
    rejects(doc(two, techniques=[technique(["u1"])]), "u2")
    rejects(doc(two, techniques=[technique(["u1"]), technique(["u1", "u2"])]), "u1")
    rejects(doc(two, techniques=[technique(["u1", "u2", "u3"])]), "u3")
    rejects(doc(two, techniques=[technique([])]), "unit_ids")
    rejects(doc(two, techniques=[]), "techniques")


def test_the_technique_is_one_of_the_documented_names():
    for bad in ["bash", "node", "", "Python", None, 1]:
        rejects(doc([unit()], techniques=[technique(["u1"], bad)]), "technique")
    for good in ["python", "posix_sh", "playwright", "reuse_existing", "claude"]:
        assert analysis.parse(raw(doc([unit()], techniques=[technique(["u1"], good)])))


@pytest.mark.parametrize("determinism", ["judgment", "unclear"])
@pytest.mark.parametrize("name", ["python", "posix_sh", "playwright", "reuse_existing"])
def test_judgment_stays_with_claude_and_is_never_turned_into_code(determinism, name):
    rejects(doc([unit("u1", determinism)], techniques=[technique(["u1"], name)]), "u1", "claude")


def test_a_group_of_units_shares_one_technique():
    mixed = [unit("u1"), unit("u2", "judgment")]
    rejects(doc(mixed, techniques=[technique(["u1", "u2"], "python")]), "u2")
    assert analysis.parse(raw(doc(mixed, techniques=[technique(["u1", "u2"], "claude")])))


# --- scores


@pytest.mark.parametrize("value", [-1, 6, 2.5, "3", True, False, None, float("inf")])
def test_a_score_is_a_whole_number_from_zero_to_five(value):
    bad = {"value": value, "rationale": "r"}
    rejects(changed(doc(), scores={**scores(), "effect": bad}), "effect")


@pytest.mark.parametrize("value", [0, 1, 2, 3, 4, 5])
def test_every_whole_number_from_zero_to_five_is_accepted(value):
    assert analysis.parse(raw(doc(effect=value, verifiability=value, maintainability=value)))


def test_a_score_needs_its_rationale():
    for bad in ["", None, 5, "x" * 301]:
        rejects(
            changed(doc(), scores={**scores(), "effect": {"value": 1, "rationale": bad}}),
            "rationale",
        )


def test_only_effect_verifiability_and_maintainability_are_scored_by_the_analyst():
    full = scores()
    rejects(changed(doc(), scores={k: v for k, v in full.items() if k != "effect"}), "effect")
    for extra in ["frequency", "determinism", "total"]:
        rejects(changed(doc(), scores={**full, extra: {"value": 5, "rationale": "r"}}), extra)


# --- what the analyst may not say (AT-0203-02)


@pytest.mark.parametrize(
    "key",
    ["frequency", "determinism", "technical_type", "eligibility", "display_type", "rights",
     "rank", "score", "approved", "origin", "approval"],
)  # fmt: skip
def test_the_analyst_cannot_state_what_scriptfy_decides(key):
    rejects(changed(doc(), **{key: "A"}), key)
    inside = doc()
    inside["units"][0][key] = 5
    rejects(inside, key)


def test_frequency_is_the_users_to_state_and_the_message_says_so():
    rejects(changed(doc(), frequency=5), "frequency", "user")


def test_blockers_are_safety_environment_or_spec_unclear_and_never_rights():
    for good in ["safety", "environment", "spec_unclear"]:
        assert analysis.parse(raw(doc(blockers=[blocker(good)])))
    for bad in ["rights", "license", "", None, "Safety", 1]:
        rejects(doc(blockers=[blocker(bad)]), "category")
    rejects(doc(blockers=[blocker()] * 11), "blockers")
    rejects(doc(blockers=[{"category": "safety"}]), "detail")
    rejects(doc(blockers=[{**blocker(), "extra": 1}]), "extra")


def test_a_blocker_may_omit_its_references_but_not_make_them_up():
    plain = {"category": "safety", "detail": "Runs a command."}
    assert analysis.parse(raw(doc(blockers=[plain])))
    rejects(
        doc(blockers=[{**plain, "source_refs": [{"file": "../x", "locator": "y"}]}]), "source_refs"
    )


# --- references are checked against the skill's own file list


def test_references_must_name_files_the_scan_found():
    refs = [{"file": "SKILL.md", "locator": "x"}, {"file": "docs/a.md", "locator": "y"}]
    document = doc([unit(source_refs=refs)], techniques=[technique(["u1"])])
    analysis.check_files(document, ["SKILL.md", "docs/a.md"])
    with pytest.raises(analysis.AnalysisError, match="docs/a.md"):
        analysis.check_files(document, ["SKILL.md"])


def test_a_blockers_references_are_checked_too():
    document = doc(blockers=[{**blocker(), "source_refs": [{"file": "other.md", "locator": "y"}]}])
    with pytest.raises(analysis.AnalysisError, match="other.md"):
        analysis.check_files(document, ["SKILL.md"])


# --- reading the file


def test_a_file_is_read_and_parsed(tmp_path):
    path = tmp_path / "a.json"
    path.write_bytes(raw(doc()))
    assert analysis.read_file(path) == doc()


def test_a_missing_file_a_folder_and_a_symlink_are_refused(tmp_path):
    with pytest.raises(analysis.AnalysisError, match="read"):
        analysis.read_file(tmp_path / "none.json")
    with pytest.raises(analysis.AnalysisError):
        analysis.read_file(tmp_path)
    real = tmp_path / "real.json"
    real.write_bytes(raw(doc()))
    link = tmp_path / "link.json"
    link.symlink_to(real)
    with pytest.raises(analysis.AnalysisError, match="link"):
        analysis.read_file(link)


def test_a_special_file_is_refused_without_blocking(tmp_path):
    fifo = tmp_path / "fifo.json"
    os.mkfifo(fifo)
    with pytest.raises(analysis.AnalysisError):
        analysis.read_file(fifo)


def test_a_file_over_the_limit_is_refused_before_it_is_parsed(tmp_path):
    big = tmp_path / "big.json"
    big.write_bytes(b" " * (analysis.MAX_BYTES + 1))
    with pytest.raises(analysis.AnalysisError, match="64 KiB"):
        analysis.read_file(big)


def test_the_document_is_not_changed_by_validation():
    document = doc([unit("u1"), unit("u2", "judgment")])
    before = copy.deepcopy(document)
    analysis.parse(raw(document))
    assert document == before
