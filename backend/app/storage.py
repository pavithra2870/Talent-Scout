"""Where run state is kept: SQLite in data/ locally, Postgres (Supabase) when DATABASE_URL is set."""

import sqlite3
from functools import lru_cache

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.store.base import BaseStore

from app.config import ROOT, get_settings

DATA_DIR = ROOT / "data"


@lru_cache
def _pool(url: str):
    """One pool shared by everything: Supabase's session pooler allows only 15 connections."""
    from psycopg.rows import dict_row
    from psycopg_pool import ConnectionPool

    # prepare_threshold=None: Supabase's connection pooler does not support prepared statements.
    return ConnectionPool(url, min_size=1, max_size=4, open=True, check=ConnectionPool.check_connection,
                          kwargs={"autocommit": True, "prepare_threshold": None, "row_factory": dict_row})


def make_store() -> BaseStore:
    """Long-term memory, kept across runs."""
    url = get_settings().database_url
    if not url:
        from langgraph.store.sqlite import SqliteStore

        DATA_DIR.mkdir(exist_ok=True)
        # Its own file and autocommit, which the SQLite store requires.
        store = SqliteStore(sqlite3.connect(DATA_DIR / "memory.db", check_same_thread=False, isolation_level=None))
        store.setup()
        return store

    from langgraph.store.postgres import PostgresStore

    pool = _pool(url)
    store = PostgresStore(pool)
    store.setup()
    with pool.connection() as connection:  # Supabase serves public tables unless row security is on
        connection.execute("ALTER TABLE store ENABLE ROW LEVEL SECURITY")
    return store


def make_checkpointer() -> BaseCheckpointSaver:
    url = get_settings().database_url
    if not url:
        from langgraph.checkpoint.sqlite import SqliteSaver

        DATA_DIR.mkdir(exist_ok=True)
        return SqliteSaver(sqlite3.connect(DATA_DIR / "scout.db", check_same_thread=False))

    from langgraph.checkpoint.postgres import PostgresSaver

    pool = _pool(url)
    saver = PostgresSaver(pool)
    saver.setup()  # creates the tables the first time
    with pool.connection() as connection:  # run state must not be readable over Supabase's web API
        for table in ("checkpoint_migrations", "checkpoints", "checkpoint_blobs", "checkpoint_writes"):
            connection.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    return saver
