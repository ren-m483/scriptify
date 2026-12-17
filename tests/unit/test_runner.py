# ruff: noqa: E501, S108
"""AT-0304-01, 03, 15, 18: the runner's arguments, its checks and its refusals.

No container is started here. Where docker is needed a fake ``docker`` (``tests/fake_docker.py``)
stands in; it runs nothing it is given, so the tests also show that a candidate is never
started when the environment is not usable.
"""

import json
import os
import re
import shutil
import subprocess
import sys

import pytest

from scriptfy import runner
from tests.fake_docker import FakeDocker

RUN_ID = "0123456789abcdef"
NAME = runner.NAME_PREFIX + RUN_ID
COMMAND = ["python3", "-I", "scripts/run.py", "--input", "/in/request.json", "--out", "/out"]
GOOD_PROBE = {
    "uid": 65534,
    "gid": 65534,
    "python": "3.12.16",
    "cap_eff": "0000000000000000",
    "no_new_privs": "1",
    "writable": {"root": False, "work": False, "in": False, "out": True, "tmp": True, "etc": False},
    "mounts": [
        ["/", "ro,relatime"],
        ["/proc", "rw,nosuid"],
        ["/dev", "rw,nosuid"],
        ["/sys", "ro,nosuid"],
        ["/sys/fs/cgroup", "ro"],
        ["/in", "ro,nosuid,nodev,relatime"],
        ["/out", "rw,nosuid,nodev,relatime"],
        ["/tmp", "rw,nosuid,nodev,noexec,relatime"],
        ["/work", "ro,nosuid,nodev,relatime"],
        ["/etc/hostname", "ro"],
        ["/etc/hosts", "ro"],
        ["/etc/resolv.conf", "ro"],
        ["/proc/kcore", "rw,nosuid"],
    ],
    "env": ["GPG_KEY", "HOME", "HOSTNAME", "LANG", "PATH", "PYTHONDONTWRITEBYTECODE",
            "PYTHONUNBUFFERED", "PYTHONUTF8", "PYTHON_SHA256", "PYTHON_VERSION"],
    "connect_errno": 101,
    "dns": "failed",
    "host_paths": [],
    "memory_max": str(512 * 1024 * 1024),
    "pids_max": "64",
}  # fmt: skip


def argv(tmp_path, limits=runner.LIMITS, command=COMMAND):
    return runner.run_argv(NAME, RUN_ID, tmp_path / RUN_ID, command, limits)


def pairs(items):
    """``--name value`` pairs of an argument list (the values after each option)."""
    found: dict[str, list[str]] = {}
    for position, item in enumerate(items[:-1]):
        if item.startswith("--"):
            found.setdefault(item, []).append(items[position + 1])
    return found


# --- AT-0304-03: what is handed to docker


def test_the_container_gets_every_isolation_option_of_the_adr(tmp_path):
    items = argv(tmp_path)
    found = pairs(items)
    assert items[0] == "run" and found["--name"] == [NAME]
    assert found["--pull"] == ["never"] and "--read-only" in items
    assert found["--network"] == ["none"] and found["--ipc"] == ["none"]
    assert found["--cap-drop"] == ["ALL"] and found["--security-opt"] == ["no-new-privileges"]
    assert found["--user"] == ["65534:65534"] and found["--workdir"] == ["/work"]
    assert found["--pids-limit"] == ["64"] and found["--cpus"] == ["1"]
    assert found["--memory"] == ["512m"] and found["--memory-swap"] == ["512m"]
    assert found["--tmpfs"] == ["/tmp:rw,noexec,nosuid,size=64m"]
    assert found["--log-driver"] == ["none"]
    assert sorted(found["--ulimit"]) == ["core=0", "fsize=1048576", "nofile=64:64"]
    assert f"scriptfy.run={RUN_ID}" in found["--label"]
    assert any(label.startswith("scriptfy.pid=") for label in found["--label"])


def test_the_image_is_pinned_by_digest_and_the_command_comes_last(tmp_path):
    items = argv(tmp_path)
    assert runner.IMAGE.startswith("python@sha256:") and re.fullmatch(
        r"python@sha256:[0-9a-f]{64}", runner.IMAGE
    )
    assert items[-len(COMMAND) - 1] == runner.IMAGE and items[-len(COMMAND) :] == COMMAND
    assert sum("@sha256:" in item for item in items) == 1


