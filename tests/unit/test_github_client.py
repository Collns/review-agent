import base64
import json
from collections.abc import AsyncIterator

import httpx
import jwt
import pytest
import respx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from review_agent.github_client import (
    API_URL,
    GitHubApp,
    GitHubClient,
    GitHubError,
    ReviewComment,
    create_app_jwt,
)
from review_agent.models import RERUN_ACTION, CheckRunAction, CheckRunOutput

pytestmark = pytest.mark.anyio

REPO = "octo/app"


class FakeSleep:
    def __init__(self) -> None:
        self.calls: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.calls.append(seconds)


@pytest.fixture(scope="module")
def rsa_keys() -> tuple[str, str]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    public = (
        key.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )
    return private, public


@pytest.fixture
def sleep() -> FakeSleep:
    return FakeSleep()


@pytest.fixture
async def gh(sleep: FakeSleep) -> AsyncIterator[GitHubClient]:
    async with GitHubClient("tok", sleep=sleep) as client:
        yield client


def body_of(route: respx.Route, call: int = -1) -> dict[str, object]:
    return json.loads(route.calls[call].request.content)


# ---------------------------------------------------------------- app auth


def test_app_jwt_claims(rsa_keys: tuple[str, str]) -> None:
    private, public = rsa_keys
    token = create_app_jwt(42, private, now=1_000_000)
    claims = jwt.decode(token, public, algorithms=["RS256"], options={"verify_exp": False})
    assert claims == {"iat": 999_940, "exp": 1_000_540, "iss": "42"}


@respx.mock
async def test_installation_token_and_client(rsa_keys: tuple[str, str]) -> None:
    private, public = rsa_keys
    route = respx.post(f"{API_URL}/app/installations/7/access_tokens").respond(
        201, json={"token": "ghs_abc", "expires_at": "2026-11-28T20:00:00Z"}
    )
    async with GitHubApp(42, private) as app:
        token = await app.installation_token(7)
        client = await app.client_for(7)
    assert token.token == "ghs_abc"
    assert token.expires_at.isoformat() == "2026-11-28T20:00:00+00:00"
    auth = route.calls[0].request.headers["Authorization"]
    assert jwt.decode(auth.removeprefix("Bearer "), public, algorithms=["RS256"])["iss"] == "42"

    pr_route = respx.get(f"{API_URL}/repos/{REPO}/pulls/1").respond(json=_pull_json())
    await client.get_pull(REPO, 1)
    await client.aclose()
    assert pr_route.calls[0].request.headers["Authorization"] == "Bearer ghs_abc"


# ---------------------------------------------------------------- reads


def _pull_json() -> dict[str, object]:
    return {
        "number": 1,
        "title": "Fix bug",
        "state": "open",
        "draft": False,
        "head": {"sha": "h1", "ref": "feature"},
        "base": {"sha": "b1", "ref": "main"},
        "html_url": "https://github.com/octo/app/pull/1",
    }


@respx.mock
async def test_get_pull_sends_standard_headers(gh: GitHubClient) -> None:
    route = respx.get(f"{API_URL}/repos/{REPO}/pulls/1").respond(json=_pull_json())
    pr = await gh.get_pull(REPO, 1)
    assert (pr.head_sha, pr.base_ref, pr.draft) == ("h1", "main", False)
    headers = route.calls[0].request.headers
    assert headers["Authorization"] == "Bearer tok"
    assert headers["X-GitHub-Api-Version"] == "2022-11-28"


@respx.mock
async def test_get_pr_diff_uses_diff_media_type(gh: GitHubClient) -> None:
    route = respx.get(f"{API_URL}/repos/{REPO}/pulls/1").respond(text="diff --git a/x b/x\n")
    assert (await gh.get_pr_diff(REPO, 1)).startswith("diff --git")
    assert route.calls[0].request.headers["Accept"] == "application/vnd.github.diff"


@respx.mock
async def test_list_pr_files_follows_pagination(gh: GitHubClient) -> None:
    page2 = f"{API_URL}/repositories/1/pulls/1/files?per_page=100&page=2"
    respx.get(page2).respond(
        json=[{"filename": "b.bin", "status": "added", "additions": 0, "deletions": 0}]
    )
    respx.get(f"{API_URL}/repos/{REPO}/pulls/1/files").respond(
        json=[
            {
                "filename": "a.py",
                "status": "modified",
                "additions": 3,
                "deletions": 1,
                "patch": "@@ -1 +1 @@",
            }
        ],
        headers={"Link": f'<{page2}>; rel="next"'},
    )
    files = await gh.list_pr_files(REPO, 1)
    assert [f.filename for f in files] == ["a.py", "b.bin"]
    assert files[1].patch is None


