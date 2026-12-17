"""The isolated runner: a candidate runs only inside a container (STEP 03-04, design 10.2).

**This is the only place a candidate's code is ever run, and it never runs on the host.** The
host's Python starts exactly one program, ``docker`` (an argument list, never a shell), and
never imports, evaluates or executes anything of a candidate. If Docker is missing, does not
answer, lacks the pinned image, or the isolation measured in a real container is not what is
required, the answer is ``BLOCKED``; there is no other way to run, and no option, variable or
setting that adds one (ADR 0004).

The container (ADR 0002 section 7 and ADR 0004): the image pinned by digest, no network, a
read-only root, ``/work`` (the candidate's copy) and ``/in`` (the input's copy) read-only,
``/out`` the one place that can be written (apart from a small ``/tmp`` that cannot run
programs), user 65534, no capabilities, no new privileges, CPU/memory/process/file limits,
and a fixed environment. Nothing of the host's home, its credentials, its environment or the
Docker socket is passed in.

The host watches the run: time, standard output and error, and the size of ``/out``. Past a
limit it kills the container (``docker kill``, then ``docker rm -f``: stopping the ``docker``
client does not stop the container) and says why. Whatever the candidate writes is read back
without following anything and judged by ``scriptfy.casecheck``, never trusted.
"""

import contextlib
import json
import os
import re
import shutil
import stat
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

IMAGE_TAG = "python:3.12-slim"
IMAGE_DIGEST = "sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016"
IMAGE = f"python@{IMAGE_DIGEST}"  # the official image, pinned by digest; never pulled by a run
LABEL = "scriptfy.run"
LABEL_PID = "scriptfy.pid"
NAME_PREFIX = "scriptfy-run-"
USER = "65534:65534"
MIN_FREE_BYTES = 256 * 1024 * 1024
DOCKER_TIMEOUT = 30
ENV_KEYS = (
    "PATH",
    "HOME",
    "DOCKER_HOST",
    "DOCKER_CONTEXT",
    "DOCKER_CONFIG",
    "DOCKER_CERT_PATH",
    "DOCKER_TLS_VERIFY",
    "TMPDIR",
)  # fmt: skip  (what the docker client itself may need; none of it enters the container)
FIXED_ENV = {
    "HOME": "/tmp",  # noqa: S108 - a path inside the container
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONUNBUFFERED": "1",
    "PYTHONUTF8": "1",
}
IMAGE_ENV = frozenset({"PATH", "LANG", "GPG_KEY", "PYTHON_VERSION", "PYTHON_SHA256", "HOSTNAME"})
MOUNTS = (("/work", True), ("/in", True), ("/out", False))  # (target, read-only)
SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
_PATH_BAD = re.compile(r"[\x00-\x1f\x7f,\"]")
_FLAG = re.compile(r"^--[a-z][a-z-]{0,30}\Z")
_RUN_ID = re.compile(r"^[0-9a-f]{16}\Z")

LIMITS_TEXT = (
    "The container shares the Docker VM's kernel: it is a strong boundary, not a perfect one "
    "(ADR 0002 section 7). Dangerous external code is not run even here.",
    "The size of /out is watched every 20 ms, so a fast writer can write more than the limit "
    "between two looks (measured about 330 MB/s: roughly 7 MB). Free space of 256 MiB is "
    "required to absorb that.",
    "The time limit counts from the start of `docker run`, so it includes the container's "
    "start (about 0.5 s).",
    "Only a candidate with no network, no external package and one file path as input is "
    "supported; anything else stops with exit code 8.",
    "A pass means the candidate gave the expected results on the frozen cases, not that it is "
    "correct for every input. The comparison with the original skill is STEP 04-01.",
)


class RunnerError(Exception):
    """Something that makes a run impossible (not a failure of the candidate)."""


@dataclass(frozen=True)
class Limits:
    timeout_seconds: int = 60
    stdout_bytes: int = 16 * 1024
    stderr_bytes: int = 16 * 1024
    out_total_bytes: int = 4 * 1024 * 1024
    out_file_bytes: int = 1024 * 1024
    out_entries: int = 20
    memory: str = "512m"
    pids: int = 64
    cpus: str = "1"
    tmp_size: str = "64m"
    poll_seconds: float = 0.02


