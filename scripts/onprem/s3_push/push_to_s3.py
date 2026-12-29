#!/usr/bin/env python
"""
Push recent Monitors_info2 rows from the on-prem PostgreSQL to S3 over HTTPS (port 443).

Each run uploads ONE small gzipped CSV per target bucket:
  every run          rows from the last LOOKBACK_HOURS (default 3 h)  -> "minute" file
  every DEEP_HOURS   rows from the last DEEP_DAYS   (default 6 h / 14 days) -> "deep" file
  --since DATE       a one-time catch-up, split into one file per day   -> "backfill" files

The AWS side (lambdas/ingest_s3) loads each file into Aurora and skips rows it already has,
so overlapping windows are expected and safe. No cursor is kept: the window is time-based,
which also re-sends rows the contractor fills in late (up to DEEP_DAYS back).

Credentials: an AWS CLI profile per target (config.ini [target ...] profile = ...). Since 29/12/2026
(Sagi Diner, option A) this is a dedicated IAM user created by the MAPI cloud team, whose access key
lives only on this server (%USERPROFILE%\.aws\credentials of the task's user). Its policy allows only
the folder incoming/Monitors_info2/ of the ingest bucket, no subfolders, only from this server's IP.
An IAM Roles Anywhere profile (credential_process) works the same way.

Run every minute from Task Scheduler (run_push.bat), or keep it running with --loop.
Setup: docs/aws/S3_PUSH_INGEST.md.

  python push_to_s3.py                 # one run (minute file, plus a deep file when due)
  python push_to_s3.py --loop          # run forever, every 60 s
  python push_to_s3.py --since 2026-12-02   # catch up from a date (one file per day)
  python push_to_s3.py --dry-run       # build the files, report sizes, upload nothing
"""
from __future__ import annotations

import argparse
import configparser
import gzip
import io
import json
import logging
import os
import socket
import sys
import time
from datetime import datetime, timedelta
from logging.handlers import RotatingFileHandler

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "config.ini")
STATE_PATH = os.path.join(HERE, "push_state.json")
LOG_PATH = os.path.join(HERE, "s3_push.log")

TABLE = "Monitors_info2"
KEY_PREFIX = f"incoming/{TABLE}"

log = logging.getLogger("s3_push")


# ---------------------------------------------------------------------------
# Pure helpers (unit-tested in backend/tests/test_s3_push_agent.py)
# ---------------------------------------------------------------------------

def object_key(now: datetime, kind: str, host: str, start: datetime | None = None) -> str:
    """incoming/Monitors_info2/<YYYYMMDD-HHMMSS>-<kind>[-<start date>]-<host>.csv.gz

    Flat, directly in the folder: the uploader's IAM policy denies subfolders (incoming/Monitors_info2/*/*).
    The folder name is what tells the loader the target table."""
    suffix = f"-{start:%Y%m%d}" if start is not None else ""
    return f"{KEY_PREFIX}/{now:%Y%m%d-%H%M%S}-{kind}{suffix}-{host}.csv.gz"


def deep_check_due(last_deep_iso: str | None, now: datetime, every_hours: float) -> bool:
    if not last_deep_iso:
        return True
    try:
        last = datetime.fromisoformat(last_deep_iso)
    except ValueError:
        return True
    return now - last >= timedelta(hours=every_hours)


def day_windows(start: datetime, end: datetime) -> list:
    """Split [start, end) into windows that never cross midnight (one backfill file per day)."""
    out = []
    cur = start
    while cur < end:
        nxt = min(datetime(cur.year, cur.month, cur.day) + timedelta(days=1), end)
        out.append((cur, nxt))
        cur = nxt
    return out


# ---------------------------------------------------------------------------
# Config, state, logging
# ---------------------------------------------------------------------------

def load_config(path: str = CONFIG_PATH) -> configparser.ConfigParser:
    cfg = configparser.ConfigParser()
    if not cfg.read(path, encoding="utf-8"):
        raise SystemExit(f"config.ini not found next to the script: {path}")
    if not targets(cfg):
        raise SystemExit("config.ini has no [target <name>] section")
    return cfg


def targets(cfg: configparser.ConfigParser) -> list:
    """[(name, section)] for every enabled [target <name>] section."""
    out = []
    for section in cfg.sections():
        if section.lower().startswith("target "):
            sec = cfg[section]
            if sec.getboolean("enabled", fallback=True):
                out.append((section.split(" ", 1)[1].strip(), sec))
    return out


def load_state() -> dict:
    try:
        with open(STATE_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def save_state(state: dict) -> None:
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2)
    os.replace(tmp, STATE_PATH)


