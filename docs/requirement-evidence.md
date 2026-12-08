# Requirement evidence matrix

**Verification session:** 2026-12-05, Windows 11 + Docker Desktop, Python 3.13.2.
All evidence below was generated or re-run in this session by `bash scripts/collect_evidence.sh`
(which starts with `docker compose --profile dev down -v`, wiping the database and the chain) plus a
manual browser check of the dashboard against the same stack. Raw outputs are committed in
[`reports/evidence/`](../reports/evidence/); `E01` … `E13` below refer to those files:

| Id | File | Content |
|----|------|---------|
| E01 | `01-clean-start.txt` | `down -v`, `up -d --build --wait`, `ps -a` (all healthy, deployer exit 0), deployer/backend logs (migrations, dataset load, service users), `/healthz/` |
| E02 | `02-demo-approve.txt` | `demo_flow.py --repo good_library`: register → submit → live SSE trace → approval → anchor → verify valid / tampered invalid |
| E03 | `03-demo-not-eligible.txt` | `demo_flow.py --repo vulnerable_app`: 18 findings, tests FAILED, anomaly flag, NOT_ELIGIBLE without approval gate |
| E04 | `04-demo-reject.txt` | `demo_flow.py --reject`: reviewer REJECT → REJECTED, no credential |
| E05 | `05-verify-independent.txt` | `verify_credential.py` (chain only, no TuniSkill server): valid package `valid: true`, tampered package `valid: false` (exit 1, expected) |
| E06 | `06-onchain-privacy.txt` | `inspect_onchain.py`: raw calldata (68 bytes) and log of the anchor transaction; 13 forbidden values searched, none found |
| E07 | `07-checkpoints.txt` | SQL on the compose database: 3 LangGraph threads, 33 checkpoints, joined to the 3 executions |
| E08 | `08-pytest.txt` | `pytest -v -rs` on the host against real PostgreSQL, Anvil and the containerised evaluator: **164 passed, 10 skipped** (sandbox tests, Linux only → E09) |
| E09 | `09-evaluator-container.txt` | evaluator suite inside the hardened container: **38 passed, 1 skipped** (host-only behaviour), all 10 sandbox tests passed; `id` → uid 10001 |
| E10 | `10-contract.txt` | `forge build` + **10 Foundry tests passed** (in Docker) |
| E11 | `11-lint-build.txt` | `ruff check` (all passed), `ruff format --check` (162 files formatted), proto stubs up to date, contract artifact up to date |
| E12 | `12-ml-metrics.txt` | `evaluate_models.py`: security analyser and anomaly detector P/R/F1; `reports/ml_metrics.json` unchanged (reproducible) |
| E13 | `13-dashboard.txt` | `seed_demo.py` output + observation log of the browser check (reviewer, employer, student, public verify) |

Status rules (from the assignment): DONE only with evidence from this session; partial functionality,
mocks standing in for a real integration, or missing evidence → **NOT DONE**.

## 1. Rubric matrix

