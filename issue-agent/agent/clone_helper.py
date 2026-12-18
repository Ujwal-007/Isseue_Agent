import re
import subprocess
import tempfile
from pathlib import Path

_ISSUE_URL_RE = re.compile(r"^https://github\.com/([^/]+)/([^/]+)/issues/\d+/?$")


def ensure_local_repo(
    issue_url: str,
    repo_arg: str | None,
    refresh_clone: bool = False,
) -> tuple[Path, bool]:
    if repo_arg:
        repo_path = Path(repo_arg).expanduser().resolve()
        if repo_path.exists() and repo_path.is_dir():
            return repo_path, False

    match = _ISSUE_URL_RE.match(issue_url.strip())
    if not match:
        raise ValueError("Cannot auto-clone: invalid GitHub issue URL.")

    owner, repo = match.group(1), match.group(2)
    clone_url = f"https://github.com/{owner}/{repo}.git"
    cache_dir = Path(tempfile.gettempdir()) / "issue-agent-cache" / f"{owner}__{repo}"

    if refresh_clone and cache_dir.exists():
        import shutil

        shutil.rmtree(cache_dir)

    if not (cache_dir.exists() and any(cache_dir.iterdir())):
        cache_dir.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["git", "clone", "--depth", "1", clone_url, str(cache_dir)],
            check=True,
            timeout=120,
        )

    return cache_dir.resolve(), True