"""Run:  pip install pytest httpx  &&  pytest -q   (from the backend folder)"""
import os
import tempfile

_tmp = tempfile.mkdtemp()
os.environ["CLEARFLOW_DB"] = os.path.join(_tmp, "t.db")
os.environ["CLEARFLOW_PHOTOS"] = os.path.join(_tmp, "photos")
os.environ["CLEARFLOW_DEMO"] = "1"
os.environ["MAX_REPORTS_PER_DEVICE_HOUR"] = "100"

from io import BytesIO  # noqa: E402

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from reports_api import router  # noqa: E402

app = FastAPI()
app.include_router(router)
client = TestClient(app)

DEV_A = "device-aaaaaaaa"
DEV_B = "device-bbbbbbbb"
DEV_C = "device-cccccccc"
DEV_D = "device-dddddddd"


def _report(rid, lat=3.1281, lon=101.6505, htype="Blocked Drain", sev="Medium", dev=DEV_A, email="ali@siswa.um.edu.my"):
    return {
        "id": rid, "title": "Drain blocked", "description": "d", "location_name": "FCSIT",
        "hazard_type": htype, "severity": sev, "latitude": lat, "longitude": lon,
        "timestamp": "10 Nov, 10:00", "ai_confidence": 0.8, "ai_triage_note": "n",
        "reporter_email": email, "timeline": f"10:00 • Submitted by {email}", "device_id": dev,
    }


def _admin_token():
    r = client.post("/api/v1/admin/login", json={"pin": "UM2026"})
    assert r.status_code == 200
    return r.json()["token"]


def test_create_is_idempotent_and_listed():
    r = client.post("/api/v1/reports", json=_report("CF-T1", lat=3.2000))
    assert r.status_code == 200 and r.json()["created"] is True
    again = client.post("/api/v1/reports", json=_report("CF-T1", lat=3.2000))
    assert again.status_code == 200 and again.json()["created"] is False
    ids = [x["id"] for x in client.get("/api/v1/reports", params={"device_id": DEV_A}).json()["reports"]]
    assert ids.count("CF-T1") == 1


def test_duplicate_within_50m_merges_and_escalates():
    client.post("/api/v1/reports", json=_report("CF-M1", lat=3.3000, dev=DEV_A))
    r = client.post("/api/v1/reports", json=_report("CF-M2", lat=3.30005, sev="Critical", dev=DEV_B))
    body = r.json()
    assert body["merged_into"] == "CF-M1" and body["created"] is False
    assert body["report"]["severity"] == "Critical" and body["report"]["upvotes"] == 2

    # Both devices should see the same upgraded report after their next sync.
    for device_id in (DEV_A, DEV_B):
        response = client.get("/api/v1/reports", params={"device_id": device_id})
        assert response.status_code == 200
        reports = {report["id"]: report for report in response.json()["reports"]}
        assert reports["CF-M1"]["severity"] == "Critical"
        assert "CF-M2" not in reports

    # far away -> not merged
    far = client.post("/api/v1/reports", json=_report("CF-M3", lat=3.3100, dev=DEV_B))
    assert far.json()["merged_into"] is None


def test_retry_of_merged_report_preserves_target_even_after_resolution():
    first = _report("CF-RETRY-BASE", lat=4.1000, lon=101.702, dev=DEV_A)
    duplicate = _report("CF-RETRY-SECOND", lat=4.10005, lon=101.702, sev="Critical", dev=DEV_B)
    created = client.post("/api/v1/reports", json=first)
    assert created.status_code == 200 and created.json()["created"]

    merged = client.post("/api/v1/reports", json=duplicate)
    assert merged.status_code == 200
    original = merged.json()
    assert original["merged_into"] == first["id"]
    assert original["report"]["upvotes"] == 2
    assert original["report"]["severity"] == "Critical"

    retry = client.post("/api/v1/reports", json=duplicate)
    assert retry.status_code == 200
    assert retry.json() == original

    closed = client.post(
        f'/api/v1/reports/{first["id"]}/status', json={"status": "Resolved"},
        headers={"Authorization": f"Bearer {_admin_token()}"},
    )
    assert closed.status_code == 200
    retry_after_close = client.post("/api/v1/reports", json=duplicate)
    assert retry_after_close.status_code == 200
    body = retry_after_close.json()
    assert body["created"] is False
    assert body["merged_into"] == first["id"]
    assert body["report"]["status"] == "Resolved"
    assert body["report"]["timeline"] == closed.json()["report"]["timeline"]

    listed = client.get("/api/v1/reports").json()["reports"]
    ids = {report["id"] for report in listed}
    assert first["id"] in ids and duplicate["id"] not in ids


