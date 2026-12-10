---
name: my-git-workspace
description: Use when starting feature work that needs an isolated git worktree, or when implementation is complete and the branch must be merged, turned into a PR, kept or discarded.
license: MIT
---

# My Git Workspace

superpowers の using-git-worktrees と finishing-a-development-branch（MIT, Jesse Vincent）を元にした自分用の版。決まった手順はスクリプトが行う。

`<ツール>` は git-workspace ツールのフォルダ。

## 始める

```bash
python3 "<ツール>/run_all.py" --repo <リポジトリ> --branch <ブランチ名> --dry-run   # 確認
python3 "<ツール>/run_all.py" --repo <リポジトリ> --branch <ブランチ名>
```

- 終了コード1：表示された理由をユーザーに伝える（テストの失敗、.gitignore の不足など）。テストが失敗していたら、続けるかをユーザーに尋ねる
- 以後の作業は、表示された作業用の場所で行う

## 終える

1. ユーザーに4つから選んでもらう：merge（取り込む）／pr（PRを作る）／keep（そのまま）／discard（破棄）。AI が選ばない
2. `python3 "<ツール>/06_finish_branch.py" --option <選んだもの>` で実行内容を見せる
3. ユーザーが了承したら `--execute` を付けて実行する。discard は、消えるコミットがあることを伝えてから

## Red Flags

| こう考えたら | 実際は |
|---|---|
| 「git コマンドを自分で打てば早い」 | スクリプトが安全確認（.gitignore、未保存の変更、テスト）をまとめて行う |
| 「テストが通ったので merge にしておく」 | 片付け方はユーザーが選ぶ |
