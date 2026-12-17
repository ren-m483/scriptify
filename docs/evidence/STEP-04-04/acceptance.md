# STEP 04-04 受入条件（実装の前に書いた）

2026-12-17。根拠: 設計書 §13（適用・更新・復元）・§15（rollback は承認必須）・§16（状態と deployment レコード）、実装計画書 §7 STEP 04-04、受入表 AT-10-06〜09、ADR 0007。

## 1. 範囲と、先に決めたこと

- **作るもの:** `scriptfy rollback SKILL_ID --target-root DIR [--alias A] [--preview]`（派生物の撤去・前の世代への復元・手編集の扱い・異常終了からの復旧。端末の承認 `rollback` が必要）、`scriptfy approve --operation rollback`、`scriptfy convert deploy` の**更新**（自分が置いた世代の上に、新しい READY の候補を入れ替える）、元の Skill が変わったときの `STALE` の明示、台帳 `deployments.json` の拡張（世代の保存、復旧用の記録）。
- **置き先は隔離したテスト用のルートだけ。** 実環境（`.claude` を含むパス）は rollback でも閉じる（終了コード 8）。実環境への適用と復元は STEP 04-05 で別に承認する。
- **復元できるのは Scriptfy が置いた派生物だけ。** 台帳に `committed` の世代がないもの（誰かが置いたフォルダ）は触らない（`not_managed`）。元の Skill には書かない。
- **手編集は勝手に消さない。** 派生物が置いたときと違えば（`EDITED`）、承認なしでは何も消さず、差分（ファイル名・変更の種類・ハッシュ・大きさ。**内容は出さない**）と退避先を示して止まる。承認があっても、先に**退避先へ安全に写して確かめてから**撤去する。写せないもの（リンク・特殊ファイル・多すぎる・大きすぎる）があれば止まる。
- **承認は、見た状態に束縛する。** `rollback` の承認は、そのとき見えた状態（置いた世代・フォルダの中身・退避先の名前・置き先）のハッシュを持つ。承認のあとに手編集が増えれば `binding_changed` で使えない。承認は適用の全判定のあと、ロックの中で 1 回だけ使い切る（04-03 の最初の適用は従来どおり）。
- **世代はすべて保存する。** 適用のたびに、確かめた中身を状態フォルダ（0700）の `generations/<deployment_id>/` に写す。これが「前の検証済みの世代」と、手編集の差分の基準になる。
- **STALE:** 元の Skill の中身が、計画が名指した（または適用したときの）ハッシュと違えば `STALE`。STALE の候補は適用も更新もできない（`stale`、6）。再分析・再承認・再検証を求める。置いてある派生物は黙って消さず、そのまま残す。復元は STALE でもできる。
- **異常終了の復旧は `rollback` が行う。** 終わっていない `started` があれば、`rollback` は復旧になる（承認が必要）。置き先を最後の `committed` の状態に戻し、記録を `failed(recovered)` で閉じる。何度実行しても結果は同じ。置き先が想定外なら触らず止まる。
- **既存の台帳の互換は取らない。** 04-03 の `deployments.json`（キーが足りない）は信頼できない台帳として扱う（`ledger_untrusted`）。リリース前で、実際の適用の記録はない。

## 2. 追加・変更するもの

