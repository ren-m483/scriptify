"""AT-0403-08, -09, -10, -11; AT-0404-02, -03, -05..07, -10..12: the atomic application, the lock,
the failures, the stored generations, the replacing, the rollback and the recovery."""

import hashlib
import os
import stat
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from scriptfy import deploy_ledger as ledger
from scriptfy import deployer

SKILL = "personal:aaaaaaaaaaaa/tool"
PLAN = "sha256:" + "a" * 64
BENCH = "sha256:" + "b" * 64
BIND = "sha256:" + "d" * 64
APPROVAL = "7" * 32
SRC = "sha256:" + "5" * 64
ALIAS = "tool-scriptfy"
ROOT_ID = "root:0badcafe"
FILES = {
    "SKILL.md": b"---\nname: tool-scriptfy\n---\nbody\n",
    "scripts/run.py": b"print('hi')\n",
    "references/rules.md": "日本語 rules\n".encode(),
}


def listdir(path) -> list[str]:
    """The names in a folder, sorted (hidden ones too)."""
    return sorted(entry.name for entry in Path(path).iterdir())


def tree_hash(files: dict[str, bytes]) -> str:
    digest = hashlib.sha256()
    for name in sorted(files):
        digest.update(name.encode() + b"\0" + files[name] + b"\0")
    return "sha256:" + digest.hexdigest()


CAND = tree_hash(FILES)


def read_tree(folder: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()
    }


def verify(folder: Path) -> str:
    return tree_hash(read_tree(folder))


@pytest.fixture
def root(tmp_path):
    path = tmp_path / "test-root"
    path.mkdir(mode=0o755)
    return path


@pytest.fixture
def state(tmp_path):
    return tmp_path / "state"


def journal(state):
    def begin():
        return ledger.start(
            state, skill_id=SKILL, plan_hash=PLAN, candidate_hash=CAND,
            benchmark_record_hash=BENCH, binding_hash=BIND, approval_id=APPROVAL,
            alias=ALIAS, target_root_id=ROOT_ID, source_hash=SRC,
        )  # fmt: skip

    def end(started, journal_state, **kw):
        return ledger.finish(state, started, journal_state, **kw)

    return begin, end


def run(state, root, files=None, verify_tree=verify, **kw):
    begin, end = journal(state)
    return deployer.apply(
        state, root, ALIAS, FILES if files is None else files, candidate_hash=CAND,
        verify_tree=verify_tree, begin=kw.pop("begin", begin), end=kw.pop("end", end), **kw,
    )  # fmt: skip


def entries(root):
    return sorted(listdir(root))


def states(state):
    return [r["journal_state"] for r in ledger.read(state).records]


# --- the facts about a target root


def test_root_facts_of_a_plain_folder(root):
    found = deployer.root_facts(root)
    assert found["exists"] and found["is_dir"] and not found["is_symlink"]
    assert found["uid"] == os.getuid() and found["mode"] == 0o755
    assert found["resolved"] == os.path.realpath(root) and found["given"] == str(root)


def test_root_facts_of_a_missing_path_a_file_and_a_link(tmp_path, root):
    missing = deployer.root_facts(tmp_path / "nope")
    assert missing["exists"] is False and missing["is_dir"] is False
    plain = tmp_path / "file"
    plain.write_text("x")
    assert deployer.root_facts(plain)["is_dir"] is False
    link = tmp_path / "link"
    link.symlink_to(root)
    got = deployer.root_facts(link)
    assert got["is_symlink"] is True and got["resolved"] == os.path.realpath(root)


def test_the_listing_of_a_root_has_every_name_including_hidden_ones(root):
    (root / "a").mkdir()
    (root / ".hidden").write_text("x")
    assert deployer.list_entries(root) == sorted(["a", ".hidden"])
    assert deployer.list_entries(root / "missing") == []


# --- the application


def test_it_puts_exactly_the_candidate_s_files_in_a_complete_folder(state, root):
    result = run(state, root)
    folder = root / ALIAS
    assert result["folder"] == folder and read_tree(folder) == FILES
    assert entries(root) == [ALIAS]  # nothing else is left behind
    assert result["deployment"]["journal_state"] == "committed"
    assert result["deployment"]["artifact_hash"] == CAND


def test_the_folder_and_files_have_ordinary_modes_and_are_not_links(state, root):
    run(state, root)
    folder = root / ALIAS
    assert stat.S_IMODE(folder.stat().st_mode) == 0o755
    for path in folder.rglob("*"):
        assert not path.is_symlink()
        assert stat.S_IMODE(path.stat().st_mode) == (0o755 if path.is_dir() else 0o644)


def test_the_journal_has_a_start_before_and_a_commit_after(state, root):
    run(state, root)
    assert states(state) == ["started", "committed"]


def test_the_copy_is_checked_before_the_switch_and_the_folder_after_it(state, root):
    seen = []

    def spy(folder):
        seen.append((folder.name, (root / ALIAS).exists()))
        return verify(folder)

    run(state, root, verify_tree=spy)
    assert len(seen) == 2
    assert seen[0][0].startswith(".scriptfy-") and seen[0][1] is False  # before the switch
    assert seen[1] == (ALIAS, True)  # after it


def test_the_temporary_folder_is_next_to_the_target_on_the_same_filesystem(state, root):
    names = []

    def spy(folder):
        names.append(folder.parent)
        return verify(folder)

    run(state, root, verify_tree=spy)
    assert names[0] == root


def test_the_temporary_folder_is_private_while_it_is_filled(state, root):
    modes = []

    def spy(folder):
        modes.append(stat.S_IMODE(folder.stat().st_mode))
        return verify(folder)

    run(state, root, verify_tree=spy)
    assert modes[0] == 0o700


@pytest.mark.parametrize("name", ["../x", "/abs", "a/../b", "", "a\\b", "./a", "a//b", "a/\0"])
def test_an_unsafe_file_name_is_refused_before_anything_is_written(state, root, name):
    with pytest.raises(ValueError, match="file name"):
        run(state, root, files={**FILES, name: b"x"})
    assert entries(root) == [] and ledger.read(state).status == "absent"


def test_an_empty_candidate_is_refused(state, root):
    with pytest.raises(ValueError, match="no files"):
        run(state, root, files={})
    assert entries(root) == []


# --- failures: nothing is left but "not there", and the journal says why


def failed_reason(state):
    last = ledger.read(state).records[-1]
    assert last["journal_state"] == "failed"
    return last["reason"]


def test_a_write_that_fails_leaves_nothing_and_says_copy_failed(state, root, monkeypatch):
    def broken(folder, files):
        (folder / "SKILL.md").write_bytes(b"half")
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(deployer, "_write_tree", broken)
    with pytest.raises(deployer.DeployError) as caught:
        run(state, root)
    assert caught.value.code == "copy_failed"
    assert entries(root) == [] and failed_reason(state) == "copy_failed"


def test_a_copy_that_does_not_read_back_the_same_leaves_nothing(state, root):
    with pytest.raises(deployer.DeployError) as caught:
        run(state, root, verify_tree=lambda folder: "sha256:" + "0" * 64)
    assert caught.value.code == "verify_failed"
    assert entries(root) == [] and failed_reason(state) == "verify_failed"


