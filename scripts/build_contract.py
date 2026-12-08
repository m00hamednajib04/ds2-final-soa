"""Compile + test the Solidity registry with Foundry (Docker) and export the ABI/bytecode artifact.

uv run python scripts/build_contract.py          # forge build && forge test, write artifact
uv run python scripts/build_contract.py --check  # verify artifact matches the source (no Docker)
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHAIN = ROOT / "blockchain"
SOURCE = CHAIN / "contracts" / "SkillCredentialRegistry.sol"
ARTIFACT = CHAIN / "artifacts" / "SkillCredentialRegistry.json"
IMAGE = os.environ.get("FOUNDRY_IMAGE", "ghcr.io/foundry-rs/foundry:latest")


def source_sha() -> str:
    return hashlib.sha256(SOURCE.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def build() -> None:
    cmd = [
        "docker",
        "run",
        "--rm",
        "-v",
        f"{CHAIN}:/work",
        "-w",
        "/work",
        IMAGE,
        "forge build --sizes && forge test -vv",
    ]
    env = {**os.environ, "MSYS_NO_PATHCONV": "1"}
    subprocess.run(cmd, check=True, env=env)  # noqa: S603 - fixed argv
    out = json.loads(
        (CHAIN / "out" / "SkillCredentialRegistry.sol" / "SkillCredentialRegistry.json").read_text()
    )
    artifact = {
        "contractName": "SkillCredentialRegistry",
        "sourceSha256": source_sha(),
        "compiler": out.get("metadata", {}).get("compiler", {}).get("version", "0.8.24"),
        "abi": out["abi"],
        "bytecode": out["bytecode"]["object"],
    }
    ARTIFACT.write_text(json.dumps(artifact, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {ARTIFACT.relative_to(ROOT)}")


def check() -> int:
    if not ARTIFACT.exists():
        print("artifact missing; run scripts/build_contract.py", file=sys.stderr)
        return 1
    artifact = json.loads(ARTIFACT.read_text())
    if artifact["sourceSha256"] != source_sha():
        print("artifact is stale; run scripts/build_contract.py", file=sys.stderr)
        return 1
    if not artifact["bytecode"].startswith("0x") or len(artifact["bytecode"]) < 100:
        print("artifact has no bytecode", file=sys.stderr)
        return 1
    print("contract artifact is up to date")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check:
        raise SystemExit(check())
    build()
