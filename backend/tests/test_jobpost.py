from app import jobpost, llm
from app.schemas import PostText

BRIEF = {"location": "Bangalore", "recommendations": {"job_title": "Product Intern"},
         "market": {"pay": {"currency": "INR", "period": "month", "median": None},
                    "skills": [{"skill": "Figma", "postings": 4}]}}


def test_post_drops_anything_the_employer_did_not_say(monkeypatch):
    written = PostText(intro="You will support the product team. Join us in the agriculture sector.",
                       responsibilities=["Sketch screens in Figma", "Enjoy health insurance and a bonus"])
    monkeypatch.setattr(llm, "structured", lambda *args: written)
    post = jobpost.draft(BRIEF, offer=30000)["post"]
    assert "Sketch screens in Figma" in post and "INR 30,000 a month" in post
    assert "agriculture" not in post and "insurance" not in post


def test_post_still_drafts_without_a_model(monkeypatch):
    def unavailable(*args):
        raise llm.LLMUnavailable("down")

    monkeypatch.setattr(llm, "structured", unavailable)
    result = jobpost.draft(BRIEF)
    assert "[add the pay]" in result["post"] and "Work on tasks that use Figma" in result["post"]
