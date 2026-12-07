"""
"מפלס הים בישראל" — annual mean sea level of Israel relative to the national geodetic zero.

Data: table "Annual_Sea_Level" (migration 005), seeded from Ben's workbook "מפלס ממוצע 1958-2024.xlsx":
  mediterranean        1958–2025 national Mediterranean mean (official, MAPI)
  red_sea              1965–2021 Eilat (official, MAPI)
  psmsl_rlr_reference  1958–2006 earlier calculation of the Mediterranean annual mean by the previous sea level
                       officer (Yafo, Ashdod, Haifa gauges), PSMSL RLR format — a different datum, comparison only

Keeping it up to date
  * Years after the last stored year (up to last complete year) are computed from the validated gauge series
    on the fly ("live", not saved) with the same rules as the yearly report (shared/reports.py), so the tab
    keeps growing every year without anyone touching it.
  * An admin decides what is published: "recompute" stores the value from the gauges as provisional,
    "approve" makes it official, "set" types a value (e.g. after error correction), "delete" removes a year.
    Official values are never replaced by a recompute — only the "Computed_m" comparison column changes.
  * Every admin change is written to "Annual_Sea_Level_Audit".

Writes need the calibration writer role (AWS: the routes live under /api/calibration/*, see app.py).
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import date, datetime, timezone
from typing import Dict, Iterable, List, Optional

logger = logging.getLogger(__name__)

SEAS = ("mediterranean", "red_sea")                    # the two published series (admin-editable)
REFERENCE = "psmsl_rlr_reference"                      # read-only comparison series
STATUSES = ("official", "provisional")
FIRST_GAUGE_YEAR = 1990          # never compute years before the dashboard database has data
MAX_LIVE_YEARS = 6               # at most this many years are computed on the fly per request
MAX_ABS_VALUE_M = 2.0            # sanity limit for a typed value
LIVE_TTL_S = 6 * 3600            # computed years are cached in-process (complete years rarely change)

_cache: Dict[tuple, tuple] = {}
_cache_lock = threading.Lock()


class AnnualError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------

def _rows(engine, sql: str, params: Optional[dict] = None):
    from sqlalchemy import text
    with engine.connect() as conn:
        return conn.execute(text(sql), params or {}).mappings().fetchall()


def stored(engine) -> Dict[str, Dict[int, dict]]:
    rows = _rows(engine, """
        SELECT "Sea", "Year", "Value_m", "Status", "Source", "Computed_m", "Computed_At", "Stations", "Notes",
               "Updated_By", "Updated_At"
          FROM "Annual_Sea_Level" ORDER BY "Sea", "Year" """)
    out: Dict[str, Dict[int, dict]] = {s: {} for s in (*SEAS, REFERENCE)}
    for r in rows:
        out.setdefault(r["Sea"], {})[int(r["Year"])] = _public(r)
    return out


def _iso(v):
    return v.isoformat() if isinstance(v, (datetime, date)) else v


def _num(v, nd=4):
    return None if v is None else round(float(v), nd)


def _public(r) -> dict:
    return {
        "year": int(r["Year"]), "value": _num(r["Value_m"]), "status": r["Status"], "source": r["Source"],
        "computed": _num(r["Computed_m"]), "computed_at": _iso(r["Computed_At"]),
        "stations": r["Stations"], "notes": r["Notes"], "updated_by": r["Updated_By"],
        "updated_at": _iso(r["Updated_At"]),
    }


def published_values(engine, sea: str = "mediterranean") -> Dict[int, float]:
    """year → value of the official and provisional rows (what the long-term chart shows)."""
    rows = _rows(engine, """SELECT "Year", "Value_m" FROM "Annual_Sea_Level"
                             WHERE "Sea" = :sea AND "Value_m" IS NOT NULL AND "Status" IN ('official', 'provisional')
                             ORDER BY "Year" """, {"sea": sea})
    return {int(r["Year"]): float(r["Value_m"]) for r in rows}


def _compute(engine, year: int, seas: Iterable[str]) -> Dict[str, dict]:
    from shared.reports import compute_annual_means
    return compute_annual_means(engine, year, want=tuple(seas))


def _cached_compute(engine, year: int, sea: str) -> dict:
    key = (sea, year)
    now = time.time()
    with _cache_lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < LIVE_TTL_S:
            return hit[1]
    result = _compute(engine, year, [sea])[sea]
    with _cache_lock:
        _cache[key] = (now, result)
    return result


def clear_cache():
    with _cache_lock:
        _cache.clear()


def live_years(stored_years: Iterable[int], today: Optional[date] = None) -> List[int]:
    """Complete years after the last stored one that should be computed on the fly (newest last)."""
    last_complete = (today or date.today()).year - 1
    after = max(stored_years, default=FIRST_GAUGE_YEAR - 1)
    years = list(range(max(after + 1, FIRST_GAUGE_YEAR), last_complete + 1))
    return years[-MAX_LIVE_YEARS:]


def series(engine, include_live: bool = True, today: Optional[date] = None) -> dict:
    """Everything the tab needs: both published series (+ live years) and the earlier-calculation comparison series."""
    data = stored(engine)
    result = {"generated_at": datetime.now(timezone.utc).isoformat(), "units": "m",
              "datum": "national geodetic zero (Israel)", "series": {}, "reference": {}}
    for sea in SEAS:
        rows = dict(data.get(sea, {}))
        if include_live and engine is not None:
            for y in live_years([yr for yr, r in rows.items() if r["value"] is not None], today):
                if y in rows:
                    continue
                try:
                    c = _cached_compute(engine, y, sea)
                except Exception:   # a failed year must not hide the whole series
                    logger.exception("live annual mean %s %s failed", sea, y)
                    continue
                if c["value"] is not None:
                    rows[y] = {"year": y, "value": _num(c["value"]), "status": "live", "source": "computed",
                               "computed": _num(c["value"]), "computed_at": None,
                               "stations": ", ".join(c["stations"]), "notes": "; ".join(c["notes"]) or None,
                               "updated_by": None, "updated_at": None}
        result["series"][sea] = [rows[y] for y in sorted(rows)]
    ref = data.get(REFERENCE, {})
    result["reference"][REFERENCE] = {
        "label": ("Earlier calculation of the Mediterranean annual mean 1958–2006 (Yafo, Ashdod, Haifa), PSMSL RLR "
                  "format: metres above a local reference datum, not the geodetic zero"),
        "values": [ref[y] for y in sorted(ref)],
    }
    return result


# ---------------------------------------------------------------------------
# Admin changes
# ---------------------------------------------------------------------------

def _validate(sea, year) -> tuple:
    if sea not in SEAS:
        raise AnnualError(400, f"sea must be one of {', '.join(SEAS)}")
    try:
        year = int(year)
    except (TypeError, ValueError):
        raise AnnualError(400, "year must be a number")
    if not 1900 <= year <= date.today().year:
        raise AnnualError(400, "year out of range")
    return sea, year


def _audit(conn, sea, year, action, old, new_value, new_status, note, email):
    from sqlalchemy import text
    conn.execute(text("""
        INSERT INTO "Annual_Sea_Level_Audit" ("Sea", "Year", "Action", "Old_Value", "New_Value", "Old_Status",
                                              "New_Status", "Note", "User_Email")
        VALUES (:sea, :year, :action, :old_value, :new_value, :old_status, :new_status, :note, :email)"""),
        {"sea": sea, "year": year, "action": action, "old_value": old["Value_m"] if old else None,
         "new_value": new_value, "old_status": old["Status"] if old else None, "new_status": new_status,
         "note": note, "email": email})


def _current(conn, sea, year):
    from sqlalchemy import text
    return conn.execute(text("""SELECT * FROM "Annual_Sea_Level" WHERE "Sea" = :sea AND "Year" = :year FOR UPDATE"""),
                        {"sea": sea, "year": year}).mappings().first()


def set_value(engine, sea, year, value, status: str, note: Optional[str], email: str) -> dict:
    """Type a value (e.g. after correcting the gauge data). Default status: official."""
    from sqlalchemy import text
    sea, year = _validate(sea, year)
    if status not in STATUSES:
        raise AnnualError(400, "status must be official or provisional")
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise AnnualError(400, "value must be a number (metres)")
    if value != value or abs(value) > MAX_ABS_VALUE_M:
        raise AnnualError(400, f"value must be within ±{MAX_ABS_VALUE_M} m")
    note = (note or "").strip()[:500] or None
    with engine.begin() as conn:
        old = _current(conn, sea, year)
        conn.execute(text("""
            INSERT INTO "Annual_Sea_Level" ("Sea", "Year", "Value_m", "Status", "Source", "Notes", "Updated_By", "Updated_At")
            VALUES (:sea, :year, :value, :status, 'admin', :note, :email, now())
            ON CONFLICT ("Sea", "Year") DO UPDATE SET "Value_m" = EXCLUDED."Value_m", "Status" = EXCLUDED."Status",
                "Source" = 'admin', "Notes" = COALESCE(EXCLUDED."Notes", "Annual_Sea_Level"."Notes"),
                "Updated_By" = EXCLUDED."Updated_By", "Updated_At" = now()"""),
            {"sea": sea, "year": year, "value": value, "status": status, "note": note, "email": email})
        _audit(conn, sea, year, "set", old, value, status, note, email)
    return {"sea": sea, "year": year, "value": value, "status": status}


def recompute(engine, sea, years: List[int], email: str) -> List[dict]:
    """
    Compute the annual mean from the validated gauge series and store it in "Computed_m". A year that is not
    official also gets it as its published value (status provisional). Official values are never replaced.
    """
    from sqlalchemy import text
    sea, _ = _validate(sea, years[0] if years else None)
    years = sorted({_validate(sea, y)[1] for y in years})
    if len(years) > 10:
        raise AnnualError(400, "at most 10 years per recompute")
    results = []
    for year in years:
        c = _compute(engine, year, [sea])[sea]
        value = c["value"]
        stations = ", ".join(c["stations"]) or None
        notes = "; ".join(c["notes"])[:2000] or None
        with engine.begin() as conn:
            old = _current(conn, sea, year)
            if value is None:
                if old is not None:
                    conn.execute(text("""UPDATE "Annual_Sea_Level" SET "Computed_m" = NULL, "Computed_At" = now(),
                                         "Stations" = NULL WHERE "Sea" = :sea AND "Year" = :year"""),
                                 {"sea": sea, "year": year})
                results.append({"year": year, "value": None, "stored": False, "notes": notes})
                continue
            official = old is not None and old["Status"] == "official" and old["Value_m"] is not None
            conn.execute(text("""
                INSERT INTO "Annual_Sea_Level" ("Sea", "Year", "Value_m", "Status", "Source", "Computed_m",
                                                "Computed_At", "Stations", "Notes", "Updated_By", "Updated_At")
                VALUES (:sea, :year, :value, 'provisional', 'computed', :value, now(), :stations, :notes, :email, now())
                ON CONFLICT ("Sea", "Year") DO UPDATE SET
                    "Computed_m" = EXCLUDED."Computed_m", "Computed_At" = now(), "Stations" = EXCLUDED."Stations",
                    "Value_m"  = CASE WHEN :official THEN "Annual_Sea_Level"."Value_m" ELSE EXCLUDED."Value_m" END,
                    "Status"   = CASE WHEN :official THEN "Annual_Sea_Level"."Status" ELSE 'provisional' END,
                    "Source"   = CASE WHEN :official THEN "Annual_Sea_Level"."Source" ELSE 'computed' END,
                    "Notes"    = CASE WHEN :official THEN "Annual_Sea_Level"."Notes" ELSE EXCLUDED."Notes" END,
                    "Updated_By" = EXCLUDED."Updated_By", "Updated_At" = now()"""),
                {"sea": sea, "year": year, "value": value, "stations": stations, "notes": notes, "email": email,
                 "official": official})
            _audit(conn, sea, year, "recompute", old, value, old["Status"] if official else "provisional",
                   f"computed from {stations}", email)
        results.append({"year": year, "value": round(value, 4), "stored": True, "kept_official": official,
                        "stations": stations})
    clear_cache()
    return results


def approve(engine, sea, year, email: str) -> dict:
    """Make a year's value official. A year that is only "live" is computed and stored first."""
    from sqlalchemy import text
    sea, year = _validate(sea, year)
    with engine.connect() as conn:
        exists = conn.execute(text("""SELECT 1 FROM "Annual_Sea_Level" WHERE "Sea" = :sea AND "Year" = :year
                                       AND "Value_m" IS NOT NULL"""), {"sea": sea, "year": year}).first()
    if not exists:
        stored_now = recompute(engine, sea, [year], email)[0]
        if not stored_now["stored"]:
            raise AnnualError(409, f"No value for {year}: {stored_now.get('notes') or 'not enough gauge data'}")
    with engine.begin() as conn:
        old = _current(conn, sea, year)
        conn.execute(text("""UPDATE "Annual_Sea_Level" SET "Status" = 'official', "Updated_By" = :email,
                             "Updated_At" = now() WHERE "Sea" = :sea AND "Year" = :year"""),
                     {"sea": sea, "year": year, "email": email})
        _audit(conn, sea, year, "approve", old, old["Value_m"], "official", None, email)
    return {"sea": sea, "year": year, "value": _num(old["Value_m"]), "status": "official"}


