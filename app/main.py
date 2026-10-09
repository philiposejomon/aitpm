"""FastAPI backend for the Virtual TPM demo.

Serves the simulated Slack UI (static/) and a `/api/slack/command`-style
endpoint that mimics Slack slash-command handling: parse the command text,
route it through the orchestrator, and return chat blocks to render.

Run from the demo/ directory:
    uvicorn app.main:app --reload --port 8000
"""
from __future__ import annotations

import os
import re

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .orchestrator import handle_command, handle_action
from .state import store

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC_DIR = os.path.join(BASE_DIR, "static")

app = FastAPI(title="Virtual TPM demo", version="0.1.0")


class SlackCommand(BaseModel):
    """Mimics the fields Slack POSTs for a slash command.

    Real Slack sends these as form fields (user_id, user_name, text,
    channel_id, response_url, ...). The simulated UI sends JSON.
    """
    user_id: str = "U0901"
    user_name: str = "jo"
    text: str = Field(default="", description="Full message text, e.g. '/asktpm ...'")
    channel_id: str = "C-TpmHelpers"


class SlackAction(BaseModel):
    """Mimics a Slack interactivity payload (button click / select)."""
    user_id: str = "U0901"
    action: str = Field(description="e.g. consent.approve, model.set")
    value: str = ""


@app.post("/api/slack/command")
def slack_command(cmd: SlackCommand) -> dict:
    """Slash-command handler: parse text, route, respond with chat blocks."""
    blocks = handle_command(cmd.user_id, cmd.user_name, cmd.text)
    return {"ok": True, "blocks": blocks}


# Friendly alias used by the demo UI.
@app.post("/api/command")
def command(cmd: SlackCommand) -> dict:
    return slack_command(cmd)


@app.post("/api/action")
def interactivity(act: SlackAction) -> dict:
    blocks = handle_action(act.user_id, act.action, act.value)
    return {"ok": True, "blocks": blocks}


@app.get("/api/audit")
def audit(user_id: str = "U0901") -> dict:
    """Append-only audit trail for the demo user.

    Defense in depth: even though the token is never logged, this endpoint
    masks anything token-shaped before returning, so a pasted PAT can never
    leak through the audit view.
    """
    session = store.get(user_id)
    safe = []
    for entry in session.audit:
        detail = re.sub(r"(ghp_|github_pat_)[A-Za-z0-9_]+", r"\1[REDACTED]",
                        str(entry.get("detail", "")))
        safe.append({**entry, "detail": detail})
    return {"ok": True, "user_id": user_id, "audit": safe,
            "connected": session.connected, "model_pref": session.model_pref}


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "service": "virtual-tpm-demo"}


# Simulated Slack UI (must be mounted last so /api/* routes win).
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
