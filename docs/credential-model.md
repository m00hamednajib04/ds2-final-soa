# Credential model and lifecycle

## 1. What is issued

A JSON credential **shaped like the W3C Verifiable Credentials Data Model 2.0** (`@context`, `id`,
`type`, `issuer`, `validFrom`, `credentialSubject`, `credentialSchema`, `credentialStatus`,
`proof`). Real example from the demo run (competency list shortened):

```json
{
  "@context": ["https://www.w3.org/ns/credentials/v2",
               {"@protected": true, "competencies": "https://tuniskill.local/vocab#competencies", "…": "…"}],
  "id": "urn:uuid:d6142593-957c-4cef-adf7-b4ef4284bc9a",
  "type": ["VerifiableCredential", "TuniSkillCompetencyCredential"],
  "issuer": {"id": "did:pkh:eip155:31337:0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266",
             "name": "TuniSkill-DID demonstration issuer"},
  "validFrom": "2026-12-05T18:01:32Z",
  "credentialSchema": {"id": "https://tuniskill.local/schemas/competency-credential-v1.json", "type": "JsonSchema"},
  "credentialStatus": {"id": "eip155:31337:0x5FbDB2315678afecb367f032d93F642f64180aa3",
                       "type": "TuniSkillCommitmentRegistry2026", "chainId": 31337,
                       "registry": "0x5FbDB2315678afecb367f032d93F642f64180aa3"},
  "credentialSubject": {
    "id": "did:tuniskill:f752ee5204f94911cb66ce66ebea1300",
    "evaluation": {"reportDigest": "dfc00f99…", "testsPassed": 4, "analyzerVersion": "1.0.0",
                   "taxonomyVersion": "1.0.0", "jobDatasetVersion": "1.0.0"},
    "competencies": [{"code": "PY_CORE", "name": "Python programming", "level": 4, "score": 76.26}],
    "jobAlignment": [{"profile": "EU-GRAD-SWE", "market": "EU", "alignmentScore": 100.0}]
  },
  "proof": {"type": "TuniSkillEip191Signature2026", "created": "2026-12-05T18:01:32Z",
            "proofPurpose": "assertionMethod",
            "verificationMethod": "did:pkh:eip155:31337:0xf39F…2266#blockchainAccountId",
            "proofValue": "0x38c5…741c"}
}
```

The subject contains **no name, email, university or source code**; `validate_structure` rejects a
subject containing an e-mail address.

## 2. Identifiers (DID strategy)

| Role | DID | Status |
|------|-----|--------|
| Issuer | `did:pkh:eip155:31337:<address>` — CAIP-10 blockchain account of the issuer key | Existing DID method (did:pkh). Resolved locally (`GET /api/v1/did/{did}/`, MCP resource `skillgraph://issuer/did-document`) to a DID document with an `EcdsaSecp256k1RecoveryMethod2020` verification method. |
| Subject | `did:tuniskill:<128-bit random hex>` generated at student registration | **Local demonstration method**, not registered with W3C, resolvable only by this platform, intentionally pseudonymous (no personal data resolvable). |

Using one key for the issuer DID, the VC signature and the on-chain `anchor` transaction ties the
three together: the verifier checks that the recovered signer equals the address in the issuer DID
and equals the on-chain record's issuer.

## 3. Proof

`TuniSkillEip191Signature2026`: secp256k1 signature (EIP-191 `personal_sign`) over
`keccak256(compact JSON of the credential without proof, keys sorted)`.

* It is a **custom demonstration proof**, not a W3C Data Integrity cryptosuite
  (`ecdsa-rdfc-2019`, `eddsa-rdfc-2022`) and no JSON-LD canonicalisation is performed.
  **We do not claim W3C interoperability**: third-party VC verifiers will not understand this
  proof type. The structure is validated by our own checks (`skills/vc.py::validate_structure`).

## 4. Commitment and what goes on-chain

