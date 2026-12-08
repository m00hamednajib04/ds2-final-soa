"""Sandbox isolation tests. They need the Linux evaluator runtime:

docker compose run --rm evaluator python -m pytest evaluator/tests -m sandbox -p no:django
"""

import os
import sys
import textwrap

import pytest

from evaluator.pipeline import evaluate_archive
from evaluator.sandbox import SandboxLimits, SandboxUnavailable, check_available, run_sandboxed
from tests.fixtures import zip_repository

pytestmark = [
    pytest.mark.sandbox,
    pytest.mark.skipif(sys.platform != "linux", reason="sandbox needs the Linux evaluator runtime"),
]


def _run(tmp_path, code: str, **limits):
    script = tmp_path / "probe.py"
    script.write_text(textwrap.dedent(code))
    return run_sandboxed(
        [sys.executable, str(script)],
        cwd=tmp_path,
        scratch=tmp_path / "s",
        limits=SandboxLimits(**limits),
    )


def test_runs_as_non_root():
    assert os.geteuid() != 0, "the evaluator container must not run as root"
    check_available()


def test_wall_clock_timeout_kills_process_group(tmp_path):
    result = _run(tmp_path, "import time\nwhile True: time.sleep(0.1)\n", wall_seconds=2)
    assert result.timed_out and result.duration_seconds < 10


def test_cpu_limit(tmp_path):
    result = _run(tmp_path, "while True: pass\n", cpu_seconds=1, wall_seconds=20)
    assert not result.timed_out and result.returncode != 0  # killed by SIGXCPU/SIGKILL


def test_memory_limit(tmp_path):
    result = _run(
        tmp_path, "x = bytearray(2 * 1024**3)\nprint('allocated')\n", memory_bytes=256 * 1024**2
    )
    assert "allocated" not in result.stdout and "MemoryError" in result.stderr


def test_network_blocked(tmp_path):
    code = """
    import socket
    try:
        socket.create_connection(("1.1.1.1", 53), timeout=2)
        print("CONNECTED")
    except Exception as exc:
        print("BLOCKED", type(exc).__name__)
    """
    result = _run(tmp_path, code)
    assert "BLOCKED" in result.stdout and "CONNECTED" not in result.stdout


def test_file_size_limit(tmp_path):
    code = """
    try:
        with open("big.bin", "wb") as f:
            f.write(b"0" * (64 * 1024 * 1024))
        print("WROTE")
    except OSError as exc:
        print("LIMITED", exc.errno)
    """
    result = _run(tmp_path, code, file_bytes=1024 * 1024)
    assert "WROTE" not in result.stdout


def test_environment_is_scrubbed(tmp_path, monkeypatch):
    monkeypatch.setenv("ISSUER_PRIVATE_KEY", "0xsecret")
    result = _run(tmp_path, "import os, json\nprint(json.dumps(dict(os.environ)))\n")
    assert "ISSUER_PRIVATE_KEY" not in result.stdout and "0xsecret" not in result.stdout


def test_cannot_write_outside_workspace(tmp_path):
    code = """
    for target in ("/app/pwned.txt", "/etc/pwned.txt", "/usr/local/pwned.txt"):
        try:
            open(target, "w").write("x")
            print("WROTE", target)
        except OSError:
            print("DENIED", target)
    """
    result = _run(tmp_path, code)
    assert "WROTE" not in result.stdout


def test_real_student_tests_pass_and_fail_as_expected():
    good = evaluate_archive(zip_repository("good_library"), run_test_suite=True)
    assert good["tests"]["status"] == "PASSED" and good["tests"]["passed"] == 4
    bad = evaluate_archive(zip_repository("vulnerable_app"), run_test_suite=True)
    assert bad["tests"]["status"] == "FAILED"
    assert bad["tests"]["passed"] == 2 and bad["tests"]["failed"] == 1
    assert "TSK-T302" in {f["rule_id"] for f in bad["findings"]}


def test_root_is_refused(monkeypatch):
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    monkeypatch.delenv("EVALUATOR_ALLOW_ROOT", raising=False)
    with pytest.raises(SandboxUnavailable):
        check_available()
