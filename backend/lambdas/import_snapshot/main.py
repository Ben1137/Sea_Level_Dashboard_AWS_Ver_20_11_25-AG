"""
One-off snapshot importer: reads a single gzipped CSV from s3://<bucket>/snapshot/
and COPYs it into Locations or Monitors_info2 in Aurora.

Invocation (one file per call, stays within the 15-min Lambda limit):
  aws lambda invoke --function-name sealevel-<env>-ImportSnapshotFunction \
    --payload '{"key": "snapshot/Monitors_info2/part_001.csv.gz"}' out.json

The Lambda is NOT scheduled; it must be invoked manually.

Idempotency:
  Locations      — INSERT ... ON CONFLICT ("Tab_TabularTag") DO NOTHING
  Monitors_info2 — INSERT ... ON CONFLICT ON CONSTRAINT ux_monitors_info2_tag_time DO NOTHING
  Rows already present are silently skipped; re-running the same file is safe.

Environment variables (set by template.yaml):
  DB_SECRET_ARN      — sync user (INSERT on replica tables)
  SNAPSHOT_BUCKET    — name of the S3 bucket (not the full URI)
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

# Tables the importer knows about and their unique-conflict targets.
_CONFLICT = {
    "Locations":      'ON CONFLICT ("Tab_TabularTag") DO NOTHING',
    "Monitors_info2": "ON CONFLICT ON CONSTRAINT ux_monitors_info2_tag_time DO NOTHING",
}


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
    parts = key.strip("/").split("/")
    for part in parts:
        if part in _CONFLICT:
            return part
    raise ValueError(
        f"Cannot determine target table from key '{key}'. "
        f"Key must contain one of: {list(_CONFLICT)}"
    )


def handler(event, context):
    """
    event = {"key": "snapshot/Monitors_info2/part_001.csv.gz"}
    Returns {"key": key, "table": table, "inserted": N, "skipped": S}
    """
    key = event.get("key")
    if not key:
        raise ValueError("event must contain 'key'")

    bucket = os.environ["SNAPSHOT_BUCKET"]
    table = _table_from_key(key)
    conflict_clause = _CONFLICT[table]

    logger.info("importing s3://%s/%s → %s", bucket, key, table)

    # Stream the gzipped CSV from S3
    s3 = boto3.client("s3")
    obj = s3.get_object(Bucket=bucket, Key=key)
    raw = obj["Body"].read()
    with gzip.open(io.BytesIO(raw), "rt", encoding="utf-8") as fh:
        header_line = fh.readline().rstrip("\n")
        columns = [c.strip().strip('"') for c in header_line.split(",")]
        csv_body = fh.read()

    if not csv_body.strip():
        logger.warning("file is empty after header")
        return {"key": key, "table": table, "inserted": 0, "skipped": 0}

    col_identifiers = sql.SQL(", ").join(map(sql.Identifier, columns))

    # We use a temp table + INSERT ... SELECT with the conflict clause so we can
    # count inserted vs skipped rows without a second query.
    with _connect() as conn:
        with conn.cursor() as cur:
            # Create a temp table matching the target's columns we're loading
            cur.execute(
                sql.SQL(
                    "CREATE TEMP TABLE _snap_stage (LIKE {table} INCLUDING DEFAULTS) ON COMMIT DROP"
                ).format(table=sql.Identifier(table))
            )
            # COPY CSV into staging (no constraints yet — fast path)
            cur.copy_expert(
                sql.SQL("COPY _snap_stage ({cols}) FROM STDIN WITH (FORMAT csv, NULL '')").format(
                    cols=col_identifiers
                ).as_string(cur),
                io.StringIO(header_line + "\n" + csv_body),
            )
            cur.execute("SELECT COUNT(*) FROM _snap_stage")
            staged = cur.fetchone()[0]

            # INSERT ... SELECT with idempotent conflict handling
            cur.execute(
                sql.SQL(
                    "INSERT INTO {table} ({cols}) SELECT {cols} FROM _snap_stage {conflict}"
                ).format(
                    table=sql.Identifier(table),
                    cols=col_identifiers,
                    conflict=sql.SQL(conflict_clause),
                )
            )
            inserted = cur.rowcount

    skipped = staged - inserted
    result = {"key": key, "table": table, "inserted": inserted, "skipped": skipped, "staged": staged}
    logger.info(json.dumps({"import": result}))
    return result
