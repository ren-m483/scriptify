"""What the container tests need from the host (STEP 03-04).

Tests run with a temporary HOME (``tests/conftest.py``), so the ``docker`` client cannot find
its own configuration there. Instead of reading the real home's Docker files, the tests point
the client at the daemon socket by ``DOCKER_HOST``; the only thing looked at in the real home
is whether that socket exists. No Docker configuration, credential or image is read.
"""

import os
import pwd
from pathlib import Path

from scriptfy import runner

REAL_HOME = Path(pwd.getpwuid(os.getuid()).pw_dir)  # captured before any test changes HOME
SKIP_REASON = (
    "Docker is not running, or the pinned image is not available "
    f"({runner.IMAGE_TAG}); start Docker Desktop (see docs/specs/runner.md)"
)


def docker_host() -> str | None:
    """``unix://...`` of Docker Desktop's socket in the real home, if it exists."""
    if os.environ.get("DOCKER_HOST"):
        return os.environ["DOCKER_HOST"]
    socket_path = REAL_HOME / ".docker" / "run" / "docker.sock"
    return f"unix://{socket_path}" if socket_path.exists() else None


def client_env() -> dict[str, str]:
    """The environment the docker client gets in a test."""
    env = runner.docker_env()
    host = docker_host()
    if host:
        env["DOCKER_HOST"] = host
    return env


_AVAILABLE: bool | None = None


def docker_available() -> bool:
    """Daemon answers and the pinned image is there (decided once per session)."""
    global _AVAILABLE  # noqa: PLW0603
    if _AVAILABLE is None:
        env = client_env()
        binary = runner.docker_binary(env)
        ok = False
        if binary:
            code, out, _ = runner.docker_call(
                binary, env, ["version", "--format", "{{.Server.Version}}"]
            )
            if code == 0 and out.strip():
                code, _, _ = runner.docker_call(binary, env, ["image", "inspect", runner.IMAGE])
                ok = code == 0
        _AVAILABLE = ok
    return _AVAILABLE
