"""Smoke tests for the Virtual TPM demo (all mocked, no network).

Run from the demo/ directory:
    python -m pytest tests/ -q
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import orchestrator as orch
from app import router
from app.state import store

UID = "U-TEST"


def cmd(text, user="U-TEST", name="tester"):
    return orch.handle_command(user, name, text)


def act(action, value="", user="U-TEST"):
    return orch.handle_action(user, action, value)


def test_consent_flow_for_new_user():
    store.reset(UID)
    blocks = cmd("/asktpm check PR #4821", UID)
    assert any(b["kind"] == "card" and b["title"] == "Connect Virtual TPM"
               for b in blocks), "first run must show the consent card"
    terms = " ".join(b.get("terms", "") for b in blocks if b["kind"] == "card")
    assert "monitored and secured" in terms


def test_approve_connects_all_mocked_connectors():
    blocks = act("consent.approve", user=UID)
    assert store.get(UID).connected is True
    assert "connected" in blocks[0]["text"].lower()


def test_meeting_booking_with_room():
    blocks = cmd("/asktpm create a meeting with @priya tomorrow 2pm with a booking room", UID)
    text = " ".join(b.get("text", "") for b in blocks)
    assert "priya@company.example" in text
    assert "Room:" in text and "Zoom:" in text
    assert any(b.get("model") for b in blocks if b["kind"] == "text"), "model badge expected"


def test_pr_check_not_ready():
    blocks = cmd("/asktpm check PR #4821 for merge rules", UID)
    text = " ".join(b.get("text", "") for b in blocks)
    assert "NOT READY" in text
    assert "Required approvals met" in text


def test_passcode_gate_redeem():
    blocks = cmd("/asktpm trigger jenkins release-build", UID)
    code_block = next(b for b in blocks if b["kind"] == "passcode")
    code = code_block["code"]
    assert re.fullmatch(r"\d{6}", code)

    # Wrong code -> rejected, nothing executed.
    bad = cmd("000000", UID)
    assert "didn't match" in bad[0]["text"]

    # Code is single-use: re-issuing then redeeming correctly works once.
    blocks = cmd("/asktpm trigger jenkins release-build", UID)
    code = next(b for b in blocks if b["kind"] == "passcode")["code"]
    ok = cmd(code, UID)
    assert "Build triggered" in ok[0]["text"]
    # Replaying the same code must fail.
    replay = cmd(code, UID)
    assert "passcode" not in "".join(b.get("kind", "") for b in replay)


def test_model_picker_persists_choice():
    blocks = cmd("/asktpm model", UID)
    assert any(b["kind"] == "model_picker" for b in blocks)
    act("model.set", "claude", user=UID)
    assert store.get(UID).model_pref == "claude"
    blocks = cmd("/asktpm what does Jira PROJ-123 say", UID)
    badges = [b.get("model") for b in blocks if b.get("model")]
    assert badges and all(m == "Claude" for m in badges)


def test_router_auto_tiers():
    assert router.pick_model("auto", "simple") in ("kimi-k3", "chatgpt")
    assert router.pick_model("auto", "complex") in ("claude", "qwen-27b")
    assert router.pick_model("qwen-27b", "simple") == "qwen-27b"


def test_real_pr_flow_asks_for_missing_slots():
    # No token in env for tests; ensure the flow prompts conversationally.
    os.environ.pop("GITHUB_TOKEN", None)
    store.reset("U-REAL")
    act("consent.approve", user="U-REAL")  # connect first: consent gate runs before routing
    blocks = cmd("/asktpm check-pr --real", "U-REAL", "tester")
    text = " ".join(b.get("text", "") for b in blocks)
    assert "personal access token" in text.lower()

    # Answer the token question with a fake token, then the repo question.
    blocks = cmd("ghp_" + "x" * 36, "U-REAL", "tester")
    assert any("which repo" in b.get("text", "").lower() for b in blocks)
    blocks = cmd("myorg/myrepo", "U-REAL", "tester")
    assert any("pr number" in b.get("text", "").lower() for b in blocks)
    # The PR-number step would hit the real network; cancel instead.
    blocks = cmd("/asktpm cancel", "U-REAL", "tester")
    assert "Cancelled" in blocks[0]["text"]


def test_token_never_echoed_or_logged():
    session = store.get("U-REAL")
    assert session.vault.get("github_token", "").startswith("ghp_")
    for entry in session.audit:
        assert "ghp_" not in str(entry.get("detail", "")), "token leaked into audit!"
