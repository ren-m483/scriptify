# STEP 03-01 要件-テスト対応表（`csv-sales-summary` の最初の計画）

`scriptfy plan check docs/examples/plan/csv-sales-summary.json --cases-root <fixture のコピー>` の出力（終了コード 0）。`plan_hash` は、計画の `source.skill_id` が `personal:<ROOT>/...` のままの例のもの。実際の Skill の ID を入れると値が変わる（`frozen-example.json` のもの）。

| 要件 | 種類 | 重要 | 生成に使うケース | 独立ケース（件数のみ） | 検証 |
|---|---|---|---|---|---|
| R01 必須の列 | behavior | はい | csv-01-normal, csv-04-missing-column | 0 | - |
| R02 空の行と番号 | behavior | はい | csv-01-normal, csv-02-header-only, csv-03-quoted-unicode-ties, csv-05-bad-quantity | 0 | - |
| R03 検証と最初の失敗 | behavior | はい | csv-01-normal, csv-05-bad-quantity | 2 | - |
| R04 正確な売上 | behavior | はい | csv-01-normal | 1 | - |
| R05 地域ごとの集計 | behavior | はい | csv-01-normal, csv-03-quoted-unicode-ties | 1 | - |
| R06 出力の形 | behavior | はい | csv-01-normal, csv-02-header-only, csv-03-quoted-unicode-ties | 1 | - |
| R07 地域の並び順 | behavior | はい | csv-01-normal, csv-03-quoted-unicode-ties | 1 | - |
| R08 引用符つきの項目と余分な列 | behavior | はい | csv-03-quoted-unicode-ties | 0 | - |
| R09 エラー出力の形 | behavior | はい | csv-04-missing-column, csv-05-bad-quantity | 2 | - |
| R10 読み取り専用・ネットワークなし | safety | はい | - | 0 | K01（静的、03-03）、K02（隔離実行、03-04） |

元の SKILL.md の手順 1〜5 は R01〜R05 に 1 対 1。Input は R08、Output は R06・R07・R09。

## 読み方と限界

- 重要な要件 10 件すべてに、ケースまたは検証が 1 件以上ある（追跡の欠け 0）。
- **R10 の検証（K01・K02）は名前だけで、まだ存在しない**。03-03（静的）と 03-04（隔離実行）で実装する。計画が求めているのは「検証が計画に書かれ、要件に結びついていること」までで、実行結果ではない。04-01 は、K01・K02 が実際に実行され合格したことを適用の条件にする必要がある。
- **R04（正確な十進計算）を生成側が見るのは csv-01-normal の 1 件だけ**。浮動小数点の誤差が出やすい例（19.99 × 3）は独立ケース csv-06 にあり、生成側からは見えない。独立ケースで見つかる弱点は、生成のやり直しの理由になる。生成側のケースを増やすには fixture の凍結の手順（ADR 0002 §4）が要る。
- R03 の「最初の失敗で止まる」順序（region → quantity → unit_price）を見るのは csv-05（quantity）と独立ケース 2 件。region の空欄は、どのケースにも出てこない（SKILL.md の手順 3 の最初の規則）。これは fixture にないケースで、`spec_gaps` ではなく**未カバー**として残る（残課題）。
- 独立ケースのラベル（csv-06 など）は計画にある。中身（入力・期待値・目的）は計画にも凍結ファイルにもない。
