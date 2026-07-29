# Stage 4 Limitations (S4-JOBS)

- Local reference implementation only; not internet-ready.
- Only `S4-JOBS` is in scope; aliases, RBAC, deletion, recovery, and operations extensions are not triggered.
- Token store remains process-local (Stage 3 limitation).
- Async ingest requires a separate `scripts/job_worker.py` process; API enqueue alone does not activate indexes.
- Job store defaults to SQLite under `data_dir` unless `jobs.dsn` is set or `metadata.backend=postgres` with `DATABASE_URL`.
- Quarantine files are local filesystem paths; no object-store abstraction.
