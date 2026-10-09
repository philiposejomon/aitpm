"""OPT-IN real GitHub connector.

The mocked GitHub (mocks/github.py) is the default for the whole demo. This
module is only used when the user explicitly asks for `--real`, e.g.::

    /asktpm check-pr philiposejomon/aitpm 3 --real

Design notes
------------
* Standard library only (`urllib`) — no SDK, no extra dependency.
* Authentication: a fine-grained personal access token (PAT). Accepted via the
  ``GITHUB_TOKEN`` environment variable, or pasted in chat when the agent asks.
  The token is sent only in the ``Authorization`` header, kept in process
  memory for the session, and is NEVER logged, echoed, or returned by any API.
* Reads only: PR metadata, diff, check runs, reviews. Nothing is written.
* Merge-rule evaluation mirrors the mocked rule engine so real and mock
  output look the same: linked Jira key, checks green, required approvals,
  secrets scan of the diff.

Creating a token (documented in README.md as well):
  github.com → Settings → Developer settings → Personal access tokens →
  Fine-grained tokens → Generate new token, repository access: "Only select
  repositories", permissions: Contents (read), Pull requests (read),
  Checks (read).
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request

API = "https://api.github.com"
_API_VERSION = "2022-11-28"

# Heuristic secret patterns scanned across the PR diff. Production would use a
# dedicated scanner; this keeps the demo dependency-free.
_SECRET_PATTERNS = [
    re.compile(r"AKIA[0-9A-Z]{16}"),                       # AWS access key id
    re.compile(r"ghp_[A-Za-z0-9]{36,}"),                    # classic PAT
    re.compile(r"github_pat_[A-Za-z0-9_]{22,}"),            # fine-grained PAT
    re.compile(r"xox[bap]-.+"),                             # Slack token
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),      # private key
    re.compile(r"(?i)(api[_-]?key|secret)\s*[:=]\s*['\"][^'\"]{8,}['\"]"),
]

# Jira-style keys, e.g. PROJ-123, in the PR title/body.
_JIRA_KEY = re.compile(r"\b([A-Z][A-Z0-9]+-\d+)\b")

# Approvals required when branch protection can't be read (demo default).
_DEFAULT_REQUIRED_APPROVALS = 2


class GitHubError(Exception):
    """Raised for any GitHub API or network failure (message is user-safe)."""


def _request(token: str, method: str, path: str,
             accept: str = "application/vnd.github+json") -> str | dict:
    """Single authenticated request. The token only ever goes in the header."""
    req = urllib.request.Request(
        API + path,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": accept,
            "X-GitHub-Api-Version": _API_VERSION,
            "User-Agent": "virtual-tpm-demo",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise GitHubError("Token rejected (401). Check the PAT value and "
                              "that it hasn't expired.")
        if e.code == 404:
            raise GitHubError("Not found (404). Check owner/repo and the PR "
                              "number, and that the token can access the repo.")
        if e.code == 403:
            raise GitHubError("Forbidden (403) — usually a rate limit or a "
                              "missing token scope (needs Contents, Pull "
                              "requests, and Checks: read).")
        raise GitHubError(f"GitHub API error {e.code}.")
    except urllib.error.URLError as e:
        raise GitHubError(f"Network error reaching api.github.com: {e.reason}.")
    if accept == "application/vnd.github+json":
        return json.loads(raw)
    return raw


def _check_runs(token: str, owner: str, repo: str, sha: str) -> list[dict]:
    data = _request(token, "GET",
                   f"/repos/{owner}/{repo}/commits/{sha}/check-runs")
    return data.get("check_runs", [])


def _reviews(token: str, owner: str, repo: str, number: str) -> list[dict]:
    return _request(token, "GET",
                    f"/repos/{owner}/{repo}/pulls/{number}/reviews") or []


def _scan_diff_for_secrets(diff: str) -> list[str]:
    """Return human-readable findings for secret-like strings in added lines."""
    findings = []
    for i, line in enumerate(diff.splitlines(), start=1):
        if not line.startswith("+") or line.startswith("+++"):
            continue
        for pattern in _SECRET_PATTERNS:
            if pattern.search(line):
                findings.append(f"line {i}: possible secret "
                                f"({pattern.pattern[:24]}…)")
                break
    return findings


def _evaluate_rules(pr: dict, diff: str, check_runs: list[dict],
                    reviews: list[dict]) -> list[dict]:
    rules = []

    jira_key = _JIRA_KEY.search(f"{pr.get('title', '')} {pr.get('body', '') or ''}")
    rules.append({
        "rule": "linked-jira", "label": "Linked Jira ticket",
        "passed": bool(jira_key),
        "detail": f"Found {jira_key.group(1)}" if jira_key
                  else "No Jira-style key (e.g. PROJ-123) in title/body",
    })

    failing = [c["name"] for c in check_runs
               if c.get("status") == "completed"
               and c.get("conclusion") not in ("success", "skipped", "neutral")]
    pending = [c["name"] for c in check_runs if c.get("status") != "completed"]
    if failing:
        detail = f"Failing: {', '.join(failing)}"
    elif pending:
        detail = f"Still running: {', '.join(pending)}"
    else:
        detail = f"{len(check_runs)} check runs green" if check_runs else \
                 "No check runs reported"
    rules.append({
        "rule": "checks-green", "label": "All required checks green",
        "passed": not failing and not pending and bool(check_runs),
        "detail": detail,
    })

    approvers = {r["user"]["login"] for r in reviews
                 if r.get("state") == "CHANGES_REQUESTED"}
    approved_by = {r["user"]["login"] for r in reviews
                   if r.get("state") == "APPROVED"} - approvers
    need = _DEFAULT_REQUIRED_APPROVALS
    rules.append({
        "rule": "approvals", "label": "Required approvals met",
        "passed": len(approved_by) >= need and not approvers,
        "detail": f"{len(approved_by)}/{need} approvals"
                  + (f" ({', '.join(sorted(approved_by))})" if approved_by else "")
                  + (" — changes requested, blocking" if approvers else ""),
    })

    secrets = _scan_diff_for_secrets(diff)
    rules.append({
        "rule": "secrets-clean", "label": "Secrets scan clean",
        "passed": not secrets,
        "detail": "No secrets detected in diff" if not secrets
                  else f"{len(secrets)} finding(s): {'; '.join(secrets[:3])}",
    })
    return rules


def check_pr_full(token: str, repo: str, number: str) -> dict:
    """Fetch a real PR and evaluate merge rules.

    Returns {"pr": {...}, "rules": [...]}. Raises GitHubError on any failure.
    The token is used for auth only and never appears in the return value.
    """
    if "/" not in repo:
        raise GitHubError("Repo must look like `owner/repo`.")
    owner, name = repo.split("/", 1)
    number = str(number).lstrip("#")

    pr = _request(token, "GET", f"/repos/{owner}/{name}/pulls/{number}")
    diff = _request(token, "GET", f"/repos/{owner}/{name}/pulls/{number}",
                    accept="application/vnd.github.diff")
    check_runs = _check_runs(token, owner, name, pr["head"]["sha"])
    reviews = _reviews(token, owner, name, number)

    rules = _evaluate_rules(pr, diff, check_runs, reviews)
    return {
        "pr": {
            "number": pr["number"],
            "title": pr["title"],
            "author": pr["user"]["login"],
            "base": pr["base"]["ref"],
            "head": pr["head"]["ref"],
            "state": pr["state"],
            "url": pr["html_url"],
        },
        "rules": rules,
    }
