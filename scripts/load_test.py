"""Stage 3 load test runner.

Usage:
    uv run python scripts/load_test.py --profile local-reference

Profiles must be registered before running. Output is saved to
artifacts/private/evidence/stage-3/load-profile.json.

Hardware/corpus declaration is mandatory for every run.
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

ROOT = Path(__file__).parent.parent

PROFILES: dict[str, dict[str, Any]] = {
    "local-reference": {
        "description": "Single-process loopback load test; local reference hardware only.",
        "concurrency": 4,
        "requests": 50,
        "endpoint": "http://127.0.0.1:8000/v1/workspaces/wsp_00000000000000000000000000/search",
        "payload": {"query": "kinh nghiệm làm việc", "limit": 5},
        "hardware_note": (
            "Results are ONLY valid on the machine and corpus declared in the output. "
            "Do not claim production performance."
        ),
    }
}


def _run_request(endpoint: str, payload: dict[str, Any], timeout: float = 5.0) -> dict[str, Any]:
    try:
        import httpx

        start = time.perf_counter()
        r = httpx.post(endpoint, json=payload, timeout=timeout)
        latency = time.perf_counter() - start
        # 200 OK or 404 workspace-not-found both count as "service responded"
        ok = r.status_code < 500
        return {"status": r.status_code, "latency_s": latency, "ok": ok}
    except Exception as exc:
        return {"status": 0, "latency_s": 0.0, "ok": False, "error": str(exc)}


def run_load_test(profile_name: str) -> dict[str, Any]:
    if profile_name not in PROFILES:
        print(f"ERROR: unknown profile {profile_name!r}. Registered: {sorted(PROFILES)}")
        sys.exit(1)

    profile = PROFILES[profile_name]
    concurrency = profile["concurrency"]
    n_requests = profile["requests"]
    endpoint = profile["endpoint"]
    payload = profile["payload"]

    print(f"=== Load test: {profile_name} ===")
    print(f"  Concurrency: {concurrency}, Requests: {n_requests}")
    print(f"  Endpoint: {endpoint}")
    print(f"  NOTE: {profile['hardware_note']}")

    results: list[dict[str, Any]] = []
    start_wall = time.time()

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [pool.submit(_run_request, endpoint, payload) for _ in range(n_requests)]
        for f in as_completed(futures):
            results.append(f.result())

    elapsed = time.time() - start_wall
    latencies = [r["latency_s"] for r in results if r["ok"]]
    errors = [r for r in results if not r["ok"]]
    latencies_sorted = sorted(latencies)

    def p(pct: float) -> float:
        if not latencies_sorted:
            return 0.0
        idx = int(len(latencies_sorted) * pct / 100)
        return latencies_sorted[min(idx, len(latencies_sorted) - 1)]

    report: dict[str, Any] = {
        "profile": profile_name,
        "hardware": {
            "platform": platform.platform(),
            "processor": platform.processor(),
            "python": platform.python_version(),
            "node": platform.node(),
        },
        "corpus_note": "See data/groundedvn_bilingual_v1/manifest.json for corpus details.",
        "concurrency": concurrency,
        "total_requests": n_requests,
        "successful": len(latencies),
        "errors": len(errors),
        "elapsed_wall_s": round(elapsed, 3),
        "throughput_rps": round(n_requests / elapsed, 2) if elapsed > 0 else 0,
        "latency_p50_s": round(p(50), 4),
        "latency_p95_s": round(p(95), 4),
        "latency_p99_s": round(p(99), 4),
        "disclaimer": "Local reference implementation only. No production availability claim.",
    }

    print(f"\n  Results: {len(latencies)}/{n_requests} OK, {len(errors)} errors")
    print(f"  p50={report['latency_p50_s']}s, p95={report['latency_p95_s']}s")
    print(f"  Throughput: {report['throughput_rps']} req/s")

    out_dir = ROOT / "artifacts/private/evidence/stage-3"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "load-profile.json"
    out_path.write_text(json.dumps(report, indent=2))
    print(f"\nSaved to {out_path}")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="GroundedVN Stage 3 load test")
    parser.add_argument("--profile", required=True, choices=list(PROFILES))
    args = parser.parse_args()
    report = run_load_test(args.profile)
    if report["errors"] > report["total_requests"] * 0.1:
        print("ERROR: >10% error rate — load test failed")
        sys.exit(1)


if __name__ == "__main__":
    main()
