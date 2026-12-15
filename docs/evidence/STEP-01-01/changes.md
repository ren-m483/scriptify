# STEP 01-01 変更内容

## 追加
- `src/scriptfy/inventory.py`: 明示したルートの直下の Skill を見つける。`SKILL.md` は中身を読まず、メタデータだけで `ok / empty / missing / unreadable / rejected` を判定する。安定ID（`<scope>:<実パスの SHA-256 先頭12桁>/<ディレクトリ名>`）、`.trash` の除外、`synced` と隠しディレクトリの「未走査」記録、走査できないルートの状態（`not_found / not_a_directory / unreadable / symlink`）。書き込み・子プロセスの起動・symlink の追跡はしない
- テスト（23件）
  - `tests/integration/test_inventory_cli.py`（16件）: AT-0101-01〜03、06〜09、12〜15
  - `tests/security/test_inventory_safety.py`（7件）: AT-0101-04、05、10、11
  - `tests/inventory_helpers.py`: 上の2ファイルの共通部分（CLI の実行、カタログからの期待値、ファイルツリーの記録）
- `docs/evidence/STEP-01-01/`: acceptance.md、test-results.txt、environment.json、changes.md、report.md

## 変更
- `src/scriptfy/cli.py`: `inventory` サブコマンド（`--personal-root`、`--project-root`、`--format json`）。終了コード 2（ルートの指定なし、走査できないルートあり）、8（表の出力、16 KiB を超える出力。どちらも未対応）。それ以外のサブコマンドは従来どおり終了コード 2
- `docs/development-status.md`: 01-01 の状態、決定事項ログ

## 変更していないもの
- `tests/fixtures/`（FROZEN.sha256 と一致、105ファイル）、`tests/fixturelib.py`
- `docs/acceptance-matrix.md`（凍結。AT-01-01 の担当の分け方は報告に書いてユーザーの判断を待つ）
- 既存のテスト。`tests/unit/test_cli.py` の `test_unimplemented_subcommand_is_rejected[inventory]` は、ルートを指定しない `inventory` が入力エラー（2）になるため、変更なしで合格している（名前は実態と合わなくなった。報告の残課題 4）
- 設計書・実装計画書（ハッシュ不変）、`pyproject.toml`（依存の追加なし）
- `~/.claude` 配下、Claude の設定、Docker（この STEP では使っていない）
