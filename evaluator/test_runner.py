"""Run a repository's pytest suite inside the sandbox and summarise the JUnit XML."""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET  # noqa: S405 - size-capped; expat guards entity expansion
from pathlib import Path

from evaluator.sandbox import SandboxLimits, SandboxUnavailable, run_sandboxed

MAX_JUNIT_BYTES = 2 * 1024 * 1024


def empty_summary(status: str, note: str = "") -> dict:
    return {
        "status": status,
        "collected": 0,
        "passed": 0,
        "failed": 0,
        "errors": 0,
        "skipped": 0,
        "duration_seconds": 0.0,
        "output_tail": note,
    }


def parse_junit(path: Path) -> dict:
    if not path.exists() or path.stat().st_size > MAX_JUNIT_BYTES:
        return {}
    root = ET.fromstring(path.read_bytes())  # noqa: S314
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    totals = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    for suite in suites:
        for key in totals:
            totals[key] += int(suite.get(key, 0) or 0)
    return totals


def run_tests(repo_root: Path, scratch: Path, has_tests: bool, timeout: float = 60) -> dict:
    if not has_tests:
        return empty_summary("NO_TESTS", "no test files discovered")
    junit = scratch / "junit.xml"
    argv = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "-p",
        "no:cacheprovider",
        "-o",
        "addopts=",
        f"--junitxml={junit}",
        "--rootdir",
        str(repo_root),
    ]
    try:
        result = run_sandboxed(
            argv, cwd=repo_root, scratch=scratch, limits=SandboxLimits(wall_seconds=timeout)
        )
    except SandboxUnavailable as exc:
        return empty_summary("SKIPPED", f"sandbox unavailable: {exc}")
    totals = parse_junit(junit)
    tail = (result.stdout + "\n" + result.stderr).strip()[-2000:]
    if result.timed_out:
        summary = empty_summary("TIMEOUT", tail)
        summary["duration_seconds"] = result.duration_seconds
        return summary
    if not totals:
        summary = empty_summary("ERROR", tail)
        summary["duration_seconds"] = result.duration_seconds
        return summary
    collected = totals["tests"]
    failed, errors, skipped = totals["failures"], totals["errors"], totals["skipped"]
    passed = max(collected - failed - errors - skipped, 0)
    if collected == 0:
        status = "NO_TESTS"
    elif failed or errors:
        status = "FAILED"
    else:
        status = "PASSED"
    return {
        "status": status,
        "collected": collected,
        "passed": passed,
        "failed": failed,
        "errors": errors,
        "skipped": skipped,
        "duration_seconds": result.duration_seconds,
        "output_tail": tail,
    }
