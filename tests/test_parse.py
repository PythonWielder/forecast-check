import gzip
import json
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from pipeline import parse

FETCHED = "2030-01-01T00:00:00+00:00"


def raw(tmp_path, source, body, product="p", url="", fetched=FETCHED, issued=None, name="a"):
    path = tmp_path / f"source={source}/product={product}/ingest_date=2026-01-01/x_{name}.json.gz"
    path.parent.mkdir(parents=True, exist_ok=True)
    meta = {"city_key": "x", "product": product, "fetched_at": fetched, "issued_at": issued, "url": url}
    path.write_bytes(gzip.compress(json.dumps({"meta": meta, "body": body if isinstance(body, str) else json.dumps(body)}).encode()))
    return parse.Raw(path, tmp_path)


def hourly(start, hours, temp, rain=lambda t: 0.0):
    times = [datetime.fromisoformat(start) + timedelta(hours=h) for h in range(hours)]
    body = {"time": [t.strftime("%Y-%m-%dT%H:%M") for t in times]}
    for lead in range(1, 8):
        body[f"temperature_2m_previous_day{lead}"] = [temp(t) for t in times]
        body[f"precipitation_previous_day{lead}"] = [rain(t) for t in times]
    return {"hourly": body}


def picked(rows):
    """{(period, variable, date): value} for one day ahead."""
    return {(r[2], r[3], r[4]): r[6] for r in rows if r[5] == 1}


DAYS = ["2024-03-10", "2024-11-03", "2024-02-29", "2025-01-01", "2024-07-04"]


@pytest.mark.parametrize("day", DAYS)
@pytest.mark.parametrize("offset", [-5, -6])
def test_windows_follow_standard_time_all_year(tmp_path, day, offset):
    """Both clock changes, a leap day, New Year and midsummer, on Eastern and Central time."""
    d = date.fromisoformat(day)
    midnight = datetime(d.year, d.month, d.day) - timedelta(hours=offset)  # local standard midnight in UTC

    def daily_highs(marks):
        body = hourly((d - timedelta(days=2)).isoformat(), 120, lambda t: marks.get(t, 30.0))
        return picked(parse.openmeteo([raw(tmp_path, "openmeteo_gfs", body)], offset))
    hour = timedelta(hours=1)
    got = daily_highs({midnight: 50.0, midnight + 23 * hour: 10.0, midnight - hour: 99.0, midnight + 24 * hour: -30.0})
    assert (got["daily", "temp_max", d], got["daily", "temp_min", d]) == (50.0, 10.0)
    got = daily_highs({midnight + 7 * hour: 60.0, midnight + 19 * hour: 61.0, midnight + 6 * hour: 99.0, midnight + 20 * hour: 99.0})
    assert got["day", "temp_max", d] == 61.0
    got = daily_highs({midnight - 5 * hour: 12.0, midnight + 8 * hour: 11.0, midnight - 6 * hour: -30.0, midnight + 9 * hour: -30.0})
    assert got["night", "temp_min", d] == 11.0


def test_rain_belongs_to_the_hour_before_its_timestamp(tmp_path):
    wet = datetime(2024, 7, 5, 0)  # 23 to 24 UTC on July 4
    got = picked(parse.openmeteo([raw(tmp_path, "openmeteo_gfs", hourly("2024-07-03", 96, lambda t: 50.0, lambda t: 0.02 if t == wet else 0.0))], -5))
    assert got["day", "precip_event", date(2024, 7, 4)] == 1.0
    assert got["night", "precip_event", date(2024, 7, 5)] == 0.0


def test_a_day_cut_by_a_file_boundary_is_joined_and_an_incomplete_day_is_dropped(tmp_path):
    a = raw(tmp_path, "openmeteo_gfs", hourly("2024-06-29", 48, lambda t: 50.0), name="a")
    b = raw(tmp_path, "openmeteo_gfs", hourly("2024-07-01", 48, lambda t: 60.0), name="b")
    assert ("daily", "temp_max", date(2024, 6, 30)) in picked(parse.openmeteo([a, b], -5))
    assert ("daily", "temp_max", date(2024, 6, 30)) not in picked(parse.openmeteo([a], -5))


def report(at, temp, rain="0.00", remarks="AO2 SLP171"):
    return f"XXX,{at:%Y-%m-%d %H:%M},{temp},{rain},KXXX 10SM RMK {remarks}"


def airport(tmp_path, reports, offset=-5, **kw):
    body = "\n".join(["station,valid,tmpf,p01i,metar", *reports])
    return {(r[1], r[2], r[3]): r[4] for r in parse.asos(raw(tmp_path, "iem_asos", body, **kw), offset)}


