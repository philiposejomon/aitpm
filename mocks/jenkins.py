"""Mock Jenkins connector — job status and build triggers."""

_JOBS = {
    "release-build": {
        "name": "release-build",
        "last_build": {"number": 312, "result": "SUCCESS", "ago": "42 minutes ago",
                       "duration": "11m 20s"},
        "health": "stable",
    },
    "firmware-nightly": {
        "name": "firmware-nightly",
        "last_build": {"number": 88, "result": "UNSTABLE", "ago": "6 hours ago",
                       "duration": "2h 05m"},
        "health": "flaky integration tests",
    },
}


def job_status(name: str) -> dict | None:
    return _JOBS.get(name)


def list_jobs() -> list[str]:
    return list(_JOBS)


def trigger(name: str, params: dict | None = None) -> dict:
    job = _JOBS.get(name)
    if not job:
        return {"ok": False, "error": f"unknown job '{name}'"}
    next_num = job["last_build"]["number"] + 1
    return {"ok": True, "job": name, "queued_build": next_num,
            "queue_url": f"https://jenkins.company.example/job/{name}/{next_num}/"}
