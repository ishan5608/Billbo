"""Due-date nudges: Billbo reminds each owner before GSTR-1 and GSTR-3B fall due, without being asked.

Every fact in a nudge comes from code: the due date from the rule cards (rules.deadlines), the draft tax and
credit from returns.summary and the ITC Guard. Billbo prepares; the accountant files.

When: 3 days before a due date, and again the day before (or on the day, if Billbo was off the day before).
Only between 9:00 and 20:00 India time, never twice for the same return, due date and step: each sent nudge
is claimed as a 'nudge:...' key in the meta table first. A demo reset clears meta along with the chats, so a
fresh demo gets fresh nudges. Owners switch them off with 'stop reminders' (or in Business and phone).

Demo:  python -m billbo.nudges                  what would go out now (sends nothing)
       python -m billbo.nudges --now            send what is due now, even outside 9:00-20:00
       python -m billbo.nudges --now --today 2026-12-17   as if it were that day (10:00 India time)
       python -m billbo.nudges --owner 1        send owner 1 the reminder for their next due date, now
"""
import re
import sys
from datetime import date, datetime, timedelta, timezone

from . import db, outbox, plans, rules, scheduler
from .agents import returns
from .util import inr

AGENT = "Reminders"
IST = timezone(timedelta(hours=5, minutes=30))
SEND_FROM, SEND_UNTIL = 9, 20  # India time; nobody wants a tax reminder at night
EVERY = 600  # check every 10 minutes; cheap, and a nudge goes out soon after 9:00
FORMS = {"DUE-GSTR1": "GSTR-1", "DUE-GSTR3B": "GSTR-3B"}  # the returns Billbo drafts; TDS and 2B are not filings Billbo prepares
STEPS = ((1, "1d"), (3, "3d"))  # (days before or fewer, step key): the nearest step wins
DEMO_GAP = 60  # seconds between two "send me one now" nudges for one owner
# "stop reminders", "turn off due date reminders", "start reminders", "resume nudges" ... (no yes/no words,
# so an open question like "send the supplier reminder?" is never answered by accident)
COMMAND = re.compile(r"^\s*(stop|pause|mute|turn off|switch off|start|resume|unmute|turn on|switch on)\s+"
                     r"(?:the\s+|my\s+|all\s+|due[- ]?date\s+)*(reminders?|nudges?)\s*[.!]*\s*$", re.I)
_ON_WORDS = ("start", "resume", "unmute", "turn on", "switch on")


def india(now):
    return datetime.fromtimestamp(now, IST)


def quiet(now):
    """True outside 9:00-20:00 India time."""
    return not (SEND_FROM <= india(now).hour < SEND_UNTIL)


def step(days_left):
    for days, key in STEPS:
        if 0 <= days_left <= days:
            return key
    return None


def filing_deadlines(today):
    """GSTR-1 and GSTR-3B due dates still ahead (or today): this month's, then next month's.
    Each: {"id", "form", "date" (a date), "days_left", "period" (the month the return is for)}."""
    nxt = (today.replace(day=28) + timedelta(days=4)).replace(day=1)
    out = []
    for month_start in (today.replace(day=1), nxt):
        for d in rules.deadlines(month_start):
            due = date.fromisoformat(d["date"])
            if d["id"] in FORMS and due >= today:
                out.append({"id": d["id"], "form": FORMS[d["id"]], "date": due, "days_left": (due - today).days,
                            "period": db.demo_period(month_start).strftime("%B %Y")})
    return sorted(out, key=lambda d: d["date"])


def wants(owner):
    """Reminders are on unless the owner switched them off (NULL counts as on: owners from before the column)."""
    return owner.get("reminders") is None or bool(owner["reminders"])


def filed(owner_id, form, period):
    return db.one("SELECT filed_by FROM filings WHERE owner_id=? AND return_type=? AND period=?",
                  (owner_id, form, period))


