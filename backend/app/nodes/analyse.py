"""Skill extraction in parallel batches, then the calculations."""

from app import analysis, audit, llm, prompts, role_facts
from app.adzuna import COUNTRIES
from app.schemas import BatchSkills, SkillGroups
from app.state import Posting, ScoutState

BATCH_SIZE = 25
BATCH_CHARS = 12_000  # about 3k tokens, well inside the per-minute limit of one key
MAX_PHRASES = 250
OTHER_SKILLS = 100


def make_batches(postings: list[Posting]) -> list[list[Posting]]:
    batches, size = [], 0
    for posting in postings:
        length = len(posting["title"]) + len(posting["description"])
        if not batches or len(batches[-1]) >= BATCH_SIZE or size + length > BATCH_CHARS:
            batches.append([])
            size = 0
        batches[-1].append(posting)
        size += length
    return batches


def _read_skills(batch: list[Posting]) -> list[dict]:
    """Skills per posting. An empty reply is a model failure, so the batch is split, down to single ads."""
    listing = "\n\n".join(f"<posting {i}>\n{p['title']}\n{p['description']}\n</posting {i}>"
                          for i, p in enumerate(batch))
    try:
        result = llm.structured(BatchSkills, prompts.SKILLS, listing)
        rows = [{"id": batch[item.ref]["id"], "skills": item.skills}
                for item in result.items if 0 <= item.ref < len(batch)]
    except llm.LLMUnavailable:
        rows = []
    if any(row["skills"] for row in rows):
        if len(batch) == 1:
            return rows
        # The model sometimes skips ads inside a good batch: read each of those on its own, once.
        done = {row["id"] for row in rows if row["skills"]}
        rows = [row for row in rows if row["skills"]]
        for posting in batch:
            if posting["id"] not in done:
                rows += _read_skills([posting])
        return rows
    if len(batch) == 1:
        return []
    half = len(batch) // 2
    return _read_skills(batch[:half]) + _read_skills(batch[half:])


def extract_batch(task: dict) -> dict:
    """Receives only its own batch (via Send), not the whole state."""
    batch = task["batch"]
    rows = _read_skills(batch)
    if not rows:
        return {"notes": [f"Skills could not be read for {len(batch)} of the ads, so skill counts leave them out."]}
    return {"skill_results": rows}


def _synonyms(phrases: list[str]) -> dict[str, str]:
    """Phrase -> group name. The model only groups wording; code does the counting."""
    if len(phrases) < 2:
        return {}
    try:
        result = llm.structured(SkillGroups, prompts.GROUP_SKILLS, "\n".join(phrases[:MAX_PHRASES]))
    except llm.LLMUnavailable:
        return {}
    known = set(phrases)
    return {phrase.lower(): group.name.strip() for group in result.groups for phrase in group.phrases
            if phrase.lower() in known and group.name.strip()}


def aggregate(state: ScoutState) -> dict:
    postings = [state["postings"][i] for i in state.get("relevant_ids", [])]
    local = COUNTRIES[state["intent"]["country"]]
    currency = (state["request"].get("currency") or local).upper()
    intern = analysis.is_intern(state["intent"]["role"], state["intent"]["seniority"])
    # Full-time ads the user added count for demand and skills, but a salary is not a stipend.
    paid = [p for p in postings if analysis.INTERN_TITLE.search(p["title"])] if intern else postings
    pay = analysis.pay_stats(paid, local, currency, "month" if intern else "year")
    web = analysis.web_pay_stats(state.get("web_reports", []), local, "month" if intern else "year")
    demand = analysis.demand_stats(postings, state.get("total_reported", 0))
    notes = []
    if len(paid) < len(postings):
        notes.append(f"{len(postings) - len(paid)} of the ads are full-time jobs from titles you added: "
                     "they count for demand and skills, but not for the stipend. Any salaries are under Full-time pay.")
    if pay["period_converted"]:
        notes.append(f"Pay in {pay['period_converted']} of the ads was stated per hour or per month and was converted.")
    if pay["currency_converted"]:
        notes.append(f"Salaries converted from {local} to {pay['currency']} at an approximate fixed rate.")
    if currency != pay["currency"]:
        notes.append(f"Currency {currency} is not supported; used {pay['currency']}.")
    fulltime = None
    if intern:
        ads, skipped = analysis.fulltime_ads(
            [p for p in postings if not analysis.INTERN_TITLE.search(p["title"])], local)
        web_fulltime = analysis.web_pay_stats(state.get("fulltime_reports", []), local, "year")
        if ads or web_fulltime:
            fulltime = {"ads": ads, "web": web_fulltime, "experienced_skipped": skipped}
    place = state["intent"]["location"]
    if place and not state.get("postings"):
        notes.append(f"No ads matched the place '{place}'. Check its spelling or try a larger city nearby.")
    if len(postings) < 30:
        notes.append(f"Only {len(postings)} relevant ads were found, so treat the findings as a rough guide.")
    extracted = state.get("skill_results", [])
    synonyms = _synonyms(analysis.found_skills(extracted))
    place = state["intent"]["location"].lower()
    extracted = [{**row, "skills": [s for s in row["skills"] if s.strip().lower() != place]} for row in extracted]
    skills = analysis.skill_stats(postings, extracted, synonyms=synonyms)
    # Asked by a single employer: shown separately, never counted as market evidence.
    titles = {p["id"]: f"{p['title']} ({p['company']})" for p in postings}
    audit.record("skills", f"Skills read from {len(extracted)} of {len(postings)} ads",
                 per_ad=[{"ad": titles.get(r["id"], r["id"]), "skills": r["skills"]} for r in extracted],
                 wordings_merged=synonyms,
                 counted=[{"skill": s["skill"], "ads": s["postings"]} for s in skills])
    ranked = {s["skill"].lower() for s in skills}
    singles = analysis.skill_stats(postings, extracted, top=200, synonyms=synonyms, min_employers=1)
    others = [s["skill"] for s in singles if s["skill"].lower() not in ranked][:OTHER_SKILLS]
    return {"stats": {"demand": demand, "pay": pay, "web_stipend": web, "fulltime": fulltime, "skills": skills, "other_skills": others,
                      **role_facts.from_state(state)},
            "notes": notes}
