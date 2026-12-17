# ruff: noqa: E501
"""AT-0304-01, 16..19: ``convert env``, ``convert run`` and ``approve --operation validate``.

Tests without the ``docker`` marker use a fake ``docker`` program (``tests/fake_docker.py``)
that runs nothing; the ones with the marker use the real Docker Desktop and the pinned image.
In both, an approval is recorded by a helper that stands in for the person at the terminal
(the terminal dialog itself is tested apart, with a real pseudo-terminal): it is a test
record, not anyone's approval.
"""

import json

import pytest

from scriptfy import approvals, plan, staging
from tests.fake_docker import FakeDocker
from tests.provenance_helpers import run_command, run_in_terminal, run_json
from tests.rights_helpers import approve_args
from tests.staging_helpers import CANDIDATE_SOURCE, Stage, write

real_docker = pytest.mark.docker
RUN = "scripts/run.py"
SOURCE = (CANDIDATE_SOURCE / RUN).read_text(encoding="utf-8")
KIB16 = 16 * 1024


@pytest.fixture
def stage(tmp_path) -> Stage:
    s = Stage(tmp_path)
    s.freeze()
    s.install()
    return s


def seal(stage: Stage) -> str:
    record = stage.frozen_record()
    staging.seal(stage.folder, record, [])
    report = staging.inspect(stage.folder, record, [])
    assert report["sealed"] and report["problems_total"] == 0
    return report["candidate_hash"]


def grant(stage: Stage, candidate: str, **kw) -> dict:
    return stage.grant(stage.digest, operation="validate", candidate_hash=candidate, **kw)


def records(stage: Stage, kind: str, operation: str) -> list[dict]:
    return [
        r
        for r in approvals.read(stage.layout.state).records
        if r["kind"] == kind and r["operation"] == operation
    ]


def used(stage: Stage) -> int:
    return len(
        [
            r
            for r in approvals.read(stage.layout.state).records
            if r["kind"] == "consumption" and r["operation"] == "validate"
        ]
    )


@pytest.fixture
def fake(tmp_path, monkeypatch):
    def make(**config) -> FakeDocker:
        made = FakeDocker(tmp_path / "bin", **config)
        monkeypatch.setenv("PATH", str(made.folder))
        return made

    return make


@pytest.fixture
def no_docker(tmp_path, monkeypatch):
    empty = tmp_path / "nothing"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))


def run(capsys, stage: Stage, *extra: str):
    return run_json(capsys, *stage.convert_args("run", *extra))


# --- AT-0304-01: convert env


def test_convert_env_without_docker_is_blocked_with_exit_5(capsys, tmp_path, no_docker):
    code, data, _ = run_json(capsys, "convert", "env", "--state-dir", str(tmp_path / "state"))
    assert code == 5 and data["ready"] is False and data["host_execution"] is False
    assert data["blocked"] == ["docker was not found"]
    assert not (tmp_path / "state" / "runs").exists() or not list(
        (tmp_path / "state" / "runs").iterdir()
    )


def test_convert_env_text_says_blocked_and_never_a_host_run(capsys, tmp_path, no_docker):
    code, out, err = run_command(capsys, "convert", "env", "--state-dir", str(tmp_path / "s"))
    assert code == 5 and "BLOCKED" in out and "never runs a candidate on this computer" in out
    assert "Traceback" not in err and len(out.encode()) < KIB16


def test_convert_env_is_ready_with_a_good_measurement(capsys, tmp_path, fake):
    import tests.unit.test_runner as unit

    fake(stdout=json.dumps(unit.GOOD_PROBE))
    code, data, _ = run_json(capsys, "convert", "env", "--state-dir", str(tmp_path / "s"))
    assert code == 0 and data["ready"] is True and len(data["limits"]) == 5


@real_docker
def test_convert_env_on_the_real_docker_is_ready(capsys, tmp_path):
    code, out, _ = run_command(capsys, "convert", "env", "--state-dir", str(tmp_path / "s"))
    assert code == 0, out
    assert "READY" in out and "isolated container" in out


# --- the gates before anything runs


def test_without_a_staging_folder_the_run_is_an_input_error(capsys, tmp_path, no_docker):
    s = Stage(tmp_path)
    s.freeze()
    code, _, err = run_command(capsys, *s.convert_args("run"))
    assert code == 2 and "no staging folder" in err


def test_an_unsealed_candidate_stops_with_exit_4_and_runs_nothing(capsys, stage, fake):
    docker = fake()
    code, data, _ = run(capsys, stage)
    assert code == 4 and data["stopped"]["code"] == "candidate_not_ready"
    assert data["executed"] is False and data["approval"] == {"consumed": False}
    assert "run" not in docker.subcommands()


