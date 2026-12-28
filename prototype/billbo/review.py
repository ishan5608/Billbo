"""The accountant's review desk: bulk accept or reject of flagged bills (with one-step undo), and the
"needs attention first" score that orders the client list.

Bulk actions reuse the single-bill paths (ledger.approve, workspace.void_bill) so the rules stay in one
place. Rejecting a bill only removes it from the books; nothing is filed. Standard library only.
"""
import json
import secrets

from . import db, workspace
from .agents import ledger
from .util import inr
from .workspace import Denied, Invalid

MAX_IDS = 200
UNDO_MINUTES = 15
ACTIONS = ("approve", "reject")
# The returns a deadline is for (TDS is not something Billbo prepares, and 2B is generated, not filed).
DEADLINE_RETURNS = {"DUE-GSTR1": "GSTR-1", "DUE-GSTR3B": "GSTR-3B"}


def _undo_key(acc_id):
    return f"bulk_undo:{acc_id}"


def _ids(raw):
    """A clean, de-duplicated list of bill ids, in the order given."""
    if not isinstance(raw, list) or not raw:
        raise Invalid("Pick at least one bill.")
    if len(raw) > MAX_IDS:
        raise Invalid(f"Pick at most {MAX_IDS} bills at a time.")
    out = []
    for x in raw:
        try:
            i = int(x)
        except (TypeError, ValueError):
            raise Invalid("Bill ids must be numbers.")
        if i not in out:
            out.append(i)
    return out


def _bulk_one(sess, bid, action, reason, results, undo, touched):
    """Accept or reject one bill of a bulk pass, recording its result, undo item and client count."""
    b = db.one("SELECT * FROM bills WHERE id=?", (bid,))
    try:
        o = workspace.owner_in_reach(sess, b["owner_id"] if b else 0)
    except Denied:
        results.append({"id": bid, "ok": False, "error": "Not one of your clients' bills."})
        return
    if b["status"] != "needs_review":
        results.append({"id": bid, "ok": False, "error": "Not waiting for review any more."})
        return
    if action == "approve":
        after = ledger.approve(bid)
    else:
        after = workspace.void_bill(o, bid, by="Accountant", reason="rejected in review: " + reason)
    undo.append({"id": bid, "owner_id": b["owner_id"], "status": b["status"], "problems": b["problems"],
                 "edited_ts": b["edited_ts"], "now": after["status"], "now_edited": after["edited_ts"]})
    touched[b["owner_id"]] = touched.get(b["owner_id"], 0) + 1
    results.append({"id": bid, "ok": True, "status": after["status"]})


def _bulk_finish(sess, action, reason, undo, touched):
    """Write one audit summary line per client and save the undo record; returns the undo token or None."""
    word = "accepted" if action == "approve" else "rejected"
    for oid, n in touched.items():  # one summary line per client, beside the per-bill lines
        db.audit(oid, "Accountant", f"bulk review: {n} bill{'s' if n != 1 else ''} {word}",
                 reason if action == "reject" else "")
    if not undo:
        return None
    token = secrets.token_hex(8)
    db.run("INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)", (_undo_key(sess["id"]), json.dumps(
        {"token": token, "ts": db.now(), "action": action, "items": undo})))
    return token


def bulk(sess, raw_ids, action, reason=""):
    """Accept or reject several bills from the review queue at once.

    Every bill is checked on its own (it must belong to one of this accountant's clients and still be
    waiting for review), so one bad id does not stop the rest. Returns per-bill results and an undo token.
    """
    if sess["role"] != "accountant":
        raise Denied("Only the accountant reviews bills.")
    if action not in ACTIONS:
        raise Invalid("Choose accept or reject.")
    reason = str(reason or "").strip()[:200]
    if action == "reject" and len(reason) < 3:
        raise Invalid("Say why these bills are rejected. The reason goes in each client's audit trail.")
    ids = _ids(raw_ids)
    results, undo, touched = [], [], {}
    # Hold the database lock for the whole pass so another request cannot change a bill half-way through.
    with db._lock:
        for bid in ids:
            _bulk_one(sess, bid, action, reason, results, undo, touched)
        token = _bulk_finish(sess, action, reason, undo, touched)
    done = sum(1 for r in results if r["ok"])
    return {"action": action, "done": done, "failed": len(results) - done, "results": results, "undo": token}


