"""
Sea Level Dashboard API — one FastAPI app for every environment.

  * AWS:      lambda_entry.handler (Mangum) behind API Gateway REST + Cognito authorizer
  * On-prem:  local_server_optimized.py (uvicorn) — also serves the React build

Every /api route except /api/health and the two map iframes requires a signed-in user.
Calibration and maintenance routes require an admin (see shared/auth.py).

Route handlers are plain `def` on purpose: the data handlers are synchronous (SQLAlchemy),
and FastAPI runs `def` routes in a threadpool, so one slow query no longer blocks others.
"""
from __future__ import annotations

import json
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

BACKEND_ROOT = Path(__file__).resolve().parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from shared.auth import (  # noqa: E402
    AuthError, Identity, auth_mode, identity_from_claims, identity_from_event, local_identity, verify_bearer_token,
)

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"),
                    format="%(asctime)s %(levelname)s %(name)s %(message)s", stream=sys.stdout)
logger = logging.getLogger("sea-level-api")

CALIBRATION_ENABLED = os.getenv("CALIBRATION_ENABLED", "true").lower() == "true"
ENABLE_DOCS = os.getenv("ENABLE_DOCS", "false").lower() == "true"

# ---------------------------------------------------------------------------
# Handlers (import failures are logged and surface as 503, never crash the app)
# ---------------------------------------------------------------------------

def _unavailable(name):
    def handler(event, context=None):
        return {"statusCode": 503, "body": json.dumps({"error": f"{name} unavailable"})}
    return handler


def _import(module: str, attr: str):
    try:
        mod = __import__(module, fromlist=[attr])
        return getattr(mod, attr)
    except Exception as exc:  # pragma: no cover - depends on deployment
        logger.error("Could not import %s.%s: %s", module, attr, exc)
        return _unavailable(f"{module}.{attr}")


get_stations_handler = _import("lambdas.get_stations.main", "lambda_handler")
get_data_handler = _import("lambdas.get_data.main", "lambda_handler")
get_data_batch_handler = _import("lambdas.get_data.main", "lambda_handler_batch")
get_live_data_handler = _import("lambdas.get_live_data.main", "lambda_handler")
get_predictions_handler = _import("lambdas.get_predictions.main", "lambda_handler")
get_ims_warnings_handler = _import("lambdas.get_ims_warnings.main", "lambda_handler")
get_station_map_handler = _import("lambdas.get_station_map.main", "lambda_handler")
get_analytics_handler = _import("lambdas.get_analytics.main", "lambda_handler")
build_forecast_payload = _import("lambdas.get_sea_forecast.main", "build_forecast_payload")

if CALIBRATION_ENABLED:
    from lambdas.calibration import main as calibration  # noqa: E402
else:
    calibration = None

try:
    from shared.database_production import db_manager
except Exception as exc:  # pragma: no cover
    logger.error("Database manager unavailable: %s", exc)
    db_manager = None

# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------
app = FastAPI(
    title="Sea Level Dashboard API",
    version="3.0.0",
    docs_url=None,  # served by swagger_docs() below, scaled like the dashboard
    redoc_url=None,
    openapi_url="/api/openapi.json" if ENABLE_DOCS else None,
)

_cors = [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip() and o.strip() != "*"]
if _cors:
    app.add_middleware(CORSMiddleware, allow_origins=_cors, allow_credentials=False,
                       allow_methods=["GET", "POST", "OPTIONS"], allow_headers=["Authorization", "Content-Type"])
app.add_middleware(GZipMiddleware, minimum_size=1000)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    if request.url.path.startswith("/api/") and not request.url.path.endswith("mapframe"):
        response.headers.setdefault("Cache-Control", "private, no-store")
    return response


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s", request.url.path)
    return JSONResponse({"error": "Internal server error"}, status_code=500)

# ---------------------------------------------------------------------------
# Auth dependencies
# ---------------------------------------------------------------------------

def current_user(request: Request) -> Identity:
    if auth_mode() == "disabled":
        ident = local_identity(request.client.host if request.client else None, request.headers)
        request.state.identity = ident
        return ident
    aws_event = request.scope.get("aws.event")
    if aws_event is not None:
        # API Gateway's Cognito authorizer already validated the token.
        ident = identity_from_event(aws_event)
    else:
        try:
            ident = identity_from_claims(verify_bearer_token(request.headers.get("authorization")))
        except AuthError as exc:
            logger.info("Auth rejected: %s", exc)
            ident = None
    if ident is None:
        raise HTTPException(status_code=401, detail="Sign-in required")
    request.state.identity = ident
    return ident


