# 変換計画 `plan.json`・凍結・承認の仕様

- **版:** STEP 03-01（2026-12-15）、出力契約を STEP 03-02（2026-12-16、ADR 0003）で修正。`schema_version: 1`。機械可読のスキーマ: `schemas/plan.schema.json`（形だけ。数・重複・追跡・ケースのファイルは `scriptfy.plan` が検査する）。最初の計画: `docs/examples/plan/csv-sales-summary.json`。
- **関連:** 設計書 §8.4（変換計画の契約）・§11.1（ベースライン、独立ケース）・§11.2（評価ロジックを実行後に書き換えない）・§15（`plan` は計画凍結時に承認）、ADR 0002 §3〜§4、`docs/specs/rights.md`（承認とゲート）、受入 `docs/evidence/STEP-03-01/acceptance.md`。
- **範囲:** 計画の検査、要件-テスト対応表、計画とケースのハッシュの固定、固定後の確認、計画のハッシュに結びつけた承認。**候補の生成・実行、元 Skill の実行はしない**（03-02 以降、04-01・04-02）。AI は呼ばない。計画は **データ** で、書かれた「承認済み」「自作」などは何も変えない（T-01）。

## 1. 流れ

1. Claude（または人）が `plan.json` を書く。元の仕様から手で作った期待値（`HAND-CALC.md`）と、元 Skill の手順の分解（`classify` の分析）が材料。
2. `scriptfy plan check PLAN --cases-root DIR` で形・数・追跡・ケースのファイルのハッシュを調べる。読み取り専用。
3. 利用者が端末で `scriptfy approve SKILL_ID --operation plan --plan PLAN <ルート>` を実行する。計画の要約とハッシュが表示され、`plan` と入力すると、**その計画のハッシュに結びついた** 1 回限りの承認が記録される。
4. `scriptfy plan freeze PLAN --cases-root DIR <ルート> --state-dir DIR` が、ゲート（権利 → 承認。承認は計画のハッシュに一致するもの）を通してから、凍結ファイルを新規に作る。承認はここで使い切る。
5. 候補ができたあとも、`scriptfy plan verify FROZEN --cases-root DIR` で、計画・評価基準・ケースが凍結のときのままだと確かめられる。

## 2. 計画文書（入力）

UTF-8 の JSON、256 KiB まで。キーの重複、NaN、未知のキー、制御文字・書式文字（どのキー・文字列にも）は拒否。リンクと通常でないファイルは開かない。

| キー | 内容 |
|---|---|
| `schema_version` | 1 |
| `source` | `skill_id`、`source_hash`（計画が前提とする Skill の内容。違えば凍結しない）、`spec_files`（根拠にするファイル） |
| `planner` | `kind`（`llm`/`human`）、`label`（自己申告） |
| `goal` | 変換の目的 |
| `requirements[1..40]` | `id`（`R01`…）、`title`、`statement`、`kind`（`behavior`/`safety`）、`critical`、`source_ref{file,locator}`。重要な要件が 1 つ以上 |
| `contract` | `input{description,schema}`、`output{format: json, description, schema, result{path, description, schema}}`（ADR 0003: `schema` は標準出力のサマリー〔設計 §9.2 の 6 キー、`needs_ai` は常に偽〕、`result` は出力領域に書く結果ファイル〔元 Skill の結果と同じ形。`path` は 1 つの安全なファイル名〕）、`errors[]{code,when,fields,behavior}`、`side_effects[]`、`data_classification`（`public`/`internal`/`personal`/`confidential`/`synthetic`）、`allowed_paths{read[],write[]}`、`allowed_domains[]`、`dependencies{runtime,packages[]}`、`remaining_ai_judgment[]` |
| `spec_gaps[0..20]` | 元の仕様が決めていないこと（`id` は `G01`…、`topic`、`handling`）。ここに書いた挙動は比較もテストもしない |
| `comparison` | 評価基準: `method`（`parsed_json_equal`）、`ordered_arrays`、`numeric_tolerance`、`normalizations[]`、`rationale` |
| `cases[5..50]` | 生成に使うケース: `id`、`category`（`normal`/`abnormal`/`boundary`）、`requirement_ids[]`、`purpose`、`input_sha256`、`expected_sha256`。3 つの category を各 1 件以上 |
| `held_out[2..50]` | **独立ケース**（生成に使わない）。`id`、`category`、`requirement_ids[]`、`input_sha256`、`expected_sha256` の **5 つだけ**。目的の文・ファイル名・中身を持てない |
| `checks[0..40]` | ケースでは見られない検証: `id`（`K01`…）、`stage`（`static`/`isolated_run`/`review`）、`requirement_ids[]`、`statement` |
| `efficiency_hypothesis` | `statement`、`metric`、`threshold`、`status`（`unverified` だけ）、`measured_in`。仮説で、結果ではない |
| `original_execution` | 元 Skill の実行: `area`（`test_area_only` だけ）、`requires_user_approval`（真だけ）、`executed`（偽だけ）、`procedure[]`。実行の記録は 04-01・04-02 が別に作る |
| `deploy` | `alias`（`<name>-scriptfy`）、`target`、`original_changed`（偽だけ）、`approval`（`required`） |
| `rollback` | `method`、`approval`（`required`） |
| `approvals_needed` | `plan`/`convert`/`validate`/`benchmark`/`deploy`/`rollback` のうち必要なもの（重複なし） |

