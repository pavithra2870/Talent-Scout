"""Every number in the brief is computed here, with no LLM involved."""

import re
from collections import Counter
from datetime import datetime, timezone
from statistics import median, quantiles

from app.state import Posting

HIGH_EVIDENCE = 30
MEDIUM_EVIDENCE = 10
HOURS_PER_YEAR = 2080

# (values below this are hourly, below this are monthly, annual values above this are errors)
PAY_LIMITS = {
    "INR": (5_000, 100_000, 50_000_000),
    "ZAR": (1_000, 60_000, 20_000_000),
    "MXN": (1_000, 60_000, 20_000_000),
}
DEFAULT_PAY_LIMITS = (500, 15_000, 2_000_000)

# Approximate value of 1 unit in USD. Only used when another currency is requested.
USD_RATES = {
    "USD": 1.0, "EUR": 1.08, "GBP": 1.27, "INR": 0.012, "AUD": 0.65, "BRL": 0.18, "CAD": 0.72,
    "CHF": 1.12, "MXN": 0.055, "NZD": 0.60, "PLN": 0.25, "SGD": 0.74, "ZAR": 0.055,
}

SKILL_ALIASES = {
    "postgres": "PostgreSQL", "postgresql": "PostgreSQL", "js": "JavaScript", "javascript": "JavaScript",
    "ts": "TypeScript", "typescript": "TypeScript", "k8s": "Kubernetes", "kubernetes": "Kubernetes",
    "ms excel": "Excel", "microsoft excel": "Excel", "excel": "Excel", "powerbi": "Power BI",
    "power bi": "Power BI", "ms power bi": "Power BI", "py": "Python", "python": "Python",
    "c/c++": "C++", "c++": "C++",
    "amazon web services": "AWS", "aws": "AWS", "google cloud platform": "GCP", "gcp": "GCP",
    "node": "Node.js", "nodejs": "Node.js", "node.js": "Node.js", "react.js": "React", "reactjs": "React",
    "react": "React", "ml": "Machine learning", "machine learning": "Machine learning",
}


INTERN_TITLE = re.compile(r"\b(intern|internship|trainee|apprentice)\b", re.IGNORECASE)
# Plausible monthly stipends; anything outside is a misreading.
STIPEND_RANGE = {"INR": (3_000, 500_000), "USD": (500, 25_000)}  # a month
SALARY_RANGE = {"INR": (150_000, 30_000_000), "USD": (20_000, 1_000_000)}  # a year
MIN_WEB_COMPANIES = 3
# A salary "per month" above this is almost always a yearly figure or a typo.
MONTHLY_SALARY_CEILING = {"INR": 300_000, "USD": 30_000}
SENIOR_WORDS = re.compile(r"\b(senior|sr|lead|principal|staff|head|director)\b", re.IGNORECASE)
# Sites that list jobs: the model sometimes names one as the employer.
JOB_BOARDS = {"bebee", "hiredoor", "hellointern", "internshala", "myinternships", "carrerlift", "talentd",
              "jooble", "adzuna", "leetcode"}


def is_intern(role: str, seniority: str) -> bool:
    return seniority.lower() == "intern" or bool(INTERN_TITLE.search(role))


def money_amounts(text: str) -> set[float]:
    """Every amount written in a text, with k and lakh expanded. '40-50k' gives 40000 and 50000."""
    scales = {"k": 1_000, "lakh": 100_000, "lac": 100_000, "l": 100_000, "lpa": 100_000, "lpm": 100_000,
              "lakhs": 100_000, "cr": 10_000_000, "crore": 10_000_000}
    number = r"(\d+(?:,\d+)*(?:\.\d+)?)"
    suffix = r"(?:\s*(k|lakhs|lakh|lac|lpa|lpm|l|crore|cr)(?![a-z]))?"
    pattern = rf"{number}{suffix}(?:\s*(?:-|–|—|to)\s*(?:₹|\$|rs\.?|inr)?\s*{number}{suffix})?"
    found = set()
    for first, first_scale, second, second_scale in re.findall(pattern, text.lower()):
        value = float(first.replace(",", ""))
        shared = first_scale or (second_scale if value < 1000 else "")
        found.add(value * scales.get(shared, 1))
        if second:
            found.add(float(second.replace(",", "")) * scales.get(second_scale, 1))
    return found


