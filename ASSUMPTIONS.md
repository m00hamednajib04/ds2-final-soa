# ASSUMPTIONS — TuniSkill-DID (Track 06)

The assignment leaves several details open. Each row records the gap and the decision taken.
Where a decision weakens a requirement, the limitation is stated explicitly.

## Repository state at start

* `C:\Users\Bilel\DS2_TUNISKILL` was empty (no files, not a git repository).
* A separate, skeletal earlier attempt exists at `C:\Users\Bilel\tuniskill-did` (no commits,
  placeholder services). It was **not** reused or modified. Its running containers occupy host
  ports 5432, 8000 and 8545, so this project publishes on **5433 / 8001 / 8546** instead.

## Decisions

| # | Ambiguity | Decision | Limitation / consequence |
|---|-----------|----------|--------------------------|
| A1 | Repository submission | Public Git URL (`https://` only, allow-listed hosts configurable) **or** ZIP upload (≤ 10 MB) | Private repos and SSH URLs unsupported |
| A2 | Git provider | Generic Git URL fetched with `git clone --depth 1` by the backend worker (argv list, no shell, hooks disabled, timeout). No GitHub OAuth | Rate limits of public hosts apply |
| A3 | Job-market dataset | Versioned local JSON (`data/job_profiles.json`, v1.0.0): 8 **synthetic, representative** EU and Tunisian profiles, competency names inspired by ESCO / e-CF categories | **Not** labour-market statistics; weights and levels are expert estimates for demonstration |
| A4 | Competency scoring | Deterministic weighted evidence scoring (signals ∈ [0,1] × weights), documented in `docs/evaluation-methodology.md` | Static evidence shows *presence* of practice, not mastery |
| A5 | AST auditing | Python `ast` module: syntax, structure, imports, McCabe-style cyclomatic complexity, function length, typing/docstring coverage | Python only; dynamic behaviour not analysed |
| A6 | Security checks | Own deterministic AST rules modelled on Bandit rule families (IDs `TSK-S1xx`) | **A scanner never proves code is secure**; false negatives are expected and measured |
| A7 | Oral defense | LLM-generated questions (Groq or Ollama) with a deterministic template fallback; every question is tagged `LLM` or `FALLBACK` | Fallback questions are less varied |
| A8 | Credential format | JSON-LD shape of the **W3C VC Data Model 2.0** (`@context`, `type`, `issuer`, `validFrom`, `credentialSubject`, `credentialStatus`), validated structurally by our own checks | Proof is a **custom demonstration proof** (`TuniSkillEip191Signature2026`, secp256k1/EIP-191 over sorted-key JSON). It is **not** a W3C Data Integrity cryptosuite; we do **not** claim interoperability with third-party VC verifiers |
| A9 | DID method | Issuer: `did:pkh:eip155:31337:<address>` (CAIP-10 account of the Anvil issuer key). Subject: `did:tuniskill:<random 128-bit id>` — a **local demonstration method**, resolvable only by this platform (`/api/v1/did/<did>/`) | No universal-resolver support |
| A10 | Blockchain | Local Foundry Anvil (chain id 31337), contract `SkillCredentialRegistry` | Not a public network; keys are Anvil's well-known dev keys |
| A11 | Privacy | On-chain: only `bytes32` salted commitment, `bytes32` schema hash, issuer address, timestamp, revoked flag | A hash commitment is **not a zero-knowledge proof**; holder must reveal the VC + salt to a verifier |
| A12 | LLM | `LLM_PROVIDER=none|groq|ollama`; `none` is the default and fully functional | — |
| A13 | Code execution | Dedicated evaluator container (non-root, read-only rootfs, no capabilities, internal-only network, CPU/mem/pids limits) + per-run `setrlimit` sandbox subprocess | Student tests share the evaluator container's kernel and uid; see Known Gaps in `AGENTS.md` |
| A14 | Student test execution | Only stdlib + `pytest` are available to student tests; no dependency installation (no network) | Repos needing third-party packages report import errors as test errors |
| A15 | Dashboard | Streamlit + Plotly; Tunisian map uses Plotly `scatter_geo` with governorate centroids (no Folium) | Map is contextual only — it never represents student location |
| A16 | Live updates | Server-Sent Events from Django (ASGI/Daphne), backed by persisted trace events | Polling-backed SSE (1 s), not push from a broker |
| A17 | Async work | A database-backed worker process (`manage.py run_workflow_worker`) instead of Celery/Redis | Single worker by default; `SELECT … FOR UPDATE SKIP LOCKED` allows more |
| A18 | Human approval | REVIEWER role approves/rejects issuance; LangGraph `interrupt()` pauses the persisted thread | — |
| A19 | Roles allowed to self-register | STUDENT and EMPLOYER via API; REVIEWER and AGENT_SERVICE created by `manage.py create_service_users` / admin | — |
| A20 | n8n | Optional outbound webhook (`N8N_WEBHOOK_URL`) on `evaluation.completed` and `credential.issued`, ids only; n8n container behind compose profile `n8n` | Not part of agent reasoning |
| A21 | ML component | IsolationForest anomaly detector over 10 evaluation metrics, trained on a seeded synthetic labelled dataset; P/R/F1 reported on a held-out split. Security analyzer also scored with P/R/F1 against a labelled snippet corpus | Synthetic data; metrics describe behaviour on that corpus only |
| A22 | Type checking | Not configured (Ruff lint + tests are the quality gates) | Recorded in DECISIONS D13 |
