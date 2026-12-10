#!/usr/bin/env python3
"""L1 01_detect_workspace: 今いる場所が、すでに作業用の場所（worktree）かどうかと、元になるブランチを調べる。

入力:      --repo（調べるリポジトリ。既定は今のフォルダ）、--branch（これから作るブランチの名前）
出力:      work/01_detect_workspace.json
終了コード: 0=成功 / 2=エラー（git のリポジトリではないなど）
使い方:    python3 01_detect_workspace.py --branch feature/login [--repo .] [--dry-run] [--debug]
変更する場所: config/settings.json の worktree_dir（作業用の場所を置くフォルダ）、base_branch（元にするブランチ。空なら自動）
"""
from __future__ import annotations

import argparse
import os
import re

import common

STEP = "01_detect_workspace"
REQUIRED_KEYS = ["worktree_dir"]
BRANCH_NAME = re.compile(r"^[A-Za-z0-9._/-]+$")


def build_result(facts: dict, config: dict, branch: str) -> dict:
    """git から集めた事実と設定から、次の工程が使う情報を組み立てる（ファイルやgitを触らない）。"""
    if branch and (not BRANCH_NAME.match(branch) or ".." in branch or branch.startswith(("-", "/"))):
        raise common.UserError(f"ブランチ名「{branch}」は使えません。", "英数字と . _ / - だけを使ってください（例: feature/login）。")
    in_submodule = bool(facts["superproject"])
    in_worktree = facts["git_dir"] != facts["common_dir"] and not in_submodule
    base = config.get("base_branch") or facts["remote_head"] or ("main" if "main" in facts["branches"] else "master")
    return {
        "step": STEP,
        "repo_root": facts["toplevel"],
        "main_root": facts["main_root"],
        "in_worktree": in_worktree,
        "current_branch": facts["current_branch"],
        "base_branch": base,
        "branch": branch,
        "worktree_path": os.path.join(facts["main_root"], config["worktree_dir"], branch) if branch else "",
        "worktree_dir_ignored": facts["ignored"],
    }


def gather(repo: str, worktree_dir: str) -> dict:
    """git に問い合わせて事実だけを集める。"""
    git_dir = os.path.realpath(os.path.join(repo, common.git(repo, "rev-parse", "--git-dir")))
    common_dir = os.path.realpath(os.path.join(repo, common.git(repo, "rev-parse", "--git-common-dir")))
    main_root = os.path.dirname(common_dir) if os.path.basename(common_dir) == ".git" else common_dir
    remote_head = common.git(repo, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD", check=False)
    # 末尾に / を付けて、まだないフォルダでも「フォルダとして無視されるか」を確かめる
    ignored = common.git(main_root, "check-ignore", worktree_dir.rstrip("/") + "/", check=False) != ""
    return {
        "git_dir": git_dir,
        "common_dir": common_dir,
        "main_root": main_root,
        "toplevel": common.git(repo, "rev-parse", "--show-toplevel"),
        "superproject": common.git(repo, "rev-parse", "--show-superproject-working-tree", check=False),
        "current_branch": common.git(repo, "branch", "--show-current"),
        "remote_head": remote_head.split("/", 1)[-1] if remote_head else "",
        "branches": common.git(repo, "branch", "--format=%(refname:short)").splitlines(),
        "ignored": ignored,
    }


def main(args: argparse.Namespace) -> int:
    config = common.load_config(REQUIRED_KEYS)
    result = build_result(gather(args.repo, config["worktree_dir"]), config, args.branch)
    if args.dry_run:
        print(f"[dry-run] {STEP}: work/01_detect_workspace.json に次の内容を書きます: {result}")
    common.write_json("work/01_detect_workspace.json", result)  # 調べただけで外部は変えないため、試し実行でも書く
    where = "作業用の場所（worktree）の中" if result["in_worktree"] else "通常のリポジトリ"
    print(f"{STEP}: {where}です。元にするブランチ: {result['base_branch']}")
    return common.EXIT_OK


if __name__ == "__main__":
    parser = common.build_parser(__doc__, "例: python3 01_detect_workspace.py --branch feature/login")
    parser.add_argument("--repo", default=".", help="調べるリポジトリ（既定: 今のフォルダ）")
    parser.add_argument("--branch", default="", help="これから作るブランチの名前")
    common.run(STEP, main, parser)