- `scriptfy.deploy_ledger`: 記録に `action`（`apply`／`rollback`）、`source_hash`、`work_token`（一時フォルダ名の素。パスではない）を追加。`live()`（置いてある世代を、台帳の再生で求める）、`generation` は committed の apply の最大＋1、`previous_generation` は apply の直前に置いてあった世代。終わりの理由に `archive_failed`・`quarantine_failed`・`state_changed`・`recovered` を追加。
- `scriptfy.deployment`（純粋）: 状態の判定 `classify`（`NOT_APPLIED`／`DEPLOYED`／`EDITED`／`MISSING`／`INTERRUPTED`／`UNMANAGED`／`UNTRUSTED` と `stale` の旗）、`decide_rollback`（止める順序）、`diff`（ファイルごとの差分）、`rollback_binding`、`quarantine_id`、状態遷移表。
- `scriptfy.deployer`: 世代の保存と検証、`replace`（入れ替え・復元・撤去を、ロックの中で、前の状態を確かめ、ジャーナルを先に書き、前の中身を commit まで残して行う）、`quarantine`（手編集の退避）、`recover`（復旧）、自分の一時フォルダの掃除（終わった記録のものだけ）。
- `scriptfy.deploy_gate`: rollback のための事実の収集（`gather_rollback`）。
- `scriptfy.approvals`／`policy`／`approve`／`cli`／`reporting`: 操作 `rollback`（結びつけのハッシュは deploy と同じく `ref`）、`approve --operation rollback`、`rollback` コマンドと表、`convert deploy` の更新と `stale`。
- 文書: `docs/specs/deployment.md` の更新、`docs/specs/deployment-states.md`（状態遷移表）、ADR 0008。

## 3. 状態遷移表（要約。全体は `docs/specs/deployment-states.md`）

| 状態 | 条件（優先順） | `convert deploy` | `rollback` |
|---|---|---|---|
| UNTRUSTED | 台帳が信頼できない | 止める（6） | 止める（6） |
| INTERRUPTED | 終わっていない `started` がある | 止める（6。`rollback` で復旧と案内） | 復旧（承認） |
| UNMANAGED | 置き先に別名のものがあるが、置いてある世代がない | 止める（競合 6） | 触らない（`not_managed` 6） |
| EDITED | 置いてある世代のフォルダが、置いた中身と違う | 止める（`edited` 6） | 承認なしは止めて差分と退避先を示す（3）。承認ありは退避してから撤去・復元 |
| MISSING | 置いてある世代があるのに、フォルダがない | 止める（競合ではなく `missing` 6。`rollback` で記録を閉じると案内） | 記録だけ閉じる、または前の世代を復元（承認） |
| DEPLOYED | フォルダが置いた中身と一致 | 更新（新しい READY の候補・承認）。同じ候補なら `already_applied`（6） | 撤去（初回）または前の世代へ復元（承認） |
| NOT_APPLIED | 置いてある世代がない（初めて、または撤去済み） | 最初の適用（04-03） | `nothing_to_roll_back`（6） |
| （旗）stale | 元の Skill の中身 ≠ 置いたときの `source_hash` | **適用も更新も止める（`stale` 6）** | 復元できる（旗を示す） |

## 4. 合格条件

