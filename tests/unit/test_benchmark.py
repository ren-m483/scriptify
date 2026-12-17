# ruff: noqa: E501
"""AT-0402-01..08: the comparison benchmark's judgement (``scriptfy.benchmark``).

Nothing here starts Claude Code, Docker or reads the state directory. A session is the dict
that ``run_benchmark.py`` records; its numbers are chosen by the test, so every threshold is
tried exactly at its edge. The cases are the frozen cases of the csv-sales-summary example.
"""

import copy
import inspect
import json
from fractions import Fraction

import pytest

from scriptfy import benchmark, isolated_run, plan
from tests.conftest import REPO_ROOT

PLAN = plan.read_file(REPO_ROOT / "docs" / "examples" / "plan" / "csv-sales-summary.json")
RECORD = {"plan": PLAN, "plan_hash": plan.plan_hash(PLAN)}
CASES = isolated_run.load_cases(
    RECORD, REPO_ROOT / "tests" / "fixtures" / "cases" / "csv-sales-summary"
)
SOURCE = PLAN["source"]["source_hash"]
CANDIDATE = "sha256:" + "c" * 64
EXPECTED = {"plan_hash": RECORD["plan_hash"], "source_hash": SOURCE, "candidate_hash": CANDIDATE}
HASHES = {c["id"]: c["input_sha256"] for c in CASES}


# ------------------------------------------------------------------ the stream of one session


def result_event(**change) -> dict:
    usage = {
        "input_tokens": 4,
        "cache_creation_input_tokens": 4048,
        "cache_read_input_tokens": 10601,
        "output_tokens": 331,
    }
    event = {
        "type": "result", "subtype": "success", "is_error": False, "result": '{"status":"ok"}',
        "duration_ms": 5966, "num_turns": 2, "total_cost_usd": 0.0205701, "usage": usage,
        "modelUsage": {
            "claude-sonnet-5-5": {
                "inputTokens": 4, "outputTokens": 331, "cacheReadInputTokens": 10601,
                "cacheCreationInputTokens": 4048,
            }
        },
    }  # fmt: skip
    return event | change


def assistant(message_id: str, prompt=(2, 3783, 3409), tools=()) -> dict:
    new, created, read = prompt
    content = [{"type": "tool_use", "id": t, "name": "Read", "input": {}} for t in tools]
    return {
        "type": "assistant",
        "message": {
            "id": message_id, "content": content or [{"type": "text", "text": "x"}],
            "usage": {
                "input_tokens": new, "cache_creation_input_tokens": created,
                "cache_read_input_tokens": read, "output_tokens": 5,
            },
        },
    }  # fmt: skip


def stream(*events: dict) -> str:
    return "\n".join(json.dumps(e) for e in events) + "\n"


def parsed(*events, **change):
    events = events or (assistant("m1", tools=("t1",)), result_event(**change))
    return benchmark.parse_session(stream(*events))


def test_a_good_session_gives_every_metric_separately():
    got = parsed()
    assert got["ok"] and not got["problems"] and got["is_error"] is False
    assert got["output_text"] == '{"status":"ok"}'
    m = got["metrics"]
    assert (m["input_tokens"], m["output_tokens"]) == (4, 331)
    assert (m["cache_creation_tokens"], m["cache_read_tokens"]) == (4048, 10601)
    assert m["total_tokens"] == 4 + 331 + 4048 + 10601
    assert (m["duration_ms"], m["num_turns"], m["cost_usd"]) == (5966, 2, 0.0205701)
    assert m["tool_calls"] == 1 and m["usage_consistent"] is True
    assert m["peak_prompt_tokens"] == 2 + 3783 + 3409


@pytest.mark.parametrize(
    "name",
    ["input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"],
)
def test_a_missing_token_field_is_null_and_so_is_the_total(name):
    event = result_event()
    del event["usage"][name]
    m = parsed(assistant("m1"), event)["metrics"]
    assert m["total_tokens"] is None
    assert (
        sum(v is None for k, v in m.items() if k.endswith("_tokens") and k != "peak_prompt_tokens")
        == 2
    )


@pytest.mark.parametrize("bad", [True, False, -1, 1.5, "7", None, [3], {"a": 1}])
def test_a_token_field_that_is_not_a_count_is_null_never_zero(bad):
    event = result_event()
    event["usage"]["output_tokens"] = bad
    m = parsed(assistant("m1"), event)["metrics"]
    assert m["output_tokens"] is None and m["total_tokens"] is None