def undo(sess, token):
    """Put the bills of this accountant's last bulk action back in review, if nobody has changed them since."""
    if sess["role"] != "accountant":
        raise Denied("Only the accountant reviews bills.")
    with db._lock:
        raw = db.meta(_undo_key(sess["id"]))
        last = json.loads(raw) if raw else None
        if not last or not token or last["token"] != token:
            raise Invalid("There is nothing to undo. Only the last bulk action can be undone.")
        if db.now() - last["ts"] > UNDO_MINUTES * 60:
            raise Invalid(f"Undo is only possible for {UNDO_MINUTES} minutes after a bulk action.")
        restored, skipped = [], []
        for it in last["items"]:
            b = db.one("SELECT * FROM bills WHERE id=?", (it["id"],))
            try:
                workspace.owner_in_reach(sess, b["owner_id"] if b else 0)  # the client may have changed firms
            except Denied:
                skipped.append(it["id"])
                continue
            if (b["status"], b["edited_ts"]) != (it["now"], it["now_edited"]):  # changed since: leave it alone
                skipped.append(it["id"])
                continue
            db.run("UPDATE bills SET status=?, problems=?, edited_ts=? WHERE id=?",
                   (it["status"], it["problems"], it["edited_ts"], it["id"]))
            db.audit(b["owner_id"], "Accountant", "bill back in review (bulk action undone)", f"{b['party']} {b['invoice']}")
            restored.append(it["id"])
        db.run("DELETE FROM meta WHERE key=?", (_undo_key(sess["id"]),))
    return {"restored": restored, "skipped": skipped}


# ---------- which client needs the accountant first ----------

def next_deadline(owner_id, deadlines):
    """The nearest GST return date still ahead that this client has not filed for the period."""
    period = db.meta("period", "")
    filed = {r["return_type"] for r in db.rows("SELECT return_type FROM filings WHERE owner_id=? AND period=?",
                                               (owner_id, period))}
    ahead = [d for d in deadlines if d["id"] in DEADLINE_RETURNS and d["days_left"] >= 0
             and DEADLINE_RETURNS[d["id"]] not in filed]
    return min(ahead, key=lambda d: d["days_left"]) if ahead else None


def _plural(n):
    return "s" if n != 1 else ""


def _notice_term(c):
    n = c["notices"]
    if n:
        return 40 * n, "notice", "notice" if n == 1 else f"{n} notices", "bad"
    return None


def _question_term(c):
    n = c["questions"]
    if n:
        return 15 * n, "question", f"{n} question{_plural(n)} for you", "warn"
    return None


def _review_term(c):
    if c["review"]:
        return 10 * min(c["review"], 10), "review", f"{c['review']} to review", "warn"
    return None


def _credit_term(c):
    if c["at_risk"] >= 1:
        return min(40, int(c["at_risk"] // 1000) + 5), "credit", f"{inr(c['at_risk'])} at risk", "bad"
    return None


def _drafts_term(c):
    n = c["drafts"]
    if n:
        return 5 * n, "drafts", f"{n} draft{_plural(n)} waiting", "warn"
    return None


def _has_open_work(c):
    return c["review"] or c["notices"] or c["questions"] or (c["bills"] and not c["ready"])


def _deadline_term(c, deadline):
    if not (deadline and _has_open_work(c) and deadline["days_left"] <= 7):
        return None
    days = deadline["days_left"]
    if days == 0:
        when = "today"
    elif days == 1:
        when = "tomorrow"
    else:
        when = f"in {days} days"
    return 5 * (8 - days), "deadline", f"{DEADLINE_RETURNS[deadline['id']]} due {when}", "bad" if days <= 2 else "warn"


def attention(c, deadline=None):
    """(score, reasons) for one client row. Plain arithmetic, so the order is explainable: each reason
    shown is a term in the sum. Notices weigh most (they carry legal reply dates), then unanswered
    questions, bills in review, credit at risk, other drafts; a near deadline raises a client with open work."""
    terms = [_notice_term(c), _question_term(c), _review_term(c), _credit_term(c), _drafts_term(c),
             _deadline_term(c, deadline)]
    why, score = [], 0
    for term in terms:
        if term is None:
            continue
        points, kind, text, level = term
        score += points
        why.append({"kind": kind, "text": text, "level": level})
    return score, why


def client_counts(owner_id):
    """The counts the attention score needs that the client list did not already have."""
    r = db.one("SELECT SUM(kind='question' AND status='sent_to_accountant') AS questions, "
               "SUM(kind NOT IN ('question','notice_pack') AND status IN ('needs_vehicle','ready','sent_to_accountant')) "
               "AS drafts FROM drafts WHERE owner_id=?", (owner_id,))
    return {k: int(v or 0) for k, v in r.items()}


def rank(clients):
    """Most urgent first; ties by business name so the order is stable."""
    return sorted(clients, key=lambda c: (-c["attention"], c["business"].lower()))
