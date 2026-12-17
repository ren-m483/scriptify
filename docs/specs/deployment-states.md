# 別名 Skill の状態と遷移（`convert deploy`・`rollback`）

- **版:** STEP 04-04（2026-12-17）。コード: `src/scriptfy/deployment.py`（`classify`・`decide`・`decide_rollback`・`plan_recovery`。純粋）、`deploy_gate.py`（事実の収集）、`deployer.py`（ファイル操作）、`deploy_ledger.py`（ジャーナル）。
- **関連:** 設計書 §6.1・§9.1・§11.2・§13、ADR 0007、ADR 0008、`docs/specs/deployment.md`、受入条件 `docs/evidence/STEP-04-04/acceptance.md`。
- **範囲:** 対象フォルダ（`--target-root`）の中の、ある Skill の、ある別名の **状態**。実環境の `.claude` のフォルダは閉じている（8）。

## 1. 状態の決め方（`classify`）

台帳（`deployments.json`）と、対象フォルダの**いまの中身**から決める。強い状態が弱い状態を隠す。上から順に。

| 順 | 状態 | 条件 |
|---|---|---|
| 1 | `UNTRUSTED` | 適用の台帳が信頼できない（改変・ハッシュの連鎖の断絶・過去の履歴と矛盾・権限の緩み） |
| 2 | `INTERRUPTED` | この Skill に、終わり（`committed`／`failed`）のない `started` がある |
| 3 | `UNMANAGED` | 台帳に世代がなく、別名と同じ名前（大文字小文字を無視）のものが対象にある（Scriptfy が置いたものではない） |
| 3 | `NOT_APPLIED` | 台帳に世代がなく、別名のものもない |
| 4 | `MISSING` | 台帳に世代があり、別名のフォルダがない |
| 5 | `DEPLOYED` | 台帳に世代があり、別名のフォルダの内容が、その世代の候補ハッシュと**完全に一致**する |
| 6 | `EDITED` | 台帳に世代があり、別名のところに何かあるが、一致しない（ファイルの変更・追加・削除、リンク、フォルダでないもの） |

**STALE（旗）:** 世代があるとき、元の Skill の内容ハッシュが、その世代を作ったときの値と違えば `stale = true`（元が見つからないときも）。状態の代わりではなく、`DEPLOYED`・`EDITED`・`MISSING` の**横に**言う。手編集は、元が変わっても消えないから。

## 2. 操作ごとの遷移

| 状態 | `convert deploy`（適用・更新） | `rollback`（承認が要る） |
|---|---|---|
| `NOT_APPLIED` | 適用 → `DEPLOYED`（世代 1） | 止める `nothing_to_roll_back`（6） |
| `UNMANAGED` | 止める `conflict`（6）。何も触らない | 止める `not_managed`（6）。何も触らない |
| `DEPLOYED` | 同じ候補 → 止める `already_applied`（6）。別の READY の候補 → **更新** → `DEPLOYED`（世代 +1、`previous_generation` に前の世代） | 世代 1 → **撤去** → `NOT_APPLIED`。世代 2 以降 → **前の検証済みの世代に戻す** → `DEPLOYED`（前の世代） |
| `EDITED` | 止める `edited`（6）。手編集の上には書かない | 差分と退避先を示し、承認（その状態にだけ有効）のあと、編集を退避（`quarantine`）してから、撤去または前の世代に戻す。退避できない編集（リンク・特殊ファイル・200 超・1 MiB 超）は `edit_not_savable`（6）で何も消さない |
| `MISSING` | 止める `missing`（6） | 世代 1 → 台帳を閉じる（`close`。何も消すものはない）。世代 2 以降 → 前の世代を置く |
| `INTERRUPTED` | 止める `interrupted`（6）。`scriptfy rollback` を案内 | **復旧**（§4）。承認は復旧用（`recover`）で、起きた状態にだけ有効 |
| `UNTRUSTED` | 止める `ledger_untrusted`（6） | 止める `ledger_untrusted`（6） |
| どれでも、`stale` | `stale`（6）。再分析・再承認・再検証を案内。適用も更新もしない | 止めない。古い世代でも撤去・復元はできる（STALE を示す） |

`convert deploy` の止める順序の中での位置は `docs/specs/deployment.md` §2。`rollback` の止める順序（`decide_rollback`）: 台帳 → 元が見つからない（`original_not_found`、2）→ 対象フォルダ（8／2）→ 別名があいまい（`ambiguous_alias`、2）→ 状態（上の表）→ 保存した世代が読めない・ハッシュが合わない（`archive_missing`、6）→ 退避できない編集 → 承認。

## 3. 世代・保存・退避

- 適用・更新のたびに、置いた世代の全ファイルを `state_dir/generations/<deployment_id>/`（0700／0600）に保存し、読み戻してハッシュを確かめる。保存に失敗すれば適用しない（`archive_failed`、7）。これが「前の検証済みの世代」で、差分の基準でもある。
- 手編集は、退避先 `state_dir/quarantine/edited-<状態ハッシュ16桁>/`（0700／0600）に、通常のファイルだけをコピー・読み戻して確かめてから、はじめて消す。Scriptfy は退避も保存した世代も自動では消さない。
- 世代の保存と退避は状態フォルダの中。元の Skill と対象フォルダには、別名のフォルダと、`.scriptfy-<token>.tmp`／`.old` の作業フォルダしか書かない。

## 4. 異常終了からの復旧（`plan_recovery`）

適用・更新・巻き戻しは、ジャーナルに `started` を書いてから対象に触れる。途中で死ぬと `started` だけが残る。`rollback`（`INTERRUPTED` の状態）は、ディスクにあるものから、**前に戻す**:

| ディスクの様子 | する手順 |
|---|---|
| 作業フォルダ `.tmp` がある | 消す（`remove_tmp`） |
| `.old`（退けた前の版）があり、別名がない | `.old` を戻す（`restore_old`） |
| `.old` があり、別名が「置こうとしていた新しい版」そのもの | 別名を消し、`.old` を戻す（`remove_target`、`restore_old`） |
| `.old` はなく、別名がまだ前のまま | 何もしない |
| `.old` はなく、別名が新しい版（前の版は保存した世代にある） | 別名を消し、保存した世代から前の版を置く（`remove_target`、`restore_archive`） |
| 初回の適用が確保した空の別名フォルダ | `rmdir`（`rmdir_target`） |
| 前の版があるのに別名がない（`.old` もない） | 保存した世代から置く（`restore_archive`） |
| **上のどれでもない別名（想定外）** | **何もしない**（`recovery_unsafe`、6）。利用者のものかもしれない |

終わりに、未完了の記録を `failed`（`recovered`）で閉じ、未完了の適用が作った保存世代だけを捨てる。手順はどこで止まっても、もう一度実行すれば続きから終わる（冪等）。承認は、復旧を始める状態（別名の中身のハッシュ）に結びつく。

## 5. 二重処理の防止

- ロック（`deploy.lock`）の下で、状態をもう一度見て、承認を使い、ジャーナルを書く。見た状態が承認のときと違えば `state_changed`（6）か `binding_changed`（3）で、何も変えない。
- 台帳は、記録の連なりを最初から再生して検証する。同じ世代の二重の確定、世代の飛び、終わりのない記録の重なり、巻き戻しの二重の確定は、ハッシュの連鎖を直しても台帳が信頼できなくなる。
- 承認は 1 回で使い切る。巻き戻しを終えたあとの同じコマンドは `nothing_to_roll_back`（6）で、承認も使わず、ジャーナルも増えない。