def check_report(report: dict, source: dict, country: str, intern: bool,
                 why: list[str] | None = None) -> dict | None:
    """A reported stipend (monthly) or salary (yearly), or None unless the source really says it.

    The reason for a rejection is appended to `why`, for the audit.
    """
    def reject(reason: str) -> None:
        if why is not None:
            why.append(reason)

    currency = {"in": "INR", "us": "USD"}.get(country)
    text = f"{source['title']} {source['content']}"
    amounts = money_amounts(text)
    low, high = sorted((report["amount_min"], report["amount_max"]))
    company = _clean(report["company"]).split()
    if INTERN_TITLE.search(report["company"]) or JOB_BOARDS & {*company} or "generic" in company:
        return reject("a page heading or a job board, not an employer")
    if not currency or not company or company[0] not in _clean(text) or low not in amounts or high not in amounts:
        return reject("the company or the amount is not written on the page")
    if not intern and report["period"] == "month" and high > MONTHLY_SALARY_CEILING[currency]:
        return reject("too large to be a monthly salary")
    per_year = {"month": 12, "year": 1, "hour": HOURS_PER_YEAR}[report["period"]]
    factor = per_year / 12 if intern else per_year
    floor, ceiling = (STIPEND_RANGE if intern else SALARY_RANGE)[currency]
    low, high = round(low * factor), round(high * factor)
    if low < floor or high > ceiling:
        return reject("outside the believable range")
    return {"company": report["company"].strip(), "low": low, "high": high, "url": source["url"]}


def _words(text: str) -> list[str]:
    return _clean(text).split()


def excluded_words(removed: list[str], kept: list[str]) -> list[str]:
    """What makes the removed titles different: dropping 'Product Design Intern' excludes 'design'."""
    keep = {word for title in kept for word in _words(title)}
    return sorted({word for title in removed for word in _words(title)} - keep)


def has_excluded(ad_title: str, excluded: list[str]) -> bool:
    return any(word.startswith(banned) for banned in excluded for word in _words(ad_title))


def matches_title(ad_title: str, wanted: str) -> bool:
    """Every word of a title the user asked for is in the ad's title, at the same level."""
    words = set(_words(ad_title))
    if is_higher_level(ad_title, wanted):
        return False
    if wanted.lower() == "associate product manager" and "apm" in words:
        return True
    return set(_words(wanted)) <= words


def is_higher_level(source_title: str, wanted: str) -> bool:
    """A senior listing says nothing about pay for a role that was not asked for as senior."""
    return bool(SENIOR_WORDS.search(source_title)) and not SENIOR_WORDS.search(wanted)


def is_job_title(name: str, role: str) -> bool:
    """'Data Analyst' is not an employer: the model sometimes reads a page heading as one."""
    return set(_clean(name).split()) <= set(_clean(role).split())


FRESHER_MAX_YEARS = 1  # an ad asking for more than this at the least is not a first job
_YEARS = r"(\d{1,2})\s*(?:\+|(?:-|–|—|to)\s*\d{1,2}\s*\+?)?\s*(?:years?|yrs?)"


def years_required(text: str) -> int | None:
    """The least experience an ad asks for, or None if it does not say."""
    # "5 years in product", "2 yrs of work experience": a lookahead, so two figures close together both count.
    found = re.findall(rf"{_YEARS}(?=\s*(?:of\b|in\b|as\b|exp\b|[^.\n]{{0,60}}?experience))", text, re.IGNORECASE)
    found += re.findall(rf"experience\s*(?:required)?\s*[:\-–]?\s*{_YEARS}", text, re.IGNORECASE)
    # "Founders with 13 years of experience" is about the company, not the applicant.
    plausible = [int(years) for years in found if int(years) <= 10]
    return min(plausible) if plausible else None


def fulltime_ads(postings: list[Posting], currency: str) -> tuple[dict | None, int]:
    """(yearly salaries stated in full-time ads open to freshers, how many experienced ones were skipped)."""
    rows, skipped = [], 0
    for posting in postings:
        result = annual_pay(posting, currency)
        if not result:
            continue
        if (years_required(posting["description"]) or 0) > FRESHER_MAX_YEARS:
            skipped += 1
            continue
        values = [v for v in (posting["salary_min"], posting["salary_max"]) if v]
        factor = result[0] / (sum(values) / len(values))
        rows.append({"company": posting["company"] or posting["title"], "low": round(min(values) * factor),
                     "high": round(max(values) * factor), "url": posting["url"]})
    return web_pay_stats(rows, currency, "year"), skipped


