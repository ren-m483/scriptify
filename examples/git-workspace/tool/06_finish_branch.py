#!/usr/bin/env python3
"""L1 06_finish_branch: 作業が終わったブランチを、選んだ方法で片付ける（取り込み・PR・そのまま・破棄）。

どの方法にするかは人が選ぶ（AIや自動では決めない）。取り込み・PR・破棄は元に戻しにくいため、--execute を付けたときだけ実行する。
入力:      work/01_detect_workspace.json、work/04_run_tests.json、--option
出力:      work/06_finish_branch.json
終了コード: 0=成功 / 1=人の確認が必要（テスト未成功、未保存の変更、--execute なし） / 2=エラー
使い方:    python3 06_finish_branch.py --option merge|pr|keep|discard [--dry-run] [--execute] [--debug]
変更する場所: config/settings.json の pr_draft（PRを下書きで作るか。既定 true）
"""
from __future__ import annotations

import argparse

import common

STEP = "06_finish_branch"
OPTIONS = {
    "merge": "元のブランチに取り込み、作業用の場所とブランチを消す",
    "pr": "ブランチを送り、PR を作る（作業用の場所は残す）",
    "keep": "何もしない（あとで続ける）",
    "discard": "作業用の場所とブランチを消す（コミットも消える）",
}


def plan(option: str, detected: dict, tests: dict, dirty: bool, draft: bool) -> tuple[list[list[str]], str]:
    """実行する git / gh のコマンドの一覧と、止める理由（なければ空文字）を返す（何も実行しない）。"""
    branch, base, root, path = detected["branch"] or detected["current_branch"], detected["base_branch"], \
        detected["main_root"], detected["worktree_path"] or detected["repo_root"]
    if option in ("merge", "pr") and tests.get("passed") is not True:
        return [], "テストが成功していません。04_run_tests.py を実行し、成功してから選んでください。"
    if option in ("merge", "discard") and dirty:
        return [], "作業用の場所に保存していない変更があります。コミットするか、不要なら消してから選んでください。"
    if option == "merge":
        return [["git", "-C", root, "switch", base], ["git", "-C", root, "merge", "--no-edit", branch],
                ["git", "-C", root, "worktree", "remove", path], ["git", "-C", root, "branch", "-d", branch]], ""
    if option == "pr":
        create = ["gh", "pr", "create", "--fill", "--base", base, "--head", branch] + (["--draft"] if draft else [])
        return [["git", "-C", path, "push", "-u", "origin", branch], create], ""
    if option == "discard":
        return [["git", "-C", root, "worktree", "remove", "--force", path], ["git", "-C", root, "branch", "-D", branch]], ""
    return [], ""


def main(args: argparse.Namespace) -> int:
    config = common.load_config()
    detected = common.read_json("work/01_detect_workspace.json")
    tests = common.read_json("work/04_run_tests.json")
    path = detected["worktree_path"] or detected["repo_root"]
    dirty = common.git(path, "status", "--porcelain", check=False) != ""
    commands, problem = plan(args.option, detected, tests, dirty, config.get("pr_draft", True))
    if problem:
        print(problem)
        return common.EXIT_REVIEW
    print(f"{STEP}: {OPTIONS[args.option]}")
    for command in commands:
        print("  $ " + " ".join(command))
    if not commands:
        return common.EXIT_OK
    if args.dry_run:
        print(f"[dry-run] {STEP}: 上のコマンドは実行していません")
        return common.EXIT_OK
    if not common.confirm_execute(args, OPTIONS[args.option]):
        return common.EXIT_REVIEW
    if args.execute:
        for command in commands:
            tool, rest = command[0], command[1:]
            if tool == "git":
                common.git(rest[1], *rest[2:])
            else:
                common.run_tool(command, cwd=path)
        common.write_json("work/06_finish_branch.json", {"step": STEP, "option": args.option, "commands": commands})
        print(f"{STEP}: 完了しました")
    return common.EXIT_OK


if __name__ == "__main__":
    parser = common.build_parser(__doc__, "例:\n  python3 06_finish_branch.py --option pr\n  python3 06_finish_branch.py --option pr --execute")
    parser.add_argument("--option", required=True, choices=sorted(OPTIONS), help="片付け方（merge / pr / keep / discard）")
    common.run(STEP, main, parser)
