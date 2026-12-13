"""Copies the saved runs from the local SQLite files into Supabase, once.

Set SUPABASE_DB_URL in .env to the pooler connection string. The app itself keeps using SQLite
locally, because it only reads DATABASE_URL. Running this twice adds nothing twice.

    python scripts/to_supabase.py --check   # only lists what would be copied
    python scripts/to_supabase.py
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["DATABASE_URL"] = ""  # read from the local files first

from dotenv import dotenv_values

from app import audit, history
from app.config import ROOT, get_settings
from app.storage import make_checkpointer, make_store


def read_local() -> tuple[list, list, list]:
    checkpointer, store = make_checkpointer(), make_store()
    with history._database() as run:
        briefs = run("SELECT id, created_at, brief FROM briefs ORDER BY created_at").fetchall()
    runs = []
    for run_id, created_at, brief in briefs:
        with history._database() as run:
            audit._table(run)
            trail = run("SELECT at, kind, title, data FROM audit WHERE run_id = ? ORDER BY at", (run_id,)).fetchall()
        saved = checkpointer.get_tuple({"configurable": {"thread_id": run_id}})
        runs.append((run_id, created_at, brief, trail, saved))
    memories = [(item.namespace, item.key, item.value) for item in store.search(("memory",), limit=500)]
    return briefs, runs, memories


def write_remote(url: str, runs: list, memories: list) -> None:
    os.environ["DATABASE_URL"] = url
    get_settings.cache_clear()
    checkpointer, store = make_checkpointer(), make_store()  # these create their tables
    for run_id, created_at, brief, trail, saved in runs:
        history.save(run_id, history.json.loads(brief), created_at)
        with history._database() as run:
            audit._table(run)
            if not run("SELECT 1 FROM audit WHERE run_id = ? LIMIT 1", (run_id,)).fetchone():
                for row in trail:
                    run("INSERT INTO audit (run_id, at, kind, title, data) VALUES (?, ?, ?, ?, ?)", (run_id, *row))
        if saved:  # only the final state of the run, which is all the app reads back
            checkpointer.put({"configurable": {"thread_id": run_id, "checkpoint_ns": ""}},
                             saved.checkpoint, saved.metadata, saved.checkpoint["channel_versions"])
        print("copied", run_id)
    for namespace, key, value in memories:
        store.put(namespace, key, value)
    print("copied", len(memories), "memory entries; Supabase now lists", len(history.recent()), "runs")


if __name__ == "__main__":
    briefs, runs, memories = read_local()
    for run_id, created_at, brief, trail, saved in runs:
        data = history.json.loads(brief)
        print(f"{data['role']}, {data['location']}: {len(trail)} audit entries, state {'yes' if saved else 'no'}")
    print(len(memories), "memory entries")
    if "--check" not in sys.argv:
        url = dotenv_values(ROOT / ".env").get("SUPABASE_DB_URL")
        if not url:
            sys.exit("Add SUPABASE_DB_URL to .env first.")
        write_remote(url, runs, memories)