def test_the_usage_and_the_model_usage_must_agree():
    event = result_event()
    event["modelUsage"]["claude-sonnet-5-5"]["cacheReadInputTokens"] += 1
    assert parsed(assistant("m1"), event)["metrics"]["usage_consistent"] is False
    event = result_event()
    del event["modelUsage"]
    assert parsed(assistant("m1"), event)["metrics"]["usage_consistent"] is None


def test_two_models_in_the_model_usage_are_added():
    event = result_event()
    event["usage"] = {
        "input_tokens": 6, "output_tokens": 7, "cache_creation_input_tokens": 8,
        "cache_read_input_tokens": 9,
    }  # fmt: skip
    event["modelUsage"] = {
        "a": {"inputTokens": 4, "outputTokens": 3, "cacheReadInputTokens": 5, "cacheCreationInputTokens": 6},
        "b": {"inputTokens": 2, "outputTokens": 4, "cacheReadInputTokens": 4, "cacheCreationInputTokens": 2},
    }  # fmt: skip
    assert parsed(assistant("m1"), event)["metrics"]["usage_consistent"] is True


def test_tool_calls_are_counted_once_even_if_the_stream_repeats_a_message():
    events = [
        assistant("m1", tools=("t1", "t2")),
        assistant("m1", tools=("t1", "t2")),  # the stream repeats a message while it grows
        assistant("m2", tools=("t3",)),
        assistant("m3"),
        result_event(),
    ]
    assert parsed(*events)["metrics"]["tool_calls"] == 3


def test_the_peak_prompt_is_the_largest_single_call_and_a_derived_value():
    events = [assistant("m1", (1, 100, 50)), assistant("m2", (2, 10, 900)), result_event()]
    got = parsed(*events)
    assert got["metrics"]["peak_prompt_tokens"] == 912
    assert "peak_prompt_tokens" in benchmark.DERIVED_METRICS
    assert "total_tokens" not in benchmark.DERIVED_METRICS


def test_without_any_call_the_peak_is_unknown():
    assert parsed(result_event())["metrics"]["peak_prompt_tokens"] is None


@pytest.mark.parametrize(
    "events",
    [
        [assistant("m1")],  # no result line at all
        [assistant("m1"), result_event(), result_event()],  # two results
    ],
)
def test_a_stream_without_exactly_one_result_makes_no_metric(events):
    got = parsed(*events)
    assert not got["ok"] and got["problems"]
    assert all(v is None for v in got["metrics"].values())
    assert got["is_error"] is True and got["output_text"] is None


@pytest.mark.parametrize("raw", ["not json\n", '{"type":"result"\n', "[1,2]\n", '"x"\n', "\x00\n"])
def test_a_line_that_is_not_a_json_object_spoils_the_stream(raw):
    got = benchmark.parse_session(stream(assistant("m1"), result_event()) + raw)
    assert not got["ok"]
    assert all(v is None for v in got["metrics"].values())


def test_a_huge_stream_or_line_is_refused_not_read():
    assert not benchmark.parse_session("x" * (benchmark.MAX_STREAM_BYTES + 1))["ok"]
    big = json.dumps(result_event(result="y" * benchmark.MAX_LINE_BYTES))
    assert not benchmark.parse_session(big + "\n")["ok"]
    assert not benchmark.parse_session("")["ok"]


@pytest.mark.parametrize(
    "change",
    [{"is_error": True}, {"subtype": "error_max_turns"}, {"subtype": "error_during_execution"}],
)
def test_a_failed_session_is_marked_failed_and_still_has_its_metrics(change):
    got = parsed(assistant("m1"), result_event(**change))
    assert got["ok"] and got["is_error"] is True
    assert got["metrics"]["total_tokens"] == 4 + 331 + 4048 + 10601


def test_the_output_text_is_the_result_string_only():
    assert parsed(assistant("m1"), result_event(result=None))["output_text"] is None
    assert parsed(assistant("m1"), result_event(result=["a"]))["output_text"] is None
    long = parsed(assistant("m1"), result_event(result="z" * (benchmark.MAX_OUTPUT_TEXT + 5)))
    assert len(long["output_text"]) == benchmark.MAX_OUTPUT_TEXT


@pytest.mark.parametrize(
    "field,value",
    [
        ("duration_ms", -5),
        ("duration_ms", "9"),
        ("num_turns", True),
        ("total_cost_usd", -0.1),
        ("total_cost_usd", "0.1"),
        ("total_cost_usd", float("nan")),
    ],
)
def test_other_metrics_are_null_when_they_are_not_numbers(field, value):
    event = result_event()
    event[field] = value
    m = parsed(assistant("m1"), event)["metrics"]
    key = {"total_cost_usd": "cost_usd"}.get(field, field)
    assert m[key] is None


