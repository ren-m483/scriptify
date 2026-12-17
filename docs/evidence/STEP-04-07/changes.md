# STEP 04-07（臨時）の変更ファイル

コミットはしていない（承認待ち）。

## `src/`（変更 3 ファイル。5-A）
- `src/scriptfy/staging.py`: 置換記号 `{input_path}` を追加。`runtime.command` は `{output_dir}` 1 回と `{input}`／`{input_path}` のどちらか 1 つ。
- `src/scriptfy/runner.py`: `container_command(command, entry, input_file=None)`。`{input_path}` は `/in/<安全な名前>`。両方の形・不正な名前を拒否。
- `src/scriptfy/isolated_run.py`: `{input_path}` のときケースごとに引数を作り、`/in` に入力ファイルだけを置く。

## 文書
- `docs/decisions/0003-output-envelope.md`、`0006-comparison-benchmark.md`、`0009-e2e-large-input-and-stop-point-v0.2.md`: 改訂 1（利用者の指示による）。
- `docs/decisions/0010-stop-point-v0.2-redesign.md`: §10（実施した内容と結果）。
- `docs/acceptance-matrix.md`: AT-06-02b を追加（AT-06-02 は不変）。
- `docs/specs/candidate.md`、`docs/specs/runner.md`: `{input_path}`。
- `docs/development-status.md`: 04-07（臨時）の行・決定ログ。設計書・実装計画書は**変更していない**。

## 追加
- `docs/examples/candidate-direct/csv-sales-summary-scriptfy/`（`SKILL.md`、`scripts/run.py`、3 つの Schema）。
- `docs/evidence/STEP-04-07/`: `acceptance.md`（実装の前）、`report.md`、`pass-fail-ledger.md`、`test-results.txt`、`environment.json`、`changes.md`、`progress.md`、`plan/csv-sales-summary-direct.json`、`e2e/`（`make_plan.py`、`world.py`、`common.py`、`install_candidate.py`、`wrappers.py`、`sessions.py`、`run_originals.py`、`run_measure.py`）、`results/`（実測の結果ファイル）。
- テスト: `tests/unit/test_input_path.py`、`tests/unit/test_candidate_direct.py`、`tests/unit/test_remeasure_tools.py`、`tests/integration/test_candidate_direct_docker.py`、`tests/integration/test_wrappers.py`、`tests/security/test_remeasure_safety.py`、補助 `tests/direct_helpers.py`。

## 変更していないもの
`tests/fixtures/`（105 件）、設計書、実装計画書、1 つ目の候補・04-06 の候補、最初の計画・04-05・04-06 の計画と結果、既存のテスト（期待は変えていない）、元の Skill、`~/.claude/skills/**`、`synced/`、プラグイン、Claude の設定、認証情報。
