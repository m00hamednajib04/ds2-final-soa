import os

import pytest
from eth_account import Account

from skills import vc

KEY = "0x" + "11" * 32
ADDR = Account.from_key(KEY).address


def _draft():
    return vc.build_credential(
        issuer=vc.issuer_did(ADDR, 31337),
        subject_did="did:tuniskill:" + "b" * 32,
        competencies=[{"code": "PY_CORE", "name": "Python", "level": 3, "score": 61.5}],
        alignments=[
            {"job_profile": "TN-X", "market": "TN", "alignment_score": 70.0},
        ],
        evaluation={"reportDigest": "0" * 64},
        registry={"chain_id": 31337, "address": "0x" + "ab" * 20},
    )


def test_structure_follows_vc_data_model_2():
    doc = vc.sign_credential(_draft(), KEY)
    assert vc.validate_structure(doc) == []
    assert doc["@context"][0] == "https://www.w3.org/ns/credentials/v2"
    assert doc["proof"]["verificationMethod"].endswith("#blockchainAccountId")


def test_signature_roundtrip_and_tamper_detection():
    doc = vc.sign_credential(_draft(), KEY)
    salt = vc.new_salt()
    ok = vc.verify_offchain(doc, salt)
    assert ok["signature_valid"] and ok["commitment"] == vc.commitment(doc, salt)
    doc["credentialSubject"]["competencies"][0]["level"] = 5
    assert not vc.verify_offchain(doc, salt)["signature_valid"]


def test_commitment_depends_on_salt_and_content():
    doc = _draft()
    s1, s2 = vc.new_salt(), vc.new_salt()
    assert vc.commitment(doc, s1) != vc.commitment(doc, s2)
    assert vc.commitment(doc, s1) == vc.commitment(dict(reversed(list(doc.items()))), s1)
    with pytest.raises(ValueError):
        vc.commitment(doc, "0x1234")


def test_wrong_key_cannot_sign_for_issuer():
    with pytest.raises(ValueError):
        vc.sign_credential(_draft(), "0x" + "22" * 32)


def test_structure_errors_and_pii_guard():
    doc = _draft()
    doc["credentialSubject"]["note"] = "contact amira@example.com"
    doc["issuer"] = {"id": "did:web:example.com"}
    errors = vc.validate_structure(doc)
    assert any("e-mail" in e for e in errors) and any("issuer" in e for e in errors)


def test_did_document():
    did = vc.issuer_did(ADDR, 31337)
    document = vc.did_document(did)
    assert document["id"] == did
    assert document["verificationMethod"][0]["blockchainAccountId"] == f"eip155:31337:{ADDR}"
    assert os.environ  # env loaded by root conftest
