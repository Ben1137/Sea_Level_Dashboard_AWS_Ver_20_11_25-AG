"""
Integration tests for lambdas/import_snapshot/main.py.
Requires TEST_DB_URI (PostgreSQL with the production schema applied).
Skipped automatically when TEST_DB_URI is not set.
"""
import csv
import gzip
import io
import json
import os
import unittest.mock as mock
from pathlib import Path

import pytest

# SNAP_DB_URI is a *separate* database from TEST_DB_URI so the production schema
# doesn't conflict with the fixture schema used by other tests.
# In CI it is set to a second Postgres service; locally use the Docker container:
#   docker run -d --rm --name sl-snap2 -e POSTGRES_USER=ci -e POSTGRES_PASSWORD=ci \
#     -e POSTGRES_DB=sealevel_snap -p 55433:5432 postgres:16
#   $env:SNAP_DB_URI = "postgresql+psycopg2://ci:ci@localhost:55433/sealevel_snap"
SNAP_DB_URI = os.getenv("SNAP_DB_URI")
BACKEND = Path(__file__).resolve().parents[1]

# ---------------------------------------------------------------------------
# Schema fixture — production schema on its own dedicated database
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def snap_engine():
    """
    Applies the production schema migrations to SNAP_DB_URI (a database that is
    separate from TEST_DB_URI so it has the real column types, NOT the fixture
    schema used by the other tests).
    Skips when SNAP_DB_URI is not set.
    """
    if not SNAP_DB_URI:
        pytest.skip("SNAP_DB_URI not set (needs a separate PostgreSQL DB with the production schema)")

    from sqlalchemy import create_engine, text
    eng = create_engine(SNAP_DB_URI)

    migrations = [
        BACKEND / "migrations" / "000_base_schema.sql",
        BACKEND / "migrations" / "add_calibration_offset.sql",
        BACKEND / "migrations" / "003_calibration_layer.sql",
    ]
    # Apply migrations idempotently (safe to re-run)
    raw = eng.raw_connection()
    try:
        raw.set_isolation_level(0)   # autocommit for DDL
        cur = raw.cursor()
        for path in migrations:
            cur.execute(path.read_text())
        raw.set_isolation_level(1)
    finally:
        raw.close()

    # Start each module run from an empty state
    with eng.begin() as conn:
        conn.execute(text('TRUNCATE "Monitors_info2" CASCADE'))
        conn.execute(text('TRUNCATE "Locations" CASCADE'))

    yield SNAP_DB_URI
    eng.dispose()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_gz_csv(rows: list, columns: list) -> bytes:
    """Return a gzip-compressed CSV (with header) for the given rows."""
    buf = io.StringIO()
    writer = csv.writer(buf, quoting=csv.QUOTE_ALL)
    writer.writerow(columns)
    for row in rows:
        writer.writerow([row.get(c, "") for c in columns])
    return gzip.compress(buf.getvalue().encode("utf-8"))


def _invoke(monkeypatch, gz_bytes: bytes, key: str, db_uri: str):
    """Call handler() with a mocked S3 / Secrets Manager and a real DB."""
    import urllib.parse as up
    p = up.urlparse(db_uri.replace("+psycopg2", ""))
    secret = {
        "host":     p.hostname,
        "port":     p.port or 5432,
        "dbname":   p.path.lstrip("/"),
        "username": p.username,
        "password": p.password or "",
    }

    class _Body:
        """Fake S3 StreamingBody — returns gz_bytes on .read()."""
        def read(self, amt=None):
            return gz_bytes

    s3_mock  = mock.MagicMock()
    s3_mock.get_object.return_value = {"Body": _Body()}
    sm_mock  = mock.MagicMock()
    sm_mock.get_secret_value.return_value = {"SecretString": json.dumps(secret)}

    def _client(service, **kw):
        return s3_mock if service == "s3" else sm_mock

    monkeypatch.setenv("DB_SECRET_ARN",   "test-arn")
    monkeypatch.setenv("SNAPSHOT_BUCKET", "test-bucket")
    monkeypatch.setenv("DB_NAME",         secret["dbname"])

    # _connect() uses sslmode="require"; override to allow plain-text local
    import psycopg2 as _pg
    _orig_connect = _pg.connect

    def _connect_no_ssl(**kw):
        kw["sslmode"] = "disable"
        return _orig_connect(**kw)

    # Import/reload first, then patch its module-level boto3 and psycopg2
    import importlib
    import lambdas.import_snapshot.main as mod
    importlib.reload(mod)

    with mock.patch.object(mod, "boto3") as b3, \
         mock.patch.object(mod.psycopg2, "connect", side_effect=_connect_no_ssl):
        b3.client.side_effect = _client
        return mod.handler({"key": key}, None)


# ---------------------------------------------------------------------------
# Test data
# ---------------------------------------------------------------------------

LOC_COLS = ["Country", "Station", "Tab_TabularTag", "X", "Y",
            "Latitude", "Longitude", "locations"]
