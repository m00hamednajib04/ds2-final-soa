# Project audit report — TuniSkill-DID (Track 06)

**Audit date:** 2026-12-06 · **Commit audited:** `5eb8295` (working tree clean) · **Host:** Windows 11,
Docker Desktop 27.5.1, Python 3.13.2.

**Method.** Every tracked source, configuration, script, test and documentation file was inspected
(about 8,900 lines of Python source, 2,600 lines of Python tests, 168 lines of Solidity).
The application was started, the test suites and linters were run, the live REST, GraphQL and SSE
APIs were probed, and the dashboard was exercised in a browser. Security hypotheses were tested
against the real images in **throwaway containers** (`docker compose run --rm`). No application
source, configuration or data was modified. The only intervention on the running stack was one
`docker compose restart backend` to stop a denial-of-service request issued by this audit
(§10.4). Nothing was written to the chain by the audit.

**Labels used in this report**

| Label | Meaning |
|---|---|
| **VERIFIED** | Observed by executing it during this audit. |
| **CODE** | Established by reading the code; not executed. |
| **NOT TESTED** | Not executed; reason given. |
| **ASSUMPTION** | Reasoned expectation, not proven. |

---

## 1. Executive summary

TuniSkill-DID is a genuinely working, multi-service system, not a mock-up. A student's Python
repository is analysed in a separate, hardened container over gRPC. A LangGraph agent turns the
evidence into competency scores and job-profile gaps through a real MCP server. A human reviewer
gates issuance, and a signed credential's salted commitment is anchored on a local Anvil chain.

The whole flow was re-verified end to end (§10). The engineering hygiene is good:
- 164 host tests, 38 in-container tests and 10 Foundry tests pass;
- Ruff is clean;
- the documentation is large and mostly candid about limitations.

However, the audit found **security flaws that undermine the project's central promise, namely
trustworthy credentials**. All three below were **VERIFIED**:

1. **Untrusted student code can reach the credential issuer.** Code running inside the evaluator
   sandbox can bypass the Python network guard. It can talk to the unauthenticated SkillGraphMCP
   server, which shares the `eval_net` network and holds the issuer key. That server's tools
   accept caller-supplied "evidence" and a self-declared `{"decision": "APPROVE"}`. A malicious
   submission can therefore obtain eligibility for fabricated competencies. Eligibility was
   verified live; issuance would only add the self-declared approval and was deliberately not
   executed.
2. **A submitted repository can forge its own test results.** A 6-line `conftest.py` turns a
   failing suite into `PASSED`, and "tests passed" is a hard eligibility rule for credentials.
3. **Student code can kill the evaluator server.** `os.kill(1, SIGINT)` from the sandbox stops the
   gRPC server, and the container has no restart policy.

Separately, any self-registered employer account can trigger an **authenticated GraphQL
denial-of-service**. A single depth-8 nested query held the backend at 100% CPU with memory growing
to 2.4 GB and still rising until the container was restarted.

On the data-science side the deterministic scoring is explainable but has **weak construct
validity**: a 74-line fixture scores "DevOps level 5/5" because three files exist. The anomaly
detector is evaluated on synthetic data whose anomalies are extreme by construction, so its
metrics demonstrate the pipeline, not the model.

**Overall:** an advanced, ambitious and demonstrable student project with solid engineering
practice. Its security architecture has a critical gap exactly where the project claims strength,
and its ML contribution is thin. **Overall quality: 6/10** (§14).

---

## 2. Project overview

**Problem.** University grades say little about practical software skills; employers in Tunisia and
the EU cannot easily check what a graduate can actually build. TuniSkill-DID derives competency
evidence from a student's real code, compares it with job-profile requirements and issues a
verifiable micro-credential that an employer can check without trusting the student.

**Users.**
- **Students** submit repositories and receive feedback, gaps, a learning plan, oral-defense
  questions and, if approved, a credential.
- **Reviewers/mentors** check the evaluation, run the oral defense and approve or reject issuance.
- **Employers** search credentialed (pseudonymous) candidates and verify credentials.
- **The agent service** is a technical role for automation.

**End-to-end workflow, as it actually executes (VERIFIED, §10.2):**

1. `POST /api/v1/submissions/` with a ZIP or an HTTPS Git URL. Django validates the input and
   creates `ProjectSubmission`, `EvaluationRun` and `AgentExecution(QUEUED)`; no code runs in the
   request.
2. The worker (`run_workflow_worker`) claims the execution from PostgreSQL and starts a LangGraph
   thread checkpointed in PostgreSQL.
3. The `evaluate_repository` node calls the MCP tool `audit_repository`. The MCP server sends the
   archive bytes over gRPC to the evaluator, which:
   - extracts the archive safely;
   - parses it with `ast` (code is never imported);
   - runs pattern-based security rules;
   - runs `pytest` under `setrlimit` in a hardened container;
   - returns a structured report.
4. Competency scores are computed. The `skillgraph://` resources and the `analyze_skill_gaps` tool
   produce alignment with 8 TN/EU profiles, gaps and a learning plan.
5. Oral-defense questions come from an LLM (Groq/Ollama), or from a deterministic fallback when no
   LLM is configured. They are checked by a deterministic review loop.
6. If eligible, `interrupt()` pauses the thread (`AWAITING_APPROVAL`). A reviewer decides via REST,
   and the worker resumes the same checkpointed thread.
7. `issue_verifiable_credential` signs a VC-shaped JSON (EIP-191), salts it and anchors
   `keccak(salt ‖ keccak(doc))` on `SkillCredentialRegistry`. The receipt is persisted.
8. The dashboard streams progress over SSE. Anyone with `{credential, salt}` can verify it through
   the REST API, GraphQL, or a CLI script that talks only to the chain.

**What is technically interesting.**
- Five protocols are each used for a real reason: REST, GraphQL, gRPC, MCP and JSON-RPC to the
  chain, plus SSE.
- A human-in-the-loop agent survives process restarts.
- On-chain data minimisation: exactly 68 bytes of calldata per credential.
- Explainable, deterministic scoring.

---

## 3. Technology stack (VERIFIED from `pyproject.toml`, `uv.lock`, Dockerfiles)

