"""The whole agent as one LangGraph graph."""

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from app.nodes import analyse, brief, fetch, intake, research
from app.state import ScoutState


def route_assess(state: ScoutState) -> str:
    if state.get("questions"):
        return "ask_user"
    return END if state.get("rejected") else "plan"


def route_results(state: ScoutState):
    """Enough postings? If not, broaden the search (at most twice)."""
    ids = state["relevant_ids"]
    can_retry = (state["retries"] < fetch.MAX_RETRIES
                 and state.get("search_calls", 0) < fetch.MAX_SEARCH_CALLS)
    if len(ids) < fetch.ENOUGH_POSTINGS and can_retry:
        return "broaden"
    return "research"


def route_research(state: ScoutState):
    """Send batches of ads to be read in parallel."""
    ids = state["relevant_ids"]
    if not ids:
        return "aggregate"
    postings = [state["postings"][i] for i in ids]
    return [Send("extract_batch", {"batch": batch}) for batch in analyse.make_batches(postings)]


def build_graph(checkpointer, store=None):
    builder = StateGraph(ScoutState)

    builder.add_node("assess", intake.assess)
    builder.add_node("ask_user", intake.ask_user)
    builder.add_node("plan", intake.plan)
    builder.add_node("review_plan", intake.review_plan)
    builder.add_node("fetch_agent", fetch.fetch_agent)
    builder.add_node("run_tools", fetch.run_tools)
    builder.add_node("check_results", fetch.check_results)
    builder.add_node("broaden", fetch.broaden)
    builder.add_node("research", research.research)
    builder.add_node("extract_batch", analyse.extract_batch)
    builder.add_node("aggregate", analyse.aggregate)
    builder.add_node("write_brief", brief.write_brief)
    builder.add_node("verify", brief.verify)
    builder.add_node("finalise", brief.finalise)

    builder.add_edge(START, "assess")
    builder.add_conditional_edges("assess", route_assess, ["ask_user", "plan", END])
    builder.add_edge("ask_user", "assess")
    builder.add_edge("plan", "review_plan")
    builder.add_edge("review_plan", "fetch_agent")
    builder.add_conditional_edges("fetch_agent", fetch.route_agent, ["run_tools", "check_results"])
    builder.add_edge("run_tools", "fetch_agent")
    builder.add_conditional_edges("check_results", route_results, ["broaden", "research"])
    builder.add_conditional_edges("research", route_research, ["extract_batch", "aggregate"])
    builder.add_edge("broaden", "fetch_agent")
    builder.add_edge("extract_batch", "aggregate")
    builder.add_edge("aggregate", "write_brief")
    builder.add_edge("write_brief", "verify")
    builder.add_conditional_edges("verify", brief.route_verify, ["write_brief", "finalise"])
    builder.add_edge("finalise", END)

    return builder.compile(checkpointer=checkpointer, store=store)
