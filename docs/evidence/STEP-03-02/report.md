# STEP 03-02 完了報告

```text
対象STEP：03-02 Python候補生成と実行契約
状態：PASS_PENDING_APPROVAL
実装範囲：ステージング領域と候補の読み取り検査・封印（scriptfy.staging）、CLI convert prepare / check / seal、
          convert 承認（approve --operation convert --plan FILE）、計画の出力契約の修正（ADR 0003）、最初の候補 Skill
          csv-sales-summary-scriptfy、仕様 docs/specs/candidate.md
          対象外: 候補コードの実行（03-04、Docker）、本格的な静的検査（03-03）、元 Skill との比較（04-01）、計測（04-02）、適用（04-03）、
          利用者の端末での承認と実際の凍結、Claude Code の起動
追加・変更ファイル：changes.md を参照
検証環境：macOS 26.6.2 x86_64、Python 3.12.13、pytest 9.2.0、ruff 0.17.7（environment.json）
実行コマンドと終了コード：test-results.txt の A 節（pytest、ruff check、ruff format --check。すべて 0）
受入テスト結果：AT-0302-01〜22 の 22 件中 22 件が合格。新しいテスト 305 件（全体で 1754 passed、skip 0）
          ミューテーション 46 件すべて検出。最初は 44 件。生存 1 件（S29）は他の防御に隠れていたため直接のテストを足して検出、1 件（S07）は変異の書き方を直して再実行し検出
回帰テスト結果：既存の 1449 件は合格。ただし**決定により期待値を更新した既存テストがある**（下記「既存テストの更新」）
セキュリティ検査結果：候補は ast.parse で読むだけ（実行・import・eval なし。リンクは辿らない）。manifest に fallback などの未知キーは拒否。
          秘密情報・ホーム/認証情報パス・ケースと同内容のファイル（独立ケース含む）を拒否。承認は計画のハッシュに結びつき、出力が確定してから 1 回だけ使い切る。
          既存のステージング領域は再利用しない（reserve と create の両方で拒否）
原本ハッシュ確認：tests/fixtures は FROZEN.sha256 と一致（105 ファイル）。設計書 9aa727b1…、計画書 e191d59a…（変化なし）。原本 Skill への変更ゼロ（demo と AT-0302-16 で確認）
実測値：標準出力サマリー等の上限 16 KiB 内。最初の候補は run.py 6.5 KiB、5 ファイル＋manifest。例の計画の新しい plan_hash は sha256:094155b6…429515
残課題・制約・設計変更案：下記
証拠保存先：docs/evidence/STEP-03-02/
次STEPの前提：03-02 の承認。その後 03-03（静的セキュリティ検査）。実際の凍結（利用者の端末での plan 承認・freeze）は 03-02 承認後に改めて必要
ユーザーへの承認依頼：STEP 03-02 の成果物と、下記「この STEP で決めたこと」
```

## 合格条件との対応

| 計画の合格条件 | 結果 | 根拠 |
|---|---|---|
| 正式な Skill フォルダと原本への変更ゼロ | 合格 | 候補は `<state>/staging/<plan_hash16>/<alias>/` だけに書く。demo と AT-0302-16 で、原本ツリーの全ファイルのハッシュが前後で同じ。`seal` が書くのはステージング内の manifest だけ（AT-0302-18） |
| 入力型と出力契約が妥当 | 合格（契約の形のみ） | 3 つの Schema は計画の契約と正規化 JSON で一致しなければ不合格（AT-0302-11）。標準出力は設計 §9.2 の 6 キー、`needs_ai` は常に偽（AT-0302-02）。**契約どおりに動くかは候補を実行する 03-04 で確かめる** |
| 候補に秘密情報や無断の外部依存がない | 合格（最小検査） | 秘密情報・パス・標準外 import・ネットワーク・禁止呼び出しを拒否（AT-0302-13/14）。最初の候補は 0 件の問題で `check` を通る（AT-0302-19）。**回避できる最小検査で、03-03 の代わりではない** |
| このSTEPでは生成コードをまだ実行しない | 合格 | 候補に副作用を起こす記述（モジュール直下の書き込み・`SystemExit`）を入れても `check`・`seal` は何も起こさない（AT-0302-15）。レポートの `executed` は常に `false` |
| AT-06-01（`<name>-scriptfy` を作り原本に書かない） | 合格 | AT-0302-07/16 |
| AT-06-02（出力は §9.2 の JSON サマリー） | **契約と run.py の仕様は合格、実走は 03-04/04-01** | AT-0302-02。run.py は標準出力に 6 キーのサマリーだけを書く作りだが、実行して確かめてはいない |
| AT-06-05（AI 出力の任意実行・自動の切り戻しなし） | 合格 | AT-0302-20（manifest の `fallback` 拒否、`subprocess`/`eval` 等の拒否、元 Skill 呼び出し手段なし） |

