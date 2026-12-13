"""Build the brief. The model writes the summary; code supplies every number."""

import json

from app import analysis, llm, prompts
from app.schemas import Insight, MarketBrief, Narrative, Recommendations, RunNotes
from app.state import ScoutState

MAX_WRITE_ATTEMPTS = 2


def _money(value: int, currency: str) -> str:
    return f"{currency} {value:,}"


def _web_kind(web: dict) -> str:
    return "the stipend" if web["period"] == "month" else "the salary"


def build_insights(state: ScoutState) -> list[Insight]:
    stats = state["stats"]
    demand, pay, skills = stats["demand"], stats["pay"], stats["skills"]
    ids, count = state.get("relevant_ids", []), demand["relevant"]
    if not count:
        return []

    def insight(dimension, finding, evidence_ids, *, caveat=False):
        return Insight(dimension=dimension, finding=finding, postings=len(evidence_ids),
                       posting_ids=evidence_ids, confidence=analysis.confidence(len(evidence_ids), caveat=caveat))

    insights = [insight(
        "Demand", f"{count} relevant postings analysed; {demand['posted_within_14_days']} "
                  f"({demand['fresh_pct']}%) were posted in the last 14 days.", ids)]
    top = [e for e in demand["top_employers"] if e["postings"] > 1][:3]
    if top:
        names = ", ".join(f"{e['name']} ({e['postings']})" for e in top)
        employer_ids = [i for i in ids if state["postings"][i]["company"] in {e["name"] for e in top}]
        insights.append(insight("Demand", f"Most active employers: {names}.", employer_ids))
    web = stats.get("web_stipend")
    if web and web["median"]:
        insights.append(Insight(
            dimension="Compensation", postings=web["companies"], posting_ids=[],
            confidence=analysis.confidence(web["companies"], caveat=True),
            finding=f"Web reports from {web['companies']} companies put {_web_kind(web)} at "
                    f"{_money(web['p25'], web['currency'])} to {_money(web['p75'], web['currency'])} a {web['period']} "
                    f"(median {_money(web['median'], web['currency'])})."))
    if pay["median"]:
        insights.append(insight(
            "Compensation",
            f"Median advertised pay is {_money(pay['median'], pay['currency'])} a {pay['period']}; the middle half is "
            f"{_money(pay['p25'], pay['currency'])} to {_money(pay['p75'], pay['currency'])}. "
            f"{pay['disclosed_pct']}% of postings disclose pay.",
            pay["ids"], caveat=pay["disclosed_pct"] < 40 or pay["p75"] - pay["p25"] > 0.6 * pay["median"]))
    else:
        insights.append(insight("Compensation", "No posting disclosed usable pay.", ids, caveat=True))
    for skill in skills[:5]:
        # Descriptions are cut off by the source, so a skill count is a minimum: never "High".
        item = insight("Skills", f"{skill['skill']} appears in at least {skill['postings']} of {count} postings.",
                       skill["ids"])
        if item.confidence == "High":
            item.confidence = "Medium"
        insights.append(item)
    return insights


def _facts(state: ScoutState) -> str:
    intent = state["intent"]
    # Weakly supported skills stay in the table but are kept out of the written summary.
    findings = [i for i in build_insights(state) if i.dimension != "Skills" or i.confidence != "Low"]
    leading = [skill["skill"] for skill in state["stats"]["skills"][:3]]
    if not leading:
        skills_note = "Too little evidence to name any skill."
    elif not any(i.dimension == "Skills" for i in findings):
        # The brief still lists these skills, so the summary must not say there are none.
        skills_note = f"Evidence for skills is thin. Name these only as early signals: {', '.join(leading)}."
    else:
        skills_note = ""
    return json.dumps({
        "role": intent["role"], "location": intent["location"] or intent["country"].upper(),
        "seniority": intent["seniority"],
        "findings": [f"{i.finding} (confidence: {i.confidence})" for i in findings],
        "skills_note": skills_note,
        "relevant_postings": state["stats"]["demand"]["relevant"],
    })


def _template_narrative(state: ScoutState) -> dict:
    """Used when the model cannot produce a summary that matches the facts."""
    # One finding on demand and one on pay, which is what a summary must cover.
    first = {}
    for insight in build_insights(state):
        first.setdefault(insight.dimension, insight.finding)
    findings = [first[d] for d in ("Demand", "Compensation") if d in first]
    summary = " ".join(findings) if findings else "No relevant postings were found for this request."
    return {"summary": summary, "suggested_title": state["intent"]["role"]}


