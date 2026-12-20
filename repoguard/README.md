# RepoGuard

An autonomous AI agent that analyzes GitHub repositories, flags risky commits, runs tests and produces a risk report.

## Layout

```
backend/
  app/
    tools/      github_client, semgrep_tool, workspace (git clone/checkout), test_runner (Docker)
    agent/      state, nodes, graph (LangGraph), deps
    main.py     FastAPI: POST /analyses, GET /analyses/{id}, GET /health
  scripts/try_tools.py   try the tools against a real repo
  tests/                 offline tests (no network, no Docker needed)
frontend/       React app (not started)
```

## Setup

```bash
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                # add GITHUB_TOKEN
pytest
```

Semgrep does not run natively on Windows: use WSL, or run it from Docker.

## Try it

```bash
python scripts/try_tools.py pallets/click --limit 5
python scripts/try_tools.py pallets/click --limit 5 --semgrep
python scripts/try_llm.py                                   # check your LLM key
python scripts/run_agent.py pallets/click --commits 10 --steps 3
uvicorn app.main:app --reload     # then open http://127.0.0.1:8000 in your browser (web UI)
```

## Status

- [x] GitHub client (commits, diff, file content, file history) with disk cache and rate-limit errors
- [x] Semgrep wrapper, Docker test runner (no network, memory/CPU/PID limits, timeout)
- [x] LangGraph skeleton: fetch_commits -> triage -> investigate (loop, step cap) -> run_tests -> report
- [x] LLM (Gemini): `triage` ranks commits, `investigate` analyses one commit's diff; falls back to the heuristic if the LLM fails
- [ ] Let the model choose tools (read_file, file history, Semgrep) while investigating
- [ ] Wire workspace + Semgrep + test runner into the agent
- [x] Web UI (React, no build step): `frontend/index.html`, served by FastAPI at `/`
- [x] Demo repository generator with known-bad commits: `scripts/make_demo_repo.py`
- [ ] Persistence (MSSQL), Semgrep and test execution inside the agent, larger evaluation
