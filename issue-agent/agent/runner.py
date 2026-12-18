import argparse
import json
import os
import re
import sys
from pathlib import Path
import httpx

from agent.clone_helper import ensure_local_repo
from agent.github import fetch_issue
from agent.proposal import build_triage_prompt, validate_proposed_diff
from agent.repo_context import search_repo

STOP_WORDS = {
    "the", "and", "for", "with", "that", "this", "from", "have", "has",
    "are", "was", "were", "but", "not", "into", "when", "what", "how",
    "why", "can", "could", "should", "would", "use", "using", "issue",
    "bug", "error", "add", "fix", "make", "lot", "sense", "right", "now",
}


def extract_search_terms(issue: dict, max_terms: int = 5) -> list[str]:
    title = str(issue.get("title", ""))
    body = str(issue.get("body", ""))
    combined = f"{title} {title} {body}"

    tokens = re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", combined)
    seen: list[str] = []
    for tok in tokens:
        low = tok.lower()
        if low in STOP_WORDS or low in seen:
            continue
        seen.append(low)
        if len(seen) >= max_terms:
            break
    return seen


def gather_repo_context(repo_root: Path, issue: dict, max_snippets: int = 15) -> list[dict]:
    terms = extract_search_terms(issue)
    snippets: list[dict] = []
    seen_keys: set[tuple[str, int]] = set()

    for term in terms:
        matches = search_repo(repo_root, term, max_matches=8)
        for m in matches:
            key = (m["path"], m["line"])
            if key in seen_keys:
                continue
            seen_keys.add(key)
            snippets.append(m)
            if len(snippets) >= max_snippets:
                return snippets

    return snippets


def call_openai_compatible_chat(system_prompt: str, user_prompt: str, api_key: str) -> str:
    base_url = os.getenv("LLM_BASE_URL", "[https://api.openai.com/v1](https://api.openai.com/v1)").rstrip("/")
    model = os.getenv("LLM_MODEL", "gpt-4o-mini")
    timeout_s = float(os.getenv("LLM_TIMEOUT_SECONDS", "120"))

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "temperature": 0.1,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }

    with httpx.Client(timeout=timeout_s) as client:
        resp = client.post(f"{base_url}/chat/completions", headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()

    choices = data.get("choices") or []
    if not choices:
        raise ValueError("LLM returned no choices")
    content = (choices[0].get("message") or {}).get("content", "")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("LLM returned empty response content")
    return content


def extract_unified_diff_block(llm_text: str) -> str | None:
    fence_match = re.search(r"```diff\s*\n(.*?)```", llm_text, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        return fence_match.group(1).strip()

    start = llm_text.find("--- ")
    if start != -1 and "+++ " in llm_text[start:] and "@@" in llm_text[start:]:
        return llm_text[start:].strip()

    return None


def split_output_and_diff(llm_text: str) -> tuple[str, str | None]:
    diff_block = extract_unified_diff_block(llm_text)
    if not diff_block:
        return llm_text.strip(), None

    fence_idx = llm_text.lower().find("```diff")
    if fence_idx != -1:
        prose = llm_text[:fence_idx].strip()
    else:
        marker_idx = llm_text.find("--- ")
        prose = llm_text[:marker_idx].strip() if marker_idx != -1 else llm_text.strip()

    prose = re.sub(r"(?im)^#+\s*Optional Patch\s*$", "", prose).strip()
    return prose, diff_block


def format_human_report(result: dict, show_diff: bool = False) -> str:
    prose, diff_block = split_output_and_diff(result.get("output", ""))
    repo_mode = "auto-cloned cache" if result.get("cloned_fallback") else "local repo"
    targets = ", ".join(result.get("validated_targets") or []) or "none"

    lines = [
        "=" * 72,
        f"ISSUE   : {result.get('issue_title', '')}",
        f"REPO    : {result.get('resolved_repo', '')} ({repo_mode})",
        f"GUARD   : {result.get('diff_status', '')}",
        f"TARGETS : {targets}",
        f"CONTEXT : {result.get('snippets_count', 0)} snippets | {result.get('injection_flags_count', 0)} injection flags",
        "=" * 72,
        "",
        prose or "(No structured summary returned.)",
    ]

    if diff_block and show_diff:
        lines.extend([
            "",
            "-" * 72,
            "OPTIONAL PATCH (READ-ONLY PREVIEW)",
            "-" * 72,
            diff_block,
        ])
    elif diff_block:
        lines.extend([
            "",
            "Optional Patch: included by model (re-run with --show-diff to view)",
        ])

    return "\n".join(lines)


def run_triage(
    issue_url: str,
    repo_root: Path | None = None,
    dry_run: bool = False,
    refresh_clone: bool = False,
) -> dict:
    repo_arg = str(repo_root) if repo_root is not None else None
    resolved_repo, cloned_fallback = ensure_local_repo(
        issue_url, repo_arg, refresh_clone=refresh_clone
    )
    if not resolved_repo.exists() or not resolved_repo.is_dir():
        raise NotADirectoryError(f"Repository directory does not exist: {resolved_repo}")

    issue = fetch_issue(issue_url)
    snippets = gather_repo_context(resolved_repo, issue)
    system_prompt, user_prompt, injection_flags = build_triage_prompt(issue, snippets)

    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    diff_status = "skipped (dry-run or no OPENAI_API_KEY)"
    validated_targets: list[str] = []
    llm_output = ""

    if dry_run or not api_key:
        llm_output = (
            "[DRY-RUN] No external LLM call made.\n"
            f"Issue: {issue.get('title', '')}\n"
            f"Snippets collected: {len(snippets)}\n"
            f"Injection flags detected: {len(injection_flags)}"
        )
    else:
        llm_output = call_openai_compatible_chat(system_prompt, user_prompt, api_key)
        diff_block = extract_unified_diff_block(llm_output)
        if diff_block:
            try:
                targets = validate_proposed_diff(resolved_repo, diff_block)
                validated_targets = [
                    str(p.relative_to(resolved_repo.resolve()).as_posix()) for p in targets
                ]
                diff_status = (
                    f"validated ({len(validated_targets)} target file(s), read-only preview only)"
                )
            except ValueError as exc:
                diff_status = f"rejected: {exc}"
        else:
            diff_status = "no unified diff block in response"

    return {
        "issue_title": issue.get("title", ""),
        "resolved_repo": str(resolved_repo),
        "cloned_fallback": cloned_fallback,
        "search_terms": extract_search_terms(issue),
        "snippets_count": len(snippets),
        "injection_flags_count": len(injection_flags),
        "diff_status": diff_status,
        "validated_targets": validated_targets,
        "output": llm_output,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only GitHub issue triage & diff proposal runner"
    )
    parser.add_argument(
        "issue_url",
        help="GitHub issue URL (https://github.com/<owner>/<repo>/issues/<num>)",
    )
    parser.add_argument(
        "--repo",
        default=None,
        help="Optional path to local target repository; auto-clones a shallow copy if missing",
    )
    parser.add_argument(
        "--refresh-clone",
        action="store_true",
        help="Delete and re-clone the cached fallback repo before triaging",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Skip LLM API call and preview context/guardrails",
    )
    parser.add_argument(
        "--show-diff",
        action="store_true",
        help="Include the unified diff preview in human-readable output",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print raw JSON result instead of the formatted report",
    )
    args = parser.parse_args(argv)

    repo_path = Path(args.repo) if args.repo else None

    try:
        result = run_triage(
            args.issue_url,
            repo_path,
            dry_run=args.dry_run,
            refresh_clone=args.refresh_clone,
        )
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(format_human_report(result, show_diff=args.show_diff))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())