"""IMS warnings for the whole country and the sea.

Primary source: the JSON API behind https://ims.gov.il/en/IMSWarnings
  /en/warnings           - every current/upcoming warning, for every region and audience
                           (general public, sea, agriculture, aviation, roads), with the
                           full text in English (full_en) AND Hebrew (full_he), the warning
                           type id, severity id, region ids and exact validity times.
  /en/warnings_metadata  - warning types, severities, regions and parent regions (cached).

Fallback (only when the JSON API is unreachable): the IMS alert RSS feeds
(general / sea / visibility / flood / storm / fire). These are often stale - e.g. on
30/11/2026 none of them carried the active warnings - which is why the dashboard showed
"no warnings" while the IMS site showed some.

IMS publishes text only in Hebrew and English, so every warning also carries structured
fields (type_id, severity, zones, valid_from/valid_until) that the frontend renders in any
of the dashboard's languages.

Response (backwards compatible: every item still has title/description/pub_date/severity):
  {
    "warnings": [ {id, type_id, type, severity, severity_id, early, category, audience,
                   groups, regions, region_names, zones, text_en, text_he,
                   valid_from, valid_until, sent, upcoming,
                   title, title_clean, description, pub_date, link, feeds}, ... ],
    "counts": {"total", "sea", "general", "aviation"},
    "feed_status": {"ims_api": "ok" | "<error>", ...},
    "last_updated": ISO time, "source": "IMS warnings API" | "IMS RSS Feed"
  }
"""
import html
import json
import logging
import re
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import requests

logger = logging.getLogger(__name__)

try:
    from zoneinfo import ZoneInfo
    ISRAEL_TZ = ZoneInfo("Asia/Jerusalem")
except Exception:  # tzdata missing: fixed +02:00 is close enough for expiry checks
    ISRAEL_TZ = timezone(timedelta(hours=2))

IMS_BASE = "https://ims.gov.il"
WARNINGS_URL = IMS_BASE + "/en/warnings"
METADATA_URL = IMS_BASE + "/en/warnings_metadata"
WARNINGS_PAGE = IMS_BASE + "/en/IMSWarnings"

_RSS = IMS_BASE + "/sites/default/files/ims_data/rss/alert/rssAlert_{}_en.xml"
FEEDS = {
    "general": _RSS.format("general_country"),
    "sea": _RSS.format("sea_country"),
    "visibility": _RSS.format("visibility_country"),
    **{f"flood_{r}": _RSS.format(f"flood_{r}") for r in ("north", "center", "south")},
    **{f"storm_{r}": _RSS.format(f"storm_{r}") for r in ("north", "center", "south")},
    **{f"fire_{r}": _RSS.format(f"fire_{r}") for r in ("north", "center", "south")},
}
_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) SeaLevelDashboard/1.1",
    "Accept": "application/json,application/rss+xml,application/xml,text/xml;q=0.9,*/*;q=0.8",
    "Cache-Control": "no-cache",
}

SEA_KEYWORDS = ("sea", "wave", "swimming", "coast", "marine", "gulf")
SEVERITY_RANK = {"red": 0, "orange": 1, "yellow": 2, "info": 3}
CATEGORY_RANK = {"sea": 0, "general": 1, "aviation": 2}

# IMS severity ids -> colour; "early" = early warning (issued days ahead)
SEVERITY_BY_ID = {
    "2": ("yellow", True), "3": ("yellow", False),
    "4": ("orange", False), "5": ("orange", True),
    "6": ("red", True), "7": ("red", False),
}
# IMS audience groups
GROUPS = {"18": "public", "17": "aviation", "27": "sea", "36": "sea", "50": "agriculture",
          "51": "news", "52": "news", "56": "roads"}
SEA_TYPES = {"3", "4"}  # High Sea Swimming Danger, High Sea
AVIATION_TYPES = {"13", "14", "15", "35", "39", "40", "41", "42"}

# Region id -> zone. Used when the metadata request fails; otherwise rebuilt from parent_regions.
_DEFAULT_ZONES = {
    **{r: "north" for r in (76, 77, 80, 81, 83, 84, 86, 87, 89, 92, 93, 94, 96, 97)},
    90: "kinneret",
    **{r: "center" for r in (101, 103, 106, 109, 112, 115, 116, 117, 118, 120, 122, 123, 124)},
    **{r: "south" for r in (127, 129, 130, 131, 132, 134, 135, 137)},
    138: "eilat",
    54: "sea_north", 55: "sea_center", 56: "sea_south",
}
ZONE_ORDER = ["sea_north", "sea_center", "sea_south", "eilat", "kinneret", "north", "center", "south"]
SEA_ZONES = {"sea_north", "sea_center", "sea_south", "eilat"}

