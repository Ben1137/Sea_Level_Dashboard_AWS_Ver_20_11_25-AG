"""
"Reverse API" ingest: every minute this function calls the on-prem server's API
(GET {ONPREM_API_URL}/api/sync/monitors_info2, shared/sync_api.py) and loads the rows into Aurora
with the snapshot importer's idempotent COPY: rows already there are skipped, so overlapping
windows and retries are safe. The connection goes from AWS to the server (Landing Zone egress);
nothing has to be installed or opened outbound on the geodesy network.

Events (infra/template.yaml):
  {"hours": 3}                       every minute: the last 3 hours (catches late rows)
  {"hours": 336}                     every 6 hours: the last 14 days (the contractor fills gaps late)
  {"since": "2026-12-02"}            manual catch-up: one request per day from that date to now
  {"since": "...", "until": "..."}   manual, bounded
  {"offsets": true}                  every hour: mirror the whole Calibration_Offsets table. During the move
                                     to AWS the corrections are made on the on-prem server (option A, Dec 2026);
                                     the AWS calibration editor is read-only (CALIBRATION_READONLY).

Environment:
  ONPREM_API_URL         https://api.mapisealevel.gov.il (the on-prem server's HTTPS listener, port 443)
  PULL_TOKEN_SECRET_ARN  Secrets Manager secret {"token": "..."}: the same value as SYNC_API_TOKEN on-prem
  DB_SECRET_ARN          Aurora sync user (INSERT on the replica tables)
  PULL_HTTP_TIMEOUT      seconds per request (default 120)
  PULL_MAX_DAYS_PER_RUN  catch-up days per invocation (default 31)

Columns the on-prem table has but Aurora does not (e.g. the legacy Calibration_Offset) are dropped
before loading; corrections live in the cloud calibration layer.
"""
import csv
import gzip
import io
import json
import logging
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta

import boto3

from lambdas.import_snapshot import main as loader

logger = logging.getLogger()
logger.setLevel(logging.INFO)

TABLE = "Monitors_info2"
PATH = "/api/sync/monitors_info2"
OFFSETS_TABLE = "Calibration_Offsets"
OFFSETS_PATH = "/api/sync/calibration_offsets"
SKIP_COLUMNS = {"Calibration_Offset"}

_token_cache = {}


def _token() -> str:
    arn = os.environ["PULL_TOKEN_SECRET_ARN"]
    if arn not in _token_cache:
        raw = boto3.client("secretsmanager").get_secret_value(SecretId=arn)["SecretString"]
        try:
            value = json.loads(raw)
            value = value.get("token", "") if isinstance(value, dict) else str(value)
        except json.JSONDecodeError:
            value = raw
        if not value:
            raise RuntimeError("pull token secret is empty")
        _token_cache[arn] = value.strip()
    return _token_cache[arn]


def requests_for(event: dict, today: date = None) -> list:
    """Query-parameter dicts, one per HTTP request, for the event."""
    if event.get("since"):
        start = date.fromisoformat(str(event["since"])[:10])
        end = date.fromisoformat(str(event["until"])[:10]) if event.get("until") else None
        last = end or (today or date.today()) + timedelta(days=1)
        max_days = int(os.getenv("PULL_MAX_DAYS_PER_RUN", "31"))
        out, d = [], start
        while d < last and len(out) < max_days:
            nxt = d + timedelta(days=1)
            params = {"start": d.isoformat()}
            if end is not None or nxt <= (today or date.today()):
                params["end"] = nxt.isoformat()
            out.append(params)
            d = nxt
        if d < last:
            logger.warning("catch-up capped at %s days; invoke again with since=%s", max_days, d.isoformat())
        return out
    hours = float(event.get("hours", 3))
    if hours <= 0:
        raise ValueError("hours must be positive")
    return [{"hours": f"{hours:g}"}]


def fetch(params: dict, path: str = PATH) -> bytes:
    """CSV bytes (header + rows) from the on-prem API."""
    base = os.environ["ONPREM_API_URL"].rstrip("/")
    url = f"{base}{path}" + (f"?{urllib.parse.urlencode(params)}" if params else "")
    req = urllib.request.Request(url, headers={"X-Sync-Token": _token(), "Accept-Encoding": "gzip",
                                               "User-Agent": "sealevel-pull/1"})
    timeout = float(os.getenv("PULL_HTTP_TIMEOUT", "120"))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            if resp.headers.get("Content-Encoding", "").lower() == "gzip":
                body = gzip.decompress(body)
            return body
    except urllib.error.HTTPError as exc:
        detail = exc.read()[:300].decode("utf-8", "replace")
        raise RuntimeError(f"on-prem API {exc.code} for {params}: {detail}") from None


