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


# =============================================================== STEP 04-04: gather_rollback

from scriptfy import deploy_ledger, deployment  # noqa: E402 - the rest of the file's imports

SKILL_ID = "personal:aaaaaaaaaaaa/tool"
ALIAS = "tool-scriptfy"
PLAN = "sha256:" + "a" * 64
BENCH = "sha256:" + "b" * 64
BIND = "sha256:" + "d" * 64
SRC = "sha256:" + "5" * 64
APPROVAL = "7" * 32


def gen_files(label: str) -> dict[str, bytes]:
    return {
        "SKILL.md": f"---\nname: tool\n---\n{label}\n".encode(),
        "scripts/run.py": f"print({label!r})\n".encode(),
        staging.MANIFEST: json.dumps(MANIFEST).encode(),
    }


def files_hash(tmp_path, files) -> str:
    folder = tmp_path / f"hash-{len(list(tmp_path.iterdir()))}"
    folder.mkdir()
    for name, raw in files.items():
        put(folder, name, raw)
    return deploy_gate.tree_hash(folder)


class Env:
    def __init__(self, tmp_path):
        self.tmp = tmp_path
        self.state = tmp_path / "state"
        self.root = tmp_path / "skills"
        self.root.mkdir(mode=0o755)
        self.originals = tmp_path / "original"
        self.originals.mkdir()
        self.scanned = tmp_path / "scanned"
        self.scanned.mkdir()
        self.rid = deployment.root_id(os.path.realpath(self.root))

    def start_args(self, candidate, source=SRC):
        return {
            "skill_id": SKILL_ID, "plan_hash": PLAN, "candidate_hash": candidate,
            "benchmark_record_hash": BENCH, "binding_hash": BIND, "approval_id": APPROVAL,
            "alias": ALIAS, "target_root_id": self.rid, "source_hash": source,
        }  # fmt: skip

    def apply(self, label, source=SRC):
        files = gen_files(label)
        digest = files_hash(self.tmp, files)

        def end(started, state, **kw):
            return deploy_ledger.finish(self.state, started, state, **kw)

        def archive(started):
            return deployer.store_generation(
                self.state, started["deployment_id"], files, expect_hash=digest,
                verify_tree=deploy_gate.tree_hash,
            )  # fmt: skip

        live = deploy_ledger.live(deploy_ledger.read(self.state).records, SKILL_ID, ALIAS, self.rid)
        if live is None:
            return deployer.apply(
                self.state, self.root, ALIAS, files, candidate_hash=digest,
                verify_tree=deploy_gate.tree_hash,
                begin=lambda: deploy_ledger.start(self.state, **self.start_args(digest, source)),
                end=end, archive=archive,
            )  # fmt: skip
        seen = deployer.observe(
            self.root, ALIAS, verify_tree=deploy_gate.tree_hash, artifact_hash=live["artifact_hash"]
        )
        return deployer.replace(
            self.state, self.root, ALIAS, files, expected_state=seen["state_hash"],
            observe=lambda: deployer.observe(
                self.root, ALIAS, verify_tree=deploy_gate.tree_hash,
                artifact_hash=live["artifact_hash"],
            ),
            verify_tree=deploy_gate.tree_hash, candidate_hash=digest, gate=lambda: APPROVAL,
            begin=lambda approval: deploy_ledger.start(
                self.state, **self.start_args(digest, source)
            ),
            end=end, archive=archive,
        )  # fmt: skip

    def gather(self, **change):
        args = {
            "state_dir": self.state, "skill_id": SKILL_ID, "original_hash": SRC,
            "original_dirs": [str(self.originals)], "scanned_dirs": [str(self.scanned)],
            "target_root": str(self.root),
        }  # fmt: skip
        return deploy_gate.gather_rollback(**(args | change))


@pytest.fixture
def env(tmp_path):
    return Env(tmp_path)


def test_with_nothing_applied_there_is_nothing_to_roll_back(env):
    found = env.gather()
    assert found["facts"]["state"] == {"state": "NOT_APPLIED", "stale": None}
    assert found["alias"] is None and found["binding"] is None and found["kind"] is None
    assert deployment.decide_rollback(found["facts"])["code"] == "nothing_to_roll_back"


def test_a_clean_first_generation_is_removed_and_the_approval_is_tied_to_what_was_seen(env):
    applied = env.apply("one")["deployment"]
    found = env.gather()
    assert found["facts"]["state"] == {"state": "DEPLOYED", "stale": False}
    assert found["alias"] == ALIAS and found["kind"] == "rollback" and found["verb"] == "remove"
    assert found["generation"] == 1 and found["previous_generation"] is None
    assert found["approval"] == {"plan_hash": PLAN, "candidate_hash": applied["candidate_hash"]}
    seen = deployer.observe(
        env.root, ALIAS, verify_tree=deploy_gate.tree_hash, artifact_hash=applied["artifact_hash"]
    )
    assert found["binding"] == deployment.rollback_binding(
        "rollback", applied["deployment_id"], seen["state_hash"], env.rid
    )
    assert found["expected_state"] == seen["state_hash"]
    assert deployment.decide_rollback(found["facts"]) is None
    assert found["diff"] is None and found["quarantine"] is None


