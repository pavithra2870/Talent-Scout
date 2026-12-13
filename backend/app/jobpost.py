"""A draft job post from a finished brief. Code fills the facts; the model writes only the two loose parts."""

import json
import re

from app import llm, prompts
from app.schemas import PostText

# Anything the employer has not told us: promising it in an advert would be inventing it.
UNPROVEN = re.compile(
    r"\d|\b(benefits?|insurance|bonus|equity|stocks?|esops?|perks?|salary|stipend|compensation|ppo|pre-placement|"
    r"full[- ]time|conversion|flexible|remote|hybrid|on-?site|mentor\w*|certificates?|degree|bachelor\w*|master\w*|"
    r"years?|leading|fastest|award\w*|culture|sector|industry)\b", re.IGNORECASE)
MODES = {"remote": "Remote", "hybrid": "Hybrid", "onsite": "Office"}


def _template(title: str, skills: list[str]) -> PostText:
    return PostText(intro=f"We are hiring for the role of {title}.",
                    responsibilities=[f"Work on tasks that use {skill}" for skill in skills[:4]])


def _pay(market: dict, offer: int | None) -> tuple[str, str]:
    """(the pay line, where it came from)."""
    pay = market["pay"]
    web = market.get("web_stipend") or market.get("web_salary")
    if offer:
        return f"{pay['currency']} {offer:,} a {pay['period']}", "your figure"
    for figures, source in ((pay, "the middle half of job ads"), (web, "the middle half of web reports")):
        if figures and figures.get("median"):
            return (f"{figures['currency']} {figures['p25']:,} to {figures['p75']:,} a {figures['period']}", source)
    return "[add the pay]", "no pay figure was found"


def _bullets(items: list[str]) -> str:
    return "\n".join(f"- {item}" for item in items)


def draft(brief: dict, work_mode: str = "", offer: int | None = None, company: str = "",
          how_to_apply: str = "") -> dict:
    title = brief["recommendations"]["job_title"]
    skills = [s["skill"] for s in brief["market"]["skills"]]
    must, nice = skills[:5], skills[5:10]
    try:
        text = llm.structured(PostText, prompts.JOB_POST,
                              json.dumps({"job_title": title, "location": brief["location"], "skills": must}))
    except llm.LLMUnavailable:
        text = _template(title, must)
    safe = _template(title, must)
    intro = " ".join(s for s in re.split(r"(?<=[.!?])\s+", text.intro) if s and not UNPROVEN.search(s))
    duties = [line.strip(" -•") for line in text.responsibilities if not UNPROVEN.search(line)][:5]

    pay, pay_source = _pay(brief["market"], offer)
    parts = [f"# {title} at {company}" if company else f"# {title}",
             f"Location: {brief['location']}\nWork mode: {MODES.get(work_mode, '[office, hybrid or remote]')}\nPay: {pay}",
             intro or safe.intro]
    if duties or safe.responsibilities:
        parts.append(f"## What you will do\n{_bullets(duties or safe.responsibilities)}")
    parts.append(f"## Must have\n{_bullets(must) if must else '- [add the skills you need]'}")
    if nice:
        parts.append(f"## Good to have\n{_bullets(nice)}")
    parts.append(f"## How to apply\n{how_to_apply or '[add how to apply]'}")
    return {"post": "\n\n".join(parts), "pay_source": pay_source}
