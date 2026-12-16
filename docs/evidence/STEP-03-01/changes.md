# STEP 03-01 の変更ファイル

コミットはしていない（承認待ち）。

## 追加（ソース）
- `src/scriptfy/plan.py` — 計画文書の厳密な読み取りと形の検査、要件-テスト対応表と欠けの検出、`plan_hash`、`cases.json` とケースのファイルの照合、評価基準のハッシュ、`generation_inputs`、凍結ファイルの作成（新規のみ・0600）と読み取り・確認。実行・ネットワーク・環境変数を使わない

## 変更（ソース）
- `src/scriptfy/cli.py` — `plan check` / `plan freeze` / `plan verify` と `approve --plan` を追加（既存のコマンドの動きは変えていない。`EXIT_CHANGED = 6` の定数を足した）
- `src/scriptfy/approve.py` — `--plan FILE`: 計画の検査、`source` の照合、要約とハッシュの表示、承認を `plan_hash` に結びつける、確認の間に計画が変わったら 6。`--plan` なしの動きは同じ
- `src/scriptfy/reporting.py` — `plan_check_table`、`plan_freeze_table`、`plan_verify_table`

## 追加（スキーマ・文書・例）
- `schemas/plan.schema.json`、`docs/specs/plan.md`、`docs/examples/plan/csv-sales-summary.json`（最初の計画）
- 変更: `docs/development.md`（`plan` の説明）、`docs/development-status.md`（台帳）

## 追加（テスト）
- `tests/plan_helpers.py`
- `tests/unit/test_plan_model.py`
- `tests/integration/test_plan_cli.py`、`tests/integration/test_plan_example.py`
- `tests/security/test_plan_safety.py`

## 変更した既存のテスト・補助
- `tests/security/test_policy_safety.py` — approve の文書化したオプションの集合に `--plan` を追加（1 行。理由は test-results.txt C-3）
- `tests/schema_check.py` — `minLength`・`minItems`・`maxItems` に対応（既存の検査は緩めていない）

## 証拠
- `docs/evidence/STEP-03-01/`: acceptance.md、report.md、test-results.txt、environment.json、changes.md、traceability.md（要件-テスト対応表）、baseline.md（ベースライン記録）、frozen-example.json（書式の例。**利用者の承認による凍結ではない**）

## 変更していないもの
- `tests/fixtures/`（FROZEN.sha256 と一致）、設計書、計画書、`~/.claude/**`、同期キャッシュ、プラグイン、利用者の実際の状態ディレクトリ・Skill、Claude の設定ファイル、Skill 配布物 `skill/scriptfy/`（`/scriptfy` の引数は増やしていない）。権利・承認・分類・分析のコード（02-01〜02-04）の動き。リポジトリの中に `.claude` ディレクトリは作っていない。Claude Code は起動していない
