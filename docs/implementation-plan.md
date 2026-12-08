# Implementation plan

| Milestone | Requirements covered | Main risk | Mitigation |
|-----------|----------------------|-----------|------------|
| M0 Foundation | docs, conventions, config | scope drift | AGENTS.md track rule |
| M1 Django + auth | AbstractUser, 4 roles, JWT, RBAC, PostgreSQL | migration of custom user later | user model before first migration |
| M2 Domain + REST | 13+ models, constraints, submission/feedback/credential endpoints, OpenAPI | permission leaks | per-role tests |
| M3 GraphQL | nested competency graph, batching | N+1 | query-count test |
| M4 Evaluator + gRPC | proto3 contract, isolated worker, limits | Windows host has no `setrlimit` | sandbox tests run inside the Linux evaluator container |
| M5 AST/security | findings with rule/severity/file/line/evidence/remediation | false positives | labelled corpus + P/R/F1 |
| M6 Competency + ML | taxonomy, job profiles, alignment, gaps, IsolationForest, P/R/F1 | inflated claims | synthetic data labelled as such |
| M7 MCP + skills | ≥2 resources, ≥2 tools, 3 skills | tools not really used | agent calls tools over MCP protocol |
| M8 LangGraph | typed state, routing, review loop, Postgres checkpoint, approval interrupt, LLM + fallback | non-determinism | fallback default, LLM output validated |
| M9 Credentials + chain | VC, DID, Solidity, Anvil, receipts, verification, privacy | PII leak on-chain | test decodes on-chain data |
| M10 Dashboard + SSE | student/employer/reviewer views, map, live trace | fake data | dashboard reads only API data |
| M11 Docker | compose with health checks, optional n8n | port clashes | non-default host ports |
| M12 Docs + evidence | UML, architecture, methodology, evidence matrix | optimistic statuses | evidence re-run before marking DONE |
