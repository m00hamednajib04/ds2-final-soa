"""W3C VC Data Model 2.0-shaped credentials, demonstration proof and salted commitments.

Honest scope (see docs/credential-model.md):
* Structure follows the VC Data Model 2.0 (``@context``, ``type``, ``issuer``, ``validFrom``,
  ``credentialSubject``, ``credentialSchema``, ``credentialStatus``, ``proof``) and is checked by
  ``validate_structure``. No JSON-LD expansion is performed.
* Proof type ``TuniSkillEip191Signature2026`` = secp256k1 EIP-191 signature over
  keccak256(sorted-key compact JSON of the credential without ``proof``). It is a
  **demonstration proof**, not a W3C Data Integrity cryptosuite.
* Commitment = keccak256(salt32 || keccak256(canonical credential without proof)). A hash
  commitment, **not** a zero-knowledge proof.
"""

from __future__ import annotations

import json
import re
import secrets
import uuid
from datetime import UTC, datetime

from eth_account import Account
from eth_account.messages import encode_defunct
from eth_utils import keccak

VC_CONTEXT = "https://www.w3.org/ns/credentials/v2"
TUNISKILL_CONTEXT = {
    "@protected": True,
    "TuniSkillCompetencyCredential": "https://tuniskill.local/vocab#TuniSkillCompetencyCredential",
    "competencies": "https://tuniskill.local/vocab#competencies",
    "jobAlignment": "https://tuniskill.local/vocab#jobAlignment",
    "evaluation": "https://tuniskill.local/vocab#evaluation",
}
CREDENTIAL_TYPE = "TuniSkillCompetencyCredential"
PROOF_TYPE = "TuniSkillEip191Signature2026"
SCHEMA_URL = "https://tuniskill.local/schemas/competency-credential-v1.json"
DID_PKH = re.compile(r"^did:pkh:eip155:(\d+):(0x[0-9a-fA-F]{40})$")
DID_TUNISKILL = re.compile(r"^did:tuniskill:[0-9a-f]{32}$")
ISO_DT = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$")


def issuer_did(address: str, chain_id: int) -> str:
    return f"did:pkh:eip155:{chain_id}:{address}"


def did_to_address(did: str) -> str:
    match = DID_PKH.match(did)
    if not match:
        raise ValueError(f"not a did:pkh eip155 identifier: {did}")
    return match.group(2)


def did_document(did: str) -> dict:
    """Minimal DID document for did:pkh (CAIP-10 blockchain account)."""
    match = DID_PKH.match(did)
    if not match:
        raise ValueError("unsupported DID")
    chain_id, address = match.groups()
    vm_id = f"{did}#blockchainAccountId"
    return {
        "@context": ["https://www.w3.org/ns/did/v1"],
        "id": did,
        "verificationMethod": [
            {
                "id": vm_id,
                "type": "EcdsaSecp256k1RecoveryMethod2020",
                "controller": did,
                "blockchainAccountId": f"eip155:{chain_id}:{address}",
            }
        ],
        "assertionMethod": [vm_id],
        "authentication": [vm_id],
    }