def test_a_verification_that_itself_fails_is_a_verify_failure(state, root):
    def boom(folder):
        raise OSError(5, "I/O error")

    with pytest.raises(deployer.DeployError) as caught:
        run(state, root, verify_tree=boom)
    assert caught.value.code == "verify_failed" and entries(root) == []


def test_a_switch_that_fails_leaves_nothing_even_the_claimed_name(state, root, monkeypatch):
    def broken(tmp, target):
        raise OSError(13, "Permission denied")

    monkeypatch.setattr(deployer, "_switch", broken)
    with pytest.raises(deployer.DeployError) as caught:
        run(state, root)
    assert caught.value.code == "switch_failed"
    assert entries(root) == [] and failed_reason(state) == "switch_failed"


def test_a_folder_that_is_wrong_after_the_switch_is_taken_away_again(state, root):
    calls = []

    def second_is_wrong(folder):
        calls.append(folder.name)
        return verify(folder) if len(calls) == 1 else "sha256:" + "0" * 64

    with pytest.raises(deployer.DeployError) as caught:
        run(state, root, verify_tree=second_is_wrong)
    assert caught.value.code == "post_verify_failed"
    assert entries(root) == [] and failed_reason(state) == "post_verify_failed"


def test_a_commit_that_cannot_be_recorded_takes_the_folder_away_again(state, root):
    _, real_end = journal(state)

    def end(started, journal_state, **kw):
        if journal_state == "committed":
            raise ledger.declarations.StoreError("write_failed")
        return real_end(started, journal_state, **kw)

    with pytest.raises(deployer.DeployError) as caught:
        run(state, root, end=end)
    assert caught.value.code == "record_failed"
    assert entries(root) == [] and failed_reason(state) == "record_failed"


def test_if_even_the_failure_cannot_be_recorded_the_start_stays_and_nothing_else_does(state, root):
    def end(started, journal_state, **kw):
        raise ledger.declarations.StoreError("write_failed")

    with pytest.raises(deployer.DeployError):
        run(state, root, end=end)
    assert entries(root) == [] and states(state) == ["started"]


def test_a_name_that_appears_after_the_check_is_not_overwritten(state, root):
    other = root / ALIAS
    other.mkdir()
    (other / "mine.txt").write_text("not yours")
    with pytest.raises(deployer.DeployError) as caught:
        run(state, root)
    assert caught.value.code == "conflict_race"
    assert entries(root) == [ALIAS] and (other / "mine.txt").read_text() == "not yours"
    assert failed_reason(state) == "conflict_race"


def test_a_file_with_the_name_is_not_overwritten_either(state, root):
    (root / ALIAS).write_text("a file")
    with pytest.raises(deployer.DeployError) as caught:
        run(state, root)
    assert caught.value.code == "conflict_race" and (root / ALIAS).read_text() == "a file"


def test_an_interrupt_during_the_copy_cleans_up_records_and_is_passed_on(state, root, monkeypatch):
    def interrupted(folder, files):
        raise KeyboardInterrupt

    monkeypatch.setattr(deployer, "_write_tree", interrupted)
    with pytest.raises(KeyboardInterrupt):
        run(state, root)
    assert entries(root) == [] and failed_reason(state) == "aborted"


def test_a_start_that_is_refused_writes_nothing(state, root):
    def begin():
        raise ledger.Refused("interrupted")

    with pytest.raises(ledger.Refused):
        run(state, root, begin=begin)
    assert entries(root) == []


# --- the lock


def test_a_second_application_while_the_lock_is_held_is_busy_and_writes_nothing(state, root):
    with deployer.locked(state), pytest.raises(deployer.DeployError) as caught:
        run(state, root)
    assert caught.value.code == "busy"
    assert entries(root) == [] and ledger.read(state).status == "absent"


def test_the_lock_is_released_after_an_application_and_after_a_failure(state, root):
    with pytest.raises(deployer.DeployError):
        run(state, root, verify_tree=lambda folder: "sha256:" + "0" * 64)
    with deployer.locked(state):
        pass
    run(state, root)
    with deployer.locked(state):
        pass


def test_the_lock_file_is_private(state, root):
    run(state, root)
    assert stat.S_IMODE((state / deployer.LOCK_FILE).stat().st_mode) == 0o600


# --- a sudden end of the process


def test_a_process_that_dies_in_the_middle_leaves_only_a_start_and_blocks_the_next_one(
    tmp_path, state, root
):
    script = textwrap.dedent(
        f"""
        import os, sys
        from pathlib import Path
        from scriptfy import deployer, deploy_ledger as ledger
        state, root = Path({str(state)!r}), Path({str(root)!r})
        files = {FILES!r}
        def begin():
            return ledger.start(state, skill_id={SKILL!r}, plan_hash={PLAN!r},
                candidate_hash={CAND!r}, benchmark_record_hash={BENCH!r}, binding_hash={BIND!r},
                approval_id={APPROVAL!r}, alias={ALIAS!r}, target_root_id={ROOT_ID!r},
                source_hash={SRC!r})
        def end(*a, **k):
            raise SystemExit("no end must be written by a dead process")
        def die(tmp, target):
            os._exit(9)
        deployer._switch = die
        import hashlib
        def verify(folder):
            digest = hashlib.sha256()
            names = sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file())
            for n in names:
                digest.update(n.encode() + b"\\0" + (folder / n).read_bytes() + b"\\0")
            return "sha256:" + digest.hexdigest()
        deployer.apply(state, root, {ALIAS!r}, files, candidate_hash={CAND!r},
                       verify_tree=verify, begin=begin, end=end)
        """
    )
    done = subprocess.run(  # noqa: S603 - the test's own interpreter, a fixed script
        [sys.executable, "-c", script], capture_output=True, text=True, check=False,
        env={**os.environ, "HOME": str(tmp_path / "h")}, timeout=60,
    )  # fmt: skip
    assert done.returncode == 9, done.stderr
    assert states(state) == ["started"]  # no end was written by the dead process
    assert not (root / ALIAS).is_dir() or listdir(root / ALIAS) == []  # at most the empty claim
    with pytest.raises(ledger.Refused) as caught:
        run(state, root)
    assert caught.value.reason == "interrupted"
    assert len(ledger.read(state).records) == 1


def test_nothing_outside_the_root_and_the_state_folder_is_touched(tmp_path, state, root):
    before = sorted(listdir(tmp_path))
    run(state, root)
    assert sorted(listdir(tmp_path)) == sorted([*before, "state"])


def test_a_file_is_never_written_over_another_or_through_a_link(tmp_path):
    folder = tmp_path / "tmp"
    folder.mkdir()
    (folder / "a.txt").write_bytes(b"old")
    with pytest.raises(FileExistsError):
        deployer._write_tree(folder, {"a.txt": b"new"})  # noqa: SLF001
    assert (folder / "a.txt").read_bytes() == b"old"
    (tmp_path / "elsewhere.txt").write_bytes(b"outside")
    (folder / "b.txt").symlink_to(tmp_path / "elsewhere.txt")
    with pytest.raises(OSError):  # noqa: PT011
        deployer._write_tree(folder, {"b.txt": b"new"})  # noqa: SLF001
    assert (tmp_path / "elsewhere.txt").read_bytes() == b"outside"


