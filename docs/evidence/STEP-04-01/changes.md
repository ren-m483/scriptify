# STEP 04-01 の変更ファイル

コミットはしていない（承認待ち）。

## 追加（ソース）
- `src/scriptfy/validation.py`（494 行）— 回帰の判定（純粋。ファイルを読まず、何も起動しない）。元 Skill の実行結果ファイルの検証（`read_original`）、元の出力から結果 JSON を取り出して凍結した期待結果と照合（`extract_result`・`judge_original`）、ケースごとの行、重要要件の網羅（ケースと独立ケースとチェック K01・K02）、ゲート G01〜G09、判定（`pass`／`fail`／`incomplete`）。`READY` は出さない。
- `src/scriptfy/validation_ledger.py`（188 行）— `validations.json`（ハッシュの連鎖・0600・ロック）。再試行の上限（3 回目の失敗で停止、失敗した候補は再実行しない、`incomplete` は数えない）。記録のときにもロックの中で確かめる。

## 変更（ソース）
- `src/scriptfy/cli.py` — `convert validate`（`--original-results FILE`）。`convert run` の門を `_run_context`（環境確認まで）と `_use_approval`（承認の使い切り）に分け、`run` と `validate` で共用した（`run` の振る舞いは変えていない。既存のテストで確認）。再試行の確認は承認より前、実行のあとに計画・元 Skill・候補を読み直す（`_after_run`）、台帳へ記録、終了コード（0 / 4 / 6 / 7）。
- `src/scriptfy/isolated_run.py` — `run_one` と `run_all` に `keep_result`（既定は `False`。結果ファイルを解析した値を `result_value` に残す。`run` の出力は変わらない）。
- `src/scriptfy/reporting.py` — `convert_validate_table`（判定・ケース・ゲート・重要要件・台帳）。`convert_run_table` に `name` 引数（停止の表示を共用）。

## 追加（文書・証拠）
- `docs/specs/validation.md`、`docs/decisions/0005-regression-validation.md`（提案。承認で採用）
- `docs/evidence/STEP-04-01/`: `acceptance.md`（実装の前に書いた）、`report.md`、`test-results.txt`、`environment.json`、`changes.md`、`regression-report.md`（回帰レポート）、`pass-fail-ledger.md`（合否台帳）、`run_original.py`（元 Skill を 1 ケース 1 回動かす手順）、`original-runs.json`（その記録。パスとセッション ID は含まない）、`demo/`（Docker 実機での実演 6 件と、その台帳 2 件）

## 変更（文書・台帳）
- `docs/development.md`（`convert validate` の記述）、`docs/development-status.md`（台帳）

## 追加（テスト）
- `tests/unit/test_validation.py`（97）、`tests/unit/test_validation_ledger.py`（36）
- `tests/integration/test_validate_cli.py`（30。偽の docker とケースの実行の置き換えで、`validate` の門・判定・台帳・再試行・実行中の変更・表示を確かめる）、`tests/integration/test_validate_docker.py`（6、docker。実際に記録した元 Skill の出力で検証する）
- `tests/security/test_validation_safety.py`（4。AST）

## 変更した既存のテスト（強めただけ。期待値のゆるめ・削除ではない）
- `tests/security/test_runner_safety.py` — 判定モジュールが「プロセスを起動せず・ソケットを開かず・`open` を呼ばない」ことを確かめる対象（PURE）に `validation.py` と `validation_ledger.py` を足した（+2 件）。
- `tests/integration/test_isolated_run_gates.py` — `keep_result` のテスト 1 件を足した（既存の件は変えていない）。

## 変更していないもの
- `tests/fixtures/`（FROZEN.sha256 105 件一致）、設計書・実装計画書（ハッシュ 9aa727b1c6f16c33 / e191d59a589de861）、`docs/acceptance-matrix.md`、`~/.claude/**`、同期キャッシュ、プラグイン、認証情報、元 Skill（インストールも変更もしていない。本文をモデルに渡しただけ）。リポジトリに `.claude` はない。
