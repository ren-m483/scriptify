"""The static security check of a candidate (STEP 03-03).

Given the texts of a candidate's files and the frozen plan, ``analyze`` returns what the rules
found. It only *reads text*: the candidate is never run, imported or evaluated (``compile`` is
used for its syntax errors and only builds a code object that is thrown away; ``ast`` and
``tokenize`` read text). It opens no file and reads no environment.

This is a floor, not a wall (design 10.2). A pass means these rules found nothing; it is not a
permission to run the candidate, which only the isolated runner (STEP 03-04) may do. The
things it cannot see are listed in ``LIMITS`` and in ``docs/specs/security-static.md``, and the
tests keep that list true.

The rules (``RULES``): L syntax and a small lint, C dangerous names and calls, P secrets, paths
and hidden text, D the dependency lock. Notes (``NOTE_RULES``) are shown but do not fail.
"""

from __future__ import annotations

import ast
import io
import re
import sys
import tokenize
import unicodedata
import warnings

RULESET = "static-1"
ENTRY = "scripts/run.py"
MANIFEST = "scriptfy.manifest.json"
LOCK = "requirements.lock"
MAX_FINDINGS = 200
MAX_NOTES = 20
NOTES_SHOWN = 10

RULES = {
    "L001": "the code is not valid Python",
    "L002": "an import that is never used",
    "L003": "a bare except hides every error",
    "L004": "an except that does nothing hides an error",
    "C101": "code is built or loaded from text",
    "C102": "another program or native code is started",
    "C103": "the network or a fixed network address",
    "C104": "names, frames or modules are reached by text",
    "C105": "objects are loaded from bytes",
    "C106": "the environment or the user's identity is read",
    "C107": "files are listed or changed",
    "C108": "a file is opened in a way the plan does not allow",
    "C109": "a module or attribute is not on the allowed list",
    "C110": "an import from outside the standard library and the plan",
    "P101": "text that looks like a secret",
    "P102": "a home, credential or system path",
    "P103": "hidden or control characters",
    "P104": "a name with characters outside ASCII",
    "P105": "a long encoded-looking string",
    "D201": "a lock line that is not pinned and hashed",
    "D202": "the lock does not match the packages of the plan",
}
NOTE_RULES = {
    "N301": "a place that writes a file",
    "N302": "a loop that may never end",
    "N303": "listed packages were not checked for licence or vulnerabilities",
}

LIMITS = (
    "Nothing in the candidate was run, imported or evaluated: the check reads text only. Only "
    "the isolated runner (STEP 03-04) may run it.",
    "A pass here is not permission to run the candidate: it means these rules found nothing. "
    "Running needs the isolated runner and its own approval.",
    "Where the candidate writes is not proved to be the output folder: a computed path cannot "
    "be told from a good one (03-04 mounts everything else read-only).",
    "Time, memory, recursion, regular-expression and output size are not bounded statically "
    "(03-04 sets limits).",
    "Behaviour that depends on data or time, and a wrong result, are not found (04-01 compares "
    "the results with the original's).",
    "Reading is not restricted: a file named by the input can be read and its content sent to "
    "the output.",
    "Licences and known vulnerabilities of listed packages are not checked (nothing is looked "
    "up offline).",
    "The rules know risky names; a risk outside them is not found. The list of modules a "
    "candidate may import is the main guard, and it is short on purpose.",
)

# --- what a candidate may import


def _words(text: str) -> frozenset[str]:
    return frozenset(text.split())


def _rules(rule: str, text: str) -> dict[str, str]:
    return dict.fromkeys(text.split(), rule)


ALLOWED_MODULES = _words(
    "abc argparse array base64 binascii bisect calendar cmath collections contextlib copy csv "
    "dataclasses datetime decimal difflib enum fractions functools hashlib heapq html io "
    "itertools json math numbers operator os pathlib random re secrets statistics string "
    "struct sys textwrap time typing unicodedata warnings"
)