# =============================================================== STEP 04-04

FILES2 = {
    "SKILL.md": b"---\nname: tool-scriptfy\n---\nbody two\n",
    "scripts/run.py": b"print('two')\n",
}
CAND2 = tree_hash(FILES2)
SECOND = "6" * 32  # the approval of a second transaction


def place(state, root, files=FILES, candidate=CAND, *, archive=True):
    """Apply ``files`` as the next generation, the way ``convert deploy`` does."""
    holder = {}

    def begin():
        holder["started"] = ledger.start(
            state, skill_id=SKILL, plan_hash=PLAN, candidate_hash=candidate,
            benchmark_record_hash=BENCH, binding_hash=BIND, approval_id=APPROVAL,
            alias=ALIAS, target_root_id=ROOT_ID, source_hash=SRC,
        )  # fmt: skip
        return holder["started"]

    def end(started, journal_state, **kw):
        return ledger.finish(state, started, journal_state, **kw)

    extra = {}
    if archive:
        extra = {
            "archive": lambda started: deployer.store_generation(
                state, started["deployment_id"], files, expect_hash=candidate, verify_tree=verify
            ),
            "unarchive": lambda started: deployer.drop_generation(state, started["deployment_id"]),
        }
    return deployer.apply(
        state, root, ALIAS, files, candidate_hash=candidate, verify_tree=verify,
        begin=begin, end=end, **extra,
    )  # fmt: skip


def watch(root, artifact=CAND):
    return lambda: deployer.observe(root, ALIAS, verify_tree=verify, artifact_hash=artifact)


def live_record(state):
    return ledger.live(ledger.read(state).records, SKILL, ALIAS, ROOT_ID)


def go(approval=SECOND):
    return lambda: approval


def swap(state, root, files, candidate, *, before=CAND, gate=None, archive=True, set_aside=None,
         expected=None, sweep=None, rollback=False, restored=None):  # fmt: skip
    """``deployer.replace`` the way an update (``files`` of a new candidate) or a rollback
    (``rollback=True``; ``files`` the generation brought back, or ``None``) calls it."""

    def begin(approval):
        if rollback:
            return ledger.start_rollback(
                state, skill_id=SKILL, alias=ALIAS, target_root_id=ROOT_ID, binding_hash=BIND,
                approval_id=approval,
            )  # fmt: skip
        return ledger.start(
            state, skill_id=SKILL, plan_hash=PLAN, candidate_hash=candidate,
            benchmark_record_hash=BENCH, binding_hash=BIND, approval_id=approval, alias=ALIAS,
            target_root_id=ROOT_ID, source_hash=SRC,
        )  # fmt: skip

    def end(started, journal_state, **kw):
        return ledger.finish(state, started, journal_state, **kw)

    seen = watch(root, before)()["state_hash"] if expected is None else expected
    extra = {}
    if archive and not rollback:
        extra = {
            "archive": lambda started: deployer.store_generation(
                state, started["deployment_id"], files, expect_hash=candidate, verify_tree=verify
            ),
            "unarchive": lambda started: deployer.drop_generation(state, started["deployment_id"]),
        }
    return deployer.replace(
        state, root, ALIAS, files, expected_state=seen, observe=watch(root, before),
        verify_tree=verify, candidate_hash=restored if rollback else candidate,
        gate=gate or go(), begin=begin, end=end, set_aside=set_aside, sweep=sweep, **extra,
    )  # fmt: skip


def leftovers(root):
    return [n for n in listdir(root) if n.startswith(".scriptfy-")]


def generations(state):
    folder = state / deployer.GENERATIONS
    return sorted(listdir(folder)) if folder.is_dir() else []


# --- AT-0404-02: the stored generations


def test_a_generation_is_stored_in_a_private_folder_and_read_back_to_its_hash(state):
    path = deployer.store_generation(state, "a" * 32, FILES, expect_hash=CAND, verify_tree=verify)
    assert path == state / deployer.GENERATIONS / ("a" * 32) and read_tree(path) == FILES
    assert stat.S_IMODE(path.stat().st_mode) == 0o700
    assert stat.S_IMODE((path / "SKILL.md").stat().st_mode) == 0o600
    assert stat.S_IMODE((path / "scripts").stat().st_mode) == 0o700
    assert stat.S_IMODE((state / deployer.GENERATIONS).stat().st_mode) == 0o700
    assert listdir(state / deployer.GENERATIONS) == ["a" * 32]  # no temporary folder is left


def test_a_generation_whose_copy_does_not_read_back_to_its_hash_is_not_stored(state):
    with pytest.raises(deployer.DeployError) as caught:
        deployer.store_generation(state, "a" * 32, FILES, expect_hash=CAND2, verify_tree=verify)
    assert caught.value.code == "archive_failed"
    assert generations(state) == []


def test_storing_the_same_generation_twice_is_the_same_and_a_different_one_is_refused(state):
    deployer.store_generation(state, "a" * 32, FILES, expect_hash=CAND, verify_tree=verify)
    deployer.store_generation(state, "a" * 32, FILES, expect_hash=CAND, verify_tree=verify)
    with pytest.raises(deployer.DeployError) as caught:
        deployer.store_generation(state, "a" * 32, FILES2, expect_hash=CAND2, verify_tree=verify)
    assert caught.value.code == "archive_failed"
    assert read_tree(state / deployer.GENERATIONS / ("a" * 32)) == FILES


def test_a_failure_while_storing_leaves_nothing_behind(state, monkeypatch):
    def boom(folder, files):
        raise OSError("disk full")

    monkeypatch.setattr(deployer, "_write_tree", boom)
    with pytest.raises(deployer.DeployError) as caught:
        deployer.store_generation(state, "a" * 32, FILES, expect_hash=CAND, verify_tree=verify)
    assert caught.value.code == "archive_failed" and generations(state) == []


def test_a_stored_generation_is_read_back_only_if_it_still_matches_its_hash(state):
    deployer.store_generation(state, "a" * 32, FILES, expect_hash=CAND, verify_tree=verify)
    assert deployer.read_generation(state, "a" * 32, expect_hash=CAND, verify_tree=verify) == FILES
    (state / deployer.GENERATIONS / ("a" * 32) / "SKILL.md").write_bytes(b"changed")
    with pytest.raises(deployer.DeployError) as caught:
        deployer.read_generation(state, "a" * 32, expect_hash=CAND, verify_tree=verify)
    assert caught.value.code == "archive_missing"


