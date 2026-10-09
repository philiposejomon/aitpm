"""Mocked multi-model gateway + router.

Production design: the company LLM gateway (service account) fans out to
ChatGPT / Claude over API and to GPU-hosted open-weights models (Kimi K3,
Qwen 27B). A router picks the tier from task criticality so simple tasks never
burn frontier-model spend; `/asktpm model` lets the user pin a model.

Demo: every completion is canned — no network calls, no keys, no cost.
"""

MODELS = {
    "chatgpt": {
        "label": "ChatGPT",
        "tier": "fast",
        "note": "API · quick drafts and summaries",
    },
    "kimi-k3": {
        "label": "Kimi K3",
        "tier": "fast",
        "note": "Open-weights · GPU-hosted · fast and cheap",
    },
    "claude": {
        "label": "Claude",
        "tier": "frontier",
        "note": "API · nuanced review and reasoning",
    },
    "qwen-27b": {
        "label": "Qwen 27B",
        "tier": "frontier",
        "note": "Open-weights · GPU-hosted · deep analysis",
    },
}

MODEL_CHOICES = ["auto", "chatgpt", "claude", "kimi-k3", "qwen-27b"]

# Task criticality -> model tier. Simple tasks (lookups, scheduling, short
# summaries) stay on the fast/cheap tier; complex ones (security review, deck
# generation, incident analysis) go to the frontier tier.
_CRITICALITY_TIER = {"simple": "fast", "complex": "frontier"}
_DEFAULT_BY_TIER = {"fast": "kimi-k3", "frontier": "claude"}


def pick_model(user_pref: str, criticality: str = "simple") -> str:
    """Resolve the model id for a task.

    A pinned user preference (from `/asktpm model`) always wins; otherwise the
    router picks the default model for the task's criticality tier.
    """
    if user_pref in MODELS:
        return user_pref
    tier = _CRITICALITY_TIER.get(criticality, "simple")
    return _DEFAULT_BY_TIER[tier]


def model_label(model_id: str) -> str:
    return MODELS.get(model_id, {}).get("label", model_id)


# Canned "model-written" analyst lines, per task. In production these are real
# completions; here they let the demo show each model's voice and the badge.
_SNIPPETS = {
    "meeting": {
        "chatgpt": "Done — invite sent. I picked the first room that fits everyone.",
        "kimi-k3": "Booked. Took the earliest free room matching your team size.",
        "claude": "Scheduled. I checked attendee calendars first, then chose the room with the best availability overlap.",
        "qwen-27b": "Meeting created. Verified room capacity against the attendee list before booking.",
    },
    "pr_review": {
        "chatgpt": "Quick scan done — a couple of merge rules are failing, details below.",
        "kimi-k3": "Checked the merge rules fast: not green yet, see blockers.",
        "claude": "Reviewed the diff and the rule set carefully. It is not ready to merge — the failing checks and missing approval are the blockers, and the integration failure looks flaky rather than real.",
        "qwen-27b": "Deep review complete. Merge is blocked: failing integration check and only one of two required approvals. No secrets detected in the diff.",
    },
    "jira_summary": {
        "chatgpt": "Here's the ticket at a glance.",
        "kimi-k3": "Ticket summary, short version:",
        "claude": "I pulled the ticket and its subtasks. Two of three subtasks are done; the remaining one is the signing-key cutover, which is also what PR #4821 implements.",
        "qwen-27b": "Issue analyzed with subtask rollup: 2 of 3 complete; remaining work is the key cutover tracked by the linked PR.",
    },
    "incident": {
        "chatgpt": "Here's what incident.io shows right now.",
        "kimi-k3": "Incident status, quick look:",
        "claude": "Current incident state below. It is a SEV-2, still investigating — I'd hold any related deploys until the commander calls it mitigated.",
        "qwen-27b": "Incident telemetry summarized: SEV-2, investigating, no mitigation ETA yet. Recommend freezing deploys on the affected path.",
    },
    "deck": {
        "chatgpt": "Drafted the deck from your example's layout.",
        "kimi-k3": "Deck built from the template, fast pass.",
        "claude": "Built the deck to match your example's structure — title, health summary, risks, next milestones — and filled each section from Glean and release data.",
        "qwen-27b": "Generated the presentation mirroring the example's master layout, with content grounded in release telemetry.",
    },
    "search": {
        "chatgpt": "Found a few relevant docs.",
        "kimi-k3": "Top hits:",
        "claude": "Searched across docs, tickets, and threads. The runbook is the authoritative source; the other hits add context on the current rollout.",
        "qwen-27b": "Semantic search returned 3 high-relevance results, ranked by recency and authority.",
    },
    "general": {
        "chatgpt": "Here's what I found.",
        "kimi-k3": "On it — here's the short version.",
        "claude": "Here's my take, grounded in what I could verify across the connected tools.",
        "qwen-27b": "Analysis complete, cross-referenced across connected sources.",
    },
}


def draft(model_id: str, task: str, context: str = "") -> str:
    """Return the mocked model-written paragraph for a task."""
    line = _SNIPPETS.get(task, _SNIPPETS["general"]).get(model_id, "")
    if context:
        return f"{line}\n{context}"
    return line


def describe_choices(current: str) -> list[dict]:
    """Options for the `/asktpm model` picker."""
    out = []
    for choice in MODEL_CHOICES:
        if choice == "auto":
            label, note = "Auto (recommended)", "route by task criticality"
        else:
            label, note = MODELS[choice]["label"], MODELS[choice]["note"]
        out.append({"value": choice, "label": label, "note": note,
                    "selected": choice == current})
    return out
