# 分析文書と分類（A/B/C/D・順位）の仕様

- **版:** STEP 02-03（2026-12-15）。出力 `schema_version: 1`。機械可読のスキーマ: `schemas/classification.schema.json`
- **関連:** 設計書 §8.1（手順の分解、A/B/C/D）・§8.2（順位）・§8.3（技術選択）・§7.2〜7.3（権利ゲートが先）、`docs/specs/rights.md`（権利とゲート）、ADR 0002 §5（脅威 T-01）、受入テスト `docs/evidence/STEP-02-03/acceptance.md`
- **範囲:** 分析文書の検証、A/B/C の導出、D（保留）の判定、点数と順位、複数の分析の比較。Skill 本文の読み取りと分析そのものは Claude の仕事で、Scriptfy は本文を読まず、AI も呼ばない。**自動変換はしない。**

## 1. 考え方

分析は Claude（または人）が行い、結果を **分析文書**（JSON）で Scriptfy に渡す。分析文書は、Skill の本文を読んだ AI の出力なので、本文と同じに **データとして** 扱う（T-01）。厳密に検証し、実行せず、Scriptfy が決めることについては信じない。

| 分析文書が言えること | Scriptfy が決めること |
|---|---|
| 手順の単位（目的・入力・出力・条件・例外・外部依存・副作用・決定性・根拠の位置・検証方法） | A/B/C の型（単位から導く） |
| 単位ごとの技術候補 | 決定性の点（単位の割合から） |
| 効果・検証可能性・保守容易性の評価と理由 | 頻度（利用者が述べた値だけ） |
| 安全性・環境・仕様不明の阻害要因（**増やすだけ**） | 権利・出所・資格（D かどうか）・順位 |

分析文書には、頻度、決定性の点、型、資格、表示、権利、順位、点数のキーを書けない（拒否）。権利の阻害要因（`rights`）も書けない。

## 2. 分析文書（入力）

ファイルで `scriptfy classify --analysis FILE` に渡す。64 KiB まで。UTF-8、重複キー・NaN・未知のキーは拒否。シンボリックリンク・特殊ファイルは開かない。すべての文字列に制御文字・書式文字（改行、タブ、ESC、双方向制御など）は入れられない。例は `docs/examples/analysis/`（4 件。`skill_id` の `<ROOT>` は自分の環境のルート ID に置き換える）。

```text
schema_version  1
skill_id        <ROOT>/<folder>（scriptfy rights / classify の ID）
source_hash     sha256:<64桁>（走査した内容のハッシュ。違えば古い分析として拒否）
analyst         {kind: llm|human, label: 1〜64 文字}  自己申告で、検証しない
claimed_type    A|B|C  分析者の主張（参考。食い違いは確認を求める）
units[1..40]    unit_id(u1…u99, 重複不可) title purpose inputs outputs conditions exceptions
                external_dependencies side_effects(各 10 件まで) determinism(deterministic|judgment|unclear)
                judgment_note(judgment のとき必須、他は null) source_refs[1..5]{file, locator} verification
techniques[]    {unit_ids[], technique: python|posix_sh|playwright|reuse_existing|claude, rationale}
                すべての単位が 1 回ずつ。judgment・unclear の単位は claude
scores          {effect, verifiability, maintainability} 各 {value: 0〜5 の整数, rationale}
blockers[0..10] {category: safety|environment|spec_unclear, detail, source_refs?}
```

`source_refs.file` は、走査した Skill のファイル一覧にあるものだけ（本文にないファイルの名前を作れない）。

## 3. 導出の規則

### 3.1 型（A/B/C）

単位から導く。分析者の `claimed_type` は使わない。

1. `unclear` の単位が 1 つでもある → **C**（`spec_insufficient`）。曖昧なものを推測で消さない
2. 全部 `deterministic` → **A**（`all_deterministic`）
3. `deterministic` の単位がない → **C**（`judgment_centered`）
4. 決定的な単位と `judgment` の単位が混在 → **B**（`deterministic_and_judgment`。AI 判断が残る単位を `remaining_ai_judgment` に出す）

導いた型と `claimed_type` が違えば `claimed_type_differs` を立て、人の確認を求める（順位を付けない）。「変換利益が小さい」は型ではなく、点数の区分 `hold` で表す。

### 3.2 資格（`eligibility`）と D

`technical_type` と別に持つ。`eligible` / `held` / `excluded`。D は `held` の表示。

| 阻害要因 | 決める者 | 内容 |
|---|---|---|
| `rights` | 政策ゲート | `convert` の承認の前の拒否（`policy.refusal_before_approval`）: 出所の不明・自作と確認できない（外部変換は閉じている）・ライセンス不明・禁止・組織の管理・内容を読めていない |
| `safety` | 棚卸しの警告 | `dynamic_command`、`hooks`、`broad_allowed_tools`、`instruction_in_filename`（利用者の申告で消えない） |
| `environment`、`spec_unclear`、（`safety`） | 分析文書 | 分析者が挙げたもの。`code` は `analyst_<category>` |

