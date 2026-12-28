"""The Billbo workspace: accounts, sign-in, who may see what, data entry, and linking phones.

* Owners (shop owners) and accountants (firms) each sign in to their own workspace. An owner sees only
  their own business; an accountant sees only the businesses that chose them. This is a local demo:
  signing in is picking an account (no passwords), but every request is still checked against the
  signed-in account, so one owner can never read or change another's data.
* Everything an owner or accountant types in (bills, corrections, customers, suppliers, business
  details) goes through the same checks as a bill read from a photo, and every change is audited.
* Phones link themselves: the owner taps "Connect Telegram" or "Connect WhatsApp", gets a one-time
  code inside a link, and the bot links the chat when the code arrives. Nobody edits .env.
Standard library only.
"""
import json
import re
import secrets
import time

from . import db, plans, rules
from .util import GSTIN_RE, route_for

SESSION_DAYS = 30
CODE_MINUTES = 30
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I to misread
LINK_WORD = re.compile(r"^\s*(?:/start\s+|link\s+)?([A-Z2-9]{6})\s*$", re.I)


class Denied(Exception):
    """The signed-in account may not see or change this."""


class Invalid(Exception):
    """The data typed in does not pass the checks; the message says what to fix."""


# ---------- accounts ----------

def accounts():
    """Everyone who can sign in (the demo sign-in screen)."""
    firms = db.rows("SELECT a.id, a.name, a.person, a.city, (SELECT COUNT(*) FROM owners o WHERE "
                    "o.accountant_id=a.id) AS clients FROM accountants a ORDER BY a.id")
    owners = db.rows("SELECT o.id, o.name, o.business, o.city, o.plan, a.name AS firm FROM owners o "
                     "LEFT JOIN accountants a ON a.id=o.accountant_id ORDER BY o.id")
    return {"owners": owners, "accountants": firms}


def _clean(v, n=80):
    return re.sub(r"\s+", " ", str(v or "")).strip()[:n]


def _gstin(v):
    return re.sub(r"\s", "", str(v or "")).upper()


def create_owner(data, accountant_id=None, by="Owner"):
    """A new business. GSTIN must be valid and new. Returns the owner row."""
    name, business, gstin = _clean(data.get("name"), 40), _clean(data.get("business")), _gstin(data.get("gstin"))
    if not name or not business:
        raise Invalid("Name and business name are required.")
    if not GSTIN_RE.match(gstin):
        raise Invalid("That GSTIN does not look valid (15 characters, e.g. 29ABCDE1234F1Z5).")
    if db.one("SELECT 1 FROM owners WHERE gstin=?", (gstin,)):
        raise Invalid("A business with this GSTIN already has an account.")
    acc = accountant_id or data.get("accountant_id")
    acc = int(acc) if acc not in (None, "") and db.one("SELECT 1 FROM accountants WHERE id=?", (int(acc),)) else None
    plan = data.get("plan") if data.get("plan") in ("free", "plus", "ultra") else "free"
    lang = data.get("lang") if data.get("lang") in ("en", "hi", "kn") else "en"
    oid = db.run("INSERT INTO owners(name,business,gstin,lang,plan,accountant_id,phone,city,email,ts) "
                 "VALUES(?,?,?,?,?,?,?,?,?,?)", (name, business, gstin, lang, plan, acc, _clean(data.get("phone"), 20),
                                                _clean(data.get("city"), 40), _clean(data.get("email"), 60), db.now()))
    db.run("INSERT INTO messages(owner_id,sender,kind,text,agent,ts) VALUES(?,?,?,?,?,?)",
           (oid, "billbo", "text", db.welcome(name), "Orchestrator", db.now()))
    db.audit(oid, by, "account created", business)
    return db.one("SELECT * FROM owners WHERE id=?", (oid,))


def create_accountant(data):
    name = _clean(data.get("name"))
    if not name:
        raise Invalid("The firm's name is required.")
    aid = db.run("INSERT INTO accountants(name,person,city,phone,email) VALUES(?,?,?,?,?)",
                 (name, _clean(data.get("person"), 40), _clean(data.get("city"), 40), _clean(data.get("phone"), 20),
                  _clean(data.get("email"), 60)))
    db.audit(None, "Accountant", "firm account created", name)
    return db.one("SELECT * FROM accountants WHERE id=?", (aid,))


