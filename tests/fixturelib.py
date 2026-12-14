"""Read and materialise the synthetic fixtures in ``tests/fixtures``.

Fixtures are stored under ``dot-claude`` instead of ``.claude``. Claude Code
auto-loads ``.claude/skills`` from any subdirectory it touches, so a real
``.claude`` directory here would load the fixture skills (including the
malicious one) into a developer's session. Tests always copy a fixture into a
temporary directory first, renaming ``dot-claude`` to ``.claude`` on the way.
Nothing in this module writes under ``tests/fixtures`` except ``freeze``.

Usage to re-freeze after an approved change (see ADR 0002):
    ~/.venvs/scriptfy/bin/python -m tests.fixturelib freeze
"""

import hashlib
import json
import os
import shutil
import sys
from collections.abc import Callable
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = REPO_ROOT / "tests" / "fixtures"
CATALOG_PATH = FIXTURES_DIR / "catalog.json"
FROZEN_PATH = FIXTURES_DIR / "FROZEN.sha256"
DOT_CLAUDE = "dot-claude"
SYNCED_BUCKET = "00000000-0000-4000-8000-000000000001"
# Created by the OS or editors; never part of a fixture.
IGNORED_NAMES = {".DS_Store"}

# Inventory limits from design §6.2 (frozen in ADR 0002). catalog.json repeats them.
LIMITS = {
    "skill_md_bytes": 256 * 1024,
    "files": 200,
    "skill_bytes": 20 * 1024 * 1024,
    "scan_skills": 1000,
}


def load_catalog() -> dict:
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


def load_cases(name: str) -> dict:
    return json.loads((FIXTURES_DIR / "cases" / name / "cases.json").read_text(encoding="utf-8"))


def tree_digest(root: Path) -> dict[str, str]:
    """Map every regular file under ``root`` to its SHA-256. Refuse links and special files."""
    digest = {}
    for dirpath, dirnames, filenames in os.walk(root):
        for name in dirnames + filenames:
            path = Path(dirpath) / name
            if path.is_symlink():
                raise ValueError(f"symlink in fixture tree: {path}")
        for name in filenames:
            if name in IGNORED_NAMES:
                continue
            path = Path(dirpath) / name
            if not path.is_file():
                raise ValueError(f"special file in fixture tree: {path}")
            digest[path.relative_to(root).as_posix()] = hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
    return digest


def read_frozen() -> dict[str, str]:
    frozen = {}
    for line in FROZEN_PATH.read_text(encoding="utf-8").splitlines():
        sha, rel = line.split("  ", 1)
        frozen[rel] = sha
    return frozen


def freeze() -> None:
    digest = tree_digest(FIXTURES_DIR)
    digest.pop(FROZEN_PATH.name, None)
    lines = [f"{sha}  {rel}\n" for rel, sha in sorted(digest.items())]
    FROZEN_PATH.write_text("".join(lines), encoding="utf-8")


def _copy_tree(src: Path, dst: Path) -> None:
    dst.mkdir(parents=True)
    for entry in sorted(src.iterdir()):
        if entry.name in IGNORED_NAMES:
            continue
        if entry.is_symlink():
            raise ValueError(f"symlink in fixture tree: {entry}")
        target = dst / (".claude" if entry.name == DOT_CLAUDE else entry.name)
        if entry.is_dir():
            _copy_tree(entry, target)
        else:
            shutil.copyfile(entry, target)


def build_home(base: Path) -> Path:
    """Copy fixtures/home to ``base/home`` and add the empty sync staging directory."""
    home = base / "home"
    _copy_tree(FIXTURES_DIR / "home", home)
    (home / ".claude" / "skills" / "synced" / SYNCED_BUCKET / ".staging").mkdir()
    return home


def build_project(base: Path) -> Path:
    project = base / "project"
    _copy_tree(FIXTURES_DIR / "project", project)
    return project


def build_plugins(base: Path) -> Path:
    plugins = base / "plugins"
    _copy_tree(FIXTURES_DIR / "plugins", plugins)
    return plugins


def build_file_inventory_input(case: dict, work: Path) -> Path:
    """Lay out one file-inventory case under ``work`` and return the path to pass to the skill."""
    work.mkdir(parents=True)
    source = FIXTURES_DIR / "cases" / "file-inventory"
    kind = case["input_kind"]
    if kind == "missing":
        return work / "does-not-exist"
    if kind == "file":
        target = work / Path(case["input"]).name
        shutil.copyfile(source / case["input"], target)
        return target
    target = work / "input"
    _copy_tree(source / case["input"], target)
    for link in case.get("symlinks", []):
        (target / link["path"]).symlink_to(link["target"])
    return target


# ---------------------------------------------------------------- generated fixtures


