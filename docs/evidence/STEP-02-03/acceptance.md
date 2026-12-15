# STEP 02-03 受入条件（実装・テストの前に書く）

- **作成:** 2026-12-15。テストと実装より先に書いた。失敗したテストの削除・閾値をゆるめることはしない。
- **計画:** 実装計画 §6 STEP 02-03「処理分解・A/B/C/D判定・変換順位」。設計 §8.1（手順の分解、A/B/C/D）、§8.2（順位）、§8.3（技術選択）、§7.2・§7.3（権利ゲートが先）。
- **受入表（凍結済み）:** AT-05-01〜07。AT-05-08〜10 は 03-01 の担当で、この STEP の対象ではない。

## 1. 範囲

**する:** Claude（または人）が作る構造化された分析文書を検証して受け入れる Schema、手順の単位への分解の検証、決定性・頻度・効果・検証可能性・保守容易性の評価と点数、技術候補、阻害要因、A/B/C の導出と D（保留）の判定、変換順位、異なる分析の比較（人が確認する）、分類レポート（`scriptfy classify`）、合成例。権利ゲートを先に適用する。

**しない:** Skill 本文の読み取りと分析そのもの（Claude が行う。Scriptfy は本文を読まず、AI を呼ばない）、変換計画（03-01）、コード生成・実行、承認の作成・消費、Claude Code からの起動（02-04）、会話ログの利用（将来のオプトイン機能）。**自動変換はしない。**

## 2. 決めたこと（設計が「初期案」「目安」としている値を含む）

### 2.1 分析文書（入力）

- 1 つの Skill についての JSON。**Scriptfy が検証して初めて受け入れる。** 未知のキー、型の誤り、範囲外、重複キー、NaN、過大（64 KiB 超）、UTF-8 でない、制御文字・書式文字を含む文字列、シンボリックリンクのファイルは拒否（終了コード 2）。
- キー: `schema_version`（1）、`skill_id`、`source_hash`（`sha256:` + 64 桁）、`analyst`（`kind`: `llm` / `human`、`label` 1〜64 文字。自己申告で、検証しない）、`claimed_type`（A/B/C。分析者の主張）、`units`（1〜40 件）、`techniques`、`scores`、`blockers`。
- 単位（`units[]`）: `unit_id`（`u1`…。重複不可）、`title`、`purpose`、`inputs`、`outputs`、`conditions`、`exceptions`、`external_dependencies`、`side_effects`（各 10 件まで）、`determinism`（`deterministic` / `judgment` / `unclear`）、`judgment_note`（`judgment` のとき必須、それ以外は null）、`source_refs`（1〜5 件、`file` は走査した Skill のファイル一覧にあるものだけ、`locator` は 1〜80 文字）、`verification`。設計 §8.1 の項目に対応する。意味のある例外を推測で消さないため、曖昧な単位は `unclear` にする。
- 技術候補（`techniques[]`）: `unit_ids` と `technique`（`python` / `posix_sh` / `playwright` / `reuse_existing` / `claude`）と `rationale`。すべての単位が 1 回ずつ現れる。`deterministic` の単位はコード側（`claude` 以外）、`judgment` と `unclear` の単位は `claude` のまま（AI 判断の残存）。
- 評価（`scores`）: `effect`、`verifiability`、`maintainability`。それぞれ `value`（0〜5 の整数。真偽値は不可）と `rationale`（1〜300 文字）。**`frequency`（頻度）、`determinism`（決定性）、権利・資格・表示の型・順位のキーは分析文書に書けない**（あれば拒否）。
- 阻害要因（`blockers[]`）: `category`（`safety` / `environment` / `spec_unclear`。**`rights` は書けない。権利は Scriptfy が政策から決める**）、`detail`、`source_refs`（任意）。分析文書は阻害要因を**増やす**ことだけができ、Scriptfy が決めた阻害要因を**消せない**。

### 2.2 Scriptfy が決めるもの（分析者の主張に任せない）

