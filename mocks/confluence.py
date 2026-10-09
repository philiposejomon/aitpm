"""Mock Confluence Cloud connector — page read/create."""

_PAGES = {
    "release runbook": {
        "title": "Release Runbook — Q4",
        "space": "ENG",
        "updated": "Oct 3, 2026",
        "excerpt": ("1. Cut the release branch.\n"
                    "2. Run the full check suite — all required checks must be green.\n"
                    "3. Collect 2 approvals, one from a code owner.\n"
                    "4. Verify the linked Jira is in 'Ready for Release'.\n"
                    "5. Merge, tag, and announce in #releases."),
        "link": "https://company.atlassian.net/wiki/spaces/ENG/pages/101",
    },
    "merge rules": {
        "title": "Merge rules — required checks",
        "space": "ENG",
        "updated": "Sep 18, 2026",
        "excerpt": ("Every PR needs: a linked Jira ticket, green required checks, "
                    "2 approvals, and a clean secrets scan."),
        "link": "https://company.atlassian.net/wiki/spaces/ENG/pages/102",
    },
}


def get_page(query: str) -> dict | None:
    q = query.lower()
    for key, page in _PAGES.items():
        if key in q or q in key:
            return page
    # fuzzy: match on any shared word
    for key, page in _PAGES.items():
        if any(w in q for w in key.split()):
            return page
    return None


def create_page(space: str, title: str, body: str) -> dict:
    return {"ok": True, "space": space, "title": title,
            "link": f"https://company.atlassian.net/wiki/spaces/{space}/pages/999"}
