"""Gathering the facts the application gates judge (STEP 04-03).

``gather`` reads what ``scriptfy.deployment.decide`` needs from the ledgers, the original skill
and the target folder, and writes nothing. ``scriptfy convert deploy`` and the approval dialog
of ``scriptfy approve --operation deploy`` both use it, so they judge the same facts in the same
way. Starting a program or running a candidate is not done here.
"""

# lstat and listdir are used by name on purpose
# ruff: noqa: PTH111, PTH119, PTH208, SIM105

import hashlib
import json
import os
import pwd
import stat
from pathlib import Path

from scriptfy import (
    benchmark_ledger,
    deploy_ledger,
    deployer,
    deployment,
    frontmatter,
    inventory,
    plan,
    staging,
    validation_ledger,
)

MAX_SKILL_MD = 1024 * 1024


def _homes() -> list[str]:
    homes = {os.path.realpath(os.path.expanduser("~"))}
    try:
        homes.add(os.path.realpath(pwd.getpwuid(os.getuid()).pw_dir))
    except KeyError:
        pass
    return sorted(homes)


def _original_dir(skill: dict, roots: list[inventory.Root]) -> Path | None:
    by_id = {inventory.root_id(r): r for r in roots}
    root = by_id.get(skill["root_id"])
    return None if root is None else root.skills_dir / skill["relative_path"]


def original_keys(folder: Path | None) -> list[str] | None:
    """The restricting frontmatter keys of the original's ``SKILL.md`` (``None`` if unreadable)."""
    if folder is None:
        return None
    try:
        raw = plan.read_bytes(folder / "SKILL.md", MAX_SKILL_MD)
    except plan.PlanError:
        return None
    parsed = frontmatter.parse(raw, folder.name)
    if parsed.data is None:
        return [] if "missing_frontmatter" in parsed.problems else None
    return deployment.restriction_keys(parsed.data)


def gather(
    *, state_dir, skill_id: str, digest: str, document: dict, skill: dict, report: dict,
    roots: list[inventory.Root], target_root: str, candidate_hash: str | None,
    inspected: dict | None = None,
) -> dict:  # fmt: skip
    """The facts for ``deployment.decide`` and what the preview and the approval show.

    ``inspected`` is the result of ``staging.inspect`` of the candidate's folder; without it
    (the approval dialog) the folder is not judged and ``candidate_hash`` is taken as given.
    Returns ``{"facts": ..., "records": {...}, "root": {...}, "binding": str | None}``.
    """
    validations = validation_ledger.read(state_dir)
    benchmarks = benchmark_ledger.read(state_dir)
    deployments = deploy_ledger.read(state_dir)
    trusted = deployment.TRUSTED
    v_records = validations.records if validations.status in trusted else []
    b_records = benchmarks.records if benchmarks.status in trusted else []
    d_records = deployments.records if deployments.status in trusted else []
    digest_of = candidate_hash if inspected is None else inspected["candidate_hash"]
    recorded = {
        v["candidate_hash"]
        for v in v_records
        if v["skill_id"] == skill_id and v["plan_hash"] == digest and v["verdict"] == "pass"
    }
    state = "ok" if inspected is None else deployment.candidate_state(inspected, recorded)
    validation = next(
        (
            v
            for v in reversed(v_records)
            if v["skill_id"] == skill_id
            and v["plan_hash"] == digest
            and v["candidate_hash"] == digest_of
            and v["verdict"] == "pass"
        ),
        None,
    )
    newest = benchmark_ledger.latest(b_records, skill_id, digest, digest_of) if digest_of else None
    ready = bool(digest_of) and benchmark_ledger.ready(
        b_records, v_records, skill_id, digest, digest_of
    )

    original = _original_dir(skill, roots)
    keys = original_keys(original)
    restrictions = ["frontmatter"] if keys is None else keys

    root_facts = deployer.root_facts(target_root)
    ctx = {
        "uid": os.getuid(),
        "homes": _homes(),
        "original_dirs": [os.path.realpath(original)] if original is not None else [],
        "scanned_dirs": [os.path.realpath(r.skills_dir) for r in roots],
        "state_dir": os.path.realpath(state_dir),
    }
    problem = deployment.root_problem(root_facts, ctx)
    alias = document["deploy"]["alias"]
    names = [n for s in report["skills"] for n in (s.get("name"), s.get("invocation_name")) if n]
    conflict = None
    if problem is None:
        conflict = deployment.conflict_problem(
            deployer.list_entries(root_facts["resolved"]), alias, names
        )
    rid = deployment.root_id(root_facts["resolved"])
    binding = deployment.binding_hash(newest["hash"], alias, rid) if newest is not None else None
    facts = {
        "candidate": state,
        "ledgers": {
            "validations": validations.status,
            "benchmarks": benchmarks.status,
            "deployments": deployments.status,
        },
        "validation": validation,
        "benchmark": newest,
        "ready": ready,
        "restrictions": restrictions,
        "alias": {"plan": alias, "original_name": skill.get("name")},
        "root": problem,
        "conflict": conflict,
        "interrupted": bool(deploy_ledger.unfinished(d_records, skill_id)),
    }
    return {
        "facts": facts,
        "records": {"validation": validation, "benchmark": newest},
        "root": {
            "root_id": rid,
            "folder": os.path.basename(root_facts["given"].rstrip("/")) or "?",
            "resolved": root_facts["resolved"],
        },  # fmt: skip
        "binding": binding,
    }


def tree_hash(folder) -> str:
    """The candidate hash of what is in ``folder``, read back from the disk.

    Only regular files count, and a link, a special file or a folder-turned-file is an error;
    the manifest is read from the folder too. This is what a copy is checked against, before and
    after it is put in place.
    """
    root = Path(folder)
    hashes: dict[str, str] = {}
    manifest = None
    stack = [("", root)]
    while stack:
        prefix, current = stack.pop()
        for name in sorted(os.listdir(current)):
            path = current / name
            info = os.lstat(path)
            relative = prefix + name
            if stat.S_ISDIR(info.st_mode):
                stack.append((relative + "/", path))
            elif stat.S_ISREG(info.st_mode):
                raw = plan.read_bytes(path, staging.MAX_FILE)
                if relative == staging.MANIFEST:
                    manifest = json.loads(raw.decode("utf-8"))
                else:
                    hashes[relative] = "sha256:" + hashlib.sha256(raw).hexdigest()
            else:
                raise ValueError("the folder holds something that is not a file")
    if not isinstance(manifest, dict):
        raise ValueError("the folder has no readable manifest")
    return staging.candidate_hash(hashes, manifest)