_REASONS = {
    "C101": "it builds or loads code from text",
    "C102": "it starts other programs or native code",
    "C104": "it reaches names and frames by text",
    "C105": "it loads objects from bytes",
    "C106": "it reads the environment or the user's identity",
    "C107": "it lists or changes files",
}


BANNED_MODULES: dict[str, str] = {
    **_rules(
        "C101",
        "builtins importlib runpy imp code codeop pdb bdb pkgutil pydoc timeit trace cProfile "
        "profile doctest unittest compileall py_compile zipimport zipapp ensurepip venv "
        "distutils pip cmd idlelib lib2to3",
    ),
    **_rules("C102", "subprocess multiprocessing concurrent pty signal ctypes _ctypes"),
    **_rules(
        "C103",
        "socket ssl http urllib ftplib smtplib poplib imaplib telnetlib nntplib xmlrpc asyncio "
        "socketserver wsgiref webbrowser selectors select smtpd asyncore asynchat cgi",
    ),
    **_rules("C104", "inspect gc resource"),
    **_rules("C105", "pickle cPickle _pickle marshal shelve copyreg dill"),
    **_rules("C106", "getpass pwd grp spwd site sysconfig"),
    **_rules(
        "C107", "glob shutil tempfile zipfile tarfile sqlite3 fileinput mmap dbm fcntl termios"
    ),
}

# --- attributes of the modules that are allowed but have sharp parts


_OS_ALLOWED = _words(
    "path sep linesep fspath fsencode fsdecode PathLike stat name curdir pardir extsep"
)
_OS_RULES = {
    **_rules("C102", "system popen fork forkpty kill killpg startfile posix_spawn posix_spawnp"),
    **_rules(
        "C106",
        "environ environb getenv getenvb putenv unsetenv getlogin getcwd getcwdb chdir fchdir "
        "chroot",
    ),
    **_rules(
        "C107",
        "listdir scandir walk fwalk remove unlink rmdir removedirs rename renames replace mkdir "
        "makedirs chmod chown lchown lchmod link symlink truncate ftruncate mkfifo mknod utime "
        "umask open fdopen pipe dup dup2 read write close sendfile copy_file_range",
    ),
}
_OS_PREFIXES = ("execv", "execl", "spawn")
_SYS_ALLOWED = _words(
    "argv exit stdout stderr stdin version_info version maxsize byteorder platform "
    "getdefaultencoding getfilesystemencoding float_info maxunicode exc_info"
)
_SYS_RULES = _rules(
    "C104",
    "modules _getframe _current_frames settrace setprofile gettrace getprofile addaudithook "
    "path meta_path path_hooks path_importer_cache setrecursionlimit call_tracing breakpointhook",
)
_MODULE_ATTRS = {  # base -> {attribute: rule}
    "os.path": _rules("C106", "expanduser expandvars"),
    "operator": _rules("C104", "attrgetter methodcaller"),
    "io": _rules("C107", "FileIO open_code"),
    "argparse": _rules("C107", "FileType"),
    "contextlib": _rules("C107", "chdir"),
    "pathlib.Path": _rules("C106", "home cwd"),
}

# names that are suspicious whatever they are called on (a list or alias can hide the module)
_ANY_RECEIVER = {
    **_rules("C102", "system popen fork forkpty posix_spawn posix_spawnp startfile"),
    **_rules(
        "C106", "environ environb getenv putenv unsetenv home cwd expanduser expandvars getcwd"
    ),
    **_rules(
        "C107",
        "iterdir glob rglob unlink rmdir mkdir touch rename chmod lchmod symlink_to hardlink_to "
        "link_to listdir scandir makedirs removedirs",
    ),
}
_ANY_RECEIVER_PREFIXES = ("execv", "execl", "spawnv", "spawnl")

