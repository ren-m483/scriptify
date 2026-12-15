"""Shared helpers for the STEP 02-03 classification tests (docs/evidence/STEP-02-03/)."""

import copy
import json
from pathlib import Path

from tests.provenance_helpers import Layout

SKILL_ID = "personal:aaaaaaaaaaaa/my-skill"
SOURCE_HASH = "sha256:" + "a" * 64


def ref(file: str = "SKILL.md", locator: str = "Steps") -> dict:
    return {"file": file, "locator": locator}


def unit(uid: str = "u1", determinism: str = "deterministic", **fields) -> dict:
    """One processing unit. ``judgment`` units carry the note that says what judgment stays."""
    base = {
        "unit_id": uid,
        "title": f"Step {uid}",
        "purpose": "Do one thing.",
        "inputs": ["a CSV file"],
        "outputs": ["a JSON object"],
        "conditions": [],
        "exceptions": [],
        "external_dependencies": [],
        "side_effects": [],
        "determinism": determinism,
        "judgment_note": "Write a polite reply." if determinism == "judgment" else None,
        "source_refs": [ref()],
        "verification": "Compare with the expected JSON.",
    }
    return base | fields


def technique(unit_ids: list[str], name: str = "python", rationale: str = "Fixed rules.") -> dict:
    return {"unit_ids": unit_ids, "technique": name, "rationale": rationale}


def scores(effect: int = 4, verifiability: int = 4, maintainability: int = 4) -> dict:
    def one(value: int, what: str) -> dict:
        return {"value": value, "rationale": f"{what} is {value} of 5."}

    return {
        "effect": one(effect, "effect"),
        "verifiability": one(verifiability, "verifiability"),
        "maintainability": one(maintainability, "maintainability"),
    }


def doc(
    units: list[dict] | None = None,
    *,
    skill_id: str = SKILL_ID,
    source_hash: str = SOURCE_HASH,
    claimed: str | None = None,
    techniques: list[dict] | None = None,
    label: str = "claude-test",
    kind: str = "llm",
    blockers: list[dict] | None = None,
    **score_values: int,
) -> dict:
    """A valid analysis document. By default: two deterministic units, type A."""
    units = units if units is not None else [unit("u1"), unit("u2")]
    if techniques is None:
        techniques = [
            technique(
                [u["unit_id"]], "python" if u.get("determinism") == "deterministic" else "claude"
            )
            for u in units
        ]
    kinds = {u.get("determinism") for u in units}
    if claimed is None:
        claimed = (
            "A" if kinds == {"deterministic"} else ("C" if "deterministic" not in kinds else "B")
        )
    return {
        "schema_version": 1,
        "skill_id": skill_id,
        "source_hash": source_hash,
        "analyst": {"kind": kind, "label": label},
        "claimed_type": claimed,
        "units": units,
        "techniques": techniques,
        "scores": scores(**score_values),
        "blockers": blockers or [],
    }


def blocker(category: str = "environment", detail: str = "Needs a GUI application.") -> dict:
    return {"category": category, "detail": detail, "source_refs": [ref()]}


def raw(document: dict) -> bytes:
    return json.dumps(document, ensure_ascii=False).encode("utf-8")


def changed(document: dict, **fields) -> dict:
    """A deep copy of ``document`` with top-level ``fields`` replaced."""
    return copy.deepcopy(document) | fields


# --- the four self-authored fixture skills, as an analyst would describe them


def csv_doc(skill_id: str, source_hash: str, **kwargs) -> dict:
    units = [unit(f"u{i}") for i in range(1, 6)]
    for i, u in enumerate(units, start=1):
        u["source_refs"] = [ref("SKILL.md", f"Steps {i}")]
    return doc(units, skill_id=skill_id, source_hash=source_hash, claimed="A", **kwargs)


def inventory_doc(skill_id: str, source_hash: str, **kwargs) -> dict:
    units = [unit(f"u{i}", inputs=["a folder path"]) for i in range(1, 6)]
    for i, u in enumerate(units, start=1):
        u["source_refs"] = [ref("SKILL.md", f"Steps {i}")]
    return doc(units, skill_id=skill_id, source_hash=source_hash, claimed="A", **kwargs)


def triage_doc(skill_id: str, source_hash: str, **kwargs) -> dict:
    units = [unit(f"u{i}") for i in range(1, 5)] + [unit("u5", "judgment")]
    for i, u in enumerate(units, start=1):
        u["source_refs"] = [ref("SKILL.md", f"Steps {i}")]
    techniques = [technique(["u1", "u2", "u3", "u4"]), technique(["u5"], "claude", "AI judgment.")]
    return doc(
        units, skill_id=skill_id, source_hash=source_hash, claimed="B", techniques=techniques,
        **kwargs,
    )  # fmt: skip


def essay_doc(skill_id: str, source_hash: str, **kwargs) -> dict:
    units = [unit(f"u{i}", "judgment") for i in range(1, 6)]
    for i, u in enumerate(units, start=1):
        u["source_refs"] = [ref("SKILL.md", f"Step {i}")]
    kwargs.setdefault("effect", 1)
    techniques = [technique([u["unit_id"] for u in units], "claude", "All judgment.")]
    return doc(
        units,
        skill_id=skill_id,
        source_hash=source_hash,
        claimed="C",
        techniques=techniques,
        **kwargs,
    )


FIXTURE_DOCS = {
    "csv-sales-summary": csv_doc,
    "file-inventory": inventory_doc,
    "inquiry-triage": triage_doc,
    "essay-feedback": essay_doc,
}


def fixture_doc(layout: Layout, rel: str, **kwargs) -> dict:
    """The analysis of the fixture skill ``personal/rel`` with its real ID and hash."""
    report = layout.scan()
    (found,) = [
        s for s in report["skills"] if s["scope"] == "personal" and s["relative_path"] == rel
    ]
    return FIXTURE_DOCS[rel](found["skill_id"], found["content_hash"], **kwargs)


def write_doc(directory: Path, document: dict, name: str = "analysis.json") -> Path:
    path = directory / name
    path.write_bytes(raw(document))
    return path


# --- the command line (integration tests)


def classify_args(layout: Layout, *extra: str) -> list[str]:
    return ["classify", *layout.args(), "--state-dir", str(layout.state), *extra]
