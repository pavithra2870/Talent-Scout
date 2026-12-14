# Talent Market Scout

A human-in-the-loop agent, built with LangGraph and LangChain, that turns a hiring request into an evidence-backed market brief: how many jobs are open, what they pay, which skills employers ask for and how hard the role looks to hire.

The model reads and writes text. Code calculates every number, so each one traces back to real job postings.

## Videos

- [Project walkthrough](https://vimeo.com/1255127879): the architecture, graph, code and design decisions.
- [Agent run](https://vimeo.com/1255131566): one request from start to finished brief.

## How one run works

![How one run works](docs/pipeline.svg)

- **Two routing decisions:** is the request clear enough, and are there enough postings (at least 30, widening the search at most twice).
- **Two pauses:** clarifying questions when a request is vague, and an optional review of the search plan. A paused run resumes from the same point.
- **Tool calling:** the model chooses which job searches to run; code fixes the place and date range.

## What you get

- A brief in five views: overview, pay, demand, requirements and run notes, also as Markdown and JSON.
- **Check my offer:** see where your figure falls against job ads and web reports.
- **Draft job post:** built from the brief, without inventing perks or requirements.
- **For internships:** monthly stipends, web-reported figures and full-time pay, kept separate.
- **Memory:** your titles, settings and answers are suggested next time, never applied on their own.
- **Audit view:** every search, decision and model reply for each run.

| Clarifying pause | Search plan review |
|---|---|
| ![Clarifying questions](docs/screenshots/1-clarifying-questions.png) | ![Plan review](docs/screenshots/2-plan-review.png) |

### Overview
![Overview](docs/screenshots/3-overview.png)

### Pay
![Pay](docs/screenshots/4-pay.png)

### Demand
![Demand](docs/screenshots/5-demand.png)

### Requirements
![Requirements](docs/screenshots/6-requirements.png)

### Job post
![Job post](docs/screenshots/7-job-post.png)

### Audit
![Audit](docs/screenshots/8-audit.png)

## Architecture

![Architecture](docs/architecture.svg)

## Setup

You need Python 3.12, Node 20 or later, and free keys for Adzuna and Groq. NVIDIA, Tavily, Jooble and Langfuse are optional.

```bash
python -m venv venv
venv/Scripts/pip install -r backend/requirements.txt     # macOS or Linux: venv/bin/pip
cp .env.example .env                                      # then add your keys
```

Start the API:

```bash
cd backend
../venv/Scripts/python -m uvicorn app.api:app --port 8000
```

Start the web app in a second terminal, then open http://localhost:5173:

```bash
cd frontend
npm install
npm run dev
```

Run the tests (no keys or network needed):

```bash
cd backend
../venv/Scripts/python -m pytest
```

Two sample runs are included: a clear request (Data Analyst, Bangalore) and a vague one (Engineer, Texas).

## How the tags are decided

**Confidence**, on every finding:

| Tag | Postings behind it | Why |
|---|---|---|
| High | 30 or more | Enough for a median or a share to be reasonably steady |
| Medium | 10 to 29 | Indicative, share with a caveat |
| Low | Under 10 | Direction only |

A tag drops one step when few ads state pay or the figures vary widely. Skill findings are never higher than Medium, because many ads are only previews.

**Hiring outlook** counts signs of competing demand: many matching ads, a very high volume, many different employers, many recent ads and a senior role. Four or more means Hard to fill, two or three Competitive, otherwise Favourable.

## Evals

| Eval | Result |
|---|---|
| Grounding | All checks pass |
| Clarify | 100% accuracy (95% on the first run) |
| Relevance | 90% precision, 98% recall |

## Known limitations

- Jobs APIs return short previews. Only some ads can be read in full, so skill counts are minimums.
- Skill lists can include duties or product wording, so read them before using them.
- Most ads do not state pay. Web-reported figures are not confirmed by employers: open the source links.
- The hiring outlook uses demand only. Job ads show nothing about how many candidates exist.
- A search can keep closely related jobs, such as design roles in a product internship search.
- Jooble is used for US searches only.
- There is no login: everyone using one deployment sees the same past runs.
- Free model tiers have rate limits, so large runs take longer.

Job data from [Adzuna](https://www.adzuna.com/).