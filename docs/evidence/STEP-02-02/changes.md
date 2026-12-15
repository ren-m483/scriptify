# STEP 02-02 の変更ファイル

コミットはしていない（承認待ち）。

## 追加（ソース）
- `src/scriptfy/rights.py` — ライセンス文の読み取りと権利の判定（`read_terms`、`license_terms`、`file_rights`、`assess`、`basis_hash`）
- `src/scriptfy/policy.py` — 操作別のゲート（`authorize`、`consume`、`build`、`report`、`EXTERNAL_CONVERSION_OPEN`、警告文、拒否の理由）
- `src/scriptfy/approvals.py` — 承認の台帳（`grant`、`exclude`、`consume`、`read`）
- `src/scriptfy/approve.py` — `approve` の対話（制御端末だけ。承認を作る唯一の呼び出し元）

## 変更（ソース）
- `src/scriptfy/cli.py` — `rights`、`approve`、`authorize` を追加
- `src/scriptfy/declarations.py` — 台帳の共通部分を取り出した（`read_file`、`mutate`、`_parse` の判定関数の引数化）。02-01 の動作は変えていない
- `src/scriptfy/inventory.py` — Skill に `license_terms` を追加、`NOT_COLLECTED` から外した
- `src/scriptfy/reporting.py` — `rights_table` を追加

## 追加・変更（スキーマ・文書）
- 追加: `schemas/rights.schema.json`、`docs/specs/rights.md`
- 変更: `schemas/inventory.schema.json`（`license_terms`）、`docs/specs/inventory.md`、`docs/development.md`、`docs/development-status.md`

## 追加（テスト）
- `tests/rights_helpers.py`
- `tests/unit/test_rights_terms.py`、`test_rights_model.py`、`test_policy_gate.py`、`test_approvals_store.py`
- `tests/integration/test_rights_fixtures.py`、`test_approve_cli.py`
- `tests/security/test_policy_safety.py`

## 変更（既存テスト。期待値を新しい仕様に合わせた 3 件。report.md 参照）
- `tests/integration/test_inventory_cli.py`、`tests/integration/test_inventory_scopes.py`

## 証拠
- `docs/evidence/STEP-02-02/`: acceptance.md、report.md、test-results.txt、environment.json、changes.md、rights-table.md

## 変更していないもの
- `tests/fixtures/`（FROZEN.sha256 と一致）、設計書、計画書、`~/.claude/**`、同期キャッシュ、プラグイン、実際の状態ディレクトリ。リポジトリの中に `.claude` ディレクトリは作っていない。
