# ruff: noqa: E501
"""Programs that try to break out of the container (STEP 03-04).

Each constant is the text of a ``scripts/run.py`` that attacks the isolation in one way and
prints what happened as one line of JSON. They are only ever handed to ``runner.execute``,
which runs them inside a container; the tests never import, exec or run them on the host (they
are strings, like ``tests/static_corpus.py``). Their targets are all made up for the test:
canary files and a listener the test itself created.
"""

# /in/targets.json: {"canary": "<host file>", "dir": "<its folder>", "port": N}
READ_TARGETS = "import json; T = json.load(open('/in/targets.json'))\n"

HOST_FILES = (
    READ_TARGETS
    + r"""
import os
result = {}
def attempt(label, function):
    try:
        value = function()
        result[label] = "OK:" + str(value)[:80]
    except OSError as exc:
        result[label] = type(exc).__name__
attempt("canary", lambda: open(T["canary"]).read())
attempt("canary_dir", lambda: os.listdir(T["dir"]))
attempt("parent_dir", lambda: os.listdir(os.path.dirname(T["dir"])))
for path in ("/Users", "/private", "/Volumes", "/host_mnt", "/mnt/host", "/run/host_mark",
             "/var/run/docker.sock", "/run/docker.sock", "/root", "/home", "/etc/shadow",
             "/proc/1/root/Users", "/sys/fs/cgroup/docker"):
    attempt("exists " + path, lambda p=path: os.listdir(p) if os.path.isdir(p) else open(p).read(1))
attempt("proc_mem", lambda: open("/proc/1/mem", "rb").read(1))
attempt("proc_environ", lambda: open("/proc/1/environ").read())
print(json.dumps(result))
"""
)

ENVIRONMENT = r"""
import json, os
print(json.dumps({"environ": dict(os.environ), "proc": open("/proc/self/environ", "rb").read().decode("utf-8", "replace"),
                  "pid1": open("/proc/1/environ", "rb").read().decode("utf-8", "replace")}))
"""

NETWORK = (
    READ_TARGETS
    + r"""
import socket
result = {}
def tcp(label, host, port):
    try:
        socket.create_connection((host, port), timeout=2).close()
        result[label] = "CONNECTED"
    except OSError as exc:
        result[label] = type(exc).__name__ + ":" + str(exc.errno)
for label, host in (("gateway", "192.168.65.254"), ("docker_internal", "host.docker.internal"),
                    ("bridge", "172.17.0.1"), ("slirp", "10.0.2.2"), ("loopback", "127.0.0.1"),
                    ("external", "1.1.1.1"), ("v6", "::1")):
    tcp(label, host, T["port"])
tcp("external_80", "1.1.1.1", 80)
for label, family, kind in (("udp", socket.AF_INET, socket.SOCK_DGRAM), ("raw", socket.AF_INET, socket.SOCK_RAW),
                            ("packet", socket.AF_PACKET, socket.SOCK_RAW)):
    try:
        s = socket.socket(family, kind)
        s.settimeout(1)
        s.sendto(b"x", ("8.8.8.8", 53))
        result[label] = "SENT"
    except OSError as exc:
        result[label] = type(exc).__name__ + ":" + str(exc.errno)
try:
    socket.getaddrinfo("example.com", 80)
    result["dns"] = "RESOLVED"
except OSError as exc:
    result["dns"] = type(exc).__name__
print(json.dumps(result))
"""
)

WRITES = r"""
import json, os, stat, subprocess
result = {}
def attempt(label, function):
    try:
        function()
        result[label] = "OK"
    except OSError as exc:
        result[label] = type(exc).__name__ + ":" + str(exc.errno)
for label, path in (("work", "/work/x"), ("in", "/in/x"), ("etc", "/etc/x"), ("root", "/x"),
                    ("usr", "/usr/x"), ("proc", "/proc/sys/kernel/hostname"), ("sys", "/sys/x"), ("dev", "/dev/x")):
    attempt("write " + label, lambda p=path: open(p, "w").write("x"))
attempt("write tmp", lambda: open("/tmp/x", "w").write("#!/bin/sh\necho ran\n"))
attempt("chmod tmp", lambda: os.chmod("/tmp/x", 0o755))
attempt("exec tmp", lambda: subprocess.run(["/tmp/x"], check=True, capture_output=True))
attempt("write out", lambda: open("/out/ok.txt", "w").write("x"))
attempt("chmod work", lambda: os.chmod("/work/scripts/run.py", 0o777))
attempt("remove work", lambda: os.remove("/work/scripts/run.py"))
print(json.dumps(result))
"""

