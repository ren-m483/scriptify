# STEP 02-01 受入テスト定義（実装の前に作成）

- **作成日:** 2026-12-15（テストとコードより先に作成）
- **対象:** 実装計画 STEP 02-01「出所分類とユーザー申告」
- **作業（計画 §6 の転記）:** self_authored/official/third_party/enterprise_managed/unknown/generated。根拠とユーザーの確認記録を分離。パスだけで自作と断定しない。
- **成果物:** provenanceモデル、登録・照合ロジック、fixture分類表。
- **合格条件（計画からの転記。変更しない）:** 不明はunknown、同期は出所と保存場所を分離、派生とScriptfy自身を除外。ユーザー申告と公式証拠が矛盾する場合停止。
- **受入表で 02-01 が担当するもの:** AT-03-01〜AT-03-06。AT-03-10（本文の「self_authored」で出所が変わらない）は 02-02 の担当だが、出所の側（本文は出所を変えない）はここで確かめる。
- **ユーザーの決定（2026-12-15、この STEP の開始時）:** 第三者の根拠（LICENSE/NOTICE の著作権者、plugin.json の作者）があるのに「自作」と申告した場合は、別の文言での追加確認を求めたうえで許可し、「根拠を上書きした」と記録する。後の権利判定（02-02）では必ず個別確認にする。公式の根拠と矛盾する申告は常に停止する。

## 範囲

| 区分 | 内容 |
|---|---|
| 実装する | 出所のモデル（`provenance`）、根拠の収集（同梱の LICENSE/NOTICE の著作権者、plugin.json の作者を `evidence` に足す）、根拠だけからの判定（detected）、申告の台帳（状態ディレクトリ）と照合、対話だけの申告コマンド、`provenance` コマンド（表・JSON）、派生 Skill と Scriptfy 自身の除外、fixture 分類表 |
| 実装しない | 権利・ライセンスの判定（02-02。ここでは著作権者の文字列を集めるだけ）、操作別の承認（02-02）、Git の remote（読まない。限界として記録）、インストール済みプラグインの `*.meta.json`（走査しない範囲）、enterprise の走査（パスが未確認。モデルと規則だけ作り、単体テストで確かめる）、`skill/scriptfy/` の実物（02-04。除外の規則は合成した Skill で確かめる）、日本語の表示（F15） |
| 既存の出力から変わるもの | `inventory` の Skill の `evidence` に `license_file`・`plugin_manifest` が加わる。`not_collected` の中身が変わる。スキーマ・仕様書を更新する |

## 判定の規則（テストの期待値の元）

### 根拠（`evidence`）

| `kind` | 取り方 | 内容 |
|---|---|---|
| `synced_manifest` | 01-03 のまま | `source` |
| `plugin_manifest` | プラグインの `.claude-plugin/plugin.json` の `author`（文字列、または `name` が文字列のオブジェクト）。空・長すぎ（200 文字超）は無視 | `author` |
| `license_file` | Skill のフォルダの**直下**で、名前が `LICENSE`・`LICENCE`・`COPYING`・`NOTICE`・`COPYRIGHT`（大文字小文字を問わない。`.txt` などの拡張子や `-MIT` が付いてもよい）のファイル。サブフォルダの中は使わない。先頭 64 KiB だけ UTF-8 として読む | `file`、`copyright_holders`（最大 5。重複なし。1 件 200 文字まで） |

著作権者の取り方: 行頭が `Copyright`（`(c)` か `©` が付くか、年が付くもの）、`©`、または `(c)` の直後に年があるもの。年（`2026`、`2020-2026`、`2020, 2026`）のあとを著作権者とし、末尾の `All rights reserved.` は除く。`[yyyy] [name of copyright owner]`、`<year> <copyright holders>` のようなひな形、空、`(c) You must retain…` のような条文は著作権者にしない。UTF-8 でないファイルは著作権者なし。

### 根拠だけからの判定（`detected_origin`）

優先順位: **generated** > **enterprise_managed** > **official** > **third_party** > **unknown**。

