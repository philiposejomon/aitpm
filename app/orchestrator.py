"""Intent classification, action planning, and chat flows.

Agent loop (fidelity note): the original Virtual TPM was NOT a free-form ReAct
loop. Each /asktpm request is classified into an intent, routed to a fixed
checklist of steps modeled on GitHub's PR review flow (gather checks ->
verify approvals -> evaluate merge rules -> act), and any sensitive step
pauses for the one-time passcode confirmation code before it runs. This module
mirrors that: handle_command() classifies, each intent maps to a named
checklist in PLANS, and run_plan() executes the steps in order, pausing at
gated steps until the user echoes the code.

All connectors are mocked (mocks/) except the opt-in real GitHub path
(connectors/github_real.py), which only runs when the user explicitly asks for
`--real` and supplies a token. Nothing here makes network calls by default.
"""
from __future__ import annotations

import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from . import router
from .state import store, UserSession
from mocks import glean, google, github, jenkins, jira, confluence, incidentio, zoom
from connectors import github_real

CONNECTORS_LIST = [
    "Glean (company search)",
    "Google Workspace (Calendar, Drive, Slides)",
    "GitHub",
    "Jenkins",
    "Jira Cloud",
    "Confluence Cloud",
    "incident.io",
    "Zoom",
]

# ---------------------------------------------------------------------------
# Chat "blocks" — the JSON the simulated Slack UI renders.
# ---------------------------------------------------------------------------

def _text(text: str, model: str | None = None) -> dict:
    block = {"kind": "text", "text": text}
    if model:
        block["model"] = model
    return block


def _ephemeral(text: str) -> dict:
    return {"kind": "ephemeral", "text": text}


def _card(title: str, text: str, buttons: list[dict],
          connectors: list[str] | None = None,
          terms: str | None = None) -> dict:
    block = {"kind": "card", "title": title, "text": text, "buttons": buttons}
    if connectors:
        block["connectors"] = connectors
    if terms:
        block["terms"] = terms
    return block


def _passcode_block(code: str, summary: str) -> dict:
    return {"kind": "passcode", "code": code, "text": summary}


def _model_picker(session: UserSession) -> dict:
    return {"kind": "model_picker",
            "options": router.describe_choices(session.model_pref)}


# ---------------------------------------------------------------------------
# Checklist plans: the rules-based agent loop.
#
# handle_command() classifies the request into an intent; the intent maps to a
# named checklist below. run_plan() executes the steps in order. A step with
# gated=True does NOT run immediately — instead a one-time passcode is issued
# and the plan pauses; the pending action carries (plan name, next step index,
# ctx) so _resume_plan() can continue the checklist after the user echoes the
# code. Sensitive steps therefore always pause for explicit confirmation,
# exactly like the original's gated steps.
# ---------------------------------------------------------------------------

@dataclass
class Step:
    """One step in an intent's checklist."""
    name: str
    fn: Callable[[UserSession, dict], list[dict] | None]
    # fn mutates ctx and returns blocks to emit (None = silent, keep going).
    # Setting ctx["halt"] = True stops the checklist after this step.
    gated: bool = False
    summary: Callable[[dict], str] | None = None  # shown alongside the code


PLANS: dict[str, list[Step]] = {}


def run_plan(session: UserSession, plan_name: str, ctx: dict,
             start: int = 0) -> tuple[list[dict], bool]:
    """Execute a checklist in order. Returns (blocks, completed)."""
    steps = PLANS[plan_name]
    blocks: list[dict] = []
    for i in range(start, len(steps)):
        step = steps[i]
        if step.gated:
            summary = step.summary(ctx) if step.summary else step.name
            code = store.issue_passcode(
                session, "plan.resume", summary,
                {"plan": plan_name, "next": i, "ctx": ctx})
            session.log("plan.paused", f"{plan_name}:{step.name} awaiting code")
            blocks.append(_ephemeral(
                "Only visible to you — this step needs your confirmation."))
            blocks.append(_passcode_block(code, summary))
            return blocks, False
        blocks.extend(step.fn(session, ctx) or [])
        if ctx.get("halt"):
            break
    return blocks, True


