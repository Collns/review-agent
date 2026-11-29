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


CHECK_RUN_TEXT_LIMIT = 65_535  # GitHub's limit for check-run output summary and text
_TRUNCATION_NOTE = "\n\n…truncated. See the inline review comments for every finding."


class CheckRunOutput(BaseModel):
    """The markdown page users see when they open the "AI Review" check (§5.3)."""

    title: str = Field(min_length=1, max_length=255)
    summary: str = Field(max_length=CHECK_RUN_TEXT_LIMIT)
    text: str | None = Field(default=None, max_length=CHECK_RUN_TEXT_LIMIT)

    @classmethod
    def fitted(cls, title: str, summary: str, text: str | None = None) -> CheckRunOutput:
        """Build an output, truncating summary/text to GitHub's limits instead of failing."""
        return cls(
            title=title[:255], summary=_fit(summary), text=None if text is None else _fit(text)
        )


def _fit(value: str) -> str:
    if len(value) <= CHECK_RUN_TEXT_LIMIT:
        return value
    return value[: CHECK_RUN_TEXT_LIMIT - len(_TRUNCATION_NOTE)] + _TRUNCATION_NOTE


class CheckRunAction(BaseModel):
    """A button on the check run, e.g. "Re-run review". GitHub allows at most 3."""

    label: str = Field(min_length=1, max_length=20)
    description: str = Field(min_length=1, max_length=40)
    identifier: str = Field(min_length=1, max_length=20)


RERUN_ACTION = CheckRunAction(
    label="Re-run review", description="Queue a fresh AI review", identifier="rerun"
)


class RepoProfile(BaseModel):
    package_manager: Literal["pip", "uv", "poetry"]
    python_versions: list[str]
    install_cmd: str
    test_cmd: str
    lint_cmd: str | None = None
    services: list[Literal["postgres", "redis"]] = []
    unsupported_reason: str | None = None