def _owner_text_fields(data):
    """The cleaned text fields present in data; name and business may not be emptied."""
    fields = {}
    for k, n in (("name", 40), ("business", 80), ("phone", 20), ("city", 40), ("email", 60)):
        if k in data:
            v = _clean(data[k], n)
            if k in ("name", "business") and not v:
                raise Invalid(f"The {k} cannot be empty.")
            fields[k] = v
    return fields


def _owner_gstin_field(owner_id, o, data, fields):
    if "gstin" not in data or _gstin(data["gstin"]) == o["gstin"]:
        return
    g = _gstin(data["gstin"])
    if not GSTIN_RE.match(g):
        raise Invalid("That GSTIN does not look valid.")
    if db.one("SELECT 1 FROM owners WHERE gstin=? AND id<>?", (g, owner_id)):
        raise Invalid("Another account already uses this GSTIN.")
    fields["gstin"] = g


def _owner_accountant_field(data, fields):
    if "accountant_id" not in data:
        return
    a = data["accountant_id"]
    if a in (None, ""):
        fields["accountant_id"] = None
    elif db.one("SELECT 1 FROM accountants WHERE id=?", (int(a),)):
        fields["accountant_id"] = int(a)


def _owner_reminders(owner_id, o, data, by):
    if "reminders" not in data:  # due-date nudges; the same switch as typing 'stop reminders' in the chat
        return
    on = data["reminders"] in (True, 1, "1", "on", "true", "yes")
    if on != (o.get("reminders") is None or bool(o["reminders"])):
        from . import nudges
        nudges.set_reminders(owner_id, on, by=by)


def update_owner(owner_id, data, by="Owner"):
    o = db.one("SELECT * FROM owners WHERE id=?", (owner_id,))
    fields = _owner_text_fields(data)
    _owner_gstin_field(owner_id, o, data, fields)
    if data.get("lang") in ("en", "hi", "kn"):
        fields["lang"] = data["lang"]
    if data.get("voice_replies") in ("auto", "on", "off") and data["voice_replies"] != (o.get("voice_replies") or "auto"):
        fields["voice_replies"] = data["voice_replies"]
    _owner_accountant_field(data, fields)
    for k, v in fields.items():
        db.run(f"UPDATE owners SET {k}=? WHERE id=?", (v, owner_id))
    if data.get("plan") in ("free", "plus", "ultra") and data["plan"] != o["plan"]:
        plans.set_plan(owner_id, data["plan"])
    _owner_reminders(owner_id, o, data, by)
    if fields:
        db.audit(owner_id, by, "business details updated", ", ".join(sorted(fields)))
    return db.one("SELECT * FROM owners WHERE id=?", (owner_id,))


def update_accountant(acc_id, data):
    for k, n in (("name", 80), ("person", 40), ("city", 40), ("phone", 20), ("email", 60)):
        if k in data:
            v = _clean(data[k], n)
            if k == "name" and not v:
                raise Invalid("The firm's name cannot be empty.")
            db.run(f"UPDATE accountants SET {k}=? WHERE id=?", (v, acc_id))
    return db.one("SELECT * FROM accountants WHERE id=?", (acc_id,))


# ---------- sign-in ----------

def sign_in(role, user_id):
    table = {"owner": "owners", "accountant": "accountants"}.get(role)
    if not table or not db.one(f"SELECT 1 FROM {table} WHERE id=?", (int(user_id),)):
        raise Invalid("Unknown account.")
    token = secrets.token_urlsafe(24)
    db.run("INSERT INTO sessions(token,role,user_id,ts) VALUES(?,?,?,?)", (token, role, int(user_id), db.now()))
    return token


def session(token):
    """The signed-in account for a cookie token, or None."""
    if not token:
        return None
    s = db.one("SELECT * FROM sessions WHERE token=?", (token,))
    if not s or db.now() - s["ts"] > SESSION_DAYS * 86400:
        return None
    table = "owners" if s["role"] == "owner" else "accountants"
    user = db.one(f"SELECT * FROM {table} WHERE id=?", (s["user_id"],))
    return {"role": s["role"], "id": s["user_id"], "user": user} if user else None


def sign_out(token):
    db.run("DELETE FROM sessions WHERE token=?", (token or "",))