| Requirement | Evidence | Status |
|---|---|---|
| JWT authentication | E08 `test_student_registration_login_refresh_and_me` (register → login → refresh → `/me`), `test_bad_credentials_and_missing_token`; E02 register + login through the live API | DONE |
| Four-role RBAC | E08 `test_role_permission_matrix[AllowStudent/Employer/Reviewer/AgentService]`, `test_privileged_roles_cannot_self_register[REVIEWER/AGENT_SERVICE/ADMIN]`, `test_submission_visibility_by_role`, `test_employer_cannot_stream_executions`, GraphQL `test_role_scoping` | DONE |
| REST submission API | E08 `test_student_submits_git_url_and_execution_is_queued`, `test_student_uploads_zip_and_hash_is_recorded`, invalid URL / unsafe archive cases (15 parametrised), `test_mentor_feedback_reviewer_writes_owner_reads`, `test_approval_flow`, `test_openapi_schema_available`; E02–E04 live requests | DONE |
| GraphQL batching | E08 `test_query_count_is_constant_no_n_plus_one` (same query count for 2 and 6 students over student → credentials → assessments → competencies → requirements → profiles), `test_nested_query_returns_competency_graph` | DONE |
| gRPC ingestion | E08 `test_full_rpc_cycle_returns_structured_result`, `test_rpc_errors`, `test_auditor_runs_over_grpc_and_scores_competencies` (real evaluator container); E02 `audit_repository` 2191 ms with the report's `grpc_trace` (SubmitEvaluation → GetEvaluationStatus → GetEvaluationResult) | DONE |
| AST architecture audit | E08 `test_ast_analyzer.py` (7 tests: complexity, nesting, structure, syntax errors, imports, cycles, tests), `test_good_repository_report`, `test_vulnerable_repository_report`, `test_reports_are_distinguishable_and_reproducible`; E02/E03 fixture reports (0 vs 18 findings, same digest `dfc00f99…` in E02 and E13) | DONE |
| Security audit | E09 `test_findings_have_full_structure`, `test_secret_values_are_redacted_in_evidence`, `test_corpus_precision_recall_f1`; E12 corpus TP 22 / FP 1 / FN 3, P 0.9565 R 0.88 F1 0.9167 (misses listed) | DONE |
| Competency mapping | E08 `test_score_is_sum_of_explained_contributions`, `test_scoring_is_deterministic`, `test_evidence_factor_limits_inverse_signals_for_tiny_code`, `test_level_bands[*]`; E02 levels (OOP 5, DEVOPS 5, PY_CORE 4, …) | DONE |
| ML evaluation | E12 IsolationForest P 0.5556 R 1.0 F1 0.7143; z-score baseline P 0.8333 R 0.5 F1 0.625; production rule P 0.5556 R 1.0 F1 0.7143 (132 held-out synthetic samples); E08 `test_held_out_metrics_are_reported`, `test_bulk_generated_code_is_flagged`; E03 anomaly flag on the vulnerable fixture | DONE (synthetic data, G7) |
| LangGraph | E02/E03/E04 executed traces: 17 / 13 / 15 events through intake … final_report on three different routes; E08 `test_graph_structure_has_cycles_and_branches`, `test_evaluation_retry_cycle`, `test_question_correction_loop`, `test_happy_path_interrupt_persist_resume_issue` | DONE |
| PostgreSQL checkpointing | E07 3 threads / 33 checkpoints in the `checkpoints` table, per execution 12 (approved) / 10 (not eligible) / 11 (rejected); E02/E04 the worker resumes the checkpointed thread after the REST decision; E08 `test_happy_path_interrupt_persist_resume_issue` (new graph + new saver resumes the thread), `test_full_workflow_through_django` | DONE |
| MCP Resources | E02 trace `MCP resource skillgraph://competencies (40.5 ms)`, `skillgraph://job-profiles (74.7 ms)`; E08 `test_resources_readable`, `test_capabilities_listed`, `test_streamable_http_lists_and_calls_tools` (real HTTP transport) | DONE |
| MCP Tools | E02 trace `audit_repository`, `analyze_skill_gaps`, `prepare_verifiable_credential`, `issue_verifiable_credential` invoked by the agent over streamable HTTP; E08 `test_audit_then_gap_tools`, `test_credential_tools_end_to_end`, `test_tool_errors_are_reported` | DONE |
| Three skills | E08 `skills/tests/test_skills.py` (9 tests: auditor ×3, gap analyzer ×2, minter ×4) + `test_competency_engine.py`, `test_job_market.py`, `test_vc.py`, `test_anomaly.py` | DONE |
| VC generation | E08 `test_structure_follows_vc_data_model_2`, `test_signature_roundtrip_and_tamper_detection`, `test_structure_errors_and_pii_guard`, `test_issue_anchor_and_verify_on_chain`; E02 credential `urn:uuid:a17f8690-…` verified valid, tampered copy invalid | DONE (VC-shaped, not W3C-interoperable, G1) |
| Blockchain | E01 deployer tx `0x15e651fc…` (block 1); E02/E06 anchor tx `0xadc17dd6…` block 2 status 1; E05 on-chain `verify` record (exists, issuer, not revoked); E10 10 Foundry tests; E08 `test_tampering_wrong_salt_and_revocation_detected` | DONE |
| Privacy | E06 decoded calldata = `anchor(commitment, schemaHash)` only, log topics = event, commitment, issuer; subject DID, DID suffix, competency names and extra values not found; E08 `test_issue_anchor_and_verify_on_chain` (calldata length and content), `test_credential_salt_only_visible_to_holder` | DONE |
| Dashboard | E13 browser check: reviewer approval with live trace to COMPLETED, credentials list, system status; employer talent search; public verification VALID; student credentials; governorate context map; E08 `dashboard/tests` (7 tests incl. `AppTest` render) | DONE (manual UI check, G15) |
| Streaming | E02 trace printed live from the SSE endpoint while the workflow ran; E08 `test_sse_resumes_after_last_event_id`, `test_employer_cannot_stream_executions`, SSE assertions in `test_full_workflow_through_django`, `test_client_login_and_stream_over_mock_transport` (client parser); E13 live trace in the dashboard | DONE |
| Docker | E01 clean start from wiped volumes: 7 services healthy/running, deployer exited 0, `/healthz/` 200; E09 evaluator runs as uid 10001 | DONE |
| Documentation | Files present: README, AGENTS (incl. Known Gaps G1–G19), CLAUDE, DECISIONS (D1–D19), ASSUMPTIONS, `docs/` architecture, api, protocol-comparison, evaluation-methodology, competency-taxonomy, credential-model, security, demo, handoff-report, this file; Mermaid diagrams `architecture.mmd`, `uml-class.mmd`, `uml-sequence.mmd` (parsed and rendered with Mermaid 11 during this session) | DONE |

