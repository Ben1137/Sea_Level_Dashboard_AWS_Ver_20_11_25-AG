"""
S3 push ingest: the on-prem server (FUJITSU) uploads a small gzipped CSV of recent
Monitors_info2 rows to s3://sealevel-ingest-<env>-<account>/incoming/Monitors_info2/...
over HTTPS (port 443) every minute. Each upload triggers this function, which loads the
file into Aurora with the same idempotent COPY as the snapshot importer: rows that are
already there are skipped, so overlapping windows and retries are safe.

Trigger: S3 ObjectCreated on prefix incoming/, suffix .csv.gz (infra/template.yaml).
Environment: DB_SECRET_ARN (sync user, INSERT on the replica tables).

No connection from AWS to the on-prem network is needed: the server only makes outbound
HTTPS calls (scripts/onprem/s3_push/push_to_s3.py, docs/aws/S3_PUSH_INGEST.md).
"""
import json
import logging
from urllib.parse import unquote_plus

from lambdas.import_snapshot.main import import_object

logger = logging.getLogger()
logger.setLevel(logging.INFO)

INCOMING_PREFIX = "incoming/"
SUFFIX = ".csv.gz"


def objects_from_event(event: dict) -> list:
    """(bucket, key) for every created object in an S3 event that this function should load."""
    found = []
    for record in event.get("Records", []):
        if not str(record.get("eventName", "")).startswith("ObjectCreated"):
            continue
        s3 = record.get("s3", {})
        bucket = s3.get("bucket", {}).get("name")
        key = unquote_plus(s3.get("object", {}).get("key", ""))   # S3 events URL-encode keys
        if bucket and key.startswith(INCOMING_PREFIX) and key.endswith(SUFFIX):
            found.append((bucket, key))
        else:
            logger.info("ignoring %s/%s", bucket, key)
    return found


def handler(event, context):
    results = []
    for bucket, key in objects_from_event(event):
        result = import_object(bucket, key)       # raises on failure → Lambda retries the event
        results.append(result)
    logger.info(json.dumps({"ingest": {"files": len(results),
                                       "inserted": sum(r["inserted"] for r in results),
                                       "staged": sum(r["staged"] for r in results)}}))
    return {"files": results}
