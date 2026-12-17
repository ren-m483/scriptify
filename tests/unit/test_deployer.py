"""AT-0403-08, -09, -10, -11: the atomic application, the lock and the failures."""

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
            alias=ALIAS, target_root_id=ROOT_ID,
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
                approval_id={APPROVAL!r}, alias={ALIAS!r}, target_root_id={ROOT_ID!r})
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
