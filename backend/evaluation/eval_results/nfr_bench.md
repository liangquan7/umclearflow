# NFR benchmark: report sync API under concurrent load

- Run at: 2026-12-13T04:43:25+00:00
- Target: in-process uvicorn + SQLite (http://127.0.0.1:52869)
- Mix: 70% `GET /api/v1/reports`, 30% `POST /api/v1/reports`; 5 requests per client
- p95 budget: 1000.0 ms
- Host: Linux x86_64, Python 3.13.18, 4 CPUs

| Concurrent clients | Requests | Errors | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) | max (ms) | p95 within budget |
|---:|---:|---:|---:|---:|---:|---:|---:|:---:|
| 50 | 250 | 0 | 247.6 | 182.82 | 231.87 | 235.49 | 235.93 | yes |
| 100 | 500 | 0 | 233.0 | 409.27 | 466.3 | 475.85 | 478.37 | yes |

Per endpoint:

| Concurrent clients | Endpoint | Count | p50 (ms) | p95 (ms) | max (ms) |
|---:|---|---:|---:|---:|---:|
| 50 | `GET /reports` | 175 | 198.55 | 233.2 | 235.93 |
| 50 | `POST /reports` | 75 | 169.57 | 192.51 | 194.25 |
| 100 | `GET /reports` | 350 | 411.0 | 469.81 | 478.37 |
| 100 | `POST /reports` | 150 | 402.47 | 419.21 | 448.93 |

Write check: 225/225 created reports read back.

**Result: PASS**
