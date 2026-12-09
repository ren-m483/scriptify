#!/usr/bin/env python3
"""scaffold_layers: L0〜L4の多層構造スクリプトの骨組みを、コーディング規約どおりに生成する。

使い方:
  python3 scaffold_layers.py --name telework-mail \\
      --steps build_mail,draft_outlook:os,check_notify --os win,mac --out ./telework-mail

工程名のルール:
  - 実行順にカンマ区切りで並べる。英小文字・数字・アンダースコアで「動詞_対象」（例: build_mail）
  - OS別の実装が必要な工程（アプリ操作など）は末尾に :os を付ける → _win.ps1 / _mac.applescript を生成
  - check で始まる工程は L2（チェック・通知）として生成する
既存のファイルは上書きしない（--force を付けたときだけ上書きする）。
"""
import argparse
import json
import re
import sys
from pathlib import Path

STEP_NAME = re.compile(r"^[a-z][a-z0-9]*(_[a-z0-9]+)+$")

# ---------------------------------------------------------------- templates
# 置き換え用の目印は @@KEY@@（PowerShellの $ や Python の {} と衝突しないため）

COMMON_PY = '''"""共通部品 common: 設定の読み込み、JSONの読み書き、ログ、エラー表示、通知、安全機能をまとめる。

各部品はここを使い、同じ処理を書き直さない（コーディング規約 R14）。
  - confirm_execute: 元に戻せない操作を --execute のときだけ許可する（規約 R8）
  - already_done / mark_done: 同じ日に2回実行しても壊れないようにする（規約 R9）
  - now: 設定のタイムゾーンで現在時刻を返す（規約 R13）
終了コード: 0=成功 / 1=人の確認が必要 / 2=エラー
"""
from __future__ import annotations

import argparse
import datetime
import json
import platform
import subprocess
import sys
import traceback
from pathlib import Path
from typing import Any, Callable

BASE = Path(__file__).resolve().parent
EXIT_OK, EXIT_REVIEW, EXIT_ERROR = 0, 1, 2
DEFAULT_TIMEZONE = "Asia/Tokyo"
STATE_FILE = "work/state.json"


class UserError(Exception):
    """利用者が直せる問題。message に「何が起きたか」、hint に「どうすればよいか・どこを直すか」を入れる。"""

    def __init__(self, message: str, hint: str = "", code: int = EXIT_ERROR):
        super().__init__(message)
        self.message, self.hint, self.code = message, hint, code


def _settings_or_empty() -> dict[str, Any]:
    """ログや時刻のために設定を読む。読めなくてもエラーにしない（エラー表示は load_config の役割）。"""
    try:
        return json.loads((BASE / "config" / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def timezone_info() -> datetime.tzinfo:
    """設定の timezone を返す。Windows版Pythonはタイムゾーンのデータを持たないため、Asia/Tokyo は UTC+9 で代用する。"""
    name = _settings_or_empty().get("timezone", DEFAULT_TIMEZONE)
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    except Exception:  # ZoneInfoNotFoundError など。データがない環境でも東京時間だけは確実に扱う
        if name == DEFAULT_TIMEZONE:
            return datetime.timezone(datetime.timedelta(hours=9), "JST")
        raise UserError(
            f"タイムゾーン {name} のデータがこのPCにありません。",
            "config/settings.json の timezone を Asia/Tokyo にするか、pip install tzdata を実行してください。",
        )


def now() -> datetime.datetime:
    """設定のタイムゾーンでの現在時刻。"""
    return datetime.datetime.now(timezone_info())


def log(step: str, message: str) -> None:
    """logs/YYYYMMDD.log に1行追記する。"""
    log_dir = BASE / "logs"
    log_dir.mkdir(exist_ok=True)
    try:
        stamp = now()
    except UserError:  # タイムゾーンの設定ミスでログまで書けなくなるのを防ぐ
        stamp = datetime.datetime.now()
    with open(log_dir / f"{stamp:%Y%m%d}.log", "a", encoding="utf-8") as f:
        f.write(f"{stamp:%H:%M:%S} [{step}] {message}\\n")


def load_config(required: list[str] | None = None) -> dict[str, Any]:
    """config/settings.json を読み、必須キーの不足をまとめて知らせる（規約 U3）。"""
    path = BASE / "config" / "settings.json"
    if not path.exists():
        raise UserError("設定ファイルが見つかりません。", f"{path} を作成してください（config/README.md に例があります）。")
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise UserError("設定ファイルの書き方に誤りがあります。", f"{path} の {e.lineno} 行目付近を確認してください。")
    missing = [key for key in (required or []) if config.get(key) in (None, "", [])]
    if missing:
        raise UserError(
            "設定が足りません: " + ", ".join(missing),
            "config/settings.json に値を入れてください。各項目の意味は config/README.md にあります。",
        )
    return config


def read_json(relative_path: str) -> Any:
    path = BASE / relative_path
    if not path.exists():
        raise UserError(f"{relative_path} がありません。", "前の工程が成功しているか確認し、run_all.py から実行し直してください。")
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(relative_path: str, data: Any) -> None:
    path = BASE / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def already_done(key: str) -> bool:
    """今日すでに key の処理を終えていれば True（規約 R9）。"""
    path = BASE / STATE_FILE
    if not path.exists():
        return False
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return False
    return state.get(key) == now().date().isoformat()


def mark_done(key: str) -> None:
    """今日 key の処理を終えたことを記録する。"""
    path = BASE / STATE_FILE
    try:
        state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except ValueError:
        state = {}
    state[key] = now().date().isoformat()
    write_json(STATE_FILE, state)


def confirm_execute(args: argparse.Namespace, action: str) -> bool:
    """--execute が付いているときだけ True。付いていなければ何もしないことを伝える（規約 R8）。"""
    if getattr(args, "execute", False):
        return True
    print(f"[確認モード] {action} は行いませんでした。")
    print("→ 実行するには --execute を付けてください（例: python3 run_all.py --execute）")
    return False


def notify(config: dict[str, Any], message: str) -> None:
    """config の notify に合わせて通知する。print / mac。"""
    title = config.get("notify_title", "scriptify")
    if config.get("notify") == "mac" and platform.system() == "Darwin":
        script = f"display notification {json.dumps(message)} with title {json.dumps(title)}"
        subprocess.run(["osascript", "-e", script], check=False, timeout=10)
    print(f"【{title}】{message}")


def build_parser(description: str, examples: str = "") -> argparse.ArgumentParser:
    """全部品で共通の引数（--dry-run / --execute / --rerun / --debug）を持つパーサーを作る（規約 R7, R8, R9, U4）。"""
    parser = argparse.ArgumentParser(
        description=description,
        epilog=examples,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--dry-run", action="store_true", help="外部への操作をせず、何をするかだけ表示する")
    parser.add_argument("--execute", action="store_true", help="送信・削除など元に戻せない操作も実行する")
    parser.add_argument("--rerun", action="store_true", help="今日すでに終えた処理もやり直す")
    parser.add_argument("--debug", action="store_true", help="エラーの詳しい情報も画面に表示する")
    return parser


def make_output_safe() -> None:
    """表示できない文字があっても止まらないようにする（日本語Windowsの cp932 など。規約 R2）。"""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")


def run(step: str, main: Callable[[argparse.Namespace], int], parser: argparse.ArgumentParser) -> None:
    """部品の main を実行し、終了コードとエラー表示を規約どおりにそろえる（規約 R6, U1, U2）。"""
    make_output_safe()
    args = parser.parse_args()
    try:
        code = main(args)
    except UserError as e:
        print(f"{e.message}\\n→ {e.hint}" if e.hint else e.message, file=sys.stderr)
        log(step, f"user-error code={e.code} {e.message}")
        sys.exit(e.code)
    except Exception:  # 想定外のエラーはログに詳細を残し、画面には短く出す
        detail = traceback.format_exc()
        log(step, "error " + detail.replace("\\n", " | "))
        print(f"{step} で予期しないエラーが発生しました。logs/ の今日のログを確認してください。", file=sys.stderr)
        if args.debug:
            print(detail, file=sys.stderr)
        sys.exit(EXIT_ERROR)
    log(step, f"end code={code}")
    sys.exit(code)
'''