def admin_user(user: Identity = Depends(current_user)) -> Identity:
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Administrator access required")
    return user


def _event(path: str, params: Optional[Dict[str, Any]] = None, user: Optional[Identity] = None,
           body: Any = None, method: str = "GET") -> Dict[str, Any]:
    """Build an API-Gateway-shaped event for the shared handlers, including verified claims."""
    event: Dict[str, Any] = {
        "httpMethod": method, "path": path,
        "queryStringParameters": {k: v for k, v in (params or {}).items() if v is not None},
    }
    if body is not None:
        event["body"] = body
    if user is not None:
        event["requestContext"] = {"authorizer": {"claims": {
            "sub": user.sub, "email": user.email, "email_verified": str(user.email_verified).lower(),
            "cognito:groups": user.groups,
        }}}
    return event


_HOP_HEADERS = {"access-control-allow-origin", "content-length", "content-type"}


def _respond(lambda_response: Dict[str, Any], cache: Optional[str] = None) -> JSONResponse:
    status = int(lambda_response.get("statusCode", 200))
    body = lambda_response.get("body", "{}")
    if isinstance(body, str):
        try:
            body = json.loads(body)
        except json.JSONDecodeError:
            body = {"data": body}
    if status >= 500 and isinstance(body, dict) and "error" in body:
        body = {"error": "Internal server error"}  # never leak internals
    headers = {k: v for k, v in (lambda_response.get("headers") or {}).items() if k.lower() not in _HOP_HEADERS}
    if cache and status == 200:
        headers["Cache-Control"] = cache
    return JSONResponse(content=body, status_code=status, headers=headers)


from shared import access  # noqa: E402  (plans: free / premium / admin)

PRIVATE_SHORT = "private, no-cache"   # data can change (sync every minute, calibration); always revalidate
PRIVATE_LONG = "private, max-age=600"

# ---------------------------------------------------------------------------
# API docs page (Swagger UI) — customers read the API reference here, keep it on (ENABLE_DOCS=true)
# ---------------------------------------------------------------------------
# Same default page scale as the dashboard (frontend/src/utils/uiScale.js): at 100% browser zoom the page
# is too big on a normal desktop, so wide windows get CSS zoom DOCS_UI_SCALE (default 0.67), medium ones 0.8.
try:
    _DOCS_SCALE = float(os.getenv("DOCS_UI_SCALE", "0.67"))
except ValueError:
    _DOCS_SCALE = 0.67
_DOCS_SCALE = min(max(_DOCS_SCALE, 0.4), 1.5)
_DOCS_SCALE_CSS = (
    "<style>"
    f"@media (min-width:1200px){{html{{zoom:{max(_DOCS_SCALE, 0.8)}}}}}"
    f"@media (min-width:1600px){{html{{zoom:{_DOCS_SCALE}}}}}"
    "</style>"
)

if ENABLE_DOCS:
    @app.get("/api/docs", include_in_schema=False)
    def swagger_docs() -> HTMLResponse:
        page = get_swagger_ui_html(openapi_url=app.openapi_url, title=f"{app.title} - Docs")
        html = page.body.decode("utf-8").replace("</head>", _DOCS_SCALE_CSS + "</head>", 1)
        return HTMLResponse(html)


# ---------------------------------------------------------------------------
# Public routes
# ---------------------------------------------------------------------------

@app.get("/api/health")
def health():
    status = {"status": "ok", "time": datetime.now(timezone.utc).isoformat()}
    try:
        status["database"] = "ok" if db_manager and db_manager.health_check() else "unavailable"
    except Exception:
        status["database"] = "unavailable"
    return status


@app.get("/api/mapframe", include_in_schema=False)
@app.get("/mapframe", include_in_schema=False)
def mapframe():
    return FileResponse(BACKEND_ROOT / "mapframe.html", media_type="text/html")


@app.get("/api/mariners-mapframe", include_in_schema=False)
def mariners_mapframe():
    return FileResponse(BACKEND_ROOT / "mariners_mapframe.html", media_type="text/html")

# ---------------------------------------------------------------------------
# Signed-in routes
# ---------------------------------------------------------------------------