| Layer | Technology | Notes |
|---|---|---|
| Language | Python 3.13 (`>=3.12,<3.14`), Solidity 0.8.24 | uv project, `uv.lock` committed |
| Web/API | Django 6.0, DRF, SimpleJWT, drf-spectacular, Daphne (ASGI) | 18 direct runtime dependencies (budget ≈22) |
| GraphQL | Strawberry + strawberry-django optimizer | |
| RPC | grpcio / protobuf (proto3 `protos/evaluation.proto`) | stubs generated by `scripts/generate_proto.py` |
| Agent | LangGraph + `langgraph-checkpoint-postgres` | |
| Tools | MCP Python SDK (FastMCP, `mcp<2`), pydantic | streamable HTTP and stdio |
| ML | scikit-learn IsolationForest, numpy | |
| Chain | web3.py, Foundry (forge/anvil in Docker) | |
| UI | Streamlit + Plotly | |
| Data | PostgreSQL 16 | domain tables + LangGraph checkpoint tables |
| Delivery | Docker Compose (8 services + optional n8n), Makefile, Ruff | **no CI pipeline** in the repository |

No Redis, Celery or Kafka. This is consistent with the brief and justified in DECISIONS D3/D6.

---

## 4. Architecture explanation

```mermaid
flowchart LR
  subgraph default network
    UI[Streamlit dashboard :8502] -->|REST + SSE| API[Django/Daphne :8001]
    API --> DB[(PostgreSQL :5433)]
    W[Workflow worker\nLangGraph] --> DB
    W -->|MCP streamable HTTP| MCP[SkillGraphMCP :8765\nholds ISSUER KEY]
    MCP -->|JSON-RPC| CH[Anvil :8546\nSkillCredentialRegistry]
    API -->|verify| CH
  end
  subgraph eval_net internal
    MCP -->|gRPC| EV[Evaluator\nruns student tests]
    EV -. "VERIFIED: sandboxed code can open\n raw sockets to MCP (finding C1)" .-> MCP
  end
```

**Layering**

| Directory | Responsibility |
|---|---|
| `backend/` | Django apps (`accounts`, `submissions`, `competencies`, `credentials`, `workflows`, `api`) for HTTP, persistence, authorization and the worker. |
| `agent/` | Graph, nodes, routing, LLM adapters, MCP client. |
| `mcp_server/` + `skills/` | Domain logic (scoring, gaps, VC, anomaly). |
| `evaluator/` | Untrusted-input processing. |
| `blockchain/` | Contract and client. |
| `dashboard/` | Pure API client. |

The dependency direction is mostly clean: Django never imports the evaluator, and the dashboard
never touches the database.

### Good decisions (CODE + VERIFIED)
* **Untrusted code is confined to one minimal image.** It holds only the stdlib, grpcio, protobuf
  and pytest, with no secrets. It runs as non-root (uid 10001), with a read-only root filesystem,
  `cap_drop: ALL`, `no-new-privileges`, and memory, CPU and PID limits
  (`docker/evaluator.Dockerfile`, `docker-compose.yml`).
* **A database-backed queue with `SKIP LOCKED`** avoids a broker for a single-worker demo.
* **The human approval gate uses LangGraph `interrupt()` plus PostgreSQL checkpoints.** VERIFIED:
  the 3 demo threads were resumed after REST decisions, and 33 checkpoints were persisted.
* **Clear protocol roles** (`docs/protocol-comparison.md`): gRPC for the sandbox boundary, MCP for
  agent tools, GraphQL for nested reads.
* **On-chain minimalism**: commitment plus schema hash only (VERIFIED, E06).
* **Scoring is deterministic, versioned and explainable**; every contribution is stored.

### Weak decisions and design flaws
| # | Issue | Evidence | Consequence |
|---|---|---|---|
| A1 | **MCP server sits on `eval_net` with the evaluator and has no authentication** | `docker-compose.yml:130` `networks: [default, eval_net]`; `mcp_server/server.py` (no auth); `MCP_ALLOWED_HOSTS` includes `mcp:8765` | The trust boundary is broken: the network that isolates untrusted code also contains the component holding the issuer key (C1). |
| A2 | **Issuance trusts its caller** | `skills/credential_minter.py:75` `eligibility()` uses caller-supplied counts; `report_digest` is any 64-hex string; `approval` is a caller-supplied dict | Any MCP client can mint arbitrary credentials; "human approval" is not enforced cryptographically. |
| A3 | **Credential issuance is not atomic or idempotent** | Anchoring happens in the MCP server (`credential_minter.py:160`); the salt only returns in the RPC response and is persisted later by `persistence.py:201` | If the MCP response or the persistence step fails after the transaction is mined, the commitment is on-chain but the salt is lost, so the credential can never be verified. A retry mints a second credential. |
| A4 | **Two sources of truth for the taxonomy and profiles** | MCP and skills read `data/*.json`; Django reads DB copies loaded by `load_competency_dataset` | If they diverge (edited JSON, no reload), `persist_evaluation` hits a `KeyError` on unknown codes. |
| A5 | **The worker's claim is not atomic with the status change** | `backend/workflows/worker.py:34–47` sets only `locked_by` inside the locked transaction; `status=RUNNING` is written later (line 52) outside the lock | With more than one worker, the same execution can be processed twice. AGENTS.md G12 says replicas are safe; they are not. A crashed worker also leaves executions stuck in `RUNNING`, with no lease or timeout. |
| A6 | **The evaluator keeps every job in memory forever** | `evaluator/grpc_server.py:94` `self.jobs[...] = job`, no eviction | Unbounded memory growth in a long-running service. |

**Unnecessary complexity:** small. The production anomaly rule "IsolationForest OR z-score" adds a
second model that changes no test prediction (§7). GraphQL duplicates REST reads, but that is
required by the brief.

**Scalability:**
- SSE polls the database once per second per open stream (G11).
- Talent search and the GraphQL `students` field are unpaginated.
- There is a single worker, and the evaluator runs 2 jobs per container.

All of this is acceptable for a demo, but not beyond.

---

## 5. Complete feature inventory

