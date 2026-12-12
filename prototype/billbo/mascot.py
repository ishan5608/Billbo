"""Billbom's mood: what the floating mascot in the workspace shows when nobody is talking to it.

Computed in code from the owner's own figures (no AI, no credits), so the mascot can check the business
every minute. The four moods match the four creatures (web/mascot): ready = lobster, thinking = octopus,
happy = sea turtle, alert = pufferfish. When the owner chats with Billbom the page switches to the v2 set.
"""
from . import db, rules
from .agents import itc_guard
from .util import inr

OWNER_DUE = ("DUE-TDS", "DUE-GSTR1", "DUE-GSTR3B")  # dates the owner (or the accountant) must act on
SOON = 3  # days


def mood(owner):
    """{"mood": ready|thinking|happy|alert, "line": what Billbom says, "points": [every reason]}."""
    oid = owner["id"]
    alert, waiting = [], []
    at_risk = itc_guard.reconcile(oid)["at_risk"]
    if at_risk:
        alert.append(f"{inr(at_risk)} of your credit is held back until suppliers report it.")
    for d in rules.deadlines():
        if d["id"] in OWNER_DUE and 0 <= d["days_left"] <= SOON:
            when = "today" if d["days_left"] == 0 else f"in {d['days_left']} day" + ("" if d["days_left"] == 1 else "s")
            alert.append(f"{d['title']} {when}.")
    notices = db.one("SELECT COUNT(*) AS n FROM drafts WHERE owner_id=? AND kind='notice_pack' AND status='sent_to_accountant'",
                     (oid,))["n"]
    if notices:
        alert.append(f"{notices} GST notice{'s are' if notices > 1 else ' is'} with your accountant.")
    review = db.one("SELECT COUNT(*) AS n FROM bills WHERE owner_id=? AND status='needs_review'", (oid,))["n"]
    if review:
        waiting.append(f"{review} bill{'s are' if review > 1 else ' is'} waiting for your accountant's check.")
    questions = db.one("SELECT COUNT(*) AS n FROM drafts WHERE owner_id=? AND kind='question' AND status='sent_to_accountant'",
                       (oid,))["n"]
    if questions:
        waiting.append(f"{questions} question{'s are' if questions > 1 else ' is'} with your accountant.")
    eway = db.one("SELECT COUNT(*) AS n FROM drafts WHERE owner_id=? AND kind='eway' AND status='needs_vehicle'", (oid,))["n"]
    if eway:
        waiting.append("An e-way bill draft needs the vehicle number.")
    if alert:
        return {"mood": "alert", "line": alert[0] + (" And one more thing." if len(alert) + len(waiting) > 1 else ""),
                "points": alert + waiting}
    if waiting:
        return {"mood": "thinking", "line": waiting[0], "points": waiting}
    bills = db.one("SELECT COUNT(*) AS n FROM bills WHERE owner_id=? AND status='posted'", (oid,))["n"]
    if bills:
        return {"mood": "happy", "line": "All clear: your credit is safe and nothing is due in the next few days.", "points": []}
    return {"mood": "ready", "line": "Send me your first bill and I will keep an eye on your GST.", "points": []}