@app.get("/api/me")
def me(user: Identity = Depends(current_user)):
    return user.to_public()


@app.get("/api/stations")
def stations(user: Identity = Depends(current_user)):
    return _respond(get_stations_handler(_event("/stations"), None), "private, max-age=1800")


@app.get("/api/data")
def data(station: str = Query("All Stations", max_length=200),
         start_date: Optional[str] = Query(None, max_length=40), end_date: Optional[str] = Query(None, max_length=40),
         data_source: str = Query("default", max_length=20), limit: int = Query(1000, ge=1, le=5000),
         page: int = Query(1, ge=1), user: Identity = Depends(current_user)):
    end_date = access.clamp_end_date(end_date, user.tier)      # free plan: nothing after today 00:00
    params = {"station": station, "start_date": start_date, "end_date": end_date, "data_source": data_source,
              "limit": str(limit), "page": str(page)}
    return _respond(get_data_handler(_event("/data", params), None), PRIVATE_SHORT)


@app.get("/api/data/batch")
def data_batch(stations: Optional[str] = Query(None, max_length=500),
               start_date: Optional[str] = Query(None, max_length=40), end_date: Optional[str] = Query(None, max_length=40),
               data_source: str = Query("default", max_length=20), show_anomalies: bool = False,
               include_outliers: bool = False, user: Identity = Depends(current_user)):
    end_date = access.clamp_end_date(end_date, user.tier)
    params = {"stations": stations, "start_date": start_date, "end_date": end_date, "data_source": data_source,
              "show_anomalies": str(show_anomalies).lower(), "include_outliers": str(include_outliers).lower()}
    return _respond(get_data_batch_handler(_event("/data/batch", params), None), PRIVATE_SHORT)


@app.get("/api/live-data")
@app.get("/api/latest")
def live_data(station: Optional[str] = Query(None, max_length=50), limit: int = Query(100, ge=1, le=1000),
              user: Identity = Depends(current_user)):
    until = access.data_until(user.tier)   # free plan: latest value before today 00:00
    params = {"station": station, "limit": str(limit), "until": until.isoformat() if until else None}
    return _respond(get_live_data_handler(_event("/live-data", params), None), PRIVATE_SHORT)


@app.get("/api/predictions")
def predictions(stations: Optional[str] = Query(None, max_length=500), station: Optional[str] = Query(None, max_length=50),
                model: str = Query("kalman", max_length=20), steps: int = Query(240, ge=1, le=2000),
                forecast_hours: Optional[int] = Query(None, ge=1, le=2000), user: Identity = Depends(current_user)):
    target = stations or station
    if not target:
        raise HTTPException(status_code=400, detail="Station parameter is required")
    n = min(forecast_hours or steps, access.forecast_max_hours(user.tier))   # 72 h except admins
    until = access.data_until(user.tier)      # free plan: forecast from data up to today 00:00
    params = {"stations": target, "station": target, "model": model, "steps": str(n),
              "data_until": until.isoformat() if until else None}
    return _respond(get_predictions_handler(_event("/predictions", params), None), PRIVATE_LONG)


@app.get("/api/analytics")
def analytics(analysis_type: str = Query("rolling_avg", max_length=30), station: Optional[str] = Query(None, max_length=50),
              station1: Optional[str] = Query(None, max_length=50), station2: Optional[str] = Query(None, max_length=50),
              start_date: Optional[str] = Query(None, max_length=40), end_date: Optional[str] = Query(None, max_length=40),
              window_hours: str = Query("3,6,24", max_length=40), period_days: Optional[int] = Query(None, ge=1, le=3650),
              lag_hours: int = Query(1, ge=-720, le=720), user: Identity = Depends(current_user)):
    end_date = access.clamp_end_date(end_date, user.tier)
    params = {"analysis_type": analysis_type, "station": station, "station1": station1, "station2": station2,
              "start_date": start_date, "end_date": end_date, "window_hours": window_hours,
              "period_days": str(period_days) if period_days else None, "lag_hours": str(lag_hours)}
    return _respond(get_analytics_handler(_event("/analytics", params), None), PRIVATE_SHORT)


