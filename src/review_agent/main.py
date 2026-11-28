"""CLI entry point: ``python -m review_agent --pr owner/repo#123``.

For now this only parses and validates the PR reference. The review pipeline
(github_client -> agent -> formatter) gets wired in at build step 3.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Sequence
from typing import NamedTuple

from review_agent import __version__

_PR_REF = re.compile(r"^(?P<owner>[A-Za-z0-9-]+)/(?P<name>[A-Za-z0-9._-]+)#(?P<number>[1-9]\d*)$")


class PRRef(NamedTuple):
    owner: str
    name: str
    number: int

    @property
    def repo(self) -> str:
        return f"{self.owner}/{self.name}"


def parse_pr_ref(ref: str) -> PRRef:
    """Parse ``owner/repo#123`` into a PRRef. Raises ValueError if malformed."""
    match = _PR_REF.match(ref.strip())
    if not match:
        raise ValueError(f"expected owner/repo#number, got {ref!r}")
    return PRRef(match["owner"], match["name"], int(match["number"]))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="review_agent", description=__doc__)
    parser.add_argument("--pr", help="pull request to review, e.g. owner/repo#123")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.pr is None:
        print(f"review_agent {__version__} — pass --pr owner/repo#123 to review a PR")
        return 0
    try:
        pr = parse_pr_ref(args.pr)
    except ValueError as exc:
        parser.error(str(exc))
    print(f"Would review {pr.repo} PR #{pr.number} (pipeline not wired yet)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
