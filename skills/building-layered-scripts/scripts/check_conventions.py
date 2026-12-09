#!/usr/bin/env python3
"""check_conventions: scriptify で作ったツールがコーディング規約に沿っているかを自動でチェックする。

使い方:
  python3 check_conventions.py <ツールのフォルダ>            # 通常チェック
  python3 check_conventions.py <ツールのフォルダ> --strict   # 完成前チェック（TODO残りもエラーにする）
  python3 check_conventions.py <ツールのフォルダ> --json     # 結果をJSONで出す

終了コード: 0=エラーなし / 1=エラーあり
規約の本文: references/coding-standards.md（各指摘の [ID] は規約の番号に対応）

誤検知の行を対象外にする: 行末に「# scriptify: ignore[R10]」のように規約番号を書く（複数は ignore[R5,R10]）。
番号のない ignore は受け付けない（何でも黙らせられるのを防ぐため）。
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import guards  # noqa: E402  同じフォルダの判定部品

PART_PY = re.compile(r"^\d{2}_[a-z0-9]+(_[a-z0-9]+)+\.py$")
PART_PS1 = re.compile(r"^\d{2}_[a-z0-9]+(_[a-z0-9]+)+_win\.ps1$")
PART_MAC = re.compile(r"^\d{2}_[a-z0-9]+(_[a-z0-9]+)+_mac\.applescript$")
SPECIAL_PY = {"common.py", "run_all.py"}
HEADER_KEYS = ["入力", "出力", "終了コード", "使い方"]
ABSOLUTE_USER_PATH = re.compile(r"[A-Za-z]:\\\\?Users\\\\?|/Users/[^/\s\"']+/|/home/[^/\s\"']+/")
SECRET = re.compile(r"(password|passwd|api[_-]?key|secret|access[_-]?token)\s*[\"']?\s*[:=]\s*[\"']([^\"']{4,})[\"']", re.I)
ENV_REFERENCE = re.compile(r"^(env:\S+|[A-Z][A-Z0-9_]*)$")  # 環境変数の名前や参照は秘密情報ではない
EXIT_CALL = re.compile(r"(?:sys\.exit|\bexit)\s*\(?\s*(-?\d+)")
PS_EXIT = re.compile(r"\bexit\s+(-?\d+)", re.I)
IGNORE = re.compile(r"scriptify:\s*ignore(\[([^\]]*)\])?")
BOM = b"\xef\xbb\xbf"
COMMENTED_CODE = re.compile(r"^\s*#\s*(import |from \S+ import |def |class |return\b|print\(|if .+:$|for .+:$|\w+\s*=\s*[\w\"'\[{(])")
TODO = "TODO(scriptify)"
MAX_FUNCTION_LINES = 40
MAX_FILE_LINES = 200


@dataclass
class Finding:
    level: str   # error / warning
    rule: str    # 規約の番号
    file: str
    line: int
    message: str


class Checker:
    def __init__(self, root: Path, strict: bool):
        self.root, self.strict = root, strict
        self.findings: list[Finding] = []
        self.lines: dict[Path, list[str]] = {}

    def ignored_rules(self, path: Path, line: int) -> set[str]:
        lines = self.lines.get(path, [])
        if not 0 < line <= len(lines):
            return set()
        match = IGNORE.search(lines[line - 1])
        if not match or not match.group(2):
            return set()
        return {rule.strip() for rule in match.group(2).split(",")}

    def add(self, level: str, rule: str, path: Path, line: int, message: str) -> None:
        if rule in self.ignored_rules(path, line):
            return
        self.findings.append(Finding(level, rule, str(path.relative_to(self.root)), line, message))

    # ---------------------------------------------------------------- per-file checks
    def check_name(self, path: Path) -> None:
        name = path.name
        if path.suffix == ".py" and name not in SPECIAL_PY and not PART_PY.match(name):
            self.add("error", "命名", path, 0, "部品のファイル名は NN_動詞_対象.py にしてください（例: 01_build_mail.py）")
        if path.suffix == ".ps1" and not PART_PS1.match(name):
            self.add("error", "命名", path, 0, "OS別の部品は NN_動詞_対象_win.ps1 にしてください")
        if path.suffix == ".applescript" and not PART_MAC.match(name):
            self.add("error", "命名", path, 0, "OS別の部品は NN_動詞_対象_mac.applescript にしてください")

    def check_header(self, path: Path, text: str) -> None:
        if path.name == "common.py":
            return
        head = "\n".join(text.splitlines()[:25])
        missing = [key for key in HEADER_KEYS if key not in head]
        if path.suffix == ".ps1" and ".SYNOPSIS" not in head:
            missing.insert(0, ".SYNOPSIS")
        if missing:
            self.add("error", "コメント", path, 1, "ファイル先頭の説明に次の項目がありません: " + "、".join(missing))

    def check_dry_run(self, path: Path, text: str) -> None:
        if path.name == "common.py":
            return
        if path.suffix == ".py" and "dry_run" not in text:
            self.add("error", "R7", path, 0, "--dry-run がありません。common.build_parser を使ってください")
        if path.suffix == ".ps1" and "DryRun" not in text:
            self.add("error", "R7", path, 0, "-DryRun スイッチがありません")
        if path.suffix == ".applescript" and "--dry-run" not in text:
            self.add("error", "R7", path, 0, "--dry-run の分岐がありません")

    def check_lines(self, path: Path, text: str) -> None:
        is_python = path.suffix == ".py"
        for number, line in enumerate(text.splitlines(), 1):
            ignore = IGNORE.search(line)
            if ignore and not ignore.group(2):
                self.add("warning", "ignore", path, number, "ignore には規約番号が必要です（例: # scriptify: ignore[R10]）。この行の指摘は無視されません")
            if ABSOLUTE_USER_PATH.search(line):
                self.add("error", "R3", path, number, "利用者のフォルダを直接書いています。BASE からの相対パスか設定にしてください")
            secret = SECRET.search(line)
            if secret and not ENV_REFERENCE.match(secret.group(2)):
                self.add("error", "R10", path, number, "パスワードやキーらしき値が書かれています。環境変数かOSの資格情報ストアから読んでください")
            if path.suffix == ".ps1":
                for code in PS_EXIT.findall(line):
                    if int(code) not in (0, 1, 2):
                        self.add("error", "R6", path, number, f"終了コード {code} は使えません（0=成功 / 1=要確認 / 2=エラー）")
            if TODO in line:
                level = "error" if self.strict else "warning"
                self.add(level, "コメント", path, number, "TODO(scriptify) が残っています")
            if not is_python:
                continue
            if "shell=True" in line:
                self.add("error", "R11", path, number, "shell=True は使わず、引数をリストで渡してください")
            for code in EXIT_CALL.findall(line):
                if int(code) not in (0, 1, 2):
                    self.add("error", "R6", path, number, f"終了コード {code} は使えません（0=成功 / 1=要確認 / 2=エラー）")
            if COMMENTED_CODE.match(line):
                self.add("warning", "コメント", path, number, "コメントアウトしたコードのようです。不要なら削除してください（履歴はGitに残ります）")

    def check_python_structure(self, path: Path, text: str) -> None:
        try:
            tree = ast.parse(text)
        except SyntaxError as e:
            self.add("error", "構文", path, e.lineno or 0, f"Pythonの構文エラー: {e.msg}")
            return
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                length = (node.end_lineno or node.lineno) - node.lineno + 1
                if length > MAX_FUNCTION_LINES:
                    self.add("warning", "リファクタリング", path, node.lineno,
                             f"関数 {node.name} が {length} 行あります（目安 {MAX_FUNCTION_LINES} 行）。小さな関数に分けられないか確認してください")
            if isinstance(node, ast.Call) and self.is_text_io_without_encoding(node):
                self.add("error", "R5", path, node.lineno, 'ファイルの読み書きに encoding="utf-8" を指定してください')
            if isinstance(node, ast.ExceptHandler) and len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
                self.add("error", "6", path, node.lineno, "例外を握りつぶしています（except: pass）。ログに書いて終了コード2で終えてください")

    @staticmethod
    def is_text_io_without_encoding(call: ast.Call) -> bool:
        """open() / read_text() / write_text() の呼び出しで、encoding がなくテキストとして読み書きするものか。"""
        keywords = {keyword.arg for keyword in call.keywords}
        if "encoding" in keywords:
            return False
        function = call.func
        if isinstance(function, ast.Attribute) and function.attr in ("read_text", "write_text"):
            return True
        if isinstance(function, ast.Name) and function.id == "open":
            mode = call.args[1] if len(call.args) > 1 else next((k.value for k in call.keywords if k.arg == "mode"), None)
            is_binary = isinstance(mode, ast.Constant) and isinstance(mode.value, str) and "b" in mode.value
            return not is_binary
        return False

    def check_side_effects(self, path: Path, text: str) -> None:
        """送信・削除らしき処理が --execute の確認（ガード）の外にあれば指摘する（規約 R8）。判定は guards.py。"""
        if path.name == "common.py":
            return
        if path.suffix == ".py":
            try:
                lines = guards.unguarded_python(ast.parse(text))
            except SyntaxError:
                return  # 構文エラーは check_python_structure が報告する
            hint = "if args.execute: の中か、common.confirm_execute(...) のあとに書いてください"
        elif path.suffix == ".ps1":
            lines, hint = guards.unguarded_powershell(text), "if ($Execute) { ... } の中に書いてください"
        elif path.suffix == ".applescript":
            lines, hint = guards.unguarded_applescript(text), "if isExecute then ... end if の中に書いてください"
        else:
            return
        for number in lines:
            self.add("error", "R8", path, number, f"元に戻せない操作が --execute の確認の外にあります。{hint}")

    def check_bom(self, path: Path) -> None:
        if path.suffix == ".ps1" and not path.read_bytes().startswith(BOM):
            self.add("error", "R2", path, 0, ".ps1 は BOM 付き UTF-8 で保存してください（Windows PowerShell 5.1 での文字化けを防ぐため）")

    def check_file(self, path: Path) -> None:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        self.lines[path] = text.splitlines()
        self.check_bom(path)
        self.check_side_effects(path, text)
        self.check_name(path)
        self.check_header(path, text)
        self.check_dry_run(path, text)
        self.check_lines(path, text)
        if len(text.splitlines()) > MAX_FILE_LINES and path.name != "common.py":
            self.add("warning", "リファクタリング", path, 0, f"{len(text.splitlines())} 行あります（目安 {MAX_FILE_LINES} 行）。役割が2つ以上ないか確認してください")
        if path.suffix == ".py":
            self.check_python_structure(path, text)

    # ---------------------------------------------------------------- tool-level checks
    def check_config(self) -> None:
        settings = self.root / "config" / "settings.json"
        readme = self.root / "config" / "README.md"
        if not settings.exists():
            self.add("error", "R4", self.root, 0, "config/settings.json がありません")
            return
        text = settings.read_text(encoding="utf-8")
        for number, line in enumerate(text.splitlines(), 1):
            if SECRET.search(line):
                self.add("error", "R10", settings, number, "設定ファイルにパスワードやキーらしき値があります")
        if not readme.exists():
            self.add("warning", "U7", self.root, 0, "config/README.md がありません。設定の意味を書いてください")
            return
        try:
            keys = list(json.loads(text).keys())
        except (json.JSONDecodeError, AttributeError):
            self.add("error", "R4", settings, 0, "config/settings.json の形式が正しくありません")
            return
        documented = readme.read_text(encoding="utf-8")
        for key in keys:
            if f"| {key} |" not in documented:
                self.add("warning", "U7", readme, 0, f"設定キー {key} の説明がありません")

    def check_tests(self, parts: list[Path]) -> None:
        for part in parts:
            if part.suffix == ".py" and part.name not in SPECIAL_PY and not (self.root / "tests" / f"test_{part.stem}.py").exists():
                self.add("warning", "6", part, 0, f"テスト tests/test_{part.stem}.py がありません")

    def run(self) -> list[Finding]:
        parts = sorted(p for p in self.root.iterdir() if p.is_file() and p.suffix in (".py", ".ps1", ".applescript"))
        scheduler = self.root / "scheduler"
        scripts = sorted(p for p in scheduler.iterdir() if p.suffix in (".py", ".ps1")) if scheduler.is_dir() else []
        for path in scripts:  # 登録スクリプトは名前・dry-run・テストの規約の対象外
            text = path.read_text(encoding="utf-8-sig", errors="replace")
            self.lines[path] = text.splitlines()
            self.check_bom(path)
            self.check_lines(path, text)
            if path.suffix == ".py":
                self.check_python_structure(path, text)
        for path in parts:
            self.check_file(path)
        self.check_config()
        self.check_tests(parts)
        return self.findings


def print_report(findings: list[Finding]) -> None:
    errors = [f for f in findings if f.level == "error"]
    warnings = [f for f in findings if f.level == "warning"]
    for title, items in (("エラー（直してください）", errors), ("警告（確認してください）", warnings)):
        if not items:
            continue
        print(f"■ {title}: {len(items)} 件")
        for f in items:
            where = f"{f.file}:{f.line}" if f.line else f.file
            print(f"  [{f.rule}] {where}  {f.message}")
    print(f"結果: エラー {len(errors)} 件 / 警告 {len(warnings)} 件")
    if not findings:
        print("規約どおりです。")


def main() -> int:
    for stream in (sys.stdout, sys.stderr):  # 日本語を表示できない環境（英語版Windowsなど）でも止まらないようにする
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", help="scaffold_layers.py で作ったツールのフォルダ")
    parser.add_argument("--strict", action="store_true", help="TODO(scriptify) の残りもエラーにする（完成前の最終確認用）")
    parser.add_argument("--json", action="store_true", help="結果をJSONで出力する")
    args = parser.parse_args()
    root = Path(args.folder).resolve()
    if not root.is_dir():
        print(f"フォルダが見つかりません: {root}", file=sys.stderr)
        return 2
    findings = Checker(root, args.strict).run()
    if args.json:
        print(json.dumps([asdict(f) for f in findings], ensure_ascii=False, indent=2))
    else:
        print_report(findings)
    return 1 if any(f.level == "error" for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
