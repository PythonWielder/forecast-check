"""The whole daily pipeline against a made-up world: values, gaps, outages, late data and format changes."""
import gzip
import json
import shutil
from datetime import date, datetime, timedelta, timezone

import duckdb
import pytest

import world
from pipeline import collect, transform
from pipeline.store import FolderStore

START = date(2026, 2, 20)  # the run crosses the March clock change
DAYS = 30
EAST, CENTRAL = world.CITIES


def backfill(root):
    store, now = FolderStore(root), datetime(START.year, START.month, START.day)
    stamp, last = f"{now.isoformat()}+00:00", START - timedelta(days=1)
    for city in world.CITIES:
        for source, product, url in (
            ("ghcn_daily", "daily", collect.ghcn_url(city, "2008-01-01", last)),
            ("iem_asos", "reports", collect.asos_url(city, "2009-12-30", last)),
            ("openmeteo_gfs", "previous_runs", collect.openmeteo_url(city, "2025-12-01", last)),
            ("iem_mos", "GFS", collect.mos_url("GFS")(city, "2025-12-01", last)),
            ("iem_mos", "MEX", collect.mos_url("MEX")(city, "2025-12-01", last)),
        ):
            store.write_raw(f"raw/source={source}/product={product}/ingest_date=backfill/{city['city_key']}_all.json.gz",
                            collect.record(city, product, url, world.answer(url, now), stamp))


def save_official(root, at):
    """What the hourly job would have archived just after this hour."""
    for city in world.CITIES:
        issued, bodies = world.official(city, at)
        for product, body in bodies.items():
            meta = {"city_key": city["city_key"], "product": product, "issued_at": issued, "fetched_at": f"{at.isoformat()}+00:00", "url": "", "sha256": ""}
            FolderStore(root).write_raw(f"raw/source=nws_official/product={product}/ingest_date={at.date()}/{city['city_key']}_{at:%Y%m%dT%H%M%SZ}.json.gz",
                                        json.dumps({"meta": meta, "body": json.dumps(body)}))


def one_day(root, day, spoil=lambda url, text: text, collecting=True, transforming=True, times=1):
    for hour in (9, 21):
        save_official(root, datetime(day.year, day.month, day.day, hour, 7))
    for i in range(times):
        now = datetime(day.year, day.month, day.day, 23, 20 + i, tzinfo=timezone.utc)
        if collecting:
            try:
                collect.run(FolderStore(root), world.CITIES, now, lambda url: spoil(url, world.answer(url, now.replace(tzinfo=None))), lambda s: None)
            except RuntimeError:
                pass  # nothing reachable: the next run catches up
        if transforming:
            transform.run(root, world.CITIES, now)


def facts(root):
    """Everything except which copy a value came from."""
    manifest = json.loads((root / "marts/v1/manifest.json").read_text())
    path = root / manifest["files"]["fact_verification.parquet"].lstrip("/")
    return duckdb.sql(f"SELECT * EXCLUDE (raw_key) FROM '{path.as_posix()}' ORDER BY ALL").fetchall()


def days():
    return [START + timedelta(days=n) for n in range(DAYS)]


@pytest.fixture(scope="module")
def clean(tmp_path_factory):
    root = tmp_path_factory.mktemp("clean")
    backfill(root)
    transform.run(root, world.CITIES, datetime(START.year, START.month, START.day, tzinfo=timezone.utc), rebuild=True)
    for day in days():
        one_day(root, day)
    return root


def test_thirty_bad_days_end_the_same_as_thirty_good_ones(clean, tmp_path):
    """One source down for 4 days, a changed format for 3, two fully missed days, a day run three times, a dead collector, a dead transform."""
    backfill(tmp_path)
    transform.run(tmp_path, world.CITIES, datetime(START.year, START.month, START.day, tzinfo=timezone.utc), rebuild=True)

    def outage(url, text):
        if "ncei" in url or "open-meteo" in url:
            raise OSError("source down")
        return text

    def new_format(url, text):
        return text.replace("runtime,ftime", "run_time,valid_time") if "mos.py" in url else text

    def dead(url, text):
        raise OSError("everything down")
    for n, day in enumerate(days()):
        if n in (3, 4, 5, 6):
            one_day(tmp_path, day, outage)
        elif n in (9, 10, 11):
            one_day(tmp_path, day, new_format)
        elif n in (14, 15):
            one_day(tmp_path, day, collecting=False, transforming=False)
        elif n == 18:
            one_day(tmp_path, day, times=3)
        elif n == 20:
            one_day(tmp_path, day, dead)
        elif n in (22, 23):
            one_day(tmp_path, day, transforming=False)
        else:
            one_day(tmp_path, day)
        if n == 10:  # the changed files are kept and reported, and the rest is still published
            state = json.loads((tmp_path / "state/transform.json").read_text())["runs"][str(day)]
            assert state["ok"] and state["set_aside"]
    assert facts(tmp_path) == facts(clean)


