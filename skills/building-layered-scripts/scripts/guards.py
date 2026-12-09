"""guards: 送信・削除など元に戻せない操作が、--execute の確認（ガード）の内側にあるかを判定する（規約 R8）。

check_conventions.py から使う。各関数は「ガードの外にある危険な処理」の行番号の一覧を返す。

  Python      構文解析（ast）。説明文とコメントは判定に使われない
  PowerShell  コメントを除いてから { と } の対応を数える簡易判定
  AppleScript コメントを除いてから if と end if の対応を数える簡易判定

PowerShell と AppleScript は構文解析器を使わない（標準ライブラリだけで動かすため）。
文字列の中の { や end if などで誤判定することがあり、その場合は # scriptify: ignore[R8] で対象外にできる。
"""
from __future__ import annotations

import ast
import re

# ---------------------------------------------------------------- Python

# 対象にする処理の一覧（規約 R8 の「チェックするのはこの一覧だけ」の根拠）
PY_ANY_RECEIVER = {"unlink", "rmdir", "rmtree", "sendmail", "send_message", "Send", "Delete"}  # 受け手を問わない
PY_MODULE_FUNCTIONS = {"os": {"remove", "rmdir", "replace"}, "shutil": {"move", "rmtree"}}      # モジュール名.関数名
PY_PLAIN_NAMES = {"rmtree"}                                                                     # from shutil import rmtree
SUBPROCESS_FUNCTIONS = {"run", "call", "check_call", "check_output", "Popen"}
DANGEROUS_COMMANDS = {"rm", "rmdir", "del", "rd", "erase", "mv", "move"}
EXIT_CALLS = {"exit", "_exit"}
GUARD_NAMES = {"execute", "is_execute", "should_execute"}  # if args.execute / if execute などとして使う名前


def _first_command_word(node: ast.AST) -> str:
    """subprocess に渡したコマンドの最初の単語（["rm", ...] や "rm -rf x"）。分からなければ空。"""
    if isinstance(node, (ast.List, ast.Tuple)) and node.elts:
        node = node.elts[0]
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        words = node.value.split()
        return words[0].lower() if words else ""
    return ""


def _is_dangerous_call(node: ast.Call) -> bool:
    function = node.func
    if isinstance(function, ast.Attribute):
        receiver = function.value.id if isinstance(function.value, ast.Name) else ""
        if function.attr in PY_ANY_RECEIVER:
            return True
        if function.attr in PY_MODULE_FUNCTIONS.get(receiver, set()):
            return True
        if receiver == "subprocess" and function.attr in SUBPROCESS_FUNCTIONS and node.args:
            return _first_command_word(node.args[0]) in DANGEROUS_COMMANDS
        return False
    return isinstance(function, ast.Name) and function.id in PY_PLAIN_NAMES


def _is_execute_flag(node: ast.AST) -> bool:
    """「--execute が付いている」ことをそのまま表す式か（args.execute、execute、confirm_execute(...)）。"""
    if isinstance(node, ast.Attribute):
        return node.attr in GUARD_NAMES
    if isinstance(node, ast.Name):
        return node.id in GUARD_NAMES
    if isinstance(node, ast.Call):
        function = node.func
        name = function.attr if isinstance(function, ast.Attribute) else getattr(function, "id", "")
        return name == "confirm_execute"
    return False


def _is_positive_guard(test: ast.AST) -> bool:
    """条件が真のとき必ず --execute が付いているか。and はどれか1つ、or は全部がガードなら真。not は対象外。"""
    if _is_execute_flag(test):
        return True
    if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And):
        return any(_is_positive_guard(value) for value in test.values)
    if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.Or):
        return all(_is_positive_guard(value) for value in test.values)
    return False


def _stops_here(body: list[ast.stmt]) -> bool:
    """if 文の中身が return / raise / sys.exit で終わっているか。"""
    if not body:
        return False
    last = body[-1]
    if isinstance(last, (ast.Return, ast.Raise)):
        return True
    if isinstance(last, ast.Expr) and isinstance(last.value, ast.Call):
        function = last.value.func
        name = function.attr if isinstance(function, ast.Attribute) else getattr(function, "id", "")
        return name in EXIT_CALLS
    return False


def _is_early_exit_guard(statement: ast.stmt) -> bool:
    """`if not ...execute...: return` の形か。"""
    return (
        isinstance(statement, ast.If)
        and isinstance(statement.test, ast.UnaryOp)
        and isinstance(statement.test.op, ast.Not)
        and _is_positive_guard(statement.test.operand)
        and _stops_here(statement.body)
    )


def unguarded_python(tree: ast.AST) -> list[int]:
    parents: dict[ast.AST, ast.AST] = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parents[child] = parent
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _is_dangerous_call(node) and not _python_is_guarded(node, parents):
            found.append(node.lineno)
    return sorted(found)


def _python_is_guarded(node: ast.AST, parents: dict[ast.AST, ast.AST]) -> bool:
    child = node
    while child in parents:
        parent = parents[child]
        if isinstance(parent, ast.If) and child in parent.body and _is_positive_guard(parent.test):
            return True
        body = getattr(parent, "body", None)
        if isinstance(body, list) and child in body:
            if any(_is_early_exit_guard(s) for s in body[: body.index(child)]):
                return True
        child = parent
    return False


# ---------------------------------------------------------------- PowerShell

