# STEP 04-04 の変更ファイル

コミットはしていない（承認待ち）。

## 追加（ソース・文書）
- `docs/specs/deployment-states.md` — 状態遷移表（状態の判定、`convert deploy`／`rollback` の遷移、世代と退避、復旧の手順表、二重処理を防ぐもの）。
- `docs/decisions/0008-rollback-and-recovery.md` — ADR 0008（状態: 提案）。

## 変更（ソース）
- `src/scriptfy/deploy_ledger.py` — 台帳 v2。記録に `action`（`apply`／`rollback`）・`source_hash`・`work_token`。`live()`・`generation_record()`・`start_rollback()`・`work_tokens()`。世代は確定した apply の最大 + 1。読むとき記録の連なり全体を再生して検証する。失敗の理由に `archive_failed`・`quarantine_failed`・`state_changed`・`recovered`。04-03 の形は `invalid`。
- `src/scriptfy/deployment.py`（純粋）— `classify`（7 状態 + `stale`）、`decide`（`stale`・`edited`・`missing`・`already_applied`・`archive_missing` などの停止）、`decide_rollback`、`plan_recovery`、`listing_diff`・`state_hash`・`quarantine_name`・`rollback_binding`、`preview_body` の更新対応（`change`・`replaces_generation`）。
- `src/scriptfy/deployer.py` — `observe`、世代の保存と読み出し（`store_generation`・`read_generation`・`drop_generation`）、`quarantine_copy`、`savable`、`sweep`、`replace`（更新・復元・撤去を、ロック → 状態の見直し → 承認の使用 → ジャーナル → 退避 → 一時フォルダに書いて検証 → `.old` に退ける → 置く → 検証 → `committed` → `.old` を消す、の順に）、`recover`、`recovery_facts`、`_put_back`。
- `src/scriptfy/deploy_gate.py` — `gather` に状態・stale・置いてある世代の事実を足し、`gather_rollback`・`_recovery`・`_stored` を追加。
- `src/scriptfy/approvals.py` — 操作 `rollback`（`BINDING_OPERATIONS` に追加）。
- `src/scriptfy/policy.py` — `REQUIRED_RIGHTS["rollback"] = ()`、常に承認が要る、変換ではない、`PRODUCT`・`DATA_HANDLING` の文。
- `src/scriptfy/approve.py` — `--operation rollback`（`--alias`）、巻き戻し・復旧の対話、更新に対応した deploy の対話。
- `src/scriptfy/cli.py` — `rollback` コマンド（`run_rollback`・表と JSON・`_gate_approval`・`_sweeper`・`_finish`）、`convert deploy` の更新・`stale` の停止。
- `src/scriptfy/reporting.py` — `rollback_table`、更新に対応した `convert_deploy_table`。

## 追加（テスト）
- `tests/integration/test_rollback_cli.py`（40）、`test_rollback_approve_cli.py`（18。疑似端末の対話）、`test_rollback_crash_cli.py`（8。子プロセスの突然死）、`tests/security/test_rollback_safety.py`（12。AST・ソースの順序・同名の最上位関数がないこと）。
- 既存のファイルへの追加: `tests/unit/test_deployer.py`（全 100 件）、`test_deployment.py`（全 214 件）、`test_deploy_ledger.py`（全 103 件）、`test_deploy_gate.py`（31）、`test_approvals_store.py`、`test_policy_gate.py`、`tests/integration/test_deploy_approve_cli.py`（+2）。

## 変更（既存のテスト。期待や閾値を緩めたものはない）
- `tests/unit/test_approvals_store.py` — 未知の操作のパラメータを `rollback` から `schedule` に（`rollback` が実装されたため。`benchmark`・`all`・空は残る）。
- `tests/unit/test_policy_gate.py` — 未知の操作の例を `rollback` から `schedule` に。
- `tests/integration/test_approve_cli.py` — 不正な操作の例を `rollback` から `schedule` に。
- `tests/security/test_security_module_safety.py` — `GRANTABLE` の期待に `rollback` を加えた（`benchmark`・`all`・`run` は閉じたまま）。
- `tests/security/test_policy_safety.py` — `approve` のオプションの一覧に `--alias` を加えた。
- `tests/security/test_deploy_safety.py` — `deployer.py` の import の許可に `hashlib`・`re` を加えた（世代と退避のハッシュ・名前の検査のため）。
- `tests/integration/test_deploy_cli.py` — ①「手で消したあとの承認」: 04-03 は承認が使われて `approval_used`（3）で止まったが、いまは `missing`（6）で止まり承認は使われない（承認の使用数 1・台帳の記録数 2 を確かめる）。②「2 回目の適用は競合で止まる」: 同じ候補なので `already_applied`（6）に。③「元が変わった」: `stale`（6）、`state == "STALE"` に。④ `deploy_ledger.start` の呼び出しに `source_hash` を、事実の辞書に `stale`・`state`・`candidate_hash`・`live_candidate` を足した。
- `tests/unit/test_deploy_ledger.py` — 「手で消したあとに同じ別名を適用すると次の世代」のテストを、新しい世代の規則（世代は確定した apply の最大 + 1、`previous_generation` は置いてあった世代）の試験に置き換えた。04-03 の形の台帳の試験は、新しい形に合わせた。
- `tests/unit/test_deployer.py`・`test_deployment.py`・`test_deploy_gate.py` — `start` の呼び出しに `source_hash` を足すなど、新しい引数に合わせた。

## 追加（文書・証拠）
- `docs/evidence/STEP-04-04/`: acceptance.md（実装の前に書いた）、report.md、test-results.txt、environment.json、changes.md、pass-fail-ledger.md、demo/（27 回の実行の記録、適用後・復旧後のフォルダ、退避の一覧、台帳の写し、`run_demo.py`）。

## 変更（文書）
- `docs/specs/deployment.md`（04-04 版: 更新・巻き戻し・復旧・台帳 v2・停止の追加・JSON のキー・限界）、`docs/development.md`（`convert deploy` の更新と `rollback` の 1 文）、`docs/development-status.md`（04-04 を PASS_PENDING_APPROVAL、決定ログ、合計）。

## 変更していないもの
- `tests/fixtures/`（105 件。`shasum -c` で確認）、設計書・実装計画書（ハッシュ確認）、`docs/acceptance-matrix.md`、`~/.claude/**`、元の Skill、同期キャッシュ、プラグイン、Claude の設定、認証情報、`.claude` という名前のディレクトリ（リポジトリに 0 件）。
