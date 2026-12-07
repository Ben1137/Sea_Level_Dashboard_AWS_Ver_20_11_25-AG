"""API protection: every data route needs a valid Cognito ID token; admin routes need the admin."""
import time

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jose import jwk, jwt

POOL, CLIENT_ID, REGION = "il-central-1_TEST", "test-client", "il-central-1"
ISS = f"https://cognito-idp.{REGION}.amazonaws.com/{POOL}"


@pytest.fixture(scope="module")
def keys():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    pub = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    public_jwk = jwk.construct(pub, "RS256").to_dict()
    public_jwk.update(kid="k1", use="sig", alg="RS256")
    public_jwk = {k: (v.decode() if isinstance(v, bytes) else v) for k, v in public_jwk.items()}
    return pem, public_jwk


@pytest.fixture(scope="module")
def client(keys, monkeypatch_module):
    monkeypatch_module.setenv("AUTH_MODE", "cognito")
    monkeypatch_module.setenv("COGNITO_REGION", REGION)
    monkeypatch_module.setenv("COGNITO_USER_POOL_ID", POOL)
    monkeypatch_module.setenv("COGNITO_APP_CLIENT_ID", CLIENT_ID)
    from shared import auth
    auth._JWKS_CACHE.update(keys=[keys[1]], fetched=time.time() + 10_000)
    from fastapi.testclient import TestClient
    import app as app_module
    return TestClient(app_module.app)


@pytest.fixture(scope="module")
def monkeypatch_module():
    mp = pytest.MonkeyPatch()
    yield mp
    mp.undo()


def token(keys, email="client@example.com", **overrides):
    claims = {"sub": email, "email": email, "email_verified": True, "aud": CLIENT_ID, "iss": ISS,
              "token_use": "id", "exp": int(time.time()) + 600, "iat": int(time.time())}
    claims.update(overrides)
    return jwt.encode(claims, keys[0], algorithm="RS256", headers={"kid": "k1"})


def H(t):
    return {"Authorization": f"Bearer {t}"}


def test_health_is_public(client):
    assert client.get("/api/health").status_code == 200


def test_mapframes_are_public(client):
    assert client.get("/api/mapframe").status_code == 200
    assert client.get("/api/mariners-mapframe").status_code == 200


@pytest.mark.parametrize("path", ["/api/me", "/api/stations", "/api/data", "/api/stations/map", "/api/live-data",
                                  "/api/analytics", "/api/sea-forecast", "/api/ims-warnings"])
def test_data_routes_require_token(client, path):
    assert client.get(path).status_code == 401


def test_rejects_bad_tokens(client, keys):
    assert client.get("/api/me", headers=H(token(keys, exp=int(time.time()) - 5))).status_code == 401   # expired
    assert client.get("/api/me", headers=H(token(keys, aud="other-app"))).status_code == 401            # wrong client
    assert client.get("/api/me", headers=H(token(keys, iss="https://evil"))).status_code == 401         # wrong issuer
    assert client.get("/api/me", headers=H(token(keys, token_use="access"))).status_code == 401         # access token
    forged = token(keys)[:-4] + "AAAA"
    assert client.get("/api/me", headers=H(forged)).status_code == 401                                   # bad signature


def test_client_user_signed_in_but_not_admin(client, keys):
    r = client.get("/api/me", headers=H(token(keys)))
    assert r.status_code == 200 and r.json()["is_admin"] is False
    assert client.post("/api/calibration/preview", json={}, headers=H(token(keys))).status_code == 403
    assert client.post("/api/cache/clear", headers=H(token(keys))).status_code == 403
    assert client.get("/api/metrics", headers=H(token(keys))).status_code == 403


def test_admin(client, keys):
    t = token(keys, email="benp@mapi.gov.il")
    assert client.get("/api/me", headers=H(t)).json()["is_admin"] is True
    # Admin email with unverified address is NOT admin
    assert client.get("/api/me", headers=H(token(keys, email="benp@mapi.gov.il", email_verified=False))).json()["is_admin"] is False


def test_calibration_rejects_non_json(client, keys):
    t = token(keys, email="benp@mapi.gov.il")
    r = client.post("/api/calibration/preview", content="x", headers={**H(t), "Content-Type": "text/plain"})
    assert r.status_code == 415


