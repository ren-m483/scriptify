"""AT-0304-18, 20: what ``isolated_run`` refuses before any container exists (no Docker needed)."""

import copy

import pytest

from scriptfy import isolated_run, staging
from tests.staging_helpers import Stage


@pytest.fixture
def sealed(tmp_path):
    stage = Stage(tmp_path)
    stage.freeze()
    stage.install()
    record = stage.frozen_record()
    staging.seal(stage.folder, record, [])
    report = staging.inspect(stage.folder, record, [])
    assert report["sealed"] and report["problems_total"] == 0
    return stage, record, report


def test_the_sealed_candidate_is_read_exactly(sealed):
    stage, _, report = sealed
    files, manifest = isolated_run.read_candidate(stage.folder, report)
    assert set(files) == {e["path"] for e in report["files"]} and manifest["runtime"]["entry"]


def test_a_per_file_hash_that_does_not_match_the_file_stops_the_run(sealed):
    stage, _, report = sealed
    wrong = copy.deepcopy(report)
    wrong["files"][0]["sha256"] = "sha256:" + "0" * 64
    with pytest.raises(isolated_run.CandidateError, match="changed while"):
        isolated_run.read_candidate(stage.folder, wrong)


def test_a_file_count_that_does_not_match_stops_the_run(sealed):
    stage, _, report = sealed
    wrong = copy.deepcopy(report)
    wrong["files_total"] += 1
    with pytest.raises(isolated_run.CandidateError, match="more files"):
        isolated_run.read_candidate(stage.folder, wrong)


def test_a_candidate_hash_that_does_not_match_stops_the_run(sealed):
    stage, _, report = sealed
    wrong = copy.deepcopy(report)
    wrong["candidate_hash"] = "sha256:" + "1" * 64
    with pytest.raises(isolated_run.CandidateError, match="sealed value"):
        isolated_run.read_candidate(stage.folder, wrong)


@pytest.mark.parametrize("flag", ["sealed", "problems_total"])
def test_a_candidate_that_is_not_sealed_or_has_problems_is_not_read(sealed, flag):
    stage, _, report = sealed
    wrong = copy.deepcopy(report)
    wrong[flag] = False if flag == "sealed" else 1
    with pytest.raises(isolated_run.CandidateError):
        isolated_run.read_candidate(stage.folder, wrong)


def test_k02_needs_exactly_the_frozen_number_of_passed_cases():
    ok = {"passed": True, "not_run": False}
    assert isolated_run.summary([ok] * 9, 8)["result"] != "pass"
    assert isolated_run.summary([ok] * 8, 8)["result"] == "pass"


def test_k02_is_not_a_pass_when_there_are_more_results_than_frozen_cases():
    ok = {"passed": True, "not_run": False}
    bad = {"passed": False, "not_run": False}
    assert isolated_run.summary([ok] * 8 + [bad], 8)["result"] == "fail"
