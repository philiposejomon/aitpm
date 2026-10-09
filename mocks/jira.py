"""Mock Jira Cloud connector — issue query and comments."""

_ISSUES = {
    "PROJ-123": {
        "key": "PROJ-123",
        "summary": "Rotate firmware signing keys before Q4 release",
        "status": "In Progress",
        "priority": "High",
        "assignee": "Priya Sharma",
        "reporter": "Jo",
        "subtasks": [
            {"key": "PROJ-124", "summary": "Stage new keys in vault", "status": "Done"},
            {"key": "PROJ-125", "summary": "Dry run in staging", "status": "Done"},
            {"key": "PROJ-126", "summary": "Production cutover", "status": "To Do"},
        ],
        "linked_pr": "#4821",
        "comments": 4,
    },
    "PROJ-118": {
        "key": "PROJ-118",
        "summary": "Bump telemetry SDK to 4.2.1",
        "status": "Done",
        "priority": "Medium",
        "assignee": "Jo",
        "reporter": "Marcus",
        "subtasks": [],
        "linked_pr": "#4819",
        "comments": 2,
    },
}


def get_issue(key: str) -> dict | None:
    return _ISSUES.get(key.upper())


def add_comment(key: str, text: str) -> dict:
    issue = get_issue(key)
    if not issue:
        return {"ok": False, "error": f"unknown issue '{key}'"}
    issue["comments"] += 1
    return {"ok": True, "key": issue["key"], "comments": issue["comments"],
            "preview": text[:120] + ("…" if len(text) > 120 else "")}
