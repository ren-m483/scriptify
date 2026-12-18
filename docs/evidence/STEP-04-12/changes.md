# STEP 04-12（臨時）の変更ファイル

コミットはしていない（承認待ち）。`src/` は変更していない。設計書・実装計画書・計画は変更していない。

## 文書
- `docs/decisions/0010-stop-point-v0.2-redesign.md`: §16（04-12 の決定・結果・READY の訂正・限界）。
- `docs/development-status.md`: 04-12（臨時）の行、04-07・04-09・04-10・04-11 の行に訂正の注記（既存の文章は変えていない）、決定ログ、最終更新、合計。

## 候補
- `docs/examples/candidate-direct/csv-sales-summary-scriptfy/SKILL.md`: 手順 1 を G（CSV のあるフォルダを `--out` に渡す。`mkdir` なし）に変更。`scripts/run.py` は変更なし（`39713d70…`）。

## テスト
- 置き換え（決定の置き換え。ADR 0010 §16.1）: `tests/unit/test_candidate_skill_folder_step.py`（E の検査 → G の検査、5 件）。
- 追加: `tests/unit/test_remeasure_tools_0412.py`（14）、`tests/integration/test_wrappers_0412.py`（12）、`tests/security/test_remeasure_safety_0412.py`（49）、`tests/security/test_launch_safety_0412.py`（23）。
- ほかの既存のテストは変更していない。

## 追加（証拠）
- `docs/evidence/STEP-04-12/`: `acceptance.md`（実行の前）、`report.md`、`pass-fail-ledger.md`、`test-results.txt`、`environment.json`、`changes.md`、`progress.md`、`plan/`（04-07 とバイト一致）、`e2e/`（04-11 の複製。`wrappers.py`・`sessions.py`・`run_launch.py` を実物に合わせて変更。`run_launch.py` には起動の後で `--ai-less` を追加）、`results/`（検証・計測・判定・起動・AI なしの実行・復元の記録。利用者のホームのパスは `~` に置き換えた）。

## 変更していないもの
`src/`、`tests/fixtures/`（105 件）、設計書、実装計画書、受入表、既存のテストの期待値（上の 1 ファイルを除く）、`docs/evidence/STEP-04-07/e2e/` と `STEP-04-11/e2e/`、`~/.claude/skills/**`、`synced/`、プラグイン、Claude の設定、認証情報。

## リポジトリの外（実測の世界。残してある）
`~/Projects/scriptfy-e2e-0412`: 適用は復元済み（`plugin/skills` は空）。台帳・作業フォルダは記録として残す。