def test_one_upvote_per_device():
    client.post("/api/v1/reports", json=_report("CF-U1", lat=3.4000, dev=DEV_A))
    first = client.post("/api/v1/reports/CF-U1/upvote", json={"device_id": DEV_B}).json()["report"]
    second = client.post("/api/v1/reports/CF-U1/upvote", json={"device_id": DEV_B}).json()["report"]
    assert first["upvotes"] == 2 and second["upvotes"] == 2 and second["my_upvote"] is True


def test_three_devices_resolve_report(monkeypatch):
    import reports_api

    monkeypatch.setattr(reports_api, "DEMO_MODE", False)
    client.post("/api/v1/reports", json=_report("CF-R1", lat=3.5000, dev=DEV_A))
    for dev in (DEV_A, DEV_B):
        rep = client.post("/api/v1/reports/CF-R1/resolve-vote", json={"device_id": dev}).json()["report"]
    assert rep["status"] != "Resolved" and rep["resolve_votes"] == 2
    # same device twice does not count
    rep = client.post("/api/v1/reports/CF-R1/resolve-vote", json={"device_id": DEV_B}).json()["report"]
    assert rep["resolve_votes"] == 2
    rep = client.post("/api/v1/reports/CF-R1/resolve-vote", json={"device_id": DEV_C}).json()["report"]
    assert rep["status"] == "Resolved" and rep["resolve_votes"] == 3


def test_demo_votes_allow_one_device_to_close_a_report():
    client.post("/api/v1/reports", json=_report("CF-D1", lat=3.6000, sev="Critical", dev=DEV_A))
    rep = None
    for i in range(3):
        rep = client.post("/api/v1/reports/CF-D1/resolve-vote", json={"device_id": DEV_A, "demo": i > 0}).json()["report"]
    assert rep["status"] == "Resolved"


def test_critical_report_stays_active_until_admin_confirms(monkeypatch):
    import reports_api

    monkeypatch.setattr(reports_api, "DEMO_MODE", False)
    created = client.post("/api/v1/reports", json=_report(
        "CF-CRIT1", lat=3.193, lon=101.702, htype="Flash Flood", sev="Critical",
    ))
    assert created.status_code == 200 and created.json()["created"]

    for device in (DEV_A, DEV_B, DEV_C, DEV_D):
        response = client.post("/api/v1/reports/CF-CRIT1/resolve-vote", json={"device_id": device})
        assert response.status_code == 200
    report = response.json()["report"]
    assert report["resolve_votes"] == 3
    assert report["status"] == "Submitted"
    assert "awaiting JPPHB confirmation" in report["timeline"]

    path = "/api/v1/reports/CF-CRIT1/status"
    assert client.post(path, json={"status": "Resolved"}).status_code == 401
    closed = client.post(path, json={"status": "Resolved"},
                         headers={"Authorization": f"Bearer {_admin_token()}"})
    assert closed.status_code == 200
    assert closed.json()["report"]["status"] == "Resolved"


def test_status_requires_admin_token():
    client.post("/api/v1/reports", json=_report("CF-S1", lat=3.7000))
    assert client.post("/api/v1/reports/CF-S1/status", json={"status": "Verified"}).status_code == 401
    bad = client.post("/api/v1/reports/CF-S1/status", json={"status": "Verified"}, headers={"Authorization": "Bearer nope"})
    assert bad.status_code == 401
    ok = client.post("/api/v1/reports/CF-S1/status", json={"status": "In Progress - JPPHB"},
                     headers={"Authorization": f"Bearer {_admin_token()}"})
    assert ok.status_code == 200 and ok.json()["report"]["status"] == "In Progress - JPPHB"
    invalid = client.post("/api/v1/reports/CF-S1/status", json={"status": "Hacked"},
                          headers={"Authorization": f"Bearer {_admin_token()}"})
    assert invalid.status_code == 422


def test_wrong_pin_is_rejected_then_locked_out():
    codes = [client.post("/api/v1/admin/login", json={"pin": f"bad{i}"}).status_code for i in range(6)]
    assert codes[:5] == [401] * 5 and codes[5] == 429


