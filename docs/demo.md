# Demonstration script

Reproducible without manual database or chain operations. Commands are given for PowerShell (the
same commands work in bash). Allow ~2 minutes for the first image build.

## 0. Start from a clean environment

```powershell
docker compose down -v --remove-orphans
docker compose up -d --build --wait
docker compose ps
```

Expected: `db`, `anvil`, `evaluator`, `mcp`, `backend`, `dashboard` healthy, `worker` running,
`deployer` exited (0) after printing `deployed SkillCredentialRegistry at 0x…`.

## 1. Scripted end-to-end run (API only)

```powershell
uv run python scripts/demo_flow.py                    # eligible repo → approve → anchor → verify
uv run python scripts/demo_flow.py --repo vulnerable_app   # not eligible, no approval gate
uv run python scripts/demo_flow.py --reject           # reviewer rejects at the gate
```

The first command shows, in order, the 12 demonstration steps:

| # | Step | What you see |
|---|------|--------------|
| 1 | Register a student | `student DID: did:tuniskill:…` (random, pseudonymous) |
| 2 | Submit a sample repository | `submitted <uuid> -> execution N` |
| 3 | Start evaluation | trace `[1] intake …` streamed over SSE |
| 4 | gRPC communication | `[3] evaluate_repository MCP tool audit_repository (… ms)`; full RPC list in the report (`grpc_trace`: SubmitEvaluation → GetEvaluationStatus → GetEvaluationResult) |
| 5 | AST and security findings | `0 findings, tests PASSED` (good repo) / `18 findings, tests FAILED` (vulnerable repo) |
| 6 | Competency mapping | `top: OOP=87, DEVOPS=85, PY_CORE=76` and the level table |
| 7 | Job-market skill gaps | `best match EU-GRAD-SWE 100.0%, 7 gaps` |
| 8 | Oral-defense questions | `5 questions from FALLBACK` (or `LLM` when configured), `review … approved` |
| 9 | Approve issuance | `paused: awaiting reviewer approval`, then `reviewer decision APPROVE` |
| 10 | Anchor the commitment | `anchored in block N`, tx hash, commitment |
| 11 | Verify the credential | `employer verification: valid=True`; tampered copy `valid=False` |
| 12 | Dashboard | see §2 |

Independent checks of the issued credential (no TuniSkill server involved):

```powershell
uv run python scripts/verify_credential.py reports/demo-credential-package.tmp.json
uv run python scripts/inspect_onchain.py reports/demo-credential-package.tmp.json
```

`inspect_onchain.py` prints the raw calldata (`anchor(commitment, schemaHash)`, 68 bytes) and the
`CredentialAnchored` log, and confirms the subject DID and competency names are absent.

## 2. Dashboard walk-through (http://localhost:8502)

```powershell
uv run python scripts/seed_demo.py
```

Creates `demo-student` and `demo-employer` (password `TuniSkill-Demo-2026!`, override with
`DEMO_PASSWORD`) and submits both fixture repositories. Reviewer: `reviewer` /
`reviewer-demo-pass` (`REVIEWER_PASSWORD`).

1. **Student** (`demo-student`) → *My evaluations*: "Seed vulnerable_app" shows tests FAILED,
   18 findings, the anomaly flag, competency radar vs. a selectable job profile, TN/EU alignment
   bars, skill gaps with explanations, the learning plan, the gRPC exchange, and the defense
   questions tagged `FALLBACK`/`LLM`. *Submit project* → upload a ZIP and watch the live trace.
2. **Reviewer** (`reviewer`) → *Approval queue*: "Seed good_library" shows `eligible` and the same
   report; add mentor feedback, click **Approve**; the live trace shows `issue_credential` and
   `COMPLETED`. *Credentials & transactions* lists tx hashes; *System* shows service health, ML
   metrics and the Tunisian governorate reference map.
3. **Student** → *My credentials*: receipt (block, tx), download the credential package.
4. **Employer** (`demo-employer`) → *Talent search*: the pseudonymous candidate with radar,
   alignment and mentor feedback; *Verify a credential*: paste the package → VALID; change one
   level in the JSON → NOT VALID.

## 3. Optional: LLM-generated questions

```powershell
$env:LLM_PROVIDER="groq"; $env:GROQ_API_KEY="<your key>"; docker compose up -d worker
# or a local Ollama: $env:LLM_PROVIDER="ollama"; $env:LLM_MODEL="llama3.1"
```

Questions are then tagged `LLM`; any timeout or invalid output falls back automatically and is
visible in the trace (`fallback_reason`).

## 4. Optional: n8n boundary webhook

```powershell
docker compose --profile n8n up -d n8n      # UI on http://127.0.0.1:5679
$env:N8N_WEBHOOK_URL="http://n8n:5678/webhook/tuniskill"; docker compose up -d worker
```

Create a Webhook node with path `tuniskill` in n8n; it receives `evaluation.completed` and
`credential.issued` events carrying ids only.
