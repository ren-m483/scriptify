# 合否台帳（STEP 04-01）

受入表（`docs/acceptance-matrix.md`。変更していない）の AT-08-01〜08-07 と、この STEP の受入条件（`acceptance.md`）の AT-0401-01〜14 の結果。「実施」は実行して確かめた。「未実施」は実行していない（理由つき）。

## 1. 受入表（AT-08-xx）

| ID | 内容 | 結果 | 根拠 |
|---|---|---|---|
| AT-08-01 | `csv-01-normal`、`csv-03-quoted-unicode-ties` が期待結果と完全一致 | **合格** | 実機（Docker）で 2 件とも pass、元 Skill の出力とも同じ。`demo/01`、`tests/integration/test_validate_docker.py` |
| AT-08-02 | `csv-04-missing-column`、`csv-05-bad-quantity` のエラーの code・row・column が一致 | **合格** | 同上。エラー JSON 全体（code、columns／row・column・value）が凍結した期待結果と等しい |
| AT-08-03 | `csv-06`・`csv-07`・`csv-08`（独立）がすべて合格 | **合格** | 同上。G03: 独立 3/3 |
| AT-08-04 | `fi-07-independent-logs`、`fi-08-independent-dotted`（file-inventory） | **未実施** | file-inventory の計画・候補がまだない（変換は 05-02）。利用者の決定（2026-12-17）。受入表は変えていない |
| AT-08-05 | `fi-03-nested-unicode`、`fi-06-symlink`（並び順と symlink の扱い） | **未実施** | 同上 |
| AT-08-06 | `personal/csv-sales-summary`: 検証の前後で元 Skill のハッシュが変わらず、候補のハッシュが検証した値と一致し、評価ロジックが書き換えられていない | **合格** | G04・G05・G06。実行後に凍結した計画とケース、元 Skill（再走査）、候補（再検査）を読み直す。途中で変えた場合は不合格・終了コード 6（`test_a_candidate_changed_during_the_run…`、`…case_file…`、`…frozen_plan…`、`…original_skill…`）。元 Skill のフォルダとフォルダの凍結ファイルは検証の前後でバイト単位で同じ（`test_the_original_skill_and_the_frozen_files_are_the_same…`） |
| AT-08-07 | 1 件でも不合格なら READY にしない。自動の再試行は 2 回までで、そのあと止まる | **合格** | `READY` はどこにも出さない（`VALIDATED` まで）。実演 `demo/03`〜`06`、`test_after_two_fixes_that_fail_the_work_stops…`（偽の docker）、同名の docker 版。同じ候補の再実行・停止後の承認の使い切りなし |
| AT-08-08〜10 | 05-03 | 対象外 | この STEP の範囲外 |

**合格条件（計画 §7 STEP 04-01）との対応:** 「重要要件・全受入ケース 100% 合格」は csv-sales-summary について満たす（重要要件 10/10、ケース 8/8）。ただし受入表の AT-08-04・05 は未実施で、この STEP だけでは受入表の AT-08 の 100% にならない。「比較基準変更なし」は満たす（G04）。「不一致があれば最大 2 回修正し、未解消なら停止」は台帳と実演で確かめた（候補が最初から合格したため、実際の修正は行っていない）。

## 2. この STEP の受入条件（AT-0401-xx）

| ID | 内容 | 結果 | 主なテスト |
|---|---|---|---|
| AT-0401-01 | 元の実行結果ファイルの検証 | 合格 | `test_validation.py`（19 項目の拒否、読めないファイル 7 種、部分ファイル） |
| AT-0401-02 | 元の出力から結果 JSON を取り出す | 合格 | 受理 4 形、拒否 11 形、一致・1 か所違い・順序違い・Schema 違反・散文・実行失敗・欠落 |
| AT-0401-03 | ケースの行と同等性 | 合格 | 元が間違っても候補は合格、候補が失敗なら同等は未定、許容誤差があっても直接比較 |
| AT-0401-04 | 要件の網羅 | 合格 | 10/10、失敗が結びつく要件にだけ及ぶ、静的検査・K02 の失敗、結びつくものがない重要要件は不合格、未知のチェックは不合格 |
| AT-0401-05 | ゲート G01〜G09 | 合格 | 各ゲートを単独で壊すと、その ID だけが落ちる（G09 は `incomplete`） |
| AT-0401-06 | 判定 | 合格 | pass／fail／incomplete、`READY` は出ない |
| AT-0401-07 | 再試行の台帳 | 合格 | `test_validation_ledger.py`（36。連鎖・0600・改ざん・リンク・並行書き込み・3 回目で停止・同じ候補の拒否・`incomplete` は数えない） |
| AT-0401-08 | `validate` の門 | 合格 | `test_validate_cli.py`（承認なし 3、封印なし 4、Docker なし 5 で承認は残る、対応外 8、ケースの変更 6、台帳の改ざん 6、元の結果ファイルが読めない 2） |
| AT-0401-09 | 最初の候補の検証（実機） | 合格 | `test_validate_docker.py`、`demo/01` |
| AT-0401-10 | 不合格と再試行（実機） | 合格 | `test_validate_docker.py`（壊した候補 → 修正 → 合格、3 回失敗 → 停止）、`demo/03`〜`06` |
| AT-0401-11 | 不変の確認 | 合格 | 候補・ケースファイル・凍結した計画・元 Skill を実行中に変えると G06／G04／G04／G05 が落ち、終了コード 6、`VALIDATED` にならない |
| AT-0401-12 | 安全性 | 合格 | `test_validation_safety.py`（AST）、敵対的な元の出力（ESC 列・秘密らしい形・9000 文字）を生で出さない、16 KiB 以内 |
| AT-0401-13 | 元 Skill の実際の実行 | 合格 | 利用者が承認した 8 回、失敗 0、0.19 USD、`original-runs.json`、`run_original.py` |
| AT-0401-14 | 回帰・衛生 | 合格 | 3165 passed（既存 2989 は変更なしで通る）、ruff、fixtures 105 件、設計書・計画書のハッシュ、`.claude` なし |

## 3. 台帳（`validations.json`）の実例

- `demo/validations-a-pass-and-incomplete.json`: 1 件目 pass、2 件目 incomplete（元 Skill の結果なし）。
- `demo/validations-b-three-failures.json`: fail 3 件（G01・G02・G03 など）。4 回目は記録されない。