def consent_card() -> dict:
    return _card(
        title="Connect Virtual TPM",
        text=("Hi! I'm *Virtual TPM*, an agentic assistant that works across your "
              "tools from Slack. To run tasks for you I connect to:"),
        buttons=[
            {"action": "consent.approve", "label": "Approve & connect",
             "style": "primary"},
            {"action": "consent.decline", "label": "Not now"},
        ],
        connectors=CONNECTORS_LIST,
        terms=("Terms: by accepting, you agree your activity is monitored and "
               "secured. Signup and connection data is stored encrypted and is "
               "not processed or human-accessible."),
    )


def help_text() -> str:
    return (
        "*Virtual TPM* — try:\n"
        "• `/asktpm create a meeting with @priya tomorrow 2pm with a booking room`\n"
        "• `/asktpm check PR #4821 for merge rules`\n"
        "• `/asktpm what does Jira PROJ-123 say`\n"
        "• `/asktpm confluence release runbook`\n"
        "• `/asktpm incident INC-2041`\n"
        "• `/asktpm jenkins release-build status`\n"
        "• `/asktpm model` — pick ChatGPT, Claude, Kimi K3, or Qwen 27B\n"
        "• `/asktpm check-pr owner/repo 12 --real` — real GitHub PR check (opt-in)\n"
        "• `/asktpm cancel` — abort a pending confirmation or question"
    )

# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def handle_command(user_id: str, user_name: str, text: str) -> list[dict]:
    session = store.get(user_id, user_name)
    raw = (text or "").strip()

    # 1. Multi-turn slot filling (e.g. real-GitHub questions) wins over
    #    everything except an explicit /asktpm command.
    if session.awaiting and not raw.lower().startswith("/asktpm"):
        return _answer_slot(session, raw)

    body = re.sub(r"^/asktpm\s*", "", raw, flags=re.IGNORECASE).strip()
    low = body.lower()

    if low == "cancel":
        session.awaiting = None
        session.pending = None
        session.log("flow.cancelled", "user aborted pending flow")
        return [_text("Cancelled. Nothing was executed.")]

    # 2. Passcode echo for a gated sensitive action (single 6-digit code).
    if session.pending and re.fullmatch(r"\d{6}", body):
        return _redeem_passcode(session, body)

    # 3. Consent gate for first-time users.
    if not session.connected and low not in ("help", ""):
        session.log("consent.shown", "first-run consent card")
        return [_ephemeral("Only visible to you — please connect Virtual TPM first."),
                consent_card()]
    if not session.connected:
        return [_text(help_text())]

    # 4. Route intents.
    if low in ("model", "models"):
        return [_text("Pick the model for your tasks. *Auto* routes by task "
                      "criticality: simple tasks use the fast/cheap tier, "
                      "complex tasks use the frontier tier."),
                _model_picker(session)]
    if low.startswith("help") or low == "":
        return [_text(help_text())]

    if low.startswith("check-pr") or ("--real" in low and "pr" in low):
        return _real_pr_flow(session, body)
    if low.startswith("connect github"):
        return _github_connect_flow(session)

    m = re.search(r"\bpr\s*#?(\d{1,6})\b", low)
    if m and ("check" in low or "merge" in low or "review" in low or "pr" in low):
        return _do_pr_check(session, m.group(1))

    if "jira" in low:
        key = re.search(r"\b([A-Z]+-\d+)\b", body)
        if key and "comment" in low:
            comment = re.sub(r".*comment\s*:?\s*", "", body, flags=re.IGNORECASE)
            blocks, _ = run_plan(session, "jira_comment",
                                 {"key": key.group(1),
                                  "text": comment or "(demo comment)"})
            return blocks
        if key:
            return _do_jira_lookup(session, key.group(1))
        return [_text("Which Jira issue? Try `/asktpm what does Jira PROJ-123 say`.")]

    if "confluence" in low:
        return _do_confluence(session, body)

    if "incident" in low:
        if "declare" in low:
            title = re.sub(r".*declare\s*(an?\s*incident)?\s*:?\s*", "",
                           body, flags=re.IGNORECASE) or "Demo incident"
            blocks, _ = run_plan(session, "incident_declare", {"title": title})
            return blocks
        return _do_incident(session, body)

    if "jenkins" in low or re.search(r"\bbuild\b", low):
        if "trigger" in low:
            job = _pick_job(body) or "release-build"
            blocks, _ = run_plan(session, "jenkins_trigger", {"job": job})
            return blocks
        return _do_jenkins_status(session, body)

    if any(w in low for w in ("meeting", "schedule", "book a room", "book")):
        return _do_meeting(session, body)

    if any(w in low for w in ("deck", "presentation", "slides", "pptx")):
        return _do_deck(session, body)

    if any(w in low for w in ("glean", "search", "find docs")):
        return _do_glean_search(session, body)

    return _do_general_ask(session, body)