_METADATA_TTL = 6 * 3600
_meta_cache = {"at": 0.0, "data": None}
_last_good = {}  # last good payload/items per source (warm Lambda / local server)


# ---------------------------------------------------------------- HTTP

def _get(url, attempts=2, timeout=10):
    last_exc = None
    for attempt in range(attempts):
        try:
            resp = requests.get(url, params={"_": int(time.time())}, headers=_HEADERS, timeout=timeout)
            resp.raise_for_status()
            return resp
        except Exception as e:
            last_exc = e
            if attempt < attempts - 1:
                time.sleep(1)
    raise last_exc


def _metadata():
    now = time.time()
    if _meta_cache["data"] is not None and now - _meta_cache["at"] < _METADATA_TTL:
        return _meta_cache["data"]
    try:
        data = _get(METADATA_URL).json().get("data") or {}
        _meta_cache.update(at=now, data=data)
    except Exception as e:
        logger.warning(f"IMS warnings metadata failed ({e}); using cached/default names")
        if _meta_cache["data"] is None:
            return {}
    return _meta_cache["data"]


# ---------------------------------------------------------------- JSON API

def _zone_map(meta):
    zones = dict(_DEFAULT_ZONES)
    parents = (meta or {}).get("parent_regions") or {}
    for parent, zone in (("r-2", "north"), ("r-3", "center"), ("r-4", "south")):
        for rid in ((parents.get(parent) or {}).get("child_reglist") or {}).values():
            try:
                rid = int(rid)
            except (TypeError, ValueError):
                continue
            if zones.get(rid) not in ("kinneret", "eilat"):
                zones[rid] = zone
    return zones


def _israel_dt(value):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S").replace(tzinfo=ISRAEL_TZ)
    except ValueError:
        return None


def _clean_ims_text(raw):
    t = re.sub(r"\s+", " ", html.unescape(raw or "")).strip()
    return re.sub(r"^(update|עדכון)\s*:\s*", "", t, flags=re.IGNORECASE)


def parse_api_warnings(payload, meta, now=None):
    """Turn the /en/warnings payload into the dashboard's warning list (active + upcoming)."""
    now = now or datetime.now(ISRAEL_TZ)
    types = (meta or {}).get("ims_warning_type") or {}
    regions_meta = (meta or {}).get("regions") or {}
    zones_by_region = _zone_map(meta)

    distinct = {}
    full = ((payload or {}).get("data") or {}).get("full_warnings_data") or {}
    for day in full.values():
        if not isinstance(day, dict):
            continue
        for region_items in day.values():
            if not isinstance(region_items, dict):
                continue
            for wid, w in region_items.items():
                if not isinstance(w, dict):
                    continue
                key = str(w.get("wid") or wid)
                if key in distinct:
                    distinct[key]["groups"] |= set(map(str, w.get("groups") or []))
                    distinct[key]["regions"] |= set(map(str, w.get("regions") or []))
                else:
                    distinct[key] = dict(w, groups=set(map(str, w.get("groups") or [])),
                                         regions=set(map(str, w.get("regions") or [])))

    out = []
    for key, w in distinct.items():
        valid_from = _israel_dt(w.get("valid_from"))
        valid_until = _israel_dt(w.get("valid_to"))
        if valid_until and valid_until < now:
            continue
        sev_id = str(w.get("severity_id") or "")
        severity, early = SEVERITY_BY_ID.get(sev_id, ("info", False))
        type_id = str(w.get("warning_type_id") or "")
        type_name = (types.get(type_id) or {}).get("name") or ""

        region_ids = sorted(w["regions"], key=lambda r: int(r) if r.isdigit() else 0)
        zones = []
        for rid in region_ids:
            z = zones_by_region.get(int(rid)) if rid.isdigit() else None
            if z and z not in zones:
                zones.append(z)
        zones.sort(key=lambda z: ZONE_ORDER.index(z) if z in ZONE_ORDER else 99)
        region_names = [((regions_meta.get(f"r-{rid}") or {}).get("name") or "").strip() for rid in region_ids]

        audience = sorted({GROUPS.get(g, "other") for g in w["groups"]})
        if type_id in AVIATION_TYPES or audience == ["aviation"]:
            category = "aviation"
        elif type_id in SEA_TYPES or "sea" in audience or any(z in SEA_ZONES for z in zones):
            category = "sea"
        else:
            category = "general"

        text_en = _clean_ims_text(w.get("full_en"))
        text_he = _clean_ims_text(w.get("full_he"))
        sent = _israel_dt(w.get("sent"))
        title_clean = type_name or text_en[:60]
        out.append({
            "id": key,
            "alert_id": str(w.get("alert_id") or ""),
            "type_id": type_id,
            "type": type_name,
            "severity": severity,
            "severity_id": sev_id,
            "early": early,
            "category": category,
            "audience": audience,
            "groups": sorted(w["groups"]),
            "regions": region_ids,
            "region_names": [n for n in region_names if n],
            "zones": zones,
            "text_en": text_en,
            "text_he": text_he,
            "valid_from": valid_from.isoformat() if valid_from else None,
            "valid_until": valid_until.isoformat() if valid_until else None,
            "sent": sent.isoformat() if sent else None,
            "upcoming": bool(valid_from and valid_from > now),
            # backwards-compatible fields
            "title": f"{severity.capitalize()} Warning - {title_clean}" if severity != "info" else title_clean,
            "title_clean": title_clean,
            "description": text_en,
            "pub_date": sent.isoformat() if sent else None,
            "link": WARNINGS_PAGE,
            "feeds": ["ims_api"],
            "_sort": (CATEGORY_RANK.get(category, 9), SEVERITY_RANK.get(severity, 9),
                      bool(valid_from and valid_from > now),
                      valid_from.timestamp() if valid_from else 0),
        })
    out.sort(key=lambda x: x.pop("_sort"))
    return out


