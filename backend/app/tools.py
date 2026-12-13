"""The jobs API as LangChain tools. The model sees a short summary; postings travel as artifacts."""

from langchain_core.tools import tool

from app import adzuna, jooble


@tool(response_format="content_and_artifact")
def search_postings(title: str, page: int = 1, country: str = "", location: str = "",
                    max_days_old: int = 45, distance_km: int = 25, work_mode: str = ""):
    """Fetch one page (50) of job postings for a job title. Only title and page need to be given."""
    jobs, total = adzuna.search(title, country=country, location=location, max_days_old=max_days_old,
                                distance_km=distance_km, work_mode=work_mode, page=page)
    if page == 1 and country in jooble.COUNTRIES:
        jobs = jobs + jooble.search(title, location)
    summary = f"'{title}' page {page}: {len(jobs)} postings, {total} matches in total."
    return summary, {"postings": jobs, "total": total}


@tool(response_format="content_and_artifact")
def count_postings(title: str, country: str = "", location: str = "", max_days_old: int = 45,
                   distance_km: int = 25, work_mode: str = ""):
    """Count how many postings match a job title, without fetching them. Only the title needs to be given."""
    _, total = adzuna.search(title, country=country, location=location, max_days_old=max_days_old,
                             distance_km=distance_km, work_mode=work_mode, page_size=1)
    return f"'{title}': {total} matches.", {"postings": [], "total": total}


TOOLS = {t.name: t for t in (search_postings, count_postings)}
