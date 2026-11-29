"""
Authentication / authorization for the Sea Level Dashboard.

Identity comes from Amazon Cognito (Google is the identity provider).

  * On AWS, API Gateway's Cognito authorizer validates the ID token before the
    Lambda runs and passes the claims in
    event["requestContext"]["authorizer"]["claims"].
  * When running the FastAPI app locally / on-prem, `verify_bearer_token`
    validates the token itself against the user pool's JWKS and the app puts
    the claims into the same place, so handlers see one shape everywhere.

Environment:
  AUTH_MODE              cognito (default) | disabled  (disabled = local dev only)
  COGNITO_REGION         e.g. il-central-1
  COGNITO_USER_POOL_ID   e.g. il-central-1_AbCdEf
  COGNITO_APP_CLIENT_ID  the SPA app client id (ID token "aud")
  ADMIN_EMAILS           comma-separated, e.g. benp@mapi.gov.il
  ADMIN_GROUP            Cognito group that also grants admin (default: none — only ADMIN_EMAILS)
  PREMIUM_GROUP          Cognito group of paying users (default "premium") — see shared/access.py
  ANON_TIER              plan when AUTH_MODE=disabled (on-prem): premium (default) or free
  ALLOW_INSECURE_LOCAL_CALIBRATION  "true" lets calibration run with AUTH_MODE=disabled (dev DB only)
"""
from __future__ import annotations

import json
import logging
import os
import time
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def auth_mode() -> str:
    return _env("AUTH_MODE", "cognito").lower()


def admin_emails() -> set:
    return {e.strip().lower() for e in _env("ADMIN_EMAILS").split(",") if e.strip()}


@dataclass
class Identity:
    sub: str
    email: str
    email_verified: bool
    groups: List[str] = field(default_factory=list)

    @property
    def is_admin(self) -> bool:
        if not self.email_verified:
            return False
        if self.sub == "local-dev":   # AUTH_MODE=disabled — admin only with the explicit dev-only flag
            return auth_mode() == "disabled" and _env("ALLOW_INSECURE_LOCAL_CALIBRATION").lower() == "true"
        if self.sub == SERVER_CONSOLE_SUB:   # on-prem, browser on the server itself (see local_identity)
            return auth_mode() == "disabled" and _env("LOCAL_ADMIN_ON_SERVER").lower() == "true"
        # Admin = the addresses in ADMIN_EMAILS (benp@mapi.gov.il). A Cognito group grants admin only if
        # ADMIN_GROUP is set explicitly — off by default, so nobody becomes admin from the AWS console.
        group = _env("ADMIN_GROUP")
        return self.email.lower() in admin_emails() or bool(group and group in self.groups)

    @property
    def tier(self) -> str:
        """free | premium | admin (see shared/access.py)."""
        from shared import access
        if self.is_admin:
            return access.ADMIN
        if self.sub in ("local-dev", SERVER_CONSOLE_SUB):   # on-prem without sign-in
            return access.FREE if _env("ANON_TIER").lower() == access.FREE else access.PREMIUM
        return access.PREMIUM if access.premium_group() in self.groups else access.FREE

    def to_public(self) -> Dict[str, Any]:
        from shared import access
        tier = self.tier
        until = access.data_until(tier)
        return {"email": self.email, "is_admin": self.is_admin, "groups": self.groups, "tier": tier,
                "data_until": until.isoformat(timespec="minutes") if until else None,
                "max_forecast_hours": access.forecast_max_hours(tier)}


def _parse_groups(raw: Any) -> List[str]:
    """cognito:groups arrives as a list (JWT) or a string like "[admin, x]" / "admin,x" (API GW REST)."""
    if raw is None:
        return []
    if isinstance(raw, list):
        return [str(g) for g in raw]
    s = str(raw).strip().strip("[]")
    return [g.strip() for g in s.replace(",", " ").split() if g.strip()]


def identity_from_claims(claims: Optional[Dict[str, Any]]) -> Optional[Identity]:
    if not claims or not claims.get("sub"):
        return None
    verified = claims.get("email_verified")
    # Federated Google users: Cognito maps email_verified as string "true"
    verified = verified is True or str(verified).lower() == "true"
    return Identity(
        sub=str(claims["sub"]),
        email=str(claims.get("email", "")).lower(),
        email_verified=verified,
        groups=_parse_groups(claims.get("cognito:groups")),
    )


