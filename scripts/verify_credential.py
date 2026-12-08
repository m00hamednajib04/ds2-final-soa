"""Verify a TuniSkill credential package WITHOUT the TuniSkill server.

Checks the VC structure, recovers the EIP-191 signer and compares it with the issuer did:pkh,
recomputes the salted commitment and reads its status from SkillCredentialRegistry over
JSON-RPC. Needs only the package file, an RPC URL and the registry address.

Usage:
  python scripts/verify_credential.py PACKAGE.json [--rpc URL] [--registry 0x...]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from blockchain.client import RegistryClient  # noqa: E402
from skills.credential_minter import verify_credential  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("package", type=Path, help='JSON file {"credential": ..., "salt": ...}')
    parser.add_argument("--rpc", default=os.environ.get("ANVIL_RPC_URL", "http://localhost:8546"))
    parser.add_argument(
        "--registry", help="registry address (default: credentialStatus.registry in the VC)"
    )
    args = parser.parse_args()
    package = json.loads(args.package.read_text(encoding="utf-8"))
    credential, salt = package["credential"], package["salt"]
    address = args.registry or credential.get("credentialStatus", {}).get("registry", "")

    result = verify_credential(credential, salt, lambda _signer: RegistryClient(args.rpc, address))
    print(json.dumps(result.model_dump(), indent=2))
    return 0 if result.valid else 1


if __name__ == "__main__":
    sys.exit(main())