def target_columns(table: str = TABLE) -> set:
    with loader._connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = %s AND table_schema = current_schema()", (table,))
        return {r[0] for r in cur.fetchall()}


def reshape(csv_bytes: bytes, keep: set, skip=SKIP_COLUMNS) -> tuple:
    """(gzipped CSV with only the columns in `keep` minus `skip`, row count). Empty input → (b'', 0)."""
    text = csv_bytes.decode("utf-8-sig")
    reader = csv.reader(io.StringIO(text))
    header = next(reader, None)
    if not header:
        return b"", 0
    idx = [i for i, c in enumerate(header) if c in keep and c not in skip]
    dropped = [c for c in header if c not in keep or c in skip]
    if dropped:
        logger.info("dropping on-prem-only columns: %s", dropped)
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow([header[i] for i in idx])
    rows = 0
    for row in reader:
        if not row:
            continue
        writer.writerow([row[i] if i < len(row) else "" for i in idx])
        rows += 1
    return gzip.compress(out.getvalue().encode("utf-8"), compresslevel=6), rows


def mirror_offsets(force: bool = False) -> dict:
    """Replace Aurora's Calibration_Offsets with the on-prem table, in one transaction. Refuses to empty a
    non-empty table (a glitch on the server must not wipe the corrections) unless force=True."""
    from psycopg2 import sql
    keep = target_columns(OFFSETS_TABLE)
    body, rows = reshape(fetch({}, OFFSETS_PATH), keep, skip=())
    with loader._connect() as conn, conn.cursor() as cur:
        cur.execute(sql.SQL("SELECT count(*) FROM {t}").format(t=sql.Identifier(OFFSETS_TABLE)))
        before = cur.fetchone()[0]
        if rows == 0 and before > 0 and not force:
            raise RuntimeError(f"on-prem returned 0 offsets but Aurora has {before}; "
                               "not replacing (force=true to allow)")
        if rows == 0:
            cur.execute(sql.SQL("DELETE FROM {t}").format(t=sql.Identifier(OFFSETS_TABLE)))
            result = {"table": OFFSETS_TABLE, "before": before, "after": 0}
            logger.info(json.dumps({"offsets": result}))
            return result
        with gzip.open(io.BytesIO(body), "rt", encoding="utf-8") as fh:
            header = next(csv.reader([fh.readline()]))
            cols = sql.SQL(", ").join(map(sql.Identifier, header))
            cur.execute(sql.SQL("CREATE TEMP TABLE _off_stage (LIKE {t} INCLUDING DEFAULTS) ON COMMIT DROP").format(
                t=sql.Identifier(OFFSETS_TABLE)))
            cur.copy_expert(sql.SQL("COPY _off_stage ({c}) FROM STDIN WITH (FORMAT csv, NULL '')").format(c=cols)
                            .as_string(cur), fh)
        cur.execute(sql.SQL("DELETE FROM {t}").format(t=sql.Identifier(OFFSETS_TABLE)))
        cur.execute(sql.SQL("INSERT INTO {t} ({c}) SELECT {c} FROM _off_stage").format(
            t=sql.Identifier(OFFSETS_TABLE), c=cols))
        after = cur.rowcount
    result = {"table": OFFSETS_TABLE, "before": before, "after": after}
    logger.info(json.dumps({"offsets": result}))
    return result


def handler(event, context):
    event = event or {}
    if event.get("offsets"):
        return {"offsets": mirror_offsets(force=bool(event.get("force")))}
    keep = target_columns()
    results = []
    for params in requests_for(event):
        label = "onprem:" + "&".join(f"{k}={v}" for k, v in params.items())
        body, rows = reshape(fetch(params), keep)
        if rows == 0:
            results.append({"key": label, "table": TABLE, "staged": 0, "inserted": 0, "skipped": 0,
                            "rejected_nan": 0})
            continue
        results.append(loader.load_gzip_csv(body, TABLE, label))   # raises on failure → error metric/alarm
    summary = {"requests": len(results),
               "staged": sum(r["staged"] for r in results),
               "inserted": sum(r["inserted"] for r in results),
               "rejected_nan": sum(r["rejected_nan"] for r in results)}
    logger.info(json.dumps({"pull": summary}))
    return {"summary": summary, "results": results}
