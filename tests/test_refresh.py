import copy
import json
from datetime import datetime, timedelta, timezone

import pytest

from pipeline import refresh

CITIES = [
    {"city_key": "a", "city_name": "A", "time_zone": "America/Chicago", "station_id": "KAAA", "lat": 1, "lon": 2},
    {"city_key": "b", "city_name": "B", "time_zone": "America/Chicago", "station_id": "KBBB", "lat": 3, "lon": 4},
]
NOW = datetime(2026, 12, 20, 15, 7, tzinfo=timezone.utc)


def period(n):
    return {"number": n, "name": f"P{n}", "startTime": f"s{n}", "endTime": f"e{n}", "isDaytime": n % 2 == 0, "temperature": 30 + n,
            "temperatureUnit": "F", "probabilityOfPrecipitation": {"value": None}, "shortForecast": "Clear"}


class World:
    """A fake API and a fake bucket."""

    def __init__(self):
        self.down, self.data, self.raw = (), {}, {}
        self.periods = {"updateTime": "u1", "generatedAt": "g1", "periods": [period(n) for n in range(14)]}
        self.grid = {
            "updateTime": "u1",
            "temperature": {"uom": "wmoUnit:degC", "values": [{"validTime": f"2026-12-20T{n + 12}:00:00+00:00/P1DT2H", "value": n} for n in range(9)]},
            "snowfallAmount": {"uom": "wmoUnit:mm", "values": [{"validTime": "2026-12-20T12:00:00+00:00/PT6H", "value": 25.4}, {"validTime": "2026-12-20T06:00:00+00:00/PT6H", "value": 99}]},
        }

    def get(self, url):
        if any(d in url for d in self.down):
            raise OSError("down")
        if "/points/" in url:
            c = "a" if "/1." in url else "b"
            body = {link: f"http://x/{c}/{product}" for product, link in refresh.PRODUCTS.items()}
        elif "/stations/" in url:
            body = {"timestamp": "now", "temperature": {"value": 0, "unitCode": "wmoUnit:degC"}, "textDescription": "Clear"}
        else:
            body = self.grid if url.endswith("grid") else self.periods
        return json.dumps({"properties": body})

    def read_json(self, key):
        return copy.deepcopy(self.data.get(key))

    def write_json(self, key, value):
        self.data[key] = json.loads(json.dumps(value))

    def write_raw(self, key, text):
        assert key not in self.raw, "raw files are never overwritten"
        self.raw[key] = text

    def run(self, hours=0):
        return refresh.run(self, CITIES, NOW + timedelta(hours=hours), self.get)


@pytest.fixture
def world():
    return World()


def test_saves_every_product_untouched_then_nothing_new(world):
    assert world.run() == {"saved": 6, "problems": []}
    saved = json.loads(world.raw["raw/source=nws_official/product=grid/ingest_date=2026-12-20/a_20261220T150700Z.json.gz"])
    assert json.loads(saved["body"]) == {"properties": world.grid} and saved["meta"]["issued_at"] == "u1"
    world.periods["generatedAt"] = "g2"
    assert world.run(1)["saved"] == 0


def test_dropped_past_hours_are_not_a_new_forecast(world):
    world.run()
    del world.periods["periods"][0], world.grid["temperature"]["values"][0]
    world.periods["periods"][0]["startTime"] = "shortened"
    assert world.run(1)["saved"] == 0


def test_new_issue_time_or_silent_correction_is_saved(world):
    world.run()
    world.grid["updateTime"] = "u2"
    assert world.run(1)["saved"] == 2
    world.periods["periods"][5]["temperature"] = 99
    assert world.run(2)["saved"] == 4


def test_one_city_down_keeps_its_last_good_forecast(world):
    world.run()
    world.down = ("/points/3.",)
    world.periods["updateTime"] = "u2"
    assert world.run(1)["saved"] == 2
    cities = world.data["live/current.json"]["cities"]
    assert cities["a"]["forecast"]["issued_at"] == "u2"
    assert cities["b"]["forecast"]["updated_at"] == NOW.isoformat(timespec="seconds")


def test_total_outage_fails_the_run_and_keeps_old_data(world):
    world.run()
    world.down = ("http",)
    with pytest.raises(RuntimeError):
        world.run(1)
    assert len(world.data["live/current.json"]["cities"]["a"]["forecast"]["periods"]) == 14


def test_changed_format_is_still_archived_but_not_shown(world):
    world.run()
    world.periods = {"renamed": []}
    with pytest.raises(RuntimeError):
        world.run(1)
    assert len(world.raw) == 6 + 4
    assert world.data["live/current.json"]["cities"]["a"]["forecast"]["issued_at"] == "u1"


def test_impossible_temperature_is_archived_but_not_shown(world):
    world.run()
    world.periods["periods"][3]["temperature"] = 400
    with pytest.raises(RuntimeError):
        world.run(1)
    assert world.data["live/current.json"]["cities"]["a"]["forecast"]["periods"][3]["temp_f"] == 33


def test_hourly_values_are_expanded_converted_and_never_invented(world):
    world.run()
    hourly = world.data["live/current.json"]["cities"]["a"]["hourly"]
    assert hourly["start"] == "2026-12-20T15:00:00+00:00" and len(hourly["temp_f"]) == 60
    assert hourly["temp_f"][0] == 37  # the entry that starts at 15:00 is 3 C
    assert hourly["temp_f"][-1] is None and hourly["wind_mph"] == [None] * 60
    # The total that ended at 12:00 is over; the one still running keeps its whole span
    assert hourly["snow_in"] == [{"start": "2026-12-20T12:00:00+00:00", "hours": 6, "amount": 1.0}]


def test_a_changed_unit_is_not_shown_but_the_forecast_still_is(world):
    world.run()
    world.grid["temperature"]["uom"] = "wmoUnit:K"
    world.periods["updateTime"] = "u2"
    assert any("unit is wmoUnit:K" in p for p in world.run(1)["problems"])
    city = world.data["live/current.json"]["cities"]["a"]
    assert city["forecast"]["issued_at"] == "u2" and city["hourly"]["updated_at"] == NOW.isoformat(timespec="seconds")