# ---------------------------------------------------------------------------
# Intent handlers (mocked connectors)
# ---------------------------------------------------------------------------

def _parse_when(body: str) -> str:
    m = re.search(r"(today|tomorrow)\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?",
                  body, flags=re.IGNORECASE)
    base = datetime.now()
    if m:
        day, hr, minute, meridiem = m.group(1).lower(), int(m.group(2)), \
            int(m.group(3) or 0), (m.group(4) or "").lower()
        if meridiem == "pm" and hr < 12:
            hr += 12
        if meridiem == "am" and hr == 12:
            hr = 0
        if day == "tomorrow":
            base += timedelta(days=1)
        when = base.replace(hour=hr, minute=minute)
    else:
        when = (base + timedelta(days=1)).replace(hour=14, minute=0)
    return when.strftime("%a %b %d, %Y %-I:%M %p")


def _do_meeting(session: UserSession, body: str) -> list[dict]:
    model = router.pick_model(session.model_pref, "simple")
    mentions = re.findall(r"@(\w+)", body)
    attendees = []
    for m in mentions:
        email = google.resolve_user(m) or f"{m}@company.example"
        if email not in attendees:
            attendees.append(email)
    if "jo@company.example" not in attendees:
        attendees = ["jo@company.example"] + attendees
    when = _parse_when(body)
    room = google.find_room(len(attendees)) if "room" in body.lower() else None
    topic = f"Sync with {', '.join('@' + m for m in mentions) or 'team'}"
    mtg = zoom.create_meeting(topic, when, attendees)
    evt = google.create_event(topic, when, attendees, room, mtg["join_url"])
    session.log("meeting.created", f"{evt['id']} :: {when}")
    detail = (
        f"*{topic}*\n"
        f"When: {when}\n"
        f"Attendees: {', '.join(attendees)}\n"
        + (f"Room: {room['name']}\n" if room else "")
        + f"Zoom: {mtg['join_url']} (passcode `{mtg['passcode']}`)\n"
        f"Calendar: {evt['html_link']}"
    )
    return [_text(router.draft(model, "meeting"),
                  model=router.model_label(model)),
            _text(detail)]


def _do_pr_check(session: UserSession, number: str) -> list[dict]:
    # Checklist modeled on GitHub's PR review flow:
    # fetch PR -> gather signals (diff, checks, reviews) -> evaluate merge
    # rules -> verdict. Defined in PLANS["pr_check"] below.
    blocks, _ = run_plan(session, "pr_check", {"number": number})
    return blocks


def _do_jira_lookup(session: UserSession, key: str) -> list[dict]:
    model = router.pick_model(session.model_pref, "simple")
    issue = jira.get_issue(key)
    if not issue:
        return [_text(f"Couldn't find {key} in the demo data. Try `PROJ-123`.")]
    subs = "\n".join(f"  • {s['key']}: {s['summary']} — *{s['status']}*"
                     for s in issue["subtasks"]) or "  (none)"
    detail = (
        f"*{issue['key']}* — {issue['summary']}\n"
        f"Status: {issue['status']} · Priority: {issue['priority']} · "
        f"Assignee: {issue['assignee']}\n"
        f"Linked PR: {issue['linked_pr']} · Comments: {issue['comments']}\n"
        f"Subtasks:\n{subs}"
    )
    session.log("jira.read", key)
    return [_text(router.draft(model, "jira_summary"),
                  model=router.model_label(model)),
            _text(detail)]


