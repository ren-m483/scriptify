# 別名 Skill の適用（`convert deploy`）の仕様

- **版:** STEP 04-04（2026-12-17。04-03 の初回の適用に、更新・巻き戻し・手編集の保護・STALE・異常終了からの復旧を足した）。状態と遷移の表は `docs/specs/deployment-states.md`。コード: `src/scriptfy/deployment.py`（判定。純粋）、`deploy_ledger.py`（適用の台帳＝ジャーナル）、`deployer.py`（ファイル操作・ロック・原子的な適用）、`deploy_gate.py`（判定に使う事実の収集）、`approve.py` と `cli.py` の `run_convert_deploy`。
- **関連:** 設計書 §6.1・§7.3・§9.1・§11.2・§13・§15・§16、ADR 0006、ADR 0007、ADR 0008、`docs/specs/benchmark.md`、`docs/specs/deployment-states.md`、受入条件 `docs/evidence/STEP-04-03/acceptance.md`・`docs/evidence/STEP-04-04/acceptance.md`。
- **範囲:** **READY の候補を、別名の新しい Skill として、隔離したテスト用の Skill フォルダに置く（初回）・置き換える（更新）・戻す／撤去する（巻き戻し）・途中で死んだ作業を元に戻す（復旧）**。元の Skill には書かない。実環境の `.claude` のフォルダは閉じている（`real_root_closed`、終了コード 8。実環境への適用は STEP 04-05 で別に承認する）。

## 1. コマンド

```
scriptfy convert deploy SKILL_ID --frozen F --cases-root C <roots> --state-dir S --target-root DIR [--preview] [--format json]
scriptfy approve SKILL_ID --operation deploy --plan FILE --candidate-hash H --target-root DIR   # 端末の対話だけ
scriptfy rollback SKILL_ID --target-root DIR [--alias A] [--preview] <roots> --state-dir S [--format json]
scriptfy approve SKILL_ID --operation rollback --target-root DIR [--alias A]   # 端末の対話だけ。--plan・--candidate-hash は取らない
```

`--preview` は、何をどこへ置くか（`rollback` では、いまの状態・差分・何をするか）を表示するだけで、何も書かず、承認も使わない。`--force` のような確認を飛ばす引数はない。`convert deploy` は、対象の別名が `DEPLOYED`（Scriptfy が置いた世代が、そのままある）なら**更新**になる。

終了コード: 0 適用・巻き戻しをした（またはプレビュー）、2 入力の誤り（別名・対象フォルダ・元の Skill がない）、3 承認がない・合わない、4 候補が READY でない・制限を引き継げない、5 台帳（ジャーナル）が書けない、6 変更・競合・中断・STALE・手編集・ロック、7 書き込みの失敗（もとの状態に戻す）、8 実環境のフォルダ。

## 2. 止める順序（`deployment.decide`）

強い理由が弱い理由に隠れないよう、順序は固定。承認は**すべてを通ったあと**に初めて見る。

1. 候補（封印・問題なし）→ `candidate_not_ready`（4）。検証した候補と違う → `candidate_changed`（6）。
2. 台帳（検証・ベンチマーク・適用）が信頼できない → `ledger_untrusted`（6）。
3. この候補の検証の `pass` がない → `not_validated`（4）。
4. 最新のベンチマークが `pass`（READY）でない → `not_benchmarked`／`benchmark_hold`／`performance_unverified`（4）。
4a. **元の Skill が、計画を作ったときと違う → `stale`（6）**。更新も新規も止め、再分析・計画のやり直し・再承認・再検証・再ベンチマークを案内する（JSON の `state: "STALE"`）。
5. 元の Skill の制限（§4）→ `restrictions_not_carried`（4）。
6. 別名（§3）→ `alias_invalid`／`alias_not_standard`（2）。
7. 対象フォルダ（§5）→ `real_root_closed`（8）／`root_invalid`（2）。
8. 競合（§6）→ `conflict`／`name_conflict`（6）。
8a. 置いてある世代の状態（`docs/specs/deployment-states.md`）: 手編集されている → `edited`、フォルダが消えている → `missing`、同じ候補がすでにある → `already_applied`（いずれも 6）。
9. 終わっていない適用がある → `interrupted`（6。`scriptfy rollback` で復旧する）。
10. 承認（`no_approval`・`approval_for_other_operation`・`approval_expired`・`approval_used`・`candidate_changed`・`plan_changed`・`source_changed`・`binding_changed` など。3）。
11. ロック（`busy`、6）→ 書き込み。

