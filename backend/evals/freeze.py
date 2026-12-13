"""Copy ads from saved runs into data/evals, so evals never search for jobs. Run once: python -m evals.freeze

The ad text stays in the data folder, which git ignores. The answer keys in evals/labels refer to ads by ID.
"""

import json

from app import history
from app.graph import build_graph
from app.storage import DATA_DIR, make_checkpointer

FROZEN = DATA_DIR / "evals"


def saved_runs() -> list[dict]:
    """Every saved brief whose run state still holds its ads."""
    graph = build_graph(make_checkpointer())
    runs = []
    for row in history.recent():
        state = graph.get_state({"configurable": {"thread_id": row["id"]}}).values
        if state.get("relevant_ids"):
            runs.append({"id": row["id"], "brief": history.get(row["id"]), "intent": state["intent"],
                         "request": state["request"], "relevant_ids": state["relevant_ids"],
                         "postings": state["postings"]})
    return runs


def main():
    if (FROZEN / "runs.json").exists():
        raise SystemExit("Ads are already frozen; the answer keys depend on them. Delete data/evals to start again.")
    runs = saved_runs()
    FROZEN.mkdir(parents=True, exist_ok=True)
    (FROZEN / "runs.json").write_text(json.dumps(runs), encoding="utf-8")
    for run in runs:
        print(f"{run['intent']['role']}: {len(run['postings'])} ads, {len(run['relevant_ids'])} kept")


if __name__ == "__main__":
    main()