def test_a_missing_generation_a_link_or_a_stray_file_is_not_read(state, tmp_path):
    with pytest.raises(deployer.DeployError) as caught:
        deployer.read_generation(state, "a" * 32, expect_hash=CAND, verify_tree=verify)
    assert caught.value.code == "archive_missing"
    folder = state / deployer.GENERATIONS
    path = deployer.store_generation(state, "b" * 32, FILES, expect_hash=CAND, verify_tree=verify)
    outside = tmp_path / "outside"
    outside.mkdir()
    (folder / "link").symlink_to(outside)
    with pytest.raises(deployer.DeployError):
        deployer.read_generation(state, "link", expect_hash=CAND, verify_tree=verify)
    (path / "stray.txt").write_text("x")
    with pytest.raises(deployer.DeployError):
        deployer.read_generation(state, "b" * 32, expect_hash=CAND, verify_tree=verify)


def test_a_stored_generation_can_be_dropped_and_dropping_nothing_is_fine(state):
    deployer.store_generation(state, "a" * 32, FILES, expect_hash=CAND, verify_tree=verify)
    deployer.drop_generation(state, "a" * 32)
    deployer.drop_generation(state, "a" * 32)
    assert generations(state) == []


def test_an_application_stores_its_generation_after_the_copy_read_back_and_before_the_switch(
    state, root
):
    result = place(state, root)
    assert generations(state) == [result["deployment"]["deployment_id"]]
    assert read_tree(state / deployer.GENERATIONS / result["deployment"]["deployment_id"]) == FILES


def test_an_application_whose_generation_cannot_be_stored_leaves_nothing_and_says_so(
    state, root, monkeypatch
):
    def boom(*a, **k):
        raise deployer.DeployError("archive_failed")

    monkeypatch.setattr(deployer, "store_generation", boom)
    with pytest.raises(deployer.DeployError) as caught:
        place(state, root)
    assert caught.value.code == "archive_failed"
    assert entries(root) == [] and states(state) == ["started", "failed"]
    assert ledger.read(state).records[-1]["reason"] == "archive_failed"
    assert generations(state) == []


def test_an_application_that_fails_after_storing_takes_its_generation_away(state, root):
    def bad(folder):
        return CAND2 if (folder / "SKILL.md").exists() and folder.name == ALIAS else verify(folder)

    with pytest.raises(deployer.DeployError) as caught:
        begin, end = journal(state)
        deployer.apply(
            state, root, ALIAS, FILES, candidate_hash=CAND, verify_tree=bad, begin=begin, end=end,
            archive=lambda started: deployer.store_generation(
                state, started["deployment_id"], FILES, expect_hash=CAND, verify_tree=verify
            ),
            unarchive=lambda started: deployer.drop_generation(state, started["deployment_id"]),
        )  # fmt: skip
    assert caught.value.code == "post_verify_failed"
    assert entries(root) == [] and generations(state) == []


# --- what is in a folder (AT-0404-04, -07)


def test_an_absent_alias_is_seen_as_absent(root):
    seen = deployer.observe(root, ALIAS, verify_tree=verify, artifact_hash=CAND)
    assert seen["kind"] == "absent" and seen["state_hash"] is None and seen["clean"] is False


def test_a_folder_as_it_was_put_is_clean_and_its_state_hash_is_that_of_its_files(state, root):
    place(state, root)
    seen = deployer.observe(root, ALIAS, verify_tree=verify, artifact_hash=CAND)
    assert seen["kind"] == "dir" and seen["clean"] is True and seen["hash"] == CAND
    assert set(seen["listing"]) == set(FILES) and seen["unsupported"] == []
    assert seen["state_hash"].startswith("sha256:")
    assert seen["listing"]["SKILL.md"] == "sha256:" + hashlib.sha256(FILES["SKILL.md"]).hexdigest()


@pytest.mark.parametrize(
    "edit",
    [
        lambda f: (f / "SKILL.md").write_bytes(b"edited"),
        lambda f: (f / "added.txt").write_text("x"),
        lambda f: (f / "scripts" / "run.py").unlink(),
        lambda f: (f / "link").symlink_to("SKILL.md"),
    ],
    ids=["modified", "added", "removed", "linked"],
)
def test_any_edit_makes_a_folder_not_clean_and_changes_its_state_hash(state, root, edit):
    place(state, root)
    clean = deployer.observe(root, ALIAS, verify_tree=verify, artifact_hash=CAND)
    edit(root / ALIAS)
    seen = deployer.observe(root, ALIAS, verify_tree=verify, artifact_hash=CAND)
    assert seen["clean"] is False and seen["state_hash"] != clean["state_hash"]


def test_a_link_in_the_folder_is_listed_as_unsupported_and_never_followed(state, root, tmp_path):
    place(state, root)
    secret = tmp_path / "secret.txt"
    secret.write_text("secret")
    (root / ALIAS / "link").symlink_to(secret)
    seen = deployer.observe(root, ALIAS, verify_tree=verify, artifact_hash=CAND)
    assert seen["unsupported"] == ["link"] and "link" not in seen["listing"]


def test_a_file_or_a_link_in_the_place_of_the_folder_is_seen_as_other(root, tmp_path):
    (root / ALIAS).write_text("x")
    seen = deployer.observe(root, ALIAS, verify_tree=verify, artifact_hash=CAND)
    assert seen["kind"] == "other" and seen["clean"] is False and seen["state_hash"]
    (root / ALIAS).unlink()
    (root / ALIAS).symlink_to(tmp_path)
    again = deployer.observe(root, ALIAS, verify_tree=verify, artifact_hash=CAND)
    assert again["kind"] == "other" and again["clean"] is False


def test_a_folder_with_too_many_entries_is_not_clean_and_says_so(state, root, monkeypatch):
    place(state, root)
    monkeypatch.setattr(deployer, "MAX_OBSERVED", 2)
    seen = deployer.observe(root, ALIAS, verify_tree=verify, artifact_hash=CAND)
    assert seen["oversize"] is True and seen["clean"] is False


# --- the edits are saved aside before anything is removed (AT-0404-07)


def test_edits_are_copied_to_a_private_quarantine_and_checked(state, root):
    place(state, root)
    (root / ALIAS / "SKILL.md").write_bytes(b"my edit")
    (root / ALIAS / "notes.txt").write_text("mine")
    path = deployer.quarantine_copy(state, "edited-0123456789abcdef", root / ALIAS)
    assert path == state / deployer.QUARANTINE / "edited-0123456789abcdef"
    assert read_tree(path) == read_tree(root / ALIAS)
    assert stat.S_IMODE(path.stat().st_mode) == 0o700
    assert stat.S_IMODE((path / "notes.txt").stat().st_mode) == 0o600
    assert listdir(state / deployer.QUARANTINE) == ["edited-0123456789abcdef"]
    assert read_tree(root / ALIAS)["SKILL.md"] == b"my edit"  # the copy takes nothing away


def test_a_quarantine_of_the_same_state_is_the_same_and_does_not_fail(state, root):
    place(state, root)
    deployer.quarantine_copy(state, "edited-0123456789abcdef", root / ALIAS)
    deployer.quarantine_copy(state, "edited-0123456789abcdef", root / ALIAS)
    assert listdir(state / deployer.QUARANTINE) == ["edited-0123456789abcdef"]


