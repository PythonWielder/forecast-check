`parquet.duckdb_extension.wasm` is DuckDB's own signed Parquet reader for DuckDB-Wasm 1.32.0 (DuckDB v1.4.3, MIT license).
It is kept here so the Explore page never downloads code from another site. DuckDB checks the signature when it loads.

    source  https://extensions.duckdb.org/v1.4.3/wasm_eh/parquet.duckdb_extension.wasm
    sha256  22765c8f7dc741cda2b571a66ac7bb355295d7d69a6c37e5315b265672984f55

It must match the DuckDB version. When upgrading `@duckdb/duckdb-wasm`, replace it and the version in `build.mjs`.
