"""Mock Glean MCP connector — enterprise search across docs, tickets, people."""

_RESULTS = {
    "signing key": [
        {"title": "Release Runbook — signing key rotation",
         "source": "Confluence · ENG",
         "snippet": "Rotate firmware signing keys in staging first, verify artifacts, "
                    "then cut over production. Owner: Priya Sharma."},
        {"title": "PROJ-123 — Rotate firmware signing keys before Q4 release",
         "source": "Jira",
         "snippet": "In Progress · 2 of 3 subtasks complete · linked PR #4821."},
        {"title": "#releases thread — key rotation dry run",
         "source": "Slack",
         "snippet": "Dry run passed in staging on Oct 2. Cutover window proposed for Oct 14."},
    ],
    "release health": [
        {"title": "Release Health — September readout",
         "source": "Google Slides",
         "snippet": "On-time: 94% · escaped defects: 3 · top risk: signing key cutover."},
        {"title": "Program Health dashboard",
         "source": "Internal",
         "snippet": "Release train status, GA gates, and blocker rollups."},
    ],
}

_GENERIC = [
    {"title": "Onboarding — how releases work here",
     "source": "Confluence · ENG",
     "snippet": "Release trains, GA gates, and the merge-rule checklist every PR must pass."},
    {"title": "Merge rules — required checks",
     "source": "Confluence · ENG",
     "snippet": "Linked Jira, green checks, 2 approvals, clean secrets scan."},
]


def search(query: str, limit: int = 3) -> dict:
    """Search enterprise knowledge (mocked)."""
    q = query.lower()
    for key, results in _RESULTS.items():
        if key in q:
            return {"query": query, "results": results[:limit]}
    return {"query": query, "results": _GENERIC[:limit]}
