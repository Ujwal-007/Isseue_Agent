from unittest.mock import MagicMock, patch
import httpx
import pytest
from agent.github import fetch_issue, parse_issue_url


def test_valid_url():
    assert parse_issue_url("https://github.com/a/b/issues/7") == ("a", "b", 7)


def test_rejects_other_host():
    with pytest.raises(ValueError):
        parse_issue_url("https://evil.com/a/b/issues/7")


def test_rejects_http():
    with pytest.raises(ValueError):
        parse_issue_url("http://github.com/a/b/issues/7")


def test_rejects_subdomain_spoof():
    with pytest.raises(ValueError):
        parse_issue_url("https://github.com.evil.com/a/b/issues/7")


def test_rejects_pr_url_path():
    with pytest.raises(ValueError):
        parse_issue_url("https://github.com/a/b/pull/7")


def test_rejects_pr_returned_by_issues_endpoint():
    fake_resp = MagicMock()
    fake_resp.raise_for_status.return_value = None
    fake_resp.json.return_value = {
        "title": "PR title",
        "body": "PR body",
        "pull_request": {"url": "https://api.github.com/repos/a/b/pulls/7"},
    }

    with patch("agent.github.httpx.get", return_value=fake_resp):
        with pytest.raises(ValueError, match="pull request"):
            fetch_issue("https://github.com/a/b/issues/7")


def test_404_gives_clear_message():
    request = httpx.Request("GET", "https://api.github.com/repos/a/b/issues/999")
    response = httpx.Response(404, request=request, text='{"message": "Not Found"}')
    exc = httpx.HTTPStatusError("404 Not Found", request=request, response=response)

    fake_resp = MagicMock()
    fake_resp.raise_for_status.side_effect = exc

    with patch("agent.github.httpx.get", return_value=fake_resp):
        with pytest.raises(ValueError, match="not found \\(404\\)"):
            fetch_issue("https://github.com/a/b/issues/999")


def test_rate_limit_gives_clear_message():
    request = httpx.Request("GET", "https://api.github.com/repos/a/b/issues/1")
    response = httpx.Response(
        403,
        request=request,
        headers={"X-RateLimit-Remaining": "0"},
        text='{"message": "API rate limit exceeded"}',
    )
    exc = httpx.HTTPStatusError("403 Forbidden", request=request, response=response)

    fake_resp = MagicMock()
    fake_resp.raise_for_status.side_effect = exc

    with patch("agent.github.httpx.get", return_value=fake_resp):
        with pytest.raises(RuntimeError, match="rate limit"):
            fetch_issue("https://github.com/a/b/issues/1")