## この STEP で決めたこと（承認をお願いします）

1. **出力契約を設計 §9.2 に揃えた（ADR 0003。ユーザーが選択済み）。** 標準出力は 6 キーのサマリー、元 Skill と同形の結果は出力領域の `result.json`。比較は結果ファイルに対して行い `expected.json` は不変。このため例の計画の plan_hash が変わった（03-01 の記録の旧ハッシュは、その時点の記録として残す）。**03-01 で承認した計画の出力契約の部分は、この STEP で改めて承認が必要。**
2. **`convert` 承認の解禁。** 権利が確認できる自作 Skill だけ。承認は `plan_hash` に結びつく 1 回限り。自作と確認できない Skill は引き続き `external_conversion_closed`（exit 3）。
3. **候補の検査は最小限。** 構成の許可リスト、manifest（未知キー拒否）、Schema 一致、`ast.parse` による import/呼び出しの拒否、秘密情報・パス・ケース同内容の検査。回避できることを `docs/specs/candidate.md` §4 に書いた。
4. **`result.schema.json` を候補の構成に加えた**（設計 §9.1 の例は 2 つの Schema。結果ファイルを別に持つ ADR 0003 の結果）。
5. **終了コード 4**（候補の不合格）を新設。
6. **実際の凍結は 03-02 承認後。** 計画が変わったので、利用者が端末で `approve --operation plan` と `plan freeze` を行う。それまでの demo は一時の配置だけ。
7. **候補の生成方法。** 生成者（この会話の Claude）は `generation_inputs` の規則（計画と生成ケースのファイルだけ）で `run.py` を書いたが、独立ケース（csv-06/07/08）の入力を 03-01 の作業中に既に見ている。規則は守ったが完全な隔離ではない。04-01 でこの候補が独立ケースに通っても**弱い証拠**として扱うか、新しいセッションでの再生成を検討してください。

## 既存テストの更新（期待値を変えたもの。削除・閾値の緩和なし）

- `tests/unit/test_plan_model.py`、`tests/integration/test_plan_example.py`: 出力契約の形（ADR 0003）。
- `tests/unit/test_approvals_store.py`、`tests/integration/test_approve_cli.py`: convert 承認の解禁。他の未実装操作（validate/deploy/rollback/benchmark/all/空）は引き続き拒否。

## 実行した検証と、していないこと

- 実行: 全体の pytest（1754 passed）、ruff check / format --check、fixtures のハッシュ、設計書・計画書のハッシュ、ミューテーション 46 件、RED の確認（03-01 のソースでは新テストが通らない）、一時の配置での prepare → check → seal の通し（`demo/`）。
- **していない**: 候補コードの実行（ホストでも Docker でも）、Claude Code の起動、Docker、利用者の端末での承認・凍結、元 Skill の実行。demo の承認はテスト補助が一時の状態フォルダに記録したもので、**利用者の承認ではない**。

## 生成差分（`demo/`）

- 元 Skill: `SKILL.md` の 1 ファイル。候補: `SKILL.md`、`scripts/run.py`、`input|output|result.schema.json`、`scriptfy.manifest.json`。元に同じ名前があるのは `SKILL.md` だけ（`files.txt` の `in_original`）。内容の比較は、走査の記録に各ファイルのハッシュがないため行っていない。
- demo の流れ: prepare（0）→ 2 回目の prepare は承認が使用済みで拒否（3）→ 空の候補の check（4、6 ファイルが missing）→ 候補を置いた check（0、問題 0）→ seal（0）→ check（0、sealed）。demo の plan_hash / candidate_hash は一時の配置のもの（ソース ID が配置ごとに違う）で、例の計画の plan_hash（`094155b6…`）とは別。

## 残課題・制約

1. 最小の静的検査は回避できる。本検査は 03-03、実際の防御は 03-04 の隔離実行。
2. 候補が契約どおり動くか、期待値と一致するかは未確認（03-04、04-01）。`run.py` は標準ライブラリのみ・整数のセントで金額を数える作りだが、読んで確かめただけ。
3. 生成者が独立ケースの内容を以前に見ている（決定 7）。
4. 走査の記録に元 Skill の各ファイルのハッシュがなく、生成差分は相対パスの有無までしか出せない。
5. `import` の照合は、Scriptfy を動かしている Python の標準ライブラリ一覧による。インストール名と import 名が違うパッケージは扱えない（この候補は外部パッケージなし）。
6. `check` と `seal` の間に、同じユーザーが候補を書き換える競合は完全には防げない。封印は改ざんの検出で、防止ではない。
7. 計画・設計の矛盾: 出力の形の食い違い（決定 1）を 1 件見つけ、ユーザーの選択で設計に揃えた。ほかに見つかっていない。