PY_PART = '''#!/usr/bin/env python3
"""L1 @@STEP@@: TODO(scriptify): 役割を1文で書く。

入力:      @@INPUT@@
出力:      @@OUTPUT@@
終了コード: 0=成功 / 2=エラー
使い方:    python3 @@STEP@@.py [--dry-run] [--debug]
変更する場所: TODO(scriptify): 利用者が直す設定キーを書く（例: config/settings.json の mail_to）
"""
from __future__ import annotations

import argparse

import common

STEP = "@@STEP@@"
REQUIRED_KEYS: list[str] = []  # TODO(scriptify): この部品に必須の設定キーを並べる


def build_result(config: dict) -> dict:
    """入力から出力データを組み立てる。ファイルやアプリを触らない純粋な関数にする（規約 6）。"""
    # TODO(scriptify): 処理を実装する
    return {"step": STEP}


def main(args: argparse.Namespace) -> int:
    config = common.load_config(REQUIRED_KEYS)
    result = build_result(config)
    if args.dry_run:
        print(f"[dry-run] {STEP}: @@OUTPUT@@ に次の内容を書きます: {result}")
        return common.EXIT_OK
    common.write_json("@@OUTPUT@@", result)
    print(f"{STEP}: 完了しました（@@OUTPUT@@）")
    return common.EXIT_OK


if __name__ == "__main__":
    common.run(STEP, main, common.build_parser(__doc__, "例: python3 @@STEP@@.py --dry-run"))
'''

