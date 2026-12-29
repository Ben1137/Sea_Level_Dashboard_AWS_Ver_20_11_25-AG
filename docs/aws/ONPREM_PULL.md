> **Superseded (29/12/2026).** Agreed with Sagi Diner, Ori and Omer: the cloud does not call the
> on-prem server; the server pushes files to an isolated S3 folder with an IAM user key —
> [S3_PUSH_INGEST.md](S3_PUSH_INGEST.md). The pull stays off (`ONPREM_PULL_ENABLED=false`); the code
> and the server endpoints remain as an alternative.

# Reverse API ("API הפוך") — AWS pulls new rows from the on-prem server

Agreed with Ori (network), Dec 2026: AWS reads the data from the on-prem server's API. Every minute a
Lambda in the dev/stg/prod VPC calls the server and loads the new `Monitors_info2` rows into Aurora.
The connection is opened **from AWS to the server**; nothing is installed on the server except the
new endpoint, and the geodesy network needs no new outbound rule.

```
AWS (Landing Zone)                                         Geodesy network
 EventBridge every minute ─► PullOnPremFunction (VPC)
                              │  GET /api/sync/monitors_info2?hours=3
                              │  header X-Sync-Token
                              └── TGW ─► LZ egress ─► internet ─► api.mapisealevel.gov.il:443 (85.155.88.90) ─► FUJITSU ─► PostgreSQL
                              ◄── CSV of raw rows ──────────────────────────────────────┘
                              ─► Aurora "Monitors_info2" (idempotent: rows already there are skipped)
```

- **Corrections:** every hour the whole `Calibration_Offsets` table (see below).
- **Windows:** every minute the last 3 hours; every 6 hours the last 14 days (the contractor fills
  gaps late); manual catch-up `{"since": "2026-12-02"}` (one request per day).
- **Idempotent:** the snapshot importer's staging table + `ON CONFLICT DO NOTHING` on
  (`Tab_TabularTag`, `Tab_DateTime`). Overlaps, retries and concurrent runs are safe.
- **Raw rows, not corrected values:** `/api/export` returns calibrated values; the replica needs the
  originals. Columns that exist only on-prem (legacy `Calibration_Offset`) are dropped.
- **Security:** the endpoint exists only where `SYNC_API_TOKEN` is set (the on-prem server), needs the
  token header, has a 15-day window limit, and is hidden from the API docs. Restrict the source IP on
  the geodesy firewall/router to the Landing Zone's egress address once Pantheon gives it — the app
  itself sees every client as the router (192.168.1.254), so `SYNC_API_ALLOWED_IPS` does not help there.
  **Standard ports only** (Ori, 23/12/2026): AWS calls `https://api.mapisealevel.gov.il` on 443, not
  30886/30887. The server opens a second, HTTPS-only listener that answers only `/api/sync/*` and
  `/api/health`; the dashboard stays on 30886 as before (section 3a).
- **Corrections stay on the server during the move (option A, decided Dec 2026).** The on-prem server
  has ~177,000 rows in `Calibration_Offsets` (22/12/2026). Every hour AWS copies the **whole table**
  (`GET /api/sync/calibration_offsets`) and replaces Aurora's copy in one transaction, so the AWS
  dashboard shows the same validated values as the server. An empty answer never wipes a non-empty
  table (`{"offsets": true, "force": true}` to allow it). The AWS calibration editor is read-only
  (`CALIBRATION_READONLY=true`: commit/revert answer 409; preview still works). **At cutover:** set
  `CALIBRATION_READONLY=false`, stop the offsets schedule, and AWS becomes the place for corrections.
- **Replaces** the S3 push design (`S3_PUSH_INGEST.md`), which stays in the repo unused.

Code: `backend/shared/sync_api.py` + routes in `backend/app.py` (server side),
`backend/lambdas/pull_onprem/main.py` (AWS side), `infra/template.yaml` (`PullTokenSecret`,
`PullOnPremFunction`, `PullLogGroup`, `PullErrorsAlarm`, security-group egress to `OnPremApiCidr:OnPremApiPort`,
`CalibrationReadOnly`), `backend/migrations/006_sync_offsets.sql` (sync role may replace `Calibration_Offsets`),
read-only guard in `backend/lambdas/calibration/main.py`, HTTPS listener `backend/shared/https_listener.py`.
Tests: `backend/tests/test_onprem_pull.py`, `test_https_listener.py`,
`test_calibration.py::test_readonly_blocks_commit_and_revert_but_not_preview`.

---

## Prerequisites

