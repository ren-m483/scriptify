"""AT-0407-08: the direct-argument candidate in a container (no model is used).

The program is given ``--csv /in/<name>``; nothing else is in ``/in`` (no request file). Every run
is in a container (``runner.execute``): not root, read-only, no network, limits.
"""

import json

import pytest

from scriptfy import isolated_run, runner, staging
from tests.direct_helpers import DirectStage
from tests.docker_helpers import client_env

pytestmark = pytest.mark.docker

LIMIT = 4096


@pytest.fixture(scope="module")
def sealed(tmp_path_factory):
    stage = DirectStage(tmp_path_factory.mktemp("direct"))
    stage.freeze()
    stage.install()
    record = stage.frozen_record()
    staging.seal(stage.folder, record, [])
    report = staging.inspect(stage.folder, record, [])
    assert report["problems_total"] == 0 and report["sealed"]
    files, manifest = isolated_run.read_candidate(stage.folder, report)
    return stage, record, files, manifest


def run_csv(sealed, raw: bytes, name: str = "input.csv", inputs: dict | None = None):
    stage, _, files, manifest = sealed
    runtime = manifest["runtime"]
    command = runner.container_command(runtime["command"], runtime["entry"], name)
    run = runner.execute(
        files,
        command,
        inputs if inputs is not None else {name: raw},
        base_dir=stage.layout.state / "runs",
        limits=runner.Limits(
            timeout_seconds=runtime["timeout_seconds"], stdout_bytes=runtime["stdout_max_bytes"]
        ),
        env=client_env(),
    )
    assert run["infra_error"] is None, run["infra_error"]
    return run


def names(count: int, pad: int = 0, filler: str = "x", prefix: str = "R") -> list[str]:
    found = [f"{prefix}{i:04d}" for i in range(count)]
    if pad and found:
        found[-1] += filler * pad
    return found


def regions_csv(count: int, pad: int = 0, filler: str = "x", prefix: str = "R") -> bytes:
    lines = ["date,region,product,quantity,unit_price"]
    lines += [f"2026-01-01,{name},P,1,1.00" for name in names(count, pad, filler, prefix)]
    return ("\n".join(lines) + "\n").encode()


def result_body(count: int, pad: int = 0, filler: str = "x", prefix: str = "R") -> dict:
    regions = [
        {"region": name, "row_count": 1, "quantity": 1, "revenue": "1.00"}
        for name in names(count, pad, filler, prefix)
    ]
    return {
        "status": "ok", "row_count": count, "total_quantity": count,
        "total_revenue": f"{count}.00", "regions": regions,
    }  # fmt: skip


def result_size(count: int, pad: int = 0, filler: str = "x", prefix: str = "R") -> int:
    body = result_body(count, pad, filler, prefix)
    return len(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode())


def padded_for(size: int) -> tuple[int, int]:
    count = max(n for n in range(1, 400) if result_size(n) <= size)
    for pad in range(200):
        if result_size(count, pad) == size:
            return count, pad
    raise AssertionError("no padding reaches that size")


# --- the 7 cases


def test_the_candidate_passes_all_seven_cases_in_a_container(sealed):
    stage, record, files, manifest = sealed
    cases = isolated_run.load_cases(record, stage.cases)
    results = isolated_run.run_all(
        record, cases, files, manifest, base_dir=stage.layout.state / "runs", env=client_env()
    )
    assert len(results) == 7 and all(r["passed"] for r in results), [
        (r["id"], r["failures"]) for r in results
    ]
    assert [r["independent"] for r in results].count(True) == 2
    assert isolated_run.summary(results, 7)["result"] == "pass"
    for result in results:
        assert result["container_removed"] and result["killed_reason"] is None
        assert result["out_files"] == ["result.json"] and result["stderr_bytes"] == 0


def test_the_inline_result_equals_the_result_file_and_the_expected_result(sealed):
    stage, record, _, _ = sealed
    for case in isolated_run.load_cases(record, stage.cases):
        run = run_csv(sealed, case["input"], case["input_name"])
        lines = run["stdout"].decode("utf-8").splitlines()
        assert len(lines) == 1, case["id"]
        summary = json.loads(lines[0])
        file_result = json.loads(run["out_files"]["result.json"])
        assert file_result == case["expected"], case["id"]
        assert summary["result"] == file_result, case["id"]
        assert summary["artifacts"] == ["result.json"] and summary["needs_ai"] is False
        assert run["exit_code"] == (0 if summary["status"] == "ok" else 2), case["id"]


def test_the_program_is_given_only_the_csv_and_no_request_file(sealed):
    """``/in`` holds the CSV and nothing else; the program does not need more."""
    run = run_csv(sealed, regions_csv(3))
    assert run["exit_code"] == 0 and json.loads(run["stdout"])["result"]["row_count"] == 3


def test_a_csv_that_is_not_there_is_an_error_and_not_a_result(sealed):
    run = run_csv(sealed, b"", "input.csv", inputs={"other.csv": regions_csv(2)})
    summary = json.loads(run["stdout"])
    assert run["exit_code"] == 2 and summary["status"] == "error" and summary["artifacts"] == []
    assert "result" not in summary and "result.json" not in run["out_files"]


# --- the size limit of the inline result (as in STEP 04-06)


def test_a_result_of_exactly_4096_bytes_is_inline(sealed):
    count, pad = padded_for(LIMIT)
    run = run_csv(sealed, regions_csv(count, pad))
    assert json.loads(run["stdout"])["result"] == json.loads(run["out_files"]["result.json"])


def test_a_result_of_4097_bytes_is_only_in_the_file(sealed):
    count, pad = padded_for(LIMIT + 1)
    run = run_csv(sealed, regions_csv(count, pad))
    assert "result" not in json.loads(run["stdout"])
    assert len(json.loads(run["out_files"]["result.json"])["regions"]) == count


def test_the_size_is_counted_in_utf8_bytes(sealed):
    prefix = "関西"  # 関西
    below = max(n for n in range(1, 400) if result_size(n, prefix=prefix) <= LIMIT)
    run = run_csv(sealed, regions_csv(below, prefix=prefix))
    assert "result" in json.loads(run["stdout"])
    above = min(n for n in range(1, 400) if result_size(n, prefix=prefix) > LIMIT)
    text = json.dumps(result_body(above, prefix=prefix), ensure_ascii=False, separators=(",", ":"))
    assert len(text.encode()) > LIMIT >= len(text)
    run = run_csv(sealed, regions_csv(above, prefix=prefix))
    assert "result" not in json.loads(run["stdout"])


def test_a_big_result_keeps_standard_output_small(sealed):
    run = run_csv(sealed, regions_csv(300))
    assert len(run["stdout"]) < 1024
    assert json.loads(run["out_files"]["result.json"])["row_count"] == 300