## 3. 別名

- 規則: `<元の name>-scriptfy`。64 字を超えるときは、`<name の先頭 46 字（末尾のハイフンは除く）>-<name の sha256 の先頭 8 桁>-scriptfy`。結果は常に 64 字以内で、`a-z0-9-`、ハイフンの連続・両端なし。同じ name からは常に同じ別名。
- 元の name が 55 字までなら別名は 64 字以内でそのまま使える（AT-10-02）。56 字（別名 65 字）は短縮の規則で 64 字以内にする（AT-10-03）。
- 計画の `deploy.alias` は規則の値と**一致していなければならない**。違えば `alias_not_standard`（規則の値を示す。自動では直さない）。予約語（`synced`・`anthropic-skills`・`scriptfy`）、元と同じ名前、`-scriptfy` で終わらない、形が不正なものは `alias_invalid`。

## 4. 制限を緩めない（AT-10-05）

元の SKILL.md のフロントマターに、`allowed-tools`・`disallowed-tools`・`disable-model-invocation`・`user-invocable`・`hooks`・`paths`・`context`・`agent`・`model`・`effort`・`shell`・`when_to_use`・`argument-hint`・`arguments`・`background` のいずれかがあれば、適用しない（`restrictions_not_carried`）。候補は `name` と `description` しか持てないので、適用すると制限が外れるため。読めない・解析できない元も止める。

## 5. 対象フォルダ

- `.claude` という名前の部分を（大文字小文字を問わず）含むパス、`synced` を含むパス、利用者のホームの `.claude` の下は、実環境として**閉じている**（`real_root_closed`、8）。
- 次は `root_invalid`（2）: 存在しない・フォルダでない・シンボリックリンク・自分のものでない・グループや他人が書ける（`mode & 0o022`）・元の Skill のフォルダ／走査したフォルダ／状態フォルダと重なる。
- 表示にはパスを出さない。`root:<パスの sha256 先頭 8 桁>` とフォルダ名だけ。

## 6. 競合と更新

対象フォルダに別名と（大文字小文字を無視して）同じ名前のもの（フォルダ・ファイル・リンク・壊れたリンク）があり、それが Scriptfy の台帳にある世代でなければ `conflict`（6）。走査した別の Skill が同じ name を持てば `name_conflict`（6）。上書き・置換・マージはしない。

**更新（STEP 04-04）:** 台帳にある世代がそのまま（`DEPLOYED`）で、別の READY の候補があるときだけ、その世代を置き換える。手編集がある（`EDITED`）・フォルダがない（`MISSING`）・終わっていない作業がある（`INTERRUPTED`）・元が変わった（STALE）ときは止める。置き換える世代の保存した複製が読めないとき（あとで戻せない）も止める（`archive_missing`）。承認は新しい候補・新しいベンチマーク記録に対するものが要る（前のものは使えない）。

## 7. 承認

**巻き戻しの承認（`approve --operation rollback`）** は、`--target-root`（と必要なら `--alias`）だけを取る。計画と候補は台帳から決まる。承認画面には、置いてある世代・状態（STALE か）・何を消す／戻すか・手編集の差分（名前とハッシュだけ。中身は出さない）・退避先の名前を出す。承認の `ref`（結びつけ）は、**いまの世代の deployment_id・フォルダの状態ハッシュ（中身全体）・対象フォルダの id・種類（`rollback` か `recover`）** の正規 JSON の sha256。状態が少しでも変われば `binding_changed`（3）で、そのまま使えない。権限・出所の判断（`basis_hash`）が変わったときは `policy_changed`（3）。承認は、ロックの下で状態をもう一度見たあと（`state_changed` でなければ）に 1 回だけ使い切る。

`approve --operation deploy` は端末だけ。プラン・候補ハッシュ・`--target-root` が必須で、**適用できる状態のときだけ**聞く（適用できないものは理由を出して止める）。承認の `ref` に**結びつけのハッシュ**（`binding_hash` = 最新のベンチマーク記録のハッシュ・別名・対象フォルダの id の正規 JSON の sha256）を持つ。別のベンチマーク記録・別名・別のフォルダでは `binding_changed`。承認は適用の直前（すべての判定のあと）に 1 回だけ使い切る。プレビューは使わない。`ref` を持てるのは deploy の承認だけ。