# ---------------------------------------------------------------- RSS fallback

def _clean_text(raw):
    if not raw:
        return ""
    text = re.sub(r"<[^>]+>", " ", raw)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _clean_title(title):
    """'Orange Warning - High Sea Swimming Danger Updated on:07/11 21:36' -> 'High Sea Swimming Danger'"""
    t = re.sub(r"\s*Updated on:.*$", "", title or "", flags=re.IGNORECASE)
    t = re.sub(r"^\s*(red|orange|yellow)\s+(early\s+)?warning\s*[-:]\s*", "", t, flags=re.IGNORECASE)
    return t.strip()


def get_warning_severity(title_text, description_text=""):
    """Severity from the IMS colour code (title first, then description), else a keyword fallback."""
    for text in (title_text or "", description_text or ""):
        m = re.search(r"\b(red|orange|yellow)\b", text, flags=re.IGNORECASE)
        if m:
            return m.group(1).lower()
    lower = (title_text or "").lower()
    if any(w in lower for w in ("severe", "extreme")):
        return "red"
    if "significant" in lower:
        return "orange"
    if any(w in lower for w in ("heat", "danger", "high")):
        return "yellow"
    return "info"


_DM = r"(\d{1,2})/(\d{1,2})(?:/\d{2,4})?"
_HM = r"(\d{1,2})(?::(\d{2}))?"
# 'from 07/11 22 until 08/11 22 LT'  /  'from 07/11 06:00 to 10:00'
_VALIDITY_RE = re.compile(
    r"from\s*" + _DM + r"\s+" + _HM + r"\s*(?:LT)?\s*(?:until|till|to|-)\s*(?:" + _DM + r"\s+)?" + _HM,
    re.IGNORECASE,
)
# 'on 29/11 from 10 until 22 LT'
_VALIDITY_ON_RE = re.compile(
    r"on\s+" + _DM + r"\s+from\s+" + _HM + r"\s*(?:LT)?\s*(?:until|till|to|-)\s*" + _HM,
    re.IGNORECASE,
)


def _parse_validity(description, pub_dt):
    """Best-effort validity window from the RSS text. Returns aware datetimes in Israel time, or (None, None)."""
    text = description or ""
    try:
        year = (pub_dt or datetime.now(ISRAEL_TZ)).astimezone(ISRAEL_TZ).year
        m = _VALIDITY_RE.search(text)
        if m:
            d1, mo1, h1, mi1, d2, mo2, h2, mi2 = m.groups()
        else:
            m = _VALIDITY_ON_RE.search(text)
            if not m:
                return None, None
            d1, mo1, h1, mi1, h2, mi2 = m.groups()
            d2 = mo2 = None
        start = datetime(year, int(mo1), int(d1), int(h1) % 24, int(mi1 or 0), tzinfo=ISRAEL_TZ)
        if d2 and mo2:
            end = datetime(year, int(mo2), int(d2), int(h2) % 24, int(mi2 or 0), tzinfo=ISRAEL_TZ)
        else:
            end = start.replace(hour=int(h2) % 24, minute=int(mi2 or 0))
        if int(h2) == 24:
            end += timedelta(days=1)
        if end < start:  # crosses midnight or new year
            end = end + timedelta(days=1) if d2 is None else end.replace(year=end.year + 1)
        return start, end
    except (ValueError, TypeError):
        return None, None