Landing Zone (Pantheon / Ori):
1. Egress from the dev VPC `10.26.24.0/24` to `85.155.88.90:443/TCP` (stg/prod VPCs later).
2. The Landing Zone's public egress IP (for the geodesy firewall rule).

Geodesy network (Ori):
3. DNS: `api.mapisealevel.gov.il  A  85.155.88.90`.
4. SSL certificate for `api.mapisealevel.gov.il` (Gov.il domains/certificates are handled by Ori).
5. Router: forward TCP 443 → FUJITSU:443 (restrict the source to the LZ egress IP when known).

Until then the function exists but its schedules are off (`ONPREM_PULL_ENABLED=false`).

## 1. Deploy (dev) — creates the token and the function, schedules off

Merge to `main`, then Actions → Deploy → `dev`. Outputs:
```powershell
$P = "miflas-dev"; $R = "il-central-1"; $env:AWS_PAGER = ""
aws cloudformation describe-stacks --stack-name sealevel-dev --profile $P --region $R `
  --query "Stacks[0].Outputs[?starts_with(OutputKey,'Pull')].[OutputKey,OutputValue]" --output table
```

## 2. Put the token on the server (do not paste it into chats or e-mails)

On Ben's PC — copies the token to the clipboard without printing it:
```powershell
$ARN = aws cloudformation describe-stacks --stack-name sealevel-dev --profile $P --region $R `
  --query "Stacks[0].Outputs[?OutputKey=='PullTokenSecretArn'].OutputValue" --output text
(aws secretsmanager get-secret-value --secret-id $ARN --profile $P --region $R --query SecretString --output text |
  ConvertFrom-Json).token | Set-Clipboard
```
On FUJITSU, in `backend\.env`, add a line `SYNC_API_TOKEN=` and paste after the `=`. When stg/prod also
pull, add their tokens comma-separated: `SYNC_API_TOKEN=<dev>,<stg>,<prod>`.

## 3. Update the server code (onprem-beta) and restart

The endpoint ships with the normal on-prem upgrade (`main` → `onprem-beta` PR, then the server
upgrade procedure in `claude/ONPREM_UPGRADE.md`). Files: `backend/app.py`, `backend/shared/sync_api.py`.
Restart the backend (the watchdog brings it back), then from any machine:
```powershell
$T = Read-Host "token"      # paste; not echoed to history
curl.exe -s -o NUL -w "%{http_code}`n" "http://85.155.88.90:30886/api/sync/monitors_info2?hours=1"            # 401
curl.exe -s -H "X-Sync-Token: $T" "http://85.155.88.90:30886/api/sync/monitors_info2?hours=1" | Select-Object -First 3
```
The second call prints the CSV header and the first rows. (30886 is the API; 30887 is the static
site server, which answers every unknown path with `index.html` and 200 — not a leak.)

## 3a. HTTPS on the server (port 443)

When Ori delivers the certificate for `api.mapisealevel.gov.il`:

1. Put it on FUJITSU in PEM form, e.g. `C:\certs\api.mapisealevel.gov.il.crt` (certificate +
   intermediate chain) and `...key` (private key). A `.pfx` is converted once:
   ```powershell
   $env:OPENSSL_CONF = ""          # Ben's PC: the PostgreSQL openssl.cnf path is missing
   openssl pkcs12 -in api.pfx -clcerts -nokeys -out api.mapisealevel.gov.il.crt
   openssl pkcs12 -in api.pfx -cacerts -nokeys -chain >> api.mapisealevel.gov.il.crt
   openssl pkcs12 -in api.pfx -nocerts -nodes -out api.mapisealevel.gov.il.key
   ```
   Keep the key out of the app folder and out of git.
2. `backend\.env`:
   ```
   SSL_CERTFILE=C:\certs\api.mapisealevel.gov.il.crt
   SSL_KEYFILE=C:\certs\api.mapisealevel.gov.il.key
   HTTPS_PORT=443
   ```
3. Windows firewall: `scripts\onprem\configure_firewall.ps1 -HttpsPort 443` (as Administrator).
4. Restart the backend (stop the process on 30886; the watchdog starts it again). The log shows
   `HTTPS on port 443 for /api/sync/,/api/health`. A broken certificate or busy port is logged and
   skipped; the dashboard on 30886 keeps running.
5. Check from outside the geodesy network (phone hotspot):
   ```powershell
   curl.exe -s https://api.mapisealevel.gov.il/api/health                                  # {"status":"ok",...}
   curl.exe -s -o NUL -w "%{http_code}`n" https://api.mapisealevel.gov.il/api/stations     # 404 (only sync is exposed)
   curl.exe -s -o NUL -w "%{http_code}`n" "https://api.mapisealevel.gov.il/api/sync/monitors_info2?hours=1"  # 401
   ```

**Temporary port 80 (only if Ori allows it before the certificate):** forward router 80 → FUJITSU:30886,
and set `ONPREM_API_URL=http://api.mapisealevel.gov.il`, `ONPREM_API_PORT=80`. The token then travels
unencrypted — switch to 443 as soon as the certificate arrives.

