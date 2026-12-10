"""共通部品 common: 設定の読み込み、JSONの読み書き、ログ、エラー表示、通知、安全機能をまとめる。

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
        f.write(f"{stamp:%H:%M:%S} [{step}] {message}\n")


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


def git(repo: str, *arguments: str, check: bool = True) -> str:
    """git を実行して標準出力を返す。失敗したら、git のメッセージを添えて UserError にする。"""
    try:
        result = subprocess.run(["git", "-C", repo, *arguments], capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=120)
    except FileNotFoundError:
        raise UserError("git が見つかりません。", "Git をインストールしてから実行してください。")
    if check and result.returncode != 0:
        raise UserError(f"git {' '.join(arguments)} が失敗しました: {result.stderr.strip()[:300]}",
                        "表示されたメッセージを確認してください。")
    return result.stdout.strip()


def run_tool(command: list[str], cwd: str) -> str:
    """git 以外のコマンド（gh など）を実行して標準出力を返す。失敗したら UserError にする。"""
    try:
        result = subprocess.run(command, cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                                errors="replace", timeout=300)
    except FileNotFoundError:
        raise UserError(f"{command[0]} が見つかりません。", f"{command[0]} をインストールしてから実行してください。")
    if result.returncode != 0:
        raise UserError(f"{' '.join(command[:3])} が失敗しました: {result.stderr.strip()[:300]}", "表示されたメッセージを確認してください。")
    return result.stdout.strip()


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
        print(f"{e.message}\n→ {e.hint}" if e.hint else e.message, file=sys.stderr)
        log(step, f"user-error code={e.code} {e.message}")
        sys.exit(e.code)
    except Exception:  # 想定外のエラーはログに詳細を残し、画面には短く出す
        detail = traceback.format_exc()
        log(step, "error " + detail.replace("\n", " | "))
        print(f"{step} で予期しないエラーが発生しました。logs/ の今日のログを確認してください。", file=sys.stderr)
        if args.debug:
            print(detail, file=sys.stderr)
        sys.exit(EXIT_ERROR)
    log(step, f"end code={code}")
    sys.exit(code)
