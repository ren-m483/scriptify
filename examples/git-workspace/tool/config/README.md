# 設定（L0）

利用者が直すのはこのフォルダだけです。コードを変更する必要はありません。

## settings.json

| キー | 説明 | 例 | 既定値 |
|---|---|---|---|
| name | このツールの名前 | "git-workspace" | |
| notify | 通知の方法。print（画面に表示）/ mac（macOSの通知センター） | "print" | "print" |
| notify_title | 通知のタイトル | "git-workspace" | "scriptify" |
| timezone | 日付と時刻の基準になるタイムゾーン | "Asia/Tokyo" | "Asia/Tokyo" |
| worktree_dir | 作業用の場所（worktree）を置くフォルダ。リポジトリからの相対パス。.gitignore に入れておく | ".worktrees" | ".worktrees" |
| base_branch | 元にするブランチ。空なら origin の既定ブランチ、なければ main か master | "develop" | "" |
| setup_command | インストールのコマンド。空なら置いてあるファイルから自動で決める | "npm ci" | "" |
| test_command | テストのコマンド。空なら自動で決める | "python3 -m unittest" | "" |
| pr_draft | PR を下書きで作るか | true | true |
