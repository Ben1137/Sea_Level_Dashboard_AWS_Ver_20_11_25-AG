# S3 push ingest — on-prem → AWS over HTTPS (port 443)

> **Not used (Dec 2026).** The agreed design is the reverse API: AWS pulls from the on-prem API —
> see [ONPREM_PULL.md](ONPREM_PULL.md). This push path stays in the repo as an alternative; its Roles
> Anywhere resources are only created when `INGEST_CA_PARAMETER` is set.

The on-prem server (FUJITSU, geodesy network) has no network path to AWS. Instead of AWS
pulling from it, the server **pushes**: every minute it uploads a small gzipped CSV of recent
`Monitors_info2` rows to an S3 bucket over HTTPS (443, outbound only). Each upload triggers a
Lambda that loads the file into Aurora. Approved by the network team (Ori), Dec 2026.

```
FUJITSU (PostgreSQL)                          AWS il-central-1 (Miflas-<env>)
 push_to_s3.py, every minute   --HTTPS 443-->  S3 sealevel-ingest-<env>-<account>/incoming/...
   - last 3 h every run                            | ObjectCreated (prefix incoming/, suffix .csv.gz)
   - last 14 days every 6 h                        v
   - IAM Roles Anywhere cert                     IngestFunction (VPC) --> Aurora "Monitors_info2"
     (no AWS keys on the server)                   idempotent: rows already there are skipped
```

- **Idempotent.** The load uses the snapshot importer's staging table + `ON CONFLICT DO NOTHING`
  on (`Tab_TabularTag`, `Tab_DateTime`). Overlapping windows, retries and re-runs are safe.
- **No cursor.** Each run re-sends a time window, so rows the contractor fills in late (up to
  14 days back) still arrive. Longer gaps: `--since DATE`.
- **Least privilege.** The server's certificate can only `s3:PutObject` under `incoming/`, only
  from the allowed IP, only over TLS. Files expire after 7 days.
- **Cost:** under $1/month (≈ 45,000 small PUTs + Lambda runs).
- The old pull sync (`SyncFunction`, port 30888) stays off: `SYNC_ENABLED=false`.

Code: `scripts/onprem/s3_push/` (agent), `backend/lambdas/ingest_s3/` (Lambda),
`infra/template.yaml` (IngestBucket, IngestFunction, IngestTrustAnchor/Profile/UploaderRole,
IngestErrorsAlarm, IngestStaleAlarm). Tests: `backend/tests/test_ingest_s3.py`,
`backend/tests/test_s3_push_agent.py`.

---

## 0. Before you start (FUJITSU, 2 minutes)

```powershell
Test-NetConnection s3.il-central-1.amazonaws.com -Port 443          # TcpTestSucceeded : True
Test-NetConnection rolesanywhere.il-central-1.amazonaws.com -Port 443
Invoke-RestMethod https://checkip.amazonaws.com                     # the server's OUTBOUND public IP
```
If a test fails, the geodesy network firewall blocks it: ask for outbound 443 to
`*.il-central-1.amazonaws.com`. Note the outbound IP for step 3 (it may differ from the
inbound 85.155.88.90).

## 1. Certificates (once, on Ben's PC — not on the server)

A private CA of our own (free) signs one client certificate for FUJITSU. This is **not** the
website SSL certificate and has nothing to do with the domain.

Use OpenSSL 3 (Git for Windows: `C:\Program Files\Git\usr\bin\openssl.exe`). In a folder
that stays on your PC, e.g. `C:\Users\<you>\sealevel-ca`:

```powershell
$o = "C:\Program Files\Git\usr\bin\openssl.exe"
# CA, 10 years. ca.key never leaves this PC.
& $o req -x509 -newkey rsa:4096 -sha256 -days 3650 -nodes -keyout ca.key -out ca.pem `
  -subj "/CN=MAPI Sea Level Ingest CA" `
  -addext "basicConstraints=critical,CA:TRUE" -addext "keyUsage=critical,keyCertSign,cRLSign"

# FUJITSU client certificate, 2 years. CN must match IngestClientCommonName (default fujitsu-sealevel).
Set-Content client.ext "basicConstraints=critical,CA:FALSE`nkeyUsage=critical,digitalSignature`nextendedKeyUsage=clientAuth"
& $o req -newkey rsa:2048 -nodes -keyout fujitsu.key -out fujitsu.csr -subj "/CN=fujitsu-sealevel"
& $o x509 -req -in fujitsu.csr -CA ca.pem -CAkey ca.key -CAcreateserial -out fujitsu.pem -days 730 -sha256 -extfile client.ext
& $o verify -CAfile ca.pem fujitsu.pem                                # fujitsu.pem: OK
```
Keep `ca.key` safe (password manager / encrypted drive). FUJITSU gets only `fujitsu.pem` and
`fujitsu.key`.

## 2. Put the CA certificate in each account (SSM Parameter Store)

The CA certificate is public information; it is stored in SSM so the template can read it.

```powershell
foreach ($p in "miflas-dev","miflas-stg") {
  aws ssm put-parameter --name /sealevel/ingest/ca-cert --type String --value file://ca.pem `
    --profile $p --region il-central-1
}
```
(`file://` is required: a value that starts with `-----BEGIN` would be read as a CLI option.)

## 3. GitHub environment variables (dev, then stg)

| Variable | Value |
|---|---|
| `INGEST_CA_PARAMETER` | `/sealevel/ingest/ca-cert` |
| `INGEST_ALLOWED_CIDRS` | the outbound IP from step 0, e.g. `85.155.88.90/32` |
| `INGEST_ALARM_ENABLED` | `false` for now (step 8 turns it on) |
| `INGEST_CLIENT_CN` | only if the certificate CN is not `fujitsu-sealevel` |

