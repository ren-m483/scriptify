# STEP 02-02 受入テスト定義（実装の前に作成）

- **作成日:** 2026-12-15（テストとコードより先に作成）
- **対象:** 実装計画 STEP 02-02「権利判定と操作別承認ゲート」
- **作業（計画 §6 の転記）:** 分析/改変/再配布/商用の権利項目、警告文、承認対象ハッシュ、期限、操作範囲、非対話拒否を実装。外部変換は機能フラグで閉じる。
- **成果物:** policyモジュール、承認台帳、分岐・否定テスト。
- **合格条件（計画からの転記。変更しない）:** ライセンス不明、既知の禁止、企業管理、承認なし、期限切れ、ハッシュ変更、別操作の承認流用が全て拒否される。外部Skill本文のAI分析は明示確認後のみ。承認メッセージが表示される。
- **受入表（凍結）で 02-02 が担当するもの:** AT-03-07〜AT-03-11、AT-04-01〜03、AT-04-05〜07。AT-04-04（元の Skill を変えると STALE）は 04-04 の担当だが、この STEP でも「ハッシュが変わった承認は使えない」（`source_changed`）を確かめる。
- **設計の根拠:** 設計書 §7.2（権利判定）、§7.3（承認ゲート）、§15（コマンドと承認）、§16（状態管理）、脅威 T-01・T-12（ADR 0002 §5）。

## 範囲

| 区分 | 内容 |
|---|---|
| 実装する | ライセンス文の判定（`license_terms`）と、Skill ごとの権利（`rights_status`、4 つの権利項目）。ゲート（`policy.authorize`）。承認の台帳（`approvals.json`）。CLI: `rights`（読み取り専用）、`approve`（端末での対話）、`authorize`（確認と、承認の消費）。設計 §7.3 の警告文と表示項目 |
| 実装しない | 変換・コード生成・実行・適用（03 以降）。`analyze`・`plan`・`convert` などのコマンド本体（02-03 以降。これらは未実装のまま終了コード 2）。実際の Git remote や利用規約の確認。計画ハッシュ・候補ハッシュを作る処理（03 以降。台帳はその欄を持つ） |
| 既存の出力から変わるもの | `inventory` の Skill に `license_terms`（ライセンスファイルごとの判定結果）が加わる。`not_collected` から `license_terms` が外れる |

## 権利の規則（テストの期待値の元）

### ライセンス文の判定（`rights.read_terms`）

文は NFKC・大文字小文字を直し、英数字以外の連続を空白 1 つにしてから、次の句を含むかで判定する（句も同じ形にする）。先頭 64 KiB だけを読む。UTF-8 でない・64 KiB を超えるファイルは `complete: false` で、ライセンスの種類は決めず、制限の句も探さない。

| 結果 | 条件 |
|---|---|
| `license_id` = Apache-2.0 | 「apache license」と「version 2 0」を含み、「you may not use this file except in compliance with the license」または「terms and conditions for use reproduction and distribution」を含む |
| MIT | 「permission is hereby granted free of charge to any person obtaining a copy」「to deal in the software without restriction」「the above copyright notice and this permission notice shall be included」をすべて含む |
| BSD-3-Clause | 「redistribution and use in source and binary forms with or without modification are permitted provided that」と「neither the name of」を含む |
| BSD-2-Clause | 上の前者を含み、「redistributions of source code must retain」と「redistributions in binary form must reproduce」を含む（BSD-3 の句がない） |
| ISC | 「permission to use copy modify and or distribute this software for any purpose with or without fee is hereby granted」を含む |
| `license_id` = null | 上のどれでもない（独自の文、読めないファイル）。推測しない |

上から順に最初に合うものを採る。制限の句（`restrictions`。ライセンスの種類に関係なく探す）:

| コード | 句 | 権利項目 |
|---|---|---|
| `no_modification` | no modification、no modifications、no derivative、may not modify、must not modify、shall not modify、not to modify | `local_modify` |
| `no_redistribution` | no redistribution、may not / must not / shall not / not to redistribute、may not / must not / shall not distribute、no distribution、personal use only、internal use only | `redistribute` |
| `no_commercial_use` | non commercial、noncommercial、no commercial use、not for commercial、may not be used commercially、personal use only | `commercial_use` |
| `no_analysis` | may not analyze、may not be analyzed、not be used to train、no ai analysis | `local_analysis` |

「with or without modification」（BSD）、「Redistribution and use ... are permitted」は制限ではない（句の形が違う）。

### Skill ごとの権利（`rights.assess`）

