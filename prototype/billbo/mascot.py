"""Billbom's mood: what the floating octopus in the workspace shows.

Billbom controls itself (13 Dec): with every answer the AI Accountant agent picks its own mood, gesture and
speech-bubble line (advisor.split_mascot), and when the books change it is asked once, in the background, how it
feels about them now. Its choice holds until the books change again. Underneath sits mood(), computed in code from
the owner's own figures (no AI, no credits): what the mascot shows when Billbom has not chosen yet, when the AI is
off, or for owners without Billbo Ultra.
"""
import hashlib
import json
import threading
import time

from . import db, lyzr, plans, rules
from .agents import itc_guard, returns
from .util import inr

BACKGROUND = True      # tests switch this off: no agent calls from a background thread
ASK_EVERY = 600        # seconds: at most one background mood check per owner in this window
_asked = {}

OWNER_DUE = ("DUE-TDS", "DUE-GSTR1", "DUE-GSTR3B")  # dates the owner (or the accountant) must act on
SOON = 3  # days


def _are(n):
    """The plural ending for a count: 's are' for many, ' is' for one."""
    return 's are' if n > 1 else ' is'


def _when(days_left):
    """'today', 'in 1 day' or 'in N days'."""
    if days_left == 0:
        return "today"
    return f"in {days_left} day" + ("" if days_left == 1 else "s")


def _alerts(oid):
    """Reasons for the alert mood: credit at risk, owner deadlines due soon, GST notices with the accountant."""
    alert = []
    at_risk = itc_guard.reconcile(oid)["at_risk"]
    if at_risk:
        alert.append(f"{inr(at_risk)} of your credit is held back until suppliers report it.")
    for d in rules.deadlines():
        if d["id"] in OWNER_DUE and 0 <= d["days_left"] <= SOON:
            alert.append(f"{d['title']} {_when(d['days_left'])}.")
    notices = db.one("SELECT COUNT(*) AS n FROM drafts WHERE owner_id=? AND kind='notice_pack' AND status='sent_to_accountant'",
                     (oid,))["n"]
    if notices:
        alert.append(f"{notices} GST notice{_are(notices)} with your accountant.")
    return alert


def _waiting(oid):
    """Reasons for the thinking mood: bills, questions and e-way drafts waiting on someone."""
    waiting = []
    review = db.one("SELECT COUNT(*) AS n FROM bills WHERE owner_id=? AND status='needs_review'", (oid,))["n"]
    if review:
        waiting.append(f"{review} bill{_are(review)} waiting for your accountant's check.")
    questions = db.one("SELECT COUNT(*) AS n FROM drafts WHERE owner_id=? AND kind='question' AND status='sent_to_accountant'",
                       (oid,))["n"]
    if questions:
        waiting.append(f"{questions} question{_are(questions)} with your accountant.")
    eway = db.one("SELECT COUNT(*) AS n FROM drafts WHERE owner_id=? AND kind='eway' AND status='needs_vehicle'", (oid,))["n"]
    if eway:
        waiting.append("An e-way bill draft needs the vehicle number.")
    return waiting


def mood(owner):
    """{"mood": ready|thinking|happy|alert, "line": what Billbom says, "points": [every reason]}."""
    oid = owner["id"]
    alert = _alerts(oid)
    waiting = _waiting(oid)
    if alert:
        return {"mood": "alert", "line": alert[0] + (" And one more thing." if len(alert) + len(waiting) > 1 else ""),
                "points": alert + waiting}
    if waiting:
        return {"mood": "thinking", "line": waiting[0], "points": waiting}
    bills = db.one("SELECT COUNT(*) AS n FROM bills WHERE owner_id=? AND status='posted'", (oid,))["n"]
    if bills:
        return {"mood": "happy", "line": "All clear: your credit is safe and nothing is due in the next few days.", "points": []}
    return {"mood": "ready", "line": "Send me your first bill and I will keep an eye on your GST.", "points": []}


def basis(owner, code=None):
    """A fingerprint of the books Billbom looked at: when it changes, Billbom's last choice no longer holds."""
    code = code or mood(owner)
    s = returns.summary(owner["id"])
    n = db.one("SELECT COUNT(*) AS n, MAX(id) AS last FROM bills WHERE owner_id=?", (owner["id"],))
    d = db.one("SELECT COUNT(*) AS n, MAX(id) AS last FROM drafts WHERE owner_id=? AND status IN "
               "('needs_vehicle','ready','sent_to_accountant')", (owner["id"],))
    raw = json.dumps([code["points"], s["net_payable"], s["itc_safe"], s["itc_at_risk"], n["n"], n["last"], d["n"], d["last"]])
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def remember(owner, control):
    db.run("INSERT OR REPLACE INTO billbom_state(owner_id,mood,gesture,say,basis,ts) VALUES(?,?,?,?,?,?)",
           (owner["id"], control["mood"], control.get("gesture", "none"), control.get("say", ""), basis(owner), db.now()))


def state(owner):
    """What the mascot shows now: Billbom's own choice if the books have not changed since, else the computed mood."""
    code = mood(owner)
    row = db.one("SELECT * FROM billbom_state WHERE owner_id=?", (owner["id"],))
    if row and plans.is_ultra(owner) and row["basis"] == basis(owner, code):
        return dict(code, mood=row["mood"], line=row["say"] or code["line"], by="billbom", gesture=row["gesture"], since=row["ts"])
    return dict(code, by="rules", gesture="none", since=row["ts"] if row else 0)


def maybe_ask(owner, now_state):
    """The books changed (or Billbom never looked): let Billbom choose its own mood, in the background."""
    if (not BACKGROUND or now_state["by"] == "billbom" or not plans.is_ultra(owner)
            or not lyzr.enabled() or not lyzr.has_agent("master")):
        return False
    with _lock:
        if time.time() - _asked.get(owner["id"], 0) < ASK_EVERY:
            return False
        _asked[owner["id"]] = time.time()
    threading.Thread(target=_ask_now, args=(owner["id"],), name="billbom-mood", daemon=True).start()
    return True


_lock = threading.Lock()


def _ask_now(owner_id):
    from .agents import advisor
    owner = db.one("SELECT * FROM owners WHERE id=?", (owner_id,))
    try:
        advisor.mascot_mood(owner)
    except Exception as e:  # Lyzr down, or the choice failed the figure check: the computed mood stays
        db.audit(owner_id, advisor.MASTER, "could not choose its mood", f"{type(e).__name__}: {e}"[:160])
