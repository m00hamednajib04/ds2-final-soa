"""Deploy SkillCredentialRegistry to Anvil (idempotent) and write the deployment file."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

from blockchain.client import DEFAULT_DEPLOYMENT, ChainError, Deployment, connect, deploy  # noqa: E402
from config.env import load_dotenv  # noqa: E402


def main() -> None:
    load_dotenv()
    rpc = os.environ.get("ANVIL_RPC_URL", "http://localhost:8546")
    key = os.environ["ISSUER_PRIVATE_KEY"]
    path = Path(os.environ.get("CONTRACT_DEPLOYMENT_FILE", DEFAULT_DEPLOYMENT))
    path = path if path.is_absolute() else ROOT / path
    w3 = connect(rpc)
    try:
        existing = Deployment.load(path)
        if existing.chain_id == w3.eth.chain_id and w3.eth.get_code(existing.address):
            print(f"reusing SkillCredentialRegistry at {existing.address}")
            return
    except ChainError:
        pass
    deployment = deploy(rpc, key)
    deployment.save(path)
    print(
        f"deployed SkillCredentialRegistry at {deployment.address} "
        f"(chain {deployment.chain_id}, block {deployment.block_number}, tx {deployment.tx_hash})"
    )


if __name__ == "__main__":
    main()