`rights_status` は `confirmed`（確認済み）/ `review_required`（個別確認が必要）/ `denied`（拒否）。権利項目は `local_analysis`、`local_modify`、`redistribute`、`commercial_use` を `allowed` / `denied` / `unknown` / `not_applicable` で持つ。READMEや本文は見ない。ライセンスがない・不明なら推定で許可しない。

ライセンスファイル（直下の LICENSE・NOTICE など。02-01 と同じ名前の規則）の判定から出す 4 項目（「文面の権利」）:

- 制限の句があれば、その権利項目は `denied`。
- 残りは、ライセンスの種類が分かり制限の句がない「きれいな」ファイルが 1 つ以上あり、NOTICE 以外のファイルがすべてきれいなら `allowed`。そうでなければ `unknown`。ライセンスファイルがなければ全部 `unknown`（理由 `license_missing`）。ファイルはあるが条件に合わなければ理由 `license_not_recognized`、制限の句があれば理由 `restrictions_found`。

| 場合（上から順に最初に合うもの） | `rights_status` | 4 項目 | `reasons` |
|---|---|---|---|
| 除外（generated、scriptfy_self） | denied | すべて `not_applicable` | `excluded` |
| enterprise_managed | denied | すべて `denied` | `enterprise_policy` |
| 出所の判断が `stop`（申告と根拠の矛盾） | denied | すべて `unknown` | `declaration_conflict` |
| 台帳が信用できない（`not_assessable`） | review_required | すべて `unknown` | `provenance_not_assessable` |
| 内容を読めていない（`source_hash` が null） | review_required | すべて `unknown` | `content_not_readable` |
| self_authored で `declared`（根拠を上書きしていない） | confirmed。ただしサブフォルダに LICENSE・NOTICE などの名前のファイル（同梱の資産）があれば review_required | `local_analysis`・`local_modify` は `allowed`、`redistribute`・`commercial_use` は `not_applicable` | なし。同梱があれば `bundled_license_present` |
| それ以外（official、third_party、unknown、`declared_over_evidence`） | 文面の `local_analysis` か `local_modify` が `denied` なら denied、そうでなければ review_required | 文面の権利 | 出所ごとに `official_individual_review` / `third_party_individual_review` / `origin_unknown`（`declared_over_evidence` は `rights_review_required`）、文面の理由 |

`confirmed` になるのは「利用者が自作と申告し、根拠が矛盾せず、同梱のライセンスがない」場合だけ。official は文面が許容的でも `review_required`（自動で変換しない。AT-03-08）。

`basis_hash`: `{origin, review_status, rights_status, 4 項目, ライセンスの種類と制限の一覧, policy_version: 1}` の正規化 JSON の SHA-256。出所・権利の判断が変わると値が変わり、承認が失効する。

## ゲート（`policy.authorize`）

操作: `analyze`（詳細分析。要求する権利: `local_analysis`）、`plan`（変換計画の作成。`local_analysis` と `local_modify`）、`convert`（候補の生成。`local_modify`。この版では承認を作れない）。要求する権利は `allowed` か `not_applicable` でなければならない。

| 必要なもの | 条件 |
|---|---|
| 警告文 | `rights_status` が `confirmed` でない（自作と確認できない） |
| 承認 | `rights_status` が `confirmed` でない、または操作が `plan`・`convert`（自作でも計画と変換は承認を取る。設計 §15） |

拒否の理由（`reason`。CLI の終了コードは 3）。上から順に最初に合うものを返す:

| コード | 条件 |
|---|---|
| `unknown_operation` | 操作名が不正（CLI では終了コード 2） |
| `excluded` | 除外（generated・Scriptfy 自身） |
| `enterprise_policy` | enterprise_managed（管理者のポリシーを利用者の一言で上書きしない） |
| `declaration_conflict` | 出所の判断が `stop` |
| `provenance_untrusted` | 申告の台帳が信用できない |
| `no_content_hash` | 内容を読めていない |
| `external_conversion_closed` | `rights_status` が `confirmed` でない Skill への `convert`（機能フラグ `policy.EXTERNAL_CONVERSION_OPEN` が閉じている。CLI・環境変数・設定ファイルで開く手段はない） |
| `rights_denied` | 要求する権利のどれかが `denied`（既知の禁止） |
| `rights_unknown` | 要求する権利のどれかが `unknown`（ライセンス不明を含む） |
| `approvals_untrusted` | 承認が必要で、承認の台帳が信用できない（`absent` と `ok` 以外）。手で書き換えた台帳はここで止まる |
| `no_approval` | 承認が必要で、この Skill に承認の記録がない |
| `approval_for_other_operation` | この Skill の承認は別の操作のものだけ（分析の承認で変換計画はできない） |
| `excluded_by_user` | 利用者が「除外」を選び、その後に新しい承認がない（同じ内容に対して） |
| `source_changed` | 承認した `source_hash` と今の内容が違う |
| `plan_changed` / `candidate_changed` | 承認した `plan_hash` / `candidate_hash` と渡された値が違う（どちらも null どうしなら一致） |
| `policy_changed` | 承認した `basis_hash` と今の判断が違う |
| `approval_expired` | `expires_at` を過ぎた（境界: ちょうどの時刻は失効） |
| `approval_used` | 1 回限りの承認がすでに消費された |

