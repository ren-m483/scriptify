# 合否台帳（STEP 04-03）

受入表（`docs/acceptance-matrix.md`。変更していない）の AT-10-01〜05 と、この STEP の受入条件（`acceptance.md`。実装の前に書いた）の AT-0403-01〜15 の結果。「実施」は実行して確かめた。AT-10-06〜09 は 04-04、AT-10-10 は 04-05 の範囲。

**先に結論:** 受入条件 15/15 合格。ただし次の 3 点は、できたことと違うので先に書く。
1. **実際の csv-sales-summary 候補は適用されない**（04-02 の実測が `HOLD` のため。受入条件でそう決めた）。適用が成功する経路は、**テスト専用に台帳へ書いた合成の検証・ベンチマーク記録**（一時の HOME・一時の状態フォルダ）で確かめた。これは実測の証拠ではない。
2. **AT-0403-14 は、書いたとおりには再現できなかった。** 04-02 の台帳を新しい一時の配置に写して `convert deploy` に通すと、台帳の記録の skill_id（実行した配置のパスから決まる）が違うので、`benchmark_hold` の前の `not_validated`（4）で止まる。`HOLD` そのものは、台帳の記録が持つ自分の ID で `benchmark_ledger.ready`・`decide` に通して確かめた（`benchmark_hold`、`READY` でない）。どちらの経路でも何も書かれない。
3. **承認の対話は、端末の入力を補助関数（疑似端末）で打って確かめた。** 利用者本人が端末で `approve --operation deploy` を実際に打ったものではない（これまでの STEP と同じ限界）。

## 1. 受入表（AT-10-xx）

| ID | 内容 | 結果 | 根拠 |
|---|---|---|---|
| AT-10-01 | テスト用の Skill ルートに `csv-sales-summary-scriptfy` を、明示的な承認のあとに置く。元は変わらない | **実施・合格（テスト専用の READY 記録で）** | `demo/05-apply-with-approval.txt`（適用 0）、`demo/06-folder-after-apply.txt`（6 ファイル）、元の全ファイルのハッシュが同じ（`demo43.py` の `assert`）。`test_deploy_cli.py`（適用・元の保持） |
| AT-10-02 | 名前 55 文字 → 派生名がちょうど 64 文字で、そのまま使える | **合格（規則として。fixture の名前の長さで）** | `test_deployment.py`（`safe_alias` の長さ 55 の例。fixture `name-length-55-…` と同じ長さ） |
| AT-10-03 | 56 文字 → 65 文字になるので短縮の規則で 64 文字以内 | **合格（規則として）** | 同上（56・64・65 文字の名前。64 字以内・`a-z0-9-`・ハイフンの連続なし・同じ名前なら同じ値・別の名前なら別の値） |
| AT-10-04 | 無関係な同名フォルダがあれば上書きせず止まる（終了コード 6） | **実施・合格** | `demo/07-apply-again-conflict.txt`、`test_deploy_cli.py`（フォルダ・ファイル・リンク・壊れたリンク・大文字小文字違い・走査済みの同名 Skill。何も作らず・消さず・承認も使わない） |
| AT-10-05 | 元の制限・発動条件（`disable-model-invocation`・`allowed-tools` など）を緩めない | **合格（運べないので止める）** | `test_deploy_cli.py`（`allowed-tools`・`disable-model-invocation`・`context` を足した元は `restrictions_not_carried`（4）で止まり、何も書かない）。15 個のキーの一覧は `deployment.RESTRICTION_KEYS` |

## 2. この STEP の受入条件（AT-0403-xx）

