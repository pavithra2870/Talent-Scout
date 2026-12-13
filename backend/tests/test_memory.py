from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from langgraph.types import Command

from app import memory
from app.graph import build_graph
from tests.test_graph import world  # noqa: F401  the fake model and jobs API

ME = "11111111-1111-1111-1111-111111111111"


def start(graph, thread, **request):
    config = {"configurable": {"thread_id": thread}, "recursion_limit": 60}
    return config, graph.invoke({"request": {"role": "Data Analyst", "location": "Austin", "client_id": ME,
                                             **request}}, config)


def test_plan_edits_are_suggested_next_time_and_never_applied(world):
    store = InMemoryStore()
    graph = build_graph(InMemorySaver(), store)
    config, _ = start(graph, "one", review_plan=True, currency="USD")
    graph.invoke(Command(resume=["Data Analyst", "BI Analyst"]), config)

    _, state = start(graph, "two", review_plan=True)
    plan = state["__interrupt__"][0].value
    assert plan["suggested"] == ["BI Analyst"] and "BI Analyst" not in plan["titles"]
    saved = memory.everything(store, ME)
    assert saved["settings"]["currency"] == "USD"
    assert saved["roles"]["data analyst"]["titles"] == ["BI Analyst"]


def test_an_accepted_title_is_searched_and_removing_it_forgets_it(world):
    store = InMemoryStore()
    graph = build_graph(InMemorySaver(), store)
    config, state = start(graph, "one", titles=["BI Analyst"])
    assert "BI Analyst" in state["plan"]["titles"] and state["added_titles"] == ["BI Analyst"]

    config, _ = start(graph, "two", titles=["BI Analyst"], review_plan=True)
    graph.invoke(Command(resume=["Data Analyst"]), config)
    assert memory.for_role(store, ME, "data analyst")["titles"] == []


def test_answers_are_offered_back_and_other_browsers_see_nothing(world):
    world["clear"] = False
    store = InMemoryStore()
    graph = build_graph(InMemorySaver(), store)
    config, state = start(graph, "one", location="Texas")
    assert state["__interrupt__"][0].value["previous"] == []
    graph.invoke(Command(resume=["Austin"]), config)

    _, again = start(graph, "two", location="Texas")
    assert again["__interrupt__"][0].value["previous"] == ["Austin"]
    assert memory.everything(store, "22222222-2222-2222-2222-222222222222")["roles"] == {}