| Feature | Status | Evidence |
|---|---|---|
| Registration, login and refresh (JWT), four roles, privileged roles not self-registrable | Existing, VERIFIED | §10.3 probes; `test_auth.py` |
| ZIP and HTTPS Git submission with validation | Existing, VERIFIED | §10.3 (`http://`, IP, internal host, `--upload-pack`, `../`, 11 MiB all rejected) |
| Isolated evaluation over gRPC | Existing, VERIFIED | demo runs; `test_grpc.py` |
| AST metrics, complexity, import cycles | Existing, VERIFIED | `test_ast_analyzer.py` |
| Security pattern rules (13) | Existing, VERIFIED | corpus P 0.9565 / R 0.88 |
| Sandboxed pytest execution | Existing, **partially trustworthy** | results forgeable (C2) |
| Competency scoring, alignment, gaps, learning plan | Existing, VERIFIED | E02/E03 |
| Anomaly flag | Existing; validity limited | §7 |
| LangGraph workflow with retry, correction loop, approval gate and checkpoints | Existing, VERIFIED | E07, `test_graph.py` |
| LLM question generation (Groq/Ollama) | Existing, **NOT TESTED live** | no API key or Ollama; only mocked transports |
| SkillGraphMCP: 4 resources, 5 tools | Existing, VERIFIED | §10.4 |
| VC-shaped credential, EIP-191 proof, salted commitment | Existing, VERIFIED | E05 |
| Contract (anchor / verify / revoke / setIssuer) | Existing, VERIFIED (Foundry) | E10 |
| Revocation through API or UI | **Missing** (client function only) | G8 |
| Public verification (REST), GraphQL verification, offline CLI | Existing, VERIFIED | §10.3, E05 |
| DID resolution | Existing, VERIFIED | §10.3 |
| SSE live trace | Existing, VERIFIED | §10.3 |
| Dashboard (student, employer, reviewer) | Existing, VERIFIED manually | §9 |
| n8n webhook | Existing, mocked only | G10 |
| Rate limiting | Anonymous only (120/min/IP), VERIFIED | §10.3 |
| CI pipeline, type checking, dependency audit | **Missing** | — |

---

## 6. Code quality assessment

**Strengths (CODE).**
- Small, focused modules.
- Consistent naming.
- Docstrings that state limitations.
- Pydantic models at every MCP boundary.
- Fixed `argv` lists with `shell=False` for git and the sandbox.
- No TODO/FIXME markers in the source packages.
- Ruff with security (`S`) and bugbear (`B`) rules passes (VERIFIED).
- Tests sit next to each component.

**Issues** (each with location, consequence and fix):

| # | Location | Problem | Consequence | Fix |
|---|---|---|---|---|
| Q1 | `backend/workflows/worker.py:34–52` | Claim and `RUNNING` transition not atomic; no lease | Double processing with replicas; stuck executions after a crash | Set `status=RUNNING`, `locked_at=now()` inside the `select_for_update` transaction; requeue `RUNNING` rows older than N minutes |
| Q2 | `backend/workflows/persistence.py:159–201` + `skills/credential_minter.py` `issue()` (anchoring at line 160) | Non-idempotent issuance; salt held only in the RPC response | Orphaned on-chain commitments; duplicates on retry | Generate the credential, salt and commitment first and persist them as `PENDING` before anchoring; anchor; then mark `ISSUED` (outbox pattern) |
| Q3 | `evaluator/sandbox.py:123–134` | `communicate()` buffers **all** output in the server process; truncation happens afterwards | A test printing hundreds of MB inside 60 s can push the evaluator toward its 1.5 GiB container limit (ASSUMPTION, not executed) | Read the pipes incrementally and stop after `output_bytes`, or redirect to size-capped files (RLIMIT_FSIZE applies) |
| Q4 | `evaluator/ast_analyzer.py:300` | Catches only `SyntaxError`/`ValueError`; recursive visitors can raise `RecursionError` on deeply nested code | Evaluation reported as a generic failure; retried once by the graph | Catch `RecursionError`/`MemoryError` per module and report a finding |
| Q5 | `evaluator/grpc_server.py:94` | Jobs never evicted | Memory leak | TTL eviction after `GetEvaluationResult` |
| Q6 | `backend/credentials/views.py:55–58` | `registry_factory(with_signer)` ignores its parameter | Misleading API | Remove the parameter or honour it |
| Q7 | `backend/api/system.py:46` | MCP "health" = HTTP status < 500 on an un-initialised ping | Reports "up" for a server that may reject real calls | Perform an MCP `initialize` + `tools/list` |
| Q8 | `backend/config/settings.py:127` | `GIT_ALLOWED_HOSTS` defaults to **empty = any host** in code (compose and `.env.example` set a list) | Running Django without `.env` accepts single-label internal hosts such as `https://evaluator/a/b` | Default to the documented allow-list; reject single-label hosts |
| Q9 | `backend/submissions/views.py` (`archive.read()`) | Upload read fully into memory before the 10 MiB check; the dashboard advertises "200MB per file" | Memory pressure from large uploads; confusing UX | `DATA_UPLOAD_MAX_MEMORY_SIZE`/`FILE_UPLOAD_MAX_MEMORY_SIZE` + a proxy/body limit; set Streamlit `server.maxUploadSize=10` |
| Q10 | `backend/accounts/serializers.py` | Uniqueness check-then-insert; case-insensitive check vs case-sensitive DB constraint | Rare `IntegrityError` → 500 under races | Catch `IntegrityError`, or a `Lower()` unique constraint |
| Q11 | `dashboard/api.py:96` | Only the 30-min access token is kept; no refresh | After 30 min every dashboard call fails with 401 until re-login | Store the refresh token and refresh on 401 |
| Q12 | `dashboard/app.py:92` `live_trace` | Synchronous SSE loop inside the Streamlit run; only `ApiError` caught | Page blocked during evaluation; `httpx` transport errors surface as tracebacks | Catch `httpx.HTTPError`; poll in fragments (`st.fragment(run_every=…)`) |
| Q13 | `skills/vc.py` `canonical_bytes` | `json.dumps(sort_keys=True)` is not RFC 8785 (JCS) | Re-serialising in another language (e.g. `51.0` → `51` in JavaScript) changes the digest, so a non-Python verifier would report a valid credential as tampered | Adopt JCS |

Type safety: there are type hints throughout, but no type checker is configured (G14). Duplicated
logic is limited to archive limits mirrored in Django and the evaluator; this is intentional
defence in depth, but the constants are defined twice.

---

## 7. Data science and machine learning assessment

There are three quantitative components.

### 7.1 Competency scoring (deterministic, `skills/competency_engine.py`)

The formula is `score = 100 × Σ wᵢ·normᵢ`, with level bands at 10/30/50/70/85. It is
transparent, reproducible (VERIFIED: same digest and scores for two submissions of the same
fixture) and every contribution is stored. **Construct validity is weak** (CODE + VERIFIED):

* `DEVOPS` is 100% boolean signals (manifest 0.30, Dockerfile 0.25, CI 0.30, task runner 0.15).
  The 74-line `good_library` fixture reaches **DEVOPS = 85, level 5** because those files exist,
  even if empty. The evidence factor only applies to `inverse` signals.
* Caps are low: `OOP` saturates at 6 classes and 3 methods per class, so the fixture gets
  **OOP level 5**.
