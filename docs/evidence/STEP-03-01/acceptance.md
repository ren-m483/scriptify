# STEP 03-01 受入条件（実装・テストの前に書く）

- **作成:** 2026-12-15。テストと実装より先に書いた。失敗したテストの削除・閾値をゆるめることはしない。
- **計画:** 実装計画 §7 STEP 03-01「最初の変換計画とベースライン凍結」。作業: 自作 CSV 集計 fixture を選び、入出力 Schema、期待出力、エラー、権限、処理契約、検証ケース、効率化仮説、元 Skill の実行手順を作成。正常/異常/境界 5 件以上、未使用の独立ケース 2 件以上。成果物: `plan.json`、要件-テスト対応表、期待結果、ベースライン記録。合格条件: 重要要件に未対応テストがない。期待値・評価基準を候補生成前にハッシュで固定。元 Skill の実行はテスト領域のみ、ユーザー承認済み。
- **設計:** §8.4（変換計画の契約）、§11.1（ベースライン、独立ケース、比較の条件）、§11.2（評価ロジックを実行後に書き換えない）、§15（`plan ID` は計画凍結時に承認）。ADR 0002 §3〜§4（期待結果の作り方、凍結の手順）、§6（検証の閾値）。
- **受入表（凍結済み）:** AT-05-08（計画の内容と、候補を作る前の凍結）、AT-05-09（要件の追跡の欠け）、AT-05-10（独立ケースを生成の入力に含めない）。この STEP 専用の AT-0301-xx で細かく割る。

## 1. 範囲

**する:**
1. 変換計画 `plan.json` の形（`schemas/plan.schema.json`、`docs/specs/plan.md`）と、その検査・凍結のコード `src/scriptfy/plan.py`。
2. CLI: `scriptfy plan check`（読み取り専用の検査と要件-テスト対応表）、`scriptfy plan freeze`（承認を受けて凍結）、`scriptfy plan verify`（凍結後に何も変わっていないかの確認）。`scriptfy approve --operation plan --plan FILE`（計画の内容のハッシュに結びつけた承認。端末だけ）。
3. 最初の計画: 自作の合成 fixture `personal/csv-sales-summary`（型 A）の `plan.json`（`docs/examples/plan/csv-sales-summary.json`）。要件、入出力 Schema、エラー、権限、処理契約、ケース 8 件（生成に使う 5 件、独立 3 件）、効率化仮説、元 Skill の実行手順、適用先とロールバックの案。
4. 要件-テスト対応表と、ベースライン記録（凍結した期待値・評価基準のハッシュ、元 Skill の実行手順と「まだ実行していない」こと）。

**しない:** 候補の生成（03-02）、生成コードの実行（03-04）、元 Skill を実際に Claude で動かしての計測（04-01・04-02。利用者の承認のうえで）、実行時の JSON Schema 検証（plan check は Schema の中身を検証しない。期待値が出力 Schema に合うことはテストで確かめる）、B 型の評価基準（`inquiry-triage` は別の計画）、外部の Skill の計画（外部の変換は閉じている）、適用・復元。

## 2. 決めたこと

### 2.1 計画文書 `plan.json`

- UTF-8 の JSON 1 つ、256 KiB まで。キーの重複・NaN・未知のキー・制御文字・書式文字は拒否（分析文書と同じ扱い）。計画は **データ**（T-01）: Scriptfy は実行せず、計画の文が権利・承認・出所を変えることはない。
- 必須の節（設計 §8.4）: `source`（`skill_id`、`source_hash`、`spec_files`）、`goal`、`requirements`、`contract`（`input`＝入力 JSON Schema、`output`＝出力 JSON Schema と形式、`errors`＝失敗時の挙動、`side_effects`、`data_classification`、`allowed_paths`、`allowed_domains`、`dependencies`、`remaining_ai_judgment`）、`spec_gaps`（元の仕様が決めていない挙動と、その扱い）、`comparison`（評価基準）、`cases`（生成に使う）、`held_out`（独立ケース）、`checks`（静的・隔離実行など、ケースでは見られない検証）、`efficiency_hypothesis`、`original_execution`（元 Skill の実行手順）、`deploy`（適用先）、`rollback`、`approvals_needed`。
- `requirements[]`: `id`（`R01`…）、`title`、`statement`、`kind`（`behavior`/`safety`）、`critical`（真偽）、`source_ref`（`spec_files` の中の `file` と `locator`）。重要な要件が 1 つ以上ある。
- `cases[]`（生成に使う）: `id`、`category`（`normal`/`abnormal`/`boundary`）、`requirement_ids`、`purpose`、`input_sha256`、`expected_sha256`。`held_out[]`（生成に使わない）: **`id`、`category`、`requirement_ids`、`input_sha256`、`expected_sha256` だけ**。目的の文、ファイル名、中身を持たない（AT-05-10）。
- 数: `cases` は 5 件以上で、正常・異常・境界を各 1 件以上含む。`held_out` は 2 件以上。ケースの `id` は重複しない。
- **追跡（AT-05-09）:** `kind: behavior` の重要な要件は、`cases` に 1 件以上ある。`kind: safety` の重要な要件は、`checks`（`id`、`stage`＝`static`/`isolated_run`/`review`、`requirement_ids`、`statement`）に 1 件以上ある。ケースと検証が存在しない要件 ID を参照する、ケースが要件を 1 つも参照しない、のも不備。欠けがあれば `plan check` は 2 で、凍結も変換も始まらない。
- `original_execution`: `area` は `test_area_only`、`requires_user_approval` は `true`、`executed` は `false`、`procedure`（元 Skill を別の新しいセッションで、一時の領域の入力ファイルに対して動かす手順の文）。この STEP では元 Skill を実行しない（実行の記録は 04-01・04-02 が別に作る）。
- `efficiency_hypothesis`: `statement`、`metric`、`threshold`（ADR 0002 §6 の通常の適用基準）、`status`（`unverified` のみ）、`measured_in`。仮説であって結果ではない。
- 計画のハッシュ `plan_hash` は、計画文書を正規化した JSON（キーを並べ替え、余分な空白なし、UTF-8）の SHA-256（`sha256:<64桁>`）。キーの順序や空白の違いでは変わらず、どの値を変えても変わる。

