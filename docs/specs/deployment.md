# 別名 Skill の適用（`convert deploy`）の仕様

- **版:** STEP 04-03（2026-12-17）。コード: `src/scriptfy/deployment.py`（判定。純粋）、`deploy_ledger.py`（適用の台帳＝ジャーナル）、`deployer.py`（ファイル操作・ロック・原子的な適用）、`deploy_gate.py`（判定に使う事実の収集）、`approve.py` と `cli.py` の `run_convert_deploy`。
- **関連:** 設計書 §6.1・§7.3・§9.1・§11.2・§13・§15・§16、ADR 0006、ADR 0007、`docs/specs/benchmark.md`、受入条件 `docs/evidence/STEP-04-03/acceptance.md`。
- **範囲:** **READY の候補を、別名の新しい Skill として、隔離したテスト用の Skill フォルダに初めて置く**。元の Skill には書かない。実環境の `.claude` のフォルダは閉じている（`real_root_closed`、終了コード 8。実環境への適用は STEP 04-05 で別に承認する）。更新・巻き戻し・中断からの復旧は STEP 04-04。

## 1. コマンド

```
scriptfy convert deploy SKILL_ID --frozen F --cases-root C <roots> --state-dir S --target-root DIR [--preview] [--format json]
scriptfy approve SKILL_ID --operation deploy --plan FILE --candidate-hash H --target-root DIR   # 端末の対話だけ
```

`--preview` は、何をどこへ置くかを表示するだけで、何も書かず、承認も使わない。`--force` のような確認を飛ばす引数はない。

終了コード: 0 適用した（またはプレビュー）、2 入力の誤り（別名・対象フォルダ）、3 承認がない・合わない、4 候補が READY でない・制限を引き継げない、5 台帳（ジャーナル）が書けない、6 変更・競合・中断・ロック、7 書き込みの失敗（何も残さない）、8 実環境のフォルダ。

## 2. 止める順序（`deployment.decide`）

強い理由が弱い理由に隠れないよう、順序は固定。承認は**すべてを通ったあと**に初めて見る。

1. 候補（封印・問題なし）→ `candidate_not_ready`（4）。検証した候補と違う → `candidate_changed`（6）。
2. 台帳（検証・ベンチマーク・適用）が信頼できない → `ledger_untrusted`（6）。
3. この候補の検証の `pass` がない → `not_validated`（4）。
4. 最新のベンチマークが `pass`（READY）でない → `not_benchmarked`／`benchmark_hold`／`performance_unverified`（4）。
5. 元の Skill の制限（§4）→ `restrictions_not_carried`（4）。
6. 別名（§3）→ `alias_invalid`／`alias_not_standard`（2）。
7. 対象フォルダ（§5）→ `real_root_closed`（8）／`root_invalid`（2）。
8. 競合（§6）→ `conflict`／`name_conflict`（6）。
9. 終わっていない適用がある → `interrupted`（6）。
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

## 6. 競合と初回の適用だけ

対象フォルダに別名と（大文字小文字を無視して）同じ名前のもの（フォルダ・ファイル・リンク・壊れたリンク。自分の以前の適用も）があれば `conflict`（6）。走査した別の Skill が同じ name を持てば `name_conflict`（6）。上書き・置換・マージはしない。更新は STEP 04-04。

## 7. 承認

`approve --operation deploy` は端末だけ。プラン・候補ハッシュ・`--target-root` が必須で、**適用できる状態のときだけ**聞く（適用できないものは理由を出して止める）。承認の `ref` に**結びつけのハッシュ**（`binding_hash` = 最新のベンチマーク記録のハッシュ・別名・対象フォルダの id の正規 JSON の sha256）を持つ。別のベンチマーク記録・別名・別のフォルダでは `binding_changed`。承認は適用の直前（すべての判定のあと）に 1 回だけ使い切る。プレビューは使わない。`ref` を持てるのは deploy の承認だけ。

## 8. 原子的な適用（`deployer.apply`）

1. ロック（`deploy.lock`、非ブロッキング、0600）。取れなければ `busy`。
2. ジャーナルに `started` を書く（対象に触れる前）。終わっていない `started` が同じ Skill にあれば `interrupted`。
3. 対象フォルダの中に一時フォルダ `.scriptfy-<token>.tmp`（0700）を作り、封印時にハッシュを確かめたバイト列だけを書く（`O_EXCL|O_NOFOLLOW`）。読み戻して候補ハッシュと一致するか確かめる。
4. 別名を `mkdir`（排他）で確保し、一時フォルダを `rename` で重ねる。置いたあとの内容のハッシュを再び確かめる。
5. ジャーナルに `committed`（`artifact_hash` ＝ 候補ハッシュ）を書く。
6. どこで失敗しても、自分が作ったものだけを片づけ、`failed`（理由つき）を書く。割り込みも同じ。プロセスが突然死ねば `started` だけが残り、次の適用は `interrupted` で止まる（復旧は STEP 04-04）。

ファイルのモードは 0644、フォルダは 0755。元の Skill には書かない。

## 9. 適用台帳（`deployments.json`）

承認・検証の台帳と同じ作り（0600、ハッシュの連鎖、ロック下の原子的な書き換え。信頼できなければ何も使わない）。記録は ID・ハッシュ・コードだけで、パスを持たない。キー: `record_id`、`kind`、`deployment_id`、`journal_state`（`started`／`committed`／`failed`）、`skill_id`、`plan_hash`、`candidate_hash`、`benchmark_record_hash`、`binding_hash`、`approval_id`、`alias`、`target_root_id`、`generation`、`previous_generation`（04-03 では常に `null`）、`artifact_hash`、`reason`、`created_at`、`prev`、`hash`。失敗の理由: `copy_failed`・`verify_failed`・`switch_failed`・`post_verify_failed`・`record_failed`・`aborted`・`conflict_race`。

## 10. 出力

`--format json`: `command:"deploy"`、`mode`、`stopped`、`approval{required,consumed,approval_id}`、`executed:false`、`host_execution:false`、`preview{alias,target,files[]（change:"new"、25 件まで）,files_total,permissions,tests,measurements,restore,candidate_hash,binding_hash}`、適用後は `deployment{deployment_id,generation,target,artifact_hash,journal_state}`、`original_changed:false`、`next_steps[]`。16 KiB 以内。絶対パスを出さない。

## 11. 限界

- 更新・巻き戻し・中断の復旧・削除はない（STEP 04-04）。実環境への適用もない（STEP 04-05）。
- 適用したあとに Claude Code が `python3 scripts/run.py` を実行するのは、コンテナの外の、この計算機の上になる（検証はコンテナの中で行った）。このことをプレビューと承認の画面に出す。
- 承認は端末の入力であって、強い認証ではない（設計 §7.3）。