## 8. 原子的な適用（`deployer.apply`）

1. ロック（`deploy.lock`、非ブロッキング、0600）。取れなければ `busy`。
2. ジャーナルに `started` を書く（対象に触れる前）。終わっていない `started` が同じ Skill にあれば `interrupted`。
3. 対象フォルダの中に一時フォルダ `.scriptfy-<token>.tmp`（0700）を作り、封印時にハッシュを確かめたバイト列だけを書く（`O_EXCL|O_NOFOLLOW`）。読み戻して候補ハッシュと一致するか確かめる。
4. 別名を `mkdir`（排他）で確保し、一時フォルダを `rename` で重ねる。置いたあとの内容のハッシュを再び確かめる。
5. ジャーナルに `committed`（`artifact_hash` ＝ 候補ハッシュ）を書く。
6. どこで失敗しても、自分が作ったものだけを片づけ、`failed`（理由つき）を書く。割り込みも同じ。プロセスが突然死ねば `started` だけが残り、次の適用は `interrupted` で止まる（復旧は STEP 04-04）。

ファイルのモードは 0644、フォルダは 0755。元の Skill には書かない。

**更新・巻き戻し（`deployer.replace`）** は、ロックの下で、(1) 作業フォルダの掃除（終わった作業のものだけ）、(2) 対象の状態を見て、承認のときの状態と違えば `state_changed`、(3) 承認を使い、(4) ジャーナルに `started`、(5) 手編集があれば退避（保存して読み戻す）、(6) 新しい版を `.scriptfy-<token>.tmp` に書いて読み戻す、(7) 世代を保存、(8) 古い版を `.scriptfy-<token>.old` に**退け**（消さない）、(9) 新しい版を置き、読み戻す、(10) `committed` を書く、(11) そのあとで初めて `.old` を消す。(8)〜(10) のどこで失敗しても、`.old` を戻し、作ったものを消し、`failed` を書く。どこかで死ねば `started`・`.tmp`・`.old` が残り、`rollback` が戻す（§12）。更新は 2 回の `rename` で、1 回の原子的な入れ替えではない。その間の死は復旧が覆う。

## 9. 適用台帳（`deployments.json`）

承認・検証の台帳と同じ作り（0600、ハッシュの連鎖、ロック下の原子的な書き換え。信頼できなければ何も使わない）。記録は ID・ハッシュ・コードだけで、パスを持たない。キー: `record_id`、`kind`、`deployment_id`、`journal_state`（`started`／`committed`／`failed`）、`skill_id`、`plan_hash`、`candidate_hash`、`benchmark_record_hash`、`binding_hash`、`approval_id`、`alias`、`target_root_id`、`generation`、`previous_generation`、`artifact_hash`、`reason`、`created_at`、`prev`、`hash`。**STEP 04-04 で足したキー:** `action`（`apply`／`rollback`）、`source_hash`（その世代を作ったときの元の内容ハッシュ。STALE の判定）、`work_token`（16 桁の 16 進。`.tmp`／`.old` の名前に使う。パスではない）。世代 `generation` は、確定した `apply` の最大 + 1。`apply` の `previous_generation` は、始めたときに置いてあった世代。巻き戻しの記録は、置いてある世代の計画・候補・ベンチマーク・元のハッシュを写し、`generation` はなくなる世代、`previous_generation` は戻す先を持つ。巻き戻しの確定の `artifact_hash` は戻した世代の候補ハッシュ（全部撤去したときは `null`）。台帳を読むとき、**記録の連なりを最初から再生して検証する**（世代の飛び・二重の確定・終わりのない記録の重なりなどは、ハッシュの連鎖を直しても信頼できなくなる）。1 つの Skill に未完了の記録は 1 つだけ。失敗の理由: `copy_failed`・`verify_failed`・`switch_failed`・`post_verify_failed`・`record_failed`・`aborted`・`conflict_race`・`archive_failed`・`quarantine_failed`・`state_changed`・`recovered`。04-03 の形の台帳は読めない（`invalid`。04-03 は公開されていない）。

## 10. 出力

