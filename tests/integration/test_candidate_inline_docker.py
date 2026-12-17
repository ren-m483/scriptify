"""AT-0406-04..06: the inline-result candidate in a container (no model is used).

Every run is in a container (``runner.execute``): not root, read-only, no network, limits. The
expected results stay on the host and are compared there.
"""

import json

import pytest

from scriptfy import casecheck, isolated_run, runner, staging
from tests.docker_helpers import client_env
from tests.inline_helpers import InlineStage

pytestmark = pytest.mark.docker

LIMIT = 4096
REGION_NAMES = "R{:04d}"


@pytest.fixture(scope="module")
def sealed(tmp_path_factory):
    stage = InlineStage(tmp_path_factory.mktemp("inline"))
    stage.freeze()
    stage.install()
    record = stage.frozen_record()
    staging.seal(stage.folder, record, [])
    report = staging.inspect(stage.folder, record, [])
    assert report["problems_total"] == 0 and report["sealed"]
    files, manifest = isolated_run.read_candidate(stage.folder, report)
    return stage, record, files, manifest


def run_csv(sealed, raw: bytes, name: str = "input.csv"):
    stage, record, files, manifest = sealed
    _, request = casecheck.request_for(record["plan"], name)
    runtime = manifest["runtime"]
    run = runner.execute(
        files,
        runner.container_command(runtime["command"], runtime["entry"]),
        {name: raw, casecheck.INPUT_NAME: request},
        base_dir=stage.layout.state / "runs",
        limits=runner.Limits(
            timeout_seconds=runtime["timeout_seconds"], stdout_bytes=runtime["stdout_max_bytes"]
        ),
        env=client_env(),
    )
    assert run["infra_error"] is None, run["infra_error"]
    return run


def names(count: int, pad: int = 0, filler: str = "x", prefix: str = "R") -> list[str]:
    """``count`` region names; the last one is ``pad`` characters (of ``filler``) longer."""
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
    """The size of the compact JSON result of ``regions_csv(...)`` in UTF-8, worked out here."""
    body = result_body(count, pad, filler, prefix)
    return len(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode())


# --- AT-0406-04: the 7 cases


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


def test_the_inline_result_equals_the_result_file_and_the_expected_result_in_every_case(sealed):
    stage, record, files, manifest = sealed
    for case in isolated_run.load_cases(record, stage.cases):
        run = run_csv(sealed, case["input"], case["input_name"])
        lines = run["stdout"].decode("utf-8").splitlines()
        assert len(lines) == 1, case["id"]
        summary = json.loads(lines[0])
        file_result = json.loads(run["out_files"]["result.json"])
        assert file_result == case["expected"], case["id"]
        assert summary["result"] == file_result, case["id"]
        assert summary["status"] == case["expected"]["status"]
        assert summary["artifacts"] == ["result.json"] and summary["needs_ai"] is False
        assert run["exit_code"] == (0 if summary["status"] == "ok" else 2), case["id"]
        assert len(run["stdout"]) < 5000, case["id"]


# --- AT-0406-05: the size limit of the inline result


def test_the_boundary_pair_straddles_the_limit():
    below = max(n for n in range(1, 400) if result_size(n) <= LIMIT)
    assert result_size(below) <= LIMIT < result_size(below + 1)


def test_a_result_of_at_most_4096_bytes_is_inline(sealed):
    below = max(n for n in range(1, 400) if result_size(n) <= LIMIT)
    run = run_csv(sealed, regions_csv(below))
    summary = json.loads(run["stdout"])
    assert result_size(below) <= LIMIT and "result" in summary
    assert summary["result"] == json.loads(run["out_files"]["result.json"])
    assert run["exit_code"] == 0


def test_a_result_of_4097_bytes_or_more_is_only_in_the_file(sealed):
    above = min(n for n in range(1, 400) if result_size(n) > LIMIT)
    run = run_csv(sealed, regions_csv(above))
    summary = json.loads(run["stdout"])
    assert "result" not in summary and summary["artifacts"] == ["result.json"]
    file_result = json.loads(run["out_files"]["result.json"])
    assert file_result["status"] == "ok" and len(file_result["regions"]) == above
    assert len(run["stdout"]) <= 16384 and run["exit_code"] == 0


def test_a_big_result_does_not_make_standard_output_big(sealed):
    run = run_csv(sealed, regions_csv(300))
    assert len(run["stdout"]) < 1024 and run["infra_error"] is None
    assert json.loads(run["out_files"]["result.json"])["row_count"] == 300


def test_an_unreadable_input_has_no_result_and_no_file(sealed):
    run = run_csv(sealed, b"\xff\xfe\x00bad")
    summary = json.loads(run["stdout"])
    assert summary["status"] == "error" and "result" not in summary and summary["artifacts"] == []
    assert run["exit_code"] == 2 and "result.json" not in run["out_files"]


# --- the exact limit (4,096 bytes is inline, 4,097 is not), in ASCII and in UTF-8


def padded_for(size: int, filler: str = "x") -> tuple[int, int]:
    """(count, pad) with ``result_size`` exactly ``size``."""
    count = max(n for n in range(1, 400) if result_size(n) <= size)
    for pad in range(0, 200):
        if result_size(count, pad, filler) == size:
            return count, pad
    raise AssertionError("no padding reaches that size")


def test_a_result_of_exactly_4096_bytes_is_inline(sealed):
    count, pad = padded_for(LIMIT)
    assert result_size(count, pad) == LIMIT
    run = run_csv(sealed, regions_csv(count, pad))
    summary = json.loads(run["stdout"])
    assert summary["result"] == json.loads(run["out_files"]["result.json"])


def test_a_result_of_exactly_4097_bytes_is_not_inline(sealed):
    count, pad = padded_for(LIMIT + 1)
    assert result_size(count, pad) == LIMIT + 1
    run = run_csv(sealed, regions_csv(count, pad))
    assert "result" not in json.loads(run["stdout"])
    assert len(json.loads(run["out_files"]["result.json"])["regions"]) == count


def test_the_size_is_counted_in_utf8_bytes_not_in_escaped_characters(sealed):
    """Japanese names: the UTF-8 result is at most 4,096 bytes, but as escaped ASCII (``\\uXXXX``)
    it would be longer than that. It must be inline."""
    prefix = "\u95a2\u897f"  # 関西
    count = max(n for n in range(1, 400) if result_size(n, prefix=prefix) <= LIMIT)
    size = result_size(count, prefix=prefix)
    escaped = len(
        json.dumps(
            result_body(count, prefix=prefix), ensure_ascii=True, separators=(",", ":")
        ).encode()
    )
    assert size <= LIMIT < escaped
    run = run_csv(sealed, regions_csv(count, prefix=prefix))
    summary = json.loads(run["stdout"])
    assert summary["result"] == json.loads(run["out_files"]["result.json"])
    assert summary["result"]["regions"][0]["region"].startswith(prefix)


def test_a_result_over_4096_bytes_is_not_inline_even_if_it_has_fewer_characters(sealed):
    """Japanese names: over the limit in UTF-8 bytes, but under it in characters. Not inline."""
    prefix = "関西"  # 関西
    count = min(n for n in range(1, 400) if result_size(n, prefix=prefix) > LIMIT)
    text = json.dumps(result_body(count, prefix=prefix), ensure_ascii=False, separators=(",", ":"))
    assert len(text.encode()) > LIMIT >= len(text)  # bytes over, characters not
    run = run_csv(sealed, regions_csv(count, prefix=prefix))
    assert "result" not in json.loads(run["stdout"])
    assert json.loads(run["out_files"]["result.json"])["row_count"] == count
