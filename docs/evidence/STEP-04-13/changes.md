# STEP 04-13（臨時）の変更ファイル

コミットはしていない（承認待ち）。`src/`・実装計画書・受入表は変更していない。

## 設計書（利用者の指示による変更）
- `docs/01_Scriptfy_設計書.md`: §9.2（ランタイム契約）の末尾に 1 段落を追加（2 行の追加）。設計書のハッシュ: `6e7134e1…` → `c75190bd9b382e2bc757e7f9bcebebd3208fcb2309a3d33354e6467138207910`。

## 文書
- `docs/decisions/0010-stop-point-v0.2-redesign.md`: §17。
- `docs/development-status.md`: 04-13（臨時）の行、決定ログ、最終更新、合計。

## テスト
- 追加: `tests/unit/test_design_section_9_2.py`（9）。
- 変更した既存のテスト 1 検査: `tests/unit/test_design_section_8_2.py::test_taking_the_paragraph_out_gives_exactly_the_old_design`（§9.2 の追記も除くように広げた）。ほかの既存のテストは変更していない。

## 追加（証拠）
- `docs/evidence/STEP-04-13/`: `acceptance.md`（実行の前）、`report.md`、`pass-fail-ledger.md`、`test-results.txt`、`environment.json`、`changes.md`、`progress.md`。

## 変更していないもの
`src/`、`tests/fixtures/`（105 件）、実装計画書、受入表、候補・計画・世界、`~/.claude/skills/**`、`synced/`、プラグイン、Claude の設定、認証情報。
