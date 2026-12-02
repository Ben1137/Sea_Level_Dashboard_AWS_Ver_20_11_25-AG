"""
CognitoAccessFunction — Lambda handler for Cognito user-pool operations.

Outside the VPC (no VpcConfig), so it can reach cognito-idp without a VPC endpoint.
Invoked by any VPC-bound Lambda (e.g. ApiFunction) via the Lambda service endpoint,
which IS reachable through the central Lambda VPC endpoint.

Payload schemas
---------------
  {"action": "set_plan",       "email": "...", "plan": "...",  "actor": "..."}
  {"action": "list_premium",   "limit": 60}
  {"action": "verify_webhook", "raw_body_hex": "...", "timestamp": "...", "signature": "..."}
  {"action": "apply_webhook",  "payload": {...}}

Returns the same dict the underlying subscriptions function returns.
On a PlanError the handler raises, which Lambda serialises as a function error; the caller
in shared/subscriptions.py re-raises it as a PlanError with the original status code.
"""
from __future__ import annotations

import logging
from typing import Any, Dict

logger = logging.getLogger(__name__)


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    action = event.get("action")
    from shared import subscriptions

    try:
        if action == "set_plan":
            return subscriptions.set_plan(event["email"], event["plan"], event["actor"])

        if action == "list_premium":
            return subscriptions.list_premium(int(event.get("limit", 60)))

        if action == "verify_webhook":
            # raw_body transmitted as hex to survive JSON encoding
            raw_body = bytes.fromhex(event["raw_body_hex"])
            return subscriptions.verify_webhook(raw_body, event["timestamp"], event["signature"])

        if action == "apply_webhook":
            return subscriptions.apply_webhook(event["payload"])

        raise ValueError(f"Unknown action: {action!r}")

    except subscriptions.PlanError as exc:
        # Re-raise so Lambda records a FunctionError with the message and status.
        logger.warning("[CognitoAccessFunction] PlanError action=%s status=%s: %s",
                       action, exc.status, exc)
        raise
