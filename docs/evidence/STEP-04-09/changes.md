# STEP 04-09（臨時）の変更ファイル

コミットはしていない（承認待ち）。

## 設計書・文書
- `docs/01_Scriptfy_設計書.md`: §8.2 の末尾に提案 6『事前の見込み（効果の余地）』を追記（追記以外は 1 文字も変えていない）。ハッシュ: `9aa727b1c6f16c33…` → `6e7134e17297b477…`。実装計画書は不変。
- `docs/decisions/0010-stop-point-v0.2-redesign.md`: §13（04-09 の決定・結果・限界・残る決定）。
- `docs/acceptance-matrix.md`: AT-10-11 の行を追加（既存の行は不変。STEP 欄は 04-05、注記あり）。
- `docs/development-status.md`: 04-09（臨時）の行、決定ログ、最終更新。
- `docs/examples/candidate-direct/csv-sales-summary-scriptfy/scripts/run.py`: `from __future__ import annotations` を 1 行追加（計算は不変）。

## `src/`
- `src/scriptfy/staging.py`: 任意キー `runtime.min_python` の検証、`inspect` の結果に `min_python`。
- `src/scriptfy/hostpython.py`（新規）: この計算機の `python3` の版を聞く（`subprocess.run` 1 か所）。
- `src/scriptfy/deployment.py`: 停止 `host_python_too_old`・`host_python_unknown`、`host_python_fact`、`decide` の確認、プレビューの本文。
- `src/scriptfy/deploy_gate.py`: `gather` が `host_python` の事実を持つ。
- `src/scriptfy/cli.py`: 宣言があるときだけ `hostpython.probe()` を呼ぶ。
- `src/scriptfy/reporting.py`: プレビューの『Python:』の行。
- `src/scriptfy/runner.py`: 変更なし。

## テスト
- 追加: `tests/unit/test_design_section_8_2.py`（4）、`tests/unit/test_min_python.py`（66）、`tests/integration/test_deploy_python_cli.py`（8）、`tests/unit/test_candidate_python_floor.py`（17）、`tests/security/test_runner_safety.py` に 1 件。
- 変更: `tests/security/test_runner_safety.py` の既存の 1 件に**狭い例外**（`hostpython.py` だけ）。`tests/direct_helpers.py` は直接候補のマニフェストに `min_python` を足した。ほかの期待値は変えていない。

## 証拠
- `docs/evidence/STEP-04-09/`: `acceptance.md`（実行の前）、`report.md`、`pass-fail-ledger.md`、`test-results.txt`、`environment.json`、`changes.md`、`progress.md`、`e2e/install_candidate.py`、`results/`（検証・計測・適用・起動・復元の記録。利用者のホームのパスは `~` に置き換えた）。

## 変更していないもの
実装計画書、`tests/fixtures/`（105 件）、既存のテストの期待値、封印した 04-07 の候補、元の Skill、`~/.claude/skills/**`、`synced/`、プラグイン、Claude の設定、認証情報。

## リポジトリの外（実測の世界。残してある）
`~/Projects/scriptfy-e2e-0409`: 適用先 `plugin/skills` は復元で空。台帳・作業フォルダは記録として残す。