def steady(skip=(), **special):
    """Hourly reports for three days from July 3, 2024, 50 degrees and dry."""
    out = []
    for i in range(72):
        at = datetime(2024, 7, 3, 0, 54) + timedelta(hours=i)
        if i not in skip:
            out.append(report(at, *special.get(f"h{i}", ("50.00",))))
    return out


DAY = date(2024, 7, 4)


def test_airport_highs_use_the_six_hour_extreme_only_inside_the_window(tmp_path):
    """Report 47 is 23:54 UTC on July 4. Its group says the high was 13.3 C, which no hourly report caught."""
    reports = steady(h47=("50.00", "0.00", "AO2 T01000050 10133 20050 53013"))
    assert airport(tmp_path, reports)[DAY, "day", "temp_max"] == 56
    # At 17:54 the group reaches back to 12 UTC: 7 AM Eastern, but 6 AM Central, before the window opens
    reports = steady(h41=("50.00", "0.00", "AO2 10133 20050"))
    assert airport(tmp_path, reports)[DAY, "day", "temp_max"] == 56
    assert airport(tmp_path, reports, offset=-6)[DAY, "day", "temp_max"] == 50


def test_a_faulty_reading_is_dropped_but_a_front_is_kept(tmp_path):
    """Fort Wayne reported 124 degrees between 45 and 41 on 2023-04-01, and the six-hour high repeated it."""
    reports = steady(h40=("124.00",), h41=("50.00", "0.00", "AO2 10511 20050"))
    assert airport(tmp_path, reports)[DAY, "day", "temp_max"] == 50
    front = steady(**{f"h{i}": ("80.00",) for i in range(24, 41)})  # 80 until 16:54 UTC, then 50 for good
    assert airport(tmp_path, front)[DAY, "day", "temp_max"] == 80
    cluster = steady(h26=("21.00",), h27=("21.00",), h29=("50.00", "0.00", "AO2 10100 21061"))  # two in a row, as in June 2022
    assert (DAY, "night", "temp_min") not in airport(tmp_path, cluster)  # two hours short: a gap, not a wrong low


def test_a_negative_low_is_read_and_a_24_hour_group_is_not(tmp_path):
    cold = {f"h{i}": ("14.00",) for i in range(72)}
    reports = steady(**{**cold, "h29": ("14.00", "0.00", "AO2 T10281044 10000 21128 51011"), "h28": ("14.00", "0.00", "AO2 400501222")})
    assert airport(tmp_path, reports)[DAY, "night", "temp_min"] == 9  # -12.8 C


def test_airport_windows_need_nearly_every_hour(tmp_path):
    assert (DAY, "day", "temp_max") in airport(tmp_path, steady(skip={38}))
    assert (DAY, "day", "temp_max") not in airport(tmp_path, steady(skip={38, 39}))
    assert (DAY, "day", "precip") not in airport(tmp_path, steady(skip={38}))  # a dry report cannot vouch for a missing hour
    wet = airport(tmp_path, steady(skip={38}, h40=("50.00", "0.02")))
    assert wet[DAY, "day", "precip"] == 0.02  # a wet one settles it


def test_trace_is_not_rain_and_an_unfinished_window_is_not_scored(tmp_path):
    assert airport(tmp_path, steady(h40=("50.00", "T")))[DAY, "day", "precip"] == 0
    early = airport(tmp_path, steady(), fetched="2024-07-04T23:58:00+00:00")
    assert (DAY, "day", "temp_max") not in early and (DAY, "night", "temp_min") in early


def test_noaa_values_that_failed_a_check_replace_the_earlier_copy_with_nothing(tmp_path):
    body = [{"DATE": "2024-07-04", "TMAX": "90", "TMAX_ATTRIBUTES": ",I,W", "TMIN": " 70", "PRCP": "0.00", "PRCP_ATTRIBUTES": "T,,W"}]
    rows = list(parse.ghcn(raw(tmp_path, "ghcn_daily", body, url="https://x/?dataTypes=TMAX,TMIN,PRCP")))
    assert [(r[3], r[4]) for r in rows] == [("temp_max", None), ("temp_min", 70.0), ("precip", 0.0)]


SAMPLES = Path(__file__).parent / "samples"


