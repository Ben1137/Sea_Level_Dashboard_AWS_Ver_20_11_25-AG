"""
One-off snapshot importer: reads a single gzipped CSV from s3://<bucket>/snapshot/
and COPYs it into Locations or Monitors_info2 in Aurora.

Invocation (one file per call, stays within the 15-min Lambda limit):
  aws lambda invoke --function-name sealevel-<env>-ImportSnapshotFunction \
    --cli-binary-format raw-in-base64-out \
    --payload '{"key": "snapshot/Monitors_info2/part_001.csv.gz"}' out.json

The Lambda is NOT scheduled; it must be invoked manually.

Idempotency:
  Locations      — ON CONFLICT ("Tab_TabularTag") DO NOTHING
  Monitors_info2 — ON CONFLICT ("Tab_TabularTag", "Tab_DateTime") DO NOTHING
                   (the unique index ux_monitors_info2_tag_time covers those two columns)
  NaN rows (Tab_Value_mDepth / Tab_Value_mDepthC1 / Tab_Value_monT2m = NaN, Infinity or
  -Infinity) are excluded before inserting and reported as "rejected_nan".

Environment variables (set by template.yaml):
  DB_SECRET_ARN   — sync user (INSERT on replica tables)
  SNAPSHOT_BUCKET — name of the S3 bucket (not the full URI)
"""
import gzip
import io
import json
import logging
import os
from contextlib import contextmanager

import boto3
import psycopg2
from psycopg2 import sql

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Conflict-resolution clause per table.
# ux_monitors_info2_tag_time is a unique INDEX on ("Tab_TabularTag", "Tab_DateTime"),
# not a named constraint — ON CONFLICT must list the index columns, not ON CONSTRAINT.
_CONFLICT_COLS = {
    "Locations":      ['"Tab_TabularTag"'],
    "Monitors_info2": ['"Tab_TabularTag"', '"Tab_DateTime"'],
}

# Columns in Monitors_info2 that must not be NaN / Infinity (from chk_monitors_info2_no_nan).
# Applied as a WHERE filter when inserting from the staging table.
_NAN_CHECKED_COLS = ["Tab_Value_mDepth", "Tab_Value_mDepthC1", "Tab_Value_monT2m"]
_NAN_VALUES = ("'NaN'::double precision", "'Infinity'::double precision", "'-Infinity'::double precision")


def _secret(arn: str) -> dict:
    client = boto3.client("secretsmanager")
    return json.loads(client.get_secret_value(SecretId=arn)["SecretString"])


@contextmanager
def _connect():
    s = _secret(os.environ["DB_SECRET_ARN"])
    conn = psycopg2.connect(
        host=s["host"],
        port=s.get("port", 5432),
        dbname=s.get("dbname", os.getenv("DB_NAME", "sealevel")),
        user=s["username"],
        password=s["password"],
        sslmode="require",
        connect_timeout=10,
        options="-c statement_timeout=840000",   # 14 min; Lambda timeout is 15 min
    )
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _table_from_key(key: str) -> str:
    """Infer the target table from the S3 key path, e.g. snapshot/Monitors_info2/part_001.csv.gz."""
    for part in key.strip("/").split("/"):
        if part in _CONFLICT_COLS:
            return part
    raise ValueError(
        f"Cannot determine target table from key '{key}'. "
        f"Key must contain one of: {list(_CONFLICT_COLS)}"
    )


def _nan_filter_sql(staging_cols: list) -> str:
    """
    Returns a SQL WHERE clause that excludes rows violating chk_monitors_info2_no_nan.
    Only applied for Monitors_info2; returns '' for Locations (no such check).
    """
    nan_array = "ARRAY[" + ", ".join(_NAN_VALUES) + "]"
    parts = []
    for col in _NAN_CHECKED_COLS:
        if col in staging_cols:
            parts.append(f'"{col}" <> ALL ({nan_array})')
    if not parts:
        return ""
    return "WHERE " + " AND ".join(parts)


def handler(event, context):
    """
    event = {"key": "snapshot/Monitors_info2/part_001.csv.gz"}
    Returns {"key": key, "table": table, "staged": N, "inserted": N,
             "skipped": N, "rejected_nan": N}
    """
    key = event.get("key")
    if not key:
        raise ValueError("event must contain 'key'")
    return import_object(os.environ["SNAPSHOT_BUCKET"], key)