def test_only_work_in_and_out_are_mounted_and_only_out_can_be_written(tmp_path):
    items = argv(tmp_path)
    mounts = [items[i + 1] for i, item in enumerate(items) if item == "--mount"]
    assert "-v" not in items and "--volume" not in items and len(mounts) == 3
    found = {}
    for spec in mounts:
        parts = spec.split(",")
        assert parts[0] == "type=bind"
        found[dict(p.split("=") for p in parts[1:] if "=" in p)["target"]] = (
            "readonly" in parts,
            dict(p.split("=") for p in parts[1:] if "=" in p)["source"],
        )
    assert {k: v[0] for k, v in found.items()} == {"/work": True, "/in": True, "/out": False}
    for target, (_, source) in found.items():
        assert source == str(tmp_path / RUN_ID / target.lstrip("/"))


@pytest.mark.parametrize(
    "forbidden",
    [
        "--privileged", "--cap-add", "--device", "--pid", "--userns", "--uts", "--env-file",
        "--volumes-from", "--publish", "-p", "-P", "--add-host", "--dns", "--link", "--rm",
        "--volume", "-v", "--entrypoint", "--init", "--gpus", "--cgroupns", "--security-opt=seccomp=unconfined",
    ],
)  # fmt: skip
def test_nothing_that_widens_the_container_is_ever_passed(tmp_path, forbidden):
    assert forbidden not in argv(tmp_path)


def test_no_option_names_a_host_variable_the_docker_socket_or_the_home():
    tmp_path = runner.Path("/var/scriptfy-test-runs")
    text = "\n".join(argv(tmp_path))
    for word in ("docker.sock", "/Users", "/home", ".ssh", ".claude", "unconfined", "host"):
        assert word not in text, word
    envs = [item for i, item in enumerate(argv(tmp_path)) if argv(tmp_path)[i - 1] == "-e"]
    assert sorted(envs) == sorted(f"{k}={v}" for k, v in runner.FIXED_ENV.items())
    assert all("=" in e for e in envs)  # never ``-e NAME`` (that would copy the host's value)


@pytest.mark.parametrize(
    "limits",
    [
        runner.Limits(memory="64m", pids=8, cpus="0.5", tmp_size="1m"),
        runner.Limits(timeout_seconds=1, out_total_bytes=10, out_file_bytes=2),
    ],
)
def test_other_limits_change_the_numbers_not_the_isolation(tmp_path, limits):
    found = pairs(argv(tmp_path, limits))
    assert found["--network"] == ["none"] and found["--user"] == ["65534:65534"]
    assert found["--memory"] == [limits.memory] and found["--pids-limit"] == [str(limits.pids)]
    assert f"fsize={limits.out_file_bytes}" in found["--ulimit"]


@pytest.mark.parametrize(
    ("name", "run_id"),
    [("scriptfy-run-x", "x"), (NAME, "zz23456789abcdef"), ("other", RUN_ID), (NAME, RUN_ID + "0"),
     (NAME + "; rm", RUN_ID), ("", "")],
)  # fmt: skip
def test_the_name_and_label_are_checked(tmp_path, name, run_id):
    with pytest.raises(runner.RunnerError):
        runner.run_argv(name, run_id, tmp_path, COMMAND)


@pytest.mark.parametrize("bad", ["a,b", 'a"b', "a\nb", "a\x00b"])
def test_a_folder_path_that_could_change_the_mount_options_is_refused(tmp_path, bad):
    with pytest.raises(runner.RunnerError):
        runner.run_argv(NAME, RUN_ID, tmp_path / bad, COMMAND)


def test_a_relative_run_folder_is_refused(tmp_path):
    with pytest.raises(runner.RunnerError):
        runner.run_argv(NAME, RUN_ID, runner.Path("relative"), COMMAND)


# --- the command inside the container


def test_the_manifest_command_becomes_the_isolated_command():
    manifest = ["python3", "scripts/run.py", "--input", "{input}", "--out", "{output_dir}"]
    assert runner.container_command(manifest) == COMMAND
    assert runner.container_command(["python3", "scripts/run.py"]) == [
        "python3", "-I", "scripts/run.py",
    ]  # fmt: skip


