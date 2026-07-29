# Security Policy — GroundedVN

## Scope

This document covers the GroundedVN Stage 3 local-reference implementation only.
No production deployment, cloud availability, or enterprise SLA is implied.

## Supported Versions

| Stage | Status |
|-------|--------|
| Stage 3 | Active — current |
| Stage 2B | Superseded |
| Stage 0–2A | Historical only |

## Reporting a Vulnerability

Email security concerns to the project maintainer privately before opening a public issue.
Include:
- A description of the vulnerability and affected component
- Steps to reproduce or a minimal proof-of-concept
- Observed vs. expected behaviour

Expect an initial response within 72 hours.

## Security Properties (Stage 3)

### Authentication
- 256-bit (32-byte) random tokens via `secrets.token_bytes`
- Hash-only storage: SHA-256 hexdigest; plaintext never persisted or logged
- Constant-time token verification (`hmac.compare_digest`)
- Per-token: workspace_id, scope list, expiry, revocation flag
- Deny-by-default: missing or invalid tokens reject all requests

### Network Isolation
- All services bind exclusively to 127.0.0.1 (loopback)
- CORS: exact-origin allow-list, no wildcards
- Non-loopback startup fails without an explicit TLS-proxy contract

### Data Redaction
- Query text, document text, and answer text never appear in logs, traces, or metrics
- Authorization headers never logged
- Structured log filter removes bearer tokens and API keys from all log lines

### PDF Ingestion
- Content type validated before allocation
- 20 MiB byte limit enforced before parsing
- 100-page limit enforced during parsing
- 30-second parse timeout (SIGALRM)
- No embedded JavaScript execution; no external resource fetch

### Remote Generation (opt-in only)
- Disabled unless `allow_remote=True` in config AND request carries `provider_consent=True`
- Requires a known pricing snapshot reference
- Atomic daily/monthly budget reservation before every remote call
- Fail-closed: budget ledger failure → request rejected

### Secrets
- No secrets committed to the repository
- `.env.production-local` is gitignored
- PostgreSQL password is passed via Docker secret file

## Known Limitations

- Single-workspace local implementation; no multi-tenant isolation
- Budget ledger is file-backed with a threading.Lock; not suitable for multi-process deployments
- SIGALRM-based PDF timeout is POSIX-only; Windows is unsupported
- No external audit log or SIEM integration

## Out of Scope

- Kubernetes, cloud deployment, enterprise SSO, billing, global multi-tenancy
- Distributed tracing to external OTLP collectors (console exporter only in Stage 3)