def test_a_candidate_with_problems_stops_with_exit_4(capsys, stage, fake):
    seal(stage)
    write(stage.folder, RUN, "import os\nos.system('echo hi')\n")  # not sealed any more
    docker = fake()
    code, data, _ = run(capsys, stage)
    assert code == 4 and data["stopped"]["code"] == "candidate_not_ready"
    assert "run" not in docker.subcommands() and used(stage) == 0


def test_without_an_approval_the_run_is_refused_with_the_command_to_type(capsys, stage, fake):
    candidate = seal(stage)
    docker = fake()
    code, data, _ = run(capsys, stage)
    # (the plan approval the freeze used is in the ledger: it is for another operation)
    assert code == 3 and data["stopped"]["code"] == "approval_for_other_operation"
    steps = " ".join(data["next_steps"])
    assert "--operation validate" in steps and f"--candidate-hash {candidate}" in steps
    assert docker.subcommands() == [] and used(stage) == 0 and data["host_execution"] is False


@pytest.mark.parametrize(
    ("make", "code"),
    [
        (lambda s, c: s.grant(s.digest, operation="convert"), "approval_for_other_operation"),
        (lambda s, c: grant(s, "sha256:" + "0" * 64), "candidate_changed"),
        (lambda s, c: grant(s, c, minutes=1, ago=10), "approval_expired"),
        (
            lambda s, c: s.grant("sha256:" + "1" * 64, operation="validate", candidate_hash=c),
            "plan_changed",
        ),
    ],
    ids=["other-operation", "other-candidate", "expired", "other-plan"],
)
def test_an_approval_for_something_else_does_not_start_a_run(capsys, stage, fake, make, code):
    candidate = seal(stage)
    make(stage, candidate)
    docker = fake()
    got, data, _ = run(capsys, stage)
    assert got == 3 and data["stopped"]["code"] == code
    assert docker.subcommands() == [] and used(stage) == 0


def test_a_candidate_changed_after_it_was_approved_does_not_run(capsys, stage, fake):
    candidate = seal(stage)
    grant(stage, candidate)
    write(stage.folder, RUN, SOURCE + "\n# changed after the approval\n")
    docker = fake()
    code, data, _ = run(capsys, stage)
    assert code == 4 and data["stopped"]["code"] == "candidate_not_ready"
    assert docker.subcommands() == [] and used(stage) == 0


def test_without_docker_the_run_is_blocked_and_the_approval_is_not_used(capsys, stage, no_docker):
    candidate = seal(stage)
    grant(stage, candidate)
    code, data, _ = run(capsys, stage)
    assert code == 5 and data["stopped"]["code"] == "environment_blocked"
    assert data["approval"] == {"consumed": False} and data["executed"] is False
    assert data["host_execution"] is False and used(stage) == 0


def test_the_blocked_run_leaves_the_approval_usable_once_docker_is_back(
    capsys, stage, fake, monkeypatch
):
    import tests.unit.test_runner as unit

    candidate = seal(stage)
    grant(stage, candidate)
    fake(daemon=False)
    assert run(capsys, stage)[0] == 5 and used(stage) == 0
    docker = fake(stdout=json.dumps(unit.GOOD_PROBE))
    code, data, _ = run(capsys, stage)
    # the fake runs nothing, so the cases fail; what matters is that the approval was still there
    assert data["approval"] == {"consumed": True} and used(stage) == 1 and code in (4, 7)
    assert data["executed"] is True and "run" in docker.subcommands()


def test_a_plan_the_runner_cannot_judge_stops_with_exit_8(capsys, tmp_path, no_docker):
    s = Stage(tmp_path)
    s.document["contract"]["allowed_domains"] = ["example.com"]
    s.rewrite(s.document)
    s.freeze()
    code, data, _ = run_json(capsys, *s.convert_args("run"))
    assert code == 8 and data["stopped"]["code"] == "plan_unsupported"
    assert "network" in data["stopped"]["message"] and data["executed"] is False


def test_a_changed_case_file_stops_the_run_with_exit_6(capsys, stage, fake):
    candidate = seal(stage)
    grant(stage, candidate)
    victim = stage.cases / "csv-01-normal" / "input.csv"
    victim.write_text(victim.read_text() + "tampered\n")
    docker = fake()
    code, _, err = run_command(capsys, *stage.convert_args("run"))
    assert code == 6 and "changed" in err and used(stage) == 0 and docker.subcommands() == []