## 2. Definition of Done checklist (assignment § 2)

### Backend
| Requirement | Evidence | Status |
|---|---|---|
| Django 6 application starts | E01 Daphne listening, `/healthz/` 200 | DONE |
| Custom AbstractUser | E08 `test_role_constraint_enforced_in_database`, `test_student_did_constraint` (`accounts.User`) | DONE |
| Four roles STUDENT/EMPLOYER/REVIEWER/AGENT_SERVICE | E01 `created reviewer (REVIEWER)`, `created agent-service (AGENT_SERVICE)`; E08 role matrix | DONE |
| JWT registration, login, refresh | E08 `test_student_registration_login_refresh_and_me` | DONE |
| Role-based authorization tested | E08 role matrix, visibility and scoping tests (see above) | DONE |
| PostgreSQL migrations apply | E01 `Applying … OK` on an empty database; E08 test database built by migrations | DONE |
| TextChoices, indexes, constraints | E08 `test_role_constraint_enforced_in_database`, `test_submission_source_constraint_in_database`, `test_feedback_rating_constraint`, `test_approved_decision_requires_reviewer_constraint`, `test_assessment_and_gap_constraints`, `test_gap_must_be_below_required` | DONE |
| REST submission and feedback endpoints | see rubric row "REST submission API" | DONE |
| GraphQL nested competency relationships | E08 `test_nested_query_returns_competency_graph`, `test_job_profiles_by_market`, `credentialVerification` in `test_full_workflow_through_django` | DONE |
| GraphQL batching prevents N+1 | E08 `test_query_count_is_constant_no_n_plus_one` | DONE |
| gRPC documented proto3 contract | `protos/evaluation.proto`; E11 stubs up to date | DONE |
| gRPC with the isolated evaluation worker | E08 `test_full_rpc_cycle_returns_structured_result`; E02 | DONE |

### Evaluation engine
| Requirement | Evidence | Status |
|---|---|---|
| Students can submit repositories (ZIP and Git URL) | E08 ZIP and Git URL submission tests, `test_clone_local_repo_and_pack_deterministically` (real `git clone`); E02 ZIP via API | DONE |
| Repository inputs validated | E08 `test_invalid_repository_urls_rejected[*]` (9), `test_unsafe_archives_rejected[*]` (4), `test_archive_without_python_and_oversize_rejected`, `test_exactly_one_source_required`; E09 `test_path_traversal_rejected[*]`, `test_symlink_rejected`, `test_zip_bomb_ratio_rejected`, `test_sha_mismatch_and_garbage_rejected` | DONE |
| Evaluation outside the Django process | E01 separate `evaluator` container; E02 evaluation through MCP → gRPC | DONE |
| Resource-limited and isolated execution | E09 `test_runs_as_non_root`, `test_root_is_refused`, `test_wall_clock_timeout_kills_process_group`, `test_cpu_limit`, `test_memory_limit`, `test_file_size_limit`, `test_network_blocked`, `test_environment_is_scrubbed`, `test_cannot_write_outside_workspace` | DONE |
| Python AST architecture analysis | E08 `test_ast_analyzer.py` | DONE |
| Security-pattern analysis with structured findings | E09 `test_findings_have_full_structure` | DONE |
| Cyclomatic complexity | E08 `test_complexity_counts_decision_points`, `test_nested_functions_measured_separately` | DONE |
| Test results captured | E09 `test_real_student_tests_pass_and_fail_as_expected`; E02 `tests PASSED` (4 passed), E03 `tests FAILED` | DONE |
| Evaluation reports persisted | E08 `test_report_contains_all_sections_and_respects_ownership`, `test_full_workflow_through_django`; E13 report read back from the API | DONE |
| Evaluations reproducible | E08 `test_reports_are_distinguishable_and_reproducible`; E02 and E13 (separate submissions of the same fixture) share digest `dfc00f99…` and identical scores | DONE |

