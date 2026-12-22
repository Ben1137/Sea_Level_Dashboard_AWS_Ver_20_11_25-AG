"""
Reverse API ("API הפוך"): the on-prem sync endpoint (shared/sync_api.py + /api/sync/monitors_info2)
and the AWS pull Lambda (lambdas/pull_onprem). The end-to-end test serves the endpoint from a fake
HTTP server and loads into the production schema (SNAP_DB_URI) to show the minute runs are idempotent.
"""
import gzip
import json
import threading
import unittest.mock as mock
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from test_import_snapshot import MON_COLS, snap_engine  # noqa: F401  (fixture)


# ---------------------------------------------------------------------------
# shared/sync_api.py (no database)
# ---------------------------------------------------------------------------

def test_window_hours_and_dates(monkeypatch):
    from shared import sync_api
    now = datetime(2026, 12, 22, 12, 0)
    assert sync_api.window(3, None, None, now) == (datetime(2026, 12, 22, 9, 0), None)
    assert sync_api.window(None, "2026-12-02", "2026-12-03", now) == (datetime(2026, 12, 2), datetime(2026, 12, 3))
    assert sync_api.window(None, "2026-12-20T20:06:00", None, now) == (datetime(2026, 12, 20, 20, 6), None)


@pytest.mark.parametrize("hours,start,end", [
    (3, "2026-12-01", None),          # both
    (None, None, None),               # neither
    (0.0, None, None),                # not positive
    (24 * 20, None, None),            # longer than 15 days
    (None, "2026-11-01", None),       # open window longer than 15 days
    (None, "2026-12-03", "2026-12-02"),
    (None, "yesterday", None),
])
def test_window_rejects(hours, start, end):
    from shared import sync_api
    with pytest.raises(sync_api.SyncApiError) as err:
        sync_api.window(hours, start, end, datetime(2026, 12, 22, 12, 0))
    assert err.value.status == 400


def test_token_disabled_wrong_right(monkeypatch):
    from shared import sync_api
    monkeypatch.delenv("SYNC_API_TOKEN", raising=False)
    with pytest.raises(sync_api.SyncApiError) as err:
        sync_api.check_token("anything")
    assert err.value.status == 404
    monkeypatch.setenv("SYNC_API_TOKEN", "s3cret")
    for bad in (None, "", "nope"):
        with pytest.raises(sync_api.SyncApiError) as err:
            sync_api.check_token(bad)
        assert err.value.status == 401
    sync_api.check_token("s3cret")
    monkeypatch.setenv("SYNC_API_TOKEN", "dev-token, stg-token")     # one per environment
    sync_api.check_token("stg-token")
    with pytest.raises(sync_api.SyncApiError):
        sync_api.check_token("dev-token, stg-token")


def test_ip_allow_list(monkeypatch):
    from shared import sync_api
    monkeypatch.delenv("SYNC_API_ALLOWED_IPS", raising=False)
    sync_api.check_ip("1.2.3.4")                               # empty list = any
    monkeypatch.setenv("SYNC_API_ALLOWED_IPS", "51.17.0.0/16, 85.155.88.90/32")
    sync_api.check_ip("51.17.91.85")
    for bad in ("1.2.3.4", None, "not-an-ip"):
        with pytest.raises(sync_api.SyncApiError) as err:
            sync_api.check_ip(bad)
        assert err.value.status == 403


def test_endpoint_hidden_without_token(monkeypatch):
    monkeypatch.delenv("SYNC_API_TOKEN", raising=False)
    monkeypatch.setenv("AUTH_MODE", "disabled")
    from fastapi.testclient import TestClient
    import app as app_module
    client = TestClient(app_module.app)
    assert client.get("/api/sync/monitors_info2?hours=3").status_code == 404
    monkeypatch.setenv("SYNC_API_TOKEN", "s3cret")
    assert client.get("/api/sync/monitors_info2?hours=3").status_code == 401
    r = client.get("/api/sync/monitors_info2?hours=999", headers={"X-Sync-Token": "s3cret"})
    assert r.status_code == 400


def test_endpoint_returns_rows(monkeypatch, database):
    monkeypatch.setenv("AUTH_MODE", "disabled")
    monkeypatch.setenv("SYNC_API_TOKEN", "s3cret")
    from fastapi.testclient import TestClient
    import app as app_module
    client = TestClient(app_module.app)
    r = client.get("/api/sync/monitors_info2?start=2026-10-08&end=2026-10-09", headers={"X-Sync-Token": "s3cret"})
    assert r.status_code == 200, r.text
    lines = r.text.strip().splitlines()
    assert lines[0].split(",")[:2] == ["Tab_TabularTag", "Tab_DateTime"]
    assert int(r.headers["X-Row-Count"]) == len(lines) - 1 > 0
    assert all("2026-10-08" in line for line in lines[1:])


