# git-workspace

ブランチの作業を始めるとき（作業用の場所＝worktree を作り、インストールとテストまで）と、終えるとき（取り込み・PR・破棄）の決まった手順を、スクリプトで行います。
superpowers の using-git-worktrees と finishing-a-development-branch を、scriptify でスクリプト化した例です（作り方は `../docs/`）。

## 使い方

```bash
# 始める（まず試し実行で流れを確認）
python3 run_all.py --repo ~/src/myapp --branch feature/login --dry-run
python3 run_all.py --repo ~/src/myapp --branch feature/login
python3 run_all.py --repo ~/src/myapp --branch feature/login --from 03   # 03 から再開

# 終える（片付け方は人が選ぶ。--execute を付けたときだけ実行する）
python3 06_finish_branch.py --option pr              # 実行するコマンドを表示するだけ
python3 06_finish_branch.py --option pr --execute    # 実行する
```

| 片付け方 | すること |
|---|---|
| merge | 元のブランチに取り込み、作業用の場所とブランチを消す |
| pr | ブランチを送り、PR を作る（既定は下書き） |
| keep | 何もしない |
| discard | 作業用の場所とブランチを消す（コミットも消える） |

| 終了コード | 意味 | すること |
|---|---|---|
| 0 | 成功 | 表示どおりに次の作業をする |
| 1 | 人の確認が必要 | 表示された点を確認する（テストの失敗、.gitignore の不足、--execute なし など） |
| 2 | エラー | logs/ の今日のログを確認 |

## 構成

| 層 | ファイル | 役割 |
|---|---|---|
| L0 | config/ | 設定（説明は config/README.md） |
| 共通 | common.py | 設定の読み込み・ログ・エラー表示・通知・git の実行 |
| L1 | 01_detect_workspace.py | 作業用の場所の中か、元にするブランチはどれかを調べる |
| L1 | 02_create_worktree.py | 作業用の場所を作る |
| L1 | 03_setup_project.py | 必要なものをインストールする |
| L1 | 04_run_tests.py | テストを実行し、始める前の状態を記録する |
| L2 | 05_check_notify.py | 準備の結果を知らせる |
| L3 | run_all.py | 01〜05 を順に実行する |
| L1 | 06_finish_branch.py | 選んだ方法で片付ける（一括実行には含めない） |

L4（定期実行）はありません。作業を始める・終えるときに人が実行するものだからです。

## 必要な環境

- Python 3.9 以上、Git 2.5 以上（worktree）
- PR を作る場合は GitHub CLI（gh）にサインインしていること

## 開発者向け

```bash
python3 -m unittest discover -s tests          # テスト
python3 <scriptify>/check_conventions.py .     # 規約チェック
```
