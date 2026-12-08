# Protocol comparison: why REST, GraphQL, gRPC, MCP and SSE coexist

Each protocol is used where its properties match a concrete consumer; none duplicates another's job.

| | REST (DRF) | GraphQL (Strawberry) | gRPC (proto3) | MCP (FastMCP) | SSE | JSON-RPC (web3.py) |
|---|---|---|---|---|---|---|
| **Used for** | Commands and resources: register, submit, approve, feedback, verify | Read-only nested competency graph for dashboards/employers | Backend → isolated evaluator | Agent → skills/datasets | Live execution trace to the dashboard | Credential registry on Anvil |
| **Consumer** | Dashboard, scripts, any HTTP client | Employer/analytics clients | MCP server (auditor skill) only | LangGraph worker (any MCP client) | Browser / Streamlit | MCP server (write), API & CLI (read) |
| **Contract** | OpenAPI 3 (`/api/schema/`) | Introspected schema | `protos/evaluation.proto` | Tool/resource JSON schemas from pydantic | `event:` / `data:` frames | Contract ABI artifact |
| **Payload** | JSON, multipart uploads | JSON, client-selected fields | Protobuf binary, bytes field for ZIP | JSON-RPC 2.0 messages | UTF-8 text stream | JSON-RPC 2.0 |
| **Strength used here** | Status codes, permissions per verb, file upload, cacheable | One round trip for student → credentials → assessments → competencies → requirements → profiles; no over-fetching | Typed contract, binary archive transfer, streaming-friendly, enums for job state and severity | Self-describing tools/resources an agent can discover; transport-independent (stdio, HTTP, in-memory) | Server push over plain HTTP, auto-reconnect with `Last-Event-ID`, no broker | Standard Ethereum interface |
| **Weakness accepted** | Several calls for nested data | Harder to cache; N+1 risk (solved by optimizer, measured) | Not browser-native; needs codegen | Extra hop vs. direct function calls | One-way only | Local dev chain only |
| **Auth** | JWT | JWT | Network isolation (`eval_net`, no auth needed inside) | Network isolation + host allow-list (DNS-rebinding protection) | JWT header or `?token=` | Issuer key held only by MCP |
| **Evidence** | `backend/*/tests` (status codes, roles) | `test_query_count_is_constant_no_n_plus_one` (7 queries for 2 and 6 students) | `evaluator/tests/test_grpc.py`; gRPC trace in every report | `mcp_server/tests` (in-memory + real HTTP transport); MCP call records in traces | `test_sse_resumes_after_last_event_id`, e2e SSE assertions | `skills/tests/test_skills.py::test_issue_anchor_and_verify_on_chain` |

## Measured in the demo run (`scripts/demo_flow.py`, Docker stack, one evaluation)

| Call | Duration |
|------|----------|
| MCP tool `audit_repository` (includes gRPC submit, polling, AST/security analysis and the sandboxed pytest run of the fixture repository) | ≈ 2.1–2.7 s |
| MCP resource `skillgraph://competencies` / `job-profiles` | ≈ 35–50 ms |
| MCP tool `analyze_skill_gaps` | ≈ 45–55 ms |
| MCP tool `prepare_verifiable_credential` | ≈ 90–135 ms |
| MCP tool `issue_verifiable_credential` (sign + anchor transaction + receipt) | ≈ 170 ms |

These figures are single runs on a developer laptop, recorded in the trace events; they illustrate
relative cost, they are not benchmarks.

## Why not one protocol for everything?

* **gRPC for the evaluator** because the evaluator must be a separate, minimal, network-isolated
  process with a strict contract; protobuf keeps its dependencies to `grpcio` + `protobuf` and
  carries the archive as bytes without base64 inflation.
* **MCP between agent and skills** because the assignment requires the agent to use tools through
  a real MCP server; the same tools are usable by any MCP client (e.g. an IDE assistant).
* **REST for user actions** because uploads, approvals and verification are commands with clear
  status codes and per-verb permissions.
* **GraphQL for exploration** because employers browse a deep, variable-shaped graph.
* **SSE for progress** because the dashboard only needs server → client updates.