def test_a_candidate_or_case_that_cannot_be_read_at_run_time_stops_with_exit_6_and_keeps_the_approval(
    capsys, stage, fake, monkeypatch
):
    from scriptfy import isolated_run

    grant(stage, seal(stage))
    docker = fake()

    def refuse(*_args, **_kwargs):
        raise isolated_run.CandidateError("a case file no longer matches the frozen plan")

    monkeypatch.setattr(isolated_run, "load_cases", refuse)
    code, data, _ = run(capsys, stage)
    assert (
        code == 6
        and data["stopped"]["code"] == "changed"
        and "nothing was run" in data["stopped"]["message"]
    )
    assert used(stage) == 0 and docker.subcommands() == []


def test_a_staging_folder_that_is_a_link_is_not_followed(capsys, stage, no_docker):
    seal(stage)
    elsewhere = stage.layout.state / "elsewhere"
    stage.folder.rename(elsewhere)
    stage.folder.symlink_to(elsewhere)
    code, _, err = run_command(capsys, *stage.convert_args("run"))
    assert code == 2 and "no staging folder" in err


def test_a_used_approval_is_not_a_second_run_even_if_the_first_run_failed(capsys, stage, fake):
    """(fake docker: the cases fail, but the approval was used once and cannot be used again)"""
    import tests.unit.test_runner as unit

    grant(stage, seal(stage))
    fake(stdout=json.dumps(unit.GOOD_PROBE))
    first, _, _ = run(capsys, stage)
    second, data, _ = run(capsys, stage)
    assert first in (4, 7) and second == 3 and data["stopped"]["code"] == "approval_used"
    assert used(stage) == 1


@pytest.mark.parametrize(
    "outcome",
    [
        {"allowed": False, "reason": "approval_used", "consumed": False},
        {"allowed": True, "reason": None, "consumed": False},
    ],
    ids=["refused-at-the-last-moment", "allowed-but-not-used-up"],
)
def test_if_the_approval_cannot_be_used_up_at_the_last_moment_nothing_runs(
    capsys, stage, fake, monkeypatch, outcome
):
    """Two runs racing for one approval: the one that did not get it must not run."""
    import tests.unit.test_runner as unit
    from scriptfy import policy

    grant(stage, seal(stage))
    docker = fake(stdout=json.dumps(unit.GOOD_PROBE))
    monkeypatch.setattr(policy, "consume", lambda *a, **k: outcome)
    code, data, _ = run(capsys, stage)
    assert code == 3 and data["executed"] is False and data["approval"] == {"consumed": False}
    cases_started = [
        c for c in docker.calls() if c["args"][0] == "run" and "/work/probe.py" not in c["args"]
    ]
    assert cases_started == []


# --- the real run


@real_docker
def test_the_first_candidate_runs_and_passes_all_eight_cases(capsys, stage):
    candidate = seal(stage)
    grant(stage, candidate)
    tree = stage.original_tree()
    code, data, err = run(capsys, stage)
    assert code == 0, (data, err)
    assert data["passed"] is True and data["k02"]["result"] == "pass"
    assert data["k02"]["cases_passed"] == 8 and data["host_execution"] is False
    assert data["candidate_hash"] == candidate and data["approval"] == {"consumed": True}
    assert [c["passed"] for c in data["cases"]] == [True] * 8
    assert used(stage) == 1 and stage.original_tree() == tree
    assert staging.inspect(stage.folder, stage.frozen_record(), [])["sealed"] is True
    assert len(json.dumps(data).encode()) <= KIB16


@real_docker
def test_the_text_report_is_short_and_says_what_a_pass_does_not_show(capsys, stage):
    grant(stage, seal(stage))
    code, out, _ = run_command(capsys, *stage.convert_args("run"))
    assert code == 0 and len(out.encode()) < KIB16
    assert "PASS: 8 of 8" in out and "K02" in out and "host execution: no" in out
    assert "A pass is not a finding" in out and "csv-06-independent-normal" in out


@real_docker
def test_the_approval_is_used_once(capsys, stage):
    grant(stage, seal(stage))
    assert run(capsys, stage)[0] == 0
    code, data, _ = run(capsys, stage)
    assert code == 3 and data["stopped"]["code"] == "approval_used" and used(stage) == 1


@real_docker
def test_a_candidate_that_is_wrong_fails_with_exit_4_and_the_reason(capsys, stage):
    write(stage.folder, RUN, SOURCE.replace("quantity_all += count", "quantity_all += count + 1"))
    grant(stage, seal(stage))
    code, data, _ = run(capsys, stage)
    assert code == 4 and data["passed"] is False and data["k02"]["result"] == "fail"
    failed = [c for c in data["cases"] if not c["passed"]]
    assert failed and all(f["failures"][0]["code"] == "result_differs" for f in failed)
    assert used(stage) == 1 and data["host_execution"] is False


