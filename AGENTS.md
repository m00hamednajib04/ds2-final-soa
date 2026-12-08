# AGENTS.md — TuniSkill-DID (Track 06)

## 1. Purpose
TuniSkill-DID audits student Python repositories (isolated AST + security analysis + sandboxed tests),
maps the evidence to industry competencies, compares it with Tunisian and European job profiles,
generates Socratic oral-defense questions and — after human approval — issues a W3C-VC-shaped
micro-credential whose salted commitment is anchored on a local Anvil chain.

## 2. Scope
DO NOT IMPLEMENT OTHER TRACKS. Every feature, model, endpoint, skill, workflow and UI component must belong exclusively to TuniSkill-DID Track 06.

## 3. Architecture overview
```
Streamlit dashboard ──REST/SSE──▶ Django 6 (Daphne ASGI: REST, GraphQL, SSE) ──▶ PostgreSQL
                                        ▲ ORM
                           workflow worker (LangGraph StateGraph, Postgres checkpointer)
                                        │ MCP (streamable HTTP)
                                SkillGraphMCP server (3 skills)
                         gRPC │                        │ JSON-RPC (web3.py)
             evaluator container (internal net)     Anvil + SkillCredentialRegistry.sol
```
See `docs/architecture.md` for the full description.

## 4. Folder map
| Path | Content |
|------|---------|
| `backend/` | Django project `config` and apps `accounts`, `competencies`, `submissions`, `workflows`, `credentials`, `api` |
| `evaluator/` | gRPC evaluation worker: safe archive loader, AST analyzer, security analyzer, sandbox, test runner (stdlib + grpc only) |
| `protos/` | `evaluation.proto` (proto3 contract) |
| `skills/` | `PythonASTArchitectureAuditorSkill`, `JobMarketSkillGapAnalyzerSkill`, `W3CVerifiableCredentialMinterSkill`, competency engine, VC/DID helpers, anomaly detector |
| `mcp_server/` | SkillGraphMCP (FastMCP) resources and tools |
| `agent/` | LangGraph state, nodes, routing, graph, LLM providers, MCP client |
| `blockchain/` | Solidity contract, Foundry tests, compiled artifact, web3 client |
| `dashboard/` | Streamlit app (`app.py`), API/SSE client (`api.py`), Plotly figures (`charts.py`) |
| `data/` | Versioned competency taxonomy, job profiles, governorates, labelled ML/security fixtures |
| `scripts/` | `generate_proto.py`, `build_contract.py`, `deploy_contract.py`, `demo_flow.py`, `seed_demo.py`, `verify_credential.py`, `inspect_onchain.py`, `evaluate_models.py`, `generate_anomaly_dataset.py` |
| `tests/fixtures/` | fixture repositories `good_library`, `vulnerable_app` (integration tests live next to each component and in `backend/workflows/tests/test_worker_e2e.py`) |
| `docs/` | architecture, API, protocol comparison, methodology, taxonomy, credential model, security, demo, UML (Mermaid `.mmd`), evidence matrix, handoff report |
| `docker/` | `app.Dockerfile` (backend/worker/MCP/dashboard/deployer), `evaluator.Dockerfile` |
| `reports/` | `ml_metrics.json`, `evidence/` (verification outputs) |

## 5. Naming conventions
* Python modules/functions `snake_case`, classes `PascalCase`, constants `UPPER_CASE`.
* Skill classes end with `Skill`; MCP tools are verbs (`audit_repository`); resources use `skillgraph://`.
* Security rule IDs `TSK-S1xx`, architecture rules `TSK-A2xx`, testing rules `TSK-T3xx`.
* Competency codes `UPPER_SNAKE` (e.g. `PY_CORE`), job profiles `<MARKET>-<SLUG>` (e.g. `TN-DJANGO-DEV`).

## 6. Coding conventions
* Ruff (`line-length 100`) for lint + format. Pydantic models at every service boundary.
* No business logic in views: views call services in `<app>/services.py`.
* Evaluator code imports only stdlib, `grpc`, `google.protobuf`.
* Never log secrets, emails or salts.