_EXPORT_SQL = {
    # Validated series (what the dashboard shows): corrections applied, deleted samples left out
    "validated": """
        SELECT m."Tab_DateTime", l."Station", CAST(m."Tab_Value_mDepthC1" AS FLOAT) AS "Tab_Value_mDepthC1",
               CAST(m."Tab_Value_monT2m" AS FLOAT) AS "Tab_Value_monT2m"
          FROM "Monitors_effective" m JOIN "Locations" l ON m."Tab_TabularTag" = l."Tab_TabularTag"
         WHERE (:all_stations OR l."Station" = ANY(:stations))
           AND m."Tab_DateTime" >= :start AND m."Tab_DateTime" < :end
         ORDER BY l."Station", m."Tab_DateTime" LIMIT :limit""",
    # Original logger values plus the correction state of each sample (admins only)
    "raw": """
        SELECT m."Tab_DateTime", l."Station", CAST(m."Tab_Value_mDepthC1" AS FLOAT) AS "Raw_mDepthC1",
               COALESCE(o."Offset", 0) AS "Calibration_Offset", COALESCE(o."Deleted", false) AS "Deleted",
               CAST(m."Tab_Value_monT2m" AS FLOAT) AS "Tab_Value_monT2m"
          FROM "Monitors_info2" m JOIN "Locations" l ON m."Tab_TabularTag" = l."Tab_TabularTag"
          LEFT JOIN "Calibration_Offsets" o
            ON o."Tab_TabularTag" = m."Tab_TabularTag" AND o."Tab_DateTime" = m."Tab_DateTime"
         WHERE (:all_stations OR l."Station" = ANY(:stations))
           AND m."Tab_DateTime" >= :start AND m."Tab_DateTime" < :end
         ORDER BY l."Station", m."Tab_DateTime" LIMIT :limit""",
}
EXPORT_MAX_ROWS = int(os.getenv("EXPORT_MAX_ROWS", "600000"))        # in-memory exports (S3 on AWS)
EXPORT_MAX_DAYS = 400
# On-prem CSV/Excel downloads stream from a server-side cursor, so they can cover a longer range
EXPORT_STREAM_MAX_DAYS = int(os.getenv("EXPORT_STREAM_MAX_DAYS", "1100"))


def _export_dates(start_date: Optional[str], end_date: Optional[str], max_days: int = EXPORT_MAX_DAYS):
    from datetime import timedelta
    try:
        end = datetime.fromisoformat(end_date[:10]) + timedelta(days=1) if end_date else datetime.now()
        start = datetime.fromisoformat(start_date[:10]) if start_date else end - timedelta(days=7)
    except ValueError:
        raise HTTPException(status_code=400, detail="start_date/end_date must be YYYY-MM-DD")
    if start >= end or (end - start).days > max_days:
        raise HTTPException(status_code=400, detail=f"Export range must be 1–{max_days} days")
    return start, end


