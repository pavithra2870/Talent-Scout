"""What the ads ask of applicants, and how the searched job titles compare. All counted in code."""

import re

from app import analysis
from app.adzuna import COUNTRIES
from app.state import Posting

BANDS = [("0 to 1 years", 0, 1), ("2 to 3 years", 2, 3), ("4 to 5 years", 4, 5), ("6 years or more", 6, 99)]

# Deliberately narrow: "hybrid cloud" or "remote sensing" says nothing about where the person works.
_PLACE = r"(?:work|working|role|job|position|internship|model|mode|setup|schedule)"
WORK_MODES = [
    ("Hybrid", rf"\bhybrid[\s-]+{_PLACE}|{_PLACE}\s*(?:type)?\s*[:\-–(]\s*hybrid\b|\(hybrid\)"),
    ("Remote", rf"\b(?:fully|100%)\s+remote\b|\bremote[\s-]+(?:first\b|{_PLACE})|\bwork(?:ing)?[\s-]+from[\s-]+home\b"
               rf"|\bwfh\b|{_PLACE}\s*(?:type)?\s*[:\-–(]\s*remote\b|\(remote\)"),
    ("Office", rf"\bon-?site\b(?!\s+(?:support|interview))|\bin[\s-]office\b|\bwork(?:ing)?[\s-]+from[\s-](?:the\s+)?office\b"),
]


def work_mode(posting: Posting) -> str | None:
    """Where the ad says the work happens, or None if it does not say."""
    heading = f"{posting['title']} {posting['location']}"
    for name, word in (("Hybrid", "hybrid"), ("Remote", "remote")):
        if re.search(rf"\b{word}\b", heading, re.IGNORECASE):
            return name
    for name, pattern in WORK_MODES:
        if re.search(pattern, posting["description"], re.IGNORECASE):
            return name
    return None


def asks(postings: list[Posting]) -> dict:
    years = [y for y in (analysis.years_required(p["description"]) for p in postings) if y is not None]
    modes = [m for m in (work_mode(p) for p in postings) if m]
    return {
        "total": len(postings),
        "experience": {"stated": len(years),
                       "bands": [{"label": label, "ads": sum(low <= y <= high for y in years)}
                                 for label, low, high in BANDS]},
        "work_mode": {"stated": len(modes),
                      "modes": [{"label": name, "ads": modes.count(name)} for name in ("Office", "Hybrid", "Remote")]},
    }


def titles(postings: list[Posting], searched: list[str], local: str, currency: str, intern: bool) -> list[dict]:
    """Each ad is counted once, under the most specific searched title it matches."""
    searched = list(dict.fromkeys(searched))
    groups: dict[str, list[Posting]] = {title: [] for title in searched}
    for posting in postings:
        matched = [t for t in searched if analysis.matches_title(posting["title"], t)]
        groups.setdefault(max(matched, key=lambda t: len(t.split())) if matched else "Other titles", []).append(posting)

    rows = []
    for title, group in groups.items():
        monthly = intern and bool(analysis.INTERN_TITLE.search(title))
        paid = group
        if title == "Other titles":
            paid = []  # a mix of jobs has no single salary
        elif monthly:
            paid = [p for p in group if analysis.INTERN_TITLE.search(p["title"])]
        elif intern:  # a full-time title beside an intern search: first jobs only
            paid = [p for p in group
                    if (analysis.years_required(p["description"]) or 0) <= analysis.FRESHER_MAX_YEARS]
        period = "month" if monthly else "year"
        pay = analysis.pay_stats(paid, local, currency, period)
        rows.append({"title": title, "ads": len(group), "employers": len({p["company"] for p in group if p["company"]}),
                     "median": pay["median"], "paid_ads": pay["disclosed"], "currency": pay["currency"],
                     "period": period})
    rows.sort(key=lambda r: (r["title"] == "Other titles", -r["ads"]))
    return rows


def from_state(state: dict) -> dict:
    """The two extra parts of a brief, from a run's saved state."""
    postings = [state["postings"][i] for i in state.get("relevant_ids", [])]
    intent = state["intent"]
    local = COUNTRIES[intent["country"]]
    currency = (state["request"].get("currency") or local).upper()
    searched = state["plan"]["titles"] + state.get("added_titles", [])
    return {"asks": asks(postings),
            "titles": titles(postings, searched, local, currency,
                             analysis.is_intern(intent["role"], intent["seniority"]))}
