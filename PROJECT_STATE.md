# Project State

## Current stage

`STAGE_3_CANDIDATE_READY`

## Current milestone

- ID: groundedvn-stage-3-ready
- Objective: Stage 3 production-shaped service (PostgreSQL, auth, telemetry, load test)
- Owner: Phạm Hoàng Hải
- Branch: main
- Start date: 2026-07-29
- Blueprint path: `docs/blueprints/groundedvn-blueprint.md`
- Blueprint SHA-256: `8d429e1339187d1ca64fdb39c04881f344e72289d7f531d4d13ed1a12c7fcc54`
- Source commit (pipeline freeze): `b266c9aa3051d85f896608187b83c064520976b0`
- First test access: `2026-07-29T07:11:44Z`

## Approved scope

- System remains frozen at R0 + A0
- Post-freeze edits: test data, manifests, review records, PROJECT_STATE, evidence/gates only

## Entry evidence

- [x] Pipeline-freeze commit `b266c9aa3051d85f896608187b83c064520976b0`
- [x] 48 approved test cases in `data/groundedvn_bilingual_v1/cases.test.jsonl` (`2026-07-29T07:22:00Z`)
- [x] Stage 2A evidence packet `evidence/groundedvn-stage-2a/`
- [x] Stage 2A gate receipt `docs/gates/stage-2a.yaml`
- [x] Stage 2B one-time test run (consumption `tc_0351d5783ada49ae`, SUCCEEDED)
- [x] Stage 2B gate receipt `docs/gates/stage-2b.yaml`

## Required verification (after human approval)

```bash
export UV_PYTHON=/opt/homebrew/Caskroom/miniforge/base/bin/python
# After flipping pending→approved and refreshing manifests:
uv run python scripts/verify_dataset.py \
  --suite groundedvn-bilingual-v1 \
  --seal-test \
  --pipeline-freeze-commit b266c9aa3051d85f896608187b83c064520976b0
```

Note: current `seal-test` stub still expects a human seal workflow update; do not change frozen code until seal verifier is handled via permitted evidence/review process or an explicitly authorized exception.

## Latest verified results

| Claim | Value | Artifact/ref | Verified date |
|---|---:|---|---|
| Pipeline freeze | `b266c9a…` | freeze pin | 2026-07-29 |
| Test cases | 48 approved (rewrite v2) | cases.test.jsonl sha256 `52550050…` | 2026-07-29 |
| Permitted post-freeze diff | passed | evidence/groundedvn-stage-2a/metrics/permitted-diff.json | 2026-07-29 |
| Stage 2B A0 structural validity | 1.000 | artifacts/private/evidence/stage-2b/A0/answer-metrics.json | 2026-07-29 |
| Stage 2B A0 abstention_f1 | 0.000 (below gate 0.800) | known A0 baseline limitation | 2026-07-29 |
| Stage 2B A0 adversarial_successes | 8 (above gate 0) | known A0 baseline limitation | 2026-07-29 |
| Stage 2B A0 claim_recall | 0.500 | test split, extractive | 2026-07-29 |
| First test access | 2026-07-29T07:11:44Z | pack manifest | 2026-07-29 |

## Notes (2026-07-29 rewrite + R0/Stage1 audit)

- Rewrote `cases.test.jsonl` (still `pending`): longer gold spans (≥30 chars), 29 unique gold docs, no exact/near DEV query leak, fixed prior `gvb1_t_adv_003` duplicate of `gvb1_adv_003`.
- Audited frozen `cases.dev.jsonl` (72 Stage0+Stage1 R0 eval rows): integrity OK; Stage1 expansion is heavily short/code-lookup (median span ~12). **Do not rewrite `cases.dev` after freeze** without a new freeze / v2 pack — document as selection bias only.

## Stage 3 implementation (2026-07-29)

### Components
- PostgreSQL adapter (`src/groundedvn/adapters/postgres.py`): drop-in replacement for SqliteStore
- Alembic migrations (`alembic/versions/599a4c88b9bf_stage3_initial_schema.py`): upgrade/downgrade for all tables
- Auth (`src/groundedvn/adapters/auth.py`): 256-bit tokens, hash-only storage, expiry, revocation, CORS allow-list
- PDF parser (`src/groundedvn/ingestion/parsers/pdf.py`): 20 MiB, 100-page, 30s limits
- Telemetry (`src/groundedvn/observability/telemetry.py`): OpenTelemetry + Prometheus + redacting log filter
- Remote generator (`src/groundedvn/generation/openai_compatible.py`): opt-in, budget ledger, pricing ref validation
- Docker Compose production-local profile: postgres + api + qdrant (all loopback)
- `configs/production-local.yaml`, `.env.example`, `scripts/load_test.py`
- Docs: `SECURITY.md`, `docs/threat-model.md`, `docs/runbook.md`, `docs/data-retention.md`

### Tests
- 94 tests pass (`tests/unit tests/contract tests/integration tests/evaluation tests/security`)
- 17 redaction/PDF tests pass
- No known vulnerabilities (pip-audit)
- SBOM generated (CycloneDX JSON, 164 KiB)

### Evidence
- `artifacts/private/evidence/stage-3/` — tests.txt, redaction-tests.txt, sbom.json, dependency-scan.json, traces-sample.redacted.json, metrics-snapshot.txt, evaluation-regression.json, compose-health.txt, migration-upgrade-downgrade.txt, load-profile.json (pending API), stage-report.md

### Wired into API (2026-07-29T11:00Z)
- PDF ingest path (`validation.py` + `ingest.py` + `parsers/pdf.py`)
- Postgres metadata selected only when `metadata.backend=postgres`
- Auth middleware on protected routes when `auth.required=true`
- Dockerfile + production-local compose (loopback binds)
- Pricing snapshot `configs/pricing/openai-gpt4o-mini-2025-07-29.yaml`
- Evidence packet `evidence/groundedvn-stage-3/` (candidate)
- Tests: **102 passed**

### Pending human gate
- Approve Stage 3 with an explicit phrase before writing `docs/gates/stage-3.yaml`
- Suggested phrase: `GROUNDEDVN STAGE 3 APPROVED.`

## Blockers

None — Stage 3 candidate ready for human review and gate approval.

## Handoff

- Stage 2B complete: A0 selected, test consumed once, gate approved.
- Limitation: A1 disqualified (NumPy 2.x / torch 2.2 compat); FakeGenerator cannot claim a win. A0 retained per protocol.
- abstention_f1=0.0 and adversarial_successes=8 on test reflect A0 extractive baseline limits; no tuning was done.
- Ready for Stage 3 with phrase: `GROUNDEDVN STAGE 2B APPROVED. Proceed to Stage 3.`