```powershell
$repo = "Ben1137/Sea_Level_Dashboard_AWS_Ver_20_11_25-AG"
gh variable set INGEST_CA_PARAMETER  --env dev --repo $repo --body "/sealevel/ingest/ca-cert"
gh variable set INGEST_ALLOWED_CIDRS --env dev --repo $repo --body "<outbound-ip>/32"
gh variable set INGEST_ALARM_ENABLED --env dev --repo $repo --body "false"
```
Without `INGEST_CA_PARAMETER` the deploy still creates the bucket and the function, just not
the Roles Anywhere resources — so the first dev deploy does not have to wait for this step.

## 4. Deploy, then read the outputs

Actions → Deploy → `dev`. Then:
```powershell
aws cloudformation describe-stacks --stack-name sealevel-dev --profile miflas-dev --region il-central-1 `
  --query "Stacks[0].Outputs[?starts_with(OutputKey,'Ingest')].[OutputKey,OutputValue]" --output text
```
You need `IngestBucketName`, `IngestTrustAnchorArn`, `IngestProfileArn`, `IngestRoleArn`.

## 5. Install on FUJITSU

1. Copy `scripts\onprem\s3_push\` from the `onprem-beta` checkout to `C:\SeaLevel\s3_push`.
2. Python environment:
   ```powershell
   cd C:\SeaLevel\s3_push
   python -m venv venv
   venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
3. Download the IAM Roles Anywhere **credential helper** for Windows (`aws_signing_helper.exe`)
   from the AWS documentation page "Get temporary security credentials from IAM Roles Anywhere"
   (docs.aws.amazon.com/rolesanywhere) into `C:\SeaLevel\s3_push\`.
4. Certificate files, readable only by `slg`, SYSTEM and Administrators:
   ```powershell
   mkdir C:\SeaLevel\s3_push\certs
   # copy fujitsu.pem and fujitsu.key here, then:
   icacls C:\SeaLevel\s3_push\certs /inheritance:r /grant:r slg:F SYSTEM:F Administrators:F
   ```
5. AWS profile for the user that runs the task (`slg`): `C:\Users\slg\.aws\config`
   ```ini
   [profile sealevel-ingest-dev]
   region = il-central-1
   credential_process = "C:\SeaLevel\s3_push\aws_signing_helper.exe" credential-process --certificate C:\SeaLevel\s3_push\certs\fujitsu.pem --private-key C:\SeaLevel\s3_push\certs\fujitsu.key --trust-anchor-arn <IngestTrustAnchorArn> --profile-arn <IngestProfileArn> --role-arn <IngestRoleArn>
   ```
   Check: `venv\Scripts\python.exe -c "import boto3; print(boto3.Session(profile_name='sealevel-ingest-dev').client('sts').get_caller_identity()['Arn'])"`
   → an `assumed-role/...IngestUploaderRole...` ARN.
6. `copy config.ini.example config.ini`, fill `[postgresql]` (read-only login, e.g.
   `sl_aws_sync`) and `bucket =` from step 4. Then:
   ```powershell
   venv\Scripts\python.exe push_to_s3.py --dry-run     # sizes only, nothing uploaded
   venv\Scripts\python.exe push_to_s3.py               # one real run
   ```
   In CloudWatch, log group `/sealevel/dev/lambda/ingest`: `{"ingest": {"files": 1, "inserted": ...}}`.

## 6. Catch up after the snapshot

The snapshot export ends on 02/12/2026 20:06. After the snapshot import
(`docs/aws/SNAPSHOT_IMPORT.md`), fill the gap once:
```powershell
venv\Scripts\python.exe push_to_s3.py --since 2026-12-02
```
One file per day; rows already loaded are skipped.

## 7. Schedule it

```bat
schtasks /Create /TN "SeaLevel S3 Push" /SC MINUTE /MO 1 /RU slg /RP * ^
  /TR "\"C:\SeaLevel\s3_push\run_push.bat\""
```
Task Scheduler → the task → *Settings*: **If the task is already running → Do not start a new
instance**. Logs: `s3_push.log` (full, rotating 10 MB × 5) and `logs\run_push.log` (warnings
and errors only).

## 8. Turn on the freshness alarm

`gh variable set INGEST_ALARM_ENABLED --env dev --repo $repo --body "true"`, deploy again. You
get an e-mail when no file arrived for 15 minutes (push stopped, server/network down, or no new
station data) and another when it recovers.

## stg / prod

Same steps with `miflas-stg` / `miflas-prod`. One agent can feed several environments: add a
`[target stg]` section and a `sealevel-ingest-stg` profile (same certificate, that account's
ARNs). Once AWS is live, close the old port forwarding 30888 on the server.

## Rotation

- Client certificate (2 years): issue a new `fujitsu.pem`/`.key` from the same CA, replace the
  files on the server. Nothing changes in AWS.
- CA (10 years): new `ca.pem` → update the SSM parameter (step 2) → deploy → new client certs.

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| `AccessDenied` on PutObject | Outbound IP not in `INGEST_ALLOWED_CIDRS`, or the certificate CN ≠ `IngestClientCommonName` |
| signing helper: `AccessDeniedException` / untrusted | `fujitsu.pem` not signed by the CA in SSM, or missing `digitalSignature` / `CA:FALSE` extensions |
| Upload OK, no Lambda run | Key not under `incoming/` or not ending `.csv.gz` |
| Lambda times out reading the secret | No route from the subnets to the Transit Gateway (central endpoints unreachable) |
| `rejected_nan` > 0 | NaN/Infinity values on-prem; skipped by design (same rule as the snapshot) |