## 4. Turn the pull on

After the egress, DNS and certificate are in place (the defaults already point to
`https://api.mapisealevel.gov.il:443`; set the variables only to override them):
```powershell
gh variable set ONPREM_API_URL  --env dev --body "https://api.mapisealevel.gov.il"
gh variable set ONPREM_API_PORT --env dev --body "443"
gh variable set ONPREM_API_CIDR --env dev --body "85.155.88.90/32"
gh variable set ONPREM_PULL_ENABLED --env dev --body "true"
```
Deploy again. Logs: CloudWatch `/sealevel/dev/lambda/pull` → every minute
`{"pull": {"requests": 1, "staged": ..., "inserted": ...}}`. Errors raise `PullErrorsAlarm` (e-mail).

## 5. Catch up the gap since the snapshot

The snapshot ends 2026-12-02 20:06:
```powershell
$FN = aws cloudformation describe-stacks --stack-name sealevel-dev --profile $P --region $R `
  --query "Stacks[0].Outputs[?OutputKey=='PullOnPremFunctionName'].OutputValue" --output text
[IO.File]::WriteAllText("$env:TEMP\pull.json", '{"since":"2026-12-02"}')
aws lambda invoke --function-name $FN --profile $P --region $R --cli-binary-format raw-in-base64-out `
  --cli-read-timeout 920 --payload "file://$env:TEMP\pull.json" "$env:TEMP\pull-out.json" | Out-Null
Get-Content "$env:TEMP\pull-out.json"
```

Then copy the corrections once right away (the hourly schedule would do it within the hour):
```powershell
[IO.File]::WriteAllText("$env:TEMP\pull.json", '{"offsets":true}')
aws lambda invoke --function-name $FN --profile $P --region $R --cli-binary-format raw-in-base64-out `
  --cli-read-timeout 920 --payload "file://$env:TEMP\pull.json" "$env:TEMP\pull-out.json" | Out-Null
Get-Content "$env:TEMP\pull-out.json"      # {"offsets": {"table": "Calibration_Offsets", "before": 0, "after": 177124}}
```

## Troubleshooting

| Symptom in `/sealevel/<env>/lambda/pull` | Cause |
|---|---|
| `timed out` / `Connection refused` | LZ egress to 85.155.88.90:443 not open, router 443 not forwarded, or the server/watchdog is down |
| `Name or service not known` | DNS record `api.mapisealevel.gov.il` missing |
| `CERTIFICATE_VERIFY_FAILED` | server serves an incomplete chain (add the intermediate to the `.crt`), or a new inspection CA (add it to `backend/certs/`) |
| `on-prem API 404` | server runs old code, or `SYNC_API_TOKEN` missing in `.env` (restart after editing) |
| `on-prem API 401` | token mismatch between `.env` and `PullTokenSecret` |
| `on-prem API 400 ... longer than 15 days` | catch-up with `until` far away — the Lambda splits per day, so check the event |
| `on-prem returned 0 offsets but Aurora has N` | the server answered with an empty table (DB issue?) — check it; `force` only if the corrections really were all removed |
| commit/revert in the AWS editor → 409 | expected while `CALIBRATION_READONLY=true`: make corrections on the server |

## stg / prod

Same steps with `miflas-stg` / `miflas-prod`. Each environment generates its own token; append it to
`SYNC_API_TOKEN` on the server (comma-separated) and restart. Removing an environment's token cuts it off.

## Settings

| GitHub variable | Default | |
|---|---|---|
| `ONPREM_PULL_ENABLED` | `false` | schedules + alarm |
| `ONPREM_API_URL` | `https://api.mapisealevel.gov.il` | `http://api.mapisealevel.gov.il` only as a temporary port-80 step |
| `ONPREM_API_CIDR` | `85.155.88.90/32` | security-group egress |
| `ONPREM_API_PORT` | `443` | `80` only as a temporary step |
| `CALIBRATION_READONLY` | `true` | `false` at cutover (AWS becomes the place for corrections) |