def owner_in_reach(sess, owner_id):
    """The owner row if the signed-in account may work on it: the owner themself, or their accountant."""
    if not sess:
        raise Denied("Please sign in.")
    o = db.one("SELECT * FROM owners WHERE id=?", (int(owner_id or 0),))
    if not o:
        raise Denied("No such business.")
    if sess["role"] == "owner" and o["id"] == sess["id"]:
        return o
    if sess["role"] == "accountant" and o["accountant_id"] == sess["id"]:
        return o
    raise Denied("This business is not in your account.")


# ---------- bills typed in or corrected by a person ----------

def _gst_from(data, taxable):
    if data.get("rate") in (None, ""):
        try:
            return round(float(data.get("gst")), 2)
        except (TypeError, ValueError):
            raise Invalid("Enter the GST amount or pick a GST rate.")
    # GST from a rate: plain arithmetic in code, never by the AI
    try:
        rate = float(data["rate"])
    except ValueError:
        raise Invalid("GST rate must be a number.")
    if rate not in rules.value("GST-RATES"):
        raise Invalid("That is not a GST rate. Use one of: " + ", ".join(f"{r:g}%" for r in rules.value("GST-RATES")))
    return round(taxable * rate / 100, 2)


def _bill_from(data, owner):
    direction = data.get("direction")
    if direction not in ("purchase", "sale"):
        raise Invalid("Choose purchase or sale.")
    party, gstin, invoice = _clean(data.get("party")), _gstin(data.get("party_gstin")), _clean(data.get("invoice"), 40)
    if not party or not invoice:
        raise Invalid("Party name and invoice number are required.")
    if gstin == owner["gstin"]:
        raise Invalid("The party's GSTIN is your own GSTIN. Enter the other business's GSTIN.")
    date_ = _clean(data.get("date"), 10)
    if date_ and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_):
        raise Invalid("Date must look like 2026-12-02.")
    try:
        taxable = round(float(data.get("taxable")), 2)
    except (TypeError, ValueError):
        raise Invalid("Taxable value must be a number.")
    if taxable <= 0:
        raise Invalid("Taxable value must be more than zero.")
    gst = _gst_from(data, taxable)
    return {"direction": direction, "party": party, "party_gstin": gstin, "invoice": invoice, "date": date_,
            "taxable": taxable, "gst": gst, "confidence": 1.0, "note": _clean(data.get("note"), 200)}


def add_bill(owner, data, by="Owner"):
    """A bill typed in on the workspace. Same checks as a photo; problems send it to review."""
    from .agents import intake, ledger
    bill = _bill_from(data, owner)
    if ledger.find(owner["id"], bill):
        raise Invalid(f"{bill['invoice']} from {bill['party']} is already in your registers.")
    problems = intake.validate(bill)
    row = ledger.post(owner, bill, problems)
    db.run("UPDATE bills SET source='manual', note=? WHERE id=?", (bill["note"], row["id"]))
    db.audit(owner["id"], by, "bill typed in", f"{bill['party']} {bill['invoice']}")
    return db.one("SELECT * FROM bills WHERE id=?", (row["id"],))


def update_bill(owner, bill_id, data, by="Owner"):
    """Correct a bill. Rechecked; an owner's correction with problems goes back to review, an accountant's
    correction counts as reviewed unless the GSTIN or rate is still wrong."""
    from .agents import intake
    b = db.one("SELECT * FROM bills WHERE id=? AND owner_id=?", (int(bill_id), owner["id"]))
    if not b:
        raise Denied("No such bill in this business.")
    if b["status"] == "void":
        raise Invalid("This bill was removed. Add it again instead.")
    merged = {k: b[k] for k in ("direction", "party", "party_gstin", "invoice", "date", "taxable", "gst", "note")}
    merged.update({k: v for k, v in data.items() if k in merged or k == "rate"})
    bill = _bill_from(merged, owner)
    dup = db.one("SELECT id FROM bills WHERE owner_id=? AND invoice=? AND party_gstin=? AND id<>? AND status<>'void'",
                 (owner["id"], bill["invoice"], bill["party_gstin"], b["id"]))
    if dup:
        raise Invalid("Another bill already has this invoice number from this party.")
    problems = intake.validate(bill)
    status = "needs_review" if problems else "posted"
    changed = [k for k in ("direction", "party", "party_gstin", "invoice", "date", "taxable", "gst", "note")
               if str(bill[k]) != str(b[k] if b[k] is not None else "")]
    db.run("UPDATE bills SET direction=?, party=?, party_gstin=?, invoice=?, date=?, taxable=?, gst=?, note=?, "
           "route=?, status=?, problems=?, edited_ts=? WHERE id=?",
           (bill["direction"], bill["party"], bill["party_gstin"], bill["invoice"], bill["date"], bill["taxable"],
            bill["gst"], bill["note"], route_for(owner["gstin"], bill["party_gstin"]), status, json.dumps(problems),
            db.now(), b["id"]))
    db.audit(owner["id"], by, "bill corrected" + (" (back to review)" if problems else ""),
             f"{bill['party']} {bill['invoice']}: " + (", ".join(changed) or "no change"))
    return db.one("SELECT * FROM bills WHERE id=?", (b["id"],))


