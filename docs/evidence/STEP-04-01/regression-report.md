# 回帰レポート: csv-sales-summary（STEP 04-01）

- **日付:** 2026-12-17。**対象:** 最初の候補 `csv-sales-summary-scriptfy`（`docs/examples/candidate/`）、凍結した計画（`docs/examples/plan/csv-sales-summary.json`）の 8 ケース（独立 3 件を含む）、重要要件 R01〜R10。
- **方法:** `scriptfy convert validate`（実機の Docker）。元 Skill の実行結果は、元の `SKILL.md` をモデル（Claude Code 2.1.333、claude-sonnet-5-5）に渡して、凍結した各ケースの入力で 1 回ずつ動かした記録（`original-runs.json`。利用者が承認した 8 回）。実演の全出力は `demo/` にある。
- **基準:** 凍結した期待結果（手計算。`tests/fixtures/cases/csv-sales-summary/HAND-CALC.md`）。元 Skill の出力は並べて示すだけで、合否は決めない（ADR 0005 決定 1）。

## 1. 結果

| 項目 | 結果 |
|---|---|
| 判定 | **pass（`VALIDATED`。`READY` ではない）** — `demo/01-pass-with-real-original-runs.txt`、終了コード 0 |
| ケース | 8/8 合格（独立 3/3） |
| 重要要件 | 10/10（R10 は静的検査 K01 と隔離実行 K02） |
| ゲート | G01〜G09 すべて通過 |
| 元 Skill との同等 | 8/8 同じ（候補の結果ファイルと元の出力の JSON が、凍結した比較の規則で等しい） |
| 元 Skill の実行 | 8 回、失敗 0、許可の拒否 0、費用 0.1903 USD（上限 2 USD）、合計 55.7 秒 |
| 外部への副作用 | なし（全ケースで `/out` は `result.json` だけ、制限による停止なし、コンテナは残らない） |

## 2. ケースごと

| ケース | 種類 | 候補 | 元 Skill | 同等 | 確かめたこと |
|---|---|---|---|---|---|
| csv-01-normal | 正常 | pass | pass | 同じ | 3 地域、売上順（AT-08-01） |
| csv-02-header-only | 境界（空入力） | pass | pass | 同じ | データなし: 0 と空の一覧 |
| csv-03-quoted-unicode-ties | 境界 | pass | pass | 同じ | 引用符・日本語・同点の並び順・空行・数量 0（AT-08-01） |
| csv-04-missing-column | 異常 | pass | pass | 同じ | `missing_column`、列名（AT-08-02） |
| csv-05-bad-quantity | 異常（不正入力） | pass | pass | 同じ | `invalid_value`、行・列・値（AT-08-02） |
| csv-06-independent-normal | 独立 | pass | pass | 同じ | 7 行、小数の売上（AT-08-03） |
| csv-07-independent-negative | 独立 | pass | pass | 同じ | 負の数量: 1 行目で停止（AT-08-03） |
| csv-08-independent-three-decimals | 独立 | pass | pass | 同じ | 小数 3 桁: `1.505` を拒否（AT-08-03） |

## 3. 元 Skill が違う場合の扱い（実演ではなく、単体・結合テスト）

元の出力が期待結果と違うとき、候補が合っていれば `pass`（行に「元: differs」と出る）。元の出力が文章つき・JSON 2 つ・空・壊れた JSON・Schema 違反なら、元の側の失敗として場所つきで示す。**今回の 8 回は、すべて期待結果と一致した**ので、実機でこの表示が出た例はない（`tests/unit/test_validation.py`・`tests/integration/test_validate_cli.py` で確認）。

## 4. 失敗と再試行（実演 `demo/03`〜`06`）

候補を壊して 3 回失敗させた（別の誤り: 売上順の逆転、数量の合計 +1、エラーの終了コード 1）。

| 実演 | 結果 | 終了 | 台帳 |
|---|---|---|---|
| 03 売上順が逆 | fail（6/8。G01・G02・G03 が落ちる） | 4 | 失敗 1、修正はあと 2 回 |
| 04 数量の合計 +1 | fail（5/8） | 4 | 失敗 2、あと 1 回 |
| 05 終了コード 1 | fail | 4 | 失敗 3、**停止** |
| 06 正しい候補（新しい承認つき） | 実行せず `retries_exhausted`、承認は使い切らない | 4 | 記録は 3 件のまま |

元 Skill の実行結果がないとき（実演 02）は、候補が 8/8 合格でも `incomplete`（G09 だけ落ちる）、終了コード 4、台帳に `incomplete`（失敗に数えない）。

## 5. この結果が言えないこと

- 元 Skill は 1 ケース 1 回（モデルの出力は毎回違いうる）。反復は 04-02。
- 独立ケースは候補の作成者が見ていた（03-01 から）。
- csv-sales-summary の 1 つだけ。file-inventory（AT-08-04・05）は未実施。
- 実演の承認は補助関数で記録した（利用者の端末での承認ではない）。
- `VALIDATED` は性能を見ていない。`READY` には 04-02 が要る。