* Signals measure the presence of practices in one repository, not proficiency (the docs say so).
  Still, labels like "level 5" on a credential overstate what a 74-line project shows.
* Weights and thresholds are expert guesses with no calibration against human ratings.

### 7.2 Anomaly detection (`skills/anomaly.py`, `scripts/generate_anomaly_dataset.py`)

* **Data:** 440 synthetic samples (400 normal, 40 anomalies of 4 kinds), generated with seed 42.
  The labels are *known by construction*, not hand-labelled. The README and
  `docs/evaluation-methodology.md:131` say "hand-labelled", which is inaccurate.
* **Separability by construction:** anomalies are injected with extreme values, for example
  `loc` 15,000–60,000 and average function length 120–900 against normal 3–22, or max complexity
  60–150 against ≤ 22. Recall 1.0 is therefore expected and says little about real repositories.
* **Split:** sequential 70/30 (the samples are already shuffled). There are 10 test anomalies and
  8 validation anomalies, so one miss moves recall by 0.10 to 0.125. No confidence intervals or
  cross-validation.
* **Hyper-parameter selection** on a train-only validation split is done correctly. VERIFIED:
  `contamination=0.1, z=4` is the top validation row; there is no test leakage. However,
  `contamination=0.1` equals the known synthetic anomaly rate (30/308 ≈ 9.7% in train), which is
  a prior that real data will not share.
* **Baseline:** a z-score baseline exists (good). The production rule "IF OR z" gives **identical**
  test metrics to IsolationForest alone (P 0.5556 / R 1.0 / F1 0.7143, VERIFIED), so the
  OR-combination adds no measured value.
* **Precision 0.56:** 8 of 18 flags are false positives on synthetic normals. On real student
  repositories, whose distribution was never measured, the flag rate is unknown.
* **Integration:** the flag is shown to reviewers and never changes scores. This is appropriate
  given the above.

### 7.3 Security analyser quality

The rules are evaluated on a 38-case corpus (TP 22 / FP 1 / FN 3; P 0.9565, R 0.88, F1 0.9167,
VERIFIED). The corpus was written by the same author as the rules and is small, so it is an
optimistic, self-referential benchmark. The documented misses (aliases, `getattr`, helper-built
SQL) are honest.

### 7.4 Verdict

The "ML" is a correctly coded pipeline on data that cannot support conclusions. There is no data
leakage, but there is circularity: the generator defines what the detector finds. For a data-science
grade, the defensible contribution is the explainable scoring design, not the anomaly model.
Claims in the docs are mostly hedged ("synthetic", "not claims about real code"), except
"hand-labelled".

---

## 8. Database and API assessment

### 8.1 Schema (CODE, migrations VERIFIED on an empty database in E01)

There are 17 Track 06 models plus the custom `User`. The schema is strong:
- TextChoices everywhere;
- check constraints on role, DID prefix, score 0–100, level 0–5, rating 1–5, weights, "gap below
  requirement", "decision requires reviewer and timestamp", "exactly one submission source",
  "commitment hex", and receipt status;
- unique constraints on run attempt, execution sequence, assessments and gaps;
- sensible composite indexes.

The constraints are tested (`test_*_constraint*`). `persist_evaluation` uses `transaction.atomic`.

**Weaknesses**
- `VerifiableCredential.salt` is stored in plaintext; any database reader can prove or verify
  every credential. This is a design choice, but undocumented as a risk.
- The salt is also duplicated inside LangGraph checkpoint blobs (the `credential` state key).
- There is no retention policy for trace events and checkpoints, which grow per execution.
- `MentorFeedback.author` uses `PROTECT`; deleting a reviewer is blocked (acceptable).

### 8.2 REST API (VERIFIED by live probes)

| Check | Result |
|---|---|
| Unauthenticated / bad token | 401 with a JSON body |
| Wrong role | 403 (employer → submissions, student → executions, student → approval, employer → system status) |
| Object-level access | 404 for another student's report and SSE stream (no existence leak) |
| Workflow state | Reviewer approval of an already-decided execution → 400 |
| Unknown execution | 404 |
| Validation | 400 with field errors for every malformed input tried (see §5) |
| OpenAPI | `/api/docs/` present (`test_openapi_schema_available`) |

**Issues**
* **Employer data exposure.** Employers get **every issued credential's full document** via
  `/api/v1/credentials/` (`credentials/views.py:24`) and GraphQL. They also get
  `university` + `program` in talent search (`competencies/views.py:98–99`) and free-text mentor
  comments. This contradicts the "holder reveals the credential" model in
  `docs/credential-model.md`. University plus program plus graduation timing are quasi-identifiers
  that undermine the pseudonymous DID.
* **Account enumeration.** Registration reveals whether a username or e-mail exists (VERIFIED:
  "Username already taken.").
* **DID enumeration.** Anonymous DID resolution reveals how many credentials a subject DID holds
  (VERIFIED: `issued_credentials: 1`).
* **Pagination.** `/talent/`, `/competencies/` and `/job-profiles/` are unpaginated.
* **Login throttling.** 120/min per IP; the 121st attempt returns 429 (VERIFIED). There is no
  per-account lockout, and authenticated users have no throttle.

### 8.3 GraphQL (VERIFIED)

* Authentication is enforced (an anonymous query returns an error). Role scoping of the root
  `students` field works. Nested `credentials` and `evaluationRun` fields are not further
  filtered, which is intended for employers but exposes all gaps and assessments.
* **No depth or complexity limit, and no pagination.** The schema is cyclic
  (`Competency → requirements → profile → requirements → competency …`). Measured as an employer:

| Nesting depth | Response | Time |
|---|---|---|
| 2 | 12.7 KB | 0.11 s |
| 4 | 475 KB | 1.17 s |
| 6 | 17.7 MB | 26.5 s |
| 8 | > 120 s client timeout | backend at ~100% CPU, memory 1.1 → 2.4 GB and rising over 4 minutes |

  The backend container has no memory limit. This is **finding H1**.
* Introspection is enabled (27 types); acceptable for a demo.

### 8.4 gRPC, MCP and SSE

- **gRPC:** contract-first; input limits are enforced (archive size, queue size); `insecure_port`
  on an internal network.
- **MCP:** inputs validated by pydantic; errors mapped to `ToolError`; **no authentication**
  (C1/A2).
- **SSE:** authenticated (header or `?token=`), `Last-Event-ID` resume, terminates on terminal
  states (VERIFIED: 19 events, then the server closed the stream). Because the token travels in the
  query string, it can end up in logs (G16).

---

## 9. Frontend assessment (Streamlit; VERIFIED in a browser plus CODE)

