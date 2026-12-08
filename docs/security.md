# Security architecture

Scope: protect the platform, other students' data and the credential's integrity from untrusted
student repositories and from unauthorised users. This document states what is enforced, how it is
tested, and what is **not** protected.

## 1. Threat model

| Asset | Threat | Main control |
|-------|--------|--------------|
| Host, database, secrets | Malicious code in a submitted repository (tests run it) | Code runs only in the evaluator container sandbox; nothing is imported/executed in Django, the worker or the MCP server |
| Evaluator availability | Fork bombs, infinite loops, memory/disk exhaustion, zip bombs | cgroup limits + `setrlimit` + wall-clock kill + archive limits |
| Exfiltration | Test code opening network connections | Evaluator on an `internal` network with no route out; Python socket guard as defence in depth |
| Other users' data | Broken access control | JWT on every non-public endpoint, role checks, per-role querysets, `404` for invisible objects |
| Credential integrity | Forged or modified credentials | EIP-191 signature + salted commitment anchored on-chain; verification recomputes everything |
| Student privacy | Personal data on a public ledger | Only commitments on-chain; pseudonymous subject DID; e-mail guard in VC subject |
| Issuer key | Theft | Held only by `mcp` and `deployer` containers; never in the evaluator or dashboard |
| Command injection | Git URL / ref used in a shell | Fixed argv lists, `shell=False`, URL/ref validation, `--` separator |

## 2. Untrusted code: three layers

**Layer 1 — container** (`docker-compose.yml`, anchor `evaluator_hardening`;
`docker/evaluator.Dockerfile`):
non-root uid 10001 · `read_only: true` rootfs · `/tmp` tmpfs `noexec,nosuid,size=512m` ·
`cap_drop: [ALL]` · `no-new-privileges` · `mem_limit 1536m`, `cpus 1.5`, `pids_limit 256` ·
attached only to `eval_net` (`internal: true`, no internet, no route to the host) · image contains
only the stdlib, `grpcio`, `protobuf`, `pytest` and the evaluator code · **no environment secrets**.

**Layer 2 — process** (`evaluator/sandbox.py`, `sandbox_exec.py`): each test run is a new
process launched with an argv list (never a shell string) via `python -I sandbox_exec.py`, which
applies `setrlimit` before `execv`: CPU 45 s, address space 1 GiB, max file size 16 MiB, 128 open
files, 256 processes, no core dumps. Own session/process group, `SIGKILL` of the whole group at the
60 s wall-clock limit. Scrubbed environment (`PATH`, `HOME`/`TMPDIR` in a scratch dir, nothing
else). Output truncated to 64 KiB. Refuses to run as root.

**Layer 3 — Python** (`sitecustomize` network guard): `socket.connect`/`connect_ex` raise
`PermissionError` for non-Unix sockets. Bypassable by native code; it only gives a clearer error,
layer 1 is the real barrier.

**Archive handling** (`evaluator/repository_loader.py`, mirrored in `submissions/validators.py`):
≤ 10 MiB compressed, ≤ 50 MiB uncompressed, ≤ 2000 members, ≤ 5 MiB per file, compression
ratio ≤ 100, no absolute paths, no `..`, no symlinks, SHA-256 must match. Archives are never
extracted by Django (only inspected with `zipfile` metadata).

### Verified, not just configured

`evaluator/tests/test_sandbox.py` runs **inside the hardened container**
(`docker compose run --rm --no-deps evaluator python -m pytest evaluator/tests -p no:cacheprovider`):

| Test | Proves |
|------|--------|
| `test_runs_as_non_root` | uid ≠ 0 inside the container |
| `test_root_is_refused` | sandbox refuses to run untrusted code as root |
| `test_wall_clock_timeout_kills_process_group` | `sleep` children are killed at the deadline |
| `test_cpu_limit` | busy loop terminated by `RLIMIT_CPU` |
| `test_memory_limit` | large allocation fails (`RLIMIT_AS`) |
| `test_file_size_limit` | writing > 16 MiB fails (`RLIMIT_FSIZE`) |
| `test_network_blocked` | outbound connection fails |
| `test_environment_is_scrubbed` | a secret set in the parent env is not visible |
| `test_cannot_write_outside_workspace` | read-only rootfs rejects writes |
| `test_real_student_tests_pass_and_fail_as_expected` | fixture repositories' tests are executed for real |

On a Windows/macOS host these tests are skipped (no `setrlimit` / not Linux) and evaluation
reports tests as `SKIPPED`; host-side integration tests use the containerised `evaluator-dev`
service instead.

## 3. Repository fetching

`backend/submissions/repository_fetcher.py`: `git -c protocol.allow=never -c
protocol.https.allow=always -c core.symlinks=false -c core.hooksPath=/dev/null -c credential.helper=
clone --depth 1 --single-branch --no-tags [--branch REF] -- URL DEST` with a 90 s timeout, minimal
environment (`GIT_TERMINAL_PROMPT=0`, no system config). Cloning does not execute repository code
(hooks disabled). URLs must be `https`, on the host allow-list (`GIT_ALLOWED_HOSTS`), without embedded
credentials, query or fragment, not an IP literal, not `localhost`/`*.local`/`*.internal`, with an
`/<owner>/<repo>` path and no `.`/`..` segments; refs may not start with `-` or contain `..`,
spaces or `~^:?*[\`. The checkout is re-packed deterministically and inspected with the same archive limits.

## 4. Application security

* **Authentication**: SimpleJWT (HS256 with `DJANGO_SECRET_KEY`), 30 min access / 1 day refresh.
  Django password validators (length, similarity, common, numeric). Anonymous throttle 120/min.
* **Authorisation**: `accounts/permissions.py` role classes; REVIEWER and AGENT_SERVICE cannot
  self-register (`test_privileged_roles_cannot_self_register`); role matrix tested in
  `test_role_permission_matrix`; GraphQL role scoping tested in `test_role_scoping`; SSE requires
  JWT and returns `404` for executions the user cannot see.
* **Data minimisation**: the salt is returned only to the holder
  (`test_credential_salt_only_visible_to_holder`); employers see pseudonymous DIDs; webhooks send
  ids only; secret values in findings are redacted (`test_secret_values_are_redacted_in_evidence`).
* **Database constraints** back the API rules (role values, DID prefix, rating 1–5, gap below
  requirement, approval requires reviewer and timestamp, exactly one submission source).
* **MCP server**: DNS-rebinding protection with a host allow-list (`MCP_ALLOWED_HOSTS`); published
  only on `127.0.0.1` in compose; `issue_verifiable_credential` refuses anything but an `APPROVE`
  decision.
* **LLM**: receives only a compact, PII-free evidence summary (file:line references, rule ids,
  competency levels); output is schema-validated and labelled `LLM`.

## 5. Known limitations (not protected)

* Student tests run as the same uid as the evaluator process inside the container; a malicious
  test could interfere with concurrently running evaluations in the same container (mitigation:
  one container per job, or gVisor/Firecracker — not implemented).
* No seccomp/AppArmor profile beyond Docker defaults.
* The security analyser is pattern-based: it has measured false negatives (recall 0.88 on our
  corpus) and **cannot prove a repository is secure**.
* Development defaults (`.env.example`, compose) use Anvil's public dev key and demo passwords;
  they must be replaced for any shared deployment. TLS termination is out of scope (local stack).
* Static files of the Django admin are not served by Daphne in compose (`DEBUG=0`); the admin is
  not part of the demo.
