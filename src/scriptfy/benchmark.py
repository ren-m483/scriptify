"""The comparison benchmark of a candidate against the original skill (STEP 04-02).

Design section 12 asks for the original skill and its candidate to be run in separate fresh
sessions, in alternating order, at least three times each, with every failed run counted, and
for the result to be a median, a reduction rate and a break-even count. This module is only the
judgement: it reads no file, starts nothing, and asks nobody for a model. The caller hands it
text and dicts. What measures is ``run_benchmark.py`` (the evidence of STEP 04-02) and what asks
permission is the person at the keyboard.

Rules that the code keeps, each tried by a test:

* **A value that was not measured is ``None``, never 0.** A median over a metric that is missing
  in even one session is ``None``; one missing run is never dropped quietly.
* **The thresholds are constants.** 30 percent fewer total tokens, or no more tokens and 20
  percent less time (design 12, approved in ADR 0002 section 6). No argument changes them, and
  the comparison is exact (integers and fractions, never floats).
* **Quality comes first.** The candidate must be as good as the original on every case, judged
  by the frozen expected results, failed sessions included, before speed is looked at.
* **What cannot be verified is not passed.** Broken conditions, a missing token count or a zero
  baseline make the verdict ``unverified`` (``PERFORMANCE_UNVERIFIED``); a candidate that is
  merely not good enough is ``hold``. Neither is ``READY``.
* **What the model said is data.** It is judged as strict JSON against the frozen result and
  never kept in the report.
"""

import hashlib
import json
import math
import re
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

from scriptfy import casecheck, security, validation

SCHEMA_VERSION = 1
MIN_RUNS = 3
TOKEN_REDUCTION_PERCENT = 30
TIME_REDUCTION_PERCENT = 20
MAX_RESULTS_BYTES = 1024 * 1024
MAX_SESSIONS = 256
MAX_OUTPUT_TEXT = 64 * 1024
MAX_STREAM_BYTES = 8 * 1024 * 1024
MAX_LINE_BYTES = 1024 * 1024
MAX_COUNT = 10**10
MAX_COST_USD = 1_000_000
MAX_PROBLEMS = 5
SHOWN = 120
VERSIONS = ("original", "candidate")
VERDICTS = ("pass", "hold", "unverified")
REASONS = (
    "conditions_not_met", "tokens_missing", "baseline_zero", "time_missing", "quality", "not_met",
)  # fmt: skip
STATUS = {"pass": "PASS", "hold": "HOLD", "unverified": "PERFORMANCE_UNVERIFIED"}
TOKEN_PARTS = ("input_tokens", "output_tokens", "cache_creation_tokens", "cache_read_tokens")
DERIVED_METRICS = ("peak_prompt_tokens",)
METRIC_KEYS = (
    *TOKEN_PARTS, "total_tokens", "duration_ms", "num_turns", "tool_calls", "cost_usd",
    "peak_prompt_tokens", "usage_consistent",
)  # fmt: skip
SHOWN_METRICS = (
    *TOKEN_PARTS, "total_tokens", "wall_ms", "duration_ms", "num_turns", "tool_calls",
    "cost_usd", "peak_prompt_tokens",
)  # fmt: skip
TIME = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
MISMATCH = "the results are for "  # the start of a problem: the file is for something else
TOP_KEYS = frozenset(
    {
        "schema_version", "plan_hash", "source_hash", "candidate_hash", "executed_at", "tool",
        "model", "conditions", "optimization_cost", "sessions",
    }
)  # fmt: skip
CONDITION_KEYS = frozenset({"tools", "permission_mode", "session_persistence", "same_prompt"})
SESSION_KEYS = frozenset(
    {"seq", "version", "case_id", "input_sha256", "output_text", "is_error", "wall_ms", "metrics"}
)
LIMITS_TEXT = (
    "Each version ran in fresh sessions of one model on one machine; the SKILL.md text was put "
    "in the prompt, so the cost of a skill's description in the skill list is not measured.",
    "Tokens are the model's own counts: total = input + output + cache creation + cache read. "
    "Cache reads are cheap in money but are counted as tokens, as design section 12 says.",
    "peak_prompt_tokens is derived from the per-call usage of the stream; it is not a field "
    "the tool documents, and it does not decide anything.",
    "The inputs are the frozen cases (small files); a larger input may change the result.",
)