### 2.2 `scriptfy plan check PLAN --cases-root DIR [--format table|json]`

- 読み取り専用で、何も作らない。計画を検査し、`cases-root` の実ファイルとハッシュを照合する。`cases-root` には `cases.json`（fixture と同じ形）と、そこから参照されるファイルがある。
- 検査: §2.1 の形と数と追跡。ケースの入力・期待値のファイルがあって、ハッシュが一致する。`cases.json` の `independent` の集合が計画の `held_out` の集合と一致する（独立ケースが生成用に混ざらない、逆に漏れない）。シンボリックリンクと通常でないファイルは開かない。
- 出力: 結果（`valid`）、`plan_hash`、要件-テスト対応表（要件ごとに、重要か、それを見るケースと検証）、ケースの数、独立ケースの数（中身は出さない）、エラー一覧。JSON は `schemas/plan-check.schema.json`（あれば）か仕様書の形。16 KiB まで（超えたら 8）。
- 終了コード: 0 合格、2 計画に不備（エラーを表示。入力の誤りを含む）、8 出力が大きすぎる。

### 2.3 `scriptfy approve SKILL_ID --operation plan --plan FILE [ルート] [--state-dir DIR]`

- 既存の承認の規則（端末だけ、承認の前の拒否、確認後の再走査）をそのまま使う。追加: `--plan` は `--operation plan` のときだけ。計画を読んで検査し（ケースのファイルは見ない）、`source.skill_id` と `source_hash` が走査した Skill と一致しなければ 2。端末に、計画の要約（要件の数と重要な数、ケース数、独立ケース数、権限と副作用、データ分類、適用先）と `plan_hash` を出す。承認は `plan_hash` に結びつく（`approvals.grant(plan_hash=…)`）。`--plan` なしの `plan` 承認は今までどおり（`plan_hash` が null）。

### 2.4 `scriptfy plan freeze PLAN --cases-root DIR [ルート] --state-dir DIR`

- 流れ: 計画の読み取りと検査（2.2 と同じ。不備は 2）→ 走査して `source.skill_id` を探す（なければ 2）、`source_hash` が現在の内容と違えば 6 → `policy.authorize(rec, "plan", plan_hash=…)`。拒否は 3（理由は既存の `REFUSALS` と承認の理由。計画が承認と違えば `plan_changed`）→ 出力ファイルが既にあれば 2（承認を使わない）→ 承認を使い切る（`policy.consume`）→ ファイルを新規に作る（既存を上書きしない）。
- 出力: `<state-dir>/plans/plan-<plan_hash の先頭 16 桁>.json`（0600）。中身: `schema_version`、`plan_hash`、`plan`（計画の全文）、`frozen`（`frozen_at`、`evaluation`＝評価基準のハッシュ、`cases`＝全ケースの ID・生成用か独立か・入力と期待値のハッシュ、`cases_hash`、`generation_inputs`＝候補の生成に渡してよいものの一覧）、`approval`（`operation: plan`、`consumed: true`）、`tool`。独立ケースの ID とハッシュはあるが、中身・ファイル名はない。
- 生成に渡してよいもの（`generation_inputs`）は、`plan.json` 自身と、`cases` のケースのファイルだけ。`held_out` のファイルは含めない（AT-05-10）。
- 終了コード: 0 凍結した、2 入力の誤り・不備・出力が既にある・`--state-dir` が走査するフォルダの中、3 拒否（承認がない・計画が違う・権利など）、5 台帳が使えない、6 Skill の内容が計画と違う、8 出力が大きすぎる。