def void_bill(owner, bill_id, by="Owner", reason=""):
    b = db.one("SELECT * FROM bills WHERE id=? AND owner_id=?", (int(bill_id), owner["id"]))
    if not b:
        raise Denied("No such bill in this business.")
    db.run("UPDATE bills SET status='void', edited_ts=? WHERE id=?", (db.now(), b["id"]))
    db.audit(owner["id"], by, "bill removed", f"{b['party']} {b['invoice']}" + (f" ({reason})" if reason else ""))
    return db.one("SELECT * FROM bills WHERE id=?", (b["id"],))


def bills(owner_id, direction=None):
    sql, args = "SELECT * FROM bills WHERE owner_id=?", [owner_id]
    if direction in ("purchase", "sale"):
        sql += " AND direction=?"
        args.append(direction)
    out = db.rows(sql + " ORDER BY COALESCE(NULLIF(date,''),'9999') DESC, id DESC", tuple(args))
    for b in out:
        b["problems"] = json.loads(b["problems"] or "[]")
    return out


# ---------- customers and suppliers ----------

def parties(owner_id):
    """The owner's customers and suppliers, with what Billbo has on each."""
    out = db.rows("SELECT * FROM parties WHERE owner_id=? ORDER BY kind, name", (owner_id,))
    stats = {}
    for b in db.rows("SELECT direction, party_gstin, taxable, gst FROM bills WHERE owner_id=? AND status='posted'",
                     (owner_id,)):
        s = stats.setdefault(b["party_gstin"], {"bills": 0, "taxable": 0})
        s["bills"] += 1
        s["taxable"] += b["taxable"]
    for p in out:
        p.update(stats.get(p["gstin"], {"bills": 0, "taxable": 0}))
    return out


def save_party(owner, data, party_id=None, by="Owner"):
    kind = data.get("kind")
    if kind not in ("customer", "supplier"):
        raise Invalid("Choose customer or supplier.")
    name, gstin = _clean(data.get("name")), _gstin(data.get("gstin"))
    if not name:
        raise Invalid("Name is required.")
    if gstin and not GSTIN_RE.match(gstin):
        raise Invalid("That GSTIN does not look valid. Leave it empty if the party is not registered.")
    vals = (kind, name, gstin, _clean(data.get("alias"), 30).lower(), _clean(data.get("phone"), 20),
            _clean(data.get("city"), 40))
    if party_id:
        if not db.one("SELECT 1 FROM parties WHERE id=? AND owner_id=?", (int(party_id), owner["id"])):
            raise Denied("No such customer or supplier.")
        db.run("UPDATE parties SET kind=?, name=?, gstin=?, alias=?, phone=?, city=? WHERE id=?", vals + (int(party_id),))
        db.audit(owner["id"], by, f"{kind} updated", name)
        return db.one("SELECT * FROM parties WHERE id=?", (int(party_id),))
    pid = db.run("INSERT INTO parties(owner_id,kind,name,gstin,alias,phone,city,ts) VALUES(?,?,?,?,?,?,?,?)",
                 (owner["id"],) + vals + (db.now(),))
    db.audit(owner["id"], by, f"{kind} added", name)
    return db.one("SELECT * FROM parties WHERE id=?", (pid,))


def delete_party(owner, party_id, by="Owner"):
    p = db.one("SELECT * FROM parties WHERE id=? AND owner_id=?", (int(party_id), owner["id"]))
    if not p:
        raise Denied("No such customer or supplier.")
    db.run("DELETE FROM parties WHERE id=?", (p["id"],))
    db.audit(owner["id"], by, f"{p['kind']} removed", p["name"])


