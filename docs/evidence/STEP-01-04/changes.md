# STEP 01-04 変更ファイル

基準: c491432（STEP 01-03 承認の記録）。コミットはまだしていない（承認待ち）。

## 追加

| ファイル | 内容 |
|---|---|
| `src/scriptfy/reporting.py` | 要約（JSON）、inventory の表、status の表、表示の安全なエスケープ、全角の幅を考えた列揃え（設計 §17 の `reporting.py`） |
| `tests/integration/test_inventory_display.py` | AT-0104-01（ルートの状態の区別）、05（件数）、07（安全な表示）、10（CLI の契約） |
| `tests/integration/test_inventory_generated.py` | AT-0104-02（派生 Skill の判定。AT-01-11） |
| `tests/integration/test_inventory_quality.py` | AT-0104-03（スキーマと 16 KiB）、06（本文を出さない）、08（性能）、09（決定性） |
| `tests/perf_inventory.py` | 性能の計測（テストと証拠で共用。`python -m tests.perf_inventory`） |
| `docs/evidence/STEP-01-04/` | acceptance.md、report.md、test-results.txt、environment.json、changes.md、inventory-report.md |

## 変更

| ファイル | 内容 |
|---|---|
| `src/scriptfy/cli.py` | `status` サブコマンド、`--format table|json`（既定 table）、ルートの指定を共通化、要約を reporting へ移す。`--format` を省くと終了コード 8 だったのをやめた |
| `src/scriptfy/inventory.py` | Skill に `generated`・`conversion_exclusion`、警告 `scriptfy_suffix_without_manifest`、JSON の解析を `_parse_json` に分けた |
| `schemas/inventory.schema.json` | Skill の新しい項目と警告 |
| `schemas/inventory-summary.schema.json` | `report` が null を許す、`not_scanned_by_reason`、`counts` の新しい項目、`by_scope` |
| `docs/specs/inventory.md` | §3 の項目、§8 の要約、§9（表と status）、§10（派生 Skill） |
| `docs/development-status.md` | 01-04 を PASS_PENDING_APPROVAL、決定事項ログ |
| `tests/integration/test_inventory_cli.py` | 回帰の期待値の更新: `--format` を省くと表（AT-0101-14）、Skill の項目の並びに 2 項目 |
| `tests/integration/test_inventory_output.py` | 回帰の期待値の更新: 要約の `counts`・`coverage` の新しい項目（もとの 4 項目の確認は残す） |
| `tests/security/test_inventory_scope_safety.py` | AT-0103-11 のパスの記録を status と表にも広げた（5 通り）、何も作らないことの確認、実ホームを読まないガードのテスト |
| `tests/inventory_helpers.py` | `run_command`、`snapshot` に実ホームのガード |

## 変えていないもの

- `tests/fixtures/`（FROZEN.sha256 と一致、105 ファイル）、設計書・実装計画書（ハッシュ不変）、受入表（`docs/acceptance-matrix.md`）、ADR。
- 依存（PyYAML 6.0.5 のまま。新しい依存なし）。
- 利用者の Skill・Claude の設定（読み取りも書き込みもしない。ただし report.md の事故を参照）。
