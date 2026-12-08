"""Repository-wide fixtures for real integrations (gRPC evaluator, Anvil chain)."""

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend"))
from config.env import load_dotenv  # noqa: E402

load_dotenv()


def _reachable(target: str) -> bool:
    import grpc

    with grpc.insecure_channel(target) as channel:
        try:
            grpc.channel_ready_future(channel).result(timeout=3)
            return True
        except grpc.FutureTimeoutError:
            return False


@pytest.fixture(scope="session")
def evaluator_target():
    """A real gRPC EvaluationService.

    Uses the hardened Linux evaluator container when EVALUATOR_TEST_TARGET is set and reachable
    (``docker compose --profile dev up -d evaluator-dev``); otherwise an in-process server on
    localhost (static analysis only on non-Linux hosts: sandboxed tests are reported SKIPPED).
    """
    external = os.environ.get("EVALUATOR_TEST_TARGET")
    if external and _reachable(external):
        yield external
        return
    from evaluator.grpc_server import build_server

    server, port = build_server("127.0.0.1:0")
    server.start()
    yield f"127.0.0.1:{port}"
    server.stop(grace=None)


@pytest.fixture(scope="session")
def sandbox_evaluator_target(evaluator_target):
    """An evaluator able to execute student tests inside the Linux sandbox."""
    if evaluator_target == os.environ.get("EVALUATOR_TEST_TARGET"):
        return evaluator_target
    if sys.platform == "linux" and os.geteuid() != 0:
        return evaluator_target
    pytest.skip(
        "needs the Linux sandbox evaluator: docker compose --profile dev up -d evaluator-dev "
        "and EVALUATOR_TEST_TARGET=localhost:50052"
    )


@pytest.fixture(scope="session")
def anvil_rpc():
    from blockchain.client import ChainError, connect

    rpc = os.environ.get("ANVIL_RPC_URL", "http://localhost:8546")
    try:
        connect(rpc)
    except ChainError as exc:
        pytest.skip(f"Anvil not reachable ({exc}); start it with: docker compose up -d anvil")
    return rpc


@pytest.fixture
def fresh_registry(anvil_rpc):
    """Deploy a brand-new SkillCredentialRegistry on the live Anvil chain."""
    from blockchain.client import deploy

    return deploy(anvil_rpc, os.environ["ISSUER_PRIVATE_KEY"])


@pytest.fixture
def registry_factory(anvil_rpc, fresh_registry):
    from blockchain.client import RegistryClient

    def _factory(with_signer: bool = False):
        key = os.environ["ISSUER_PRIVATE_KEY"] if with_signer else None
        return RegistryClient(anvil_rpc, fresh_registry.address, key)

    return _factory