def _parse_items(root, feed_name):
    items = []
    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        if not title:
            continue
        desc = _clean_text(item.findtext("description"))
        pub_raw = (item.findtext("pubDate") or "").strip()
        try:
            pub_dt = parsedate_to_datetime(pub_raw) if pub_raw else None
        except (TypeError, ValueError):
            pub_dt = None
        valid_from, valid_until = _parse_validity(desc, pub_dt)
        title_clean = _clean_title(title)
        is_sea = feed_name == "sea" or any(k in (title_clean + " " + desc).lower() for k in SEA_KEYWORDS)
        items.append({
            "title": title,
            "title_clean": title_clean,
            "description": desc,
            "text_en": desc,
            "pub_date": pub_raw,
            "severity": get_warning_severity(title, desc),
            "category": "sea" if is_sea else "general",
            "feeds": [feed_name],
            "valid_from": valid_from.isoformat() if valid_from else None,
            "valid_until": valid_until.isoformat() if valid_until else None,
            "link": (item.findtext("link") or "").strip() or WARNINGS_PAGE,
            "_pub_ts": pub_dt.timestamp() if pub_dt else 0,
            "_pub_dt": pub_dt,
        })
    return items


def collect_rss_warnings(now=None, feed_status=None):
    now = now or datetime.now(ISRAEL_TZ)
    feed_status = {} if feed_status is None else feed_status
    def fetch(name_url):
        name, url = name_url
        try:
            return name, _parse_items(ET.fromstring(_get(url, attempts=1, timeout=8).content), name), None
        except Exception as e:
            return name, None, e

    all_items = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(fetch, FEEDS.items()))
    for name, items, err in results:
        if err is None:
            _last_good[name] = items
            feed_status[name] = "ok"
        else:
            logger.error(f"IMS {name} alerts feed failed: {err}")
            items = _last_good.get(name, [])
            feed_status[name] = f"error ({type(err).__name__}){' - using last good copy' if items else ''}"
        all_items.extend(items)

    merged = {}
    for it in all_items:
        key = (it["title_clean"].lower(), it["pub_date"])
        if key in merged:
            merged[key]["feeds"] = sorted(set(merged[key]["feeds"]) | set(it["feeds"]))
            if it["category"] == "sea":
                merged[key]["category"] = "sea"
        else:
            merged[key] = dict(it)

    active = []
    for it in merged.values():
        pub_dt = it.pop("_pub_dt", None)
        if it["valid_until"]:
            if datetime.fromisoformat(it["valid_until"]) < now:
                continue  # expired; IMS keeps old items in the feeds
        elif pub_dt and now - pub_dt > timedelta(hours=36):
            continue  # no parsable validity and more than 36 h old: treat as stale
        active.append(it)

    active.sort(key=lambda w: (SEVERITY_RANK.get(w["severity"], 9), -w["_pub_ts"]))
    for w in active:
        w.pop("_pub_ts", None)
    return active


# ---------------------------------------------------------------- entry points

def _counts(warnings):
    return {
        "total": len(warnings),
        "sea": sum(1 for w in warnings if w["category"] == "sea"),
        "general": sum(1 for w in warnings if w["category"] == "general"),
        "aviation": sum(1 for w in warnings if w["category"] == "aviation"),
    }


def collect_warnings(now=None):
    now = now or datetime.now(ISRAEL_TZ)
    feed_status = {}
    source = "IMS warnings API"
    try:
        payload = _get(WARNINGS_URL).json()
        if not isinstance(payload, dict) or "data" not in payload:
            raise ValueError("unexpected response")
        warnings = parse_api_warnings(payload, _metadata(), now)
        _last_good["ims_api"] = (payload, now)
        feed_status["ims_api"] = "ok"
    except Exception as e:
        logger.error(f"IMS warnings API failed: {e}")
        feed_status["ims_api"] = f"error ({type(e).__name__})"
        cached = _last_good.get("ims_api")
        if cached and now - cached[1] < timedelta(hours=1):
            warnings = parse_api_warnings(cached[0], _metadata(), now)
            feed_status["ims_api"] += " - using last good copy"
        else:
            warnings = collect_rss_warnings(now, feed_status)
            source = "IMS RSS Feed"

    return {
        "warnings": warnings,
        "counts": _counts(warnings),
        "feed_status": feed_status,
        "last_updated": datetime.now(timezone.utc).isoformat(),
        "source": source,
    }


def lambda_handler(event, context):
    """Fetch the current IMS warnings (whole country + sea)."""
    try:
        payload = collect_warnings()
        all_failed = all(not s.startswith("ok") and "last good" not in s
                         for s in payload["feed_status"].values()) and not payload["warnings"]
        return {
            "statusCode": 503 if all_failed else 200,
            "headers": {
                "Content-Type": "application/json",
                "Access-Control-Allow-Origin": "*",
                "Cache-Control": "public, max-age=300",
            },
            "body": json.dumps(payload, ensure_ascii=False),
        }
    except Exception as e:
        logger.error(f"Error fetching IMS warnings: {e}")
        return {
            "statusCode": 500,
            "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
            "body": json.dumps({"error": str(e), "warnings": []}),
        }