@respx.mock
async def test_get_file_decodes_and_caps(gh: GitHubClient) -> None:
    content = base64.b64encode(b"print('hi')\n").decode()
    route = respx.get(f"{API_URL}/repos/{REPO}/contents/src/my%20file.py").respond(
        json={"type": "file", "size": 12, "encoding": "base64", "content": content}
    )
    assert await gh.get_file(REPO, "src/my file.py", "h1") == "print('hi')\n"
    assert route.calls[0].request.url.params["ref"] == "h1"
    assert await gh.get_file(REPO, "src/my file.py", "h1", max_bytes=5) is None


@respx.mock
async def test_get_file_missing_or_binary_returns_none(gh: GitHubClient) -> None:
    respx.get(f"{API_URL}/repos/{REPO}/contents/nope.py").respond(
        404, json={"message": "Not Found"}
    )
    respx.get(f"{API_URL}/repos/{REPO}/contents/img.png").respond(
        json={
            "type": "file",
            "size": 4,
            "encoding": "base64",
            "content": base64.b64encode(b"\x89PNG\xff").decode(),
        }
    )
    assert await gh.get_file(REPO, "nope.py", "h1") is None
    assert await gh.get_file(REPO, "img.png", "h1") is None


@respx.mock
async def test_get_file_rejects_directory(gh: GitHubClient) -> None:
    respx.get(f"{API_URL}/repos/{REPO}/contents/src").respond(json=[{"name": "a.py"}])
    with pytest.raises(ValueError):
        await gh.get_file(REPO, "src", "h1")


@respx.mock
async def test_list_check_runs(gh: GitHubClient) -> None:
    respx.get(f"{API_URL}/repos/{REPO}/commits/h1/check-runs").respond(
        json={
            "total_count": 1,
            "check_runs": [
                {
                    "id": 9,
                    "name": "tests",
                    "status": "completed",
                    "conclusion": "failure",
                    "html_url": "u",
                    "output": {"title": "2 failed", "summary": "..."},
                }
            ],
        }
    )
    runs = await gh.list_check_runs(REPO, "h1")
    assert runs[0].conclusion == "failure"
    assert runs[0].output_title == "2 failed"


async def test_invalid_repo_rejected(gh: GitHubClient) -> None:
    with pytest.raises(ValueError):
        await gh.get_pull("octo/app/../../admin", 1)


# ---------------------------------------------------------------- writes


@respx.mock
async def test_create_check_run_in_progress_with_rerun(gh: GitHubClient) -> None:
    route = respx.post(f"{API_URL}/repos/{REPO}/check-runs").respond(201, json={"id": 555})
    run_id = await gh.create_check_run(
        REPO,
        "h1",
        output=CheckRunOutput(title="⏳ Reviewing…", summary="Starting"),
        actions=[RERUN_ACTION],
        external_id="delivery-1",
    )
    assert run_id == 555
    body = body_of(route)
    assert body["name"] == "AI Review"
    assert body["status"] == "in_progress"
    assert "started_at" in body
    assert body["output"] == {"title": "⏳ Reviewing…", "summary": "Starting"}
    assert body["actions"] == [
        {"label": "Re-run review", "description": "Queue a fresh AI review", "identifier": "rerun"}
    ]


@respx.mock
async def test_update_check_run_progress_then_complete(gh: GitHubClient) -> None:
    route = respx.patch(f"{API_URL}/repos/{REPO}/check-runs/555").respond(json={})
    await gh.update_check_run(
        REPO, 555, output=CheckRunOutput(title="⏳ Reviewing 4/12 files…", summary="...")
    )
    assert "status" not in body_of(route, 0)

    await gh.update_check_run(
        REPO,
        555,
        conclusion="neutral",
        output=CheckRunOutput(title="⚠️ 2 bugs, 1 risk", summary="table"),
    )
    done = body_of(route, 1)
    assert done["status"] == "completed"
    assert done["conclusion"] == "neutral"
    assert "completed_at" in done


async def test_too_many_actions_rejected(gh: GitHubClient) -> None:
    acts = [CheckRunAction(label=f"a{i}", description="d", identifier=f"i{i}") for i in range(4)]
    with pytest.raises(ValueError):
        await gh.create_check_run(REPO, "h1", actions=acts)