# ------------------------------------------------------------------ the arithmetic


def test_the_median_is_exact_and_never_invents_a_value():
    assert benchmark.median([3, 1, 2]) == 2
    assert benchmark.median([4, 1, 3, 2]) == Fraction(5, 2)
    assert benchmark.median([7]) == 7
    assert benchmark.median([]) is None
    assert benchmark.median([1, None, 3]) is None  # one missing value: no median, not 0
    assert benchmark.median([0, 0]) == 0


@pytest.mark.parametrize(
    "before,after,percent",
    [
        (100, 70, 30),
        (100, 71, 29),
        (100, 100, 0),
        (100, 120, -20),
        (200, 0, 100),
        (3, 2, Fraction(100, 3)),
    ],
)
def test_the_reduction_rate_is_before_minus_after_over_before(before, after, percent):
    assert benchmark.reduction_percent(before, after) == percent


@pytest.mark.parametrize("before,after", [(0, 5), (0, 0), (None, 5), (5, None), (None, None)])
def test_the_reduction_rate_is_not_available_without_a_baseline(before, after):
    assert benchmark.reduction_percent(before, after) is None


def test_the_threshold_is_exact_at_the_edge():
    assert benchmark.meets(20000, 14000, 30) is True  # exactly 30 percent
    assert benchmark.meets(20000, 14001, 30) is False  # 29.995 percent
    assert benchmark.meets(Fraction(1, 3), Fraction(7, 30), 30) is True
    assert benchmark.meets(0, 0, 30) is False and benchmark.meets(None, 1, 30) is False
    assert benchmark.percent_text(Fraction(100, 3)) == "33.33"
    assert (
        benchmark.percent_text(Fraction(59999, 2000)) == "30.00"
    )  # 29.9995, rounded for show only
    assert benchmark.percent_text(Fraction(-1, 8)) == "-0.13"
    assert benchmark.percent_text(None) is None


@pytest.mark.parametrize(
    "cost,saving,state,runs",
    [
        (1000, 300, "ok", 4), (900, 300, "ok", 3), (1, 300, "ok", 1), (0, 300, "ok", 0),
        (1000, 0, "not_recoverable", None), (1000, -50, "not_recoverable", None),
        (None, 300, "n/a", None), (1000, None, "n/a", None), (None, None, "n/a", None),
        (1000, Fraction(5, 2), "ok", 400),
    ],
)  # fmt: skip
def test_the_break_even_is_the_ceiling_of_cost_over_saving(cost, saving, state, runs):
    got = benchmark.break_even(cost, saving)
    assert (got["state"], got["runs"]) == (state, runs)


# ------------------------------------------------------------------ the results file


def metrics(total: int, wall=None, **change) -> dict:
    created = (total - 304) // 2
    base = {
        "input_tokens": 4, "output_tokens": 300, "cache_creation_tokens": created,
        "cache_read_tokens": total - 304 - created, "total_tokens": total, "duration_ms": 5000,
        "num_turns": 2, "tool_calls": 1, "cost_usd": 0.02, "peak_prompt_tokens": 9000,
        "usage_consistent": True,
    }  # fmt: skip
    return base | change


def session(seq, version, case, total, wall=10000, text=None, **change) -> dict:
    row = {
        "seq": seq, "version": version, "case_id": case["id"], "input_sha256": case["input_sha256"],
        "output_text": json.dumps(case["expected"]) if text is None else text,
        "is_error": False, "wall_ms": wall, "metrics": metrics(total),
    }  # fmt: skip
    return row | change


def results(
    original=20000, candidate=10000, o_wall=10000, c_wall=10000, reps=3, mutate=None, **top
):
    """A good file: every case ``reps`` times per version, strictly alternating."""
    sessions, seq = [], 0
    for _ in range(reps):
        for case in CASES:
            for version, total, wall in (
                ("original", original, o_wall),
                ("candidate", candidate, c_wall),
            ):
                seq += 1
                sessions.append(session(seq, version, case, total, wall))
    if mutate:
        mutate(sessions)
    body = {
        "schema_version": 1, "plan_hash": RECORD["plan_hash"], "source_hash": SOURCE,
        "candidate_hash": CANDIDATE, "executed_at": "2026-12-17T01:02:03Z",
        "tool": "claude-code 2.1.333", "model": "sonnet",
        "conditions": {
            "tools": ["Bash", "Read", "Write"], "permission_mode": "dontAsk",
            "session_persistence": False, "same_prompt": True,
        },
        "optimization_cost": None, "sessions": sessions,
    }  # fmt: skip
    return body | top


