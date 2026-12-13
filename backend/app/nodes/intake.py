"""Assess the request, pause for answers if needed, then plan the search."""

import json
import re

from langgraph.store.base import BaseStore
from langgraph.types import interrupt

from app import adzuna, analysis, audit, llm, memory, prompts
from app.adzuna import COUNTRIES
from app.schemas import Assessment, TitlePlan
from app.state import Intent, ScoutState, SearchPlan

MAX_TITLES = 6
ABBREVIATIONS = {"apm": "Associate Product Manager"}  # "APM" alone also means a monitoring tool
MAX_ASK_ROUNDS = 2  # the first questions, plus one follow-up after a vague answer
TARGET_POSTINGS = 150
BROAD_TITLES = {"engineer", "manager", "analyst", "consultant", "specialist", "associate", "officer",
                "coordinator", "technician", "assistant", "executive"}
# Optional details are never worth pausing a run for.
OFF_TOPIC = re.compile(r"work mode|remote|hybrid|on-?site|seniority|experience level|salary|budget|currency|"
                       r"industry|sector", re.IGNORECASE)


def assess(state: ScoutState, *, store: BaseStore | None = None) -> dict:
    # The browser ID and accepted titles are for this code, not for the model or the audit view.
    request = {k: v for k, v in state["request"].items() if k not in ("client_id", "titles")}
    if not state.get("qa"):
        memory.remember_settings(store, state["request"].get("client_id", ""),
                                 currency=request.get("currency", ""), work_mode=request.get("work_mode", ""))
        audit.record("user", f"Request: {request.get('role')} in {request.get('location') or 'no place given'}",
                     typed=request)
    payload = json.dumps({"request": request, "answers": state.get("qa", [])})
    result = llm.structured(Assessment, prompts.ASSESS, payload)
    country = result.country.lower().strip()
    intent = Intent(
        role=result.role.strip() or request.get("role", ""),
        location=result.location.strip(),
        country=country,
        seniority=request.get("seniority") or result.seniority,
        work_mode=(request.get("work_mode") or result.work_mode).lower(),
    )
    if intent["role"] and intent["seniority"].lower() == "intern" and not analysis.INTERN_TITLE.search(intent["role"]):
        intent["role"] += " Intern"
    questions = [] if result.is_clear else [q for q in result.questions if not OFF_TOPIC.search(q)][:3]
    # Safety net: a bare one-word title is always asked about, whatever the model decided.
    bare = request.get("role", "").strip().lower()
    if not state.get("qa") and not questions and bare in BROAD_TITLES:
        questions = [f"Which kind of {bare} do you mean (field or specialism)?"]
    # The model can miss a typo, so the place is also tried against the jobs service itself.
    if not questions and intent["location"] and country in COUNTRIES:
        try:
            if adzuna.count_place(country, intent["location"]) == 0:
                questions = [f"No jobs were found in '{intent['location']}'. Which city or region did you mean?"]
        except adzuna.SourceError:
            pass  # the search itself will report the outage
    update = {"intent": intent, "questions": questions}
    changed = [f"'{intent[key]}' (you typed '{request.get(key).strip()}')" for key in ("role", "location")
               if request.get(key, "").strip() and not state.get("qa")
               and intent[key] and intent[key].lower() != request[key].strip().lower()]
    if changed:
        update["notes"] = [f"Searched for {' and '.join(changed)}."]
        audit.record("check", f"Corrected input: {', '.join(changed)}", searched_as=intent)

    if questions and state.get("ask_rounds", 0) >= MAX_ASK_ROUNDS:
        update["questions"] = []
        update["notes"] = update.get("notes", []) + [f"Still unclear after follow-up; assumed '{intent['role']}' in "
                           f"'{intent['location'] or country.upper()}'."]
    if not update["questions"]:
        if not intent["role"]:
            update["rejected"] = "No job title could be identified from the request."
        elif country not in COUNTRIES:
            update["rejected"] = f"Adzuna does not cover this country ({country or 'unknown'})."
    return update


