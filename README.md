# RepoGuard

**An autonomous AI agent for software repository analysis and code risk assessment.**

Final project for **SE423 - Introduction to Agent AI**.
Individual project by Rana Kaplan (230201018).

RepoGuard reads the recent commits of a GitHub repository, decides which ones look risky, opens extra files and file history when it needs more evidence, runs the repository's tests and returns a risk report with explanations.

**Stack:** Python, FastAPI, LangGraph, Gemini API, GitHub REST API, SQLAlchemy (SQLite / SQL Server), React.

## Where is everything?

The project is in the [`repoguard/`](repoguard/) folder. Setup instructions, the project layout, results and limitations are in [`repoguard/README.md`](repoguard/README.md).

## Quick start (Windows)

```
cd repoguard\backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload
```

Add your `GITHUB_TOKEN` and `LLM_API_KEY` to `.env` first, then open http://127.0.0.1:8000.

## Status

Working: commit analysis with an LLM agent that uses tools, risk report, test execution, run history, web interface, 75 automated tests.
Not done or not tested: Semgrep integration, Docker test mode, SQL Server connection. See the detailed README for limitations.