`plan_hash` = 計画をキー順に並べ、余分な空白なしの UTF-8 にした JSON の SHA-256（`sha256:<64桁>`）。キーの順序や空白では変わらず、どの値を変えても変わる。

## 3. 追跡（AT-05-09）

- `kind: behavior` の重要な要件は、`cases`（生成側が見るケース）に 1 件以上ある。独立ケースだけでは足りない。
- `kind: safety` の重要な要件は、`checks` に 1 件以上ある（ケースでは代わりにならない）。
- すべてのケース・検証が、1 つ以上の、存在する要件を参照する。
- 欠けは全部まとめて表示する。1 つでもあれば `plan check` は終了コード 2、`freeze` も `approve --plan` も始まらない。

## 4. コマンド

### `scriptfy plan check PLAN --cases-root DIR [--format table|json]`

読み取り専用で何も作らない。`cases-root` の `cases.json`（fixture と同じ形: `cases[]{id, independent, input, expected}`）と実ファイルを照合する。ファイルが plain で `cases-root` の中にあること、ハッシュが計画と一致すること、`independent` の集合が計画の `held_out` と一致すること、`cases.json` に計画にないケースがないことを調べる。JSON: `valid`、`plan_hash`、`errors[]`、`requirements[]`（`id`、`title`、`kind`、`critical`、`cases[]`、`held_out`＝**件数だけ**、`checks[]`）、`counts`。16 KiB まで（超えたら 8）。終了コード: 0 合格、2 不備。

### `scriptfy approve SKILL_ID --operation plan --plan PLAN [ルート] [--state-dir DIR]`

`approve` の規則（端末だけ、承認の前の拒否、確認後の再走査）はそのまま。`--plan` は `--operation plan` のときだけ（ほかは 2）。計画を読み、追跡の欠けがなく、`source` が走査した Skill と一致することを確かめてから（違えば 2）、端末に要約（要件数・重要数、ケース数、独立ケース数、データ分類と読み書きの範囲、ネットワーク、副作用、派生の名前）と `plan_hash` を出す。承認は `plan_hash` に結びつく。確認のあと、計画が変わっていれば 6。`--plan` なしの `plan` 承認は今までどおり（`plan_hash` なし。これでは凍結できない）。

### `scriptfy plan freeze PLAN --cases-root DIR [ルート] [--state-dir DIR] [--format table|json]`

