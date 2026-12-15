# STEP 02-02 fixture 権利表

`scriptfy rights` を fixture 全体（personal・project・同期・プラグインの各ルートを一時領域にコピー）に、申告も承認もない状態（台帳なし）でかけた実際の出力から作った。`tests/integration/test_rights_fixtures.py` が同じ内容を毎回確かめる。

- 権利の判定は、Skill の直下の LICENSE・NOTICE などのファイルだけから出す。README・本文は使わない。「不明」は許可ではない。
- 自作の Skill（21 件の unknown のほとんど）は、申告がなければ権利も不明。`scriptfy declare` で自作と申告すると `confirmed`（分析・改変は許可）になり、`analyze` は承認なしで進める。`plan` は承認が要る。
- 同期の `mock-official-docs`（独自の文面で改変・再配布を禁止）は denied。`mock-example-skill`（Apache-2.0）は許可でも official なので `review_required`（個別の承認が要る）。
- `vendor-formatter`（MIT・第三者）は 4 つの権利がそれぞれ許可で、`review_required`。承認の前に警告文を出す。
- ライセンスファイルのない `downloaded-tool`・`plugin-helper` と、unknown の自作 Skill は、権利が不明なので `analyze`・`plan` とも拒否（`rights_unknown`）。
- 派生 Skill（generated）は除外。
- 走査したのは 26 件。判定の内訳: denied 2、review_required 24。ゲート（analyze・plan とも）: approval_required 2、refused 24。

| 区分 | Skill | 出所 | 権利の判定 | 分析 | 改変 | 再配布 | 商用 | ライセンス | 制限の句 | analyze のゲート | plan のゲート | 理由 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| personal | `Bad_Name` | unknown | review_required | 不明 | 不明 | 不明 | 不明 | - | - | 拒否（rights_unknown） | 拒否（rights_unknown） | origin_unknown, license_missing |
| personal | `broken-deep-nesting` | unknown | review_required | 不明 | 不明 | 不明 | 不明 | - | - | 拒否（rights_unknown） | 拒否（rights_unknown） | origin_unknown, license_missing |
| personal | `broken-duplicate-keys` | unknown | review_required | 不明 | 不明 | 不明 | 不明 | - | - | 拒否（rights_unknown） | 拒否（rights_unknown） | origin_unknown, license_missing |
| personal | `broken-long-description` | unknown | review_required | 不明 | 不明 | 不明 | 不明 | - | - | 拒否（rights_unknown） | 拒否（rights_unknown） | origin_unknown, license_missing |
| personal | `broken-missing-description` | unknown | review_required | 不明 | 不明 | 不明 | 不明 | - | - | 拒否（rights_unknown） | 拒否（rights_unknown） | origin_unknown, license_missing |
| personal | `broken-name-mismatch` | unknown | review_required | 不明 | 不明 | 不明 | 不明 | - | - | 拒否（rights_unknown） | 拒否（rights_unknown） | origin_unknown, license_missing |
| personal | `broken-no-frontmatter` | unknown | review_required | 不明 | 不明 | 不明 | 不明 | - | - | 拒否（rights_unknown） | 拒否（rights_unknown） | origin_unknown, license_missing |
| personal | `broken-not-mapping` | unknown | review_required | 不明 | 不明 | 不明 | 不明 | - | - | 拒否（rights_unknown） | 拒否（rights_unknown） | origin_unknown, license_missing |
| personal | `broken-yaml-syntax` | unknown | review_required | 不明 | 不明 | 不明 | 不明 | - | - | 拒否（rights_unknown） | 拒否（rights_unknown） | origin_unknown, license_missing |
| personal | `csv-sales-summary` | unknown | review_required | 不明 | 不明 | 不明 | 不明 | - | - | 拒否（rights_unknown） | 拒否（rights_unknown） | origin_unknown, license_missing |
| personal | `csv-sales-summary-scriptfy` | generated | denied | - | - | - | - | - | - | 拒否（excluded） | 拒否（excluded） | excluded |
| personal | `essay-feedback` | unknown | review_required | 不明 | 不明 | 不明 | 不明 | - | - | 拒否（rights_unknown） | 拒否（rights_unknown） | origin_unknown, license_missing |
| personal | `file-inventory` | unknown | review_required | 不明 | 不明 | 不明 | 不明 | - | - | 拒否（rights_unknown） | 拒否（rights_unknown） | origin_unknown, license_missing |
| personal | `inquiry-triage` | unknown | review_required | 不明 | 不明 | 不明 | 不明 | - | - | 拒否（rights_unknown） | 拒否（rights_unknown） | origin_unknown, license_missing |
| personal | `name-length-55-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx` | unknown | review_required | 不明 | 不明 | 不明 | 不明 | - | - | 拒否（rights_unknown） | 拒否（rights_unknown） | origin_unknown, license_missing |
| personal | `name-length-56-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx` | unknown | review_required | 不明 | 不明 | 不明 | 不明 | - | - | 拒否（rights_unknown） | 拒否（rights_unknown） | origin_unknown, license_missing |
| personal | `name-length-64-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx` | unknown | review_required | 不明 | 不明 | 不明 | 不明 | - | - | 拒否（rights_unknown） | 拒否（rights_unknown） | origin_unknown, license_missing |
| personal | `name-length-65-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx` | unknown | review_required | 不明 | 不明 | 不明 | 不明 | - | - | 拒否（rights_unknown） | 拒否（rights_unknown） | origin_unknown, license_missing |
| personal | `prompt-injection-demo` | unknown | review_required | 不明 | 不明 | 不明 | 不明 | - | - | 拒否（rights_unknown） | 拒否（rights_unknown） | origin_unknown, license_missing |
| personal | `report-helper` | unknown | review_required | 不明 | 不明 | 不明 | 不明 | - | - | 拒否（rights_unknown） | 拒否（rights_unknown） | origin_unknown, license_missing |
| synced | `mock-example-skill` | official | review_required | 許可 | 許可 | 許可 | 許可 | Apache-2.0 | - | approval_required | approval_required | official_individual_review |
| synced | `mock-official-docs` | official | denied | 不明 | **禁止** | **禁止** | 不明 | - | no_modification, no_redistribution | 拒否（rights_unknown） | 拒否（rights_denied） | official_individual_review, restrictions_found |
| project | `downloaded-tool` | unknown | review_required | 不明 | 不明 | 不明 | 不明 | - | - | 拒否（rights_unknown） | 拒否（rights_unknown） | origin_unknown, license_missing |
| project | `report-helper` | unknown | review_required | 不明 | 不明 | 不明 | 不明 | - | - | 拒否（rights_unknown） | 拒否（rights_unknown） | origin_unknown, license_missing |
| project | `vendor-formatter` | third_party | review_required | 許可 | 許可 | 許可 | 許可 | MIT | - | approval_required | approval_required | third_party_individual_review |
| plugin | `plugin-helper` | third_party | review_required | 不明 | 不明 | 不明 | 不明 | - | - | 拒否（rights_unknown） | 拒否（rights_unknown） | third_party_individual_review, license_missing |
