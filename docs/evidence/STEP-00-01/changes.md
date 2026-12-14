# STEP 00-01 変更ファイル

## 追加（すべて `~/Documents/Scriptfy/docs/` 配下）

| ファイル | 内容 |
|---|---|
| docs/decisions/0001-environment-and-scope.md | 環境、公式仕様と実機の対照、読み書きの範囲、v0.1/v0.2 の範囲、課題、未確認事項 |
| docs/research/competitive-analysis.md | 先行OSSの比較と名前の競合 |
| docs/research/support-matrix.md | 対応・未対応表 |
| docs/development-status.md | 35 STEP の台帳（00-01 = PASS_PENDING_APPROVAL、ほかは NOT_STARTED） |
| docs/evidence/STEP-00-01/report.md | 完了報告 |
| docs/evidence/STEP-00-01/test-results.txt | 実行記録 |
| docs/evidence/STEP-00-01/environment.json | 環境情報 |
| docs/evidence/STEP-00-01/changes.md | このファイル |

## 変更・削除

なし。設計書と計画書には手を加えておらず、移動もしていない（ハッシュは test-results.txt に記録）。

## 本STEPで行っていないこと

- コード、pyproject、venv、CLAUDE.md、`.gitignore` の作成（STEP 00-02 の範囲）
- `git init`、`git add`、commit、push。Scriptfy はホームの Git リポジトリの中にあるが、そのリポジトリにも触れていない
- 依存の導入、Python 3.11 の導入、コンテナイメージの取得、Docker の起動や停止
- `~/.claude` 配下（Skill、プラグイン、設定、同期キャッシュ、認証情報）への書き込み
- API キー、設定の値、会話ログの本文の読み取り（このセッション自身のログからは、コマンドの実行時刻だけを抽出した）

## 追補（2026-12-14、ユーザー回答の反映）

- ユーザーが設計書と計画書を `docs/` 配下へ移した。移した後のハッシュは、移す前に記録した値と一致した。
- 更新したファイル: `docs/decisions/0001-environment-and-scope.md`（§9 決定事項を追加、関連する行を修正）、`docs/research/competitive-analysis.md`、`docs/research/support-matrix.md`、`docs/development-status.md`、本ファイル、`report.md`
- `gh api` で `ren-m483/scriptify` の状態を読み取った（public、main、13コミット、test.yml が有効）。リポジトリへの変更、clone、`git init` はしていない。

## 追補2（2026-12-14、承認後のユーザー指示）

- `git init -b main`、`.gitignore`（.DS_Store）、作成者はこのリポジトリのローカル設定にだけ指定（ren-webstep）。初回コミット 4cfacda を `--force-with-lease` で `ren-m483/scriptify` の main へ push した（旧 main は d82a491）。
- Docker Desktop を 3.3.3 から 4.102.0 へ更新した（旧アプリはゴミ箱へ）。隔離オプションを実機で確認した（docker-update.md）。
- ヘッドレス実行で Skill の一覧を実機照合した（skills-realcheck.md）。
- 追加・更新したファイル: `.gitignore`、`docker-update.md`、`skills-realcheck.md`、`development-status.md`、ADR 0001、本ファイル

## 端末で観測した、本調査とは別の変更

- `~/.claude/plugins/known_marketplaces.json` が 2026-12-14 20:00:12 に更新された（`claude-plugins-official` の `lastUpdated`）。本調査のコマンドの実行時刻とは一致せず、Claude Code 本体の自動更新と推定している（断定はしていない）。
