"""Daily job: judge the last day, write live/pipeline.json for the Pipeline page, and email only when it matters.

Emails: broken for 3 days, recovered, first 7 good days in a row, and one short summary each quarter.
It reads what the other jobs leave behind, so a job that never ran is noticed too.
"""
import json
import os
from datetime import date, datetime, timedelta, timezone

STATE_KEY = "state/health.json"
PAGE_KEY = "live/pipeline.json"
BROKEN_AFTER = timedelta(days=3)
FIX = "Read PROGRESS.md and docs/OPERATIONS.md in forecast-check. {what} Find out why, fix it, test it, and catch up any missed days."


def when(text):
    at = datetime.fromisoformat(text)
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def parts(live, collect, transform, started):
    """{name: (last good time, is data being lost meanwhile)} for everything that can break."""
    updated = [(c.get("forecast") or {}).get("updated_at") for c in (live or {}).get("cities", {}).values()]
    out = {"The hourly official forecast": (min(map(when, updated)) if updated and all(updated) else started, True)}
    names = {n for run in collect["runs"].values() for n in run["sources"]}
    for name in sorted(names):
        good = [when(run["at"]) for run in collect["runs"].values() if (s := run["sources"].get(name)) and s["good"] == s["of"]]
        out[name] = (max(good, default=started), False)
    if not names:
        out["The daily download"] = (started, False)
    out["The daily update"] = (when(transform["last_good"]) if transform.get("last_good") else started, False)
    return out


def day_status(day, collect, transform):
    """One square of the calendar."""
    got, built = collect["runs"].get(day), transform["runs"].get(day)
    if not got and not built:
        return {"date": day, "status": "missed", "note": "No run"}
    notes = [f"{name}: {s['good']} of {s['of']} cities" for name, s in (got or {"sources": {}})["sources"].items() if s["good"] < s["of"]]
    if not got:
        notes.append("No download")
    if not built or not built["ok"]:
        notes.append("Results not updated" + (": " + "; ".join(built["failed_checks"]) if built and built.get("failed_checks") else ""))
    if built and built.get("set_aside"):
        notes.append(f"{len(built['set_aside'])} files set aside")
    return {"date": day, "status": "partial" if notes else "good", "note": "; ".join(notes) or "Every source, every city"}


def run(store, send, now=None):
    now = now or datetime.now(timezone.utc)
    today = now.date()
    state = store.read_json(STATE_KEY) or {"started": now.isoformat(), "alerted": {}, "quarter": quarter(today), "first_week": False}
    collect = store.read_json("state/collect.json") or {"runs": {}}
    transform = store.read_json("state/transform.json") or {"runs": {}}
    manifest = store.read_json("marts/v1/manifest.json") or {"sources": {}, "checks": {}}
    live = store.read_json("live/current.json")

    working = parts(live, collect, transform, when(state["started"]))
    for name, (good, losing) in working.items():
        broken = now - good >= BROKEN_AFTER
        if broken and name not in state["alerted"]:
            loss = ("Yes. Official forecasts cannot be downloaded again later, so each day leaves a gap. NDFD, NOAA's archive, can fill part of it."
                    if losing else "No. The source keeps its history, and missed days are caught up once this works again.")
            send(f"Forecast Check: {name} has been broken for 3 days",
                 f"What broke: {name}. It last worked on {good:%B %d, %Y at %H:%M} UTC.\n\nIs data being lost? {loss}\n\n"
                 f"The site stays up and shows how old its data is.\n\nPaste into Claude Code:\n{FIX.format(what=f'{name} stopped working on {good:%Y-%m-%d}.')}")
            state["alerted"][name] = good.isoformat()
        elif not broken and name in state["alerted"]:
            send(f"Forecast Check: {name} is working again",
                 f"{name} works again. It had last worked on {when(state['alerted'].pop(name)):%B %d, %Y}. Nothing to do.")

    started = when(state["started"]).date()
    shown = [(today - timedelta(days=n)).isoformat() for n in range(119, -1, -1) if today - timedelta(days=n) >= started]
    days = [day_status(d, collect, transform) for d in shown]
    if not state["first_week"] and len(days) >= 7 and all(d["status"] == "good" for d in days[-7:]):
        send("Forecast Check: 7 good days in a row", "Every source arrived for every city, and every check passed, for 7 days without anyone touching it.\n\nNothing to do.")
        state["first_week"] = True
    if quarter(today) != state["quarter"]:
        recent = days[-92:]
        count = {s: sum(d["status"] == s for d in recent) for s in ("good", "partial", "missed")}
        rows = "\n".join(f"  {s}: {f['rows']:,} rows, through {f['last_date']}" for s, f in manifest["sources"].items())
        send(f"Forecast Check: summary for {state['quarter']}",
             f"Days: {count['good']} good, {count['partial']} partial, {count['missed']} missed.\nBroken now: {', '.join(state['alerted']) or 'nothing'}.\n\n"
             f"Results:\n{rows}\n\nhttps://weather.sharlay.com/pipeline/\n\nThis email also proves that alerts still reach you.")
        state["quarter"] = quarter(today)

    store.write_json(PAGE_KEY, {
        "generated_at": now.isoformat(timespec="seconds"),
        "parts": [{"name": n, "last_good": g.isoformat(timespec="seconds")} for n, (g, _) in working.items()],
        "results_at": transform.get("last_good"), "checks": manifest["checks"], "sources": manifest["sources"], "days": days,
    })
    store.write_json(STATE_KEY, state)
    print(json.dumps({"today": days[-1], "alerted": list(state["alerted"])}))


def quarter(day: date):
    return f"{day.year} Q{(day.month + 2) // 3}"


def handler(event, context):
    import boto3
    from store import S3Store

    def send(subject, message):
        boto3.client("sns").publish(TopicArn=os.environ["ALERTS"], Subject=subject[:100], Message=message)
    run(S3Store(None, os.environ["DATA_BUCKET"]), send)
