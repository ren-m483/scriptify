# STEP 04-08（臨時）の変更ファイル

コミットはしていない（承認待ち）。`src/` は変更していない。設計書・実装計画書は変更していない。

## 文書
- `docs/decisions/0003-output-envelope.md`: §9.2 の読みの確認（2026-12-18）を追記。
- `docs/decisions/0010-stop-point-v0.2-redesign.md`: §11（提案 6 の修正案の草案）、§12（04-08 の結果）。状態の行を更新。
- `docs/development-status.md`: 04-08（臨時）の行、決定ログ、最終更新。

## 追加
- `docs/evidence/STEP-04-08/`: `acceptance.md`（実行の前）、`report.md`、`pass-fail-ledger.md`、`test-results.txt`、`environment.json`、`changes.md`、`progress.md`、`e2e/run_launch.py`、`results/`（`deploy.txt`、`launch.json`、`launch-stream.jsonl`、`cli-run.json`、`rollback.txt`、`rollback-again.txt`、`spend.jsonl`。利用者のホームのパスは `~` に置き換えた）。
- `tests/security/test_launch_safety.py`（12 件）。

## 変更していないもの
`src/`、`tests/fixtures/`（105 件）、設計書、実装計画書、既存のテスト、受入表、封印した候補、計画、元の Skill、`~/.claude/skills/**`、`synced/`、プラグイン、Claude の設定、認証情報。

## リポジトリの外（実測の世界。残してある）
`~/Projects/scriptfy-e2e-0407`: 適用先 `plugin/skills` は復元で空。台帳・作業フォルダ（`work/launch`、`work/cli-run`）は記録として残す。
