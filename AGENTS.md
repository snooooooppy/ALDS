# ALDS Agent Guidelines

ALDS is a local workbench for selecting cold-chain shipping boxes and comparing supplier quotes. Use synthetic orders and quotes only.

## Architecture
- `apps/clinical/backend/src/alds/`: `domain/` (packing & pricing rules), `application/` (workflow orchestration), `api/` (FastAPI routes & schemas), `adapters/` (SQLite, spreadsheets, Packvium).
- `apps/clinical/web/src/`: `pages/` (React pages), `modules/` (feature groups), `services/` (API clients).
- `apps/portal/` and `packages/`: portal and shared components. `commercial-logistics/` runs the UAT Streamlit app independently.

## Critical Rules
- **Money math**: Always use Python `Decimal` for cost calculations and send fixed-point strings to the UI.
- **API contract**: After changing API schemas, run `npm run api:types` in `web/` and commit both files in `apps/clinical/web/src/services/generated/`.
- **Changelog**: After completing a confirmed change, prepend a concise entry to `CHANGELOG.md` under `## [Unreleased]` (`Added`/`Changed`/`Fixed`; skip for docs-only or unconfirmed edits).
- **Commands**: Run `uv` from repo root; run `npm` from `web/`. Backend defaults to `127.0.0.1:18765`.

## Verification
- Full check: `uv run python tests/run_all.py` (lint, format, types, pytest, Vitest, web build, API contract).
- Cross-layer changes (simulation/submission/export): start with `tests/api/test_full_flow.py`.
- E2E (separate): `npm run test:e2e` in `web/`.