def write_brief(state: ScoutState) -> dict:
    attempts = state.get("write_attempts", 0) + 1
    if not state["stats"]["demand"]["relevant"]:
        return {"narrative": _template_narrative(state), "write_attempts": attempts}
    user = _facts(state)
    if state.get("number_errors"):
        user += f"\nYour last summary used numbers that are not in the facts: {state['number_errors']}"
    try:
        narrative = llm.structured(Narrative, prompts.WRITE, user).model_dump()
    except llm.LLMUnavailable:
        narrative = _template_narrative(state)
    return {"narrative": narrative, "write_attempts": attempts}


def verify(state: ScoutState) -> dict:
    """Reject any number in the summary or title that the facts do not contain."""
    narrative = state["narrative"]
    text = f"{narrative['summary']} {narrative['suggested_title']}"
    errors = analysis.unsupported_numbers(text, _facts(state))
    role = state["intent"]["role"]
    if not analysis.shares_word(narrative["suggested_title"], role):
        narrative = {**narrative, "suggested_title": role}
    if errors and state["write_attempts"] >= MAX_WRITE_ATTEMPTS:
        return {"narrative": _template_narrative(state), "number_errors": [],
                "notes": ["The written summary failed the number check and was replaced."]}
    return {"narrative": narrative, "number_errors": errors}


def route_verify(state: ScoutState) -> str:
    return "write_brief" if state.get("number_errors") else "finalise"


def finalise(state: ScoutState) -> dict:
    intent, stats = state["intent"], state["stats"]
    demand, pay = stats["demand"], stats["pay"]
    label, reason = analysis.outlook(demand, intent["seniority"])
    if not demand["relevant"]:
        label, reason = "Hard to fill", "No relevant ads were found, so the market could not be measured."
    band = (f"{_money(pay['p25'], pay['currency'])} to {_money(pay['p75'], pay['currency'])} a {pay['period']}"
            if pay["median"] else "Not enough disclosed pay to recommend a band")
    web = stats.get("web_stipend")
    if web and web["median"]:
        reported = (f"{_money(web['p25'], web['currency'])} to {_money(web['p75'], web['currency'])} "
                    f"a {web['period']} (web reports)")
        # Intern ads rarely state a stipend, so reports lead; for full-time jobs the ads do.
        if not pay["median"]:
            band = reported
        elif web["period"] == "month":
            band = f"{reported}; ads show {band}"
        else:
            band = f"{band} (ads); {reported}"
    extra = []
    if any(i.startswith("jooble-") for i in state.get("relevant_ids", [])):
        extra.append("Jooble")
    if state.get("full_text_count") or web:
        extra.append("public web pages via Tavily")
    insights = build_insights(state)
    cited = {i for insight in insights for i in insight.posting_ids}
    brief = MarketBrief(
        role=intent["role"],
        location=intent["location"] or intent["country"].upper(),
        summary=state["narrative"]["summary"],
        insights=insights,
        recommendations=Recommendations(
            job_title=state["narrative"]["suggested_title"], salary_band=band,
            lead_skills=[s["skill"] for s in stats["skills"][:5]]),
        outlook=label,
        outlook_reason=reason,
        run_notes=RunNotes(
            questions_and_answers=state.get("qa", []),
            postings_fetched=len(state.get("postings", {})),
            postings_analysed=demand["relevant"],
            search_retries=state.get("retries", 0),
            assumptions=list(dict.fromkeys(state.get("notes", [])))),
        market={"demand": demand,
                "pay": {k: v for k, v in pay.items() if k != "ids"},
                "web_stipend": web if web and web["period"] == "month" else None,
                "web_salary": web if web and web["period"] == "year" else None,
                "extra_sources": extra,
                "fulltime": stats.get("fulltime"),
                "other_skills": stats["other_skills"],
                "asks": stats["asks"],
                "titles": stats["titles"],
                "skills": [{"skill": s["skill"], "postings": s["postings"]} for s in stats["skills"]]},
        evidence={i: state["postings"][i] for i in sorted(cited)},
    )
    if extra:
        brief.source += f"; also {' and '.join(extra)}"
    return {"brief": brief.model_dump()}