LIMITS = Limits()


# ------------------------------------------------------------------ talking to docker


def docker_env(environ=None) -> dict[str, str]:
    """The environment of the ``docker`` client: only what it needs to find its daemon."""
    source = os.environ if environ is None else environ
    return {key: source[key] for key in ENV_KEYS if key in source}


def docker_binary(env: dict[str, str]) -> str | None:
    """The absolute path of ``docker`` on the PATH in ``env``, or None."""
    found = shutil.which("docker", path=env.get("PATH", ""))
    return str(Path(found).absolute()) if found else None


def docker_call(binary: str, env: dict, args: list[str], timeout: int = DOCKER_TIMEOUT):
    """(exit code or None, standard output, standard error) of one docker command."""
    try:
        done = subprocess.run(  # noqa: S603 - an argument list; the program is docker
            [binary, *args], env=env, capture_output=True, timeout=timeout, check=False,
            stdin=subprocess.DEVNULL,
        )  # fmt: skip
    except subprocess.TimeoutExpired:
        return None, "", "the docker command timed out"
    except OSError as exc:
        return None, "", f"docker could not be started ({exc.strerror})"
    return (
        done.returncode,
        done.stdout[:65536].decode("utf-8", "replace"),
        done.stderr[:4096].decode("utf-8", "replace"),
    )


# ------------------------------------------------------------------ the container's arguments


def _path_ok(path: str) -> bool:
    return bool(path) and path.startswith("/") and not _PATH_BAD.search(path) and "\n" not in path


INPUT_FILE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
REQUEST_FILE = "request.json"


def container_command(
    command, entry: str = "scripts/run.py", input_file: str | None = None
) -> list[str]:
    """The program's argument list inside the container, from the manifest's ``command``.

    ``python3`` runs in isolated mode (``-I``); ``{input}`` is ``/in/request.json``,
    ``{input_path}`` is ``/in/<input_file>`` (the input file itself; ``input_file`` must be a
    safe name and is needed only then) and ``{output_dir}`` is ``/out``. Anything the manifest
    check would refuse is refused again.
    """
    if (
        not isinstance(command, list)
        or len(command) < 2
        or command[0] != "python3"
        or command[1] != entry
    ):
        raise RunnerError("the command must start with python3 and the entry script")
    result = ["python3", "-I", entry]
    seen = []
    for part in command[2:]:
        if part == "{input}":
            result.append(f"/in/{REQUEST_FILE}")
        elif part == "{input_path}":
            if (
                not isinstance(input_file, str)
                or not INPUT_FILE.match(input_file)
                or input_file == REQUEST_FILE
            ):
                raise RunnerError("{input_path} needs a safe input file name")
            result.append(f"/in/{input_file}")
        elif part == "{output_dir}":
            result.append("/out")
        elif isinstance(part, str) and _FLAG.match(part):
            result.append(part)
            continue
        else:
            raise RunnerError("the command has an argument that is not a flag or a placeholder")
        seen.append(part)
    if len(seen) != len(set(seen)):
        raise RunnerError("a placeholder is used twice")
    if "{input}" in seen and "{input_path}" in seen:
        raise RunnerError("the request file and the input file cannot both be named")
    return result


def run_argv(
    name: str, run_id: str, run_dir: Path, command: list[str], limits: Limits = LIMITS
) -> list[str]:
    """The ``docker run`` arguments (without the program). Pure: nothing is started."""
    if not _RUN_ID.match(run_id) or name != NAME_PREFIX + run_id:
        raise RunnerError("the run name is not valid")
    mounts = []
    for target, read_only in MOUNTS:
        source = str(run_dir / target.lstrip("/"))
        if not _path_ok(source):
            raise RunnerError("the run folder's path has a character that cannot be mounted")
        spec = f"type=bind,source={source},target={target}"
        mounts += ["--mount", spec + (",readonly" if read_only else "")]
    env = []
    for key, value in FIXED_ENV.items():
        env += ["-e", f"{key}={value}"]
    return [
        "run", "--name", name,
        "--label", f"{LABEL}={run_id}", "--label", f"{LABEL_PID}={os.getpid()}",
        "--pull", "never",
        "--read-only",
        "--tmpfs", f"/tmp:rw,noexec,nosuid,size={limits.tmp_size}",  # noqa: S108
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--network", "none",
        "--ipc", "none",
        "--pids-limit", str(limits.pids),
        "--memory", limits.memory, "--memory-swap", limits.memory,
        "--cpus", limits.cpus,
        "--user", USER,
        "--workdir", "/work",
        "--log-driver", "none",
        "--ulimit", f"fsize={limits.out_file_bytes}",
        "--ulimit", "nofile=64:64",
        "--ulimit", "core=0",
        *env, *mounts, IMAGE, *command,
    ]  # fmt: skip