@app.get("/api/export")
def export(station: str = Query("All Stations", max_length=200),
           start_date: Optional[str] = Query(None, max_length=40), end_date: Optional[str] = Query(None, max_length=40),
           fmt: str = Query("csv", pattern="^(csv|json|xlsx)$"), series: str = Query("validated", pattern="^(validated|raw)$"),
           user: Identity = Depends(current_user)):
    """Full-resolution (1-minute) CSV / Excel / JSON export, for one or more stations (comma-separated).

    series=validated (default): corrected values, deleted samples left out — for reporting.
    series=raw (admins): original logger values with each sample's offset and deleted flag.
    On-prem, CSV and Excel stream straight from the database (up to EXPORT_STREAM_MAX_DAYS); on AWS the
    file goes to S3 and the response is a presigned URL (up to 400 days / EXPORT_MAX_ROWS rows).
    Excel: one sheet per station, split every 1,000,000 rows (the sheet limit).
    """
    from fastapi.responses import Response, StreamingResponse
    from starlette.background import BackgroundTask
    from sqlalchemy import text
    from shared.database import engine
    from shared import exports
    if series == "raw" and not user.is_admin:
        raise HTTPException(status_code=403, detail="Raw series export is restricted to administrators")
    if engine is None:
        raise HTTPException(status_code=503, detail="Database not available")
    names = [s.strip() for s in station.split(",") if s.strip()][:6]
    all_stations = not names or "All Stations" in names
    label = "all" if all_stations else "_".join(names)
    streamed = not os.getenv("EXPORTS_BUCKET") and fmt in ("csv", "xlsx")
    start, end = _export_dates(start_date, end_date, EXPORT_STREAM_MAX_DAYS if streamed else EXPORT_MAX_DAYS)
    end = access.clamp_end_datetime(end, user.tier)
    if start >= end:
        raise HTTPException(status_code=403, detail="Your plan includes data up to today 00:00")
    params = {"all_stations": all_stations, "stations": names or [""], "start": start, "end": end}

    if streamed:
        params["limit"] = 100_000_000
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        filename = f"sealevel_{exports.safe_name(label + '_' + series)}_{stamp}.{fmt}"
        disposition = {"Content-Disposition": f'attachment; filename="{filename}"'}
        logger.info("export (streamed) stations=%s series=%s fmt=%s range=%s..%s user=%s",
                    label, series, fmt, start, end, user.sub)
        rows = exports.iter_query(engine, _EXPORT_SQL[series], params)
        if fmt == "csv":
            return StreamingResponse(exports.stream_csv(rows), media_type=exports.MIME["csv"], headers=disposition)
        cols = next(rows)
        path = exports.write_xlsx(cols, rows)
        return FileResponse(path, media_type=exports.XLSX_MIME, filename=filename,
                            background=BackgroundTask(os.remove, path))

    params["limit"] = EXPORT_MAX_ROWS + 1
    with engine.connect() as conn:
        res = conn.execute(text(_EXPORT_SQL[series]), params)
        cols = list(res.keys())
        records = [dict(zip(cols, (str(v) if k == "Tab_DateTime" and fmt != "xlsx" else v for k, v in zip(cols, row))))
                   for row in res.fetchall()]
    if len(records) > EXPORT_MAX_ROWS:
        raise HTTPException(status_code=413, detail=f"More than {EXPORT_MAX_ROWS} rows — export a shorter range")
    url, filename, body = exports.store(records, fmt, f"{label}_{series}", user.sub)
    logger.info("export stations=%s series=%s rows=%s fmt=%s user=%s", label, series, len(records), fmt, user.sub)
    if url:
        return {"url": url, "filename": filename, "rows": len(records), "expires_in_seconds": 900}
    return Response(body, media_type=exports.MIME[fmt],
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@app.get("/api/sync/monitors_info2", include_in_schema=False)
def sync_monitors_info2(request: Request,
                        hours: Optional[float] = Query(None, gt=0),
                        start: Optional[str] = Query(None, max_length=40),
                        end: Optional[str] = Query(None, max_length=40)):
    """Raw Monitors_info2 rows for the AWS replica ("reverse API", see shared/sync_api.py).
    Exists only where SYNC_API_TOKEN is set (the on-prem server); needs the X-Sync-Token header."""
    from fastapi.responses import Response
    from shared import sync_api
    try:
        sync_api.check_token(request.headers.get("x-sync-token"))
        sync_api.check_ip(request.client.host if request.client else None)
        win_start, win_end = sync_api.window(hours, start, end)
    except sync_api.SyncApiError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.detail)
    from shared.database import engine
    if engine is None:
        raise HTTPException(status_code=503, detail="Database not available")
    body, rows = sync_api.export_csv(engine, win_start, win_end)
    logger.info("sync export rows=%s window=%s..%s client=%s", rows, win_start, win_end or "now",
                request.client.host if request.client else "?")
    return Response(body, media_type="text/csv; charset=utf-8",
                    headers={"X-Row-Count": str(rows), "Cache-Control": "no-store"})


@app.get("/api/sync/calibration_offsets", include_in_schema=False)
def sync_calibration_offsets(request: Request):
    """The whole Calibration_Offsets table for the AWS replica: corrections stay on the on-prem server during
    the move, AWS mirrors them hourly. Same token rules as /api/sync/monitors_info2."""
    from fastapi.responses import Response
    from shared import sync_api
    try:
        sync_api.check_token(request.headers.get("x-sync-token"))
        sync_api.check_ip(request.client.host if request.client else None)
    except sync_api.SyncApiError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.detail)
    from shared.database import engine
    if engine is None:
        raise HTTPException(status_code=503, detail="Database not available")
    body, rows = sync_api.export_offsets_csv(engine)
    logger.info("sync export calibration_offsets rows=%s client=%s", rows,
                request.client.host if request.client else "?")
    return Response(body, media_type="text/csv; charset=utf-8",
                    headers={"X-Row-Count": str(rows), "Cache-Control": "no-store"})


