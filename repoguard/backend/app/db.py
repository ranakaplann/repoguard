"""Persistence for analysis runs and their findings (SQLAlchemy).

Works with SQLite out of the box and with Microsoft SQL Server by changing
DATABASE_URL, for example:

    mssql+pyodbc://sa:PASSWORD@localhost:1433/repoguard
        ?driver=ODBC+Driver+18+for+SQL+Server&TrustServerCertificate=yes

Two tables: analysis_runs (one row per analysis, full report stored as JSON)
and findings (one row per risky/safe commit, so results can be queried with SQL).
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, UnicodeText, create_engine, select, update
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker
from sqlalchemy.pool import StaticPool


class Base(DeclarativeBase):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)  # naive UTC, portable across databases


class RunRow(Base):
    __tablename__ = "analysis_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    repo: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20))           # running | done | failed
    error: Mapped[str | None] = mapped_column(UnicodeText, nullable=True)
    commit_limit: Mapped[int] = mapped_column(Integer)
    max_steps: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    report_json: Mapped[str | None] = mapped_column(UnicodeText, nullable=True)

    findings: Mapped[list["FindingRow"]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class FindingRow(Base):
    __tablename__ = "findings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("analysis_runs.id"), index=True)
    commit_sha: Mapped[str] = mapped_column(String(40))
    risk: Mapped[str] = mapped_column(String(10))
    title: Mapped[str] = mapped_column(String(300))
    rationale: Mapped[str] = mapped_column(UnicodeText)
    suggestion: Mapped[str | None] = mapped_column(UnicodeText, nullable=True)
    evidence_json: Mapped[str] = mapped_column(UnicodeText, default="[]")

    run: Mapped[RunRow] = relationship(back_populates="findings")


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat(timespec="seconds") + "Z" if dt else None


class RunStore:
    def __init__(self, url: str):
        kwargs: dict = {}
        if url.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False}  # background threads
            if url in ("sqlite://", "sqlite:///:memory:"):
                kwargs["poolclass"] = StaticPool                  # keep one in-memory DB
        self.engine = create_engine(url, **kwargs)
        Base.metadata.create_all(self.engine)
        self._session = sessionmaker(self.engine, expire_on_commit=False)
        self.fail_stale_runs()

    # ---------------------------------------------------------------- writes
    def create_run(self, run_id: str, repo: str, commit_limit: int, max_steps: int) -> dict:
        with self._session.begin() as s:
            row = RunRow(id=run_id, repo=repo, status="running",
                         commit_limit=commit_limit, max_steps=max_steps)
            s.add(row)
            s.flush()
            return self._run_dict(row)

    def finish_run(self, run_id: str, report: dict) -> None:
        with self._session.begin() as s:
            run = s.get(RunRow, run_id)
            run.status = "done"
            run.finished_at = _now()
            run.report_json = json.dumps(report, ensure_ascii=False)
            for f in report.get("findings", []):
                run.findings.append(FindingRow(
                    commit_sha=f["commit_sha"], risk=f["risk"], title=f["title"][:300],
                    rationale=f["rationale"], suggestion=f.get("suggestion"),
                    evidence_json=json.dumps(f.get("evidence", []), ensure_ascii=False),
                ))

    def fail_run(self, run_id: str, error: str) -> None:
        with self._session.begin() as s:
            run = s.get(RunRow, run_id)
            run.status, run.error, run.finished_at = "failed", error[:2000], _now()

    def fail_stale_runs(self) -> None:
        """Runs still marked 'running' after a restart can never finish: mark them failed."""
        with self._session.begin() as s:
            s.execute(update(RunRow).where(RunRow.status == "running").values(
                status="failed", error="Interrupted: the server was restarted.",
                finished_at=_now()))

    # ----------------------------------------------------------------- reads
    def get_run(self, run_id: str) -> dict | None:
        with self._session() as s:
            row = s.get(RunRow, run_id)
            if row is None:
                return None
            data = self._run_dict(row)
            if row.report_json:
                data["report"] = json.loads(row.report_json)
            return data

    def list_runs(self, limit: int = 20) -> list[dict]:
        with self._session() as s:
            rows = s.scalars(select(RunRow).order_by(RunRow.created_at.desc()).limit(limit)).all()
            out = []
            for row in rows:
                counts = Counter(f.risk for f in row.findings)
                item = self._run_dict(row)
                item["counts"] = {r: counts.get(r, 0) for r in ("high", "medium", "low")}
                out.append(item)
            return out

    @staticmethod
    def _run_dict(row: RunRow) -> dict:
        return {
            "id": row.id, "repo": row.repo, "status": row.status, "error": row.error,
            "commit_limit": row.commit_limit, "max_steps": row.max_steps,
            "created_at": _iso(row.created_at), "finished_at": _iso(row.finished_at),
        }
