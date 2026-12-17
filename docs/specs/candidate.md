# 候補 Skill のステージング・検査・封印の仕様

- **版:** STEP 03-02（2026-12-16）。コード: `src/scriptfy/staging.py`、CLI: `scriptfy convert prepare|check|seal`、承認: `scriptfy approve --operation convert --plan FILE`。最初の候補: `docs/examples/candidate/csv-sales-summary-scriptfy/`。
- **関連:** 設計書 §9.1（成果物形式）・§9.2（ランタイム契約）・§10（セキュリティ）・§15（`convert ID`）・§16（manifest）、ADR 0003（出力契約）、`docs/specs/plan.md`、`docs/specs/rights.md`。
- **範囲:** 候補を置く場所を作り、Claude が書いた候補を**読んで**検査し、合格したものにハッシュを記録する。**この仕様のコマンド（prepare・check・seal）は候補のコードを実行しない・import しない・評価しない。** 実行は STEP 03-04 の隔離コンテナだけ（`docs/specs/runner.md`、`scriptfy convert run`）。

## 1. 流れ

1. 利用者が端末で `scriptfy approve SKILL_ID --operation convert --plan PLAN <ルート>` を実行し、計画の要約とハッシュを見て `convert` と入力する。承認は**その計画のハッシュに結びつく** 1 回限り（権利が確認できる自作の Skill だけ。自作と確認できない Skill の変換は閉じたまま）。
2. `scriptfy convert prepare SKILL_ID --frozen FILE --cases-root DIR <ルート> --state-dir DIR`: 凍結した計画が変わっていないこと（変われば 6）、元 Skill の内容が計画の `source_hash` のままであること（変われば 6）、ゲート（権利 → 承認）を確かめ、出力が 16 KiB に収まると分かってから承認を使い切り、空のステージング領域 `<state>/staging/<plan_hash の先頭16桁>/<alias>/`（0700）を作る。Claude への依頼（読んでよいもの、書く場所、manifest の雛形、守ること）を返す。
3. Claude が、依頼どおりにステージング領域の中だけにファイルを書く。**元の Skill のフォルダにも、走査される Skill のフォルダにも書かない。**
4. `scriptfy convert check …`（読み取り専用）が検査し、問題をすべて挙げる。直して再実行する。
5. 合格したら `scriptfy convert seal …` が manifest の `candidate_hash` を書く。以後、1 バイトでも変わると `check` が不一致を報告する。

## 2. 候補の構成

許すファイルは次のものだけ（それ以外は `not an allowed file`）。

| ファイル | 内容 |
|---|---|
| `SKILL.md` | 最小。frontmatter は `name`（alias）と `description` だけ（`allowed-tools` などを足せない）。本文は 4 KiB 以下で `scripts/run.py` を示す |
| `scripts/run.py` | 標準ライブラリだけ（計画の `dependencies.packages` に載せた名前を除く） |
| `input.schema.json`・`output.schema.json`・`result.schema.json` | 計画の `contract.input.schema`・`contract.output.schema`・`contract.output.result.schema` と**正規化した JSON が一致**（`result.schema.json` は設計 §9.1 の例への追加） |
| `scriptfy.manifest.json` | 下記 |
| `requirements.lock` | 計画に外部パッケージがあるときだけ（なければ置けない） |
| `references/*.md`、`LICENSE`、`NOTICE` | 許すが、この変換では使わない |

拒否: リンク、通常でないファイル（パイプなど）、1 ファイル 128 KiB 超、全体 512 KiB 超、20 ファイル超、UTF-8 でないテキスト、深さ 3 を超える入れ子、200 を超える項目。リンクは辿らない。

### manifest

`schema_version`（1）、`generated_by`（`scriptfy`）、`source_id`・`source_hash`・`plan_hash`（計画のもの）、`candidate_hash`（封印前は `null`）、`generated_name`（= alias）、`runtime{language: python, version（計画の dependencies.runtime）, entry: scripts/run.py, command, timeout_seconds ≤ 60, stdout_max_bytes ≤ 16384}`、`dependencies{packages}`（計画と同じ）、`provenance{derived_from}`、`files`（manifest 以外の全ファイル。実際の構成と一致）。**未知のキーは拒否する**（元への切り戻しを示す `fallback` などを含む）。

