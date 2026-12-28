"""Billbom's weekly digest: every Monday from 9:00 India time, Billbo Ultra owners get a short note from Billbom,
the AI Accountant, without asking: what changed since the last digest (new bills and sales, credit newly held back
or newly safe), the one thing to do first, the cash to keep aside for GST, and the coming due dates.

Every figure is worked out here in code (week_facts) by comparing the books with a snapshot saved with the last
digest. The master agent (MODE: digest) only writes it warmly in the owner's language, through advisor._ask's
figure check; if the AI is off, or its note fails a check, Billbo sends the plain version written here.

One digest per owner per ISO week, even across restarts: the week is claimed in the meta table before sending.
Owners say "/Billbom stop digest" / "/Billbom start digest" (or use the switch in Billbom's window), and
"/Billbom digest" shows this week's digest now. Billbo prepares; the accountant checks and files.

Demo: python -m billbo.digest --now [owner_id]   (send now)
      python -m billbo.digest --preview owner_id (print only, nothing sent or saved)
      python -m billbo.digest                    (run the Monday job as the scheduler would)
"""
import json
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone

from . import db, lyzr, outbox, plans, rules, scheduler
from .agents import advisor, itc_guard, returns
from .util import inr

IST = timezone(timedelta(hours=5, minutes=30))  # owners live in India, whatever clock the server runs on
SEND_HOUR = 9  # Monday, from 9:00 India time
CHECK_EVERY = 600  # seconds between scheduler checks; sending is idempotent, so a check costs nothing
AHEAD = 14  # days of due dates to show
OWNER_DUE = ("DUE-TDS", "DUE-GSTR1", "DUE-GSTR3B")  # dates the owner (or the accountant) must act on
KEY = "digest:{}"  # meta key per owner: {"off", "week" (last ISO week sent by the clock), "snap", "ts"}
BUTTONS = [{"label": "Review my month", "reply": "/Billbom review"},
           {"label": "What should I do first?", "reply": "/Billbom what should I do first this week?"},
           {"label": "Stop weekly digest", "reply": "/Billbom stop digest"}]
MODE = ("digest (the owner's weekly digest, sent by you on Monday morning without being asked. Write it warmly and "
        "briefly for a chat app, at most 160 words, no headings or tables: what changed this week, the ONE thing to do "
        "first, the cash to keep aside for GST, and the coming due dates. Use the WEEKLY DIGEST facts; copy figures "
        "exactly as written there. End with one line saying the accountant checks and files)")


# ---------- the clock ----------

def ist(now):
    return datetime.fromtimestamp(now, IST)


def week_of(now):
    y, w, _ = ist(now).isocalendar()
    return f"{y}-W{w:02d}"


def is_digest_time(now):
    d = ist(now)
    return d.weekday() == 0 and d.hour >= SEND_HOUR


# ---------- per-owner state, in the meta table (survives restarts) ----------

def _state(oid):
    try:
        return json.loads(db.meta(KEY.format(oid)) or "{}")
    except ValueError:
        return {}


def _save(oid, st):
    db.run("INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)", (KEY.format(oid), json.dumps(st)))


def _update(oid, **changes):
    with db._lock:  # read-change-write in one go, so the clock and a chat command cannot undo each other
        st = _state(oid)
        st.update(changes)
        _save(oid, st)
        return st


def is_on(owner):
    return plans.is_ultra(owner) and not _state(owner["id"]).get("off")


def set_on(owner_id, on):
    _update(owner_id, off=not on)
    db.audit(owner_id, advisor.MASTER, "weekly digest " + ("on" if on else "off"), "")
    return bool(on)


def _claim(oid, week):
    """Mark this week as sent before sending, so two checks (or a restart) never send it twice.
    Returns the week sent before (to give it back if sending fails), or False if not this owner's turn."""
    with db._lock:
        st = _state(oid)
        if st.get("off") or st.get("week") == week:
            return False
        before = st.get("week")
        st["week"] = week
        _save(oid, st)
        return before


# ---------- the facts: computed in code, the only figures the digest may use ----------

