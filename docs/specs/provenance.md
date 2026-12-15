# 出所（provenance）と利用者の申告の仕様

- **版:** STEP 02-01（2026-12-15）。出力 `schema_version: 1`。機械可読のスキーマ: `schemas/provenance.schema.json`
- **関連:** 設計書 §7.1・§16、ADR 0001 §3、ADR 0002 §5（脅威 T-01・T-12）、`docs/specs/inventory.md`、受入テスト `docs/evidence/STEP-02-01/acceptance.md`
- **範囲:** 出所の分類と申告だけ。権利・ライセンスの判定と操作ごとの承認は STEP 02-02。

## 1. 根拠（`evidence`）

根拠は「ファイルが言っていること」。利用者の申告は根拠ではなく、別の場所に置く。`inventory` が構成ハッシュのために読んだのと同じバイト列から取るので、ハッシュと根拠は同じ内容を指す。

| `kind` | 取り方 | 内容 |
|---|---|---|
| `synced_manifest` | 同期バケットの manifest の `source`（01-03） | `source` |
| `plugin_manifest` | `.claude-plugin/plugin.json` の `author`（文字列、または `name` が文字列のオブジェクト。空・200 文字超は無視） | `author` |
| `license_file` | Skill のフォルダの**直下**の LICENSE・LICENCE・COPYING・NOTICE・COPYRIGHT（大文字小文字を問わない。`.txt`・`.md`・`.rst`、`-MIT` などの接尾辞は可）。先頭 64 KiB を UTF-8 として読む | `file`、`copyright_holders`（最大 5） |

著作権者は、行頭が `Copyright`（`(c)`・`©` か年が付くもの）、`©`、年が付く `(c)` の行から取る。ひな形（`[name of copyright owner]`）、条文（`(c) You must retain…`）、200 文字を超える行は著作権者にしない。サブフォルダの中のライセンス（同梱の資産）は使わない（Skill の作者を表さないため。同梱資産の扱いは 02-02）。**限界:** 年のない `(c) 名前` の行、`LICENSE.MIT` のような名前、UTF-8 でないファイルは読めず、根拠なし（＝ unknown 側）になる。

読まないもの: Git の remote、README や本文の記述、インストール済みプラグインの `*.meta.json`（`not_collected` に書く）。

## 2. 根拠だけからの判定（`detected_origin`）

優先順位: `generated` > `enterprise_managed` > `official` > `third_party` > `unknown`。

| 判定 | 条件 |
|---|---|
| `generated` | 派生 Skill（01-04。manifest が壊れていても） |
| `enterprise_managed` | スコープが `enterprise`（この版の走査では出ない） |
| `official` | 同期 manifest の `source` が `anthropic` または `anthropic-example`（Claude Code 2.1.333 の実機の値。完全一致） |
| `third_party` | `plugin_manifest` の作者、または `license_file` の著作権者がある |
| `unknown` | 上のどれでもない |

**`self_authored` は根拠からは決まらない。** 保存場所（personal・project・追加ディレクトリ・同期・プラグイン）も、本文や README の語句も、何も決めない。`basis` は判定を決めた根拠の種類。official と third_party の根拠が両方あれば official（どちらも個別確認）。同期の Skill が official でなければ `notes` に `synced_source_unrecognized`（source が別の値）または `synced_without_source`（manifest に項目がない）を付ける。出力は出所（`origin`）と保存場所（`storage`）を別の項目にする。

**除外（`exclusion`）:** `generated`（派生 Skill）、`scriptfy_self`（フォルダ名・`name`・呼び出しの名前の `:` の後ろ・プラグイン名のどれかが、NFKC・大文字小文字を直して `scriptfy`）。名前だけの主張でも除外する（安全側）。`scriptify`（旧版）などは除外しない。除外された Skill は `initial_decision: excluded`、申告は拒否する。

## 3. 申告と照合

- 申告できる値: `self_authored`、`third_party`、`unknown`（取り下げ）。`official` などは根拠からだけ決まる。
- 申告は skill_id と構成ハッシュ（`source_hash`）に結びつく。同じ skill_id の最新の記録が有効で、`unknown` の記録は取り下げ。
- 拒否（`declare` は終了コード 3。質問より前）: `no_content_hash`、`excluded`、`enterprise_managed`、`official_evidence`。
- 第三者の根拠があるのに `self_authored` と申告するときは、追加で `I hold the copyright` を入力させる（2026-12-15 ユーザー決定）。記録の `evidence_overridden` に上書きした根拠の種類を残し、照合では `declared_over_evidence`・`individual_review`・`rights_review_required: true` になる。

