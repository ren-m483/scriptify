# Benchmark: original skill and candidate

**Verdict: HOLD** (the candidate is not READY)

- Reasons: not_met
- Model: sonnet; tool: claude-code 2.1.333; measured at 2026-12-18T09:06:44Z; sessions: 42
- Thresholds (fixed): total tokens down 30% or more, or no more tokens and time down 20% or more; at least 3 runs per case and version

## Conditions

| ID | Result | Detail |
|---|---|---|
| B01 | ok | every case ran the same number of times (at least 3) in each version |
| B02 | ok | the sessions ran in one unbroken order that alternates the versions |
| B03 | ok | both versions had the same prompt, tools and permissions, in fresh sessions |
| B04 | ok | no session counted its tokens twice |

## Quality (frozen expected results; failed sessions are counted)

| Version | Sessions | Passed | Failed sessions | Rate % |
|---|---|---|---|---|
| original | 21 | 21 | 0 | 100.00 |
| candidate | 21 | 21 | 0 | 100.00 |

Equivalent: yes

## Medians per version (N/A: not measured in every session)

| Metric | original | candidate |
|---|---|---|
| input_tokens | 4 | 6 |
| output_tokens | 1,440 | 310 |
| cache_creation_tokens | 6,427 | 4,849 |
| cache_read_tokens | 15,290 | 24,559 |
| total_tokens | 23,281 | 29,724 |
| wall_ms | 21,133 | 15,825 |
| duration_ms | 19,283 | 14,359 |
| num_turns | 3 | 3 |
| tool_calls | 1 | 2 |
| cost_usd | 0.041774 | 0.0249639 |
| peak_prompt_tokens (derived) | 11,654 | 10,076 |

## Criteria

- Total tokens: 23,281 -> 29,724; reduction -27.67% (needs 30%): not met
- Tokens not worse: no
- Wall time: 21,133 ms -> 15,825 ms; reduction 25.12% (needs 20%): met

## Break-even

- State: not_recoverable; runs: N/A; saving per run (tokens): -6,443; optimization cost (tokens): N/A

## Per case (median total tokens, passed sessions)

| Case | original tokens | original passed | candidate tokens | candidate passed |
|---|---|---|---|---|
| csv-l1-normal-3200 | 23,679 | 3/3 | 30,330 | 3/3 |
| csv-l2-quoted-unicode-ties-3200 | 23,427 | 3/3 | 30,258 | 3/3 |
| csv-l3-bad-quantity-deep-3200 | 23,104 | 3/3 | 29,724 | 3/3 |
| csv-s1-header-only | 34,098 | 3/3 | 29,713 | 3/3 |
| csv-s2-missing-columns | 22,525 | 3/3 | 29,707 | 3/3 |
| csv-h1-independent-normal-3200 | 23,775 | 3/3 | 30,280 | 3/3 |
| csv-h2-independent-negative-deep-3200 | 23,159 | 3/3 | 29,724 | 3/3 |

## Limits

- Each version ran in fresh sessions of one model on one machine; the SKILL.md text was put in the prompt, so the cost of a skill's description in the skill list is not measured.
- Tokens are the model's own counts: total = input + output + cache creation + cache read. Cache reads are cheap in money but are counted as tokens, as design section 12 says.
- peak_prompt_tokens is derived from the per-call usage of the stream; it is not a field the tool documents, and it does not decide anything.
- The inputs are the frozen cases (small files); a larger input may change the result.
