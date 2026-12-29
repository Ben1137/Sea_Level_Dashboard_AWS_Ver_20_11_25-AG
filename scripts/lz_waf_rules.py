"""Add our own rules to the Landing Zone (Firewall Manager) web ACLs of one environment.

Why: the LZ web ACLs end with a central allow-list (POST layer: lz_allow_*), so only listed IPs get in.
Firewall Manager lets the account add rules in the middle layer, after the central protections (PRE:
IP reputation, rate limit, Common, bad inputs, anonymous IPs ...) and before the allow-list. An Allow
there ends the evaluation, so the request skips the allow-list but still went through every PRE rule.

  CloudFront ACL  -> rule "sealevel-public-site": Allow everything that passed PRE   (public site)
  API GW ACL      -> rule "sealevel-via-cloudfront": Allow only requests carrying our secret
                     x-origin-verify header, which CloudFront adds to every request it forwards.
                     The match is copied from the "only-via-cloudfront" rule of our own (detached)
                     web ACL sealevel-api-<env>, so the secret never leaves AWS. Direct calls to the
                     execute-api URL have no header and still meet the central allow-list.

Usage (Ben's PC, after `aws sso login --profile miflas-<env>`):
  python lz_waf_rules.py dev              # dry run: shows what would change, changes nothing
  python lz_waf_rules.py dev --apply      # adds / refreshes the two rules (backup saved first)
  python lz_waf_rules.py dev --revert     # removes the two rules again
  python lz_waf_rules.py dev --apply --private
                                          # organisation network only: no public-site rule (the central
                                          # allow-list decides who sees the site), API rule kept so the
                                          # site works from the MAPI network / VDI
"""
import argparse
import copy
import json
import os
import subprocess
import sys
import tempfile
import time

RULE_SITE = "sealevel-public-site"
RULE_API = "sealevel-via-cloudfront"
OURS = {RULE_SITE, RULE_API}
PRIORITY = {RULE_SITE: 20000000, RULE_API: 20000000}   # after any Shield auto-mitigation rule (10000000)
UPDATE_FIELDS = ["Name", "Id", "DefaultAction", "Description", "Rules", "VisibilityConfig",
                 "DataProtectionConfig", "CustomResponseBodies", "CaptchaConfig", "ChallengeConfig",
                 "TokenDomains", "AssociationConfig", "OnSourceDDoSProtectionConfig", "ApplicationConfig"]


def aws(profile, region, *args, input_json=None):
    cmd = ["aws", *args, "--profile", profile, "--region", region, "--output", "json"]
    path = None
    if input_json is not None:
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(input_json, f)
        cmd += ["--cli-input-json", "file://" + path]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           env={**os.environ, "AWS_PAGER": ""})
    finally:
        if path:
            os.unlink(path)
    if r.returncode != 0:
        sys.exit(f"aws {' '.join(args[:2])} failed:\n{r.stderr.strip()}")
    return json.loads(r.stdout) if r.stdout.strip() else {}


def find_acl(profile, scope, region, managed):
    acls = aws(profile, region, "wafv2", "list-web-acls", "--scope", scope)["WebACLs"]
    for a in acls:
        got = aws(profile, region, "wafv2", "get-web-acl", "--scope", scope,
                  "--name", a["Name"], "--id", a["Id"])
        if bool(got["WebACL"].get("ManagedByFirewallManager")) == managed:
            if managed or a["Name"].startswith("sealevel-api-"):
                return got
    return None


def site_rule():
    return {
        "Name": RULE_SITE, "Priority": PRIORITY[RULE_SITE], "Action": {"Allow": {}},
        # every path starts with "/" -> matches every request that reached this point
        "Statement": {"ByteMatchStatement": {
            "FieldToMatch": {"UriPath": {}}, "PositionalConstraint": "STARTS_WITH",
            "SearchString": "Lw==",   # base64 of "/" (the CLI reads blobs in JSON as base64)
            "TextTransformations": [{"Priority": 0, "Type": "NONE"}]}},
        "VisibilityConfig": {"SampledRequestsEnabled": True, "CloudWatchMetricsEnabled": True,
                             "MetricName": RULE_SITE.replace("-", "_")},
    }


