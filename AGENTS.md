# WarmGrid AI contributor guide

This file applies to the entire repository. The current milestone is **Phase 4, assisted incident reporting**. Stop after Phase 4 until the owner requests another phase. See [README.md](README.md) for commands and [docs/architecture.md](docs/architecture.md) for boundaries.

## Product requirements

WarmGrid AI is a hackathon prototype for cold-wave response and shelter resource allocation. Citizens will report people who may need assistance. Volunteers will handle approved requests. NGO administrators will manage shelters, review allocations, and approve assignments. A role description in the UI grants no permissions.

The current user interface must identify the prototype and avoid implying that reports, reservations, or dispatch are live. Do not collect information about real people in this phase.

## Architecture and scope

- Keep `frontend/` a React, TypeScript, Vite, and Tailwind client. A single read-only health indicator uses the Vite proxy. Defer Leaflet and maps until a location workflow is authorized.
- Keep `backend/` a Python 3.12 FastAPI application. Use Pydantic for settings and public contracts. Keep `GET /health` independent of network services. Reading configuration must have no side effects.
- Reserve `infrastructure/` for a later approved deployment. Keep `scripts/` for local developer commands, `data/` for data provenance and ignored snapshots, and `docs/` for architecture and decisions.
- Keep database access limited to DynamoDB Local. Keep DUSIB snapshots separate from simulated workflows. Defer maps, production authentication and real-world reservations. Do not deploy or create billable resources.

## Engineering conventions

- Use small, single-purpose modules and explicit dependencies. Introduce interfaces at genuine boundaries as they emerge. Avoid speculative layers, framework wrappers, and empty service trees.
- Follow Python type hints and snake_case. Use strict TypeScript, PascalCase for components, and camelCase for functions and variables. Prefer semantic HTML, keyboard navigation, and responsive layouts.
- Keep business decisions independent of HTTP, UI, persistence, and model providers. Validate untrusted input at boundaries. Never use client-side visibility as authorization.
- Use the root Python 3.12 virtual environment. Report a missing runtime before considering any substitution. Update Python dependency manifests and the npm lockfile with dependency changes.
- Test public behavior with Pytest or Vitest. Isolate external I/O and keep tests deterministic. Add regression tests for defects. Keep the README and architecture document aligned with behavior.

## Security and safety

- Never commit secrets, credentials, local environment files, private keys, personal records, or precise locations. Use synthetic test data with explicit provenance and clear simulation labels. Browser bundles and `VITE_*` values are public.
- Default local AWS settings are `AWS_PROFILE=warmgrid` and `AWS_REGION=us-east-1`. Allow environment overrides. Local development and tests require no AWS account. Future deployed workloads must use least-privilege roles.
- Minimize sensitive data, redact logs and model inputs, and require server-side authorization for every protected action in later phases. Treat model output as untrusted.
- Only deterministic, versioned rules and OR-Tools may produce allocation proposals. Define a stable tie-breaker. Use Bedrock only for untrusted extraction. LangGraph may coordinate advisory tasks. Keep priority deterministic and require explicit citizen confirmation and simulated reviewer approval before storing a reviewed incident. Require explicit authorized human approval for real assignments.
- Preview may write only bounded proposal metadata to the shared table. Check expiry in the application even while DynamoDB TTL cleanup is pending. Keep proposal consumption, conditional reservation writes, audit records and idempotency receipts atomic. Test races, restarts, retries and stale approvals.

Default to manual input and disabled weather. Use only fixed synthetic reports with mock inference. Keep live Bedrock opt-in and local, with a private server key and bounded usage. Never run paid inference or evaluation without explicit approval. Send only confirmed, rounded coordinates and weather parameters to Open-Meteo. Keep raw reports, model output and credentials out of logs and persistence. No stateful conversation storage or operational writes from scenarios.

## Milestones

1. **Complete** — repository, documentation, typed configuration, liveness, static landing page, and local verification.
2. **Complete** — local persistence, data contracts, REST APIs, public occupancy normalization, simulated workflows and approval records.
3. **Complete** — deterministic planning, simulated human review, transactional reservations and benchmarks.
   - **3.1 Complete** — shared DynamoDB proposals, expiry checks, cross-process confirmation and deployment planning only.
4. **Current** — multilingual report extraction, weather and priority suggestions with simulated human review.
5. **Proposed** — security and cost review, deployment and monitoring only with separate authorization.

## Before finishing a change

Run `.\.venv\Scripts\python.exe -m pytest backend` from the repository root. In `frontend/`, run `npm.cmd test` and `npm.cmd run build`. Start both servers and verify `scripts/smoke.ps1` for integration changes. Inspect `git status --short` for generated files and secrets. For reservation changes also run the transaction races with `WARMGRID_TEST_LOCAL=1` against DynamoDB Local. Report checks, failures, and any remaining limitations.
