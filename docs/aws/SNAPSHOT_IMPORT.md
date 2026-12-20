# Snapshot Import — initial history load

Use this when you want to seed Aurora with years of on-prem history faster than the
1-minute sync can backfill it (7 days per run = weeks to reach 2020-01-01).

The `ImportSnapshotFunction` Lambda reads one gzipped CSV from
`s3://sealevel-snapshot-<env>-<account>/snapshot/` and COPYs it into Aurora.
It is **not scheduled** — invoke it manually, one file per call.
Rows that already exist (conflict on the unique index) are silently skipped;
NaN/Infinity rows that would violate the CHECK constraint are reported as
`rejected_nan`. Re-running the same file is safe.

---

## Prerequisites

- **FUJITSU on-prem server:** no AWS CLI by default.  
  Option A: install AWS CLI v2, run `aws sso login --profile miflas-dev`, then
  follow Steps 2–3 on the server.  
  Option B (simpler): copy the `.csv.gz` files to your laptop with SCP/USB and
  run Steps 2–3 from there.

- **On your laptop (or server if AWS CLI is installed):** AWS CLI v2,
  `aws sso login --profile miflas-dev` before the first upload.

---

## Step 1 — Export from on-prem

Open a PowerShell prompt **on the on-prem server** (or via Remote Desktop).

```powershell
# Fix the code page so psql outputs UTF-8 correctly
chcp 1255

# Connection settings — sl_aws_sync connects locally (no host flag needed)
$PGPASSWORD = "<password>"
$env:PGPASSWORD = $PGPASSWORD
$DB = "<dbname>"
$PSQL = "psql.exe"   # must be on PATH; adjust if needed: "C:\Program Files\PostgreSQL\16\bin\psql.exe"
```

### 1a. Export Locations (small — one file)

```powershell
& $PSQL -U sl_aws_sync -d $DB -p 5432 `
  -c "\copy ""Locations"" TO 'C:\export\Locations.csv' WITH (FORMAT csv, HEADER)"
```

### 1b. Export Monitors_info2 — split by month

One year is roughly 3 M rows; split by month to stay within the Lambda's 15-minute
processing window.

```powershell
New-Item -ItemType Directory -Force "C:\export\Monitors_info2" | Out-Null

$years  = 2020..2026
$months = 1..12