def test_the_second_generation_is_rolled_back_to_the_first_whose_files_are_read_from_the_store(env):
    env.apply("one")
    second = env.apply("two")["deployment"]
    found = env.gather()
    assert found["verb"] == "restore" and found["generation"] == 2
    assert found["previous_generation"] == 1
    assert found["restore_files"] == gen_files("one")
    assert found["restore_hash"] == files_hash(env.tmp, gen_files("one"))
    assert found["approval"]["candidate_hash"] == second["candidate_hash"]
    assert deployment.decide_rollback(found["facts"]) is None


def test_a_stored_copy_that_no_longer_matches_stops_the_rollback_before_any_approval(env):
    first = env.apply("one")["deployment"]
    env.apply("two")
    (env.state / deployer.GENERATIONS / first["deployment_id"] / "SKILL.md").write_bytes(b"x")
    found = env.gather()
    assert found["facts"]["archive_ok"] is False
    assert deployment.decide_rollback(found["facts"])["code"] == "archive_missing"


def test_an_edited_folder_is_said_with_its_differences_and_the_name_of_its_quarantine(env):
    applied = env.apply("one")["deployment"]
    (env.root / ALIAS / "SKILL.md").write_bytes(b"my edit")
    (env.root / ALIAS / "notes.txt").write_text("mine")
    (env.root / ALIAS / "scripts" / "run.py").unlink()
    found = env.gather()
    assert found["facts"]["state"] == {"state": "EDITED", "stale": False}
    changes = {e["path"]: e["change"] for e in found["diff"]["entries"]}
    assert changes == {"SKILL.md": "modified", "notes.txt": "added", "scripts/run.py": "removed"}
    assert found["quarantine"] == deployment.quarantine_name(found["observed"]["state_hash"])
    assert found["facts"]["saveable"] is True and found["facts"]["archive_ok"] is True
    assert found["binding"] == deployment.rollback_binding(
        "rollback", applied["deployment_id"], found["observed"]["state_hash"], env.rid
    )
    assert deployment.decide_rollback(found["facts"]) is None


def test_the_differences_never_carry_content(env):
    env.apply("one")
    (env.root / ALIAS / "SKILL.md").write_bytes(b"super secret edit")
    found = env.gather()
    assert "super secret" not in json.dumps(found["diff"])


def test_edits_with_a_link_cannot_be_saved_and_say_so(env, tmp_path):
    env.apply("one")
    (env.root / ALIAS / "link").symlink_to(tmp_path)
    found = env.gather()
    assert found["facts"]["state"]["state"] == "EDITED" and found["facts"]["saveable"] is False
    assert deployment.decide_rollback(found["facts"])["code"] == "edit_not_savable"


def test_a_state_edited_again_has_another_binding_and_another_quarantine(env):
    env.apply("one")
    (env.root / ALIAS / "SKILL.md").write_bytes(b"edit one")
    first = env.gather()
    (env.root / ALIAS / "SKILL.md").write_bytes(b"edit two")
    second = env.gather()
    assert first["binding"] != second["binding"] and first["quarantine"] != second["quarantine"]


def test_a_folder_that_was_removed_by_hand_is_missing_and_closing_the_record_is_possible(env):
    env.apply("one")
    import shutil

    shutil.rmtree(env.root / ALIAS)
    found = env.gather()
    assert found["facts"]["state"]["state"] == "MISSING" and found["verb"] == "close"
    assert found["expected_state"] is None
    assert found["binding"] == deployment.rollback_binding(
        "rollback", found["live"]["deployment_id"], "absent", env.rid
    )
    assert deployment.decide_rollback(found["facts"]) is None


def test_the_second_generation_removed_by_hand_is_restored_not_closed(env):
    env.apply("one")
    env.apply("two")
    import shutil

    shutil.rmtree(env.root / ALIAS)
    found = env.gather()
    assert found["facts"]["state"]["state"] == "MISSING" and found["verb"] == "restore"


def test_an_original_that_changed_or_is_gone_makes_the_generation_stale_but_not_unrollbackable(env):
    env.apply("one")
    changed = env.gather(original_hash="sha256:" + "9" * 64)
    assert changed["facts"]["state"] == {"state": "DEPLOYED", "stale": True}
    assert deployment.decide_rollback(changed["facts"]) is None
    gone = env.gather(original_hash=None, original_dirs=[])
    assert gone["facts"]["state"]["stale"] is True
    assert gone["facts"]["original_found"] is False
    assert deployment.decide_rollback(gone["facts"])["code"] == "original_not_found"


def test_a_name_in_the_folder_that_scriptfy_did_not_apply_is_not_managed(env):
    (env.root / ALIAS).mkdir()
    (env.root / ALIAS / "mine.txt").write_text("not scriptfy's")
    found = env.gather(alias=ALIAS)
    assert found["facts"]["state"]["state"] == "UNMANAGED"
    assert deployment.decide_rollback(found["facts"])["code"] == "not_managed"
    assert (env.root / ALIAS / "mine.txt").read_text() == "not scriptfy's"