- **決定性の点（0〜5）:** 単位のうち `deterministic` の割合から `(10×決定的 + 総数) ÷ (2×総数)`（整数の切り捨て）。`judgment` と `unclear` は決定的に数えない。
- **頻度の点（0〜5）:** 利用者が `--frequency ID=VALUE` で述べた値だけ。`daily`=5、`weekly`=4、`monthly`=3、`quarterly`=2、`yearly`=1、`rarely`=0、`unknown`=未知。**述べていなければ未知。** 既定値で埋めない。
- **点数:** 決定性 6×v、頻度 4×v、効果 4×v、検証可能性 4×v、保守容易性 2×v（合計 100 点。設計 §8.2 の 30/20/20/20/10 を 0〜5 に比例換算した整数）。頻度が未知のときは **最小**（頻度 0）と **最大**（頻度 5）の範囲で示し、一点の値を作らない。
- **区分:** 70 点以上 `priority`（優先候補）、50〜69 点 `individual`（個別判断）、49 点以下 `hold`（保留）。範囲の両端が同じ区分ならその区分、違えば `undetermined`（取りうる区分を並べる）。
- **A/B/C（`technical_type`）:** 単位から導く。分析者の `claimed_type` は参考で、食い違えば `claimed_type_differs` として人の確認を求める（導いた値を使う）。
  1. `unclear` の単位が 1 つでもある → **C**（`spec_insufficient`。十分な仕様が得られない）
  2. 決定的でない単位がなく全部 `deterministic` → **A**
  3. `deterministic` の単位がない → **C**（`judgment_centered`）
  4. それ以外（決定的な単位と `judgment` の単位が混在） → **B**
  「変換利益が小さい」は型ではなく点数の区分（`hold`）で表す。
- **資格（`eligibility`）:** `eligible` / `held` / `excluded`。**D はこの `held` のときの表示**で、`technical_type` とは別に持つ。`held` の阻害要因（`category`）:
  - `rights`: 政策ゲートの `convert` に対する承認の前の拒否（`policy.refusal_before_approval`）。出所が不明、自作と確認できない、ライセンス不明・禁止、組織の管理、内容を読めていない、など
  - `safety`: 棚卸しの警告 `dynamic_command`、`hooks`、`broad_allowed_tools`、`instruction_in_filename`（利用者の申告・承認では消えない）
  - `environment`、`spec_unclear`: 分析文書が挙げたもの
  **権利・安全性は点数で相殺できない。** 点数が高くても `held` は変わらない。
- **表示（`display_type`）:** `excluded`（Scriptfy 自身・派生）、`D`（`held`）、`A`/`B`/`C`（`eligible` で分析を受け入れたとき）、null（`eligible` だが分析がない: `not_analyzed`）。
- **権利ゲートが先:** 分析文書を受け入れるのは、政策ゲートの `analyze` が `allowed`、`approved`、または承認が使用済み（`approval_used`）のときだけ。それ以外（除外、承認なし、期限切れ、ハッシュ変更、権利の拒否、台帳が信用できない）は、文書を受け入れず終了コード 3（理由つき）。分析文書の `source_hash` が現在の内容と違えば `analysis_stale`（3）。**分析文書を渡さない `classify` は、権利・安全性の資格だけを示す（本文も分析文書も読まない）。**
- **異なる分析の比較:** 同じ Skill に複数の分析文書（2〜4 件）が渡されたら、導いた型、阻害要因の種類、効果・検証可能性・保守容易性の値、決定性の点を比べる。**1 つでも違えば `disagree`**: どれも採用せず、平均もせず、違いと各分析者の根拠を並べ、`review_required: true`、点数・順位なし。人が確認し、採用する分析を 1 つだけ渡し直す。全部一致なら `agree`（1 件目の根拠を使う）。
- **順位:** `eligible` で、分析を 1 つ（または一致）受け入れ、型が A か B で、`claimed_type_differs` などの確認要求がなく、区分が `hold` と確定していない（`undetermined` は含む）もの。点数の最小の降順、最大の降順、`skill_id` の順。順位の確かさ（`order_certain`）は、自分の最小が、それより下の順位の最大以上のときだけ true。型が C、`held`、`excluded`、未分析、確認が必要、`hold` は順位を付けず理由（`not_ranked_reason`）を示す。