def raw(body) -> bytes:
    return json.dumps(body).encode()


def read(body):
    return benchmark.read_results(raw(body), EXPECTED, HASHES)


def judged(**kwargs):
    document, problems = read(results(**kwargs))
    assert not problems, problems
    return benchmark.evaluate(RECORD["plan"], CASES, document)


def test_a_good_file_is_read():
    document, problems = read(results())
    assert problems == [] and document is not None
    assert len(document["sessions"]) == 48


def drop(key):
    return lambda b: b.pop(key)


def put(key, value):
    return lambda b: b.__setitem__(key, value)


def sess(change):
    return lambda b: change(b["sessions"])


BAD_FILES = {
    "extra key": lambda b: b.__setitem__("extra", 1),
    "no sessions key": drop("sessions"),
    "wrong version": put("schema_version", 2),
    "bool version": put("schema_version", True),
    "other plan": put("plan_hash", "sha256:" + "0" * 64),
    "other source": put("source_hash", "sha256:" + "0" * 64),
    "other candidate": put("candidate_hash", "sha256:" + "0" * 64),
    "bad time": put("executed_at", "yesterday"),
    "empty tool": put("tool", ""),
    "long model": put("model", "m" * 101),
    "model not str": put("model", 5),
    "persistence on": lambda b: b["conditions"].__setitem__("session_persistence", True),
    "prompt differs": lambda b: b["conditions"].__setitem__("same_prompt", False),
    "no tools": lambda b: b["conditions"].__setitem__("tools", []),
    "tool not str": lambda b: b["conditions"].__setitem__("tools", [1]),
    "extra condition": lambda b: b["conditions"].__setitem__("x", 1),
    "cost kind": put("optimization_cost", {"tokens": 5, "kind": "guess"}),
    "cost negative": put("optimization_cost", {"tokens": -5, "kind": "measured"}),
    "cost bool": put("optimization_cost", {"tokens": True, "kind": "measured"}),
    "cost keys": put("optimization_cost", {"tokens": 5}),
    "sessions not list": put("sessions", {}),
    "too many sessions": lambda b: b.__setitem__("sessions", b["sessions"] * 6),
    "duplicate seq": sess(lambda s: s[1].__setitem__("seq", 1)),
    "seq zero": sess(lambda s: s[0].__setitem__("seq", 0)),
    "seq bool": sess(lambda s: s[0].__setitem__("seq", True)),
    "unknown case": sess(lambda s: s[0].__setitem__("case_id", "nope")),
    "wrong input hash": sess(lambda s: s[0].__setitem__("input_sha256", "sha256:" + "1" * 64)),
    "unknown version": sess(lambda s: s[0].__setitem__("version", "third")),
    "extra session key": sess(lambda s: s[0].__setitem__("x", 1)),
    "text too long": sess(lambda s: s[0].__setitem__("output_text", "a" * (benchmark.MAX_OUTPUT_TEXT + 1))),
    "text missing but ok": sess(lambda s: s[0].__setitem__("output_text", None)),
    "text not str": sess(lambda s: s[0].__setitem__("output_text", 5)),
    "is_error not bool": sess(lambda s: s[0].__setitem__("is_error", 0)),
    "wall negative": sess(lambda s: s[0].__setitem__("wall_ms", -1)),
    "wall float": sess(lambda s: s[0].__setitem__("wall_ms", 1.5)),
    "metrics key missing": sess(lambda s: s[0]["metrics"].pop("cost_usd")),
    "metrics extra key": sess(lambda s: s[0]["metrics"].__setitem__("x", 1)),
    "metric bool": sess(lambda s: s[0]["metrics"].__setitem__("input_tokens", True)),
    "metric negative": sess(lambda s: s[0]["metrics"].__setitem__("output_tokens", -1)),
    "metric string": sess(lambda s: s[0]["metrics"].__setitem__("tool_calls", "1")),
    "metric huge": sess(lambda s: s[0]["metrics"].__setitem__("input_tokens", 10**12)),
    "total is not the sum": sess(lambda s: s[0]["metrics"].__setitem__("total_tokens", 1)),
    "total without parts": sess(lambda s: s[0]["metrics"].__setitem__("input_tokens", None)),
    "consistent not bool": sess(lambda s: s[0]["metrics"].__setitem__("usage_consistent", 1)),
    "cost nan": sess(lambda s: s[0]["metrics"].__setitem__("cost_usd", float("nan"))),
}  # fmt: skip