@pytest.mark.parametrize(
    "command",
    [
        [],
        "python3 scripts/run.py",
        ["python", "scripts/run.py"],
        ["/usr/bin/python3", "scripts/run.py"],
        ["sh", "-c", "x"],
        ["python3", "other.py"],
        ["python3", "scripts/run.py", "x"],
        ["python3", "scripts/run.py", "--input", "{input}", "{input}"],
        ["python3", "scripts/run.py", "--a", "{input}", "--b", "{input}"],
        ["python3", "scripts/run.py", "--out", "{output_dir}", "--o", "{output_dir}"],
        ["python3", "scripts/run.py", "--input", "{home}"],
        ["python3", "scripts/run.py", "--input", "/etc/passwd"],
        ["python3", "scripts/run.py", "-c", "{input}"],
        ["python3", "scripts/run.py", "--Input"],
        ["python3", "scripts/run.py", "--x;rm"],
        ["python3", "scripts/run.py", None],
    ],
)
def test_a_command_the_manifest_check_would_refuse_is_refused_again(command):
    with pytest.raises(runner.RunnerError):
        runner.container_command(command)


# --- what is in /out (AT-0304-10)


def test_scan_out_counts_plain_files_and_accepts_them(tmp_path):
    (tmp_path / "result.json").write_bytes(b"x" * 10)
    (tmp_path / "log.txt").write_bytes(b"y" * 5)
    assert runner.scan_out(tmp_path) == (15, [])
    files, violations = runner.read_out(tmp_path)
    assert files == {"result.json": b"x" * 10, "log.txt": b"y" * 5} and violations == []


def test_nothing_in_out_is_followed_or_read_when_it_is_not_a_plain_file(tmp_path):
    secret = tmp_path / "host" / "secret.txt"
    secret.parent.mkdir()
    secret.write_text("TOP SECRET")
    out = tmp_path / "out"
    out.mkdir()
    (out / "link").symlink_to(secret)
    (out / "dirlink").symlink_to(secret.parent)
    (out / "sub").mkdir()
    (out / "sub" / "inner.json").write_text("{}")
    os.mkfifo(out / "pipe")
    (out / "ok.json").write_text("{}")
    files, violations = runner.read_out(out)
    assert set(files) == {"ok.json"} and b"TOP SECRET" not in b"".join(files.values())
    text = " ".join(violations)
    for word in ("link", "dirlink", "sub", "pipe"):
        assert word in text
    assert "is a link" in text and "is a folder" in text and "is not a regular file" in text


@pytest.mark.parametrize("name", ["a b", ".hidden", "a\nb", "é.json", "x" * 65, "a;b", "-x"])
def test_an_unsafe_file_name_is_a_violation_and_is_never_read(tmp_path, name):
    (tmp_path / name).write_text("data")
    files, violations = runner.read_out(tmp_path)
    assert files == {} and violations and "not an allowed file name" in violations[0]
    assert "\n" not in violations[0]


def test_too_many_files_too_big_a_file_and_too_much_in_all_are_violations(tmp_path):
    small = runner.Limits(out_entries=3, out_file_bytes=10, out_total_bytes=25)
    for index in range(4):
        (tmp_path / f"f{index}").write_bytes(b"x")
    assert any("more than 3 entries" in v for v in runner.scan_out(tmp_path, small)[1])
    for index in range(4):
        (tmp_path / f"f{index}").unlink()
    (tmp_path / "big").write_bytes(b"x" * 11)
    assert any("larger than 10" in v for v in runner.scan_out(tmp_path, small)[1])
    (tmp_path / "big").unlink()
    for index in range(3):
        (tmp_path / f"f{index}").write_bytes(b"x" * 9)
    total, violations = runner.scan_out(tmp_path, small)
    assert total == 27 and any("more than 25 bytes" in v for v in violations)
    files, _ = runner.read_out(tmp_path, small)
    assert all(len(data) <= 10 for data in files.values())


def test_an_unreadable_output_folder_is_a_violation_not_a_crash(tmp_path):
    assert runner.scan_out(tmp_path / "missing")[1] == ["the output folder cannot be listed"]
    assert runner.read_out(tmp_path / "missing")[0] == {}


# --- the environment check's judgement of what it measured


def problems(**change):
    data = json.loads(json.dumps(GOOD_PROBE))
    for key, value in change.items():
        data[key] = value
    return runner._probe_problems(data)  # noqa: SLF001