def canonical_bytes(document: dict) -> bytes:
    """Sorted-key compact JSON of the credential without its proof."""
    unsigned = {k: v for k, v in document.items() if k != "proof"}
    return json.dumps(unsigned, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def credential_digest(document: dict) -> bytes:
    return keccak(canonical_bytes(document))


def new_salt() -> str:
    return "0x" + secrets.token_hex(32)


def commitment(document: dict, salt: str) -> str:
    salt_bytes = bytes.fromhex(salt.removeprefix("0x"))
    if len(salt_bytes) != 32:
        raise ValueError("salt must be 32 bytes")
    return "0x" + keccak(salt_bytes + credential_digest(document)).hex()


def build_credential(
    *,
    issuer: str,
    subject_did: str,
    competencies: list[dict],
    alignments: list[dict],
    evaluation: dict,
    registry: dict,
    issued_at: datetime | None = None,
) -> dict:
    issued_at = issued_at or datetime.now(UTC)
    return {
        "@context": [VC_CONTEXT, TUNISKILL_CONTEXT],
        "id": f"urn:uuid:{uuid.uuid4()}",
        "type": ["VerifiableCredential", CREDENTIAL_TYPE],
        "issuer": {"id": issuer, "name": "TuniSkill-DID demonstration issuer"},
        "validFrom": issued_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "credentialSubject": {
            "id": subject_did,
            "competencies": [
                {
                    "code": c["code"],
                    "name": c["name"],
                    "level": c["level"],
                    "score": c["score"],
                }
                for c in competencies
                if c["level"] >= 1
            ],
            "jobAlignment": [
                {
                    "profile": a["job_profile"],
                    "market": a["market"],
                    "alignmentScore": a["alignment_score"],
                }
                for a in alignments[:3]
            ],
            "evaluation": evaluation,
        },
        "credentialSchema": {"id": SCHEMA_URL, "type": "JsonSchema"},
        "credentialStatus": {
            "id": f"eip155:{registry['chain_id']}:{registry['address']}",
            "type": "TuniSkillCommitmentRegistry2026",
            "chainId": registry["chain_id"],
            "registry": registry["address"],
        },
    }


def sign_credential(document: dict, private_key: str) -> dict:
    account = Account.from_key(private_key)
    expected = did_to_address(document["issuer"]["id"])
    if account.address.lower() != expected.lower():
        raise ValueError("signing key does not control the issuer DID")
    signature = Account.sign_message(
        encode_defunct(primitive=credential_digest(document)), private_key
    ).signature
    signed = dict(document)
    signed["proof"] = {
        "type": PROOF_TYPE,
        "created": document["validFrom"],
        "verificationMethod": f"{document['issuer']['id']}#blockchainAccountId",
        "proofPurpose": "assertionMethod",
        "proofValue": "0x" + signature.hex().removeprefix("0x"),
    }
    return signed


def recover_signer(document: dict) -> str:
    return Account.recover_message(
        encode_defunct(primitive=credential_digest(document)),
        signature=document["proof"]["proofValue"],
    )


def validate_structure(document: dict) -> list[str]:
    """Structural checks against the VC Data Model 2.0 shape used by TuniSkill."""
    errors: list[str] = []
    ctx = document.get("@context")
    if not isinstance(ctx, list) or not ctx or ctx[0] != VC_CONTEXT:
        errors.append("@context must be a list starting with the VC 2.0 context")
    types = document.get("type", [])
    if "VerifiableCredential" not in types or CREDENTIAL_TYPE not in types:
        errors.append("type must include VerifiableCredential and " + CREDENTIAL_TYPE)
    if not str(document.get("id", "")).startswith("urn:uuid:"):
        errors.append("id must be a urn:uuid")
    issuer = document.get("issuer", {})
    if not isinstance(issuer, dict) or not DID_PKH.match(str(issuer.get("id", ""))):
        errors.append("issuer.id must be a did:pkh:eip155 DID")
    if not ISO_DT.match(str(document.get("validFrom", ""))):
        errors.append("validFrom must be an ISO-8601 UTC timestamp")
    subject = document.get("credentialSubject", {})
    if not DID_TUNISKILL.match(str(subject.get("id", ""))):
        errors.append("credentialSubject.id must be a did:tuniskill DID")
    if not isinstance(subject.get("competencies"), list):
        errors.append("credentialSubject.competencies must be a list")
    status = document.get("credentialStatus", {})
    if status.get("type") != "TuniSkillCommitmentRegistry2026":
        errors.append("credentialStatus must reference the commitment registry")
    proof = document.get("proof")
    if proof is not None and (
        proof.get("type") != PROOF_TYPE or proof.get("proofPurpose") != "assertionMethod"
    ):
        errors.append("unsupported proof")
    forbidden = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
    if forbidden.search(json.dumps(document.get("credentialSubject", {}))):
        errors.append("credentialSubject must not contain e-mail addresses")
    return errors


def verify_offchain(document: dict, salt: str) -> dict:
    """Checks that need no chain: structure, signature, commitment recomputation."""
    errors = validate_structure(document)
    signature_valid = False
    signer = None
    if "proof" not in document:
        errors.append("missing proof")
    else:
        try:
            signer = recover_signer(document)
            signature_valid = signer.lower() == did_to_address(document["issuer"]["id"]).lower()
        except Exception as exc:  # noqa: BLE001 - malformed proofs are reported, not raised
            errors.append(f"invalid signature: {type(exc).__name__}")
    try:
        computed = commitment(document, salt)
    except ValueError as exc:
        computed = None
        errors.append(str(exc))
    if signer and not signature_valid:
        errors.append("signature does not match issuer DID")
    return {
        "structure_valid": not validate_structure(document),
        "signature_valid": signature_valid,
        "signer": signer,
        "commitment": computed,
        "errors": errors,
    }