def test_edits_that_cannot_be_saved_are_refused_and_nothing_is_written(state, root, tmp_path):
    place(state, root)
    (root / ALIAS / "link").symlink_to(tmp_path)
    with pytest.raises(deployer.DeployError) as caught:
        deployer.quarantine_copy(state, "edited-0123456789abcdef", root / ALIAS)
    assert caught.value.code == "edit_not_savable"
    assert not (state / deployer.QUARANTINE).exists() or listdir(state / deployer.QUARANTINE) == []


@pytest.mark.parametrize("limit", [{"max_files": 2}, {"max_file": 5}])
def test_too_many_or_too_large_edits_are_refused(state, root, limit):
    place(state, root)
    with pytest.raises(deployer.DeployError) as caught:
        deployer.quarantine_copy(state, "edited-0123456789abcdef", root / ALIAS, **limit)
    assert caught.value.code == "edit_not_savable"
    assert not (state / deployer.QUARANTINE).exists() or listdir(state / deployer.QUARANTINE) == []


def test_a_failure_while_saving_edits_leaves_no_partial_quarantine(state, root, monkeypatch):
    place(state, root)

    def boom(folder, files):
        raise OSError("disk full")

    monkeypatch.setattr(deployer, "_write_tree", boom)
    with pytest.raises(deployer.DeployError) as caught:
        deployer.quarantine_copy(state, "edited-0123456789abcdef", root / ALIAS)
    assert caught.value.code == "quarantine_failed"
    assert listdir(state / deployer.QUARANTINE) == []


def test_a_copy_that_does_not_read_back_is_not_kept_as_the_quarantine(state, root, monkeypatch):
    place(state, root)
    real = deployer._write_tree

    def short(folder, files):
        real(folder, {name: data[:-1] for name, data in files.items()})  # every file one byte short

    monkeypatch.setattr(deployer, "_write_tree", short)
    with pytest.raises(deployer.DeployError) as caught:
        deployer.quarantine_copy(state, "edited-0123456789abcdef", root / ALIAS)
    assert caught.value.code == "quarantine_failed"
    assert listdir(state / deployer.QUARANTINE) == []  # no quarantine, no temporary copy


def test_another_state_under_the_same_quarantine_name_is_not_taken_for_the_same(state, root):
    place(state, root)
    deployer.quarantine_copy(state, "edited-0123456789abcdef", root / ALIAS)
    (root / ALIAS / "SKILL.md").write_bytes(b"a different edit")
    with pytest.raises(deployer.DeployError) as caught:
        deployer.quarantine_copy(state, "edited-0123456789abcdef", root / ALIAS)
    assert caught.value.code == "quarantine_failed"


# --- AT-0404-03: an update replaces the generation in place


def test_an_update_puts_the_new_files_in_place_and_takes_the_old_ones_away(state, root):
    place(state, root)
    result = swap(state, root, FILES2, CAND2)
    assert read_tree(root / ALIAS) == FILES2 and entries(root) == [ALIAS]
    assert result["deployment"]["generation"] == 2
    assert result["deployment"]["previous_generation"] == 1
    assert result["deployment"]["journal_state"] == "committed"
    assert result["deployment"]["artifact_hash"] == CAND2
    assert live_record(state)["generation"] == 2


def test_an_update_keeps_the_old_generation_stored_and_stores_the_new_one(state, root):
    first = place(state, root)
    second = swap(state, root, FILES2, CAND2)
    assert generations(state) == sorted(
        [first["deployment"]["deployment_id"], second["deployment"]["deployment_id"]]
    )
    assert read_tree(state / deployer.GENERATIONS / first["deployment"]["deployment_id"]) == FILES


def test_the_old_folder_stays_until_the_commit_and_goes_after_it(state, root):
    place(state, root)
    seen = {}

    def end_spy(started, journal_state, **kw):
        if journal_state == "committed":
            seen["names"] = leftovers(root)
        return ledger.finish(state, started, journal_state, **kw)

    def begin(approval):
        return ledger.start(
            state, skill_id=SKILL, plan_hash=PLAN, candidate_hash=CAND2,
            benchmark_record_hash=BENCH, binding_hash=BIND, approval_id=approval, alias=ALIAS,
            target_root_id=ROOT_ID, source_hash=SRC,
        )  # fmt: skip

    deployer.replace(
        state, root, ALIAS, FILES2, expected_state=watch(root)()["state_hash"], observe=watch(root),
        verify_tree=verify, candidate_hash=CAND2, gate=go(), begin=begin, end=end_spy,
    )  # fmt: skip
    assert len(seen["names"]) == 1 and seen["names"][0].endswith(".old")
    assert leftovers(root) == []


def test_a_state_that_is_not_the_one_expected_stops_it_before_the_gate_and_the_journal(state, root):
    place(state, root)
    called = []
    with pytest.raises(deployer.DeployError) as caught:
        swap(state, root, FILES2, CAND2, expected="sha256:" + "0" * 64,
             gate=lambda: called.append(1) or SECOND)  # fmt: skip
    assert caught.value.code == "state_changed" and called == []
    assert read_tree(root / ALIAS) == FILES and states(state) == ["started", "committed"]


def test_a_refused_gate_stops_it_with_nothing_written_and_nothing_started(state, root):
    place(state, root)

    def refuse():
        raise deployer.GateRefused("approval_used")

    with pytest.raises(deployer.GateRefused) as caught:
        swap(state, root, FILES2, CAND2, gate=refuse)
    assert caught.value.reason == "approval_used"
    assert read_tree(root / ALIAS) == FILES and entries(root) == [ALIAS]
    assert states(state) == ["started", "committed"] and len(generations(state)) == 1


def test_a_journal_that_refuses_the_start_stops_it_with_nothing_written(state, root):
    place(state, root)
    ledger.start(
        state, skill_id=SKILL, plan_hash=PLAN, candidate_hash=CAND2, benchmark_record_hash=BENCH,
        binding_hash=BIND, approval_id=APPROVAL, alias=ALIAS, target_root_id=ROOT_ID,
        source_hash=SRC,
    )  # fmt: skip
    with pytest.raises(ledger.Refused) as caught:
        swap(state, root, FILES2, CAND2)
    assert caught.value.reason == "interrupted"
    assert read_tree(root / ALIAS) == FILES and entries(root) == [ALIAS]


def test_two_replacements_at_once_let_one_through_and_the_other_is_busy(state, root):
    place(state, root)
    with deployer.locked(state), pytest.raises(deployer.DeployError) as caught:
        swap(state, root, FILES2, CAND2)
    assert caught.value.code == "busy" and read_tree(root / ALIAS) == FILES


def test_bad_file_names_are_refused_before_anything_is_written(state, root):
    place(state, root)
    with pytest.raises(ValueError):
        swap(state, root, {"../x": b"y"}, CAND2)
    assert read_tree(root / ALIAS) == FILES and states(state) == ["started", "committed"]


