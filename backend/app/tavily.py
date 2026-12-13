"""Tavily client: web search and page text. Only the first key is used; errors never contain it."""

import httpx

from app import audit
from app.config import get_settings, split_keys

# Sites whose terms forbid automated collection, so their content is never requested.
BLOCKED = ["linkedin.com", "glassdoor.com", "glassdoor.co.in", "indeed.com", "facebook.com", "instagram.com",
           "wellfound.com", "ambitionbox.com", "naukri.com",
           "threads.com", "quora.com", "reddit.com", "x.com", "twitter.com", "youtube.com",
           "carrerlift.in", "interndoor.com", "instahyre.com",
           # Salary products: the brief must not be built on one.
           "levels.fyi", "payscale.com", "salary.com", "ziprecruiter.com", "6figr.com"]
EXTRACT_LIMIT = 20  # URLs per request


class SearchUnavailable(RuntimeError):
    pass


def available() -> bool:
    settings = get_settings()
    return settings.web_research and bool(split_keys(settings.tavily_api_keys))


def _post(path: str, body: dict) -> dict:
    key = split_keys(get_settings().tavily_api_keys)[0]
    try:
        response = httpx.post(f"https://api.tavily.com/{path}", json=body, timeout=45,
                              headers={"Authorization": f"Bearer {key}"})
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError) as error:
        audit.record("error", f"Tavily {path} failed", reason=type(error).__name__)
        raise SearchUnavailable(type(error).__name__) from error


def search(query: str, max_results: int = 6) -> list[dict]:
    """[{url, title, content}]"""
    body = {"query": query, "max_results": max_results, "exclude_domains": BLOCKED}
    results = _post("search", body).get("results", [])
    audit.record("web", f"Web search: '{query}' ({len(results)} pages)",
                 pages=[{"title": r.get("title"), "link": r.get("url"), "text": r.get("content")} for r in results])
    return results


def extract(urls: list[str]) -> dict[str, str]:
    """url -> page text. Pages that refuse or fail are simply missing."""
    pages = {}
    for start in range(0, len(urls), EXTRACT_LIMIT):
        body = {"urls": urls[start:start + EXTRACT_LIMIT]}
        pages |= {r["url"]: r.get("raw_content") or "" for r in _post("extract", body).get("results", [])}
    audit.record("web", f"Opened ad pages: {len(pages)} of {len(urls)} answered",
                 pages=[{"link": url, "opened": url in pages, "text": pages.get(url, "")[:8000]} for url in urls])
    return pages
