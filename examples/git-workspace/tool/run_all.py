#!/usr/bin/env python3
"""L3 run_all: 工程を順に実行する。処理そのものはここに書かない。

入力:      各工程の入力（config/ と work/）
出力:      各工程の出力、logs/YYYYMMDD.log
終了コード: 最初に 0 以外を返した工程の終了コード（0=成功 / 1=人の確認が必要 / 2=エラー）
使い方:    python3 run_all.py --branch feature/login [--repo .] [--dry-run] [--from N] [--debug]
片付け:    python3 06_finish_branch.py --option merge|pr|keep|discard [--execute]（片付け方は人が選ぶため、一括実行には含めない）
"""
from __future__ import annotations

import argparse
import os
import platform
import subprocess
import sys

import common

STEP = "run_all"
# 部品の出力を必ず UTF-8 にする。日本語Windowsでは何もしないと Shift_JIS になり、文字化けや停止の原因になる（規約 R2）
CHILD_ENV = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
STEPS: list[tuple[str, str, bool]] = [('01', 'detect_workspace', False), ('02', 'create_worktree', False), ('03', 'setup_project', False), ('04', 'run_tests', False), ('05', 'check_notify', False)]  # (番号, 名前, OS別か)
TIMEOUT_SECONDS = 300
REVIEW_PREFIX = "REVIEW:"  # AppleScript が「人の確認が必要」を伝えるときの目印
NEXT_ACTION = {
    common.EXIT_REVIEW: "表示された点を確認し、config/ を直してから実行し直してください。",
    common.EXIT_ERROR: "logs/ の今日のログで原因を確認してください。直したら --from で止まった工程から再開できます。",
}


def build_command(number: str, name: str, is_os_specific: bool, args: argparse.Namespace) -> list[str]:
    stem = f"{number}_{name}"
    switches = (("dry-run", args.dry_run), ("execute", args.execute), ("rerun", args.rerun), ("debug", args.debug))
    flags = [flag for flag, is_on in switches if is_on]
    if not is_os_specific:
        command = [sys.executable, str(common.BASE / f"{stem}.py")] + [f"--{flag}" for flag in flags]
        if number == "01":  # 対象のリポジトリとブランチ名は最初の工程だけが受け取り、あとの工程はファイルで受け渡す
            command += ["--repo", args.repo, "--branch", args.branch]
        return command
    if platform.system() == "Windows":
        command = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(common.BASE / f"{stem}_win.ps1")]
        return command + (["-DryRun"] if args.dry_run else []) + (["-Execute"] if args.execute else [])
    if platform.system() == "Darwin":
        command = ["osascript", str(common.BASE / f"{stem}_mac.applescript")]
        return command + [f"--{flag}" for flag in flags if flag in ("dry-run", "execute")]
    raise common.UserError(f"{stem} はこのOS（{platform.system()}）に対応していません。", "Windows か macOS で実行してください。")


def normalize_exit_code(is_applescript: bool, code: int, output: str) -> int:
    """AppleScript は osascript がエラー時に必ず 1 を返すため、0/1/2 の約束にそろえる（規約 R6）。"""
    if not is_applescript:
        return code
    if code != common.EXIT_OK:
        return common.EXIT_ERROR
    return common.EXIT_REVIEW if output.startswith(REVIEW_PREFIX) else common.EXIT_OK


def main(args: argparse.Namespace) -> int:
    numbers = [number for number, _, _ in STEPS]
    if args.start not in [int(number) for number in numbers]:
        raise common.UserError(
            f"工程 {args.start:02d} はありません。指定できる番号: {', '.join(numbers)}",
            f"例: python3 run_all.py --from {numbers[-1]}",
        )
    executed = 0
    for number, name, is_os_specific in STEPS:
        if int(number) < args.start:  # 番号は整数で比べる（"03" < "2" のような文字列比較を避ける）
            continue
        executed += 1
        if args.dry_run and is_os_specific and platform.system() not in ("Windows", "Darwin"):
            # 試し実行では、このOSで動かない工程を飛ばして最後まで流れを確認できるようにする
            print(f"[dry-run] {number}_{name}: このOS（{platform.system()}）では実行しません（Windows・macOS 用）")
            common.log(STEP, f"skip {number}_{name} (dry-run, unsupported OS)")
            continue
        common.log(STEP, f"start {number}_{name}")
        try:
            result = subprocess.run(
                build_command(number, name, is_os_specific, args),
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT_SECONDS,
                env=CHILD_ENV,
            )
        except FileNotFoundError as e:
            raise common.UserError(f"{number}_{name} を実行するプログラムが見つかりません: {e.filename}", "必要なアプリやランタイムが入っているか確認してください。")
        except subprocess.TimeoutExpired:
            raise common.UserError(f"{number}_{name} が {TIMEOUT_SECONDS} 秒で終わりませんでした。", "アプリが応答しているか確認してください。")
        output = (result.stdout + result.stderr).strip()
        if output:
            print(output)
        is_applescript = is_os_specific and platform.system() == "Darwin"
        code = normalize_exit_code(is_applescript, result.returncode, result.stdout.strip())
        common.log(STEP, f"end {number}_{name} code={code}")
        if code != common.EXIT_OK:
            print(f"→ {number}_{name} で止まりました。{NEXT_ACTION.get(code, NEXT_ACTION[common.EXIT_ERROR])}")
            return code
    if executed == 0:  # 何も実行せずに成功扱いにしない
        raise common.UserError("実行した工程がありません。", "--from の番号を確認してください。")
    return common.EXIT_OK


if __name__ == "__main__":
    parser = common.build_parser(__doc__, "例:\n  python3 run_all.py --branch feature/login --dry-run\n  python3 run_all.py --branch feature/login")
    parser.add_argument("--repo", default=".", help="対象のリポジトリ（既定: 今のフォルダ）")
    parser.add_argument("--branch", default="", help="作るブランチの名前（例: feature/login）")
    parser.add_argument("--from", dest="start", type=int, default=1, help="この番号の工程から再開する（例: 2 または 02）")
    common.run(STEP, main, parser)