### Competency analysis
| Requirement | Evidence | Status |
|---|---|---|
| Competency taxonomy | E01 `taxonomy 1.0.0: 9 competencies`; E08 `test_datasets_are_valid_and_versioned` | DONE |
| Evidence maps to competencies | E02/E03 levels per competency | DONE |
| Job-market requirements represented | E01 `job profiles 1.0.0: 8 profiles`; E08 `test_catalog_endpoints` | DONE |
| EU and TN profiles as documented datasets | `data/job_profiles.json`, `docs/competency-taxonomy.md`; E13 4 TN + 4 EU profiles in the alignment chart | DONE (synthetic, G7) |
| Alignment calculated | E08 `test_alignment_formula_and_gaps`; E02 `EU-GRAD-SWE 100.0%`, E03 `TN-QA-AUTOMATION 68.8%` | DONE |
| Skill gaps identified | E08 `test_gap_severity[*]`, `test_end_to_end_from_report`; E02 7 gaps, E03 30 gaps | DONE |
| Explainable scores | E08 `test_score_is_sum_of_explained_contributions`; E13 "Why these scores?" section | DONE |
| Precision, Recall, F1 | E12 | DONE |

### AI architecture
| Requirement | Evidence | Status |
|---|---|---|
| Real LangGraph StateGraph | E08 `test_graph_structure_has_cycles_and_branches` | DONE |
| Typed agent state | `agent/state.py` (`TypedDict` with reducers), exercised by every E08 agent test | DONE |
| Conditional routing | E08 `test_routing_decisions`; E02/E03/E04 three different routes | DONE |
| Cyclic correction/review path | E08 `test_question_correction_loop`, `test_evaluation_retry_cycle`, `test_worker_marks_unreadable_submission_failed` (2 attempts) | DONE |
| Checkpointing persists state | E07; E08 `test_happy_path_interrupt_persist_resume_issue` | DONE |
| **LLM integration works when configured** | E08 `test_groq_provider_parses_structured_output`, `test_ollama_provider_and_feedback_forwarding`, `test_llm_failures_raise_llm_error[*]`, `test_llm_timeout_raises_llm_error` — all against **mocked HTTP transports**. No live Groq/Ollama call in this session (no API key, no local Ollama). | **NOT DONE** (G9) |
| Deterministic fallback without credentials | E02/E03 `questions from FALLBACK`, review approved; E08 `test_fallback_questions_pass_review_and_cite_evidence` | DONE |
| Agent traces inspectable | E02 trace; E13 trace viewer; E08 SSE tests | DONE |

### MCP
| Requirement | Evidence | Status |
|---|---|---|
| SkillGraphMCP starts | E01 `mcp` healthy; E08 `test_streamable_http_lists_and_calls_tools` | DONE |
| ≥ 2 domain Resources | E08 `test_resources_readable` (3 resources + the `skillgraph://job-profiles/{code}` template, all read) | DONE |
| ≥ 2 functional Tools | E08 `test_capabilities_listed` (5 tools) | DONE |
| Tools callable | E08 MCP tool tests | DONE |
| The agent actually uses MCP tools | E02 `mcp_call` trace events with durations, recorded by the containerised worker calling the `mcp` container | DONE |
| Three skill classes `PythonASTArchitectureAuditorSkill`, `JobMarketSkillGapAnalyzerSkill`, `W3CVerifiableCredentialMinterSkill` | `skills/ast_architecture_auditor.py`, `skills/job_market_analyzer.py`, `skills/credential_minter.py` | DONE |
| Each skill has unit tests | E08 `skills/tests/test_skills.py` | DONE |

### Credentials and blockchain
| Requirement | Evidence | Status |
|---|---|---|
| Credential issuance | E02 anchored in block 2 | DONE |
| Documented W3C VC structure | `docs/credential-model.md`; E08 `test_structure_follows_vc_data_model_2` | DONE (VC-shaped, G1) |
| Identifiable issuer and subject | E05 issuer `did:pkh:eip155:31337:0xf39F…`, subject `did:tuniskill:c68d…` | DONE |
| Eligibility checks | E08 `test_eligibility_rules`, `test_issue_refuses_rejection_and_ineligible`; E03 not eligible: `no_syntax_errors, no_high_security_findings, tests_pass` | DONE |
| DID representation documented | `docs/credential-model.md` § 2; E08 `test_did_document`, `test_did_resolution_rejects_unknown_method` | DONE (`did:tuniskill` local demo method, G2) |
| Solidity contract compiles | E10 `forge build`; E11 artifact up to date | DONE |
| Deploys to local Anvil | E01 `deployed SkillCredentialRegistry at 0x5FbDB2315678afecb367f032d93F642f64180aa3` | DONE |
| Web3.py calls the contract | E02 anchor transaction, E05 `verify` call | DONE |
| Transaction hashes persisted | E02 tx hash from the API; E13 Credentials & transactions tab; E08 `test_full_workflow_through_django` | DONE |
| Commitments independently verifiable | E05 (script uses only the chain) | DONE |
| No sensitive data on-chain | E06 | DONE |