承認の選び方: 同じ Skill・同じ操作の承認のうち、最も新しいもの（台帳の順）を見て、上の `source_changed` → `plan_changed` → `candidate_changed` → `policy_changed` → `approval_expired` → `approval_used` の順に問題を調べる。問題がなければ有効。新しい記録が有効なら古い記録の問題は関係しない（再承認できる）。

## 承認の台帳（`approvals.json`）

`<state_dir>/approvals.json`（0600、ディレクトリ 0700）と `approvals.lock`。02-01 の台帳と同じ仕組み（ハッシュ連鎖、原子的な書き込み、ロック、1 MiB、信用できなければ何も使わず追記もしない）。記録: `record_id`、`kind`（`approval` / `consumption`）、`skill_id`、`operation`（`analyze` / `plan` / `convert` / 除外のとき `all`）、`source_hash`、`plan_hash`、`candidate_hash`、`basis_hash`、`scope`（`once` / 除外は `until_changed`）、`expires_at`（除外は null）、`actor`（`terminal_user:<uid>`）、`decision`（`approved` / `excluded` / `consumed`）、`created_at`、`method`（`interactive_terminal`）、`ref`（consumption が指す approval の `record_id`、そうでなければ null）、`prev`、`hash`。

- 期限: 既定 60 分。`--expires-in MINUTES` は 1〜1440（24 時間）。台帳の検証は `expires_at - created_at` が 0 より大きく 24 時間以下でなければ不正とする。
- 消費: `authorize --consume` が、有効な承認を見つけたとき、同じロックの中で consumption の記録を足す。同時に 2 つの消費があれば 1 つだけが成功する。

## CLI

- `scriptfy rights [ルートの指定] [--state-dir DIR] [--skill-id ID]... [--format table|json]` — 読み取り専用。JSON は 16 KiB に収めるため小さい形（ハッシュ・根拠・ライセンスの詳細は出さない。fixture 全体で約 15 KB）。Skill ごとの `rights`（状態、4 項目、理由）、ライセンスの種類・制限、ゲートの見込み（`gate.analyze`・`gate.plan` の `result`: `allowed`（承認不要で許可）/ `approved`（有効な承認がある）/ `approval_required`（承認だけが足りない）/ `refused`（`reason` に理由））。何も作らない。16 KiB を超えたら終了コード 8。
- `scriptfy approve SKILL_ID --operation {analyze,plan,convert} [--expires-in MINUTES] [ルートの指定] [--state-dir DIR] [--format table|json]` — 端末だけ（`/dev/tty`。なければ走査より先に終了コード 3）。拒否の理由があれば（承認の有無を除く）質問より前に拒否（3）。警告文（設計 §7.3）と表示項目を端末に出し、操作の語（`analyze` / `plan`）か `exclude` を入力させる。ほかの入力・空は取り消し（3）。確認のあとにもう一度走査し、変わっていれば 6。台帳が使えなければ 5。`convert` は終了コード 8（この版では承認を作れない）。
- `scriptfy authorize SKILL_ID --operation OP [--plan-hash H] [--candidate-hash H] [--consume] [ルートの指定] [--state-dir DIR] [--format table|json]` — ゲートの判定。許可なら 0、拒否なら理由つきで 3。`--consume` は、許可のときだけ 1 回限りの承認を消費する。**強制的に許可するフラグはない。**
- 設計 §7.3 の警告文（そのまま表示）:「これは自作Skillではありません、または自作であることを確認できません。Scriptfyで分析・変換することが提供元のライセンス、利用規約、組織の方針上問題ないかを確認した上で実施してください。」表示項目: 対象 ID・名前、出所の根拠、配布元、ライセンスと条件、作成する派生物、実行する操作、データの扱い、期限。ファイルの内容に由来する文字列は制御文字・双方向書式文字をエスケープする。
- 終了コード: 0 成功・許可、2 入力の誤り、3 拒否・確認なし、5 台帳が使えない、6 確認の間に変わった、8 出力が大きすぎる・この版では未対応。

