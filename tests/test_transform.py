import gzip
import json
from datetime import date, datetime, timedelta

import pytest

from pipeline import transform

CITY = {"city_key": "x", "city_name": "X", "station_id": "KXXX", "time_zone": "America/Chicago", "region": "R", "standard_offset_hours": -6}


def write(folder, source, body, name="a", fetched="2026-01-01T00:00:00+00:00", city="x"):
    path = folder / f"source={source}/product=p/ingest_date=t/{city}_{name}.json.gz"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(json.dumps({"meta": {"city_key": city, "fetched_at": fetched}, "body": json.dumps(body)}).encode()))


def hourly(start, hours, temp, rain=lambda t: 0.0):
    times = [datetime.fromisoformat(start) + timedelta(hours=h) for h in range(hours)]
    body = {"time": [t.strftime("%Y-%m-%dT%H:%M") for t in times]}
    for lead in range(1, 8):
        body[f"temperature_2m_previous_day{lead}"] = [temp(t) for t in times]
        body[f"precipitation_previous_day{lead}"] = [rain(t) for t in times]
    return {"hourly": body}


def daily(rows):
    return {(r[1], r[3]): r[4] for r in rows if r[2] == 1}


@pytest.mark.parametrize("day", ["2024-03-10", "2024-11-03", "2024-02-29", "2025-01-01", "2024-07-04"])
@pytest.mark.parametrize("offset", [-5, -6])
def test_days_run_midnight_to_midnight_standard_time_all_year(tmp_path, day, offset):
    """Both clock changes, a leap day, New Year and midsummer, on Eastern and Central time."""
    first = datetime.fromisoformat(day) - timedelta(hours=offset)  # local standard midnight in UTC
    last = first + timedelta(hours=23)
    marks = {first: 50.0, last: 10.0, first - timedelta(hours=1): 99.0, last + timedelta(hours=1): -30.0}
    start = (datetime.fromisoformat(day) - timedelta(days=1)).isoformat()
    write(tmp_path, "openmeteo_gfs", hourly(start, 96, lambda t: marks.get(t, 30.0)))
    got = daily(transform.openmeteo_rows(tmp_path, {"x": offset}))
    d = date.fromisoformat(day)
    assert (got[d, "temp_max"], got[d, "temp_min"]) == (50.0, 10.0)


def test_rain_at_midnight_belongs_to_the_day_that_ended(tmp_path):
    midnight = datetime(2024, 5, 2, 6)  # 00:00 on May 2, Central standard
    write(tmp_path, "openmeteo_gfs", hourly("2024-04-30T00:00", 120, lambda t: 30.0, lambda t: 0.01 if t == midnight else 0.0))
    got = daily(transform.openmeteo_rows(tmp_path, {"x": -6}))
    assert got[date(2024, 5, 1), "precip_event"] == 1 and got[date(2024, 5, 2), "precip_event"] == 0


def test_incomplete_days_are_missing_not_guessed(tmp_path):
    write(tmp_path, "openmeteo_gfs", hourly("2024-05-01T06:00", 48, lambda t: None if t == datetime(2024, 5, 1, 12) else 30.0))
    got = daily(transform.openmeteo_rows(tmp_path, {"x": -6}))
    assert (date(2024, 5, 1), "temp_max") not in got and got[date(2024, 5, 2), "temp_max"] == 30


def test_a_day_split_across_two_files_is_joined(tmp_path):
    write(tmp_path, "openmeteo_gfs", hourly("2024-03-30T00:00", 48, lambda t: 30.0), "a")
    write(tmp_path, "openmeteo_gfs", hourly("2024-04-01T00:00", 48, lambda t: 40.0), "b")
    got = daily(transform.openmeteo_rows(tmp_path, {"x": -6}))
    assert (got[date(2024, 3, 31), "temp_min"], got[date(2024, 3, 31), "temp_max"]) == (30, 40)


def noaa(start, days, value=lambda d: 50, rain=lambda d: "0.00"):
    dates = [date.fromisoformat(start) + timedelta(days=n) for n in range(days)]
    return [{"DATE": d.isoformat(), "TMAX": str(value(d)), "TMIN": str(value(d) - 20), "PRCP": rain(d)} for d in dates]


def test_flagged_values_are_dropped_and_corrections_win(tmp_path):
    old = noaa("2024-05-01", 2)
    old[1]["TMAX_ATTRIBUTES"] = ",X,W"
    write(tmp_path, "ghcn_daily", old, "old", "2024-05-03T00:00:00+00:00")
    write(tmp_path, "ghcn_daily", noaa("2024-05-01", 1, lambda d: 60), "new", "2024-05-09T00:00:00+00:00")
    rows = {r[1]: r for r in transform.observation_rows(tmp_path)}
    assert rows["2024-05-01"][2] == 60 and rows["2024-05-02"][2] is None and rows["2024-05-02"][3] == 30


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    raw = tmp_path_factory.mktemp("raw")
    base = date(1991, 1, 1)
    # The year's last two digits are the temperature, so any leak from the future is visible
    write(raw, "ghcn_daily", noaa("1991-01-01", 12800, lambda d: d.year - 1960 + (d - base).days % 3, lambda d: "0.01" if d.day % 2 else "0.00"))
    write(raw, "openmeteo_gfs", hourly("2024-12-20T00:00", 24 * 30, lambda t: 70.0 if t.hour > 12 else 40.0))
    return transform.build(raw, [CITY])


def test_checks_pass(db):
    assert transform.failed_checks(db) == []


def test_persistence_uses_the_last_day_complete_at_issue_time(db):
    for target, lead, value in db.execute(
            "SELECT target_date, lead_days, forecast_value FROM fact_verification WHERE source_key = 'persistence' AND variable_key = 'temp_max'").fetchall():
        used = target - timedelta(days=lead + 1)
        assert value == used.year - 1960 + (used - date(1991, 1, 1)).days % 3


def test_normal_uses_earlier_years_only(db):
    rows = db.execute("SELECT target_date, forecast_value FROM fact_verification WHERE source_key = 'climatology' AND variable_key = 'temp_max' AND lead_days = 1").fetchall()
    assert len(rows) > 20
    for target, value in rows:
        assert abs(value - ((1991 + target.year - 1) / 2 - 1960 + 1)) < 0.6


def test_a_repeated_download_changes_nothing(tmp_path):
    body = hourly("2024-05-01T00:00", 72, lambda t: 30.0)
    write(tmp_path, "openmeteo_gfs", body, "a", "2024-06-01T00:00:00+00:00")
    once = sorted(r[:5] for r in transform.openmeteo_rows(tmp_path, {"x": -6}))
    write(tmp_path, "openmeteo_gfs", body, "b", "2024-06-02T00:00:00+00:00")
    assert sorted(r[:5] for r in transform.openmeteo_rows(tmp_path, {"x": -6})) == once


def test_published_history_keeps_gaps_as_gaps(tmp_path):
    rows = noaa("2024-05-01", 5)
    del rows[2]
    write(tmp_path, "ghcn_daily", rows)
    write(tmp_path, "ghcn_snow", [{"DATE": "2024-05-02", "SNOW": "1.5"}, {"DATE": "2024-05-04", "SNOW": "9", "SNOW_ATTRIBUTES": ",X,W"}])
    write(tmp_path, "openmeteo_gfs", hourly("2024-05-01T00:00", 72, lambda t: 30.0))
    got = transform.observed_history(transform.build(tmp_path, [CITY]), "x")
    assert got["start"] == "2024-05-01" and got["high"] == [50, 50, None, 50, 50] and list(got["snow"]) == [None, 1.5, None, None, None]
