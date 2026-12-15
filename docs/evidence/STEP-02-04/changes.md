# STEP 02-04 の変更ファイル

コミットはしていない（承認待ち）。

## 追加（配布物）
- `skill/scriptfy/SKILL.md`、`skill/scriptfy/references/commands.md`、`skill/scriptfy/references/analysis-document.md`

## 追加（ソース）
- `src/scriptfy/analyze.py` — 分析の依頼（許可）と拒否の組み立て、分析文書の保存先 `document_path`。ファイルを開かず、何も実行せず、何も書かない

## 変更（ソース）
- `src/scriptfy/cli.py` — `analyze` を追加。`classify --analysis -`（標準入力）を追加（既存のコマンドの動きは変えていない）
- `src/scriptfy/analysis.py` — `read_stdin` を追加（既存の関数は変更なし）
- `src/scriptfy/reporting.py` — `analyze_table` を追加。`classification_table` の凡例を、阻害要因があるときだけ出すよう変更

## 追加・変更（スキーマ・文書）
- 追加: `schemas/analyze.schema.json`、`docs/specs/skill-interface.md`、`docs/procedures/install-v0.1.md`
- 変更: `docs/development.md`（`/scriptfy` と `analyze` の説明）、`docs/development-status.md`（台帳）

## 追加（テスト）
- `tests/unit/test_analysis_stdin.py`
- `tests/integration/test_analyze_cli.py`、`tests/integration/test_skill_package.py`
- `tests/security/test_analyze_safety.py`

## 変更した既存のテスト
- なし（既存の 1090 件は期待値を変えずに合格）

## 証拠
- `docs/evidence/STEP-02-04/`: acceptance.md、report.md、test-results.txt、environment.json、changes.md、e2e.md、e2e-analysis-document.json（実機で Claude が作った分析文書。合成 Skill のもの）
- 生の E2E ログ（`stream-json`）はリポジトリに入れていない（セッション ID・パスを含むため）

## 変更していないもの
- `tests/fixtures/`（FROZEN.sha256 と一致）、設計書、計画書、`~/.claude/**`、同期キャッシュ、プラグイン、利用者の実際の状態ディレクトリ・Skill、Claude の設定ファイル。権利・承認・申告・分類のコード（02-01〜02-03）。リポジトリの中に `.claude` ディレクトリは作っていない。
