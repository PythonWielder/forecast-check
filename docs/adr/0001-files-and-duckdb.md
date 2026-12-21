# 1. Parquet files and DuckDB instead of a database or cube server

Decided 2026-12-20.

**Situation.** The results are about 2 million rows, change once a day and are read by a website few people visit at once.

**Decision.** Store results as Parquet and JSON files. DuckDB builds them inside a scheduled job.

**Result.** Nothing runs or costs money between updates, and any version can be rebuilt. In return, updates need their own merge rules, which are tested to equal a full rebuild.
