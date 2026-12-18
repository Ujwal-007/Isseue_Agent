# 🤖 Issue Triage Agent

**A security-minded, read-only Python agent that reads a GitHub issue, finds related code in a local copy of the repository, asks an LLM for a triage summary and a suggested fix, and checks the proposed patch before showing it to me, with a CLI and a Streamlit dashboard.**

![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![Mode](https://img.shields.io/badge/mode-read--only-brightgreen)
![Tests](https://img.shields.io/badge/tests-49%2B%20passing-brightgreen)
![LLM](https://img.shields.io/badge/LLM-Ollama%20%7C%20OpenAI--compatible-informational)
![Interface](https://img.shields.io/badge/interface-CLI%20%7C%20Streamlit-orange)
![Status](https://img.shields.io/badge/status-portfolio%20project-lightgrey)

> **Demo:** _(add your 45-second GIF or video link here)_
> `![demo](docs/demo.gif)`

## Screenshots

### 1. Test suite passing

![pytest output showing all tests passing](https://github.com/user-attachments/assets/PASTE_ID_1)

_`python -m pytest -v` on Python 3.13 (Windows). Every test runs against temporary directories and mocks, so no network, API key or real repository is needed._

### 2. The Streamlit dashboard

![Streamlit dashboard showing the triage report](https://github.com/user-attachments/assets/PASTE_ID_2)

_`Agent_home.py`: telemetry strip, shallow-clone cache controls, and Report, Patch and JSON tabs for one triage run._

### 3. A dry run from the CLI

![CLI dry run on a real GitHub issue](https://github.com/user-attachments/assets/PASTE_ID_3)

_A real dry run against [pallets/click issue #3933](https://github.com/pallets/click/issues/3933): the issue is fetched and the repository searched, but no LLM call is made._

---
## Table of contents

1. [The problem](#1-the-problem)
2. [What it does](#2-what-it-does)
3. [Architecture](#3-architecture)
4. [Module reference](#4-module-reference)
5. [Security model](#5-security-model)
6. [Quick start](#6-quick-start)
7. [Using it](#7-using-it)
8. [Configuration](#8-configuration)
9. [Testing](#9-testing)
10. [Design decisions](#10-design-decisions)
11. [Known limitations](#11-known-limitations)
12. [From prototype to production](#12-from-prototype-to-production)
13. [Roadmap](#13-roadmap)
14. [Project structure](#14-project-structure)
15. [Lessons learned](#15-lessons-learned)
16. [License and author](#16-license-and-author)

---

## 1. The problem

Triaging a GitHub issue means reading it, finding the code it is about, and working out a likely fix. An LLM can speed that up, but handing it an issue and a repository raises real questions:

- What stops instructions hidden in an issue (or in the code) from steering the model?
- What stops the tool from sending my secrets, such as `.env` files and API keys, to an LLM provider?
- How do I know a suggested patch isn't aimed at a file it should never touch?
- Can the tool change anything at all?

This project is a small, complete answer to those questions. It is intentionally modest in features and deliberate in how it is secured: its design goal was not "make the model clever" but **"make the tool safe to point at a repository I don't fully trust."**

## 2. What it does

- Reads a GitHub issue (title and body) through the GitHub API and searches a **local clone or shallow-clone cache** of the repository for related code.
- Builds a prompt that keeps issue text and code snippets **labelled as untrusted data**, separate from instructions.
- Asks an LLM, either **local (Ollama)** or any **OpenAI-compatible API**, for a triage summary and, when possible, a unified diff.
- **Validates the diff's target paths** against a safety policy before calling it validated.
- Presents the result as **JSON in the CLI** or in a **Streamlit dashboard** with telemetry, Report, Patch and JSON tabs.
- **Never modifies the repository and never writes back to GitHub.** The diff is a suggestion for a human to review.
- Ships with **49+ automated tests**, including attack tests that deliberately try to break the guardrails.

## 3. Architecture

### 3.1 Processing flow

```mermaid
flowchart TB
    start(["<b>Input</b><br/>GitHub issue URL<br/>+ local clone or shallow-clone cache"]):::io
    parse["<b>Parse URL strictly</b><br/>https only · github.com · /issues/N"]:::guard
    valid{"Valid issue URL?"}:::decision
    err_url["<b>Rejected</b><br/>not a GitHub issue URL"]:::error
    fetch["<b>Fetch issue</b><br/>fixed api.github.com host<br/>title + body"]:::step
    fetched{"Fetched,<br/>not a PR?"}:::decision
    err_fetch["<b>Error</b><br/>404 · rate limit · network · PR"]:::error
    terms["<b>Pick search terms</b><br/>up to 5 keywords"]:::step
    search["<b>Search the repository</b><br/>skip symlinks + secret files<br/>redact tokens · max 15 snippets"]:::guard
    sanitize["<b>Sanitize and wrap untrusted text</b><br/>strip control chars · flag injection phrases<br/>drop odd paths · random-token delimiters"]:::guard
    dry{"Dry run or<br/>no API key?"}:::decision
    dryout["<b>Dry-run summary</b><br/>no LLM call is made"]:::result
    llm["<b>Ask the LLM</b><br/>Ollama or OpenAI-compatible API"]:::step
    hasdiff{"Diff block<br/>in response?"}:::decision
    nodiff["<b>no diff block</b><br/>triage text still shown"]:::result
    validate["<b>Validate diff target paths</b><br/>inside repo root · off the deny list"]:::guard
    allowed{"All paths<br/>allowed?"}:::decision
    rejected["<b>rejected: reason</b><br/>triage text still shown"]:::error
    ok["<b>validated</b><br/>read-only preview · never applied"]:::result
    report(["<b>Report for human review</b><br/>CLI JSON · Streamlit tabs"]):::io

    start --> parse --> valid
    valid -- yes --> fetch
    valid -- no --> err_url
    fetch --> fetched
    fetched -- yes --> terms
    fetched -- no --> err_fetch
    terms --> search --> sanitize --> dry
    dry -- yes --> dryout --> report
    dry -- no --> llm --> hasdiff
    hasdiff -- no --> nodiff --> report
    hasdiff -- yes --> validate --> allowed
    allowed -- no --> rejected --> report
    allowed -- yes --> ok --> report

    classDef io fill:#DBEAFE,stroke:#2563EB,stroke-width:2px,color:#0F172A
    classDef step fill:#F1F5F9,stroke:#64748B,stroke-width:2px,color:#0F172A
    classDef guard fill:#DCFCE7,stroke:#16A34A,stroke-width:2px,color:#0F172A
    classDef decision fill:#FEF3C7,stroke:#D97706,stroke-width:2px,color:#0F172A
    classDef result fill:#EDE9FE,stroke:#7C3AED,stroke-width:2px,color:#0F172A
    classDef error fill:#FEE2E2,stroke:#DC2626,stroke-width:2px,color:#0F172A
```

🟦 input / report &nbsp;·&nbsp; ⬜ processing step &nbsp;·&nbsp; 🟩 security guardrail &nbsp;·&nbsp; 🟨 decision &nbsp;·&nbsp; 🟪 result status &nbsp;·&nbsp; 🟥 error / rejected

_Steps that touch untrusted input are security guardrails (green). Whatever happens, a result or a clear error reaches the human. Nothing is written to the repository or to GitHub._

### 3.2 Three kinds of untrusted input

| Input | Where it comes from | How it is handled |
|---|---|---|
| **Issue text** | The GitHub API | Control characters stripped, fake delimiter tags removed, injection-like phrases flagged, text truncated, then wrapped in delimiters carrying a random per-request token |
| **Repository contents** | A local clone or shallow-clone cache | Symlinks and known secret files skipped, known token formats redacted, suspicious file paths dropped, strict size and scan caps |
| **Model output** | The LLM | Only a fenced `diff` block is extracted, every target path is validated, and the result is never applied |

### 3.3 Run modes

| | Option A | Option B |
|---|---|---|
| **Interface** | CLI: `python -m agent.runner` prints a JSON report | Streamlit: `Agent_home.py` shows telemetry, Report, Patch and JSON tabs |
| **Repository source** | A local clone you point to with `--repo` | A shallow-clone cache (with a refresh option); a local clone path can also be supplied to compare |
| **LLM** | Local model through Ollama: no code leaves the machine | Any OpenAI-compatible API: issue text and matched code lines are sent to that provider |
| **No LLM at all** | `--dry-run`: fetches the issue and searches the repo, but makes no LLM call | Dry-run toggle in the dashboard |

Both interfaces run the **same `run_triage()` code path**, so the guardrails apply identically.

### 3.4 Report model

Every run produces one report object:

```json
{
  "issue_title": "string",
  "search_terms": ["up to 5 keywords"],
  "snippets_count": 15,
  "injection_flags_count": 0,
  "diff_status": "see values below",
  "validated_targets": ["repo-relative paths that passed validation"],
  "output": "the model's response, or the dry-run summary"
}
```

| `diff_status` value | Meaning |
|---|---|
| `skipped (dry-run or no OPENAI_API_KEY)` | No LLM call was made |
| `validated (N target file(s), read-only preview only)` | The diff's paths passed the policy. **This does not mean the patch applies or is correct** |
| `rejected: <reason>` | A path failed validation; the triage text is still returned |
| `no unified diff block in response` | The model did not return a fenced `diff` block |

`injection_flags_count` counts injection-like phrases and suspicious file paths. It is a signal for the reviewer, not a block.

## 4. Module reference

| Module | Responsibility | Key functions | Security role |
|---|---|---|---|
| `agent/github.py` | URL parsing and GitHub API access | `parse_issue_url`, `fetch_issue` | Strict URL regex, fixed API host, rejects pull requests |
| `agent/repo_context.py` | Searching the repository | `resolve_repo_path`, `read_text_file_safely`, `search_repo` | Skips symlinks and secret files, redacts tokens, bounds the walk |
| `agent/proposal.py` | Prompt building and patch checks | `sanitize_untrusted_text`, `build_triage_prompt`, `extract_diff_target_paths`, `validate_proposed_diff` | Sanitizing, random delimiters, path deny list |
| `agent/runner.py` | Orchestration and CLI | `extract_search_terms`, `gather_repo_context`, `call_openai_compatible_chat`, `extract_unified_diff_block`, `run_triage`, `main` | Catches rejected diffs instead of crashing |
| `Agent_home.py` | Streamlit dashboard | wraps `run_triage()` | Same guardrails as the CLI |

### CLI reference

```text
python -m agent.runner ISSUE_URL --repo PATH [--dry-run]
```

| Argument | Required | Meaning |
|---|---|---|
| `ISSUE_URL` | yes | A GitHub issue URL |
| `--repo PATH` | yes | Path to a **local clone** of that repository (treated as read-only) |
| `--dry-run` | no | Skip the LLM call; still fetches the issue and searches the repo so you can inspect what would be sent |

`python -m agent.github ISSUE_URL` fetches and prints just the issue. Exit codes: `0` on success, `1` on any error (message on stderr), `2` for bad usage of `agent.github`.

## 5. Security model

### 5.1 Threats considered

| Threat | Mitigation | Verified by |
|---|---|---|
| **SSRF or host confusion** via a crafted URL | Strict `fullmatch` regex; API host is hard-coded; look-alike hosts (`github.com.evil.com`), `http` and non-issue paths rejected | `test_rejects_other_host`, `test_rejects_http`, `test_rejects_subdomain_spoof`, `test_rejects_pr_url_path` |
| **Token sent to the wrong host** | `GITHUB_TOKEN` is only attached to requests to the fixed `api.github.com` URL | Code review |
| **Path traversal** (`../`, absolute paths) | Every path is resolved and must stay inside the repo root | `test_resolve_repo_path_rejects_parent_traversal`, `test_validate_proposed_diff_rejects_traversal_and_env` |
| **Symlinks pointing outside the repo** | Symlinks are skipped, and every file is re-resolved and must stay inside the root (this also catches Windows junctions) | `test_resolve_repo_path_rejects_symlink_escape`, `test_search_repo_does_not_follow_symlink_out_of_repo` |
| **Secret files sent to the LLM provider** | `.env*`, `*.pem`, `*.key`, SSH keys (prefix match), `.npmrc`, `.pypirc`, `.netrc`, cloud credential files and similar are never read | `test_search_repo_skips_secret_files`, `test_search_repo_skips_more_secret_files` |
| **Tokens hard-coded in ordinary source files** | Known token shapes (GitHub, OpenAI-style, Stripe-style, AWS, Slack, private-key headers) and quoted `password`/`secret`/`token`/`api_key` assignments are redacted, **before** truncation | `test_excerpts_redact_hardcoded_secrets`, `test_more_token_shapes_are_redacted`, `test_redaction_happens_before_truncation`, `test_normal_code_is_not_mangled_by_redaction` |
| **Prompt injection through the issue** | Control characters stripped; injection-like phrases flagged; text wrapped in delimiters and labelled "data, not instructions" | `test_sanitize_detects_prompt_injection_and_strips_control_chars`, `test_build_triage_prompt_isolates_untrusted_blocks` |
| **Delimiter breakout** (an issue body that "closes" the data block and writes its own instructions) | Delimiters carry a **random per-request token** an attacker cannot guess, and fake delimiter tags in input are removed | `test_issue_body_cannot_close_the_untrusted_tag`, `test_repo_snippet_cannot_close_the_untrusted_context_tag` |
| **Prompt injection through file names** | Snippets whose path contains control characters or Unicode line separators, or is over 300 characters, are **dropped and flagged** | `test_suspicious_paths_are_dropped_and_flagged`, `test_file_path_cannot_inject_new_prompt_lines` |
| **Model proposes a dangerous patch target** | Every `+++` path must be inside the repo and off the deny list (`.git`, `.github`, `.env*`, virtualenvs, key and credential files, secret extensions), checked on every path component, case-insensitively | `test_diff_validator_blocks_nested_secrets_and_ci_files` |
| **One rejected diff losing the whole result** | Rejections are caught and reported as `rejected: <reason>`; the triage text is still returned | `test_rejected_diff_is_reported_not_fatal` |
| **Runaway or hostile repositories** | Ignored directories pruned during the walk; per-file size cap; binary files skipped; scan cap of 20,000 files | `test_read_text_file_safely_skips_binary`, `test_read_text_file_safely_enforces_size_limit`, `test_scan_cap_stops_runaway_walks` |
| **Accidental writes to the target repo** | No write code path exists; a test checks the file is unchanged after a run | `test_run_triage_dry_run_flags_injection_and_stays_read_only` |

### 5.2 What the guardrails do and don't mean

- **The injection patterns are a signal, not a defense.** They are easy to bypass by paraphrasing or switching language, and a flag does not stop the request. The protections that actually hold are structural: the tool is read-only, untrusted text is delimited and labelled, paths are validated, and **a human reviews the output**.
- **"validated" means the paths are safe.** It does **not** mean the patch applies or is correct.
- **Redaction is pattern-based.** It only recognises token shapes it knows about. The stronger control is not reading known secret files at all.

### 5.3 What this does **not** protect against, and what leaves your machine

See [Known limitations](#11-known-limitations). In particular, with a hosted model the **issue text and the matched code lines** are sent to the provider configured in `LLM_BASE_URL`. Code lines can contain business logic. Secret files are skipped and common token formats are redacted, but treat everything else as shared. Use a local model if that matters.

> **Do not run this on a repository you don't trust from a machine that holds real credentials.** A malicious repository is exactly the input the guardrails are designed for, but guardrails are not proof.

## 6. Quick start

### Prerequisites

- Python **3.10+** (developed and tested on 3.13)
- `git`, to clone or shallow-cache a repository to analyse
- _Optional:_ [Ollama](https://ollama.com) for free local inference (for example `qwen2.5-coder:7b`), or an OpenAI-compatible API key

### Install

```bash
git clone https://github.com/Ujwal-007/issue-agent.git
cd issue-agent

python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
source .venv/bin/activate

python -m pip install --upgrade pip
pip install -r requirements.txt
```

### Run the tests

Prefer `python -m pytest` (on Windows, after moving or renaming a project folder, stale `.venv` script launchers can break plain `pytest`):

```powershell
python -m pytest -q
```

### Launch the dashboard

```powershell
python -m streamlit run Agent_home.py
```

### Try the CLI without any API key (dry run)

Clone a repository to analyse. Keep it **outside** this project folder:

```powershell
git clone https://github.com/pallets/click.git C:\path\to\target-repo
```

Then run the agent against a real issue from that repository:

```powershell
python -m agent.runner "https://github.com/pallets/click/issues/3933" --repo "C:\path\to\target-repo" --dry-run
```

> **PowerShell note:** put the URL in quotes and replace the example values with real ones. `<` and `>` are reserved in PowerShell, so never paste placeholders such as `<issue-url>` literally.

### Run it with an LLM

```powershell
$env:OPENAI_API_KEY = "your-key"
$env:LLM_MODEL = "gpt-4o-mini"   # optional
python -m agent.runner "https://github.com/OWNER/REPO/issues/NUMBER" --repo "C:\path\to\target-repo"
```

If no API key is set, the agent automatically falls back to the dry-run behaviour.

## 7. Using it

### 7.1 The Streamlit dashboard

`Agent_home.py` wraps the same `run_triage()` function as the CLI. You can toggle **Dry run**, **Refresh cache** and **Open patch tab when available**, or supply a **Local clone path** to compare against the shallow-clone cache. Results appear in a telemetry strip plus Report, Patch and JSON tabs.

### 7.2 Using a local model (free)

The agent speaks the OpenAI-compatible chat API, so it works with a local server such as [Ollama](https://ollama.com), which exposes that API under `/v1`.

```powershell
# Optional: warm up the model before a demo so cold-start loading doesn't slow the first run
ollama run qwen2.5-coder:7b "ping" --keepalive 15m
ollama ps

$env:LLM_BASE_URL   = "http://localhost:11434/v1"
$env:LLM_MODEL      = "qwen2.5-coder:7b"
$env:OPENAI_API_KEY = "dummy"    # required to leave dry-run mode; ignored locally
python -m agent.runner "https://github.com/OWNER/REPO/issues/NUMBER" --repo "C:\path\to\target-repo"
```

- The LLM request **timeout is 30 seconds** and is currently hard-coded. Larger local models may need longer (see [Roadmap](#13-roadmap)).
- Small local models follow diff formatting less reliably than large hosted ones, so expect more `no unified diff block in response` results.
- With a local model, **no code leaves your machine**.

### 7.3 Example: a real dry run

Output from a real run against [pallets/click issue #3933](https://github.com/pallets/click/issues/3933):

```json
{
  "issue_title": "Allow configuring how wide the options column is",
  "search_terms": ["allow", "configuring", "wide", "options", "column"],
  "snippets_count": 15,
  "injection_flags_count": 0,
  "diff_status": "skipped (dry-run or no OPENAI_API_KEY)",
  "validated_targets": [],
  "output": "[DRY-RUN] No external LLM call made.\nIssue: Allow configuring how wide the options column is\nSnippets collected: 15\nInjection flags detected: 0"
}
```

### 7.4 Example: a run with an LLM

_(Paste your own real output here after running it once with a model. An invented example would mislead readers.)_

```json
{
  "...": "paste real output"
}
```

### 7.5 Things to try

| Scenario | Expected behaviour |
|---|---|
| Dry run on a real issue | JSON report with title, search terms and snippet count; no LLM call |
| A URL that points to a pull request, not an issue | Rejected with a clear error |
| A `http://` or look-alike host URL | Rejected before any network request |
| A repo containing a `.env` file with the search word in it | The file never appears in the snippets |
| A model response proposing `.github/workflows/ci.yml` | `diff_status: rejected: ...`; the triage text is still shown |

## 8. Configuration

| Variable | Default | Purpose |
|---|---|---|
| `OPENAI_API_KEY` | _(unset)_ | Key for the LLM endpoint (use a dummy value for local Ollama). If empty, the agent runs in dry-run mode |
| `LLM_BASE_URL` | `https://api.openai.com/v1` | Base URL of any OpenAI-compatible API |
| `LLM_MODEL` | `gpt-4o-mini` | Model name sent in the request |
| `GITHUB_TOKEN` | _(unset)_ | Optional **read-only** token. Raises the GitHub API rate limit and allows private repos you have access to. Only ever sent to `api.github.com` |

### Built-in limits

| Limit | Value | Where |
|---|---|---|
| Issue body fetched | 10,000 characters | `github.py` |
| Title / body sent to the LLM | 500 / 8,000 characters | `proposal.py` |
| Code excerpt per snippet | 240 characters stored, 600 max in prompt | `repo_context.py`, `proposal.py` |
| Search terms | 5 | `runner.py` |
| Matches per term / total snippets | 8 / 15 | `runner.py` |
| File size searched | 200,000 bytes | `repo_context.py` |
| Files scanned per search | 20,000 | `repo_context.py` |
| File path length in a snippet | 300 characters | `proposal.py` |
| GitHub request timeout | 10 s | `github.py` |
| LLM request timeout | 30 s | `runner.py` |

## 9. Testing

```powershell
python -m pytest -v
```

The suite has **49+ tests** across five files and uses only temporary directories and mocks. No network or API key is needed.

| File | Covers |
|---|---|
| `tests/test_github.py` | URL parsing and spoofing, pull-request rejection, 404 and rate-limit messages |
| `tests/test_repo_context.py` | Path resolution, traversal, binary and size limits, search ignores |
| `tests/test_proposal.py` | Sanitizing, prompt isolation, diff path validation |
| `tests/test_runner.py` | Search-term extraction, diff extraction, read-only dry run |
| `tests/test_audit_findings.py` | **Attack tests**: symlink escape, secret files, token redaction, delimiter breakout, filename injection, nested deny-list paths, rejected-diff handling |

> On Windows the symlink tests are skipped unless symlink creation is allowed. Turn on **Settings → For developers → Developer Mode** to run them.

### How the attack tests were developed

After the first version worked, I reviewed it as an attacker would, wrote tests asserting the **safe** behaviour, and watched them **fail**. Each failure was a real bug, and each went green only after the fix. See [Lessons learned](#15-lessons-learned).

## 10. Design decisions

| Decision | Why |
|---|---|
| **Read-only by construction** | There is no code path that writes to the repository or to GitHub, so the worst a bad model response can do is show me a bad suggestion |
| **Local-first** | With Ollama, nothing leaves the machine, and there is no paid API key to manage |
| **One `run_triage()` for CLI and dashboard** | The Streamlit UI can't drift from the guardrails the tests cover |
| **Strict URL regex and a fixed API host** | User input never chooses the host, which removes SSRF and token-leak routes |
| **Random per-request delimiter token plus tag stripping** | A fixed delimiter can be closed by text inside the issue; a token an attacker can't guess can't |
| **Skip secret files instead of relying on redaction** | Redaction only knows token shapes. Not reading the file is the stronger control. Redaction is the second layer for ordinary source files |
| **Redact before truncating** | Truncating first can cut a token in half, so its prefix no longer matches the pattern and leaks |
| **Drop (not clean) suspicious file paths** | A real path never contains control characters, so one that does is an attack signal. Cleaning it would hide that |
| **Deny list checked on every path component** | `startswith` only protects the repo root; `config/.env` would slip through |
| **`os.walk` with pruning instead of `rglob`** | Ignored folders are never entered, and the ignore check only sees names inside the repo (not the folders above it) |
| **A rejected diff is reported, not raised** | One bad suggestion shouldn't throw away the rest of the triage |
| **Injection patterns flag but don't block** | They are heuristics. Claiming they stop injection would be wrong; the structural controls do that work |
| **Simple substring search first** | Easy to explain and test. Its weaknesses are documented, and measuring them comes before replacing it |
| **A single HTTP dependency (`httpx`)** | An unused `urllib` fallback was dead code, and dead code near security checks is a liability |

## 11. Known limitations

This is a portfolio project, not a production system. Honest gaps:

1. **Retrieval is simple keyword matching.** It is a case-insensitive substring search with no stemming and no ranking. Generic words match a lot of irrelevant lines. In one reproduction on [pallets/click #3933](https://github.com/pallets/click/issues/3933), 9 of the 15 snippets came from `CHANGES.md`, and only 2 came from `src/click/formatting.py`, the file that actually contains the relevant code. Words like "wide" also never match `width`. Suggestion quality therefore varies a lot by issue.
2. **Each snippet is a single matching line** (up to 240 characters) with no surrounding code, so a model often lacks the context to write a correct diff.
3. **Diffs are not verified.** I check the target paths, not whether the hunks apply or whether the change is correct. Suggestions can be wrong, and a plausible-looking patch can still be harmful, so always review them.
4. **Only `+++` paths are checked.** Rename headers and the `---` side are ignored, which is acceptable only because nothing is ever applied.
5. **Invisible Unicode is not stripped** (zero-width and bidirectional-override characters in issue text). Stripping some of them would break emoji and non-Latin scripts, so this needs care.
6. **Prompt injection is mitigated, not solved.** The defences that hold are structural (read-only, delimited data, path validation, human review). The phrase patterns are only a signal.
7. **No retries, backoff, streaming or cost tracking.** The LLM timeout is fixed at 30 seconds.
8. **One issue per run, GitHub.com only, no pull requests.**
9. **The GitHub API's unauthenticated rate limit is low.** Set a read-only `GITHUB_TOKEN` for regular use.
10. **No measured success rate.** I haven't benchmarked how often the suggestions are correct, and I don't claim any figure.

## 12. From prototype to production

What I would change before relying on this for real work:

| Area | Prototype | Production |
|---|---|---|
| Retrieval | Substring search, one line per hit | Ranked retrieval (BM25 plus embeddings) with ±N lines of context, source directories preferred over changelogs |
| Patch checking | Target paths only | `git apply --check` in a throwaway copy, then run the project's tests |
| Isolation | Runs on my machine | Run inside a container or VM with no credentials and no network except the LLM endpoint |
| LLM calls | One request, fixed 30 s timeout | Configurable timeouts, retries with backoff, cost and token tracking, structured outputs |
| Secrets | Environment variables | A secret manager |
| Observability | None | Structured logs (never logging repository content), request IDs |
| Evaluation | None | A benchmark: for closed issues with known fixes, check whether retrieved files include the files the real fix changed |
| Review | Human reads the report | A required approval step before any patch is applied |
| Delivery | Run by hand | CI running the tests, a container image |

## 13. Roadmap

- [ ] Rank snippets by how many distinct search terms they contain, prefer source directories, and penalise changelogs and docs
- [ ] Include ±15 lines of context around each match
- [ ] Verify diffs with `git apply --check` on a throwaway copy, and report whether they apply
- [ ] Measure retrieval honestly: for closed issues with known fix PRs, check whether the retrieved files include the files the real fix changed
- [ ] Configurable LLM timeout, retries and backoff
- [ ] Hybrid retrieval (keywords plus embeddings) to bridge vocabulary gaps such as "wide" and `width`
- [ ] Optional `--json-only` and `--output` flags
- [ ] CI workflow running the test suite

## 14. Project structure

```text
issue-agent/
├── Agent_home.py          # Streamlit dashboard (telemetry, Report, Patch, JSON)
├── agent/
│   ├── __init__.py
│   ├── github.py          # strict URL parsing, GitHub API fetch
│   ├── repo_context.py    # guarded repo search, secret-file skipping, redaction
│   ├── proposal.py        # sanitizing, prompt building, diff path validation
│   └── runner.py          # search terms, LLM call, orchestration, CLI
├── tests/
│   ├── test_github.py
│   ├── test_repo_context.py
│   ├── test_proposal.py
│   ├── test_runner.py
│   └── test_audit_findings.py
├── images/                # screenshots used in this README
│   ├── 01-tests-passing.png
│   ├── 02-dashboard-report.png
│   └── 03-cli-dry-run.png
├── requirements.txt       # httpx, pytest, streamlit, etc.
├── .gitignore
└── README.md
```

## 15. Lessons learned

I built the first version with AI assistance. I then reviewed it line by line, wrote attack tests to find weaknesses, fixed what they exposed, and documented what remains. All 22 of my original tests passed while the issues below existed, because none of them tried to break anything.

Real issues found while reviewing, each now covered by a test:

- **Never follow symlinks out of the repository.** A malicious repo could expose `~/.ssh/id_rsa` through a symlink. Every file is now re-resolved against the root, which also covers Windows junctions.
- **Skip secret files; don't just redact them.** `.env` files and keys were being searched, and their lines would have gone to the LLM provider.
- **Redact before you truncate.** A token cut in half no longer matches the pattern, and its prefix leaks.
- **Don't check ignore rules against absolute paths.** A repo stored under a folder named `build` or `venv` returned zero results. Prune during the walk using only names inside the repo.
- **A fixed delimiter can be closed from inside the data.** Injected text could escape the "untrusted" block. A random per-request token plus tag stripping fixes it.
- **A root-only deny list protects very little.** `config/.env` and `.github/workflows/*` passed validation until every path component was checked.
- **Don't let one rejected diff discard the whole result.** The run crashed and lost the triage text; rejections are now reported as `rejected: <reason>`.
- **File names are untrusted input too.** A file named with a newline could inject its own line into the prompt. Such snippets are now dropped and flagged.
- **Delete dead code near security checks.** An unused `urllib` fallback could never run.

The common thread: **guardrails need attack tests.**

## 16. License and author

**License:** [MIT](LICENSE)

**Author:** Ujwal Puri  
Final-year B.Sc. CSIT student, Kathmandu, Nepal  
🔗 LinkedIn: [ujwal-puri](https://www.linkedin.com/in/ujwal-puri-96b2942a8/) · 🐙 GitHub: [Ujwal-007](https://github.com/Ujwal-007)

> Built as a learning and portfolio project on using LLMs for developer tooling safely. Feedback and issues are welcome.
