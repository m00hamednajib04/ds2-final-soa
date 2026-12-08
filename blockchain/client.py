"""web3.py client for SkillCredentialRegistry (deploy, anchor, verify, revoke)."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from eth_account import Account
from web3 import Web3

ROOT = Path(__file__).resolve().parent.parent
ARTIFACT = ROOT / "blockchain" / "artifacts" / "SkillCredentialRegistry.json"
DEFAULT_DEPLOYMENT = ROOT / "blockchain" / "deployments" / "local.json"
SCHEMA_ID = "TuniSkillCompetencyCredential/v1"


class ChainError(RuntimeError):
    pass


def schema_hash(schema_id: str = SCHEMA_ID) -> str:
    return "0x" + Web3.keccak(text=schema_id).hex().removeprefix("0x")


def load_artifact() -> dict:
    return json.loads(ARTIFACT.read_text(encoding="utf-8"))


def _hex(value) -> str:
    text = value.hex() if hasattr(value, "hex") else str(value)
    return text if text.startswith("0x") else "0x" + text


@dataclass
class Deployment:
    address: str
    chain_id: int
    tx_hash: str
    block_number: int
    deployer: str

    @classmethod
    def load(cls, path: Path = DEFAULT_DEPLOYMENT) -> Deployment:
        if not path.exists():
            raise ChainError(f"no deployment file at {path}; run scripts/deploy_contract.py")
        return cls(**json.loads(path.read_text(encoding="utf-8")))

    def save(self, path: Path = DEFAULT_DEPLOYMENT) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.__dict__, indent=2) + "\n", encoding="utf-8")


def connect(rpc_url: str) -> Web3:
    w3 = Web3(Web3.HTTPProvider(rpc_url, request_kwargs={"timeout": 10}))
    if not w3.is_connected():
        raise ChainError(f"cannot reach JSON-RPC endpoint {rpc_url}")
    return w3


def _send(w3: Web3, account, tx: dict) -> dict:
    tx.setdefault("from", account.address)
    tx.setdefault("nonce", w3.eth.get_transaction_count(account.address, "pending"))
    tx.setdefault("chainId", w3.eth.chain_id)
    if "gas" not in tx:
        tx["gas"] = int(w3.eth.estimate_gas(tx) * 1.2)
    signed = account.sign_transaction(tx)
    tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
    receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=30)
    return receipt


def deploy(rpc_url: str, private_key: str) -> Deployment:
    w3 = connect(rpc_url)
    account = Account.from_key(private_key)
    artifact = load_artifact()
    contract = w3.eth.contract(abi=artifact["abi"], bytecode=artifact["bytecode"])
    tx = contract.constructor().build_transaction(
        {"from": account.address, "nonce": w3.eth.get_transaction_count(account.address)}
    )
    receipt = _send(w3, account, tx)
    if receipt["status"] != 1:
        raise ChainError("deployment transaction reverted")
    return Deployment(
        address=receipt["contractAddress"],
        chain_id=w3.eth.chain_id,
        tx_hash=_hex(receipt["transactionHash"]),
        block_number=receipt["blockNumber"],
        deployer=account.address,
    )


class RegistryClient:
    def __init__(self, rpc_url: str, address: str, private_key: str | None = None):
        self.w3 = connect(rpc_url)
        self.address = Web3.to_checksum_address(address)
        if not self.w3.eth.get_code(self.address):
            raise ChainError(f"no contract code at {self.address}")
        self.contract = self.w3.eth.contract(address=self.address, abi=load_artifact()["abi"])
        self.account = Account.from_key(private_key) if private_key else None

    @classmethod
    def from_env(cls, with_signer: bool = False) -> RegistryClient:
        path = Path(os.environ.get("CONTRACT_DEPLOYMENT_FILE", DEFAULT_DEPLOYMENT))
        if not path.is_absolute():
            path = ROOT / path
        deployment = Deployment.load(path)
        rpc = os.environ.get("ANVIL_RPC_URL", "http://localhost:8546")
        key = os.environ.get("ISSUER_PRIVATE_KEY") if with_signer else None
        return cls(rpc, deployment.address, key)

    @property
    def chain_id(self) -> int:
        return self.w3.eth.chain_id

    def anchor(self, commitment: str, schema: str | None = None) -> dict:
        if self.account is None:
            raise ChainError("a signing key is required to anchor")
        schema = schema or schema_hash()
        existing = self.verify(commitment)
        if existing["exists"]:
            raise ChainError("commitment already anchored")
        tx = self.contract.functions.anchor(
            bytes.fromhex(commitment[2:]), bytes.fromhex(schema[2:])
        ).build_transaction({"from": self.account.address})
        receipt = _send(self.w3, self.account, tx)
        if receipt["status"] != 1:
            raise ChainError("anchor transaction reverted")
        return {
            "tx_hash": _hex(receipt["transactionHash"]),
            "block_number": receipt["blockNumber"],
            "gas_used": receipt["gasUsed"],
            "status": receipt["status"],
            "chain_id": self.chain_id,
            "contract_address": self.address,
        }

    def revoke(self, commitment: str) -> dict:
        if self.account is None:
            raise ChainError("a signing key is required to revoke")
        tx = self.contract.functions.revoke(bytes.fromhex(commitment[2:])).build_transaction(
            {"from": self.account.address}
        )
        receipt = _send(self.w3, self.account, tx)
        return {"tx_hash": _hex(receipt["transactionHash"]), "status": receipt["status"]}

    def verify(self, commitment: str) -> dict:
        exists, issuer, issued_at, revoked, schema = self.contract.functions.verify(
            bytes.fromhex(commitment[2:])
        ).call()
        return {
            "exists": exists,
            "issuer": issuer,
            "issued_at": issued_at,
            "revoked": revoked,
            "schema_hash": _hex(schema),
            "chain_id": self.chain_id,
            "contract_address": self.address,
        }

    def transaction_input(self, tx_hash: str) -> str:
        """Raw calldata of a transaction (used to prove that no PII is on-chain)."""
        return _hex(self.w3.eth.get_transaction(tx_hash)["input"])
