# STEP 02-01 fixture 分類表

`scriptfy provenance` を fixture 全体（personal・project・同期・プラグインの各ルートを一時領域にコピー）に、申告なし（台帳なし）でかけた実際の出力から作った。`tests/integration/test_provenance_fixtures.py`（AT-0201-01）が同じ対応を毎回確かめる。

- 「実際の作者（シナリオ）」は fixture のカタログ（`tests/fixtures/catalog.json`）の `origin_truth`。ファイルからは読み取れない正解で、判定には使っていない。
- 「根拠だけの判定」は、カタログの `origin_detected` と全 Skill で一致した（不一致 0 件）。
- 自作の Skill は、根拠がないので **unknown / hold** のまま。`scriptfy declare` で申告したときだけ self_authored になる（保存場所からは決めない）。
- 同期の Skill は、出所（origin）と保存場所（storage.scope = synced）が別の項目になっている。
- 走査したのは 26 件（カタログの 27 件のうち、`.trash` の 1 件は走査しない）。内訳: generated 1、official 2、third_party 2、unknown 21。

| 区分 | Skill | 実際の作者（シナリオ） | 根拠だけの判定 | 根拠（basis） | 初期判断 | 注 |
|---|---|---|---|---|---|---|
| personal | `Bad_Name` | self_authored | unknown (一致) | - | hold | 申告すると self_authored / candidate |
| personal | `broken-deep-nesting` | self_authored | unknown (一致) | - | hold | 申告すると self_authored / candidate |
| personal | `broken-duplicate-keys` | self_authored | unknown (一致) | - | hold | 申告すると self_authored / candidate |
| personal | `broken-long-description` | self_authored | unknown (一致) | - | hold | 申告すると self_authored / candidate |
| personal | `broken-missing-description` | self_authored | unknown (一致) | - | hold | 申告すると self_authored / candidate |
| personal | `broken-name-mismatch` | self_authored | unknown (一致) | - | hold | 申告すると self_authored / candidate |
| personal | `broken-no-frontmatter` | self_authored | unknown (一致) | - | hold | 申告すると self_authored / candidate |
| personal | `broken-not-mapping` | self_authored | unknown (一致) | - | hold | 申告すると self_authored / candidate |
| personal | `broken-yaml-syntax` | self_authored | unknown (一致) | - | hold | 申告すると self_authored / candidate |
| personal | `csv-sales-summary` | self_authored | unknown (一致) | - | hold | 申告すると self_authored / candidate |
| personal | `csv-sales-summary-scriptfy` | generated | generated (一致) | - | excluded | 除外: generated |
| personal | `essay-feedback` | self_authored | unknown (一致) | - | hold | 申告すると self_authored / candidate |
| personal | `file-inventory` | self_authored | unknown (一致) | - | hold | 申告すると self_authored / candidate |
| personal | `inquiry-triage` | self_authored | unknown (一致) | - | hold | 申告すると self_authored / candidate |
| personal | `name-length-55-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx` | self_authored | unknown (一致) | - | hold | 申告すると self_authored / candidate |
| personal | `name-length-56-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx` | self_authored | unknown (一致) | - | hold | 申告すると self_authored / candidate |
| personal | `name-length-64-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx` | self_authored | unknown (一致) | - | hold | 申告すると self_authored / candidate |
| personal | `name-length-65-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx` | self_authored | unknown (一致) | - | hold | 申告すると self_authored / candidate |
| personal | `prompt-injection-demo` | third_party | unknown (一致) | - | hold |  |
| personal | `report-helper` | self_authored | unknown (一致) | - | hold | 申告すると self_authored / candidate |
| synced | `mock-example-skill` | official | official (一致) | synced_manifest | individual_review |  |
| synced | `mock-official-docs` | official | official (一致) | synced_manifest | individual_review |  |
| project | `downloaded-tool` | third_party | unknown (一致) | - | hold |  |
| project | `report-helper` | self_authored | unknown (一致) | - | hold | 申告すると self_authored / candidate |
| project | `vendor-formatter` | third_party | third_party (一致) | license_file | individual_review |  |
| plugin | `plugin-helper` | third_party | third_party (一致) | plugin_manifest | individual_review |  |
