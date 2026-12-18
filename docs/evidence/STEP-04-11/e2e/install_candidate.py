"""Put the direct-argument candidate's five files into the staging folder of the world, and make
the manifest from the frozen plan (STEP 04-07).

    python install_candidate.py --world DIR

The files are the bytes of ``docs/examples/candidate-direct/csv-sales-summary-scriptfy/``. The
manifest names this plan and runs ``scripts/run.py --csv {input_path} --out {output_dir}``. The
staging folder must exist (``convert prepare``) and must hold no file yet.
"""

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
sys.path[:0] = [str(REPO), str(REPO / "src"), str(HERE)]

from tests import direct_helpers, staging_helpers  # noqa: E402

from scriptfy import plan, staging  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--world", required=True)
    world = Path(parser.parse_args().world)
    info = json.loads((world / "world.json").read_text())
    frozen = sorted((Path(info["state_dir"]) / "plans").glob("*.json"))
    if len(frozen) != 1:
        raise SystemExit("one frozen plan file is needed")
    record = plan.read_frozen(frozen[0])
    folder = staging.staging_dir(info["state_dir"], record["plan_hash"], info["alias"])
    if not folder.is_dir():
        raise SystemExit("run convert prepare first")
    if any(folder.iterdir()):
        raise SystemExit("the staging folder is not empty")
    for name in staging_helpers.FILES:
        staging_helpers.write(folder, name, (direct_helpers.CANDIDATE / name).read_bytes())
    manifest = direct_helpers.direct_manifest(record["plan"], folder)
    staging_helpers.put_manifest(folder, manifest)
    print(f"installed {len(staging_helpers.FILES)} files and the manifest in the staging folder")
    return 0


if __name__ == "__main__":
    sys.exit(main())
