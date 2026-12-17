"""STEP 04-03 demo: `convert deploy` in a temporary layout and a temporary test skill folder.
The validation and benchmark records are written by test helpers (TEST-ONLY: not a run, not a
measurement), and the approvals by a test helper (not a person's approval). Output goes to
docs/evidence/STEP-04-03/demo/."""

import contextlib
import io
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, "/Users/murairen/Projects/Scriptfy")
home = tempfile.mkdtemp(prefix="scriptfy-demo-home-")
os.environ["HOME"] = home
os.environ["XDG_STATE_HOME"] = home + "/state"

from tests.integration.test_benchmark_cli import validated  # noqa: E402
from tests.integration.test_deploy_cli import benchmarked, free_the_alias, make_root  # noqa: E402
from tests.staging_helpers import Stage  # noqa: E402

from scriptfy import benchmark_ledger, cli, deployment  # noqa: E402

OUT = Path("/Users/murairen/Projects/Scriptfy/docs/evidence/STEP-04-03/demo")
OUT.mkdir(exist_ok=True)
base = Path(tempfile.mkdtemp(prefix="scriptfy-demo-"))
stage = Stage(base)
free_the_alias(stage)
stage.freeze()
stage.install()
root = make_root(stage, "test-skill-root")


def sh(name, args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(args)
    shown = " ".join(a.replace(str(base), "<tmp>") for a in args)
    text = f"$ scriptfy {shown}\n\n{out.getvalue()}"
    if err.getvalue():
        text += f"\n[stderr]\n{err.getvalue()}"
    text += f"\n[exit code {code}]\n"
    (OUT / f"{name}.txt").write_text(
        text.replace(str(base), "<tmp>").replace(home, "<tmp-home>"), encoding="utf-8"
    )
    print(name, code)
    return code


def listing(name):
    lines = [
        str(p.relative_to(root)) + ("/" if p.is_dir() else "") for p in sorted(root.rglob("*"))
    ]
    (OUT / f"{name}.txt").write_text("\n".join(lines) + "\n" if lines else "(empty)\n")


extra = ["--target-root", str(root)]
candidate = validated(stage)
sh("01-deploy-before-the-benchmark", stage.convert_args("deploy", *extra, "--preview"))
benchmarked(stage, candidate, "hold")
sh("02-deploy-held-candidate", stage.convert_args("deploy", *extra, "--preview"))
benchmarked(stage, candidate, "pass")  # TEST-ONLY record
sh("03-preview-ready-candidate", stage.convert_args("deploy", *extra, "--preview"))
sh("04-apply-without-approval", stage.convert_args("deploy", *extra))
latest = benchmark_ledger.read(stage.layout.state).records[-1]
binding = deployment.binding_hash(
    latest["hash"], stage.alias, deployment.root_id(os.path.realpath(root))
)
stage.grant(stage.digest, operation="deploy", candidate_hash=candidate, binding_hash=binding)
original = stage.original_tree()
sh("05-apply-with-approval", stage.convert_args("deploy", *extra))
listing("06-folder-after-apply")
if stage.original_tree() != original:
    raise SystemExit("the original skill changed")
sh("07-apply-again-conflict", stage.convert_args("deploy", *extra))
real = base / "project" / ".claude" / "skills"
real.mkdir(parents=True, mode=0o755, exist_ok=True)
sh(
    "08-real-skill-folder-closed",
    stage.convert_args("deploy", "--target-root", str(real), "--preview"),
)
shutil.copy(stage.layout.state / "deployments.json", OUT / "deployments.json")
print("original unchanged:", True)
