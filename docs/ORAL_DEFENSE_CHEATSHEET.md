# Oral Defense Cheat Sheet & Live Code Walkthrough — TuniSkill-DID (Track 06)

> **Purpose:** Prepare for the 5.0 / 20 points **Individual Oral Defense, Live Code Walkthrough & Q&A Mastery** (PDF Table 3, Criterion 7.1) without reading slides.

---

## 1. Two-Minute Architecture Pitch (Memorize This Flow)

1. **Ingress (Django 6 / Daphne on `:8001`):**
   - Students register with a pseudonymous `did:tuniskill:<hex>` DID and submit a Python ZIP or HTTPS Git URL to `POST /api/v1/submissions/`.
   - Employers & dashboards query nested competency graphs (`Student → Credential → EvaluationRun → Assessments → Requirements → JobProfiles`) in a single round-trip via **Strawberry GraphQL** (`/graphql/`) with `DjangoOptimizerExtension` (constant SQL query count) + `QueryDepthLimiter(max_depth=7)`.
2. **Async Queue & Stateful LangGraph Worker (`backend/workflows/worker.py`, `agent/graph.py`):**
   - No Celery/Redis needed: PostgreSQL acts as both the domain DB and the LangGraph `PostgresSaver` checkpoint store.
   - `worker.claim_next()` uses `SELECT ... FOR UPDATE SKIP LOCKED` and atomically marks the execution `RUNNING`.
   - The 10-node cyclic `StateGraph` runs: `intake` → `evaluate_repository` (retry loop ≤ 2) → `extract_competencies` → `analyze_skill_gaps` → `generate_defense_questions` ⇄ `review_defense_questions` (correction loop ≤ 3) → `check_eligibility` → `human_approval` (**LangGraph `interrupt()`**) → `issue_credential` → `final_report`.
3. **MCP Boundary (`mcp_server/server.py` on `:8765`, `SkillGraphMCP`):**
   - Protected by `_BearerAuthMiddleware` (`MCP_AUTH_TOKEN`).
   - Exposes 4 resources (`skillgraph://...`) and 6 tools wrapping the **3 Track 6 Skill classes**:
     - `PythonASTArchitectureAuditorSkill` (`skills/ast_architecture_auditor.py`)
     - `JobMarketSkillGapAnalyzerSkill` (`skills/job_market_analyzer.py`)
     - `W3CVerifiableCredentialMinterSkill` (`skills/credential_minter.py`)
4. **Isolated Evaluator Sandbox (`evaluator/grpc_server.py` on `eval_net:50051`):**
   - Binary `proto3` gRPC (`protos/evaluation.proto`). Runs as non-root `uid 10001`, read-only rootfs, `cap_drop ALL`, `no-new-privileges`, `init: true`, `restart: unless-stopped`, internal network only.
   - Never imports student code during static analysis (`ast.parse`); runs `pytest` under Linux `setrlimit` and flags `conftest.py` test-hook tampering (`TSK-S114`, HIGH).
5. **Blockchain & Privacy (`blockchain/contracts/SkillCredentialRegistry.sol`, Foundry Anvil `:8546`):**
   - Only **68 bytes** of calldata (`anchor(bytes32 commitment, bytes32 schemaHash)`) go on-chain — **zero PII**.
   - Verifiers receive `{credential, salt}` off-chain and verify EIP-191 signature + salted keccak commitment + non-revoked status via REST, GraphQL, or `scripts/verify_credential.py`.
6. **Boundary Automation & Cockpit (`n8n :5679` & Streamlit `:8502`):**
   - Streamlit streams live LangGraph/MCP events via **SSE** (`/api/v1/executions/{id}/events/`).
   - Django emits ID-only outbound webhooks (`credential.issued`, `credential.revoked`, etc.) to `n8n` (`workflows/tuniskill_n8n_boundary_workflow.json`).

---

## 2. Live Code Walkthrough Map ("Open File X and Show Me Y")

| If Prof. Bayoudhi asks to see… | Exact File & Symbol to Open |
|---|---|
| Custom User & 4 Track 6 Roles | `backend/accounts/models.py` → `Role(TextChoices)` (`STUDENT`, `EMPLOYER`, `REVIEWER`, `AGENT_SERVICE`) & `User` |
| Domain Models, CheckConstraints & Indexes | `backend/submissions/models.py`, `backend/competencies/models.py`, `backend/credentials/models.py` |
| JWT Claims & RBAC Permissions | `backend/accounts/permissions.py` (`roles()`), `backend/accounts/serializers.py` |
| GraphQL N+1 Fix & Depth DoS Guard | `backend/api/graphql_schema.py` → `DjangoOptimizerExtension`, `QueryDepthLimiter(max_depth=7)`, `MaxTokensLimiter(1200)` |
| gRPC Contract & Isolated Server | `protos/evaluation.proto` → `EvaluationService`; `evaluator/grpc_server.py` (`_evict_expired_jobs`), `evaluator/sandbox.py` |
| AST Complexity & Security Rules | `evaluator/ast_analyzer.py` (`COMPLEXITY_WARN=10`, `COMPLEXITY_HIGH=20`), `evaluator/security_analyzer.py` (`TSK-S101`..`TSK-S114`) |
| ML Anomaly Detector & Metrics | `skills/anomaly.py` (`IsolationForest` + z-score), `scripts/evaluate_models.py`, `reports/ml_metrics.json` |
| LangGraph StateGraph & `interrupt()` | `agent/graph.py` (`build_graph`), `agent/nodes.py` (`human_approval`), `agent/routing.py` |
| `SkillGraphMCP` + 3 Skill Classes | `mcp_server/server.py` (`create_server`, `_BearerAuthMiddleware`), `skills/ast_architecture_auditor.py`, `skills/job_market_analyzer.py`, `skills/credential_minter.py` |
| Live LLM (Groq/Ollama) + Voice Oral Q&A | `agent/llm.py` (`LLMQuestionGenerator`, `transcribe_audio_bytes`, `evaluate_oral_answer`), `backend/submissions/views.py` (`OralDefenseRespondView`), `dashboard/voice.py` |
| Solidity Contract & Web3 Client | `blockchain/contracts/SkillCredentialRegistry.sol` (`anchor`, `verify`, `revoke`), `blockchain/client.py` |
| Credential Revocation Endpoint | `backend/credentials/views.py` → `CredentialRevokeView` (delegates to MCP `revoke_verifiable_credential`) |
| n8n Boundary Workflow | `workflows/tuniskill_n8n_boundary_workflow.json` & `backend/workflows/webhooks.py` |

