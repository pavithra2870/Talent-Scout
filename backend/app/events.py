"""Turns graph updates into plain progress events with real counts (no model reasoning)."""

from app.nodes.fetch import ENOUGH_POSTINGS, MAX_RETRIES

# Which stage is being worked on after each node finishes.
STAGE_AFTER = {
    "assess": "search", "ask_user": "intake", "plan": "search", "review_plan": "search", "fetch_agent": "search",
    "run_tools": "search", "broaden": "search", "research": "analyze", "extract_batch": "analyze", "aggregate": "brief",
    "write_brief": "brief", "verify": "brief", "finalise": "done",
}


def describe(node: str, value: dict, retries: int) -> tuple[str, str]:
    """(stage, message) for one finished node. An empty message is not shown."""
    stage = STAGE_AFTER.get(node, "search")
    message = ""
    if node == "assess":
        if value.get("questions"):
            stage, message = "clarify", "The request needs clarification"
        elif not value.get("rejected"):
            intent = value["intent"]
            message = f"Request is clear: {intent['role']}, {intent['location'] or intent['country'].upper()}"
    elif node == "ask_user":
        message = "Answers received; checking the request again"
    elif node == "plan":
        message = f"Search plan: {', '.join(value['plan']['titles'])}"
    elif node == "review_plan":
        if value:
            message = f"Searching for: {', '.join(value['plan']['titles'])}"
    elif node == "fetch_agent":
        calls = value["messages"][-1].tool_calls
        if calls:
            message = "Calling " + ", ".join(f"{c['name']}({c['args'].get('title', '')})" for c in calls)
    elif node == "run_tools":
        message = f"Fetched {len(value['postings'])} postings" if value["postings"] else "Counted matching ads"
    elif node == "check_results":
        count = len(value["relevant_ids"])
        broaden = count < ENOUGH_POSTINGS and retries < MAX_RETRIES
        stage = "search" if broaden else "analyze"
        message = f"{count} relevant postings after removing duplicates and other jobs"
    elif node == "broaden":
        message = value["notes"][0]
    elif node == "research":
        message = f"Read {value['full_text_count']} ads in full"
        if value["web_reports"]:
            message += f"; found {len(value['web_reports'])} pay reports on the web"
    elif node == "extract_batch":
        message = f"Read skills from {len(value.get('skill_results', []))} postings"
    elif node == "aggregate":
        message = "Computed demand, pay and skill figures"
    elif node == "write_brief":
        message = "Wrote the summary"
    elif node == "verify":
        message = "A number did not match; rewriting" if value.get("number_errors") else "Checked every number in the summary"
    elif node == "finalise":
        message = "Brief ready"
    return stage, message