def snapshot(oid, now):
    """What the next digest compares against: which bills existed, and which credit was held back."""
    ids = [r["id"] for r in db.rows("SELECT id FROM bills WHERE owner_id=? AND status<>'void'", (oid,))]
    risk = {str(i["bill_id"]): i["at_risk"] for i in itc_guard.reconcile(oid)["issues"]}
    return {"bills": ids, "at_risk": risk, "ts": now}


def upcoming(today):
    """Due dates in the next AHEAD days (this month's, then next month's), at least the next one."""
    nxt = (today.replace(day=28) + timedelta(days=4)).replace(day=1)
    out = []
    for d in rules.deadlines(today) + rules.deadlines(nxt):
        left = (date.fromisoformat(d["date"]) - today).days
        if left >= 0:
            out.append(dict(d, days_left=left))
    return [d for d in out if d["days_left"] <= AHEAD] or out[:1]


def _when(n):
    if n == 0:
        return "today"
    if n == 1:
        return "tomorrow"
    return f"in {n} days"


def first_thing(f):
    """The one thing to do first, chosen in code: a due date in the next 3 days, then money held back, then bills
    nobody has checked, then the calendar."""
    soon = next((d for d in f["upcoming"] if d["id"] in OWNER_DUE and d["days_left"] <= 3), None)
    if f["waiting"] and soon:
        return (f"Ask your accountant to check the {f['waiting']} bill(s) waiting for them before {soon['title']} "
                f"({soon['label']}); until then they are not counted.")
    if soon:
        return (f"{soon['title']} is {_when(soon['days_left'])} ({soon['label']}): make sure your accountant has what "
                "they need" + (f", and keep {inr(f['cash'])} ready to pay." if f["cash"] else "."))
    if f["issues"]:
        i = max(f["issues"], key=lambda x: x["at_risk"])
        return (f"Ask {i['supplier']} to report invoice {i['invoice']} in their GSTR-1: {inr(i['at_risk'])} of your "
                "credit is held back until they do.")
    if f["waiting"]:
        return f"Ask your accountant to check the {f['waiting']} bill(s) waiting for them; until then they are not counted."
    due = next((d for d in f["upcoming"] if d["id"] in OWNER_DUE and d["days_left"] <= 7), None)
    if due:
        return f"Get ready for {due['title']} ({due['label']}): send me any sales or purchase bills still on your desk."
    return "Nothing urgent: keep sending me bills as they come, and I will watch your credit."


def week_facts(owner, now, prev=None):
    """Everything the digest says, as figures from code. prev: the snapshot saved with the last digest (or None)."""
    oid = owner["id"]
    today = ist(now).date()
    s, rec = returns.summary(oid), itc_guard.reconcile(oid)
    f = {"owner": owner["name"], "business": owner["business"], "period": s["period"],
         "monday": (today - timedelta(days=today.weekday())), "first": prev is None,
         "issues": rec["issues"], "at_risk": rec["at_risk"], "upcoming": upcoming(today),
         "waiting": s["bills_waiting_review"], "cash": s["net_payable"],
         # if every held-back invoice is reported in time, that credit comes off the tax too
         "cash_if_reported": max(s["output_tax"] - s["itc_safe"] - s["itc_at_risk"], 0)}
    if prev:
        seen = set(prev.get("bills") or [])
        new = db.rows("SELECT * FROM bills WHERE owner_id=? AND status<>'void' ORDER BY id", (oid,))
        new = [b for b in new if b["id"] not in seen]
        before, risk_now = prev.get("at_risk") or {}, {str(i["bill_id"]): i for i in rec["issues"]}
        safe_now = []
        for bid, amount in before.items():
            b = db.one("SELECT * FROM bills WHERE id=? AND owner_id=? AND status='posted'", (int(bid), oid))
            if b and bid not in risk_now:
                safe_now.append({"supplier": b["party"], "invoice": b["invoice"], "amount": amount})
        f.update(since=ist(prev.get("ts") or now).date(),
                 new_sales=[b for b in new if b["direction"] == "sale"],
                 new_purchases=[b for b in new if b["direction"] == "purchase"],
                 newly_at_risk=[i for k, i in risk_now.items() if k not in before],
                 newly_safe=safe_now)
    return f


def _day(d):
    return d.strftime("%a %d %b").replace(" 0", " ")


