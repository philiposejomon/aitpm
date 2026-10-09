"""Mock Google Workspace connector — Calendar (incl. rooms), Drive, Slides."""

from datetime import datetime

# Mock directory: Slack @mention -> email.
DIRECTORY = {
    "priya": "priya@company.example",
    "marcus": "marcus@company.example",
    "jo": "jo@company.example",
}

_ROOMS = [
    {"name": "Sunnyvale Bldg 4 — 4B Conf (12 seats)", "free": True},
    {"name": "Sunnyvale Bldg 4 — 4C Huddle (6 seats)", "free": True},
    {"name": "Sunnyvale Bldg 2 — 2A Conf (20 seats)", "free": False},
]


def resolve_user(mention: str) -> str | None:
    return DIRECTORY.get(mention.lstrip("@").lower())


def find_room(attendees: int = 2) -> dict | None:
    """Return the first free room (mocked availability)."""
    return next((r for r in _ROOMS if r["free"]), None)


def create_event(title: str, when: str, attendees: list[str],
                 room: dict | None, zoom_link: str) -> dict:
    event_id = f"evt_{abs(hash(title + when)) % 90000 + 10000}"
    return {
        "id": event_id,
        "title": title,
        "when": when,
        "attendees": attendees,
        "room": room["name"] if room else None,
        "zoom_link": zoom_link,
        "html_link": f"https://calendar.google.com/calendar/event?eid={event_id}",
    }


def find_file(name: str) -> dict | None:
    if "q3-readout" in name.lower().replace(" ", ""):
        return {"id": "1AbCq3readout", "name": "Q3-readout.pptx",
                "mime": "application/vnd.google-apps.presentation",
                "layouts": ["Title", "Health summary", "Risks", "Next milestones"]}
    return None


def create_slides_from_template(title: str, template: dict) -> dict:
    deck_id = f"1Dk{abs(hash(title)) % 90000 + 10000}"
    return {
        "id": deck_id,
        "title": title,
        "template": template["name"],
        "sections": template["layouts"],
        "link": f"https://docs.google.com/presentation/d/{deck_id}/edit",
        "created": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
