"""GitHub REST client for the Review and Setup apps (ARCHITECTURE.md §3, §5.3, §7).

Two classes:
- ``GitHubApp`` signs a JWT with the App's private key and mints short-lived
  installation tokens (one per job; never stored).
- ``GitHubClient`` uses an installation token for repo calls: reading PRs, files
  and check runs (the agent's read-only tools wrap these), and writing the
  user-facing output (check run, review, summary comment). Write methods are
  called by the pipeline only and are never exposed to the agent.

Retries: 429 and rate-limit 403s are retried for every method (GitHub did not
process the request). 5xx and network errors are retried only for idempotent
methods, so a create call is never duplicated.
"""

from __future__ import annotations

import asyncio
import base64
import random
import re
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal, Self
from urllib.parse import quote

import httpx
import jwt

from review_agent.models import CheckRunAction, CheckRunOutput

API_URL = "https://api.github.com"
API_VERSION = "2022-11-28"
USER_AGENT = "review-agent"
DEFAULT_MAX_FILE_BYTES = 200_000

CheckStatus = Literal["queued", "in_progress", "completed"]
CheckConclusion = Literal[
    "success", "failure", "neutral", "cancelled", "skipped", "timed_out", "action_required"
]
Sleep = Callable[[float], Awaitable[None]]

_REPO = re.compile(r"^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$")
_IDEMPOTENT = frozenset({"GET", "HEAD", "PUT", "PATCH", "DELETE"})


class GitHubError(Exception):
    def __init__(self, status_code: int, message: str, url: str) -> None:
        super().__init__(f"GitHub {status_code} for {url}: {message}")
        self.status_code = status_code
        self.message = message
        self.url = url


# --------------------------------------------------------------------------- data


@dataclass(frozen=True)
class InstallationToken:
    token: str
    expires_at: datetime


@dataclass(frozen=True)
class PullRequest:
    number: int
    title: str
    state: str
    draft: bool
    head_sha: str
    base_sha: str
    head_ref: str
    base_ref: str
    html_url: str


@dataclass(frozen=True)
class PRFile:
    filename: str
    status: str  # added | removed | modified | renamed | copied | changed | unchanged
    additions: int
    deletions: int
    patch: str | None  # None for binary or very large files
    previous_filename: str | None = None


@dataclass(frozen=True)
class CheckRunInfo:
    id: int
    name: str
    status: str
    conclusion: str | None
    html_url: str | None
    output_title: str | None
    output_summary: str | None


@dataclass(frozen=True)
class ReviewComment:
    """One inline comment in a review, anchored to a line of the PR's new version."""

    path: str
    line: int
    body: str
    side: Literal["LEFT", "RIGHT"] = "RIGHT"


# --------------------------------------------------------------------------- transport


def _default_headers() -> dict[str, str]:
    return {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": API_VERSION,
        "User-Agent": USER_AGENT,
    }


