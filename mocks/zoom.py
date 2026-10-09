"""Mock Zoom connector — meeting creation."""

_MEETING_SEQ = 5550134200


def create_meeting(topic: str, when: str, attendees: list[str]) -> dict:
    global _MEETING_SEQ
    _MEETING_SEQ += 1
    return {
        "id": _MEETING_SEQ,
        "topic": topic,
        "when": when,
        "attendees": attendees,
        "join_url": f"https://zoom.us/j/{_MEETING_SEQ}",
        "passcode": "tpm-demo",
    }
