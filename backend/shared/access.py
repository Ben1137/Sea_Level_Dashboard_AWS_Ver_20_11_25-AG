"""
Access plans: what each signed-in user may see.

  free     signed in with Google, no subscription
           - measurements up to TODAY 00:00 Israel time (nothing from the current day)
           - forecasts (all models) up to FORECAST_MAX_HOURS (72 h), computed from data up to that cutoff
  premium  member of the Cognito group PREMIUM_GROUP ("premium") — set by the payment system
           - live data (every minute), forecasts up to 72 h
  admin    ADMIN_EMAILS (Ben + manager) or ADMIN_GROUP
           - everything: live data, forecasts up to 2000 h, calibration, reports, raw export, user plans

The server enforces this on every data route (app.py); the page only mirrors it for display.

Environment:
  PREMIUM_GROUP          Cognito group that marks paying users (default "premium")
  FORECAST_MAX_HOURS     forecast horizon for free/premium users (default 72)
  ANON_TIER              plan for AUTH_MODE=disabled (on-prem, no sign-in): "premium" (default, live
                         data as today) or "free"
  DATA_TIMEZONE          time zone of the stored timestamps (default Asia/Jerusalem)
"""
from __future__ import annotations

import os
from datetime import date, datetime, timedelta
from typing import Optional

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

FREE, PREMIUM, ADMIN = "free", "premium", "admin"
ADMIN_FORECAST_MAX_HOURS = 2000


def _env(name: str, default: str) -> str:
    return (os.getenv(name) or default).strip()


def premium_group() -> str:
    return _env("PREMIUM_GROUP", "premium")


def forecast_max_hours(tier: str) -> int:
    if tier == ADMIN:
        return ADMIN_FORECAST_MAX_HOURS
    try:
        return max(1, int(_env("FORECAST_MAX_HOURS", "72")))
    except ValueError:
        return 72


def _now_local() -> datetime:
    tz = _env("DATA_TIMEZONE", "Asia/Jerusalem")
    if ZoneInfo is not None:
        return datetime.now(ZoneInfo(tz)).replace(tzinfo=None)
    return datetime.now()


def data_until(tier: str) -> Optional[datetime]:
    """Latest timestamp (exclusive) this plan may see, as a naive Israel-time datetime; None = live."""
    if tier == FREE:
        now = _now_local()
        return datetime(now.year, now.month, now.day)
    return None


def last_allowed_date(tier: str) -> Optional[date]:
    """Last whole day a date-range query may include (the day before the cutoff); None = no limit."""
    until = data_until(tier)
    return (until - timedelta(days=1)).date() if until else None


def clamp_end_date(end_date: Optional[str], tier: str) -> Optional[str]:
    """Clamp an inclusive YYYY-MM-DD (or ISO datetime) end date to what the plan may see."""
    last = last_allowed_date(tier)
    if last is None:
        return end_date
    try:
        requested = date.fromisoformat((end_date or "")[:10])
    except ValueError:
        return last.isoformat()   # missing / unreadable → the plan's limit, never "everything up to now"
    return min(requested, last).isoformat()


def clamp_end_datetime(end: datetime, tier: str) -> datetime:
    """Clamp an exclusive datetime end (e.g. export/tides windows) to the plan's cutoff."""
    until = data_until(tier)
    return min(end, until) if until else end