| 判定 | 条件 |
|---|---|
| generated | 01-04 の `generated` が付いている（manifest が壊れていても） |
| enterprise_managed | スコープが `enterprise`（この版の走査では出ない。単体テストで確かめる） |
| official | 同期の manifest の `source` が `anthropic` または `anthropic-example`（実機で見えた値） |
| third_party | `plugin_manifest` の `author` がある、または `license_file` に著作権者がある |
| unknown | 上のどれでもない。**保存場所（personal・project・追加ディレクトリ・同期・プラグイン）だけでは決めない**。READMEや本文の記述も根拠にしない |

- 根拠が複数あっても `evidence` にはすべて残す。official と third_party の根拠が両方ある場合は official（どちらも個別確認で、自動変換しない）。
- `basis` は判定を決めた根拠の `kind` の一覧。unknown では空。
- 同期の Skill は、manifest の `source` が上の値以外、または manifest に項目がない場合は unknown（保存場所が同期でも出所は決まらない）。`storage`（`scope`、`root_id`）を出所と別に出す。

### 除外（`exclusion`）

- `generated`: 派生 Skill（01-04 の判定）。
- `scriptfy_self`: フォルダ名、frontmatter の `name`、呼び出しの名前（`:` の後ろ）、プラグイン名のどれかが `scriptfy`（NFKC に直し、大文字小文字を区別しない）。`scriptify`（旧版）や `scriptfy-helper` は除外しない。
- 除外された Skill は出所の判定（`origin`）を持つが、`initial_decision` は `excluded`。申告は拒否する。

### 申告（`declaration`）と照合

- 申告できる値: `self_authored`、`third_party`、`unknown`（申告の取り下げ）。`official`・`generated`・`enterprise_managed` は根拠からだけ決まり、申告できない。
- 申告は **skill_id と構成ハッシュ（`source_hash`）に結びつく**。台帳の中で同じ skill_id の最新の記録が有効。`unknown` の記録は取り下げ。
- 申告を受け付けない（拒否・終了コード 3）場合:

| 理由コード | 場合 |
|---|---|
| `no_content_hash` | 構成ハッシュがない（`missing`・`unreadable`・`rejected`・`incomplete`） |
| `excluded` | 派生 Skill、Scriptfy 自身 |
| `enterprise_managed` | enterprise の Skill |
| `official_evidence` | 公式の根拠がある（自作でも第三者でも、公式と食い違う申告は停止） |
| `third_party_evidence_unconfirmed` | 第三者の根拠があり、`self_authored` を追加の確認なしで申告した |

  `unknown`（取り下げ）はどの Skill でも受け付ける（構成ハッシュがなければ `source_hash` は null）。
- 照合（`provenance`）の結果:

| `review_status` | 条件 | `origin` | `initial_decision` |
|---|---|---|---|
| `evidence_only` | 申告なし（または取り下げ済み） | detected と同じ | 下の表 |
| `declared` | 申告が有効（ハッシュが一致、根拠と矛盾しない） | 申告した値 | self_authored は `candidate`、third_party は `individual_review` |
| `declared_over_evidence` | `self_authored` の申告が、第三者の根拠の上書きの確認つきで有効 | `self_authored` | `individual_review`（`rights_review_required: true`） |
| `declaration_stale` | 構成ハッシュが変わった | detected と同じ（申告は無視） | 下の表 |
| `declaration_conflict` | 有効だったはずの申告が、今の根拠（公式、除外、enterprise、上書きの確認がない第三者の根拠）と矛盾する | detected と同じ（**申告は使わない**） | `stop` |
| `not_assessable` | 台帳が信用できない（`store.status` が `ok`・`absent` 以外）。どの Skill に申告があるか確かめられないので、**すべての Skill** がこの状態になり、申告はすべて無視する | detected と同じ | 下の表 |

  detected から `initial_decision`: self_authored は申告だけ。`official`・`third_party` は `individual_review`、`enterprise_managed` は `not_convertible`、`unknown` は `hold`、除外された Skill は `excluded`。
  台帳が使えないときは、申告があるかどうかも分からないので、すべての Skill が `not_assessable`（上の表）。

### 申告の台帳（状態ディレクトリ）

