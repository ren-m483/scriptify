# STEP 04-02 の変更ファイル

コミットはしていない（承認待ち）。

## 追加（ソース）
- `src/scriptfy/benchmark.py`（743 行）— 比較ベンチマークの判定（純粋。ファイルを読まず、何も起動しない）。stream-json からの指標の取り出し（`parse_session`）、結果ファイルの検査（`read_results`）、条件 B01〜B04、品質、中央値・削減率・損益分岐（厳密な分数）、判定（`evaluate`）、JSON と Markdown の報告。閾値（30・20・3）は定数で、引数にしない。
- `src/scriptfy/benchmark_ledger.py`（193 行）— `benchmarks.json`（ハッシュの連鎖・0600・ロック）。検証の `pass` にひもづく記録だけを書く。`READY` の判定は最新の記録が `pass` で、ひもづく検証の `pass` があるとき。

## 変更（ソース）
- `src/scriptfy/cli.py` — `convert benchmark SKILL_ID --results FILE [--report-dir DIR]`（`run_convert_benchmark`、`_benchmark_next_steps`、`_write_reports`）。`_stop` を `validate`／`benchmark` で共用。終了コード: pass 0、hold 4、unverified 7、結果ファイル不良 2、計画・候補のハッシュ不一致 6、未検証 4。モデル・Docker・承認を使わない。
- `src/scriptfy/reporting.py` — `convert_benchmark_table`（条件・品質・中央値・基準・損益分岐・ケース別・限界）。

## 追加（テスト）
- `tests/unit/test_benchmark.py`（155）、`tests/unit/test_benchmark_ledger.py`（39）、`tests/integration/test_benchmark_cli.py`（25）、`tests/integration/test_candidate_runner.py`（23。実機 Docker 3）、`tests/security/test_benchmark_safety.py`（6）。
- 実測の結果ファイル（`benchmark-results.json`）を実際に読んで判定するテスト 4 件（`test_benchmark.py` の末尾）: 判定 HOLD・−99.66%・−93.45% が再現すること、元の 3 件の不合格が csv-08 の形式の違反であること、保存した報告が判定コードの出力と一致すること、列が交互で新しいセッションであること。

## 変更（テスト）
- `tests/security/test_runner_safety.py` — 純粋モジュールの一覧に `benchmark.py`・`benchmark_ledger.py` を追加（5 行）。期待値は緩めていない。

## 追加（文書・証拠）
- `docs/specs/benchmark.md`（仕様）、`docs/decisions/0006-comparison-benchmark.md`（ADR 0006。状態: 提案）。
- `docs/evidence/STEP-04-02/`: acceptance.md、report.md、test-results.txt、environment.json、changes.md、pass-fail-ledger.md、measurement-conditions.md、benchmark-results.json（48 セッションの記録。パス・セッション id なし）、benchmark-answer.txt、benchmarks.json、validations.json（準備で作った一時の台帳の写し）、report/comparison.json、report/comparison.md、run_benchmark.py、candidate_runner.py。

## 変更（文書）
- `docs/development.md`（`convert benchmark` の 1 文）、`docs/development-status.md`（04-02 を PASS_PENDING_APPROVAL、決定ログ、合計）。

## 変更していないもの
- `tests/fixtures/`（105 件。`shasum -c` で確認）、設計書・実装計画書（ハッシュ確認）、`docs/acceptance-matrix.md`、既存のテスト（上の 5 行を除く）、`~/.claude/**`、元の Skill、同期キャッシュ、プラグイン、Claude の設定、認証情報。
