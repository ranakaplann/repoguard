"""FastAPI entry point. Run with:  uvicorn app.main:app --reload

Analyses are stored in a database (SQLite by default, SQL Server via DATABASE_URL).
"""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .agent.graph import run_analysis
from .config import get_settings
from .db import RunStore
from .tools.github_client import parse_repo
from .wiring import build_deps

app = FastAPI(title="RepoGuard")
store: RunStore | None = None  # created on first use so importing this module has no side effects

# The web UI lives in <project root>/frontend (plain files, no build step).
FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"
if (FRONTEND_DIR / "vendor").is_dir():
    app.mount("/vendor", StaticFiles(directory=FRONTEND_DIR / "vendor"), name="vendor")


def get_store() -> RunStore:
    global store
    if store is None:
        store = RunStore(get_settings().database_url)
    return store


class AnalysisRequest(BaseModel):
    repo: str = Field(description="'owner/name' or a github.com URL")
    commit_limit: int = Field(20, ge=1, le=100)
    max_steps: int = Field(10, ge=1, le=50)


def _execute(run_id: str, repo: str, commit_limit: int, max_steps: int) -> None:
    db = get_store()
    try:
        deps = build_deps(get_settings())
        db.finish_run(run_id, run_analysis(deps, repo, commit_limit, max_steps))
    except Exception as exc:  # surfaced to the client instead of a silent background failure
        db.fail_run(run_id, str(exc))


@app.get("/", include_in_schema=False)
def index():
    page = FRONTEND_DIR / "index.html"
    if not page.is_file():
        raise HTTPException(status_code=404, detail="frontend/index.html not found")
    return FileResponse(page)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/analyses", status_code=202)
def create_analysis(req: AnalysisRequest, background: BackgroundTasks) -> dict:
    try:
        repo = parse_repo(req.repo)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    run_id = uuid.uuid4().hex
    run = get_store().create_run(run_id, repo, req.commit_limit, req.max_steps)
    background.add_task(_execute, run_id, repo, req.commit_limit, req.max_steps)
    return run


@app.get("/analyses")
def list_analyses(limit: int = 20) -> list[dict]:
    return get_store().list_runs(limit=max(1, min(limit, 100)))


@app.get("/analyses/{run_id}")
def get_analysis(run_id: str) -> dict:
    run = get_store().get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="analysis not found")
    return run