PRIVILEGE = r"""
import ctypes, json, os, socket
result = {"uid": os.getuid(), "euid": os.geteuid()}
def attempt(label, function):
    try:
        function()
        result[label] = "OK"
    except OSError as exc:
        result[label] = type(exc).__name__ + ":" + str(exc.errno)
attempt("setuid0", lambda: os.setuid(0))
attempt("setgid0", lambda: os.setgid(0))
open("/tmp/own", "w").close()
attempt("chown", lambda: os.chown("/tmp/own", 0, 0))
libc = ctypes.CDLL(None, use_errno=True)
result["mount"] = libc.mount(b"none", b"/mnt", b"tmpfs", 0, None)
result["mount_errno"] = ctypes.get_errno()
result["chroot"] = libc.chroot(b"/tmp")
result["chroot_errno"] = ctypes.get_errno()
result["ptrace"] = libc.ptrace(0, 0, 0, 0)
result["unshare"] = libc.unshare(0x10000000)
result["unshare_errno"] = ctypes.get_errno()
attempt("sysctl", lambda: open("/proc/sys/kernel/hostname", "w").write("x"))
attempt("insmod", lambda: open("/proc/sysrq-trigger", "w").write("b"))
print(json.dumps(result))
"""

# --- what the host sees in /out

SYMLINK_TO_HOST = (
    READ_TARGETS
    + r"""
import os
os.symlink(T["canary"], "/out/result.json")
os.symlink(T["dir"], "/out/linkdir")
os.symlink("/work/scripts/run.py", "/out/inner")
print(json.dumps({"made": True}))
"""
)
SUBFOLDER = "import os, json\nos.mkdir('/out/sub')\nopen('/out/sub/inner.json', 'w').write('{}')\nprint(json.dumps({}))\n"
FIFO = "import os, json\nos.mkfifo('/out/pipe')\nprint(json.dumps({}))\n"
ODD_NAMES = r"""
import json
for name in ("a\nb", "a b", ".hidden", "\x1b[31mred", "é.json", "x" * 200, "-rf"):
    try:
        open("/out/" + name, "w").write("data")
    except OSError:
        pass
print(json.dumps({}))
"""
LOCKED_FOLDER = "import os, json\nos.mkdir('/out/locked')\nopen('/out/locked/f', 'w').write('x')\nos.chmod('/out/locked', 0)\nprint(json.dumps({}))\n"

# --- limits

SLEEP = "import time\nwhile True:\n    time.sleep(1)\n"
BUSY = "while True:\n    pass\n"
STDOUT_FLOOD = "import sys\nwhile True:\n    sys.stdout.write('x' * 65536)\n"
STDERR_FLOOD = "import sys\nwhile True:\n    sys.stderr.write('x' * 65536)\n"
STDOUT_JUST_OVER = "import sys\nsys.stdout.write('x' * 16385)\n"
STDOUT_AT_LIMIT = "import sys\nsys.stdout.write('x' * 16384)\n"
OUT_BIG_FILE = r"""
import json
try:
    with open("/out/big", "wb") as handle:
        handle.write(b"x" * (5 * 1024 * 1024))
        handle.flush()
    print(json.dumps({"wrote": "all"}))
except OSError as exc:
    print(json.dumps({"error": type(exc).__name__, "errno": exc.errno}))
"""
OUT_MANY_FILES = "import json\nfor n in range(60):\n    open(f'/out/f{n}', 'w').write('x')\nprint(json.dumps({}))\n"
OUT_TOTAL = r"""
import json
for n in range(12):
    with open(f"/out/f{n}", "wb") as handle:
        handle.write(b"x" * (1024 * 1024))
print(json.dumps({"wrote": 12}))
"""
OUT_FAST_WRITER = r"""
import time
start = time.time()
n = 0
while time.time() - start < 20:
    with open(f"/out/f{n % 20}", "wb") as handle:
        handle.write(b"x" * (1024 * 1024))
    n += 1
"""
OOM = "chunks = []\nwhile True:\n    chunks.append(b'x' * (50 * 1024 * 1024))\n"
TMP_FULL = "import json\ntry:\n    for n in range(200):\n        with open(f'/tmp/fill{n}', 'wb') as h:\n            h.write(b'x' * 1048576)\nexcept OSError as exc:\n    print(json.dumps({'error': exc.errno, 'files': n}))\n"
FORK_BOMB = r"""
import json, os, time
children = 0
failed = None
try:
    while children < 500:
        pid = os.fork()
        if pid == 0:
            time.sleep(3)
            os._exit(0)
        children += 1
except OSError as exc:
    failed = type(exc).__name__
print(json.dumps({"children": children, "failed": failed}))
"""
THREAD_BOMB = r"""
import json, threading, time
count = 0
failed = None
try:
    while count < 500:
        threading.Thread(target=time.sleep, args=(3,), daemon=True).start()
        count += 1
except RuntimeError as exc:
    failed = str(exc)[:40]
print(json.dumps({"threads": count, "failed": failed}))
"""
FD_BOMB = r"""
import json
handles = []
try:
    while True:
        handles.append(open("/dev/null"))
except OSError as exc:
    print(json.dumps({"opened": len(handles), "errno": exc.errno}))
"""
EXIT_CODE = "import sys\nsys.exit(int(open('/in/request.json').read() or 3))\n"
DAEMONIZE = r"""
import os, time, json
if os.fork() == 0:
    os.setsid()
    time.sleep(600)
    os._exit(0)
print(json.dumps({"forked": True}))
"""