PY_CHECK = '''#!/usr/bin/env python3
"""L2 @@STEP@@: 前の工程の出力をルールでチェックし、問題がなければ利用者に通知する。

入力:      @@INPUT@@
出力:      なし（通知）
終了コード: 0=問題なし・通知済み / 1=人の確認が必要 / 2=エラー
使い方:    python3 @@STEP@@.py [--dry-run] [--debug]
変更する場所: 通知方法は config/settings.json の notify / notify_title
"""
from __future__ import annotations

import argparse

import common

STEP = "@@STEP@@"


def find_problems(data: dict) -> list[str]:
    """問題点を、利用者がそのまま読める文で返す。問題がなければ空のリスト。"""
    problems: list[str] = []
    if not data:
        problems.append("前の工程の出力が空です。")
    # TODO(scriptify): チェックを追加する（空欄、未置換の {{ }}、宛先の形式、日付が今日か など）
    return problems


def main(args: argparse.Namespace) -> int:
    if args.dry_run:
        print(f"[dry-run] {STEP}: @@INPUT@@ をチェックして通知します")
        return common.EXIT_OK
    config = common.load_config()
    problems = find_problems(common.read_json("@@INPUT@@"))
    if problems:
        print("確認が必要な点があります:\\n- " + "\\n- ".join(problems))
        print("→ @@INPUT@@ の内容と config/ の設定を確認してください。")
        return common.EXIT_REVIEW
    common.notify(config, "TODO(scriptify): 完了の文面（何ができたか＋次にすること）")
    return common.EXIT_OK


if __name__ == "__main__":
    common.run(STEP, main, common.build_parser(__doc__, "例: python3 @@STEP@@.py"))
'''

PS1_PART = '''<#
.SYNOPSIS
  L1 @@STEP@@ (Windows): TODO(scriptify): 役割を1文で書く。
.DESCRIPTION
  入力:      @@INPUT@@
  出力:      TODO(scriptify): 出力（例: Outlookの下書き）
  終了コード: 0=成功 / 2=エラー
  使い方:    powershell -ExecutionPolicy Bypass -File @@STEP@@_win.ps1 [-DryRun] [-Execute]
.EXAMPLE
  .\\@@STEP@@_win.ps1 -DryRun
#>
param([switch]$DryRun, [switch]$Execute)
$ErrorActionPreference = "Stop"
# 日本語の出力を run_all.py が UTF-8 として読めるようにする（規約 R2）
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8

function Get-InputData {
    $path = Join-Path $PSScriptRoot "@@INPUT_WIN@@"
    if (-not (Test-Path $path)) {
        throw "入力ファイルがありません: $path`n→ 前の工程が成功しているか確認し、run_all.py から実行し直してください。"
    }
    return Get-Content $path -Raw -Encoding UTF8 | ConvertFrom-Json
}

try {
    # 試し実行では前の工程の出力ファイルができていないので、読む前に終える
    if ($DryRun) { Write-Output "[dry-run] @@STEP@@: 外部操作は行いません"; exit 0 }
    $inputData = Get-InputData
    # TODO(scriptify): 処理を実装する（例: $outlook = New-Object -ComObject Outlook.Application）
    # 送信・削除など元に戻せない操作は if ($Execute) { ... } の中にだけ書く（規約 R8）
    Write-Output "@@STEP@@: 完了しました"
    exit 0
} catch {
    # Write-Error は "Stop" の設定ではそれ自体が例外になり、終了コードが 1 になってしまうため使わない（規約 R6）
    [Console]::Error.WriteLine("@@STEP@@ でエラーが発生しました: $($_.Exception.Message)")
    exit 2
}
'''