### 2.3 コマンド

`scriptfy classify [ルート] [--state-dir DIR] [--skill-id ID]... [--analysis FILE]... [--frequency ID=VALUE]... [--format table|json]`

- 読み取り専用。何も作らず（状態ディレクトリも）、承認を作らず・消費せず、分析文書のファイルを書き換えない。強制・上書きのオプションはない。
- 分析文書を渡さなければ、全 Skill の資格だけ。JSON は、分析のない Skill では判定の結果だけに小さくする（26 件で 16 KiB 以下にするため。実装中に、完全な形では 17 KB になり 16 KiB を超えたので決めた）。超えたら 8（`--skill-id` で絞る）。
- 終了コード: 0 成功、2 入力の誤り（分析文書の不備、未知の Skill ID、頻度の値）、3 分析文書を受け入れられない（理由つき）、8 出力が大きすぎる。

## 3. 受入テスト

| ID | 元 | 内容 | 期待結果 |
|---|---|---|---|
| AT-0203-01 | 設計 §8.1 | 分析文書の受け入れ | 例の文書が検証を通る。未知のキー、型の誤り、範囲外、重複キー、NaN、過大、非 UTF-8、制御文字、シンボリックリンク、`unit_id` の重複、存在しない `source_refs.file`、`judgment` に `judgment_note` なし、技術候補の欠落・重複・不整合は、すべて 2 で拒否。メッセージに箇所が出る |
| AT-0203-02 | 設計 §8.2 | 分析者が決められないもの | `frequency`、`determinism`、`technical_type`、`eligibility`、`display_type`、`rights`、`rank`、`score` のキー、`rights` の阻害要因は 2 で拒否。本文中の「approved」「self_authored」「eligible」などの語は何も変えない |
| AT-0203-03 | AT-05-01 | CSV 集計 | `csv-sales-summary`（自作と申告済み、全単位が決定的）は technical_type A、eligibility eligible、表示 A |
| AT-0203-04 | AT-05-02 | ファイル一覧 | `file-inventory` は A |
| AT-0203-05 | AT-05-03 | 混合型 | `inquiry-triage`（手順 1〜4 は決定的、5 は judgment）は B。技術候補は手順 1〜4 が `python`、5 が `claude`。AI 判断が残ることが出力にある |
| AT-0203-06 | AT-05-04 | 創作判断 | `essay-feedback`（すべて judgment）は C（`judgment_centered`）。SKIPPED（順位なし、理由 `type_c`）。自動変換の提案をしない |
| AT-0203-07 | AT-05-05 | 権利不明 | `project/downloaded-tool` は表示 D。`technical_type` は null（分析なし）で、`eligibility` と別に持つ。阻害要因に `rights`。分析文書を渡しても（承認がなければ）3 で受け入れない |
| AT-0203-08 | AT-05-06 | 安全上の阻害要因 | `personal/prompt-injection-demo` は D。阻害要因に `safety`（4 つの警告）。**利用者が自作と申告しても D のまま**。点数が高くても変わらない |
| AT-0203-09 | AT-05-07 | 頻度未知 | 頻度を述べなければ `frequency: unknown` で、点数は最小・最大の範囲。一点の点数を出さない。区分が確定しなければ `undetermined` と取りうる区分。頻度を述べると範囲でなく一点（`min == max`）になる |
| AT-0203-10 | AT-05-07 | 境界 | 69→individual、70→priority、50→individual、49→hold（頻度を述べた場合）。範囲 49〜69 は `undetermined`（hold と individual）。範囲 70〜90 は priority |
| AT-0203-11 | 設計 §8.1 | 型の導出 | 全部 deterministic→A、混在→B、deterministic なし→C、`unclear` が 1 つ→C（`spec_insufficient`）。`claimed_type` と違えば導いた型を使い、`claimed_type_differs` で人の確認を求める（順位なし） |
| AT-0203-12 | 設計 §8.2 | 点数の計算 | 決定性の点は単位の割合から、点数は 6/4/4/4/2 の重み。0 と 5 の端、丸め（`(10d+n)//2n`）を確かめる |
| AT-0203-13 | 設計 §8.2 | 点数で相殺しない | 点数が 100 でも、権利・安全性・阻害要因があれば D・順位なし。分析文書の阻害要因（`environment`、`spec_unclear`）は D にする。Scriptfy が決めた阻害要因は、分析文書で消せない |
| AT-0203-14 | 計画「権利ゲート優先」 | 分析の受け入れ | 自作と確認済みなら受け入れる。第三者は承認があれば受け入れ、使用済みでも受け入れる。承認なし・期限切れ・内容の変更・権利の拒否・除外・台帳が信用できないは 3 で受け入れず、理由が出る。古い分析（`source_hash` 違い）は `analysis_stale`（3） |
| AT-0203-15 | 計画「異なるLLM判定」 | 比較 | 一致する 2 件は `agree`。型、効果の値、阻害要因のどれか 1 つでも違えば `disagree`: 点数・順位なし、`review_required`、違う項目と各分析者の根拠（rationale）を並べる。どれも採用・平均しない。1 件だけ渡し直せば通常どおり |
| AT-0203-16 | 設計 §8.2 | 順位 | 複数 Skill の順位。点数の最小の降順（同点は最大、ID）。`order_certain` は範囲が重なれば false。C、D、未分析、確認が必要、hold は順位なしで `not_ranked_reason` |
| AT-0203-17 | 設計 §8.3 | 技術候補 | 決定的な単位に `python` / `posix_sh` / `playwright` / `reuse_existing`、judgment・unclear に `claude`。逆（judgment にコード、deterministic に `claude` でも可だが、judgment に `python` は不可）は 2 |
| AT-0203-18 | N05・決定性 | 出力 | JSON はスキーマ（`schemas/classification.schema.json`）に合う。16 KiB 以下、超えたら 8（`--skill-id` で絞る）。同じ入力で同じ出力。表と端末の文字列はエスケープ |
| AT-0203-19 | 安全 | 読み取り専用 | `classify` は状態ディレクトリを作らず、走査するフォルダ・分析文書・台帳を変えない。分析文書を実行・評価しない（`eval`・`exec`・`subprocess`・`import` を使わない） |
| AT-0203-20 | 安全 | 強制がない | `classify` の `--help` と引数に `--force`、`--yes`、`--approve`、`--override` などがない。環境変数は結果を変えない。オプションは公開した集合だけ |
| AT-0203-21 | 回帰 | Phase 01・02-01・02-02 | 既存のテストはすべて合格する。期待値を変えたものがあれば理由を report.md に書く |