---

## 3. Live Parameter Modification Cheat Sheet ("Change X Right Now")

If asked to modify a parameter live during the defense:

1. **Change Cyclomatic Complexity Thresholds:**
   - File: `evaluator/ast_analyzer.py` (`COMPLEXITY_WARN = 10`, `COMPLEXITY_HIGH = 20`)
2. **Change GraphQL Max Nesting Depth:**
   - File: `backend/api/graphql_schema.py` → `QueryDepthLimiter(max_depth=7)`
3. **Change Credential Eligibility Minimum Competencies:**
   - File: `skills/credential_minter.py` → `MIN_COMPETENCIES_AT_LEVEL_2 = 3` and `eligibility()`
4. **Change IsolationForest Contamination / Z-Score Threshold:**
   - File: `skills/anomaly.py` → `CONTAMINATION = 0.1`, `Z_THRESHOLD = 4.0`
5. **Switch Oral-Defense Question Generator & Voice Evaluator Between Fallback / Groq / Ollama:**
   - File: `.env` → `LLM_PROVIDER=groq` + `GROQ_API_KEY=...` (or `LLM_PROVIDER=ollama` + `OLLAMA_BASE_URL=...`), then `docker compose up -d worker backend dashboard`.
   - Voice UI: Streamlit `report_view()` runs `"Practice Oral Defense"` (Web Speech `speechSynthesis` TTS + `st.audio_input` -> `/api/v1/evaluations/{run_id}/oral-defense/`), and Reviewer approval queue supports multi-language Whisper dictation (`dashboard/voice.py`).

---

## 4. Direct Answers to Tough Professor Questions

- **Q: Why use REST AND GraphQL AND gRPC AND MCP instead of just REST?**
  - **A:** Each solves a different boundary problem: **REST** handles file uploads (ZIP), auth, approvals, and OpenAPI CRUD; **GraphQL** lets employers/dashboards fetch deep nested graphs in constant SQL queries (via `DjangoOptimizerExtension`) without N+1 round-trips; **gRPC (`proto3`)** enforces a strict binary contract across the untrusted-code container boundary; **MCP** decouples the LangGraph agent from domain tools/resources with Pydantic validation and Bearer auth.
- **Q: How do you prevent a student from leaking secrets or forging `pytest` results?**
  - **A:** The evaluator runs as `uid 10001` with a read-only rootfs, `cap_drop ALL`, `setrlimit`, and no secrets in env; `SkillGraphMCP` requires `MCP_AUTH_TOKEN` so sandboxed code cannot call issuance tools; `TSK-S114` flags `conftest.py` hook overrides (`pytest_runtest_makereport`, `hookwrapper`) as `HIGH` severity, blocking credential eligibility; and final issuance always requires human `REVIEWER` approval via `interrupt()`.
- **Q: Is the blockchain commitment a true Zero-Knowledge Proof (Circom/SnarkJS)?**
  - **A:** No — it is a **salted keccak256 hash commitment** (`keccak256(salt || canonical_vc_hash)`), which keeps all PII off-chain (68 bytes calldata) while verification requires revealing `{credential, salt}` to the verifier. That aligns with the PDF §4.4 option (*"deterministic Python commitment verifier"*), and upgrading to SD-JWT or Circom/Groth16 is a clean next step.
- **Q: Why is `PostgresSaver` better than `MemorySaver` in LangGraph?**
  - **A:** Because `human_approval` uses `interrupt()`, which pauses execution for minutes or hours until a reviewer posts an `APPROVE`/`REJECT` decision. With `PostgresSaver`, the worker process can restart completely and `resume_thread()` still restores the exact `AgentState`.
- **Q: How is the ML anomaly detector evaluated, and what are its limits?**
  - **A:** `IsolationForest(contamination=0.1)` OR `|z| > 4` is evaluated on a held-out split of 132 synthetic samples (`P=0.5556`, `R=1.0`, `F1=0.7143`, `reports/ml_metrics.json`). Because the dataset is synthetic, we deliberately treat the anomaly flag as an **advisory signal for human reviewers**, never as an automatic score penalty.
