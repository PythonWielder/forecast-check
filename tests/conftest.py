"""DuckDB on one thread: the made-up world is tiny, and test processes running side by side fight over the cores."""
import duckdb

connect = duckdb.connect


def one_thread(*args, **kwargs):
    db = connect(*args, **kwargs)
    db.execute("SET threads = 1")
    return db


duckdb.connect = one_thread