@pytest.mark.parametrize("model, leads", [("GFS", {1, 2}), ("MEX", {3, 4, 5, 6, 7})])
def test_real_mos_samples(tmp_path, model, leads):
    rows = list(parse.mos(raw(tmp_path, "iem_mos", (SAMPLES / f"mos_{model}.csv").read_text(), product=model)))
    assert {r[5] for r in rows} == leads
    assert {r[7] for r in rows} == {datetime(2026, 12, 10)}  # only the 00 UTC run
    got = {(r[2], r[3], r[4], r[5]): r[6] for r in rows}
    if model == "GFS":  # valid at 00 UTC on the 12th, so the day of the 11th; and at 12 UTC on the 11th, the night ending then
        assert got["day", "temp_max", date(2026, 12, 11), 1] == 43 and got["night", "temp_min", date(2026, 12, 11), 1] == 33
        assert got["night", "precip_prob", date(2026, 12, 11), 1] == 0.33
    else:
        assert got["day", "temp_max", date(2026, 12, 17), 7] == 40


def test_real_airport_sample(tmp_path):
    body = (SAMPLES / "asos.csv").read_text()
    rows = {(r[1], r[2], r[3]): r[4] for r in parse.asos(raw(tmp_path, "iem_asos", body), -6)}
    assert rows[date(2026, 12, 16), "day", "temp_max"] == 41
    assert rows[date(2026, 12, 16), "day", "precip"] == 0


def grid(tmp_path, fetched, issued, high, name):
    body = {"properties": {"maxTemperature": {"uom": "wmoUnit:degC", "values": [{"validTime": "2026-12-21T12:00:00+00:00/PT13H", "value": high}]},
                           "minTemperature": {"uom": "wmoUnit:degC", "values": []}}}
    return raw(tmp_path, "nws_official", body, "grid", fetched=fetched, issued=issued, name=name)


def test_the_standard_issue_is_the_one_in_force_at_noon_utc(tmp_path):
    night = grid(tmp_path, "2026-12-20T09:07:00+00:00", "2026-12-20T08:50:00+00:00", 0, "a")
    noon = grid(tmp_path, "2026-12-20T12:07:00+00:00", "2026-12-20T11:40:00+00:00", 5, "b")
    later = grid(tmp_path, "2026-12-20T13:07:00+00:00", "2026-12-20T12:55:00+00:00", 10, "c")
    day = date(2026, 12, 20)
    rows = list(parse.official([night, noon, later], [], -5, [day]))
    assert [(r[4], r[5], r[6]) for r in rows] == [(date(2026, 12, 21), 1, 41.0)]
    assert list(parse.official([later], [], -5, [day])) == []  # saved too late: a gap, not a guess
    assert list(parse.official([night], [], -5, [date(2026, 12, 21)])) == []  # too old to call current


def test_a_changed_unit_is_refused(tmp_path):
    changed = grid(tmp_path, "2026-12-20T12:07:00+00:00", "2026-12-20T11:40:00+00:00", 41, "a")
    changed.body = changed.body.replace("degC", "degF")
    with pytest.raises(ValueError, match="unit"):
        list(parse.official([changed], [], -5, [date(2026, 12, 20)]))


def test_noaas_archive_lands_on_the_right_day_and_lead(tmp_path):
    def row(element, end, value, issued="2024-07-01T11:48:00"):
        return {"day": "2024-07-01", "element": element, "issued_at": issued, "end": end, "key": "k", "value": value}
    got = list(parse.ndfd(raw(tmp_path, "nws_official", [
        row("maxt", "2024-07-02T00:00:00", 300.0),  # today's high: not a forecast for a later day
        row("maxt", "2024-07-03T00:00:00", 305.4), row("mint", "2024-07-02T12:00:00", 288.7), row("pop12", "2024-07-03T00:00:00", 40.0), row("pop12", "2024-07-03T12:00:00", 5.0),
        row("maxt", "2024-07-04T00:00:00", None), row("maxt", "2024-07-05T00:00:00", 9999.0), row("mint", "2024-07-05T00:00:00", 288.7),  # missing, a filler number, the wrong half of the day
        row("mint", "2024-07-04T12:00:00", 290.0, "2024-06-30T22:50:00")], product="ndfd")))  # issued the evening before, still the standard copy for July 1
    assert [(r[2], r[3], str(r[4]), r[5], r[6]) for r in got] == [
        ("day", "temp_max", "2024-07-02", 1, 90.0), ("night", "temp_min", "2024-07-02", 1, 60.0), ("day", "precip_prob", "2024-07-02", 1, 0.4), ("night", "precip_prob", "2024-07-03", 2, 0.05),
        ("night", "temp_min", "2024-07-04", 3, 62.0)]
    assert {r[9] for r in got} == {"ndfd"}
