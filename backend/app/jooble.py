"""Jooble client, a second source for US searches. Our key returns US jobs only, whatever the location."""

import html
import re

import httpx

from app import audit
from app.config import get_settings, split_keys
from app.state import Posting

COUNTRIES = {"us"}


def parse_salary(text: str) -> tuple[float | None, float | None]:
    """'$156k - $210k' or '$59 - $69 per hour'. The period is inferred later from the size."""
    values = [float(number.replace(",", "")) * (1000 if k else 1)
              for number, k in re.findall(r"\$\s*(\d[\d,]*(?:\.\d+)?)\s*([kK])?", text or "")]
    return (min(values), max(values)) if values else (None, None)


def _text(value: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", html.unescape(value or "")).split())


def search(title: str, location: str) -> list[Posting]:
    keys = split_keys(get_settings().jooble_api_keys)
    if not keys:
        return []
    try:
        response = httpx.post(f"https://jooble.org/api/{keys[0]}", timeout=20,
                              json={"keywords": title, "location": location})
        response.raise_for_status()
        jobs = response.json().get("jobs", [])
    except (httpx.HTTPError, ValueError) as error:
        # The address holds the key, so only the kind of failure is recorded.
        audit.record("error", f"Jooble search failed: {title}", reason=type(error).__name__)
        return []  # Adzuna remains the main source
    postings = []
    for job in jobs:
        low, high = parse_salary(job.get("salary", ""))
        postings.append(Posting(
            id=f"jooble-{job.get('id')}", title=_text(job.get("title")), company=_text(job.get("company")),
            location=_text(job.get("location")), description=_text(job.get("snippet")), url=job.get("link") or "",
            created=job.get("updated") or "", salary_min=low, salary_max=high, salary_predicted=False))
    audit.record("search", f"Jooble: '{title}' in {location}: {len(postings)} fetched", ads=postings)
    return postings