| ID | 内容 | 期待 |
|---|---|---|
| AT-0404-01 | 台帳の拡張 | 記録は `action`・`source_hash`・`work_token` を持つ。`apply` の `generation` は committed の apply の最大＋1、`previous_generation` は直前に置いてあった世代（なければ `null`）。`rollback` の記録は、外す世代・戻す世代・戻した中身のハッシュ（撤去なら `null`）を持つ。`live()` は台帳の再生で置いてある世代を返す（apply→rollback→apply の順でも）。キー・型・状態の規則を 1 つずつ変えた記録は台帳ごと信頼しない。04-03 の形の台帳は信頼しない。 |
| AT-0404-02 | 世代の保存 | 適用のたびに、確かめた中身が `generations/<deployment_id>/`（0700/0600）に、読み戻して検証したうえで残る。保存に失敗すれば何も置かず `failed(archive_failed)`。失敗・中断した適用の保存は残さない。保存が壊れていれば復元に使わない（`archive_missing`）。 |
| AT-0404-03 | 更新（AT-10-06 の前提） | 置いてある世代が DEPLOYED で、新しい READY の候補（検証 pass・性能 pass・制限・別名・置き先・承認は 04-03 と同じゲート）なら、`generation` が 1 つ増え、`previous_generation` が直前の世代になる。前の中身は commit まで `.scriptfy-<token>.old` に残り、commit のあとに消える。置いたあとの中身のハッシュが候補と一致する。承認は新しい世代の束縛（性能の記録・別名・置き先）。同じ候補なら `already_applied`（6）で承認を使わない。EDITED・MISSING・INTERRUPTED・UNMANAGED なら更新しない。 |
| AT-0404-04 | 状態の判定 | `classify` は表のとおり、優先順で 1 つの状態を返し、`stale` の旗を別に返す。`rollback --preview` はこの状態と、実行すれば何をするかを、何も書かず・承認も使わずに示す。 |
| AT-0404-05 | 初回の撤去（AT-10-06 前半） | DEPLOYED で `generation` が 1 なら、承認のあとで派生物のフォルダだけが消える。置き先の他のもの・元の Skill・状態フォルダの他の台帳は変わらない。台帳に `rollback` の `committed`（戻した中身 `null`）が残り、状態は `NOT_APPLIED` になる。もう一度実行すると `nothing_to_roll_back`（6）で承認を使わない。 |
| AT-0404-06 | 前の世代への復元（AT-10-06 後半） | 世代 2 が DEPLOYED なら、承認のあとで置き先が世代 1 の中身になり、そのハッシュは世代 1 の `artifact_hash` と一致する。もう一度実行すると世代 1 の撤去になる。復元のあとに新しい候補を適用すると世代番号は増え続け（番号を使い回さない）、`previous_generation` は直前に置いてあった世代。復元に使った保存は残る。 |
| AT-0404-07 | 手編集の検出と保護（AT-10-07） | 置いたファイルの変更・追加・削除、リンク・特殊ファイルの追加は `EDITED`。承認がなければ、何も消さず・移さず・書かず、差分（変更の種類・ファイル名・期待と実際のハッシュ。内容は出さない。25 件まで）と退避先の名前を示して止まる（3）。承認は、見えた状態（ハッシュ）に束縛し、承認のあとにさらに編集すれば `binding_changed`（3）。承認があれば、先に退避先（`quarantine/<id>/`）へ写して中身を確かめ、そのあとで撤去・復元する。退避した中身は消えない。写せないもの（リンク・特殊ファイル・200 件超・1 ファイルが上限超）があれば `edit_not_savable`（6）で何も変えない。EDITED のまま更新はできない。 |
| AT-0404-08 | STALE（AT-10-08） | 元の Skill の中身が計画の `source_hash` と違えば、`convert deploy`（適用・更新・プレビュー）は `stale`（6）で止まり、`state: "STALE"`、次の手順（再分析・再承認・再検証）を示し、何も書かず承認を使わない。STALE になる前に取った承認は使えない（`source_changed`）。候補が封印後に変わった・検証した候補と違えば `candidate_changed`（6）。置いてある派生物は消えず、`rollback --preview` に `stale: true` が出て、復元はできる。元が消えて走査に出ないときは `original_not_found`（2）で、何も変えない（制限として報告する）。 |
| AT-0404-09 | 承認の失効 | `rollback` の承認は、skill・元の内容・置いてある世代（計画・候補のハッシュ）・見えた状態・置き先に束縛し、1 回限り・期限つき。元の内容、置いた世代、フォルダの状態、置き先、起源・権利の判断（`policy_changed`）が変われば使えない。`deploy` の承認も、起源・権利の判断が変われば使えない。別の操作・別の skill の承認は使えない。承認の台帳が信頼できなければ何もしない。 |
| AT-0404-10 | 異常終了からの復旧（AT-10-09） | 適用・更新・撤去・復元の各段階（一時フォルダ作成後、保存後、前の中身を退けた後、新しい中身を置いた後、commit 前）で、プロセスが突然終わっても、台帳には `started` だけが残り、置き先は「前の状態」か「新しい状態」のどちらかが完全に残る（半端なフォルダが別名の位置に残らない）。次の適用・更新は `interrupted`（6）で止まる。`rollback` は復旧になり（承認）、置き先を最後の `committed` の状態に戻し、一時フォルダを片づけ、記録を `failed(recovered)` で閉じる。復旧を 2 回実行しても結果は同じ（2 回目は復旧するものがなく、承認を使わない）。置き先が想定外（自分が作ったものと言えない）なら触らず `recovery_unsafe`（6）。 |
| AT-0404-11 | 失敗の注入 | 一時フォルダの作成・書き込み・保存・検証・退避・切り替え・切り替え後の検証・台帳への書き込みの各所で失敗させても、元の状態（置いてある世代の中身）に戻り、自分が作った一時フォルダ・保存・退避のうち確定していないものは残らず、`failed`（理由つき）が台帳に残る。割り込み（`KeyboardInterrupt`）でも同じ。 |
| AT-0404-12 | 二重処理・二重適用なし | 同じ承認で 2 回は進めない。同じ候補の再適用は `already_applied`、撤去済みへの撤去は `nothing_to_roll_back`。2 つの rollback／更新を同時に動かすと、1 つだけが進み、もう 1 つは `busy`（6）か状態の変化で何も変えない。ロックの中で状態を確かめ直し、見えた状態が承認と違えば `state_changed`（6）。終わった記録の一時フォルダだけを掃除し、他のものは消さない。 |
| AT-0404-13 | 元の Skill と書く場所 | 成功・止まり・失敗・突然の終了のどのあとでも、元の Skill のすべてのファイルのハッシュと集合は変わらない。書くのは、置き先のルートの中の別名・自分の一時フォルダ、状態フォルダの台帳・ロック・世代・退避だけ。置き先の他のもの、ホームの `.claude`、プラグイン、同期キャッシュ、設定は変わらない。 |
| AT-0404-14 | CLI | 終了コード: 0 実行した（またはプレビュー）、2 入力不良（置き先・別名・元がない）、3 承認・権限・権利（手編集で承認なしを含む）、5 台帳が書けない、6 状態の不一致・競合・中断・STALE・手編集・ロック、7 書き込み・退避・保存の失敗（何も残さない）、8 実環境のフォルダ。`approve --operation rollback` は端末からだけ。`--format json` は 16 KiB 以内で、絶対パスを出さない。`rollback` は `executed: false`・`host_execution: false`・`original_changed: false`。 |
| AT-0404-15 | 実環境は閉じたまま | `rollback` も `.claude` を含む置き先は 8、他の不正な置き先は 2。何も変えず、承認を使わない。 |
| AT-0404-16 | 安全・純粋性 | `deployment.py`・`deploy_ledger.py` は純粋、`deployer.py`・`deploy_gate.py` は `subprocess`・`os.system`・`eval`・`exec`・ネットワークを使わない（AST）。削除はリンクをたどらず、`rmtree` 相当は自分が作ったフォルダの中だけ。 |
| AT-0404-17 | 実際の候補・回帰 | 実際の csv-sales-summary 候補は `HOLD` のままなので適用・更新されない（`benchmark_hold` 4）。既存のテストは通る（`rollback` を「まだない操作」の例にしていた期待は、`rollback` が実装されたので別の操作に差し替える。期待や閾値は緩めない）。凍結 fixture の 105 件、設計書・計画書のハッシュ、`.claude` なし、コンテナの残りなし。 |

## 5. 範囲に入れないもの（次の STEP 以降）

- 実環境（`.claude`）への適用・復元・Claude Code での実機の呼び出し（STEP 04-05）。
- 派生物の手編集を取り込む（マージ）こと。承認があっても、手編集は退避して捨てるだけ。
- 退避・世代の保存の自動削除（利用者が状態フォルダから消せる。保存は小さい）。
- 元の Skill が消えたときの復元（`original_not_found`。ポリシーの判断に元の記録が要るため）。
- ファイルの実行権限だけの変更の検出（ハッシュは中身だけを見る）。
