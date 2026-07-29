# Threat Model — GroundedVN Stage 3

**Scope:** Local-reference single-workspace service. No production claim.

## Trust Boundaries

```
[Browser / CLI client]
        │  HTTP (loopback 127.0.0.1:8000)
        ▼
[FastAPI API process]
    │           │
    ▼           ▼
[PostgreSQL]  [Qdrant]
  :5432         :6333
(loopback)   (loopback)
```

No component is reachable from outside the host machine by design.

## Assets

| Asset | Sensitivity |
|-------|-------------|
| Ingested documents (source bytes, parsed text) | High |
| Token plaintext (briefly in-memory during issue) | High |
| Token hashes in DB | Medium |
| Structured logs | Low (after redaction) |
| BM25 index (in-memory) | Low |
| Budget ledger file | Low |

## Threat Enumeration

### T1: Unauthorized query access
- **Vector**: Missing or forged Bearer token
- **Control**: Hash-only storage, constant-time compare, scope check, expiry
- **Residual risk**: Stolen token valid until expiry; mitigated by short TTL (1h default)

### T2: Token replay after revocation
- **Vector**: Attacker reuses a revoked token before cache clears
- **Control**: Revocation checks happen on every request (no caching of valid tokens)
- **Residual risk**: In-memory store only; revocation lost on restart (acceptable for local use)

### T3: Sensitive data in logs
- **Vector**: Query/answer text leaking into structured logs or traces
- **Control**: `RedactingFilter` on all log handlers; `redact()` applied before span attributes
- **Residual risk**: Application-level bugs could bypass the filter; covered by redaction tests

### T4: Malicious PDF upload (hostile input)
- **Vector**: Crafted PDF with embedded JS, excessively large content, or infinite loops
- **Control**: Type check, 20 MiB size limit, 100-page limit, 30s SIGALRM timeout
- **Residual risk**: POSIX only; Windows timeout not enforced (out of scope)

### T5: Budget exhaustion via repeated remote generation
- **Vector**: Attacker sends many requests with provider_consent=True to exhaust budget
- **Control**: Atomic reservation per request; daily + monthly fail-closed limits
- **Residual risk**: Remote generation requires auth; attacker must have a valid token

### T6: CORS bypass
- **Vector**: Cross-origin request from a malicious page
- **Control**: Exact-origin allow-list; wildcards forbidden; non-HTTPS non-loopback origins rejected
- **Residual risk**: Browser CORS enforcement; Loopback-only binding limits attack surface

### T7: SQL injection via metadata fields
- **Vector**: Injection through workspace_id, document_id, etc.
- **Control**: SQLAlchemy ORM parameterized queries throughout; ID format validated by regex
- **Residual risk**: Low; no raw SQL interpolation

### T8: Secret leakage from environment
- **Vector**: .env file committed to git
- **Control**: `.env.production-local` in `.gitignore`; secret scan in CI
- **Residual risk**: Developer error; covered by CI secret scan

## Mitigations Not Yet Implemented (Stage 4+)

- Multi-workspace RBAC isolation (S4-RBAC)
- Verified deletion audit trail (S4-DELETION)
- SIEM / durable audit log integration
