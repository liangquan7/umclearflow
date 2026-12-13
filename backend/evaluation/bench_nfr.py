"""NFR benchmark for the report sync API: latency and correctness under concurrent load.

What it measures
  For each concurrency level (default 50 and 100) it opens that many client threads at once,
  released together by a barrier, and each thread sends a mix of
    * GET  /api/v1/reports          (the app's sync pull, ~70% by default)
    * POST /api/v1/reports          (a new hazard report, unique id/device/location so it is never merged)
  It logs p50 / p95 / p99 / max latency, throughput and errors per level and per endpoint, and
  checks that every report it created can be read back afterwards (no lost writes).

Run (from backend/)
  python evaluation/bench_nfr.py                         # starts a throwaway server on a temp DB
  python evaluation/bench_nfr.py --levels 50 75 100 --requests-per-client 10
  python evaluation/bench_nfr.py --url http://127.0.0.1:8000   # against a server you started yourself
                                                                # (it WILL add BENCH-* reports to its DB)

Output
  evaluation/eval_results/nfr_bench.json   machine-readable results
  evaluation/eval_results/nfr_bench.md     table for the report
  Exit code 1 if any level's p95 exceeds --p95-budget-ms, or any request failed, or a write was lost.

Only the standard library is used on the client side, so results are not skewed by an HTTP library's
connection pooling: each request opens its own connection, like separate phones would.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import platform
import socket
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Sequence

LOG = logging.getLogger("bench_nfr")
HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
sys.path.insert(0, str(HERE))

from eval_utils import percentile  # noqa: E402  (same interpolated percentile as the other evaluations)
HAZARD_TYPES = ["Flash Flood", "Blocked Drain", "Fallen Tree", "Slope / Landslide"]
SEVERITIES = ["Low", "Medium", "Critical"]


# ----------------------------------------------------------------------------- statistics

def summarise(latencies_ms: Sequence[float]) -> Dict[str, float]:
    if not latencies_ms:
        return {"count": 0}
    return {
        "count": len(latencies_ms),
        "mean_ms": round(sum(latencies_ms) / len(latencies_ms), 2),
        "p50_ms": round(percentile(latencies_ms, 50), 2),
        "p95_ms": round(percentile(latencies_ms, 95), 2),
        "p99_ms": round(percentile(latencies_ms, 99), 2),
        "max_ms": round(max(latencies_ms), 2),
    }


# ----------------------------------------------------------------------------- HTTP

def _request(method: str, url: str, body: Optional[dict], timeout: float):
    """Returns (status_code, latency_ms, parsed_json_or_None, error_text)."""
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json"} if data else {})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            ms = (time.perf_counter() - t0) * 1000
            try:
                return resp.status, ms, json.loads(raw), ""
            except ValueError:
                return resp.status, ms, None, ""
    except urllib.error.HTTPError as e:
        return e.code, (time.perf_counter() - t0) * 1000, None, f"HTTP {e.code}"
    except Exception as e:  # timeouts, refused connections
        return 0, (time.perf_counter() - t0) * 1000, None, f"{type(e).__name__}: {e}"


def _new_report(run_id: str, seq: int) -> dict:
    # Spread reports ~150 m apart so the server's 50 m duplicate merge never kicks in.
    lat = 3.05 + (seq % 400) * 0.00135
    lon = 101.60 + (seq // 400) * 0.00135
    rid = f"BENCH-{run_id}-{seq}"
    return {
        "id": rid[:40],
        "title": f"Benchmark hazard {seq}",
        "description": "Synthetic load-test report",
        "location_name": "Benchmark",
        "hazard_type": HAZARD_TYPES[seq % len(HAZARD_TYPES)],
        "severity": SEVERITIES[seq % len(SEVERITIES)],
        "latitude": round(lat, 6),
        "longitude": round(lon, 6),
        "timestamp": "bench",
        "device_id": f"bench-{run_id}-{seq}"[:64],  # one device per report: stays under the per-device rate limit
    }


# ----------------------------------------------------------------------------- in-process server

def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_local_server(workdir: str):
    """Start the reports API with uvicorn on a temp DB. Returns (base_url, server)."""
    os.environ["CLEARFLOW_DB"] = os.path.join(workdir, "bench.db")
    os.environ["CLEARFLOW_PHOTOS"] = os.path.join(workdir, "photos")
    os.environ.setdefault("CLEARFLOW_DEMO", "1")
    sys.path.insert(0, str(BACKEND))

    import uvicorn
    from fastapi import FastAPI
    from reports_api import router

    app = FastAPI()
    app.include_router(router)
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning",
                                           backlog=2048))
    threading.Thread(target=server.run, daemon=True).start()
    deadline = time.time() + 15
    while not server.started:
        if time.time() > deadline:
            raise RuntimeError("Local server did not start within 15 s")
        time.sleep(0.05)
    return f"http://127.0.0.1:{port}", server


# ----------------------------------------------------------------------------- benchmark

def run_level(base_url: str, clients: int, per_client: int, read_ratio: float, timeout: float,
              run_id: str, seq_start: int) -> dict:
    api = base_url.rstrip("/") + "/api/v1/reports"
    samples: List[dict] = []
    samples_lock = threading.Lock()
    barrier = threading.Barrier(clients)

    def worker(idx: int):
        local = []
        barrier.wait()  # release every client at the same instant
        for j in range(per_client):
            n = idx * per_client + j
            # Deterministic mix: the first `writes` slots of every 10 are writes.
            is_read = (n % 10) >= round((1 - read_ratio) * 10)
            if is_read:
                status, ms, _, err = _request("GET", f"{api}?limit=200&device_id=bench-reader-{idx}", None, timeout)
                local.append({"endpoint": "GET /reports", "status": status, "ms": ms, "error": err})
            else:
                rep = _new_report(run_id, seq_start + n)
                status, ms, body, err = _request("POST", api, rep, timeout)
                ok = status == 200 and bool(body) and body.get("created") is True
                if status == 200 and not ok:
                    err = "report was not created (merged or duplicate)"
                local.append({"endpoint": "POST /reports", "status": status, "ms": ms,
                              "error": err, "id": rep["id"] if ok else None})
        with samples_lock:
            samples.extend(local)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(clients)]
    t0 = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    wall = time.perf_counter() - t0

    failures = [s for s in samples if s["status"] != 200 or s["error"]]
    result = {
        "concurrent_clients": clients,
        "requests": len(samples),
        "wall_time_s": round(wall, 3),
        "throughput_rps": round(len(samples) / wall, 1) if wall else None,
        "errors": len(failures),
        "error_examples": sorted({f["error"] or f"HTTP {f['status']}" for f in failures})[:5],
        "overall": summarise([s["ms"] for s in samples]),
        "by_endpoint": {},
    }
    for ep in sorted({s["endpoint"] for s in samples}):
        result["by_endpoint"][ep] = summarise([s["ms"] for s in samples if s["endpoint"] == ep])
    result["_created_ids"] = [s["id"] for s in samples if s.get("id")]
    return result


def verify_writes(base_url: str, created_ids: List[str], timeout: float) -> dict:
    """Every report the benchmark created must be readable afterwards."""
    status, _, body, err = _request("GET", base_url.rstrip("/") + "/api/v1/reports?limit=500", None, timeout)
    if status != 200 or not body:
        return {"checked": False, "error": err or f"HTTP {status}"}
    listed = {r["id"] for r in body.get("reports", [])}
    # The list endpoint caps at 500 newest; only check what can be listed.
    expected = created_ids[-500:]
    missing = [i for i in expected if i not in listed]
    return {"checked": True, "expected": len(expected), "missing": len(missing), "missing_examples": missing[:5]}


def write_reports(results: dict, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "nfr_bench.json").write_text(json.dumps(results, indent=2), encoding="utf-8")

    lines = [
        "# NFR benchmark: report sync API under concurrent load",
        "",
        f"- Run at: {results['started_at']}",
        f"- Target: {results['target']}",
        f"- Mix: {int(results['config']['read_ratio'] * 100)}% `GET /api/v1/reports`, "
        f"{100 - int(results['config']['read_ratio'] * 100)}% `POST /api/v1/reports`; "
        f"{results['config']['requests_per_client']} requests per client",
        f"- p95 budget: {results['config']['p95_budget_ms']} ms",
        f"- Host: {results['host']}",
        "",
        "| Concurrent clients | Requests | Errors | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) | max (ms) | p95 within budget |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|:---:|",
    ]
    for lvl in results["levels"]:
        o = lvl["overall"]
        lines.append(
            f"| {lvl['concurrent_clients']} | {lvl['requests']} | {lvl['errors']} | {lvl['throughput_rps']} | "
            f"{o['p50_ms']} | {o['p95_ms']} | {o['p99_ms']} | {o['max_ms']} | "
            f"{'yes' if lvl['p95_ok'] else 'NO'} |")
    lines += ["", "Per endpoint:", "",
              "| Concurrent clients | Endpoint | Count | p50 (ms) | p95 (ms) | max (ms) |",
              "|---:|---|---:|---:|---:|---:|"]
    for lvl in results["levels"]:
        for ep, s in lvl["by_endpoint"].items():
            lines.append(f"| {lvl['concurrent_clients']} | `{ep}` | {s['count']} | {s['p50_ms']} | "
                         f"{s['p95_ms']} | {s['max_ms']} |")
    v = results["write_check"]
    lines += ["", f"Write check: {v.get('expected', 0) - v.get('missing', 0)}/{v.get('expected', 0)} "
                  f"created reports read back." if v.get("checked") else f"Write check failed: {v.get('error')}",
              "", f"**Result: {'PASS' if results['passed'] else 'FAIL'}**", ""]
    (out_dir / "nfr_bench.md").write_text("\n".join(lines), encoding="utf-8")


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", help="Base URL of a running backend. Omit to start a throwaway local one.")
    ap.add_argument("--levels", type=int, nargs="+", default=[50, 100],
                    help="Concurrent client counts to test (default: 50 100)")
    ap.add_argument("--requests-per-client", type=int, default=5)
    ap.add_argument("--read-ratio", type=float, default=0.7, help="Share of GETs, 0..1 (default 0.7)")
    ap.add_argument("--seed-reports", type=int, default=100,
                    help="Reports created before measuring so GETs return realistic payloads (local server only)")
    ap.add_argument("--p95-budget-ms", type=float, default=1000.0)
    ap.add_argument("--timeout", type=float, default=30.0, help="Per-request timeout in seconds")
    ap.add_argument("--out-dir", type=Path, default=HERE / "eval_results")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    if not 0 <= args.read_ratio <= 1:
        ap.error("--read-ratio must be between 0 and 1")
    if any(lvl < 1 for lvl in args.levels) or args.requests_per_client < 1:
        ap.error("--levels and --requests-per-client must be positive")

    run_id = uuid.uuid4().hex[:8]
    server = None
    tmp = None
    if args.url:
        base_url = args.url
        target = base_url
    else:
        tmp = tempfile.TemporaryDirectory(prefix="clearflow-bench-")
        base_url, server = start_local_server(tmp.name)
        target = f"in-process uvicorn + SQLite ({base_url})"
    LOG.info("Target: %s (run id %s)", target, run_id)

    seq = 0
    if server is not None and args.seed_reports:
        for _ in range(args.seed_reports):
            _request("POST", base_url + "/api/v1/reports", _new_report(run_id, seq), args.timeout)
            seq += 1
        LOG.info("Seeded %d reports", args.seed_reports)

    # Warm up (imports, SQLite page cache, first-connection costs) so they don't land in the numbers.
    for _ in range(5):
        _request("GET", base_url + "/api/v1/reports?limit=200", None, args.timeout)

    levels, created = [], []
    for clients in args.levels:
        LOG.info("Level: %d concurrent clients x %d requests", clients, args.requests_per_client)
        lvl = run_level(base_url, clients, args.requests_per_client, args.read_ratio, args.timeout, run_id, seq)
        seq += clients * args.requests_per_client
        created.extend(lvl.pop("_created_ids"))
        lvl["p95_ok"] = lvl["overall"].get("p95_ms", float("inf")) <= args.p95_budget_ms
        levels.append(lvl)
        o = lvl["overall"]
        LOG.info("  %d req, %d errors, %.1f req/s | p50 %.1f ms | p95 %.1f ms | p99 %.1f ms | max %.1f ms",
                 lvl["requests"], lvl["errors"], lvl["throughput_rps"] or 0,
                 o["p50_ms"], o["p95_ms"], o["p99_ms"], o["max_ms"])
        for ep, s in lvl["by_endpoint"].items():
            LOG.info("    %-14s p50 %.1f ms | p95 %.1f ms (n=%d)", ep, s["p50_ms"], s["p95_ms"], s["count"])
        if lvl["errors"]:
            LOG.warning("  errors: %s", "; ".join(lvl["error_examples"]))

    write_check = verify_writes(base_url, created, args.timeout)
    LOG.info("Write check: %s", write_check)

    passed = (all(l["p95_ok"] and l["errors"] == 0 for l in levels)
              and write_check.get("checked") and write_check.get("missing") == 0)
    results = {
        "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "target": target,
        "host": f"{platform.system()} {platform.machine()}, Python {platform.python_version()}, "
                f"{os.cpu_count()} CPUs",
        "config": {"levels": args.levels, "requests_per_client": args.requests_per_client,
                   "read_ratio": args.read_ratio, "p95_budget_ms": args.p95_budget_ms,
                   "seed_reports": args.seed_reports if server is not None else 0},
        "levels": levels,
        "write_check": write_check,
        "passed": bool(passed),
    }
    write_reports(results, args.out_dir)
    LOG.info("Wrote %s and %s", args.out_dir / "nfr_bench.json", args.out_dir / "nfr_bench.md")
    LOG.info("RESULT: %s", "PASS" if passed else "FAIL")

    if server is not None:
        server.should_exit = True
        time.sleep(0.3)
    if tmp is not None:
        tmp.cleanup()
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
