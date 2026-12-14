# Scriptfy 開発ルール（Claude Code 向け）

## 基準となる文書
- `docs/01_Scriptfy_設計書.md` と `docs/02_Scriptfy_実装計画書.md` だけを基準にする。矛盾を見つけたらユーザーに報告する。
- 作業を始める前に `docs/development-status.md`、直前の STEP の `docs/evidence/STEP-XX-YY/`、`docs/decisions/` を読む。終わった工程を推測で再実行しない。

## 進め方
- ユーザーが指定した1つの STEP だけを行う。次の STEP は、明示的に承認されてから始める。
- テストの期待値と合格条件を先に書く。失敗したテストの削除や、閾値をゆるめることは禁止。
- 未実装の機能を成功として返さない。未対応のものは明示して止める（CLI は終了コード 2 または 8）。
- 実行したテストと実行していないテストをはっきり分けて書く。失敗、不明点、残課題を隠さない。
- STEP が終わったら、`docs/evidence/STEP-XX-YY/` に report.md / test-results.txt / environment.json / changes.md を残し、台帳を更新して止まる。

## 変更してはいけないもの
- 既存の Skills（`~/.claude/skills/**`）、同期キャッシュ（`synced/`）、プラグイン（`~/.claude/plugins/**`）、Claude の設定、認証情報。
- 実データ、秘密情報、認証情報をテストやレポートに使わない。テストは `tests/conftest.py` の一時 HOME の中で動かす。
- `tests/fixtures/` は凍結済み（`FROZEN.sha256`）。変更は ADR 0002 §4 の手順でだけ行う。fixture は一時領域にコピーしてから使う（`tests/fixturelib.py`）。
- リポジトリの中に `.claude` という名前のディレクトリを作らない（fixture では `dot-claude`）。Claude Code が中の Skill を自動で読み込むため。
- 外部の OSS のコードを取り込むときは、権利、依存、安全性を確かめてから承認を得る。
- 生成したコードは隔離環境（Docker: 非 root、read-only、`--network none`、資源の上限）でだけ実行する。時間切れのときは `docker kill` でコンテナを止める（CLI を止めてもコンテナは止まらない）。
- 権限の回避や、ネットワーク許可を自動で広げることは禁止。
- 利用者の承認の代行、確認済みフラグの捏造、検証の証拠の捏造は禁止。

## 個別の承認が必要な操作
- コミットと push。GitHub `ren-m483/scriptify`（public）への push は解禁済み（D-5）。ただし force push と履歴の書き換えは、そのつど承認を得る。
- パッケージの公開、自動実行の登録、実環境の Skill への適用。

## 環境
- Python は 3.12 だけ（D-3）。開発用の venv は `~/.venvs/scriptfy`（リポジトリと iCloud の外）。既定の `python3`（3.8）は使わない。
- リポジトリは `~/Projects/Scriptfy`（iCloud の外。D-11）に置く。リポジトリも venv も、iCloud の下（`~/Documents`、`~/Desktop`）に置かない。iCloud が hidden フラグを付けると、Python が editable install の `.pth` を読み込まなくなる（D-10）。
- git は `/usr/bin/git`（2.50）を使う。PATH の先頭にある `/usr/local/bin/git` は 2.15 で古い。
- 依存はこの venv の中にだけ入れる。グローバルにはインストールしない。
- 検証のコマンドは `set -e` で動かすか、終了コードを1つずつ確認する。パイプの `| tail` で失敗を見落とさない。
- コミットの作成者は、このリポジトリのローカル設定にある ren-webstep を使う。グローバル設定のメールアドレスを使わない。

## コマンド
```bash
~/.venvs/scriptfy/bin/python -m pytest          # テスト
~/.venvs/scriptfy/bin/ruff check .              # lint
~/.venvs/scriptfy/bin/ruff format --check .     # フォーマットの確認
```
導入と撤去の手順は `docs/development.md` を参照。
