""""מפלס הים בישראל" tab: seeded annual series, live years from the gauges, admin set/approve/recompute/delete."""
from datetime import date

import pytest

YEAR = 2023          # synthetic full year: Yafo 0.12 m and Eilat 0.33 m, one sample per day


@pytest.fixture(scope="module")
def engine(database):
    from sqlalchemy import text
    from shared.database import engine
    assert engine is not None
    with engine.begin() as c:
        c.execute(text("""INSERT INTO "Locations" VALUES (10, 'Yafo', 0, 0, 34.75, 32.05), (11, 'Eilat', 0, 0, 34.95, 29.5)"""))
        c.execute(text(f"""
            INSERT INTO "Monitors_info2"
            SELECT t, g + interval '12 hours', CASE WHEN t = 10 THEN 0.12 ELSE 0.33 END, 22
              FROM unnest(ARRAY[10, 11]) AS t,
                   generate_series('{YEAR}-01-01'::timestamp, '{YEAR}-12-31'::timestamp, interval '1 day') AS g"""))
    yield engine
    with engine.begin() as c:
        c.execute(text("""DELETE FROM "Monitors_info2" WHERE "Tab_TabularTag" IN (10, 11)"""))
        c.execute(text("""DELETE FROM "Locations" WHERE "Tab_TabularTag" IN (10, 11)"""))
        c.execute(text("""DELETE FROM "Annual_Sea_Level" WHERE "Year" = :y"""), {"y": YEAR})
        c.execute(text("""DELETE FROM "Annual_Sea_Level_Audit" """))


def _row(payload, sea, year):
    return next((r for r in payload["series"][sea] if r["year"] == year), None)


def test_seed_matches_workbook(engine):
    from shared import annual_sea_level as a
    s = a.series(engine, include_live=False)
    med = {r["year"]: r for r in s["series"]["mediterranean"]}
    red = {r["year"]: r for r in s["series"]["red_sea"]}
    assert len(med) == 68 and min(med) == 1958 and max(med) == 2025
    assert med[1958]["value"] == pytest.approx(0.055) and med[1989]["value"] == pytest.approx(-0.0255)
    assert med[2024]["value"] == pytest.approx(0.183) and med[2025]["status"] == "official"
    assert len(red) == 52 and min(red) == 1965 and max(red) == 2021 and 1971 not in red
    assert red[2010]["value"] == pytest.approx(0.38)
    ref = {r["year"]: r for r in s["reference"]["psmsl_rlr_reference"]["values"]}
    assert ref[1958]["value"] == pytest.approx(6.983) and ref[1992]["value"] is None and ref[1958]["status"] == "reference"


def test_reports_read_published_values_from_table(engine):
    from shared import reports
    hist = reports.read_history(engine=engine)
    assert hist[1958] == pytest.approx(0.055) and hist[2025] == pytest.approx(0.150) and len(hist) == 68


def test_compute_annual_means_like_the_yearly_report(engine):
    from shared.reports import compute_annual_means
    c = compute_annual_means(engine, YEAR)
    assert c["mediterranean"]["value"] == pytest.approx(0.12) and c["mediterranean"]["stations"] == ["Yafo"]
    assert c["red_sea"]["value"] == pytest.approx(0.33)
    empty = compute_annual_means(engine, 2019)
    assert empty["mediterranean"]["value"] is None and empty["red_sea"]["value"] is None
    assert "Eilat has 0 months" in empty["red_sea"]["notes"][0]


def test_live_years_follow_the_last_stored_year():
    from shared.annual_sea_level import live_years
    assert live_years([2021, 2020], today=date(2026, 12, 6)) == [2022, 2023, 2024, 2025]
    assert live_years([2025], today=date(2026, 12, 6)) == []
    assert live_years([2025], today=date(2027, 1, 2)) == [2026]
    assert len(live_years([], today=date(2026, 12, 6))) == 6


