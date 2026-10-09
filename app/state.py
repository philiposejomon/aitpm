"""In-memory session store for the Virtual TPM demo.

Production design (see architecture-draft.md): Postgres encrypted at rest with
KMS envelope encryption for the token vault, Redis for queues/cache, strict IAM
so no human can read signup or token data. The demo keeps everything in process
memory so it runs with zero infrastructure and zero credentials.
"""
from __future__ import annotations

import secrets
import time
from dataclasses import dataclass, field

# Passcodes are single-use and expire after 10 minutes.
PASSCODE_TTL_SECONDS = 10 * 60


@dataclass
class PendingAction:
    """A sensitive action waiting for the user to echo its confirmation code."""
    code: str
    kind: str        # e.g. "jenkins.trigger", "jira.comment", "incident.declare"
    summary: str     # human-readable description shown in chat
    payload: dict    # arguments used to execute the action once confirmed
    expires_at: float

    def expired(self) -> bool:
        return time.time() > self.expires_at


@dataclass
class UserSession:
    user_id: str
    user_name: str
    connected: bool = False            # consent granted + connectors linked
    model_pref: str = "auto"           # auto | chatgpt | claude | kimi-k3 | qwen-27b
    pending: PendingAction | None = None
    # Multi-turn slot filling, e.g. {"flow": "github_real_pr",
    # "slots": {...}, "next": "token"}. None when no question is pending.
    awaiting: dict | None = None
    # Mock "encrypted" token vault entries (opaque placeholders, no real secrets).
    vault: dict = field(default_factory=dict)
    audit: list = field(default_factory=list)

    def log(self, event: str, detail: str = "") -> None:
        self.audit.append({"t": time.time(), "event": event, "detail": detail})


class SessionStore:
    def __init__(self) -> None:
        self._users: dict[str, UserSession] = {}

    def get(self, user_id: str, user_name: str = "jo") -> UserSession:
        session = self._users.get(user_id)
        if session is None:
            session = UserSession(user_id=user_id, user_name=user_name)
            session.log("session.created", "new demo user session")
            self._users[user_id] = session
        return session

    def reset(self, user_id: str) -> None:
        self._users.pop(user_id, None)

    def issue_passcode(self, session: UserSession, kind: str,
                       summary: str, payload: dict) -> str:
        """Create a one-time confirmation code for a sensitive action."""
        code = f"{secrets.randbelow(900000) + 100000:06d}"
        session.pending = PendingAction(
            code=code, kind=kind, summary=summary, payload=payload,
            expires_at=time.time() + PASSCODE_TTL_SECONDS,
        )
        session.log("passcode.issued", f"{kind} :: {summary}")
        return code

    def consume_passcode(self, session: UserSession,
                         code: str) -> PendingAction | None:
        """Redeem a code. Returns the action, or None if invalid/expired.

        Single-use: the pending action is cleared on every attempt, so a code
        can never be replayed — even a correct one after expiry is rejected.
        """
        pending = session.pending
        session.pending = None
        if pending is None:
            return None
        if pending.expired() or pending.code != code:
            session.log("passcode.rejected", pending.kind)
            return None
        session.log("passcode.accepted", pending.kind)
        return pending


store = SessionStore()