## 4. ミューテーション確認（実装を 1 か所壊し、対応するテストが失敗することを確かめる）

- 型を単位でなく `claimed_type` から決める → AT-0203-03〜06・11。
- `unclear` の単位を決定的に数える → AT-0203-11・12。
- 分析文書の阻害要因を D にしない → AT-0203-13。
- 棚卸しの警告（安全）を阻害要因にしない → AT-0203-08。
- 権利の拒否があっても eligible にする → AT-0203-07・13。
- 利用者の申告で安全上の阻害要因を消す → AT-0203-08。
- 頻度が未知のとき既定値（例: 3）で埋める → AT-0203-09。
- 70 点の境界を「超える」にする / 50 点の境界を「超える」にする → AT-0203-10。
- 分析文書に `frequency` を許す → AT-0203-02。
- 分析文書の `source_hash` を確かめない → AT-0203-14。
- 分析の受け入れで政策ゲートを見ない → AT-0203-14。
- 比較で不一致のとき 1 件目を採用する → AT-0203-15。
- `claimed_type` の食い違いを見ない → AT-0203-11。
- 型 C を順位に入れる → AT-0203-06・16。
- `order_certain` を常に true にする → AT-0203-16。
- `source_refs.file` が Skill のファイルにあるかを見ない → AT-0203-01。
- judgment の単位に `python` を許す → AT-0203-17。
- 出力のエスケープを外す → AT-0203-18。
