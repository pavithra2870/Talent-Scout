"""Adzuna client. Retries rate limits and timeouts; errors never contain the keys."""

import time

import httpx

from app import audit
from app.config import get_settings
from app.state import Posting

COUNTRIES = {
    "at": "EUR", "au": "AUD", "be": "EUR", "br": "BRL", "ca": "CAD", "ch": "CHF", "de": "EUR",
    "es": "EUR", "fr": "EUR", "gb": "GBP", "in": "INR", "it": "EUR", "mx": "MXN", "nl": "EUR",
    "nz": "NZD", "pl": "PLN", "sg": "SGD", "us": "USD", "za": "ZAR",
}
PAGE_SIZE = 50
RETRY_STATUS = {429, 500, 502, 503, 504}


class SourceError(RuntimeError):
    pass


def _get(country: str, page: int, params: dict, attempts: int = 3) -> dict:
    app_id, app_key = get_settings().adzuna_credentials
    url = f"https://api.adzuna.com/v1/api/jobs/{country}/search/{page}"
    reason = ""
    for attempt in range(attempts):
        try:
            response = httpx.get(url, params={"app_id": app_id, "app_key": app_key, **params}, timeout=20)
            if response.status_code == 200:
                return response.json()
            reason = f"HTTP {response.status_code}"
            if response.status_code not in RETRY_STATUS:
                break
        except (httpx.HTTPError, ValueError) as error:
            reason = type(error).__name__
        if attempt < attempts - 1:
            time.sleep(2 ** (attempt + 1))
    raise SourceError(f"Adzuna request failed: {reason}")


def _number(value) -> float | None:
    return float(value) if isinstance(value, (int, float)) and value > 0 else None


def _parse(job: dict) -> Posting:
    return Posting(
        id=str(job["id"]),
        title=(job.get("title") or "").strip(),
        company=((job.get("company") or {}).get("display_name") or "").strip(),
        location=(job.get("location") or {}).get("display_name") or "",
        description=job.get("description") or "",
        url=job.get("redirect_url") or "",
        created=job.get("created") or "",
        salary_min=_number(job.get("salary_min")),
        salary_max=_number(job.get("salary_max")),
        salary_predicted=str(job.get("salary_is_predicted")) == "1",
    )


def search(title: str, *, country: str, location: str, max_days_old: int, distance_km: int,
           work_mode: str = "", page: int = 1, page_size: int = PAGE_SIZE) -> tuple[list[Posting], int]:
    """Returns (postings, total matches Adzuna reports)."""
    params = {"what": title, "results_per_page": page_size, "max_days_old": max_days_old}
    if location:
        params |= {"where": location, "distance": distance_km}
    if work_mode == "remote":
        params["what_and"] = "remote"
    asked = {"title": title, "place": location or country.upper(), "page": page, "max_days_old": max_days_old,
             "within_km": distance_km if location else None, "work_mode": work_mode}
    try:
        body = _get(country, page, params)
    except SourceError as error:
        audit.record("error", f"Adzuna search failed: {title}", asked=asked, reason=str(error))
        raise
    jobs = [_parse(job) for job in body.get("results", []) if job.get("id")]
    total = int(body.get("count") or 0)
    audit.record("search", f"Adzuna: '{title}' in {asked['place']}: {total} matches, {len(jobs)} fetched",
                 asked=asked, ads=jobs)
    return jobs, total


def count_place(country: str, location: str) -> int:
    """How many ads of any kind Adzuna has for a place. Zero means it does not know the place."""
    count = int(_get(country, 1, {"where": location, "results_per_page": 1}).get("count") or 0)
    audit.record("check", f"Does Adzuna know '{location}'? {count} ads of any kind", place=location, ads=count)
    return count
