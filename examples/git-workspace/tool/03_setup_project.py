#!/usr/bin/env python3
"""L1 03_setup_project: 作業用の場所で、プロジェクトに必要なものをインストールする。

入力:      work/02_create_worktree.json
出力:      work/03_setup_project.json
終了コード: 0=成功 / 2=エラー（インストールが失敗した）
使い方:    python3 03_setup_project.py [--dry-run] [--debug]
変更する場所: config/settings.json の setup_command（空なら、置いてあるファイルから自動で決める）
"""
from __future__ import annotations

import argparse
import os
import shlex
import subprocess

import common

STEP = "03_setup_project"
# 置いてあるファイル → インストールのコマンド（上にあるものを優先する）
DETECTORS = [
    ("pnpm-lock.yaml", "pnpm install --frozen-lockfile"),
    ("yarn.lock", "yarn install --frozen-lockfile"),
    ("package-lock.json", "npm ci"),
    ("package.json", "npm install"),
    ("requirements.txt", "python3 -m pip install -r requirements.txt"),
    ("Cargo.toml", "cargo build"),
    ("go.mod", "go mod download"),
]


def choose_command(files: list[str], configured: str) -> str:
    """インストールのコマンドを決める。何も当てはまらなければ空文字（インストール不要）。"""
    if configured:
        return configured
    return next((command for marker, command in DETECTORS if marker in files), "")


def main(args: argparse.Namespace) -> int:
    config = common.load_config()
    workspace = common.read_json("work/02_create_worktree.json")["path"]
    command = choose_command(os.listdir(workspace) if os.path.isdir(workspace) else [], config.get("setup_command", ""))
    result = {"step": STEP, "command": command}
    if args.dry_run or not command:
        print(f"[dry-run] {STEP}: {command or 'インストールするものはありません'}" if args.dry_run else f"{STEP}: インストールするものはありません")
        common.write_json("work/03_setup_project.json", result)
        return common.EXIT_OK
    completed = subprocess.run(shlex.split(command), cwd=workspace, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=1800)
    common.log(STEP, completed.stdout[-2000:] + completed.stderr[-2000:])
    if completed.returncode != 0:
        raise common.UserError(f"「{command}」が失敗しました。", "logs/ の今日のログで詳しい内容を確認してください。")
    common.write_json("work/03_setup_project.json", result)
    print(f"{STEP}: {command} が終わりました")
    return common.EXIT_OK


if __name__ == "__main__":
    common.run(STEP, main, common.build_parser(__doc__, "例: python3 03_setup_project.py --dry-run"))
