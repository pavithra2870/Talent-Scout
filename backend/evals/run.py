"""Score the agent against hand-checked answers, without any job search.

From backend/:  python -m evals.freeze   (once)
                python -m evals.run      (or name the evals: grounding clarify relevance skills skills_unseen)

All scores are printed and sent to Langfuse when its keys are set.
evals/results.md reports grounding, clarify and relevance; the skill evals are for development.
"""

import csv
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from app import adzuna, analysis, llm
from app.adzuna import COUNTRIES
from app.config import get_settings
from app.nodes import analyse, fetch, intake
from app.storage import DATA_DIR
from app.tracing import tracing_callbacks

HERE = Path(__file__).parent
AD_CHARS = 2000  # the skill eval shows the model exactly what the labeller read
REPORTED = ("grounding", "clarify", "relevance")
RELEVANCE_REPEATS = 3
SKILL_REPEATS = 3


def labels(name: str) -> list[dict]:
    with open(HERE / "labels" / name, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def frozen_runs() -> list[dict]:
    path = DATA_DIR / "evals" / "runs.json"
    if not path.exists():
        raise SystemExit("No frozen ads. Run: python -m evals.freeze")
    return json.loads(path.read_text(encoding="utf-8"))


def share(part: int, whole: int) -> float:
    return part / whole if whole else 0.0


def precision_recall(hit: int, predicted: int, wanted: int) -> dict:
    precision, recall = share(hit, predicted), share(hit, wanted)
    return {"precision": precision, "recall": recall,
            "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.0}


# --- Grounding: does every number trace back to the ads? ---------------------

def check_brief(run: dict) -> list[tuple[str, bool]]:
    brief, postings, ids = run["brief"], run["postings"], set(run["relevant_ids"])
    market, intent = brief["market"], run["intent"]
    cited = [i for insight in brief["insights"] for i in insight["posting_ids"]]
    checks = [("every cited ad is one the run kept", all(i in ids and i in brief["evidence"] for i in cited)),
              ("relevant count matches the ads kept", market["demand"]["relevant"] == len(ids)),
              ("each insight's count matches its ads",
               all(i["postings"] == len(i["posting_ids"]) for i in brief["insights"] if i["posting_ids"]))]

    pay = market["pay"]
    paid = [postings[i] for i in run["relevant_ids"]]
    if analysis.is_intern(intent["role"], intent["seniority"]):
        paid = [p for p in paid if analysis.INTERN_TITLE.search(p["title"])]
    local = COUNTRIES[intent["country"]]
    again = analysis.pay_stats(paid, local, pay["currency"], pay["period"])
    checks.append(("advertised pay is the same when recomputed from the ads",
                   all(again[key] == pay[key] for key in ("median", "p25", "p75", "disclosed"))))

    facts = " ".join(i["finding"] for i in brief["insights"]) + f" {market['demand']['relevant']}"
    checks.append(("no number in the summary is missing from the findings",
                   not analysis.unsupported_numbers(brief["summary"], facts)))

    web = [r for key in ("web_stipend", "web_salary") if market.get(key) for r in market[key]["reports"]]
    checks.append(("every web figure has a source link", all(r["url"].startswith("http") for r in web)))
    return checks


def grounding() -> tuple[dict, list[str]]:
    results = [(run["intent"]["role"], name, ok) for run in frozen_runs() for name, ok in check_brief(run)]
    failures = [f"{role}: failed, {name}" for role, name, ok in results if not ok]
    return {"checks passed": share(sum(ok for _, _, ok in results), len(results))}, failures


# --- Clarify: does it pause when it should, and only then? -------------------

def clarify() -> tuple[dict, list[str]]:
    cases = labels("clarify.csv")
    real, adzuna.count_place = adzuna.count_place, lambda country, location: 100  # no job search in evals
    misses, asked_right, asked, wanted = [], 0, 0, 0
    try:
        for case in cases:
            state = {"request": {"role": case["role"], "location": case["location"]}}
            paused = bool(intake.assess(state).get("questions"))
            should = case["should_ask"] == "yes"
            asked += paused
            wanted += should
            asked_right += paused and should
            if paused != should:
                misses.append(f"'{case['role']}' in '{case['location']}': "
                              f"{'asked, though it was clear' if paused else 'did not ask'}")
    finally:
        adzuna.count_place = real
    scores = {"accuracy": share(len(cases) - len(misses), len(cases))}
    found = precision_recall(asked_right, asked, wanted)
    return scores | {"precision": found["precision"], "recall": found["recall"]}, misses


# --- Relevance: does it keep the right ads? ----------------------------------

def relevance() -> tuple[dict, list[str]]:
    runs = {run["intent"]["role"]: run for run in frozen_runs()}
    cases = labels("relevance.csv")
    totals, wrong = [0, 0, 0], {}
    kept_each_time = []
    for _ in range(RELEVANCE_REPEATS):
        kept_total = 0
        for role in dict.fromkeys(case["role"] for case in cases):
            mine = [c for c in cases if c["role"] == role]
            state = {"intent": runs[role]["intent"], "checked_titles": {},
                     "postings": {c["ad_id"]: runs[role]["postings"][c["ad_id"]] for c in mine}}
            result = fetch.check_results(state)
            if result["notes"]:  # the model was unavailable and everything was kept
                raise llm.LLMUnavailable("relevance check unavailable")
            kept = set(result["relevant_ids"])
            wanted = {c["ad_id"] for c in mine if c["label"] == "keep"}
            totals[0] += len(kept & wanted)
            totals[1] += len(kept)
            totals[2] += len(wanted)
            kept_total += len(kept)
            for case in mine:
                if (case["ad_id"] in kept) != (case["ad_id"] in wanted):
                    key = f"{role}: {'kept' if case['ad_id'] in kept else 'dropped'} '{case['title']}'"
                    wrong[key] = wrong.get(key, 0) + 1
        kept_each_time.append(kept_total)
    misses = [f"{key} ({times} of {RELEVANCE_REPEATS} runs)" for key, times in wrong.items()]
    misses.append(f"ads kept in each run: {', '.join(map(str, kept_each_time))}")
    return precision_recall(*totals), misses


# --- Skills: does it find what an ad asks for? -------------------------------

def _words(skill: str) -> frozenset[str]:
    text = skill.strip().lower().translate(analysis.HYPHENS)
    text = analysis.SKILL_ALIASES.get(text, text).lower().replace("isation", "ization")
    # "wireframes" and "wireframing" are one skill.
    return frozenset(re.sub(r"(ing|es|s)$", "", w).rstrip("e") if len(w) > 4 else w
                     for w in re.findall(r"[a-z0-9+#]+", text))


def match_skills(found: list[str], wanted: list[str]) -> tuple[list[str], list[str]]:
    """One-to-one. Same words, or all the words of one inside the other. Returns (extra, missed)."""
    left = list({_words(w): w for w in wanted if _words(w)}.items())
    unmatched = []
    for words, skill in sorted({_words(f): f for f in found if _words(f)}.items(), key=lambda item: -len(item[0])):
        hit = next((i for i, (w, _) in enumerate(left) if w == words), None)
        if hit is None:
            hit = next((i for i, (w, _) in enumerate(left) if w <= words or words <= w), None)
        if hit is None:
            unmatched.append(skill)
        else:
            left.pop(hit)
    return unmatched, [skill for _, skill in left]


def skills(name: str = "skills.csv") -> tuple[dict, list[str]]:
    """Scores what the app would count: a skill the ad's own text does not contain is discarded."""
    ads = {i: ad for run in frozen_runs() for i, ad in run["postings"].items()}
    wanted = {c["ad_id"]: [s.strip() for s in c["skills (separated by ;)"].split(";") if s.strip()]
              for c in labels(name)}
    postings = [ads[i] | {"description": ads[i]["description"][:AD_CHARS]} for i in wanted]

    hit = predicted = total = 0
    misses = []
    for repeat in range(SKILL_REPEATS):
        read = [row for batch in analyse.make_batches(postings) for row in analyse._read_skills(batch)]
        if not read:
            raise llm.LLMUnavailable("no skills came back")
        for posting in postings:
            found = [s["skill"] for s in analysis.skill_stats([posting], read, top=200, min_employers=1)]
            expected = wanted[posting["id"]]
            extra, missed = match_skills(found, expected)
            listed = len({_words(w) for w in expected if _words(w)})
            matched = listed - len(missed)
            hit += matched
            predicted += matched + len(extra)
            total += listed
            if repeat == 0:
                misses.append(f"{posting['title']}: missed [{', '.join(missed)}]; extra [{', '.join(extra)}]")
    return precision_recall(hit, predicted, total), misses


def skills_unseen() -> tuple[dict, list[str]]:
    """Ads that were never looked at while writing the instructions."""
    return skills("skills_unseen.csv")


# -----------------------------------------------------------------------------

EVALS = {"grounding": grounding, "clarify": clarify, "relevance": relevance, "skills": skills,
         "skills_unseen": skills_unseen}


def send_to_langfuse(name: str, scores: dict) -> None:
    if not tracing_callbacks():
        return
    from langfuse import get_client

    client = get_client()
    with client.start_as_current_observation(name=f"eval {name}") as span:
        for metric, value in scores.items():
            span.score_trace(name=f"{name} {metric}", value=round(value, 4))
    client.flush()


def main(names: list[str]) -> None:
    get_settings()
    rows = []
    for name in names or EVALS:
        started = time.time()
        try:
            scores, notes = EVALS[name]()
        except llm.LLMUnavailable as error:
            print(f"{name}: not run ({error})")
            continue
        print(f"{name}: " + ", ".join(f"{m} {v:.0%}" for m, v in scores.items()) + f" ({time.time() - started:.0f}s)")
        for note in notes:
            print(f"  - {note}")
        if name in REPORTED:
            rows += [f"| {name} | {metric} | {value:.0%} |" for metric, value in scores.items()]
        send_to_langfuse(name, scores)
    # A partial run must not replace the full report.
    if not names:
        write_results(rows)


def write_results(rows: list[str]) -> None:
    stamp = datetime.now(timezone.utc).strftime("%d %b %Y")
    (HERE / "results.md").write_text("\n".join(
        ["# Eval results", "", stamp, "", "| Eval | Measure | Score |", "|---|---|---|", *rows, ""]), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1:])
