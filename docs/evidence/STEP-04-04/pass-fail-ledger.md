# 合否台帳（STEP 04-04）

受入表（`docs/acceptance-matrix.md`。変更していない）の AT-10-06〜09 と、この STEP の受入条件（`acceptance.md`。実装の前に書いた）の AT-0404-01〜17 の結果。「実施」は実行して確かめた。AT-10-10 は 04-05 の範囲。

**先に結論:** 受入条件 17/17 合格。ただし次の点は、できたことと違うので先に書く。
1. **実際の csv-sales-summary 候補は適用・更新されない**（04-02 の実測が `HOLD`）。成功の経路は、**テスト専用に台帳へ書いた合成の検証・ベンチマーク記録**で確かめた。実測の証拠ではない。
2. **承認の対話は疑似端末で打った入力**で確かめた（本人の端末ではない）。
3. **突然の終了は `os._exit(77)` のサブプロセス**で作った。電源断・OS のクラッシュ・ディスク満杯は試していない。
4. **実環境（`.claude`）には適用も巻き戻しもしていない**（8 で閉じている）。

## 1. 受入表（AT-10-xx）

| ID | 内容 | 結果 | 根拠 |
|---|---|---|---|
| AT-10-06 | 初回の適用の巻き戻しで派生物が消える。更新の巻き戻しで前の検証済みの世代に戻る | **実施・合格（テスト専用の READY 記録で）** | `demo/24-rollback-removes-generation-1.txt`、`demo/11-…with-approval.txt`（世代 2 → 1。ハッシュで確認）、`test_rollback_cli.py`（初回の撤去・更新の復元・二回目の撤去・保存の破損で止まる）、`test_deployer.py`（`replace`）。元の全ファイルのハッシュは同じ |
| AT-10-07 | 手編集された派生物は、差分と退避先を示し、承認なしに消さない | **実施・合格** | `demo/08`・`09`・`10`・`11`・`13-quarantine.txt`、`test_rollback_cli.py`（差分の表示・承認なしは何も変えない・別の編集には使えない・退避できないものは止まる・編集された上への更新は拒否）、`test_deployer.py`（退避の読み戻し・衝突） |
| AT-10-08 | 元が変わったら STALE。再分析・再承認・再検証を求める | **実施・合格** | `demo/14-update-after-the-original-changed.txt`・`15-…stale.txt`（`state: STALE`、6）、`test_rollback_cli.py`（新規・更新・プレビューの STALE。置いた派生物は残り、撤去はできる）、`test_deployment.py`（判定の順序） |
| AT-10-09 | 適用の途中の失敗で、ジャーナルに中断が残り、半端な状態がない | **実施・合格** | `demo/16`〜`23`（巻き戻しの途中で死ぬ → `interrupted` で停止 → 承認つきの復旧 → 前の状態）、`test_rollback_crash_cli.py`（更新・巻き戻し・初回の各段階で `os._exit`）、`test_rollback_cli.py`（失敗の注入。もとの状態に戻り `failed`） |

## 2. この STEP の受入条件（AT-0404-xx）