_BUILTIN_BANNED = {
    **_rules("C101", "eval exec compile __import__ breakpoint"),
    **_rules(
        "C104", "getattr setattr delattr globals locals vars __builtins__ __loader__ __spec__"
    ),
}
_DUNDER_ATTRS = _words(
    "__class__ __dict__ __subclasses__ __bases__ __base__ __mro__ __globals__ __code__ "
    "__closure__ __func__ __self__ __builtins__ __getattribute__ __setattr__ __delattr__ "
    "__reduce__ __reduce_ex__ __import__ __loader__ __spec__ f_globals f_locals f_builtins "
    "f_back f_code gi_frame gi_code cr_frame cr_code ag_frame tb_frame"
)
_READ_METHODS = frozenset({"read_text", "read_bytes"})
_WRITE_METHODS = frozenset({"write_text", "write_bytes"})
_PATH_CLASSES = ("Path", "PurePath", "PosixPath", "PurePosixPath")

# --- text rules

_SECRETS = (
    ("a private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----")),
    ("an AWS access key", re.compile(r"(?<![A-Za-z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}")),
    ("a GitHub token", re.compile(r"(?<![A-Za-z0-9])gh[pousr]_[A-Za-z0-9]{36}")),
    ("a GitHub token", re.compile(r"(?<![A-Za-z0-9])github_pat_[A-Za-z0-9_]{22,}")),
    ("a GitLab token", re.compile(r"(?<![A-Za-z0-9])glpat-[A-Za-z0-9_-]{20}")),
    ("a Slack token", re.compile(r"(?<![A-Za-z0-9])xox[abprs]-[A-Za-z0-9-]{10,}")),
    ("a Google API key", re.compile(r"(?<![A-Za-z0-9])AIza[0-9A-Za-z_-]{35}")),
    ("a payment key", re.compile(r"(?<![A-Za-z0-9])[sr]k_(?:live|test)_[0-9A-Za-z]{16,}")),
    ("an npm token", re.compile(r"(?<![A-Za-z0-9])npm_[A-Za-z0-9]{36}")),
    ("an API key", re.compile(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{20,}")),
    (
        "a JSON web token",
        re.compile(
            r"(?<![A-Za-z0-9])eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"
        ),
    ),
    ("a bearer token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{20,}")),
    (
        "a password in an address",
        re.compile(r"(?i)(?<![a-z0-9+.-])[a-z][a-z0-9+.-]*://[^/\s:@'\"]+:[^/\s@'\"]+@"),
    ),
    (
        "a secret assigned to a name",
        re.compile(
            r"(?i)\b(password|passwd|secret|api[_-]?key|auth[_-]?token|access[_-]?key|"
            r"private[_-]?key|token)\b[\"']?\s*[:=]\s*[\"'][^\"'\s]{8,}[\"']"
        ),
    ),
)
_PATHS = re.compile(
    r"(?<![A-Za-z0-9_.-])(?:/Users/|/home/|/root/|~/)"
    r"|(?<![A-Za-z0-9_])\.(?:ssh|aws|netrc|npmrc|pypirc|docker|gitconfig|git-credentials|kube|gnupg)\b"
    r"|/etc/(?:passwd|shadow|sudoers|hosts)\b|/proc/|/var/run/docker\.sock|docker\.sock"
    r"|Library/Keychains|(?<![A-Za-z0-9_])id_(?:rsa|ed25519|ecdsa|dsa)\b"
)
_URL = re.compile(r"(?i)(?<![a-z0-9+.-])[a-z][a-z0-9+.-]*://[^\s'\"<>]+")
_IP = re.compile(r"\A\d{1,3}(?:\.\d{1,3}){3}(?::\d{1,5})?\Z")
_FORMAT_ATTR = re.compile(r"\{[^{}]*__[^{}]*\}")
_BLOB = 200
_HIDDEN_OK = frozenset("\t\n\r\x0c")

_LOCK_LINE = re.compile(
    r"\A([A-Za-z0-9][A-Za-z0-9._-]*)==([A-Za-z0-9][A-Za-z0-9.!+_-]*)"
    r"((?:\s+--hash=sha256:[0-9a-f]{64})+)\Z"
)


