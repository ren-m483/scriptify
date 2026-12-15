# 権利判定と承認ゲートの仕様

- **版:** STEP 02-02（2026-12-15）。出力 `schema_version: 1`。機械可読のスキーマ: `schemas/rights.schema.json`
- **関連:** 設計書 §7.2（権利判定）・§7.3（承認ゲート）・§15・§16、`docs/specs/provenance.md`（出所と申告）、ADR 0002 §5（脅威 T-01・T-12）、受入テスト `docs/evidence/STEP-02-02/acceptance.md`
- **範囲:** 権利の判定と、操作を進めてよいかの判定（ゲート）、承認の記録。コードの生成・実行・適用はこの STEP にない（03 以降）。

## 1. ライセンス文の読み方（`license_terms`）

`inventory` が Skill の構成ハッシュのために読んだのと同じバイト列から、直下の LICENSE・LICENCE・COPYING・NOTICE・COPYRIGHT（02-01 と同じ名前の規則）の判定結果を Skill の `license_terms` に入れる。ファイルの全文は出力しない。

| 項目 | 内容 |
|---|---|
| `file` | ファイル名 |
| `license_id` | 既知の許容的ライセンス（`MIT`、`Apache-2.0`、`BSD-2-Clause`、`BSD-3-Clause`、`ISC`）、または `null`。文面に決まった句がすべてあるときだけ（`docs/evidence/STEP-02-02/acceptance.md`）。独自の文は推測しない |
| `restrictions` | 禁止の句が見つかった種類: `no_modification`、`no_redistribution`、`no_commercial_use`、`no_analysis` |
| `complete` | 先頭 64 KiB までの UTF-8 として全部読めたか。読めなければ種類も禁止の句も判定しない |

文は NFKC・大文字小文字・英数字以外の連続を直してから句を探す（「with or without modification」のような許可の句は禁止にならない）。禁止の句は、どのライセンスの文にも探す（許容的なライセンスに禁止が足されていれば、そのファイルは「きれいな許可」にならない）。

## 2. 権利（`rights`）

`status`: `confirmed` / `review_required` / `denied`。`items`: `local_analysis`、`local_modify`、`redistribute`、`commercial_use` を `allowed` / `denied` / `unknown` / `not_applicable`。商用利用可と改変可、再配布可は別々に判定する。README・本文・ファイル名の語句は判定に使わない。ライセンスがない・不明なら推定で許可しない。利用者の一言で既知の禁止・組織のポリシーを上書きしない。

### 2.1 文面の権利

- 禁止の句があれば、その権利項目は `denied`。
- 残りは、ライセンスの種類が分かり禁止の句がない「きれいな」ファイルが 1 つ以上あり、NOTICE 以外のファイルがすべてきれいなら `allowed`。そうでなければ `unknown`（ライセンスがなければ全部 `unknown`、理由 `license_missing`）。
- 理由: `license_missing`、`restrictions_found`、`license_not_recognized`。
- 同梱の資産: サブフォルダにある LICENSE・NOTICE などの名前のファイル（`bundled_files`）は読まない。あることだけを理由 `bundled_license_present` として、自作の確認を `review_required` に下げる。

### 2.2 Skill ごとの判定（上から順に最初に合うもの）

| 場合 | `status` | 4 項目 | 理由 |
|---|---|---|---|
| 除外（generated、scriptfy_self） | denied | すべて `not_applicable` | `excluded` |
| enterprise_managed | denied | すべて `denied` | `enterprise_policy` |
| 出所の判断が `stop` | denied | すべて `unknown` | `declaration_conflict` |
| 申告の台帳が信用できない | review_required | すべて `unknown` | `provenance_not_assessable` |
| 内容を読めていない | review_required | すべて `unknown` | `content_not_readable` |
| self_authored（`declared`） | confirmed（同梱のライセンスがあれば review_required） | `local_analysis`・`local_modify` は `allowed`、`redistribute`・`commercial_use` は `not_applicable` | なし（同梱: `bundled_license_present`） |
| それ以外 | `local_analysis` か `local_modify` が文面で `denied` なら denied、そうでなければ review_required | 文面の権利 | 出所の理由（`official_individual_review`、`third_party_individual_review`、`origin_unknown`。`declared_over_evidence` は `rights_review_required`）と文面の理由 |