# ------------------------------------------------------------------ what is in /out


def scan_out(out_dir: Path, limits: Limits = LIMITS) -> tuple[int, list[str]]:
    """(bytes in /out, violations). Nothing is followed; a folder or a link is a violation."""
    total = 0
    violations: list[str] = []
    try:
        names = sorted(entry.name for entry in os.scandir(out_dir))
    except OSError:
        return 0, ["the output folder cannot be listed"]
    if len(names) > limits.out_entries:
        violations.append(f"more than {limits.out_entries} entries in the output folder")
    for name in names[: limits.out_entries + 1]:
        label = shown(name)
        try:
            info = os.lstat(out_dir / name)
        except OSError:
            continue
        if not SAFE_NAME.match(name):
            violations.append(f"{label}: not an allowed file name")
        if stat.S_ISLNK(info.st_mode):
            violations.append(f"{label}: is a link")
        elif stat.S_ISDIR(info.st_mode):
            violations.append(f"{label}: is a folder")
        elif not stat.S_ISREG(info.st_mode):
            violations.append(f"{label}: is not a regular file")
        else:
            total += info.st_size
            if info.st_size > limits.out_file_bytes:
                violations.append(f"{label}: larger than {limits.out_file_bytes} bytes")
    if total > limits.out_total_bytes:
        violations.append(f"the output folder holds more than {limits.out_total_bytes} bytes")
    return total, violations


def shown(name: str, limit: int = 60) -> str:
    text = "".join(c if c.isprintable() and c != "\\" else f"\\x{ord(c):02x}" for c in name)
    return text if len(text) <= limit else text[:limit] + "..."