def test_red_sea_gets_live_years_from_the_gauges(engine):
    from shared import annual_sea_level as a
    a.clear_cache()
    s = a.series(engine, today=date(2026, 12, 6))
    live = _row(s, "red_sea", YEAR)
    assert live and live["status"] == "live" and live["value"] == pytest.approx(0.33) and live["stations"] == "Eilat"
    assert _row(s, "red_sea", 2022) is None          # no gauge data for 2022 → no point, not a zero
    assert _row(s, "mediterranean", YEAR)["status"] == "official"   # official value is never replaced by live


def test_admin_recompute_keeps_official_and_stores_provisional(engine):
    from shared import annual_sea_level as a
    official_before = _row(a.series(engine, include_live=False), "mediterranean", YEAR)["value"]
    res = a.recompute(engine, "mediterranean", [YEAR], "benp@mapi.gov.il")
    assert res[0]["kept_official"] is True
    med = _row(a.series(engine, include_live=False), "mediterranean", YEAR)
    assert med["value"] == pytest.approx(official_before) and med["computed"] == pytest.approx(0.12)
    res = a.recompute(engine, "red_sea", [YEAR], "benp@mapi.gov.il")
    red = _row(a.series(engine, include_live=False), "red_sea", YEAR)
    assert res[0]["stored"] and red["status"] == "provisional" and red["value"] == pytest.approx(0.33)
    assert red["source"] == "computed" and red["stations"] == "Eilat"


def test_admin_set_approve_delete_and_audit(engine):
    from shared import annual_sea_level as a
    a.set_value(engine, "red_sea", YEAR, 0.335, "provisional", "after error correction", "benp@mapi.gov.il")
    red = _row(a.series(engine, include_live=False), "red_sea", YEAR)
    assert red["value"] == pytest.approx(0.335) and red["source"] == "admin" and red["notes"] == "after error correction"
    a.approve(engine, "red_sea", YEAR, "benp@mapi.gov.il")
    assert _row(a.series(engine, include_live=False), "red_sea", YEAR)["status"] == "official"
    a.recompute(engine, "red_sea", [YEAR], "benp@mapi.gov.il")        # official → value kept
    assert _row(a.series(engine, include_live=False), "red_sea", YEAR)["value"] == pytest.approx(0.335)
    a.delete(engine, "red_sea", YEAR, "benp@mapi.gov.il")
    assert _row(a.series(engine, include_live=False), "red_sea", YEAR) is None
    actions = [h["action"] for h in a.history(engine, "red_sea", YEAR)]
    assert actions == ["delete", "recompute", "approve", "set", "recompute"]
    assert all(h["user_email"] == "benp@mapi.gov.il" for h in a.history(engine, "red_sea", YEAR))


@pytest.mark.parametrize("body, status", [
    ({"action": "set", "sea": "atlantic", "year": 2020, "value": 0.1}, 400),
    ({"action": "set", "sea": "red_sea", "year": 2020, "value": 3.5}, 400),
    ({"action": "set", "sea": "red_sea", "year": 2020, "value": "abc"}, 400),
    ({"action": "set", "sea": "psmsl_rlr_reference", "year": 2000, "value": 7.0}, 400),   # read-only series
    ({"action": "set", "sea": "red_sea", "year": 2999, "value": 0.1}, 400),
    ({"action": "recompute", "sea": "red_sea"}, 400),
    ({"action": "approve", "sea": "red_sea", "year": 1971}, 409),          # no value, no gauge data
    ({"action": "delete", "sea": "red_sea", "year": 1971}, 404),
    ({"action": "drop_table", "sea": "red_sea"}, 400),
])
def test_admin_validation(engine, body, status):
    from shared import annual_sea_level as a
    with pytest.raises(a.AnnualError) as exc:
        a.handle_admin(engine, body, "benp@mapi.gov.il")
    assert exc.value.status == status
