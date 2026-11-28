"""Pydantic models shared by the webhook, worker, and agent (ARCHITECTURE.md §6)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ReviewJob(BaseModel):
    job_id: str  # = X-GitHub-Delivery
    kind: Literal["review"] = "review"
    installation_id: int
    repo: str  # "owner/name"
    pr_number: int = Field(gt=0)
    head_sha: str
    enqueued_at: datetime


class SetupJob(BaseModel):
    job_id: str
    kind: Literal["setup.start", "setup.check_completed"]
    installation_id: int
    repo: str
    head_sha: str | None = None
    enqueued_at: datetime


class Finding(BaseModel):
    path: str
    line: int = Field(gt=0)
    severity: Literal["bug", "risk", "nit"]
    title: str = Field(max_length=80)
    explanation: str
    evidence: list[str]  # code refs, related files, check-run excerpts

    @property
    def has_evidence(self) -> bool:
        """Findings without evidence are dropped by the formatter."""
        return any(e.strip() for e in self.evidence)


class RepoProfile(BaseModel):
    package_manager: Literal["pip", "uv", "poetry"]
    python_versions: list[str]
    install_cmd: str
    test_cmd: str
    lint_cmd: str | None = None
    services: list[Literal["postgres", "redis"]] = []
    unsupported_reason: str | None = None