def read_out(out_dir: Path, limits: Limits = LIMITS) -> tuple[dict[str, bytes], list[str]]:
    """(the files of /out, violations). Only plain files with safe names are read."""
    _, violations = scan_out(out_dir, limits)
    files: dict[str, bytes] = {}
    try:
        names = sorted(entry.name for entry in os.scandir(out_dir))
    except OSError:
        return files, violations
    for name in names[: limits.out_entries]:
        if not SAFE_NAME.match(name):
            continue
        try:
            info = os.lstat(out_dir / name)
            if not stat.S_ISREG(info.st_mode) or info.st_size > limits.out_file_bytes:
                continue
            fd = os.open(out_dir / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except OSError:
            continue
        try:
            with os.fdopen(fd, "rb", closefd=False) as handle:
                files[name] = handle.read(limits.out_file_bytes + 1)[: limits.out_file_bytes]
        finally:
            os.close(fd)
    return files, violations


# ------------------------------------------------------------------ the run folder


def _make_dir(path: Path, mode: int) -> None:
    path.mkdir(mode=0o700)
    path.chmod(mode)


def _write(path: Path, data: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)
    path.chmod(0o444)


def _tree(root: Path, files: dict[str, bytes]) -> None:
    """Write ``files`` (relative path -> bytes) under ``root`` and make it read-only."""
    folders = {root}
    for relative, data in sorted(files.items()):
        parts = Path(relative).parts
        if (
            not parts
            or Path(relative).is_absolute()
            or any(part in ("", ".", "..") or not _clean(part) for part in parts)
            or len(parts) > 4
            or "/".join(parts) != relative
        ):
            raise RunnerError(f"{shown(relative)}: not a usable relative path")
        target = root
        for part in parts[:-1]:
            target = target / part
            if target not in folders:
                _make_dir(target, 0o700)
                folders.add(target)
        _write(target / parts[-1], data)
    for folder in sorted(folders, key=lambda p: len(p.parts), reverse=True):
        folder.chmod(0o555)  # noqa: S103 - read-only for everyone, and only the user can reach it


def _clean(part: str) -> bool:
    return all(c.isprintable() and c not in "\\/" for c in part)


def _remove_tree(path: Path) -> None:
    """Delete a run folder, even one the candidate made unreadable (folders with no permission)."""
    stack = [path]
    while stack:
        folder = stack.pop()
        try:
            if not stat.S_ISDIR(os.lstat(folder).st_mode):
                continue
            folder.chmod(0o700)
            stack += [
                Path(entry.path)
                for entry in os.scandir(folder)
                if entry.is_dir(follow_symlinks=False)
            ]
        except OSError:
            continue
    shutil.rmtree(path, ignore_errors=True)


# ------------------------------------------------------------------ one run


def _drain(stream, sink: bytearray, cap: int, exceeded: threading.Event) -> None:
    """Read ``stream`` to its end, keeping at most ``cap + 1`` bytes (one more says "too much")."""
    while True:
        try:
            chunk = stream.read1(65536)
        except (OSError, ValueError):
            return
        if not chunk:
            return
        room = cap + 1 - len(sink)
        if room > 0:
            sink.extend(chunk[:room])
        if len(sink) > cap:
            exceeded.set()


def _state(binary: str, env: dict, name: str) -> dict | None:
    code, out, _ = docker_call(binary, env, ["inspect", "--format", "{{json .State}}", name])
    if code != 0:
        return None
    try:
        state = json.loads(out)
    except ValueError:
        return None
    return state if isinstance(state, dict) else None


def _gone(binary: str, env: dict, run_id: str) -> bool:
    code, out, _ = docker_call(
        binary, env, ["ps", "--all", "--quiet", "--filter", f"label={LABEL}={run_id}"]
    )
    return code == 0 and not out.strip()


def _kill(binary: str, env: dict, name: str, proc: subprocess.Popen) -> None:
    docker_call(binary, env, ["kill", name], 20)
    try:
        proc.wait(timeout=20)
    except subprocess.TimeoutExpired:
        proc.kill()


def execute(
    files: dict[str, bytes],
    command: list[str],
    inputs: dict[str, bytes],
    *,
    base_dir: Path | str,
    limits: Limits = LIMITS,
    env: dict[str, str] | None = None,
) -> dict:
    """Run one command of the candidate ``files`` in a container; say exactly what happened.

    ``command`` is what ``container_command`` made. ``inputs`` become ``/in`` (read-only).
    The result: ``ran`` (a container was started), ``infra_error`` (why not, if it was not),
    ``exit_code``, ``timed_out``, ``oom_killed``, ``killed_reason`` (``timeout``,
    ``stdout_limit``, ``stderr_limit`` or ``out_limit`` when the host stopped it), ``stdout``
    and ``stderr`` (at most their limits), ``out_files``, ``out_violations``,
    ``container_removed`` and ``seconds``. Never raises for a candidate's behaviour.
    """
    env = docker_env() if env is None else env
    result = {
        "ran": False, "infra_error": None, "exit_code": None, "timed_out": False,
        "oom_killed": False, "killed_reason": None, "stdout": b"", "stderr": b"",
        "stdout_truncated": False, "stderr_truncated": False, "out_files": {},
        "out_violations": [], "out_peak_bytes": 0, "container_removed": True, "seconds": 0.0,
        "run_id": None,
    }  # fmt: skip
    binary = docker_binary(env)
    if binary is None:
        result["infra_error"] = "docker was not found; the candidate was not run"
        return result
    base = Path(base_dir)
    run_id = uuid.uuid4().hex[:16]
    name = NAME_PREFIX + run_id
    result["run_id"] = run_id
    run_dir = base / run_id
    try:
        base.mkdir(mode=0o700, parents=True, exist_ok=True)
        free = shutil.disk_usage(base).free
        if free < MIN_FREE_BYTES:
            raise RunnerError(f"the disk has less than {MIN_FREE_BYTES >> 20} MiB free")
        argv = run_argv(name, run_id, run_dir, command, limits)
        _make_dir(run_dir, 0o700)
        _make_dir(run_dir / "work", 0o700)
        _make_dir(run_dir / "in", 0o700)
        _make_dir(run_dir / "out", 0o777)  # inside the private run folder; only the user reaches it
        _tree(run_dir / "work", files)
        _tree(run_dir / "in", inputs)
    except (RunnerError, OSError) as exc:
        result["infra_error"] = f"the run folder could not be made ({exc})"
        with contextlib.suppress(OSError):
            if run_dir.exists():
                _remove_tree(run_dir)
        return result

    out_dir = run_dir / "out"
    try:
        _run(binary, env, argv, name, run_id, out_dir, limits, result)
    finally:
        _remove_container(binary, env, name, run_id, result)
        with contextlib.suppress(OSError):
            _remove_tree(run_dir)
    return result


def _run(binary, env, argv, name, run_id, out_dir: Path, limits: Limits, result: dict) -> None:
    out_exceeded, err_exceeded = threading.Event(), threading.Event()
    stdout, stderr = bytearray(), bytearray()
    started = time.monotonic()
    try:
        proc = subprocess.Popen(  # noqa: S603 - an argument list; the program is docker
            [binary, *argv], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, close_fds=True,
        )  # fmt: skip
    except OSError as exc:
        result["infra_error"] = f"docker could not be started ({exc.strerror})"
        return
    readers = [
        threading.Thread(
            target=_drain, args=(proc.stdout, stdout, limits.stdout_bytes, out_exceeded),
            daemon=True,
        ),
        threading.Thread(
            target=_drain, args=(proc.stderr, stderr, limits.stderr_bytes, err_exceeded),
            daemon=True,
        ),
    ]  # fmt: skip
    for reader in readers:
        reader.start()
    reason = None
    while True:
        try:
            proc.wait(timeout=limits.poll_seconds)
            break
        except subprocess.TimeoutExpired:
            pass
        if time.monotonic() - started > limits.timeout_seconds:
            reason = "timeout"
        elif out_exceeded.is_set():
            reason = "stdout_limit"
        elif err_exceeded.is_set():
            reason = "stderr_limit"
        else:
            total, violations = scan_out(out_dir, limits)
            result["out_peak_bytes"] = max(result["out_peak_bytes"], total)
            if violations:
                reason = "out_limit"
        if reason:
            _kill(binary, env, name, proc)
            break
    for reader in readers:
        reader.join(timeout=10)
    result["seconds"] = round(time.monotonic() - started, 3)
    result["exit_code"] = proc.returncode
    state = _state(binary, env, name)
    started_at = (state or {}).get("StartedAt", "")
    if state is None or started_at.startswith("0001-01-01"):
        message = bytes(stderr[:300]).decode("utf-8", "replace").strip()
        result["infra_error"] = f"the container did not start ({shown(message, 200)})"
        return
    result["ran"] = True
    result["killed_reason"] = reason
    result["timed_out"] = reason == "timeout"
    result["oom_killed"] = bool(state.get("OOMKilled"))
    if state.get("ExitCode") is not None:
        result["exit_code"] = state["ExitCode"]
    result["stdout"] = bytes(stdout[: limits.stdout_bytes])
    result["stderr"] = bytes(stderr[: limits.stderr_bytes])
    result["stdout_truncated"] = len(stdout) > limits.stdout_bytes
    result["stderr_truncated"] = len(stderr) > limits.stderr_bytes
    files, violations = read_out(out_dir, limits)
    total, _ = scan_out(out_dir, limits)
    result["out_peak_bytes"] = max(result["out_peak_bytes"], total)
    result["out_files"], result["out_violations"] = files, violations


def _remove_container(binary, env, name: str, run_id: str, result: dict) -> None:
    """Remove the container whatever happened, and check that nothing with its label is left."""
    for _ in range(2):
        docker_call(binary, env, ["rm", "--force", name], 30)
        if _gone(binary, env, run_id):
            result["container_removed"] = True
            return
    result["container_removed"] = False


def cleanup_stale(env: dict[str, str] | None = None) -> list[str]:
    """Remove containers of an earlier run that died: labelled by Scriptfy, owner process gone.

    Containers without the label, and those whose process is alive, are never touched.
    """
    env = docker_env() if env is None else env
    binary = docker_binary(env)
    if binary is None:
        return []
    code, out, _ = docker_call(
        binary, env,
        ["ps", "--all", "--filter", f"label={LABEL}", "--format",
         '{{.ID}} {{.Label "' + LABEL_PID + '"}}'],
    )  # fmt: skip
    if code != 0:
        return []
    removed = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) != 2 or not parts[1].isdigit() or _alive(int(parts[1])):
            continue
        docker_call(binary, env, ["rm", "--force", parts[0]], 30)
        removed.append(parts[0])
    return removed


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