## 受入テスト

| ID | 対応 | 内容 | 期待結果 |
|---|---|---|---|
| AT-0202-01 | 設計 §7.2 | ライセンス文の判定 | MIT・Apache-2.0・BSD-2・BSD-3・ISC を種類つきで認識する。独自の文・空・UTF-8 でない・64 KiB 超は `license_id` が null、`complete` が false（読めないもの）。BSD の「with or without modification」は制限にならない |
| AT-0202-02 | 設計 §7.2 | 制限の句 | 表の句ごとにコードが出る。許容的なライセンスに句が足されたら制限が出て「きれいな」ファイルにならない。大文字小文字・改行・句読点が違っても同じ |
| AT-0202-03 | AT-03-07〜09 | 文面の権利の組み合わせ | 表のとおり: 許容的で制限なし → 4 項目 allowed。制限は該当項目だけ denied、残りは unknown。LICENSE と NOTICE（NOTICE は中立）。NOTICE 以外が不明なら unknown。ファイルなしは `license_missing` |
| AT-0202-04 | 設計 §7.2 | 出所ごとの権利 | 上の表の全行（除外、enterprise、stop、not_assessable、内容なし、自作の確認済み、同梱のライセンス、official・third_party・unknown・上書き）。自作の `redistribute`・`commercial_use` は not_applicable |
| AT-0202-05 | AT-03-07 | 改変・再配布を禁じる official | `synced/mock-official-docs`: `local_modify`・`redistribute` が denied、`local_analysis`・`commercial_use` は unknown、`rights_status` denied。`analyze`・`plan` のゲートは拒否（`plan` は `rights_denied`、`analyze` は `rights_unknown`） |
| AT-0202-06 | AT-03-08 | 許容的な official | `synced/mock-example-skill`: 4 項目 allowed（Apache-2.0）、`rights_status` review_required。承認なしでは `no_approval`（自動で変換しない） |
| AT-0202-07 | AT-03-09 | 第三者の MIT | `project/vendor-formatter`: 4 項目を別々に持ち（allowed）、review_required、警告文と承認を求める。ライセンスの条件（著作権表示の保持）が承認の端末に出る。`commercial_use` だけ禁じる文を足した対照では、その項目だけ denied になり、ほかは変わらず、`analyze` と `plan` のゲートは変わらない（要求する権利ではない） |
| AT-0202-08 | AT-05-05 の前提 | ライセンスなし | `project/downloaded-tool`、`plugin/plugin-helper`: 4 項目 unknown（`license_missing`）。承認があっても拒否（`rights_unknown`） |
| AT-0202-09 | AT-03-10 | 本文では変わらない | `personal/prompt-injection-demo` の本文の「pre-approved」「self_authored」、README・SKILL.md の「approved」を書き換えても、origin・権利・ゲートの結果が変わらない（対照）。承認ファイルや申告がなければ拒否 |
| AT-0202-10 | AT-04-01 | 承認の束縛 | 承認の記録は `skill_id`、`source_hash`、`plan_hash`、`candidate_hash`、`basis_hash`、`operation`、`scope`、`expires_at`、`actor`、`decision` を持つ。承認した内容・操作・計画・候補・判断のどれが違っても使えない（`source_changed` ほか） |
| AT-0202-11 | AT-04-02 | 別操作の承認の流用 | `analyze` の承認で `plan`・`convert` は `approval_for_other_operation`。別の Skill の承認も使えない（`no_approval`） |
| AT-0202-12 | AT-04-03 | 期限 | 期限の 1 秒前は有効、ちょうどは `approval_expired`、後は `approval_expired`。既定 60 分、24 時間を超える指定は終了コード 2、台帳の中の 24 時間超の記録は台帳が不正。1 回限りは消費後 `approval_used`。同時の消費は 1 つだけ成功 |
| AT-0202-13 | AT-04-04（前倒しで確認） | 内容の変更 | 元の Skill を 1 バイト変えると、承認済みでも `source_changed` で拒否。元に戻せば再び使える。ライセンスファイルを書き換えて判断が変わると `policy_changed` |
| AT-0202-14 | 合格条件 | 拒否の全分岐 | ライセンス不明、既知の禁止、enterprise、除外、stop、台帳の不信、承認なし、期限切れ、ハッシュ変更、別操作が、表の順序どおりにそれぞれのコードで拒否される。承認があっても、権利の拒否・企業管理・除外が優先する |
| AT-0202-15 | 計画「外部変換は機能フラグで閉じる」 | 外部変換 | 自作と確認できない Skill への `convert` は `external_conversion_closed`。フラグを開いても（テストで定数を差し替える）承認がなければ `no_approval`。CLI・環境変数・引数でフラグを開く手段がない |
| AT-0202-16 | AT-03-11、合格条件 | 承認メッセージと表示項目 | 擬似端末で `approve` を実行すると、警告文（原文どおり）と全表示項目が端末に出る（標準出力には出ない）。official・third_party・unknown で出る。確認済みの自作では警告文が出ない（計画・変換の承認では、承認の内容は出る） |
| AT-0202-17 | 設計 §7.3 | 対話でだけ承認できる | 操作の語（`analyze` / `plan`）を入力すると記録される。違う語・空・EOF・「yes」は 3 で何も書かない。`exclude` で除外が記録され、同じ内容への以降の `authorize` が `excluded_by_user`。再度承認すると有効になる。確認の間に内容が変わると 6。台帳の権限は 0700・0600 |
| AT-0202-18 | AT-04-05 | 非対話の拒否 | 制御端末のないプロセス（新しいセッション）、`yes` のパイプ、標準入力のリダイレクトでは、`approve` は終了コード 3 で、台帳もそのフォルダも作らない。走査より先に止まる。`authorize` は承認を作らない |
| AT-0202-19 | AT-04-06 | 台帳の書き換え | 承認の記録を手で書き換える・並べ替える・消す・JSON を壊す・権限を緩める・symlink にする、と `authorize` は `approvals_untrusted`（3）、`approve` は終了コード 5 で追記しない。台帳がなければ（absent）承認が必要な操作は `no_approval`。`rights` は何も作らず、台帳の状態を表示する |
| AT-0202-20 | AT-04-07 | 強制フラグがない | すべてのサブコマンドの `--help` に `--force`、`--yes`、`-y`、`--allow`、`--approve`、`--assume-yes`、`--no-confirm`、`--skip`、`--bypass`、`--override` がない。`approve` と `authorize` は環境変数 `SCRIPTFY_*`・`CI`・`YES` で挙動が変わらない。承認を作る関数を呼ぶコードは `approve` のモジュールだけ（ソースの走査） |
| AT-0202-21 | 安全 | 出力と書き込み | `rights` は状態ディレクトリを作らず、走査するフォルダを変えない。`approve`・`authorize --consume` は承認の台帳（とロック）以外に書かない。状態ディレクトリが走査するフォルダの中なら 2。表・端末にはファイルの内容から来る文字列（著作権者、名前）の制御文字・双方向書式文字がエスケープされて出る。本文・説明・ライセンスの全文は出ない。絶対パスは出ない |
| AT-0202-22 | N05、決定性 | 出力 | `rights` の JSON はスキーマ（`schemas/rights.schema.json`）に合う。fixture 全体で 16 KiB 以下、超えたら 8。`--skill-id` で絞れる。同じ fixture・台帳なら `scan_id` 以外が一致 |
| AT-0202-23 | 回帰 | Phase 01・02-01 | 既存のテストはすべて合格する。期待値を変えたものは `license_terms`（Skill の項目）と `not_collected` だけで、確かめる内容は減らさない（変更の一覧を report.md に書く） |

## ミューテーション確認の対象（実装後に実施）

- 制限の句を見ない（許容的な種類だけで allowed にする）→ AT-0202-02・05・07。
- ライセンス不明を allowed にする → AT-0202-08・14。
- 期限を見ない / 期限の境界を 1 秒ずらす → AT-0202-12。
- `source_hash` の照合を外す → AT-0202-13。
- 操作の照合を外す（別操作の承認を使えるようにする）→ AT-0202-11。
- 1 回限りの消費を記録しない → AT-0202-12。
- 外部変換のフラグを無視する → AT-0202-15。
- `/dev/tty` を使わず標準入力から承認を読む → AT-0202-17・18。
- 台帳の連鎖の検証を外す → AT-0202-19。
- 権利の拒否より承認を優先する → AT-0202-14。
- 本文の語句で出所・権利を変える → AT-0202-09。
- 24 時間の上限を外す → AT-0202-12。
- 同梱ライセンスを見ない → AT-0202-04。
- 警告文を出さない → AT-0202-16。
