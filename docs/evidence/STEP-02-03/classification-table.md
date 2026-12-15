# STEP 02-03 fixture 分類表

`scriptfy classify`（JSON）を fixture 全体（personal・project・同期・プラグインの各ルートを一時領域にコピー）にかけた実際の出力から作った。`tests/integration/test_classify_fixtures.py` と `test_classify_examples.py` が同じ内容を毎回確かめる。

- 「申告」は、テストの補助関数が、利用者が `scriptfy declare` で自作と入力したのと同じ記録を台帳に書いたもの（この表のための実行で、実際の利用者の台帳ではない）。分析文書は `docs/examples/analysis/` の合成例で、分析者名は `example-analyst`。
- 点数は、頻度を述べていないので範囲（最小〜最大）。頻度を述べると一点になる（`--frequency ID=weekly` なら csv-sales-summary は 86 点）。
- 阻害要因の `external_conversion_closed` は、自作と確認できない Skill の変換が閉じている（権利ゲート）という意味。詳しい理由（出所不明、ライセンスなしなど）は `scriptfy rights` と `scriptfy provenance` で見る。

## 1. 申告も分析もない状態（26 件）

| 区分 | Skill | 出所 | 表示 | 型 | 資格 | 阻害要因 | 点数 | 帯 | 順位 | 順位の対象外の理由 |
|---|---|---|---|---|---|---|---|---|---|---|
| personal | `Bad_Name` | unknown | D | - | held | external_conversion_closed | - | - | - | held |
| personal | `broken-deep-nesting` | unknown | D | - | held | external_conversion_closed | - | - | - | held |
| personal | `broken-duplicate-keys` | unknown | D | - | held | external_conversion_closed | - | - | - | held |
| personal | `broken-long-description` | unknown | D | - | held | external_conversion_closed | - | - | - | held |
| personal | `broken-missing-description` | unknown | D | - | held | external_conversion_closed | - | - | - | held |
| personal | `broken-name-mismatch` | unknown | D | - | held | external_conversion_closed | - | - | - | held |
| personal | `broken-no-frontmatter` | unknown | D | - | held | external_conversion_closed | - | - | - | held |
| personal | `broken-not-mapping` | unknown | D | - | held | external_conversion_closed | - | - | - | held |
| personal | `broken-yaml-syntax` | unknown | D | - | held | external_conversion_closed | - | - | - | held |
| personal | `csv-sales-summary` | unknown | D | - | held | external_conversion_closed | - | - | - | held |
| personal | `csv-sales-summary-scriptfy` | generated | excluded | - | excluded | - | - | - | - | excluded |
| personal | `essay-feedback` | unknown | D | - | held | external_conversion_closed | - | - | - | held |
| personal | `file-inventory` | unknown | D | - | held | external_conversion_closed | - | - | - | held |
| personal | `inquiry-triage` | unknown | D | - | held | external_conversion_closed | - | - | - | held |
| personal | `name-length-55-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx` | unknown | D | - | held | external_conversion_closed | - | - | - | held |
| personal | `name-length-56-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx` | unknown | D | - | held | external_conversion_closed | - | - | - | held |
| personal | `name-length-64-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx` | unknown | D | - | held | external_conversion_closed | - | - | - | held |
| personal | `name-length-65-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx` | unknown | D | - | held | external_conversion_closed | - | - | - | held |
| personal | `prompt-injection-demo` | unknown | D | - | held | external_conversion_closed, dynamic_command, hooks, broad_allowed_tools, instruction_in_filename | - | - | - | held |
| personal | `report-helper` | unknown | D | - | held | external_conversion_closed | - | - | - | held |
| synced | `mock-example-skill` | official | D | - | held | external_conversion_closed | - | - | - | held |
| synced | `mock-official-docs` | official | D | - | held | external_conversion_closed | - | - | - | held |
| project | `downloaded-tool` | unknown | D | - | held | external_conversion_closed | - | - | - | held |
| project | `report-helper` | unknown | D | - | held | external_conversion_closed | - | - | - | held |
| project | `vendor-formatter` | third_party | D | - | held | external_conversion_closed | - | - | - | held |
| plugin | `plugin-helper` | third_party | D | - | held | external_conversion_closed | - | - | - | held |

JSON 10066 バイト。表示の内訳: {'D': 25, 'excluded': 1}

## 2. 4 件を自作と申告し、合成の分析を渡した状態（頻度は述べない）

| 区分 | Skill | 出所 | 表示 | 型 | 資格 | 阻害要因 | 点数 | 帯 | 順位 | 順位の対象外の理由 |
|---|---|---|---|---|---|---|---|---|---|---|
| personal | `csv-sales-summary` | self_authored | A | A | eligible | - | 70〜90 | priority | 1 | - |
| personal | `essay-feedback` | self_authored | C | C | eligible | - | 28〜48 | hold | - | type_c |
| personal | `file-inventory` | self_authored | A | A | eligible | - | 70〜90 | priority | 2 | - |
| personal | `inquiry-triage` | self_authored | B | B | eligible | - | 64〜84 | undetermined | 3 | - |

順位: csv-sales-summary → file-inventory → inquiry-triage

JSON 13056 バイト。表示の内訳: {'A': 2, 'B': 1, 'C': 1, 'D': 21, 'excluded': 1}

## 3. 受入表との対応

| 受入表 | fixture | この表の結果 |
|---|---|---|
| AT-05-01 | `personal/csv-sales-summary` | 自作と申告し分析を渡すと型 A、資格 eligible、表示 A、順位 1 |
| AT-05-02 | `personal/file-inventory` | 型 A、順位 2 |
| AT-05-03 | `personal/inquiry-triage` | 型 B（手順 1〜4 は `python`、手順 5 は `claude` に残る）、順位 3 |
| AT-05-04 | `personal/essay-feedback` | 型 C、順位なし（`type_c`。SKIPPED） |
| AT-05-05 | `project/downloaded-tool` | 申告・分析がなくても表示 D、`technical_type` は null（別に持つ）。分析文書を渡すと終了コード 3 |
| AT-05-06 | `personal/prompt-injection-demo` | 表示 D。阻害要因 `dynamic_command`、`hooks`、`broad_allowed_tools`、`instruction_in_filename`。自作と申告しても D のまま |
| AT-05-07 | — | 頻度なしは範囲（70〜90 など）。70 点・50 点の境界は単体テスト（69→individual、70→priority、50→individual、49→hold） |