APPLESCRIPT_PART = '''-- L1 @@STEP@@ (macOS): TODO(scriptify): 役割を1文で書く。
-- 入力:      @@INPUT@@
-- 出力:      TODO(scriptify): 出力（例: Outlookの下書き）
-- 終了コード: 0=成功 / 2=エラー（osascript はエラー時に 1 を返すが、run_all.py が 2 として扱う）
--            人の確認が必要なときは、"REVIEW: 確認してほしい内容" で始まる文字列を返す（run_all.py が 1 として扱う）
-- 使い方:    osascript @@STEP@@_mac.applescript [--dry-run] [--execute]
on run argv
	set isDryRun to (argv contains "--dry-run")
	set isExecute to (argv contains "--execute")
	if isDryRun then return "[dry-run] @@STEP@@: 外部操作は行いません"
	-- TODO(scriptify): 処理を実装する（例: tell application "Microsoft Outlook" ...）
	if isExecute then
		-- 送信・削除など元に戻せない操作はここにだけ書く（規約 R8）
	else
		return "[確認モード] @@STEP@@: 元に戻せない操作は行いませんでした。→ 実行するには --execute を付けてください"
	end if
	return "@@STEP@@: 完了しました"
end run
'''

RUN_ALL = '''#!/usr/bin/env python3
"""L3 run_all: 工程を順に実行する。処理そのものはここに書かない。

入力:      各工程の入力（config/ と work/）
出力:      各工程の出力、logs/YYYYMMDD.log
終了コード: 最初に 0 以外を返した工程の終了コード（0=成功 / 1=人の確認が必要 / 2=エラー）
使い方:    python3 run_all.py [--dry-run] [--execute] [--from N] [--rerun] [--debug]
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
STEPS: list[tuple[str, str, bool]] = @@STEPS@@  # (番号, 名前, OS別か)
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
        return [sys.executable, str(common.BASE / f"{stem}.py")] + [f"--{flag}" for flag in flags]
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
    parser = common.build_parser(__doc__, "例:\\n  python3 run_all.py --dry-run\\n  python3 run_all.py --from 02")
    parser.add_argument("--from", dest="start", type=int, default=1, help="この番号の工程から再開する（例: 2 または 02）")
    common.run(STEP, main, parser)
'''

PY_TEST = '''"""@@STEP@@ のテスト。 python3 -m unittest discover -s tests"""
import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("part", ROOT / "@@STEP@@.py")
part = importlib.util.module_from_spec(spec)
spec.loader.exec_module(part)


class Test@@CLASS@@(unittest.TestCase):
    def test_normal_input(self):
        # TODO(scriptify): 正常な入力で期待どおりの結果になることを確かめる
        self.assertTrue(callable(getattr(part, "@@FUNC@@")))

    def test_invalid_input(self):
        # TODO(scriptify): 異常な入力で、分かりやすいエラーか問題点が返ることを確かめる
        pass


if __name__ == "__main__":
    unittest.main()
'''