def test_offsets_endpoint(monkeypatch, database):
    monkeypatch.setenv("AUTH_MODE", "disabled")
    monkeypatch.setenv("SYNC_API_TOKEN", "s3cret")
    from fastapi.testclient import TestClient
    import app as app_module
    client = TestClient(app_module.app)
    assert client.get("/api/sync/calibration_offsets").status_code == 401
    r = client.get("/api/sync/calibration_offsets", headers={"X-Sync-Token": "s3cret"})
    assert r.status_code == 200, r.text
    head = r.text.splitlines()[0].split(",")
    assert head[:3] == ["Tab_TabularTag", "Tab_DateTime", "Offset"]
    assert int(r.headers["X-Row-Count"]) == len(r.text.strip().splitlines()) - 1


# ---------------------------------------------------------------------------
# lambdas/pull_onprem (no database)
# ---------------------------------------------------------------------------

def test_requests_for_minute_and_deep():
    from lambdas.pull_onprem.main import requests_for
    assert requests_for({}) == [{"hours": "3"}]
    assert requests_for({"hours": 336}) == [{"hours": "336"}]
    with pytest.raises(ValueError):
        requests_for({"hours": 0})


def test_requests_for_catch_up_by_day(monkeypatch):
    from lambdas.pull_onprem.main import requests_for
    got = requests_for({"since": "2026-12-19"}, today=date(2026, 12, 22))
    assert got == [{"start": "2026-12-19", "end": "2026-12-20"}, {"start": "2026-12-20", "end": "2026-12-21"},
                   {"start": "2026-12-21", "end": "2026-12-22"}, {"start": "2026-12-22"}]   # today stays open
    assert requests_for({"since": "2026-12-02", "until": "2026-12-04"}, today=date(2026, 12, 22)) == [
        {"start": "2026-12-02", "end": "2026-12-03"}, {"start": "2026-12-03", "end": "2026-12-04"}]
    monkeypatch.setenv("PULL_MAX_DAYS_PER_RUN", "2")
    assert len(requests_for({"since": "2026-12-01"}, today=date(2026, 12, 22))) == 2


def test_reshape_drops_unknown_columns():
    from lambdas.pull_onprem.main import reshape
    src = ("\ufeffTab_TabularTag,Tab_DateTime,Calibration_Offset,Extra\n"
           "65,2026-12-22 10:00:00,0.1,x\n66,2026-12-22 10:01:00,,y\n").encode("utf-8")
    body, rows = reshape(src, {"Tab_TabularTag", "Tab_DateTime", "Calibration_Offset"})
    assert rows == 2
    expected = "Tab_TabularTag,Tab_DateTime\n65,2026-12-22 10:00:00\n66,2026-12-22 10:01:00\n"
    assert gzip.decompress(body).decode() == expected
    assert reshape(b"", {"x"}) == (b"", 0)


def test_handler_raises_on_http_error(monkeypatch):
    import lambdas.pull_onprem.main as mod
    monkeypatch.setattr(mod, "target_columns", lambda: {"Tab_DateTime"})
    monkeypatch.setattr(mod, "fetch", mock.Mock(side_effect=RuntimeError("on-prem API 401")))
    with pytest.raises(RuntimeError):
        mod.handler({"hours": 3}, None)


# ---------------------------------------------------------------------------
# End to end: fake on-prem HTTP server → pull Lambda → production schema
# ---------------------------------------------------------------------------

def _csv(minutes):
    head = ",".join(MON_COLS)
    out = [head]
    for m in minutes:
        ts = f"2026-12-22 10:{m:02d}:00"
        row = {"Tab_DateTime": ts, "Tab_Value_mDepth": "1.5", "Tab_TabularTag": "PULL", "Tab_DateTime_Source": ts,
               "Tab_Value_mDepthC1": "1.5", "Tab_Value_monT2m": "20.0", "Calibration_Offset": "0"}
        out.append(",".join(row.get(c, "") for c in MON_COLS))
    return ("\n".join(out) + "\n").encode()


