# Stage 4 Limitations (full)

- Local reference implementation only; not internet-ready.
- All six Stage 4 extension IDs are in scope for this packet; Redis/Celery/K8s remain forbidden.
- Token store remains process-local unless replaced behind the same interface.
- Alias activation on Qdrant requires a live Qdrant; metadata alias switch works without dense.
- RBAC registry defaults to in-memory; Alembic tables exist for Postgres deploy.
- Backups are filesystem copies of sqlite/sources; not multi-host durable storage.
- RTO 30m / RPO 24h are declared local targets, not measured production SLOs.