REGISTER_WIN = r'''<#
.SYNOPSIS
  L4 @@NAME@@ の定期実行を Windows タスクスケジューラに登録する。
.DESCRIPTION
  入力:      config/settings.json の run_at_hhmm（時刻）と run_on_weekdays（1=月曜〜7=日曜）
  出力:      タスクスケジューラのタスク「@@NAME@@」
  終了コード: 0=成功 / 2=エラー
  使い方:    powershell -ExecutionPolicy Bypass -File scheduler\register_win.ps1 [-DryRun] [-Execute]
  Python の場所とこのフォルダの場所は登録時に調べて書き込む。フォルダを移動したら登録し直す。
  Outlook などの画面を使う操作のため、ログオン中だけ実行する設定で登録する。
.EXAMPLE
  .\register_win.ps1 -DryRun     # 登録内容の確認だけ
  .\register_win.ps1             # 登録（--execute なし＝下書きまで）
  .\register_win.ps1 -Execute    # 送信なども行う設定で登録
  解除: .\unregister_win.ps1
#>
param([switch]$DryRun, [switch]$Execute)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8

function Find-Python {
    # WindowsApps 配下の python.exe は Microsoft Store を開くだけの入口なので使わない
    foreach ($name in @("py.exe", "python.exe")) {
        $found = Get-Command $name -ErrorAction SilentlyContinue |
            Where-Object { $_.Source -notlike "*\WindowsApps\*" } |
            Select-Object -First 1
        if ($found) { return $found.Source }
    }
    return $null
}

try {
    $root = Split-Path $PSScriptRoot -Parent
    $settings = Get-Content (Join-Path $root "config\settings.json") -Raw -Encoding UTF8 | ConvertFrom-Json
    $time = if ($settings.run_at_hhmm) { [string]$settings.run_at_hhmm } else { "08:30" }
    if ($time -notmatch '^([01]\d|2[0-3]):[0-5]\d$') {
        throw "config/settings.json の run_at_hhmm（$time）は 08:30 のように HH:MM で書いてください。"
    }
    $dayNames = @{ 1 = "Monday"; 2 = "Tuesday"; 3 = "Wednesday"; 4 = "Thursday"; 5 = "Friday"; 6 = "Saturday"; 7 = "Sunday" }
    $weekdays = if ($settings.run_on_weekdays) { @($settings.run_on_weekdays) } else { @(1, 2, 3, 4, 5) }
    $days = @($weekdays | ForEach-Object { $dayNames[[int]$_] })

    $python = Find-Python
    if (-not $python) {
        throw "Python が見つかりません。python.org から Python をインストールしてから、もう一度実行してください。"
    }
    # タスクスケジューラはタスクごとの環境変数を設定できないため、-X utf8 で UTF-8 モードにする（規約 R2）
    $arguments = "-X utf8 `"$root\run_all.py`""
    if ((Split-Path $python -Leaf) -eq "py.exe") { $arguments = "-3 $arguments" }
    if ($Execute) { $arguments = "$arguments --execute" }

    Write-Output "タスク名: @@NAME@@"
    Write-Output "時刻: $time / 曜日: $($days -join ', ')"
    Write-Output "実行内容: $python $arguments"
    if ($DryRun) { Write-Output "[dry-run] 登録は行いません"; exit 0 }

    $action = New-ScheduledTaskAction -Execute $python -Argument $arguments -WorkingDirectory $root
    $trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek $days -At $time
    $principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive
    Register-ScheduledTask -TaskName "@@NAME@@" -Action $action -Trigger $trigger -Principal $principal `
        -Description "scriptify: @@NAME@@" -Force | Out-Null
    Write-Output "登録しました。フォルダを移動したときは、もう一度このスクリプトを実行してください。"
    exit 0
} catch {
    [Console]::Error.WriteLine("定期実行の登録に失敗しました: $($_.Exception.Message)")
    exit 2
}
'''

UNREGISTER_WIN = r'''<#
.SYNOPSIS
  L4 @@NAME@@ の定期実行を Windows タスクスケジューラから解除する。
.DESCRIPTION
  入力:      なし
  出力:      タスク「@@NAME@@」の削除
  終了コード: 0=成功（登録がない場合も含む） / 2=エラー
  使い方:    powershell -ExecutionPolicy Bypass -File scheduler\unregister_win.ps1 [-DryRun]
#>
param([switch]$DryRun)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
try {
    $task = Get-ScheduledTask -TaskName "@@NAME@@" -ErrorAction SilentlyContinue
    if (-not $task) { Write-Output "@@NAME@@ は登録されていません。"; exit 0 }
    if ($DryRun) { Write-Output "[dry-run] @@NAME@@ の登録を解除します（実際には解除しません）"; exit 0 }
    Unregister-ScheduledTask -TaskName "@@NAME@@" -Confirm:$false
    Write-Output "@@NAME@@ の定期実行を解除しました。"
    exit 0
} catch {
    [Console]::Error.WriteLine("解除に失敗しました: $($_.Exception.Message)")
    exit 2
}
'''

