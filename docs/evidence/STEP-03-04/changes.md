# STEP 03-04 の変更ファイル

コミットはしていない（承認待ち）。

## 追加（ソース）
- `src/scriptfy/runner.py` — 隔離ランナー（ホスト側）。起動するのは `docker` だけ。`check_environment`（docker・デーモン・固定イメージ・空き・隔離の実測）、`execute`（1 回の実行。時間・標準出力・標準エラー・`/out` の見張り、kill、inspect、`rm --force`、ラベルで残りの確認）、`run_argv`・`container_command`（引数の組み立て）、`scan_out`・`read_out`（`/out` を辿らずに読む）、`cleanup_stale`（pid が生きていない自分のコンテナだけ片付ける）、`PROBE`（固定の確認コード）。
- `src/scriptfy/isolated_run.py` — 封印した候補と凍結したケースを読み直して検証し（ハッシュ）、1 ケースずつ実行・判定し、K02 を出す。
- `src/scriptfy/casecheck.py` — 1 ケースの判定（終了コード・標準出力・`/out`・結果・期待結果）、計画が対応範囲かの判定、要求ファイルの組み立て。
- `src/scriptfy/schema.py` — 計画の Schema を判定する JSON Schema の部分集合。知らないキーワードは落とす。`pattern` はホストで照合するので、時間が無制限になりうる形を許さない（`pattern_problem`）。

## 変更（ソース）
- `src/scriptfy/cli.py` — `convert env`、`convert run`（承認 → 環境 → 使い切り → 全ケース）、`approve --candidate-hash`、終了コード 7（実行できなかった）。
- `src/scriptfy/approve.py` — `--operation validate`（`--plan` と `--candidate-hash` が必須。ダイアログに候補とコンテナの説明）。`--candidate-hash` は validate だけ。
- `src/scriptfy/approvals.py` — `validate` を承認できる操作に追加（候補のハッシュに結びつく）。
- `src/scriptfy/policy.py` — `validate` の権利（`local_modify`）、説明文。文言に "environ" を含めない（既存の安全性テストの制約）。
- `src/scriptfy/reporting.py` — `convert_env_table`、`convert_run_table`。
- `src/scriptfy/security.py` — `redact(text)`（秘密らしい形とパスを隠す。候補の標準エラー・差分の表示に使う）。静的検査の規則は変えていない。
- `pyproject.toml` — pytest マーカー `docker`。

## 追加・変更（文書・台帳）
- 追加: `docs/specs/runner.md`、`docs/decisions/0004-isolated-runner.md`（§7 の実機確認の結果と変更点）
- 変更: `docs/decisions/0002-test-policy.md`（§7 の「未確認」を「確認済み（ADR 0004）」に）、`docs/specs/candidate.md`（実行の記述を 03-04 に合わせた）、`docs/development.md`、`docs/development-status.md`（台帳）

## 追加（テスト）
- `tests/docker_helpers.py`、`tests/fake_docker.py`（何も実行しない偽の `docker`）、`tests/runner_probes.py`（コンテナの中だけで動かす攻撃のプログラムの文字列）
- `tests/unit/test_schema.py`、`tests/unit/test_casecheck.py`、`tests/unit/test_runner.py`
- `tests/security/test_runner_safety.py`（AST）
- `tests/integration/test_run_cli.py`、`test_isolated_run_gates.py`、`test_runner_docker.py`（docker）、`test_isolated_cases.py`（docker）

## 変更した既存のテスト（前提の変更。期待値のゆるめ・削除ではない）
`validate` を承認できる操作にしたため、「validate はまだ承認できない」という前提のテスト 4 件を直した。
- `tests/integration/test_convert_cli.py::test_plan_stays_refused_for_the_other_operations` — 「他の操作は拒否」の対象から validate を外し analyze にした（拒否される・計画の承認が使えない、という確かめる内容と期待値は同じ）。
- `tests/security/test_policy_safety.py` — `approve` のオプション集合に `--candidate-hash` を足した（集合が固定であることを確かめるテストは同じ）。
- `tests/security/test_security_module_safety.py` — GRANTABLE に validate を足し、テスト名を実態に合わせた（未実装の操作が承認できないこと、は他の操作で確かめ続けている）。
- `tests/unit/test_approvals_store.py` — 「承認できない操作」の parametrize から validate を外した。
- `tests/conftest.py` — docker マーカーのテストを理由つきでスキップする仕組みと、実ホームを読まず Docker のソケットを指す fixture を追加。
- `tests/plan_helpers.py` — `Env.grant` に `candidate_hash` 引数（既定は `None`。既存の呼び出しは変わらない）。

## 変更していないもの
- `tests/fixtures/`（FROZEN.sha256 105 件一致）、設計書・実装計画書、`~/.claude/**`、同期キャッシュ、プラグイン、認証情報、元 Skill。リポジトリに `.claude` はない。
- Docker のイメージを増やした以外に、Docker の設定・既存のコンテナ・既存のイメージは変更していない（イメージの取得は承認を得た 1 回だけ。prune・削除はしていない）。