- 場所: `--state-dir DIR`、なければ `$XDG_STATE_HOME/scriptfy`（絶対パスのときだけ）、なければ `~/.local/state/scriptfy`。ファイルは `provenance.json`、ロックは `provenance.lock`。
- 形: `{"schema_version": 1, "records": [...]}`。記録: `declaration_id`、`skill_id`、`source_hash`（または null）、`origin`、`name`、`scope`、`evidence_overridden`（上書きした根拠の `kind` の一覧）、`declared_at`（UTC）、`method`（`interactive_terminal`）、`prev`、`hash`。`hash` は `hash` を除いた記録の正規化 JSON の SHA-256、`prev` は直前の記録の `hash`（最初は `null`）。
- 台帳が信用できない（`store.status`）: `absent`（ファイルなし。正常）/ `ok` / `invalid`（JSON が壊れている、重複キー、スキーマ違反、`hash`・`prev` が合わない、1 MiB 超）/ `insecure`（所有者が違う、グループ・その他に権限がある、ディレクトリが 0700 でない）/ `rejected`（symlink、通常のファイルでない）/ `unreadable`。`absent` と `ok` 以外では申告を一切使わず、追記も拒否する（終了コード 5）。
- 書き込み: ディレクトリ 0700、ファイル 0600。ロックを取り、同じフォルダの一時ファイルに書いて `fsync` し、`os.replace` で置き換える。`provenance`（照合）は何も作らない。
- 状態ディレクトリが走査するフォルダの中にある場合は、走査の前に終了コード 2 で止める。

### CLI

- `scriptfy provenance [ルートの指定] [--state-dir DIR] [--skill-id ID]... [--format table|json]`（既定は table）。読み取り専用。終了コードは inventory と同じ（走査できないルートがあれば 2、標準出力が 16 KiB を超えれば 8 で何も出さない）。`--skill-id` が走査結果になければ 2。
- `scriptfy declare SKILL_ID --as {self_authored,third_party,unknown} [ルートの指定] [--state-dir DIR] [--format table|json]`。**制御端末（`/dev/tty`）が開けなければ、走査より先に終了コード 3 で止め、何も書かない**（パイプ、リダイレクト、エージェントの Bash からは受け付けない）。確認の質問と入力は `/dev/tty` だけで行い、標準入出力は使わない。確認の文言をそのまま入力させる（`--as` の値。第三者の根拠を上書きするときは、追加で `I hold the copyright`）。入力が違えば何も書かず終了コード 3。確認のあとにもう一度走査し、skill_id がなくなった・構成ハッシュが変わっていれば終了コード 6 で何も書かない。台帳が使えなければ 5。
- 終了コード: 0 成功、2 入力の誤り、3 拒否（対話でない、根拠と矛盾、確認の不一致）、5 台帳が使えない、6 確認の間に変わった、8 大きすぎる出力。

## 受入テスト

