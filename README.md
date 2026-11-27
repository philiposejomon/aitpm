# Jomon Philipose — Project Virtual TPM

**Jomon Philipose** is a Technical Program Manager in Fremont, CA, focused on AI programs in storage and cybersecurity.

**Project Virtual TPM** is his agentic AI assistant for technical program management: a Slack assistant that carries out TPM tasks across enterprise tools via `/asktpm` slash commands.

Repo: https://github.com/philiposejomon/aitpm
Profile: https://github.com/philiposejomon

## Project Virtual TPM — Demo

A working replica of **Project Virtual TPM**: an agentic Slack assistant that
carries out tasks across enterprise tools via `/asktpm` slash commands.

This demo runs a **simulated Slack UI** in the browser backed by a Python
FastAPI service. **Everything is mocked** — Glean, Google Workspace, GitHub,
Jenkins, Jira Cloud, Confluence Cloud, incident.io, Zoom, and all four LLM
backends return realistic canned data. No credentials, no network calls, no
cost. One integration is real and strictly opt-in: GitHub PR checks via
`--real` (see below).

## Layout

```
demo/
├── README.md                 # this file
├── requirements.txt
├── app/
│   ├── main.py               # FastAPI app: serves UI + /api/* endpoints
│   ├── orchestrator.py       # intent routing, consent, passcode gating, chat flows
│   ├── router.py             # multi-model router (ChatGPT/Claude/Kimi K3/Qwen 27B)
│   └── state.py              # in-memory sessions, token vault, passcodes, audit
├── mocks/                    # canned connectors (default for everything)
│   ├── glean.py              # enterprise search
│   ├── google.py             # Calendar incl. room booking, Drive, Slides
│   ├── github.py             # PR diffs, checks, merge-rule engine
│   ├── jenkins.py            # job status, build trigger
│   ├── jira.py               # issue lookup, comments
│   ├── confluence.py         # page read
│   ├── incidentio.py         # incident lookup, declare
│   └── zoom.py               # meeting create
├── connectors/
│   └── github_real.py        # OPT-IN real GitHub PR check (stdlib urllib only)
├── static/
│   ├── index.html            # simulated Slack UI shell
│   ├── style.css
│   └── app.js                # chat client: renders blocks, buttons, selects
└── tests/
    └── test_smoke.py         # mocked end-to-end flows (no network)
```

## Quickstart

```bash
cd demo
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
# open http://localhost:8000
```

Run the tests:

```bash
python -m pytest tests/ -q
```

## Click-by-click demo script

> Tip: the **↺ reset demo** button in the sidebar makes you a brand-new user
> again, so you can replay scenario (f) any time.

**(f) First-run consent flow** — type `/asktpm` (or anything) as a new user.
You get an ephemeral notice plus a **Connect Virtual TPM** card: the 8
connectors, the steps, and the T&C (*"by accepting, you agree your activity is
monitored and secured"*). Click **Approve & connect**. Every later scenario
assumes this is done.

**(a) Meeting with room booking** — type:
`/asktpm create a meeting with @priya tomorrow 2pm with a booking room`
The agent resolves `@priya` to an email, finds a free room via Calendar,
creates the event, creates a Zoom meeting, and confirms with links. Note the
`via Kimi K3` badge — simple tasks auto-route to the fast/cheap tier.

**(b) PR merge-rule check (mocked)** — type:
`/asktpm check PR #4821 for merge rules`
The agent pulls the diff, check runs, and approvals, evaluates the four merge
rules (linked Jira, checks green, approvals, secrets scan), and returns a
pass/fail verdict. PR #4821 is *not ready* (failing integration check, 1/2
approvals) — try `#4819` for a passing one. Note the `via Claude` badge:
complex review work auto-routes to the frontier tier.

**(c) Jira lookup** — type: `/asktpm what does Jira PROJ-123 say`
Shows status, subtasks, linked PR. Then try `/asktpm comment on Jira PROJ-123:
cutover moved to Oct 14` — posting as you is sensitive, so it triggers the
passcode flow (see e).