# ------------------------------------------------------------------ small checks


def _is_count(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= MAX_COUNT


def _count(value) -> int | None:
    return value if _is_count(value) else None


def _is_usd(value) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and 0 <= value <= MAX_COST_USD
    )


def _usd(value) -> float | None:
    return float(value) if _is_usd(value) else None


def _short(value) -> str:
    text = security.redact(str(value))
    text = " ".join("".join(c if c.isprintable() else " " for c in text).split())
    return text if len(text) <= SHOWN else text[:SHOWN] + "..."


# ------------------------------------------------------------------ one session's stream


def _empty(problem: str) -> dict:
    return {
        "ok": False,
        "problems": [problem],
        "metrics": dict.fromkeys(METRIC_KEYS),
        "is_error": True,
        "output_text": None,
    }


def _events(text: str):
    """The JSON objects of a stream-json output, or a reason it cannot be used."""
    if len(text) > MAX_STREAM_BYTES or len(text.encode("utf-8", "replace")) > MAX_STREAM_BYTES:
        return None, "the output is larger than 8 MiB"
    events = []
    for line in text.split("\n"):
        if not line.strip():
            continue
        raw = line.encode("utf-8", "replace")
        if len(raw) > MAX_LINE_BYTES:
            return None, "a line of the output is larger than 1 MiB"
        try:
            event = casecheck.parse(raw)
        except (ValueError, RecursionError):
            return None, "a line of the output is not strict JSON"
        if not isinstance(event, dict):
            return None, "a line of the output is not a JSON object"
        events.append(event)
    return events, None


def _calls(events: list[dict]) -> tuple[int | None, int | None]:
    """(tool calls, peak prompt tokens) from the assistant messages, each message once.

    The stream repeats a message while it grows, so a message is known by its id (the last copy
    wins) and a tool call by its own id.
    """
    messages: dict[str, dict] = {}
    for event in events:
        if event.get("type") != "assistant" or not isinstance(event.get("message"), dict):
            continue
        message = event["message"]
        if isinstance(message.get("id"), str):
            messages[message["id"]] = message
    if not messages:
        return None, None
    calls: set[tuple[str, str]] = set()
    peak = None
    for message_id, message in messages.items():
        content = message.get("content")
        for position, block in enumerate(content if isinstance(content, list) else []):
            if isinstance(block, dict) and block.get("type") == "tool_use":
                own = block.get("id") if isinstance(block.get("id"), str) else str(position)
                calls.add((message_id, own))
        usage = message.get("usage") if isinstance(message.get("usage"), dict) else {}
        parts = [
            _count(usage.get(k))
            for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
        ]
        if None not in parts:
            size = sum(parts)
            peak = size if peak is None else max(peak, size)
    return len(calls), peak


def _consistent(usage: dict, model_usage) -> bool | None:
    """Do the totals of ``usage`` equal the sum over ``modelUsage``? ``None``: cannot tell."""
    names = (
        ("input_tokens", "inputTokens"), ("output_tokens", "outputTokens"),
        ("cache_creation_input_tokens", "cacheCreationInputTokens"),
        ("cache_read_input_tokens", "cacheReadInputTokens"),
    )  # fmt: skip
    if not isinstance(model_usage, dict) or not model_usage:
        return None
    for key, _ in names:
        if _count(usage.get(key)) is None:
            return None
    for entry in model_usage.values():
        if not isinstance(entry, dict) or any(_count(entry.get(n)) is None for _, n in names):
            return None
    return all(
        usage[key] == sum(entry[name] for entry in model_usage.values()) for key, name in names
    )


