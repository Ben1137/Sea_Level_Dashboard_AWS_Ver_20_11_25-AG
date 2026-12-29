"""
S3 push ingest: the on-prem server (FUJITSU) uploads a small gzipped CSV of recent
Monitors_info2 rows to s3://sealevel-ingest-<env>-<account>/incoming/Monitors_info2/...
over HTTPS (port 443) every minute. Each upload triggers this function, which loads the
file into Aurora with the same idempotent COPY as the snapshot importer: rows that are
already there are skipped, so overlapping windows and retries are safe.

Trigger: S3 ObjectCreated (prefix incoming/, suffix .csv.gz) -> IngestQueue (SQS) -> this function
(infra/template.yaml). A message whose file fails to load is reported back (partial batch response)
and retried; after 5 failures it goes to the dead-letter queue (alarm). Direct S3 events still work.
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


def _log(results):
    logger.info(json.dumps({"ingest": {"files": len(results),
                                       "inserted": sum(r["inserted"] for r in results),
                                       "staged": sum(r["staged"] for r in results)}}))


def handler(event, context):
    records = event.get("Records", [])
    if records and records[0].get("eventSource") == "aws:sqs":
        return _handle_sqs(records)
    results = []                                   # direct S3 event (tests, manual invoke)
    for bucket, key in objects_from_event(event):
        results.append(import_object(bucket, key))  # raises on failure -> Lambda retries the event
    _log(results)
    return {"files": results}


def _handle_sqs(records):
    """Each SQS message body is an S3 event. Report failed messages only, so good files are not redone."""
    results, failures = [], []
    for msg in records:
        try:
            body = json.loads(msg.get("body") or "{}")
            if body.get("Event") == "s3:TestEvent":   # sent once when the notification is created
                continue
            for bucket, key in objects_from_event(body):
                results.append(import_object(bucket, key))
        except Exception:                              # noqa: BLE001 - one bad file must not block the batch
            logger.exception("ingest failed for message %s", msg.get("messageId"))
            failures.append({"itemIdentifier": msg.get("messageId")})
    _log(results)
    return {"batchItemFailures": failures}