LOC_ROWS = [
    {"Country": "IL", "Station": "Haifa",  "Tab_TabularTag": "HFA",
     "X": "34.98", "Y": "32.82", "Latitude": "32.82", "Longitude": "34.98",
     "locations": "(34.98,32.82)"},   # csv.QUOTE_ALL will quote this, keeping the comma safe
    {"Country": "IL", "Station": "Ashdod", "Tab_TabularTag": "ASD",
     "X": "34.65", "Y": "31.80", "Latitude": "31.80", "Longitude": "34.65",
     "locations": "(34.65,31.80)"},
]

MON_COLS = ["Tab_DateTime", "Tab_Value_mDepth", "Tab_TabularTag",
            "Tab_DateTime_Source", "Tab_Value_mDepthC1", "Tab_Value_monT2m",
            "Calibration_Offset"]
# 3 good rows + 1 NaN (Tab_Value_mDepth=NaN) + 1 in-file duplicate of row 0
MON_ROWS = [
    {"Tab_DateTime": "2024-01-01 00:00:00", "Tab_Value_mDepth": "1.1",
     "Tab_TabularTag": "HFA", "Tab_DateTime_Source": "2024-01-01 00:00:00",
     "Tab_Value_mDepthC1": "1.1", "Tab_Value_monT2m": "20.0", "Calibration_Offset": "0"},
    {"Tab_DateTime": "2024-01-01 00:01:00", "Tab_Value_mDepth": "1.2",
     "Tab_TabularTag": "HFA", "Tab_DateTime_Source": "2024-01-01 00:01:00",
     "Tab_Value_mDepthC1": "1.2", "Tab_Value_monT2m": "20.1", "Calibration_Offset": "0"},
    {"Tab_DateTime": "2024-01-01 00:02:00", "Tab_Value_mDepth": "1.3",
     "Tab_TabularTag": "HFA", "Tab_DateTime_Source": "2024-01-01 00:02:00",
     "Tab_Value_mDepthC1": "1.3", "Tab_Value_monT2m": "20.2", "Calibration_Offset": "0"},
    # NaN row — rejected (Tab_Value_mDepth = NaN violates chk_monitors_info2_no_nan)
    {"Tab_DateTime": "2024-01-01 00:03:00", "Tab_Value_mDepth": "NaN",
     "Tab_TabularTag": "HFA", "Tab_DateTime_Source": "2024-01-01 00:03:00",
     "Tab_Value_mDepthC1": "1.4", "Tab_Value_monT2m": "20.3", "Calibration_Offset": "0"},
    # In-file duplicate of row 0 (same Tab_TabularTag + Tab_DateTime)
    {"Tab_DateTime": "2024-01-01 00:00:00", "Tab_Value_mDepth": "1.1",
     "Tab_TabularTag": "HFA", "Tab_DateTime_Source": "2024-01-01 00:00:00",
     "Tab_Value_mDepthC1": "1.1", "Tab_Value_monT2m": "20.0", "Calibration_Offset": "0"},
]


# ---------------------------------------------------------------------------
# Tests — Locations
# ---------------------------------------------------------------------------

class TestLocations:
    def test_first_run(self, monkeypatch, snap_engine):
        """First import: both rows inserted, none skipped."""
        r = _invoke(monkeypatch, _make_gz_csv(LOC_ROWS, LOC_COLS),
                    "snapshot/Locations/loc.csv.gz", snap_engine)
        assert r["table"]    == "Locations"
        assert r["staged"]   == 2
        assert r["inserted"] == 2
        assert r["skipped"]  == 0
        assert r.get("rejected_nan", 0) == 0

    def test_second_run_idempotent(self, monkeypatch, snap_engine):
        """Re-run: 0 inserted, 2 skipped."""
        r = _invoke(monkeypatch, _make_gz_csv(LOC_ROWS, LOC_COLS),
                    "snapshot/Locations/loc.csv.gz", snap_engine)
        assert r["inserted"] == 0
        assert r["skipped"]  == 2


# ---------------------------------------------------------------------------
# Tests — Monitors_info2
# ---------------------------------------------------------------------------

class TestMonitors:
    def test_first_run(self, monkeypatch, snap_engine):
        """
        5 staged: 3 good + 1 NaN + 1 duplicate-of-row-0.
        Expected: 1 rejected_nan, 1 skipped (in-file dup), 3 inserted.
        """
        r = _invoke(monkeypatch, _make_gz_csv(MON_ROWS, MON_COLS),
                    "snapshot/Monitors_info2/mon.csv.gz", snap_engine)
        assert r["table"]        == "Monitors_info2"
        assert r["staged"]       == 5
        assert r["rejected_nan"] == 1
        assert r["inserted"]     == 3
        assert r["skipped"]      == 1   # the in-file duplicate

    def test_second_run_idempotent(self, monkeypatch, snap_engine):
        """
        Re-run same file: 1 NaN still rejected, 0 inserted, 4 skipped
        (3 good rows already in DB + 1 in-file dup).
        """
        r = _invoke(monkeypatch, _make_gz_csv(MON_ROWS, MON_COLS),
                    "snapshot/Monitors_info2/mon.csv.gz", snap_engine)
        assert r["staged"]       == 5
        assert r["rejected_nan"] == 1
        assert r["inserted"]     == 0
        assert r["skipped"]      == 4
