"""Run: pytest -q evaluation/test_bench_nfr.py   (keeps the NFR benchmark itself honest)"""
import json
import math

import bench_nfr as B


def test_summarise_reports_percentiles():
    s = B.summarise(list(range(1, 101)))  # 1..100 ms
    assert s["count"] == 100
    assert s["p50_ms"] == 50.5 and s["p95_ms"] == 95.05 and s["max_ms"] == 100
    assert B.summarise([]) == {"count": 0}


def _haversine_m(lat1, lon1, lat2, lon2):
    # Local copy: importing reports_api here would create a DB file before the env is configured.
    r = 6371000.0
    d_lat, d_lon = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(d_lat / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(d_lon / 2) ** 2
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def test_generated_reports_are_valid_and_never_merge():
    reps = [B._new_report("abcd1234", i) for i in range(1000)]
    assert len({r["id"] for r in reps}) == 1000 and len({r["device_id"] for r in reps}) == 1000
    assert all(len(r["id"]) <= 40 and len(r["device_id"]) >= 8 for r in reps)
    # Consecutive reports of the same type are > 50 m apart (the server's merge radius).
    same_type = [r for r in reps if r["hazard_type"] == reps[0]["hazard_type"]]
    for a, b in zip(same_type, same_type[1:]):
        assert _haversine_m(a["latitude"], a["longitude"], b["latitude"], b["longitude"]) > 50


def test_benchmark_smoke_run_passes(tmp_path):
    code = B.main(["--levels", "5", "10", "--requests-per-client", "2", "--seed-reports", "5",
                   "--p95-budget-ms", "10000", "--out-dir", str(tmp_path)])
    assert code == 0
    res = json.loads((tmp_path / "nfr_bench.json").read_text())
    assert [l["concurrent_clients"] for l in res["levels"]] == [5, 10]
    assert all(l["errors"] == 0 and l["requests"] == l["concurrent_clients"] * 2 for l in res["levels"])
    assert res["write_check"]["missing"] == 0 and res["passed"] is True
    assert "p95 (ms)" in (tmp_path / "nfr_bench.md").read_text()
