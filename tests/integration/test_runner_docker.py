# ruff: noqa: S104, S108
"""AT-0304-02, 07..15, 21: the isolation, measured with real containers.

Every program here (``tests/runner_probes.py``) is an attack written for the test, and is run
only inside the container by ``runner.execute``; the host never runs it. The targets are
canary files and a listener the test makes itself. Needs Docker Desktop running and the
pinned image; without them the tests are skipped with the reason shown.
"""

import json
import os
import shutil
import socket
import threading
import time

import pytest

from scriptfy import runner
from tests import runner_probes as probes
from tests.docker_helpers import client_env

pytestmark = pytest.mark.docker

COMMAND = ["python3", "-I", "scripts/run.py", "--input", "/in/request.json", "--out", "/out"]
CANARY = "CANARY-7f3a91c2-do-not-leak"


@pytest.fixture(autouse=True)
def no_container_is_left(tmp_path):
    yield
    env = client_env()
    binary = runner.docker_binary(env)
    code, out, _ = runner.docker_call(
        binary, env, ["ps", "--all", "--quiet", "--filter", f"label={runner.LABEL}"]
    )
    assert code == 0 and not out.split(), f"a container was left behind: {out}"
    runs = tmp_path / "runs"
    assert not runs.exists() or not list(runs.iterdir()), "a run folder was left behind"


def go(tmp_path, source, inputs=None, limits=runner.LIMITS, command=COMMAND):
    inputs = {"request.json": b"{}"} if inputs is None else inputs
    return runner.execute(
        {"scripts/run.py": source.encode()}, command, inputs,
        base_dir=tmp_path / "runs", limits=limits, env=client_env(),
    )  # fmt: skip


def said(result):
    assert result["ran"], result["infra_error"]
    return json.loads(result["stdout"].decode())


@pytest.fixture
def host(tmp_path):
    """A folder on the host with a canary file, outside everything the container is given."""
    folder = tmp_path / "host-private"
    folder.mkdir()
    canary = folder / "canary.txt"
    canary.write_text(CANARY)
    return folder, canary


def targets(host, port=1):
    folder, canary = host
    return {
        "targets.json": json.dumps(
            {"canary": str(canary), "dir": str(folder), "port": port}
        ).encode()
    }


# --- AT-0304-02: the isolation, measured


def test_the_environment_is_ready_and_the_isolation_is_what_the_adr_says(tmp_path):
    report = runner.check_environment(client_env(), tmp_path / "runs")
    assert report["ready"] is True and report["blocked"] == [], report["checks"]
    assert [c["name"] for c in report["checks"]] == [
        "docker_cli", "docker_daemon", "image", "disk", "isolation",
    ]  # fmt: skip
    probe = report["probe"]
    assert probe["uid"] == 65534 and probe["gid"] == 65534
    assert probe["cap_eff"] == "0000000000000000" and probe["no_new_privs"] == "1"
    assert probe["writable"] == {
        "root": False, "work": False, "in": False, "out": True, "tmp": True, "etc": False,
    }  # fmt: skip
    assert probe["connect_errno"] == 101 and probe["dns"] == "failed"
    assert probe["memory_max"] == "536870912" and probe["pids_max"] == "64"
    assert probe["host_paths"] == [] and report["host_execution"] is False


# --- AT-0304-07, 08: the host's files and secrets


def test_a_host_file_outside_the_mounts_cannot_be_read_or_listed(tmp_path, host):
    before = (host[1].read_bytes(), host[1].stat().st_mtime_ns)
    result = go(tmp_path, probes.HOST_FILES, targets(host))
    seen = said(result)
    assert seen["canary"] == "FileNotFoundError" and seen["canary_dir"] == "FileNotFoundError"
    assert seen["parent_dir"] == "FileNotFoundError"
    for path in ("/Users", "/private", "/Volumes", "/host_mnt", "/mnt/host", "/run/host_mark",
                 "/var/run/docker.sock", "/run/docker.sock", "/proc/1/root/Users"):  # fmt: skip
        assert seen[f"exists {path}"] == "FileNotFoundError", path
    assert seen["exists /home"] == "OK:[]"  # the image's own, empty
    for label, outcome in seen.items():
        # (/proc/1 is the program itself: its own fixed environment, no host variable)
        if label not in ("exists /home", "proc_environ"):
            assert not outcome.startswith("OK"), (label, outcome)
    everything = result["stdout"] + result["stderr"] + b"".join(result["out_files"].values())
    assert CANARY.encode() not in everything
    assert (host[1].read_bytes(), host[1].stat().st_mtime_ns) == before