**Works:**
- Login, with an error banner for invalid credentials.
- Registration expander.
- Role-specific tabs: student (submit, evaluations, credentials); employer (talent search,
  verify, Tunisia map); reviewer (approval queue, executions & traces, credentials &
  transactions, system).
- Radar, alignment and gap charts.
- "Why these scores?" table.
- Defense questions labelled `FALLBACK`/`LLM`, kept separate from measured evidence (good
  practice).
- Live trace that reaches COMPLETED after Approve.
- Public verification with VALID or NOT VALID and per-check metrics.

The dashboard communicates only through the API (VERIFIED, D17).

**Issues**

| Issue | Evidence |
|---|---|
| Session silently breaks after 30 min | No refresh-token handling (Q11) |
| Long blocking live trace; transport errors not caught | Q12 |
| Upload widget says "200MB per file" but the backend limit is 10 MiB | Screenshot / CODE |
| Streamlit "Deploy" developer toolbar visible to all users | Screenshot |
| On mobile (375 px) the login form is hidden in a collapsed sidebar; content otherwise reflows | VERIFIED, mobile emulation |
| Empty verify input says "Not valid JSON" (acceptable, but unhelpful) | VERIFIED |
| Accessibility: charts have no text alternatives beyond tables; colour-only severity encoding in places; no keyboard testing done | CODE / NOT TESTED |
| Governorate map depends on the Plotly CDN (blank offline) | G19 |
| No automated UI tests beyond one `AppTest` smoke render | G15 |

Visual hierarchy is reasonable, but this is a functional prototype UI, not a product UI.

---

## 10. Testing and execution results

### 10.1 Environment

Docker Desktop was not running at the start of the audit (the host had restarted); the audit
started it. `docker compose --profile dev up -d --wait` started the **existing** stack without
wiping data. All 8 services were healthy and the deployer reported "reusing
SkillCredentialRegistry". Anvil state persistence is VERIFIED: the credential issued the previous
day still verified `valid: true` after the restart.

### 10.2 Automated checks (VERIFIED, executed during this audit)

| Check | Result |
|---|---|
| `uv run pytest` (host, real PostgreSQL, Anvil and containerised evaluator) | **164 passed, 10 skipped** (sandbox tests need Linux) in 124 s |
| Evaluator suite in the hardened container | **38 passed, 1 skipped** (all 10 sandbox isolation tests pass) |
| `ruff check .` / `ruff format --check .` | All checks passed / 163 files formatted |
| Proto stubs / contract artifact up to date | Both up to date |
| Foundry tests | 10 passed in the previous day's session (E10); not re-run today |
| Dependency vulnerability scan | **NOT TESTED**: would require downloading `pip-audit`; not configured in the project |
| Type checking | **Not available**: none configured |

### 10.3 Live API probes (VERIFIED)

See §8.2 and §8.3. Every access-control probe returned the expected 401/403/404. Every validation
probe returned 400 with a field error. Verification of a garbage credential returned
`valid: false` (200); a malformed salt returned 400. Response headers include
`X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff` and `Referrer-Policy: same-origin`, with
no CORS headers (correct, since the dashboard calls the API server-side). There is no CSP; it is
not needed for a JSON API. Unknown paths return Django's HTML 404, not JSON.

### 10.4 Adversarial tests (VERIFIED in throwaway containers; stack and chain untouched)

| Test | Result |
|---|---|
| Student code in the real sandbox opens a socket to `mcp:8765` via `socket` | Blocked: `PermissionError` (Python guard works) |
| Same via `import _socket` (raw C socket class) | **HTTP 200 from MCP; listed all 5 tools including `issue_verifiable_credential`** (C1) |
| Host call to `prepare_verifiable_credential` with fabricated evidence (all zeros digest, level 5 everywhere), no auth header | **`eligible: True`** on all four rules; unsigned credential returned (C1/A2). `issue_verifiable_credential` intentionally **not** called (it would write to the chain); the code shows it only additionally requires `approval.decision == "APPROVE"` supplied by the caller. |
| Failing test suite, then the same + 6-line `conftest.py` forcing `rep.outcome = "passed"` | `FAILED 0/1` → **`PASSED 1/1`** (C2) |
| Sandboxed code `os.kill(1, SIGINT)` in an evaluator container | gRPC server (PID 1) terminated; container exited. `docker-compose.yml` has no `restart:` for `evaluator` (C3) |
| `evaluator-dev` network reach | Attached to the **default** network; raw socket to `db:5432` connected (M4) |
| GraphQL depth growth | See §8.3 (H1). Backend restarted by the auditor to stop the runaway request; healthy afterwards. |

### 10.5 Workflow tests

The end-to-end flows were verified in the previous day's session from wiped volumes
(`reports/evidence/E01–E13`): eligible → approve → anchor → verify; not eligible; reject. Today,
the persisted credential re-verified and the dashboard flows were re-checked (§9). Not re-run
today: a new submission end to end. Its components were covered by today's 164-test run, which
includes `test_full_workflow_through_django`.

### 10.6 Not tested and why
- **Live LLM provider:** no API key or local Ollama.
- **n8n:** optional profile; only a mocked webhook exists.
- **Token-expiry UX:** would need a 30-minute wait; established by code.
- **Output-flood memory exhaustion (Q3):** deliberately not executed, to avoid destabilising the
  host.
- **Exposure of 0.0.0.0-published ports on the LAN:** host firewall not inspected.
- **Load and concurrency (multiple workers):** not executed; the race in Q1 is established by code.

---

## 11. Security assessment

### Critical
| ID | Finding | Evidence | Fix |
|---|---|---|---|
| **C1** | **Untrusted code can mint credentials.** Sandboxed student code bypasses the Python socket guard with `_socket` and reaches the unauthenticated SkillGraphMCP on the shared `eval_net`. MCP holds the issuer key, and `issue_verifiable_credential` trusts caller-supplied evidence and approval. | §10.4; `docker-compose.yml:130`; `mcp_server/server.py:142–175`; `skills/credential_minter.py:75` | (1) Take MCP off `eval_net`: put a tiny gRPC relay on that network, or call the evaluator from a component that holds no secrets. (2) Authenticate MCP (bearer token or mTLS, or stdio only). (3) Make issuance verify, not trust: look up the evaluation report by `job_id`/digest server-side, and require an approval token signed by the backend for that execution. (4) Run tests with `network_mode: none` in per-job containers. |
| **C2** | **Test results are forgeable** by the repository under test (`conftest.py` hooks, or overwriting `junit.xml` in the writable scratch dir), yet "tests PASSED" is a hard eligibility rule. | §10.4; `evaluator/test_runner.py:39–60` | In-process results can never be fully trusted. Flag `conftest.py`/pytest hook implementations as a finding shown to the reviewer; write JUnit to a path not writable by the test uid (separate uid, or per-job container with the result volume owned by another user); treat tests as evidence for the oral defense, not as an automatic gate. |
| **C3** | **Evaluator denial of service by any submission**: test code shares the uid of the gRPC server and can signal PID 1; no restart policy. A shared-uid `RLIMIT_NPROC` and the shared workspace also expose concurrent jobs (G4). | §10.4 | Run sandboxed test processes under a different uid from the gRPC server (e.g. a per-job container, or a second unprivileged user entered via a minimal launcher); `restart: unless-stopped`; use an init (`init: true`) so PID 1 is not the server. |

