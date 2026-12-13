"""Finished briefs, so past runs can be reopened without calling any API.

Lives in the same database as the run state: SQLite locally, Postgres when DATABASE_URL is set.
"""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from app.config import get_settings
from app.storage import DATA_DIR

CREATE = """CREATE TABLE IF NOT EXISTS briefs (
    id TEXT PRIMARY KEY, created_at TEXT NOT NULL, brief TEXT NOT NULL)"""


@contextmanager
def _database():
    """Yields run(sql, params). SQL is written with ? placeholders."""
    url = get_settings().database_url
    if url:
        import psycopg

        connection = psycopg.connect(url, prepare_threshold=None)
        mark = "%s"
    else:
        DATA_DIR.mkdir(exist_ok=True)
        connection = sqlite3.connect(DATA_DIR / "scout.db")
        mark = "?"
    try:
        with connection:  # commits on success

            def run(sql: str, params: tuple = ()):
                return connection.execute(sql.replace("?", mark), params)

            run(CREATE)
            if url:
                # Supabase serves public tables over its web API unless row security is on.
                run("ALTER TABLE briefs ENABLE ROW LEVEL SECURITY")
            yield run
    finally:
        connection.close()


def save(run_id: str, brief: dict, created_at: str | None = None) -> None:
    created_at = created_at or datetime.now(timezone.utc).isoformat()
    with _database() as run:
        run("INSERT INTO briefs (id, created_at, brief) VALUES (?, ?, ?) ON CONFLICT (id) DO NOTHING",
            (run_id, created_at, json.dumps(brief)))


def recent(limit: int = 50) -> list[dict]:
    with _database() as run:
        rows = run("SELECT id, created_at, brief FROM briefs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
    summaries = []
    for run_id, created_at, text in rows:
        brief = json.loads(text)
        summaries.append({"id": run_id, "created_at": created_at, "role": brief["role"],
                          "location": brief["location"], "outlook": brief["outlook"],
                          "postings": brief["run_notes"]["postings_analysed"]})
    return summaries


def get(run_id: str) -> dict | None:
    with _database() as run:
        row = run("SELECT brief FROM briefs WHERE id = ?", (run_id,)).fetchone()
    return json.loads(row[0]) if row else None