def ask_user(state: ScoutState, *, store: BaseStore | None = None) -> dict:
    """Pauses the graph. On resume this node re-runs from the top, so it only asks: no LLM calls here."""
    questions = state["questions"]
    client, role = state["request"].get("client_id", ""), state["request"].get("role", "")
    previous = memory.for_role(store, client, role).get("answers", [])
    answers = interrupt({"type": "clarify", "questions": questions, "previous": previous})
    if isinstance(answers, str):
        answers = [answers]
    padded = list(answers) + [""] * (len(questions) - len(answers))
    audit.record("user", "You answered the questions",
                 answers=[{"question": q, "answer": a} for q, a in zip(questions, padded)])
    memory.remember_answers(store, client, role, [str(a).strip()[:200] for a in padded])
    return {
        "qa": [{"question": q, "answer": str(a).strip()[:200]} for q, a in zip(questions, padded)],
        "ask_rounds": state.get("ask_rounds", 0) + 1,
        "questions": [],
    }


def _title(text: str) -> str:
    return ABBREVIATIONS.get(text.strip().lower(), text.strip()[:80])


def plan(state: ScoutState, *, store: BaseStore | None = None) -> dict:
    intent = state["intent"]
    notes = []
    try:
        titles = llm.structured(TitlePlan, prompts.PLAN, json.dumps(intent)).titles
    except llm.LLMUnavailable:
        titles, notes = [], ["Title variants unavailable; searched the requested title only."]
    unique = list(dict.fromkeys(t.strip() for t in [intent["role"], *titles] if t.strip()))
    request = state["request"]
    accepted = list({t.lower(): t for t in map(_title, request.get("titles", [])) if t}.values())
    kept = [t for t in unique[:4] if t.lower() not in {a.lower() for a in accepted}]
    extra = accepted[:MAX_TITLES - 1]
    if extra:
        notes.append(f"You included {', '.join(extra)} from last time.")
        memory.remember_titles(store, request.get("client_id", ""), request.get("role", ""), extra)
    search_plan = SearchPlan(
        titles=[*kept[:MAX_TITLES - len(extra)], *extra], location=intent["location"], country=intent["country"],
        work_mode=intent["work_mode"], max_days_old=45, distance_km=25, target_count=TARGET_POSTINGS,
    )
    counts = _count_ads(search_plan) if state["request"].get("review_plan") else {}
    return {"plan": search_plan, "plan_counts": counts, "notes": notes, "retries": 0, "added_titles": extra}


def _count_ads(plan: SearchPlan) -> dict[str, int]:
    """Ads behind each planned title, shown while reviewing so empty titles stand out."""
    counts = {}
    for title in plan["titles"]:
        try:
            counts[title] = adzuna.search(title, country=plan["country"], location=plan["location"],
                                          max_days_old=plan["max_days_old"], distance_km=plan["distance_km"],
                                          work_mode=plan["work_mode"], page_size=1)[1]
        except adzuna.SourceError:
            continue
    return counts


def review_plan(state: ScoutState, *, store: BaseStore | None = None) -> dict:
    """Optional pause to edit the job titles. Only asks on resume-safe ground: no LLM calls here."""
    if not state["request"].get("review_plan"):
        return {}
    plan = state["plan"]
    client, role = state["request"].get("client_id", ""), state["request"].get("role", "")
    suggested = [t for t in memory.for_role(store, client, role).get("titles", [])
                 if t.lower() not in {p.lower() for p in plan["titles"]}]
    answer = interrupt({"type": "plan", "titles": plan["titles"], "suggested": suggested,
                        "counts": state.get("plan_counts", {}),
                        "location": plan["location"] or plan["country"].upper(),
                        "max_days_old": plan["max_days_old"], "distance_km": plan["distance_km"]})
    typed = [_title(t) for t in answer if t.strip()]
    titles = list({t.lower(): t for t in typed}.values())[:MAX_TITLES] or plan["titles"]
    planned = {t.lower() for t in plan["titles"]}
    added = [t for t in titles if t.lower() not in planned]
    removed = [t for t in plan["titles"] if t.lower() not in {t.lower() for t in titles}]
    memory.remember_titles(store, client, role, added, removed)
    earlier = [t for t in state.get("added_titles", []) if t.lower() in {x.lower() for x in titles}]
    audit.record("user", "You approved the search plan", titles=titles, added=added, removed=removed)
    changes = [f"{label} {', '.join(names)}" for label, names in (("added", added), ("removed", removed)) if names]
    return {"plan": {**plan, "titles": titles}, "added_titles": [*earlier, *added],
            "excluded_words": analysis.excluded_words(removed, [*titles, state["intent"]["role"]]),
            "notes": [f"You edited the search plan: {'; '.join(changes)}."] if changes else []}