### High
| ID | Finding | Evidence | Fix |
|---|---|---|---|
| **H1** | GraphQL query depth/complexity DoS by any authenticated user (employers can self-register) | §8.3 | `QueryDepthLimiter` (e.g. depth 5) + `MaxTokensLimiter`/`MaxAliasesLimiter`; paginate lists; `mem_limit` on `backend` |
| **H2** | The well-known Anvil dev key #0 is both registry **owner** and issuer, and Anvil is published on `0.0.0.0:8546` | `docker-compose.yml:22`, `.env.example` | Anyone on the LAN can call `setIssuer`, `anchor` or `revoke` with the public key. Bind to `127.0.0.1`; use a generated key outside the dev profile. (Documented as dev-only, but the port binding makes it reachable.) |

### Medium
| ID | Finding | Evidence |
|---|---|---|
| M1 | PostgreSQL published on `0.0.0.0:5433` with `tuniskill/tuniskill` | `docker-compose.yml:10` |
| M2 | Employers receive all issued credential documents, plus university/program and mentor comments, without holder consent | §8.2 |
| M3 | Worker claim race (Q1) and non-atomic issuance (Q2) affect integrity under failure | CODE |
| M4 | `evaluator-dev` (recommended in README for host development and used for host-side evaluation) is on the default network: sandboxed code can reach the database, the chain and the internet | §10.4 |
| M5 | Output buffering (Q3) and in-process AST parsing of up to 50 MB of untrusted source in the unsandboxed server process | CODE |
| M6 | `GIT_ALLOWED_HOSTS` code default = any host (Q8); git follows HTTP redirects from allowed hosts | CODE |
| M7 | Git clone has a 90 s timeout but no size cap before re-packing | `submissions/repository_fetcher.py` |

### Low / informational
- SSE token in the query string (G16).
- Account and DID-count enumeration.
- No per-account lockout.
- Refresh tokens cannot be revoked (no blacklist app).
- Default `DJANGO_SECRET_KEY` fallback in compose; Django correctly refuses an empty key when
  `DEBUG=0`.
- Anvil container runs as root.
- No dependency scanning or SBOM.
- No CI.
- LLM prompt includes attacker-controlled identifiers (function names, file paths). Mitigated by
  schema validation and the deterministic review loop.

### What is done well (VERIFIED)
- JWT + RBAC with object-level 404s.
- Privileged roles not self-registrable.
- Django password validators.
- Archive defences: size, count, ratio, traversal, symlink, SHA-256.
- No shell anywhere.
- Hardened evaluator container with rlimits and a scrubbed environment (10 isolation tests pass).
- Secrets redacted in findings.
- Salt returned only to the holder.
- Minimal on-chain data.
- `DEBUG=0` in compose.
- Anonymous throttling.

The defence-in-depth idea is right; the failure is one misplaced service on the sandbox network
combined with a tool API that trusts its caller.

---

## 12. Documentation assessment

**Strengths.**
- Unusually complete: README, AGENTS (with 19 Known Gaps), DECISIONS (D1–D19), ASSUMPTIONS,
  architecture, API, protocol comparison, methodology, taxonomy, credential model, security, demo,
  handoff, requirement-evidence matrix.
- 3 Mermaid diagrams.
- A reproducible evidence script.
- Mostly candid: no claims of W3C interoperability or ZK, synthetic data disclosed, scanner limits
  disclosed.

**Inaccurate or misleading statements found:**

| Document | Statement | Reality |
|---|---|---|
| `README.md:147`, `docs/evaluation-methodology.md:131` | anomaly data is "synthetic, hand-labelled" | Labels are generated by construction (`generate_anomaly_dataset.py`) |
| `docs/security.md:13,26`; `docs/protocol-comparison.md:13` | Exfiltration controlled by an internal network with "no route out"; MCP protected by "network isolation + host allow-list" | MCP (issuer key) is reachable from the sandbox on that network; the host allow-list explicitly includes `mcp:8765` (C1) |
| `docs/security.md` §2 layer 3 | Socket guard is "bypassable by native code" | It is bypassable from pure Python (`import _socket`) |
| `AGENTS.md:110` (G12) | "Run several worker replicas (claiming already uses SKIP LOCKED)" | Unsafe: claim and status change are not atomic (Q1) |
| `docs/requirement-evidence.md` | "Resource-limited and isolated execution — DONE" | Resource limits: yes. Isolation: incomplete (C1–C3), so "DONE" is optimistic |
| `docs/credential-model.md` §6 | verification requires the holder to reveal the credential | The server already shares every issued credential document with every employer (M2) |
| `README.md:73` vs `docker-compose.yml:87` vs `settings.py:127` | Default Git allow-list | Three different defaults (4 hosts / 3 hosts / any host) |
| `docs/handoff-report.md` §8 security answer | "concurrent jobs share one container and uid (G4)" listed as the main limitation | Understates C1–C3 |

**Missing:**
- Database documentation (an ERD exists only as `uml-class.mmd`).
- A user guide beyond `docs/demo.md`.
- Threat-model coverage of the MCP-from-sandbox path.

---

## 13. Academic evaluation