def import_object(bucket: str, key: str) -> dict:
    """
    Load one gzipped CSV (header row = column names) from s3://bucket/key into the table
    named in the key path. Idempotent: rows that already exist are skipped.
    Shared by the manual snapshot import and the S3 push ingest (lambdas/ingest_s3).
    """
    table = _table_from_key(key)
    logger.info("importing s3://%s/%s → %s", bucket, key, table)

    # Fetch once: read the compressed bytes, then use a BytesIO for both
    # the header peek and the COPY stream.  For the typical snapshot file
    # size (≤ 200 MB compressed) this is well within Lambda's 1 GB memory.
    raw = boto3.client("s3").get_object(Bucket=bucket, Key=key)["Body"].read()
    return load_gzip_csv(raw, table, key)


def load_gzip_csv(raw: bytes, table: str, label: str) -> dict:
    """
    Load gzipped CSV bytes (header row = column names) into `table`. Idempotent: rows that
    already exist are skipped; NaN rows are rejected. `label` names the source in the result
    (the S3 key, or the window for the on-prem pull in lambdas/pull_onprem).
    """
    if table not in _CONFLICT_COLS:
        raise ValueError(f"unsupported table {table!r}")
    key = label
    conflict_cols = _CONFLICT_COLS[table]
    buf = io.BytesIO(raw)

    # Read the header line to get column names
    with gzip.open(buf, "rt", encoding="utf-8") as fh:
        header_line = fh.readline().rstrip("\r\n")
    columns = [c.strip().strip('"') for c in header_line.split(",")]

    # Reset buffer for the COPY stream — decompress into a text wrapper
    buf.seek(0)
    stream = io.TextIOWrapper(gzip.open(buf, "rb"), encoding="utf-8")

    col_identifiers = sql.SQL(", ").join(map(sql.Identifier, columns))
    conflict_col_sql = sql.SQL(", ").join(sql.Identifier(c) for c in
                                         [c.strip('"') for c in conflict_cols])
    nan_filter = _nan_filter_sql(columns) if table == "Monitors_info2" else ""

    with _connect() as conn:
        with conn.cursor() as cur:
            # Staging table: LIKE target INCLUDING DEFAULTS, no constraints → fast COPY
            cur.execute(
                sql.SQL(
                    "CREATE TEMP TABLE _snap_stage (LIKE {table} INCLUDING DEFAULTS) ON COMMIT DROP"
                ).format(table=sql.Identifier(table))
            )

            # Stream gzip → COPY with HEADER true (psycopg2 reads from the file-like object)
            copy_sql = (
                sql.SQL("COPY _snap_stage ({cols}) FROM STDIN WITH (FORMAT csv, HEADER true, NULL '')")
                .format(cols=col_identifiers)
                .as_string(cur)
            )
            cur.copy_expert(copy_sql, stream)

            cur.execute("SELECT COUNT(*) FROM _snap_stage")
            staged = cur.fetchone()[0]

            if staged == 0:
                logger.warning("file is empty after header")
                result = {"key": key, "table": table, "staged": 0,
                          "inserted": 0, "skipped": 0, "rejected_nan": 0}
                logger.info(json.dumps({"import": result}))
                return result

            # Count NaN rows that would violate the CHECK constraint (Monitors_info2 only)
            rejected_nan = 0
            if nan_filter:
                # Rows that do NOT pass the filter
                not_filter = nan_filter.replace("WHERE ", "WHERE NOT (") + ")"
                cur.execute(sql.SQL(f"SELECT COUNT(*) FROM _snap_stage {not_filter}"))
                rejected_nan = cur.fetchone()[0]

            # INSERT ... SELECT with NaN filter + conflict-column DO NOTHING
            insert_sql = sql.SQL(
                "INSERT INTO {table} ({cols}) "
                "SELECT {cols} FROM _snap_stage "
                "{nan_filter} "
                "ON CONFLICT ({conflict_cols}) DO NOTHING"
            ).format(
                table=sql.Identifier(table),
                cols=col_identifiers,
                nan_filter=sql.SQL(nan_filter),
                conflict_cols=conflict_col_sql,
            )
            cur.execute(insert_sql)
            inserted = cur.rowcount

    skipped = staged - rejected_nan - inserted
    result = {
        "key": key,
        "table": table,
        "staged": staged,
        "inserted": inserted,
        "skipped": skipped,
        "rejected_nan": rejected_nan,
    }
    logger.info(json.dumps({"import": result}))
    return result
