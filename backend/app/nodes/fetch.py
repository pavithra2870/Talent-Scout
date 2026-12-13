"""Tool-calling loop, relevance check, and the broaden-and-retry step."""

import json

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from app import analysis, audit, llm, prompts
from app.adzuna import SourceError
from app.schemas import Relevance
from app.state import ScoutState
from app.tools import TOOLS

ENOUGH_POSTINGS = 30
MAX_RETRIES = 2
TITLE_BATCH = 40
MAX_AGENT_TURNS = 4  # per search round
MAX_SEARCH_CALLS = 20  # per run, to protect the API quota; covers 6 titles over 3 rounds
FIXED_ARGS = ("country", "location", "max_days_old", "distance_km", "work_mode")


def _direct_search(state: ScoutState) -> AIMessage:
    """Used when the model gives no usable tool call, so a run never depends on it."""
    calls = [{"name": "search_postings", "args": {"title": title, "page": 1}, "id": f"direct-{i}-{state.get('retries', 0)}"}
             for i, title in enumerate(state["plan"]["titles"])]
    return AIMessage(content="", tool_calls=calls)


def fetch_agent(state: ScoutState) -> dict:
    plan, turns = state["plan"], state.get("agent_turns", 0)
    new_messages = []
    if turns == 0:
        task = json.dumps({"titles": plan["titles"], "target": plan["target_count"],
                           "have": len(state.get("postings", {}))})
        new_messages.append(HumanMessage(f"Search plan: {task}"))
    history = [*state.get("messages", []), *new_messages]
    try:
        reply = llm.with_tools(list(TOOLS.values())).invoke([SystemMessage(prompts.FETCH), *history])
    except Exception:
        reply = AIMessage(content="done")
    # A title the user typed must be searched, so it is not left to the model.
    if turns == 0 and (state.get("added_titles") or not any(c["name"] in TOOLS for c in reply.tool_calls)):
        reply = _direct_search(state)
    return {"messages": [*new_messages, reply], "agent_turns": turns + 1}


def run_tools(state: ScoutState) -> dict:
    """The model picks title and page; code fixes where and when to search."""
    plan = state["plan"]
    used = state.get("search_calls", 0)
    total = state.get("total_reported", 0)
    messages, postings, notes = [], {}, []
    pages = dict(state.get("pages", {}))  # title -> pages already read
    for call in state["messages"][-1].tool_calls:
        tool = TOOLS.get(call["name"])
        if tool is None or used >= MAX_SEARCH_CALLS:
            reason = "Unknown tool." if tool is None else "Search budget used up."
            messages.append(ToolMessage(reason, tool_call_id=call["id"]))
            continue
        used += 1
        args = {**call["args"], **{name: plan[name] for name in FIXED_ARGS}}
        title = args.get("title", "")
        if call["name"] == "search_postings":
            args["page"] = pages.get(title, 0) + 1
        try:
            result = tool.invoke({**call, "args": args, "type": "tool_call"})
        except (SourceError, ValueError) as error:  # ValueError covers bad arguments
            notes.append("One job search could not be completed, so a few ads may be missing.")
            messages.append(ToolMessage(f"Error: {error}"[:200], tool_call_id=call["id"]))
            continue
        messages.append(result)
        if call["name"] == "search_postings":
            pages[title] = args["page"]
        postings |= {p["id"]: p for p in result.artifact["postings"]}
        if call["args"].get("title") == plan["titles"][0]:
            total = max(total, result.artifact["total"])
    return {"messages": messages, "postings": postings, "search_calls": used,
            "total_reported": total, "pages": pages, "notes": notes}


def route_agent(state: ScoutState) -> str:
    last = state["messages"][-1]
    wants_tools = isinstance(last, AIMessage) and last.tool_calls
    within_limits = (state["agent_turns"] <= MAX_AGENT_TURNS
                     and state.get("search_calls", 0) < MAX_SEARCH_CALLS)
    return "run_tools" if wants_tools and within_limits else "check_results"


def check_results(state: ScoutState) -> dict:
    """Remove duplicates, then drop postings whose title is a different job."""
    unique = analysis.dedupe(list(state.get("postings", {}).values()))
    checked = dict(state.get("checked_titles", {}))
    new_titles = list(dict.fromkeys(p["title"] for p in unique if p["title"] not in checked))
    notes = []
    for start in range(0, len(new_titles), TITLE_BATCH):
        batch = new_titles[start:start + TITLE_BATCH]
        listing = "\n".join(f"{i}. {title[:100]}" for i, title in enumerate(batch))
        try:
            result = llm.structured(Relevance, prompts.RELEVANCE,
                                    f"Wanted role: {state['intent']['role']}\n\n{listing}")
            irrelevant = set(result.irrelevant)
        except llm.LLMUnavailable:
            irrelevant, notes = set(), ["Relevance check unavailable; all fetched titles were kept."]
        checked |= {title: i not in irrelevant for i, title in enumerate(batch)}
    intern = analysis.is_intern(state["intent"]["role"], state["intent"]["seniority"])
    added, excluded = state.get("added_titles", []), state.get("excluded_words", [])

    def judge(title: str) -> tuple[bool, str]:
        if any(analysis.matches_title(title, extra) for extra in added):
            return True, "matches a title you added"
        if analysis.has_excluded(title, excluded):
            return False, "has a word from a title you removed"
        if not checked.get(title, True):
            return False, "a different job, judged by the model"
        # An internship is its own level: full-time ads would distort pay and skills.
        if intern and not analysis.INTERN_TITLE.search(title):
            return False, "not an internship"
        return True, "matches the role"

    verdicts = [(p, *judge(p["title"])) for p in unique]
    relevant = [p["id"] for p, keep, _ in verdicts if keep]
    duplicates = len(state.get("postings", {})) - len(unique)
    audit.record("ads", f"{len(relevant)} ads kept, {len(unique) - len(relevant)} dropped, {duplicates} duplicates",
                 ads=[{"title": p["title"], "company": p["company"], "kept": keep, "why": reason, "link": p["url"]}
                      for p, keep, reason in verdicts])
    return {"relevant_ids": relevant, "checked_titles": checked, "notes": notes}


def broaden(state: ScoutState) -> dict:
    plan, retry = dict(state["plan"]), state["retries"] + 1
    plan["max_days_old"] = 90 if retry == 1 else 180
    plan["distance_km"] = 60 if retry == 1 else 150
    note = (f"Too few matching ads, so the search was widened to ads up to {plan['max_days_old']} days old"
            + (f", within {plan['distance_km']} km of {plan['location']}." if plan["location"] else "."))
    return {"plan": plan, "retries": retry, "agent_turns": 0, "pages": {}, "notes": [note]}
