"""Pydantic models: what the LLM must return, and the final brief."""

from typing import Literal

from pydantic import BaseModel, Field

Confidence = Literal["High", "Medium", "Low"]
Outlook = Literal["Favourable", "Competitive", "Hard to fill"]
Country = Literal["at", "au", "be", "br", "ca", "ch", "de", "es", "fr", "gb", "in", "it", "mx", "nl",
                  "nz", "pl", "sg", "us", "za", "other"]


class Assessment(BaseModel):
    """Is the hiring request clear enough to search for?"""
    is_clear: bool
    questions: list[str] = Field(default_factory=list, description="1-3 questions, only when not clear")
    role: str = Field(description="Job title to search for")
    location: str = Field(description="City or region only; empty for a whole country")
    country: Country = Field(description="Country code of the location; 'other' if not listed")
    seniority: str = ""
    work_mode: str = Field(default="", description="remote, hybrid, onsite or empty")


class TitlePlan(BaseModel):
    titles: list[str] = Field(description="2-4 title variants, the requested title first")


class Relevance(BaseModel):
    irrelevant: list[int] = Field(description="Numbers of the titles that are a different job")


class PostingSkills(BaseModel):
    ref: int = Field(description="Number of the posting")
    skills: list[str] = Field(description="Skills and tools written in that posting")


class BatchSkills(BaseModel):
    items: list[PostingSkills]


class SkillGroup(BaseModel):
    name: str
    phrases: list[str]


class SkillGroups(BaseModel):
    groups: list[SkillGroup]


class PayReport(BaseModel):
    company: str
    amount_min: float
    amount_max: float
    period: Literal["month", "hour", "year"]
    source: int = Field(description="Number of the source that states it")


class PayReports(BaseModel):
    reports: list[PayReport]


class Narrative(BaseModel):
    summary: str = Field(description="2-3 sentences about the market")
    suggested_title: str = Field(description="Job title to advertise")


class PostText(BaseModel):
    intro: str = Field(description="2 sentences about the role")
    responsibilities: list[str] = Field(description="4-5 short bullet points")


class Insight(BaseModel):
    dimension: Literal["Demand", "Compensation", "Skills"]
    finding: str
    confidence: Confidence
    postings: int
    posting_ids: list[str]


class Recommendations(BaseModel):
    job_title: str
    salary_band: str
    lead_skills: list[str]


class RunNotes(BaseModel):
    questions_and_answers: list[dict]
    postings_fetched: int
    postings_analysed: int
    search_retries: int
    assumptions: list[str]


class Evidence(BaseModel):
    title: str
    company: str
    location: str
    url: str


class MarketBrief(BaseModel):
    role: str
    location: str
    summary: str
    insights: list[Insight]
    recommendations: Recommendations
    outlook: Outlook
    outlook_reason: str
    run_notes: RunNotes
    market: dict  # computed demand, pay and skill figures
    evidence: dict[str, Evidence]  # posting ID -> posting, for the IDs the insights cite
    source: str = "The Adzuna API (https://www.adzuna.com/)"
