"""
S3 push ingest (lambdas/ingest_s3): event parsing, and an end-to-end load against the
production schema (SNAP_DB_URI, same database as test_import_snapshot) showing that
overlapping minute files are idempotent.
"""
import json
import unittest.mock as mock

import pytest

from test_import_snapshot import MON_COLS, _make_gz_csv, snap_engine  # noqa: F401  (fixture)


def _event(*keys, bucket="sealevel-ingest-dev-123", name="ObjectCreated:Put"):
    return {"Records": [{"eventName": name, "s3": {"bucket": {"name": bucket}, "object": {"key": k}}}
                        for k in keys]}


# ---------------------------------------------------------------------------
# Event parsing (no database)
# ---------------------------------------------------------------------------

def test_objects_from_event_filters_and_decodes():
    from lambdas.ingest_s3.main import objects_from_event
    ev = _event(
        "incoming/Monitors_info2/2026/12/20/130500-minute-fujitsu.csv.gz",
        "incoming/Monitors_info2/2026/12/20/130500-backfill-20261202-host%2Bname.csv.gz",  # URL-encoded '+'
        "incoming/Monitors_info2/2026/12/20/readme.txt",       # wrong suffix
        "snapshot/Monitors_info2/2023_01.csv.gz",              # wrong prefix
    )
    got = objects_from_event(ev)
    assert got == [
        ("sealevel-ingest-dev-123", "incoming/Monitors_info2/2026/12/20/130500-minute-fujitsu.csv.gz"),
        ("sealevel-ingest-dev-123", "incoming/Monitors_info2/2026/12/20/130500-backfill-20261202-host+name.csv.gz"),
    ]


def test_objects_from_event_ignores_deletes():
    from lambdas.ingest_s3.main import objects_from_event
    assert objects_from_event(_event("incoming/Monitors_info2/x.csv.gz", name="ObjectRemoved:Delete")) == []
    assert objects_from_event({}) == []


def test_handler_loads_each_file_and_totals():
    import lambdas.ingest_s3.main as mod
    fake = mock.Mock(side_effect=lambda b, k: {"key": k, "table": "Monitors_info2",
                                                "staged": 10, "inserted": 3, "skipped": 7, "rejected_nan": 0})
    with mock.patch.object(mod, "import_object", fake):
        out = mod.handler(_event("incoming/Monitors_info2/a.csv.gz", "incoming/Monitors_info2/b.csv.gz"), None)
    assert [c.args for c in fake.call_args_list] == [
        ("sealevel-ingest-dev-123", "incoming/Monitors_info2/a.csv.gz"),
        ("sealevel-ingest-dev-123", "incoming/Monitors_info2/b.csv.gz"),
    ]
    assert len(out["files"]) == 2


def test_handler_raises_so_lambda_retries():
    import lambdas.ingest_s3.main as mod
    with mock.patch.object(mod, "import_object", side_effect=RuntimeError("db down")):
        with pytest.raises(RuntimeError):
            mod.handler(_event("incoming/Monitors_info2/a.csv.gz"), None)


def _sqs(*bodies):
    return {"Records": [{"eventSource": "aws:sqs", "messageId": f"m{i}", "body": json.dumps(b)}
                        for i, b in enumerate(bodies)]}


def test_sqs_batch_loads_files_and_reports_only_failures():
    import lambdas.ingest_s3.main as mod

    def fake(bucket, key):
        if key.endswith("bad.csv.gz"):
            raise RuntimeError("db down")
        return {"key": key, "table": "Monitors_info2", "staged": 5, "inserted": 5, "skipped": 0, "rejected_nan": 0}

    with mock.patch.object(mod, "import_object", side_effect=fake) as imp:
        out = mod.handler(_sqs(_event("incoming/Monitors_info2/20261229-120000-minute-fujitsu.csv.gz"),
                               {"Service": "Amazon S3", "Event": "s3:TestEvent"},     # sent once on setup
                               _event("incoming/Monitors_info2/bad.csv.gz"),
                               _event("incoming/Monitors_info2/x.txt")), None)          # wrong suffix: ignored
    assert [c.args[1] for c in imp.call_args_list] == [
        "incoming/Monitors_info2/20261229-120000-minute-fujitsu.csv.gz", "incoming/Monitors_info2/bad.csv.gz"]
    assert out == {"batchItemFailures": [{"itemIdentifier": "m2"}]}


