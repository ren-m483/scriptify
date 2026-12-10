---
name: git-tools
description: Use when starting or finishing work on a git branch
---
1. 状態を確認する

   ```bash
   git status --short
   ```
2. ブランチを作る

   ```bash
   git switch -c "$BRANCH"
   ```
3. テストを実行する

   ```bash
   python3 -m pytest -q
   ```
