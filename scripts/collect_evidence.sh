#!/usr/bin/env bash
# Re-run every verification step from a clean environment and store the raw outputs in
# reports/evidence/. Used to build docs/requirement-evidence.md. Requires Docker, uv, bash.
# WARNING: destroys this project's Docker volumes (database, chain state).
set -uo pipefail
cd "$(dirname "$0")/.."
OUT=reports/evidence
mkdir -p "$OUT"
export PYTHONIOENCODING=utf-8
run() {  # run NAME CMD... : log command, output and exit code
  local name=$1; shift
  { echo "\$ $*"; echo "# $(date -u +%Y-%m-%dT%H:%M:%SZ)"; "$@" 2>&1; echo "# exit=$?"; } >> "$OUT/$name.txt"
}
rm -f "$OUT"/*.txt

# 1. clean start of the full stack
run 01-clean-start docker compose --profile dev down -v --remove-orphans
run 01-clean-start docker compose up -d --build --wait
run 01-clean-start docker compose ps -a
run 01-clean-start docker compose logs deployer backend --no-log-prefix --tail 20
run 01-clean-start curl -s http://localhost:8001/healthz/

# 2. scripted demo through the public API (eligible / not eligible / rejected)
run 02-demo-approve uv run python scripts/demo_flow.py --repo good_library
run 03-demo-not-eligible uv run python scripts/demo_flow.py --repo vulnerable_app
run 04-demo-reject uv run python scripts/demo_flow.py --reject

# 3. independent verification and on-chain privacy inspection of the demo credential
PKG=reports/demo-credential-package.tmp.json
run 05-verify-independent uv run python scripts/verify_credential.py "$PKG"
run 06-onchain-privacy uv run python scripts/inspect_onchain.py "$PKG" \
  --forbid example.test "Demo University" "Software Engineering" demo-student
# tamper check through the same independent verifier
uv run python - "$PKG" > "$OUT/tampered.tmp.json" <<'PY'
import json, sys
p = json.load(open(sys.argv[1], encoding="utf-8"))
p["credential"]["credentialSubject"]["competencies"][0]["level"] = 5
print(json.dumps(p))
PY
run 05-verify-independent uv run python scripts/verify_credential.py "$OUT/tampered.tmp.json"
rm -f "$OUT/tampered.tmp.json"

# 4. LangGraph checkpoints persisted in PostgreSQL by the containerised worker
run 07-checkpoints docker compose exec -T db psql -U tuniskill -d tuniskill -c \
  "select count(distinct thread_id) as threads, count(*) as checkpoints from checkpoints;"
run 07-checkpoints docker compose exec -T db psql -U tuniskill -d tuniskill -c \
  "select e.id, e.status, e.approval_status, count(c.*) as checkpoints from workflows_agentexecution e join checkpoints c on c.thread_id = e.thread_id::text group by e.id order by e.id;"

# 5. host test suite against real services (dev evaluator + contract on the fresh chain)
run 08-pytest docker compose --profile dev up -d --wait evaluator-dev
run 08-pytest uv run python scripts/deploy_contract.py
run 08-pytest uv run pytest -v -rs -p no:cacheprovider

# 6. evaluator suite inside the hardened container (sandbox isolation tests)
run 09-evaluator-container docker compose run --rm --no-deps evaluator \
  python -m pytest evaluator/tests -v -p no:cacheprovider
run 09-evaluator-container docker compose run --rm --no-deps evaluator id

# 7. contract build + Foundry tests, lint and generation checks, ML metrics
run 10-contract uv run python scripts/build_contract.py
run 11-lint-build uv run ruff check .
run 11-lint-build uv run ruff format --check .
run 11-lint-build uv run python scripts/generate_proto.py --check
run 11-lint-build uv run python scripts/build_contract.py --check
run 12-ml-metrics uv run python scripts/evaluate_models.py
run 12-ml-metrics git diff --stat -- reports/ml_metrics.json
echo "evidence written to $OUT"
