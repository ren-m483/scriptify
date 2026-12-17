"""A stand-in ``docker`` program for tests that must not start a container (STEP 03-04).

``FakeDocker`` writes an executable named ``docker`` into a folder and a JSON file that says
how it behaves. It logs every call (its arguments, and for ``run`` what the mounted folders
held and their modes), so a test can show what the runner asked of docker, and that a
candidate was never started: this program never runs anything it is given.
"""

import json
import stat
import sys
from pathlib import Path

SCRIPT = r"""#!{python}
import json, os, stat, sys
here = os.path.dirname(os.path.abspath(__file__))
config = json.load(open(os.path.join(here, "config.json")))
args = sys.argv[1:]
log = open(os.path.join(here, "calls.jsonl"), "a")

def record(extra=None):
    entry = {{"args": args}}
    entry.update(extra or {{}})
    log.write(json.dumps(entry) + "\n")
    log.flush()

def mounts():
    found = {{}}
    for i, a in enumerate(args):
        if a == "--mount":
            spec = dict(p.split("=", 1) if "=" in p else (p, True) for p in args[i + 1].split(","))
            source = spec["source"]
            names = {{}}
            for folder, dirs, files in os.walk(source):
                for n in dirs + files:
                    p = os.path.join(folder, n)
                    names[os.path.relpath(p, source)] = oct(stat.S_IMODE(os.lstat(p).st_mode))
            found[spec["target"]] = {{
                "readonly": "readonly" in spec,
                "mode": oct(stat.S_IMODE(os.stat(source).st_mode)),
                "entries": names,
                "files": {{r: open(os.path.join(source, r), "rb").read().decode("utf-8", "replace")
                          for r in names if os.path.isfile(os.path.join(source, r))}},
            }}
    return found

cmd = args[0] if args else ""
if cmd == "version":
    record()
    if config.get("daemon", True):
        print(config.get("server", "99.0.0"))
        sys.exit(0)
    print("Cannot connect to the Docker daemon", file=sys.stderr)
    sys.exit(1)
if cmd == "image":
    record()
    if not config.get("image", True):
        print("Error: No such image", file=sys.stderr)
        sys.exit(1)
    print("linux " + json.dumps(config.get("repo_digests", [config["pinned"]])))
    sys.exit(0)
if cmd == "run":
    record({{"mounts": mounts()}})
    if config.get("run_fails"):
        print(config["run_fails"], file=sys.stderr)
        sys.exit(125)
    sys.stdout.write(config.get("stdout", ""))
    sys.exit(config.get("run_exit", 0))
if cmd == "inspect":
    record()
    if config.get("no_container"):
        sys.exit(1)
    print(json.dumps(config.get("state", {{"ExitCode": config.get("run_exit", 0),
        "OOMKilled": False, "StartedAt": "2026-12-17T00:00:00Z", "Status": "exited"}})))
    sys.exit(0)
if cmd == "ps":
    record()
    if "--format" in args:
        sys.stdout.write(config.get("ps_lines", ""))
    elif config.get("leftover"):
        print("abc123")
    sys.exit(config.get("ps_exit", 0))
if cmd in ("rm", "kill"):
    record()
    sys.exit(0)
record()
sys.exit(1)
"""


class FakeDocker:
    def __init__(self, folder: Path, **config) -> None:
        from scriptfy import runner

        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.config = {"pinned": runner.IMAGE} | config
        program = self.folder / "docker"
        program.write_text(SCRIPT.format(python=sys.executable), encoding="utf-8")
        program.chmod(program.stat().st_mode | stat.S_IXUSR)
        self.write_config()

    def write_config(self) -> None:
        (self.folder / "config.json").write_text(json.dumps(self.config), encoding="utf-8")

    @property
    def env(self) -> dict[str, str]:
        return {"PATH": str(self.folder)}

    def calls(self) -> list[dict]:
        log = self.folder / "calls.jsonl"
        if not log.exists():
            return []
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]

    def subcommands(self) -> list[str]:
        return [call["args"][0] for call in self.calls()]
