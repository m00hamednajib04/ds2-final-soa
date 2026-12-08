"""Inspect exactly what a credential anchoring transaction put on-chain.

Prints the decoded calldata and event logs of the transaction, then searches the raw bytes
(calldata + log topics + log data) for forbidden values such as the student DID, username,
email or competency names. Exit code 1 if any forbidden value is found.

Usage: python scripts/inspect_onchain.py PACKAGE.json [--tx HASH] [--forbid TEXT ...]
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


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("package", type=Path)
    parser.add_argument("--tx", help="anchoring transaction hash (default: package tx_hash)")
    parser.add_argument("--forbid", nargs="*", default=[])
    parser.add_argument("--rpc", default=os.environ.get("ANVIL_RPC_URL", "http://localhost:8546"))
    args = parser.parse_args()
    package = json.loads(args.package.read_text(encoding="utf-8"))
    vc = package["credential"]
    registry = RegistryClient(args.rpc, vc["credentialStatus"]["registry"])
    tx_hash = args.tx or package.get("tx_hash")
    if not tx_hash:
        raise SystemExit("no anchoring transaction hash: pass --tx (see the credential receipt)")
    tx = registry.w3.eth.get_transaction(tx_hash)
    receipt = registry.w3.eth.get_transaction_receipt(tx_hash)
    func, params = registry.contract.decode_function_input(tx["input"])
    calldata = tx["input"].hex()
    print(f"tx {tx_hash} block {receipt['blockNumber']} status {receipt['status']}")
    print(f"from {tx['from']} to {tx['to']}")
    print(f"calldata ({len(calldata) // 2} bytes): {calldata}")
    print(
        f"decoded: {func.fn_name}("
        + ", ".join(
            f"{k}=0x{v.hex()}" if isinstance(v, bytes) else f"{k}={v}" for k, v in params.items()
        )
        + ")"
    )
    blobs = [calldata.lower()]
    for log in receipt["logs"]:
        topics = [t.hex() for t in log["topics"]]
        print(f"log: topics={topics} data=0x{log['data'].hex()}")
        blobs += [*topics, log["data"].hex()]
    raw = " ".join(blobs).lower()

    subject = vc["credentialSubject"]
    forbidden = [subject["id"], subject["id"].split(":")[-1], *args.forbid]
    forbidden += [c.get("name", "") for c in subject.get("competencies", [])]
    leaks = []
    for text in filter(None, forbidden):
        if text.encode().hex() in raw or text.lower().removeprefix("0x") in raw:
            leaks.append(text)
    print(
        f"checked {len(forbidden)} forbidden values (subject DID, DID suffix, competency names"
        f"{', extra' if args.forbid else ''}): {'LEAK ' + str(leaks) if leaks else 'none found'}"
    )
    return 1 if leaks else 0


if __name__ == "__main__":
    sys.exit(main())
