"""The whole graph with a fake model and fake jobs API: no network, no keys."""

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from app import adzuna, audit, jooble, llm, schemas, tavily
from app.graph import build_graph


@pytest.fixture
def world(monkeypatch):
    settings = {"jobs": 40, "fail": False, "clear": True, "searches": 0}

    def fake_structured(schema, system, user):
        if schema is schemas.Assessment:
            clear = settings["clear"] or "Austin" in user
            return schemas.Assessment(is_clear=clear, questions=[] if clear else ["Which city?"],
                                      role="Data Analyst", location="Austin", country="us")
        if schema is schemas.TitlePlan:
            return schemas.TitlePlan(titles=["Data Analyst"])
        if schema is schemas.Relevance:
            return schemas.Relevance(irrelevant=[])
        if schema is schemas.BatchSkills:
            return schemas.BatchSkills(items=[schemas.PostingSkills(ref=i, skills=["SQL"]) for i in range(25)])
        return schemas.Narrative(summary="Demand is visible.", suggested_title="Data Analyst")

    def fake_search(title, **kwargs):
        settings["searches"] += 1
        if settings["fail"]:
            raise adzuna.SourceError("Adzuna request failed: HTTP 429")
        jobs = [{"id": str(i), "title": "Data Analyst", "company": f"Co{i}", "location": "Austin",
                 "description": "SQL needed", "url": "", "created": "", "salary_min": 90_000,
                 "salary_max": 110_000, "salary_predicted": False} for i in range(settings["jobs"])]
        return jobs, len(jobs)

    class NoToolModel:
        def invoke(self, messages):
            return AIMessage(content="done")

    monkeypatch.setattr(llm, "structured", fake_structured)
    monkeypatch.setattr(llm, "with_tools", lambda tools: NoToolModel())
    monkeypatch.setattr(adzuna, "search", fake_search)
    monkeypatch.setattr(adzuna, "count_place", lambda country, location: 100)
    monkeypatch.setattr(jooble, "search", lambda title, location: [])
    monkeypatch.setattr(tavily, "available", lambda: False)
    return settings


def run(payload, graph=None, thread="t"):
    graph = graph or build_graph(InMemorySaver())
    return graph, graph.invoke(payload, {"configurable": {"thread_id": thread}, "recursion_limit": 60})


def test_clear_request_runs_straight_through(world):
    _, state = run({"request": {"role": "Data Analyst", "location": "Austin"}})
    assert "__interrupt__" not in state and state["retries"] == 0
    assert state["brief"]["market"]["pay"]["median"] == 100_000


def test_vague_request_pauses_and_resumes_on_the_same_thread(world):
    world["clear"] = False
    graph, state = run({"request": {"role": "Data Analyst", "location": "Texas"}})
    assert state["__interrupt__"][0].value["questions"] == ["Which city?"]
    _, state = run(Command(resume=["Austin"]), graph)
    assert state["brief"]["run_notes"]["questions_and_answers"] == [{"question": "Which city?", "answer": "Austin"}]


def test_few_postings_broaden_twice_then_continue(world):
    world["jobs"] = 3
    _, state = run({"request": {"role": "Data Analyst", "location": "Austin"}})
    assert state["retries"] == 2 and state["brief"]["run_notes"]["postings_analysed"] == 3


@pytest.mark.parametrize("change", [{"jobs": 0}, {"fail": True}])
def test_no_data_still_returns_a_brief(world, change):
    world.update(change)
    _, state = run({"request": {"role": "Data Analyst", "location": "Austin"}})
    assert state["brief"]["insights"] == [] and state["retries"] == 2


def test_more_than_200_postings_are_batched(world):
    world["jobs"] = 260
    _, state = run({"request": {"role": "Data Analyst", "location": "Austin"}})
    assert state["brief"]["run_notes"]["postings_analysed"] == 260


def test_plan_can_be_reviewed_and_edited(world):
    graph, state = run({"request": {"role": "Data Analyst", "location": "Austin", "review_plan": True}})
    assert state["__interrupt__"][0].value["type"] == "plan"
    assert not state.get("postings")  # ads are only counted before approval, not fetched
    _, state = run(Command(resume=["Data Analyst", "APM"]), graph)
    assert state["plan"]["titles"] == ["Data Analyst", "Associate Product Manager"]
    assert "added Associate Product Manager" in state["brief"]["run_notes"]["assumptions"][0]


def test_an_unknown_place_is_asked_about_and_the_run_is_audited(world, monkeypatch):
    monkeypatch.setattr(adzuna, "count_place", lambda country, location: 0)
    graph, state = run({"request": {"role": "Data Analyst", "location": "Austn"}}, thread="audited")
    assert "No jobs were found in 'Austin'" in state["__interrupt__"][0].value["questions"][0]
    kinds = [event["kind"] for event in audit.events("audited")]
    assert "user" in kinds and "check" in kinds