`rollback` の `--format json`: `command:"rollback"`、`mode`、`skill_id`、`alias`、`state{state,stale}`、`action`（`remove`／`restore`／`close`／`recover`）、`generation`、`previous_generation`、`target{root_id,folder}`、`diff{entries[{path,change,…}],total,shown}`（`change` は `modified`／`added`／`removed`／`unsupported`。名前とハッシュだけで中身はない）、`quarantine`（退避先の名前）、`binding_hash`、`approval`、`executed:false`、`host_execution:false`、`original_changed:false`、`stopped`、実行後は `rollback{deployment_id,journal_state,generation,reason,artifact_hash}` と `steps`、`next_steps[]`。16 KiB 以内。絶対パスを出さない。

`--format json`: `command:"deploy"`、`mode`、`change`（`new`／`update`）、`replaces_generation`、`stopped`、`approval{required,consumed,approval_id}`、`executed:false`、`host_execution:false`、`preview{alias,target,files[]（change: 初回は `new`、更新は `new`／`modified`／`unchanged`／`removed`。25 件まで）,files_total,permissions,tests,measurements,restore,candidate_hash,binding_hash}`、適用後は `deployment{deployment_id,generation,target,artifact_hash,journal_state}`、`original_changed:false`、`next_steps[]`。16 KiB 以内。絶対パスを出さない。

## 11. 巻き戻し（`scriptfy rollback`）

1. 元の Skill を走査して確かめる（見つからなければ `original_not_found`、2。元を消した場合は、ポリシーのゲートが使えないので手で戻す）。台帳を読み、世代・フォルダの状態（`docs/specs/deployment-states.md`）・差分・退避先を集める（書かない）。
2. 止める順序（`decide_rollback`）で止まらなければ、承認を見る（`policy.authorize`。`rollback` は常に承認が要る。権限・出所の判断が変わっていれば `policy_changed`）。`--preview` はここまで。
3. 承認を使う（ロックの下、状態を見直したあと）。ジャーナルに `rollback` の `started`。手編集があれば `quarantine/edited-<ハッシュ16桁>/` に退避。前の世代があれば、保存した複製（ハッシュで確かめる）から `.tmp` に書いて読み戻す。いまの別名を `.old` に退け、前の世代を置き、読み戻し、`committed`。`.old` を消す。世代 1 だけなら、置き換えるものがなく、退けて消すだけ。
4. 失敗・割り込みは、`.old` を戻して `failed`。退避は残す（消さない）。

巻き戻しは、元の Skill・対象フォルダのほかの名前・状態フォルダの他の世代や退避には触れない。承認の使い回し・二重の実行はない（`nothing_to_roll_back`）。

## 12. 異常終了からの復旧

`INTERRUPTED`（終わりのない `started` がある）のとき、`scriptfy rollback` は復旧になる。承認の `ref` は種類 `recover`。ディスクの様子から決まる手順（`deployment.plan_recovery`、表は `docs/specs/deployment-states.md` §4）で前の状態に戻し、記録を `failed`（`recovered`）で閉じる。想定外の別名のフォルダは触らない（`recovery_unsafe`、6）。保存した複製が必要で読めなければ `archive_missing`（6）。復旧は途中で止まっても、もう一度実行すれば続きから終わる。復旧のあと、止めていた更新や巻き戻しを、新しい承認でやり直せる。

## 13. 限界

- **実環境への適用は STEP 04-05**。実際の候補（csv-sales-summary）は 04-02 のベンチマークが HOLD で、READY でないため、実機の候補での成功の経路は示せない（READY はテスト専用の台帳記録で確かめた）。
- 更新は 2 回の `rename` で、1 回の原子的な入れ替えではない（その間の死は復旧が覆う）。
- ファイルの権限（モード）だけの変更、空のフォルダを足しただけの変更は、手編集として検知しない（ファイルの名前と内容のハッシュで見る）。
- 保存した世代と退避は、自動では消さない（容量は利用者が見る）。差分は名前とハッシュだけで、内容は出さない。
- 退避できない編集（リンク・特殊ファイル・200 ファイル超・1 ファイル 1 MiB 超）があるときは、何も消さずに止める。手で整理してもらう。
- 元の Skill を削除すると、そのポリシーを見られないので、巻き戻しは止まる（`original_not_found`）。
- 適用したあとに Claude Code が `python3 scripts/run.py` を実行するのは、コンテナの外の、この計算機の上になる（検証はコンテナの中で行った）。このことをプレビューと承認の画面に出す。
- 承認は端末の入力であって、強い認証ではない（設計 §7.3）。