def _when(d):
    day = f"{d['date']:%A} {d['date'].day} {d['date']:%b}"
    n = d["days_left"]
    if n == 0:
        return f"today, {day}"
    if n == 1:
        return f"tomorrow, {day}"
    return f"in {n} days, on {day}"


def _tax_line(s):
    if s["net_payable"] > 0:
        return f"Draft tax to pay: {inr(s['net_payable'])}."
    if s["output_tax"]:
        return "Draft tax to pay: none. Your credit covers the tax on your sales."
    return "Draft tax to pay: none. There is no tax on sales in the draft yet."


def _sales_line(s):
    k = s["sales_invoices"]
    if not k:
        return "No sales invoices in the draft yet. If you sold anything, send me the bills."
    return f"Draft sales: {k} invoice{'' if k == 1 else 's'}, {inr(s['sales_taxable'])} before tax."


def _draft_lines(owner, d, s):
    """Lines about the draft Billbo holds, when it is for this return's month."""
    if s["period"] != d["period"]:
        return []
    if d["id"] != "DUE-GSTR3B":
        lines = [_sales_line(s)]
    else:
        lines = [_tax_line(s)]
        if plans.is_plus(owner) and s["itc_at_risk"]:
            lines.append(f"{inr(s['itc_at_risk'])} of credit is held back until your suppliers report their bills.")
    n = s["bills_waiting_review"]
    if n:
        lines.append(f"{n} bill{' is' if n == 1 else 's are'} still waiting for your accountant's check "
                     "and not counted yet.")
    return lines


def _accountant_line(owner):
    firm = db.one("SELECT name FROM accountants WHERE id=?", (owner["accountant_id"],)) if owner["accountant_id"] else None
    if firm:
        return f"Your accountant at {firm['name']} has the draft and files it. I do not file anything."
    return "You have no accountant yet. Choose one under Business and phone, so someone checks and files."


def _buttons(owner):
    buttons = [{"label": "What am I signing?", "reply": "summary"}]
    if plans.is_plus(owner):
        buttons.append({"label": "Is my credit safe?", "reply": "credit"})
    if plans.is_ultra(owner):
        buttons.append({"label": "Ask Billbom", "reply": "/Billbom what should I do before this due date?"})
    buttons.append({"label": "All due dates", "reply": "due"})
    if not plans.is_plus(owner):
        buttons.append({"label": "What does Plus add?", "reply": "plan"})
    return buttons


def message(owner, d):
    """(text, buttons) for one nudge. Numbers only from the rule cards and the drafted summary."""
    lines = [f"Reminder: {d['form']} for {d['period']} is due {_when(d)}."]
    lines += _draft_lines(owner, d, returns.summary(owner["id"]))
    if d["id"] == "DUE-GSTR3B" and d["days_left"] <= 1:
        lines.append(f"A late GSTR-3B costs {inr(rules.value('LATEFEE-3B'))} a day in late fee, plus interest.")
    lines.append(_accountant_line(owner))
    lines.append("Type 'stop reminders' to turn these off.")
    return "\n".join(lines), _buttons(owner)


def due_now(now, today=None):
    """[(owner, deadline, meta key)] that should go out at `now`, ignoring quiet hours. Sends nothing."""
    today = today or india(now).date()
    out = []
    for d in filing_deadlines(today):
        key_step = step(d["days_left"])
        if not key_step:
            continue
        for owner in db.rows("SELECT * FROM owners ORDER BY id"):
            key = f"nudge:{owner['id']}:{d['form']}:{d['date'].isoformat()}:{key_step}"
            if wants(owner) and not filed(owner["id"], d["form"], d["period"]) and db.meta(key) is None:
                out.append((owner, d, key))
    return out


def _claim(key, now):
    """Mark a nudge as sent before sending it, atomically, so two clocks (the server and the CLI) never both send."""
    with db._lock:
        cur = db.conn().execute("INSERT OR IGNORE INTO meta(key,value) VALUES(?,?)", (key, str(now)))
        db.conn().commit()
        return cur.rowcount == 1


