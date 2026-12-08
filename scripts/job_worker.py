"""S4-JOBS CLI worker — loopback local reference only.

Usage:
  export DATABASE_URL=postgresql+psycopg://groundedvn:...@127.0.0.1:5432/groundedvn
  uv run python scripts/job_worker.py --once
  uv run python scripts/job_worker.py --poll 2
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from groundedvn.api.app import build_state
from groundedvn.jobs.ingest_executor import build_ingest_executor
from groundedvn.jobs.worker import JobWorker, WorkerCrash
from groundedvn.settings import Settings


def main() -> int:
    parser = argparse.ArgumentParser(description="GroundedVN S4-JOBS worker")
    parser.add_argument("--worker-id", default="worker-local-1")
    parser.add_argument("--once", action="store_true", help="Process at most one job then exit")
    parser.add_argument(
        "--poll", type=float, default=0.0, help="Poll interval seconds (0=exit when idle)"
    )
    parser.add_argument("--config", default="configs/production-local.yaml")
    parser.add_argument(
        "--dsn",
        default=os.environ.get("GROUNDEDVN_JOBS_DSN") or os.environ.get("DATABASE_URL"),
    )
    args = parser.parse_args()

    settings = Settings(config_path=Path(args.config))
    cfg = settings.load_baseline()
    cfg.jobs.enabled = True
    dsn = args.dsn or cfg.jobs.dsn
    if not dsn and cfg.metadata.backend == "postgres":
        dsn = cfg.metadata.database_url or os.environ.get("DATABASE_URL")
    if not dsn:
        jobs_path = cfg.paths.data_dir / "jobs.sqlite3"
        jobs_path.parent.mkdir(parents=True, exist_ok=True)
        dsn = f"sqlite:///{jobs_path}"
    cfg.jobs.dsn = dsn
    if dsn.startswith("postgresql") and "127.0.0.1" not in dsn and "localhost" not in dsn:
        print("ERROR: jobs DSN must target loopback", file=sys.stderr)
        return 2

    state = build_state(config=cfg)
    if state.job_store is None:
        print("ERROR: job store not configured", file=sys.stderr)
        return 2

    executor = build_ingest_executor(state.ingest)
    worker = JobWorker(
        state.job_store,
        worker_id=args.worker_id,
        executor=executor,
        lease_seconds=cfg.jobs.lease_seconds,
    )
    print(f"S4-JOBS worker {args.worker_id} dsn={dsn!r} real_ingest=True")

    while True:
        try:
            result = worker.process_one()
        except WorkerCrash:
            print("worker crash signal (simulated); exiting")
            return 1
        if result is None:
            if args.once or args.poll <= 0:
                print("idle")
                return 0
            time.sleep(args.poll)
            continue
        print(f"job={result.job_id} state={result.state} attempt={result.attempt}")
        if args.once:
            return 0
        if result.state in {"ACTIVE", "FAILED", "DEAD_LETTER", "CANCELLED"} and args.poll <= 0:
            return 0


if __name__ == "__main__":
    raise SystemExit(main())