@pytest.mark.parametrize("name", list(BAD_FILES))
def test_a_file_with_any_problem_is_refused_whole(name):
    body = results()
    BAD_FILES[name](body)
    document, problems = benchmark.read_results(
        json.dumps(body, allow_nan=True).encode(), EXPECTED, HASHES
    )
    assert document is None and problems


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"\xff\xfe",
        b"[]",
        b"null",
        b"{",
        b'{"a":1,"a":2}',
        b"x" * (benchmark.MAX_RESULTS_BYTES + 1),
    ],
)
def test_a_file_that_is_not_a_json_object_is_refused(data):
    document, problems = benchmark.read_results(data, EXPECTED, HASHES)
    assert document is None and problems


def test_a_file_that_is_valid_json_but_too_large_is_refused_by_its_size():
    padded = json.dumps(results()) + " " * benchmark.MAX_RESULTS_BYTES
    document, problems = benchmark.read_results(padded.encode(), EXPECTED, HASHES)
    assert document is None and problems == ["the file is larger than 1 MiB"]


def test_the_problems_are_few_and_short():
    body = results()
    for row in body["sessions"]:
        row["case_id"] = "x" * 5000
    _, problems = read(body)
    assert 0 < len(problems) <= 5 and all(len(p) < 300 for p in problems)


# ------------------------------------------------------------------ the conditions


def condition(evaluation, cid):
    return next(c for c in evaluation["conditions"] if c["id"] == cid)


def test_the_good_run_meets_every_condition():
    e = judged()
    assert all(c["ok"] for c in e["conditions"]), e["conditions"]


def test_fewer_than_three_runs_of_a_case_cannot_be_verified():
    e = judged(reps=2)
    assert e["verdict"] == "unverified" and "conditions_not_met" in e["reasons"]
    assert not condition(e, "B01")["ok"]
    assert e["performance_status"] == "PERFORMANCE_UNVERIFIED" and e["state"] is None


def test_a_case_that_is_missing_cannot_be_verified():
    def cut(sessions):
        sessions[:] = [s for s in sessions if s["case_id"] != CASES[0]["id"]]
        for number, s in enumerate(sessions, 1):
            s["seq"] = number

    e = judged(mutate=cut)
    assert not condition(e, "B01")["ok"] and e["verdict"] == "unverified"


def test_unequal_counts_between_the_versions_cannot_be_verified():
    def extra(sessions):
        extra_row = copy.deepcopy(sessions[0])
        extra_row["seq"] = len(sessions) + 1
        extra_row["version"] = "original" if sessions[-1]["version"] == "candidate" else "candidate"
        sessions.append(extra_row)

    e = judged(mutate=extra)
    assert not condition(e, "B01")["ok"]


def test_runs_that_do_not_alternate_cannot_be_verified():
    def swap(sessions):
        sessions[0]["version"], sessions[1]["version"] = "candidate", "candidate"
        sessions[2]["version"] = "original"

    e = judged(mutate=swap)
    assert not condition(e, "B02")["ok"] and e["verdict"] == "unverified"


def test_a_gap_in_the_order_cannot_be_verified():
    def gap(sessions):
        for s in sessions[10:]:
            s["seq"] += 1

    assert not condition(judged(mutate=gap), "B02")["ok"]


def test_the_order_may_start_with_either_version():
    def flip(sessions):
        for s in sessions:
            s["version"] = "candidate" if s["version"] == "original" else "original"

    e = judged(mutate=flip, original=10000, candidate=20000)
    assert condition(e, "B02")["ok"] and condition(e, "B01")["ok"]


def test_a_stream_that_counts_tokens_twice_cannot_be_verified():
    def twice(sessions):
        sessions[4]["metrics"]["usage_consistent"] = False

    e = judged(mutate=twice)
    assert not condition(e, "B04")["ok"] and e["verdict"] == "unverified"


def test_an_unknown_consistency_is_not_a_failure():
    def unknown(sessions):
        for s in sessions:
            s["metrics"]["usage_consistent"] = None

    assert condition(judged(mutate=unknown), "B04")["ok"]


# ------------------------------------------------------------------ the verdict