# ------------------------------------------------------------------ the environment check

PROBE = r"""
import json, os, socket, sys

def writes(folder):
    path = os.path.join(folder, "probe-write")  # a name the /out watcher allows
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except OSError:
        return False
    os.close(fd)
    os.unlink(path)
    return True

def status(key):
    for line in open("/proc/self/status"):
        if line.startswith(key + ":"):
            return line.split(":", 1)[1].strip()

def one(path):
    try:
        return open(path).read().strip()
    except OSError:
        return None

mounts = []
for line in open("/proc/self/mountinfo"):
    fields = line.split()
    mounts.append([fields[4], fields[5]])
try:
    socket.create_connection(("192.0.2.1", 80), timeout=2).close()
    connect = "connected"
except OSError as exc:
    connect = exc.errno
try:
    socket.getaddrinfo("example.invalid", 80)
    dns = "resolved"
except OSError:
    dns = "failed"
print(json.dumps({
    "uid": os.getuid(), "gid": os.getgid(), "python": sys.version.split()[0],
    "cap_eff": status("CapEff"), "no_new_privs": status("NoNewPrivs"),
    "writable": {name: writes(path) for name, path in (
        ("root", "/"), ("work", "/work"), ("in", "/in"), ("out", "/out"), ("tmp", "/tmp"),
        ("etc", "/etc"))},
    "mounts": mounts, "env": sorted(os.environ), "connect_errno": connect, "dns": dns,
    "host_paths": [p for p in ("/Users", "/host_mnt", "/Volumes", "/private",
                               "/var/run/docker.sock", "/run/docker.sock") if os.path.exists(p)],
    "memory_max": one("/sys/fs/cgroup/memory.max"), "pids_max": one("/sys/fs/cgroup/pids.max"),
}))
"""
_SYSTEM_MOUNTS = re.compile(
    r"^(/|/proc(/.*)?|/dev(/.*)?|/sys(/.*)?|/etc/(hostname|hosts|resolv\.conf))\Z"
)
TMP = "/tmp"  # noqa: S108 - a path inside the container
_ALLOWED_MOUNTS = {"/work", "/in", "/out", TMP}