@respx.mock
async def test_create_review_is_always_comment(gh: GitHubClient) -> None:
    route = respx.post(f"{API_URL}/repos/{REPO}/pulls/1/reviews").respond(json={"id": 77})
    review_id = await gh.create_review(
        REPO,
        1,
        commit_sha="h1",
        body="2 findings",
        comments=[ReviewComment(path="a.py", line=10, body="**Bug**: off by one")],
    )
    assert review_id == 77
    body = body_of(route)
    assert body["event"] == "COMMENT"
    assert body["commit_id"] == "h1"
    assert body["comments"] == [
        {"path": "a.py", "line": 10, "side": "RIGHT", "body": "**Bug**: off by one"}
    ]


@respx.mock
async def test_summary_comment_create_edit_and_recreate(gh: GitHubClient) -> None:
    create = respx.post(f"{API_URL}/repos/{REPO}/issues/1/comments").respond(201, json={"id": 100})
    edit_ok = respx.patch(f"{API_URL}/repos/{REPO}/issues/comments/100").respond(json={})
    edit_gone = respx.patch(f"{API_URL}/repos/{REPO}/issues/comments/99").respond(404)

    assert await gh.upsert_summary_comment(REPO, 1, "v1") == 100  # first review: create
    assert await gh.upsert_summary_comment(REPO, 1, "v2", comment_id=100) == 100  # edit
    assert edit_ok.called
    assert await gh.upsert_summary_comment(REPO, 1, "v3", comment_id=99) == 100  # deleted
    assert edit_gone.called
    assert create.call_count == 2


# ---------------------------------------------------------------- retries & errors


@respx.mock
async def test_get_retries_5xx_then_succeeds(gh: GitHubClient, sleep: FakeSleep) -> None:
    respx.get(f"{API_URL}/repos/{REPO}/pulls/1").mock(
        side_effect=[
            httpx.Response(502),
            httpx.Response(503),
            httpx.Response(200, json=_pull_json()),
        ]
    )
    assert (await gh.get_pull(REPO, 1)).number == 1
    assert len(sleep.calls) == 2


@respx.mock
async def test_post_not_retried_on_5xx(gh: GitHubClient, sleep: FakeSleep) -> None:
    route = respx.post(f"{API_URL}/repos/{REPO}/pulls/1/reviews").respond(502)
    with pytest.raises(GitHubError) as exc:
        await gh.create_review(REPO, 1, commit_sha="h1", body="x")
    assert exc.value.status_code == 502
    assert route.call_count == 1
    assert sleep.calls == []


@respx.mock
async def test_post_retried_on_rate_limit_with_retry_after(
    gh: GitHubClient, sleep: FakeSleep
) -> None:
    respx.post(f"{API_URL}/repos/{REPO}/check-runs").mock(
        side_effect=[
            httpx.Response(403, headers={"retry-after": "3"}, json={"message": "secondary"}),
            httpx.Response(201, json={"id": 1}),
        ]
    )
    assert await gh.create_check_run(REPO, "h1") == 1
    assert sleep.calls == [3.0]


@respx.mock
async def test_rate_limit_wait_too_long_raises(gh: GitHubClient, sleep: FakeSleep) -> None:
    respx.get(f"{API_URL}/repos/{REPO}/pulls/1").respond(
        429, headers={"retry-after": "3600"}, json={"message": "slow down"}
    )
    with pytest.raises(GitHubError) as exc:
        await gh.get_pull(REPO, 1)
    assert exc.value.status_code == 429
    assert sleep.calls == []


@respx.mock
async def test_client_error_raises_with_message(gh: GitHubClient) -> None:
    respx.post(f"{API_URL}/repos/{REPO}/pulls/1/reviews").respond(
        422, json={"message": "Line could not be resolved"}
    )
    with pytest.raises(GitHubError, match="Line could not be resolved"):
        await gh.create_review(REPO, 1, commit_sha="h1", body="x")


# ---------------------------------------------------------------- models


def test_check_run_output_fitted_truncates() -> None:
    out = CheckRunOutput.fitted("t", "x" * 70_000)
    assert len(out.summary) == 65_535
    assert out.summary.endswith("See the inline review comments for every finding.")


def test_check_run_action_limits() -> None:
    with pytest.raises(ValueError):
        CheckRunAction(label="x" * 21, description="d", identifier="i")