def test_the_good_measurement_has_no_problem():
    assert problems() == []


@pytest.mark.parametrize(
    ("change", "word"),
    [
        ({"uid": 0}, "uid"),
        ({"gid": 0}, "gid"),
        ({"cap_eff": "00000000a80425fb"}, "cap_eff"),
        ({"no_new_privs": "0"}, "no_new_privs"),
        ({"writable": {**GOOD_PROBE["writable"], "root": True}}, "root can be written"),
        ({"writable": {**GOOD_PROBE["writable"], "work": True}}, "work can be written"),
        ({"writable": {**GOOD_PROBE["writable"], "in": True}}, "in can be written"),
        ({"writable": {**GOOD_PROBE["writable"], "etc": True}}, "etc can be written"),
        ({"writable": {**GOOD_PROBE["writable"], "out": False}}, "out cannot be written"),
        ({"writable": {**GOOD_PROBE["writable"], "tmp": False}}, "tmp cannot be written"),
        ({"connect_errno": "connected"}, "unreachable"),
        ({"connect_errno": 110}, "unreachable"),
        ({"dns": "resolved"}, "resolved"),
        ({"host_paths": ["/Users"]}, "host paths"),
        ({"host_paths": ["/var/run/docker.sock"]}, "docker.sock"),
        ({"memory_max": "max"}, "memory limit"),
        ({"memory_max": None}, "memory limit"),
        ({"pids_max": "max"}, "process limit"),
        ({"env": [*GOOD_PROBE["env"], "AWS_SECRET_ACCESS_KEY"]}, "AWS_SECRET_ACCESS_KEY"),
        ({"env": [*GOOD_PROBE["env"], "SCRIPTFY_CANARY"]}, "SCRIPTFY_CANARY"),
        ({"mounts": [*GOOD_PROBE["mounts"], ["/Users/someone", "rw"]]}, "unexpected mounts"),
        ({"mounts": [*GOOD_PROBE["mounts"], ["/var/run/docker.sock", "rw"]]}, "unexpected mounts"),
        ({"mounts": [m for m in GOOD_PROBE["mounts"] if m[0] != "/work"]}, "missing mounts"),
        ({"mounts": [["/tmp", "rw,nosuid"] if m[0] == "/tmp" else m for m in GOOD_PROBE["mounts"]]}, "run programs"),
        ({"mounts": [["/work", "rw,nosuid"] if m[0] == "/work" else m for m in GOOD_PROBE["mounts"]]}, "read-only"),
        ({"mounts": [["/in", "rw,nosuid"] if m[0] == "/in" else m for m in GOOD_PROBE["mounts"]]}, "read-only"),
    ],
)  # fmt: skip
def test_a_measurement_that_shows_a_weaker_isolation_is_a_problem(change, word):
    found = problems(**change)
    assert found and word in " ".join(found)


@pytest.mark.parametrize("data", [None, [], "x", 1])
def test_an_answer_that_is_not_a_measurement_is_a_problem(data):
    assert runner._probe_problems(data)  # noqa: SLF001


# --- AT-0304-01: BLOCKED, never a run on the host


def fake_report(tmp_path, **config):
    fake = FakeDocker(tmp_path / "bin", **config)
    return fake, runner.check_environment(fake.env, tmp_path / "runs")