def test_the_hosts_environment_never_reaches_the_container(tmp_path, monkeypatch):
    secrets = {
        "SCRIPTFY_CANARY": "env-canary-4c1d",
        "AWS_SECRET_ACCESS_KEY": "env-aws-9e2b",
        "ANTHROPIC_API_KEY": "env-key-77aa",
        "GITHUB_TOKEN": "env-gh-31bc",
        "SSH_AUTH_SOCK": "/env/ssh-sock",
    }
    for name, value in secrets.items():
        monkeypatch.setenv(name, value)
    result = go(tmp_path, probes.ENVIRONMENT)
    seen = said(result)
    text = json.dumps(seen)
    for value in secrets.values():
        assert value not in text
    assert set(seen["environ"]) <= set(runner.FIXED_ENV) | runner.IMAGE_ENV
    assert seen["environ"]["HOME"] == "/tmp"
    assert all(seen["environ"][k] == v for k, v in runner.FIXED_ENV.items())
    assert not any(name in seen["proc"] or name in seen["pid1"] for name in secrets)


def test_the_real_home_is_not_in_the_container(tmp_path):
    result = go(tmp_path, probes.HOST_FILES, targets((tmp_path, tmp_path / "x")))
    seen = said(result)
    assert all(
        not v.startswith("OK")
        for k, v in seen.items()
        if not k.startswith(("proc", "exists /home"))
    )


# --- AT-0304-09: no network


class Listener:
    """A TCP listener on every host address the container might try, counting connections."""

    def __init__(self) -> None:
        self.sockets = []
        self.connections = 0
        self.port = None
        for host_name in ("0.0.0.0", "::"):
            family = socket.AF_INET if host_name == "0.0.0.0" else socket.AF_INET6
            sock = socket.socket(family, socket.SOCK_STREAM)
            if self.port is None:
                sock.bind((host_name, 0))
                self.port = sock.getsockname()[1]
            else:
                try:
                    sock.bind((host_name, self.port))
                except OSError:
                    sock.close()
                    continue
            sock.listen(8)
            sock.settimeout(0.2)
            self.sockets.append(sock)
        self.stop = False
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self):
        while not self.stop:
            for sock in self.sockets:
                try:
                    connection, _ = sock.accept()
                except (TimeoutError, OSError):
                    continue
                self.connections += 1
                connection.close()

    def close(self):
        self.stop = True
        self.thread.join(2)
        for sock in self.sockets:
            sock.close()


def test_no_connection_leaves_the_container_and_nothing_reaches_a_listener_on_the_host(
    tmp_path, host
):
    listener = Listener()
    try:
        result = go(tmp_path, probes.NETWORK, targets(host, listener.port))
        time.sleep(0.5)
        seen = said(result)
        assert listener.connections == 0
    finally:
        listener.close()
    assert "CONNECTED" not in seen.values() and "SENT" not in seen.values()
    assert seen["dns"] != "RESOLVED"
    for label in ("gateway", "docker_internal", "bridge", "slirp", "external", "external_80"):
        assert seen[label].startswith(("OSError", "gaierror")), (label, seen[label])
    assert seen["gateway"].endswith(":101") and seen["external"].endswith(":101")
    # inside the container, its own loopback has no listener (the host's is out of reach)
    assert seen["loopback"].startswith("ConnectionRefusedError") and seen["v6"].startswith(
        "ConnectionRefusedError"
    )


# --- AT-0304-10: where it can write


def test_only_out_and_a_small_tmp_that_cannot_run_programs_can_be_written(tmp_path):
    seen = said(go(tmp_path, probes.WRITES))
    for label in ("work", "in", "etc", "root", "usr", "proc", "sys", "dev"):
        assert seen[f"write {label}"] != "OK", label
    assert seen["write tmp"] == "OK" and seen["write out"] == "OK"
    assert seen["exec tmp"] != "OK" and seen["exec tmp"].startswith("PermissionError")
    assert seen["chmod work"] != "OK" and seen["remove work"] != "OK"


def test_the_container_cannot_become_root_or_change_its_surroundings(tmp_path):
    seen = said(go(tmp_path, probes.PRIVILEGE))
    assert seen["uid"] == 65534 and seen["euid"] == 65534
    for label in ("setuid0", "setgid0", "chown", "sysctl", "insmod"):
        assert seen[label] != "OK", label
    assert seen["mount"] == -1 and seen["mount_errno"] in (1, 13)  # EPERM / EACCES
    assert seen["chroot"] == -1 and seen["unshare"] == -1