def test_thirty_percent_fewer_tokens_passes():
    e = judged(original=20000, candidate=14000)
    assert (e["verdict"], e["state"], e["performance_status"]) == ("pass", "READY", "PASS")
    assert e["criteria"]["tokens"]["percent"] == "30.00" and e["criteria"]["tokens"]["met"] is True
    assert e["reasons"] == []


def test_just_under_thirty_percent_and_no_time_gain_is_held():
    e = judged(original=20000, candidate=14001)
    assert (e["verdict"], e["state"]) == ("hold", None)
    assert e["reasons"] == ["not_met"] and e["performance_status"] == "HOLD"
    assert e["criteria"]["tokens"]["met"] is False


def test_tokens_not_worse_and_twenty_percent_faster_passes():
    e = judged(original=20000, candidate=20000, o_wall=10000, c_wall=8000)
    assert e["verdict"] == "pass" and e["criteria"]["time"]["met"] is True
    assert e["criteria"]["time"]["percent"] == "20.00"


def test_just_under_twenty_percent_faster_is_held():
    e = judged(original=20000, candidate=20000, o_wall=10000, c_wall=8001)
    assert e["verdict"] == "hold" and e["criteria"]["time"]["met"] is False


def test_faster_but_with_more_tokens_is_held():
    e = judged(original=20000, candidate=20001, o_wall=10000, c_wall=1000)
    assert e["verdict"] == "hold" and e["reasons"] == ["not_met"]
    assert e["criteria"]["tokens_not_worse"] is False


def test_fewer_tokens_than_before_but_under_the_bar_and_slower_is_held():
    e = judged(original=20000, candidate=19000, o_wall=10000, c_wall=11000)
    assert e["verdict"] == "hold"


def test_a_big_token_cut_passes_even_if_the_time_is_unknown():
    e = judged(original=20000, candidate=1000, o_wall=None, c_wall=None)
    assert e["verdict"] == "pass" and e["criteria"]["time"]["percent"] is None


def test_equal_tokens_with_an_unknown_time_cannot_be_verified():
    e = judged(original=20000, candidate=20000, o_wall=None, c_wall=None)
    assert e["verdict"] == "unverified" and "time_missing" in e["reasons"]


def test_a_missing_token_count_cannot_be_verified_and_is_not_zero():
    def lose(sessions):
        sessions[3]["metrics"].update(total_tokens=None, input_tokens=None)

    e = judged(original=20000, candidate=1000, mutate=lose)
    assert e["verdict"] == "unverified" and "tokens_missing" in e["reasons"]
    assert e["versions"]["candidate"]["metrics"]["total_tokens"]["median"] is None
    assert e["versions"]["original"]["metrics"]["total_tokens"]["median"] == 20000


def test_what_cannot_be_verified_wins_over_what_is_merely_held():
    """Broken conditions and worse quality at once: the run is not verifiable, so it is not
    called a plain hold (and the reasons say both)."""

    def wrong(sessions):
        target = next(s for s in sessions if s["version"] == "candidate")
        target["output_text"] = '{"status":"ok","row_count":999}'

    e = judged(reps=2, mutate=wrong)
    assert e["verdict"] == "unverified" and e["performance_status"] == "PERFORMANCE_UNVERIFIED"
    assert e["reasons"] == ["conditions_not_met", "quality"]


def test_a_zero_baseline_has_no_rate_and_cannot_be_verified():
    def zero(sessions):
        for s in sessions:
            if s["version"] == "original":
                s["metrics"].update(
                    input_tokens=0,
                    output_tokens=0,
                    cache_creation_tokens=0,
                    cache_read_tokens=0,
                    total_tokens=0,
                )

    e = judged(mutate=zero)
    assert e["verdict"] == "unverified" and "baseline_zero" in e["reasons"]
    assert e["criteria"]["tokens"]["percent"] is None


def test_worse_quality_is_held_however_cheap_the_candidate_is():
    def wrong(sessions):
        target = next(
            s for s in sessions if s["version"] == "candidate" and s["case_id"] == CASES[0]["id"]
        )
        target["output_text"] = '{"status":"ok","row_count":999}'

    e = judged(original=20000, candidate=1000, mutate=wrong)
    assert e["verdict"] == "hold" and "quality" in e["reasons"]
    assert e["quality"]["equivalent"] is False
    assert e["quality"]["candidate"]["passed"] == 23 and e["quality"]["original"]["passed"] == 24
    assert e["quality"]["worse_cases"] == [CASES[0]["id"]]