## 7. Commands
| Purpose | Command |
|---------|---------|
| Install | `uv sync --locked` |
| Env | `cp .env.example .env` (PowerShell: `Copy-Item .env.example .env`) |
| Database | `docker compose up -d db` |
| Migrate + datasets + service users | `uv run python backend/manage.py migrate` · `load_competency_dataset` · `create_service_users` |
| Dev API | `uv run python backend/manage.py runserver 8001` |
| Worker | `uv run python backend/manage.py run_workflow_worker` (`--once` drains the queue) |
| MCP server | `uv run python -m mcp_server.server --transport streamable-http` |
| Evaluator for host dev/tests | `docker compose --profile dev up -d evaluator-dev` (127.0.0.1:50052) |
| Dashboard | `uv run streamlit run dashboard/app.py --server.port 8502` |
| Tests | `uv run pytest` (needs `db`, `anvil`, `evaluator-dev`; `uv run pytest -m "not integration"` for unit only) |
| Sandbox tests (in the hardened container) | `docker compose run --rm --no-deps evaluator python -m pytest evaluator/tests -p no:cacheprovider` |
| Lint | `uv run ruff check . && uv run ruff format --check .` |
| Build / generation checks | `uv run python scripts/generate_proto.py --check && uv run python scripts/build_contract.py --check` |
| Contract build + Foundry tests | `uv run python scripts/build_contract.py` (Foundry in Docker) |
| Contract deploy (host) | `uv run python scripts/deploy_contract.py` |
| ML metrics | `uv run python scripts/evaluate_models.py` → `reports/ml_metrics.json` |
| Full stack | `docker compose up -d --build --wait` · logs `docker compose logs -f backend worker mcp evaluator` · stop `docker compose down` · reset `docker compose down -v` |
| Optional n8n | `docker compose --profile n8n up -d n8n` |
| Demo | `uv run python scripts/demo_flow.py` · `uv run python scripts/seed_demo.py` |
| Full verification (wipes volumes) | `bash scripts/collect_evidence.sh` → `reports/evidence/*.txt` (`make evidence`) |

The `Makefile` wraps all of the above (`make help`).

## 8. Definition of Done
A requirement is DONE only with evidence produced in the current verification session
(test output, RPC output, transaction receipt, …). See `docs/requirement-evidence.md`.

## 9. Security requirements
* Never execute student code inside Django, the worker or the MCP server.
* The evaluator container: non-root, read-only rootfs, `cap_drop: ALL`, `no-new-privileges`,
  internal network only, CPU/memory/pids limits, no secrets in its environment.
* Archives: ≤ 10 MB compressed, ≤ 50 MB uncompressed, ≤ 2000 files, no symlinks, no absolute or `..` paths.
* No shell commands built from user input (`subprocess` with argv lists, `shell=False`).
* No PII on-chain. Salts are only returned to the credential holder.
* JWT required for every non-public endpoint; role checks enforced server-side.

## 10. Known Gaps

Each gap: what is missing · why · impact · what completing it needs.

