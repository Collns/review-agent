import pytest

from review_agent.main import PRRef, main, parse_pr_ref


def test_parse_pr_ref_valid() -> None:
    pr = parse_pr_ref("octo-org/my.repo_1#42")
    assert pr == PRRef("octo-org", "my.repo_1", 42)
    assert pr.repo == "octo-org/my.repo_1"


@pytest.mark.parametrize(
    "bad", ["", "owner/repo", "owner#1", "owner/repo#0", "owner/repo#-3", "a/b/c#1", "o/r#x"]
)
def test_parse_pr_ref_invalid(bad: str) -> None:
    with pytest.raises(ValueError):
        parse_pr_ref(bad)


def test_main_with_pr(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--pr", "owner/repo#7"]) == 0
    assert "owner/repo PR #7" in capsys.readouterr().out


def test_main_rejects_bad_pr() -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--pr", "nope"])
    assert exc.value.code == 2
