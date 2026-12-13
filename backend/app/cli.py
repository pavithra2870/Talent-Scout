"""Run the agent from the terminal. From backend/: python -m app.cli "Data Analyst" "Bangalore" """

import argparse
import json
import sys
import uuid

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from app import history
from app.config import ROOT
from app.graph import build_graph
from app.render import to_markdown
from app.tracing import run_config


def stream(graph, payload, config) -> list | None:
    """Prints each step; returns the questions if the graph paused."""
    for update in graph.stream(payload, config, stream_mode="updates"):
        for node, value in update.items():
            if node == "__interrupt__":
                return value[0].value["questions"]
            detail = ""
            if value and node == "run_tools":
                detail = f"{len(value['postings'])} postings"
            elif value and node == "check_results":
                detail = f"{len(value['relevant_ids'])} relevant"
            print(f"  {node} {detail}".rstrip(), file=sys.stderr)
    return None


def main():
    parser = argparse.ArgumentParser(description="Talent Market Scout Agent")
    parser.add_argument("role")
    parser.add_argument("location", nargs="?", default="")
    parser.add_argument("--seniority", default="")
    parser.add_argument("--work-mode", default="", choices=["", "remote", "hybrid", "onsite"])
    parser.add_argument("--currency", default="")
    parser.add_argument("--save", help="folder name under samples/ for the JSON and Markdown")
    args = parser.parse_args()

    graph = build_graph(InMemorySaver())
    run_id = str(uuid.uuid4())
    config = run_config(run_id)
    request = {"role": args.role[:200], "location": args.location[:200], "seniority": args.seniority,
               "work_mode": args.work_mode, "currency": args.currency}

    questions = stream(graph, {"request": request}, config)
    while questions:
        answers = [input(f"\n{question}\n> ") for question in questions]
        questions = stream(graph, Command(resume=answers), config)

    state = graph.get_state(config).values
    if state.get("rejected"):
        sys.exit(state["rejected"])
    history.save(run_id, state["brief"])
    markdown = to_markdown(state["brief"])
    print(markdown)
    if args.save:
        folder = ROOT / "samples" / args.save
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "brief.json").write_text(json.dumps(state["brief"], indent=2), encoding="utf-8")
        (folder / "brief.md").write_text(markdown, encoding="utf-8")
        (folder / "questions.json").write_text(
            json.dumps(state["brief"]["run_notes"]["questions_and_answers"], indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