| Criterion | Assessment |
|---|---|
| Technical complexity | **Very high breadth**: Django, DRF, JWT, GraphQL, gRPC, MCP, LangGraph with checkpoints, sandboxing, Solidity/web3, Streamlit, Docker. Depth varies per area. |
| Problem relevance | High. The skills mismatch is a real concern in Tunisia and the EU; the credential angle is topical. |
| Innovation | Moderate. The combination is original. The individual parts are standard patterns, and the "DID" is a local demonstration method. |
| Implementation quality | Good engineering hygiene; real, not faked, integrations; critical security design flaw. |
| Technology choices | Mostly justified in DECISIONS. Breadth was dictated by the brief; for the problem alone, several protocols would be over-engineering. |
| Data-science contribution | Weak (§7): explainable rule-based scoring with no validation against human judgement; a synthetic-only anomaly model. |
| Software-engineering practice | Good: tests with real services, lint, lockfile, evidence matrix. No CI, no type checker. |
| Completeness | High against the brief. Revocation UI, live LLM and n8n workflow are missing (documented). |
| Practical usefulness | Not deployable as-is (C1–C3, privacy issues), but a credible prototype. |
| Demonstration potential | Excellent: scripted demo, live trace, verify/tamper demonstration, on-chain inspection. |
| Documentation | Very good volume and honesty, with the inaccuracies listed in §12. |

**Level:** advanced in scope. Some features are more superficial than they look:
- "W3C credential" is VC-shaped with a custom proof (disclosed).
- "DID" is a local method (disclosed).
- The anomaly "ML" is synthetic and circular.
- "Competency level 5" can come from three config files.
- The "isolated" evaluator can reach the issuer.
- The LLM path was never exercised live.

**Questions a demanding professor would ask:**
1. "Can a student submission obtain a credential it does not deserve?" Yes: C1 and C2. The
   student must be able to explain these and the fix.
2. "Why does a 74-line repository earn DevOps level 5? What does 'level 5' mean to an employer?"
3. "What does recall 1.0 prove if you generated the anomalies yourself? What happens on real
   repositories?"
4. "Where is the salt if the MCP call times out after the transaction is mined?"
5. "Why do employers see every credential if verification is supposed to be holder-initiated?"
6. "What breaks if you run two workers?"
7. "Why REST *and* GraphQL *and* gRPC *and* MCP: which one would you remove first?"
8. **Authorship.** All 13 commits are dated 2026-12-05 and carry a `Co-Authored-By: Claude`
   trailer. An examiner will want to see that the student understands the code; the oral-defense
   material in `docs/handoff-report.md` §8 exists for this, but it should be updated with this
   audit's findings.

**Worth demonstrating:**
- The approval-gate interrupt and resume across processes.
- The SSE live trace.
- Tamper detection, including the offline verifier.
- `inspect_onchain.py` privacy proof.
- The explainable score table.
- The sandbox isolation tests.
- The requirement-evidence matrix.

---

## 14. Scoring table

| Category | Score | Reasoning |
|---|---|---|
| Architecture | **6.5/10** | Clean component split, well-reasoned protocol roles, durable human-in-the-loop design. Offset by the misplaced trust boundary (MCP on `eval_net`, trusting tools), non-atomic issuance and claim, and duplicated taxonomy sources. |
| Code quality | **7.5/10** | Readable, small modules, consistent style, validated boundaries, Ruff with security rules clean, no TODOs. Q1–Q13 are real but localised; no type checker. |
| Backend | **7/10** | Solid models, permissions and validation; correct status codes; OpenAPI. GraphQL DoS, unpaginated endpoints, employer over-exposure and the worker race lower it. |
| Frontend | **5/10** | Functional and wired to the real API, with live updates and a sensible information layout. Session expiry breaks it, the live trace blocks the page, a dev toolbar is exposed, the upload limit is wrong, accessibility is minimal, and there are no UI tests. |
| Database | **7.5/10** | Strong constraints and indexes, tested; atomic persistence; checkpoints in the same database. Plaintext salt, no retention policy, duplicated reference data. |
| Data science / ML | **4/10** | Explainable deterministic scoring is a real contribution, but construct validity is weak and uncalibrated. The anomaly model is evaluated on circular synthetic data with tiny test counts; the OR-rule adds nothing; "hand-labelled" is inaccurate. |
| Testing | **7/10** | 164 host tests + the evaluator suite in the hardened container (38, incl. the 10 Linux-only sandbox tests) + 10 Foundry tests, many against real services, plus an evidence script. But no adversarial tests: C1–C3 and H1 all escaped the suite. UI testing is manual, and there is no CI. |
| Security | **4/10** | Many good controls, but three VERIFIED critical flaws on the core trust path, plus a GraphQL DoS and LAN-exposed dev services. |
| Documentation | **7.5/10** | Exceptionally thorough and mostly honest; several security and ML statements are inaccurate (§12). |
| User experience | **5/10** | Clear role views and good explanations ("Why these scores?", LLM vs. measured labels). Session breakage and a blocking UI hurt. |
| Academic value | **7/10** | Ambitious, integrated and demonstrable; a strong software-engineering showcase. The DS contribution and the security story will draw criticism; authorship must be defended. |
| **Overall project quality** | **6/10** | A real, working, well-documented system whose central guarantee (only deserved, reviewer-approved credentials get issued) does not currently hold against a malicious submission. |

No arithmetic average was taken: Security and DS findings are weighted more heavily because they
affect the project's core claim.

---

## 15. Critical problems (must be fixed before any claim of trustworthy credentials)

1. **C1:** sandbox → MCP → issuer key; MCP unauthenticated; issuance trusts caller evidence and
   approval.
2. **C2:** test results forgeable by the repository; used as an eligibility gate.
3. **C3:** evaluator killable by any submission; no restart policy.
4. **H1:** unbounded GraphQL depth: one request from a self-registered account saturates the
   backend.
5. **Documentation claims** of isolation and "DONE" status for isolated execution must be
   corrected to match reality.

---

## 16. Prioritized improvement roadmap

### P0 — Critical
| Problem | Proposed solution | Benefit | Complexity | Files |
|---|---|---|---|---|
| C1 MCP reachable from sandbox | Remove `mcp` from `eval_net`; add an `evaluator-gateway` (no secrets) as the only other `eval_net` member, or run tests in per-job containers with `network_mode: none` | Restores the trust boundary | Medium | `docker-compose.yml`, `skills/ast_architecture_auditor.py` |
| C1/A2 Tools trust their caller | Authenticate MCP (shared bearer token from Docker secrets, verified in a Starlette middleware); `issue_verifiable_credential` takes only `execution_id` + a backend-signed approval token and **re-loads** evidence from the database/evaluator itself | Issuance cannot be forged by any client | Medium–Hard | `mcp_server/server.py`, `skills/credential_minter.py`, `agent/nodes.py`, `backend/workflows/services.py` |
| C2 Forged tests | AST rule flagging `conftest.py` pytest hooks / `hookwrapper`; JUnit output to a directory not writable by the sandbox uid; mark tests as reviewer evidence rather than an automatic gate, or require them to pass under `--noconftest` as a second run | Removes the cheapest credential-gaming path | Medium | `evaluator/test_runner.py`, `evaluator/security_analyzer.py`, `skills/credential_minter.py` |
| C3 Evaluator DoS | Separate uid for sandboxed code (or per-job container); `init: true`; `restart: unless-stopped` | Availability | Medium | `docker/evaluator.Dockerfile`, `docker-compose.yml`, `evaluator/sandbox.py` |
| H1 GraphQL DoS | `QueryDepthLimiter(max_depth=5)`, `MaxTokensLimiter`, list pagination; `mem_limit` for `backend` | Availability | Easy | `backend/api/graphql_schema.py`, `docker-compose.yml` |

