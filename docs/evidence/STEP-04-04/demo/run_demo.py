"""STEP 04-04 demo: update, rollback, hand edits, STALE and recovery in a temporary layout and a
temporary test skill folder. The validation and benchmark records are written by test helpers
(TEST-ONLY: not a run, not a measurement), and every approval by a test helper (not a person's
approval). The crash is a child process that exits at once with os._exit (no clean-up).
Output goes to docs/evidence/STEP-04-04/demo/."""

import contextlib
import io
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(os.environ.get("SCRIPTFY_REPO") or Path(__file__).resolve().parents[4])
sys.path.insert(0, str(REPO))
home = tempfile.mkdtemp(prefix="scriptfy-demo-home-")
os.environ["HOME"] = home
os.environ["XDG_STATE_HOME"] = home + "/state"

from tests.integration.test_deploy_cli import approve, free_the_alias, make_root, ready  # noqa: E402
from tests.integration.test_rollback_cli import approve_rollback, next_candidate  # noqa: E402
from tests.integration.test_rollback_crash_cli import CHILD  # noqa: E402
from tests.plan_helpers import SKILL_REL  # noqa: E402
from tests.staging_helpers import Stage  # noqa: E402

from scriptfy import cli  # noqa: E402

OUT = REPO / "docs" / "evidence" / "STEP-04-04" / "demo"
OUT.mkdir(exist_ok=True)
base = Path(tempfile.mkdtemp(prefix="scriptfy-demo-"))
stage = Stage(base)
free_the_alias(stage)
stage.freeze()
stage.install()
root = make_root(stage, "test-skill-root")
state = stage.layout.state
steps = 0


def scrub(text: str) -> str:
    text = text.replace(str(base.resolve()), "<tmp>").replace(str(base), "<tmp>")
    return text.replace(home, "<tmp-home>")


def sh(name, args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(args)
    shown = scrub(" ".join(args))
    text = f"$ scriptfy {shown}\n\n{out.getvalue()}"
    if err.getvalue():
        text += f"\n[stderr]\n{err.getvalue()}"
    text += f"\n[exit code {code}]\n"
    (OUT / f"{name}.txt").write_text(scrub(text), encoding="utf-8")
    print(name, code)
    return code


def listing(name, folder=root):
    lines = [
        str(p.relative_to(folder)) + ("/" if p.is_dir() else "") for p in sorted(folder.rglob("*"))
    ]
    (OUT / f"{name}.txt").write_text(scrub("\n".join(lines) + "\n") if lines else "(empty)\n")


extra = ["--target-root", str(root)]
rb = [
    "rollback", stage.skill_id, "--target-root", str(root), *stage.layout.args(),
    "--state-dir", str(state),
]  # fmt: skip
original = stage.original_tree()

# 1. the first generation (an application made by `convert deploy`)
first = ready(stage)
approve(stage, root, first)
sh("01-apply-generation-1", stage.convert_args("deploy", *extra))
sh("02-rollback-preview-clean", [*rb, "--preview"])
sh("03-rollback-without-approval", rb)

# 2. the update to generation 2
second = next_candidate(stage, "second generation")
sh("04-update-preview", stage.convert_args("deploy", *extra, "--preview"))
approve(stage, root, second)
sh("05-update-apply", stage.convert_args("deploy", *extra))
sh("06-same-candidate-again", stage.convert_args("deploy", *extra))
listing("07-folder-after-update")
stored = [
    f"generation folder {n}: {sorted(q.name for q in p.iterdir())}"
    for n, p in enumerate(sorted((state / "generations").iterdir()), 1)
]
(OUT / "07b-stored-generations.txt").write_text("\n".join(stored) + "\n")

# 3. a hand edit: nothing is written over it, nothing is removed without an approval of that state
(root / stage.alias / "notes.txt").write_text("my own notes")
(root / stage.alias / "scripts" / "run.py").write_text("# edited by hand\n")
sh("08-rollback-preview-edited", [*rb, "--preview"])
third = next_candidate(stage, "third generation")
approve(stage, root, third)
sh("09-update-over-edited-is-refused", stage.convert_args("deploy", *extra))
sh("10-rollback-edited-without-approval", rb)
approve_rollback(stage, root)
sh("11-rollback-edited-with-approval", rb)
listing("12-folder-after-rollback-to-generation-1")
quarantine = sorted((state / "quarantine").iterdir())
(OUT / "13-quarantine.txt").write_text(
    "\n".join(
        f"{p.name}/"
        + "".join(f"\n  {q.relative_to(p)}" for q in sorted(p.rglob("*")) if q.is_file())
        for p in quarantine
    )
    + "\n"
)

# 4. the original changes: STALE
original_file = stage.layout.personal / SKILL_REL / "SKILL.md"
text = original_file.read_text(encoding="utf-8")
original_file.write_text(text + "\nA line added to the original.\n", encoding="utf-8")
sh("14-update-after-the-original-changed", stage.convert_args("deploy", *extra))
sh("15-rollback-preview-stale", [*rb, "--preview"])
original_file.write_text(text, encoding="utf-8")

# 5. a process that dies in the middle of a rollback, and the recovery
approve_rollback(stage, root)
done = subprocess.run(  # noqa: S603 - this project's own interpreter and code, on test data
    [sys.executable, "-c", CHILD, "before_commit", *rb, "--format", "json"],
    capture_output=True,
    text=True,
    timeout=120,
)
print("child exit code", done.returncode)
(OUT / "16-process-died.txt").write_text(
    "A child process ran `scriptfy rollback` and exited at once (os._exit) after the old\n"
    "folder was moved aside and before the journal was told it was done.\n"
    f"[exit code {done.returncode}]\n"
)
listing("17-folder-after-the-death")
sh("18-rollback-preview-interrupted", [*rb, "--preview"])
sh("19-update-while-interrupted", stage.convert_args("deploy", *extra))
sh("20-recovery-without-approval", rb)
approve_rollback(stage, root)
sh("21-recovery-with-approval", rb)
listing("22-folder-after-recovery")
sh("23-recovery-again", [*rb, "--preview"])

# 6. the rollback to nothing, and no second one
approve_rollback(stage, root)
sh("24-rollback-removes-generation-1", rb)
listing("25-folder-after-removal")
sh("26-rollback-again", rb)

# 7. a real skill folder stays closed
real = base / "project" / ".claude" / "skills"
real.mkdir(parents=True, mode=0o755, exist_ok=True)
sh(
    "27-real-skill-folder-closed",
    [
        "rollback",
        stage.skill_id,
        "--target-root",
        str(real),
        *stage.layout.args(),
        "--state-dir",
        str(state),
        "--preview",
    ],
)

import shutil  # noqa: E402

shutil.copy(state / "deployments.json", OUT / "deployments.json")
if stage.original_tree() != original:
    raise SystemExit("the original skill changed")
print("original unchanged:", True)