def web_pay_stats(reports: list[dict], currency: str, period: str) -> dict | None:
    """One figure per company, so a company reposted on many sites counts once."""
    by_company: dict[str, list[dict]] = {}
    for report in reports:
        by_company.setdefault(_clean(report["company"]), []).append(report)
    if not by_company:
        return None
    rows = [sorted(group, key=lambda r: r["low"] + r["high"])[len(group) // 2] for group in by_company.values()]
    rows.sort(key=lambda r: -(r["low"] + r["high"]))
    stats = {"currency": currency, "period": period, "companies": len(rows), "reports": rows,
             "median": None, "p25": None, "p75": None}
    if len(rows) >= MIN_WEB_COMPANIES:
        middles = [(r["low"] + r["high"]) / 2 for r in rows]
        q1, _, q3 = quantiles(middles, n=4, method="inclusive")
        stats |= {"median": round(median(middles)), "p25": round(q1), "p75": round(q3)}
    return stats


def _clean(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def dedupe(postings: list[Posting]) -> list[Posting]:
    """The same ad is often listed several times under different IDs."""
    seen, unique = set(), []
    for posting in postings:
        key = (_clean(posting["title"]), _clean(posting["company"]), _clean(posting["location"]),
               _clean(posting["description"])[:100])
        if key not in seen:
            seen.add(key)
            unique.append(posting)
    return unique


def annual_pay(posting: Posting, currency: str) -> tuple[float, bool] | None:
    """(yearly midpoint, was converted) or None if pay is missing, predicted or implausible."""
    if posting["salary_predicted"]:
        return None
    values = [v for v in (posting["salary_min"], posting["salary_max"]) if v]
    if not values:
        return None
    pay = sum(values) / len(values)
    hourly, monthly, ceiling = PAY_LIMITS.get(currency, DEFAULT_PAY_LIMITS)
    factor = HOURS_PER_YEAR if pay < hourly else 12 if pay < monthly else 1
    pay *= factor
    return (pay, factor != 1) if pay <= ceiling else None


def pay_stats(postings: list[Posting], local_currency: str, currency: str, period: str = "year") -> dict:
    disclosed, converted, rows = {}, 0, []
    for posting in postings:
        result = annual_pay(posting, local_currency)
        if result:
            disclosed[posting["id"]] = result[0]
            # The ad's own range, scaled the same way as its midpoint.
            stated = [v for v in (posting["salary_min"], posting["salary_max"]) if v]
            scale = result[0] * len(stated) / sum(stated)
            rows.append((posting, min(stated) * scale, max(stated) * scale))
            converted += result[1]
    if currency not in USD_RATES:
        currency = local_currency
    rate = USD_RATES[local_currency] / USD_RATES[currency]
    if period == "month":
        rate /= 12
    values = sorted(v * rate for v in disclosed.values())
    rows.sort(key=lambda row: -(row[1] + row[2]))
    stats = {
        "rows": [{"company": posting["company"], "low": round(low * rate), "high": round(high * rate),
                  "url": posting["url"]} for posting, low, high in rows],
        "currency": currency, "period": period, "disclosed": len(values),
        "disclosed_pct": round(100 * len(values) / len(postings)) if postings else 0,
        "period_converted": converted, "currency_converted": currency != local_currency,
        "ids": list(disclosed), "median": None, "p25": None, "p75": None,
    }
    if values:
        q1, _, q3 = quantiles(values, n=4, method="inclusive") if len(values) > 1 else values * 3
        stats |= {"median": round(median(values)), "p25": round(q1), "p75": round(q3)}
    return stats


def demand_stats(postings: list[Posting], total_reported: int, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    ages = []
    for posting in postings:
        try:
            created = datetime.fromisoformat(posting["created"].replace("Z", "+00:00"))
        except ValueError:
            continue
        # One source gives dates without a time zone; read those as UTC.
        ages.append((now - (created if created.tzinfo else created.replace(tzinfo=timezone.utc))).days)
    employers = Counter(p["company"] for p in postings if p["company"])
    count = len(postings)
    return {
        "relevant": count,
        "total_reported": total_reported,
        "posted_within_14_days": sum(age <= 14 for age in ages),
        "fresh_pct": round(100 * sum(age <= 14 for age in ages) / len(ages)) if ages else 0,
        "median_age_days": round(median(ages)) if ages else None,
        "employers": len(employers),
        "top_employers": [{"name": n, "postings": c} for n, c in employers.most_common(5)],
    }


# Ads are full of typographic hyphens ("in‑app"), which would otherwise never match.
HYPHENS = str.maketrans({c: "-" for c in "\u2010\u2011\u2012\u2013\u2014"})


def _mentions(skill: str, text: str) -> bool:
    text = text.translate(HYPHENS)
    skill = skill.translate(HYPHENS)
    spellings = {skill} | {alias for alias, name in SKILL_ALIASES.items() if name == skill}
    return any(re.search(rf"(?<![a-z0-9]){re.escape(s.lower())}(?![a-z0-9])", text) for s in spellings)


def found_skills(extracted: list[dict]) -> list[str]:
    """The distinct phrases read from the ads, for grouping."""
    return sorted({raw.strip().lower().translate(HYPHENS) for row in extracted for raw in row["skills"]})


def skill_stats(postings: list[Posting], extracted: list[dict], top: int = 10,
                synonyms: dict[str, str] | None = None, min_employers: int = 2) -> list[dict]:
    """Counted once per posting, and only if the posting text really contains the skill.

    synonyms maps a phrase to its group name; the ad must still contain the phrase itself.
    """
    synonyms = synonyms or {}
    texts = {p["id"]: f"{p['title']} {p['description']}".lower() for p in postings}
    companies = {p["id"]: p["company"].lower() or p["id"] for p in postings}
    found: dict[str, set[str]] = {}
    names: dict[str, str] = {}
    for row in extracted:
        text = texts.get(row["id"])
        if text is None:
            continue
        for raw in row["skills"]:
            skill = SKILL_ALIASES.get(raw.strip().lower(), raw.strip())
            # Single letters ("C", "R") match too much else, such as "Series C".
            if len(skill) < 2 or not (_mentions(skill, text) or _mentions(raw.strip(), text)):
                continue
            skill = synonyms.get(raw.strip().lower().translate(HYPHENS), skill)
            key = skill.lower()
            names.setdefault(key, skill)
            found.setdefault(key, set()).add(row["id"])
    # One employer repeating itself is not market evidence.
    repeated = [k for k in found if len({companies[i] for i in found[k]}) >= min_employers]
    ranked = sorted(repeated, key=lambda k: (-len(found[k]), k))[:top]
    return [{"skill": names[k], "postings": len(found[k]), "ids": sorted(found[k])} for k in ranked]


def confidence(evidence: int, *, caveat: bool = False) -> str:
    """High: 30+ postings. Medium: 10-29. Low: under 10. A caveat lowers the tag one step."""
    level = 2 if evidence >= HIGH_EVIDENCE else 1 if evidence >= MEDIUM_EVIDENCE else 0
    return ["Low", "Medium", "High"][max(level - caveat, 0)]


def outlook(demand: dict, seniority: str) -> tuple[str, str]:
    """A demand-only rule: job ads say nothing about how many candidates exist."""
    signals = []
    total, relevant = demand["total_reported"], demand["relevant"]
    if total >= 200:
        signals.append(f"{total} matching ads")
    if total >= 1000:
        signals.append("very high ad volume")
    if relevant >= HIGH_EVIDENCE and demand["employers"] >= relevant * 0.5:
        signals.append(f"{demand['employers']} different employers hiring")
    if demand["fresh_pct"] >= 40:
        signals.append(f"{demand['fresh_pct']}% of ads posted in the last 14 days")
    if any(word in seniority.lower() for word in ("senior", "lead", "principal", "head", "director")):
        signals.append("senior-level role")
    label = "Hard to fill" if len(signals) >= 4 else "Competitive" if len(signals) >= 2 else "Favourable"
    reason = "; ".join(signals) if signals else "few signs of heavy competing demand"
    return label, f"{reason[0].upper()}{reason[1:]} (based on demand only)."


def shares_word(title: str, role: str) -> bool:
    """Guard against a suggested title for some other job."""
    return bool(set(_clean(title).split()) & set(_clean(role).split()))


def unsupported_numbers(text: str, facts: str) -> list[str]:
    """Numbers written by the model that are not in the facts it was given."""
    def numbers(value: str) -> set[str]:
        found = re.findall(r"\d+(?:,\d+)*(?:\.\d+)?", value)
        return {n.replace(",", "") for n in found}

    return sorted(numbers(text) - numbers(facts))
