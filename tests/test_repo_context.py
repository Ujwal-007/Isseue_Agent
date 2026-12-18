from pathlib import Path

import pytest  # pyright: ignore[reportMissingImports]
from agent.repo_context import (
    MAX_FILE_BYTES,
    read_text_file_safely,
    resolve_repo_path,
    search_repo,
)


def test_resolve_repo_path_allows_valid_relative_file(tmp_path: Path):
    target = tmp_path / "src" / "app.py"
    target.parent.mkdir(parents=True)
    target.write_text("print('hi')\n", encoding="utf-8")

    resolved = resolve_repo_path(tmp_path, "src/app.py")
    assert resolved == target.resolve()


def test_resolve_repo_path_rejects_parent_traversal(tmp_path: Path):
    outside = tmp_path.parent / "secret.txt"
    outside.write_text("top-secret", encoding="utf-8")

    with pytest.raises(ValueError, match="escapes repository root"):
        resolve_repo_path(tmp_path, "../secret.txt")


def test_resolve_repo_path_rejects_symlink_escape(tmp_path: Path):
    outside = tmp_path.parent / "outside_secret.txt"
    outside.write_text("secret", encoding="utf-8")
    link = tmp_path / "escape_link.txt"

    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("Symlink creation requires elevated privileges on this Windows setup")

    with pytest.raises(ValueError, match="escapes repository root"):
        resolve_repo_path(tmp_path, "escape_link.txt")


def test_read_text_file_safely_skips_binary(tmp_path: Path):
    bin_file = tmp_path / "blob.bin"
    bin_file.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00")

    with pytest.raises(ValueError, match="Binary file skipped"):
        read_text_file_safely(tmp_path, "blob.bin")


def test_read_text_file_safely_enforces_size_limit(tmp_path: Path):
    big_file = tmp_path / "huge.txt"
    big_file.write_text("a" * (MAX_FILE_BYTES + 1), encoding="utf-8")

    with pytest.raises(ValueError, match="exceeds size limit"):
        read_text_file_safely(tmp_path, "huge.txt")


def test_search_repo_ignores_venv_and_git_and_finds_matches(tmp_path: Path):
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text("endpoint = secret\n", encoding="utf-8")

    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "lib.py").write_text("endpoint = ignored\n", encoding="utf-8")

    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "routing.py").write_text(
        "def register_endpoint(name):\n    return name\n", encoding="utf-8"
    )

    matches = search_repo(tmp_path, "endpoint")
    paths = {m["path"] for m in matches}

    assert "pkg/routing.py" in paths
    assert ".git/config" not in paths
    assert ".venv/lib.py" not in paths


def test_search_repo_rejects_blank_query(tmp_path: Path):
    with pytest.raises(ValueError, match="cannot be empty"):
        search_repo(tmp_path, "   ")
