"""A record of everything a run did, kept beside the briefs so it can be read back.

Keys are never recorded: callers pass request words and results, not URLs or headers.
"""

import json
import logging
from datetime import datetime, timezone

from langgraph.config import get_config

from app import history

CREATE = """CREATE TABLE IF NOT EXISTS audit (
    run_id TEXT NOT NULL, at TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL, data TEXT NOT NULL)"""
log = logging.getLogger("scout")


def _table(run) -> None:
    run(CREATE)
    if history.get_settings().database_url:
        run("ALTER TABLE audit ENABLE ROW LEVEL SECURITY")


def record(kind: str, title: str, *, run_id: str | None = None, **data) -> None:
    """Note one step of the current run. Outside a graph run, and with no run_id, nothing is written."""
    if not run_id:
        try:
            run_id = get_config()["configurable"]["thread_id"]
        except (RuntimeError, KeyError):
            return
    try:
        with history._database() as run:
            _table(run)
            run("INSERT INTO audit (run_id, at, kind, title, data) VALUES (?, ?, ?, ?, ?)",
                (run_id, datetime.now(timezone.utc).isoformat(), kind, title, json.dumps(data, default=str)))
    except Exception:  # auditing must never stop a run
        log.exception("could not write the audit record")


def events(run_id: str) -> list[dict]:
    with history._database() as run:
        _table(run)
        rows = run("SELECT at, kind, title, data FROM audit WHERE run_id = ? ORDER BY at", (run_id,)).fetchall()
    return [{"at": at, "kind": kind, "title": title, "data": json.loads(data)} for at, kind, title, data in rows]