class _FakeOnPrem(BaseHTTPRequestHandler):
    minutes = [0, 1, 2]
    seen = []

    offsets = ["Tab_TabularTag,Tab_DateTime,Offset,Audit_Id,Deleted"]

    def do_GET(self):
        type(self).seen.append((self.path, self.headers.get("X-Sync-Token")))
        if self.headers.get("X-Sync-Token") != "tok":
            self.send_response(401)
            self.end_headers()
            self.wfile.write(b'{"detail":"Invalid or missing X-Sync-Token"}')
            return
        if self.path.startswith("/api/sync/calibration_offsets"):
            body = gzip.compress(("\n".join(type(self).offsets) + "\n").encode())
        else:
            body = gzip.compress(_csv(type(self).minutes))
        self.send_response(200)
        self.send_header("Content-Type", "text/csv")
        self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def _run_pull(monkeypatch, db_uri, url, token="tok", event=None):
    import importlib
    import urllib.parse as up

    import lambdas.import_snapshot.main as imp
    import lambdas.pull_onprem.main as pull

    p = up.urlparse(db_uri.replace("+psycopg2", ""))
    db_secret = {"host": p.hostname, "port": p.port or 5432, "dbname": p.path.lstrip("/"),
                 "username": p.username, "password": p.password or ""}
    secrets = {"db-arn": json.dumps(db_secret), "tok-arn": json.dumps({"token": token})}
    sm = mock.MagicMock()
    sm.get_secret_value.side_effect = lambda SecretId: {"SecretString": secrets[SecretId]}
    monkeypatch.setenv("DB_SECRET_ARN", "db-arn")
    monkeypatch.setenv("PULL_TOKEN_SECRET_ARN", "tok-arn")
    monkeypatch.setenv("ONPREM_API_URL", url)
    monkeypatch.setenv("DB_NAME", db_secret["dbname"])

    importlib.reload(imp)
    importlib.reload(pull)
    orig = imp.psycopg2.connect

    def _no_ssl(**kw):
        kw["sslmode"] = "disable"
        return orig(**kw)

    with mock.patch.object(imp, "boto3") as b3, mock.patch.object(pull, "boto3") as b3p, \
            mock.patch.object(imp.psycopg2, "connect", side_effect=_no_ssl):
        b3.client.return_value = sm
        b3p.client.return_value = sm
        return pull.handler(event or {"hours": 3}, None)


@pytest.fixture
def fake_onprem():
    srv = HTTPServer(("127.0.0.1", 0), _FakeOnPrem)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    _FakeOnPrem.seen = []
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_pull_end_to_end_idempotent(monkeypatch, snap_engine, fake_onprem):  # noqa: F811
    _FakeOnPrem.minutes = [0, 1, 2]
    first = _run_pull(monkeypatch, snap_engine, fake_onprem)
    assert (first["summary"]["staged"], first["summary"]["inserted"]) == (3, 3)
    path, token = _FakeOnPrem.seen[-1]
    assert path == "/api/sync/monitors_info2?hours=3" and token == "tok"

    _FakeOnPrem.minutes = [0, 1, 2, 3]            # next minute: same window plus one new row
    second = _run_pull(monkeypatch, snap_engine, fake_onprem)
    assert (second["summary"]["staged"], second["summary"]["inserted"]) == (4, 1)

    from sqlalchemy import create_engine, text
    eng = create_engine(snap_engine)
    with eng.connect() as conn:
        n = conn.execute(text('SELECT count(*) FROM "Monitors_info2" WHERE "Tab_TabularTag" = \'PULL\'')).scalar()
    eng.dispose()
    assert n == 4


def test_pull_wrong_token_raises(monkeypatch, snap_engine, fake_onprem):  # noqa: F811
    with pytest.raises(RuntimeError, match="401"):
        _run_pull(monkeypatch, snap_engine, fake_onprem, token="wrong")


def _offsets_in_db(db_uri):
    from sqlalchemy import create_engine, text
    eng = create_engine(db_uri)
    with eng.connect() as conn:
        rows = conn.execute(text('SELECT "Tab_TabularTag", "Offset", "Deleted" FROM "Calibration_Offsets" '
                                 'ORDER BY "Tab_DateTime"')).fetchall()
    eng.dispose()
    return [tuple(r) for r in rows]


def test_mirror_offsets_replaces_table(monkeypatch, snap_engine, fake_onprem):  # noqa: F811
    head = "Tab_TabularTag,Tab_DateTime,Offset,Audit_Id,Deleted"
    _FakeOnPrem.offsets = [head, "PULL,2026-12-22 10:00:00,-0.2,7,false", "PULL,2026-12-22 10:01:00,-0.2,7,false"]
    out = _run_pull(monkeypatch, snap_engine, fake_onprem, event={"offsets": True})
    assert out["offsets"]["after"] == 2
    assert _FakeOnPrem.seen[-1][0] == "/api/sync/calibration_offsets"

    # An admin reverted one correction and deleted a point on the server: the next mirror follows exactly.
    _FakeOnPrem.offsets = [head, "PULL,2026-12-22 10:05:00,0,9,true"]
    out = _run_pull(monkeypatch, snap_engine, fake_onprem, event={"offsets": True})
    assert (out["offsets"]["before"], out["offsets"]["after"]) == (2, 1)
    assert _offsets_in_db(snap_engine) == [("PULL", 0.0, True)]

    # An empty answer must not wipe the corrections...
    _FakeOnPrem.offsets = [head]
    with pytest.raises(RuntimeError, match="not replacing"):
        _run_pull(monkeypatch, snap_engine, fake_onprem, event={"offsets": True})
    assert len(_offsets_in_db(snap_engine)) == 1
    # ...unless asked explicitly.
    out = _run_pull(monkeypatch, snap_engine, fake_onprem, event={"offsets": True, "force": True})
    assert out["offsets"]["after"] == 0