@app.get("/api/tides")
def tides_route(stations: str = Query(..., max_length=200), start_date: str = Query(..., max_length=40),
                end_date: str = Query(..., max_length=40), user: Identity = Depends(current_user)):
    """Every high and low tide per station in the range, from the validated series (≤ 92 days)."""
    from datetime import timedelta
    from shared.database import engine
    from shared.tides import tides
    names = [s.strip() for s in stations.split(",") if s.strip() and s.strip() != "All Stations"][:6]
    if not names:
        raise HTTPException(status_code=400, detail="stations is required")
    try:
        start = datetime.fromisoformat(start_date[:10])
        end = datetime.fromisoformat(end_date[:10]) + timedelta(days=1)
    except ValueError:
        raise HTTPException(status_code=400, detail="start_date/end_date must be YYYY-MM-DD")
    end = access.clamp_end_datetime(end, user.tier)
    if start >= end:
        return JSONResponse({"events": [], "daily": []}, headers={"Cache-Control": PRIVATE_SHORT})
    if engine is None:
        raise HTTPException(status_code=503, detail="Database not available")
    try:
        result = tides(engine, names, start, end, data_end=access.data_until(user.tier))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return JSONResponse(result, headers={"Cache-Control": PRIVATE_SHORT})


@app.get("/api/sea-level-israel")
def sea_level_israel(user: Identity = Depends(current_user)):
    """
    "מפלס הים בישראל" tab: annual mean sea level relative to the national geodetic zero — Mediterranean
    (1958–) and Red Sea / Eilat (1965–), published values plus complete years computed from the gauges since
    the last published year. Annual values only, so the same for every plan.
    """
    from shared import annual_sea_level
    from shared.database import engine
    if engine is None:
        raise HTTPException(status_code=503, detail="Database not available")
    try:
        payload = annual_sea_level.series(engine)
    except Exception:
        logger.exception("sea-level-israel failed")
        raise HTTPException(status_code=503, detail="Annual sea level unavailable")
    return JSONResponse(payload, headers={"Cache-Control": "private, max-age=300"})


@app.get("/api/stations/map")
@app.get("/stations/map", include_in_schema=False)
def stations_map(end_date: Optional[str] = Query(None, max_length=40), user: Identity = Depends(current_user)):
    end_date = access.clamp_end_date(end_date, user.tier)
    return _respond(get_station_map_handler(_event("/stations/map", {"end_date": end_date}), None), PRIVATE_SHORT)


@app.get("/api/sea-forecast")
@app.get("/sea-forecast", include_in_schema=False)
def sea_forecast(user: Identity = Depends(current_user)):
    try:
        payload = build_forecast_payload()
    except Exception:
        logger.exception("Sea forecast failed")
        return JSONResponse({"error": "IMS sea forecast unavailable", "forecast": [], "locations": []},
                            status_code=503)
    # Short cache: IMS updates the file daily and stale copies are flagged in the metadata.
    return JSONResponse(payload, headers={"Cache-Control": "private, max-age=300"})


@app.get("/api/ims-warnings")
def ims_warnings(user: Identity = Depends(current_user)):
    return _respond(get_ims_warnings_handler(_event("/ims-warnings"), None), "private, max-age=600")


@app.get("/api/mariners-forecast")
def mariners_forecast(user: Identity = Depends(current_user)):
    from shared.ims_mariners import fetch_mariners_forecast
    try:
        return JSONResponse(fetch_mariners_forecast(), headers={"Cache-Control": "private, max-age=1800"})
    except Exception:
        logger.exception("Mariners forecast failed")
        raise HTTPException(status_code=502, detail="IMS mariners forecast unavailable")


@app.get("/api/outliers")
@app.get("/api/outliers/optimized")
def outliers(start_date: Optional[str] = Query(None, max_length=40), end_date: Optional[str] = Query(None, max_length=40),
             station: str = Query("All Stations", max_length=50), use_cache: bool = True,
             user: Identity = Depends(current_user)):
    from shared.southern_baseline_api import SouthernBaselineAPI
    end_date = access.clamp_end_date(end_date, user.tier)
    result = SouthernBaselineAPI(db_manager).get_outliers(start_date=start_date, end_date=end_date,
                                                          station=station, use_cache=use_cache)
    return JSONResponse(result, headers={"Cache-Control": PRIVATE_SHORT})

# ---------------------------------------------------------------------------
# Admin routes
# ---------------------------------------------------------------------------