def _do_confluence(session: UserSession, body: str) -> list[dict]:
    model = router.pick_model(session.model_pref, "simple")
    query = re.sub(r"(?i).*confluence\s*", "", body).strip() or body
    page = confluence.get_page(query)
    if not page:
        return [_text("No matching Confluence page in the demo data. "
                      "Try `/asktpm confluence release runbook`.")]
    session.log("confluence.read", page["title"])
    return [_text(router.draft(model, "search"),
                  model=router.model_label(model)),
            _text(f"*{page['title']}* ({page['space']} · updated {page['updated']})\n"
                  f"{page['excerpt']}\n{page['link']}")]


def _do_incident(session: UserSession, body: str) -> list[dict]:
    model = router.pick_model(session.model_pref, "complex")
    m = re.search(r"(INC-\d+)", body, flags=re.IGNORECASE)
    inc = incidentio.get_incident(m.group(1)) if m else None
    if not inc:
        active = incidentio.list_active()
        lines = ["*Active incidents:*"] + [
            f"• *{i['ref']}* — {i['title']} ({i['severity']}, {i['status']})"
            for i in active]
        return [_text("\n".join(lines))]
    session.log("incident.read", inc["ref"])
    detail = (f"*{inc['ref']}* — {inc['title']}\n"
              f"Severity: {inc['severity']} · Status: {inc['status']}\n"
              f"Commander: @{inc['commander']} · Started: {inc['started']}")
    return [_text(router.draft(model, "incident"),
                  model=router.model_label(model)),
            _text(detail)]


def _pick_job(body: str) -> str | None:
    for job in jenkins.list_jobs():
        if job in body.lower():
            return job
    return None


def _do_jenkins_status(session: UserSession, body: str) -> list[dict]:
    model = router.pick_model(session.model_pref, "simple")
    job = _pick_job(body) or "release-build"
    info = jenkins.job_status(job)
    lb = info["last_build"]
    session.log("jenkins.read", job)
    return [_text(router.draft(model, "general"),
                  model=router.model_label(model)),
            _text(f"*Jenkins `{job}`*\n"
                  f"Last build: #{lb['number']} — *{lb['result']}* "
                  f"({lb['ago']}, took {lb['duration']})\n"
                  f"Health: {info['health']}\n"
                  f"Tip: `/asktpm trigger jenkins {job}` (needs confirmation code).")]


def _do_deck(session: UserSession, body: str) -> list[dict]:
    model = router.pick_model(session.model_pref, "complex")
    template = google.find_file("Q3-readout.pptx")
    deck = google.create_slides_from_template(
        f"Release Health — {datetime.now().strftime('%b %Y')}", template)
    session.log("deck.created", deck["title"])
    return [_text(router.draft(model, "deck"),
                  model=router.model_label(model)),
            _text(f"*{deck['title']}*\n"
                  f"Template: {deck['template']} "
                  f"({', '.join(deck['sections'])})\n"
                  f"{deck['link']}")]


def _do_glean_search(session: UserSession, body: str) -> list[dict]:
    model = router.pick_model(session.model_pref, "simple")
    query = re.sub(r"(?i).*(glean|search)\s*", "", body).strip() or body
    res = glean.search(query)
    lines = [f"*Glean results for \"{res['query']}\":*"]
    for r in res["results"]:
        lines.append(f"• *{r['title']}* ({r['source']})\n  {r['snippet']}")
    session.log("glean.search", query)
    return [_text(router.draft(model, "search"),
                  model=router.model_label(model)),
            _text("\n".join(lines))]


def _do_general_ask(session: UserSession, body: str) -> list[dict]:
    model = router.pick_model(session.model_pref, "simple")
    res = glean.search(body)
    top = res["results"][0]
    session.log("ask.general", body[:60])
    return [_text(router.draft(model, "general",
                               f"Grounded in *{top['title']}* ({top['source']}): "
                               f"{top['snippet']}"),
                  model=router.model_label(model))]

# ---------------------------------------------------------------------------
# Checklist plan definitions.
#
# pr_check mirrors the production review flow the original was modeled on:
# fetch the PR, gather signals (diff/checks/reviews), evaluate the merge
# rules, then render the verdict. The *_trigger/_comment/_declare plans each
# contain a single gated step, so the checklist pauses for the passcode and
# only the confirmed step runs on resume.
# ---------------------------------------------------------------------------

