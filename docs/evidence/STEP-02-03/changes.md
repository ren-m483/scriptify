# STEP 02-03 の変更ファイル

コミットはしていない（承認待ち）。

## 追加（ソース）
- `src/scriptfy/analysis.py` — 分析文書の検証（`parse`、`check_files`、`read_file`、`AnalysisError`）
- `src/scriptfy/classification.py` — 型・点数・区分・資格・比較・順位（`derive_type`、`determinism_value`、`score`、`band`、`band_of_range`、`summarize`、`compare`、`build`、`compact`、`parse_frequency`、`NotAccepted`）

## 変更（ソース）
- `src/scriptfy/cli.py` — `classify` を追加（既存のコマンドは変更なし）
- `src/scriptfy/reporting.py` — `classification_table` を追加（`import json` を追加）

## 追加・変更（スキーマ・文書）
- 追加: `schemas/classification.schema.json`、`docs/specs/classification.md`、`docs/examples/analysis/`（4 件の合成例）
- 変更: `docs/development.md`（`classify` の説明）、`docs/development-status.md`（台帳）

## 追加（テスト）
- `tests/analysis_helpers.py`
- `tests/unit/test_analysis_model.py`、`tests/unit/test_classification_rules.py`
- `tests/integration/test_classify_fixtures.py`、`tests/integration/test_classify_examples.py`
- `tests/security/test_classify_safety.py`

## 変更した既存のテスト
- なし（既存の 788 件は期待値を変えずに合格）

## 証拠
- `docs/evidence/STEP-02-03/`: acceptance.md、report.md、test-results.txt、environment.json、changes.md、classification-table.md

## 変更していないもの
- `tests/fixtures/`（FROZEN.sha256 と一致）、設計書、計画書、`~/.claude/**`、同期キャッシュ、プラグイン、実際の状態ディレクトリ、権利・承認・申告のコード。リポジトリの中に `.claude` ディレクトリは作っていない。