@pytest.mark.parametrize(
    ("where", "code"),
    [
        ("write", "copy_failed"),
        ("verify_tmp", "verify_failed"),
        ("archive", "archive_failed"),
        ("open_up", "copy_failed"),
        ("move_old", "switch_failed"),
        ("move_new", "switch_failed"),
        ("verify_after", "post_verify_failed"),
        ("commit", "record_failed"),
    ],
)
def test_a_failure_at_any_step_of_an_update_puts_the_old_generation_back_and_cleans_up(
    state, root, monkeypatch, where, code
):
    place(state, root)
    first_id = live_record(state)["deployment_id"]
    real_move, calls = deployer._move, []

    def move(src, dst):
        calls.append(1)
        if (where, len(calls)) in (("move_old", 1), ("move_new", 2)):
            raise OSError("no")
        return real_move(src, dst)

    monkeypatch.setattr(deployer, "_move", move)
    if where == "write":
        monkeypatch.setattr(
            deployer, "_write_tree", lambda f, files: (_ for _ in ()).throw(OSError("full"))
        )
    if where == "open_up":
        monkeypatch.setattr(deployer, "_open_up", lambda f: (_ for _ in ()).throw(OSError("no")))
    if where == "archive":
        monkeypatch.setattr(
            deployer, "store_generation",
            lambda *a, **k: (_ for _ in ()).throw(deployer.DeployError("archive_failed")),
        )  # fmt: skip

    def verify_bad(folder):
        found = verify(folder)
        tmp = folder.name.startswith(".scriptfy-")
        if where == "verify_tmp" and tmp and found == CAND2:
            return CAND
        if where == "verify_after" and folder.name == ALIAS and found == CAND2:
            return CAND
        return found

    def end(started, journal_state, **kw):
        if where == "commit" and journal_state == "committed":
            raise OSError("the journal cannot be written")
        return ledger.finish(state, started, journal_state, **kw)

    def begin(approval):
        return ledger.start(
            state, skill_id=SKILL, plan_hash=PLAN, candidate_hash=CAND2,
            benchmark_record_hash=BENCH, binding_hash=BIND, approval_id=approval, alias=ALIAS,
            target_root_id=ROOT_ID, source_hash=SRC,
        )  # fmt: skip

    with pytest.raises(deployer.DeployError) as caught:
        deployer.replace(
            state, root, ALIAS, FILES2, expected_state=watch(root)()["state_hash"],
            observe=watch(root), verify_tree=verify_bad, candidate_hash=CAND2, gate=go(),
            begin=begin, end=end,
            archive=lambda started: deployer.store_generation(
                state, started["deployment_id"], FILES2, expect_hash=CAND2, verify_tree=verify
            ),
            unarchive=lambda started: deployer.drop_generation(state, started["deployment_id"]),
        )  # fmt: skip
    assert caught.value.code == code
    assert read_tree(root / ALIAS) == FILES and entries(root) == [ALIAS]
    assert generations(state) == [first_id]
    last = ledger.read(state).records[-1]
    assert last["journal_state"] == "failed" and last["reason"] == code
    assert live_record(state)["generation"] == 1


def test_an_interrupt_in_the_middle_of_an_update_restores_cleans_up_and_is_passed_on(
    state, root, monkeypatch
):
    place(state, root)
    real_move, calls = deployer._move, []

    def move(src, dst):
        calls.append(1)
        if len(calls) == 2:
            raise KeyboardInterrupt
        return real_move(src, dst)

    monkeypatch.setattr(deployer, "_move", move)
    with pytest.raises(KeyboardInterrupt):
        swap(state, root, FILES2, CAND2)
    assert read_tree(root / ALIAS) == FILES and entries(root) == [ALIAS]
    assert ledger.read(state).records[-1]["reason"] == "aborted"
    assert len(generations(state)) == 1


# --- AT-0404-05, -06: taking a generation away and bringing the previous one back


def test_a_rollback_of_the_first_generation_takes_the_folder_away_and_nothing_else(state, root):
    place(state, root)
    (root / "other-skill").mkdir()
    result = swap(state, root, None, None, rollback=True, restored=None)
    assert entries(root) == ["other-skill"]
    assert result["deployment"]["action"] == "rollback" and result["folder"] is None
    assert result["deployment"]["artifact_hash"] is None
    assert live_record(state) is None and len(generations(state)) == 1  # the stored copy stays


def test_a_rollback_of_the_second_generation_brings_the_first_back_exactly(state, root):
    place(state, root)
    swap(state, root, FILES2, CAND2)
    restored = deployer.read_generation(
        state, live_record(state)["deployment_id"], expect_hash=CAND2, verify_tree=verify
    )
    assert restored == FILES2  # the generation in place
    first_id = next(r["deployment_id"] for r in ledger.read(state).records if r["generation"] == 1)
    files = deployer.read_generation(state, first_id, expect_hash=CAND, verify_tree=verify)
    result = swap(state, root, files, CAND, before=CAND2, rollback=True, restored=CAND)
    assert read_tree(root / ALIAS) == FILES and entries(root) == [ALIAS]
    assert result["deployment"]["artifact_hash"] == CAND
    assert live_record(state)["generation"] == 1 and len(generations(state)) == 2


def test_a_rollback_may_save_edits_aside_first_and_only_after_the_journal_has_its_start(
    state, root
):
    place(state, root)
    (root / ALIAS / "SKILL.md").write_bytes(b"my edit")
    order = []

    def aside():
        order.append(("aside", states(state), read_tree(root / ALIAS)["SKILL.md"]))
        deployer.quarantine_copy(state, "edited-0123456789abcdef", root / ALIAS)

    swap(state, root, None, None, rollback=True, restored=None, set_aside=aside,
         expected=watch(root)()["state_hash"])  # fmt: skip
    assert order == [("aside", ["started", "committed", "started"], b"my edit")]
    assert entries(root) == []
    assert read_tree(state / deployer.QUARANTINE / "edited-0123456789abcdef")["SKILL.md"] == (
        b"my edit"
    )


def test_a_rollback_that_cannot_save_the_edits_changes_nothing(state, root):
    place(state, root)
    (root / ALIAS / "SKILL.md").write_bytes(b"my edit")

    def aside():
        raise deployer.DeployError("quarantine_failed")

    with pytest.raises(deployer.DeployError) as caught:
        swap(state, root, None, None, rollback=True, restored=None, set_aside=aside,
             expected=watch(root)()["state_hash"])  # fmt: skip
    assert caught.value.code == "quarantine_failed"
    assert read_tree(root / ALIAS)["SKILL.md"] == b"my edit"
    assert entries(root) == [ALIAS]
    assert ledger.read(state).records[-1]["reason"] == "quarantine_failed"
    assert live_record(state)["generation"] == 1


def test_the_edited_folder_that_is_taken_away_is_removed_without_following_a_link(
    state, root, tmp_path
):
    place(state, root)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep")
    (root / ALIAS / "link").symlink_to(outside)
    swap(state, root, None, None, rollback=True, restored=None,
         expected=watch(root)()["state_hash"])  # fmt: skip
    assert entries(root) == [] and (outside / "keep.txt").read_text() == "keep"


