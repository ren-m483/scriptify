# Benchmark: original skill and candidate

**Verdict: PASS** (state READY)

- Reasons: none
- Model: sonnet; tool: claude-code 2.1.333; measured at 2026-12-18T10:58:27Z; sessions: 42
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
| input_tokens | 4 | 4 |
| output_tokens | 1,408 | 247 |
| cache_creation_tokens | 6,395 | 4,648 |
| cache_read_tokens | 15,290 | 14,733 |
| total_tokens | 23,108 | 19,632 |
| wall_ms | 20,441 | 14,274 |
| duration_ms | 18,500 | 12,782 |
| num_turns | 3 | 2 |
| tool_calls | 1 | 1 |
| cost_usd | 0.041265 | 0.0225433 |
| peak_prompt_tokens (derived) | 11,622 | 9,875 |

## Criteria

- Total tokens: 23,108 -> 19,632; reduction 15.04% (needs 30%): not met
- Tokens not worse: yes
- Wall time: 20,441 ms -> 14,274 ms; reduction 30.17% (needs 20%): met

## Break-even

- State: n/a; runs: N/A; saving per run (tokens): 3,476; optimization cost (tokens): N/A

## Per case (median total tokens, passed sessions)

| Case | original tokens | original passed | candidate tokens | candidate passed |
|---|---|---|---|---|
| csv-l1-normal-3200 | 23,527 | 3/3 | 20,179 | 3/3 |
| csv-l2-quoted-unicode-ties-3200 | 23,629 | 3/3 | 20,161 | 3/3 |
| csv-l3-bad-quantity-deep-3200 | 23,001 | 3/3 | 19,627 | 3/3 |
| csv-s1-header-only | 35,104 | 3/3 | 19,562 | 3/3 |
| csv-s2-missing-columns | 23,143 | 3/3 | 19,556 | 3/3 |
| csv-h1-independent-normal-3200 | 23,092 | 3/3 | 20,129 | 3/3 |
| csv-h2-independent-negative-deep-3200 | 22,981 | 3/3 | 19,573 | 3/3 |

## Limits

- Each version ran in fresh sessions of one model on one machine; the SKILL.md text was put in the prompt, so the cost of a skill's description in the skill list is not measured.
- Tokens are the model's own counts: total = input + output + cache creation + cache read. Cache reads are cheap in money but are counted as tokens, as design section 12 says.
- peak_prompt_tokens is derived from the per-call usage of the stream; it is not a field the tool documents, and it does not decide anything.
- The inputs are the frozen cases (small files); a larger input may change the result.
