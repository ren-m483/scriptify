#!/usr/bin/env python3
"""L2 05_check_notify: 準備の結果をまとめて知らせる。

入力:      work/02_create_worktree.json、work/03_setup_project.json、work/04_run_tests.json
出力:      画面（と config の notify に合わせた通知）
終了コード: 0=成功 / 2=エラー
使い方:    python3 05_check_notify.py [--dry-run] [--debug]
変更する場所: config/settings.json の notify（print か mac）
"""
from __future__ import annotations

import argparse

import common

STEP = "05_check_notify"


def build_message(workspace: dict, setup: dict, tests: dict) -> str:
    test_text = "試し実行のため未実行" if tests["passed"] is None else ("成功" if tests["passed"] else "失敗")
    return (f"作業用の場所: {workspace['path']} / インストール: {setup['command'] or 'なし'} / "
            f"テスト（{tests['command']}）: {test_text}")


def main(args: argparse.Namespace) -> int:
    config = common.load_config()
    message = build_message(common.read_json("work/02_create_worktree.json"),
                            common.read_json("work/03_setup_project.json"),
                            common.read_json("work/04_run_tests.json"))
    if args.dry_run:  # 試し実行では通知センターに出さず、画面にだけ出す
        print(f"[dry-run] {STEP}: {message}")
        return common.EXIT_OK
    common.notify(config, message)
    return common.EXIT_OK


if __name__ == "__main__":
    common.run(STEP, main, common.build_parser(__doc__, "例: python3 05_check_notify.py"))