def _pr_fetch(session: UserSession, ctx: dict) -> list[dict] | None:
    pr = github.get_pr(ctx["number"])
    if not pr:
        ctx["halt"] = True  # stop the checklist; nothing further to evaluate
        return [_text(f"Couldn't find PR #{ctx['number']} in the demo data. "
                      "Try `/asktpm check PR #4821` or `#4819`.")]
    ctx["pr"] = pr
    return None


def _pr_gather_signals(session: UserSession, ctx: dict) -> list[dict] | None:
    ctx["rules"] = github.evaluate_merge_rules(ctx["pr"])
    session.log("pr.checked", f"#{ctx['pr']['number']}")
    return None


def _pr_verdict(session: UserSession, ctx: dict) -> list[dict] | None:
    pr, rules = ctx["pr"], ctx["rules"]
    model = router.pick_model(session.model_pref, "complex")
    verdict = all(r["passed"] for r in rules)
    lines = [f"*PR #{pr['number']}* — {pr['title']}  "
             f"(`{pr['head']}` → `{pr['base']}`)"]
    for r in rules:
        icon = "✅" if r["passed"] else "❌"
        lines.append(f"{icon} {r['label']} — {r['detail']}")
    lines.append(f"\n*Verdict: {'READY TO MERGE' if verdict else 'NOT READY'}*")
    return [_text(router.draft(model, "pr_review"),
                  model=router.model_label(model)),
            _text("\n".join(lines))]


PLANS["pr_check"] = [
    Step("fetch_pr", _pr_fetch),
    Step("gather_signals", _pr_gather_signals),
    Step("evaluate_merge_rules", _pr_verdict),
]


def _jenkins_trigger_run(session: UserSession, ctx: dict) -> list[dict] | None:
    res = jenkins.trigger(ctx["job"])
    session.log("jenkins.triggered", f"{ctx['job']} -> #{res['queued_build']}")
    return [_text(f"✅ Build triggered: `{ctx['job']}` → build "
                  f"#{res['queued_build']} queued.\n{res['queue_url']}")]


PLANS["jenkins_trigger"] = [
    Step("trigger_build", _jenkins_trigger_run, gated=True,
         summary=lambda ctx: f"Trigger Jenkins job `{ctx['job']}`"),
]


def _jira_comment_run(session: UserSession, ctx: dict) -> list[dict] | None:
    res = jira.add_comment(ctx["key"], ctx["text"])
    session.log("jira.commented", ctx["key"])
    return [_text(f"✅ Comment posted on *{res['key']}* "
                  f"(now {res['comments']} comments).")]


PLANS["jira_comment"] = [
    Step("post_comment", _jira_comment_run, gated=True,
         summary=lambda ctx: f"Post a comment on *{ctx['key']}* as you"),
]


def _incident_declare_run(session: UserSession, ctx: dict) -> list[dict] | None:
    res = incidentio.declare_incident(ctx["title"])
    session.log("incident.declared", res["ref"])
    return [_text(f"✅ Incident declared: *{res['ref']}* — {res['title']} "
                  f"({res['severity']}, {res['status']}).\n{res['link']}")]


PLANS["incident_declare"] = [
    Step("declare_incident", _incident_declare_run, gated=True,
         summary=lambda ctx: f"Declare a new incident: *{ctx['title']}*"),
]


# ---------------------------------------------------------------------------
# Passcode redemption: resume the paused checklist.
# ---------------------------------------------------------------------------

def _redeem_passcode(session: UserSession, code: str) -> list[dict]:
    action = store.consume_passcode(session, code)
    if action is None:
        return [_text("That code didn't match, or it expired. Codes are "
                      "single-use and last 10 minutes. Nothing was executed — "
                      "ask again to get a fresh code.")]
    if action.kind != "plan.resume":
        session.log("gated.unknown", action.kind)
        return [_text("Unknown pending action — nothing executed.")]
    p = action.payload
    session.log("plan.resumed", f"{p['plan']}:{PLANS[p['plan']][p['next']].name}")
    return _resume_plan(session, action)


def _resume_plan(session: UserSession, action) -> list[dict]:
    """Run the confirmed gated step, then continue the rest of the checklist."""
    p = action.payload
    steps = PLANS[p["plan"]]
    step = steps[p["next"]]
    ctx = p["ctx"]
    blocks = step.fn(session, ctx) or []
    more, _ = run_plan(session, p["plan"], ctx, start=p["next"] + 1)
    return blocks + more