def delete(engine, sea, year, email: str) -> dict:
    from sqlalchemy import text
    sea, year = _validate(sea, year)
    with engine.begin() as conn:
        old = _current(conn, sea, year)
        if old is None:
            raise AnnualError(404, f"No stored value for {sea} {year}")
        conn.execute(text("""DELETE FROM "Annual_Sea_Level" WHERE "Sea" = :sea AND "Year" = :year"""),
                     {"sea": sea, "year": year})
        _audit(conn, sea, year, "delete", old, None, None, None, email)
    clear_cache()
    return {"sea": sea, "year": year, "deleted": True}


def history(engine, sea: Optional[str] = None, year: Optional[int] = None, limit: int = 200) -> List[dict]:
    rows = _rows(engine, """
        SELECT "Id", "Sea", "Year", "Action", "Old_Value", "New_Value", "Old_Status", "New_Status", "Note",
               "User_Email", "Created_At"
          FROM "Annual_Sea_Level_Audit"
         WHERE (CAST(:sea AS TEXT) IS NULL OR "Sea" = :sea) AND (CAST(:year AS INTEGER) IS NULL OR "Year" = :year)
         ORDER BY "Created_At" DESC, "Id" DESC LIMIT :limit""", {"sea": sea, "year": year, "limit": limit})
    return [{k.lower(): (_iso(v) if k == "Created_At" else v) for k, v in r.items()} for r in rows]


def handle_admin(engine, body: dict, email: str) -> dict:
    """POST body → action. Returns {"result": ..., "series": <fresh series>}."""
    action = body.get("action")
    sea = body.get("sea")
    if action == "set":
        result = set_value(engine, sea, body.get("year"), body.get("value"), body.get("status") or "official",
                           body.get("note"), email)
    elif action == "approve":
        result = approve(engine, sea, body.get("year"), email)
    elif action == "recompute":
        years = body.get("years") or ([body["year"]] if body.get("year") is not None else [])
        if not isinstance(years, list) or not years:
            raise AnnualError(400, "year or years is required")
        result = recompute(engine, sea, years, email)
    elif action == "delete":
        result = delete(engine, sea, body.get("year"), email)
    elif action == "history":
        return {"history": history(engine, sea if sea in SEAS else None,
                                   int(body["year"]) if body.get("year") is not None else None)}
    else:
        raise AnnualError(400, "action must be set, approve, recompute, delete or history")
    logger.info("[ANNUAL] %s %s by %s → %s", action, sea, email, result)
    return {"result": result, "series": series(engine)}