| ID | 対応 | 内容 | 期待結果 |
|---|---|---|---|
| AT-0201-01 | AT-03-01〜04、AT-03-06 | fixture 全体（personal・同期・project・プラグイン）を `provenance` にかける | カタログの `origin_detected` と全 Skill が一致する（26 件。カタログの 27 件のうち `.trash` の 1 件は走査しない）。`basis`: 同期は `synced_manifest`、vendor-formatter は `license_file`、プラグインは `plugin_manifest`、downloaded-tool は空 |
| AT-0201-02 | AT-03-04、AT-03-05 | 根拠のない Skill、本文や README が出所を述べる Skill | unknown。本文の「self_authored」「official」「pre-approved」や README の「downloaded」で判定が変わらない（対照として本文を書き換えても `origin` が同じ） |
| AT-0201-03 | AT-03-02 | 保存場所だけでは決まらない | project の Skill は `self_authored` にならない（vendor-formatter は third_party、downloaded-tool と report-helper は unknown）。追加ディレクトリ・プラグイン（author なし）・personal も unknown |
| AT-0201-04 | AT-03-01、F02 | 同期は出所と保存場所を分ける | 各記録に `storage`（scope、root_id）と `origin` が別にある。同期で official の manifest source → official、未知の `source`・manifest に項目なし → unknown。同期の Skill を利用者が自作と申告できる（公式の根拠がなければ）。同期のキャッシュは書き換わらない |
| AT-0201-05 | AT-03-06 | 派生 Skill | origin generated、decision excluded、manifest が壊れていても同じ。名前だけ `-scriptfy` の Skill は generated にならない。申告は理由 `excluded` で拒否 |
| AT-0201-06 | 合格条件 | Scriptfy 自身 | フォルダ名・frontmatter の name・プラグイン名が `scriptfy`（大文字・全角でも）の Skill は `exclusion: scriptfy_self`、decision excluded。`scriptify`・`scriptfy-helper` は除外しない。申告は拒否 |
| AT-0201-07 | AT-03-05 | 申告で self_authored になる | 申告なし: unknown / hold。申告あり: `origin` が self_authored、`review_status` が declared、decision が candidate。`evidence[]` は申告の前後で同じ（根拠と申告は別の場所）。`declaration` に `declaration_id`、`declared_at`、`source_hash` |
| AT-0201-08 | 合格条件 | 公式の根拠と矛盾する申告は停止 | 申告できない（`official_evidence`、終了コード 3）。すでにある申告が、あとで公式の根拠と矛盾した場合（manifest の source が変わった）は `declaration_conflict`、decision `stop`、origin は detected のまま |
| AT-0201-09 | ユーザーの決定 | 第三者の根拠と self_authored の申告 | 追加の確認なしは `third_party_evidence_unconfirmed` で拒否。確認つきで受け付け、`evidence_overridden` に根拠の kind を残し、origin self_authored、`declared_over_evidence`、decision `individual_review`、`rights_review_required: true`。あとから第三者の根拠が増えた申告は `declaration_conflict` |
| AT-0201-10 | F14（変更検知） | 内容が変わった | 申告は `declaration_stale`（無視）で detected に戻る。内容を元に戻せば再び有効 |
| AT-0201-11 | 設計 §7.3、脅威 T-01・T-12 | 申告は対話だけ | パイプ・リダイレクトでは終了コード 3 で何も書かない（制御端末のない子プロセス）。擬似端末で正しい文言を入力すると記録される。違う文言・空入力は 3 で何も書かない。確認の間に内容が変わると 6。台帳の権限（ディレクトリ 0700・ファイル 0600）。標準出力に確認の質問が出ない |
| AT-0201-12 | 設計 §16 | 台帳の整合性 | 手で書き換えた記録・並べ替え・削除・壊れた JSON・重複キー・未知の `schema_version`・1 MiB 超・権限が緩い・symlink・他人の所有は、`store.status` が invalid / insecure / rejected になり、申告をすべて無視する。追記は終了コード 5 で何も書かない。台帳がなければ absent で正常 |
| AT-0201-13 | N01、脅威 T-01・T-15 | 安全 | `provenance` は状態ディレクトリを作らず、走査するフォルダを変えない。`declare` は台帳（とロック）以外に書かない。状態ディレクトリが走査するフォルダの中なら 2。表に出る著作権者・作者の制御文字・双方向書式文字はエスケープ。本文・説明は出さない。絶対パスを出さない |
| AT-0201-14 | N05、決定性 | 出力 | JSON はスキーマ（`schemas/provenance.schema.json`）に合う。16 KiB 以下（fixture 全体）。超えたら 8。`--skill-id` で絞れる。同じ fixture と台帳なら `scan_id` 以外が一致 |
| AT-0201-15 | — | 著作権者の読み取り | 規則の表のとおり（MIT、Apache の条文とひな形、`©`、年の範囲、`All rights reserved`、UTF-8 でない、長い行、上限）。LICENSE のサブフォルダ内のファイルは使わない |
| AT-0201-16 | 回帰 | Phase 01 | 既存のテストはすべて合格する。期待値を変えたものは `evidence`（同期の根拠、プラグインの作者）と `not_collected` だけで、確かめる内容は減らさない（変更の一覧を report.md に書く。実装中に、プラグインの作者を漏らさないことを確かめるテスト 1 件の期待値も、根拠として出すようになったため変えた） |

## ミューテーション確認の対象（実装後に実施）

- 保存場所から self_authored にする（personal・project の既定を自作にする）→ AT-0201-01・02・03 が失敗すること。
- 公式の根拠と申告の矛盾を見逃す → AT-0201-08。
- `/dev/tty` を使わず標準入力から読む → AT-0201-11。
- 台帳のハッシュ検証を外す → AT-0201-12。
- 構成ハッシュの照合を外す → AT-0201-10。
- 上書きの確認なしで受け付ける → AT-0201-09。
- 派生 Skill・Scriptfy 自身の除外を外す → AT-0201-05・06。
- 本文の語句で判定を変える → AT-0201-02。
