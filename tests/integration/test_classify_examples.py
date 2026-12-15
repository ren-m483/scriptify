"""AT-0203-03..06: the synthetic analyses in docs/examples/analysis/ stay valid and give the types.

The examples name their skill as ``personal:<ROOT>/<folder>`` because the root's ID depends on
where the folder is; the test puts the real ID in. Their ``source_hash`` is the real hash of the
frozen fixture, so they go stale (and this test fails) if a fixture ever changes.
"""

import json
from pathlib import Path

import pytest

from scriptfy import analysis
from tests.analysis_helpers import FIXTURE_DOCS, classify_args, write_doc
from tests.provenance_helpers import Layout, run_json
from tests.rights_helpers import declare_own

EXAMPLES = Path(__file__).resolve().parent.parent.parent / "docs" / "examples" / "analysis"
EXPECTED = {
    "csv-sales-summary": "A",
    "file-inventory": "A",
    "inquiry-triage": "B",
    "essay-feedback": "C",
}


def test_the_expected_types_are_the_ones_the_frozen_catalog_gives():
    from tests import fixturelib

    catalog = {
        s["name"]: s["expected"]["technical_type"] for s in fixturelib.load_catalog()["skills"]
    }
    assert {name: catalog[name] for name in EXPECTED} == EXPECTED


def test_every_fixture_has_an_example_and_nothing_else_is_there():
    assert sorted(p.stem for p in EXAMPLES.glob("*.json")) == sorted(FIXTURE_DOCS)


@pytest.mark.parametrize("rel", sorted(EXPECTED))
def test_an_example_is_a_valid_analysis_with_the_current_hash(tmp_path, rel):
    layout = Layout(tmp_path)
    document = analysis.read_file(EXAMPLES / f"{rel}.json")
    assert document["skill_id"] == f"personal:<ROOT>/{rel}"
    found = [s for s in layout.scan()["skills"] if s["relative_path"] == rel]
    assert [s["content_hash"] for s in found] == [document["source_hash"]]
    analysis.check_files(document, found[0]["files"])


@pytest.mark.parametrize("rel", sorted(EXPECTED))
def test_an_example_gives_the_type_the_catalog_expects(capsys, tmp_path, rel):
    layout = Layout(tmp_path)
    skill_id = declare_own(layout, "personal", rel)
    document = json.loads((EXAMPLES / f"{rel}.json").read_text(encoding="utf-8"))
    document["skill_id"] = skill_id
    path = write_doc(tmp_path, document)
    code, data, err = run_json(capsys, *classify_args(layout, "--analysis", str(path)))
    assert code == 0, err
    (rec,) = [s for s in data["skills"] if s["skill_id"] == skill_id]
    assert rec["technical_type"] == rec["display_type"] == EXPECTED[rel]
    assert rec["analysis"]["flags"] == []  # the example's own claim matches what its units show
