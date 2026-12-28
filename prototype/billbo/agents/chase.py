"""Supplier chase: one tap to remind a supplier who has not reported a bill in GSTR-2B (credit at risk).

Billbo drafts the reminder (the Lyzr Supplier Reminder agent, number-checked, or Billbo's own template),
shows it to the owner, and sends it to the supplier's WhatsApp only when the owner taps Send (or types yes).
Every draft is a row in `drafts` (kind 'supplier_reminder') with status drafted / sent / dismissed, so the
same reminder is never sent twice. Buttons send short commands that this module reads without any AI:
    chase                      list the suppliers to chase
    chase <GSTIN or name>      draft a reminder for that supplier
    send reminder <id>         send it (the owner's explicit yes)
    edit reminder <id>         the owner rewrites it
    skip reminder <id>         not now
"""
import json
import re
import urllib.parse

from .. import db, plans
from ..util import inr
from . import itc_guard

AGENT = "Supplier Chase"
KIND = "supplier_reminder"
PENDING = ("reminder_send", "reminder_edit", "supplier_phone")  # owner-pending states this module answers

COMMAND = re.compile(r"^(send|edit|skip) reminder (\d+)$")
CHASE = re.compile(r"^chase(?:\s(.+))?$")
YES = ("yes", "y", "ok", "okay", "send", "send it", "haan", "ha", "haan bhejo", "bhejo", "bhej do", "houdu", "kalisi")
NO = ("no", "n", "not now", "cancel", "stop", "nahi", "mat bhejo", "beda", "later")


def _say(owner_id, text, buttons=None, translate=True):
    from .orchestrator import say  # late import: the orchestrator imports this module
    return say(owner_id, text, AGENT, translate=translate, buttons=buttons)


# ---------- phones and WhatsApp ----------

def clean_phone(text):
    """The first phone number in a message, as WhatsApp wants it (country code, digits only), or None.
    '98450 12345' and '098450-12345' become '919845012345'; '+44 7700 900123' stays international."""
    for m in re.finditer(r"\+?\d[\d\s()-]{8,17}\d", text or ""):
        raw = m.group(0)
        d = re.sub(r"\D", "", raw)
        if len(d) == 10 and d[0] in "6789":
            return "91" + d
        if len(d) == 11 and d[0] == "0" and d[1] in "6789":
            return "91" + d[1:]
        if len(d) == 12 and d.startswith("91") and d[2] in "6789":
            return d
        if raw.startswith("+") and 11 <= len(d) <= 15:
            return d
    return None


def whatsapp_on():
    """Is any WhatsApp connection (Meta, Twilio or 360dialog) switched on, so Billbo can send at all?"""
    from .. import dialog360, twilio_wa, whatsapp
    for mod in (whatsapp, twilio_wa, dialog360):
        try:
            if mod.enabled():
                return True
        except Exception:  # noqa: BLE001 - a half-set-up provider counts as off
            pass
    return False


def wa_link(phone, text):
    """A link that opens WhatsApp on the owner's own phone with the reminder typed in, ready to send."""
    return f"https://wa.me/{phone or ''}?text=" + urllib.parse.quote(text)


def _party(owner_id, gstin):
    return db.one("SELECT * FROM parties WHERE owner_id=? AND gstin=? ORDER BY kind='supplier' DESC, id LIMIT 1",
                  (owner_id, gstin))


def save_phone(owner_id, gstin, supplier, phone, by="Owner"):
    """Remember the supplier's WhatsApp number on their party card (adding the card if there is none)."""
    shown = "+" + phone
    p = _party(owner_id, gstin)
    if p:
        db.run("UPDATE parties SET phone=? WHERE id=?", (shown, p["id"]))
    else:
        db.run("INSERT INTO parties(owner_id,kind,name,gstin,alias,phone,city,ts) VALUES(?,?,?,?,?,?,?,?)",
               (owner_id, "supplier", supplier[:80], gstin, "", shown, "", db.now()))
    db.audit(owner_id, by, "supplier phone saved", f"{supplier} {_masked(phone)}")