def test_two_aliases_in_one_folder_need_one_to_be_named(env):
    env.apply("one")
    live = deploy_ledger.live(deploy_ledger.read(env.state).records, SKILL_ID, ALIAS, env.rid)
    other = deploy_ledger.start(
        env.state, **(env.start_args(live["candidate_hash"]) | {"alias": "other-scriptfy"})
    )
    deploy_ledger.finish(env.state, other, "committed", artifact_hash=live["candidate_hash"])
    found = env.gather()
    assert found["facts"]["ambiguous"] is True
    assert deployment.decide_rollback(found["facts"])["code"] == "ambiguous_alias"
    named = env.gather(alias=ALIAS)
    assert named["facts"]["ambiguous"] is False and named["alias"] == ALIAS


def test_an_unfinished_application_is_to_be_recovered_and_the_approval_is_for_recovery(env):
    started = deploy_ledger.start(
        env.state, **env.start_args(files_hash(env.tmp, gen_files("one")))
    )
    found = env.gather()
    assert found["facts"]["state"]["state"] == "INTERRUPTED" and found["kind"] == "recover"
    assert found["verb"] == "recover"
    assert found["started"]["deployment_id"] == started["deployment_id"]
    assert found["facts"]["recovery"] == {"steps": [], "unsafe": None}
    assert found["binding"] == deployment.rollback_binding(
        "recover", started["deployment_id"], "absent", env.rid
    )
    assert found["approval"] == {"plan_hash": PLAN, "candidate_hash": started["candidate_hash"]}
    assert deployment.decide_rollback(found["facts"]) is None


def test_an_unfinished_application_with_a_foreign_folder_in_its_place_is_unsafe(env):
    deploy_ledger.start(env.state, **env.start_args(files_hash(env.tmp, gen_files("one"))))
    (env.root / ALIAS).mkdir()
    (env.root / ALIAS / "mine.txt").write_text("not scriptfy's")
    found = env.gather(alias=ALIAS)
    assert found["facts"]["recovery"]["unsafe"] == "unexpected_target"
    assert deployment.decide_rollback(found["facts"])["code"] == "recovery_unsafe"


def test_an_unfinished_rollback_is_recovered_and_its_untouched_folder_needs_no_step(env):
    applied = env.apply("one")["deployment"]
    seen = env.gather()
    started = deploy_ledger.start_rollback(
        env.state, skill_id=SKILL_ID, alias=ALIAS, target_root_id=env.rid,
        binding_hash=seen["binding"], approval_id=APPROVAL,
    )  # fmt: skip
    found = env.gather()
    assert found["kind"] == "recover"
    assert found["started"]["deployment_id"] == started["deployment_id"]
    assert found["facts"]["recovery"] == {"steps": [], "unsafe": None}  # as it was approved
    (env.root / ALIAS / "SKILL.md").write_bytes(b"changed since")
    again = env.gather()
    assert again["facts"]["recovery"]["unsafe"] == "unexpected_target"
    assert applied["generation"] == 1


def test_a_real_skill_folder_is_closed_and_nothing_in_it_is_listed(env, tmp_path):
    closed = tmp_path / "home" / ".claude" / "skills"
    closed.mkdir(parents=True)
    (closed / "something").mkdir()
    found = env.gather(target_root=str(closed))
    assert found["facts"]["root"][0] == "real_root_closed"
    assert deployment.decide_rollback(found["facts"])["code"] == "real_root_closed"
    assert found["observed"] is None and found["binding"] is None


def test_a_target_that_is_not_a_usable_folder_is_invalid(env, tmp_path):
    found = env.gather(target_root=str(tmp_path / "missing"))
    assert found["facts"]["root"][0] == "root_invalid"


def test_records_of_another_target_folder_are_not_this_ones(env, tmp_path):
    env.apply("one")
    other = tmp_path / "elsewhere"
    other.mkdir(mode=0o755)
    found = env.gather(target_root=str(other))
    assert found["facts"]["state"]["state"] == "NOT_APPLIED"


def test_an_untrusted_ledger_stops_everything_and_no_folder_is_read(env):
    env.apply("one")
    path = env.state / deploy_ledger.STORE_FILE
    data = json.loads(path.read_text())
    data["records"][0]["alias"] = "evil-scriptfy"
    path.write_text(json.dumps(data))
    found = env.gather()
    assert found["facts"]["ledger"] == "invalid"
    assert found["facts"]["state"]["state"] == "UNTRUSTED"
    assert deployment.decide_rollback(found["facts"])["code"] == "ledger_untrusted"


def test_gathering_writes_nothing(env):
    env.apply("one")
    (env.root / ALIAS / "SKILL.md").write_bytes(b"my edit")
    before = sorted(str(p.relative_to(env.tmp)) for p in env.tmp.rglob("*"))
    ledger_before = (env.state / deploy_ledger.STORE_FILE).read_bytes()
    env.gather()
    assert sorted(str(p.relative_to(env.tmp)) for p in env.tmp.rglob("*")) == before
    assert (env.state / deploy_ledger.STORE_FILE).read_bytes() == ledger_before