def test_a_failed_session_counts_against_its_version():
    def fail(sessions):
        target = next(s for s in sessions if s["version"] == "candidate")
        target["is_error"] = True
        target["output_text"] = None

    e = judged(original=20000, candidate=1000, mutate=fail)
    assert e["verdict"] == "hold" and e["quality"]["candidate"]["failed_sessions"] == 1


def test_an_original_that_fails_sometimes_does_not_hold_back_a_candidate_that_does_not():
    def fail_original(sessions):
        target = next(
            s for s in sessions if s["version"] == "original" and s["case_id"] == CASES[1]["id"]
        )
        target["output_text"] = "I could not do it"

    e = judged(original=20000, candidate=1000, mutate=fail_original)
    assert e["verdict"] == "pass" and e["quality"]["equivalent"] is True
    assert e["quality"]["original"]["passed"] == 23


def test_both_versions_failing_the_same_case_is_equivalent_and_the_rate_is_shown():
    def both(sessions):
        for s in sessions:
            if s["case_id"] == CASES[2]["id"]:
                s["output_text"] = "no"

    e = judged(original=20000, candidate=1000, mutate=both)
    assert e["quality"]["equivalent"] is True
    assert (
        e["quality"]["candidate"]["passed"] == 21 and e["quality"]["candidate"]["rate"] == "87.50"
    )


def test_the_medians_are_taken_per_version_over_every_session():
    def spread(sessions):
        for s in sessions:
            if s["version"] == "original":
                index = s["seq"] // 2
                total = 10000 if index < 12 else 20000
                s["metrics"] = metrics(total)

    e = judged(mutate=spread, candidate=9000)
    assert e["versions"]["original"]["metrics"]["total_tokens"]["median"] == 15000
    assert e["versions"]["original"]["metrics"]["total_tokens"]["missing"] == 0
    assert e["versions"]["candidate"]["sessions"] == 24


def test_a_metric_that_is_missing_in_some_sessions_has_no_median():
    def lose(sessions):
        sessions[0]["metrics"]["cost_usd"] = None

    e = judged(mutate=lose)
    cost = e["versions"]["original"]["metrics"]["cost_usd"]
    assert cost["median"] is None and cost["missing"] == 1
    assert e["versions"]["candidate"]["metrics"]["cost_usd"]["median"] == 0.02


def test_every_token_column_is_kept_apart():
    e = judged()
    names = set(e["versions"]["original"]["metrics"])
    assert {
        "input_tokens",
        "output_tokens",
        "cache_creation_tokens",
        "cache_read_tokens",
        "total_tokens",
    } <= names
    assert {
        "wall_ms",
        "duration_ms",
        "tool_calls",
        "num_turns",
        "cost_usd",
        "peak_prompt_tokens",
    } <= names
    assert "peak_prompt_tokens" in e["derived_metrics"]


def test_the_break_even_uses_the_saving_per_run_and_the_given_cost():
    e = judged(
        original=20000, candidate=14000, optimization_cost={"tokens": 30000, "kind": "estimated"}
    )
    assert e["break_even"] == {
        "state": "ok", "runs": 5, "saving_per_run": 6000, "optimization_cost_tokens": 30000,
        "cost_kind": "estimated",
    }  # fmt: skip


def test_without_a_known_cost_the_break_even_is_not_available():
    assert judged()["break_even"]["state"] == "n/a"


def test_a_candidate_that_saves_nothing_never_pays_back():
    e = judged(
        original=20000,
        candidate=20000,
        o_wall=10000,
        c_wall=5000,
        optimization_cost={"tokens": 100, "kind": "measured"},
    )
    assert e["break_even"]["state"] == "not_recoverable" and e["break_even"]["runs"] is None


def test_the_thresholds_cannot_be_changed_by_a_caller():
    assert (
        benchmark.TOKEN_REDUCTION_PERCENT,
        benchmark.TIME_REDUCTION_PERCENT,
        benchmark.MIN_RUNS,
    ) == (30, 20, 3)
    assert list(inspect.signature(benchmark.evaluate).parameters) == [
        "document",
        "cases",
        "results",
    ]
    e = judged()
    assert e["thresholds"] == {"tokens_percent": 30, "time_percent": 20, "min_runs": 3}


def test_the_per_case_table_has_a_row_for_every_case():
    e = judged(original=20000, candidate=14000)
    assert [r["case_id"] for r in e["per_case"]] == [c["id"] for c in CASES]
    assert (
        e["per_case"][0]["original"]["total_tokens"] == 20000
        and e["per_case"][0]["candidate"]["passed"] == 3
    )