def _masked(phone):
    return phone[:-5] + "xxxxx" if phone and len(phone) > 6 else "?"


# ---------- who to chase, and the drafts ----------

def _load(row):
    if not row:
        return None
    row = dict(row)
    row["payload"] = json.loads(row["payload"] or "{}")
    return row


def get(owner_id, draft_id):
    return _load(db.one("SELECT * FROM drafts WHERE id=? AND owner_id=? AND kind=?", (int(draft_id), owner_id, KIND)))


def _latest(owner_id, gstin, status):
    for r in db.rows("SELECT * FROM drafts WHERE owner_id=? AND kind=? AND status=? ORDER BY id DESC",
                     (owner_id, KIND, status)):
        d = _load(r)
        if d["payload"].get("gstin") == gstin:
            return d
    return None


def last_sent(owner_id, gstin):
    """When the owner last sent this supplier a reminder (a timestamp), or None."""
    sent = _latest(owner_id, gstin, "sent")
    return sent["payload"].get("sent_ts") if sent else None


def suppliers(owner_id):
    """Each supplier with credit at risk: invoices, amount, phone on file, and the last reminder sent."""
    out = {}
    for i in itc_guard.reconcile(owner_id)["issues"]:
        s = out.setdefault(i["gstin"], {"supplier": i["supplier"], "gstin": i["gstin"], "invoices": [], "at_risk": 0})
        s["invoices"].append(i["invoice"])
        s["at_risk"] += i["at_risk"]
    for s in out.values():
        p = _party(owner_id, s["gstin"])
        s["phone"] = (p or {}).get("phone") or ""
        s["last_sent"] = last_sent(owner_id, s["gstin"])
    return sorted(out.values(), key=lambda s: -s["at_risk"])


def draft(owner, gstin):
    """The reminder for one supplier: the open draft if it still covers the same invoices, else a new one.
    Returns the draft (payload: supplier, gstin, invoices, at_risk, text, by) or None if nothing is at risk."""
    oid = owner["id"]
    issues = itc_guard.supplier_issues(oid, gstin)
    if not issues:
        return None
    invoices = [i["invoice"] for i in issues]
    open_ = _latest(oid, gstin, "drafted")
    if open_ and open_["payload"].get("invoices") == invoices:
        return open_  # keep it (and any edit the owner made) instead of drafting again
    if open_:
        db.run("UPDATE drafts SET status='dismissed' WHERE id=?", (open_["id"],))  # the invoices changed
    text = itc_guard.reminder_ai(owner, issues, owner["lang"])
    by = "Lyzr" if text else "Billbo"
    text = text or itc_guard.reminder_text(owner, issues)
    payload = {"supplier": issues[0]["supplier"], "gstin": gstin, "invoices": invoices,
               "at_risk": sum(i["at_risk"] for i in issues), "text": text, "by": by}
    did = db.run("INSERT INTO drafts(owner_id,kind,payload,status,ts) VALUES(?,?,?,?,?)",
                 (oid, KIND, json.dumps(payload, ensure_ascii=False), "drafted", db.now()))
    db.audit(oid, itc_guard.AGENT, "supplier reminder drafted", f"{payload['supplier']} ({by})")
    return get(oid, did)


def _set(draft_id, status=None, **payload):
    with db._lock:
        row = db.one("SELECT payload FROM drafts WHERE id=?", (draft_id,))
        p = json.loads(row["payload"] or "{}")
        p.update(payload)
        db.run("UPDATE drafts SET payload=?" + (", status=?" if status else "") + " WHERE id=?",
               (json.dumps(p, ensure_ascii=False),) + ((status,) if status else ()) + (draft_id,))


def edit(owner_id, draft_id, text, by="Owner"):
    """The owner's own words replace the draft. They are the owner's, so not number-checked; Billbo only
    points out an invoice number that went missing."""
    d = get(owner_id, draft_id)
    text = (text or "").strip()[:1500]
    if not d or d["status"] == "sent" or not text or text == d["payload"]["text"]:
        return d
    _set(d["id"], text=text, by="Owner")
    db.audit(owner_id, by, "supplier reminder edited", d["payload"]["supplier"])
    return get(owner_id, draft_id)


