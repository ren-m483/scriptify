"""AT-0403-05, -08: what the gate reads back from the disk (STEP 04-03).

``tree_hash`` is what a copy is checked against, before and after it is put in place: it must
give the candidate hash of exactly what is in the folder, and it must refuse anything that is
not a plain file. ``original_keys`` reads the restricting keys of the original's SKILL.md.
"""

import hashlib
import json
import os

import pytest

from scriptfy import deploy_gate, deployer, staging

MANIFEST = {"schema_version": 1, "candidate_hash": None, "files": ["SKILL.md", "scripts/run.py"]}


def sha(raw: bytes) -> str:
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def put(folder, name, raw: bytes):
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)


def candidate(folder, files: dict[str, bytes], manifest=MANIFEST):
    for name, raw in files.items():
        put(folder, name, raw)
    put(folder, staging.MANIFEST, json.dumps(manifest).encode())


FILES = {"SKILL.md": b"---\nname: a\n---\n", "scripts/run.py": b"print(1)\n"}


def test_the_tree_hash_is_the_candidate_hash_of_what_is_in_the_folder(tmp_path):
    candidate(tmp_path, FILES)
    expected = staging.candidate_hash({n: sha(raw) for n, raw in FILES.items()}, MANIFEST)
    assert deploy_gate.tree_hash(tmp_path) == expected


def test_the_hash_of_the_manifest_is_not_part_of_what_it_hashes_but_the_rest_of_it_is(tmp_path):
    candidate(tmp_path, FILES)
    first = deploy_gate.tree_hash(tmp_path)
    put(
        tmp_path,
        staging.MANIFEST,
        json.dumps(MANIFEST | {"candidate_hash": "sha256:" + "1" * 64}).encode(),
    )
    assert deploy_gate.tree_hash(tmp_path) == first  # its own hash does not count
    put(tmp_path, staging.MANIFEST, json.dumps(MANIFEST | {"files": ["x"]}).encode())
    assert deploy_gate.tree_hash(tmp_path) != first  # the rest of it does


def test_a_changed_or_an_extra_file_changes_the_hash(tmp_path):
    candidate(tmp_path, FILES)
    first = deploy_gate.tree_hash(tmp_path)
    put(tmp_path, "scripts/run.py", b"print(2)\n")
    assert deploy_gate.tree_hash(tmp_path) != first
    put(tmp_path, "scripts/run.py", FILES["scripts/run.py"])
    assert deploy_gate.tree_hash(tmp_path) == first
    put(tmp_path, "extra.txt", b"x")
    assert deploy_gate.tree_hash(tmp_path) != first


def test_a_link_or_a_special_file_is_an_error_not_a_hash(tmp_path):
    candidate(tmp_path, FILES)
    (tmp_path / "link").symlink_to(tmp_path / "SKILL.md")
    with pytest.raises(ValueError, match="not a file"):
        deploy_gate.tree_hash(tmp_path)
    (tmp_path / "link").unlink()
    os.mkfifo(tmp_path / "pipe")
    with pytest.raises(ValueError, match="not a file"):
        deploy_gate.tree_hash(tmp_path)


def test_a_folder_without_a_manifest_or_with_a_broken_one_is_an_error(tmp_path):
    for name, raw in FILES.items():
        put(tmp_path, name, raw)
    with pytest.raises(ValueError, match="manifest"):
        deploy_gate.tree_hash(tmp_path)
    put(tmp_path, staging.MANIFEST, b"[1, 2]")
    with pytest.raises(ValueError, match="manifest"):
        deploy_gate.tree_hash(tmp_path)
    put(tmp_path, staging.MANIFEST, b"{not json")
    with pytest.raises(ValueError):
        deploy_gate.tree_hash(tmp_path)


def test_the_tree_hash_of_what_the_deployer_wrote_is_the_hash_of_what_it_was_given(tmp_path):
    files = FILES | {staging.MANIFEST: json.dumps(MANIFEST).encode()}
    target = tmp_path / "out"
    target.mkdir()
    deployer._write_tree(target, files)  # noqa: SLF001
    deployer._open_up(target)  # noqa: SLF001
    expected = staging.candidate_hash({n: sha(raw) for n, raw in FILES.items()}, MANIFEST)
    assert deploy_gate.tree_hash(target) == expected


# --- the original's restricting keys


def skill(folder, text: str | bytes | None):
    folder.mkdir()
    if text is not None:
        (folder / "SKILL.md").write_bytes(text if isinstance(text, bytes) else text.encode())
    return folder


def test_a_missing_folder_or_skill_file_is_unreadable_not_free_of_restrictions(tmp_path):
    assert deploy_gate.original_keys(None) is None
    assert deploy_gate.original_keys(skill(tmp_path / "empty", None)) is None


def test_a_skill_file_that_cannot_be_parsed_is_unreadable(tmp_path):
    assert deploy_gate.original_keys(skill(tmp_path / "bad", "---\nname: [unclosed\n---\n")) is None
    assert deploy_gate.original_keys(skill(tmp_path / "binary", b"\xff\xfe---\n")) is None


def test_the_restricting_keys_are_listed_in_a_fixed_order(tmp_path):
    folder = skill(
        tmp_path / "s",
        "---\nname: s\ndescription: d\nmodel: x\nallowed-tools: Read\ncolor: red\n---\nbody\n",
    )
    assert deploy_gate.original_keys(folder) == ["allowed-tools", "model"]


def test_a_skill_without_restrictions_has_none(tmp_path):
    assert (
        deploy_gate.original_keys(skill(tmp_path / "s", "---\nname: s\ndescription: d\n---\n"))
        == []
    )