class _Transport:
    """Shared HTTP plumbing: owned/injected client, retries, error mapping."""

    def __init__(
        self,
        auth_header: str,
        *,
        base_url: str = API_URL,
        http: httpx.AsyncClient | None = None,
        max_retries: int = 3,
        max_wait: float = 60.0,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        self._owns_http = http is None
        self._http = http or httpx.AsyncClient(base_url=base_url, timeout=30.0)
        self._base_url = base_url.rstrip("/")
        self._headers = {**_default_headers(), "Authorization": auth_header}
        self._max_retries = max_retries
        self._max_wait = max_wait
        self._sleep = sleep

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._owns_http:
            await self._http.aclose()

    def _url(self, path_or_url: str) -> str:
        if path_or_url.startswith(("https://", "http://")):
            return path_or_url
        return f"{self._base_url}{path_or_url}"

    async def _request(
        self,
        method: str,
        path_or_url: str,
        *,
        params: Mapping[str, Any] | None = None,
        json: Any = None,
        accept: str | None = None,
    ) -> httpx.Response:
        url = self._url(path_or_url)
        headers = dict(self._headers)
        if accept:
            headers["Accept"] = accept
        idempotent = method.upper() in _IDEMPOTENT

        for attempt in range(self._max_retries + 1):
            try:
                resp = await self._http.request(
                    method, url, params=params, json=json, headers=headers
                )
            except httpx.TransportError:
                if not idempotent or attempt == self._max_retries:
                    raise
                await self._sleep(_backoff(attempt))
                continue

            delay = self._retry_delay(resp, attempt, idempotent)
            if delay is None or attempt == self._max_retries:
                break
            await self._sleep(delay)

        if resp.is_error:
            raise GitHubError(resp.status_code, _error_message(resp), url)
        return resp

    def _retry_delay(self, resp: httpx.Response, attempt: int, idempotent: bool) -> float | None:
        status = resp.status_code
        rate_limited = status == 429 or (
            status == 403
            and ("retry-after" in resp.headers or resp.headers.get("x-ratelimit-remaining") == "0")
        )
        if rate_limited:
            if "retry-after" in resp.headers:
                wait = float(resp.headers["retry-after"])
            elif "x-ratelimit-reset" in resp.headers:
                wait = max(0.0, float(resp.headers["x-ratelimit-reset"]) - time.time())
            else:
                wait = _backoff(attempt)
            return wait if wait <= self._max_wait else None
        if status >= 500 and idempotent:
            return _backoff(attempt)
        return None

    async def _paginate(
        self,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        key: str | None = None,
        max_items: int = 3000,
    ) -> AsyncIterator[dict[str, Any]]:
        url: str | None = path
        query: Mapping[str, Any] | None = {"per_page": 100, **(params or {})}
        count = 0
        while url:
            resp = await self._request("GET", url, params=query)
            data = resp.json()
            items = data[key] if key else data
            for item in items:
                yield item
                count += 1
                if count >= max_items:
                    return
            url = resp.links.get("next", {}).get("url")
            query = None  # the "next" URL already carries the query string


def _backoff(attempt: int) -> float:
    return float(min(2**attempt, 30)) + random.uniform(0, 0.5)


def _error_message(resp: httpx.Response) -> str:
    try:
        body = resp.json()
    except ValueError:
        return resp.text[:200]
    if isinstance(body, dict):
        return str(body.get("message", body))[:200]
    return str(body)[:200]


def _repo(repo: str) -> str:
    if not _REPO.match(repo):
        raise ValueError(f"invalid repo {repo!r}; expected owner/name")
    return repo


def _now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------------------- app auth


def create_app_jwt(app_id: int, private_key: str, *, now: float | None = None) -> str:
    """JWT for authenticating as the App. Backdated 60 s for clock drift; GitHub max is 10 min."""
    issued = int(time.time() if now is None else now)
    payload = {"iat": issued - 60, "exp": issued + 540, "iss": str(app_id)}
    return jwt.encode(payload, private_key, algorithm="RS256")


class GitHubApp(_Transport):
    def __init__(self, app_id: int, private_key: str, **kwargs: Any) -> None:
        self.app_id = app_id
        self._private_key = private_key
        super().__init__("", **kwargs)

    async def _request(self, method: str, path_or_url: str, **kwargs: Any) -> httpx.Response:
        # Fresh JWT per call: it expires after ~9 minutes.
        self._headers["Authorization"] = f"Bearer {create_app_jwt(self.app_id, self._private_key)}"
        return await super()._request(method, path_or_url, **kwargs)

    async def installation_token(self, installation_id: int) -> InstallationToken:
        resp = await self._request("POST", f"/app/installations/{installation_id}/access_tokens")
        data = resp.json()
        expires = datetime.fromisoformat(data["expires_at"].replace("Z", "+00:00"))
        return InstallationToken(token=data["token"], expires_at=expires)

    async def client_for(self, installation_id: int) -> GitHubClient:
        """Mint a token and return a client for that installation. Caller closes it."""
        token = await self.installation_token(installation_id)
        return GitHubClient(
            token.token,
            base_url=self._base_url,
            max_retries=self._max_retries,
            max_wait=self._max_wait,
            sleep=self._sleep,
        )


# --------------------------------------------------------------------------- repo client


class GitHubClient(_Transport):
    def __init__(self, token: str, **kwargs: Any) -> None:
        super().__init__(f"Bearer {token}", **kwargs)

    # ---- reads (wrapped by the agent's read-only tools) ----

    async def get_pull(self, repo: str, number: int) -> PullRequest:
        d = (await self._request("GET", f"/repos/{_repo(repo)}/pulls/{number}")).json()
        return PullRequest(
            number=d["number"],
            title=d["title"],
            state=d["state"],
            draft=bool(d.get("draft", False)),
            head_sha=d["head"]["sha"],
            base_sha=d["base"]["sha"],
            head_ref=d["head"]["ref"],
            base_ref=d["base"]["ref"],
            html_url=d["html_url"],
        )

    async def get_pr_diff(self, repo: str, number: int) -> str:
        """Whole-PR unified diff. GitHub returns 406 for very large diffs; use list_pr_files."""
        resp = await self._request(
            "GET", f"/repos/{_repo(repo)}/pulls/{number}", accept="application/vnd.github.diff"
        )
        return resp.text

    async def list_pr_files(self, repo: str, number: int) -> list[PRFile]:
        return [
            PRFile(
                filename=f["filename"],
                status=f["status"],
                additions=f["additions"],
                deletions=f["deletions"],
                patch=f.get("patch"),
                previous_filename=f.get("previous_filename"),
            )
            async for f in self._paginate(f"/repos/{_repo(repo)}/pulls/{number}/files")
        ]

    async def get_file(
        self, repo: str, path: str, ref: str, *, max_bytes: int = DEFAULT_MAX_FILE_BYTES
    ) -> str | None:
        """Text contents of a file at ``ref``; None if missing, too big, or binary."""
        try:
            resp = await self._request(
                "GET", f"/repos/{_repo(repo)}/contents/{quote(path)}", params={"ref": ref}
            )
        except GitHubError as exc:
            if exc.status_code == 404:
                return None
            raise
        data = resp.json()
        if isinstance(data, list) or data.get("type") != "file":
            raise ValueError(f"{path!r} is not a file")
        if data.get("size", 0) > max_bytes or data.get("encoding") != "base64":
            return None
        raw = base64.b64decode(data["content"])
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            return None

    async def list_check_runs(self, repo: str, sha: str) -> list[CheckRunInfo]:
        return [
            CheckRunInfo(
                id=c["id"],
                name=c["name"],
                status=c["status"],
                conclusion=c.get("conclusion"),
                html_url=c.get("html_url"),
                output_title=(c.get("output") or {}).get("title"),
                output_summary=(c.get("output") or {}).get("summary"),
            )
            async for c in self._paginate(
                f"/repos/{_repo(repo)}/commits/{sha}/check-runs", key="check_runs"
            )
        ]

    # ---- writes: user-facing output (§5.3), pipeline only ----

    async def create_check_run(
        self,
        repo: str,
        head_sha: str,
        *,
        name: str = "AI Review",
        status: CheckStatus = "in_progress",
        output: CheckRunOutput | None = None,
        actions: Sequence[CheckRunAction] = (),
        external_id: str | None = None,
    ) -> int:
        body: dict[str, Any] = {"name": name, "head_sha": head_sha, "status": status}
        if status == "in_progress":
            body["started_at"] = _now_iso()
        if output is not None:
            body["output"] = output.model_dump(exclude_none=True)
        if actions:
            body["actions"] = _actions(actions)
        if external_id:
            body["external_id"] = external_id
        resp = await self._request("POST", f"/repos/{_repo(repo)}/check-runs", json=body)
        return int(resp.json()["id"])

    async def update_check_run(
        self,
        repo: str,
        check_run_id: int,
        *,
        status: CheckStatus | None = None,
        conclusion: CheckConclusion | None = None,
        output: CheckRunOutput | None = None,
        actions: Sequence[CheckRunAction] | None = None,
    ) -> None:
        body: dict[str, Any] = {}
        if conclusion is not None:
            body["status"] = "completed"
            body["conclusion"] = conclusion
            body["completed_at"] = _now_iso()
        elif status is not None:
            body["status"] = status
        if output is not None:
            body["output"] = output.model_dump(exclude_none=True)
        if actions is not None:
            body["actions"] = _actions(actions)
        await self._request("PATCH", f"/repos/{_repo(repo)}/check-runs/{check_run_id}", json=body)

    async def create_review(
        self,
        repo: str,
        number: int,
        *,
        commit_sha: str,
        body: str,
        comments: Sequence[ReviewComment] = (),
    ) -> int:
        """Post one review. Always event=COMMENT: the agent advises, humans gate."""
        payload = {
            "commit_id": commit_sha,
            "body": body,
            "event": "COMMENT",
            "comments": [
                {"path": c.path, "line": c.line, "side": c.side, "body": c.body} for c in comments
            ],
        }
        resp = await self._request(
            "POST", f"/repos/{_repo(repo)}/pulls/{number}/reviews", json=payload
        )
        return int(resp.json()["id"])

    async def upsert_summary_comment(
        self, repo: str, number: int, body: str, *, comment_id: int | None = None
    ) -> int:
        """Edit the stored summary comment, or create one if none exists or it was deleted."""
        if comment_id is not None:
            try:
                await self._request(
                    "PATCH",
                    f"/repos/{_repo(repo)}/issues/comments/{comment_id}",
                    json={"body": body},
                )
                return comment_id
            except GitHubError as exc:
                if exc.status_code != 404:
                    raise
        resp = await self._request(
            "POST", f"/repos/{_repo(repo)}/issues/{number}/comments", json={"body": body}
        )
        return int(resp.json()["id"])


def _actions(actions: Sequence[CheckRunAction]) -> list[dict[str, str]]:
    if len(actions) > 3:
        raise ValueError("GitHub allows at most 3 check-run actions")
    return [a.model_dump() for a in actions]