1. 計画の読み取りと検査（不備は 2。承認は使わない）。2. 走査して `source.skill_id` を探す（なければ 2）。内容が `source_hash` と違えば 6。3. `policy.authorize(rec, "plan", plan_hash=…)`。拒否は 3（理由: `no_approval`、`approval_for_other_operation`、`plan_changed`、`approval_expired`、`approval_used`、`source_changed`、`policy_changed`、権利の拒否など）。4. 凍結ファイルが既にある、またはフォルダが使えないときは 2（承認は使わない）。5. 出力が 16 KiB を超えないと確かめてから承認を使い切る（`policy.consume`。台帳が書けなければ 5）。6. `<state-dir>/plans/plan-<plan_hash の先頭 16 桁>.json` を、既存を上書きせずに作る（0600）。

凍結ファイル: `schema_version`、`tool`、`plan_hash`、`plan`（全文）、`frozen{frozen_at, evaluation{comparison_hash, output_schema_hash, cases_hash}, cases[]{id, independent, category, input_sha256, expected_sha256}, generation_inputs[]}`、`approval{operation: plan, consumed: true}`。`generation_inputs` は、候補の生成に渡してよいもの: `plan` と、`cases` の入力・期待値のファイル（`cases-root` からの相対パス）。**独立ケースのファイルは含まない。** 独立ケースは ID・category・要件・2 つのハッシュだけが計画と凍結ファイルにあり、中身は複製しない。画面への出力は要約だけ（JSON: `decision`、`plan_hash`、`frozen_file`、`approval`、`counts`、`evaluation`）。

終了コード: 0 凍結した、2 入力の誤り・不備・既に凍結済み・`--state-dir` が走査するフォルダの中・ルートなし・未知の ID、3 拒否、5 台帳が使えない、6 Skill の内容が計画と違う、8 出力が大きすぎる。

### `scriptfy plan verify FROZEN --cases-root DIR [--format table|json]`

読み取り専用。凍結ファイルの形を調べ、計画から計算し直した `plan_hash`、評価基準のハッシュ、ケースの記録、`generation_inputs`、`cases-root` の実ファイルのハッシュが、記録と一致するかを確かめる。ファイル名の `plan-<16桁>` が `plan_hash` と合うかも見る。1 つでも違えば、違う項目を `changes[]` に挙げて 6。形が不正なら 2。

## 5. 限界

- `plan check` は `contract` の JSON Schema の中身を検証しない（Python の標準ライブラリに JSON Schema の検証がなく、依存を足さない）。期待値が出力 Schema に合うことは、テスト（`tests/schema_check.py`）で最初の計画について確かめた。候補の出力の検証は 03-02 以降。
- 独立ケースの `id` は計画に残る。fixture の名前（`csv-07-independent-negative`）は中身を匂わせる。実際に使う計画では、独立ケースに中立な名前を付ける。ファイルの中身・目的・期待値は計画にも凍結ファイルにもない。
- 凍結は、同じ利用者が状態フォルダのファイルを書き換えることまでは防げない（設計 §16）。`verify` は、変わったことを見つけるためで、変えられないようにするものではない。
- 承認は、凍結ファイルを書く前に使い切る。書き込みが途中で失敗したら、承認は戻らない（再承認が必要。書き込めることは先に確かめる）。
- 元 Skill を実行した記録（ベースラインの実測）はこの仕様の範囲外。計画には、実行の手順と、実行していないことだけがある。

## 出力契約と比較の対象（STEP 03-02、ADR 0003）

- 候補の標準出力は、設計 §9.2 のサマリー（`schema_version`、`status`、`summary`、`artifacts`、`warnings`、`needs_ai`）だけ。`contract.output.schema` がその形。
- 元 Skill と同じ形の結果（`ok` の集計、または `error` の結果）は、出力領域の `contract.output.result.path`（例 `result.json`）に書く。`contract.output.result.schema` がその形。**凍結済み期待値との比較は、この結果ファイルに対して行う。** `comparison` の意味（解析した JSON が等しい）は変わらない。
- 入力エラーのとき、サマリーの `status` は `error`、終了コードは 0 以外。エラーの詳細は結果ファイルに書く。
- `output_schema_hash`（凍結ファイルの `frozen.evaluation`）は、標準出力の Schema、結果の Schema、結果の `path` のハッシュ。どれが変わっても変わる。
- 03-01 の時点の計画（標準出力に結果をそのまま出す形）は、ADR 0003 で置き換えた。