### 2.5 `scriptfy plan verify FROZEN --cases-root DIR`

- 凍結ファイルを読み、計画から計算し直した `plan_hash`、評価基準のハッシュ、ケースのハッシュ、`generation_inputs` が記録と一致し、`cases-root` の実ファイルのハッシュも一致することを確かめる。読み取り専用。**凍結後に期待値・評価基準・ケースが 1 つでも変わったら**、何が変わったかを表示して 6。一致なら 0。凍結ファイルの形が不正なら 2。

### 2.6 要件-テスト対応表と、ベースライン記録

- 対応表: `plan check` が出す。この STEP の証拠 `docs/evidence/STEP-03-01/traceability.md` に、`csv-sales-summary` の表を載せる（要件・重要か・見るケース・見る検証）。
- ベースライン記録（`baseline.md`）: 凍結した期待値と評価基準のハッシュ、手計算の根拠（`HAND-CALC.md`）、独立ケースの扱い、元 Skill の実行手順と「この STEP では実行していない」理由、実行する場合の条件（テスト領域だけ、利用者の承認）。

## 3. 受入テスト（AT-0301）

| ID | 元 | 内容 | 期待 |
|---|---|---|---|
| AT-0301-01 | §2.1 | 文書の読み取り | 256 KiB 超、UTF-8 でない、重複キー、NaN、未知のキー、制御文字、シンボリックリンク、特殊ファイルは拒否（エラーに場所が出る）。JSON でない・オブジェクトでないも拒否 |
| AT-0301-02 | §2.1 | 必須の節 | `source`・`goal`・`requirements`・`contract`（と中の各キー）・`spec_gaps`・`comparison`・`cases`・`held_out`・`checks`・`efficiency_hypothesis`・`original_execution`・`deploy`・`rollback`・`approvals_needed` のどれが欠けても、その名前を挙げて拒否。キーの型違いも拒否 |
| AT-0301-03 | §2.1 | 要件 | ID 重複、`R` の形でない ID、`kind`・`critical` の誤り、`source_ref` が `spec_files` にないファイル、重要な要件 0 件は拒否 |
| AT-0301-04 | §2.1 | ケースの数と種類 | `cases` が 4 件、正常・異常・境界のどれかが欠ける、`held_out` が 1 件、ID の重複（`cases` と `held_out` の間も）は拒否。5 件と 2 件ちょうどは通る |
| AT-0301-05 | §2.1 | 追跡の欠け（AT-05-09） | 重要な `behavior` の要件を見るケースがない／重要な `safety` の要件を見る検証がない／存在しない要件 ID を参照／要件を 1 つも参照しないケース、のそれぞれで `plan check` は 2、欠けた要件の ID を表示。freeze も始まらない（承認を使わない） |
| AT-0301-06 | §2.1 | 独立ケースの秘匿（AT-05-10） | `held_out` のキーは 5 つだけ（目的・ファイル名・中身を足すと拒否）。計画ファイルの文字列に、独立ケースのファイルの中身、地域名、金額、目的の文が含まれない。`generation_inputs` に独立ケースのファイルがない。`cases` に独立ケースの ID を入れる（`cases.json` の `independent` が真のものが生成用にある）と拒否 |
| AT-0301-07 | §2.1 | 元 Skill の実行の規則 | `area` が `test_area_only` でない、`requires_user_approval` が真でない、`executed` が偽でない、手順が空は拒否。`efficiency_hypothesis.status` が `unverified` でないものは拒否 |
| AT-0301-08 | §2.1 | `plan_hash` | 同じ計画は同じ値。キーの順序・空白を変えても同じ。要件、契約、Schema、ケースのハッシュ、評価基準、仮説、適用先のどれを 1 文字変えても違う値。形は `sha256:<64桁>` |
| AT-0301-09 | §2.2 | ケースのファイルの照合 | ファイルがない、ハッシュが違う、`cases.json` の独立の集合が `held_out` と違う、ファイルがシンボリックリンク、は 2 で、どのケースかを表示。fixture のコピーは通る |
| AT-0301-10 | §2.2 | 出力 | 表に、結果、`plan_hash`、要件-テスト対応表、ケースの数が出る。JSON は仕様の形。独立ケースの中身（ファイル名・目的）は出ない。16 KiB 以下。制御文字はエスケープ。何も作らない（フォルダのスナップショットが変わらない） |
| AT-0301-11 | §2.3 | `approve --plan` | 端末で: 要約と `plan_hash` が表示され、承認が `plan_hash` に結びつく（台帳の `plan_hash` が一致）。端末なしは 3。`--operation analyze` と `--plan` は 2。計画が不正・`source` が違う Skill は 2 で何も記録しない。端末の入力が `plan` 以外は 3。`--plan` なしの承認は `plan_hash` null のまま |
| AT-0301-12 | §2.4 | 承認なしでは凍結しない | 承認なし、`analyze` だけの承認、`plan_hash` なしの承認、別の計画の承認、期限切れ、内容が変わった Skill は 3（理由つき）。何も作られず、承認は使われない |
| AT-0301-13 | §2.4 | 凍結 | 承認のもとで 0。`<state-dir>/plans/plan-<16桁>.json` が 0600 でできる。中身が仕様どおり（`plan_hash`、評価基準のハッシュ、全ケースのハッシュ、`generation_inputs`、`consumed: true`）。台帳に使用済みが記録される。2 回目は 2（既にある。承認は使われない）。承認は 1 回しか効かない |
| AT-0301-14 | §2.4 | 凍結の入力の誤り | 計画の不備は 2、承認も使わない。Skill の内容が計画の `source_hash` と違うと 6。未知の `skill_id` は 2。`--state-dir` が走査するフォルダの中は 2。ルートなしは 2。台帳が壊れていれば 5。凍結ファイルの書き込みに失敗する場合に備え、書き込めることを確かめてから承認を使う |
| AT-0301-15 | §2.5 | 検証 | 凍結直後は 0。凍結後に、期待値のファイル 1 バイト、入力のファイル、`comparison`（凍結ファイル内の計画）、`cases.json` の独立の集合、`generation_inputs` を変えると、変わった項目を挙げて 6。凍結ファイルが壊れていれば 2。ファイル名の `plan_hash` と中身が違えば 6 |
| AT-0301-16 | §2.6 | 最初の計画 | `docs/examples/plan/csv-sales-summary.json` が、fixture のコピーに対する `plan check` で 0（`<ROOT>` の置き換えのあと）。要件は重要を含み、ケースは 8（生成 5、独立 3）。**期待値 8 件すべてが、計画の出力 Schema に合う**（`tests/schema_check.py`）。全ケースの入力から、元の仕様を別に読んだ実装（標準ライブラリ）が期待値と同じ結果を出す（手計算との突き合わせ。生成には使わない） |
| AT-0301-17 | §2.6 | 契約の中身 | 計画に、元の SKILL.md の出力・エラーの形が一致して書かれている。`errors` の `code` が `missing_column`・`invalid_value`。`side_effects` が空、`allowed_domains` が空、`allowed_paths` は入力ファイルの読み取りだけ、`dependencies` が標準ライブラリだけ。`spec_gaps` に、元の仕様が決めていないこと（空のファイル、UTF-8 でない入力、重複した列名など）が少なくとも 3 つあり、それぞれに扱い（テストしない・比較しない）が書いてある |
| AT-0301-18 | 安全 | 読まない・実行しない | `plan` のソースは `eval`/`exec`/`compile`/`subprocess`/`os.system`/ネットワーク/環境変数を使わない（AST）。計画の文の中の「承認済み」「--consume」「自作」は何も変えない。強制のオプション・環境変数がない。出力ファイルは `--state-dir` の下にだけ作る。fixture（`tests/fixtures`）に書かない。`cases-root` は読むだけ |
| AT-0301-19 | 回帰 | Phase 01/02 の回帰 | 既存の 1201 件が期待値を変えずに合格。`approve --plan` を使わない承認の挙動は変わらない |
| AT-0301-20 | 文書 | 仕様書とスキーマ | `docs/specs/plan.md` と `schemas/plan.schema.json` がある。例の計画が Schema に合う（`tests/schema_check.py` の対応するキーワードの範囲）。`docs/development.md` に `plan` の説明 |

## 4. ミューテーション確認（実装後に実施）

次を 1 か所ずつ壊し、対応するテストが失敗することを確かめる: 追跡の検査を外す / 独立ケースを生成用に混ぜる / `held_out` に目的を許す / ハッシュの照合を外す / `plan_hash` の正規化でキーを並べ替えない / 承認の `plan_hash` を結びつけない / 承認を使い切らない / 既存ファイルを上書きする / `verify` が評価基準の変更を見ない / `verify` がケースのファイルを見ない / `generation_inputs` に独立ケースを入れる / 凍結ファイルの権限を緩める / `executed: true` を許す。

## 5. 実行しないこと（はじめから範囲外）

元 Skill の実行（Claude Code の起動を含む）、候補の生成・実行、Docker、実際の `~/.claude/skills` の走査、実際の利用者の Skill の計画、B・C 型の計画、Claude Code の別の版。