@app.get("/api/metrics")
def metrics(user: Identity = Depends(admin_user)):
    return {"timestamp": datetime.now(timezone.utc).isoformat(),
            "database": db_manager.get_metrics() if db_manager and hasattr(db_manager, "get_metrics") else {}}


@app.post("/api/cache/clear")
def clear_cache(user: Identity = Depends(admin_user)):
    if db_manager and hasattr(db_manager, "clear_cache"):
        db_manager.clear_cache("query:*")
    return {"status": "cleared"}


@app.get("/api/outliers/metrics")
def outliers_metrics(user: Identity = Depends(admin_user)):
    from shared.southern_baseline_api import SouthernBaselineAPI
    return SouthernBaselineAPI(db_manager).get_metrics()


@app.post("/api/outliers/refresh-cache")
def outliers_refresh(user: Identity = Depends(admin_user)):
    from shared.southern_baseline_api import SouthernBaselineAPI
    return SouthernBaselineAPI(db_manager).refresh_cache()


# ---------------------------------------------------------------------------
# Plans: free / premium (Cognito group) / admin — see shared/access.py, shared/subscriptions.py
# ---------------------------------------------------------------------------

@app.get("/api/admin/users/premium")
def premium_users(user: Identity = Depends(admin_user)):
    from shared import subscriptions
    try:
        return subscriptions.list_premium()
    except subscriptions.PlanError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc))


@app.post("/api/admin/users/plan")
def set_user_plan(body: Dict[str, Any], user: Identity = Depends(admin_user)):
    """Manual upgrade/downgrade by an admin: {"email": "...", "plan": "premium" | "free"}."""
    from shared import subscriptions
    try:
        return subscriptions.set_plan(str(body.get("email", "")), str(body.get("plan", "")), actor=user.email)
    except subscriptions.PlanError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc))


@app.post("/api/billing/webhook", include_in_schema=False)
async def billing_webhook(request: Request):
    """Payment system → premium on/off. No Cognito token: authenticated by HMAC signature."""
    from shared import subscriptions
    raw = await request.body()
    if len(raw) > 64 * 1024:
        raise HTTPException(status_code=413, detail="Request body too large")
    try:
        payload = subscriptions.verify_webhook(raw, request.headers.get("x-billing-timestamp", ""),
                                               request.headers.get("x-billing-signature", ""))
        from starlette.concurrency import run_in_threadpool
        return await run_in_threadpool(subscriptions.apply_webhook, payload)
    except subscriptions.PlanError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc))


_MAX_BODY = 2 * 1024 * 1024   # editor selections / typed values (≤ 20,000 samples)


async def _calibration(request: Request, user: Identity, handler):
    if calibration is None:
        raise HTTPException(status_code=404, detail="Not found")
    if "application/json" not in (request.headers.get("content-type") or ""):
        raise HTTPException(status_code=415, detail="Content-Type must be application/json")
    raw = await request.body()
    if len(raw) > _MAX_BODY:
        raise HTTPException(status_code=413, detail="Request body too large")
    from starlette.concurrency import run_in_threadpool
    result = await run_in_threadpool(handler, _event(request.url.path, user=user, body=raw.decode("utf-8") or "{}",
                                                     method="POST"), None)
    return _respond(result)


# ---------------------------------------------------------------------------
# Reports for the MAPI website (admin only): monthly + yearly
# ---------------------------------------------------------------------------

def _report_job(kind: str, year: int, month: Optional[int]):
    """Generate and store one report (runs in the background / the reports Lambda)."""
    from shared import report_store, reports
    from shared.database import engine
    rep = (reports.monthly_report(engine, year, month) if kind == "monthly" else reports.yearly_report(engine, year))
    meta = report_store.save(rep)
    logger.info("[REPORT] %s %s files=%s notes=%s", kind, rep.period, len(rep.files), rep.notes)
    return meta


@app.get("/api/reports")
def reports_list(user: Identity = Depends(admin_user)):
    from shared import report_store
    return {"reports": report_store.list_reports()}