def test_docs_disabled_by_default(client):
    assert client.get("/api/docs").status_code in (401, 404)
    assert client.get("/docs").status_code == 404


def test_lambda_event_claims_are_trusted_only_from_api_gateway(client):
    """A client cannot smuggle claims: outside Lambda the app always verifies the bearer token."""
    r = client.get("/api/me", headers={"X-Claims": '{"email":"benp@mapi.gov.il"}'})
    assert r.status_code == 401


def test_signed_in_user_gets_corrected_data(client, keys, database):
    r = client.get("/api/data", params={"station": "Haifa", "start_date": "2026-10-08", "end_date": "2026-10-09"},
                   headers=H(token(keys)))
    assert r.status_code == 200, r.text


def test_export_requires_sign_in(client):
    assert client.get("/api/export").status_code == 401


def test_export_csv_direct_on_prem(client, keys, database):
    r = client.get("/api/export", params={"station": "Haifa", "start_date": "2026-10-08", "end_date": "2026-10-09",
                                          "fmt": "csv"}, headers=H(token(keys)))
    assert r.status_code == 200, r.text
    assert "attachment" in r.headers["content-disposition"]
    assert "Tab_DateTime" in r.content.decode("utf-8-sig").splitlines()[0]


def test_export_rejects_bad_format(client, keys):
    assert client.get("/api/export", params={"fmt": "exe"}, headers=H(token(keys))).status_code == 422


def test_export_is_full_resolution_and_raw_series_is_admin_only(client, keys, database):
    p = {"station": "Haifa", "start_date": "2026-10-08", "end_date": "2026-10-09", "fmt": "csv"}
    r = client.get("/api/export", params=p, headers=H(token(keys)))
    assert len(r.content.decode("utf-8-sig").splitlines()) == 2 * 1440 + 1      # every minute, not capped at 5000
    assert client.get("/api/export", params={**p, "series": "raw"}, headers=H(token(keys))).status_code == 403
    r = client.get("/api/export", params={**p, "series": "raw"}, headers=H(token(keys, email="benp@mapi.gov.il")))
    assert r.status_code == 200
    header = r.content.decode("utf-8-sig").splitlines()[0]
    assert "Raw_mDepthC1" in header and "Calibration_Offset" in header and "Deleted" in header
    assert client.get("/api/export", params={**p, "start_date": "2020-01-01"}, headers=H(token(keys))).status_code == 400


def test_reports_are_admin_only(client, keys):
    client_token = H(token(keys))
    assert client.get("/api/reports", headers=client_token).status_code == 403
    assert client.post("/api/reports/generate", json={"kind": "monthly", "year": 2026, "month": 10},
                       headers=client_token).status_code == 403
    assert client.get("/api/reports/download", params={"name": "sea_level_monthly_2026-10.zip"},
                      headers=client_token).status_code == 403
    admin = H(token(keys, email="benp@mapi.gov.il"))
    assert client.post("/api/reports/generate", json={"kind": "weekly", "year": 2026}, headers=admin).status_code == 400
    assert client.get("/api/reports/download", params={"name": "../../.env"}, headers=admin).status_code == 404


def test_tides_route(client, keys, database):
    r = client.get("/api/tides", params={"stations": "Haifa", "start_date": "2026-10-07", "end_date": "2026-10-09"},
                   headers=H(token(keys)))
    assert r.status_code == 200, r.text
    body = r.json()
    assert {"events", "daily", "method"} <= set(body)
    assert client.get("/api/tides", params={"stations": "Haifa", "start_date": "2026-01-01", "end_date": "2026-10-09"},
                      headers=H(token(keys))).status_code == 400   # > 92 days