def header_match(own_acl):
    """The x-origin-verify ByteMatch of our own ACL's only-via-cloudfront rule (Allow or NOT+Block)."""
    for r in own_acl["WebACL"]["Rules"]:
        if r["Name"] != "only-via-cloudfront":
            continue
        st = r["Statement"]
        if "NotStatement" in st:
            st = st["NotStatement"]["Statement"]
        if "ByteMatchStatement" in st and \
                st["ByteMatchStatement"]["FieldToMatch"].get("SingleHeader", {}).get("Name") == "x-origin-verify":
            return copy.deepcopy(st)
    sys.exit("only-via-cloudfront rule with the x-origin-verify header not found in " + own_acl["WebACL"]["Name"])


def api_rule(match):
    return {
        "Name": RULE_API, "Priority": PRIORITY[RULE_API], "Action": {"Allow": {}},
        "Statement": match,
        "VisibilityConfig": {"SampledRequestsEnabled": True, "CloudWatchMetricsEnabled": True,
                             "MetricName": RULE_API.replace("-", "_")},
    }


def update(profile, scope, region, got, new_rules, label):
    acl = got["WebACL"]
    # empty optional fields (e.g. Description "") are rejected by the API -> leave them out
    body = {k: copy.deepcopy(acl[k]) for k in UPDATE_FIELDS
            if k in acl and acl[k] not in ("", None, [], {})}
    body["Rules"] = new_rules
    body["Scope"] = scope
    body["LockToken"] = got["LockToken"]
    aws(profile, region, "wafv2", "update-web-acl", input_json=body)
    print(f"  updated {label}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("env", choices=["dev", "stg", "prod"])
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--apply", action="store_true")
    g.add_argument("--revert", action="store_true")
    ap.add_argument("--private", action="store_true",
                    help="with --apply: keep the site behind the LZ allow-list (MAPI network only)")
    a = ap.parse_args()
    if a.private and not a.apply:
        print("(--private: showing the plan for --apply --private)")
    profile = f"miflas-{a.env}"

    cf = find_acl(profile, "CLOUDFRONT", "us-east-1", managed=True)
    api = find_acl(profile, "REGIONAL", "il-central-1", managed=True)
    own_api = find_acl(profile, "REGIONAL", "il-central-1", managed=False)
    if not cf or not api:
        sys.exit("Firewall Manager web ACLs not found - logged in to the right account?")

    plan = []
    for label, got, scope, region, ours in [
        ("CloudFront " + cf["WebACL"]["Name"], cf, "CLOUDFRONT", "us-east-1",
         None if a.private else site_rule()),
        ("API GW " + api["WebACL"]["Name"], api, "REGIONAL", "il-central-1",
         None if a.revert else api_rule(header_match(own_api) if own_api else sys.exit("sealevel-api-* ACL not found"))),
    ]:
        keep = [r for r in got["WebACL"]["Rules"] if r["Name"] not in OURS]
        rules = keep if (a.revert or ours is None) else keep + [ours]
        plan.append((label, got, scope, region, rules))
        print(f"\n{label}")
        print("  PRE  (central): " + ", ".join(x["Name"].split("-", 1)[1].rsplit("-", 1)[0]
                                              for x in got["WebACL"].get("PreProcessFirewallManagerRuleGroups", [])))
        print("  now  (ours):    " + (", ".join(f"{r['Name']}[{r['Priority']}]" for r in got["WebACL"]["Rules"]) or "-"))
        print("  new  (ours):    " + (", ".join(f"{r['Name']}[{r['Priority']}]" for r in rules) or "-"))
        print("  POST (central): " + ", ".join(x["Name"].split("-", 1)[1].rsplit("-", 1)[0]
                                              for x in got["WebACL"].get("PostProcessFirewallManagerRuleGroups", [])))

    if not (a.apply or a.revert):
        print("\nDry run - nothing changed. Run again with --apply (or --revert).")
        return

    backup = os.path.join(tempfile.gettempdir(), f"lz-waf-backup-{a.env}-{time.strftime('%Y%m%d-%H%M%S')}.json")
    with open(backup, "w", encoding="utf-8") as f:
        json.dump([p[1] for p in plan], f, indent=1)
    print(f"\nbackup: {backup}")
    for label, got, scope, region, rules in plan:
        update(profile, scope, region, got, rules, label)
    print("done. Allow ~1 minute, then test from the phone / VDI.")


if __name__ == "__main__":
    main()