def remember_party(owner_id, direction, name, gstin):
    """Every posted bill adds its party to the owner's list once, so the list fills itself."""
    gstin = _gstin(gstin)
    if not gstin or db.one("SELECT 1 FROM parties WHERE owner_id=? AND gstin=?", (owner_id, gstin)):
        return
    db.run("INSERT INTO parties(owner_id,kind,name,gstin,alias,phone,city,ts) VALUES(?,?,?,?,?,?,?,?)",
           (owner_id, "supplier" if direction == "purchase" else "customer", _clean(name), gstin, "", "", "", db.now()))


# ---------- linking phones (Telegram, WhatsApp) ----------

def link_code(owner_id, channel):
    """A one-time code the owner sends from the phone; valid for CODE_MINUTES."""
    if channel not in ("telegram", "whatsapp"):
        raise Invalid("Unknown channel.")
    db.run("DELETE FROM link_codes WHERE owner_id=? AND channel=?", (owner_id, channel))
    code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))
    db.run("INSERT INTO link_codes(code,owner_id,channel,ts) VALUES(?,?,?,?)", (code, owner_id, channel, db.now()))
    return code


def redeem(text, channel, address):
    """If text is a valid link code for this channel, link address to its owner. Returns the owner or None."""
    m = LINK_WORD.match(text or "")
    if not m:
        return None
    c = db.one("SELECT * FROM link_codes WHERE code=? AND channel=?", (m.group(1).upper(), channel))
    if not c or db.now() - c["ts"] > CODE_MINUTES * 60:
        return None
    owner = db.one("SELECT * FROM owners WHERE id=?", (c["owner_id"],))
    if not owner:
        return None
    db.run("DELETE FROM link_codes WHERE code=?", (c["code"],))
    db.run("DELETE FROM links WHERE channel=? AND owner_id=?", (channel, owner["id"]))  # one phone per channel
    db.run("INSERT OR REPLACE INTO links(channel,address,owner_id,ts) VALUES(?,?,?,?)",
           (channel, str(address), owner["id"], db.now()))
    db.audit(owner["id"], "Workspace", f"{channel} linked", str(address)[-4:].rjust(8, "*"))
    return owner


def linked_owner(channel, address):
    r = db.one("SELECT owner_id FROM links WHERE channel=? AND address=?", (channel, str(address)))
    return r["owner_id"] if r and db.one("SELECT 1 FROM owners WHERE id=?", (r["owner_id"],)) else None


def links_of(owner_id):
    out = {"telegram": None, "whatsapp": None}
    for r in db.rows("SELECT channel, address, ts FROM links WHERE owner_id=?", (owner_id,)):
        out[r["channel"]] = {"address": r["address"][-4:].rjust(len(r["address"]), "•"), "since": r["ts"]}
    return out


def unlink(owner_id, channel):
    db.run("DELETE FROM links WHERE owner_id=? AND channel=?", (owner_id, channel))
    db.audit(owner_id, "Workspace", f"{channel} unlinked", "")


# ---------- the accountant writes to a client ----------

def accountant_note(acc, owner, text):
    """A message from the accountant: shown in the client's Billbo chat and sent to their Telegram if linked."""
    text = str(text or "").strip()[:1500]
    if not text:
        raise Invalid("Write a message first.")
    who = acc.get("person") or acc["name"]
    db.run("INSERT INTO messages(owner_id,sender,kind,text,agent,ts) VALUES(?,?,?,?,?,?)",
           (owner["id"], "accountant", "text", text, f"{who} ({acc['name']})", db.now()))
    db.audit(owner["id"], "Accountant", "message to client", text[:80])
    db.run("UPDATE drafts SET status='answered' WHERE owner_id=? AND kind='question' AND status='sent_to_accountant'",
           (owner["id"],))
    sent = []
    tg = db.one("SELECT address FROM links WHERE owner_id=? AND channel='telegram'", (owner["id"],))
    if tg:
        from . import telegram
        if telegram.enabled() and telegram.send_text(tg["address"], f"Message from your accountant {who}:\n{text}"):
            sent.append("telegram")
    return {"ok": True, "sent_to": sent}


def ago(ts):
    s = int(time.time() - (ts or 0))
    return "just now" if s < 60 else f"{s // 60} min ago" if s < 3600 else f"{s // 3600} h ago" if s < 86400 else f"{s // 86400} d ago"
