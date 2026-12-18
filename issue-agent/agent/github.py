import os
import re
import sys

import httpx

ISSUE_URL = re.compile(
    r"https://github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9_.-]+)/issues/([0-9]+)/?"
)


def parse_issue_url(url: str) -> tuple[str, str, int]:
    match = ISSUE_URL.fullmatch(url.strip())
    if not match or match[2] in {".", ".."}:
        raise ValueError("Not a GitHub issue URL")
    return match[1], match[2], int(match[3])


def _format_http_error(exc: httpx.HTTPStatusError, owner: str, repo: str, number: int) -> Exception:
    status = exc.response.status_code
    remaining = exc.response.headers.get("X-RateLimit-Remaining")
    body_text = exc.response.text.lower()

    if status == 404:
        return ValueError(
            f"Issue not found (404) for {owner}/{repo}#{number}. "
            "Verify the URL and ensure the repository is public (or GITHUB_TOKEN has access)."
        )

    if status == 429 or (status == 403 and (remaining == "0" or "rate limit" in body_text)):
        return RuntimeError(
            "GitHub API rate limit reached. Wait and retry, or set a read-only GITHUB_TOKEN."
        )

    return RuntimeError(
        f"GitHub API error (HTTP {status}) while fetching {owner}/{repo}#{number}."
    )


def fetch_issue(url: str) -> dict:
    owner, repo, number = parse_issue_url(url)
    headers = {"Accept": "application/vnd.github+json"}
    if token := os.getenv("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"

    api_url = f"https://api.github.com/repos/{owner}/{repo}/issues/{number}"
    try:
        response = httpx.get(api_url, headers=headers, timeout=10)
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise _format_http_error(exc, owner, repo, number) from None
    except httpx.RequestError as exc:
        raise RuntimeError(f"Network error while reaching GitHub API: {exc}") from None

    data = response.json()
    if "pull_request" in data:
        raise ValueError("That URL points to a pull request, not an issue")

    return {
        "title": data["title"],
        "body": (data["body"] or "")[:10_000],
    }


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("Usage: python -m agent.github <https://github.com/OWNER/REPO/issues/1>", file=sys.stderr)
        return 2

    try:
        issue = fetch_issue(argv[1])
    except (ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(issue)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))