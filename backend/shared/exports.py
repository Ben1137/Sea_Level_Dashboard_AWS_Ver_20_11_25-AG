"""
Downloadable exports (architect's "S3 Bucket — Downloadable Exports").

The API generates CSV/JSON from the same corrected data the dashboard shows, writes it to the
private exports bucket and returns a short-lived presigned download URL. Objects expire via a
bucket lifecycle rule. Without EXPORTS_BUCKET (on-prem), the file is returned directly.
"""
import csv
import io
import json
import os
import re
import tempfile
import uuid
from datetime import datetime, timezone

PRESIGN_SECONDS = 900
XLSX_SHEET_ROWS = 1_000_000          # Excel holds 1,048,576 rows per sheet
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MIME = {"csv": "text/csv; charset=utf-8", "json": "application/json", "xlsx": XLSX_MIME}


def safe_name(name: str) -> str:
    return _safe(name)


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", name or "all")[:40]


def _cell(v):
    """Excel has no time zones: write wall-clock datetimes as they are stored."""
    return v.replace(tzinfo=None) if isinstance(v, datetime) and v.tzinfo else v


def _sheet_title(station, part: int) -> str:
    base = re.sub(r"[\\/*?:\[\]]", "_", str(station or "data"))[:24]
    return base if part == 1 else f"{base} ({part})"


def write_xlsx(cols, rows, path=None) -> str:
    """rows ordered by station then time -> one sheet per station (split every XLSX_SHEET_ROWS rows).

    Streams with openpyxl's write-only mode, so memory stays flat for millions of rows. Returns the file path.
    """
    from openpyxl import Workbook
    wb = Workbook(write_only=True)
    st = cols.index("Station") if "Station" in cols else None
    ws, current, count, part = None, object(), 0, 1
    for row in rows:
        station = row[st] if st is not None else "data"
        if station != current or count >= XLSX_SHEET_ROWS:
            part = part + 1 if station == current else 1
            current, count = station, 0
            ws = wb.create_sheet(_sheet_title(station, part))
            ws.append(list(cols))
        ws.append([_cell(v) for v in row])
        count += 1
    if ws is None:
        wb.create_sheet("No data").append(list(cols))
    if path is None:
        fd, path = tempfile.mkstemp(suffix=".xlsx")
        os.close(fd)
    wb.save(path)
    return path


def iter_query(engine, sql: str, params: dict, batch: int = 20000):
    """Yields the column names, then the rows, read from a server-side cursor in batches."""
    from sqlalchemy import text
    with engine.connect() as conn:
        res = conn.execution_options(stream_results=True).execute(text(sql), params)
        yield list(res.keys())
        while True:
            chunk = res.fetchmany(batch)
            if not chunk:
                break
            yield from chunk


def stream_csv(rows_iter):
    """CSV bytes in chunks for a StreamingResponse (BOM so Excel opens Hebrew/UTF-8 correctly)."""
    cols = next(rows_iter)
    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.writer(buf)
    writer.writerow(cols)
    for i, row in enumerate(rows_iter, 1):
        writer.writerow(row)
        if i % 20000 == 0:
            yield buf.getvalue().encode("utf-8")
            buf.seek(0)
            buf.truncate(0)
    yield buf.getvalue().encode("utf-8")


def render(records, fmt: str) -> bytes:
    if fmt == "xlsx":
        cols = list(records[0].keys()) if records else ["Tab_DateTime", "Station"]
        path = write_xlsx(cols, ([r[c] for c in cols] for r in records))
        try:
            with open(path, "rb") as f:
                return f.read()
        finally:
            os.remove(path)
    if fmt == "json":
        return json.dumps(records, default=str, ensure_ascii=False).encode("utf-8")
    buf = io.StringIO()
    if records:
        writer = csv.DictWriter(buf, fieldnames=list(records[0].keys()), extrasaction="ignore")
        writer.writeheader()
        writer.writerows(records)
    return ("﻿" + buf.getvalue()).encode("utf-8")  # BOM so Excel opens Hebrew/UTF-8 correctly


def store(records, fmt: str, station: str, user_sub: str):
    """Returns (presigned_url, filename) when EXPORTS_BUCKET is set, else (None, filename, body)."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    filename = f"sealevel_{_safe(station)}_{stamp}.{fmt}"
    body = render(records, fmt)
    bucket = os.getenv("EXPORTS_BUCKET")
    if not bucket:
        return None, filename, body
    import boto3
    s3 = boto3.client("s3")
    key = f"exports/{_safe(user_sub)}/{uuid.uuid4()}/{filename}"
    s3.put_object(Bucket=bucket, Key=key, Body=body, ServerSideEncryption="AES256",
                  ContentType=MIME.get(fmt, "application/octet-stream"),
                  ContentDisposition=f'attachment; filename="{filename}"')
    url = s3.generate_presigned_url("get_object", Params={"Bucket": bucket, "Key": key}, ExpiresIn=PRESIGN_SECONDS)
    return url, filename, None
