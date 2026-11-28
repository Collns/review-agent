from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from review_agent.config import Settings
from review_agent.models import Finding, ReviewJob


def _finding(**overrides: object) -> Finding:
    data: dict[str, object] = {
        "path": "src/app.py",
        "line": 10,
        "severity": "bug",
        "title": "Off-by-one in loop bound",
        "explanation": "range(len(x) + 1) reads past the end.",
        "evidence": ["src/app.py:10"],
    }
    data.update(overrides)
    return Finding.model_validate(data)


def test_finding_valid() -> None:
    assert _finding().has_evidence


def test_finding_without_evidence_is_flagged() -> None:
    assert not _finding(evidence=[]).has_evidence
    assert not _finding(evidence=["  "]).has_evidence


@pytest.mark.parametrize("overrides", [{"severity": "critical"}, {"line": 0}, {"title": "x" * 81}])
def test_finding_rejects_bad_values(overrides: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        _finding(**overrides)


def test_review_job_round_trips_json() -> None:
    job = ReviewJob(
        job_id="abc-123",
        installation_id=1,
        repo="owner/repo",
        pr_number=5,
        head_sha="deadbeef",
        enqueued_at=datetime(2026, 11, 28, tzinfo=UTC),
    )
    assert ReviewJob.model_validate_json(job.model_dump_json()) == job


def test_settings_defaults_and_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAX_AGENT_TURNS", "5")
    settings = Settings(_env_file=None)
    assert settings.max_agent_turns == 5
    assert settings.review_queue == "review-jobs"
