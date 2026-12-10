#!/usr/bin/env python3
"""L1 02_create_worktree: 新しいブランチ用の作業用の場所（worktree）を作る。

入力:      work/01_detect_workspace.json
出力:      work/02_create_worktree.json
終了コード: 0=成功 / 1=人の確認が必要（作業用の場所のフォルダが .gitignore にない） / 2=エラー
使い方:    python3 02_create_worktree.py [--dry-run] [--debug]
変更する場所: config/settings.json の worktree_dir
"""
from __future__ import annotations

import argparse
import os

import common

STEP = "02_create_worktree"


def build_result(detected: dict) -> dict:
    """作るかどうかと、作る場所を決める（gitを触らない）。"""
    if detected["in_worktree"]:
        return {"step": STEP, "created": False, "path": detected["repo_root"], "reason": "すでに作業用の場所の中にいます"}
    if not detected["branch"]:
        raise common.UserError("ブランチ名が指定されていません。", "例: python3 run_all.py --branch feature/login")
    return {"step": STEP, "created": True, "path": detected["worktree_path"], "branch": detected["branch"],
            "base_branch": detected["base_branch"], "main_root": detected["main_root"], "reason": ""}


def main(args: argparse.Namespace) -> int:
    detected = common.read_json("work/01_detect_workspace.json")
    result = build_result(detected)
    if result["created"] and not detected["worktree_dir_ignored"]:
        folder = os.path.relpath(os.path.dirname(result["path"]), detected["main_root"]).split(os.sep)[0]
        print(f"{folder}/ が .gitignore にありません。このまま作ると、作業用の場所の中身がリポジトリに入ってしまいます。")
        print(f"→ .gitignore に「{folder}/」を追加してコミットしてから、実行し直してください。")
        return common.EXIT_REVIEW
    if args.dry_run:
        print(f"[dry-run] {STEP}: {result['path'] if result['created'] else result['reason']}")
        common.write_json("work/02_create_worktree.json", result)
        return common.EXIT_OK
    if result["created"]:
        if os.path.exists(result["path"]):
            raise common.UserError(f"{result['path']} はすでにあります。", "別のブランチ名にするか、古い作業用の場所を片付けてください。")
        common.git(result["main_root"], "worktree", "add", "-b", result["branch"], result["path"], result["base_branch"])
    common.write_json("work/02_create_worktree.json", result)
    print(f"{STEP}: {'作成しました' if result['created'] else result['reason']}（{result['path']}）")
    return common.EXIT_OK


if __name__ == "__main__":
    common.run(STEP, main, common.build_parser(__doc__, "例: python3 02_create_worktree.py --dry-run"))