def parse_session(text: str) -> dict:
    """The metrics of one session from its ``--output-format stream-json`` output.

    ``ok`` is false (and every metric ``None``) if the output cannot be trusted as a whole: a
    line that is not a JSON object, or not exactly one ``result`` event. A session that failed
    but reported itself keeps its numbers and has ``is_error`` true.
    """
    if not isinstance(text, str):
        return _empty("the output is not text")
    events, problem = _events(text)
    if events is None:
        return _empty(problem)
    results = [e for e in events if e.get("type") == "result"]
    if len(results) != 1:
        return _empty("the output has no result event" if not results else "more than one result")
    result = results[0]
    usage = result.get("usage") if isinstance(result.get("usage"), dict) else {}
    parts = [
        _count(usage.get(k))
        for k in (
            "input_tokens",
            "output_tokens",
            "cache_creation_input_tokens",
            "cache_read_input_tokens",
        )
    ]  # fmt: skip
    total = sum(parts) if None not in parts else None
    calls, peak = _calls(events)
    metrics = {
        "input_tokens": parts[0],
        "output_tokens": parts[1],
        "cache_creation_tokens": parts[2],
        "cache_read_tokens": parts[3],
        "total_tokens": total,
        "duration_ms": _count(result.get("duration_ms")),
        "num_turns": _count(result.get("num_turns")),
        "tool_calls": calls,
        "cost_usd": _usd(result.get("total_cost_usd")),
        "peak_prompt_tokens": peak,
        "usage_consistent": _consistent(usage, result.get("modelUsage")),
    }
    answer = result.get("result")
    return {
        "ok": True,
        "problems": [],
        "metrics": metrics,
        "is_error": result.get("is_error") is not False or result.get("subtype") != "success",
        "output_text": answer[:MAX_OUTPUT_TEXT] if isinstance(answer, str) else None,
    }


# ------------------------------------------------------------------ the arithmetic


def median(values) -> Fraction | None:
    """The exact median; ``None`` if there is no value or any value is missing."""
    items = list(values)
    if not items or any(v is None for v in items):
        return None
    ordered = sorted(Fraction(v) for v in items)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


def reduction_percent(before, after) -> Fraction | None:
    """``(before - after) / before * 100``; ``None`` if either is unknown or before is 0."""
    if before is None or after is None or Fraction(before) == 0:
        return None
    return (Fraction(before) - Fraction(after)) * 100 / Fraction(before)


def meets(before, after, threshold: int) -> bool:
    """Did ``after`` cut ``before`` by at least ``threshold`` percent? Exact; false if unknown."""
    percent = reduction_percent(before, after)
    return percent is not None and percent >= threshold


