# STEP 04-14（臨時）の変更ファイル

コミットはしていない（承認待ち）。候補・計画・設計書・実装計画書・受入表は変更していない。

## `src/`（利用者に見せる文字列だけ。動き・終了コード・承認のハッシュは変えていない）
- `src/scriptfy/deployment.py`: `permissions()` に 4 つ目（上書きの警告）。
- `src/scriptfy/approve.py`: `_deploy_lines` に `writes` の 3 行。
- `src/scriptfy/policy.py`: `DATA_HANDLING["deploy"]` に 1 文。

## 文書
- `docs/decisions/0010-stop-point-v0.2-redesign.md`: §18。
- `docs/development-status.md`: 04-14（臨時）の行、決定ログ、最終更新、合計。

## テスト
- 追加: `tests/unit/test_overwrite_warning_0414.py`（6）。既存のテストは変更していない。

## 追加（証拠）
- `docs/evidence/STEP-04-14/`: `acceptance.md`（実行の前）、`report.md`、`pass-fail-ledger.md`、`test-results.txt`、`environment.json`、`changes.md`、`progress.md`。

## 変更していないもの
候補（`run.py`・`SKILL.md`・マニフェスト）、計画、`tests/fixtures/`（105 件）、設計書（`c75190bd…`）、実装計画書、受入表、既存のテスト、実測の世界、`~/.claude/skills/**`、`synced/`、プラグイン、Claude の設定、認証情報。
