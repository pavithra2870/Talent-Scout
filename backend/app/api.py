"""HTTP API. Runs are streamed as server-sent events. From backend/: uvicorn app.api:app"""

import json
import logging
import threading
import time
import uuid
from collections import defaultdict, deque
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from langgraph.types import Command
from pydantic import BaseModel, Field

from app import audit, events, history, jobpost, memory, role_facts
from app.config import get_settings, split_keys
from app.graph import build_graph
from app.render import to_markdown
from app.storage import make_checkpointer, make_store
from app.tracing import run_config

RUNS_PER_WINDOW, WINDOW_SECONDS = 8, 600

store = make_store()
graph = build_graph(make_checkpointer(), store)
log = logging.getLogger("scout")

app = FastAPI(title="Talent Market Scout")
app.add_middleware(CORSMiddleware, allow_origins=split_keys(get_settings().allowed_origins),
                   allow_methods=["GET", "POST", "DELETE"], allow_headers=["Content-Type"])

_recent: dict[str, deque] = defaultdict(deque)
_busy: set[str] = set()
_lock = threading.Lock()


class RunRequest(BaseModel):
    role: str = Field(min_length=2, max_length=120)
    location: str = Field(default="", max_length=120)
    seniority: str = Field(default="", max_length=40)
    work_mode: Literal["", "remote", "hybrid", "onsite"] = ""
    currency: str = Field(default="", max_length=3)
    review_plan: bool = False
    titles: list[str] = Field(default_factory=list, max_length=5)  # remembered titles the user accepted
    client_id: uuid.UUID | None = None


class PostRequest(BaseModel):
    offer: int | None = Field(default=None, gt=0, le=1_000_000_000)
    company: str = Field(default="", max_length=80)
    how_to_apply: str = Field(default="", max_length=200)
    work_mode: Literal["", "remote", "hybrid", "onsite"] = ""
    client_id: uuid.UUID | None = None


class ResumeRequest(BaseModel):
    answers: list[str] = Field(default_factory=list, max_length=3)  # replies to questions
    titles: list[str] = Field(default_factory=list, max_length=6)  # the reviewed search plan


def _rate_limit(request: Request, use: str = "run"):
    """Protects the API keys on a public link."""
    client = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "?"))
    now = time.time()
    with _lock:
        hits = _recent[f"{use} {client.split(',')[-1].strip()}"]
        while hits and now - hits[0] > WINDOW_SECONDS:
            hits.popleft()
        if len(hits) >= RUNS_PER_WINDOW:
            raise HTTPException(429, "Too many runs. Please wait a few minutes.")
        hits.append(now)


def _event(kind: str, data: dict) -> str:
    return f"event: {kind}\ndata: {json.dumps(data)}\n\n"


def _remember(thread_id: str, brief: dict):
    try:
        history.save(thread_id, brief)
    except Exception:  # a finished brief still reaches the user if saving it fails
        log.exception("could not save the brief to history")


def _run(payload, thread_id: str):
    config = run_config(thread_id)
    try:
        yield _event("run", {"thread_id": thread_id})
        for update in graph.stream(payload, config, stream_mode="updates"):
            for node, value in update.items():
                if node == "__interrupt__":
                    yield _event("interrupt", value[0].value)
                    return
                retries = graph.get_state(config).values.get("retries", 0) if node == "check_results" else 0
                stage, message = events.describe(node, value or {}, retries)
                yield _event("step", {"node": node, "stage": stage, "message": message})
        state = graph.get_state(config).values
        if state.get("rejected"):
            yield _event("error", {"message": state["rejected"]})
        else:
            _remember(thread_id, state["brief"])
            yield _event("brief", {"brief": state["brief"], "markdown": to_markdown(state["brief"])})
    except Exception as error:
        log.exception("run failed")
        audit.record("error", "The run stopped", run_id=thread_id, reason=type(error).__name__)
        yield _event("error", {"message": "The run failed. Please try again in a minute."})
    finally:
        with _lock:
            _busy.discard(thread_id)


def _stream(payload, thread_id: str) -> StreamingResponse:
    with _lock:
        if thread_id in _busy:
            raise HTTPException(409, "This run is already in progress.")
        _busy.add(thread_id)
    return StreamingResponse(_run(payload, thread_id), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.api_route("/api/health", methods=["GET", "HEAD"])  # uptime monitors send HEAD
def health():
    return {"ok": True}


@app.get("/api/runs/{run_id}/audit")
def run_audit(run_id: uuid.UUID):
    return audit.events(str(run_id))


@app.get("/api/briefs")
def past_briefs():
    return history.recent()


def _load(run_id: str) -> tuple[dict, dict]:
    """A saved brief and its run state. Parts added since it was saved are counted now, not written back."""
    brief = history.get(run_id)
    if not brief:
        raise HTTPException(404, "This run was not found.")
    state = graph.get_state({"configurable": {"thread_id": run_id}}).values
    if "asks" not in brief["market"] and state.get("postings") and state.get("plan"):
        brief["market"] |= role_facts.from_state(state)
    return brief, state


@app.get("/api/briefs/{run_id}")
def past_brief(run_id: uuid.UUID):
    brief, _ = _load(str(run_id))
    return {"brief": brief, "markdown": to_markdown(brief)}


@app.post("/api/briefs/{run_id}/post")
def job_post(run_id: uuid.UUID, body: PostRequest, request: Request):
    _rate_limit(request, "post")
    brief, state = _load(str(run_id))
    company, how_to_apply = body.company.strip(), body.how_to_apply.strip()
    client = str(body.client_id or "")
    memory.remember_company(store, client, company=company, how_to_apply=how_to_apply, work_mode=body.work_mode)
    return jobpost.draft(brief, body.work_mode or state.get("intent", {}).get("work_mode", ""), body.offer,
                         company, how_to_apply)


@app.get("/api/memory/{client_id}")
def remembered(client_id: uuid.UUID):
    return memory.everything(store, str(client_id))


@app.delete("/api/memory/{client_id}/{key}")
def forget(client_id: uuid.UUID, key: str):
    memory.forget(store, str(client_id), key)
    return {"ok": True}


@app.post("/api/runs")
def start_run(body: RunRequest, request: Request):
    _rate_limit(request)
    request_data = body.model_dump(mode="json")
    request_data["client_id"] = request_data["client_id"] or ""
    return _stream({"request": request_data}, str(uuid.uuid4()))


@app.post("/api/runs/{thread_id}/resume")
def resume_run(thread_id: uuid.UUID, body: ResumeRequest):
    config = {"configurable": {"thread_id": str(thread_id)}}
    waiting = graph.get_state(config).interrupts
    if not waiting:
        raise HTTPException(409, "This run is not waiting for answers.")
    reply = body.titles if waiting[0].value["type"] == "plan" else body.answers
    if not reply:
        raise HTTPException(422, "Nothing was sent to resume with.")
    return _stream(Command(resume=[text[:200] for text in reply]), str(thread_id))