def test_a_rollback_that_fails_when_moving_the_folder_aside_changes_nothing(
    state, root, monkeypatch
):
    place(state, root)

    def boom(src, dst):
        raise OSError("no")

    monkeypatch.setattr(deployer, "_move", boom)
    with pytest.raises(deployer.DeployError) as caught:
        swap(state, root, None, None, rollback=True, restored=None)
    assert caught.value.code == "switch_failed"
    assert read_tree(root / ALIAS) == FILES and entries(root) == [ALIAS]
    assert live_record(state)["generation"] == 1


# --- AT-0404-10: what a recovery does, after a process died

CRASH_AT = {
    "before_first_move": ("move", 1),
    "after_old_moved": ("move", 2),
    "before_commit": ("end", None),
}


def crash_script(state, root, where, *, rollback, files_literal, restored):
    call, nth = CRASH_AT[where]
    return textwrap.dedent(
        f"""
        import os, hashlib
        from pathlib import Path
        from scriptfy import deployer, deploy_ledger as ledger
        state, root = Path({str(state)!r}), Path({str(root)!r})
        def verify(folder):
            digest = hashlib.sha256()
            names = sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file())
            for n in names:
                digest.update(n.encode() + b"\\0" + (folder / n).read_bytes() + b"\\0")
            return "sha256:" + digest.hexdigest()
        real = deployer._move
        calls = []
        def move(src, dst):
            calls.append(1)
            if {call!r} == "move" and len(calls) == {nth!r}:
                os._exit(9)
            return real(src, dst)
        deployer._move = move
        def begin(approval):
            if {rollback!r}:
                return ledger.start_rollback(state, skill_id={SKILL!r}, alias={ALIAS!r},
                    target_root_id={ROOT_ID!r}, binding_hash={BIND!r}, approval_id=approval)
            return ledger.start(state, skill_id={SKILL!r}, plan_hash={PLAN!r},
                candidate_hash={CAND2!r}, benchmark_record_hash={BENCH!r}, binding_hash={BIND!r},
                approval_id=approval, alias={ALIAS!r}, target_root_id={ROOT_ID!r},
                source_hash={SRC!r})
        def end(started, journal_state, **kw):
            if {call!r} == "end":
                os._exit(9)
            raise SystemExit("an end must not be written here")
        files = {files_literal!r}
        seen = deployer.observe(root, {ALIAS!r}, verify_tree=verify, artifact_hash={CAND!r})
        deployer.replace(state, root, {ALIAS!r}, files, expected_state=seen["state_hash"],
            observe=lambda: deployer.observe(root, {ALIAS!r}, verify_tree=verify,
                                             artifact_hash={CAND!r}),
            verify_tree=verify, candidate_hash={restored!r}, gate=lambda: {SECOND!r},
            begin=begin, end=end,
            archive=None if {rollback!r} else (lambda s: deployer.store_generation(
                state, s["deployment_id"], files, expect_hash={CAND2!r}, verify_tree=verify)))
        """
    )


def crash(tmp_path, state, root, where, *, rollback=False):
    files, restored = (None, None) if rollback else (FILES2, CAND2)
    script = crash_script(
        state, root, where, rollback=rollback, files_literal=files, restored=restored
    )
    done = subprocess.run(  # noqa: S603 - the test's own interpreter, a fixed script
        [sys.executable, "-c", script], capture_output=True, text=True, check=False,
        env={**os.environ, "HOME": str(tmp_path / "h")}, timeout=60,
    )  # fmt: skip
    assert done.returncode == 9, done.stderr


def recover_now(state, root, **kw):
    started = ledger.unfinished(ledger.read(state).records, SKILL)[0]
    live = live_record(state)
    before = live["artifact_hash"] if live is not None else None
    rollback = started["action"] == "rollback"
    after = None if rollback else started["candidate_hash"]

    def untouched(seen):
        if rollback:
            return seen["state_hash"] == kw.get("approved_state")
        return seen["hash"] == before if before is not None else seen["kind"] == "absent"

    def end(record, journal_state, **extra):
        return ledger.finish(state, record, journal_state, **extra)

    return deployer.recover(
        state, root, ALIAS, started=started, expected_state=watch(root, before)()["state_hash"],
        observe=watch(root, before), before=before, after=after, is_untouched=untouched,
        gate=go(), end=end, verify_tree=verify,
        restore=lambda: deployer.read_generation(
            state, live["deployment_id"], expect_hash=before, verify_tree=verify
        ),
    )  # fmt: skip


@pytest.mark.parametrize("where", list(CRASH_AT))
def test_a_process_that_dies_during_an_update_leaves_only_a_start_and_a_recovery_undoes_it(
    tmp_path, state, root, where
):
    place(state, root)
    crash(tmp_path, state, root, where)
    assert states(state) == ["started", "committed", "started"]
    with pytest.raises(ledger.Refused) as caught:
        swap(state, root, FILES2, CAND2)
    assert caught.value.reason == "interrupted"
    result = recover_now(state, root)
    assert read_tree(root / ALIAS) == FILES and entries(root) == [ALIAS]
    assert result["deployment"]["journal_state"] == "failed"
    assert result["deployment"]["reason"] == "recovered"
    assert live_record(state)["generation"] == 1
    assert ledger.unfinished(ledger.read(state).records) == []
    assert len(generations(state)) == 1  # the stored copy of the generation that never was


@pytest.mark.parametrize("where", ["before_first_move", "before_commit"])
def test_a_process_that_dies_during_a_rollback_is_recovered_to_the_generation_in_place(
    tmp_path, state, root, where
):
    place(state, root)
    seen = watch(root)()["state_hash"]
    crash(tmp_path, state, root, where, rollback=True)
    result = recover_now(state, root, approved_state=seen)
    assert read_tree(root / ALIAS) == FILES and entries(root) == [ALIAS]
    assert result["deployment"]["reason"] == "recovered"
    assert live_record(state)["generation"] == 1


def test_a_recovery_that_has_nothing_to_undo_only_closes_the_record(tmp_path, state, root):
    place(state, root)
    crash(tmp_path, state, root, "before_first_move")
    assert len(leftovers(root)) == 1  # the temporary folder of the dead process
    result = recover_now(state, root)
    assert leftovers(root) == [] and result["steps"] == ["remove_tmp"]


def test_a_recovery_run_again_after_it_stopped_before_closing_the_record_gives_the_same_result(
    tmp_path, state, root
):
    place(state, root)
    crash(tmp_path, state, root, "after_old_moved")
    started = ledger.unfinished(ledger.read(state).records, SKILL)[0]

    def end_fails(record, journal_state, **kw):
        raise ledger.Refused("no_start")

    live = live_record(state)
    with pytest.raises(ledger.Refused):
        deployer.recover(
            state, root, ALIAS, started=started,
            expected_state=watch(root, CAND)()["state_hash"], observe=watch(root, CAND),
            before=CAND, after=CAND2, is_untouched=lambda s: s["hash"] == CAND, gate=go(),
            end=end_fails, verify_tree=verify,
            restore=lambda: deployer.read_generation(
                state, live["deployment_id"], expect_hash=CAND, verify_tree=verify
            ),
        )  # fmt: skip
    assert read_tree(root / ALIAS) == FILES and leftovers(root) == []  # done, record still open
    again = recover_now(state, root)
    assert again["steps"] == [] and again["deployment"]["reason"] == "recovered"
    assert read_tree(root / ALIAS) == FILES


