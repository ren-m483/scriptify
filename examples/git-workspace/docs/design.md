# 詳細設計書：using-git-worktrees ＋ finishing-a-development-branch のスクリプト化

- 対象：superpowers の using-git-worktrees、finishing-a-development-branch（MIT、作者 Jesse Vincent。書き換えできないため、自分用の版 `my-git-workspace` を作る）
- 棚卸し報告：`skills/auditing-skills-for-scripts/references/example-audit-report.md`
- 作成日：2026-12-10

## 1. 目的と効果

ブランチの作業を始める・終えるたびに、AI が2つのスキル（使用時 合計 3,549 トークン）を読み、git のコマンドを1つずつ考えて実行している。決まった手順をスクリプトに移し、AI には「片付け方をユーザーに選んでもらう」「失敗の内容を伝える」だけを残す。

| 指標 | 現状 | スクリプト化後 | 根拠 |
|---|---:|---:|---|
| 使用時に読む量 | 3,549 | 371 | measure_tokens.py（実測、推定式） |
| 常に読む量 | 75 | 43 | 同上 |
| 1回あたりのツール呼び出し | 約 12 回（推定） | 4 回 | 元の本文のコマンドの数から推定／スクリプト化後は run_all・06 の確認と実行 |

## 2. 現状の処理（As-Is）

1. worktree の中か、submodule かを git で調べる
2. 作業用の場所のフォルダを決め、.gitignore に入っているか確かめる
3. `git worktree add` で作る
4. 置いてあるファイルからインストールのコマンドを選んで実行する
5. テストを実行し、始める前の状態を報告する
6. （作業のあと）テストを実行し、元のブランチを決め、4つの片付け方を示す
7. 選ばれた方法の git / gh のコマンドを実行し、作業用の場所を片付ける

## 3. スクリプト化後の構成（To-Be）

### 3.1 フォルダ構成

`examples/git-workspace/tool/`（config/、common.py、01〜06 の部品、run_all.py、tests/）

### 3.2 層の構成

| 層 | 部品 | 判定 |
|---|---|---|
| L0 | config/settings.json | — |
| L1 | 01_detect_workspace / 02_create_worktree / 03_setup_project / 04_run_tests | S |
| L2 | 05_check_notify | S |
| L3 | run_all.py（01〜05） | S |
| L1 | 06_finish_branch（一括実行に含めない） | S（実行）＋ A（選ぶのは人） |
| L4 | なし | 作業の始めと終わりに人が実行するため、定期実行しない |

### 3.3 AIに残す工程

- 片付け方（merge / pr / keep / discard）をユーザーに選んでもらう
- テストの失敗や .gitignore の不足など、終了コード1の内容をユーザーに伝え、続けるかを尋ねる
- PR の説明文の手直し（下書きは `gh pr create --fill`）

## 4. 部品ごとの仕様（L1・L2 それぞれ）

### 01_detect_workspace

- 入力：`--repo`、`--branch`／出力：`work/01_detect_workspace.json`
- 処理：git-dir と git-common-dir を比べて worktree の中かを判定（submodule は除く）。元のブランチは設定 → origin の既定 → main → master の順
- 失敗：git のリポジトリでない（2）、使えないブランチ名（2）

### 02_create_worktree

- 入力：01 の出力／出力：`work/02_create_worktree.json`
- 処理：worktree の中なら作らない。作業用の場所のフォルダが .gitignore にない場合は止める（1）
- 副作用：フォルダとブランチを作る（元に戻せるため `--execute` は不要。`--dry-run` で確認できる）

### 03_setup_project ／ 04_run_tests

- 置いてあるファイルからコマンドを決める（設定で上書きできる）
- 04：テストの失敗、または実行方法が分からない場合は 1。最後の15行を出力に残す

### 05_check_notify

- 02〜04 の結果を1行にまとめて知らせる

### 06_finish_branch

- `--option` で片付け方を受け取る。テストが成功していなければ merge・pr を止める（1）。未保存の変更があれば merge・discard を止める（1）
- 実行するコマンドを表示し、`--execute` を付けたときだけ実行する。PR は既定で下書き
- merge は「切り替え → 取り込み → 作業用の場所を消す → ブランチを消す」の順（作業用の場所が残っているとブランチを消せないため）

## 5. 利用者に見せる文言

| 場面 | 文言 |
|---|---|
| .gitignore にない | `.worktrees/ が .gitignore にありません。…→ .gitignore に「.worktrees/」を追加してコミットしてから、実行し直してください。` |
| テストが失敗 | `テストが失敗しました（コマンド）。最後の部分: … → 始める前からの失敗か、内容を確認してください。` |
| --execute なし | `[確認モード] … は行いませんでした。→ 実行するには --execute を付けてください` |

## 6. 設定ファイル（L0）仕様

`tool/config/README.md` の表のとおり（worktree_dir、base_branch、setup_command、test_command、pr_draft、notify）。

## 7. 技術要件

| 項目 | 内容 |
|---|---|
| 操作手段 | git 2.5 以上、GitHub CLI（PR の場合） |
| 認証 | gh のサインイン（ファイルに書かない） |
| OS | Windows・macOS・Linux（OS 別の部品なし） |
| 冪等性 | 作業用の場所がすでにあれば作らずに止める |
| 元に戻せない操作 | merge・push・破棄。`--execute` のときだけ |

## 8. チェック（L2）のルール

- テストの結果が「試し実行のため未実行」「成功」「失敗」のどれかを必ず表示する

## 9. 新しいSKILL.md（案）

`examples/git-workspace/skill/SKILL.md`（本文 371 トークン）。始める・終えるの2つの節と、Red Flags だけにする。

## 10. リスクと対策

| リスク | 対策 |
|---|---|
| 元のスキルが更新されても気づかない | `check_upstream.py` を棚卸しのたびに実行する |
| 別のツール（IDE など）が作った worktree の場所と食い違う | 01 は git の情報だけで判定し、場所の決まりは設定で変えられる |
| 片付け方を AI が勝手に選ぶ | 新しい SKILL.md の手順と Red Flags で、ユーザーが選ぶことを明記 |

確かめていないこと：gh での PR 作成（テストでは実行していない）。Windows・macOS・Linux での実行は GitHub Actions の通しのテストで確認済み。