def test_on_prem_console_admin_only_from_the_server_itself(monkeypatch):
    """AUTH_MODE=disabled: viewers everywhere; admin only for a browser on the server (loopback, no proxy)."""
    from shared.auth import local_identity, identity_from_event
    monkeypatch.setenv("AUTH_MODE", "disabled")
    monkeypatch.delenv("ALLOW_INSECURE_LOCAL_CALIBRATION", raising=False)
    monkeypatch.setenv("LOCAL_ADMIN_ON_SERVER", "true")
    assert local_identity("127.0.0.1", {}).is_admin is True
    assert local_identity("::1", {}).is_admin is True
    assert local_identity("10.0.0.7", {}).is_admin is False                       # any other PC
    assert local_identity("127.0.0.1", {"x-forwarded-for": "1.2.3.4"}).is_admin is False   # via a proxy
    console = local_identity("127.0.0.1", {})
    event = {"requestContext": {"authorizer": {"claims": {"sub": console.sub, "email": console.email,
                                                          "email_verified": "true"}}}}
    assert identity_from_event(event).is_admin is True                            # calibration handlers agree
    monkeypatch.setenv("LOCAL_ADMIN_ON_SERVER", "false")
    assert local_identity("127.0.0.1", {}).is_admin is False
    monkeypatch.setenv("LOCAL_ADMIN_ON_SERVER", "true")
    monkeypatch.setenv("AUTH_MODE", "cognito")
    ident = local_identity("127.0.0.1", {})
    assert ident is None or ident.is_admin is False                               # never with real sign-in


# ---------------------------------------------------------------------------
# Plans: free (data up to today 00:00), premium (live), admin (everything) — shared/access.py
# ---------------------------------------------------------------------------

def _today_midnight():
    from shared import access
    return access.data_until(access.FREE)


def test_me_reports_plan(client, keys):
    free = client.get("/api/me", headers=H(token(keys, email="someone@gmail.com"))).json()
    assert free["tier"] == "free" and free["max_forecast_hours"] == 72
    assert free["data_until"] == _today_midnight().isoformat(timespec="minutes")
    prem = client.get("/api/me", headers=H(token(keys, email="payer@gmail.com", **{"cognito:groups": ["premium"]}))).json()
    assert prem["tier"] == "premium" and prem["data_until"] is None and prem["max_forecast_hours"] == 72
    admin = client.get("/api/me", headers=H(token(keys, email="benp@mapi.gov.il"))).json()
    assert admin["tier"] == "admin" and admin["data_until"] is None and admin["max_forecast_hours"] == 2000


def test_clamp_end_date():
    from datetime import timedelta
    from shared import access
    yesterday = (_today_midnight() - timedelta(days=1)).date().isoformat()
    assert access.clamp_end_date("2999-01-01", "free") == yesterday
    assert access.clamp_end_date(None, "free") == yesterday
    assert access.clamp_end_date("garbage", "free") == yesterday
    assert access.clamp_end_date("2024-05-01T12:00:00", "free") == "2024-05-01"
    assert access.clamp_end_date("2999-01-01", "premium") == "2999-01-01"
    assert access.clamp_end_date(None, "admin") is None


def test_free_plan_is_cut_at_midnight_on_every_data_route(client, keys, monkeypatch):
    import app as app_module
    from datetime import timedelta
    seen = {}

    def capture(name):
        def handler(event, ctx):
            seen[name] = event["queryStringParameters"]
            return {"statusCode": 200, "body": "{}"}
        return handler

    for name in ("get_data_handler", "get_data_batch_handler", "get_live_data_handler", "get_predictions_handler",
                 "get_analytics_handler", "get_station_map_handler"):
        monkeypatch.setattr(app_module, name, capture(name))
    yesterday = (_today_midnight() - timedelta(days=1)).date().isoformat()
    free = H(token(keys, email="someone@gmail.com"))
    client.get("/api/data", params={"end_date": "2999-01-01"}, headers=free)
    client.get("/api/data/batch", params={"stations": "Yafo", "end_date": "2999-01-01"}, headers=free)
    client.get("/api/live-data", headers=free)
    client.get("/api/predictions", params={"stations": "Yafo", "steps": 336}, headers=free)
    client.get("/api/analytics", params={"station": "Yafo"}, headers=free)
    client.get("/api/stations/map", headers=free)
    assert seen["get_data_handler"]["end_date"] == yesterday
    assert seen["get_data_batch_handler"]["end_date"] == yesterday
    assert seen["get_live_data_handler"]["until"] == _today_midnight().isoformat()
    assert seen["get_predictions_handler"]["steps"] == "72"
    assert seen["get_predictions_handler"]["data_until"] == _today_midnight().isoformat()
    assert seen["get_analytics_handler"]["end_date"] == yesterday
    assert seen["get_station_map_handler"]["end_date"] == yesterday

    # premium: live data, but forecasts still capped at 3 days
    prem = H(token(keys, email="payer@gmail.com", **{"cognito:groups": ["premium"]}))
    client.get("/api/data/batch", params={"stations": "Yafo", "end_date": "2999-01-01"}, headers=prem)
    client.get("/api/live-data", headers=prem)
    client.get("/api/predictions", params={"stations": "Yafo", "steps": 336}, headers=prem)
    assert seen["get_data_batch_handler"]["end_date"] == "2999-01-01"
    assert "until" not in seen["get_live_data_handler"]
    assert seen["get_predictions_handler"]["steps"] == "72" and "data_until" not in seen["get_predictions_handler"]

    # admin: unlimited horizon
    client.get("/api/predictions", params={"stations": "Yafo", "steps": 336},
               headers=H(token(keys, email="benp@mapi.gov.il")))
    assert seen["get_predictions_handler"]["steps"] == "336"