# ---------------------------------------------------------------------------
# Opt-in REAL GitHub flow (conversational slot filling)
# ---------------------------------------------------------------------------

_SLOT_QUESTIONS = {
    "token": ("To call the real GitHub API I need a personal access token.\n"
              "• Create a fine-grained PAT at github.com → Settings → Developer settings → "
              "Personal access tokens → Fine-grained tokens, with *Pull requests: read*, "
              "*Checks: read*, *Contents: read* on the repo.\n"
              "• Or set the `GITHUB_TOKEN` env var and reply `retry`.\n\n"
              "Reply with the token — it stays in this demo's memory only, "
              "is never logged, and is never echoed back."),
    "repo": "Which repo? Reply like `owner/repo` (e.g. `philiposejomon/aitpm`).",
    "pr": "Which PR number? Just reply with the number.",
}

_SLOT_ORDER = ["token", "repo", "pr"]


def _parse_real_pr_args(body: str) -> tuple[str | None, str | None, bool]:
    repo = pr = None
    real = "--real" in body
    for tok in body.split():
        t = tok.strip(",").strip()
        if t == "--real":
            continue
        if re.fullmatch(r"[\w.-]+/[\w.-]+", t):
            repo = t
        elif re.fullmatch(r"#?\d{1,6}", t):
            pr = t.lstrip("#")
    return repo, pr, real


def _real_pr_flow(session: UserSession, body: str) -> list[dict]:
    repo, pr, _ = _parse_real_pr_args(body)
    token = os.environ.get("GITHUB_TOKEN") or session.vault.get("github_token")
    slots = {"token": token, "repo": repo, "pr": pr}
    missing = [s for s in _SLOT_ORDER if not slots[s]]
    if missing:
        session.awaiting = {"flow": "github_real_pr", "slots": slots,
                            "next": missing[0]}
        # Never log the token value — only that we are waiting for one.
        session.log("github_real.awaiting", f"need: {missing[0]} (value redacted)")
        return [_ephemeral("Only visible to you — I need a bit more info."),
                _text(_SLOT_QUESTIONS[missing[0]])]
    return _run_real_pr_check(session, slots)


def _github_connect_flow(session: UserSession) -> list[dict]:
    token = os.environ.get("GITHUB_TOKEN") or session.vault.get("github_token")
    if token:
        session.vault["github_token"] = token  # env-sourced, memory only
        session.log("github_real.connected", "via GITHUB_TOKEN (value redacted)")
        return [_text("✅ Real GitHub is linked for this demo session "
                      "(token from `GITHUB_TOKEN`, never logged). Try "
                      "`/asktpm check-pr owner/repo 12 --real`.")]
    session.awaiting = {"flow": "github_connect",
                        "slots": {"token": None}, "next": "token"}
    session.log("github_real.awaiting", "need: token (value redacted)")
    return [_ephemeral("Only visible to you — I need a bit more info."),
            _text(_SLOT_QUESTIONS["token"])]


