"""Mock incident.io connector — incident lookup and declaration."""

_INCIDENTS = {
    "INC-2041": {
        "ref": "INC-2041",
        "title": "Elevated 5xx from edge cache",
        "severity": "SEV-2",
        "status": "Investigating",
        "commander": "marcus",
        "started": "Oct 8, 2026 09:14 PT",
        "updates": 6,
    },
}


def get_incident(ref: str) -> dict | None:
    return _INCIDENTS.get(ref.upper())


def list_active() -> list[dict]:
    return [i for i in _INCIDENTS.values() if i["status"] != "Resolved"]


def declare_incident(title: str, severity: str = "SEV-3") -> dict:
    ref = f"INC-{2042 + len(_INCIDENTS) - 1}"
    incident = {"ref": ref, "title": title, "severity": severity,
                "status": "Triage", "commander": "jo",
                "started": "just now", "updates": 0}
    _INCIDENTS[ref] = incident
    return {"ok": True, **incident,
            "link": f"https://app.incident.io/incidents/{ref}"}
