"""Draw the README's charts from the published results, so every number in them can be reproduced.

    python scripts/readme_charts.py data
"""
import json
import sys
from html import escape
from pathlib import Path

import duckdb

PURPLE = "#6b3fa0"

out = Path(sys.argv[1])
manifest = json.loads((out / "marts/v1/manifest.json").read_text())
fact = (out / manifest["files"]["fact_verification.parquet"].lstrip("/")).as_posix()
img = Path(__file__).resolve().parent.parent / "docs/img"
img.mkdir(parents=True, exist_ok=True)
INK, SOFT, LINE, SHEET, BLUE, ORANGE, GRAY = "#1a2747", "#4a5570", "#d3dfe9", "#f3f8fc", "#257de0", "#f47230", "#66718a"
W, H, L, R, T, B = 880, 400, 60, 190, 92, 52


def query(sql):
    return duckdb.sql(sql.replace("FACT", f"'{fact}'")).fetchall()


def text(x, y, value, size=15, fill=SOFT, anchor="start", weight=400):
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" font-weight="{weight}">{escape(str(value))}</text>'


def save(name, title, note, body, height=H):
    (img / f"{name}.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {height}" font-family="system-ui, -apple-system, Segoe UI, sans-serif" role="img" aria-label="{escape(title)}">'
        f'<rect width="{W}" height="{height}" rx="8" fill="{SHEET}"/>' + text(28, 38, title, 21, INK, weight=700) + text(28, 63, note) + "".join(body) + "</svg>\n",
        encoding="utf-8", newline="\n")


def line_chart(name, title, note, series, labels, low, high, step, axis):
    x = lambda i: L + i / (len(labels) - 1) * (W - L - R)
    y = lambda v: H - B - (v - low) / (high - low) * (H - T - B)
    body = []
    v = low
    while v <= high:
        body += [f'<path d="M{L} {y(v):.1f}H{W - R}" stroke="{SOFT if v == 0 and low < 0 else LINE}"/>', text(L - 10, y(v) + 5, f"{v}°", anchor="end")]
        v += step
    body += [text(x(i), H - B + 24, label, anchor="middle") for i, label in enumerate(labels)] + [text((L + W - R) / 2, H - 8, axis, anchor="middle")]
    for label, values, color in series:
        body.append(f'<polyline fill="none" stroke="{color}" stroke-width="2.5" stroke-linejoin="round" points="{" ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(values))}"/>')
        body += [f'<circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="5" fill="{color}" stroke="{SHEET}" stroke-width="2"/>' for i, v in enumerate(values)]
    free = 0.0  # names never overlap: where lines end close together, the lower name moves down
    for label, values, _ in sorted(series, key=lambda s: -s[1][-1]):
        free = max(y(values[-1]) + 5, free + 19)
        body.append(text(x(len(values) - 1) + 14, free, label, fill=INK, weight=500))
    save(name, title, note, body)


first, last, n = query("SELECT min(target_date), max(target_date), count(*) FROM FACT WHERE source_key = 'openmeteo_gfs' AND variable_key = 'temp_max' AND period = 'daily'")[0]
dates = f"{first:%b} {first.day}, {first.year} to {last:%b} {last.day}, {last.year}"


def mae(source):
    # Daytime highs on the same cities, dates and days ahead for every source, as on the site
    return [v for (v,) in query(f"""SELECT avg(abs_error) FILTER (source_key = '{source}') FROM
        (FROM FACT WHERE variable_key = 'temp_max' AND period = 'day' AND source_key <> 'nws_official' QUALIFY count(*) OVER (PARTITION BY city_key, target_date, lead_days) = 4) GROUP BY lead_days ORDER BY lead_days""")]


line_chart("error-by-lead", "How far off is the high, by days ahead?", f"Average miss in °F, five cities, {dates}",
           [("Repeat the last day", mae("persistence"), GRAY), ("Long-term normal", mae("climatology"), GRAY), ("MOS (corrected)", mae("nws_mos"), ORANGE), ("GFS model", mae("openmeteo_gfs"), BLUE)],
           list(range(1, 8)), 0, 12, 2, "Days ahead")

def matched(source):
    # Only cases that the official forecast and both models all made
    return [v for (v,) in query(f"""SELECT avg(abs_error) FILTER (source_key = '{source}') FROM
        (FROM FACT WHERE variable_key = 'temp_max' AND period = 'day' AND source_key IN ('nws_official', 'nws_mos', 'openmeteo_gfs')
         QUALIFY count(*) OVER (PARTITION BY city_key, target_date, lead_days) = 3) GROUP BY lead_days HAVING count(*) >= 300 ORDER BY lead_days""")]