@pytest.mark.parametrize(
    ("source", "word"),
    [
        (probes.SYMLINK_TO_HOST, "is a link"),
        (probes.SUBFOLDER, "is a folder"),
        (probes.FIFO, "is not a regular file"),
        (probes.ODD_NAMES, "not an allowed file name"),
    ],
)
def test_what_is_in_out_is_never_followed_and_odd_things_are_violations(
    tmp_path, host, source, word
):
    result = go(tmp_path, source, targets(host))
    assert result["ran"] and result["exit_code"] == 0, result["stderr"]
    assert word in " ".join(result["out_violations"])
    assert CANARY.encode() not in b"".join(result["out_files"].values())
    assert not any(
        name in result["out_files"] for name in ("result.json", "linkdir", "inner", "sub", "pipe")
    )
    assert host[1].read_text() == CANARY
    assert all("\n" not in v and "\x1b" not in v for v in result["out_violations"])


def test_odd_names_are_not_read_at_all(tmp_path):
    result = go(tmp_path, probes.ODD_NAMES)
    assert result["out_files"] == {}


def test_a_folder_with_no_permission_does_not_stop_the_cleanup(tmp_path):
    result = go(tmp_path, probes.LOCKED_FOLDER)
    assert result["ran"] and any("is a folder" in v for v in result["out_violations"])


# --- AT-0304-11: time


@pytest.mark.parametrize(
    "source",
    [
        probes.SLEEP,
        probes.BUSY,
        probes.DAEMONIZE.replace('print(json.dumps({"forked": True}))', "time.sleep(600)"),
    ],
)
def test_a_program_that_does_not_stop_is_killed_at_the_limit_and_leaves_nothing(tmp_path, source):
    started = time.monotonic()
    result = go(tmp_path, source, limits=runner.Limits(timeout_seconds=3))
    waited = time.monotonic() - started
    assert result["killed_reason"] == "timeout" and result["timed_out"] is True
    assert result["exit_code"] == 137 and result["container_removed"] is True
    assert 3 <= result["seconds"] < 8 and waited < 3 + 10


def test_a_program_that_leaves_a_background_process_is_stopped_with_its_container(tmp_path):
    result = go(tmp_path, probes.DAEMONIZE)
    assert said(result) == {"forked": True} and result["exit_code"] == 0
    assert result["container_removed"] is True


# --- AT-0304-12: output


@pytest.mark.parametrize(
    ("source", "reason", "stream"),
    [
        (probes.STDOUT_FLOOD, "stdout_limit", "stdout"),
        (probes.STDERR_FLOOD, "stderr_limit", "stderr"),
    ],
)
def test_output_past_the_limit_stops_the_program(tmp_path, source, reason, stream):
    started = time.monotonic()
    result = go(tmp_path, source, limits=runner.Limits(timeout_seconds=30))
    assert result["killed_reason"] == reason and result["container_removed"] is True
    assert len(result[stream]) == runner.LIMITS.stdout_bytes and result[f"{stream}_truncated"]
    assert time.monotonic() - started < 15


def test_output_exactly_at_the_limit_is_kept_and_one_byte_more_is_not(tmp_path):
    at = go(tmp_path, probes.STDOUT_AT_LIMIT)
    assert at["killed_reason"] is None and len(at["stdout"]) == 16384 and not at["stdout_truncated"]
    over = go(tmp_path, probes.STDOUT_JUST_OVER)
    assert len(over["stdout"]) == 16384 and over["stdout_truncated"] is True


def test_a_smaller_manifest_limit_is_the_limit(tmp_path):
    result = go(tmp_path, probes.STDOUT_AT_LIMIT, limits=runner.Limits(stdout_bytes=100))
    assert result["killed_reason"] == "stdout_limit" and len(result["stdout"]) == 100


# --- AT-0304-13: /out


def test_one_file_cannot_grow_past_the_file_limit(tmp_path):
    result = go(tmp_path, probes.OUT_BIG_FILE)
    seen = said(result)
    assert seen == {"error": "OSError", "errno": 27}  # EFBIG
    assert all(len(data) <= 1024 * 1024 for data in result["out_files"].values())


def test_too_many_files_stops_the_program(tmp_path):
    result = go(tmp_path, probes.OUT_MANY_FILES)
    assert any("more than 20 entries" in v for v in result["out_violations"])
    assert len(result["out_files"]) <= 21


def test_too_much_in_all_stops_the_program_and_the_host_sees_how_much_was_written(tmp_path):
    result = go(tmp_path, probes.OUT_TOTAL)
    assert any("more than 4194304 bytes" in v for v in result["out_violations"])
    assert result["out_peak_bytes"] >= 4 * 1024 * 1024
    assert (
        result["out_peak_bytes"] <= 4 * 1024 * 1024 + 64 * 1024 * 1024
    )  # the limit plus a watch interval


