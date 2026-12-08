# TuniSkill-DID — Track 06

**Team (3ème BIS — ISG Tunis):** Mohamed Najib Chabbouh · Emna Bchir · Moemen Riahi · Bilel Naili

University-to-industry **skills-mismatch auditor** and **verifiable micro-credential** platform
(DS2 2026–2027, Track 06 only).

A student submits a Python repository. An isolated evaluator analyses it (AST, security patterns,
complexity, sandboxed tests) over gRPC; a LangGraph agent maps the evidence to a competency
taxonomy through the custom **SkillGraphMCP** server, compares it with Tunisian and European job
profiles, generates Socratic oral-defense questions and — after a human reviewer approves — issues
a W3C-VC-shaped credential whose **salted commitment** is anchored on a local Anvil chain. Students
and employers use a Streamlit dashboard with live progress (SSE).

> Scope rule (from [AGENTS.md](AGENTS.md)): DO NOT IMPLEMENT OTHER TRACKS. Every feature, model,
> endpoint, skill, workflow and UI component must belong exclusively to TuniSkill-DID Track 06.

## Architecture

```
Streamlit dashboard ──REST / SSE──▶ Django 6 on Daphne (REST · GraphQL · SSE) ──▶ PostgreSQL
                                                                       ▲   (domain + LangGraph checkpoints)
                                   workflow worker (LangGraph StateGraph) ┘
                                          │ MCP (streamable HTTP)
                                   SkillGraphMCP (3 skills) ── JSON-RPC ──▶ Anvil · SkillCredentialRegistry
                                          │ gRPC (proto3), internal network only
                                   evaluator container (non-root, read-only, no network, rlimits)
```

Details: [docs/architecture.md](docs/architecture.md) · diagrams
[architecture.mmd](docs/architecture.mmd), [uml-class.mmd](docs/uml-class.mmd),
[uml-sequence.mmd](docs/uml-sequence.mmd) · [protocol comparison](docs/protocol-comparison.md).

## Prerequisites

* Docker Desktop / Docker Engine with Compose v2 (all services, Foundry, sandbox tests)
* [uv](https://docs.astral.sh/uv/) ≥ 0.11 and Python 3.12 or 3.13 (host tooling, tests, scripts)
* git (Git-URL submissions in host development)
* Free host ports: 5433 (PostgreSQL), 8546 (Anvil), 8001 (API), 8502 (dashboard),
  127.0.0.1:8765 (MCP), 127.0.0.1:50052 (dev evaluator)

## Quick start (Docker, everything)

```powershell
git clone <this repository>; cd DS2_TUNISKILL
Copy-Item .env.example .env          # bash: cp .env.example .env
docker compose up -d --build --wait   # db, anvil, deployer, evaluator, mcp, backend, worker, dashboard
uv sync --locked
uv run python scripts/demo_flow.py    # full scripted demo through the public API
uv run python scripts/seed_demo.py    # demo accounts for the dashboard
```

* Dashboard: http://localhost:8502 — `demo-student`, `demo-employer` (password
  `TuniSkill-Demo-2026!`), `reviewer` (`reviewer-demo-pass`)
* API docs (OpenAPI): http://localhost:8001/api/docs/ · GraphQL: http://localhost:8001/graphql/
* Startup order is enforced by health checks: `db` + `anvil` → `deployer` (contract) →
  `evaluator` → `mcp` → `backend` (migrate, load datasets, create reviewer/agent users) → `worker`,
  `dashboard`.

Full walk-through: [docs/demo.md](docs/demo.md).

## Environment

All variables are documented in [.env.example](.env.example). Compose sets container-internal
values itself (service hostnames); `.env` is for host-side development and scripts.

| Variable | Default | Purpose |
|----------|---------|---------|
| `DJANGO_SECRET_KEY` | dev value | Django + JWT signing (required when `DJANGO_DEBUG=0`) |
| `DATABASE_URL` | `postgresql://tuniskill:tuniskill@localhost:5433/tuniskill` | PostgreSQL |
| `ANVIL_RPC_URL`, `ISSUER_PRIVATE_KEY`, `CONTRACT_DEPLOYMENT_FILE` | local Anvil, public dev key #0 | Chain access (dev key — never use on a real network) |
| `MCP_SERVER_URL` | `http://localhost:8765/mcp` | SkillGraphMCP endpoint used by the worker |
| `EVALUATOR_GRPC_TARGET` / `EVALUATOR_TEST_TARGET` | `localhost:50051` / `localhost:50052` | Evaluator for MCP / host integration tests |
| `LLM_PROVIDER` | `none` | `groq` (+`GROQ_API_KEY`) or `ollama` (+`OLLAMA_BASE_URL`); `none` = deterministic fallback |
| `GIT_ALLOWED_HOSTS` | github.com, gitlab.com, bitbucket.org, codeberg.org | Allowed Git hosts |
| `REVIEWER_PASSWORD`, `AGENT_SERVICE_PASSWORD`, `DEMO_PASSWORD` | demo values | Seeded accounts |
| `N8N_WEBHOOK_URL` | empty | Optional boundary webhook |

## Local development (host processes)

```powershell
uv sync --locked
Copy-Item .env.example .env
docker compose --profile dev up -d --wait db anvil evaluator-dev
uv run python scripts/deploy_contract.py                    # writes blockchain/deployments/local.json
uv run python backend/manage.py migrate
uv run python backend/manage.py load_competency_dataset
uv run python backend/manage.py create_service_users        # reviewer / agent-service
uv run python backend/manage.py runserver 8001              # API (compose runs it under Daphne/ASGI)
uv run python -m mcp_server.server --transport streamable-http   # MCP on 127.0.0.1:8765
$env:EVALUATOR_GRPC_TARGET="localhost:50052"                # MCP → containerised evaluator
uv run python backend/manage.py run_workflow_worker         # LangGraph worker
uv run streamlit run dashboard/app.py --server.port 8502    # dashboard
```

