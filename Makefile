# TuniSkill-DID Track 06 — developer commands (POSIX make; PowerShell equivalents in README).
.PHONY: help env up down logs ps dev-services test test-fast lint format proto proto-check \
        contract contract-test deploy-contract ml-metrics demo demo-reject clean-start evidence migrate

COMPOSE ?= docker compose
UV ?= uv

help:            ## list targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-16s %s\n", $$1, $$2}'

env:             ## create .env from .env.example (never overwrites)
	@test -f .env || cp .env.example .env

up: env          ## build and start the full stack (db, anvil, evaluator, mcp, backend, worker, dashboard)
	$(COMPOSE) up -d --build --wait

down:            ## stop the stack (volumes kept)
	$(COMPOSE) down

logs:            ## follow application logs
	$(COMPOSE) logs -f backend worker mcp evaluator

ps:              ## service health
	$(COMPOSE) ps -a

dev-services: env ## start only what host-side tests need (db, anvil, hardened evaluator on :50052)
	$(COMPOSE) --profile dev up -d --build --wait db anvil evaluator-dev
	$(UV) run python scripts/deploy_contract.py

migrate:         ## apply migrations and load the versioned datasets on the host database
	$(UV) run python backend/manage.py migrate
	$(UV) run python backend/manage.py load_competency_dataset

test: dev-services ## full test suite (integration tests use real services)
	$(UV) run pytest

test-fast:       ## unit tests only
	$(UV) run pytest -m "not integration"

lint:            ## ruff lint + format check + generated code check
	$(UV) run ruff check .
	$(UV) run ruff format --check .
	$(UV) run python scripts/generate_proto.py --check
	$(UV) run python scripts/build_contract.py --check

format:
	$(UV) run ruff format .
	$(UV) run ruff check --fix .

proto:           ## regenerate gRPC stubs from protos/evaluation.proto
	$(UV) run python scripts/generate_proto.py

contract:        ## compile the Solidity registry (forge in Docker) into blockchain/artifacts
	$(UV) run python scripts/build_contract.py

contract-test:   ## Foundry tests for SkillCredentialRegistry
	docker run --rm -v "$(CURDIR)/blockchain:/work" -w /work --entrypoint forge \
		ghcr.io/foundry-rs/foundry:latest test -vv

deploy-contract: ## deploy the registry to the local Anvil (idempotent)
	$(UV) run python scripts/deploy_contract.py

ml-metrics:      ## recompute security-analyzer and anomaly-detector metrics -> reports/ml_metrics.json
	$(UV) run python scripts/evaluate_models.py

demo:            ## end-to-end demo through the public API (stack must be up)
	$(UV) run python scripts/demo_flow.py --repo good_library
	$(UV) run python scripts/demo_flow.py --repo vulnerable_app

demo-reject:     ## demo of the reviewer rejecting at the approval gate
	$(UV) run python scripts/demo_flow.py --reject

clean-start:     ## destroy all volumes and rebuild from scratch, then run the demo
	$(COMPOSE) down -v --remove-orphans
	$(COMPOSE) up -d --build --wait
	$(UV) run python scripts/demo_flow.py

evidence:        ## re-run every verification step from wiped volumes into reports/evidence/ (destroys volumes)
	bash scripts/collect_evidence.sh
