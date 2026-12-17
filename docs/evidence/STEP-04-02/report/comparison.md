# Benchmark: original skill and candidate

**Verdict: HOLD** (the candidate is not READY)

- Reasons: not_met
- Model: sonnet; tool: claude-code 2.1.333; measured at 2026-12-17T05:14:23Z; sessions: 48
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
| original | 24 | 21 | 0 | 87.50 |
| candidate | 24 | 24 | 0 | 100.00 |

Equivalent: yes

## Medians per version (N/A: not measured in every session)

| Metric | original | candidate |
|---|---|---|
| input_tokens | 4 | 8 |
| output_tokens | 166.5 | 575 |
| cache_creation_tokens | 4,306 | 4,524 |
| cache_read_tokens | 10,922 | 25,636 |
| total_tokens | 15399.5 | 30,747 |
| wall_ms | 7,952 | 15,383 |
| duration_ms | 6,554 | 14,170 |
| num_turns | 2 | 4 |
| tool_calls | 1 | 3 |
| cost_usd | 0.0198622 | 0.0264158 |
| peak_prompt_tokens (derived) | 7,718 | 7936.5 |

## Criteria

- Total tokens: 15399.5 -> 30,747; reduction -99.66% (needs 30%): not met
- Tokens not worse: no
- Wall time: 7,952 ms -> 15,383 ms; reduction -93.45% (needs 20%): not met

## Break-even

- State: not_recoverable; runs: N/A; saving per run (tokens): -15347.5; optimization cost (tokens): N/A

## Per case (median total tokens, passed sessions)

| Case | original tokens | original passed | candidate tokens | candidate passed |
|---|---|---|---|---|
| csv-01-normal | 15,682 | 3/3 | 30,935 | 3/3 |
| csv-02-header-only | 15,340 | 3/3 | 30,725 | 3/3 |
| csv-03-quoted-unicode-ties | 15,825 | 3/3 | 30,947 | 3/3 |
| csv-04-missing-column | 15,346 | 3/3 | 30,720 | 3/3 |
| csv-05-bad-quantity | 15,387 | 3/3 | 30,744 | 3/3 |
| csv-06-independent-normal | 15,701 | 3/3 | 30,935 | 3/3 |
| csv-07-independent-negative | 15,365 | 3/3 | 30,744 | 3/3 |
| csv-08-independent-three-decimals | 15,417 | 0/3 | 30,750 | 3/3 |

## Limits

- Each version ran in fresh sessions of one model on one machine; the SKILL.md text was put in the prompt, so the cost of a skill's description in the skill list is not measured.
- Tokens are the model's own counts: total = input + output + cache creation + cache read. Cache reads are cheap in money but are counted as tokens, as design section 12 says.
- peak_prompt_tokens is derived from the per-call usage of the stream; it is not a field the tool documents, and it does not decide anything.
- The inputs are the frozen cases (small files); a larger input may change the result.