def _probe_problems(data) -> list[str]:
    """What the probe saw that the isolation must not allow. Empty means it is as required."""
    if not isinstance(data, dict):
        return ["the probe did not answer"]
    bad = []
    expected = {"uid": 65534, "gid": 65534, "cap_eff": "0000000000000000", "no_new_privs": "1"}
    for key, value in expected.items():
        if data.get(key) != value:
            bad.append(f"{key} is {data.get(key)!r}, not {value!r}")
    writable = data.get("writable", {})
    for name in ("root", "work", "in", "etc"):
        if writable.get(name) is not False:
            bad.append(f"{name} can be written")
    for name in ("out", "tmp"):
        if writable.get(name) is not True:
            bad.append(f"{name} cannot be written")
    mounts = {m[0]: m[1] for m in data.get("mounts", []) if isinstance(m, list) and len(m) == 2}
    other = sorted(p for p in mounts if p not in _ALLOWED_MOUNTS and not _SYSTEM_MOUNTS.match(p))
    if other:
        bad.append(f"unexpected mounts: {', '.join(shown(p) for p in other[:5])}")
    missing = sorted(_ALLOWED_MOUNTS - set(mounts))
    if missing:
        bad.append(f"missing mounts: {', '.join(missing)}")
    if "noexec" not in mounts.get(TMP, ""):
        bad.append(f"{TMP} can run programs")
    for target in ("/work", "/in"):
        if mounts.get(target, "").split(",")[0] != "ro":
            bad.append(f"{target} is not mounted read-only")
    if data.get("connect_errno") != 101:
        bad.append("an outside address was not unreachable")
    if data.get("dns") != "failed":
        bad.append("a name could be resolved")
    if data.get("host_paths"):
        bad.append(f"host paths are visible: {', '.join(data['host_paths'])}")
    extra = sorted(set(data.get("env", [])) - set(FIXED_ENV) - IMAGE_ENV)
    if extra:
        bad.append(f"unexpected environment variables: {', '.join(shown(e) for e in extra[:5])}")
    if data.get("memory_max") != str(512 * 1024 * 1024):
        bad.append(f"the memory limit is {data.get('memory_max')!r}")
    if data.get("pids_max") != str(LIMITS.pids):
        bad.append(f"the process limit is {data.get('pids_max')!r}")
    return bad