def test_a_rebuild_from_raw_gives_the_same_answer_as_daily_updates(clean, tmp_path):
    before = facts(clean)
    shutil.copytree(clean / "raw", tmp_path / "raw")
    last = days()[-1]
    transform.run(tmp_path, world.CITIES, datetime(last.year, last.month, last.day, 23, 50, tzinfo=timezone.utc), rebuild=True)
    assert facts(tmp_path) == before


def test_every_source_reaches_the_results(clean):
    manifest = json.loads((clean / "marts/v1/manifest.json").read_text())
    assert set(manifest["sources"]) == {s[0] for s in transform.SOURCES}
    got = {(r[0], r[4]) for r in facts(clean)}
    assert got == {(s[0], lead) for s in transform.SOURCES for lead in range(1, 8)}
    official = [r for r in facts(clean) if r[0] == "nws_official"]
    assert {r[8] for r in official} == {"live"} and all(r[6].date() == r[3] - timedelta(days=r[4]) for r in official)


def test_a_failed_check_publishes_nothing(clean, tmp_path):
    shutil.copytree(clean, tmp_path / "x")
    root, day = tmp_path / "x", days()[-1] + timedelta(days=1)
    before = (root / "marts/v1/manifest.json").read_text()
    manifest = json.loads(before)
    manifest["sources"]["nws_mos"]["rows"] *= 2  # as if half the rows had vanished
    (root / "marts/v1/manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(RuntimeError, match="1%"):
        transform.run(root, world.CITIES, datetime(day.year, day.month, day.day, 23, tzinfo=timezone.utc))
    assert json.loads((root / "marts/v1/manifest.json").read_text()) == manifest
    assert json.loads((root / "state/transform.json").read_text())["runs"][str(day)]["ok"] is False


def table(db, rows):
    db.execute(f"CREATE TABLE forecast ({transform.FORECAST}); CREATE TABLE observation ({transform.OBSERVATION})")
    for name in ("forecast", "observation"):
        transform.load(db, name, rows[name])


def small(value=lambda d: 50.0, first=date(1991, 1, 1), last=date(2025, 1, 12), extra=()):
    """One city with daily highs since 1991 and a GFS forecast from December 20, 2024."""
    observed, forecast = [], list(extra)
    while first <= last:
        observed.append(("east", first, "daily", "temp_max", value(first), "2026-01-01", "raw/o"))
        if first >= date(2024, 12, 20):
            forecast.append(("openmeteo_gfs", "east", "daily", "temp_max", first, 1, 40.0, None, "fixed_offset", "archive", "2026-01-01", "raw/f"))
        first += timedelta(days=1)
    db = duckdb.connect()
    table(db, {"forecast": forecast, "observation": observed})
    transform.build(db, [EAST])
    return db


def test_normals_never_see_the_targets_year():
    """Each year's own number is its temperature, so any leak shows. Late December and early January are the risky dates."""
    db = small(lambda d: float(d.year - 1960))
    rows = db.execute("SELECT target_date, forecast_value FROM fact_verification WHERE source_key = 'climatology' AND lead_days = 1").fetchall()
    assert len(rows) > 20
    for target, value in rows:
        used = []
        for year in range(1991, target.year):
            middle = target.replace(year=year)
            used += [d.year - 1960 for k in range(-7, 8) if (d := middle + timedelta(days=k)).year < target.year and d >= date(1991, 1, 1)]
        assert value == pytest.approx(sum(used) / len(used))


def test_persistence_uses_the_last_day_complete_at_issue_time():
    db = small(lambda d: float((d - date(1991, 1, 1)).days % 97))
    rows = db.execute("SELECT target_date, lead_days, forecast_value FROM fact_verification WHERE source_key = 'persistence'").fetchall()
    assert rows and all(v == (t - timedelta(days=lead + 1) - date(1991, 1, 1)).days % 97 for t, lead, v in rows)


def test_our_own_copy_beats_ndfd_and_nothing_else_fills_a_gap():
    def official(day, value, method):
        return ("nws_official", "east", "daily", "temp_max", day, 2, value, None, "issue_date", method, "2026-01-01", "raw/n")
    first, second, third = (date(2025, 1, d) for d in (3, 4, 5))
    db = small(extra=[official(first, 10.0, "live"), official(first, 20.0, "ndfd"), official(second, 30.0, "ndfd")])
    got = db.execute("SELECT target_date, forecast_value, ingest_method FROM fact_verification WHERE source_key = 'nws_official' ORDER BY 1").fetchall()
    assert got == [(first, 10.0, "live"), (second, 30.0, "ndfd")]
    assert db.execute("SELECT count(*) FROM fact_verification WHERE source_key = 'openmeteo_gfs' AND target_date = ?", [third]).fetchone()[0] == 1


def test_the_newest_copy_of_a_value_wins_in_any_order(tmp_path):
    def noaa(name, fetched, high, flag=""):
        url = "https://x/?dataTypes=TMAX"
        body = json.dumps([{"DATE": "2025-01-01", "TMAX": high, "TMAX_ATTRIBUTES": f",{flag},W"}])
        return f"raw/source=ghcn_daily/product=daily/ingest_date=2025-01-0{name}/east_{name}.json.gz", json.dumps({"meta": {"city_key": "east", "product": "daily", "fetched_at": fetched, "url": url}, "body": body})
    old, new = noaa(1, "2025-01-02T00:00:00+00:00", "50"), noaa(2, "2025-01-09T00:00:00+00:00", "60")
    withdrawn = noaa(3, "2025-01-12T00:00:00+00:00", "60", "X")
    for i, (files, expected) in enumerate((([old, new], 60.0), ([new, old], 60.0), ([old, new, withdrawn], None))):
        root = tmp_path / str(i)
        for key, text in files:  # one at a time, as daily updates would see them
            path = root / key
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(gzip.compress(text.encode()))
            db = duckdb.connect()
            transform.curate(db, root, transform.Reader(root / "raw", [EAST], datetime(2025, 1, 13, tzinfo=timezone.utc)))
        assert db.execute("SELECT value FROM observation").fetchall() == [(expected,)]


def test_published_history_keeps_gaps_as_gaps(tmp_path):
    db = duckdb.connect()
    days = [(date(2024, 5, d), v, s) for d, v, s in ((1, 50.4, None), (2, 51.0, 1.5), (4, None, None))]
    table(db, {"forecast": [], "observation": [("east", d, "daily", k, v, "", "") for d, high, snow in days for k, v in (("temp_max", high), ("snow", snow))]})
    got = transform.observed_history(db, "east")
    assert (got["start"], got["high"], list(got["snow"])) == ("2024-05-01", [50, 51, None, None], [None, 1.5, None, None])


def test_comparisons_are_matched_and_an_ended_source_leaves_them(clean):
    manifest = json.loads((clean / "marts/v1/manifest.json").read_text())
    cells = json.loads((clean / manifest["files"]["accuracy.json"].lstrip("/")).read_text())
    assert {c["source_key"] for c in cells} == {"nws_mos", "openmeteo_gfs", "persistence", "climatology"}
    counts = {}
    for c in cells:
        counts.setdefault((c["city_key"], c["variable_key"], c["lead_days"]), set()).add(c["n"])
    assert all(len(n) == 1 for n in counts.values())
    db = duckdb.connect()
    path = (clean / manifest["files"]["fact_verification.parquet"].lstrip("/")).as_posix()
    db.execute(f"CREATE TABLE fact_verification AS SELECT * FROM '{path}' WHERE source_key <> 'nws_mos' OR target_date < (SELECT max(target_date) - 20 FROM '{path}')")
    assert {c["source_key"] for c in transform.accuracy_summary(db)} == {"openmeteo_gfs", "persistence", "climatology"}
    tracks = json.loads((clean / manifest["files"]["track.json"].lstrip("/")).read_text())
    assert tracks and {t["lead_days"] for t in tracks} == set(range(1, 8))


def test_an_airport_value_outside_noaas_record_is_not_scored():
    db, d = duckdb.connect(), date(2025, 6, 2)
    rows = [(d, "daily", "temp_max", 80.0), (d, "day", "temp_max", 83.0), (d + timedelta(days=1), "day", "temp_max", 99.0),  # no record yet for the 3rd
            (d - timedelta(days=1), "daily", "temp_min", 50.0), (d, "daily", "temp_min", 60.0), (d, "night", "temp_min", 49.0),
            (d + timedelta(days=1), "daily", "temp_min", None), (d + timedelta(days=1), "night", "temp_min", 40.0)]  # half a record is no evidence
    table(db, {"forecast": [], "observation": [("east", *r, "", "") for r in rows]})
    db.execute(transform.FACT_SQL.split("CREATE TABLE target")[0])
    assert db.execute("SELECT period, value FROM observed WHERE period <> 'daily' ORDER BY 2").fetchall() == [("night", 40.0), ("night", 49.0), ("day", 99.0)]