def percent_text(percent: Fraction | None) -> str | None:
    """A percent to two decimals, for showing only (never compared)."""
    if percent is None:
        return None
    exact = Decimal(percent.numerator) / Decimal(percent.denominator)
    return str(exact.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def break_even(cost, saving) -> dict:
    """``ceil(cost / saving)`` runs; ``not_recoverable`` if nothing is saved; ``n/a`` if unknown."""
    if saving is None:
        return {"state": "n/a", "runs": None}
    if Fraction(saving) <= 0:
        return {"state": "not_recoverable", "runs": None}
    if cost is None:
        return {"state": "n/a", "runs": None}
    return {"state": "ok", "runs": math.ceil(Fraction(cost) / Fraction(saving))}


def _number(value: Fraction | None):
    if value is None:
        return None
    return int(value) if value.denominator == 1 else float(value)


def _hash_of(body) -> str:
    text = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


# ------------------------------------------------------------------ the results file


class _Problems(list):
    def add(self, text: str) -> None:
        if len(self) < MAX_PROBLEMS:
            self.append(_short(text))


def _label(value, name: str, problems: _Problems, limit: int = 100) -> None:
    if not isinstance(value, str) or not 0 < len(value) <= limit or not value.isprintable():
        problems.add(f"{name} must be a short printable text")


def _metric_problems(metrics, position: int, problems: _Problems) -> None:
    where = f"sessions[{position}].metrics"
    if not isinstance(metrics, dict) or set(metrics) != set(METRIC_KEYS):
        problems.add(f"{where}: the keys must be exactly {sorted(METRIC_KEYS)}")
        return
    for key in METRIC_KEYS:
        value = metrics[key]
        if key == "usage_consistent":
            good = value is None or isinstance(value, bool)
        elif key == "cost_usd":
            good = value is None or _is_usd(value)
        else:
            good = value is None or _is_count(value)
        if not good:
            problems.add(f"{where}.{key} is not a valid value")
            return
    parts = [metrics[k] for k in TOKEN_PARTS]
    expected = sum(parts) if None not in parts else None
    if metrics["total_tokens"] != expected:
        problems.add(f"{where}.total_tokens must be the sum of the four parts, or null")


def _session_problems(row, position: int, hashes: dict, seen: set, problems: _Problems) -> None:
    where = f"sessions[{position}]"
    if not isinstance(row, dict) or set(row) != SESSION_KEYS:
        problems.add(f"{where}: the keys must be exactly {sorted(SESSION_KEYS)}")
        return
    seq = row["seq"]
    if not isinstance(seq, int) or isinstance(seq, bool) or not 1 <= seq <= MAX_SESSIONS:
        problems.add(f"{where}.seq must be a whole number from 1 to {MAX_SESSIONS}")
    elif seq in seen:
        problems.add(f"{where}.seq {seq} is used twice")
    else:
        seen.add(seq)
    if row["version"] not in VERSIONS:
        problems.add(f"{where}.version must be one of {list(VERSIONS)}")
    if not isinstance(row["case_id"], str) or row["case_id"] not in hashes:
        problems.add(f"{where}.case_id is not a frozen case")
    elif row["input_sha256"] != hashes[row["case_id"]]:
        problems.add(f"{where}.input_sha256 is not the frozen input of that case")
    if not isinstance(row["is_error"], bool):
        problems.add(f"{where}.is_error must be true or false")
    text = row["output_text"]
    if text is not None and (not isinstance(text, str) or len(text) > MAX_OUTPUT_TEXT):
        problems.add(f"{where}.output_text must be text of at most {MAX_OUTPUT_TEXT} characters")
    elif text is None and row["is_error"] is False:
        problems.add(f"{where}.output_text is missing for a session that did not fail")
    if row["wall_ms"] is not None and not _is_count(row["wall_ms"]):
        problems.add(f"{where}.wall_ms must be a whole number of milliseconds, or null")
    _metric_problems(row["metrics"], position, problems)


def _cost_problems(cost, problems: _Problems) -> None:
    if cost is None:
        return
    if not isinstance(cost, dict) or set(cost) != {"tokens", "kind"}:
        problems.add("optimization_cost must be null or {tokens, kind}")
    elif not _is_count(cost["tokens"]) or cost["kind"] not in ("measured", "estimated"):
        problems.add("optimization_cost needs a whole number of tokens and a kind")


def _conditions_problems(block, problems: _Problems) -> None:
    if not isinstance(block, dict) or set(block) != CONDITION_KEYS:
        problems.add(f"conditions: the keys must be exactly {sorted(CONDITION_KEYS)}")
        return
    tools = block["tools"]
    if not isinstance(tools, list) or not tools or len(tools) > 16:
        problems.add("conditions.tools must list the tools both versions were given")
    else:
        for tool in tools:
            _label(tool, "conditions.tools[]", problems, 40)
    _label(block["permission_mode"], "conditions.permission_mode", problems, 40)
    if block["session_persistence"] is not False:
        problems.add("conditions.session_persistence must be false (fresh sessions)")
    if block["same_prompt"] is not True:
        problems.add("conditions.same_prompt must be true")


def read_results(raw: bytes, expected: dict, input_hashes: dict) -> tuple[dict | None, list[str]]:
    """``(document, [])`` for a well-formed results file of this plan and candidate, else
    ``(None, problems)``. Anything wrong refuses the whole file; the problems are few, short and
    carry nothing the model wrote."""
    if not isinstance(raw, bytes) or len(raw) > MAX_RESULTS_BYTES:
        return None, ["the file is larger than 1 MiB"]
    try:
        body = casecheck.parse(raw)
    except (ValueError, RecursionError):
        return None, ["the file is not strict JSON (no duplicate keys, no NaN)"]
    if not isinstance(body, dict) or set(body) != TOP_KEYS:
        return None, [f"the keys must be exactly {sorted(TOP_KEYS)}"]
    problems = _Problems()
    version = body["schema_version"]
    if not isinstance(version, int) or isinstance(version, bool) or version != SCHEMA_VERSION:
        problems.add(f"schema_version must be {SCHEMA_VERSION}")
    for key, label in (
        ("plan_hash", "another plan"),
        ("source_hash", "another version of the original skill"),
        ("candidate_hash", "another candidate"),
    ):
        if body[key] != expected[key]:
            problems.add(f"{MISMATCH}{label}")
    if not isinstance(body["executed_at"], str) or not TIME.match(body["executed_at"]):
        problems.add("executed_at must be a UTC time like 2026-12-17T01:02:03Z")
    _label(body["tool"], "tool", problems, 200)
    _label(body["model"], "model", problems)
    _conditions_problems(body["conditions"], problems)
    _cost_problems(body["optimization_cost"], problems)
    sessions = body["sessions"]
    if not isinstance(sessions, list) or len(sessions) > MAX_SESSIONS:
        problems.add(f"sessions must be a list of at most {MAX_SESSIONS} items")
    else:
        seen: set[int] = set()
        for position, row in enumerate(sessions):
            _session_problems(row, position, input_hashes, seen, problems)
    if problems:
        return None, list(problems)
    return body, []


# ------------------------------------------------------------------ the conditions and quality


def _condition(cid: str, ok: bool, good: str, bad: str) -> dict:
    return {"id": cid, "ok": ok, "detail": good if ok else bad}


def _conditions(sessions: list[dict], cases: list[dict], block: dict) -> list[dict]:
    counts = {(c["id"], v): 0 for c in cases for v in VERSIONS}
    for row in sessions:
        counts[(row["case_id"], row["version"])] += 1
    bad = [
        f"{c['id']}: original {counts[(c['id'], 'original')]}, "
        f"candidate {counts[(c['id'], 'candidate')]}"
        for c in cases
        if not counts[(c["id"], "original")] == counts[(c["id"], "candidate")] >= MIN_RUNS
    ]  # fmt: skip
    ordered = [row["version"] for row in sessions]
    sequence = [row["seq"] for row in sessions]
    alternating = all(a != b for a, b in zip(ordered, ordered[1:], strict=False))
    return [
        _condition(
            "B01",
            not bad,
            f"every case ran the same number of times (at least {MIN_RUNS}) in each version",
            "runs per case and version are not equal and at least "
            + f"{MIN_RUNS} ({'; '.join(bad[:3])})",
        ),  # fmt: skip
        _condition(
            "B02",
            sequence == list(range(1, len(sessions) + 1)) and alternating,
            "the sessions ran in one unbroken order that alternates the versions",
            "the order has a gap or does not alternate the versions",
        ),  # fmt: skip
        _condition(
            "B03",
            block["same_prompt"] is True
            and block["session_persistence"] is False
            and bool(block["tools"]),
            "both versions had the same prompt, tools and permissions, in fresh sessions",
            "the conditions are not the same for both versions",
        ),  # fmt: skip
        _condition(
            "B04",
            all(r["metrics"]["usage_consistent"] is not False for r in sessions),
            "no session counted its tokens twice",
            "a session's token total does not match its model usage",
        ),  # fmt: skip
    ]


def _quality(document: dict, cases: list[dict], sessions: list[dict]) -> dict:
    wanted = {c["id"]: c["expected"] for c in cases}
    passed = {(c["id"], v): 0 for c in cases for v in VERSIONS}
    total = dict.fromkeys(VERSIONS, 0)
    errors = dict.fromkeys(VERSIONS, 0)
    done = dict.fromkeys(VERSIONS, 0)
    for row in sessions:
        version = row["version"]
        total[version] += 1
        errors[version] += 1 if row["is_error"] else 0
        if row["output_text"] is None:
            continue
        entry = {"is_error": row["is_error"], "output_text": row["output_text"]}
        if validation.judge_original(document, wanted[row["case_id"]], entry)["state"] == "pass":
            passed[(row["case_id"], version)] += 1
            done[version] += 1
    worse = [
        c["id"] for c in cases if passed[(c["id"], "candidate")] < passed[(c["id"], "original")]
    ]
    side = {
        v: {
            "sessions": total[v], "passed": done[v], "failed_sessions": errors[v],
            "rate": percent_text(Fraction(100 * done[v], total[v])) if total[v] else None,
        }
        for v in VERSIONS
    }  # fmt: skip
    return side | {"equivalent": not worse, "worse_cases": worse, "_passed": passed}


def _metric(row: dict, name: str):
    return row["wall_ms"] if name == "wall_ms" else row["metrics"][name]


def _stats(sessions: list[dict]) -> dict:
    stats = {}
    for name in SHOWN_METRICS:
        values = [_metric(r, name) for r in sessions]
        missing = sum(v is None for v in values)
        stats[name] = {"median": _number(median(values)), "missing": missing}
    return {"sessions": len(sessions), "metrics": stats}


def _criterion(before, after, threshold: int) -> dict:
    percent = reduction_percent(before, after)
    return {
        "before": _number(before), "after": _number(after), "threshold_percent": threshold,
        "percent": percent_text(percent), "met": meets(before, after, threshold),
    }  # fmt: skip


def _per_case(cases: list[dict], sessions: list[dict], passed: dict) -> list[dict]:
    rows = []
    for case in cases:
        row: dict = {"case_id": case["id"]}
        for version in VERSIONS:
            mine = [s for s in sessions if s["case_id"] == case["id"] and s["version"] == version]
            row[version] = {
                "sessions": len(mine),
                "passed": passed[(case["id"], version)],
                "total_tokens": _number(median([s["metrics"]["total_tokens"] for s in mine])),
            }
        rows.append(row)
    return rows


def evaluate(document: dict, cases: list[dict], results: dict) -> dict:
    """The verdict on a benchmark: ``pass`` (READY), ``hold`` or ``unverified``.

    ``document`` is the frozen plan, ``cases`` the loaded frozen cases and ``results`` a file
    that ``read_results`` accepted. No threshold is an argument.
    """
    sessions = sorted(results["sessions"], key=lambda r: r["seq"])
    conditions = _conditions(sessions, cases, results["conditions"])
    quality = _quality(document, cases, sessions)
    passed = quality.pop("_passed")
    by_version = {v: [s for s in sessions if s["version"] == v] for v in VERSIONS}
    versions = {v: _stats(by_version[v]) for v in VERSIONS}

    def center(version: str, name: str):
        return median([_metric(r, name) for r in by_version[version]])

    tokens_before, tokens_after = (
        center("original", "total_tokens"),
        center("candidate", "total_tokens"),
    )
    time_before, time_after = center("original", "wall_ms"), center("candidate", "wall_ms")
    tokens = _criterion(tokens_before, tokens_after, TOKEN_REDUCTION_PERCENT)
    time = _criterion(time_before, time_after, TIME_REDUCTION_PERCENT)
    not_worse = (
        tokens_before is not None and tokens_after is not None and tokens_after <= tokens_before
    )

    unverified: list[str] = []
    hold: list[str] = []
    if not all(c["ok"] for c in conditions):
        unverified.append("conditions_not_met")
    if tokens_before is None or tokens_after is None:
        unverified.append("tokens_missing")
    elif tokens_before == 0:
        unverified.append("baseline_zero")
    elif not tokens["met"]:
        if not not_worse:
            hold.append("not_met")
        elif time["percent"] is None:
            unverified.append("time_missing")
        elif not time["met"]:
            hold.append("not_met")
    if not quality["equivalent"]:
        hold.append("quality")
    verdict = "unverified" if unverified else ("hold" if hold else "pass")

    cost = results["optimization_cost"]
    saving = None if tokens_before is None or tokens_after is None else tokens_before - tokens_after
    even = break_even(cost["tokens"] if cost else None, saving) | {
        "saving_per_run": _number(saving),
        "optimization_cost_tokens": cost["tokens"] if cost else None,
        "cost_kind": cost["kind"] if cost else None,
    }
    body = {
        "verdict": verdict,
        "state": "READY" if verdict == "pass" else None,
        "performance_status": STATUS[verdict],
        "reasons": unverified + hold,
        "thresholds": {
            "tokens_percent": TOKEN_REDUCTION_PERCENT,
            "time_percent": TIME_REDUCTION_PERCENT,
            "min_runs": MIN_RUNS,
        },  # fmt: skip
        "plan_hash": results["plan_hash"],
        "candidate_hash": results["candidate_hash"],
        "meta": {k: results[k] for k in ("executed_at", "tool", "model")}
        | {"conditions": results["conditions"], "sessions": len(sessions)},
        "conditions": conditions,
        "quality": quality,
        "versions": versions,
        "criteria": {"tokens": tokens, "tokens_not_worse": not_worse, "time": time},
        "break_even": even,
        "per_case": _per_case(cases, sessions, passed),
        "derived_metrics": list(DERIVED_METRICS),
        "limits": list(LIMITS_TEXT),
    }
    return body | {"evaluation_hash": _hash_of(body)}


# ------------------------------------------------------------------ the reports


def _cell(value) -> str:
    if value is None:
        return "N/A"
    if isinstance(value, str):
        return value
    return f"{value:,}" if isinstance(value, int) else f"{value:g}"


def render_json(evaluation: dict) -> str:
    return json.dumps(evaluation, ensure_ascii=False, sort_keys=True, indent=2) + "\n"


def render_markdown(evaluation: dict) -> str:
    """A report of the numbers only: no text the model wrote is in it."""
    e = evaluation
    out = [
        "# Benchmark: original skill and candidate",
        "",
        f"**Verdict: {e['performance_status']}**"
        + (" (state READY)" if e["state"] else " (the candidate is not READY)"),
        "",
        f"- Reasons: {', '.join(e['reasons']) if e['reasons'] else 'none'}",
        f"- Model: {_short(e['meta']['model'])}; tool: {_short(e['meta']['tool'])}; "
        f"measured at {e['meta']['executed_at']}; sessions: {e['meta']['sessions']}",
        f"- Thresholds (fixed): total tokens down {e['thresholds']['tokens_percent']}% or more, "
        f"or no more tokens and time down {e['thresholds']['time_percent']}% or more; "
        f"at least {e['thresholds']['min_runs']} runs per case and version",
        "",
        "## Conditions",
        "",
        "| ID | Result | Detail |",
        "|---|---|---|",
    ]
    out += [
        f"| {c['id']} | {'ok' if c['ok'] else 'NOT MET'} | {c['detail']} |" for c in e["conditions"]
    ]
    q = e["quality"]
    out += [
        "",
        "## Quality (frozen expected results; failed sessions are counted)",
        "",
        "| Version | Sessions | Passed | Failed sessions | Rate % |",
        "|---|---|---|---|---|",
    ]
    out += [
        f"| {v} | {q[v]['sessions']} | {q[v]['passed']} | {q[v]['failed_sessions']} | "
        f"{_cell(q[v]['rate'])} |"
        for v in VERSIONS
    ]  # fmt: skip
    out += [
        "",
        f"Equivalent: {'yes' if q['equivalent'] else 'NO'}"
        + (f" (worse cases: {', '.join(q['worse_cases'])})" if q["worse_cases"] else ""),
        "",
        "## Medians per version (N/A: not measured in every session)",
        "",
        "| Metric | original | candidate |",
        "|---|---|---|",
    ]
    for name in SHOWN_METRICS:
        a, b = (e["versions"][v]["metrics"][name] for v in VERSIONS)
        mark = " (derived)" if name in e["derived_metrics"] else ""
        out.append(f"| {name}{mark} | {_cell(a['median'])} | {_cell(b['median'])} |")
    t, s = e["criteria"]["tokens"], e["criteria"]["time"]
    out += [
        "",
        "## Criteria",
        "",
        f"- Total tokens: {_cell(t['before'])} -> {_cell(t['after'])}; "
        f"reduction {_cell(t['percent'])}% "
        f"(needs {t['threshold_percent']}%): {'met' if t['met'] else 'not met'}",
        f"- Tokens not worse: {'yes' if e['criteria']['tokens_not_worse'] else 'no'}",
        f"- Wall time: {_cell(s['before'])} ms -> {_cell(s['after'])} ms; "
        f"reduction {_cell(s['percent'])}% "
        f"(needs {s['threshold_percent']}%): {'met' if s['met'] else 'not met'}",
    ]  # fmt: skip
    b = e["break_even"]
    out += [
        "",
        "## Break-even",
        "",
        f"- State: {b['state']}; runs: {_cell(b['runs'])}; saving per run (tokens): "
        f"{_cell(b['saving_per_run'])}; optimization cost (tokens): "
        f"{_cell(b['optimization_cost_tokens'])}"
        + (f" ({b['cost_kind']})" if b["cost_kind"] else ""),
        "",
        "## Per case (median total tokens, passed sessions)",
        "",
        "| Case | original tokens | original passed | candidate tokens | candidate passed |",
        "|---|---|---|---|---|",
    ]  # fmt: skip
    for row in e["per_case"]:
        o, c = row["original"], row["candidate"]
        out.append(
            f"| {row['case_id']} | {_cell(o['total_tokens'])} | {o['passed']}/{o['sessions']} | "
            f"{_cell(c['total_tokens'])} | {c['passed']}/{c['sessions']} |"
        )  # fmt: skip
    out += ["", "## Limits", ""] + [f"- {line}" for line in e["limits"]]
    return "\n".join(out) + "\n"