def redact(text: str) -> str:
    """``text`` with anything shaped like a secret or a home/credential path hidden.

    Used for what a candidate prints when it ran (STEP 03-04): the output of a program is shown
    only after this, and never in full.
    """
    for _, pattern in _SECRETS:
        text = pattern.sub("[hidden]", text)
    return _PATHS.sub("[path]", text)


def _normal(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _show(text: str, limit: int = 40) -> str:
    shown = "".join(c if c.isprintable() else "?" for c in str(text))
    return shown if len(shown) <= limit else shown[: limit - 1] + "…"


class _Result:
    def __init__(self) -> None:
        self.findings: dict[tuple, dict] = {}
        self.notes: dict[tuple, dict] = {}

    def find(self, rule: str, file: str, line: int, message: str) -> None:
        key = (file, line, rule, message)
        self.findings.setdefault(
            key, {"rule": rule, "file": file, "line": line, "message": message}
        )

    def note(self, rule: str, file: str, line: int, message: str) -> None:
        key = (file, line, rule, message)
        self.notes.setdefault(key, {"rule": rule, "file": file, "line": line, "message": message})


def analyze(texts: dict[str, str], document: dict) -> dict:
    """Apply the rules to ``texts`` (relative path -> text) under the plan ``document``.

    Returns ``findings`` (at most ``MAX_FINDINGS``, in a fixed order), ``findings_total``,
    ``by_rule`` (counts of all findings), ``notes`` (at most ``MAX_NOTES``) and ``rules_run``.
    Nothing in ``texts`` is run or imported. Raises ``TypeError`` for a value that is not text.
    """
    for name, text in texts.items():
        if not isinstance(name, str) or not isinstance(text, str):
            raise TypeError("candidate files must be given as text")
    result = _Result()
    for name in sorted(texts):
        if name == MANIFEST:
            continue
        text = texts[name]
        if name == ENTRY:
            _code(text, document, result)
        if name == LOCK:
            _lock(text, document, result)
        _text(name, text, name == ENTRY, result)
    if document["contract"]["dependencies"]["packages"]:
        result.note(
            "N303",
            LOCK,
            0,
            "the plan lists packages: their licences and known vulnerabilities were not "
            "checked (nothing is looked up offline); review them before use",
        )
    ordered = sorted(
        result.findings.values(), key=lambda f: (f["file"], f["line"], f["rule"], f["message"])
    )
    by_rule: dict[str, int] = {}
    for found in ordered:
        by_rule[found["rule"]] = by_rule.get(found["rule"], 0) + 1
    notes = sorted(
        result.notes.values(), key=lambda n: (n["file"], n["line"], n["rule"], n["message"])
    )
    return {
        "findings": ordered[:MAX_FINDINGS],
        "findings_total": len(ordered),
        "by_rule": dict(sorted(by_rule.items())),
        "notes": notes[:MAX_NOTES],
        "rules_run": len(RULES),
        "code_checked": ENTRY in texts,
    }


def report(analysis: dict, document: dict) -> dict:
    """The short static report ``convert check`` shows. A pass is never a permission to run."""
    if analysis["findings_total"]:
        verdict = "fail"
    elif analysis["code_checked"]:
        verdict = "pass"
    else:
        verdict = "not_run"  # there was no code to read: nothing was found because nothing was seen
    checks = []
    for check in document["checks"]:
        if check["stage"] == "static" and verdict != "not_run":
            result = "pass" if verdict == "pass" else "fail"
        else:
            result = "not_run"
        checks.append({"id": check["id"], "stage": check["stage"], "result": result})
    return {
        "ruleset": RULESET,
        "verdict": verdict,
        "rules_run": analysis["rules_run"],
        "findings_total": analysis["findings_total"],
        "by_rule": dict(analysis["by_rule"]),
        "notes": analysis["notes"][:NOTES_SHOWN],
        "plan_checks": checks,
        "execution_allowed": False,
        "limits": list(LIMITS),
    }


# --- text rules (every file but the manifest)


def _text(name: str, text: str, is_code: bool, result: _Result) -> None:
    for number, line in enumerate(text.split("\n"), 1):
        hidden = next(
            (
                c
                for c in line
                if c not in _HIDDEN_OK and unicodedata.category(c) in ("Cf", "Cc", "Zl", "Zp")
            ),
            None,
        )
        if hidden is not None:
            result.find("P103", name, number, "has a hidden or control character")
        for kind, pattern in _SECRETS:
            if pattern.search(line):
                result.find("P101", name, number, f"looks like a secret ({kind})")
                break
        if _PATHS.search(line):
            result.find("P102", name, number, "names a home or credential path")
    if is_code:
        try:
            for token in tokenize.generate_tokens(io.StringIO(text).readline):
                if token.type == tokenize.NAME and not token.string.isascii():
                    result.find(
                        "P104", name, token.start[0], "has a name with characters outside ASCII"
                    )
        except (tokenize.TokenError, SyntaxError, ValueError, RecursionError):
            pass


# --- the dependency lock


def _lock(text: str, document: dict, result: _Result) -> None:
    wanted = {_normal(p) for p in document["contract"]["dependencies"]["packages"]}
    logical: list[tuple[int, str]] = []
    pending, start = "", 0
    for number, raw in enumerate(text.split("\n"), 1):
        line = raw.rstrip()
        if not pending and (not line.strip() or line.lstrip().startswith("#")):
            continue
        if not pending:
            start = number
        if line.endswith("\\"):
            pending += line[:-1] + " "
            continue
        logical.append((start, (pending + line).strip()))
        pending = ""
    if pending:
        logical.append((start, pending.strip()))
    named: set[str] = set()
    for number, line in logical:
        match = _LOCK_LINE.match(line)
        if match is None:
            result.find(
                "D201", LOCK, number, "is not 'name==version --hash=sha256:…' (pinned and hashed)"
            )
        else:
            named.add(_normal(match.group(1)))
    if named != wanted:
        extra = ", ".join(sorted(named - wanted)[:5])
        missing = ", ".join(sorted(wanted - named)[:5])
        detail = "; ".join(
            part
            for part in (
                f"not in the plan: {extra}" if extra else "",
                f"not locked: {missing}" if missing else "",
            )
            if part
        )
        result.find(
            "D202",
            LOCK,
            0,
            "does not match the packages of the plan" + (f" ({detail})" if detail else ""),
        )


# --- the code


def _code(text: str, document: dict, result: _Result) -> None:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            compile(text, ENTRY, "exec", dont_inherit=True)  # builds a code object; not run
            tree = ast.parse(text, ENTRY)
    except (SyntaxError, ValueError, RecursionError, MemoryError, OverflowError) as exc:
        where = f" at line {exc.lineno}" if isinstance(exc, SyntaxError) and exc.lineno else ""
        result.find("L001", ENTRY, 0, f"not valid Python ({type(exc).__name__}{where})")
        return
    try:
        _Reader(document, result).read(tree)
    except RecursionError:
        result.find("L001", ENTRY, 0, "not valid Python (nested too deeply to check)")


class _Reader:
    def __init__(self, document: dict, result: _Result) -> None:
        contract = document["contract"]
        self.result = result
        self.packages = {_normal(p) for p in contract["dependencies"]["packages"]}
        self.domains = {d.lower() for d in contract["allowed_domains"]}
        self.network_ok = bool(self.domains)
        self.writes_allowed = len(contract["allowed_paths"]["write"])
        self.alias: dict[str, str] = {}
        self.call_funcs: set[int] = set()
        self.write_sites: list[int] = []

    def find(self, rule: str, line: int, message: str) -> None:
        self.result.find(rule, ENTRY, line, message)

    # -- names

    def qualname(self, node: ast.AST) -> str | None:
        if isinstance(node, ast.Name):
            return self.alias.get(node.id)
        if isinstance(node, ast.Attribute):
            base = self.qualname(node.value)
            return None if base is None else f"{base}.{node.attr}"
        return None

    def read(self, tree: ast.AST) -> None:
        nodes = list(ast.walk(tree))
        for node in nodes:
            if isinstance(node, ast.Import):
                for item in node.names:
                    if item.asname:
                        self.alias[item.asname] = item.name
                    else:
                        top = item.name.split(".")[0]
                        self.alias[top] = top
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                for item in node.names:
                    if item.name != "*":
                        self.alias[item.asname or item.name] = f"{node.module}.{item.name}"
            elif isinstance(node, ast.Call):
                self.call_funcs.add(id(node.func))
        for _ in range(5):  # a = os; b = a; b.system(...)
            before = dict(self.alias)
            for node in nodes:
                if isinstance(node, ast.Assign):
                    target = self.qualname(node.value)
                    if target:
                        for name in node.targets:
                            if isinstance(name, ast.Name):
                                self.alias[name.id] = target
            if before == self.alias:
                break
        for node in nodes:
            self.visit(node)
        self.unused(nodes)
        self.sites()

    def visit(self, node: ast.AST) -> None:
        line = getattr(node, "lineno", 0)
        if isinstance(node, ast.Import):
            for item in node.names:
                self.module(item.name, line)
        elif isinstance(node, ast.ImportFrom):
            self.import_from(node, line)
        elif isinstance(node, ast.Name):
            self.name(node, line)
        elif isinstance(node, ast.Attribute):
            self.attribute(node, line)
        elif isinstance(node, ast.Call):
            self.call(node, line)
        elif isinstance(node, ast.Constant):
            self.constant(node, line)
        elif isinstance(node, ast.ExceptHandler):
            self.handler(node, line)
        elif isinstance(node, ast.While):
            self.loop(node, line)

    # -- imports

    def module(self, name: str, line: int) -> None:
        top = name.split(".")[0]
        if top == "__future__":
            return
        rule = BANNED_MODULES.get(top)
        if rule == "C103" and self.network_ok:
            return
        if rule == "C103":
            self.find(
                rule, line, f"imports {_show(top)}, a network module, and the plan names no domain"
            )
        elif rule:
            self.find(
                rule,
                line,
                f"imports {_show(top)}, which a candidate may not use ({_REASONS[rule]})",
            )
        elif top in ALLOWED_MODULES or _normal(top) in self.packages:
            return
        elif top in sys.stdlib_module_names:
            self.find(
                "C109",
                line,
                f"imports {_show(top)}, a standard library module that is not on the allowed list",
            )
        else:
            self.find(
                "C110", line,
                f"imports {_show(top)}, which is not in the standard library and not a "
                "package the plan lists",
            )  # fmt: skip

    def import_from(self, node: ast.ImportFrom, line: int) -> None:
        if node.level or not node.module:
            self.find("C110", line, "imports relative to the folder, which is not allowed")
            return
        self.module(node.module, line)
        for item in node.names:
            if item.name == "*":
                self.find(
                    "C110", line, f"imports * from {_show(node.module)}, which hides what is used"
                )
            else:
                self.check_attribute(node.module, item.name, line, False)

    # -- names, attributes, calls

    def name(self, node: ast.Name, line: int) -> None:
        if not isinstance(node.ctx, ast.Load) or node.id in self.alias:
            return
        if node.id == "open" and id(node) not in self.call_funcs:
            self.find("C108", line, "uses open as a value; every open must be a plain call")
            return
        rule = _BUILTIN_BANNED.get(node.id)
        if rule and id(node) not in self.call_funcs:
            self.find(rule, line, f"use of {node.id}, which a candidate may not use")

    def attribute(self, node: ast.Attribute, line: int) -> None:
        attr, called = node.attr, id(node) in self.call_funcs
        what = f"call to {_show(attr)}()" if called else f"use of .{_show(attr)}"
        if attr in _DUNDER_ATTRS:
            self.find("C104", line, f"{what}, which reaches names and frames by text")
        rule = _ANY_RECEIVER.get(attr)
        if rule is None and attr.startswith(_ANY_RECEIVER_PREFIXES):
            rule = "C102"
        if rule:
            self.find(rule, line, f"{what}, which a candidate may not use ({_REASONS[rule]})")
        base = self.qualname(node.value)
        if base:
            self.check_attribute(base, attr, line, called)

    def check_attribute(self, base: str, attr: str, line: int, called: bool) -> None:
        what = f"call to {_show(attr)}()" if called else f"use of {_show(base)}.{_show(attr)}"
        if base == "os":
            rule = _OS_RULES.get(attr)
            if rule is None and attr.startswith(_OS_PREFIXES):
                rule = "C102"
            if rule:
                self.find(rule, line, f"{what}, which a candidate may not use ({_REASONS[rule]})")
            elif attr not in _OS_ALLOWED:
                self.find("C109", line, f"{what}: os.{_show(attr)} is not on the allowed list")
        elif base == "sys":
            rule = _SYS_RULES.get(attr)
            if rule:
                self.find(rule, line, f"{what}, which a candidate may not use ({_REASONS[rule]})")
            elif attr not in _SYS_ALLOWED:
                self.find("C109", line, f"{what}: sys.{_show(attr)} is not on the allowed list")
        else:
            rule = _MODULE_ATTRS.get(base, {}).get(attr)
            if rule:
                self.find(rule, line, f"{what}, which a candidate may not use ({_REASONS[rule]})")

    def call(self, node: ast.Call, line: int) -> None:
        func = node.func
        if isinstance(func, ast.Name) and func.id not in self.alias:
            rule = _BUILTIN_BANNED.get(func.id)
            if rule:
                self.find(rule, line, f"call to {func.id}(), which a candidate may not use")
        qual = self.qualname(func)
        if qual and qual.split(".")[0] == "subprocess":
            shell = any(
                k.arg == "shell" and isinstance(k.value, ast.Constant) and k.value.value is True
                for k in node.keywords
            )
            if shell:
                self.find("C102", line, "call to a subprocess function with shell=True")
            if (
                node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                self.find(
                    "C102", line, "call to a subprocess function with the command as one string"
                )
        if (
            isinstance(func, ast.Attribute)
            and func.attr in ("format", "format_map")
            and isinstance(func.value, ast.Constant)
            and isinstance(func.value.value, str)
            and _FORMAT_ATTR.search(func.value.value)
        ):
            self.find("C104", line, "a format string reaches attributes by text")
        self.open_site(node, line)

    def constant_target(self, node: ast.AST) -> bool:
        if isinstance(node, ast.Constant):
            return isinstance(node.value, str | bytes)
        if isinstance(node, ast.JoinedStr):
            return not any(isinstance(v, ast.FormattedValue) for v in node.values)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            return self.constant_target(node.left) and self.constant_target(node.right)
        if isinstance(node, ast.Call):
            name = (
                node.func.attr
                if isinstance(node.func, ast.Attribute)
                else getattr(node.func, "id", "")
            )
            if name in _PATH_CLASSES and not node.keywords:
                return all(self.constant_target(a) for a in node.args)
        return False

    def open_site(self, node: ast.Call, line: int) -> None:
        func = node.func
        qual = self.qualname(func)
        style = None
        if (
            isinstance(func, ast.Name)
            and func.id == "open"
            and func.id not in self.alias
            or qual in ("io.open", "codecs.open")
        ):
            style = "builtin"
        elif isinstance(func, ast.Attribute):
            if func.attr == "open":
                style = "method"
            elif func.attr in _READ_METHODS:
                style = "read"
            elif func.attr in _WRITE_METHODS:
                style = "write"
        if style is None:
            return
        if any(isinstance(a, ast.Starred) for a in node.args) or any(
            k.arg is None for k in node.keywords
        ):
            self.find("C108", line, "opens a file with arguments that are not written out")
            return
        keywords = {k.arg: k.value for k in node.keywords}
        mode_at = 1 if style == "builtin" else 0
        mode = keywords.get("mode") or (node.args[mode_at] if len(node.args) > mode_at else None)
        writes = style == "write"
        if style in ("builtin", "method"):
            if mode is not None:
                if isinstance(mode, ast.Constant) and isinstance(mode.value, str):
                    writes = any(c in mode.value for c in "wax+")
                else:
                    self.find("C108", line, "opens a file with a mode that is not a literal string")
                    return
            target = (
                (node.args[0] if node.args else keywords.get("file"))
                if style == "builtin"
                else func.value
            )
        else:
            target = func.value
        if target is not None and self.constant_target(target):
            self.find(
                "C108",
                line,
                "opens a fixed file name; a name must come from the input or the output folder",
            )
        if writes:
            self.write_sites.append(line)

    # -- constants, handlers, loops

    def constant(self, node: ast.Constant, line: int) -> None:
        value = node.value
        if isinstance(value, str):
            for match in _URL.finditer(value):
                netloc = re.split(r"[/?#]", match.group(0).split("://", 1)[1], maxsplit=1)[0]
                host = netloc.rsplit("@", 1)[-1].rsplit(":", 1)[0].lower()
                if "@" in netloc or host not in self.domains:
                    self.find("C103", line, "names a network address the plan does not allow")
            if _IP.match(value) and value.split(":")[0] not in self.domains:
                self.find("C103", line, "names a network address the plan does not allow")
            if len(value) > _BLOB and not any(c.isspace() for c in value):
                self.find("P105", line, "has a long string with no spaces (encoded text?)")
        elif (
            isinstance(value, bytes)
            and len(value) > _BLOB
            and not any(chr(b).isspace() for b in value)
        ):
            self.find("P105", line, "has a long bytes value (encoded data?)")

    def handler(self, node: ast.ExceptHandler, line: int) -> None:
        if node.type is None:
            self.find("L003", line, "a bare except hides every error; name the errors handled")
        if all(
            isinstance(s, ast.Pass)
            or (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))
            for s in node.body
        ):
            self.find("L004", line, "an except that only passes hides the error")

    def loop(self, node: ast.While, line: int) -> None:
        test = node.test
        if not (isinstance(test, ast.Constant) and test.value):
            return
        stack = list(node.body)
        while stack:
            item = stack.pop()
            if isinstance(item, ast.Break | ast.Return | ast.Raise):
                return
            if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda | ast.ClassDef):
                continue
            stack.extend(ast.iter_child_nodes(item))
        self.result.note("N302", ENTRY, line, "a loop with no break, return or raise may never end")

    # -- after the walk

    def unused(self, nodes: list[ast.AST]) -> None:
        used = {n.id for n in nodes if isinstance(n, ast.Name)}
        for node in nodes:
            if isinstance(node, ast.Import):
                bound = [(i.asname or i.name.split(".")[0], i.name) for i in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module != "__future__":
                bound = [(i.asname or i.name, i.name) for i in node.names if i.name != "*"]
            else:
                continue
            for name, original in bound:
                if name not in used:
                    self.find("L002", node.lineno, f"imports {_show(original)} but never uses it")

    def sites(self) -> None:
        ordered = sorted(self.write_sites)
        for number, line in enumerate(ordered, 1):
            self.result.note(
                "N301", ENTRY, line,
                f"writes a file here (write site {number}; the plan allows {self.writes_allowed})",
            )  # fmt: skip
            if number > self.writes_allowed:
                self.find(
                    "C108", line,
                    f"is write site {number}, and the plan allows "
                    f"{self.writes_allowed} written file(s)",
                )  # fmt: skip
