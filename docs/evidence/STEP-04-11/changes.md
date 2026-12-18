# STEP 04-11（臨時）の変更ファイル

コミットはしていない（承認待ち）。`src/` は変更していない。設計書・実装計画書・計画・既存のテストの期待値は変更していない。

## 文書
- `docs/decisions/0010-stop-point-v0.2-redesign.md`: §15（04-11 の決定・結果・READY の訂正・限界・残る決定）。
- `docs/development-status.md`: 04-11（臨時）の行、決定ログ、最終更新。

## 候補
- `docs/examples/candidate-direct/csv-sales-summary-scriptfy/SKILL.md`: 手順 1 に出力先を作る手順（E）。`scripts/run.py` は変更なし（`39713d70…`）。

## 追加
- `docs/evidence/STEP-04-11/`: `acceptance.md`（実行の前）、`report.md`、`pass-fail-ledger.md`、`test-results.txt`、`environment.json`、`changes.md`、`progress.md`、`plan/`（`make_plan.py` の出力。04-07 とバイト一致）、`e2e/`（04-07 の複製。`sessions.py`・`wrappers.py` を実物に合わせて変更、`run_launch.py` は新しい起動スクリプト（未使用））、`results/`（検証・計測・判定の記録。利用者のホームのパスは `~` に置き換えた）。
- テスト: `tests/unit/test_candidate_skill_folder_step.py`（4）、`tests/unit/test_remeasure_tools_0411.py`（14）、`tests/integration/test_wrappers_0411.py`（7）、`tests/security/test_remeasure_safety_0411.py`（49）、`tests/security/test_launch_safety_0411.py`（18）。

## 変更していないもの
`src/`、`tests/fixtures/`（105 件）、設計書、実装計画書、既存のテスト、受入表、`docs/evidence/STEP-04-07/e2e/`（04-07 の枠）、`~/.claude/skills/**`、`synced/`、プラグイン、Claude の設定、認証情報。

## リポジトリの外（実測の世界。残してある）
`~/Projects/scriptfy-e2e-0411`: 適用していない（`plugin/skills` は空）。台帳・作業フォルダは記録として残す。
