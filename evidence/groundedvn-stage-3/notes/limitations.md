# Stage 3 Limitations

- Local reference implementation only; not internet-ready.
- Token store is process-local (in-memory); revocations do not survive restart.
- SIGALRM PDF timeout is POSIX-only.
- Load test used an empty workspace; latency reflects routing/DB overhead, not retrieval quality under load.
- Remote generation budget ledger is file-backed with a threading lock (single-process).
- No durable async ingestion or Qdrant alias activation (Stage 4).
