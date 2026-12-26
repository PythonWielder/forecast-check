"""The collector's catch-up, the email rules, and the S3 side of the transform."""
import json
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import world
from pipeline import collect, health, parse, transform
from pipeline.store import FolderStore

NOW = datetime(2026, 3, 1, 15, 20, tzinfo=timezone.utc)


def spans(urls, part):
    out = []
    for u in urls:
        if part in u:
            q = world.parse_qs(world.urlparse(u).query)
            out.append((q.get("start_date", q.get("startDate", q.get("sts")))[0][:10], q.get("end_date", q.get("endDate", q.get("ets")))[0][:10]))
    return out


def collected(store, now, get):
    urls = []

    def spy(url):
        urls.append(url)
        return get(url)
    try:
        problems = collect.run(store, world.CITIES[:1], now, spy, lambda s: None)
    except RuntimeError:
        problems = ["all"]
    return urls, problems


def test_an_outage_is_caught_up_in_steps(tmp_path):
    store = FolderStore(tmp_path)

    def good(url):
        return world.answer(url, NOW.replace(tzinfo=None))
    urls, _ = collected(store, NOW, good)
    assert spans(urls, "open-meteo") == [("2026-02-24", "2026-03-01")]

    def down(url):
        raise OSError("down")
    later = NOW + timedelta(days=100)
    assert collected(store, later - timedelta(days=1), down)[1]
    urls, _ = collected(store, later, good)
    assert spans(urls, "open-meteo") == [("2026-02-24", "2026-04-30")]  # 60 new days at most
    urls, _ = collected(store, later + timedelta(days=1), good)
    assert spans(urls, "open-meteo") == [("2026-04-25", "2026-06-10")]


def test_a_changed_format_is_saved_but_not_counted_as_good(tmp_path):
    store = FolderStore(tmp_path)
    _, problems = collected(store, NOW, lambda url: "<html>moved</html>" if "ncei" in url else world.answer(url, NOW.replace(tzinfo=None)))
    assert len(problems) == 1 and len(list(parse.raw_paths(tmp_path / "raw", "ghcn_daily"))) == 1
    state = store.read_json(collect.STATE_KEY)
    assert "ghcn_daily/daily/east" not in state["good_through"]
    assert state["runs"]["2026-03-01"]["sources"]["NOAA daily records"]["good"] == 0


def test_a_source_that_hangs_does_not_take_the_rest_down(tmp_path):
    """December 24, 2026: NOAA stopped answering, the job ran out of time twice, and the cost breaker paused it."""
    store, clock, asked = FolderStore(tmp_path), [0], []

    def get(url):
        asked.append(url)
        if "ncei" in url:
            clock[0] += 130
            raise TimeoutError("timed out")
        return world.answer(url, NOW.replace(tzinfo=None))
    collect.run(store, world.CITIES, NOW, get, lambda s: None, lambda: clock[0])
    sources = store.read_json(collect.STATE_KEY)["runs"]["2026-03-01"]["sources"]
    assert sum("ncei" in u for u in asked) == 1
    assert sources.pop("NOAA daily records")["good"] == 0
    assert len(sources) == 4 and all(s["good"] == s["of"] == len(world.CITIES) for s in sources.values())


def test_three_failed_runs_stay_under_the_cost_breaker(tmp_path):
    clock = [0]

    def get(url):
        clock[0] += 130
        raise TimeoutError("timed out")
    for _ in range(3):
        with pytest.raises(RuntimeError):
            collect.run(FolderStore(tmp_path), world.CITIES, NOW, get, lambda s: clock.__setitem__(0, clock[0] + s), lambda: clock[0])
    assert clock[0] < 1500


def test_a_run_that_is_cut_off_keeps_what_it_got(tmp_path):
    store = FolderStore(tmp_path)

    def get(url):
        if "ncei" in url:
            raise KeyboardInterrupt  # stands in for the job being stopped
        return world.answer(url, NOW.replace(tzinfo=None))
    with pytest.raises(KeyboardInterrupt):
        collect.run(store, world.CITIES, NOW, get, lambda s: None)
    state = store.read_json(collect.STATE_KEY)
    assert state["good_through"]["openmeteo_gfs/previous_runs/east"] == "2026-03-01"
    assert state["runs"]["2026-03-01"]["sources"]["NOAA daily records"] == {"good": 0, "of": len(world.CITIES)}


def test_one_address_is_not_retried_for_long(monkeypatch):
    clock, calls = [0], []

    def hang(request, timeout):
        calls.append(timeout)
        clock[0] += timeout
        raise TimeoutError("timed out")
    monkeypatch.setenv("USER_AGENT", "test")
    monkeypatch.setattr(collect.urllib.request, "urlopen", hang)
    monkeypatch.setattr(collect.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(collect.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))
    with pytest.raises(TimeoutError):
        collect.fetch("https://example.invalid")
    assert len(calls) == 2 and clock[0] <= 130


class Inbox(list):
    def __call__(self, subject, message):
        self.append((subject, message))


def live_for(store, day, hourly=True, gfs=True, results=True):
    """Leave behind what a day's jobs would."""
    stamp = day.isoformat()
    if hourly:
        store.write_json("live/current.json", {"cities": {"east": {"forecast": {"updated_at": stamp}}}})
    c = store.read_json("state/collect.json") or {"runs": {}}
    c["runs"][str(day.date())] = {"at": stamp, "sources": {"GFS model": {"good": int(gfs), "of": 1}, "MOS": {"good": 1, "of": 1}}}
    store.write_json("state/collect.json", c)
    t = store.read_json("state/transform.json") or {"runs": {}}
    t["runs"][str(day.date())] = {"at": stamp, "ok": results, "set_aside": []}
    if results:
        t["last_good"] = stamp
    store.write_json("state/transform.json", t)