def test_other_devices_do_not_see_email_addresses():
    client.post("/api/v1/reports", json=_report("CF-P1", lat=3.8000, dev=DEV_A, email="ali@siswa.um.edu.my"))
    mine = [r for r in client.get("/api/v1/reports", params={"device_id": DEV_A}).json()["reports"] if r["id"] == "CF-P1"][0]
    other = [r for r in client.get("/api/v1/reports", params={"device_id": DEV_B}).json()["reports"] if r["id"] == "CF-P1"][0]
    assert mine["reporter_email"] == "ali@siswa.um.edu.my"
    assert "ali@" not in other["reporter_email"] and "ali@" not in other["timeline"]
    assert other["reporter_email"].startswith("a***@")


def test_validation_and_rate_limit(monkeypatch):
    import reports_api
    monkeypatch.setattr(reports_api, "MAX_CREATES_PER_HOUR", 5)
    assert client.post("/api/v1/reports", json=_report("CF-V1", htype="Alien")).status_code == 422
    assert client.post("/api/v1/reports", json=_report("../etc", lat=3.9)).status_code == 422
    codes = [client.post("/api/v1/reports", json=_report(f"CF-RL{i}", lat=4.0 + i * 0.01, dev=DEV_D)).status_code
             for i in range(7)]
    assert codes[:5] == [200] * 5 and 429 in codes[5:]


def test_photo_upload_download_and_single_photo_rule():
    from PIL import Image

    client.post("/api/v1/reports", json=_report("CF-PH1", lat=4.5000))
    buf = BytesIO()
    Image.new("RGB", (2000, 1500), (120, 80, 40)).save(buf, "JPEG")
    files = {"image": ("p.jpg", buf.getvalue(), "image/jpeg")}
    other_device = client.post(
        "/api/v1/reports/CF-PH1/photo", files=files, data={"device_id": DEV_B},
    )
    assert other_device.status_code == 403
    assert client.get("/api/v1/reports/CF-PH1/photo").status_code == 404

    assert client.post("/api/v1/reports/CF-PH1/photo", files=files, data={"device_id": DEV_A}).status_code == 200
    got = client.get("/api/v1/reports/CF-PH1/photo")
    assert got.status_code == 200 and Image.open(BytesIO(got.content)).size[0] <= 1280
    files = {"image": ("p.jpg", buf.getvalue(), "image/jpeg")}
    assert client.post("/api/v1/reports/CF-PH1/photo", files=files, data={"device_id": DEV_A}).status_code == 409
    assert client.get("/api/v1/reports/CF-NOPE/photo").status_code == 404
    bad = {"image": ("x.txt", b"hello", "text/plain")}
    assert client.post("/api/v1/reports/CF-PH1/photo", files=bad, data={"device_id": DEV_A}).status_code == 415


def test_concurrent_creates_and_syncs_lose_no_writes():
    """NFR-Reliability: 60 phones submitting and 40 syncing at once -> no errors, no lost or merged reports."""
    from concurrent.futures import ThreadPoolExecutor

    writers, readers = 60, 40
    ids = [f"CF-CONC{i}" for i in range(writers)]

    def create(i):
        # ~150 m apart and one device each, so neither the 50 m merge nor the rate limit applies.
        body = _report(ids[i], lat=5.0 + i * 0.00135, lon=102.0, dev=f"device-conc{i:04d}")
        return client.post("/api/v1/reports", json=body)

    def sync(i):
        return client.get("/api/v1/reports", params={"device_id": f"device-sync{i:04d}", "limit": 500})

    with ThreadPoolExecutor(max_workers=writers + readers) as pool:
        futures = [pool.submit(create, i) for i in range(writers)] + [pool.submit(sync, i) for i in range(readers)]
        responses = [f.result() for f in futures]

    assert all(r.status_code == 200 for r in responses), {r.status_code for r in responses}
    created = responses[:writers]
    assert all(r.json()["created"] is True and r.json()["merged_into"] is None for r in created)
    assert sorted(r.json()["report"]["id"] for r in created) == sorted(ids)

    listed = client.get("/api/v1/reports", params={"limit": 500}).json()["reports"]
    listed_ids = [r["id"] for r in listed]
    assert all(listed_ids.count(i) == 1 for i in ids)


def test_list_reports_payload_shape():
    """The sync endpoint returns plain JSON the Android SyncClient can parse."""
    client.post("/api/v1/reports", json=_report("CF-SHAPE", lat=5.9, lon=103.0))
    r = client.get("/api/v1/reports", params={"device_id": DEV_A})
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/json")
    body = r.json()
    assert isinstance(body["server_time"], int)
    mine = next(x for x in body["reports"] if x["id"] == "CF-SHAPE")
    assert mine["is_mine"] is True and mine["my_upvote"] is True and mine["has_photo"] is False
    assert mine["reporter_email"] == "ali@siswa.um.edu.my"