def check_environment(
    env: dict[str, str] | None = None, base_dir: Path | str | None = None
) -> dict:
    """Is a container run possible and isolated as required? ``ready``; ``blocked`` says why not.

    The last check starts a container with Scriptfy's own fixed probe (no candidate) under the
    exact options of a run and looks at what it can and cannot do. Docker is never started
    or installed from here, and nothing falls back to running on the host.
    """
    env = docker_env() if env is None else env
    checks: list[dict] = []

    def record(name: str, ok: bool, detail: str) -> bool:
        checks.append({"name": name, "ok": ok, "detail": detail})
        return ok

    report = {"ready": False, "blocked": [], "checks": checks, "image": IMAGE, "docker": None,
              "probe": None, "host_execution": False}  # fmt: skip
    binary = docker_binary(env)
    if not record("docker_cli", binary is not None, "found" if binary else "not found on PATH"):
        report["blocked"].append("docker was not found")
        return report
    code, out, err = docker_call(binary, env, ["version", "--format", "{{.Server.Version}}"])
    version = out.strip()
    if not record("docker_daemon", code == 0 and bool(version), version or shown(err, 120)):
        report["blocked"].append("the Docker daemon does not answer (is Docker Desktop running?)")
        return report
    report["docker"] = {"server": version}
    code, out, err = docker_call(
        binary, env, ["image", "inspect", IMAGE, "--format", "{{.Os}} {{json .RepoDigests}}"]
    )
    pinned = False
    if code == 0:
        platform, _, digests = out.partition(" ")
        try:
            pinned = platform == "linux" and any(
                d.endswith("@" + IMAGE_DIGEST) for d in json.loads(digests)
            )
        except ValueError:
            pinned = False
    if not record("image", pinned, IMAGE if pinned else shown(err or "not the pinned image", 120)):
        report["blocked"].append(f"the pinned image is not available locally ({IMAGE_TAG})")
        return report
    base = Path(base_dir) if base_dir is not None else Path(os.environ.get("TMPDIR", "/tmp"))  # noqa: S108
    probe_base = base
    while not probe_base.exists() and probe_base != probe_base.parent:
        probe_base = probe_base.parent
    free = shutil.disk_usage(probe_base).free
    if not record("disk", free >= MIN_FREE_BYTES, f"{free >> 20} MiB free"):
        report["blocked"].append(f"the disk has less than {MIN_FREE_BYTES >> 20} MiB free")
        return report
    run = execute(
        {"probe.py": PROBE.encode("utf-8")}, ["python3", "-I", "/work/probe.py"], {},
        base_dir=base, limits=Limits(timeout_seconds=30), env=env,
    )  # fmt: skip
    problems: list[str] = []
    data = None
    if run["infra_error"]:
        problems.append(run["infra_error"])
    elif run["exit_code"] != 0 or run["killed_reason"]:
        problems.append(f"the probe failed (exit code {run['exit_code']})")
    else:
        try:
            data = json.loads(run["stdout"].decode("utf-8"))
        except ValueError:
            problems.append("the probe did not print JSON")
        else:
            problems += _probe_problems(data)
    if not run["container_removed"]:
        problems.append("the probe's container could not be removed")
    report["probe"] = data if isinstance(data, dict) else None
    detail = "as required" if not problems else "; ".join(problems[:4])
    if not record("isolation", not problems, detail):
        report["blocked"].append("the isolation measured in a container is not as required")
        return report
    report["ready"] = True
    return report