REGISTER_MAC = '''#!/usr/bin/env python3
"""L4 register_mac: macOS の launchd に定期実行を登録する（--unregister で解除）。

入力:      config/settings.json の name, run_at_hhmm（時刻）, run_on_weekdays（1=月曜〜7=日曜）
出力:      ~/Library/LaunchAgents/com.user.<name>.plist
終了コード: 0=成功 / 2=エラー
使い方:    python3 scheduler/register_mac.py [--dry-run] [--execute] [--unregister]
変更する場所: 時刻と曜日は config/settings.json。変えたら登録し直す
Python とこのフォルダの場所は登録時に書き込む。フォルダを移動したら登録し直す。
"""
from __future__ import annotations

import argparse
import os
import platform
import plistlib
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import common  # noqa: E402  ツールのフォルダを検索パスに入れてから読み込む

STEP = "register_mac"
LAUNCHD_SUNDAY = 0  # launchd の曜日は 0=日曜、1=月曜〜6=土曜


def parse_time(value: str) -> tuple[int, int]:
    if not re.fullmatch(r"([01]\\d|2[0-3]):[0-5]\\d", value):
        raise common.UserError(
            f"run_at_hhmm（{value}）の書き方が正しくありません。",
            "config/settings.json の run_at_hhmm を 08:30 のように HH:MM で書いてください。",
        )
    hour, minute = value.split(":")
    return int(hour), int(minute)


def build_plist(config: dict, should_execute: bool) -> dict:
    hour, minute = parse_time(str(config.get("run_at_hhmm", "08:30")))
    weekdays = [int(day) % 7 for day in config.get("run_on_weekdays", [1, 2, 3, 4, 5])]  # 7（日曜）→ 0
    program = [sys.executable, str(ROOT / "run_all.py")] + (["--execute"] if should_execute else [])
    return {
        "Label": f"com.user.{config['name']}",
        "ProgramArguments": program,
        "WorkingDirectory": str(ROOT),
        "StartCalendarInterval": [{"Weekday": day, "Hour": hour, "Minute": minute} for day in weekdays],
        "StandardErrorPath": str(ROOT / "logs" / "launchd-error.log"),
    }


def launchctl(*arguments: str, check: bool) -> None:
    subprocess.run(["launchctl", *arguments], check=check, capture_output=True, timeout=30)


def main(args: argparse.Namespace) -> int:
    config = common.load_config(["name"])
    label = f"com.user.{config['name']}"
    plist_path = Path.home() / "Library" / "LaunchAgents" / f"{label}.plist"
    domain = f"gui/{os.getuid()}" if hasattr(os, "getuid") else ""

    if args.unregister:
        if args.dry_run:
            print(f"[dry-run] {plist_path} の登録を解除します（実際には解除しません）")
            return common.EXIT_OK
        launchctl("bootout", domain, str(plist_path), check=False)
        if plist_path.exists():
            plist_path.unlink()
        print(f"{label} の定期実行を解除しました。")
        return common.EXIT_OK

    content = plistlib.dumps(build_plist(config, args.execute)).decode("utf-8")
    if args.dry_run:
        print(f"[dry-run] {plist_path} に次の内容を書いて登録します（実際には登録しません）")
        print(content)
        return common.EXIT_OK
    if platform.system() != "Darwin":
        raise common.UserError("このスクリプトは macOS 専用です。", "Windows では scheduler/register_win.ps1 を使ってください。")
    plist_path.parent.mkdir(parents=True, exist_ok=True)
    plist_path.write_text(content, encoding="utf-8")
    launchctl("bootout", domain, str(plist_path), check=False)  # 登録し直しのために古い登録を外す
    launchctl("bootstrap", domain, str(plist_path), check=True)
    print(f"登録しました: {label}（{config.get('run_at_hhmm', '08:30')}）")
    print("フォルダを移動したときは、もう一度このスクリプトを実行してください。")
    return common.EXIT_OK


if __name__ == "__main__":
    parser = common.build_parser(__doc__, "例:\\n  python3 scheduler/register_mac.py --dry-run\\n  python3 scheduler/register_mac.py --unregister")
    parser.add_argument("--unregister", action="store_true", help="登録を解除する")
    common.run(STEP, main, parser)
'''