people = {s: matched(s) for s in ("nws_official", "nws_mos", "openmeteo_gfs")}
line_chart("people-and-models", "Do people beat the models?", f"Average miss on the high in °F, five cities, {dates}",
           [("GFS model", people["openmeteo_gfs"], BLUE), ("MOS (corrected)", people["nws_mos"], ORANGE), ("Weather Service", people["nws_official"], PURPLE)],
           list(range(1, len(people["nws_official"]) + 1)), 0, 6, 2, "Days ahead")
print("people", {s: [round(v, 2) for v in m] for s, m in people.items()})

# As on the Accuracy page: highs by day, lows by night, 1 to 7 days ahead together
bias = query("SELECT avg(error) FILTER (variable_key = 'temp_max'), avg(error) FILTER (variable_key = 'temp_min') FROM FACT WHERE source_key = 'openmeteo_gfs' AND period = CASE variable_key WHEN 'temp_max' THEN 'day' WHEN 'temp_min' THEN 'night' END GROUP BY month(target_date) ORDER BY month(target_date)")
line_chart("bias-by-month", "Which way does the model lean?", f"Average error in °F, 1 to 7 days ahead, GFS, {dates}. Below zero is too cold",
           [("Lows", [b for _, b in bias], ORANGE), ("Highs", [a for a, _ in bias], BLUE)],
           "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), -4, 4, 2, "Month")


def bars(name, title, note, rows, unit, top):
    body, y = [], 92
    for label, value in rows:
        width = value / top * 560
        body += [text(178, y + 16, label, fill=INK, anchor="end", weight=500),
                 f'<path d="M190 {y}h{width - 4:.1f}q4 0 4 4v14q0 4 -4 4H190z" fill="{BLUE}"/>', text(200 + width, y + 16, f"{value:.{1 if unit == '°' else 0}f}{unit}", fill=INK, weight=700)]
        y += 38
    save(name, title, note, body, y + 6)


names = {"fort-wayne": "Fort Wayne", "south-bend": "South Bend", "indianapolis": "Indianapolis", "lafayette": "Lafayette", "evansville": "Evansville"}
bars("error-by-city", "Which city is hardest to forecast?", f"Average miss on the high three days ahead, GFS, {dates}",
     [(names[c], v) for c, v in query("""SELECT city_key, avg(abs_error) FILTER (source_key = 'openmeteo_gfs') FROM
         (FROM FACT WHERE variable_key = 'temp_max' AND period = 'day' AND lead_days = 3 AND source_key IN ('nws_official', 'nws_mos', 'openmeteo_gfs')
          QUALIFY count(*) OVER (PARTITION BY city_key, target_date) = 3) GROUP BY 1 ORDER BY 2 DESC""")], "°", 5)
rain_from = query("SELECT min(target_date) FROM FACT WHERE source_key = 'openmeteo_gfs' AND variable_key = 'precip_event'")[0][0]
bars("rain-when-forecast", "When the model calls for rain, does it rain?", f"Share of predicted wet days that were wet, GFS, {rain_from:%b %Y} to {last:%b %Y}",
     [(f"{d} day{'s' if d > 1 else ''} ahead", 100 * v) for d, v in query("SELECT lead_days, avg(observed_value) FROM FACT WHERE source_key = 'openmeteo_gfs' AND variable_key = 'precip_event' AND period = 'daily' AND forecast_value = 1 GROUP BY 1 ORDER BY 1")], "%", 100)
print(query("SELECT source_key, period = 'daily' AS daily, count(*) FROM FACT GROUP BY ALL ORDER BY ALL"))
print("cities", query("SELECT city_key, round(avg(abs_error) FILTER (source_key = 'openmeteo_gfs'), 2) FROM (FROM FACT WHERE variable_key = 'temp_max' AND period = 'day' AND lead_days = 3 AND source_key IN ('nws_official', 'nws_mos', 'openmeteo_gfs') QUALIFY count(*) OVER (PARTITION BY city_key, target_date) = 3) GROUP BY 1 ORDER BY 2 DESC"))
print("bias", [(round(a, 1), round(b, 1)) for a, b in bias])
print({s: [round(v, 2) for v in mae(s)] for s in ("openmeteo_gfs", "nws_mos", "climatology", "persistence")})
