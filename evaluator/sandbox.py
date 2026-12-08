"""Resource-limited execution of untrusted repository code (tests) inside the evaluator.

Layers (see docs/security.md):
1. Container: non-root uid, read-only rootfs, cap_drop ALL, no-new-privileges, internal-only
   network, cgroup CPU/memory/pids limits, no secrets in the environment.
2. Process: setrlimit (CPU, address space, file size, open files, processes, no core dumps),
   own session/process group killed on wall-clock timeout, scrubbed environment.
3. Python-level network guard (sitecustomize) — defence in depth only; bypassable by native
   code, the real network barrier is layer 1.
"""

from __future__ import annotations

import contextlib
import json
import os
import signal
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

LAUNCHER = Path(__file__).resolve().parent / "sandbox_exec.py"

NETWORK_GUARD = """
import socket as _socket

_real_connect = _socket.socket.connect
_real_connect_ex = _socket.socket.connect_ex


def _blocked(self, address, *args, **kwargs):
    if self.family == getattr(_socket, "AF_UNIX", None):
        return _real_connect(self, address)
    raise PermissionError("network access is disabled in the TuniSkill evaluation sandbox")


def _blocked_ex(self, address, *args, **kwargs):
    if self.family == getattr(_socket, "AF_UNIX", None):
        return _real_connect_ex(self, address)
    raise PermissionError("network access is disabled in the TuniSkill evaluation sandbox")


_socket.socket.connect = _blocked
_socket.socket.connect_ex = _blocked_ex
"""


class SandboxUnavailable(RuntimeError):
    """The current platform cannot enforce the sandbox (e.g. Windows dev host, or root)."""


@dataclass(frozen=True)
class SandboxLimits:
    wall_seconds: float = 60.0
    cpu_seconds: int = 45
    memory_bytes: int = 1024 * 1024 * 1024
    file_bytes: int = 16 * 1024 * 1024
    open_files: int = 128
    processes: int = 256
    output_bytes: int = 64 * 1024


@dataclass
class SandboxResult:
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool
    duration_seconds: float
    limits: dict


def check_available() -> None:
    if sys.platform != "linux":
        raise SandboxUnavailable(f"sandbox requires Linux (running on {sys.platform})")
    if os.geteuid() == 0 and os.environ.get("EVALUATOR_ALLOW_ROOT") != "1":
        raise SandboxUnavailable("refusing to execute untrusted code as root")


def run_sandboxed(
    argv: list[str], cwd: Path, scratch: Path, limits: SandboxLimits | None = None
) -> SandboxResult:
    """Run ``argv`` (a fixed list, never a shell string) under the sandbox limits."""
    check_available()
    limits = limits or SandboxLimits()
    guard_dir = scratch / "guard"
    home = scratch / "home"
    tmp = scratch / "tmp"
    for d in (guard_dir, home, tmp):
        d.mkdir(parents=True, exist_ok=True)
    (guard_dir / "sitecustomize.py").write_text(NETWORK_GUARD, encoding="utf-8")
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "HOME": str(home),
        "TMPDIR": str(tmp),
        "PYTHONPATH": f"{guard_dir}:{cwd}",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONHASHSEED": "0",
        "LANG": "C.UTF-8",
    }
    command = [
        sys.executable,
        "-I",
        str(LAUNCHER),
        json.dumps({k: v for k, v in asdict(limits).items() if k != "wall_seconds"}),
        "--",
        *argv,
    ]
    start = time.monotonic()
    proc = subprocess.Popen(  # noqa: S603 - argv list, shell=False
        command,
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    timed_out = False
    try:
        out, err = proc.communicate(timeout=limits.wall_seconds)
    except subprocess.TimeoutExpired:
        timed_out = True
        os.killpg(proc.pid, signal.SIGKILL)
        out, err = proc.communicate()
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)  # reap any leftover children
    return SandboxResult(
        returncode=proc.returncode,
        stdout=out[-limits.output_bytes :].decode("utf-8", "replace"),
        stderr=err[-limits.output_bytes :].decode("utf-8", "replace"),
        timed_out=timed_out,
        duration_seconds=round(time.monotonic() - start, 3),
        limits=asdict(limits),
    )