PS_DANGEROUS = re.compile(r"\bRemove-Item\b|\bSend-MailMessage\b|\.Send\(|\.Delete\(", re.I)
# if ($Execute) / if ($Execute -and ...) をガードとする。-or が付くと $Execute なしでも通るので対象外
PS_GUARD = re.compile(r"\bif\s*\(\s*\$Execute\s*(\)|-and\b)", re.I)
PS_GUARD_WITH_OR = re.compile(r"\bif\s*\(.*\$Execute.*-or\b", re.I)
PS_NEGATED_GUARD = re.compile(r"\bif\s*\(\s*(-not\s+|!\s*)\$Execute\s*\)", re.I)
PS_STOP = re.compile(r"\b(exit|return|throw)\b", re.I)
PS_BLOCK_COMMENT = re.compile(r"<#.*?#>", re.S)


def _strip_powershell_comments(text: str) -> list[str]:
    text = PS_BLOCK_COMMENT.sub(lambda m: "\n" * m.group(0).count("\n"), text)
    return [line.split("#", 1)[0] for line in text.splitlines()]


def unguarded_powershell(text: str) -> list[int]:
    found: list[int] = []
    stack: list[str] = []          # 開いているブロックの種類: guard / negated / other
    negated_stopped: list[bool] = []
    early_guard = False            # `if (-not $Execute) { ... exit }` のあとは以降をガード済みとみなす
    pending_header = ""
    for number, line in enumerate(_strip_powershell_comments(text), 1):
        buffer = ""
        for char in line + "\n":
            if char not in "{}\n":
                buffer += char
                continue
            guarded = early_guard or "guard" in stack
            if PS_DANGEROUS.search(buffer) and not guarded and number not in found:
                found.append(number)
            if "negated" in stack and PS_STOP.search(buffer):
                negated_stopped[-1] = True
            if char == "{":
                header = buffer if buffer.strip() else pending_header
                if PS_GUARD.search(header) and not PS_GUARD_WITH_OR.search(header):
                    kind = "guard"
                else:
                    kind = "negated" if PS_NEGATED_GUARD.search(header) else "other"
                stack.append(kind)
                negated_stopped.append(False)
                pending_header = ""
            elif char == "}" and stack:
                kind, stopped = stack.pop(), negated_stopped.pop()
                if kind == "negated" and stopped:
                    early_guard = True
            elif char == "\n" and buffer.strip():
                pending_header = buffer
            buffer = ""
    return found


# ---------------------------------------------------------------- AppleScript

AS_DANGEROUS = re.compile(r"\b(send|delete)\b", re.I)
AS_BLOCK_COMMENT = re.compile(r"\(\*.*?\*\)", re.S)
AS_IF_THEN = re.compile(r"^\s*(else\s+)?if\s+(?P<cond>.+?)\s+then\b(?P<rest>.*)$", re.I)
AS_END_IF = re.compile(r"^\s*end\s+if\b", re.I)
AS_ELSE = re.compile(r"^\s*else\s*$", re.I)
AS_STOP = re.compile(r"\b(return|error)\b", re.I)


def _strip_applescript_comments(text: str) -> list[str]:
    text = AS_BLOCK_COMMENT.sub(lambda m: "\n" * m.group(0).count("\n"), text)
    lines = []
    for line in text.splitlines():
        line = line.split("--", 1)[0]
        lines.append(line.split("#", 1)[0] if line.lstrip().startswith("#") else line)
    return lines


AS_GUARD = re.compile(r"^\(?\s*isexecute(\s+is\s+true|\s*=\s*true)?\s*\)?(\s+and\b.*)?$")
AS_NEGATED = re.compile(r"^(not\s*\(?\s*isexecute\s*\)?|\(?\s*isexecute\s+is\s+(false|not\s+true)\s*\)?)$")


def _condition_kind(condition: str) -> str:
    """if の条件が isExecute（and 付きも可）なら guard、not isExecute なら negated。or を含むものはガードにしない。"""
    words = " ".join(condition.strip().lower().split())
    if AS_GUARD.match(words) and " or " not in f" {words} ":
        return "guard"
    if AS_NEGATED.match(words):
        return "negated"
    return "other"


def unguarded_applescript(text: str) -> list[int]:
    found: list[int] = []
    stack: list[str] = []
    negated_stopped: list[bool] = []
    early_guard = False            # `if not isExecute then ... return ... end if` のあとは以降をガード済みとみなす
    for number, line in enumerate(_strip_applescript_comments(text), 1):
        if "negated" in stack and AS_STOP.search(line):
            negated_stopped[-1] = True
        match = AS_IF_THEN.match(line)
        if match and not match.group(1):
            kind, rest = _condition_kind(match.group("cond")), match.group("rest").strip()
            if rest:  # 1行の if（if 条件 then 処理）
                if kind == "negated" and AS_STOP.search(rest):
                    early_guard = True
                elif AS_DANGEROUS.search(rest) and not (kind == "guard" or early_guard or "guard" in stack):
                    found.append(number)
                continue
            stack.append(kind)
            negated_stopped.append(False)
            continue
        if AS_END_IF.match(line):
            if stack:
                kind, stopped = stack.pop(), negated_stopped.pop()
                if kind == "negated" and stopped:
                    early_guard = True
            continue
        if AS_ELSE.match(line) and stack:
            stack[-1] = "other"  # else 側はガードの外
            continue
        if AS_DANGEROUS.search(line) and not (early_guard or "guard" in stack):
            found.append(number)
    return found
