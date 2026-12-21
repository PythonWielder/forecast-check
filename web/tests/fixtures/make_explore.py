"""Make explore.parquet (the newest year of real results) and explore.json (what the pipeline's own charts say about that year).

    python web/tests/fixtures/make_explore.py [data folder] [whole]     after a pipeline run. `whole` writes every year to build/explore instead
"""
import json
import sys
from pathlib import Path

import duckdb

root = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(root))
from pipeline import transform  # noqa: E402

whole = "whole" in sys.argv
data = Path(next((a for a in sys.argv[1:] if a != "whole"), root / "data"))
out = root / "build/explore" if whole else Path(__file__).parent
out.mkdir(parents=True, exist_ok=True)
files = json.loads((data / "marts/v1/manifest.json").read_text())["files"]
db = duckdb.connect()
for name in ("fact_verification", "dim_source", "dim_date"):
    source = f"read_parquet('{data.as_posix()}{files[name + '.parquet']}')"
    recent = f"WHERE target_date > (SELECT max(target_date) - 365 FROM {source})" if name == "fact_verification" and not whole else ""
    db.execute(f"CREATE TABLE {name} AS FROM {source} {recent}")
db.execute(next(s for s in transform.FACT_SQL.split(";") if "CREATE TABLE agg_cube" in s))
db.execute(f"COPY ({transform.EXPLORE_SQL}) TO '{(out / 'explore.parquet').as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD, COMPRESSION_LEVEL 12)")


def average(rows, total, by, scale=1):
    sums = {}
    for r in rows:
        s = sums.setdefault("|".join(str(r[k]) for k in by), [0, 0])
        s[0] += r[total] * scale
        s[1] += r["n"]
    return {k: round(a / n, 4) for k, (a, n) in sorted(sums.items())}


charts = transform.chart_data(db)
highs = [r for r in charts["official"] if r["variable_key"] == "temp_max"]
(out / "explore.json").write_text(json.dumps({
    "lead": average(highs, "sum_abs_error", ("lead_days", "source_key")),
    "city": average([r for r in highs if r["lead_days"] == 3], "sum_abs_error", ("city_key", "source_key")),
    "month": average([r for r in charts["bias"] if r["variable_key"] == "temp_max"], "sum_error", ("month", "source_key")),
    "rain": average(charts["rain"], "sum_observed", ("chance", "source_key"), 100),
    "worst": max(round(abs(r["forecast_value"] - r["observed_value"]), 1) for r in transform.biggest_misses(db)),
    "rows": db.execute(f"SELECT count(*) FROM ({transform.EXPLORE_SQL})").fetchone()[0],
}, indent=1) + "\n", encoding="utf-8", newline="\n")