def changes_lines(f):
    if f["first"]:
        return ["This is your first weekly digest, so from next Monday I will show what changed during the week."]
    out = []
    ns, np_ = f["new_sales"], f["new_purchases"]
    if ns:
        out.append(f"{len(ns)} new sale(s): {inr(sum(b['taxable'] for b in ns))} before tax, "
                   f"GST {inr(sum(b['gst'] for b in ns))}.")
    if np_:
        out.append(f"{len(np_)} new purchase bill(s): {inr(sum(b['taxable'] for b in np_))} before tax, "
                   f"GST {inr(sum(b['gst'] for b in np_))}.")
    for i in f["newly_at_risk"]:
        out.append(f"Credit newly held back: {inr(i['at_risk'])} on {i['supplier']} invoice {i['invoice']} ({i['reason']}).")
    for x in f["newly_safe"]:
        out.append(f"{x['supplier']} reported invoice {x['invoice']}: {inr(x['amount'])} of credit is now safe.")
    return out or ["No new bills, and no change in your credit."]


def facts_text(f):
    """The WEEKLY DIGEST block the agent writes from (and the number check checks against)."""
    lines = [f"WEEKLY DIGEST for {f['owner']} ({f['business']}), week of {_day(f['monday'])}. Returns period: {f['period']}."]
    lines.append("CHANGES " + ("(first digest, nothing to compare with):" if f["first"] else f"SINCE THE LAST DIGEST ({_day(f['since'])}):"))
    lines += ["  " + x for x in changes_lines(f)]
    lines.append(f"DO THIS FIRST: {first_thing(f)}")
    lines.append(f"CASH TO KEEP ASIDE FOR GST (draft GST to pay for {f['period']}): {inr(f['cash'])}.")
    if f["at_risk"] and f["cash_if_reported"] < f["cash"]:
        lines.append(f"  If suppliers report the held-back credit in time, it could drop to {inr(f['cash_if_reported'])}.")
    if f["waiting"]:
        lines.append(f"BILLS WAITING FOR THE ACCOUNTANT'S CHECK (not counted yet): {f['waiting']}.")
    lines.append("COMING DUE DATES:")
    lines += [f"  {d['label']}: {d['title']} ({_when(d['days_left'])})." for d in f["upcoming"]]
    return "\n".join(lines)


def plain_text(f):
    """The digest written by code: what is sent when the AI is off or its note fails a check."""
    out = [f"Namaskara {f['owner']}! Your weekly digest from Billbom, week of {_day(f['monday'])}.", ""]
    out.append("This week:" if f["first"] else f"Since my last digest ({_day(f['since'])}):")
    out += ["- " + x for x in changes_lines(f)]
    out += ["", "Do this first: " + first_thing(f), "",
            f"Cash to keep aside for GST: {inr(f['cash'])} (draft GST to pay for {f['period']})."
            + (f" If suppliers report the held-back credit in time, it could drop to {inr(f['cash_if_reported'])}."
               if f["at_risk"] and f["cash_if_reported"] < f["cash"] else ""), "", "Coming up:"]
    out += [f"- {d['label']}: {d['title']} ({_when(d['days_left'])})" for d in f["upcoming"]]
    out += ["", "I prepare; your accountant checks and files."]
    return "\n".join(out)


def compose(owner, f):
    """(text, mascot control or None, written by AI?). The AI writes it if it can do so safely; code otherwise."""
    if not (lyzr.enabled() and lyzr.has_agent("master")):
        return plain_text(f), None, False
    fact_text = facts_text(f) + "\n\nBACKGROUND (the books right now):\n" + advisor.facts(owner)
    try:
        text, control = advisor._ask("master", owner, "Write my weekly digest.", MODE, owner["lang"], fact_text)
    except (advisor.Escalate, lyzr.LyzrError) as e:  # FigureError is a LyzrError: a figure it made up, twice
        db.audit(owner["id"], advisor.MASTER, "weekly digest written by code instead", str(e)[:120])
        return plain_text(f), None, False
    if f["cash"] and not lyzr.numbers(inr(f["cash"])) <= lyzr.numbers(text):  # the one figure it must not leave out
        db.audit(owner["id"], advisor.MASTER, "weekly digest written by code instead", "AI note left out the cash to keep aside")
        return plain_text(f), None, False
    return text, control, True