official は文面が許容的でも `review_required`（個別確認。自動で変換しない）。`confirmed` になるのは、利用者が自作と申告し、根拠が矛盾せず、同梱のライセンスがないときだけ。

`basis_hash` は、出所・申告の状態・権利・ライセンスの判定結果・同梱ファイル・`policy_version` の正規化 JSON の SHA-256。判断が変わると値が変わり、その判断のもとで取った承認が失効する。

## 3. ゲート（`policy.authorize`）

操作（`approvals.OPERATIONS`）: `analyze`（要求する権利: `local_analysis`）、`plan`（`local_analysis` と `local_modify`）、`convert`（`local_modify`）。要求する権利が `allowed` か `not_applicable` でなければ進めない。

- **警告文:** `status` が `confirmed` でない（自作と確認できない）とき必要。
- **承認:** `status` が `confirmed` でない、または操作が `plan`・`convert`のとき必要。

拒否の理由は上から順に最初に合うものを返す。強い理由（禁止・組織のポリシー・ライセンス不明）が、承認がないという弱い理由に隠れない。承認があっても、承認の前の理由（除外・企業管理・禁止・不明）は覆らない。

| 順 | 理由 | 条件 |
|---|---|---|
| 1 | `unknown_operation` | 操作名が不正 |
| 2 | `excluded` | generated・Scriptfy 自身 |
| 3 | `enterprise_policy` | enterprise_managed |
| 4 | `declaration_conflict` | 出所の判断が `stop` |
| 5 | `provenance_untrusted` | 申告の台帳が信用できない |
| 6 | `no_content_hash` | 内容を読めていない |
| 7 | `external_conversion_closed` | 自作と確認できない Skill への `convert`（`policy.EXTERNAL_CONVERSION_OPEN` が閉じている） |
| 8 | `rights_denied` / `rights_unknown` | 要求する権利が `denied` / `unknown` |
| 9 | `approvals_untrusted` | 承認が必要で、承認の台帳が信用できない |
| 10 | `no_approval` / `approval_for_other_operation` / `excluded_by_user` | 承認がない / 別の操作のものだけ / 利用者が除外を選び、その後に承認がない |
| 11 | `source_changed` → `plan_changed` → `candidate_changed` → `policy_changed` → `approval_expired` → `approval_used` | その操作で最も新しい承認の問題（この順に最初のもの） |

「最も新しい承認」が基準なので、新しく承認すれば古い承認の問題は関係しない。期限はちょうどの時刻から失効。1 回限りの承認は消費の記録（`consumption`）で使用済みになる。

**外部変換のフラグ:** `policy.EXTERNAL_CONVERSION_OPEN = False` は定数で、コマンドの引数・環境変数・設定ファイルから開く手段がない（テストで確認）。開くには、ソースを変え、承認と権利の検査を通すよう 03 以降の STEP で設計し直す。

## 4. 承認の台帳（`approvals.json`）

`<状態ディレクトリ>/approvals.json`（0600、ディレクトリ 0700）と `approvals.lock`。仕組みは申告の台帳（`docs/specs/provenance.md` §4）と同じ: ハッシュ連鎖、原子的な書き込み、ロック、1 MiB まで、信用できなければ何も使わず追記もしない。`provenance.json` とは別のファイル。

記録: `record_id`、`kind`（`approval` / `consumption`）、`skill_id`、`operation`（`analyze` / `plan` / `convert` / 除外のとき `all`）、`source_hash`、`plan_hash`、`candidate_hash`（計画・候補ができるまで null）、`basis_hash`、`scope`（`once` / 除外は `until_changed`）、`expires_at`、`actor`（`terminal_user:<uid>`）、`decision`（`approved` / `excluded` / `consumed`）、`created_at`、`method`（`interactive_terminal`）、`ref`（`consumption` が使った承認の `record_id`）、`prev`、`hash`。

