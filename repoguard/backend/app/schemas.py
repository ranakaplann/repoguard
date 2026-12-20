"""Shared data models used by the tools, the agent and the API."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class ChangedFile(BaseModel):
    filename: str
    status: str  # added | modified | removed | renamed ...
    additions: int = 0
    deletions: int = 0
    patch: str | None = None  # GitHub omits this for binary / very large files


class CommitSummary(BaseModel):
    sha: str
    message: str
    author: str
    date: str
    url: str


class CommitDetail(CommitSummary):
    additions: int = 0
    deletions: int = 0
    files: list[ChangedFile] = Field(default_factory=list)


class SemgrepFinding(BaseModel):
    rule_id: str
    path: str
    line: int
    severity: str
    message: str


class SemgrepResult(BaseModel):
    findings: list[SemgrepFinding] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class TestResult(BaseModel):
    __test__ = False  # not a pytest test class, despite the name
    ran: bool
    passed: bool | None = None
    exit_code: int | None = None
    summary: str = ""
    output_tail: str = ""


class Finding(BaseModel):
    commit_sha: str
    risk: RiskLevel
    title: str
    rationale: str
    suggestion: str | None = None
    evidence: list[str] = Field(default_factory=list)
