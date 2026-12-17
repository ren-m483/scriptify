# STEP 04-06（臨時）の変更ファイル

コミットはしていない（承認待ち）。`src/` は 1 行も変えていない。

## 追加
- `docs/examples/candidate-inline/csv-sales-summary-scriptfy/`（`SKILL.md`、`output.schema.json`、`scripts/run.py`、`input.schema.json`、`result.schema.json`）— 結果を標準出力に含める候補（3 ターンを見込む。推定）。manifest は置かない（計画ごとに作る）。
- `docs/evidence/STEP-04-06/`: `acceptance.md`（実装の前）、`report.md`、`pass-fail-ledger.md`、`changes.md`、`environment.json`、`test-results.txt`、`plan/csv-sales-summary-inline.json`、`e2e/make_plan.py`。
- テスト（実装の前に書いた）: `tests/unit/test_candidate_inline.py`（13）、`tests/integration/test_candidate_inline_docker.py`（11）、補助 `tests/inline_helpers.py`。

## 変更
- `docs/decisions/0010-stop-point-v0.2-redesign.md`（利用者が作成した提案）に状態の一文と §9 を追記。§1〜§8 は変えていない。
- `docs/development-status.md`: 04-06（臨時）の行、決定ログ、最終更新（ADR 0010 の記述は利用者の変更のまま残した）。

## 変更していないもの
`src/`、`tests/fixtures/`（105 件）、設計書、計画書、`docs/acceptance-matrix.md`、ADR 0003・0006・0009、1 つ目の候補、最初の計画、04-05 の証拠、既存のテスト、`~/.claude/skills/**`、`synced/`、プラグイン、Claude の設定、認証情報。