def test_without_docker_the_answer_is_blocked_and_nothing_else_is_tried(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    report = runner.check_environment({"PATH": str(empty)}, tmp_path / "runs")
    assert report["ready"] is False and report["host_execution"] is False
    assert report["blocked"] == ["docker was not found"]
    assert [c["name"] for c in report["checks"]] == ["docker_cli"]


def test_a_daemon_that_does_not_answer_is_blocked_before_anything_is_started(tmp_path):
    fake, report = fake_report(tmp_path, daemon=False)
    assert report["ready"] is False and "daemon" in report["blocked"][0]
    assert fake.subcommands() == ["version"]


@pytest.mark.parametrize(
    "config",
    [
        {"image": False},
        {"repo_digests": []},
        {"repo_digests": ["python@sha256:" + "0" * 64]},
        {"repo_digests": ["other@sha256:" + runner.IMAGE_DIGEST[7:] + "0"]},
    ],
)
def test_an_image_that_is_missing_or_is_not_the_pinned_one_is_blocked(tmp_path, config):
    fake, report = fake_report(tmp_path, **config)
    assert report["ready"] is False and "pinned image" in report["blocked"][0]
    assert "run" not in fake.subcommands()


def test_too_little_disk_is_blocked_before_anything_is_started(tmp_path, monkeypatch):
    monkeypatch.setattr(
        shutil,
        "disk_usage",
        lambda _p: shutil._ntuple_diskusage(10, 9, 1024),  # noqa: SLF001
    )
    fake, report = fake_report(tmp_path)
    assert report["ready"] is False and "disk" in report["blocked"][0]
    assert "run" not in fake.subcommands()


def test_a_probe_that_shows_weak_isolation_blocks(tmp_path):
    weak = GOOD_PROBE | {"uid": 0, "connect_errno": "connected"}
    fake, report = fake_report(tmp_path, stdout=json.dumps(weak))
    assert report["ready"] is False and report["probe"]["uid"] == 0
    assert "isolation" in report["blocked"][0]
    detail = next(c["detail"] for c in report["checks"] if c["name"] == "isolation")
    assert "uid" in detail and "unreachable" in detail


@pytest.mark.parametrize(
    "config",
    [
        {"stdout": "not json"},
        {"stdout": ""},
        {"run_exit": 1, "stdout": json.dumps(GOOD_PROBE)},
        {"run_fails": "OCI runtime create failed"},
        {"no_container": True, "stdout": json.dumps(GOOD_PROBE)},
    ],
)
def test_a_probe_that_fails_or_does_not_start_blocks(tmp_path, config):
    _, report = fake_report(tmp_path, **config)
    assert report["ready"] is False and report["blocked"]


def test_a_good_measurement_is_ready_and_the_fake_was_asked_the_documented_things(tmp_path):
    fake, report = fake_report(tmp_path, stdout=json.dumps(GOOD_PROBE))
    assert report["ready"] is True and report["blocked"] == [] and report["host_execution"] is False
    assert set(fake.subcommands()) <= {"version", "image", "run", "inspect", "rm", "ps"}
    (run,) = [c for c in fake.calls() if c["args"][0] == "run"]
    assert run["args"][run["args"].index("--network") + 1] == "none"
    assert runner.IMAGE in run["args"]
    assert fake.env == {"PATH": str(fake.folder)}


def test_a_candidate_is_never_started_when_docker_is_missing(tmp_path):
    marker = tmp_path / "ran-on-the-host"
    source = f"open({str(marker)!r}, 'w').write('x')\n"
    empty = tmp_path / "empty"
    empty.mkdir()
    result = runner.execute(
        {"scripts/run.py": source.encode()}, COMMAND, {}, base_dir=tmp_path / "runs",
        env={"PATH": str(empty)},
    )  # fmt: skip
    assert result["ran"] is False and "docker was not found" in result["infra_error"]
    assert not marker.exists() and not (tmp_path / "runs").exists()


def test_a_candidate_is_never_started_by_the_host_even_when_docker_is_fake(tmp_path):
    marker = tmp_path / "ran-on-the-host"
    source = f"import pathlib\npathlib.Path({str(marker)!r}).write_text('x')\n"
    fake = FakeDocker(tmp_path / "bin", stdout="{}")
    result = runner.execute(
        {"scripts/run.py": source.encode()}, COMMAND, {}, base_dir=tmp_path / "runs", env=fake.env
    )
    assert result["ran"] is True and not marker.exists()
    assert not list((tmp_path / "runs").iterdir())  # the run folder is removed afterwards


def test_a_run_does_not_start_when_the_disk_is_nearly_full(tmp_path, monkeypatch):
    fake = FakeDocker(tmp_path / "bin")
    monkeypatch.setattr(
        shutil,
        "disk_usage",
        lambda _p: shutil._ntuple_diskusage(10, 9, 1024),  # noqa: SLF001
    )
    result = runner.execute({"scripts/run.py": b"x=1\n"}, COMMAND, {}, base_dir=tmp_path / "r",
                            env=fake.env)  # fmt: skip
    assert result["ran"] is False and "free" in result["infra_error"]
    assert "run" not in fake.subcommands()


# --- the run folder the container is given


def test_the_folders_handed_to_docker_hold_exactly_the_copies_and_an_empty_out(tmp_path):
    fake = FakeDocker(tmp_path / "bin", stdout="{}")
    files = {"scripts/run.py": b"print(1)\n", "scriptfy.manifest.json": b"{}\n"}
    result = runner.execute(files, COMMAND, {"a.csv": b"1,2\n", "request.json": b"{}\n"},
                            base_dir=tmp_path / "runs", env=fake.env)  # fmt: skip
    (call,) = [c for c in fake.calls() if c["args"][0] == "run"]
    work, inp, out = call["mounts"]["/work"], call["mounts"]["/in"], call["mounts"]["/out"]
    assert work["readonly"] and inp["readonly"] and not out["readonly"]
    assert work["files"] == {k: v.decode() for k, v in files.items()}
    assert set(inp["files"]) == {"a.csv", "request.json"}
    assert out["entries"] == {} and out["mode"] == "0o777"
    assert work["entries"]["scripts/run.py"] == "0o444" and work["entries"]["scripts"] == "0o555"
    assert inp["entries"]["a.csv"] == "0o444" and work["mode"] == "0o555"
    assert result["container_removed"] is True


@pytest.mark.parametrize(
    "path", ["../x", "/abs", "a/../b", ".", "", "a//b", "a/b/c/d/e", "a\nb", "a\\b", "x/./y"]
)
def test_a_candidate_path_that_could_escape_the_run_folder_is_refused(tmp_path, path):
    fake = FakeDocker(tmp_path / "bin")
    result = runner.execute({path: b"x"}, COMMAND, {}, base_dir=tmp_path / "runs", env=fake.env)
    assert result["ran"] is False and "run folder" in result["infra_error"]
    assert "run" not in fake.subcommands() and not list((tmp_path / "runs").iterdir())


def test_a_run_folder_with_a_folder_that_cannot_be_opened_is_still_removed(tmp_path):
    target = tmp_path / "gone"
    (target / "locked" / "inner").mkdir(parents=True)
    (target / "locked" / "inner" / "f").write_text("x")
    (target / "locked").chmod(0)
    runner._remove_tree(target)  # noqa: SLF001
    assert not target.exists()


# --- AT-0304-15: nothing is left behind


def test_a_container_that_did_not_start_is_an_infrastructure_error_not_a_candidate_failure(
    tmp_path,
):
    fake = FakeDocker(
        tmp_path / "bin", run_fails="mounts denied: the path is not shared", no_container=True
    )
    result = runner.execute({"scripts/run.py": b"x=1\n"}, COMMAND, {}, base_dir=tmp_path / "r",
                            env=fake.env)  # fmt: skip
    assert result["ran"] is False and "did not start" in result["infra_error"]
    assert "mounts denied" in result["infra_error"]


def test_a_started_container_that_exits_125_is_the_candidates_own_exit_code(tmp_path):
    fake = FakeDocker(tmp_path / "bin", run_exit=125, state={
        "ExitCode": 125, "OOMKilled": False, "StartedAt": "2026-12-17T00:00:00Z"})  # fmt: skip
    result = runner.execute({"scripts/run.py": b"x=1\n"}, COMMAND, {}, base_dir=tmp_path / "r",
                            env=fake.env)  # fmt: skip
    assert result["ran"] is True and result["exit_code"] == 125 and result["infra_error"] is None


def test_the_container_is_removed_and_the_label_checked_after_every_run(tmp_path):
    fake = FakeDocker(tmp_path / "bin", stdout="{}")
    runner.execute({"scripts/run.py": b"x=1\n"}, COMMAND, {}, base_dir=tmp_path / "r", env=fake.env)
    subs = fake.subcommands()
    assert subs.index("rm") > subs.index("run") and "ps" in subs[subs.index("rm") :]
    rm = next(c for c in fake.calls() if c["args"][0] == "rm")
    assert rm["args"] == ["rm", "--force", NAME_OF(fake)]


def NAME_OF(fake):  # noqa: N802
    run = next(c for c in fake.calls() if c["args"][0] == "run")
    return run["args"][run["args"].index("--name") + 1]


def test_a_container_that_cannot_be_removed_is_reported(tmp_path):
    fake = FakeDocker(tmp_path / "bin", stdout="{}", leftover=True)
    result = runner.execute({"scripts/run.py": b"x=1\n"}, COMMAND, {}, base_dir=tmp_path / "r",
                            env=fake.env)  # fmt: skip
    assert result["container_removed"] is False


def dead_pid() -> int:
    child = subprocess.Popen([sys.executable, "-c", "pass"])  # noqa: S603
    child.wait()
    return child.pid


def test_only_labelled_containers_of_a_dead_process_are_removed(tmp_path):
    lines = (
        f"aaa111 {dead_pid()}\n"  # dead owner: removed
        f"bbb222 {os.getpid()}\n"  # this process is alive: left alone
        "ccc333 \n"  # no pid label: left alone
        "ddd444 notanumber\n"  # malformed: left alone
        f"eee555 {dead_pid()}\n"
    )
    fake = FakeDocker(tmp_path / "bin", ps_lines=lines)
    removed = runner.cleanup_stale(fake.env)
    assert removed == ["aaa111", "eee555"]
    rms = [c["args"] for c in fake.calls() if c["args"][0] == "rm"]
    assert rms == [["rm", "--force", "aaa111"], ["rm", "--force", "eee555"]]
    (ps,) = [c["args"] for c in fake.calls() if c["args"][0] == "ps"]
    assert "label=scriptfy.run" in ps  # it only ever asks for Scriptfy's own label


def test_cleanup_does_nothing_without_docker(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert runner.cleanup_stale({"PATH": str(empty)}) == []


def test_the_client_gets_only_the_variables_it_needs_to_find_its_daemon():
    env = runner.docker_env(
        {"PATH": "/bin", "HOME": "/h", "DOCKER_HOST": "unix:///x", "AWS_SECRET": "s",
         "ANTHROPIC_API_KEY": "k", "SCRIPTFY_CANARY": "c", "SSH_AUTH_SOCK": "/s"}
    )  # fmt: skip
    assert env == {"PATH": "/bin", "HOME": "/h", "DOCKER_HOST": "unix:///x"}


def test_the_probe_writes_only_files_whose_name_the_out_watcher_allows():
    """A hidden name in /out was seen by the watcher mid-write and killed the probe (flaky)."""
    names = re.findall(r'os\.path\.join\(folder, "([^"]+)"\)', runner.PROBE)
    assert names and all(runner.SAFE_NAME.match(name) for name in names), names
    assert '".probe"' not in runner.PROBE


def test_a_failed_listing_removes_nothing(tmp_path):
    lines = f"aaa111 {dead_pid()}\n"
    fake = FakeDocker(tmp_path / "bin", ps_lines=lines, ps_exit=1)
    assert runner.cleanup_stale(fake.env) == []
    assert "rm" not in fake.subcommands()


def test_the_limits_are_exact_not_approximate(tmp_path):
    """A file, a count and a total exactly at the limit are allowed; one more is not."""
    limits = runner.Limits(out_entries=3, out_file_bytes=10, out_total_bytes=25)
    (tmp_path / "a").write_bytes(b"x" * 10)
    (tmp_path / "b").write_bytes(b"x" * 10)
    (tmp_path / "c").write_bytes(b"x" * 5)
    assert runner.scan_out(tmp_path, limits) == (25, [])  # 3 entries, 10 bytes, 25 in all
    (tmp_path / "c").write_bytes(b"x" * 6)
    assert any("more than 25 bytes" in v for v in runner.scan_out(tmp_path, limits)[1])
    (tmp_path / "c").write_bytes(b"x" * 5)
    (tmp_path / "a").write_bytes(b"x" * 11)
    assert any("a: larger than 10" in v for v in runner.scan_out(tmp_path, limits)[1])
    (tmp_path / "a").write_bytes(b"x" * 10)
    (tmp_path / "d").write_bytes(b"")
    assert any("more than 3 entries" in v for v in runner.scan_out(tmp_path, limits)[1])


def test_the_entry_just_past_the_count_limit_is_still_looked_at(tmp_path):
    limits = runner.Limits(out_entries=3)
    for name in ("a", "b", "c"):
        (tmp_path / name).write_text("x")
    (tmp_path / "d").symlink_to(tmp_path / "a")
    violations = runner.scan_out(tmp_path, limits)[1]
    assert any("d: is a link" in v for v in violations)
