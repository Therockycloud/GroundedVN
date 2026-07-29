# Stage 4 Limitations (full, post-review)

- Local reference implementation only; not internet-ready.
- All six Stage 4 extension IDs are in scope for this packet; Redis/Celery/K8s remain forbidden.
- Token store remains process-local unless replaced behind the same interface.
- Alias activation on Qdrant requires a live Qdrant; metadata alias switch works without dense.
- Qdrant alias switch/rollback drill in tests uses a mock client — not a live Qdrant alias integration test.
- RBAC registry defaults to in-memory; Alembic tables exist for Postgres deploy but are not the default path.
- Backups are filesystem copies of sqlite/sources/index_root; not multi-host durable storage.
- RTO 30m / RPO 24h are declared local targets, not measured production SLOs.
- SLO report (`scripts/emit_slo_report.py`) captures local-reference capacity notes; not a load-test soak artifact.
