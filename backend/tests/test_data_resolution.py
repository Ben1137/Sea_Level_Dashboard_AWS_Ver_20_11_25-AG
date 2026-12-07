"""Chart data resolution: long ranges are averaged into time buckets instead of 1-minute rows."""
import pytest

from lambdas.get_data import main as gd


@pytest.mark.parametrize("start,end,level", [
    ("2026-12-07", "2026-12-07", "10min"),     # 1 day
    ("2026-12-01", "2026-12-07", "10min"),     # 7 days
    ("2026-11-30", "2026-12-07", "1h"),        # 8 days
    ("2026-11-07", "2026-12-07", "1h"),        # 31 days
    ("2026-09-07", "2026-12-07", "3h"),        # 92 days
    ("2026-06-07", "2026-12-07", "6h"),        # 6 months
    ("2025-12-07", "2026-12-07", "6h"),        # 366 days
    ("2024-12-07", "2026-12-07", "1d"),        # 2 years
])
def test_resolution_by_range(start, end, level):
    assert gd.calculate_aggregation_level(start, end)[0] == level


def test_no_range_or_bad_dates_stay_raw():
    assert gd.calculate_aggregation_level(None, "2026-12-07") == ("raw", None)
    assert gd.calculate_aggregation_level("2026-12-07", None) == ("raw", None)
    assert gd.calculate_aggregation_level("not-a-date", "2026-12-07") == ("raw", None)


def test_query_only_takes_known_buckets():
    with pytest.raises(ValueError):
        gd._sea_level_query("x", "1 minute'; DROP TABLE x; --", "TRUE", None, None, {})


def test_query_filters_on_the_timestamp_column():
    params = {}
    sql = gd._sea_level_query("1h", "1 hour", "TRUE", "2026-10-07", "2026-10-09", params)
    assert 'DATE(m."Tab_DateTime")' not in sql                 # keeps the (tag, datetime) index usable
    assert 'm."Tab_DateTime" < CAST(:end_date AS DATE) + 1' in sql
    assert params == {"start_date": "2026-10-07", "end_date": "2026-10-09"}


def test_bucket_means_match_the_validated_series(database):
    from sqlalchemy import text
    from shared.database import engine

    # 2026-10-07..2026-10-09 = 3 days -> 10-minute buckets
    df = gd.load_data_batch_optimized(["Haifa", "Ashdod"], start_date="2026-10-07", end_date="2026-10-09")
    assert not df.empty and set(df["Station"]) == {"Haifa", "Ashdod"}
    assert df["aggregation_level"].iloc[0] == "10min"
    assert {"Min_mDepthC1", "Max_mDepthC1", "RecordCount"} <= set(df.columns)
    haifa = df[df["Station"] == "Haifa"]
    assert len(haifa) == 3 * 24 * 6                             # every 10-minute bucket of the 3 days
    assert (haifa["Min_mDepthC1"] <= haifa["Tab_Value_mDepthC1"] + 1e-9).all()
    assert (haifa["Tab_Value_mDepthC1"] <= haifa["Max_mDepthC1"] + 1e-9).all()

    with engine.connect() as c:
        expected = c.execute(text(
            'SELECT AVG(CAST(m."Tab_Value_mDepthC1" AS FLOAT)) FROM "Monitors_effective" m '
            'JOIN "Locations" l ON l."Tab_TabularTag" = m."Tab_TabularTag" '
            "WHERE l.\"Station\" = 'Haifa' AND m.\"Tab_DateTime\" >= '2026-10-08 12:00' "
            "AND m.\"Tab_DateTime\" < '2026-10-08 12:10'")).scalar()
    row = haifa[haifa["Tab_DateTime"].astype(str).str.startswith("2026-10-08 12:00")]
    assert len(row) == 1 and row["Tab_Value_mDepthC1"].iloc[0] == pytest.approx(expected)

    # the last requested day is included, the next day is not
    days = set(haifa["Tab_DateTime"].astype(str).str[:10])
    assert days == {"2026-10-07", "2026-10-08", "2026-10-09"}