def send(owner, draft_id, phone=None, by="Owner"):
    """Send one draft to the supplier's WhatsApp. Only ever called on the owner's explicit Send / yes.
    Returns {"status": sent | already_sent | resolved | no_phone | no_whatsapp | failed | missing, ...}."""
    oid = owner["id"]
    d = get(oid, draft_id)
    if not d:
        return {"status": "missing"}
    p = d["payload"]
    out = {"status": None, "draft_id": d["id"], "supplier": p["supplier"], "text": p["text"]}
    if d["status"] in ("sent", "sending"):
        return dict(out, status="already_sent", sent_ts=p.get("sent_ts"))
    still = {i["invoice"] for i in itc_guard.supplier_issues(oid, p["gstin"])}
    if not still & set(p["invoices"]):  # the supplier reported them since the draft was made
        _set(d["id"], "dismissed")
        return dict(out, status="resolved")
    if phone:
        save_phone(oid, p["gstin"], p["supplier"], phone, by)
    number = clean_phone((_party(oid, p["gstin"]) or {}).get("phone") or "")
    out["phone"] = number
    if not number:
        return dict(out, status="no_phone")
    out["link"] = wa_link(number, p["text"])
    if not whatsapp_on():
        db.audit(oid, AGENT, "reminder not sent: WhatsApp is not set up", p["supplier"])
        return dict(out, status="no_whatsapp")
    with db._lock:  # a double tap must not send twice: claim the draft first
        if db.one("SELECT status FROM drafts WHERE id=?", (d["id"],))["status"] in ("sent", "sending"):
            return dict(out, status="already_sent", sent_ts=get(oid, d["id"])["payload"].get("sent_ts"))
        db.run("UPDATE drafts SET status='sending' WHERE id=?", (d["id"],))
    from .. import outbox
    # The supplier gets it from Billbo's WhatsApp number, so it says plainly whose message it is.
    body = f"Message from {owner['business']} (sent through Billbo):\n\n{p['text']}"
    if outbox._send_whatsapp(number, body):
        now = db.now()
        _set(d["id"], "sent", sent_ts=now, sent_to=number, sent_by=by)
        db.audit(oid, AGENT, "supplier reminder sent on WhatsApp", f"{p['supplier']} {_masked(number)}, by {by}")
        return dict(out, status="sent", sent_ts=now)
    _set(d["id"], "drafted")
    db.audit(oid, AGENT, "supplier reminder could not be sent", p["supplier"])
    return dict(out, status="failed")


def dismiss(owner_id, draft_id):
    d = get(owner_id, draft_id)
    if d and d["status"] == "drafted":
        _set(d["id"], "dismissed")
        db.audit(owner_id, AGENT, "supplier reminder not sent (owner said not now)", d["payload"]["supplier"])
    return d


# ---------- the chat ----------

def _when(ts):
    import time
    if not ts:
        return "just now"
    return time.strftime("%d %b", time.localtime(ts)).lstrip("0")


def _offer(owner, d, lead=None):
    """Show the draft with Send / Edit / Not now. A typed yes also sends (pending 'reminder_send')."""
    oid, p = owner["id"], d["payload"]
    db.set_pending(oid, {"type": "reminder_send", "draft_id": d["id"]})
    out = [_say(oid, lead)] if lead else []
    out.append(_say(oid, p["text"], translate=False, buttons=[  # the draft goes out exactly as shown
        {"label": f"Send to {p['supplier']}", "reply": f"send reminder {d['id']}"},
        {"label": "Edit", "reply": f"edit reminder {d['id']}"},
        {"label": "Not now", "reply": f"skip reminder {d['id']}"}]))
    return out


