"""Web research through Tavily: full ad text for skills, and stipend or salary reports."""

import re

from app import analysis, audit, llm, prompts, tavily
from app.schemas import PayReports
from app.state import Posting, ScoutState

MAX_FULL_TEXT = 30  # ads read in full per run, to stay inside the free limits
FULL_TEXT_CHARS = 7000  # requirements usually sit near the end of an ad
EMPLOYER_QUERIES = 6  # one search credit each
CONVERSION_EMPLOYER_QUERIES = 3
SOURCE_CHARS = 1200
SOURCE_BATCH = 5
# Pages with no sign of pay are not worth a model call.
HAS_PAY = re.compile(r"₹|\$|\brs\.?\s?\d|\binr\b|\blpm\b|\blpa\b|lakh|stipend|salary", re.IGNORECASE)
COUNTRY_NAMES = {"in": "India", "us": "United States", "gb": "United Kingdom"}
# What is being looked for: (name in notes and the audit, instructions for the model)
KINDS = {
    "stipend": ("stipend", prompts.STIPENDS),
    "salary": ("salary", prompts.SALARIES),
    "conversion": ("full-time (PPO or fresher) salary", prompts.CONVERSION),
}


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[*#_\\]+", " ", text).split())


def full_description(page: str, snippet: str) -> str | None:
    """The page's copy of the ad, starting where the snippet starts. None if it is some other page."""
    text, start = _plain(page), _plain(snippet)[:40]
    position = text.find(start) if start else -1
    if position < 0:
        return None
    body = re.split(r"!\[|Country selection|Similar jobs", text[position:])[0]
    return body[:FULL_TEXT_CHARS].strip()


def _read_ads(postings: list[Posting]) -> dict[str, Posting]:
    chosen = [p for p in postings if p["url"]][:MAX_FULL_TEXT]
    if not chosen:
        return {}
    pages = tavily.extract([p["url"] for p in chosen])
    updated = {}
    for posting in chosen:
        text = full_description(pages.get(posting["url"], ""), posting["description"])
        if text and len(text) > len(posting["description"]):
            updated[posting["id"]] = {**posting, "description": text}
    return updated


def _queries(intent: dict, employers: dict[str, str], place: str, kind: str, targets: list[str]) -> list[str]:
    role = intent["role"]
    if kind == "conversion":
        return [f"{role} PPO full time conversion CTC {place}", f"fresher {targets[0]} salary CTC {place}",
                *[f"{company} {role} PPO full time offer CTC"
                  for company in list(employers)[:CONVERSION_EMPLOYER_QUERIES]]]
    if kind == "stipend":
        general = [f"{role} stipend per month {place}", f"{role} internship {place} company stipend offered"]
    else:
        level = f"{intent['seniority']} " if intent["seniority"] else ""
        general = [f"{level}{role} salary {place}", f"{level}{role} CTC offered by company {place}"]
    # Each employer is searched with the title it advertised, which finds its own listing far more often.
    return general + [f"{company} {title} {kind} {place}"
                      for company, title in list(employers.items())[:EMPLOYER_QUERIES]]


def _web_reports(state: ScoutState, postings: list[Posting], kind: str) -> list[dict]:
    intent = state["intent"]
    name, instructions = KINDS[kind]
    yearly = kind != "stipend"
    place = " ".join(filter(None, [intent["location"], COUNTRY_NAMES.get(intent["country"], "")]))
    employers = {}
    for posting in postings:
        if posting["company"]:
            employers.setdefault(posting["company"], posting["title"])
    # For conversions: the full-time titles the user added, or the role without the word "intern".
    targets = [t for t in state.get("added_titles", []) if not analysis.INTERN_TITLE.search(t)]
    targets = targets or [" ".join(analysis.INTERN_TITLE.sub(" ", intent["role"]).split()) or intent["role"]]
    found_pages = {}
    for query in _queries(intent, employers, place, kind, targets):
        try:
            found_pages |= {r["url"]: r for r in tavily.search(query)}
        except tavily.SearchUnavailable:
            continue
    sources = [s for s in found_pages.values() if HAS_PAY.search(s["content"][:SOURCE_CHARS])]
    wanted = f"Wanted role: {intent['role']}\nSeniority: {intent['seniority'] or 'any'}\nLocation: {place}"
    if kind == "conversion":
        wanted += f"\nFull-time titles that count: {', '.join(targets)}"
    reports, claims = [], []
    for start in range(0, len(sources), SOURCE_BATCH):
        batch = sources[start:start + SOURCE_BATCH]
        listing = "\n\n".join(f"<source {i}>\n{s['title']}\n{s['content'][:SOURCE_CHARS]}\n</source {i}>"
                              for i, s in enumerate(batch))
        try:
            found = llm.structured(PayReports, instructions, f"{wanted}\n\n{listing}")
        except llm.LLMUnavailable:
            continue
        for report in found.reports:
            if not 0 <= report.source < len(batch):
                continue
            source, why = batch[report.source], []
            # Only the part the model was shown can support its claim.
            shown = {**source, "content": source["content"][:SOURCE_CHARS]}
            checked = analysis.check_report(report.model_dump(), shown, intent["country"], not yearly, why)
            if checked and yearly and analysis.is_higher_level(
                    source["title"], f"{intent['seniority']} {intent['role']}"):
                checked, why = None, ["a senior role, which was not asked for"]
            if checked and analysis.is_job_title(checked["company"], intent["role"]):
                checked, why = None, ["a job title, not a company"]
            if checked:
                reports.append(checked)
            claims.append({"company": report.company, "low": report.amount_min, "high": report.amount_max,
                           "per": report.period, "used": bool(checked), "why_not": why[0] if why else "",
                           "link": source["url"]})
    audit.record("pay", f"Web {name}: {len(reports)} of {len(claims)} figures accepted", figures=claims)
    return reports


def research(state: ScoutState) -> dict:
    postings = [state["postings"][i] for i in state.get("relevant_ids", [])]
    if not tavily.available():
        return {"full_text_count": 0, "web_reports": [], "fulltime_reports": []}
    updated, notes = {}, []
    try:
        updated = _read_ads(postings)
    except tavily.SearchUnavailable:
        notes.append("The full ads could not be opened, so skills come from the short previews only.")
    if updated:
        notes.append(f"{len(updated)} of {len(postings)} ads were read in full; "
                     "the rest only as a short preview, so skill counts are minimums.")
    intern = analysis.is_intern(state["intent"]["role"], state["intent"]["seniority"])
    kind = "stipend" if intern else "salary"
    reports = _web_reports(state, postings, kind)
    # An employer hiring an intern also needs to know what a full-time offer afterwards costs.
    fulltime = _web_reports(state, postings, "conversion") if intern else []
    notes.append(f"Web {kind} figures come from public web pages, not from employers. Open the links to check them."
                 if reports or fulltime else f"No {kind} reports with a clear amount were found on the web.")
    return {"postings": updated, "full_text_count": len(updated), "web_reports": reports,
            "fulltime_reports": fulltime, "notes": notes}