| ID | 内容 | 結果 | 主なテスト・根拠 |
|---|---|---|---|
| AT-0404-01 | 台帳の拡張 | 合格 | `test_deploy_ledger.py`。`action`・`source_hash`・`work_token`、世代の規則、`live()` の再生、キー・型・状態の規則を 1 つずつ変えた記録（ハッシュの連鎖を直しても信頼しない）、04-03 の形は `invalid`、未完了の開始・巻き戻しが置いてある世代と食い違う場合 |
| AT-0404-02 | 世代の保存 | 合格 | `test_deployer.py`（0700／0600・読み戻し・保存失敗で何も置かない・失敗した適用の保存は残さない・壊れた保存は使わない） |
| AT-0404-03 | 更新 | 合格 | `test_rollback_cli.py`・`test_deployer.py`・`test_deploy_approve_cli.py`（世代 +1、`.old` は commit のあとで消える、同じ候補は `already_applied`、EDITED・MISSING・INTERRUPTED・UNMANAGED では更新しない、新しい承認が要る） |
| AT-0404-04 | 状態の判定 | 合格 | `test_deployment.py`（`classify` の優先順・`stale` の旗）、`demo/02`・`08`・`18` |
| AT-0404-05 | 初回の撤去 | 合格 | `test_rollback_cli.py`（派生物のフォルダだけが消える・台帳に `rollback` の `committed`・二回目は `nothing_to_roll_back`・承認は使い切り） |
| AT-0404-06 | 前の世代への復元 | 合格 | 同上（ハッシュが世代 1 と一致・もう一度で撤去・世代番号は増え続ける・保存は残る） |
| AT-0404-07 | 手編集の検出と保護 | 合格 | 同上と `test_rollback_approve_cli.py`・`test_deployer.py`（変更・追加・削除・リンクは EDITED。承認なしは何も変えず、差分と退避先。承認は状態に束縛。退避してから消す。退避できないものは止まる） |
| AT-0404-08 | STALE | 合格 | `test_rollback_cli.py`・`test_deployment.py`（新規・更新・プレビュー。承認を使わず・何も書かない。取った承認は使えない。元が消えたときは `original_not_found`＝限界） |
| AT-0404-09 | 承認の失効 | 合格 | `test_rollback_cli.py`・`test_policy_gate.py`・`test_approvals_store.py`（世代・状態・置き先・別の操作・別の skill・期限・`policy_changed`・台帳が信頼できないとき）。「権限変更時」は `policy_changed` と解釈（決定 9） |
| AT-0404-10 | 異常終了からの復旧 | 合格 | `test_rollback_crash_cli.py`・`test_deployer.py`（各段階で死ぬ → `started` だけが残り別名の位置は前か後のどちらか完全な状態 → `interrupted` → 承認つきの復旧 → 二回目は復旧するものがない。想定外のフォルダは `recovery_unsafe`） |
| AT-0404-11 | 失敗の注入 | 合格 | `test_deployer.py`・`test_rollback_cli.py`（一時フォルダ・書き込み・保存・検証・退避・切り替え・切り替え後の検証・台帳の書き込み・`KeyboardInterrupt`）。いずれももとの状態に戻り `failed` が残る |
| AT-0404-12 | 二重処理・二重適用なし | 合格 | `test_rollback_cli.py`（承認の二度使いなし・最後の瞬間に使い切られた承認は `approval_used`）、`test_deployer.py`（ロック・`state_changed`・掃除は終わった記録の token だけ）、`test_deploy_ledger.py`（同時の 2 つのうち 1 つ） |
| AT-0404-13 | 元の Skill と書く場所 | 合格 | 成功・停止・失敗・突然死のどのあとでも、元のハッシュと集合は同じ（`stage.original_tree()`。`demo/run_demo.py` も） |
| AT-0404-14 | CLI | 合格 | 終了コード 0／2／3／5／6／7／8 のテスト。`--format json` は 16 KiB 以内・絶対パスなし。`executed`・`host_execution`・`original_changed` は `false`。`approve --operation rollback` は端末だけ（`test_rollback_approve_cli.py` 18） |
| AT-0404-15 | 実環境は閉じたまま | 合格 | `.claude` を含む置き先は 8、他の不正な置き先は 2。何も変えず承認を使わない（`demo/27`） |
| AT-0404-16 | 安全・純粋性 | 合格 | `test_rollback_safety.py`（12。AST・ソースの順序）。`deployment.py`・`deploy_ledger.py` は純粋、`deployer.py`・`deploy_gate.py` は `subprocess`・`eval`・ネットワークなし。承認はロックの中・状態の見直しのあと。削除はリンクをたどらず、`rmtree` 相当は自分が作ったものだけ。同名の最上位関数がない |
| AT-0404-17 | 実際の候補・回帰 | 合格 | 実際の候補は `HOLD` のまま（`benchmark_hold`、4。04-03 のテストが通る）。既存のテストは全部通る（変えたものは `changes.md`）。fixtures 105 件・ハッシュ・`.claude` 0・コンテナ 0 |

## 3. 実行していないこと・できなかったこと

- 実環境（`.claude`）での適用・巻き戻し・復旧（04-05）。
- 利用者本人による端末での承認の入力。
- 電源断・OS のクラッシュ・ディスク満杯・ファイルシステムが違う場合（別のボリューム）の試験。
- 実際の候補の適用（READY でない）。
- Linux・arm64。
- 復旧が途中で 2 回止まる場合の組み合わせ全部（段階ごとの試験と、手順の表の網羅は行った）。
