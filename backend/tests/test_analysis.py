from datetime import datetime, timezone

from app import analysis, role_facts


def posting(i, company="Acme", title="Data Analyst", text="", low=None, high=None, predicted=False):
    return {"id": str(i), "title": title, "company": company, "location": "Pune", "description": text,
            "url": "", "created": "", "salary_min": low, "salary_max": high, "salary_predicted": predicted}


def test_dedupe_drops_reposts():
    assert len(analysis.dedupe([posting(1, text="same ad"), posting(2, text="same ad"), posting(3, "Other")])) == 2


def test_pay_is_made_yearly():
    assert analysis.annual_pay(posting(1, low=40, high=60), "USD") == (104_000, True)
    assert analysis.annual_pay(posting(1, low=6000), "USD") == (72_000, True)
    assert analysis.annual_pay(posting(1, low=120_000), "USD") == (120_000, False)


def test_predicted_missing_and_absurd_pay_are_ignored():
    assert analysis.annual_pay(posting(1, low=90_000, predicted=True), "USD") is None
    assert analysis.annual_pay(posting(1), "USD") is None
    assert analysis.annual_pay(posting(1, low=9_000_000), "USD") is None


def test_pay_stats_with_one_and_no_salary():
    assert analysis.pay_stats([posting(1, low=100_000)], "USD", "USD")["p75"] == 100_000
    assert analysis.pay_stats([posting(1)], "USD", "USD")["median"] is None


def test_skill_variants_merge_and_count_once_per_posting():
    posts = [posting(1, "A", text="Postgres and PostgreSQL"), posting(2, "B", text="PostgreSQL")]
    rows = [{"id": "1", "skills": ["Postgres", "PostgreSQL"]}, {"id": "2", "skills": ["PostgreSQL"]}]
    assert [(s["skill"], s["postings"]) for s in analysis.skill_stats(posts, rows)] == [("PostgreSQL", 2)]


def test_skills_not_in_the_text_or_from_one_employer_are_dropped():
    posts = [posting(1, "A", text="SQL"), posting(2, "A", text="SQL")]
    rows = [{"id": "1", "skills": ["SQL", "Python"]}, {"id": "2", "skills": ["SQL"]}]
    assert analysis.skill_stats(posts, rows) == []


def test_invented_numbers_are_caught():
    assert analysis.unsupported_numbers("Pay is 1,200 across 40 ads", "median 1,200; 40 ads") == []
    assert analysis.unsupported_numbers("About 75% of ads", "40 ads") == ["75"]


def test_confidence_thresholds():
    assert [analysis.confidence(n) for n in (9, 10, 30)] == ["Low", "Medium", "High"]
    assert analysis.confidence(30, caveat=True) == "Medium"


def test_work_mode_ignores_technical_uses_of_the_words():
    ad = posting(1) | {"title": "Engineer", "location": "Austin"}
    assert role_facts.work_mode(ad | {"description": "Build our hybrid cloud and remote sensing tools."}) is None
    assert role_facts.work_mode(ad | {"description": "This is a hybrid role."}) == "Hybrid"
    assert role_facts.work_mode(ad | {"description": "You may work from home."}) == "Remote"
    assert role_facts.work_mode(ad | {"title": "Engineer (Remote)", "description": ""}) == "Remote"


def test_each_ad_is_counted_under_one_title():
    ads = [posting(1) | {"title": "AI Product Intern"}, posting(2) | {"title": "Product Intern"},
           posting(3) | {"title": "Associate Product Manager"}]
    rows = role_facts.titles(ads, ["Product Intern", "AI Product Intern"], "INR", "INR", True)
    assert {r["title"]: r["ads"] for r in rows} == {"Product Intern": 1, "AI Product Intern": 1, "Other titles": 1}


def test_dates_with_and_without_a_time_zone_are_aged_alike():
    now = datetime(2026, 12, 14, tzinfo=timezone.utc)
    ads = [posting(1) | {"created": "2026-12-10T00:00:00Z"},
           posting(2) | {"created": "2026-12-10T00:00:00.0000000"}, posting(3) | {"created": ""}]
    assert analysis.demand_stats(ads, 3, now)["median_age_days"] == 4