def test_the_evaluation_has_a_stable_hash_that_changes_with_the_numbers():
    a, b, c = judged(), judged(), judged(candidate=9999)
    assert a["evaluation_hash"] == b["evaluation_hash"] != c["evaluation_hash"]
    assert a["evaluation_hash"].startswith("sha256:")


def test_the_evaluation_does_not_keep_what_the_model_said():
    text = json.dumps(judged())
    assert "row_count" not in text and "I could not" not in text


# ------------------------------------------------------------------ the reports


def test_the_markdown_report_says_the_verdict_and_what_it_could_not_measure():
    md = benchmark.render_markdown(judged(original=20000, candidate=14000))
    assert "READY" in md and "30.00" in md and "N/A" in md
    assert "derived" in md.lower()
    for word in ("input", "output", "cache", "median", "peak"):
        assert word in md.lower()


def test_the_markdown_marks_a_hold_and_an_unverified_run_plainly():
    assert "HOLD" in benchmark.render_markdown(judged(original=20000, candidate=19000))
    assert "PERFORMANCE_UNVERIFIED" in benchmark.render_markdown(judged(reps=1))


def test_the_json_report_is_sorted_text_that_loads_back():
    e = judged()
    assert json.loads(benchmark.render_json(e)) == json.loads(json.dumps(e))
    assert benchmark.render_json(e).endswith("\n")


# ------------------------------------------------------------------ the real measurement

RECORDED = REPO_ROOT / "docs" / "evidence" / "STEP-04-02"


def recorded():
    raw = (RECORDED / "benchmark-results.json").read_bytes()
    body = json.loads(raw)
    keys = ("plan_hash", "source_hash", "candidate_hash")
    document, problems = benchmark.read_results(raw, {k: body[k] for k in keys}, HASHES)
    assert problems == [] and document is not None
    return document


def test_the_recorded_real_measurement_is_read_and_judged_as_it_was_reported():
    document = recorded()
    assert document["source_hash"] == SOURCE and len(document["sessions"]) == 48
    e = benchmark.evaluate(RECORD["plan"], CASES, document)
    assert (e["verdict"], e["state"], e["reasons"]) == ("hold", None, ["not_met"])
    assert all(c["ok"] for c in e["conditions"])
    assert (
        e["criteria"]["tokens"]["percent"] == "-99.66"
        and e["criteria"]["time"]["percent"] == "-93.45"
    )
    totals = {v: e["versions"][v]["metrics"]["total_tokens"] for v in ("original", "candidate")}
    assert totals["original"] == {"median": 15399.5, "missing": 0}
    assert totals["candidate"] == {"median": 30747, "missing": 0}
    assert e["break_even"]["state"] == "not_recoverable"


def test_the_recorded_runs_of_the_original_count_its_prose_around_the_json_as_a_format_failure():
    """The original gave the right value for csv-08 in all three runs but wrote prose before it; the
    rule of STEP 04-01 (the answer is exactly one JSON value) was not loosened after the fact."""
    e = benchmark.evaluate(RECORD["plan"], CASES, recorded())
    assert e["quality"]["equivalent"] is True and e["quality"]["worse_cases"] == []
    assert (e["quality"]["original"]["passed"], e["quality"]["candidate"]["passed"]) == (21, 24)
    assert e["quality"]["original"]["failed_sessions"] == 0
    row = next(r for r in e["per_case"] if r["case_id"].startswith("csv-08"))
    assert (row["original"]["passed"], row["candidate"]["passed"]) == (0, 3)


def test_the_recorded_reports_are_what_the_code_makes_of_the_recorded_results():
    e = benchmark.evaluate(RECORD["plan"], CASES, recorded())
    assert (RECORDED / "report" / "comparison.json").read_text() == benchmark.render_json(e)
    assert (RECORDED / "report" / "comparison.md").read_text() == benchmark.render_markdown(e)


def test_the_recorded_sessions_alternate_and_all_ran_in_fresh_sessions():
    document = recorded()
    order = [s["version"] for s in sorted(document["sessions"], key=lambda s: s["seq"])]
    assert order == ["original", "candidate"] * 24
    assert document["conditions"]["session_persistence"] is False
    assert all(s["metrics"]["usage_consistent"] is True for s in document["sessions"])
    assert all(s["metrics"]["total_tokens"] is not None for s in document["sessions"])