- 期限は 1 分〜24 時間（既定 60 分）。台帳の検証が `expires_at - created_at` を 0 より大きく 24 時間以下に限る。
- `consumption` は、それより前にある `approval` を指さなければならない。
- 消費はロックの中で台帳を読み直して行う。同時の消費は 1 つだけが成功する。
- **限界:** 連鎖は、うっかりや雑な書き換えを見つけるためのもので、同じ利用者に対する防御ではない。最後の記録を消す書き換え（直近の承認を消す）は見つからないが、それは承認が減るだけで、増えることはない。承認を勝手に作れないのは、`approve` が制御端末で聞くから。

## 5. コマンド

- `scriptfy rights [ルート] [--state-dir DIR] [--skill-id ID]... [--format table|json]` — 読み取り専用で何も作らない。JSON は Skill ごとに `skill_id`、`scope`、`origin`、`review_status`、`rights`、`license`（種類・禁止の句・同梱ファイル）、`gate`（`analyze`・`plan` の `result`: `allowed` / `approved` / `approval_required` / `refused` と `reason`）。ハッシュ・根拠・ライセンスの詳細は出さず（`provenance`・`approve` で見る）、fixture 全体（26 件）で約 15 KB。16 KiB を超えたら終了コード 8（`--skill-id` で絞る）。
- `scriptfy approve SKILL_ID --operation {analyze,plan,convert} [--expires-in MINUTES] [ルート] [--state-dir DIR] [--format table|json]` — 端末だけ。質問の前に、操作の可否（`convert` は 8）、期限の範囲（2）、制御端末（なければ 3）、ルートの走査（2）、台帳（使えなければ 5）、承認の前に決まる拒否（3）、承認が要らない操作（2）を確かめる。端末に警告文（設計 §7.3、確認できない Skill のとき）と表示項目（対象、内容のハッシュ、出所と根拠、ライセンスと条件と禁止、権利、作成する派生物、操作、データの扱い、期限）を出し、操作の語（`analyze` / `plan`）か `exclude` を入力させる。ほかは取り消し（3）。確認のあとにもう一度走査し、内容や判断が変わっていれば 6。
- `scriptfy authorize SKILL_ID --operation OP [--plan-hash H] [--candidate-hash H] [--consume] [ルート] [--state-dir DIR] [--format table|json]` — ゲートの答え。許可なら 0、拒否なら理由つきで 3。`--consume` は許可のときだけ、使った 1 回限りの承認を消費する（台帳が書けなければ 5）。承認は作らない。**強制的に許可するフラグ・環境変数・設定はない。**
- 終了コード: 0 成功・許可、2 入力の誤り、3 拒否・確認なし、5 台帳が使えない、6 確認の間に変わった、8 出力が大きすぎる・この版では未対応。

## 6. この版の限界

- ライセンスは、既知の許容的な 5 種類の文面と禁止の句だけを判定する。それ以外（GPL、独自の許諾など）は `license_id` が null で、権利は `unknown` になり、承認があっても進めない。誤って許可する側ではなく、止まる側に倒している。
- 禁止の句は英語の語句が中心。ほかの言語・言い回しの禁止は見つけられない（その場合も、許可と判定されるのは「きれいな」既知のライセンスだけ）。
- 利用規約・サービスの条件、Git remote、配布元の URL、同梱の資産のライセンスの中身、組織のポリシーの中身は読まない。同梱のライセンスがあることだけを知らせる。
- 対話の確認は強い境界ではない（擬似端末を操作できるプログラムは入力できる。設計 §7.3）。
- `plan_hash`・`candidate_hash` を作る処理は 03 以降。台帳とゲートは受け取る形になっている。