def _answer_slot(session: UserSession, raw: str) -> list[dict]:
    flow = session.awaiting or {}
    kind, slots = flow.get("flow"), flow.get("slots", {})
    slot = flow.get("next")

    def advance() -> str | None:
        for s in _SLOT_ORDER:
            if s in slots and not slots[s]:
                return s
        return None

    if slot == "token":
        if raw.lower() == "retry":
            token = os.environ.get("GITHUB_TOKEN")
            if not token:
                return [_text("Still no `GITHUB_TOKEN` found. Paste the token, "
                              "or reply `cancel`.")]
            slots["token"] = token
            session.log("github_real.token", "provided via GITHUB_TOKEN (redacted)")
        else:
            token = raw.strip().split()[0]
            if len(token) < 20:
                return [_text("That doesn't look like a token — please paste the "
                              "full PAT, or reply `cancel`.")]
            # Memory only. Never logged, never echoed.
            slots["token"] = token
            session.vault["github_token"] = token
            session.log("github_real.token", "pasted by user (value redacted)")
        nxt = advance()
        if nxt:
            session.awaiting["next"] = nxt
            return [_text("Got it — token saved for this session only "
                          "(never logged or shown)."), _text(_SLOT_QUESTIONS[nxt])]
    elif slot == "repo":
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", raw.strip()):
            return [_text("Please reply with `owner/repo`, e.g. "
                          "`philiposejomon/aitpm`, or `cancel`.")]
        slots["repo"] = raw.strip()
        nxt = advance()
        if nxt:
            session.awaiting["next"] = nxt
            return [_text(_SLOT_QUESTIONS[nxt])]
    elif slot == "pr":
        m = re.fullmatch(r"#?(\d{1,6})", raw.strip())
        if not m:
            return [_text("Please reply with just the PR number, or `cancel`.")]
        slots["pr"] = m.group(1)
        nxt = advance()
        if nxt:  # pragma: no cover — defensive
            session.awaiting["next"] = nxt
            return [_text(_SLOT_QUESTIONS[nxt])]

    # All slots filled — run the flow.
    session.awaiting = None
    if kind == "github_connect":
        session.log("github_real.connected", "token stored in memory (redacted)")
        return [_text("✅ Real GitHub is linked for this demo session "
                      "(memory only, never logged). Try "
                      "`/asktpm check-pr owner/repo 12 --real`.")]
    if kind == "github_real_pr":
        return _run_real_pr_check(session, slots)
    session.log("flow.unknown", str(kind))
    return [_text("Something went wrong with that flow — let's start over. "
                  "Reply `cancel` and try again.")]


def _run_real_pr_check(session: UserSession, slots: dict) -> list[dict]:
    model = router.pick_model(session.model_pref, "complex")
    try:
        result = github_real.check_pr_full(
            slots["token"], slots["repo"], slots["pr"])
    except github_real.GitHubError as e:
        session.log("github_real.error", str(e)[:80])
        return [_text(f"Couldn't check that PR: {e}")]
    pr, rules = result["pr"], result["rules"]
    verdict = all(r["passed"] for r in rules)
    lines = [f"*PR #{pr['number']}* — {pr['title']}  "
             f"([open in GitHub]({pr['url']}))",
             f"Repo: `{slots['repo']}` · by @{pr['author']} · "
             f"`{pr['head']}` → `{pr['base']}`"]
    for r in rules:
        icon = "✅" if r["passed"] else "❌"
        lines.append(f"{icon} {r['label']} — {r['detail']}")
    lines.append(f"\n*Verdict: {'READY TO MERGE' if verdict else 'NOT READY'}* "
                "(real GitHub data)")
    session.log("github_real.checked", f"{slots['repo']}#{slots['pr']} ready={verdict}")
    return [_text(router.draft(model, "pr_review"),
                  model=router.model_label(model)),
            _text("\n".join(lines))]

# ---------------------------------------------------------------------------
# Interactive actions (buttons / selects in the simulated Slack UI)
# ---------------------------------------------------------------------------

def handle_action(user_id: str, action: str, value: str = "") -> list[dict]:
    session = store.get(user_id)

    if action == "consent.approve":
        session.connected = True
        # Mock "encrypted" vault entries — opaque placeholders, no real secrets.
        session.vault.update({c: "mock-encrypted-token" for c in CONNECTORS_LIST})
        session.log("consent.approved", "all mocked connectors linked")
        return [_text("✅ You're connected! All 8 connectors are linked "
                      "(mocked in this demo). Try `/asktpm help` to see what I can do.")]

    if action == "consent.decline":
        session.log("consent.declined", "")
        return [_text("No problem — I'll stay quiet until you're ready. "
                      "Type `/asktpm` any time to connect.")]

    if action == "model.set":
        if value in router.MODEL_CHOICES:
            session.model_pref = value
            label = ("Auto (recommended)" if value == "auto"
                     else router.model_label(value))
            session.log("model.set", value)
            return [_text(f"Model preference saved: *{label}*.")]
        return [_text("Unknown model choice.")]

    if action == "demo.reset":
        store.reset(user_id)
        return [_text("Demo reset — you're a brand-new user again. "
                      "Type `/asktpm` to see the first-run consent flow.")]

    session.log("action.unknown", action)
    return [_text(f"Unknown action `{action}`.")]
