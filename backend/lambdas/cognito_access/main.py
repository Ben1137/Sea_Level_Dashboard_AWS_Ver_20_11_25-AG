"""
Cognito Lambda trigger: who may sign up / sign in.

SIGNUP_MODE=open (default): every Google account with a verified e-mail may sign in. New users start on the
  free plan (data up to today 00:00); premium comes from the "premium" group (payment system), admin from
  ADMIN_EMAILS. Addresses in the BLOCKLIST parameter (same format as below) are refused.
SIGNUP_MODE=allowlist: only approved accounts (the original closed beta), list below.

Wire to the user pool as both PreSignUp and PreTokenGeneration, so removing someone from the
allowlist takes effect at their next sign-in or token refresh (≤ 1 hour).

Allowlist (SSM Parameter Store, StringList, editable without redeploying):
  /sealevel/<env>/allowed-users = "mapi.gov.il, @client-company.co.il, alice@gmail.com"
  - "@domain" or "domain"  → everyone with a verified address at that domain
  - "user@domain"          → that one address
Admins (ADMIN_EMAILS) are always allowed. Future: replace the SSM list with a CRM lookup.
"""
import logging
import os
import time

logger = logging.getLogger()
logger.setLevel(logging.INFO)

_CACHE = {"value": None, "at": 0.0}
_TTL = 60


def _allowlist():
    if _CACHE["value"] is None or time.time() - _CACHE["at"] > _TTL:
        import boto3
        raw = boto3.client("ssm").get_parameter(Name=os.environ["ALLOWLIST_PARAM"])["Parameter"]["Value"]
        _CACHE.update(value=[e.strip().lower() for e in raw.split(",") if e.strip()], at=time.time())
    return _CACHE["value"]


def _blocklist():
    """Open mode: optional BLOCKLIST_PARAM (SSM), same format as the allowlist; empty = nobody blocked."""
    name = os.getenv("BLOCKLIST_PARAM")
    if not name:
        return []
    if _BLOCK_CACHE["value"] is None or time.time() - _BLOCK_CACHE["at"] > _TTL:
        import boto3
        raw = boto3.client("ssm").get_parameter(Name=name)["Parameter"]["Value"]
        _BLOCK_CACHE.update(value=[e.strip().lower() for e in raw.split(",") if e.strip() and e.strip() != "-"],
                            at=time.time())
    return _BLOCK_CACHE["value"]


_BLOCK_CACHE = {"value": None, "at": 0.0}


def _admins() -> set:
    return {e.strip().lower() for e in os.getenv("ADMIN_EMAILS", "").split(",") if e.strip()}


def matches(email: str, entries) -> bool:
    """email matches one of the entries ("@domain" / "domain" / "user@domain")."""
    email = (email or "").strip().lower()
    if "@" not in email:
        return False
    domain = email.split("@", 1)[1]
    for entry in entries:
        if "@" in entry and not entry.startswith("@"):
            if email == entry:
                return True
        elif domain == entry.lstrip("@"):
            return True
    return False


def is_allowed(email: str, entries) -> bool:
    """Allowlist mode: admins always, otherwise the e-mail must match an entry."""
    email = (email or "").strip().lower()
    if "@" not in email:
        return False
    return email in _admins() or matches(email, entries)


def _verified(attrs) -> bool:
    return str(attrs.get("email_verified", "")).lower() == "true"


def handler(event, context):
    attrs = event.get("request", {}).get("userAttributes", {})
    email = attrs.get("email", "")
    source = event.get("triggerSource", "")
    if os.getenv("SIGNUP_MODE", "open").lower() == "open":
        blocked = email.strip().lower() not in _admins() and matches(email, _blocklist())
        if "@" not in email or blocked or (source.startswith("TokenGeneration") and not _verified(attrs)):
            logger.info("Access denied (%s, open mode) for domain %s", source,
                        email.split("@")[-1] if "@" in email else "?")
            raise Exception("This account cannot sign in to the Sea Level Dashboard.")
    elif not is_allowed(email, _allowlist()):
        logger.info("Access denied (%s) for domain %s", source, email.split("@")[-1] if "@" in email else "?")
        raise Exception("This account is not approved for the Sea Level Dashboard. Contact the Israel Mapping Center.")
    if source.startswith("PreSignUp"):
        # Federated Google accounts arrive verified; don't send Cognito confirmation emails.
        event["response"]["autoConfirmUser"] = True
        if attrs.get("email"):
            event["response"]["autoVerifyEmail"] = True
    return event