def start(owner, gstin):
    """Draft a reminder for one supplier and show it to the owner."""
    oid = owner["id"]
    if not plans.is_plus(owner):
        return [_say(oid, "Drafting and sending supplier reminders is part of Billbo Plus. " + plans.upsell_line())]
    d = draft(owner, gstin)
    if not d:
        return [_say(oid, "Nothing to chase there: every bill from this supplier is reported correctly.")]
    p = d["payload"]
    lead = (f"Here is a reminder for {p['supplier']} about {len(p['invoices'])} invoice(s), {inr(p['at_risk'])} "
            "of credit at risk. I will send it only when you tap Send.")
    if last_sent(oid, gstin):
        lead += f" (You last sent them a reminder on {_when(last_sent(oid, gstin))}.)"
    if not clean_phone((_party(oid, gstin) or {}).get("phone") or ""):
        lead += " I do not have their WhatsApp number yet; I will ask for it when you tap Send."
    return _offer(owner, d, lead)


def _send_reply(owner, d_id, phone=None):
    oid = owner["id"]
    r = send(owner, d_id, phone=phone)
    s, who = r["status"], r.get("supplier", "the supplier")
    if s != "no_phone":
        db.set_pending(oid, None)
    if s == "missing":
        return _missing(oid)
    if s == "already_sent":
        return [_say(oid, f"Already sent to {who} ({_when(r['sent_ts'])}). I do not send the same reminder twice. "
                     "I will tell you when they report the invoice(s).")]
    if s == "resolved":
        return [_say(oid, f"Good news: {who} has reported these invoice(s) now, so there is no need to send it.")]
    if s == "no_phone":
        db.set_pending(oid, {"type": "supplier_phone", "draft_id": r["draft_id"]})
        return [_say(oid, f"What is {who}'s WhatsApp number? Send it here, and I will save it to their details "
                     "and send the reminder.", buttons=[{"label": "Not now", "reply": f"skip reminder {r['draft_id']}"}])]
    if s == "no_whatsapp":
        return [_say(oid, f"I cannot send it myself: WhatsApp is not set up on this Billbo yet. Nothing was sent. "
                     f"Copy the reminder above and forward it to {who}, or open this link on your phone to send it "
                     f"from your own WhatsApp:\n{r['link']}", translate=False)]
    if s == "failed":
        return [_say(oid, f"WhatsApp did not accept the message, so nothing reached {who}. Please forward the "
                     f"reminder above yourself, or open this link on your phone:\n{r['link']}", translate=False)]
    return [_say(oid, f"Sent to {who} on WhatsApp (+{r['phone']}). I will tell you when they report the invoice(s).")]


def _missing(oid):
    return [_say(oid, "I could not find that reminder. Type 'chase' to see who to remind.")]


def _reminder_command(owner, verb, d_id):
    """A send / edit / skip button reply for one draft."""
    oid = owner["id"]
    d = get(oid, d_id)
    if not d:
        return _missing(oid)
    if verb == "send":
        return _send_reply(owner, d_id)
    state = db.get_pending(oid) or {}
    if state.get("type") in PENDING:
        db.set_pending(oid, None)
    if d["status"] == "sent":
        return [_say(oid, f"That reminder was already sent to {d['payload']['supplier']}.")]
    if verb == "skip":
        dismiss(oid, d_id)
        return [_say(oid, "Okay, not sending it. Type 'chase' any time to see the suppliers to remind.")]
    db.set_pending(oid, {"type": "reminder_edit", "draft_id": d_id})
    return [_say(oid, "Type the reminder the way you want it. I will show it to you again before anything is "
                 "sent.", buttons=[{"label": "Keep it as it was", "reply": f"skip edit {d_id}"}])]


def _skip_edit(owner, d_id):
    """'Keep it as it was': show the unchanged draft again."""
    d = get(owner["id"], d_id)
    if not d:
        return _missing(owner["id"])
    return _offer(owner, d, "Okay, here it is unchanged.")