SERVER_CONSOLE_SUB = "server-console"
_LOOPBACK = {"127.0.0.1", "::1", "localhost"}
_PROXY_HEADERS = ("x-forwarded-for", "x-real-ip", "forwarded", "x-forwarded-host")


def local_identity(client_host: Optional[str], headers) -> "Identity":
    """
    AUTH_MODE=disabled (on-prem until Google sign-in is set up): everyone is a read-only viewer, except a
    browser running ON the server itself (loopback address, no proxy headers) when LOCAL_ADMIN_ON_SERVER=true.
    That lets Ben calibrate and make reports from the server console (RDP) while nobody else can.
    """
    on_console = (client_host in _LOOPBACK
                  and not any(h in headers for h in _PROXY_HEADERS)
                  and _env("LOCAL_ADMIN_ON_SERVER").lower() == "true")
    if on_console:
        return Identity(sub=SERVER_CONSOLE_SUB, email="server-console@localhost", email_verified=True)
    return identity_from_event({})


def identity_from_event(event: Dict[str, Any]) -> Optional[Identity]:
    """Read the caller identity placed by API Gateway (or by the local FastAPI adapter)."""
    if auth_mode() == "disabled":
        claims = (((event or {}).get("requestContext") or {}).get("authorizer") or {}).get("claims")
        if claims and claims.get("sub") == SERVER_CONSOLE_SUB:   # set by app.py from local_identity()
            return identity_from_claims(claims)
        return Identity(sub="local-dev", email="local-dev@localhost", email_verified=True,
                        groups=["admin"] if _env("ALLOW_INSECURE_LOCAL_CALIBRATION").lower() == "true" else [])
    ctx = (event or {}).get("requestContext") or {}
    authorizer = ctx.get("authorizer") or {}
    claims = authorizer.get("claims") or (authorizer.get("jwt") or {}).get("claims")
    return identity_from_claims(claims)


# ---------------------------------------------------------------------------
# Token verification (used when the app runs outside API Gateway)
# ---------------------------------------------------------------------------
_JWKS_CACHE: Dict[str, Any] = {"keys": None, "fetched": 0.0}
_JWKS_TTL = 3600
_JWKS_MIN_REFETCH = 60


def _issuer() -> str:
    return f"https://cognito-idp.{_env('COGNITO_REGION')}.amazonaws.com/{_env('COGNITO_USER_POOL_ID')}"


def _jwks() -> List[Dict[str, Any]]:
    now = time.time()
    if _JWKS_CACHE["keys"] is None or now - _JWKS_CACHE["fetched"] > _JWKS_TTL:
        with urllib.request.urlopen(f"{_issuer()}/.well-known/jwks.json", timeout=5) as resp:
            _JWKS_CACHE["keys"] = json.loads(resp.read())["keys"]
            _JWKS_CACHE["fetched"] = now
    return _JWKS_CACHE["keys"]


class AuthError(Exception):
    pass


def verify_bearer_token(authorization_header: Optional[str]) -> Dict[str, Any]:
    """Validate a Cognito ID token (signature, issuer, audience, expiry, token_use). Returns claims."""
    from jose import jwt  # python-jose

    if not authorization_header or not authorization_header.lower().startswith("bearer "):
        raise AuthError("missing bearer token")
    token = authorization_header.split(" ", 1)[1].strip()
    if not _env("COGNITO_USER_POOL_ID") or not _env("COGNITO_APP_CLIENT_ID"):
        raise AuthError("auth not configured")
    try:
        header = jwt.get_unverified_header(token)
        key = next((k for k in _jwks() if k.get("kid") == header.get("kid")), None)
        if key is None and time.time() - _JWKS_CACHE["fetched"] > _JWKS_MIN_REFETCH:
            # Key rotation: refetch, but at most once a minute — otherwise any token with a
            # made-up kid would make every request call Cognito.
            _JWKS_CACHE["keys"] = None
            key = next((k for k in _jwks() if k.get("kid") == header.get("kid")), None)
        if key is None:
            raise AuthError("unknown signing key")
        claims = jwt.decode(
            token, key, algorithms=["RS256"],
            audience=_env("COGNITO_APP_CLIENT_ID"), issuer=_issuer(),
            options={"verify_at_hash": False},
        )
    except AuthError:
        raise
    except Exception as exc:  # signature/expiry/claims errors
        raise AuthError(f"invalid token: {type(exc).__name__}") from exc
    if claims.get("token_use") != "id":
        raise AuthError("ID token required")
    return claims
