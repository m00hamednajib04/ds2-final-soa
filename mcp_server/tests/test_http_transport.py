"""SkillGraphMCP over streamable HTTP in a separate process (deployment transport)."""

import base64
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from agent.mcp_client import McpToolClient, http_session_factory
from tests.fixtures import zip_repository

ROOT = Path(__file__).resolve().parents[2]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def http_server(evaluator_target):
    port = _free_port()
    env = {**os.environ, "EVALUATOR_GRPC_TARGET": evaluator_target, "PYTHONPATH": str(ROOT)}
    proc = subprocess.Popen(  # noqa: S603
        [
            sys.executable,
            "-m",
            "mcp_server.server",
            "--transport",
            "streamable-http",
            "--port",
            str(port),
        ],
        cwd=ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        try:
            socket.create_connection(("127.0.0.1", port), 0.5).close()
            break
        except OSError:
            time.sleep(0.2)
    else:
        proc.kill()
        pytest.fail("MCP server did not start: " + proc.stderr.read().decode()[-2000:])
    yield f"http://127.0.0.1:{port}/mcp"
    proc.terminate()
    proc.wait(10)


def test_streamable_http_lists_and_calls_tools(http_server):
    client = McpToolClient(http_session_factory(http_server), "streamable-http")
    caps = client.list_capabilities()
    assert "audit_repository" in caps["tools"]
    profiles, _ = client.read_resource("skillgraph://job-profiles")
    assert profiles["version"] == "1.0.0"
    archive = base64.b64encode(zip_repository("good_library")).decode()
    audit, record = client.call_tool(
        "audit_repository", {"submission_ref": "http-1", "archive_b64": archive, "run_tests": False}
    )
    assert record["transport"] == "streamable-http" and record["ok"]
    assert audit["grpc_trace"][0]["rpc"] == "SubmitEvaluation"