def test_a_recovery_does_not_touch_a_folder_that_is_neither_what_was_there_nor_what_was_put(
    tmp_path, state, root
):
    place(state, root)
    crash(tmp_path, state, root, "after_old_moved")
    (root / ALIAS).mkdir()
    (root / ALIAS / "mine.txt").write_text("not scriptfy's")
    before = read_tree(root / ALIAS), entries(root)
    with pytest.raises(deployer.DeployError) as caught:
        recover_now(state, root)
    assert caught.value.code == "recovery_unsafe"
    assert (read_tree(root / ALIAS), entries(root)) == before
    assert len(ledger.unfinished(ledger.read(state).records)) == 1


def test_a_recovery_that_is_not_approved_changes_nothing(tmp_path, state, root):
    place(state, root)
    crash(tmp_path, state, root, "after_old_moved")
    names = entries(root)
    started = ledger.unfinished(ledger.read(state).records, SKILL)[0]

    def refuse():
        raise deployer.GateRefused("no_approval")

    with pytest.raises(deployer.GateRefused):
        deployer.recover(
            state, root, ALIAS, started=started,
            expected_state=watch(root, CAND)()["state_hash"], observe=watch(root, CAND),
            before=CAND, after=CAND2, is_untouched=lambda s: False, gate=refuse,
            end=lambda *a, **k: None, verify_tree=verify, restore=lambda: FILES,
        )  # fmt: skip
    assert entries(root) == names and len(ledger.unfinished(ledger.read(state).records)) == 1


def test_a_recovery_that_finds_the_folder_changed_since_it_was_looked_at_stops(
    tmp_path, state, root
):
    place(state, root)
    crash(tmp_path, state, root, "after_old_moved")
    started = ledger.unfinished(ledger.read(state).records, SKILL)[0]
    with pytest.raises(deployer.DeployError) as caught:
        deployer.recover(
            state, root, ALIAS, started=started, expected_state="sha256:" + "0" * 64,
            observe=watch(root, CAND), before=CAND, after=CAND2, is_untouched=lambda s: False,
            gate=go(), end=lambda *a, **k: None, verify_tree=verify, restore=lambda: FILES,
        )  # fmt: skip
    assert caught.value.code == "state_changed"


def test_a_first_application_that_died_after_claiming_the_name_is_recovered_to_nothing(
    tmp_path, state, root
):
    script = textwrap.dedent(
        f"""
        import os
        from pathlib import Path
        from scriptfy import deployer, deploy_ledger as ledger
        state, root = Path({str(state)!r}), Path({str(root)!r})
        def begin():
            return ledger.start(state, skill_id={SKILL!r}, plan_hash={PLAN!r},
                candidate_hash={CAND!r}, benchmark_record_hash={BENCH!r}, binding_hash={BIND!r},
                approval_id={APPROVAL!r}, alias={ALIAS!r}, target_root_id={ROOT_ID!r},
                source_hash={SRC!r})
        def die(tmp, target):
            os._exit(9)
        deployer._switch = die
        import hashlib
        def verify(folder):
            digest = hashlib.sha256()
            names = sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file())
            for n in names:
                digest.update(n.encode() + b"\\0" + (folder / n).read_bytes() + b"\\0")
            return "sha256:" + digest.hexdigest()
        deployer.apply(state, root, {ALIAS!r}, {FILES!r}, candidate_hash={CAND!r},
                       verify_tree=verify, begin=begin, end=lambda *a, **k: None)
        """
    )
    done = subprocess.run(  # noqa: S603 - the test's own interpreter, a fixed script
        [sys.executable, "-c", script], capture_output=True, text=True, check=False,
        env={**os.environ, "HOME": str(tmp_path / "h")}, timeout=60,
    )  # fmt: skip
    assert done.returncode == 9, done.stderr
    assert (root / ALIAS).is_dir() and listdir(root / ALIAS) == []  # the claimed, empty name
    result = recover_now(state, root)
    assert entries(root) == [] and result["steps"] == ["remove_tmp", "rmdir_target"]
    assert result["deployment"]["reason"] == "recovered"
    assert live_record(state) is None


# --- AT-0404-12: only the transactions' own temporary folders are swept


def test_the_temporary_folders_of_finished_transactions_are_swept_and_nothing_else(state, root):
    names = (
        ".scriptfy-aaaaaaaaaaaaaaaa.tmp", ".scriptfy-aaaaaaaaaaaaaaaa.old",
        ".scriptfy-bbbbbbbbbbbbbbbb.tmp", "keep-me", ".scriptfy-cccccccccccccccc.tmp",
    )  # fmt: skip
    for name in names:
        (root / name).mkdir()
        (root / name / "f").write_text("x")
    (root / ".scriptfy-aaaaaaaaaaaaaaaa.tmp" / "deep").mkdir()
    removed = deployer.sweep(root, {"aaaaaaaaaaaaaaaa", "cccccccccccccccc"})
    assert sorted(removed) == [
        ".scriptfy-aaaaaaaaaaaaaaaa.old", ".scriptfy-aaaaaaaaaaaaaaaa.tmp",
        ".scriptfy-cccccccccccccccc.tmp",
    ]  # fmt: skip
    assert entries(root) == [".scriptfy-bbbbbbbbbbbbbbbb.tmp", "keep-me"]


def test_a_sweep_does_not_follow_a_link_and_ignores_a_name_that_is_not_a_token(
    state, root, tmp_path
):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep")
    (root / ".scriptfy-aaaaaaaaaaaaaaaa.tmp").symlink_to(outside)
    deployer.sweep(root, {"aaaaaaaaaaaaaaaa", "../outside", "zz"})
    assert (outside / "keep.txt").read_text() == "keep"
    assert not (root / ".scriptfy-aaaaaaaaaaaaaaaa.tmp").exists()


def test_an_update_sweeps_the_leftovers_of_finished_transactions_first(state, root):
    place(state, root)
    (root / ".scriptfy-dddddddddddddddd.old").mkdir()
    swap(state, root, FILES2, CAND2, sweep=lambda: deployer.sweep(root, {"dddddddddddddddd"}))
    assert entries(root) == [ALIAS]


def test_a_folder_can_be_saved_only_if_everything_in_it_is_a_plain_small_file(
    state, root, tmp_path
):
    place(state, root)
    assert deployer.savable(root / ALIAS) is True
    assert deployer.savable(root / "missing") is False
    assert deployer.savable(root / ALIAS, max_files=2) is False
    assert deployer.savable(root / ALIAS, max_file=5) is False
    (root / ALIAS / "link").symlink_to(tmp_path)
    assert deployer.savable(root / ALIAS) is False
    (root / "plain-file").write_text("x")
    assert deployer.savable(root / "plain-file") is False
