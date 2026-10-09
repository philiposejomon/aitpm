"""Mock GitHub connector — PR diffs, checks, merge-rule evaluation, comments."""

_PRS = {
    "4821": {
        "number": "4821",
        "title": "Rotate firmware signing keys ahead of Q4 release",
        "author": "priya",
        "base": "main",
        "head": "feature/signing-key-rotation",
        "jira": "PROJ-123",
        "files": [
            {"path": "signing/keys.py", "added": 124, "removed": 30},
            {"path": "config/release.yaml", "added": 8, "removed": 2},
            {"path": "tests/test_signing.py", "added": 60, "removed": 0},
        ],
        "diff_excerpt": (
            "- OLD_SIGNING_KEY = os.environ['SIGNING_KEY_V1']\n"
            "+ NEW_SIGNING_KEY = os.environ['SIGNING_KEY_V2']\n"
            "+ # dual-sign during cutover window, remove V1 after Oct 14"
        ),
        "checks": [
            {"name": "ci/build", "status": "success"},
            {"name": "ci/unit-tests", "status": "success"},
            {"name": "security/secrets-scan", "status": "success"},
            {"name": "ci/integration", "status": "failure",
             "detail": "flaky — failed twice, passed on retry in #4819"},
        ],
        "approvals": ["marcus"],          # need 2
        "required_approvals": 2,
    },
    "4819": {
        "number": "4819",
        "title": "Bump telemetry SDK to 4.2.1",
        "author": "jo",
        "base": "main",
        "head": "chore/telemetry-4.2.1",
        "jira": "PROJ-118",
        "files": [{"path": "telemetry/requirements.txt", "added": 1, "removed": 1}],
        "diff_excerpt": "- telemetry-sdk==4.2.0\n+ telemetry-sdk==4.2.1",
        "checks": [
            {"name": "ci/build", "status": "success"},
            {"name": "ci/unit-tests", "status": "success"},
            {"name": "security/secrets-scan", "status": "success"},
            {"name": "ci/integration", "status": "success"},
        ],
        "approvals": ["marcus", "priya"],
        "required_approvals": 2,
    },
}

# Merge rules every PR must satisfy (mirrors the production rule engine).
RULES = [
    ("linked-jira", "Linked Jira ticket"),
    ("checks-green", "All required checks green"),
    ("approvals", "Required approvals met"),
    ("secrets-clean", "Secrets scan clean"),
]


def get_pr(number: str) -> dict | None:
    return _PRS.get(number.lstrip("#"))


def evaluate_merge_rules(pr: dict) -> list[dict]:
    """Evaluate the merge-rule checklist against a PR. Returns per-rule results."""
    results = []
    results.append({"rule": "linked-jira", "label": "Linked Jira ticket",
                    "passed": bool(pr.get("jira")),
                    "detail": f"Linked to {pr['jira']}" if pr.get("jira") else "No Jira link found"})
    failed = [c["name"] for c in pr["checks"] if c["status"] != "success"]
    results.append({"rule": "checks-green", "label": "All required checks green",
                    "passed": not failed,
                    "detail": "All checks green" if not failed
                    else f"Failing: {', '.join(failed)}"})
    need = pr["required_approvals"]
    have = len(pr["approvals"])
    results.append({"rule": "approvals", "label": "Required approvals met",
                    "passed": have >= need,
                    "detail": f"{have}/{need} approvals ({', '.join(pr['approvals']) or 'none'})"})
    secrets_ok = all(c["status"] == "success"
                     for c in pr["checks"] if "secrets" in c["name"])
    results.append({"rule": "secrets-clean", "label": "Secrets scan clean",
                    "passed": secrets_ok,
                    "detail": "No secrets detected in diff" if secrets_ok else "Secrets scan failing"})
    return results


def post_comment(number: str, text: str) -> dict:
    pr = get_pr(number)
    return {"pr": pr["number"], "commented": True,
            "preview": text[:120] + ("…" if len(text) > 120 else "")}