@app.post("/api/reports/generate", status_code=202)
def reports_generate(body: Dict[str, Any], user: Identity = Depends(admin_user)):
    kind = body.get("kind")
    if kind not in ("monthly", "yearly"):
        raise HTTPException(status_code=400, detail="kind must be 'monthly' or 'yearly'")
    try:
        year = int(body.get("year"))
        month = int(body["month"]) if kind == "monthly" else None
    except (TypeError, ValueError, KeyError):
        raise HTTPException(status_code=400, detail="year (and month for monthly) are required")
    if not 2000 <= year <= datetime.now().year or (month is not None and not 1 <= month <= 12):
        raise HTTPException(status_code=400, detail="Invalid year or month")
    job = {"kind": kind, "year": year, "month": month, "requested_by": user.email}
    fn = os.getenv("REPORTS_JOB_FUNCTION")
    if fn:   # AWS: the reports Lambda (5 min timeout) — API Gateway would cut a long request at 29 s
        import boto3
        boto3.client("lambda").invoke(FunctionName=fn, InvocationType="Event", Payload=json.dumps(job).encode())
    else:    # on-prem: background thread
        import threading
        threading.Thread(target=_report_job, args=(kind, year, month), daemon=True).start()
    logger.info("[REPORT] queued %s by %s", job, user.email)
    return {"status": "queued", **job}


@app.get("/api/reports/download")
def reports_download(name: str = Query(..., max_length=60), user: Identity = Depends(admin_user)):
    from fastapi.responses import Response
    from shared import report_store
    try:
        url, body = report_store.download(name)
    except KeyError:
        raise HTTPException(status_code=404, detail="Report not found")
    if url:
        return {"url": url, "filename": name}
    return Response(body, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.post("/api/calibration/annual-sea-level")
async def annual_sea_level_admin(request: Request, user: Identity = Depends(admin_user)):
    """
    Admin edits of the "מפלס הים בישראל" series. Under /api/calibration/ so that on AWS API Gateway sends it to
    the calibration function (database writer role); the read-only API function cannot write.
    Body: {"action": "set" | "approve" | "recompute" | "delete" | "history", "sea": "mediterranean" | "red_sea",
           "year": 2026, "years": [...], "value": 0.152, "status": "official" | "provisional", "note": "..."}
    """
    if not CALIBRATION_ENABLED:
        raise HTTPException(status_code=404, detail="Not found")
    if "application/json" not in (request.headers.get("content-type") or ""):
        raise HTTPException(status_code=415, detail="Content-Type must be application/json")
    raw = await request.body()
    if len(raw) > 64 * 1024:
        raise HTTPException(status_code=413, detail="Request body too large")
    try:
        body = json.loads(raw.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(status_code=400, detail="Invalid JSON")
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Body must be a JSON object")
    from starlette.concurrency import run_in_threadpool
    from shared import annual_sea_level
    from shared.database import engine
    if engine is None:
        raise HTTPException(status_code=503, detail="Database not available")
    try:
        return await run_in_threadpool(annual_sea_level.handle_admin, engine, body, user.email)
    except annual_sea_level.AnnualError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc))


@app.post("/api/calibration/samples")
async def calibration_samples(request: Request, user: Identity = Depends(admin_user)):
    return await _calibration(request, user, calibration.lambda_handler_samples if calibration else None)


@app.post("/api/calibration/preview")
async def calibration_preview(request: Request, user: Identity = Depends(admin_user)):
    return await _calibration(request, user, calibration.lambda_handler_preview if calibration else None)


@app.post("/api/calibration/suggest")
async def calibration_suggest(request: Request, user: Identity = Depends(admin_user)):
    return await _calibration(request, user, calibration.lambda_handler_suggest if calibration else None)


@app.post("/api/calibration/commit")
async def calibration_commit(request: Request, user: Identity = Depends(admin_user)):
    return await _calibration(request, user, calibration.lambda_handler_commit if calibration else None)


@app.post("/api/calibration/revert")
async def calibration_revert(request: Request, user: Identity = Depends(admin_user)):
    return await _calibration(request, user, calibration.lambda_handler_revert if calibration else None)


@app.post("/api/calibration/history")
async def calibration_history(request: Request, user: Identity = Depends(admin_user)):
    return await _calibration(request, user, calibration.lambda_handler_history if calibration else None)


@app.post("/api/calibration/references")
async def calibration_references(request: Request, user: Identity = Depends(admin_user)):
    return await _calibration(request, user, calibration.lambda_handler_references if calibration else None)


@app.post("/api/calibration/suggest-gap")
async def calibration_suggest_gap(request: Request, user: Identity = Depends(admin_user)):
    return await _calibration(request, user, calibration.lambda_handler_suggest_gap if calibration else None)