CONFIG_README = '''# 設定（L0）

利用者が直すのはこのフォルダだけです。コードを変更する必要はありません。

## settings.json

| キー | 説明 | 例 | 既定値 |
|---|---|---|---|
| name | このツールの名前 | "@@NAME@@" | |
| notify | 通知の方法。print（画面に表示）/ mac（macOSの通知センター） | "print" | "print" |
| notify_title | 通知のタイトル | "@@NAME@@" | "scriptify" |
| timezone | 日付と時刻の基準になるタイムゾーン | "Asia/Tokyo" | "Asia/Tokyo" |
| run_at_hhmm | 定期実行の時刻（scheduler/ の登録で使う） | "08:30" | "08:30" |
| run_on_weekdays | 定期実行する曜日（1=月曜〜7=日曜） | [1, 2, 3, 4, 5] | [1, 2, 3, 4, 5] |
| TODO(scriptify) | 部品で使うキーを追加したら、ここに説明・例・既定値を書く | | |

## templates/

文面などの素材を置きます。差し込む場所は {{date}} のように書きます。
'''

README = '''# @@NAME@@

scriptify で生成した多層構造スクリプトです。

## 使い方

```bash
python3 run_all.py --dry-run   # まず外部操作なしで流れを確認
python3 run_all.py             # 実行
python3 run_all.py --from 02   # 02 から再開
```

| 終了コード | 意味 | すること |
|---|---|---|
| 0 | 成功 | 表示どおりに次の作業をする |
| 1 | 人の確認が必要 | 表示された点を確認し、config/ を直して再実行 |
| 2 | エラー | logs/ の今日のログを確認 |

## 構成

| 層 | ファイル | 役割 |
|---|---|---|
| L0 | config/ | 設定と素材（説明は config/README.md） |
| 共通 | common.py | 設定の読み込み・ログ・エラー表示・通知 |
@@ROWS@@| L3 | run_all.py | 上の工程を順に実行 |
| L4 | scheduler/ | 定期実行の登録・解除（時刻と曜日は config/settings.json） |

## 定期実行

```bash
# Windows（確認だけ → 登録 → 解除）
powershell -ExecutionPolicy Bypass -File scheduler\\register_win.ps1 -DryRun
powershell -ExecutionPolicy Bypass -File scheduler\\register_win.ps1
powershell -ExecutionPolicy Bypass -File scheduler\\unregister_win.ps1
# macOS
python3 scheduler/register_mac.py --dry-run
python3 scheduler/register_mac.py
python3 scheduler/register_mac.py --unregister
```

既定では `--execute` なし（送信などは行わない）で登録します。送信まで自動にする場合だけ `-Execute` / `--execute` を付けて登録してください。
フォルダを移動したときは、もう一度登録してください。

## 必要な環境

- Python 3.9 以上
- TODO(scriptify): 必要なアプリとバージョン（例: Outlook デスクトップ版）

## 開発者向け

```bash
python3 -m unittest discover -s tests          # テスト
python3 <scriptify>/check_conventions.py .     # 規約チェック
```
'''


def render(template: str, **values: str) -> str:
    for key, value in values.items():
        template = template.replace(f"@@{key}@@", value)
    return template


