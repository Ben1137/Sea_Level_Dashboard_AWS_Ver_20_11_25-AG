"""
Tests for the Lambda-invoke routing in shared/subscriptions.py.

When COGNITO_ACCESS_FUNCTION is set, every public function must delegate to the
remote Lambda instead of calling cognito-idp directly.  When it is absent the
old code path runs (tested only lightly here; the heavy cognito-idp tests belong
in a future integration suite).

The CognitoAccessFunction handler is also exercised to verify it correctly
dispatches to the underlying subscriptions functions.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_lambda_response(payload: dict, function_error: str = "") -> dict:
    """Mimic the dict returned by boto3 lambda.invoke()."""
    import io
    mock_resp = {
        "Payload": io.BytesIO(json.dumps(payload).encode()),
        "StatusCode": 200,
    }
    if function_error:
        mock_resp["FunctionError"] = function_error
    return mock_resp


# ---------------------------------------------------------------------------
# _use_remote
# ---------------------------------------------------------------------------

class TestUseRemote:
    def test_false_when_env_absent(self, monkeypatch):
        monkeypatch.delenv("COGNITO_ACCESS_FUNCTION", raising=False)
        from shared import subscriptions
        assert subscriptions._use_remote() is False

    def test_true_when_env_set(self, monkeypatch):
        monkeypatch.setenv("COGNITO_ACCESS_FUNCTION", "arn:aws:lambda:il-central-1:123:function:fn")
        from shared import subscriptions
        assert subscriptions._use_remote() is True

    def test_false_for_whitespace_only(self, monkeypatch):
        monkeypatch.setenv("COGNITO_ACCESS_FUNCTION", "   ")
        from shared import subscriptions
        assert subscriptions._use_remote() is False


# ---------------------------------------------------------------------------
# _invoke_remote
# ---------------------------------------------------------------------------

class TestInvokeRemote:
    def test_returns_parsed_payload(self, monkeypatch):
        monkeypatch.setenv("COGNITO_ACCESS_FUNCTION", "arn:aws:lambda:il-central-1:123:function:fn")
        expected = {"email": "user@example.com", "plan": "premium"}
        mock_lambda = MagicMock()
        mock_lambda.invoke.return_value = _make_lambda_response(expected)
        with patch("boto3.client", return_value=mock_lambda):
            from shared import subscriptions
            result = subscriptions._invoke_remote("set_plan", email="user@example.com",
                                                   plan="premium", actor="test")
        assert result == expected
        call_payload = json.loads(mock_lambda.invoke.call_args[1]["Payload"])
        assert call_payload["action"] == "set_plan"
        assert call_payload["email"] == "user@example.com"

    def test_raises_plan_error_on_function_error(self, monkeypatch):
        monkeypatch.setenv("COGNITO_ACCESS_FUNCTION", "arn:aws:lambda:il-central-1:123:function:fn")
        error_body = {"errorMessage": "No user with this e-mail yet", "errorType": "PlanError"}
        mock_lambda = MagicMock()
        mock_lambda.invoke.return_value = _make_lambda_response(error_body, function_error="Unhandled")
        with patch("boto3.client", return_value=mock_lambda):
            from shared import subscriptions
            with pytest.raises(subscriptions.PlanError, match="No user with this e-mail"):
                subscriptions._invoke_remote("set_plan", email="x@y.com",
                                              plan="premium", actor="test")


# ---------------------------------------------------------------------------
# set_plan routing
# ---------------------------------------------------------------------------

class TestSetPlanRouting:
    def test_delegates_via_lambda_when_env_set(self, monkeypatch):
        monkeypatch.setenv("COGNITO_ACCESS_FUNCTION", "arn:aws:lambda:il-central-1:123:function:fn")
        expected = {"email": "user@example.com", "plan": "premium"}
        mock_lambda = MagicMock()
        mock_lambda.invoke.return_value = _make_lambda_response(expected)
        with patch("boto3.client", return_value=mock_lambda):
            from shared import subscriptions
            result = subscriptions.set_plan("user@example.com", "premium", "admin")
        assert result == expected
        assert mock_lambda.invoke.called

    def test_invalid_email_error_propagates_from_remote(self, monkeypatch):
        """With COGNITO_ACCESS_FUNCTION set, all args go to the remote; it validates and errors."""
        monkeypatch.setenv("COGNITO_ACCESS_FUNCTION", "arn:aws:lambda:il-central-1:123:function:fn")
        error_body = {"errorMessage": "Invalid e-mail address", "errorType": "PlanError"}
        mock_lambda = MagicMock()
        mock_lambda.invoke.return_value = _make_lambda_response(error_body, function_error="Unhandled")
        with patch("boto3.client", return_value=mock_lambda):
            from shared import subscriptions
            with pytest.raises(subscriptions.PlanError, match="Invalid e-mail"):
                subscriptions.set_plan("not-an-email", "premium", "admin")

    def test_invalid_plan_error_propagates_from_remote(self, monkeypatch):
        """Same for bad plan — remote validates and returns a FunctionError."""
        monkeypatch.setenv("COGNITO_ACCESS_FUNCTION", "arn:aws:lambda:il-central-1:123:function:fn")
        error_body = {"errorMessage": 'plan must be "premium" or "free"', "errorType": "PlanError"}
        mock_lambda = MagicMock()
        mock_lambda.invoke.return_value = _make_lambda_response(error_body, function_error="Unhandled")
        with patch("boto3.client", return_value=mock_lambda):
            from shared import subscriptions
            with pytest.raises(subscriptions.PlanError):
                subscriptions.set_plan("user@example.com", "superduper", "admin")

    def test_no_lambda_call_when_env_absent(self, monkeypatch):
        monkeypatch.delenv("COGNITO_ACCESS_FUNCTION", raising=False)
        monkeypatch.setenv("COGNITO_USER_POOL_ID", "eu-west-1_test")
        mock_cognito = MagicMock()
        mock_cognito.list_users.return_value = {"Users": [{"Username": "Google_123",
                                                            "Attributes": []}]}
        with patch("boto3.client", return_value=mock_cognito):
            from shared import subscriptions
            subscriptions.set_plan("user@example.com", "premium", "test")
        mock_cognito.admin_add_user_to_group.assert_called_once()


# ---------------------------------------------------------------------------
# list_premium routing
# ---------------------------------------------------------------------------

class TestListPremiumRouting:
    def test_delegates_via_lambda_when_env_set(self, monkeypatch):
        monkeypatch.setenv("COGNITO_ACCESS_FUNCTION", "arn:aws:lambda:il-central-1:123:function:fn")
        expected = {"premium": [], "more": False}
        mock_lambda = MagicMock()
        mock_lambda.invoke.return_value = _make_lambda_response(expected)
        with patch("boto3.client", return_value=mock_lambda):
            from shared import subscriptions
            result = subscriptions.list_premium()
        assert result == expected
        payload = json.loads(mock_lambda.invoke.call_args[1]["Payload"])
        assert payload["action"] == "list_premium"
        assert payload["limit"] == 60


# ---------------------------------------------------------------------------
# CognitoAccessFunction handler dispatch
# ---------------------------------------------------------------------------

class TestCognitoAccessFunctionHandler:
    def test_set_plan_action(self, monkeypatch):
        monkeypatch.delenv("COGNITO_ACCESS_FUNCTION", raising=False)
        monkeypatch.setenv("COGNITO_USER_POOL_ID", "eu-west-1_test")
        mock_cognito = MagicMock()
        mock_cognito.list_users.return_value = {"Users": [{"Username": "Google_123",
                                                            "Attributes": []}]}
        with patch("boto3.client", return_value=mock_cognito):
            from lambdas.cognito_access_api.main import handler
            result = handler({"action": "set_plan", "email": "user@example.com",
                              "plan": "premium", "actor": "test"}, None)
        assert result["plan"] == "premium"

    def test_list_premium_action(self, monkeypatch):
        monkeypatch.delenv("COGNITO_ACCESS_FUNCTION", raising=False)
        monkeypatch.setenv("COGNITO_USER_POOL_ID", "eu-west-1_test")
        mock_cognito = MagicMock()
        mock_cognito.list_users_in_group.return_value = {"Users": []}
        with patch("boto3.client", return_value=mock_cognito):
            from lambdas.cognito_access_api.main import handler
            result = handler({"action": "list_premium"}, None)
        assert "premium" in result

    def test_verify_webhook_action(self, monkeypatch):
        monkeypatch.delenv("COGNITO_ACCESS_FUNCTION", raising=False)
        secret = "a" * 32
        monkeypatch.setenv("BILLING_WEBHOOK_SECRET", secret)
        ts = str(int(time.time()))
        body = b'{"email":"user@example.com","status":"active","event_id":"ev1"}'
        sig = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
        from lambdas.cognito_access_api.main import handler
        result = handler({"action": "verify_webhook",
                          "raw_body_hex": body.hex(),
                          "timestamp": ts,
                          "signature": sig}, None)
        assert result["email"] == "user@example.com"

    def test_unknown_action_raises(self):
        from lambdas.cognito_access_api.main import handler
        with pytest.raises((ValueError, Exception)):
            handler({"action": "do_something_weird"}, None)

    def test_plan_error_propagates(self, monkeypatch):
        monkeypatch.delenv("COGNITO_ACCESS_FUNCTION", raising=False)
        monkeypatch.setenv("COGNITO_USER_POOL_ID", "eu-west-1_test")
        mock_cognito = MagicMock()
        mock_cognito.list_users.return_value = {"Users": []}   # user not found
        with patch("boto3.client", return_value=mock_cognito):
            from lambdas.cognito_access_api import main as m
            from shared import subscriptions
            with pytest.raises(subscriptions.PlanError, match="must sign in"):
                m.handler({"action": "set_plan", "email": "user@example.com",
                            "plan": "premium", "actor": "test"}, None)
