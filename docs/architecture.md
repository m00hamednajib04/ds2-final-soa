# Architecture

Diagrams: [architecture.mmd](architecture.mmd) (deployment), [uml-class.mmd](uml-class.mmd),
[uml-sequence.mmd](uml-sequence.mmd). Protocol choices: [protocol-comparison.md](protocol-comparison.md).

## 1. Components

| Component | Code | Process / container | Responsibility |
|-----------|------|---------------------|----------------|
| Django API | `backend/` | `backend` (Daphne ASGI, :8001) | Auth (JWT), RBAC, REST, GraphQL, SSE, public credential verification, DID resolution. Never runs student code. |
| Workflow worker | `backend/workflows/worker.py`, `agent/` | `worker` | Claims queued executions from PostgreSQL and drives the LangGraph `StateGraph`; persists results. |
| SkillGraphMCP | `mcp_server/`, `skills/` | `mcp` (:8765, streamable HTTP) | Exposes the taxonomy and job profiles as MCP resources and the three skills as MCP tools. Only app service on `eval_net`; only holder of the issuer key. |
| Evaluator | `evaluator/`, `protos/evaluation.proto` | `evaluator` (gRPC :50051, internal network) | Safe archive extraction, AST + security analysis, test execution in a resource-limited sandbox, structured report. |
| Chain | `blockchain/` | `anvil` (:8546) + one-shot `deployer` | `SkillCredentialRegistry` stores salted commitments; web3.py client. |
| Dashboard | `dashboard/` | `dashboard` (:8502) | Streamlit + Plotly UI. Talks only to the Django API (REST + SSE). |
| Database | — | `db` (PostgreSQL 16, :5433) | Domain tables and LangGraph checkpoints (`checkpoints`, `checkpoint_writes`, `checkpoint_blobs`). |
| n8n (optional) | `backend/workflows/webhooks.py` | `n8n` (profile `n8n`) | Receives `evaluation.completed` / `credential.issued` webhooks with ids only. Not part of agent reasoning. |

## 2. Request flow (happy path)

1. The student uploads a ZIP or an `https` Git URL (`POST /api/v1/submissions/`). The API validates it
   (size, member count, path traversal, symlinks, URL host/ref) and creates `ProjectSubmission`,
   `EvaluationRun` (attempt n) and `AgentExecution` (`QUEUED`). Nothing is executed in the request.
2. The worker claims the execution with `SELECT … FOR UPDATE SKIP LOCKED` and starts a LangGraph
   thread (`thread_id` = `AgentExecution.thread_id`) with a `PostgresSaver` checkpointer.
3. Graph nodes call SkillGraphMCP over the real MCP protocol (streamable HTTP). `audit_repository`
   sends the archive bytes to the evaluator over gRPC (`SubmitEvaluation` → `GetEvaluationStatus`
   polling → `GetEvaluationResult`). Git URLs are cloned by the worker (fixed argv, no shell,
   hooks disabled) and re-packed deterministically before this step.
4. Every node update is written as `AgentTraceEvent` rows; the SSE endpoint streams them to the
   dashboard.
5. If the evaluation is eligible, `human_approval` calls `interrupt()`: the thread state stays in
   PostgreSQL and the execution becomes `AWAITING_APPROVAL`. A REVIEWER decides via REST; the
   worker resumes the thread with `Command(resume=decision)`, possibly in another process.
6. `issue_credential` signs the VC, computes the salted commitment and anchors it on Anvil; the
   receipt is persisted. Anyone holding `{credential, salt}` can verify it (API, GraphQL, or
   `scripts/verify_credential.py` without the server).

## 3. LangGraph workflow

```
START → intake ─┬─▶ evaluate_repository ◀─┐ retry (max 2 attempts)
                │        │ error ──────────┘
                │        ▼
                │  extract_competencies → analyze_skill_gaps → generate_defense_questions
                │                                                   ▲            │
                │                                     revise (≤ 2) └─ review_defense_questions
                │                                                                 │
                │                                                       check_eligibility
                │                                            eligible ┌──────────┴─────────┐ not eligible
                │                                                     ▼                    │
                │                                              human_approval (interrupt)  │
                │                                       APPROVE ┌────┴──── REJECT         │
                │                                               ▼          │               │
                │                                       issue_credential   │               │
                └──────────────────────────────────────────────▶ final_report ◀────────────┘ → END
```

* **State** (`agent/state.py`): `TypedDict` with submission/student ids, evaluation evidence,
  findings, competency scores, alignments, skill gaps, learning plan, anomaly verdict, messages,
  MCP call records, defense questions, approval and credential status, error, trace.
  `trace`, `mcp_calls` and `messages` use an `operator.add` reducer (append-only).
* **Runtime context** (`AgentContext`, not checkpointed): MCP client, question generator, archive
  loader. Nodes receive it through `Runtime[AgentContext]`.
* **Routing** (`agent/routing.py`): pure functions, unit-tested.
* **Correction loop**: `review_defense_questions` applies deterministic checks (count 3–7, ends with
  `?`, no duplicates, every `evidence_ref` must exist in the measured evidence, known competency
  codes). Failing questions go back to the generator with the issues as feedback; after the third
  failing review the deterministic fallback set is used.
* **LLM**: `LLM_PROVIDER=groq|ollama|none`. Output is validated with pydantic; timeouts, HTTP errors
  and invalid JSON raise `LLMError` and the node falls back to deterministic templates. Every
  question is stored with `source=LLM|FALLBACK`. Generated text never overwrites measured evidence.

## 4. Data ownership

* PostgreSQL is the system of record. The dashboard has no database access.
* The chain stores only `commitment`, `schemaHash`, issuer address, block timestamp and revocation
  flag (see [credential-model.md](credential-model.md)).
* The salt is stored server-side (`VerifiableCredential.salt`) and returned only to the holder.

## 5. Networks and trust boundaries

| Boundary | Enforcement |
|----------|-------------|
| Internet → evaluator | `eval_net` is `internal: true`; the evaluator is attached only to it. |
| Student code → host | Evaluator container: uid 10001, read-only rootfs, tmpfs `/tmp`, `cap_drop: ALL`, `no-new-privileges`, mem 1.5 GB, 1.5 CPU, 256 pids. Per-run `setrlimit` sandbox. See [security.md](security.md). |
| Secrets | Issuer key only in `mcp` and `deployer`. Django secret only in `backend`/`worker`. The evaluator receives no secrets. |
| Users → data | JWT + role checks on every non-public endpoint; querysets filtered per role. |

## 6. Why a database worker and SSE

* No Celery/Redis (DECISIONS D3): PostgreSQL row locking is enough for this workload; one fewer
  service to secure and operate.
* SSE over persisted events (D6): Django Channels without Redis cannot broadcast across processes,
  and trace events must be persisted anyway for inspection. SSE supports `Last-Event-ID` resume.
