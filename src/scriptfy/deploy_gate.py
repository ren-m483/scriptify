"""Gathering the facts the application and rollback gates judge (STEPs 04-03, 04-04).

``gather`` reads what ``scriptfy.deployment.decide`` needs from the ledgers, the original skill
and the target folder, and writes nothing. ``scriptfy convert deploy`` and the approval dialog
of ``scriptfy approve --operation deploy`` both use it, so they judge the same facts in the same
way. ``gather_rollback`` does the same for ``scriptfy rollback`` and ``scriptfy approve
--operation rollback``: what is applied, in what state the folder is, what a rollback would do,
what edits there are, and what an approval would be tied to. Starting a program or running a
candidate is not done here.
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


def original_dir(skill: dict, roots: list[inventory.Root]) -> Path | None:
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
    inspected: dict | None = None, host_python: dict | None = None,
) -> dict:  # fmt: skip
    """The facts for ``deployment.decide`` and what the preview and the approval show.

    ``host_python`` is what was read from the python3 of this computer (``{"found", "reason"}``);
    it is judged against the candidate's declared minimum only when the candidate is judged
    (``inspected`` is given). Nothing is started here.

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

    original = original_dir(skill, roots)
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
    rid = deployment.root_id(root_facts["resolved"])
    live = deploy_ledger.live(d_records, skill_id, alias, rid)
    observed = None
    conflict = None
    entries: list[str] = []
    if problem is None:
        entries = deployer.list_entries(root_facts["resolved"])
        observed = deployer.observe(
            root_facts["resolved"], alias, verify_tree=tree_hash,
            artifact_hash=live["artifact_hash"] if live is not None else None,
        )  # fmt: skip
    folder = "absent" if observed is None else observed["kind"]
    if folder == "dir":
        folder = "clean" if observed["clean"] else "edited"
    placed = deployment.classify(
        {
            "ledger": deployments.status,
            "unfinished": bool(deploy_ledger.unfinished(d_records, skill_id)),
            "live": live, "folder": folder,
            "entry": any(e.casefold() == alias.casefold() for e in entries),
            "original_hash": skill.get("content_hash"),
        }
    )  # fmt: skip
    if problem is None:
        # What Scriptfy applied (or began to apply) is in the folder on purpose: only another
        # skill's name can be in the way, and an unfinished transaction is said as such.
        conflict = deployment.conflict_problem(
            [] if placed["state"] in ("DEPLOYED", "EDITED", "MISSING", "INTERRUPTED") else entries,
            alias,
            names,
        )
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
        "stale": skill.get("content_hash") != document["source"]["source_hash"],
        "state": placed["state"],
        "candidate_hash": digest_of,
        "live_candidate": live["candidate_hash"] if live is not None else None,
    }
    if inspected is not None:
        facts["host_python"] = deployment.host_python_fact(inspected.get("min_python"), host_python)
    return {
        "facts": facts,
        "live": live,
        "state": placed,
        "observed": observed,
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


def listing_of(files: dict[str, bytes]) -> dict[str, str]:
    return {name: "sha256:" + hashlib.sha256(raw).hexdigest() for name, raw in files.items()}


def _stored(state_dir, record: dict | None):
    """The files of a stored generation, or ``None`` if it is missing or no longer matches."""
    if record is None:
        return None
    try:
        return deployer.read_generation(
            state_dir, record["deployment_id"], expect_hash=record["candidate_hash"],
            verify_tree=tree_hash,
        )  # fmt: skip
    except deployer.DeployError:
        return None


def gather_rollback(
    *, state_dir, skill_id: str, original_hash, original_dirs, scanned_dirs, target_root: str,
    alias: str | None = None,
) -> dict:  # fmt: skip
    """What a rollback (or the recovery of an unfinished transaction) of a skill's alias in
    ``target_root`` would meet, and what it would do. Writes nothing.

    ``original_hash`` is the original's content hash now (``None`` if it is not found) and
    ``original_dirs`` its folders (empty if it is not found). Without ``alias`` the one alias
    applied (or unfinished) in the folder is taken; more than one is ``ambiguous``. Returns
    ``facts`` (for ``deployment.decide_rollback``) and what the preview, the approval and the
    work itself need: ``alias``, ``kind`` (``rollback`` or ``recover``, what an approval is for),
    ``verb`` (``remove``, ``restore``, ``close`` or ``recover``), ``live``, ``started``,
    ``observed``, ``expected_state``, ``binding``, ``approval`` (the plan and candidate hash an
    approval carries), ``diff``, ``quarantine``, ``restore_files``, ``restore_hash``,
    ``generation``, ``previous_generation`` and ``root``.
    """
    deployments = deploy_ledger.read(state_dir)
    records = deployments.records if deployments.status in deployment.TRUSTED else []
    root_facts = deployer.root_facts(target_root)
    ctx = {
        "uid": os.getuid(),
        "homes": _homes(),
        "original_dirs": [os.path.realpath(d) for d in original_dirs],
        "scanned_dirs": [os.path.realpath(d) for d in scanned_dirs],
        "state_dir": os.path.realpath(state_dir),
    }
    problem = deployment.root_problem(root_facts, ctx)
    rid = deployment.root_id(root_facts["resolved"])
    root = {
        "root_id": rid,
        "folder": os.path.basename(root_facts["given"].rstrip("/")) or "?",
        "resolved": root_facts["resolved"],
    }
    found: dict = {
        "alias": None, "kind": None, "verb": None, "live": None, "started": None,
        "observed": None, "expected_state": None, "binding": None, "approval": None,
        "diff": None, "quarantine": None, "restore_files": None, "restore_hash": None,
        "generation": None, "previous_generation": None, "root": root,
    }  # fmt: skip
    facts = {
        "ledger": deployments.status, "original_found": bool(original_dirs),
        "root": problem, "ambiguous": False, "state": {"state": "NOT_APPLIED", "stale": None},
        "live": None, "archive_ok": True, "saveable": True, "recovery": None,
    }  # fmt: skip
    found["facts"] = facts
    if deployments.status not in deployment.TRUSTED:
        facts["state"] = {"state": "UNTRUSTED", "stale": None}
        return found
    if problem is not None:
        return found
    mine = [r for r in records if r["skill_id"] == skill_id and r["target_root_id"] == rid]
    unfinished = deploy_ledger.unfinished(records, skill_id)
    active = sorted(
        {r["alias"] for r in mine}
        & (
            {a for a in {r["alias"] for r in mine} if deploy_ledger.live(records, skill_id, a, rid)}
            | {u["alias"] for u in unfinished if u["target_root_id"] == rid}
        )
    )
    facts["ambiguous"] = alias is None and len(active) > 1
    chosen = alias if alias is not None else (active[0] if len(active) == 1 else None)
    if chosen is None:
        return found
    live = deploy_ledger.live(records, skill_id, chosen, rid)
    started = next(
        (u for u in unfinished if u["alias"] == chosen and u["target_root_id"] == rid), None
    )
    resolved = root_facts["resolved"]
    seen = deployer.observe(
        resolved, chosen, verify_tree=tree_hash,
        artifact_hash=live["artifact_hash"] if live is not None else None,
    )  # fmt: skip
    entries = deployer.list_entries(resolved)
    folder = seen["kind"]
    if folder == "dir":
        folder = "clean" if seen["clean"] else "edited"
    state = deployment.classify(
        {
            "ledger": deployments.status, "unfinished": started is not None, "live": live,
            "folder": folder, "entry": any(e.casefold() == chosen.casefold() for e in entries),
            "original_hash": original_hash,
        }
    )  # fmt: skip
    facts["state"] = state
    facts["live"] = live
    found |= {
        "alias": chosen,
        "live": live,
        "started": started,
        "observed": seen,
        "expected_state": seen["state_hash"],
    }
    if state["state"] in ("NOT_APPLIED", "UNMANAGED"):
        return found
    seen_hash = seen["state_hash"] or "absent"
    if state["state"] == "INTERRUPTED":
        _recovery(found, facts, records, started, live, seen, resolved, rid, state_dir, seen_hash)
        return found
    previous = live["previous_generation"]
    found |= {
        "kind": "rollback",
        "verb": "remove" if previous is None else "restore",
        "generation": live["generation"],
        "previous_generation": previous,
        "approval": {"plan_hash": live["plan_hash"], "candidate_hash": live["candidate_hash"]},
        "binding": deployment.rollback_binding("rollback", live["deployment_id"], seen_hash, rid),
    }
    if state["state"] == "MISSING" and previous is None:
        found["verb"] = "close"
    if previous is not None:
        brought = deploy_ledger.generation_record(records, skill_id, chosen, rid, previous)
        files = _stored(state_dir, brought)
        facts["archive_ok"] = files is not None
        found["restore_files"] = files
        found["restore_hash"] = brought["candidate_hash"] if brought is not None else None
    if state["state"] == "EDITED":
        stored = _stored(state_dir, live)
        facts["archive_ok"] = facts["archive_ok"] and stored is not None
        facts["saveable"] = deployer.savable(Path(resolved) / chosen)
        found["quarantine"] = deployment.quarantine_name(seen["state_hash"])
        if stored is not None:
            found["diff"] = deployment.listing_diff(
                listing_of(stored), seen["listing"], seen["unsupported"]
            )
    return found


def _recovery(found, facts, records, started, live, seen, resolved, rid, state_dir, seen_hash):
    before = live["artifact_hash"] if live is not None else None
    if started["action"] == "apply":
        after = started["candidate_hash"]

        def untouched(now):
            return now["hash"] == before if before is not None else now["kind"] == "absent"
    else:
        brought = deploy_ledger.generation_record(
            records, started["skill_id"], started["alias"], rid, started["previous_generation"]
        ) if started["previous_generation"] is not None else None  # fmt: skip
        after = brought["candidate_hash"] if brought is not None else None

        def untouched(now):
            return (
                deployment.rollback_binding(
                    "rollback", live["deployment_id"], now["state_hash"] or "absent", rid
                )
                == started["binding_hash"]
            )

    plan = deployment.plan_recovery(
        deployer.recovery_facts(Path(resolved), started, seen, before, after, untouched)
    )
    facts["recovery"] = plan
    if "restore_archive" in plan["steps"]:
        facts["archive_ok"] = _stored(state_dir, live) is not None
    found |= {
        "kind": "recover",
        "verb": "recover",
        "generation": started["generation"],
        "previous_generation": started["previous_generation"],
        "approval": {
            "plan_hash": started["plan_hash"],
            "candidate_hash": started["candidate_hash"],
        },
        "binding": deployment.rollback_binding("recover", started["deployment_id"], seen_hash, rid),
        "before": before,
        "after": after,
        "is_untouched": untouched,
    }
