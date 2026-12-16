# STEP 03-02 の変更ファイル

コミットはしていない（承認待ち）。

## 追加（ソース）
- `src/scriptfy/staging.py` — ステージング領域の作成（`reserve`/`create`/`prepare`）、候補の読み取り検査（`inspect`: 構成・manifest・3 つの Schema・SKILL.md・コードの形〔`ast.parse` のみ〕・秘密情報/パス/テストデータ）、`candidate_hash`、`seal`、Claude への依頼（`request`）、`LIMITS`。候補は読むだけで実行・import・評価しない。

## 変更（ソース）
- `src/scriptfy/plan.py` — `contract.output.result{path,description,schema}` を必須に（ADR 0003）。`output_schema_hash` は標準出力 Schema・結果 Schema・結果 path のハッシュ。
- `src/scriptfy/cli.py` — `convert prepare|check|seal`、終了コード 4（候補の不合格）、`approve --plan` の help。
- `src/scriptfy/reporting.py` — `convert_prepare_table`、`convert_check_table`、`convert_seal_table`。
- `src/scriptfy/approvals.py` — `GRANTABLE` に `convert`。
- `src/scriptfy/policy.py` — `convert` の PRODUCT/DATA_HANDLING。
- `src/scriptfy/approve.py` — `--plan` を `plan` と `convert` で許可。

## 追加・変更（計画・スキーマ・文書・例）
- 変更: `docs/examples/plan/csv-sales-summary.json`（出力契約を設計 §9.2 に合わせ、結果ファイルを足した。plan_hash が変わった）、`schemas/plan.schema.json`、`docs/specs/plan.md`、`docs/development.md`、`docs/development-status.md`（台帳）
- 追加: `docs/decisions/0003-output-envelope.md`、`docs/specs/candidate.md`
- 追加: 最初の候補 `docs/examples/candidate/csv-sales-summary-scriptfy/`（`SKILL.md`、`scripts/run.py`、`input|output|result.schema.json`、`scriptfy.manifest.json`〔封印前の雛形。candidate_hash は null〕）

## 追加（テスト）
- `tests/staging_helpers.py`
- `tests/unit/test_plan_output_contract.py`、`tests/unit/test_staging.py`
- `tests/integration/test_convert_cli.py`、`tests/integration/test_output_contract_example.py`
- `tests/security/test_staging_safety.py`

## 変更した既存のテスト（決定による期待値の更新。削除・閾値の緩和なし）
- `tests/unit/test_plan_model.py`、`tests/integration/test_plan_example.py`（出力契約の形、ADR 0003）
- `tests/unit/test_approvals_store.py`、`tests/integration/test_approve_cli.py`（convert 承認の解禁）

## 証拠
- `docs/evidence/STEP-03-02/`: acceptance.md、report.md、test-results.txt、environment.json、changes.md、demo/（一時の配置での prepare → check → seal の実出力、`files.txt`＝生成差分、`diff-stat.txt`）

## 変更していないもの
- `tests/fixtures/`（FROZEN.sha256 105 件一致）、設計書・実装計画書、`~/.claude/**`、同期キャッシュ、プラグイン、認証情報、元 Skill。リポジトリに `.claude` はない。