```
salt        = 32 random bytes (secrets.token_hex(32))
content     = keccak256(canonical credential without proof)
commitment  = keccak256(salt ‖ content)
schemaHash  = keccak256("TuniSkillCompetencyCredential/v1")
```

`SkillCredentialRegistry.anchor(commitment, schemaHash)` stores
`Record{issuer, issuedAt (uint64), revoked, schemaHash}` keyed by `commitment`:

| On-chain | Never on-chain |
|----------|----------------|
| 32-byte commitment, 32-byte schema hash, issuer address, block timestamp, revoked flag; events `CredentialAnchored(commitment, issuer, schemaHash)`, `CredentialRevoked` | student name, e-mail, DID, username, university, source code, findings, scores, assessment details, authentication data |

Evidence: `test_issue_anchor_and_verify_on_chain` asserts the calldata is exactly
`selector + commitment + schemaHash` (4 + 32 + 32 bytes) and does not contain the subject DID;
`scripts/inspect_onchain.py` decodes a live transaction and its logs and searches them for the
subject DID and competency names.

Why salted: credentials have low entropy (a handful of levels); without the salt an observer could
enumerate candidate credentials and test them against public commitments.

**A hash commitment is not a zero-knowledge proof.** To verify, the holder reveals the full
credential and the salt to the verifier; nothing can be proven selectively.

## 5. Contract (`blockchain/contracts/SkillCredentialRegistry.sol`)

| Function | Rules |
|----------|-------|
| `anchor(bytes32 commitment, bytes32 schemaHash)` | caller must be an allowed issuer; zero commitment rejected; **duplicate commitment rejected** (`AlreadyAnchored`) |
| `revoke(bytes32 commitment)` | issuer of that record or owner; unknown or already revoked rejected |
| `verify(bytes32 commitment) view` | returns `exists, issuer, issuedAt, revoked, schemaHash` |
| `setIssuer(address, bool)` | owner only |

10 Foundry tests (`blockchain/test/SkillCredentialRegistry.t.sol`): owner/issuer setup, anchor and verify, unknown commitment, duplicate and zero commitment rejected, non-issuer rejected, owner authorises issuers, non-owner cannot, revocation, stranger cannot revoke.

## 6. Lifecycle

1. **Evaluation** produces measured evidence (findings, tests, competency levels, alignments).
2. **Eligibility** (`prepare_verifiable_credential`): no syntax errors, no HIGH security finding,
   tests PASSED with ≥ 1 test, ≥ 3 competencies at level ≥ 2. Returns an unsigned draft.
3. **Human approval**: the LangGraph thread pauses (`interrupt`); a REVIEWER approves or rejects
   after the oral defense. `issue_verifiable_credential` refuses anything but `APPROVE`.
4. **Issuance**: sign → salt → commitment → `anchor` transaction → receipt (tx hash, block, gas,
   status) persisted as `BlockchainReceipt`; credential document and salt persisted as
   `VerifiableCredential`.
5. **Holding**: the student downloads `{credential, salt}` from the dashboard; the salt is
   returned only to the holder (`HolderCredentialSerializer`).
6. **Verification** (anyone, three equivalent paths):
   * `POST /api/v1/credentials/verify/` (public, no account),
   * GraphQL `credentialVerification(credentialId)` (stored credentials),
   * `python scripts/verify_credential.py package.json --rpc http://localhost:8546` — **does not use
     the TuniSkill server at all**, only the chain.

   Steps: structure check → recover signer and compare with issuer DID → recompute commitment
   with the salt → `verify(commitment)` on-chain → exists, not revoked, on-chain issuer = signer.
   Any change to the document or a wrong salt yields a different commitment → "not found".
7. **Revocation**: `RegistryClient.revoke` (issuer/owner); verification then reports
   `credential has been revoked` (tested in `test_tampering_wrong_salt_and_revocation_detected`).
   No REST endpoint exposes revocation yet (Known Gap).
