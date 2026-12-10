#!/usr/bin/env python3
"""L1 04_run_tests: 作業用の場所でテストを実行し、始める前の状態に問題がないかを記録する。

入力:      work/02_create_worktree.json
出力:      work/04_run_tests.json（command, passed, tail）
終了コード: 0=成功 / 1=人の確認が必要（テストが失敗した、テストの実行方法が分からない） / 2=エラー
使い方:    python3 04_run_tests.py [--dry-run] [--debug]
変更する場所: config/settings.json の test_command（空なら、置いてあるファイルから自動で決める）
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess

import common

STEP = "04_run_tests"
TAIL_LINES = 15


def choose_command(files: list[str], package_json: dict, configured: str) -> str:
    """テストのコマンドを決める。分からなければ空文字。"""
    if configured:
        return configured
    if "test" in package_json.get("scripts", {}):
        return "npm test"
    if "Cargo.toml" in files:
        return "cargo test"
    if "go.mod" in files:
        return "go test ./..."
    if {"pytest.ini", "pyproject.toml", "setup.cfg", "tests"} & set(files):
        return "python3 -m pytest -q"
    return ""


def main(args: argparse.Namespace) -> int:
    config = common.load_config()
    workspace = common.read_json("work/02_create_worktree.json")["path"]
    files = os.listdir(workspace) if os.path.isdir(workspace) else []
    package_path = os.path.join(workspace, "package.json")
    package = json.loads(open(package_path, encoding="utf-8").read()) if os.path.isfile(package_path) else {}
    command = choose_command(files, package, config.get("test_command", ""))
    if not command:
        print("テストの実行方法が分かりませんでした。")
        print("→ config/settings.json の test_command に、テストのコマンドを書いてください（例: python3 -m unittest）。")
        return common.EXIT_REVIEW
    if args.dry_run:
        print(f"[dry-run] {STEP}: {workspace} で「{command}」を実行します")
        common.write_json("work/04_run_tests.json", {"step": STEP, "command": command, "passed": None, "tail": ""})
        return common.EXIT_OK
    completed = subprocess.run(shlex.split(command), cwd=workspace, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=1800)
    tail = "\n".join((completed.stdout + completed.stderr).strip().splitlines()[-TAIL_LINES:])
    passed = completed.returncode == 0
    common.write_json("work/04_run_tests.json", {"step": STEP, "command": command, "passed": passed, "tail": tail})
    if not passed:
        print(f"テストが失敗しました（{command}）。最後の部分:\n{tail}")
        print("→ 始める前からの失敗か、内容を確認してください。続けるかどうかは人が決めます。")
        return common.EXIT_REVIEW
    print(f"{STEP}: テストは成功しました（{command}）")
    return common.EXIT_OK


if __name__ == "__main__":
    common.run(STEP, main, common.build_parser(__doc__, "例: python3 04_run_tests.py"))
