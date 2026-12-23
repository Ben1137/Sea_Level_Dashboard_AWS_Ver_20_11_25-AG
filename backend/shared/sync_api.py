"""
"Reverse API" for the AWS replica: the on-prem server exposes its raw Monitors_info2 rows, and a
scheduled Lambda in AWS (lambdas/pull_onprem) pulls them every minute and loads them into Aurora.
The connection is opened from AWS to the server; nothing leaves the geodesy network on its own.

Endpoints (app.py): GET /api/sync/monitors_info2 and GET /api/sync/calibration_offsets (whole table)
  ?hours=3                       rows from the last N hours (server clock; Tab_DateTime is local time)
  ?start=2026-12-02&end=...      explicit window, start inclusive, end exclusive (end optional = now)
  Header X-Sync-Token: <token>   required

Environment (on-prem .env):
  SYNC_API_TOKEN        shared secret(s), comma-separated (one per AWS environment); when unset the endpoint
                        does not exist (404). On AWS it stays unset.
  SYNC_API_ALLOWED_IPS  optional comma-separated CIDRs checked against the client address. Only useful
                        when the server sees the real source IP. On FUJITSU every request arrives from the
                        router (192.168.1.254), so restrict the source on the network firewall instead.
  SYNC_API_MAX_DAYS     longest window per request (default 15)

Response: CSV with a header row, all columns of Monitors_info2, ordered by Tab_DateTime. The app's
GZip middleware compresses it on the wire when the client sends Accept-Encoding: gzip.
"""
from __future__ import annotations

import hmac
import io
import ipaddress
import os
from datetime import datetime, timedelta
from typing import Optional, Tuple

TABLE = "Monitors_info2"
OFFSETS_TABLE = "Calibration_Offsets"


class SyncApiError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def tokens() -> list:
    return [t.strip() for t in os.getenv("SYNC_API_TOKEN", "").split(",") if t.strip()]


def enabled() -> bool:
    return bool(tokens())


def max_days() -> float:
    try:
        return float(os.getenv("SYNC_API_MAX_DAYS", "15"))
    except ValueError:
        return 15.0


def check_token(given: Optional[str]) -> None:
    expected = tokens()
    if not expected:
        raise SyncApiError(404, "Not Found")
    given = (given or "").strip()
    # compare against every token (no early exit) so timing does not reveal which one matched
    ok = [hmac.compare_digest(given, t) for t in expected]
    if not given or not any(ok):
        raise SyncApiError(401, "Invalid or missing X-Sync-Token")


def check_ip(client_host: Optional[str]) -> None:
    allowed = [c.strip() for c in os.getenv("SYNC_API_ALLOWED_IPS", "").split(",") if c.strip()]
    if not allowed:
        return
    try:
        addr = ipaddress.ip_address(client_host or "")
    except ValueError:
        raise SyncApiError(403, "Client address not allowed")
    for cidr in allowed:
        try:
            if addr in ipaddress.ip_network(cidr, strict=False):
                return
        except ValueError:
            continue
    raise SyncApiError(403, "Client address not allowed")


def _parse_dt(value: str, name: str) -> datetime:
    try:
        return datetime.fromisoformat(value.strip().replace("Z", ""))
    except ValueError:
        raise SyncApiError(400, f"{name} must be an ISO date or datetime, e.g. 2026-12-02 or 2026-12-02T20:00:00")


def window(hours: Optional[float], start: Optional[str], end: Optional[str],
           now: Optional[datetime] = None) -> Tuple[datetime, Optional[datetime]]:
    """(start, end) with end None = open. Exactly one of hours / start must be given."""
    now = now or datetime.now()
    limit = timedelta(days=max_days())
    if hours is not None and start:
        raise SyncApiError(400, "Use either hours or start/end, not both")
    if hours is not None:
        if hours <= 0:
            raise SyncApiError(400, "hours must be positive")
        span = timedelta(hours=hours)
        if span > limit:
            raise SyncApiError(400, f"Window longer than {max_days():g} days")
        return now - span, None
    if not start:
        raise SyncApiError(400, "Give hours or start")
    s = _parse_dt(start, "start")
    e = _parse_dt(end, "end") if end else None
    if e is not None and e <= s:
        raise SyncApiError(400, "end must be after start")
    if (e or now) - s > limit:
        raise SyncApiError(400, f"Window longer than {max_days():g} days - split it")
    return s, e


def export_csv(engine, start: datetime, end: Optional[datetime]) -> Tuple[str, int]:
    """(CSV text with header, row count) for start <= Tab_DateTime < end, via COPY on a read-only transaction."""
    from psycopg2 import sql
    where = sql.SQL('"Tab_DateTime" >= {s}').format(s=sql.Literal(start))
    if end is not None:
        where = sql.SQL('{w} AND "Tab_DateTime" < {e}').format(w=where, e=sql.Literal(end))
    query = sql.SQL('SELECT * FROM {t} WHERE {w} ORDER BY "Tab_DateTime"').format(t=sql.Identifier(TABLE), w=where)
    return _copy_out(engine, query)


def export_offsets_csv(engine) -> Tuple[str, int]:
    """The whole Calibration_Offsets table (the on-prem corrections). During the move to AWS the
    on-prem server is where corrections are made; AWS copies the full table every hour."""
    from psycopg2 import sql
    query = sql.SQL('SELECT * FROM {t} ORDER BY "Tab_TabularTag", "Tab_DateTime"').format(
        t=sql.Identifier(OFFSETS_TABLE))
    return _copy_out(engine, query)


def _copy_out(engine, query) -> Tuple[str, int]:
    from psycopg2 import sql
    raw = engine.raw_connection()
    try:
        cur = raw.cursor()
        copy_sql = sql.SQL("COPY ({q}) TO STDOUT WITH (FORMAT csv, HEADER true)").format(q=query).as_string(cur)
        out = io.StringIO()
        cur.copy_expert(copy_sql, out)
        raw.rollback()
    finally:
        raw.close()
    body = out.getvalue()
    return body, max(body.count("\n") - 1, 0)