def setup_logging() -> None:
    log.setLevel(logging.INFO)
    fh = RotatingFileHandler(LOG_PATH, maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(fh)
    console = logging.StreamHandler(sys.stdout)
    console.setLevel(logging.WARNING)            # the .bat run log gets warnings and errors only
    console.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(console)


# ---------------------------------------------------------------------------
# PostgreSQL -> gzipped CSV
# ---------------------------------------------------------------------------

def pg_connect(cfg: configparser.ConfigParser):
    import psycopg2
    pg = cfg["postgresql"]
    return psycopg2.connect(dbname=pg.get("dbname"), user=pg.get("user"), password=pg.get("password"),
                            host=pg.get("host", "localhost"), port=pg.getint("port", 5432),
                            connect_timeout=10, application_name="s3_push")


def export_window(conn, start: datetime, end: datetime | None) -> tuple:
    """(gzip bytes, row count) for rows with start <= Tab_DateTime < end (end None = open)."""
    from psycopg2 import sql
    where = sql.SQL('"Tab_DateTime" >= {s}').format(s=sql.Literal(start))
    if end is not None:
        where = sql.SQL("{w} AND \"Tab_DateTime\" < {e}").format(w=where, e=sql.Literal(end))
    query = sql.SQL('SELECT * FROM {t} WHERE {w} ORDER BY "Tab_DateTime"').format(
        t=sql.Identifier(TABLE), w=where)
    with conn.cursor() as cur:
        copy_sql = sql.SQL("COPY ({q}) TO STDOUT WITH (FORMAT csv, HEADER true)").format(q=query).as_string(cur)
        text = io.StringIO()
        cur.copy_expert(copy_sql, text)
    conn.rollback()                               # read-only; end the transaction
    body = text.getvalue()
    rows = max(body.count("\n") - 1, 0)           # minus the header line
    return gzip.compress(body.encode("utf-8"), compresslevel=6), rows


# ---------------------------------------------------------------------------
# Upload
# ---------------------------------------------------------------------------

_clients = {}


def s3_client(sec):
    key = (sec.get("profile", ""), sec.get("region", "il-central-1"))
    if key not in _clients:
        import boto3
        from botocore.config import Config
        session = boto3.Session(profile_name=sec.get("profile") or None, region_name=key[1])
        _clients[key] = session.client("s3", config=Config(retries={"max_attempts": 5, "mode": "standard"},
                                                           connect_timeout=10, read_timeout=60))
    return _clients[key]


def upload(sec, key: str, body: bytes) -> None:
    s3_client(sec).put_object(Bucket=sec["bucket"], Key=key, Body=body,
                              ContentType="text/csv", ContentEncoding="gzip",
                              ServerSideEncryption="AES256")


# ---------------------------------------------------------------------------
# One run
# ---------------------------------------------------------------------------

def run_once(cfg, state: dict, since: datetime | None = None, dry_run: bool = False) -> bool:
    opts = cfg["push"] if cfg.has_section("push") else {}
    lookback_h = float(opts.get("lookback_hours", 3))
    deep_every_h = float(opts.get("deep_every_hours", 6))
    deep_days = float(opts.get("deep_days", 14))
    host = socket.gethostname().lower()
    now = datetime.now()                          # Tab_DateTime is local (Israel) time, like the server clock

    jobs = []                                     # (kind, start, end)
    if since is not None:
        jobs += [("backfill", s, e) for s, e in day_windows(since, now)]
    else:
        jobs.append(("minute", now - timedelta(hours=lookback_h), None))

    ok = True
    conn = pg_connect(cfg)
    try:
        exports = {}
        for kind, start, end in jobs:
            exports[(kind, start)] = export_window(conn, start, end)
        deep_export = None
        if since is None and any(deep_check_due(state.get(f"last_deep_{name}"), now, deep_every_h)
                                 for name, _ in targets(cfg)):
            deep_export = export_window(conn, now - timedelta(days=deep_days), None)
    finally:
        conn.close()

    for name, sec in targets(cfg):
        planned = [(kind, start, exports[(kind, start)]) for kind, start, _ in jobs]
        if deep_export is not None and deep_check_due(state.get(f"last_deep_{name}"), now, deep_every_h):
            planned.append(("deep", None, deep_export))
        for kind, start, (body, rows) in planned:
            if rows == 0 and kind != "deep":
                log.info("%s: %s window has no rows - nothing to send", name, kind)
                continue
            key = object_key(now, kind, host, start if kind == "backfill" else None)
            if dry_run:
                log.warning("DRY RUN %s: would upload s3://%s/%s (%d rows, %d bytes)",
                            name, sec.get("bucket"), key, rows, len(body))
                continue
            try:
                upload(sec, key, body)
                log.info("%s: uploaded %s (%d rows, %d bytes)", name, key, rows, len(body))
                if kind == "deep":
                    state[f"last_deep_{name}"] = now.isoformat(timespec="seconds")
            except Exception as exc:                # keep going for the other targets
                ok = False
                log.error("%s: upload of %s failed: %s", name, key, exc)
    if not dry_run:
        save_state(state)
    return ok


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--loop", action="store_true", help="run forever, every --interval seconds")
    ap.add_argument("--interval", type=int, default=60)
    ap.add_argument("--since", help="catch up from this date (YYYY-MM-DD), one file per day, then exit")
    ap.add_argument("--dry-run", action="store_true", help="build the files but upload nothing")
    args = ap.parse_args(argv)

    setup_logging()
    cfg = load_config()
    state = load_state()
    since = datetime.fromisoformat(args.since) if args.since else None

    if not args.loop:
        try:
            return 0 if run_once(cfg, state, since, args.dry_run) else 1
        except Exception:
            log.exception("push failed")
            return 1

    log.warning("s3_push started (loop every %d s)", args.interval)
    while True:
        started = time.monotonic()
        try:
            run_once(cfg, state, None, args.dry_run)
        except Exception:
            log.exception("push failed - retrying next cycle")   # e.g. PostgreSQL not up yet at boot
        time.sleep(max(1.0, args.interval - (time.monotonic() - started)))


if __name__ == "__main__":
    sys.exit(main())
