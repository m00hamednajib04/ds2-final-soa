# DECISIONS — TuniSkill-DID

Format: Decision · Context · Alternatives · Reason · Consequences.

## D1 — Single uv project, top-level Python packages
* **Context:** Django backend, evaluator, MCP server, skills, agent and dashboard share data models and datasets.
* **Alternatives:** uv workspace with one package per service; separate repos.
* **Reason:** One lockfile, one interpreter, no cross-package publishing. The evaluator image installs only the `evaluator` dependency group so untrusted-code runtime stays minimal.
* **Consequences:** `PYTHONPATH` must contain the repo root and `backend/` (set in `manage.py`, pytest config and Dockerfiles).

## D2 — `mcp<2` (FastMCP API)
* **Context:** `mcp` 2.x renamed `FastMCP` to `MCPServer` and changed client APIs.
* **Alternatives:** adopt 2.x.
* **Reason:** The assignment names FastMCP; 1.30 is stable and its API is well understood.
* **Consequences:** Upgrade to 2.x is a later, mechanical migration.

## D3 — Database-backed worker instead of Celery/Redis
* **Context:** Evaluations take seconds to minutes; must not block HTTP requests.
* **Alternatives:** Celery + Redis, Django-Q, threads inside Django.
* **Reason:** The prompt forbids unjustified infrastructure. PostgreSQL already exists; `SELECT … FOR UPDATE SKIP LOCKED` gives safe claiming.
* **Consequences:** Polling latency ≈ 1 s.

## D4 — Untrusted code only in the evaluator container
* **Context:** Student repositories are untrusted.
* **Alternatives:** run tests in Django; docker-in-docker per job.
* **Reason:** The evaluator is reachable only by gRPC on an `internal` Docker network, runs non-root with read-only rootfs, dropped capabilities, `no-new-privileges`, CPU/memory/pids limits, and each test run is a subprocess with `setrlimit` and a scrubbed environment. Docker socket access (per-job containers) would be a larger risk than it removes.
* **Consequences:** A malicious test could interfere with the evaluator process (same uid). Documented in Known Gaps.

## D5 — Repository fetching happens in the backend worker, not in the evaluator
* **Context:** The evaluator has no internet access by design.
* **Reason:** `git clone` of a validated `https://` URL with hooks disabled does not execute repository code. The worker packs the clone into a ZIP whose SHA-256 is recorded, so evaluations are reproducible from the same bytes.

## D6 — SSE (polling persisted events) instead of Channels/WebSockets
* **Context:** The worker is a separate process; Channels without Redis cannot broadcast across processes.
* **Reason:** Persisted `AgentTraceEvent` rows are needed anyway for trace inspection; an async SSE view streams new rows. Daphne serves the ASGI app. `channels` was removed from dependencies.

## D7 — GraphQL batching via strawberry-django optimizer
* **Context:** Nested student → assessments → competency → job requirements → profiles queries cause N+1.
* **Alternatives:** hand-written DataLoaders.
* **Reason:** `DjangoOptimizerExtension` turns the selection set into `select_related`/`prefetch_related`, an equivalent batching mechanism. A test asserts a constant query count independent of the number of students.

## D8 — Custom deterministic security rules instead of a Bandit dependency
* **Reason:** Keeps the evaluator image tiny (stdlib + grpc), allows rule IDs, remediation text and P/R/F1 measurement on our own labelled corpus. Rules mirror Bandit families (B102 exec, B301 pickle, B506 yaml, B602 shell, B608 SQL, B105 secrets…).

## D9 — Credential proof: EIP-191 secp256k1 signature, `did:pkh` issuer
* **Context:** VC Data Integrity cryptosuites (eddsa-rdfc-2022) need JSON-LD canonicalisation libraries.
* **Reason:** `eth_account` (already pulled by web3) gives signing/recovery; the issuer DID is derived from the same key that anchors commitments on-chain, so one key ties signature and chain record together.
* **Consequences:** Proof type is custom and documented as non-interoperable (see ASSUMPTIONS A8).

## D10 — Salted commitment = keccak256(salt ‖ keccak256(canonical VC without proof))
* **Reason:** Salt (32 random bytes) prevents dictionary attacks on low-entropy credential contents. Only the commitment is on-chain.

## D11 — LangGraph checkpoints in PostgreSQL (`langgraph-checkpoint-postgres`)
* **Reason:** Required by the assignment; lets the human-approval interrupt survive worker restarts.

## D12 — Sync LangGraph graph, MCP calls via short-lived client sessions
* **Reason:** Django ORM in the worker is synchronous; nodes run synchronously and open an MCP client session per tool call (`asyncio.run`), streamable HTTP in deployment and the in-memory transport in tests (still the real MCP protocol and the real server object).

## D13 — No static type checker
* **Reason:** Time budget is spent on behavioural tests; pydantic validates all boundary payloads at runtime. Ruff runs with bugbear/bandit-style rules.

## D14 — Contract compiled with Foundry in Docker; ABI/bytecode artifact committed
* **Reason:** No local solc; `ghcr.io/foundry-rs/foundry` provides `forge build/test`. The committed artifact stores the SHA-256 of the source; `scripts/build_contract.py --check` (part of `make lint`) fails when it is stale.

## D15 — Single application image + minimal evaluator image
* **Reason:** backend, worker, MCP server and dashboard share code; only the evaluator executes untrusted code and receives no secrets.

## D16 — Governorate map rendered as standalone Plotly HTML
* **Context:** The assignment asks for a Tunisian governorate map (context only). Streamlit's bundled plotly.js ignored the geo `center`/`projection.scale` settings, showing a world map.
* **Alternatives:** Folium (+ streamlit-folium, two extra dependencies); Plotly `Scattermap` with map tiles; `st.plotly_chart` with a world view.
* **Reason:** `components.html(fig.to_html(include_plotlyjs="cdn"))` renders the same Plotly figure with the standard plotly.js, honouring the zoom, with no new dependency. Data: 24 approximate governorate centroids in `data/tunisia_governorates.json`.
* **Consequences:** The map needs the browser to reach the Plotly CDN (the geo base map is fetched from the CDN in any case). The map never encodes student location or labour statistics.

## D17 — Dashboard talks only to the API
* **Context:** Streamlit could query PostgreSQL directly.
* **Reason:** Re-using the API keeps one authorisation model (JWT + roles), makes the dashboard a real API client (tested with `httpx.MockTransport` and `AppTest`) and prevents displaying data the role may not see.
* **Consequences:** Dashboard pages issue several HTTP calls per render; acceptable for the demo scale.

## D18 — Git repositories cloned by the worker, re-packed as ZIP
* **Context:** The evaluator has no network (D4/D5) and the gRPC contract carries archive bytes.
* **Reason:** One evaluation path for both submission types; the deterministic ZIP (sorted entries, fixed timestamps, `.git` excluded) gives a stable `archive_sha256` for reproducibility.
* **Consequences:** Clone happens at evaluation time; a moving branch can yield a different archive on re-evaluation (the hash is recorded per run).

## D19 — Credential verification available without the server
* **Context:** "Independent verification" should not depend on trusting the issuing platform.
* **Reason:** `skills.credential_minter.verify_credential` needs only the credential, the salt and a JSON-RPC endpoint; it backs the REST endpoint, the GraphQL field, the MCP tool and `scripts/verify_credential.py`.
* **Consequences:** Verifiers must reach a node of the chain (local Anvil here).

