# Snapshot Import — initial history load

Use this when you want to seed Aurora with years of on-prem history faster than the
1-minute sync can backfill it (7 days per run = ~weeks to reach 2020-01-01).

The `ImportSnapshotFunction` Lambda reads one gzipped CSV from
`s3://sealevel-snapshot-<env>-<account>/snapshot/` and COPYs it into Aurora.
It is **not scheduled** — invoke it manually, one file per call.
Rows that already exist (conflict on the unique index) are silently skipped, so
re-running the same file is safe.

---

## Step 1 — Export from on-prem (run on the on-prem PostgreSQL server)

Open a PowerShell prompt on the on-prem server (or any machine with `psql` that can
reach it) and set your connection details:

```powershell
$env:PGPASSWORD = "<password>"
$PSQL = "psql -h <host> -p 30888 -U <user> -d <dbname>"
```

### 1a. Export Locations (small — one file is enough)

```powershell
& $PSQL -c "\copy ""Locations"" TO 'C:\export\Locations.csv' WITH (FORMAT csv, HEADER)"
gzip "C:\export\Locations.csv"
```

### 1b. Export Monitors_info2 — split into ~1 M-row chunks

The table can be very large. Export in year-sized batches to stay within Lambda's
15-minute processing window (~1 M rows per file is safe):

```powershell
# Adjust the year range to match your data
$years = 2020..2026
foreach ($y in $years) {
    $file = "C:\export\Monitors_info2_$y.csv"
    $start = "$y-01-01"
    $end   = "$($y+1)-01-01"
    & $PSQL -c "\copy (SELECT * FROM ""Monitors_info2"" WHERE ""Tab_DateTime"" >= '$start' AND ""Tab_DateTime"" < '$end') TO '$file' WITH (FORMAT csv, HEADER)"
    gzip $file
    Write-Host "exported $file.gz"
}
```

> **Tip:** if a single year still exceeds ~1 M rows, split by half-year:
> `WHERE "Tab_DateTime" >= '2020-01-01' AND "Tab_DateTime" < '2020-07-01'`

---

## Step 2 — Upload to S3

```powershell
$BUCKET = "sealevel-snapshot-dev-<account-id>"   # get from CloudFormation output SnapshotBucketName
$PROFILE = "miflas-dev"
$REGION  = "il-central-1"

# Locations
aws s3 cp "C:\export\Locations.csv.gz" `
    "s3://$BUCKET/snapshot/Locations/Locations.csv.gz" `
    --profile $PROFILE --region $REGION

# Monitors_info2 chunks
Get-ChildItem "C:\export\Monitors_info2_*.csv.gz" | ForEach-Object {
    aws s3 cp $_.FullName `
        "s3://$BUCKET/snapshot/Monitors_info2/$($_.Name)" `
        --profile $PROFILE --region $REGION
}
```

Verify the uploads:
```powershell
aws s3 ls "s3://$BUCKET/snapshot/" --recursive --profile $PROFILE --region $REGION
```

---

## Step 3 — Invoke the import Lambda

Get the function name from CloudFormation (or the stack outputs in the console):

```powershell
$FUNC = aws cloudformation describe-stacks `
    --stack-name sealevel-dev --region $REGION --profile $PROFILE `
    --query "Stacks[0].Outputs[?OutputKey=='ImportSnapshotFunctionName'].OutputValue" `
    --output text
```

**Import Locations first** (Monitors_info2 has no FK in Aurora, but it's cleaner):

```powershell
aws lambda invoke `
    --function-name $FUNC `
    --region $REGION --profile $PROFILE `
    --cli-read-timeout 920 `
    --payload '{"key": "snapshot/Locations/Locations.csv.gz"}' `
    out.json
Get-Content out.json
```

**Then import each Monitors_info2 chunk** (run sequentially — `ReservedConcurrentExecutions: 1`):

```powershell
$keys = aws s3 ls "s3://$BUCKET/snapshot/Monitors_info2/" `
    --profile $PROFILE --region $REGION `
    | Select-String -Pattern "\S+\.csv\.gz$" `
    | ForEach-Object { "snapshot/Monitors_info2/" + ($_ -split "\s+")[-1] }

foreach ($key in $keys) {
    Write-Host "importing $key ..."
    $payload = "{""key"": ""$key""}" | ConvertTo-Json -Compress
    # payload is already a JSON string; pass it directly
    aws lambda invoke `
        --function-name $FUNC `
        --region $REGION --profile $PROFILE `
        --cli-read-timeout 920 `
        --payload "{`"key`": `"$key`"}" `
        out.json
    Get-Content out.json
    Write-Host ""
}
```

Each response looks like:
```json
{"key": "snapshot/Monitors_info2/Monitors_info2_2020.csv.gz", "table": "Monitors_info2",
 "inserted": 987432, "skipped": 0, "staged": 987432}
```

Re-running a file is safe: `skipped` will equal `staged` and `inserted` will be 0.

---

## Step 4 — Verify

Connect via the Aurora Query Editor (or a bastion) and check row counts:

```sql
SELECT COUNT(*) FROM "Locations";
SELECT MIN("Tab_DateTime"), MAX("Tab_DateTime"), COUNT(*) FROM "Monitors_info2";
```

Once the import is complete, the regular sync Lambda will continue filling in new data
from `SYNC_START_DATE` onward.

---

## Notes

- The `SnapshotBucket` has a 30-day lifecycle rule on `snapshot/` — files are
  deleted automatically after a month.
- The Lambda uses the `SyncSecret` (INSERT/DELETE on replica tables) — the same
  credential as the sync Lambda.
- The S3 Gateway Endpoint (`S3GatewayEndpoint`, created when `CreateVpcEndpoints=true`)
  means the Lambda reads from S3 without leaving the VPC.
- If you used AWS DMS for the initial load instead, you do not need this process.
