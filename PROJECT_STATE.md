# Project State

## Current stage

`STAGE_3_COMPLETE`

## Current milestone

- ID: groundedvn-stage-4-ready
- Objective: Stage 4 only after accepted trigger ADR (not automatic)
- Owner: Phạm Hoàng Hải
- Branch: main
- Start date: 2026-07-29
- Blueprint path: `docs/blueprints/groundedvn-blueprint.md`
- Blueprint SHA-256: `8d429e1339187d1ca64fdb39c04881f344e72289d7f531d4d13ed1a12c7fcc54`
- Source commit (Stage 3 implementation): `4a9c323a2a3156d23a93b8cf8fb0ee249cb9b73e`
- Pipeline freeze (R0+A0): `b266c9aa3051d85f896608187b83c064520976b0`

## Approved scope

- Accepted local service: R0 retrieval + A0 extractive answers
- Stage 3 production-shaped single-workspace stack (PostgreSQL, auth, PDF, telemetry)
- Stage 4 requires a separate accepted trigger ADR; no automatic progression

## Entry evidence

- [x] Stage 2B gate `docs/gates/stage-2b.yaml`
- [x] Stage 3 evidence packet `evidence/groundedvn-stage-3/`
- [x] Stage 3 private evidence `artifacts/private/evidence/stage-3/`
- [x] Stage 3 approval phrase: `GROUNDEDVN STAGE 3 APPROVED.`
- [x] Stage 3 gate receipt `docs/gates/stage-3.yaml`

## Latest verified results

| Claim | Value | Artifact/ref | Verified date |
|---|---:|---|---|
| Tests | 102 passed | artifacts/private/evidence/stage-3/tests.txt | 2026-07-29 |
| Load p50/p95 | 11ms / 81ms | load-profile.json | 2026-07-29 |
| Migration round-trip | PASS | migration-upgrade-downgrade.txt | 2026-07-29 |
| Dependency scan | no known vulns | dependency-scan.json | 2026-07-29 |
| Auth/PDF/redaction | pass | stage-3 unit/security tests | 2026-07-29 |

## Stage 3 summary

- PostgreSQL + Alembic, 256-bit local tokens, PDF limits, OpenTelemetry/Prometheus redaction
- Remote generation disabled by default (opt-in + budget + pricing)
- Docker Compose production-local (loopback), CI workflow, SBOM
- Local reference only — no production availability claim

## Blockers

None for Stage 3. Stage 4 blocked until an accepted trigger ADR names exact extension IDs.

## Handoff

- Stage 3 approved and gated.
- Next: only with an accepted Stage 4 trigger ADR plus phrase authorizing specific `S4-*` extensions.
- Do not implement Stage 4 without that ADR.