On Windows/macOS the sandbox cannot run on the host (it needs Linux `setrlimit`), which is why the
MCP server should point at the `evaluator-dev` container (port 50052).

## Tests, lint, build checks

```powershell
docker compose --profile dev up -d --wait db anvil evaluator-dev   # real services for integration tests
uv run pytest                                  # 164 passed, 10 skipped on a Windows host (sandbox tests)
docker compose run --rm --no-deps evaluator python -m pytest evaluator/tests -p no:cacheprovider
                                               # evaluator suite incl. the 10 sandbox isolation tests, in the hardened container
uv run ruff check . ; uv run ruff format --check .
uv run python scripts/generate_proto.py --check     # gRPC stubs up to date
uv run python scripts/build_contract.py --check     # contract artifact up to date
uv run python scripts/build_contract.py             # forge build + 10 Foundry tests (Docker)
uv run python scripts/evaluate_models.py            # recompute reports/ml_metrics.json
```

Integration tests use **real** services (PostgreSQL, Anvil, the containerised evaluator, the MCP
protocol); they skip with an explicit reason when a service is unreachable. No type checker is
configured (DECISIONS D13). `make help` lists Makefile shortcuts for POSIX shells.

## API overview

| Interface | Entry point | Docs |
|-----------|-------------|------|
| REST | `/api/v1/…` (auth, submissions, reports, feedback, executions, approval, credentials, verify, DID, talent, system) | [docs/api.md](docs/api.md), `/api/docs/` |
| GraphQL | `/graphql/` (students → credentials → assessments → competencies → requirements → profiles; `credentialVerification`) | [docs/api.md](docs/api.md#2-graphql-graphql) |
| gRPC | `tuniskill.evaluation.v1.EvaluationService` | [protos/evaluation.proto](protos/evaluation.proto) |
| MCP | `skillgraph://competencies`, `skillgraph://job-profiles`, … ; tools `audit_repository`, `analyze_skill_gaps`, `prepare_verifiable_credential`, `issue_verifiable_credential`, `verify_credential` | [docs/api.md](docs/api.md#5-mcp-skillgraphmcp-httplocalhost8765mcp-streamable-http-stdio-also-supported) |
| SSE | `/api/v1/executions/{id}/events/` | [docs/api.md](docs/api.md#4-server-sent-events) |

## Documentation

| Document | Content |
|----------|---------|
| [AGENTS.md](AGENTS.md) | Conventions, commands, Definition of Done, security rules, **Known Gaps** |
| [DECISIONS.md](DECISIONS.md) / [ASSUMPTIONS.md](ASSUMPTIONS.md) | Architecture decisions and resolved ambiguities |
| [docs/evaluation-methodology.md](docs/evaluation-methodology.md) | AST/security rules, scoring formulas, alignment, gaps, ML metrics |
| [docs/competency-taxonomy.md](docs/competency-taxonomy.md) | Taxonomy signals and TN/EU job profiles |
| [docs/credential-model.md](docs/credential-model.md) | VC format, DIDs, proof, commitment, lifecycle |
| [docs/security.md](docs/security.md) | Threat model, sandbox layers, verified isolation |
| [docs/requirement-evidence.md](docs/requirement-evidence.md) | Requirement → evidence → status matrix |
| [docs/handoff-report.md](docs/handoff-report.md) | Final handoff report and oral-defense preparation |

## Known limitations (summary)

* The credential is **shaped like** a W3C VC 2.0 with a custom EIP-191 proof — not interoperable
  with third-party VC verifiers. `did:tuniskill` is a local demonstration DID method.
* The on-chain salted hash commitment is **not a zero-knowledge proof**; verification requires the
  holder to reveal the credential and salt.
* Job profiles are **synthetic, representative** estimates, not labour-market statistics.
* The security analyser is pattern-based and **cannot prove code is secure** (measured recall 0.88
  on a 38-case labelled corpus; includes `TSK-S114` to detect `conftest.py` test-hook tampering).
* ML metrics come from **synthetic, construction-labelled** data.
* Full list with impact and remediation: [AGENTS.md § Known Gaps](AGENTS.md#10-known-gaps).

## Track 06 Hardening & Submission Deliverables

* **Security & Resilience Hardening:**
  * `MCP_AUTH_TOKEN` Bearer authentication on `SkillGraphMCP` HTTP transport (`mcp_server/server.py`, `agent/mcp_client.py`).
  * Anti-cheat rule `TSK-S114` (`evaluator/security_analyzer.py`) flags `conftest.py` test-outcome hooks (`HIGH` severity).
  * `QueryDepthLimiter(max_depth=7)` & `MaxTokensLimiter(1200)` on `/graphql/` + backend `mem_limit`.
  * Atomic `worker.claim_next()` (`RUNNING` inside `select_for_update`), `init: true` + `restart: unless-stopped` on `evaluator`, and TTL job eviction in `evaluator/grpc_server.py`.
* **Credential Revocation & n8n Boundary Workflow:**
  * `POST /api/v1/credentials/<credential_id>/revoke/` (`REVIEWER` only), `revoke_verifiable_credential` MCP tool, and Streamlit UI button.
  * Importable n8n workflow in `workflows/tuniskill_n8n_boundary_workflow.json`.
* **Defense Slides & Packaging:**
  * `presentation/TuniSkill_DID_DS2_Defense_Slides.pptx` & `.pdf` (regenerable via `python scripts/generate_presentation.py`).
  * Package archive via `python package_submission.py`.
