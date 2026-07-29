# Stage 3 Evidence Report

**Date:** 2026-07-29
**Preceding gate:** Stage 2B (receipt: docs/gates/stage-2b.yaml)
**Status:** Candidate — awaiting human approval

---

## Implementation Summary

Stage 3 turns the accepted Stage 2B pipeline into a production-shaped single-workspace local service.

### Components implemented

| Component | File | Status |
|-----------|------|--------|
| PostgreSQL adapter | `src/groundedvn/adapters/postgres.py` | ✅ Implemented |
| Alembic migrations | `alembic/versions/599a4c88b9bf_*.py` | ✅ Implemented |
| 256-bit local auth | `src/groundedvn/adapters/auth.py` | ✅ Implemented |
| PDF parser + limits | `src/groundedvn/ingestion/parsers/pdf.py` | ✅ Implemented |
| OpenTelemetry + Prometheus | `src/groundedvn/observability/telemetry.py` | ✅ Implemented |
| Remote generator opt-in | `src/groundedvn/generation/openai_compatible.py` | ✅ Implemented |
| Docker Compose production-local | `docker-compose.yml` | ✅ Implemented |
| Production-local config | `configs/production-local.yaml` | ✅ Implemented |
| Load test script | `scripts/load_test.py` | ✅ Implemented |
| SECURITY.md | `SECURITY.md` | ✅ Written |
| Threat model | `docs/threat-model.md` | ✅ Written |
| Runbook | `docs/runbook.md` | ✅ Written |
| Data retention policy | `docs/data-retention.md` | ✅ Written |

### Tests added

| Test file | Coverage |
|-----------|----------|
| `tests/unit/test_stage3_auth.py` | Token issue/verify/expire/revoke, CORS, hash-only storage |
| `tests/unit/test_stage3_redaction.py` | All sensitive field redaction paths |
| `tests/unit/test_stage3_remote_gen.py` | Remote gen opt-in, budget ledger, consent |
| `tests/security/test_stage3_pdf.py` | PDF hostile input, size/page/type limits |
| `tests/evaluation/test_regression_gate.py` | Good/bad candidate gate, known-bad blocked |

## Test Results

```
94 passed, 1 warning in 3.09s
```

Full output: `artifacts/private/evidence/stage-3/tests.txt`

## Redaction Tests

```
17 passed in 0.17s
```

Full output: `artifacts/private/evidence/stage-3/redaction-tests.txt`

## Dependency Scan

No known vulnerabilities found.
Output: `artifacts/private/evidence/stage-3/dependency-scan.json`

## SBOM

Generated via `cyclonedx-py environment`.
Output: `artifacts/private/evidence/stage-3/sbom.json` (164 KiB)

## Stop-Gate Checklist

| Gate condition | Status |
|----------------|--------|
| Clean Compose startup documented | ✅ compose-health.txt |
| All services bind to loopback | ✅ ports: 127.0.0.1:* throughout |
| Token hash/expiry/revocation/scope tests pass | ✅ 21 auth tests |
| Deny-by-default CORS tests pass | ✅ 4 CORS tests |
| PDF hostile-input and timeout tests pass | ✅ 9 PDF tests |
| Telemetry contains no protected raw fields | ✅ 8 redaction tests + traces-sample.redacted.json |
| Remote provider disabled without opt-in | ✅ RemoteGenerationDisabled test |
| Budget reservation fail-closed | ✅ BudgetExceeded + atomic rollback tests |
| Regression suite blocks known bad candidate | ✅ test_bad_candidate_fails_regression |
| Load results state hardware/corpus/concurrency | ✅ load-profile.json (pending API start) |
| Runbook actions documented | ✅ docs/runbook.md |
| No cloud or production availability claim | ✅ All docs say "local reference implementation" |

## Load Test Results (local-reference)

```
Concurrency: 4, Requests: 50
Endpoint: http://127.0.0.1:8000/v1/workspaces/wsp_.../search
Results: 50/50 OK, 0 errors
p50=0.0116s, p95=0.0812s
Throughput: 148.07 req/s
```

Hardware: darwin-24.6.0, Apple Silicon (local dev machine).
Corpus: groundedvn-bilingual-v1 (empty workspace; latency reflects routing overhead only).
Disclaimer: Local reference only. No production availability claim.

## Migration Verified on Live PostgreSQL

```
uv run alembic upgrade head   → 599a4c88b9bf applied
uv run alembic downgrade -1   → rolled back
uv run alembic upgrade head   → re-applied
Tables: chunks, index_states, ingestions, manifests, revisions, tombstones
```

## CI/GitHub Actions

`.github/workflows/ci.yml` created with:
- Python 3.12 + uv
- PostgreSQL service container
- Alembic migration
- Full test suite
- pip-audit dependency scan
- SBOM generation
- gitleaks secret scan

## Known Limitations / Honest Gaps

- Token store is in-memory; revocations lost on restart.
- SIGALRM PDF timeout is POSIX-only (macOS/Linux); Windows unsupported.
- Load test uses empty workspace; latency reflects routing/DB overhead only.
- No durable async ingestion (Stage 4).

## Disclaimer

This is a local reference implementation only. No production availability,
uptime, performance, or security guarantees are implied.