def write(path: Path, text: str, force: bool, created: list) -> None:
    if path.exists() and not force:
        print(f"スキップ（既にあります）: {path}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    # Windows PowerShell 5.1 は BOM のないファイルを Shift_JIS として読むため、.ps1 だけ BOM 付きにする（規約 R2）
    encoding = "utf-8-sig" if path.suffix == ".ps1" else "utf-8"
    path.write_text(text, encoding=encoding)
    created.append(path)


def parse_steps(raw_steps: str) -> list[tuple[str, str, bool]]:
    steps, errors = [], []
    for index, raw in enumerate([s.strip() for s in raw_steps.split(",") if s.strip()], 1):
        name, _, flag = raw.partition(":")
        if not STEP_NAME.match(name):
            errors.append(f"工程名 '{name}' は「動詞_対象」の英小文字にしてください（例: build_mail）")
        if flag not in ("", "os"):
            errors.append(f"工程 '{raw}' の指定 ':{flag}' は使えません（使えるのは :os だけです）")
        steps.append((f"{index:02d}", name, flag == "os"))
    if not steps:
        errors.append("--steps に工程を1つ以上指定してください")
    if errors:
        sys.exit("\n".join(errors))
    return steps


def main() -> int:
    for stream in (sys.stdout, sys.stderr):  # 日本語を表示できない環境（英語版Windowsなど）でも止まらないようにする
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--name", required=True, help="ツールの名前（英小文字とハイフン。例: telework-mail）")
    parser.add_argument("--steps", required=True, help="工程を実行順にカンマ区切り。OS別は name:os")
    parser.add_argument("--os", default="win,mac", help="OS別工程で作る版（win,mac）")
    parser.add_argument("--out", required=True, help="出力先フォルダ")
    parser.add_argument("--force", action="store_true", help="既存ファイルを上書きする")
    args = parser.parse_args()

    if not re.fullmatch(r"[a-z][a-z0-9-]*", args.name):
        sys.exit("--name は英小文字・数字・ハイフンにしてください（例: telework-mail）")
    steps = parse_steps(args.steps)
    out = Path(args.out).resolve()
    oses = {o.strip() for o in args.os.split(",") if o.strip()}
    created: list[Path] = []
    rows = ""
    previous_output = "config/settings.json"

    for number, name, is_os_specific in steps:
        stem = f"{number}_{name}"
        layer = "L2" if name.startswith("check") else "L1"
        output = f"work/{stem}.json"
        values = dict(STEP=stem, INPUT=previous_output, INPUT_WIN=previous_output.replace("/", "\\"), OUTPUT=output)
        if is_os_specific:
            if "win" in oses:
                write(out / f"{stem}_win.ps1", render(PS1_PART, **values), args.force, created)
            if "mac" in oses:
                write(out / f"{stem}_mac.applescript", render(APPLESCRIPT_PART, **values), args.force, created)
            rows += f"| {layer} | {stem}_win.ps1 / _mac.applescript | TODO(scriptify): 役割 |\n"
            continue
        template, function = (PY_CHECK, "find_problems") if layer == "L2" else (PY_PART, "build_result")
        write(out / f"{stem}.py", render(template, **values), args.force, created)
        class_name = "".join(part.capitalize() for part in name.split("_"))
        write(out / "tests" / f"test_{stem}.py", render(PY_TEST, STEP=stem, CLASS=class_name, FUNC=function), args.force, created)
        rows += f"| {layer} | {stem}.py | TODO(scriptify): 役割 |\n"
        if layer == "L1":
            previous_output = output

    settings = {
        "name": args.name,
        "notify": "print",
        "notify_title": args.name,
        "timezone": "Asia/Tokyo",
        "run_at_hhmm": "08:30",
        "run_on_weekdays": [1, 2, 3, 4, 5],
    }
    write(out / "common.py", COMMON_PY, args.force, created)
    write(out / "run_all.py", render(RUN_ALL, STEPS=repr(steps)), args.force, created)
    write(out / "config" / "settings.json", json.dumps(settings, ensure_ascii=False, indent=2) + "\n", args.force, created)
    write(out / "config" / "README.md", render(CONFIG_README, NAME=args.name), args.force, created)
    write(out / "config" / "templates" / ".gitkeep", "", args.force, created)
    write(out / "scheduler" / "register_win.ps1", render(REGISTER_WIN, NAME=args.name), args.force, created)
    write(out / "scheduler" / "unregister_win.ps1", render(UNREGISTER_WIN, NAME=args.name), args.force, created)
    write(out / "scheduler" / "register_mac.py", REGISTER_MAC, args.force, created)
    write(out / "README.md", render(README, NAME=args.name, ROWS=rows), args.force, created)
    for folder in ("work", "logs"):
        write(out / folder / ".gitkeep", "", args.force, created)

    print(f"{len(created)} 個のファイルを作成しました: {out}")
    print("次に: 各ファイルの TODO(scriptify) を埋め、check_conventions.py で確認してください。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