def command(owner, text):
    """Button replies and typed 'chase' commands. Returns the replies, or None if it is not one of ours."""
    low = re.sub(r"\s+", " ", (text or "").strip().lower()).strip(" .!")
    oid = owner["id"]
    m = COMMAND.match(low)
    if m:
        return _reminder_command(owner, m.group(1), int(m.group(2)))
    m = re.match(r"^skip edit (\d+)$", low)
    if m:
        return _skip_edit(owner, int(m.group(1)))
    m = CHASE.match(low)
    if not m:
        return None
    if not plans.is_plus(owner):
        return [_say(oid, "Drafting and sending supplier reminders is part of Billbo Plus. " + plans.upsell_line())]
    who, todo = (m.group(1) or "").strip(), suppliers(oid)
    if not who or who in ("supplier", "suppliers"):
        if not todo:
            return [_say(oid, "No supplier to chase: every purchase bill is reported correctly.")]
        lines = ["Suppliers who have not reported your bills correctly:"]
        lines += [f"- {s['supplier']}: {', '.join(s['invoices'])} ({inr(s['at_risk'])})" for s in todo]
        return [_say(oid, "\n".join(lines) + "\nTap one and I will draft a polite reminder.",
                     buttons=[{"label": f"Chase {s['supplier']}", "reply": f"chase {s['gstin']}"} for s in todo[:5]])]
    pick = next((s for s in todo if s["gstin"].lower() == who), None) or \
        next((s for s in todo if who in s["supplier"].lower()), None)
    if not pick:
        return [_say(oid, f"I do not see credit at risk with '{who}'. Type 'chase' to see the suppliers to remind.")]
    state = db.get_pending(oid) or {}
    if state.get("type") == "reminder" and state.get("gstin") == pick["gstin"]:
        db.set_pending(oid, None)  # this is the answer to "Shall I draft a reminder?"
    return start(owner, pick["gstin"])


def on_pending(owner, state, text):
    """Answers while Billbo waits on a reminder: yes/no to send, the edited text, or the supplier's number."""
    oid, low = owner["id"], text.strip().lower().strip(" .!")
    d = get(oid, state.get("draft_id", 0))
    if not d:
        db.set_pending(oid, None)
        return None
    handler = _PENDING_HANDLERS.get(state["type"])
    if handler is None:
        return None
    return handler(owner, d, text, low)


def _on_reminder_send(owner, d, text, low):
    oid = owner["id"]
    if low in YES:
        return _send_reply(owner, d["id"])
    if low in NO:
        db.set_pending(oid, None)
        dismiss(oid, d["id"])
        return [_say(oid, "Okay, not sending it. Type 'chase' any time to see the suppliers to remind.")]
    if low == "edit":
        return command(owner, f"edit reminder {d['id']}")
    return None


def _on_supplier_phone(owner, d, text, low):
    oid = owner["id"]
    phone = clean_phone(text)
    if phone:
        return _send_reply(owner, d["id"], phone=phone)
    if low in NO:
        db.set_pending(oid, None)
        return [_say(oid, "Okay. The reminder is saved; type 'chase' when you have their number.")]
    if re.search(r"\d{5}", text):  # looks like a number, but not a phone number
        return [_say(oid, "That does not look like a mobile number. Please send it with 10 digits, for "
                     "example 98450 12345.")]
    return None


def _on_reminder_edit(owner, d, text, low):
    oid = owner["id"]
    if low in NO:
        db.set_pending(oid, None)
        return _offer(owner, d, "Okay, here it is unchanged.")
    if len(text.strip()) < 15:
        return None
    d = edit(oid, d["id"], text)
    missing = [i for i in d["payload"]["invoices"] if i not in d["payload"]["text"]]
    lead = "Here is your reminder. Tap Send when it looks right."
    if missing:
        lead += f" Note: it does not mention {', '.join(missing)}."
    return _offer(owner, d, lead)


_PENDING_HANDLERS = {
    "reminder_send": _on_reminder_send,
    "supplier_phone": _on_supplier_phone,
    "reminder_edit": _on_reminder_edit,
}
