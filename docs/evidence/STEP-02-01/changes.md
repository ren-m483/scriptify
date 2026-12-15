# STEP 02-01 変更ファイル

基準: 4c202a8（STEP 01-04 承認の記録）。コミットはまだしていない（承認待ち）。

## 追加

| ファイル | 内容 |
|---|---|
| `src/scriptfy/provenance.py` | 根拠の読み取り（著作権者・作者・ライセンスファイル名）、`detect`（根拠だけの判定）、除外、`check_declaration`、`assess`（照合） |
| `src/scriptfy/declarations.py` | 申告の台帳（状態ディレクトリ、ハッシュ連鎖、0600・ロック、原子的な書き込み、状態の判定） |
| `src/scriptfy/declare.py` | `scriptfy declare`（/dev/tty だけの対話、拒否の理由、再走査） |
| `schemas/provenance.schema.json` | provenance の JSON のスキーマ |
| `docs/specs/provenance.md` | 出所と申告の仕様 |
| `tests/unit/test_provenance_evidence.py` | 根拠の読み取りの規則（AT-0201-15） |
| `tests/unit/test_provenance_model.py` | 判定・申告との照合・除外（AT-0201-02〜10） |
| `tests/unit/test_declarations_store.py` | 台帳（AT-0201-12） |
| `tests/integration/test_provenance_fixtures.py` | fixture 全体の分類、スキーマ、決定性、安全（AT-0201-01〜10、13、14） |
| `tests/integration/test_declare_cli.py` | 擬似端末での `declare`（AT-0201-09、11） |
| `tests/security/test_provenance_safety.py` | 端末・表へのエスケープ、書き込み先、読み取り専用（AT-0201-11、13） |
| `tests/provenance_helpers.py` | テスト用の部品（Layout、pty の実行、合成 Skill） |
| `docs/evidence/STEP-02-01/` | acceptance.md、report.md、test-results.txt、environment.json、changes.md、classification-table.md |

## 変更

| ファイル | 内容 |
|---|---|
| `src/scriptfy/inventory.py` | Skill 直下のライセンスファイル（先頭 64 KiB）と plugin.json の作者を `evidence` に追加、`not_collected` の更新、`inside_scanned` |
| `src/scriptfy/reporting.py` | provenance の表（`provenance_table`） |
| `src/scriptfy/cli.py` | `provenance`・`declare` サブコマンド、ルートの指定の共通化 |
| `schemas/inventory.schema.json` | `evidence` の項目を `oneOf`（synced_manifest / plugin_manifest / license_file）に |
| `docs/specs/inventory.md` | `evidence` と plugin の作者、出所の判定の参照先 |
| `docs/development.md` | `provenance`・`declare` の追記 |
| `docs/development-status.md` | 02-01 を PASS_PENDING_APPROVAL、決定事項ログ |
| `tests/schema_check.py` | `oneOf` の対応 |
| `tests/integration/test_inventory_cli.py`、`tests/integration/test_inventory_scopes.py` | 回帰の期待値の更新（report.md の 5 件） |

## 変えていないもの

`tests/fixtures/`（FROZEN.sha256 と一致）、設計書・計画書、既存の Skills・同期キャッシュ・プラグイン・Claude の設定（テストは一時 HOME だけ）。