def test_emails_are_rare_and_say_what_to_do(tmp_path):
    store, inbox = FolderStore(tmp_path), Inbox()

    def day(n, **kw):
        at = NOW + timedelta(days=n)
        if kw.pop("run", True):
            live_for(store, at - timedelta(hours=1), **kw)
        before = len(inbox)
        health.run(store, inbox, at)
        return [s for s, _ in inbox[before:]]
    assert day(0) == []
    assert day(1, gfs=False) == day(2, gfs=False) == []  # a short outage is nobody's business
    assert day(3, gfs=False) == ["Forecast Check: GFS model has been broken for 3 days"]
    assert "Is data being lost? No." in inbox[-1][1] and "Paste into Claude Code" in inbox[-1][1]
    assert day(4, gfs=False) == []  # once, not daily
    assert day(5) == ["Forecast Check: GFS model is working again"]
    assert [day(n) for n in range(6, 12)] == [[], [], [], [], [], ["Forecast Check: 7 good days in a row"]]
    assert day(12) == []
    assert day(13, hourly=False) == day(14, hourly=False) == []
    assert day(15, hourly=False) == ["Forecast Check: The hourly official forecast has been broken for 3 days"]
    assert "Is data being lost? Yes." in inbox[-1][1]
    # Nothing runs at all: every part is reported once
    day(16)
    assert day(17, run=False) == [] and day(18, run=False) == []
    assert len(day(19, run=False)) == 4 and day(20, run=False) == []
    page = store.read_json(health.PAGE_KEY)
    assert [d["status"] for d in page["days"][:6]] == ["good", "partial", "partial", "partial", "partial", "good"] and page["days"][-1]["status"] == "missed"
    assert [s for s in day(31) if "summary" in s] == ["Forecast Check: summary for 2026 Q1"]
    assert day(32) == []


def test_a_job_that_never_ran_is_reported(tmp_path):
    inbox = Inbox()
    for n in range(4):
        health.run(FolderStore(tmp_path), inbox, NOW + timedelta(days=n))
    assert {s.split(": ")[1] for s, _ in inbox} == {f"The {x} has been broken for 3 days" for x in ("hourly official forecast", "daily download", "daily update")}


class FakeS3:
    """Just enough S3, kept in a folder per bucket."""

    def __init__(self, root):
        self.root, self.log = root, []

    def get_paginator(self, _):
        return self

    def paginate(self, Bucket, Prefix, Delimiter=None, StartAfter=""):
        keys = sorted(p.relative_to(self.root / Bucket).as_posix() for p in (self.root / Bucket).rglob("*") if p.is_file())
        keys = [k for k in keys if k.startswith(Prefix) and k > StartAfter]
        if Delimiter:
            yield {"CommonPrefixes": [{"Prefix": p} for p in sorted({Prefix + k[len(Prefix):].split("/")[0] + "/" for k in keys if "/" in k[len(Prefix):]})]}
        else:
            yield {"Contents": [{"Key": k} for k in keys]}

    def download_file(self, bucket, key, path):
        shutil.copy(self.root / bucket / key, path)

    def upload_file(self, path, bucket, key, ExtraArgs):
        self.log.append(key)
        (self.root / bucket / key).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(path, self.root / bucket / key)

    def delete_object(self, Bucket, Key):
        (self.root / Bucket / Key).unlink()


def test_the_lambda_updates_from_s3_and_publishes_the_manifest_last(tmp_path):
    import test_transform as t
    sys.path.insert(0, str(Path(transform.__file__).parent))
    import job
    s3, start = FakeS3(tmp_path), datetime(t.START.year, t.START.month, t.START.day, tzinfo=timezone.utc)
    t.backfill(tmp_path / "data")
    transform.run(tmp_path / "data", world.CITIES, start, rebuild=True)
    (tmp_path / "data/raw").rename(tmp_path / "raw-files")
    (tmp_path / "rawb").mkdir()
    (tmp_path / "raw-files").rename(tmp_path / "rawb/raw")
    for n in range(4):
        day = t.START + timedelta(days=n)
        t.one_day(tmp_path / "rawb", day, transforming=False)
        s3.log.clear()
        job.run(s3, "rawb", "data", world.CITIES, tmp_path / "work", datetime(day.year, day.month, day.day, 23, 30, tzinfo=timezone.utc))
        assert s3.log[-2:] == ["marts/v1/manifest.json", "state/transform.json"]
    assert not any("raw/" in k for k in s3.log)
    versions = [p for p in (tmp_path / "data/marts/v1").iterdir() if p.is_dir() and any(p.iterdir())]
    assert len(versions) == transform.KEEP_VERSIONS
    assert any(r[0] == "nws_official" for r in t.facts(tmp_path / "data"))
    # A failed run records itself and publishes nothing
    manifest = json.loads((tmp_path / "data/marts/v1/manifest.json").read_text())
    manifest["sources"]["nws_mos"]["rows"] *= 2
    (tmp_path / "data/marts/v1/manifest.json").write_text(json.dumps(manifest))
    s3.log.clear()
    with pytest.raises(RuntimeError):
        job.run(s3, "rawb", "data", world.CITIES, tmp_path / "work", datetime(day.year, day.month, day.day + 1, 23, 30, tzinfo=timezone.utc))
    assert s3.log == ["state/transform.json"]


def test_a_runaway_loop_does_no_work():
    import job
    now = datetime(2026, 12, 20, 15, 40, tzinfo=timezone.utc)
    state = {"runs": {"2026-12-20": {"at": "2026-12-20T15:37:00+00:00", "ok": False}}}
    assert job.too_soon(state, now) and not job.too_soon(state, now + timedelta(minutes=5)) and not job.too_soon({"runs": {}}, now)
