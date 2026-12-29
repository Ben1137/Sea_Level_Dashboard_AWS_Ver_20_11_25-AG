# S3 push ingest — on-prem → AWS (the agreed design, 29/12/2026)

**Decision.** Sagi Diner (option A), with Ori and Omer: the cloud does **not** call the on-prem
server. The server (FUJITSU) **pushes** files to an isolated S3 folder over the internet (HTTPS 443),
with a dedicated IAM user whose key stays on the server. Each file goes through SQS to a Lambda
that loads it into Aurora. There is no network connection between the server and any MAPI or
cloud network. The reverse API (AWS pulling from the server, [ONPREM_PULL.md](ONPREM_PULL.md)) is
superseded and stays off (`ONPREM_PULL_ENABLED=false`).

```
FUJITSU (PostgreSQL)                              AWS il-central-1 (Miflas-<env>)
 push_to_s3.py, every minute  --HTTPS 443-->  S3 sealevel-ingest-<env>-<account>/incoming/Monitors_info2/<file>.csv.gz
   - last 3 h every run                              | ObjectCreated (prefix incoming/, suffix .csv.gz)
   - last 14 days every 6 h                          v
   - IAM user key (this folder only,             SQS IngestQueue --(5 failures)--> IngestDeadLetterQueue (alarm)
     only from 85.155.88.90)                         v
                                                 IngestFunction (VPC) --> Aurora "Monitors_info2"
                                                   idempotent: rows already there are skipped
```

- **Isolated.** The bucket is private: public access blocked, TLS only, and uploads allowed only from
  85.155.88.90 (bucket policy, `INGEST_ALLOWED_CIDRS`). The IAM user may list, read, write and delete
  **only** directly in `incoming/Monitors_info2/` (no subfolders), and only from 85.155.88.90.
  Files expire after 7 days.
- **Idempotent.** The loader uses the snapshot importer's staging table + `ON CONFLICT DO NOTHING`
  on (`Tab_TabularTag`, `Tab_DateTime`), so overlapping windows, retries and re-runs are safe.
- **No cursor.** Each run re-sends a time window, so rows filled in late (up to 14 days back) still
  arrive. Longer gaps: `--since DATE`.
- **Retries.** A file that fails to load is retried. After 5 failures its message goes to the
  dead-letter queue and `IngestDeadLetterAlarm` mails the admins. Other files in the batch are not
  affected (partial batch response).
- **Cost:** under $1/month (≈ 45,000 small PUTs + SQS + Lambda runs).
- Not used: the old DB pull (`SYNC_ENABLED=false`), the reverse API, and the Roles Anywhere
  resources (created only when `INGEST_CA_PARAMETER` is set; an alternative to the IAM key).

Code: `scripts/onprem/s3_push/` (agent), `backend/lambdas/ingest_s3/` (Lambda),
`infra/template.yaml` (IngestBucket, IngestQueue, IngestDeadLetterQueue, IngestFunction, alarms),
`infra/iam/ingest-uploader-<env>.json` (the IAM user policies). Tests: `backend/tests/test_ingest_s3.py`,
`backend/tests/test_s3_push_agent.py`.

---

## 1. IAM user per environment (MAPI cloud team — Ori)

IAM users belong to one account, and each environment has its own account and bucket, so there is
**one IAM user per environment**: dev and stg now, prod later. The policies are in
`infra/iam/ingest-uploader-<env>.json`. They follow Sagi's template (list / read / write / delete in
one folder, subfolders denied), with an added condition that the requests come from 85.155.88.90.

Check the syntax before sending (Ben's PC):
```powershell
foreach ($e in "dev","stg") {
  "== $e =="
  aws accessanalyzer validate-policy --policy-type IDENTITY_POLICY `
    --policy-document file://infra/iam/ingest-uploader-$e.json `
    --profile miflas-$e --region il-central-1 --query "findings[].[findingType,issueCode,findingDetails]" --output table
}
```
No rows = no errors, warnings or suggestions.

Ori creates the user in each account, attaches the policy and creates an access key. The key and
secret go **only** to the server (step 3), never into e-mail threads, chats or the repo.

## 2. Deploy (dev, then stg)

The deploy creates the bucket (already there since the first deploy), the queue, the dead-letter
queue and the trigger. `INGEST_ALLOWED_CIDRS` is already `85.155.88.90/32` in dev and stg.
Actions → Deploy → `dev`, then `stg`. Outputs:
```powershell
aws cloudformation describe-stacks --stack-name sealevel-dev --profile miflas-dev --region il-central-1 `
  --query "Stacks[0].Outputs[?starts_with(OutputKey,'Ingest')].[OutputKey,OutputValue]" --output table
```

