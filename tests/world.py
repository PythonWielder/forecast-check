"""A made-up but consistent world: the same question always gets the same answer, so two runs can be compared."""
import json
import math
from datetime import date, datetime, timedelta
from urllib.parse import parse_qs, urlparse

CITIES = [
    {"city_key": "east", "city_name": "East", "station_id": "KEEE", "ghcn_id": "E1", "lat": 41, "lon": -85, "elevation_m": 1, "time_zone": "America/Indiana/Indianapolis", "region": "R", "standard_offset_hours": -5},
    {"city_key": "central", "city_name": "Central", "station_id": "KCCC", "ghcn_id": "C1", "lat": 38, "lon": -87, "elevation_m": 1, "time_zone": "America/Chicago", "region": "R", "standard_offset_hours": -6},
]
EPOCH = datetime(2000, 1, 1)
NOAA_LAG = 10


def temp(at, shift=0.0):
    hours = (at - EPOCH).total_seconds() / 3600
    return round(50 + 25 * math.sin(hours / 8766 * 2 * math.pi) + 9 * math.sin((hours - 14) / 24 * 2 * math.pi) + 6 * math.sin(hours / 61) + shift, 1)


def rain(at):
    return 0.05 if math.sin((at - EPOCH).total_seconds() / 3600 / 37) > 0.8 else 0.0


def span(first, last, step):
    while first <= last:
        yield first
        first += step


def answer(url, now):
    """What each archive would say at this moment (naive UTC)."""
    u = urlparse(url)
    q = {k: v for k, v in parse_qs(u.query).items()}
    shift = 0.0 if "E" in (q.get("station") or q.get("stations") or ["E"])[0] and q.get("latitude", ["41"])[0] == "41" else 5.0
    hour = timedelta(hours=1)
    if "open-meteo" in u.netloc:
        times = list(span(datetime.fromisoformat(q["start_date"][0]), datetime.fromisoformat(q["end_date"][0]) + 23 * hour, hour))
        body = {"time": [t.strftime("%Y-%m-%dT%H:%M") for t in times]}
        for lead in range(1, 8):
            known = [t <= now for t in times]
            body[f"temperature_2m_previous_day{lead}"] = [temp(t, shift + lead * 0.5) if k else None for t, k in zip(times, known)]
            body[f"precipitation_previous_day{lead}"] = [rain(t - lead * hour) if k else None for t, k in zip(times, known)]
        return json.dumps({"hourly": body})
    if "ncei" in u.netloc:
        offset, rows = (-5 if shift == 0 else -6), []
        last = min(date.fromisoformat(q["endDate"][0]), now.date() - timedelta(days=NOAA_LAG))
        for d in span(date.fromisoformat(q["startDate"][0]), last, timedelta(days=1)):
            start = datetime(d.year, d.month, d.day) - timedelta(hours=offset)
            temps = [temp(start + i * hour, shift) for i in range(0, 24, 3)]
            rows.append({"DATE": str(d), "TMAX": str(round(max(temps))), "TMIN": str(round(min(temps))), "PRCP": str(round(sum(rain(start + i * hour) for i in range(1, 25)), 2)), "SNOW": "0.0"})
        return json.dumps(rows)
    first, last = (datetime.fromisoformat(q[k][0].rstrip("Z")) for k in ("sts", "ets"))
    if "asos" in u.path:
        lines = ["station,valid,tmpf,p01i,metar"]
        for t in span(first.replace(minute=54), min(last, now), hour):
            lines.append(f"XXX,{t:%Y-%m-%d %H:%M},{round(temp(t, shift))},{rain(t.replace(minute=0) + hour):.2f},KXXX RMK AO2")
        return "\n".join(lines) + "\n"
    model, lines = q["model"][0], ["runtime,ftime,model,n_x,tmp,p12"]
    for run in span(first, min(last, now - timedelta(hours=6)), timedelta(hours=12)):
        for ahead in range(24 if model == "MEX" else 12, 193 if model == "MEX" else 73, 12):
            at = run + timedelta(hours=ahead)
            lines.append(f"{run},{at},{model},{round(temp(at - timedelta(hours=3), shift + ahead / 48))},,{ahead % 100}")
    return "\n".join(lines) + "\n"


def official(city, now):
    """The gridpoint and 12-hour forecasts in force now, reissued at 09 and 21 UTC."""
    issued = now.replace(hour=9 if now.hour >= 9 else 21, minute=0, second=0, microsecond=0) - (timedelta(0) if now.hour >= 9 else timedelta(days=1))
    offset, shift = city["standard_offset_hours"], 0.0 if city["city_key"] == "east" else 5.0
    highs, lows, periods = [], [], []
    for ahead in range(0, 9):
        d = datetime(issued.year, issued.month, issued.day) + timedelta(days=ahead)
        day, night = d + timedelta(hours=7 - offset), d + timedelta(hours=-5 - offset)
        for out, start, length in ((highs, day, 13), (lows, night, 14)):
            f = round(temp(start + timedelta(hours=8), shift + ahead * 0.3))
            out.append({"validTime": f"{start.isoformat()}+00:00/PT{length}H", "value": (f - 32) * 5 / 9})
        for is_day, start in ((False, -6), (True, 6)):
            begin = d + timedelta(hours=start)
            periods.append({"startTime": f"{begin.isoformat()}{offset:+03d}:00", "endTime": f"{(begin + timedelta(hours=12)).isoformat()}{offset:+03d}:00",
                            "isDaytime": is_day, "probabilityOfPrecipitation": {"value": (ahead * 10) % 100}})
    stamp = f"{issued.isoformat()}+00:00"
    grid = {"updateTime": stamp, "maxTemperature": {"uom": "wmoUnit:degC", "values": highs}, "minTemperature": {"uom": "wmoUnit:degC", "values": lows},
            "weather": {"values": [{"validTime": f"{issued.isoformat()}+00:00/P1DT2H", "value": [{"weather": "rain"}]}]}}
    return stamp, {"grid": {"properties": grid}, "forecast": {"properties": {"updateTime": stamp, "periods": periods}}}