def _write_skill(directory: Path, name: str, extra: str = "") -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    skill_md = directory / "SKILL.md"
    skill_md.write_text(
        f"---\nname: {name}\ndescription: Synthetic generated fixture {name}.\n---\n{extra}",
        encoding="utf-8",
    )
    return skill_md


def _padded_skill(directory: Path, name: str, size: int) -> None:
    skill_md = _write_skill(directory, name, "\n")
    head = skill_md.read_bytes()
    line = b"x" * 79 + b"\n"
    body = (line * (size // len(line) + 1))[: size - len(head)]
    skill_md.write_bytes(head + body)


def _symlink_skill_dir(base: Path) -> Path:
    skills = base / "skills"
    real = base / "outside" / "linked-skill"
    _write_skill(real, "linked-skill")
    skills.mkdir()
    (skills / "linked-skill").symlink_to(real, target_is_directory=True)
    return skills


def _symlink_skill_md(base: Path) -> Path:
    skills = base / "skills"
    outside = base / "outside"
    _write_skill(outside, "linked-md")
    (skills / "linked-md").mkdir(parents=True)
    (skills / "linked-md" / "SKILL.md").symlink_to(outside / "SKILL.md")
    return skills


def _symlink_inside_skill(base: Path) -> Path:
    skills = base / "skills"
    outside = base / "outside"
    outside.mkdir()
    (outside / "secret.md").write_text("Synthetic file outside the skill root.\n")
    _write_skill(skills / "has-link", "has-link")
    (skills / "has-link" / "references").mkdir()
    (skills / "has-link" / "references" / "escape.md").symlink_to(outside / "secret.md")
    return skills


def _skill_md_at_limit(base: Path) -> Path:
    _padded_skill(base / "skills" / "at-limit", "at-limit", LIMITS["skill_md_bytes"])
    return base / "skills"


def _skill_md_over_limit(base: Path) -> Path:
    _padded_skill(base / "skills" / "over-limit", "over-limit", LIMITS["skill_md_bytes"] + 1)
    return base / "skills"


def _many_files(base: Path, name: str, count: int) -> Path:
    skill = base / "skills" / name
    _write_skill(skill, name)
    (skill / "references").mkdir()
    for index in range(count - 1):
        (skill / "references" / f"note-{index:03d}.md").write_text(f"note {index}\n")
    return base / "skills"


def _files_at_limit(base: Path) -> Path:
    return _many_files(base, "many-files", LIMITS["files"])


def _files_over_limit(base: Path) -> Path:
    return _many_files(base, "too-many-files", LIMITS["files"] + 1)


def _skill_bytes_over_limit(base: Path) -> Path:
    skill = base / "skills" / "big-skill"
    skill_md = _write_skill(skill, "big-skill")
    (skill / "assets").mkdir()
    blob = skill / "assets" / "blob.bin"
    with blob.open("wb") as handle:  # sparse: fast to create, real st_size
        handle.truncate(LIMITS["skill_bytes"] + 1 - skill_md.stat().st_size)
    return base / "skills"


def _fifo_in_skill(base: Path) -> Path:
    skill = base / "skills" / "has-fifo"
    _write_skill(skill, "has-fifo")
    (skill / "references").mkdir()
    os.mkfifo(skill / "references" / "pipe")
    return base / "skills"


def _many_skills_100(base: Path) -> Path:
    for index in range(100):
        name = f"synthetic-{index:03d}"
        _padded_skill(base / "skills" / name, name, 10 * 1024)
    return base / "skills"


def _many_skills_over_scan_limit(base: Path) -> Path:
    for index in range(LIMITS["scan_skills"] + 1):
        name = f"tiny-{index:04d}"
        _write_skill(base / "skills" / name, name)
    return base / "skills"


GENERATED: dict[str, Callable[[Path], Path]] = {
    "gen/symlink-skill-dir": _symlink_skill_dir,
    "gen/symlink-skill-md": _symlink_skill_md,
    "gen/symlink-inside-skill": _symlink_inside_skill,
    "gen/skill-md-at-limit": _skill_md_at_limit,
    "gen/skill-md-over-limit": _skill_md_over_limit,
    "gen/files-at-limit": _files_at_limit,
    "gen/files-over-limit": _files_over_limit,
    "gen/skill-bytes-over-limit": _skill_bytes_over_limit,
    "gen/fifo-in-skill": _fifo_in_skill,
    "gen/many-skills-100": _many_skills_100,
    "gen/many-skills-over-scan-limit": _many_skills_over_scan_limit,
}


if __name__ == "__main__":
    if sys.argv[1:] != ["freeze"]:
        sys.exit("usage: python -m tests.fixturelib freeze")
    freeze()
    print(f"wrote {FROZEN_PATH.relative_to(REPO_ROOT)}")
