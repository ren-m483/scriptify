# STEP 04-05 進行の記録（作業中のメモ。完了時に report.md が正）

- 2026-12-17 開始。04-04 は承認・コミット・push 済み（2633172）。
- 利用者の決定: 対象 = csv-sales-summary を大きい入力で作り直す。費用の上限 = 全体で 6 USD（試し 0.145 USD を含む）。承認は利用者本人が端末で行う。
- 試し（結果に入れない）: 2,500 行 78 KB。元 39,101 トークン・9.9 秒・0.116 USD、候補 30,533 トークン・15.7 秒・0.029 USD。→ 約 3,200 行にする。
- 費用の累計: 0.145 USD（試し）。

## 2026-12-17 (after the tests-first and implementation steps)
- Tests first (RED: 57 failed + 3 errors on HEAD-less code), then implemented: `e2e/make_cases.py`
  (7 cases, plan file), `e2e/world.py`, `e2e/common.py`, `e2e/run_originals.py`,
  `e2e/run_measure.py`, `e2e/run_launch.py`. 60 new tests pass, ruff clean.
- World created at `~/Projects/scriptfy-e2e-0405` (outside the repo and iCloud). Plan hash
  `sha256:60bed7ac...`; skill id `personal:a2a134cc9321/csv-sales-summary`.
- Spend so far: 0.145 USD (sizing probe). Limit 6 USD for the STEP.
- Gate 1 (the user, own terminal): `scriptfy declare --as self_authored` for the skill.
- Gates done by the user in their own terminal: declare self_authored; approve plan (frozen
  `plan-60bed7ac8c5b035a`); approve convert. Analysis doc written by me, `classify` -> type A,
  eligible, rank 1. Candidate = bytes of docs/examples + new manifest; convert check pass
  (21 rules, 0 findings); sealed, candidate_hash sha256:1695f63b...
- Next: 7 original sessions (run_originals.py, background) -> approve validate (user) -> validate
  -> 42 benchmark sessions -> convert benchmark verdict. Stop at the benchmark if not READY.
- Original sessions (7, Read tool only, no code): spent 1.065 USD + pilot 0.145 = 1.21 USD.
  FINDING: on 3,200-record inputs the original did not finish: 3 normal/boundary cases ended with
  "I can't give you the result JSON" (Read returned only the first ~850-1,000 lines; the model
  would not guess); the 2 deep-error cases hit the per-session cap (0.33 USD > 0.30, is_error).
  Only the 2 small cases (header-only, missing column) were answered, and correctly.
- Next gate: user approves `validate` for candidate sha256:1695f63b...