| `review_status` | 条件 | `origin` | `initial_decision` |
|---|---|---|---|
| `evidence_only` | 有効な申告なし | detected | 下 |
| `declared` | 申告が有効 | 申告 | self_authored は `candidate`、third_party は `individual_review` |
| `declared_over_evidence` | 第三者の根拠を上書きした self_authored | `self_authored` | `individual_review` |
| `declaration_stale` | 構成ハッシュが変わった（申告は無視。戻せば再び有効） | detected | 下 |
| `declaration_conflict` | 今の根拠と矛盾する（公式、除外、enterprise、確認のない第三者の根拠） | detected（申告は使わない） | `stop` |
| `not_assessable` | 台帳が信用できない（全 Skill） | detected | 下 |

根拠だけの `initial_decision`: 除外は `excluded`、`enterprise_managed` は `not_convertible`、`official`・`third_party` は `individual_review`（自動変換なし）、`unknown` は `hold`。これは設計 §7.1 の「初期判断」で、権利の判定（02-02）の前の入口にすぎない。`candidate` でも、変換してよいことを意味しない。

## 4. 申告の台帳

- 場所: `--state-dir DIR`、なければ `$XDG_STATE_HOME/scriptfy`（絶対パスのとき）、なければ `~/.local/state/scriptfy`。`provenance.json`（0600）、`provenance.lock`。ディレクトリは 0700。走査するフォルダの中には置けない（終了コード 2）。
- 形: `{"schema_version": 1, "records": [...]}`。記録: `declaration_id`、`skill_id`、`source_hash`、`origin`、`name`、`scope`、`evidence_overridden`、`declared_at`（UTC）、`method`（`interactive_terminal`）、`prev`、`hash`。`hash` は `hash` 以外の正規化 JSON の SHA-256、`prev` は直前の `hash`。
- `store.status`: `absent`（正常）、`ok`、`invalid`（JSON・スキーマ・連鎖の誤り、重複キー、1 MiB 超）、`insecure`（所有者・権限）、`rejected`（symlink、通常のファイルでない）、`unreadable`。`absent`・`ok` 以外では申告を一切使わず、追記もしない（終了コード 5）。
- 書き込みはロックを取り、同じフォルダの一時ファイルに書いて `fsync` し、`replace` で置き換える。読み取り（`provenance`）は何も作らない。
- **限界:** 連鎖は、うっかりや雑な書き換えを見つけるためのもので、同じ利用者に対する防御ではない（設計 §16）。最後の記録を消す書き換えは見つからない。プログラムが勝手に申告できないのは、`declare` が制御端末で聞くから（§5）。

## 5. コマンド

- `scriptfy provenance [ルートの指定] [--state-dir DIR] [--skill-id ID]... [--format table|json]` — 読み取り専用。終了コードは inventory と同じ（走査できないルートは 2、16 KiB 超は 8）。`--skill-id` が走査結果になければ 2。
- `scriptfy declare SKILL_ID --as {self_authored,third_party,unknown} [ルートの指定] [--state-dir DIR] [--format table|json]` — 質問と入力は `/dev/tty` だけ。制御端末がなければ走査より先に終了コード 3。入力は `--as` の値そのもの（第三者の根拠の上書きは追加で `I hold the copyright`）。確認のあとにもう一度走査し、変わっていれば 6。台帳が使えなければ 5。端末に出す文字（根拠、名前）は制御文字・双方向書式文字をエスケープする。
- 終了コード: 0 成功、2 入力の誤り、3 拒否・確認の不一致、5 台帳が使えない、6 確認の間に変わった、8 出力が大きすぎる。

## 6. この版の限界

- Git の remote、インストール済みプラグインのメタデータ、enterprise は読まない。
- 対話の確認は、プログラムを防ぐ強い境界ではない（擬似端末を操作できるプログラムは入力できる。設計 §7.3）。外部へのアクセスや書き込みは OS と Claude Code の権限でも守る。
- `skill/scriptfy/` の実物はまだない（02-04）。Scriptfy 自身の除外は、名前の規則を合成した Skill で確かめた。