def send(owner, now=None, push=True, save=True):
    """Write this week's digest and put it in Billbom's thread. push: also deliver it to the owner's phones (the
    clock; a chat command's reply already goes back the way the question came). Returns the reply."""
    from .agents.orchestrator import AI, say
    now = time.time() if now is None else now
    oid = owner["id"]
    f = week_facts(owner, now, _state(oid).get("snap"))
    text, control, by_ai = compose(owner, f)
    # the AI already wrote it in the owner's language; the plain version goes through the Reply Writer like any reply
    reply = say(oid, text, advisor.MASTER + (AI if by_ai else ""), translate=not by_ai, buttons=BUTTONS, kind="billbom")
    advisor._said(reply, owner, control)
    if push:
        reply["sent_to"] = outbox.deliver(oid, reply["text"], BUTTONS)
    if save:
        _update(oid, snap=snapshot(oid, now), ts=now)
    db.audit(oid, advisor.MASTER, "weekly digest sent" + (" by AI" if by_ai else ""), reply["text"][:80])
    return reply


def job(now):
    """The scheduler's check: on Monday from 9:00, one digest per Ultra owner (digest on) per week."""
    if not is_digest_time(now):
        return "not Monday 9:00 yet"
    week, sent = week_of(now), []
    for o in db.rows("SELECT * FROM owners WHERE plan='ultra' ORDER BY id"):
        before = _claim(o["id"], week)
        if before is False:
            continue
        try:
            send(o, now)
            sent.append(o["id"])
        # give the week back, so the next check tries again
        except Exception as e:  # noqa: BLE001
            _update(o["id"], week=before)
            db.audit(o["id"], advisor.MASTER, "weekly digest failed, will retry", f"{type(e).__name__}: {e}"[:120])
    return {"week": week, "sent": sent}


scheduler.every("weekly_digest", CHECK_EVERY, job)


# ---------- the owner's words: /Billbom digest, stop digest, start digest ----------

STOP = re.compile(r"^\W*(stop|pause|turn off|switch off|no more|unsubscribe)\b.*\bdigests?\b|\bdigests?\s+off\W*$", re.I)
START = re.compile(r"^\W*(start|resume|turn on|switch on|subscribe)\b.*\bdigests?\b|\bdigests?\s+on\W*$", re.I)
SHOW = re.compile(r"\bdigests?\b", re.I)


def command(owner, q):
    """Replies for a digest command after /Billbom (Ultra owners), or None if the message is not about the digest."""
    from .agents.orchestrator import say
    oid, q = owner["id"], q.strip()
    if len(q) > 80 or not SHOW.search(q):
        return None
    if STOP.search(q):
        set_on(oid, False)
        return [say(oid, "Done: no more Monday digests from me. Say '/Billbom start digest' any time to have them back, "
                    "or '/Billbom digest' to see this week's.", advisor.MASTER,
                    buttons=[{"label": "Start weekly digest", "reply": "/Billbom start digest"}])]
    if START.search(q):
        set_on(oid, True)
        return [say(oid, "Done: every Monday from 9:00 I will send you what changed in the week, what to do first, the "
                    "cash to keep aside for GST and the coming due dates.", advisor.MASTER,
                    buttons=[{"label": "Show this week's digest", "reply": "/Billbom digest"}])]
    return [send(owner, push=False)]  # "send me this week's digest": on demand, back the way it was asked


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--preview" in args:
        o = db.one("SELECT * FROM owners WHERE id=?", (int(args[args.index("--preview") + 1]),))
        print(plain_text(week_facts(o, time.time(), _state(o["id"]).get("snap"))))
    elif "--now" in args:
        ids = [int(a) for a in args if a.isdigit()]
        owners = (db.rows("SELECT * FROM owners WHERE id IN (%s)" % ",".join("?" * len(ids)), ids) if ids
                  else db.rows("SELECT * FROM owners WHERE plan='ultra' ORDER BY id"))
        for o in owners:
            if not plans.is_ultra(o):
                print(f"--- {o['name']} is not on Billbo Ultra: no digest.")
                continue
            r = send(o)
            print(f"--- {o['name']} ({r['agent']}), sent to: {', '.join(r.get('sent_to') or []) or 'web chat only'}\n{r['text']}\n")
        if not owners:
            print("No such owner.")
    else:
        print(job(time.time()))
