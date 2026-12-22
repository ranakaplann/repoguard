# RepoGuard

**An autonomous AI agent for software repository analysis and code risk assessment.**

RepoGuard reads the recent commits of a GitHub repository, decides by itself which ones look risky, opens extra files and file history when it needs more evidence, runs the repository's tests and returns a risk report. Final project for SE423 *Introduction to Agent AI* (individual project, Rana Kaplan, 230201018).

## How it works

```
fetch_commits -> triage -> investigate (loop, tool calls) -> run_tests -> report
```

1. **fetch_commits**: reads the latest commits through the GitHub REST API.
2. **triage**: the language model (Gemini) picks the commits worth a closer look; trivial ones are skipped.
3. **investigate**: for each chosen commit the model sees the diff and answers with an action: `read_file`, `get_file_history` or `finish`. At most 3 tool calls per commit.
4. **run_tests**: runs the tests of the newest commit (Docker if available, otherwise locally for repositories you list as trusted).
5. **report**: findings sorted by risk (HIGH / MEDIUM / LOW) with explanation, suggested action and evidence lines.

If the model is unavailable, a simple heuristic score is used and the tool log says so. Repository text is treated as untrusted input (tagged as data, path validation, size limits).

**Stack:** Python, FastAPI, LangGraph, Gemini API, GitHub REST API, SQLAlchemy (SQLite by default, SQL Server through `DATABASE_URL`), React (single page, no build step).

## Project layout

```
repoguard/backend/
  app/
    agent/      LangGraph graph, nodes, prompts, investigation tools
    tools/      GitHub client, test runner, workspace, Semgrep wrapper
    llm.py      Gemini client (provider-neutral interface)
    db.py       run history (analysis_runs, findings)
    main.py     FastAPI: POST /analyses, GET /analyses, GET /analyses/{id}, GET /health
  scripts/      run_agent.py, try_llm.py, make_demo_repo.py, ...
  tests/        75 automated tests (no network or Docker needed)
repoguard/frontend/      React page served by the backend at /
repoguard/docker/        Dockerfile.runner (image used for sandboxed test runs)
```

## Setup (Windows)

```
cd repoguard\backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

Open `.env` and set `GITHUB_TOKEN` and `LLM_API_KEY` (a Gemini key). **Never commit `.env`.** To allow local test runs for a repository add it to `TRUSTED_TEST_REPOS`, for example `TRUSTED_TEST_REPOS=ranakaplann/repoguard-demo`.

## Run

```
pytest                                   # 75 tests
uvicorn app.main:app --reload            # then open http://127.0.0.1:8000
python scripts/run_agent.py ranakaplann/repoguard-demo --commits 8 --steps 5     # command-line version
```

A small demo repository with two planted vulnerabilities (a hard-coded master password with a removed admin check, and an SQL injection) can be generated with `python scripts/make_demo_repo.py`.

## Results and limitations

On the 8-commit demo repository the agent found both planted problems (one rated HIGH, one MEDIUM instead of HIGH) with no false alarms on the safe commits. The benchmark is tiny and self-made, and the model output is not fully deterministic, so these results are indicative only.

- Semgrep has a wrapper but is **not** connected to the agent.
- The Docker test mode and the SQL Server connection are implemented but were **not tested**.
- Files are cut at 6,000 characters, so problems outside the visible part can be missed.
- LLM results can be wrong: verify them before acting.