阻害要因は rights → safety → 分析の順に並ぶ。**点数で相殺できない。分析文書は Scriptfy が見つけた阻害要因を消せない。** 除外（Scriptfy 自身・派生 Skill）は `excluded`。

### 3.3 点数と区分

各項目 0〜5 を整数の点にする: 決定性 ×6、頻度 ×4、効果 ×4、検証可能性 ×4、保守容易性 ×2（合計 100 点。設計 §8.2 の 30/20/20/20/10 と同じ配分）。

- **決定性:** `(10×決定的な単位 + 総数) ÷ (2×総数)` の整数部（`judgment`・`unclear` は数えない）
- **頻度:** 利用者が `--frequency ID=WORD` で述べた値だけ。`daily`=5、`weekly`=4、`monthly`=3、`quarterly`=2、`yearly`=1、`rarely`=0、`unknown` または述べない=未知。**未知は未知のまま**: 点数は最小（頻度 0）と最大（頻度 5）の範囲（20 点の幅）で示し、一点の値を作らない。会話ログは読まない
- **区分:** 70 点以上 `priority`、50〜69 `individual`、49 以下 `hold`。範囲の両端が同じ区分ならその区分、違えば `undetermined`（`possible_bands` に取りうる区分）

### 3.4 分析を受け入れる条件（権利ゲートが先）

分析文書は、その Skill の `analyze`（`docs/specs/rights.md`）が `allowed`、`approved`、または承認が使用済み（`approval_used`。承認を使って分析した後）のときだけ受け入れる。除外、承認なし、期限切れ、内容の変更、権利の拒否、承認の台帳が信用できない、は **受け入れず**終了コード 3（理由つき）。`source_hash` が現在の内容と違えば `analysis_stale`（3）。**分析文書を渡さない `classify` は、権利と安全性の資格だけを示し、本文も分析文書も読まない**（自作と確認できない Skill は D と表示）。

### 3.5 異なる分析の比較

同じ Skill に複数の分析文書（2〜4 件）が渡されたら、導いた型、決定性の点、効果・検証可能性・保守容易性の値、阻害要因の種類を比べる。**1 つでも違えば `disagree`**: 型・点数・順位なし（`display_type` は null。Scriptfy 自身の阻害要因があれば D）、`review_required: true`、`differences` に違う項目と各分析者の値と理由（根拠）を並べる。どれも採用せず、平均もしない。人が確認し、採用する分析を 1 つだけ渡し直す（`agreement: single`）。全部一致なら `agree`。

### 3.6 順位

次をすべて満たす Skill を、点数の最小の降順、最大の降順、ID の順に並べる: `eligible`、分析を 1 つ（または一致）受け入れた、型が A か B、確認の要求（`review_required`）がない、区分が `hold` と確定していない。`order_certain` は、自分の最小が、それより下の順位すべての最大以上のときだけ true。順位のないものは `not_ranked_reason`: `excluded`、`held`、`not_analyzed`、`review_required`、`type_c`（原則維持）、`below_threshold`。**順位は変換の候補の並びで、変換の承認ではない**（承認は `scriptfy approve`、変換は 03 以降）。

## 4. コマンド `scriptfy classify`

`scriptfy classify [ルート] [--state-dir DIR] [--skill-id ID]... [--analysis FILE]... [--frequency ID=WORD]... [--format table|json]`

- 読み取り専用。状態ディレクトリも作らず、台帳・承認・分析文書のファイル・走査するフォルダを変えない。強制・上書きのオプション、環境変数はない
- JSON は、分析のない Skill では判定の結果だけ（空の一覧・null の点数・ポリシー由来の阻害要因の説明は省く）に小さくし、26 件の fixture 全体で 16 KiB 以下（分析 4 件つきで約 13 KB）。超えたら終了コード 8（`--skill-id` で絞る）
- 終了コード: 0 成功、2 入力の誤り（分析文書の不備、未知の Skill ID、`--frequency` の値）、3 分析文書を受け入れられない、8 出力が大きすぎる
- 表: 親フォルダ（ルート）ごとに FOLDER・ORIGIN・SHOWN（A/B/C/D/excluded）・TYPE・ELIGIBILITY・SCORE・RANK・NOTES、変換順位、`REVIEW`（人が決めること）

## 5. この版の限界

- 分析の質（単位の切り方、決定性の判断、効果の評価）は分析者次第で、Scriptfy は検証できない。検証するのは形、範囲、根拠のファイルの実在、矛盾（型の主張と単位）、複数の分析の食い違いだけ。ライセンス・安全性・権利は分析者を信じない
- 承認の台帳に使用済みの承認があれば、その承認の時点の内容についての分析として受け入れる。誰が分析文書を作ったかは確かめられない（自己申告）
- 頻度の言葉の対応（`daily`=5…）と点数の区分は、設計が「初期案・目安」とする値をそのまま使った。会話ログからの頻度の推定は将来のオプトイン機能
- 点数の最小で順位を付けるため、頻度を述べた Skill が有利になる。順位が確かでないとき `order_certain` が false になる
- 型 C や `hold` は変換しない方針だが、利用者が個別に判断することを妨げない（Scriptfy は止めるのでなく、順位に載せない）