def test_plan_admin_routes(client, keys, monkeypatch):
    from shared import subscriptions
    calls = []
    monkeypatch.setattr(subscriptions, "set_plan", lambda e, p, actor: calls.append((e, p, actor)) or {"email": e, "plan": p})
    body = {"email": "payer@gmail.com", "plan": "premium"}
    assert client.post("/api/admin/users/plan", json=body,
                       headers=H(token(keys, email="someone@gmail.com"))).status_code == 403
    r = client.post("/api/admin/users/plan", json=body, headers=H(token(keys, email="benp@mapi.gov.il")))
    assert r.status_code == 200 and calls == [("payer@gmail.com", "premium", "benp@mapi.gov.il")]


def test_billing_webhook_signature(client, monkeypatch):
    import hashlib
    import hmac
    import json as _json
    from shared import subscriptions
    calls = []
    monkeypatch.setattr(subscriptions, "set_plan", lambda e, p, actor: calls.append((e, p)) or {"email": e, "plan": p})
    secret = "s" * 40
    body = _json.dumps({"email": "payer@gmail.com", "status": "active", "event_id": "evt1"}).encode()

    def sign(ts, raw, key=secret):
        return hmac.new(key.encode(), f"{ts}.".encode() + raw, hashlib.sha256).hexdigest()

    monkeypatch.delenv("BILLING_WEBHOOK_SECRET", raising=False)
    monkeypatch.delenv("BILLING_SECRET_ARN", raising=False)
    ts = str(int(time.time()))
    hdr = {"X-Billing-Timestamp": ts, "X-Billing-Signature": sign(ts, body), "Content-Type": "application/json"}
    assert client.post("/api/billing/webhook", content=body, headers=hdr).status_code == 501   # not configured
    monkeypatch.setenv("BILLING_WEBHOOK_SECRET", secret)
    assert client.post("/api/billing/webhook", content=body, headers=hdr).status_code == 200    # no Cognito token needed
    assert calls == [("payer@gmail.com", "premium")]
    bad = dict(hdr, **{"X-Billing-Signature": sign(ts, body, "x" * 40)})
    assert client.post("/api/billing/webhook", content=body, headers=bad).status_code == 401
    old = str(int(time.time()) - 3600)
    stale = dict(hdr, **{"X-Billing-Timestamp": old, "X-Billing-Signature": sign(old, body)})
    assert client.post("/api/billing/webhook", content=body, headers=stale).status_code == 401
    cancel = _json.dumps({"email": "payer@gmail.com", "status": "canceled"}).encode()
    ts = str(int(time.time()))
    assert client.post("/api/billing/webhook", content=cancel,
                       headers=dict(hdr, **{"X-Billing-Timestamp": ts, "X-Billing-Signature": sign(ts, cancel)})).status_code == 200
    assert calls[-1] == ("payer@gmail.com", "free")


def test_on_prem_plan_default_is_live(monkeypatch):
    from shared.auth import local_identity
    monkeypatch.setenv("AUTH_MODE", "disabled")
    monkeypatch.delenv("ANON_TIER", raising=False)
    monkeypatch.delenv("ALLOW_INSECURE_LOCAL_CALIBRATION", raising=False)
    viewer = local_identity("10.0.0.7", {})
    assert viewer.tier == "premium" and viewer.to_public()["max_forecast_hours"] == 72
    monkeypatch.setenv("ANON_TIER", "free")
    assert local_identity("10.0.0.7", {}).tier == "free"
    monkeypatch.setenv("AUTH_MODE", "cognito")


