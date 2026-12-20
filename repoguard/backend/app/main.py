"""FastAPI entry point. Run with:  uvicorn app.main:app --reload

Runs are kept in memory for now; MSSQL persistence comes later.
"""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .agent.deps import Deps
from .agent.graph import run_analysis
from .config import get_settings
from .llm import build_llm
from .tools.github_client import GitHubClient, parse_repo

app = FastAPI(title="RepoGuard")
_RUNS: dict[str, dict] = {}

# The web UI lives in <project root>/frontend (plain files, no build step).
FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"
if (FRONTEND_DIR / "vendor").is_dir():
    app.mount("/vendor", StaticFiles(directory=FRONTEND_DIR / "vendor"), name="vendor")


@app.get("/", include_in_schema=False)
def index():
    page = FRONTEND_DIR / "index.html"
    if not page.is_file():
        raise HTTPException(status_code=404, detail="frontend/index.html not found")
    return FileResponse(page)


class AnalysisRequest(BaseModel):
    repo: str = Field(description="'owner/name' or a github.com URL")
    commit_limit: int = Field(20, ge=1, le=100)
    max_steps: int = Field(10, ge=1, le=50)


def _execute(run_id: str, repo: str, commit_limit: int, max_steps: int) -> None:
    settings = get_settings()
    deps = Deps(
        github=GitHubClient(settings.github_token, settings.cache_dir),
        llm=build_llm(settings.llm_api_key, settings.llm_model, settings.llm_provider),
    )
    try:
        _RUNS[run_id]["report"] = run_analysis(deps, repo, commit_limit, max_steps)
        _RUNS[run_id]["status"] = "done"
    except Exception as exc:  # surfaced to the client instead of a silent background failure
        _RUNS[run_id].update(status="failed", error=str(exc))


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
    _RUNS[run_id] = {"id": run_id, "repo": repo, "status": "running"}
    background.add_task(_execute, run_id, repo, req.commit_limit, req.max_steps)
    return _RUNS[run_id]


@app.get("/analyses/{run_id}")
def get_analysis(run_id: str) -> dict:
    run = _RUNS.get(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="analysis not found")
    return run