`runtime.command` は引数の配列。最初は `python3`、次は `scripts/run.py`、残りは `--flag` か、ちょうど 1 回ずつの `{output_dir}` と、`{input}`（依頼ファイルのパス）・`{input_path}`（入力ファイルそのもののパス。ADR 0003 改訂 1）の**どちらか 1 つ**だけ。シェルの文字列、他の置換記号は拒否。隔離ランナー（03-04）が、この配列から引数を作る。

### `candidate_hash`

manifest 以外の全ファイルの `パス → sha256` と、`candidate_hash` を除いた manifest の正規化 JSON から計算する SHA-256。ファイルの作成順に依存せず、どのファイルの 1 バイトでも、manifest の `candidate_hash` 以外のキーでも変わる。

## 3. 検査（`convert check`）

構成と manifest（上）、3 つの Schema の一致、`SKILL.md` の規則に加えて:

- **コードと全ファイルの文字列 = 静的検査（STEP 03-03、規則集 `static-1`）。** 候補の文字列を `scriptfy.security` が読み、構文と lint（L）、危険な API（C。import は**短い許可リスト**だけ）、秘密情報・パス・隠し文字（P）、`requirements.lock`（D）の指摘を返す。指摘が 1 件でもあれば不合格（終了コード 4）で、`seal` は何も書かない。規則・許可リスト・**見つけられないこと**は `docs/specs/security-static.md`。**合格は実行の許可ではない**（`static.execution_allowed` は常に `false`）。
- **テストデータ:** ケースの入力・期待値のファイルと同じ内容のファイル（独立ケースも照合する。メッセージには独立かどうかもケース名も出さない）。
- **出力:** `valid`、`problems[]`（50 件まで表示、`problems_total` に総数）、`files[]`（25 件まで。相対パス、サイズ、sha256、`in_original`＝元 Skill に同じ相対パスがあるか。これが**生成差分**）、`candidate_hash`、`sealed`、`original_unchanged`、`executed: false`、`static`（`ruleset`・`verdict`・`by_rule`・`notes`・`plan_checks`〔K01 の結果〕・`execution_allowed`・`limits`）、`limits[]`。16 KiB に収まるまで表示を減らす。
- **終了コード:** 0 合格、2 入力の誤り（凍結ファイルが不正、ステージング領域がない、`SKILL_ID` が計画と違う）、4 候補が不合格、5 manifest を書けない（`seal`）、6 凍結した計画または元 Skill が変わっている、8 出力が大きすぎる。承認の拒否は 3。

## 4. 限界（この仕様は安全の証明ではない）

- 静的検査（`security-static.md`）は**床であって壁ではない**。実際の防御は隔離実行（03-04）で、静的な合格を隔離実行の代わりにしない。見つけられないことは `security-static.md` §5。
- この仕様のコマンドは候補を実行しないので、**出力が契約どおりか、期待値と一致するかは分からない**。STEP 03-04 の `convert run`（隔離実行。`docs/specs/runner.md`）が凍結したケースで確かめ、04-01 が元との比較をする。
- import の照合は、Scriptfy を動かしている Python の標準ライブラリの一覧と、`packages` の名前（`-` と `_` を同一視、大文字小文字無視）による。インストール名と import 名が違うパッケージは扱えない。
- 秘密情報とパスの検査は、よくある形だけ。テストデータの検査は**ファイル全体が一致**するときだけ（答えを `run.py` の中に埋め込む行為は見つけられない）。
- `check` と `seal` の間に候補を書き換える同じユーザーの操作は防げない（`seal` は直前の検査と同じ内容にだけ書くが、競合を完全には排除しない）。封印は改ざんの検出で、防止ではない。
- 元 Skill のファイルの内容は比較しない（走査の記録に各ファイルのハッシュがない）。`in_original` は相対パスの有無だけ。