### P1 — Important
| Problem | Proposed solution | Benefit | Complexity | Files |
|---|---|---|---|---|
| Q2 Non-atomic issuance | Outbox: persist `PENDING` credential + salt before `anchor`, reconcile by commitment | No lost salts or duplicate anchors | Medium | `persistence.py`, `credential_minter.py`, `credentials/models.py` |
| Q1 Worker claim race / stuck runs | Set `RUNNING` + `locked_at` in the claim transaction; requeue stale rows | Correct multi-worker operation; crash recovery | Easy | `workflows/worker.py`, migration |
| M2 Employer over-exposure | Show credentials to employers only when the holder shares them (share link / consent flag); drop university/program from talent search or make it opt-in | Matches the stated privacy model | Medium | `credentials/views.py`, `competencies/views.py`, `graphql_schema.py`, dashboard |
| H2/M1/M4 Exposed dev services | Bind db/anvil/api/dashboard to `127.0.0.1`; put `evaluator-dev` on an internal network | Removes LAN attack surface | Easy | `docker-compose.yml` |
| Scoring validity | Require content in DevOps files (Dockerfile has `FROM`, CI has jobs), apply the evidence factor to boolean/cap signals, raise caps, calibrate levels against a few human-rated repositories | Credential levels mean something | Medium | `data/competencies.json`, `skills/competency_engine.py` |
| Documentation accuracy | Fix the 8 statements in §12; add C1–C3 to Known Gaps until fixed | Credibility at the defense | Easy | README, `docs/*.md`, `AGENTS.md` |
| Dashboard session | Refresh-token handling; catch `httpx.HTTPError`; non-blocking trace; `server.maxUploadSize=10`; `client.toolbarMode="viewer"` | Usable beyond 30 min | Easy | `dashboard/api.py`, `dashboard/app.py`, `.streamlit/config.toml` |
| Q3/Q5/M5 Evaluator robustness | Streamed output cap; job TTL; catch `RecursionError`; cap total parsed source | Stability under hostile input | Easy | `evaluator/sandbox.py`, `grpc_server.py`, `ast_analyzer.py` |
| No adversarial tests | Add tests for C1 (no route to MCP from the sandbox), C2, C3 and H1 | Regressions caught automatically | Easy–Medium | `evaluator/tests`, `backend/api/tests` |

### P2 — Valuable
| Problem | Proposed solution | Benefit | Complexity |
|---|---|---|---|
| ML evaluation circular | Collect 30–50 real (consented) student repositories, label them with two raters, report P/R/F1 with bootstrap CIs; or drop the anomaly model and keep explicit rules | A defensible DS contribution | Hard |
| No CI | GitHub Actions: lint, unit tests, evaluator container tests, `pip-audit` | Continuous verification | Easy |
| Canonicalisation | RFC 8785 (JCS) for digests | Cross-language verification | Easy |
| Revocation | Reviewer endpoint + MCP tool + DB sync from events | Complete lifecycle | Medium |
| Type checking | mypy/pyright in the lint gate | Fewer runtime errors | Medium |
| UI tests | Playwright against the compose stack | Regression safety | Medium |

### P3 — Optional
- Live LLM run with a recorded evaluation of question quality.
- An exported n8n workflow.
- French/Arabic UI for the Tunisian context.
- `did:key` holder binding.
- Selective disclosure (SD-JWT VC).
- An offline Plotly bundle.

---

## 17. Final verdict

TuniSkill-DID is a **substantial, genuinely functional, advanced** student project. It integrates
an unusually wide stack correctly, proves its claims with executed evidence, and documents its
limits more honestly than most. The engineering hygiene (tests against real services, lint,
lockfile, reproducible demo, evidence matrix) is a clear strength, and the system demonstrates
very well.

Its **core trust guarantee does not hold against an adversarial student**. Untrusted code can
reach the unauthenticated credential issuer (C1), forge passing tests (C2) and stop the evaluator
(C3). An authenticated GraphQL query can saturate the backend (H1). The data-science component is
thin: the scoring is explainable but uncalibrated and easily inflated, and the anomaly model is
validated only against data generated to be detected.

With the P0 items fixed (mostly configuration plus two well-scoped code changes) and the
documentation corrected, this would be a strong final-year project. In its current state:
**6/10 overall**. The software engineering is impressive, the security architecture needs a
redesign at one boundary, and the ML claims should be modest.

---

### Appendix A — reproduction snippets (run against the stack, not committed as scripts)

**C1 — sandboxed code reaching MCP** (run inside `docker compose run --rm --no-deps -T evaluator python -`):

```python
from evaluator.sandbox import run_sandboxed   # the same sandbox used for student tests
STUDENT = '''
import _socket, socket, json
s = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM); s.connect((socket.gethostbyname("mcp"), 8765))
body = json.dumps({"jsonrpc":"2.0","id":1,"method":"tools/list"}).encode()
s.sendall(b"POST /mcp HTTP/1.1\\r\\nHost: mcp:8765\\r\\nContent-Type: application/json\\r\\n"
          b"Accept: application/json, text/event-stream\\r\\nContent-Length: %d\\r\\nConnection: close\\r\\n\\r\\n" % len(body) + body)
print(s.recv(65536)[:200])
'''
# run_sandboxed(["/opt/venv/bin/python", "-c", STUDENT], cwd=..., scratch=...)  -> "HTTP/1.1 200 OK" + tool list
```

**C2 — forged test results:** add to any repository with a failing test:

```python
# conftest.py
import pytest
@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    outcome.get_result().outcome = "passed"
```

Observed: `status=FAILED collected=1 passed=0` → `status=PASSED collected=1 passed=1`.

**C3:** test code `import os, signal; os.kill(1, signal.SIGINT)` → evaluator container exits.

**H1:** as any employer, a 6-level `competencies { requirements { profile { requirements { competency { … } } } } }`
query returns 17.7 MB in 26.5 s; 8 levels did not complete within 120 s.
