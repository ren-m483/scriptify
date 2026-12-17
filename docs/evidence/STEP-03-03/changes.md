# STEP 03-03 の変更ファイル

コミットはしていない（承認待ち）。

## 追加（ソース）
- `src/scriptfy/security.py` — 静的セキュリティ検査（規則集 `static-1`、21 規則 + notes 3）。候補の**文字列だけ**を読む（ファイルを開かない。候補を実行・import・評価しない。`compile()` は構文の誤りを見つけるためだけで、できたコードオブジェクトは捨てる）。`analyze(texts, document)` と `report(analysis, document)`。import は許可リスト方式、`os`/`sys` の属性も許可リスト。

## 変更（ソース）
- `src/scriptfy/staging.py` — 03-02 の最小検査（禁止モジュール・呼び出し・秘密・パスの表と `_code_problems`/`_text_problems`）を削除し、`security.analyze` の指摘を `problems` に載せる。`result["static"]`（`security.report`）を追加。`problems_total` は表示の上限を超えた指摘も数える。`LIMITS` を更新（古い「03-03 が本物の検査」の文言を削除）。
- `src/scriptfy/cli.py` — `convert check`/`seal` の JSON に `static` を追加。
- `src/scriptfy/reporting.py` — 表に静的検査の節（判定、規則別件数、K01/K02 の結果、notes、「静的合格は実行許可ではない」、見つけられないこと）。

## 追加・変更（文書・台帳）
- 追加: `docs/specs/security-static.md`（規則、許可リスト、見つけられないこと、実行許可との関係）
- 変更: `docs/specs/candidate.md`（検査の節を静的検査への参照に、出力に `static`）、`docs/development.md`、`docs/development-status.md`（台帳）

## 追加（テスト）
- `tests/static_corpus.py`（悪意のある合成候補・正常な候補・限界の例を**文字列**で保持。ファイルとして置かない）
- `tests/unit/test_security.py`
- `tests/integration/test_static_check_cli.py`
- `tests/security/test_security_module_safety.py`

## 変更した既存のテスト（期待値は変えていない。削除・閾値の緩和なし）
- `tests/unit/test_staging.py` — 2 件のテスト（`test_a_package_the_plan_lists_may_be_imported`、`test_ordinary_standard_library_code_passes`）のサンプルコードが「使っていない import」だったため、import したものを使うように直した。テストが確かめること（計画の packages は import できる／標準ライブラリだけの普通のコードは通る）と期待値（問題なし）は同じ。新しい lint 規則 L002 に合わせた入力の修正。

## 証拠
- `docs/evidence/STEP-03-03/`: acceptance.md、report.md、test-results.txt、environment.json、changes.md、static-report.md（実際の出力から作成）、demo/

## 変更していないもの
- `tests/fixtures/`（FROZEN.sha256 105 件一致）、設計書・実装計画書、`~/.claude/**`、同期キャッシュ、プラグイン、認証情報、元 Skill、`policy.py`・`approvals.py`・`approve.py`・`plan.py`（静的な結果を読まない）。リポジトリに `.claude` はない。
