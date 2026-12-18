import os
import re
from pathlib import Path

DEFAULT_IGNORED_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    "node_modules",
    "dist",
    "build",
}

SECRET_FILENAMES = {
    ".env",
    "credentials.json",
    "secrets.json",
    "secrets.yml",
    "secrets.yaml",
    "secrets.toml",
    ".npmrc",
    ".pypirc",
    ".netrc",
    ".git-credentials",
    "credentials",
}

# SSH key files: id_rsa, id_rsa_backup, id_ed25519.pub ... (prefix match, not exact)
SECRET_NAME_PREFIXES = ("id_rsa", "id_dsa", "id_ecdsa", "id_ed25519")

SECRET_EXTENSIONS = {".pem", ".key", ".p12", ".pfx", ".kdbx", ".tfstate"}

SECRET_PATTERNS = [
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\b(?:sk|pk)_(?:live|test)_[A-Za-z0-9]{10,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(
        r"""(?i)\b(?:api[_-]?key|secret|password|token)\b\s*[:=]\s*["'][^"'\s]{8,}["']"""
    ),
]

MAX_FILE_BYTES = 200_000
MAX_MATCHES = 25
MAX_FILES_SCANNED = 20_000


def resolve_repo_path(repo_root: Path, relative_path: str) -> Path:
    root = repo_root.resolve()
    candidate = (root / relative_path).resolve()
    if not candidate.is_relative_to(root):
        raise ValueError(f"Path escapes repository root: {relative_path}")
    return candidate


def _is_secret_file(path: Path) -> bool:
    name = path.name.lower()
    if name in SECRET_FILENAMES or name.startswith(".env.") or name.startswith(SECRET_NAME_PREFIXES):
        return True
    return path.suffix.lower() in SECRET_EXTENSIONS


def _redact_secrets(text: str) -> str:
    redacted = text
    for pat in SECRET_PATTERNS:
        redacted = pat.sub("[REDACTED]", redacted)
    return redacted


def read_text_file_safely(repo_root: Path, relative_path: str, max_bytes: int = MAX_FILE_BYTES) -> str:
    target = resolve_repo_path(repo_root, relative_path)
    if not target.exists() or not target.is_file():
        raise FileNotFoundError(f"File not found in repository: {relative_path}")

    size = target.stat().st_size
    if size > max_bytes:
        raise ValueError(f"File exceeds size limit ({size} > {max_bytes} bytes): {relative_path}")

    raw = target.read_bytes()
    if b"\x00" in raw:
        raise ValueError(f"Binary file skipped: {relative_path}")

    return raw.decode("utf-8", errors="replace")


def search_repo(repo_root: Path, query: str, max_matches: int = MAX_MATCHES) -> list[dict]:
    needle = query.strip().lower()
    if not needle:
        raise ValueError("Search query cannot be empty")

    root = repo_root.resolve()
    if not root.exists() or not root.is_dir():
        raise NotADirectoryError(f"Repository directory not found: {root}")

    results: list[dict] = []
    scanned = 0

    for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        if len(results) >= max_matches:
            break

        current_dir = Path(dirpath)
        kept_dirs: list[str] = []
        for d in sorted(dirnames):
            if d in DEFAULT_IGNORED_DIRS:
                continue
            d_path = current_dir / d
            if d_path.is_symlink():
                continue
            try:
                if not d_path.resolve().is_relative_to(root):
                    continue
            except OSError:
                continue
            kept_dirs.append(d)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            if len(results) >= max_matches:
                break
            scanned += 1
            if scanned > MAX_FILES_SCANNED:  # bound the work on huge or hostile repos
                return results

            path = current_dir / fname
            if path.is_symlink() or _is_secret_file(path):
                continue

            try:
                resolved = path.resolve()
                if not resolved.is_relative_to(root) or not resolved.is_file():
                    continue
                size = resolved.stat().st_size
                if size > MAX_FILE_BYTES:
                    continue
                raw = resolved.read_bytes()
                if b"\x00" in raw:
                    continue
                text = raw.decode("utf-8", errors="replace")
            except OSError:
                continue

            rel_path = path.relative_to(root).as_posix()
            if needle in rel_path.lower():
                results.append({
                    "path": rel_path,
                    "line": 1,
                    "excerpt": _redact_secrets(f"[filename match] {rel_path}")[:240],
                })
                if len(results) >= max_matches:
                    break

            for line_no, line in enumerate(text.splitlines(), start=1):
                if needle in line.lower():
                    safe_line = _redact_secrets(line).strip()[:240]
                    results.append({
                        "path": rel_path,
                        "line": line_no,
                        "excerpt": safe_line,
                    })
                    if len(results) >= max_matches:
                        break

    return results
