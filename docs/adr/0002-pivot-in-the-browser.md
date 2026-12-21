# 2. Pivoting in the browser instead of through an API

Decided 2026-12-20.

**Situation.** Visitors should be able to slice the data freely. An API would add a server to run, protect and pay for.

**Decision.** The Explore page downloads the fact rows, and DuckDB-Wasm answers both the Perspective pivot table and the SQL box on the visitor's own computer. Every library is served from this site.

**Result.** Free exploring costs nothing per query, and no query can harm the site. The page downloads about 11 MB, so it loads only when opened. Perspective reads fact rows, never the cube, so nothing is counted twice.
