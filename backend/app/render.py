"""Brief as readable Markdown."""


def _web_pay(web: dict | None, title: str) -> list[str]:
    if not web:
        return []
    return ["", f"## {title}", "",
            "| Company | Low | High | Source |", "|---|---|---|---|",
            *[f"| {r['company']} | {web['currency']} {r['low']:,} | {web['currency']} {r['high']:,} | {r['url']} |"
              for r in web["reports"]]]


def _asks(asks: dict | None) -> list[str]:
    if not asks:
        return []
    experience, mode = asks["experience"], asks["work_mode"]
    bands = ", ".join(f"{b['label']}: {b['ads']}" for b in experience["bands"] if b["ads"])
    modes = ", ".join(f"{m['label']}: {m['ads']}" for m in mode["modes"] if m["ads"])
    return ["", "## What the ads ask for", "",
            f"- **Experience** (stated by {experience['stated']} of {asks['total']} ads): {bands or 'not stated'}",
            f"- **Work mode** (stated by {mode['stated']} of {asks['total']} ads): {modes or 'not stated'}"]


def _titles(rows: list[dict] | None) -> list[str]:
    if not rows:
        return []
    return ["", "## Job titles compared", "", "| Title | Ads | Employers | Median pay in ads |", "|---|---|---|---|",
            *[f"| {r['title']} | {r['ads']} | {r['employers']} | "
              + (f"{r['currency']} {r['median']:,} a {r['period']} ({r['paid_ads']} {'ad' if r['paid_ads'] == 1 else 'ads'})" if r["median"] else "not stated")
              + " |" for r in rows]]


def to_markdown(brief: dict) -> str:
    rec, notes = brief["recommendations"], brief["run_notes"]
    lines = [
        f"# Talent market brief: {brief['role']}, {brief['location']}", "",
        brief["summary"], "",
        f"**Hiring outlook: {brief['outlook']}.** {brief['outlook_reason']}", "",
        "## Insights", "",
        "| Area | Finding | Confidence | Postings |", "|---|---|---|---|",
        *[f"| {i['dimension']} | {i['finding']} | {i['confidence']} | {i['postings']} |"
          for i in brief["insights"]],
        "", "## Recommendations", "",
        f"- **Job title:** {rec['job_title']}",
        f"- **Salary band:** {rec['salary_band']}",
        f"- **Skills to lead with:** {', '.join(rec['lead_skills']) or 'not enough evidence'}",
        *_asks(brief["market"].get("asks")),
        *_titles(brief["market"].get("titles")),
        *_web_pay(brief["market"].get("web_stipend"), "Stipends reported on the web (per month)"),
        *_web_pay(brief["market"].get("web_salary"), "Salaries reported on the web (per year)"),
        *_web_pay((brief["market"].get("fulltime") or {}).get("ads"), "Full-time pay in job ads (per year)"),
        *_web_pay((brief["market"].get("fulltime") or {}).get("web"), "Full-time pay reported on the web (per year)"),
        "", "## Run notes", "",
        f"- Postings fetched: {notes['postings_fetched']}; analysed: {notes['postings_analysed']}; "
        f"search retries: {notes['search_retries']}",
        *[f"- Asked: {qa['question']} Answer: {qa['answer'] or '(none)'}"
          for qa in notes["questions_and_answers"]],
        *[f"- {note}" for note in notes["assumptions"]],
        "", "Confidence: High = 30 or more postings, Medium = 10 to 29, Low = under 10. "
        "Lowered one step when pay is rarely disclosed or widely spread. Skill findings are at most Medium.",
        "", f"Source: {brief['source']}", "",
    ]
    return "\n".join(lines)