| ID | 内容 | 結果 | 主なテスト・根拠 |
|---|---|---|---|
| AT-0403-01 | 別名の規則 | 合格 | `test_deployment.py`（長さ・予約名・元と同じ・形・決定性・一意性・`alias_not_standard`）、`test_deploy_cli.py`（規則と違う別名の計画は直さず止める） |
| AT-0403-02 | 置き先ルートの検査 | 合格 | `test_deployment.py`（`root_problem`）、`test_deploy_cli.py`（`.claude`・`synced`・ホストの `.claude`・走査したフォルダ・無い・ファイル・リンク・グループ／他人が書ける・状態フォルダ）。パスは出さない（`root:<8 桁>` とフォルダ名） |
| AT-0403-03 | 競合 | 合格 | `test_deployment.py`、`test_deploy_cli.py`。`conflict`・`name_conflict` とも 6。fixture に既にある同名の生成例（`csv-sales-summary-scriptfy`）は実際に `name_conflict` で止める |
| AT-0403-04 | 制限をゆるめない | 合格 | 同上（AT-10-05） |
| AT-0403-05 | ゲートと止まり方（順序） | 合格 | `decide` の順序のテスト（候補の失敗が承認の欠落より先、など）と、CLI の止まり方 20 件ほど。止まったときは何も書かず、承認を使わず、元を変えない |
| AT-0403-06 | 承認 | 合格 | `test_deploy_approve_cli.py`（24。端末・答え・結びつけ・READY でないものには聞かない・実環境は 8・答えているあいだに変わったら記録しない）、`test_approvals_store.py`、`test_policy_gate.py`。承認は書き込みの直前に 1 回だけ使い切る（プレビューは使わない）。**疑似端末での入力** |
| AT-0403-07 | 差分プレビュー | 合格 | `test_deploy_cli.py`・`demo/03-preview-ready-candidate.txt`。何も書かず・承認も使わない。ファイルの一覧（すべて新規）、必要な権限（`python3 scripts/run.py` をこの計算機で動かす）、テスト・計測の記録、復元の方法。16 KiB 以内、絶対パスなし |
| AT-0403-08 | 原子的な適用 | 合格 | `test_deployer.py`（35）。一時フォルダは 0700・同じファイルシステム内、書き戻して確認、排他的な `mkdir`＋`rename`、切り替えのあとの再確認、ファイルのモードは 0644／0755、成功後に一時のものは残らない |
| AT-0403-09 | ロック・二重適用 | 合格 | `test_deployer.py`（ロックの取得・解放・0600）、`test_deploy_cli.py`（2 スレッドの競争で 1 回だけ適用、同じ承認は 2 回使えない、2 回目は `conflict`） |
| AT-0403-10 | ジャーナルと失敗時 | 合格 | `test_deploy_ledger.py`（49）、`test_deployer.py`、`test_deploy_cli.py`（書き込みの失敗・切り替えの失敗・読み戻しの不一致・記録の失敗・割り込み。いずれも置き先に何も残らない）。**`os._exit` の突然死**（サブプロセス）では `started` だけが残り、次の適用は `interrupted` |
| AT-0403-11 | 元の Skill の保持 | 合格 | 成功・どの止まり方・失敗の注入のあとでも、元のフォルダの全ファイルのハッシュが同じ（`stage.original_tree()`） |
| AT-0403-12 | CLI | 合格 | 終了コード 0／2／3／4／5／6／7／8 のすべてをテスト。`subprocess` を禁止して実行（モデル・Docker・候補の実行を使わない）。出力は 16 KiB 以内。`--force` のような引数はなく、`--target-root` は必須 |
| AT-0403-13 | 安全 | 合格 | `test_deploy_safety.py`（12。AST）。`deployment.py`・`deploy_ledger.py` は純粋（`test_runner_safety.py` の一覧にも追加）、`deployer.py` は `subprocess`・`eval`・ネットワークなし。承認を使うのは全判定のあと・書き込みの直前（`cli.py` の順序を検査）。ジャーナルは対象に触れる前 |
| AT-0403-14 | 実際の候補の確認 | **合格（ただし上の 2）** | `test_the_real_held_candidate_is_not_applied`（新しい配置では `not_validated`／`benchmark_hold` のどちらかで 4・何も書かない）、`test_the_real_candidate_of_step_04_02_is_held_by_its_own_recorded_ledgers`（04-02 の台帳の ID で `benchmark_hold`） |
| AT-0403-15 | 回帰・衛生 | 合格 | 全テスト（最後に実行）、ruff、fixtures 105 件、設計書・計画書のハッシュ、`.claude` 0 件。既存のテストの期待を変えたのは 7 ファイル（`changes.md`。`deploy` を実装したので、まだない操作に置き換えたもの） |

## 3. 実行していないこと・できなかったこと

- 実環境（`~/.claude/skills`）への適用、Claude Code での実機の呼び出し、撤去・更新・復元は範囲外。
- `READY` の実際の候補がないので、実際の候補の適用は行っていない。
- 適用したスキルの `scripts/run.py` を Claude Code が動かす（コンテナの外）ところは、この STEP では実行していない。
- 利用者本人による端末での承認の実走は未実施（疑似端末の補助）。