@real_docker
def test_what_the_candidate_prints_is_escaped_and_redacted_in_the_report(capsys, stage):
    noisy = SOURCE.replace(
        "def main(argv",
        "sys.stderr.write('\\x1b[31mRED\\x1b[0m ghp_' + 'a' * 36 + ' /Us' + 'ers/someone/x\\n')\n\n\n"
        "def main(argv",
    )
    write(stage.folder, RUN, noisy)
    grant(stage, seal(stage))
    code, out, _ = run_command(capsys, *stage.convert_args("run"))
    assert code == 0 and "\x1b" not in out and "ghp_" not in out and "/Users/someone" not in out
    assert "[hidden]" in out and "standard error (untrusted)" in out


@real_docker
def test_a_candidate_that_never_stops_is_reported_as_a_failure_not_a_hang(capsys, tmp_path):
    s = Stage(tmp_path)
    s.freeze()
    folder = s.install()
    write(
        folder,
        RUN,
        SOURCE.replace("def main(argv", "import time\ntime.sleep(60)\n\n\ndef main(argv"),
    )
    manifest = s.fresh_manifest()
    manifest["runtime"]["timeout_seconds"] = 1  # the manifest's own limit is the one that is used
    staging_manifest = manifest
    from tests.staging_helpers import put_manifest

    put_manifest(folder, staging_manifest)
    grant(s, seal(s))
    code, data, _ = run(capsys, s)
    assert code == 4 and data["k02"]["result"] == "fail"
    assert {f["code"] for c in data["cases"] for f in c["failures"]} == {"timeout"}
    assert sum(c["seconds"] for c in data["cases"]) < 8 * 5


# --- approve --operation validate


def approve(stage: Stage, *extra: str):
    return approve_args(stage.layout, stage.skill_id, "validate", *extra)


def test_the_validate_approval_needs_the_plan_and_the_candidate_hash(capsys, stage):
    candidate = seal(stage)
    plan_path = str(stage.plan_path)
    for extra in (["--plan", plan_path], ["--candidate-hash", candidate], []):
        code, _, err = run_command(capsys, *approve(stage, *extra))
        assert code == 2 and "nothing was recorded" in err, extra
    code, _, err = run_command(
        capsys, *approve(stage, "--plan", plan_path, "--candidate-hash", "xyz")
    )
    assert code == 2 and "sha256:" in err
    code, _, err = run_command(
        capsys,
        *approve_args(
            stage.layout, stage.skill_id, "plan", "--plan", plan_path, "--candidate-hash", candidate
        ),
    )
    assert code == 2 and "only with --operation validate" in err
    assert not records(stage, "approval", "validate")


def test_the_validate_approval_cannot_be_given_without_a_terminal(capsys, stage):
    args = approve(stage, "--plan", str(stage.plan_path), "--candidate-hash", seal(stage))
    code, _, err = run_command(capsys, *args)
    assert code == 3 and "no_terminal" in err and not records(stage, "approval", "validate")


def test_the_validate_dialog_names_the_candidate_and_the_container_and_records_both_hashes(stage):
    candidate = seal(stage)
    args = approve(stage, "--plan", str(stage.plan_path), "--candidate-hash", candidate)
    code, terminal, _, err = run_in_terminal(args, ["validate"])
    assert code == 0, err
    assert candidate in terminal and stage.digest in terminal
    assert "container" in terminal and "Type validate" in terminal
    (record,) = records(stage, "approval", "validate")
    assert record["candidate_hash"] == candidate
    assert record["plan_hash"] == plan.plan_hash(stage.document)


@pytest.mark.parametrize("answer", ["", "plan", "convert", "yes", "VALIDATE"])
def test_any_other_answer_records_nothing(stage, answer):
    args = approve(stage, "--plan", str(stage.plan_path), "--candidate-hash", seal(stage))
    code, _, _, _ = run_in_terminal(args, [answer])
    assert code == 3 and not records(stage, "approval", "validate")


def test_a_candidate_run_needs_its_own_approval_a_convert_approval_is_not_enough(
    capsys, stage, fake
):
    seal(stage)
    stage.grant_convert()
    docker = fake()
    code, data, _ = run(capsys, stage)
    assert code == 3 and data["stopped"]["code"] == "approval_for_other_operation"
    assert docker.subcommands() == []
