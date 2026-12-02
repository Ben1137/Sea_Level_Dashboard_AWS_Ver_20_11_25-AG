"""
Premium subscriptions = membership of the Cognito group PREMIUM_GROUP ("premium").

Who changes it:
  * the payment system, through POST /api/billing/webhook (HMAC-signed, see verify_webhook), and
  * an admin, through POST /api/admin/users/plan (manual upgrades, refunds, test accounts).

A user's new plan reaches the dashboard when their ID token is renewed: right after payment the page
refreshes the token (return URL with ?upgraded=1); otherwise within an hour (ID token lifetime).

Environment:
  COGNITO_USER_POOL_ID    the pool (set by the template)
  PREMIUM_GROUP           default "premium"
  BILLING_SECRET_ARN      Secrets Manager secret holding the shared webhook secret (AWS), or
  BILLING_WEBHOOK_SECRET  the secret itself (local testing only)
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import time
from typing import Any, Dict, Optional

from shared import access

logger = logging.getLogger(__name__)

EMAIL_RE = re.compile(r"^[^@\s\"']{1,64}@[A-Za-z0-9.-]{1,253}\.[A-Za-z]{2,}$")
WEBHOOK_MAX_SKEW_S = 300
ACTIVE_STATUSES = {"active", "trialing", "paid", "renewed"}
INACTIVE_STATUSES = {"canceled", "cancelled", "expired", "unpaid", "refunded", "past_due"}


class PlanError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _pool() -> str:
    pool = os.getenv("COGNITO_USER_POOL_ID", "").strip()
    if not pool:
        raise PlanError("User management is not configured (COGNITO_USER_POOL_ID)", 501)
    return pool


def _client():
    import boto3
    return boto3.client("cognito-idp")


# ---------------------------------------------------------------------------
# Lambda-invoke routing (used when COGNITO_ACCESS_FUNCTION is set)
# VPC-bound Lambdas cannot reach cognito-idp directly but CAN reach the
# Lambda service endpoint, so they delegate via CognitoAccessFunction.
# ---------------------------------------------------------------------------

def _use_remote() -> bool:
    """True when this Lambda is inside the VPC and must delegate cognito-idp calls."""
    return bool(os.getenv("COGNITO_ACCESS_FUNCTION", "").strip())


def _invoke_remote(action: str, **kwargs) -> Dict[str, Any]:
    """Invoke CognitoAccessFunction and return its response, or raise PlanError."""
    import boto3
    fn = os.environ["COGNITO_ACCESS_FUNCTION"]
    payload = json.dumps({"action": action, **kwargs}).encode()
    resp = boto3.client("lambda").invoke(FunctionName=fn, Payload=payload)
    result = json.loads(resp["Payload"].read())
    if resp.get("FunctionError"):
        # Lambda serialised an exception; surface it as PlanError with the right status.
        msg = result.get("errorMessage", "CognitoAccessFunction error")
        # PlanError stores status in its args; default to 502 for unexpected errors.
        status = result.get("errorType", "").endswith("PlanError") and 400 or 502
        raise PlanError(msg, status)
    return result


def _username_for_email(client, pool: str, email: str) -> Optional[str]:
    """Google users have usernames like Google_1234…; find the user by e-mail."""
    resp = client.list_users(UserPoolId=pool, Filter=f'email = "{email}"', Limit=2)
    users = resp.get("Users", [])
    return users[0]["Username"] if users else None


def set_plan(email: str, plan: str, actor: str) -> Dict[str, Any]:
    """plan = "premium" | "free". The user must have signed in once (so Cognito knows them)."""
    if _use_remote():
        return _invoke_remote("set_plan", email=email, plan=plan, actor=actor)
    email = (email or "").strip().lower()
    if not EMAIL_RE.match(email):
        raise PlanError("Invalid e-mail address")
    if plan not in (access.PREMIUM, access.FREE):
        raise PlanError('plan must be "premium" or "free"')
    client, pool = _client(), _pool()
    username = _username_for_email(client, pool, email)
    if not username:
        raise PlanError("No user with this e-mail yet — they must sign in to the dashboard once first", 404)
    group = access.premium_group()
    if plan == access.PREMIUM:
        client.admin_add_user_to_group(UserPoolId=pool, Username=username, GroupName=group)
    else:
        client.admin_remove_user_from_group(UserPoolId=pool, Username=username, GroupName=group)
    logger.info("[PLAN] %s -> %s by %s", email, plan, actor)
    return {"email": email, "plan": plan}


def list_premium(limit: int = 60) -> Dict[str, Any]:
    if _use_remote():
        return _invoke_remote("list_premium", limit=limit)
    client, pool = _client(), _pool()
    resp = client.list_users_in_group(UserPoolId=pool, GroupName=access.premium_group(), Limit=min(limit, 60))
    users = []
    for u in resp.get("Users", []):
        attrs = {a["Name"]: a["Value"] for a in u.get("Attributes", [])}
        users.append({"email": attrs.get("email"), "since": str(u.get("UserLastModifiedDate", ""))})
    return {"premium": users, "more": bool(resp.get("NextToken"))}


# ---------------------------------------------------------------------------
# Payment webhook (provider-neutral)
# ---------------------------------------------------------------------------
_SECRET_CACHE: Dict[str, Any] = {"value": None, "at": 0.0}


def _webhook_secret() -> str:
    if os.getenv("BILLING_WEBHOOK_SECRET"):
        return os.environ["BILLING_WEBHOOK_SECRET"]
    arn = os.getenv("BILLING_SECRET_ARN", "")
    if not arn:
        return ""
    if _SECRET_CACHE["value"] is None or time.time() - _SECRET_CACHE["at"] > 3600:
        import boto3
        _SECRET_CACHE.update(value=boto3.client("secretsmanager").get_secret_value(SecretId=arn)["SecretString"].strip(),
                             at=time.time())
    return _SECRET_CACHE["value"]


def verify_webhook(raw_body: bytes, timestamp: str, signature: str) -> Dict[str, Any]:
    """
    Generic signed webhook. The payment provider (or a small adapter for it) sends:

      POST /api/billing/webhook
      X-Billing-Timestamp: <unix seconds>
      X-Billing-Signature: hex(HMAC-SHA256(secret, "<timestamp>." + raw body))
      {"email": "user@gmail.com", "status": "active" | "canceled" | "expired" | ..., "event_id": "..."}

    Providers with their own signature scheme (Stripe, PayPlus, Cardcom, Tranzila…) get a thin adapter
    that verifies their signature and calls set_plan — the rest of the system stays the same.
    """
    secret = _webhook_secret()
    if len(secret) < 32:
        raise PlanError("Billing webhook is not configured", 501)
    try:
        ts = int(timestamp)
    except (TypeError, ValueError):
        raise PlanError("Bad signature", 401)
    if abs(time.time() - ts) > WEBHOOK_MAX_SKEW_S:
        raise PlanError("Stale webhook", 401)
    expected = hmac.new(secret.encode(), f"{ts}.".encode() + raw_body, hashlib.sha256).hexdigest()
    if not signature or not hmac.compare_digest(expected, signature.strip().lower()):
        raise PlanError("Bad signature", 401)
    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise PlanError("Body must be JSON")
    if not isinstance(payload, dict):
        raise PlanError("Body must be a JSON object")
    return payload


def apply_webhook(payload: Dict[str, Any]) -> Dict[str, Any]:
    status = str(payload.get("status", "")).strip().lower()
    if status in ACTIVE_STATUSES:
        plan = access.PREMIUM
    elif status in INACTIVE_STATUSES:
        plan = access.FREE
    else:
        return {"ignored": True, "status": status}
    return set_plan(str(payload.get("email", "")), plan, actor=f"billing:{payload.get('event_id', '?')}")