def test_sqs_message_with_broken_body_is_retried_not_dropped():
    import lambdas.ingest_s3.main as mod
    event = {"Records": [{"eventSource": "aws:sqs", "messageId": "m0", "body": "not json"}]}
    with mock.patch.object(mod, "import_object") as imp:
        assert mod.handler(event, None) == {"batchItemFailures": [{"itemIdentifier": "m0"}]}
    imp.assert_not_called()


# ---------------------------------------------------------------------------
# End to end against the production schema
# ---------------------------------------------------------------------------

def _row(minute, value):
    ts = f"2026-12-20 13:{minute:02d}:00"
    return {"Tab_DateTime": ts, "Tab_Value_mDepth": str(value), "Tab_TabularTag": "PUSH",
            "Tab_DateTime_Source": ts, "Tab_Value_mDepthC1": str(value), "Tab_Value_monT2m": "21.0",
            "Calibration_Offset": "0"}


def _run(monkeypatch, gz_bytes, key, db_uri):
    """ingest handler with mocked S3 / Secrets Manager and the real database."""
    import importlib
    import urllib.parse as up

    import lambdas.import_snapshot.main as imp
    import lambdas.ingest_s3.main as ing

    p = up.urlparse(db_uri.replace("+psycopg2", ""))
    secret = {"host": p.hostname, "port": p.port or 5432, "dbname": p.path.lstrip("/"),
              "username": p.username, "password": p.password or ""}

    class _Body:
        def read(self, amt=None):
            return gz_bytes

    s3 = mock.MagicMock()
    s3.get_object.return_value = {"Body": _Body()}
    sm = mock.MagicMock()
    sm.get_secret_value.return_value = {"SecretString": json.dumps(secret)}
    monkeypatch.setenv("DB_SECRET_ARN", "test-arn")
    monkeypatch.setenv("DB_NAME", secret["dbname"])

    importlib.reload(imp)
    importlib.reload(ing)
    orig = imp.psycopg2.connect

    def _no_ssl(**kw):
        kw["sslmode"] = "disable"
        return orig(**kw)

    with mock.patch.object(imp, "boto3") as b3, mock.patch.object(imp.psycopg2, "connect", side_effect=_no_ssl):
        b3.client.side_effect = lambda service, **kw: s3 if service == "s3" else sm
        return ing.handler(_event(key), None)["files"][0]


def test_overlapping_minute_files_are_idempotent(monkeypatch, snap_engine):  # noqa: F811
    key1 = "incoming/Monitors_info2/2026/12/20/130200-minute-fujitsu.csv.gz"
    key2 = "incoming/Monitors_info2/2026/12/20/130300-minute-fujitsu.csv.gz"
    first = _run(monkeypatch, _make_gz_csv([_row(0, 1.0), _row(1, 1.1), _row(2, 1.2)], MON_COLS), key1, snap_engine)
    assert (first["staged"], first["inserted"]) == (3, 3)

    # The next minute re-sends the same 3-hour window plus one new row: only the new row lands.
    second = _run(monkeypatch, _make_gz_csv([_row(0, 1.0), _row(1, 1.1), _row(2, 1.2), _row(3, 1.3)], MON_COLS),
                  key2, snap_engine)
    assert (second["staged"], second["inserted"], second["skipped"]) == (4, 1, 3)

    from sqlalchemy import create_engine, text
    eng = create_engine(snap_engine)
    with eng.connect() as conn:
        n = conn.execute(text('SELECT count(*) FROM "Monitors_info2" WHERE "Tab_TabularTag" = \'PUSH\'')).scalar()
    eng.dispose()
    assert n == 4