## 3. Install on FUJITSU

1. Copy `scripts\onprem\s3_push\` from the `onprem-beta` checkout to `C:\SeaLevel\s3_push`.
2. Python environment:
   ```powershell
   cd C:\SeaLevel\s3_push
   python -m venv venv
   venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
3. The keys, as the user that runs the task (`slg`), one profile per environment. Paste the values
   when asked; they are stored in `C:\Users\slg\.aws\credentials`, readable by that user only:
   ```powershell
   aws configure --profile sealevel-ingest-dev     # Access key, Secret, region il-central-1, output json
   aws configure --profile sealevel-ingest-stg
   ```
   (No AWS CLI on the server? Create the file by hand: `[sealevel-ingest-dev]` with
   `aws_access_key_id`, `aws_secret_access_key`, `region = il-central-1`.)
   Check: `venv\Scripts\python.exe -c "import boto3; print(boto3.Session(profile_name='sealevel-ingest-dev').client('sts').get_caller_identity()['Arn'])"`
   prints the IAM user's ARN.
4. `copy config.ini.example config.ini`. Fill `[postgresql]` with the read-only login (e.g.
   `sl_aws_sync`) and enable `[target dev]` and `[target stg]` (bucket names as in the example).
   Then:
   ```powershell
   venv\Scripts\python.exe push_to_s3.py --dry-run     # sizes only, nothing uploaded
   venv\Scripts\python.exe push_to_s3.py               # one real run
   ```
   CloudWatch log group `/sealevel/<env>/lambda/ingest`: `{"ingest": {"files": 1, "inserted": ...}}`.

## 4. Catch up after the snapshot

The snapshot ends on 02/12/2026 20:06. Fill the gap once (both enabled targets):
```powershell
venv\Scripts\python.exe push_to_s3.py --since 2026-12-02
```
One file per day; rows already loaded are skipped.

## 5. Schedule it

```bat
schtasks /Create /TN "SeaLevel S3 Push" /SC MINUTE /MO 1 /RU slg /RP * ^
  /TR "\"C:\SeaLevel\s3_push\run_push.bat\""
```
Task Scheduler → the task → *Settings*: **If the task is already running → Do not start a new
instance**. Logs: `s3_push.log` (full, rotating 10 MB × 5) and `logs\run_push.log` (warnings
and errors only).

## 6. Turn on the freshness alarm

`gh variable set INGEST_ALARM_ENABLED --env dev --repo $repo --body "true"` (and stg), deploy again.
You get an e-mail when no file arrived for 15 minutes (push stopped, server/network down, or no new
station data) and another when it recovers.

## Access to the sites (until the penetration test)

Until the PT approves public access, dev and stg are reachable **only from the MAPI network** (and
the VDI). The ingest works regardless: the server writes to S3, nothing reaches into the sites.
```powershell
python scripts\lz_waf_rules.py <env> --apply --private   # site behind the LZ allow-list, API rule kept
python scripts\lz_waf_rules.py <env> --apply             # after the PT: public again
```
See [LZ_WAF_RULES.md](LZ_WAF_RULES.md).

## Key rotation

Ori creates a second access key for the user → update the profile on FUJITSU (`aws configure
--profile ...`) → check one run → Ori deletes the old key. Suggested: once a year, and at once if the
key may have been exposed.

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| `AccessDenied` on PutObject | Outbound IP is not 85.155.88.90 (bucket policy / IAM condition), or the key is under a subfolder (denied) |
| `InvalidAccessKeyId` / `SignatureDoesNotMatch` | Wrong or rotated key in the profile |
| Upload OK, no Lambda run | Key not under `incoming/` or not ending `.csv.gz`; check `IngestQueue` (messages waiting?) |
| Message in the dead-letter queue | The file failed 5 times: see `/sealevel/<env>/lambda/ingest` for the error |
| Lambda times out reading the secret | No route from the subnets to the Transit Gateway (central endpoints unreachable) |
| `rejected_nan` > 0 | NaN/Infinity values on-prem; skipped by design (same rule as the snapshot) |