**(d) Model picker** — type: `/asktpm model`
A dropdown appears in chat: Auto (recommended), ChatGPT, Claude, Kimi K3,
Qwen 27B. Pick one; the choice persists per user and every answer carries a
`via <model>` badge. Auto routes by task criticality: simple → fast tier
(Kimi K3), complex → frontier tier (Claude).

**(e) Passcode-gated Jenkins trigger** — type:
`/asktpm trigger jenkins release-build`
The agent does **not** run it. Instead you get a one-time 6-digit confirmation
code: *"reply with the code to proceed."* Echo the code to execute; a wrong or
expired code (10-minute TTL, single-use) runs nothing. Jira comments and
incident declarations (`/asktpm declare an incident: edge cache errors`) are
gated the same way.

**(g) Real GitHub PR check (opt-in)** — type:
`/asktpm check-pr philiposejomon/aitpm 3 --real`
The agent asks conversationally, one question at a time, for whatever is
missing: personal access token → repo (`owner/repo`) → PR number. Then it calls
the real GitHub REST API and evaluates the same four merge rules against live
data. Say `/asktpm cancel` any time to abort. Details below.

## Real GitHub integration (`--real`)

Mocked GitHub is always the default. Real mode only runs when you pass
`--real`, and only reads (PR metadata, diff, check runs, reviews) — it never
writes.

**Token.** Two options, in order of preference:

1. `GITHUB_TOKEN` env var (recommended):
   ```bash
   export GITHUB_TOKEN=github_pat_...
   uvicorn app.main:app --reload
   ```
2. Paste it in chat when the agent asks. It lives in process memory for the
   session only.

**Create a fine-grained PAT:** github.com → Settings → Developer settings →
Personal access tokens → **Fine-grained tokens** → Generate new token.
Repository access: *Only select repositories* → pick the repo. Permissions:
**Contents: read**, **Pull requests: read**, **Checks: read**. Set an expiry
(30–90 days).

**Security notes.**
- The token is sent only in the `Authorization: Bearer` header, never in URLs.
- It is never logged, never echoed in chat, and never returned by any API.
  The audit trail records `token.provided (value redacted)`, and
  `GET /api/audit` masks anything token-shaped as a second layer.
- A pasted token is kept in memory only and dies with the server process.

**How the prompting works.** `/asktpm check-pr <owner/repo> <pr> --real` parses
whatever you gave it; anything missing becomes a pending question answered in
plain chat (no slash command needed). Answer token → repo → PR number in order.
`/asktpm connect github` links the token without running a check.

## Design notes

- **Agent loop: rules/checklist-based, not ReAct.** Each `/asktpm` request is
  classified into an intent, routed to a named checklist of steps (`PLANS` in
  `app/orchestrator.py`), and executed in order — modeled on GitHub's PR
  review flow: gather checks → verify approvals → evaluate merge rules → act.
  Steps marked `gated=True` pause the checklist and issue the one-time
  passcode; the remaining steps (plan name, step index, context) ride along on
  the pending action and resume once the user echoes the code. The agent never
  free-forms tool calls: no step runs unless its checklist says so.
- **Slack parity.** `POST /api/slack/command` accepts the same logical fields
  Slack POSTs for a slash command (`user_id`, `user_name`, `text`,
  `channel_id`) and returns chat blocks; `POST /api/action` handles button and
  select interactions. Pointing a real Slack app at this backend later means
  swapping the transport, not the logic.
- **Model router.** `app/router.py` maps task criticality → tier → model.
  `/asktpm model` pins a per-user override. Every answer carries the model
  badge so routing is always visible.
- **State.** `app/state.py` is in-memory for the demo. Production design:
  Postgres with KMS envelope encryption for the token vault, Redis for queue
  and cache, append-only audit log.
- **No secrets in code.** There are no tokens, keys, or credentials anywhere in
  this repo — only opaque `mock-encrypted-token` placeholders.

## About the author

**Jomon Philipose** — Technical Program Manager, Fremont, CA.
Project Virtual TPM is his work on agentic AI for program management.
GitHub: https://github.com/philiposejomon