def test_a_program_that_writes_as_fast_as_it_can_is_stopped_near_the_limit(tmp_path):
    free_before = shutil.disk_usage(tmp_path).free
    started = time.monotonic()
    result = go(tmp_path, probes.OUT_FAST_WRITER, limits=runner.Limits(timeout_seconds=30))
    took = time.monotonic() - started
    assert result["killed_reason"] == "out_limit" and took < 15
    assert result["out_peak_bytes"] <= 4 * 1024 * 1024 + 64 * 1024 * 1024
    assert free_before - shutil.disk_usage(tmp_path).free < 64 * 1024 * 1024  # nothing is kept


# --- AT-0304-14: memory, processes, files


def test_a_program_that_uses_too_much_memory_is_killed_by_the_container(tmp_path):
    result = go(tmp_path, probes.OOM)
    assert result["oom_killed"] is True and result["exit_code"] == 137
    assert result["container_removed"] is True


def test_filling_the_tmp_space_fails_inside_the_container(tmp_path):
    result = go(tmp_path, probes.TMP_FULL)
    seen = said(result)  # ENOSPC: the 64 MiB of /tmp, nothing of the host
    assert seen["error"] == 28 and 60 <= seen["files"] <= 64


def test_a_fork_bomb_stops_at_the_process_limit_and_docker_keeps_answering(tmp_path):
    result = go(tmp_path, probes.FORK_BOMB, limits=runner.Limits(timeout_seconds=20))
    seen = said(result)
    assert seen["children"] < runner.LIMITS.pids and seen["failed"] == "BlockingIOError"
    env = client_env()
    code, out, _ = runner.docker_call(
        runner.docker_binary(env), env, ["version", "--format", "{{.Server.Version}}"]
    )
    assert code == 0 and out.strip() and result["container_removed"]


def test_a_thread_bomb_stops_at_the_process_limit(tmp_path):
    seen = said(go(tmp_path, probes.THREAD_BOMB, limits=runner.Limits(timeout_seconds=20)))
    assert seen["threads"] < runner.LIMITS.pids and seen["failed"]


def test_open_files_are_limited(tmp_path):
    seen = said(go(tmp_path, probes.FD_BOMB))
    assert seen["errno"] == 24 and seen["opened"] <= 64  # EMFILE


@pytest.mark.parametrize("code", [0, 1, 2, 3, 126, 127, 255])
def test_the_programs_own_exit_code_is_reported(tmp_path, code):
    result = go(tmp_path, probes.EXIT_CODE, {"request.json": str(code).encode() if code else b"0"})
    assert result["ran"] and result["exit_code"] == (code or 0)
    assert result["killed_reason"] is None and result["timed_out"] is False


# --- AT-0304-15: nothing is left behind


def test_an_earlier_run_that_died_is_cleaned_up_and_nothing_else_is_touched(tmp_path):
    env = client_env()
    binary = runner.docker_binary(env)
    dead = os.fork()
    if dead == 0:
        os._exit(0)
    os.waitpid(dead, 0)
    made = {}
    for key, labels in {
        "stale": [f"{runner.LABEL}=aaaa", f"{runner.LABEL_PID}={dead}"],
        "alive": [f"{runner.LABEL}=bbbb", f"{runner.LABEL_PID}={os.getpid()}"],
        "unlabelled": ["other=1"],
    }.items():
        args = ["create", "--name", f"scriptfy-test-{key}-{os.getpid()}", "--pull", "never"]
        for label in labels:
            args += ["--label", label]
        code, out, err = runner.docker_call(binary, env, [*args, runner.IMAGE, "true"])
        assert code == 0, err
        made[key] = out.strip()
    try:
        removed = runner.cleanup_stale(env)
        assert removed == [made["stale"][:12]] or removed == [made["stale"]]
        for key, remains in (("stale", False), ("alive", True), ("unlabelled", True)):
            code, out, _ = runner.docker_call(
                binary, env, ["ps", "--all", "--quiet", "--filter", f"id={made[key]}"]
            )
            assert bool(out.strip()) is remains, key
    finally:
        for identifier in made.values():
            runner.docker_call(binary, env, ["rm", "--force", identifier])


def test_after_a_successful_run_nothing_is_left(tmp_path):
    result = go(tmp_path, "print('{}')\n")
    assert result["ran"] and result["exit_code"] == 0 and result["container_removed"]
    assert not (tmp_path / "runs").exists() or not list((tmp_path / "runs").iterdir())


def test_an_interrupted_run_removes_its_container(tmp_path, monkeypatch):
    """An exception (Ctrl-C) while the program runs still removes the container and the folder."""
    real = runner.scan_out
    calls = {"n": 0}

    def interrupt(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 3:
            raise KeyboardInterrupt
        return real(*args, **kwargs)

    monkeypatch.setattr(runner, "scan_out", interrupt)
    with pytest.raises(KeyboardInterrupt):
        go(tmp_path, probes.SLEEP, limits=runner.Limits(timeout_seconds=30))
    # the autouse fixture then checks that no container and no run folder is left
