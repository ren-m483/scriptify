# STEP 04-03 の変更ファイル

コミットはしていない（承認待ち）。

## 追加（ソース）
- `src/scriptfy/deployment.py`（387 行）— 適用の判定（純粋。ファイルを読まず、何も起動しない）。別名の規則（`safe_alias`、`alias_problems`、`standard_alias_problem`）、元の制限のキー（`restriction_keys`）、置き先の検査（`root_problem`、`root_id`）、競合（`conflict_problem`）、候補の状態（`candidate_state`）、止める順序（`decide`）と停止の表（`STOPS`）、結びつけのハッシュ（`binding_hash`）、差分プレビュー（`preview_body`）。
- `src/scriptfy/deploy_ledger.py`（248 行）— 適用台帳 `deployments.json`（ジャーナル。`started`／`committed`／`failed`、世代、ハッシュの連鎖・0600・ロック）。終わっていない `started` があれば次の `start` を拒否（`interrupted`）。
- `src/scriptfy/deployer.py`（262 行）— ファイル操作。ロック（`flock`）、一時フォルダ（0700）、書き戻して確認、排他的な `mkdir` で名前を確保して `rename`、切り替えのあとの再確認、失敗・割り込み時は自分が作ったものだけを片づける。`subprocess`・`eval`・ネットワークを使わない。
- `src/scriptfy/deploy_gate.py`（183 行）— 判定に使う事実の集め方（台帳・元の SKILL.md の制限のキー・置き先・競合）と、書き込んだ（置いた）フォルダの候補ハッシュの読み戻し（`tree_hash`）。`convert deploy` と `approve --operation deploy` が同じものを使う。

## 変更（ソース）
- `src/scriptfy/approvals.py` — 操作 `deploy` を追加（`OPERATIONS`・`GRANTABLE`）。deploy の承認だけが `ref` に結びつけのハッシュを持つ（`grant(..., binding_hash=)`。それ以外の操作に渡すと `ValueError`）。台帳の検査（`_record_ok`）も、deploy は計画・候補・結びつけが要り、他の操作は `ref` なし、とする。
- `src/scriptfy/policy.py` — `REQUIRED_RIGHTS["deploy"] = ("local_modify",)`、`CONVERSION_OPERATIONS`・`ALWAYS_APPROVED` に `deploy`、`binding_hash` の引数（`find_approval`・`authorize`・`consume`）、理由 `binding_changed`、`PRODUCT`・`DATA_HANDLING` の文。
- `src/scriptfy/approve.py` — `--operation deploy`（`--plan`・`--candidate-hash`・`--target-root` が必須。適用できる状態のときだけ聞く。答えのあとにもう一度調べ、変わっていれば記録しない）。
- `src/scriptfy/cli.py` — `convert deploy SKILL_ID … --target-root DIR [--preview]`（`run_convert_deploy`、`_deploy_steps`、`_deploy_stop`）、`approve --target-root`、`_stop` の表に `deploy`。
- `src/scriptfy/reporting.py` — `convert_deploy_table`（プレビュー・適用の結果・止まった理由）。

## 追加（テスト）
- `tests/unit/test_deployment.py`（143）、`test_deploy_ledger.py`（49）、`test_deployer.py`（35）、`test_deploy_gate.py`（10）、`tests/integration/test_deploy_cli.py`（72）、`test_deploy_approve_cli.py`（24）、`tests/security/test_deploy_safety.py`（12）。
- 既存のテストファイルへの追加: `test_approvals_store.py`（deploy の結びつけ・改ざんの検査）、`test_policy_gate.py`（deploy・`binding_changed`）。

## 変更（既存のテスト。期待を緩めたものはない）
`deploy` が実装されたので、「`deploy` はまだない操作」と確かめていた期待を、まだない操作に置き換えた。
- `tests/unit/test_approvals_store.py` — 未知の操作の一覧から `deploy` を外した（`rollback`・`benchmark`・`all`・空は残る）。
- `tests/unit/test_policy_gate.py` — 未知の操作の例を `deploy` から `rollback` に。
- `tests/integration/test_approve_cli.py` — 未知の操作の例を `deploy` から `rollback` に。
- `tests/security/test_security_module_safety.py` — `GRANTABLE` の期待に `deploy` を加え、承認できない操作の一覧から `deploy` を外した（`benchmark`・`rollback`・`all`・`run` は残る）。
- `tests/security/test_policy_safety.py` — `approve` のオプションの一覧に `--target-root` を加えた。
- `tests/security/test_runner_safety.py` — 純粋モジュールの一覧に `deployment.py`・`deploy_ledger.py` を加えた（何も起動しない・ソケットを開かない検査の対象が増えた）。
- `tests/plan_helpers.py` — 承認の補助関数に `binding_hash` の引数を足した（既定は `None`。既存の呼び出しは変わらない）。

## 追加（文書・証拠）
- `docs/specs/deployment.md`（仕様）、`docs/decisions/0007-deployment-to-test-roots.md`（ADR 0007。状態: 提案）。
- `docs/evidence/STEP-04-03/`: acceptance.md、report.md、test-results.txt、environment.json、changes.md、pass-fail-ledger.md、demo/（8 回の実行の記録と、適用後のフォルダ、台帳の写し）。

## 変更（文書）
- `docs/development.md`（`convert deploy` の 1 文）、`docs/development-status.md`（04-03 を PASS_PENDING_APPROVAL、決定ログ、合計）。

## 変更していないもの
- `tests/fixtures/`（105 件。`shasum -c` で確認）、設計書・実装計画書（ハッシュ確認）、`docs/acceptance-matrix.md`、`~/.claude/**`、元の Skill、同期キャッシュ、プラグイン、Claude の設定、認証情報、`.claude` という名前のディレクトリ（リポジトリに 0 件）。