def test_sea_level_israel_needs_sign_in_and_admin_edits_need_admin(client, keys, database):
    assert client.get("/api/sea-level-israel").status_code == 401
    res = client.get("/api/sea-level-israel", headers=H(token(keys)))
    assert res.status_code == 200
    body = res.json()
    assert body["series"]["mediterranean"][0] == {**body["series"]["mediterranean"][0], "year": 1958, "value": 0.055}
    edit = {"action": "set", "sea": "red_sea", "year": 2022, "value": 0.30}
    assert client.post("/api/calibration/annual-sea-level", json=edit).status_code == 401
    assert client.post("/api/calibration/annual-sea-level", json=edit, headers=H(token(keys))).status_code == 403
    admin = H(token(keys, email="benp@mapi.gov.il"))
    assert client.post("/api/calibration/annual-sea-level", content="x", headers=admin).status_code == 415
    ok = client.post("/api/calibration/annual-sea-level", json=edit, headers=admin)
    assert ok.status_code == 200 and ok.json()["result"]["value"] == 0.30
    row = next(r for r in ok.json()["series"]["series"]["red_sea"] if r["year"] == 2022)
    assert row["status"] == "official" and row["updated_by"] == "benp@mapi.gov.il"
    bad = client.post("/api/calibration/annual-sea-level", json={**edit, "value": 9}, headers=admin)
    assert bad.status_code == 400
    gone = client.post("/api/calibration/annual-sea-level", json={"action": "delete", "sea": "red_sea", "year": 2022},
                       headers=admin)
    assert gone.status_code == 200


def test_export_several_stations_csv(client, keys, database):
    p = {"station": "Haifa,Ashdod", "start_date": "2026-10-08", "end_date": "2026-10-09", "fmt": "csv"}
    r = client.get("/api/export", params=p, headers=H(token(keys)))
    assert r.status_code == 200, r.text
    lines = r.content.decode("utf-8-sig").splitlines()
    assert len(lines) == 2 * 2 * 1440 + 1                                       # both stations, every minute
    assert {ln.split(",")[1] for ln in lines[1:]} == {"Haifa", "Ashdod"}


def test_export_excel_one_sheet_per_station_split_at_the_row_limit(client, keys, database, monkeypatch):
    import io
    from openpyxl import load_workbook
    from shared import exports
    p = {"station": "Haifa,Ashdod", "start_date": "2026-10-08", "end_date": "2026-10-09", "fmt": "xlsx"}
    r = client.get("/api/export", params=p, headers=H(token(keys)))
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith(exports.XLSX_MIME)
    wb = load_workbook(io.BytesIO(r.content), read_only=True)
    assert wb.sheetnames == ["Ashdod", "Haifa"]
    ws = wb["Haifa"]
    rows = list(ws.iter_rows(values_only=True))
    assert rows[0][:2] == ("Tab_DateTime", "Station") and len(rows) == 2 * 1440 + 1
    assert hasattr(rows[1][0], "year")                                          # a real Excel date, not text

    monkeypatch.setattr(exports, "XLSX_SHEET_ROWS", 1000)
    r = client.get("/api/export", params={**p, "station": "Haifa"}, headers=H(token(keys)))
    names = load_workbook(io.BytesIO(r.content), read_only=True).sheetnames
    assert names == ["Haifa", "Haifa (2)", "Haifa (3)"]


def test_export_long_range_streams_on_prem(client, keys, database):
    # > 400 days is allowed for the streamed on-prem download (the AWS in-memory path keeps 400)
    p = {"station": "Haifa", "start_date": "2024-01-01", "end_date": "2026-10-09", "fmt": "csv"}
    r = client.get("/api/export", params=p, headers=H(token(keys)))
    assert r.status_code == 200, r.text
    assert len(r.content.decode("utf-8-sig").splitlines()) > 2 * 1440
    assert client.get("/api/export", params={**p, "fmt": "json"}, headers=H(token(keys))).status_code == 400
