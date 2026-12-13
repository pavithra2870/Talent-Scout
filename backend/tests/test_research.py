"""Intern handling, stipend checks and the extra sources."""

from app import analysis, jooble
from app.nodes import analyse, research

SOURCE = {"url": "u", "title": "Rubrik Product Management Intern", "content": "Bengaluru · ₹50K–75K a month"}


def report(**changes):
    return {"company": "Rubrik", "amount_min": 50_000, "amount_max": 75_000, "period": "month", "source": 0} | changes


def test_money_amounts_reads_common_forms():
    assert {40_000, 50_000} <= analysis.money_amounts("₹40-50k per month")
    assert {40_000, 50_000} <= analysis.money_amounts("₹40,000–50,000/month")
    assert 100_000 in analysis.money_amounts("stipend of 1 LPM")


def test_stipend_must_be_written_in_the_source():
    assert analysis.check_report(report(), SOURCE, "in", True)["high"] == 75_000
    assert analysis.check_report(report(amount_max=90_000), SOURCE, "in", True) is None
    assert analysis.check_report(report(company="Google"), SOURCE, "in", True) is None
    board = SOURCE | {"content": "BeBee listing · ₹50K–75K a month"}
    assert analysis.check_report(report(company="BeBee"), board, "in", True) is None


def test_each_company_counts_once():
    rows = [{"company": name, "low": pay, "high": pay, "url": ""}
            for name, pay in [("A", 20_000), ("a", 20_000), ("B", 30_000), ("C", 40_000)]]
    stats = analysis.web_pay_stats(rows, "INR", "month")
    assert stats["companies"] == 3 and stats["median"] == 30_000


def test_intern_detection():
    assert analysis.is_intern("Product Intern", "") and analysis.is_intern("Product", "Intern")
    assert not analysis.is_intern("Internal Auditor", "")


def test_jooble_salary_forms():
    assert jooble.parse_salary("$156k - $210k") == (156_000, 210_000)
    assert jooble.parse_salary("$18.75 per hour") == (18.75, 18.75)
    assert jooble.parse_salary("") == (None, None)


def test_page_text_is_cut_to_the_ad():
    page = "Menu **About us** We build tools for teams and need SQL.\n![flag](x) Country selection"
    assert research.full_description(page, "About us We build tools for teams") == \
        "About us We build tools for teams and need SQL."
    assert research.full_description("Another page entirely", "About us We build") is None


def test_long_ads_make_smaller_batches():
    postings = [{"title": "t", "description": "x" * 2500} for _ in range(10)]
    assert [len(b) for b in analyse.make_batches(postings)] == [4, 4, 2]


def test_wordings_of_one_skill_are_counted_together():
    postings = [{"id": "1", "company": "A", "title": "t", "description": "competitor research, in\u2011app messaging"},
                {"id": "2", "company": "B", "title": "t", "description": "competitive analysis"}]
    rows = [{"id": "1", "skills": ["competitor research", "in-app messaging"]},
            {"id": "2", "skills": ["competitive analysis", "Excel"]}]
    groups = {"competitor research": "Competitive analysis", "competitive analysis": "Competitive analysis"}
    ranked = analysis.skill_stats(postings, rows, synonyms=groups)
    assert [(s["skill"], s["postings"]) for s in ranked] == [("Competitive analysis", 2)]
    # The hyphenated phrase is found; "Excel" is in no ad, so it is dropped.
    singles = analysis.skill_stats(postings, rows, synonyms=groups, min_employers=1)
    assert {s["skill"] for s in singles} == {"Competitive analysis", "in-app messaging"}


def test_a_job_title_is_not_a_company():
    assert analysis.is_job_title("Data Analyst", "Data Analyst")
    assert not analysis.is_job_title("Acme Analytics", "Data Analyst")


def test_senior_and_impossible_salaries_are_rejected():
    assert analysis.is_higher_level("Senior Data Analyst - Flipkart", "Data Analyst")
    assert not analysis.is_higher_level("Senior Data Analyst", "Senior Data Analyst")
    source = {"url": "u", "title": "Acme analyst", "content": "Acme ₹5,00,000 per month"}
    claim = report(company="Acme", amount_min=500_000, amount_max=500_000)
    assert analysis.check_report(claim, source, "in", False) is None


def test_salaries_are_yearly_and_read_lakhs():
    source = {"url": "u", "title": "Data Analyst at Acme", "content": "Acme pays 8-12 LPA in Bengaluru"}
    claim = report(company="Acme", amount_min=800_000, amount_max=1_200_000, period="year")
    assert analysis.check_report(claim, source, "in", False)["high"] == 1_200_000
    # A monthly figure is not a plausible yearly salary.
    assert analysis.check_report(claim | {"amount_min": 8, "amount_max": 12}, source, "in", False) is None


def test_added_and_removed_titles_decide_which_ads_stay():
    assert analysis.matches_title("APM - Growth", "Associate Product Manager")
    assert not analysis.matches_title("Senior Associate Product Manager", "Associate Product Manager")
    excluded = analysis.excluded_words(["Product Design Intern"], ["Product Intern"])
    assert excluded == ["design"]
    assert analysis.has_excluded("Intern, Product Designer", excluded)


def test_experience_asked_for_is_read_from_the_ad():
    assert analysis.years_required("5 to 7 years in product management, at least 2 years experience") == 2
    assert analysis.years_required("0–2 years of experience in product") == 0
    assert analysis.years_required("Experience: 1–3 years, in Product") == 1
    assert analysis.years_required("founders with 13 years of experience") is None
    assert analysis.years_required("Freshers welcome") is None
    assert analysis.years_required("5 to 7 years in product management, with 2 years running a product") == 5


def test_full_time_pay_skips_experienced_roles():
    def ad(company, low, text):
        return {"id": company, "company": company, "title": "Associate Product Manager", "url": "u",
                "description": text, "salary_min": low, "salary_max": low, "salary_predicted": False}

    stats, skipped = analysis.fulltime_ads(
        [ad("A", 700_000, "0-2 years of experience"), ad("B", 900_000, "5 years of experience needed")], "INR")
    assert skipped == 1 and [r["company"] for r in stats["reports"]] == ["A"]
