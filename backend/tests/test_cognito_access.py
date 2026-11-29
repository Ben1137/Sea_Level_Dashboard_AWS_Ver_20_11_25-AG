import pytest

from lambdas.cognito_access.main import is_allowed

LIST = ["mapi.gov.il", "@client.co.il", "alice@gmail.com"]


@pytest.mark.parametrize("email,ok", [
    ("benp@mapi.gov.il", True),          # admin, always
    ("someone@mapi.gov.il", True),       # allowed domain
    ("x@client.co.il", True),            # allowed domain with @
    ("alice@gmail.com", True),           # single address
    ("ALICE@Gmail.com", True),           # case-insensitive
    ("bob@gmail.com", False),            # other gmail
    ("x@evil-mapi.gov.il", False),       # suffix trick
    ("x@mapi.gov.il.evil.com", False),   # suffix trick
    ("", False), ("not-an-email", False),
])
def test_allowlist(monkeypatch, email, ok):
    monkeypatch.setenv("ADMIN_EMAILS", "benp@mapi.gov.il")
    assert is_allowed(email, LIST) is ok


def _event(email, source="PreSignUp_ExternalProvider", verified="true"):
    return {"triggerSource": source, "request": {"userAttributes": {"email": email, "email_verified": verified}},
            "response": {}}


def test_open_signup_lets_any_google_account_in(monkeypatch):
    from lambdas.cognito_access import main
    monkeypatch.setenv("SIGNUP_MODE", "open")
    monkeypatch.setenv("ADMIN_EMAILS", "benp@mapi.gov.il")
    monkeypatch.setattr(main, "_blocklist", lambda: ["spam.com", "bad@gmail.com"])
    assert main.handler(_event("anyone@gmail.com"), None)["response"]["autoConfirmUser"] is True
    with pytest.raises(Exception):
        main.handler(_event("x@spam.com"), None)
    with pytest.raises(Exception):
        main.handler(_event("bad@gmail.com"), None)
    with pytest.raises(Exception):
        main.handler(_event("anyone@gmail.com", source="TokenGeneration_RefreshTokens", verified="false"), None)
    monkeypatch.setattr(main, "_blocklist", lambda: ["mapi.gov.il"])
    assert main.handler(_event("benp@mapi.gov.il"), None)   # admins are never blocked


def test_allowlist_mode_still_closed(monkeypatch):
    from lambdas.cognito_access import main
    monkeypatch.setenv("SIGNUP_MODE", "allowlist")
    monkeypatch.setattr(main, "_allowlist", lambda: ["mapi.gov.il"])
    with pytest.raises(Exception):
        main.handler(_event("anyone@gmail.com"), None)
    assert main.handler(_event("x@mapi.gov.il"), None)
