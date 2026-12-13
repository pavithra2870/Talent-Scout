"""Graph state. Values are plain dicts and lists so any checkpointer can store them."""

from operator import add
from typing import Annotated, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class HiringRequest(TypedDict, total=False):
    role: str
    location: str
    seniority: str
    work_mode: str  # remote, hybrid or onsite
    currency: str
    details: str
    review_plan: bool  # pause so the user can edit the job titles
    titles: list[str]  # extra job titles the user accepted before the run
    client_id: str  # random ID of the browser, for long-term memory


class Intent(TypedDict):
    """The request after the model has resolved it."""
    role: str
    location: str  # "" means the whole country
    country: str  # Adzuna country code
    seniority: str
    work_mode: str


class SearchPlan(TypedDict):
    titles: list[str]
    location: str
    country: str
    work_mode: str
    max_days_old: int
    distance_km: int
    target_count: int


class Posting(TypedDict):
    id: str
    title: str
    company: str
    location: str
    description: str
    url: str
    created: str
    salary_min: float | None
    salary_max: float | None
    salary_predicted: bool


def merge_postings(old: dict, new: dict) -> dict:
    """Reducer: postings are keyed by ID, so fetching one twice keeps one copy."""
    return {**old, **new}


class ScoutState(TypedDict, total=False):
    request: HiringRequest
    questions: list[str]  # waiting to be asked
    qa: Annotated[list[dict], add]  # {"question", "answer"}
    ask_rounds: int
    intent: Intent
    rejected: str  # why the run cannot continue

    plan: SearchPlan
    plan_counts: dict[str, int]  # ads per planned title, for the review step
    added_titles: list[str]  # typed in by the user while reviewing the plan
    excluded_words: list[str]  # from titles the user removed
    messages: Annotated[list[AnyMessage], add_messages]  # fetch agent conversation
    agent_turns: int
    search_calls: int
    pages: dict[str, int]  # result pages already read per title
    postings: Annotated[dict[str, Posting], merge_postings]
    total_reported: int
    retries: int
    relevant_ids: list[str]
    checked_titles: dict[str, bool]  # title -> relevant, so broadening only checks new ones

    full_text_count: int
    fulltime_reports: list[dict]  # PPO or fresher salaries, for intern runs
    web_reports: list[dict]  # checked stipend or salary reports from the web
    skill_results: Annotated[list[dict], add]  # {"id", "skills"} from the parallel batches
    stats: dict
    narrative: dict
    write_attempts: int
    number_errors: list[str]
    brief: dict

    notes: Annotated[list[str], add]  # assumptions and failures, shown in the brief
