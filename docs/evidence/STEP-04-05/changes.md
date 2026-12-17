# STEP 04-05 の変更ファイル

コミットはしていない（承認待ち）。`src/scriptfy/` は 1 行も変えていない（04-04 までの機能で通した）。

## 追加（文書）
- `docs/decisions/0009-e2e-large-input-and-stop-point-v0.2.md` — ADR 0009（状態: 提案）。
- `docs/procedures/e2e-v0.2.md` — 実機 E2E の手順（通した範囲と、通していない範囲）。

## 追加（テスト）— 実装より前に書いた
- `tests/unit/test_e2e_cases.py`（大きい入力 7 ケース。`csv`＋`Decimal` で入力を読み直して期待結果と照合、決定性）。
- `tests/unit/test_e2e_plan.py`（新しい計画が `plan check`・`freeze`・`verify` に通る、閾値が 04-02 と同じ、仮説の記述）。
- `tests/security/test_e2e_safety.py`（スクリプトに shell・eval・承認や申告の代行・`.claude`・権限回避がない、予算が 6 USD／0.30 USD、起動は利用者の明示の引数が要る）。
- 実装の前は 57 件失敗＋3 件エラーだった（赤の確認）。実装のあとは 60 件通った。ミューテーションで見つけた穴（安全テストの対象外のスクリプト、起動フラグの実行時の確認、計画ファイルの照合）のために 10 件足した（合計 70 件）。

## 追加（証拠・道具。`docs/evidence/STEP-04-05/`）
- `acceptance.md`（計測の前に書いた）、`progress.md`、`report.md`、`pass-fail-ledger.md`、`before-after.md`、`test-results.txt`、`environment.json`、`changes.md`。
- `cases/csv-sales-summary/`（7 ケース。入力と期待結果）、`plan/csv-sales-summary-large.json`（新しい計画）。
- `e2e/make_cases.py`（ケースと計画の決定的な生成器）、`world.py`（一時の世界）、`common.py`（費用の台帳・共通）、`install_candidate.py`（候補を置く）、`run_originals.py`、`run_measure.py`、`run_launch.py`（起動と AI なしの実行。**動かしていない**）。
- `results/`（`benchmark-results.json`、`comparison.md`／`.json`、`benchmark-answer.txt`、`benchmark-sessions.jsonl`、`original-runs-full.json`、`original-results.json`、`validate.json`、`validations.json`、`benchmarks.json`、`spend.jsonl`）。私のパスを含む生のセッションログは置いていない。

## 変更
- `docs/development-status.md`（04-05 の行、決定ログ、最終更新、合計）。`docs/development.md`（実機 E2E の手順への 1 文）。
- 既存のテスト・fixtures・設計書・計画書・受入表は変更していない。

## 変更していないもの
`src/`、`tests/fixtures/`（105 件）、`docs/01_…設計書.md`、`docs/02_…実装計画書.md`、`docs/acceptance-matrix.md`、`~/.claude/skills/**`、`synced/`、プラグイン、Claude の設定、認証情報。