def _send(owner, d, key, now):
    if not _claim(key, now):
        return None
    try:
        text, buttons = message(owner, d)
        return outbox.push(owner["id"], text, AGENT, buttons=buttons)
    except Exception:
        db.run("DELETE FROM meta WHERE key=?", (key,))  # not sent: let the next tick try again
        raise


def check(now, any_hour=False, today=None):
    """The scheduler job: send every nudge that is due. Idempotent; safe to run as often as you like."""
    if quiet(now) and not any_hour:
        return {"sent": 0, "quiet_hours": True}
    sent = [key for owner, d, key in due_now(now, today) if _send(owner, d, key, now)]
    return {"sent": len(sent), "keys": sent}


def send_next(owner_id, now):
    """Demo and 'remind me now': send this owner the reminder for their next unfiled due date, at any hour.
    It does not count as a scheduled nudge, so the real ones still go out. Returns the reply, or None."""
    owner = db.one("SELECT * FROM owners WHERE id=?", (owner_id,))
    last = db.meta(f"nudge-demo:{owner_id}")
    if not owner or (last and now - float(last) < DEMO_GAP):
        return None
    d = next((d for d in filing_deadlines(india(now).date())
              if not filed(owner_id, d["form"], d["period"])), None)
    if not d:
        return None
    db.run("INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)", (f"nudge-demo:{owner_id}", str(now)))
    text, buttons = message(owner, d)
    return outbox.push(owner_id, text, AGENT, buttons=buttons)


def command(text):
    """True for 'start reminders', False for 'stop reminders', None for anything else."""
    m = COMMAND.match(text or "")
    return None if not m else m.group(1).lower() in _ON_WORDS


def set_reminders(owner_id, on, by="Owner"):
    """Switch due-date nudges on or off for one owner. Returns the reply to show them."""
    db.run("UPDATE owners SET reminders=? WHERE id=?", (1 if on else 0, owner_id))
    db.audit(owner_id, by, "due-date reminders " + ("on" if on else "off"))
    if on:
        return ("Due-date reminders are on. I will remind you 3 days before GSTR-1 and GSTR-3B are due, and "
                "again the day before, between 9 am and 8 pm.")
    return ("Due-date reminders are off. I will not message you first about due dates. Type 'due' any time to "
            "see them, or 'start reminders' to turn reminders back on.")


scheduler.every("due-nudges", EVERY, check)


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="python -m billbo.nudges", description="Billbo's due-date reminders.")
    ap.add_argument("--now", action="store_true", help="send what is due now, even outside 9:00-20:00")
    ap.add_argument("--today", help="pretend it is this day (YYYY-MM-DD), 10:00 India time")
    ap.add_argument("--owner", type=int, help="send this owner the reminder for their next due date now")
    a = ap.parse_args(argv)
    now = datetime.now(IST).timestamp()
    today = None
    if a.today:
        today = date.fromisoformat(a.today)
        now = datetime(today.year, today.month, today.day, 10, tzinfo=IST).timestamp()
    if a.owner:
        r = send_next(a.owner, now)
        print(r["text"] if r else "Nothing sent: unknown owner, nothing left to file, or sent in the last minute.")
        return
    if a.now:
        r = check(now, any_hour=True, today=today)
        print(f"Sent {r['sent']} reminder(s)." + "".join("\n  " + k for k in r["keys"]))
        return
    todo = due_now(now, today)
    print(f"India time {india(now):%d %b %Y %H:%M}" + (" (quiet hours: the server waits until 9:00)" if quiet(now) else ""))
    for owner, d, _ in todo:
        print(f"- {owner['name']} ({owner['business']}): {d['form']} due {d['date']:%d %b}, {d['days_left']} day(s) left")
    print(f"{len(todo)} reminder(s) due. Run with --now to send them." if todo else "No reminders due right now.")


if __name__ == "__main__":
    main(sys.argv[1:])