| # | Gap | Why | Impact | To complete |
|---|-----|-----|--------|-------------|
| G1 | Credential proof is a custom `TuniSkillEip191Signature2026`, not a W3C Data Integrity cryptosuite; no JSON-LD expansion/canonicalisation | Data Integrity suites need RDF canonicalisation libraries; EIP-191 reuses `eth_account` and ties the signature to the on-chain issuer | Third-party VC verifiers cannot verify the proof; **no W3C interoperability is claimed** | Implement `ecdsa-rdfc-2019` or `eddsa-jcs-2022` with a JSON-LD library and validate against the W3C VC test suite |
| G2 | `did:tuniskill` subject DIDs are a local demonstration method | No registry or resolver exists for it | Resolvable only by this platform | Use `did:key` or `did:web` for subjects, holder-bound keys |
| G3 | Commitments are salted hashes, not zero-knowledge proofs; no selective disclosure | Out of scope for the assignment's time budget | Holder must reveal the whole credential and salt to verify | SD-JWT VC or BBS+ signatures |
| G4 | Concurrent student test runs share the evaluator uid inside one container; no custom seccomp/AppArmor profile | One long-lived evaluator container keeps the stack simple | A malicious test could interfere with another evaluation running at the same moment in that container | One disposable container (or gVisor/Firecracker microVM) per job; custom seccomp profile |
| G5 | Student tests run with stdlib + pytest only (no dependency installation) | The evaluator has no network by design | Repositories needing third-party packages report import errors as test errors | Pre-built dependency wheelhouse or an offline package mirror on `eval_net` |
| G6 | Analysis covers Python only; security rules are pattern-based | Track scope and determinism | Measured false negatives (recall 0.88 on the 38-case corpus: aliased imports, `getattr` indirection, SQL built in helpers); **no claim that analysed code is secure** | Data-flow/taint analysis, more rules, larger labelled corpus |
| G7 | Job profiles and the anomaly dataset are synthetic | No licensed labour-market data was available | Alignment percentages and P/R/F1 values are illustrative, **not labour-market statistics or real-world performance** | Import ESCO/EURES or national (ANETI/INS) data with provenance; collect labelled real evaluations |
| G8 | Revocation exists in the contract and `RegistryClient.revoke` but has no REST/MCP/dashboard action, and the DB status is not synchronised | Not required for the demo scenario | Revoking needs a Python call; `VerifiableCredential.status` stays `ISSUED` although verification correctly reports revoked | REVIEWER revoke endpoint + MCP tool, update DB status from `CredentialRevoked` events |
| G9 | LLM integration (Groq/Ollama) is tested with recorded/mocked HTTP responses (`httpx.MockTransport`); no live provider call was made in the verification session (no API key) | Keys are optional by design | Live LLM output quality is unverified; the deterministic fallback is what the demo shows | Run the demo with `LLM_PROVIDER=groq` and a key, review questions |
| G10 | n8n: only the outbound webhook is implemented and tested (against a mock HTTP endpoint); no n8n workflow is shipped | n8n is optional boundary automation | Receiving events requires creating a Webhook node manually | Export a sample n8n workflow JSON and test it in compose |
| G11 | SSE is backed by 1 s polling of persisted trace events | No broker (Redis) by decision D3/D6 | Up to ~1 s latency; one DB query per second per open stream | PostgreSQL `LISTEN/NOTIFY` or Channels with a Redis layer |
| G12 | One worker process by default; evaluation timeout 180 s | Demo scale | Submissions queue behind a long evaluation | Run several `worker` replicas (claiming already uses `SKIP LOCKED`) |
| G13 | On Windows/macOS hosts the sandbox cannot run outside Docker | `setrlimit` and the hardening are Linux features | Host-side test runs skip the 10 sandbox tests; they run in the evaluator container instead | — (by design; CI on Linux) |
| G14 | No static type checker | Time budget spent on behavioural tests (D13) | Type errors are caught only by tests and pydantic at boundaries | Add mypy/pyright to the lint gate |
| G15 | Dashboard UI flows are verified manually in a browser; automated dashboard tests cover the API client, SSE parser, figures and a smoke render (`AppTest`) only | Streamlit end-to-end automation would need a browser driver | Regressions in page layout are not caught automatically | Playwright tests against the compose stack |
| G16 | The SSE endpoint accepts the JWT as `?token=` (EventSource cannot send headers) | Browser API limitation | Tokens may appear in proxy/server access logs | Short-lived stream tickets or cookie auth for SSE |
| G17 | Django admin static files are not served under Daphne in compose (`DEBUG=0`) | Admin is not part of the product flows | `/admin/` renders unstyled | Add WhiteNoise or a static file server |
| G18 | Private Git repositories and SSH URLs are not supported | No OAuth/credential handling by design (A1/A2) | Students must upload a ZIP for private code | Provider OAuth or deploy keys |
| G19 | The governorate map loads plotly.js and the geo base map from the Plotly CDN | Streamlit's bundled plotly ignores geo zoom (D16) | Map is blank offline | Bundle plotly.js / topojson locally |