foreach ($y in $years) {
    foreach ($m in $months) {
        $start = "{0}-{1:D2}-01" -f $y, $m
        # First day of next month
        $next  = (Get-Date -Year $y -Month $m -Day 1).AddMonths(1)
        $end   = "{0}-{1:D2}-{2:D2}" -f $next.Year, $next.Month, $next.Day

        $file = "C:\export\Monitors_info2\{0}_{1:D2}.csv" -f $y, $m
        Write-Host "Exporting $file ..."

        & $PSQL -U sl_aws_sync -d $DB -p 5432 -c `
          "\copy (SELECT * FROM ""Monitors_info2"" WHERE ""Tab_DateTime"" >= '$start' AND ""Tab_DateTime"" < '$end') TO '$file' WITH (FORMAT csv, HEADER)"
    }
}
```

### 1c. Compress with PowerShell GZipStream (no gzip.exe needed)

```powershell
function Compress-GzipFile {
    param([string]$Source, [string]$Destination)
    $src = [System.IO.File]::OpenRead($Source)
    $dst = [System.IO.File]::Create($Destination)
    $gz  = New-Object System.IO.Compression.GZipStream($dst,
               [System.IO.Compression.CompressionMode]::Compress)
    $src.CopyTo($gz)
    $gz.Close(); $dst.Close(); $src.Close()
}

# Locations
Compress-GzipFile "C:\export\Locations.csv" "C:\export\Locations.csv.gz"
Remove-Item "C:\export\Locations.csv"

# Monitors_info2 chunks
Get-ChildItem "C:\export\Monitors_info2\*.csv" | ForEach-Object {
    $gz = $_.FullName + ".gz"
    Compress-GzipFile $_.FullName $gz
    Remove-Item $_.FullName
    Write-Host "compressed $gz"
}
```

---

## Step 2 — Upload to S3

Run from your laptop (or the server if AWS CLI v2 is installed).

```powershell
$AWSP   = "miflas-dev"      # $PROFILE is a PowerShell built-in — use $AWSP
$REGION = "il-central-1"

# Get the bucket name from the CloudFormation stack outputs
$STACK  = "sealevel-dev"    # stack name as written in deploy.yml (inputs.env = dev → "sealevel-dev")
$BUCKET = aws cloudformation describe-stacks `
              --stack-name $STACK --region $REGION --profile $AWSP `
              --query "Stacks[0].Outputs[?OutputKey=='SnapshotBucketName'].OutputValue" `
              --output text

Write-Host "Bucket: $BUCKET"

# Locations
aws s3 cp "C:\export\Locations.csv.gz" `
    "s3://$BUCKET/snapshot/Locations/Locations.csv.gz" `
    --profile $AWSP --region $REGION

# Monitors_info2 chunks
Get-ChildItem "C:\export\Monitors_info2\*.csv.gz" | ForEach-Object {
    aws s3 cp $_.FullName `
        "s3://$BUCKET/snapshot/Monitors_info2/$($_.Name)" `
        --profile $AWSP --region $REGION
}
```

Verify:
```powershell
aws s3 ls "s3://$BUCKET/snapshot/" --recursive --profile $AWSP --region $REGION
```

---

## Step 3 — Invoke the import Lambda

```powershell
# Function name from stack outputs
$FUNC = aws cloudformation describe-stacks `
            --stack-name $STACK --region $REGION --profile $AWSP `
            --query "Stacks[0].Outputs[?OutputKey=='ImportSnapshotFunctionName'].OutputValue" `
            --output text

Write-Host "Function: $FUNC"
```

**Import Locations first:**

```powershell
aws lambda invoke `
    --function-name $FUNC `
    --region $REGION --profile $AWSP `
    --cli-binary-format raw-in-base64-out `
    --cli-read-timeout 920 `
    --payload '{"key": "snapshot/Locations/Locations.csv.gz"}' `
    out.json
Get-Content out.json
```

**Then import Monitors_info2 chunks** (run sequentially — `ReservedConcurrentExecutions: 1`):

```powershell
$keys = aws s3 ls "s3://$BUCKET/snapshot/Monitors_info2/" `
            --profile $AWSP --region $REGION `
        | Select-String "\.csv\.gz$" `
        | ForEach-Object { "snapshot/Monitors_info2/" + ($_ -split "\s+")[-1] }

foreach ($key in ($keys | Sort-Object)) {
    Write-Host "Importing $key ..."
    $pl = '{"key": "' + $key + '"}'
    aws lambda invoke `
        --function-name $FUNC `
        --region $REGION --profile $AWSP `
        --cli-binary-format raw-in-base64-out `
        --cli-read-timeout 920 `
        --payload $pl `
        out.json
    Get-Content out.json
    Write-Host ""
}
```

Each successful response:
```json
{"key": "snapshot/Monitors_info2/2020_01.csv.gz", "table": "Monitors_info2",
 "staged": 876543, "inserted": 876543, "skipped": 0, "rejected_nan": 0}
```

Re-running the same file: `skipped` will equal `staged - rejected_nan`, `inserted` will be 0.

---

## Step 4 — Verify

Connect via the Aurora Query Editor (AWS console → RDS → Query Editor) or a bastion:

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
- The Lambda uses `SyncSecret` (INSERT/DELETE on replica tables).
- The S3 Gateway Endpoint (`S3GatewayEndpoint`, created when `CreateVpcEndpoints=true`)
  means the Lambda reads from S3 without leaving the VPC.
- If you used AWS DMS for the initial load instead, you do not need this process.

---

## After the import: keep the data current

The snapshot stops at the export time. The on-prem server then pushes new rows every minute
over HTTPS (no VPN needed) - and fills the gap since the export once with
`push_to_s3.py --since <export date>`. See [S3_PUSH_INGEST.md](S3_PUSH_INGEST.md).