### Dashboard
| Requirement | Evidence | Status |
|---|---|---|
| Student dashboard | E13 submit form, my credentials (report view shared with the reviewer queue) | DONE |
| Employer dashboard | E13 talent search with pseudonymous candidates and best job-profile match | DONE |
| Competency visualization | E13 radar vs. profile requirement; E08 `test_radar_overlays_profile_requirement` | DONE |
| Skill-gap visualization | E13 alignment bars and gap table; E08 `test_gap_bars_filter_profile_and_stack_gap` | DONE |
| Findings visible | E13 findings severity chart (0 findings for good_library) | DONE |
| Agent traces visible | E13 live trace expander | DONE |
| Credential verification visible | E13 public verify → VALID | DONE |
| Live updates (SSE) | E13, E02 | DONE |

### Delivery
| Requirement | Evidence | Status |
|---|---|---|
| Docker Compose starts the services | E01 | DONE |
| README with exact instructions | `README.md` (commands used in E01–E12) | DONE |
| `.env.example` | present; E01 ran with values derived from it | DONE |
| Automated tests pass | E08 164 passed / 10 skipped (skips run in E09), E09 38 passed / 1 skipped, E10 10 passed | DONE |
| Lint passes | E11 | DONE |
| Build/generation checks pass | E11, E10 | DONE |
| UML class, sequence and architecture diagrams | `docs/uml-class.mmd`, `docs/uml-sequence.mmd`, `docs/architecture.mmd` | DONE |
| Demonstration instructions | `docs/demo.md`; its commands produced E01–E05, E13 | DONE |
| No undocumented TODOs or silently mocked integrations | `grep -rn "TODO\|FIXME\|XXX"` over the source packages: no matches (only `NotImplementedError` in grpc-generated base classes). Mocked parts are documented: LLM providers (G9), n8n endpoint (G10) | DONE |

## 3. Other requirements from the assignment

| Requirement | Evidence | Status |
|---|---|---|
| Human approval gate before issuance | E02 `paused: awaiting reviewer approval` → APPROVE; E04 REJECT; E08 `test_issue_refuses_rejection_and_ineligible` | DONE |
| Duplicate issuance prevented | E10 `test_RevertWhen_DuplicateAnchor` | DONE |
| Revocation | E10 `test_Revoke`, E08 `test_tampering_wrong_salt_and_revocation_detected` (Python client); no REST/UI action | DONE for contract + client; UI/API NOT DONE (G8) |
| Tunisian governorate map (context only) | E08 `test_governorate_map_covers_24_governorates_context_only`; E13 employer "Tunisia context" tab renders the governorate reference points (24 in the dataset, count checked by the test) | DONE (needs the Plotly CDN, G19) |
| n8n boundary webhook (optional) | E08 `test_webhook_sends_ids_only`, `test_webhook_disabled_and_failure_tolerant` — against a **mock HTTP endpoint**; no real n8n instance exercised | NOT DONE (G10) |
| Django Channels | Not used: SSE via an async Django view under Daphne (D6) | Deviation, documented |
| Folium | Replaced by Plotly geo (D16) | Deviation, documented |
| Type checks | No type checker configured (D13) | NOT DONE (G14) |
| ≤ ~22 runtime dependencies, uv lockfile | `pyproject.toml` 18 runtime dependencies, `uv.lock`; E08 ran from `uv sync --locked` environment | DONE |
| Track 06 only | Self-audit § 4 | DONE |

## 4. Self-audit (assignment § 8)

1. **Specification re-read** in full on 2026-12-05; every § 2 checklist item and the § 8 rubric rows
   appear above.
2. **Optimistic statuses corrected:** the LLM integration (only mocked), the n8n webhook (mock
   endpoint) and type checking are marked
   NOT DONE; VC, DID, datasets and dashboard rows carry their qualification.
3. **Checks re-run:** E01–E13 all generated in this session from wiped volumes.
4. **No other track:** every Django app (`accounts`, `submissions`, `competencies`, `credentials`,
   `workflows`, `api`), every MCP tool/resource, every skill and every dashboard view concerns student
   submissions, code evaluation, competencies, job-market alignment, oral defense or credentials.
5. **Known Gaps** updated in [AGENTS.md § 10](../AGENTS.md#10-known-gaps) (G1–G19).
