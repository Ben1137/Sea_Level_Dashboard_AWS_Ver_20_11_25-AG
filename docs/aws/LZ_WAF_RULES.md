# Landing Zone WAF — our account rules (public site + API via CloudFront)

**Status:** applied in dev and stg on 24/12/2026; tested from outside the organisation network
(laptop, phone on cellular) and from the VDI. Site, data and IMS warnings work. Ori (MAPI network)
confirmed the Digital agency lets account owners build their own WAF rules.

## Why

The Landing Zone's Firewall Manager attaches its own web ACL to every CloudFront distribution and
API Gateway stage in our accounts and replaces ours. Each ACL has three layers, evaluated in order:

| Layer | Contents | Owner |
|---|---|---|
| PRE | central protections: IP reputation, rate limit, Common, Admin, KnownBadInputs, AnonymousIpList | LZ — do not touch |
| middle | **account rules** | **us** |
| POST | central allow-list `lz_allow_ipv4/ipv6_*` → anything not listed is blocked | LZ — do not touch |

Without our rules: the site is blocked from outside (CloudFront allow-list), and from the VDI the page
loads but every `/api/*` call gets 403 (API Gateway allow-list).

An **Allow** in the middle layer ends the evaluation, so the request skips the allow-list but has
already passed every PRE rule.

## The two rules (`scripts/lz_waf_rules.py`)

| ACL | Rule | Match | Effect |
|---|---|---|---|
| CloudFront (`us-east-1`, scope CLOUDFRONT) | `sealevel-public-site` | every path (`/`) | public site from any network |
| API Gateway (`il-central-1`, scope REGIONAL) | `sealevel-via-cloudfront` | header `x-origin-verify` = our secret | API open to the site only |

CloudFront adds `x-origin-verify` to every request it forwards (`OriginCustomHeaders` in
`infra/template.yaml`, value `OriginVerifyToken`). The script copies the match from the
`only-via-cloudfront` rule of our own, now detached, web ACL `sealevel-api-<env>` — the secret never
leaves AWS. A direct call to the execute-api URL has no header and still meets the central allow-list,
which restores the "only via CloudFront" protection we lost when FMS replaced our WAF.

Priority 20000000 keeps a Shield auto-mitigation rule group (10000000), when present, before ours.

## Organisation network only (until the penetration test)

On 29/12/2026 Ben and Omer asked to close dev and stg to the outside until the PT approves them:
`python scripts\lz_waf_rules.py <env> --apply --private` removes `sealevel-public-site` (the central
allow-list decides again who sees the site: the MAPI network / VDI) and keeps
`sealevel-via-cloudfront`, without which the site loads empty even from the MAPI network. After the
PT, `--apply` without `--private` opens it again. The S3 ingest does not depend on this.

## Run (Ben's PC, after `aws sso login --profile miflas-<env>`)

```powershell
python scripts\lz_waf_rules.py <env>            # dry run: current and planned rules, changes nothing
python scripts\lz_waf_rules.py <env> --apply    # backup to %TEMP%\lz-waf-backup-<env>-*.json, then update
python scripts\lz_waf_rules.py <env> --revert   # removes our two rules
```

Needs `wafv2:UpdateWebACL` (the `MPS-Admin` SSO role has it). Re-running `--apply` is safe: it
replaces our two rules and keeps every other rule.

**When to run:** once per environment after its first deploy (the deploy cannot change the LZ ACLs,
they are not in our stack), and again if Firewall Manager ever recreates the ACL (new name in the dry
run, our rules missing from `now (ours)`). prod: after the first prod deploy.

## Check

```powershell
python scripts\lz_waf_rules.py dev     # "now (ours)" lists sealevel-public-site / sealevel-via-cloudfront
```
Browser: the site from a phone on cellular; DevTools → Network → `/api/...` → 200 (404 on
`/api/data/batch` only means no data in the chosen range).
