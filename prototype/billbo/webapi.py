"""The workspace API (/api/v2/...): every call is checked against the signed-in account.

route(method, path, query, body, token) -> (status, payload, extra_headers). payload is a dict (sent as
JSON) or (bytes/str, content type) for downloads. Standard library only.
"""
import base64
import binascii
import csv
import io
import json
import re

from . import db, dialog360, lyzr, mascot, media, nudges, plans, review, rules, tally, telegram, voice, whatsapp, workspace
from .agents import advisor, chase, itc_guard, ledger, orchestrator, returns
from . import digest  # the weekly digest switch (Billbom window)
from .workspace import Denied, Invalid

COOKIE = "billbo_session"
D360_NUMBER = "551146733492"  # the 360dialog sandbox's WhatsApp number


def _cookie(token, clear=False):
    if clear:
        return {"Set-Cookie": f"{COOKIE}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax"}
    return {"Set-Cookie": f"{COOKIE}={token}; Path=/; Max-Age={workspace.SESSION_DAYS * 86400}; HttpOnly; SameSite=Lax"}


def _firm(acc_id):
    return db.one("SELECT * FROM accountants WHERE id=?", (acc_id,)) if acc_id else None


def channels():
    """What the link buttons can offer right now."""
    tg = telegram.status()
    wa_number = None
    if dialog360.enabled():
        wa_number = D360_NUMBER
    elif whatsapp.enabled():
        wa_number = re.sub(r"\D", "", lyzr._setting("WHATSAPP_DISPLAY_NUMBER")) or None
    return {"telegram": {"on": tg["enabled"], "bot": telegram.bot_username() if tg["enabled"] else None},
            "whatsapp": {"on": bool(wa_number), "number": wa_number,
                         "route": "360dialog sandbox (text only)" if dialog360.enabled() else "WhatsApp Cloud API"}}


def overview(o):
    s, rec = returns.summary(o["id"]), itc_guard.reconcile(o["id"])
    counts = db.one("SELECT SUM(direction='purchase' AND status='posted') AS purchases, "
                    "SUM(direction='sale' AND status='posted') AS sales, SUM(status='needs_review') AS review, "
                    "SUM(CASE WHEN direction='purchase' AND status='posted' THEN taxable ELSE 0 END) AS bought, "
                    "SUM(CASE WHEN direction='purchase' AND status='posted' THEN gst ELSE 0 END) AS input_tax "
                    "FROM bills WHERE owner_id=?", (o["id"],))
    open_items = db.rows("SELECT * FROM drafts WHERE owner_id=? AND status IN ('needs_vehicle','ready',"
                         "'sent_to_accountant') ORDER BY id DESC", (o["id"],))
    for d in open_items:
        d["payload"] = json.loads(d["payload"])
    return {"owner": o, "firm": _firm(o["accountant_id"]), "summary": s, "credit": rec,
            "counts": {k: int(v or 0) for k, v in counts.items()}, "deadlines": rules.deadlines(),
            "open_items": open_items, "links": workspace.links_of(o["id"]), "channels": channels(),
            "plus": plans.is_plus(o), "ultra": plans.is_ultra(o), "plus_features": plans.PLUS_FEATURES,
            "ultra_features": plans.ULTRA_FEATURES, "voice": voice.enabled(), "prices": {"plus": rules.value("PRICE-PLUS"), "ultra": rules.value("PRICE-ULTRA")},
            "activity": db.rows("SELECT * FROM audit WHERE owner_id=? ORDER BY id DESC LIMIT 8", (o["id"],))}


def firm_overview(acc):
    clients, deadlines = [], rules.deadlines()
    for o in db.rows("SELECT * FROM owners WHERE accountant_id=? ORDER BY business", (acc["id"],)):
        s, rec = returns.summary(o["id"]), itc_guard.reconcile(o["id"])
        n = db.one("SELECT COUNT(*) n FROM bills WHERE owner_id=? AND status<>'void'", (o["id"],))["n"]
        last = db.one("SELECT ts, sender FROM messages WHERE owner_id=? ORDER BY id DESC LIMIT 1", (o["id"],))
        open_items = db.one("SELECT COUNT(*) n FROM drafts WHERE owner_id=? AND status IN "
                            "('needs_vehicle','ready','sent_to_accountant')", (o["id"],))["n"]
        notices = db.one("SELECT COUNT(*) n FROM drafts WHERE owner_id=? AND kind='notice_pack' AND "
                         "status='sent_to_accountant'", (o["id"],))["n"]
        clients.append({"id": o["id"], "name": o["name"], "business": o["business"], "city": o["city"],
                        "gstin": o["gstin"], "plan": o["plan"], "bills": n, "review": s["bills_waiting_review"],
                        "at_risk": rec["at_risk"], "payable": s["net_payable"], "open_items": open_items,
                        "notices": notices, "ready": s["ready_for_accountant"] and n > 0,
                        "last_message": last["ts"] if last else None, "links": workspace.links_of(o["id"]),
                        **review.client_counts(o["id"])})
        c = clients[-1]
        c["attention"], c["why"] = review.attention(c, review.next_deadline(o["id"], deadlines))
    clients = review.rank(clients)  # "needs attention first"; the page can re-sort by name
    totals = {"clients": len(clients), "review": sum(c["review"] for c in clients),
              "at_risk": sum(c["at_risk"] for c in clients), "notices": sum(c["notices"] for c in clients),
              "ready": sum(1 for c in clients if c["ready"])}
    return {"firm": acc, "period": db.meta("period", ""), "clients": clients, "totals": totals,
            "billing": plans.billing(acc["id"]), "deadlines": deadlines}


def _drafts(oid):
    out = db.rows("SELECT * FROM drafts WHERE owner_id=? ORDER BY id DESC", (oid,))
    for d in out:
        d["payload"] = json.loads(d["payload"])
    return out


def _csv(rows, header):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue()


def export(o, what):
    if what in ("purchases", "sales"):
        bills = workspace.bills(o["id"], "purchase" if what == "purchases" else "sale")
        return _csv([[b["date"], b["party"], b["party_gstin"], b["invoice"], b["taxable"], b["gst"],
                      b["taxable"] + b["gst"], b["route"], b["status"], b.get("source") or ""] for b in bills],
                    ["Date", "Party", "GSTIN", "Invoice", "Taxable", "GST", "Total", "Route", "Status", "Source"])
    if what == "parties":
        return _csv([[p["kind"], p["name"], p["gstin"], p["city"], p["phone"], p["bills"], p["taxable"]]
                     for p in workspace.parties(o["id"])],
                    ["Type", "Name", "GSTIN", "City", "Phone", "Bills", "Taxable value"])
    if what == "pack":
        from . import server
        return server.pack_csv(o["id"])
    raise Invalid("Unknown export.")


def route(method, path, q, body, token):
    """Returns (status, payload, headers)."""
    try:
        return _route(method, path, q, body or {}, token)
    except Denied as e:
        return 403, {"error": str(e)}, {}
    except Invalid as e:
        return 400, {"error": str(e)}, {}


def _route(method, path, q, body, token):
    p = path[len("/api/v2"):]
    sess = workspace.session(token)
    hit = _public_route(method, p, body, token)
    if hit:
        return hit
    if not sess:
        raise Denied("Please sign in.")
    hit = (_session_route(method, p, body, sess)
           or (sess["role"] == "accountant" and _AccountantRoutes.route(method, p, body, sess))
           or _business_route(method, p, q, body, sess))
    return hit or (404, {"error": "Not found."}, {})


def _public_route(method, p, body, token):
    # ----- public: who can sign in, signing in and up -----
    if p == "/accounts" and method == "GET":
        return 200, dict(workspace.accounts(), channels=channels()), {}
    if p == "/signin" and method == "POST":
        t = workspace.sign_in(body.get("role"), body.get("id", 0))
        return 200, {"ok": True, "role": body.get("role")}, _cookie(t)
    if p == "/signup" and method == "POST":
        if body.get("role") == "accountant":
            a = workspace.create_accountant(body)
            return 200, {"ok": True, "role": "accountant", "id": a["id"]}, _cookie(workspace.sign_in("accountant", a["id"]))
        o = workspace.create_owner(body)
        return 200, {"ok": True, "role": "owner", "id": o["id"]}, _cookie(workspace.sign_in("owner", o["id"]))
    if p == "/signout" and method == "POST":
        workspace.sign_out(token)
        return 200, {"ok": True}, _cookie("", clear=True)
    if p == "/firms" and method == "GET":
        return 200, db.rows("SELECT id, name, person, city FROM accountants ORDER BY name"), {}


def _session_route(method, p, body, sess):
    if p == "/me" and method == "GET":
        out = {"role": sess["role"], "user": sess["user"], "ai": lyzr.enabled(), "media": media.status(),
               "channels": channels()}
        if sess["role"] == "owner":
            out["firm"] = _firm(sess["user"]["accountant_id"])
        return 200, out, {}
    if p == "/profile" and method == "POST":
        if sess["role"] == "owner":
            return 200, workspace.update_owner(sess["id"], body, by="Owner"), {}
        return 200, workspace.update_accountant(sess["id"], body), {}

    m = re.fullmatch(r"/voice/(\d+)", p)
    if m and method == "GET":  # a spoken reply for the web chat's player (owner, or their accountant)
        got = voice.clip(m.group(1))
        if not got:
            return 404, {"error": "Not found."}, {}
        workspace.owner_in_reach(sess, got[2])
        return 200, (got[0], got[1]), {}


class _AccountantRoutes:
    """Accountant only."""

    @staticmethod
    def route(method, p, body, sess):
        return _AccountantRoutes.firm(method, p, body, sess) or _AccountantRoutes.review_one(method, p, body, sess)

    @staticmethod
    def firm(method, p, body, sess):
        acc = sess["user"]
        if p == "/firm" and method == "GET":
            return 200, firm_overview(acc), {}
        if p == "/clients" and method == "POST":
            return 200, workspace.create_owner(body, accountant_id=acc["id"], by="Accountant"), {}
        if p == "/review/bulk" and method == "POST":
            return 200, review.bulk(sess, body.get("ids"), body.get("action"), body.get("reason")), {}
        if p == "/review/undo" and method == "POST":
            return 200, review.undo(sess, body.get("undo")), {}

    @staticmethod
    def review_one(method, p, body, sess):
        m = re.fullmatch(r"/review/(\d+)", p)
        if m and method == "POST":
            b = db.one("SELECT * FROM bills WHERE id=?", (int(m.group(1)),))
            workspace.owner_in_reach(sess, b["owner_id"] if b else 0)
            if b["status"] != "needs_review":  # e.g. a removed bill must not come back by being "accepted"
                raise Invalid("This bill is not waiting for review any more.")
            gst = body.get("gst")
            return 200, ledger.approve(b["id"], float(gst) if gst not in (None, "") else None), {}
        if p == "/note" and method == "POST":
            o = workspace.owner_in_reach(sess, body.get("owner_id"))
            return 200, workspace.accountant_note(sess["user"], o, body.get("text")), {}


def _business_route(method, p, q, body, sess):
    # ----- one business: the owner themself, or their accountant (?owner_id=) -----
    oid = sess["id"] if sess["role"] == "owner" else (body.get("owner_id") or q.get("owner_id"))
    o = workspace.owner_in_reach(sess, oid)
    by = "Owner" if sess["role"] == "owner" else "Accountant"
    hit = (_bills_route(method, p, q, body, o, by) or _parties_route(method, p, body, o, by)
           or _books_route(method, p, q, o) or _export_route(method, p, o, sess) or _tally_route(method, p, q, o))
    if hit or sess["role"] != "owner":
        return hit
    return _OwnerRoutes.route(method, p, q, body, o)


def _bills_route(method, p, q, body, o, by):
    if p == "/overview" and method == "GET":
        return 200, overview(o), {}
    if p == "/bills" and method == "GET":
        return 200, workspace.bills(o["id"], q.get("direction")), {}
    if p == "/bills" and method == "POST":
        return 200, workspace.add_bill(o, body, by=by), {}
    m = re.fullmatch(r"/bills/(\d+)(/void)?", p)
    if m and method == "POST":
        if m.group(2):
            return 200, workspace.void_bill(o, m.group(1), by=by), {}
        return 200, workspace.update_bill(o, m.group(1), body, by=by), {}


def _parties_route(method, p, body, o, by):
    if p == "/parties" and method == "GET":
        return 200, workspace.parties(o["id"]), {}
    if p == "/parties" and method == "POST":
        return 200, workspace.save_party(o, body, by=by), {}
    m = re.fullmatch(r"/parties/(\d+)(/delete)?", p)
    if m and method == "POST":
        if m.group(2):
            workspace.delete_party(o, m.group(1), by=by)
            return 200, {"ok": True}, {}
        return 200, workspace.save_party(o, body, m.group(1), by=by), {}


def _books_route(method, p, q, o):
    if p == "/credit" and method == "GET":
        return 200, {"credit": itc_guard.reconcile(o["id"]), "scorecard": itc_guard.scorecard(o["id"]),
                     "reported": db.rows("SELECT * FROM gstr2b WHERE owner_id=? ORDER BY id", (o["id"],)),
                     "plus": plans.is_plus(o), "chase": chase.suppliers(o["id"])}, {}
    if p == "/returns" and method == "GET":
        return 200, {"summary": returns.summary(o["id"]), "explain": returns.explain(o["id"]),
                     "deadlines": rules.deadlines(), "filings": db.rows(
                         "SELECT * FROM filings WHERE owner_id=? ORDER BY id DESC", (o["id"],)),
                     "drafts": _drafts(o["id"])}, {}
    if p == "/activity" and method == "GET":
        return 200, db.rows("SELECT * FROM audit WHERE owner_id=? ORDER BY id DESC LIMIT 80", (o["id"],)), {}
    if p == "/messages" and method == "GET":
        return 200, {"messages": db.rows("SELECT * FROM messages WHERE owner_id=? AND id>? ORDER BY id",
                                         (o["id"], int(q.get("after", 0) or 0))),
                     "working": lyzr.activity(o["id"])}, {}  # what the AI agents are doing for this owner now


def _export_route(method, p, o, sess):
    if p == "/client" and method == "GET" and sess["role"] == "accountant":
        return 200, dict(overview(o), parties=workspace.parties(o["id"]), drafts=_drafts(o["id"]),
                         review=[dict(b, problems=json.loads(b["problems"] or "[]")) for b in ledger.review_queue(o["id"])]), {}
    m = re.fullmatch(r"/export/(purchases|sales|parties|pack)\.csv", p)
    if m and method == "GET":
        fname = f"billbo_{m.group(1)}_{re.sub(r'[^A-Za-z0-9]+', '_', o['business'])}.csv"
        return 200, (export(o, m.group(1)), "text/csv"), {"Content-Disposition": f'attachment; filename="{fname}"'}


def _tally_route(method, p, q, o):
    m = re.fullmatch(r"/export/tally(_masters)?\.xml", p)
    if m and method == "GET":  # vouchers (or, with _masters, the ledgers they use) for Tally's Import menu
        period = (q.get("period") or "").strip() or tally.default_period()
        build = tally.masters if m.group(1) else tally.vouchers
        xml_text, summary = build(o, period, include_review=q.get("review") in ("1", "include", "yes"))
        fname = f"billbo_tally{m.group(1) or ''}_{period}_{re.sub(r'[^A-Za-z0-9]+', '_', o['business'])}.xml"
        left = summary["left_out"]
        return 200, (xml_text, "application/xml"), {
            "Content-Disposition": f'attachment; filename="{fname}"',
            # what stayed out, for anyone scripting against this (the file itself has no room for notes)
            "X-Billbo-Left-Out": f"void={left['void']}; needs_review={left['needs_review']}; no_date={left['no_date']}"}

class _OwnerRoutes:
    """The owner's own chat with Billbo, and their phones."""

    @staticmethod
    def route(method, p, q, body, o):
        return (_OwnerRoutes.chat(method, p, q, body, o) or _OwnerRoutes.billbom(method, p, body, o)
                or _OwnerRoutes.master(method, p, body, o) or _OwnerRoutes.upload(method, p, body, o)
                or _OwnerRoutes.chase_draft(method, p, body, o) or _OwnerRoutes.send(method, p, body, o)
                or _OwnerRoutes.phones(method, p, body, o))

    @staticmethod
    def chat(method, p, q, body, o):
        if p == "/chat" and method == "POST":
            text = str(body.get("text", "")).strip()[:4000]
            if not text:
                raise Invalid("Type a message first.")
            replies = orchestrator.handle(o["id"], "text", text)
            return 200, {"replies": replies, "voice": voice.for_web(o["id"], replies, False)}, {}
        if p == "/billbom" and method == "GET":  # the floating mascot: its mood, and its chat window's thread
            after = int(q.get("after", 0) or 0)
            now = mascot.state(o)
            asking = mascot.maybe_ask(o, now)  # Billbom checks the books itself when they changed
            return 200, dict(now, asking=asking, ultra=plans.is_ultra(o), price=rules.value("PRICE-ULTRA"),
                             features=plans.ULTRA_FEATURES, ai=lyzr.enabled() and lyzr.has_agent("master"), name=o["name"],
                             messages=db.rows("SELECT * FROM messages WHERE owner_id=? AND kind='billbom' AND id>? "
                                              "ORDER BY id", (o["id"], after)) if q.get("thread") else [],
                             working=lyzr.activity(o["id"]), digest=digest.is_on(o)), {}

    @staticmethod
    def billbom(method, p, body, o):
        if p == "/digest" and method == "POST":  # the weekly digest switch in Billbom's window
            return 200, {"digest": digest.set_on(o["id"], bool(body.get("on"))) and digest.is_on(o)}, {}
        if p == "/billbom" and method == "POST":  # the chat window: the same as typing /Billbom in any chat
            text = str(body.get("text", "")).strip()[:2000]
            return 200, {"replies": orchestrator.handle(o["id"], "text", "/Billbom " + text)}, {}
        if p == "/master" and method == "GET":
            return 200, {"ultra": plans.is_ultra(o), "price": rules.value("PRICE-ULTRA"), "features": plans.ULTRA_FEATURES,
                         "ai": lyzr.enabled() and lyzr.has_agent("master"),
                         "answers": db.rows("SELECT * FROM messages WHERE owner_id=? AND agent LIKE ? ORDER BY id DESC LIMIT 6",
                                            (o["id"], advisor.MASTER + "%"))}, {}

    @staticmethod
    def master(method, p, body, o):
        if p == "/master" and method == "POST":
            if not plans.is_ultra(o):
                raise Denied("The AI Accountant is part of Billbo Ultra. Switch plans under Business and phone.")
            question = str(body.get("question", "")).strip()[:2000]
            if question:
                db.run("INSERT INTO messages(owner_id,sender,kind,text,agent,ts) VALUES(?,?,?,?,?,?)",
                       (o["id"], "owner", "text", question, None, db.now()))
            return 200, {"replies": advisor.answer(o, question) if question else advisor.review(o)}, {}

    @staticmethod
    def upload(method, p, body, o):
        if p == "/chat/media" and method == "POST":
            try:
                data = base64.b64decode(str(body.get("data", "")), validate=True)
            except (binascii.Error, ValueError):
                raise Invalid("That file could not be read.")
            if body.get("kind") == "photo":
                return 200, {"replies": orchestrator.handle_photo(o["id"], data, str(body.get("mime", "")),
                                                                 str(body.get("caption", "")))}, {}
            if body.get("kind") == "audio":
                replies = orchestrator.handle_voice_note(o["id"], data, str(body.get("mime", "")))
                return 200, {"replies": replies, "voice": voice.for_web(o["id"], replies, True)}, {}
            raise Invalid("Send a photo, a PDF or a voice note.")
        if p == "/link" and method == "POST":
            ch = body.get("channel")
            code = workspace.link_code(o["id"], ch)
            c = channels()
            url, how = _link_invite(c, ch, code)
            return 200, {"code": code, "url": url, "how": how, "minutes": workspace.CODE_MINUTES,
                         "on": c[ch]["on"]}, {}

    @staticmethod
    def chase_draft(method, p, body, o):
        if p == "/chase" and method == "POST":  # draft (or reopen) the reminder to one supplier
            if not plans.is_plus(o):
                raise Denied("Supplier reminders are part of Billbo Plus. Switch plans under Business and phone.")
            d = chase.draft(o, str(body.get("gstin", "")).strip().upper())
            if not d:
                raise Invalid("Nothing to chase: every bill from this supplier is reported correctly.")
            party = db.one("SELECT phone FROM parties WHERE owner_id=? AND gstin=? AND phone<>'' LIMIT 1",
                           (o["id"], d["payload"]["gstin"]))
            return 200, {"draft": d, "phone": (party or {}).get("phone") or "", "whatsapp": chase.whatsapp_on(),
                         "last_sent": chase.last_sent(o["id"], d["payload"]["gstin"])}, {}

    @staticmethod
    def send(method, p, body, o):
        m = re.fullmatch(r"/chase/(\d+)/send", p)
        if m and method == "POST":  # the owner pressed Send: the only way a reminder leaves Billbo
            if not plans.is_plus(o):
                raise Denied("Supplier reminders are part of Billbo Plus.")
            if not chase.get(o["id"], m.group(1)):
                raise Invalid("That reminder is not there any more. Press Chase again.")
            phone = None
            if str(body.get("phone", "")).strip():
                phone = chase.clean_phone(str(body["phone"]))
                if not phone:
                    raise Invalid("That does not look like a mobile number. Use 10 digits, e.g. 98450 12345.")
            if "text" in body:
                chase.edit(o["id"], m.group(1), str(body["text"]))
            return 200, chase.send(o, m.group(1), phone=phone), {}

    @staticmethod
    def phones(method, p, body, o):
        if p == "/unlink" and method == "POST":
            workspace.unlink(o["id"], body.get("channel"))
            return 200, {"ok": True}, {}
        if p == "/links" and method == "GET":
            return 200, workspace.links_of(o["id"]), {}
        if p == "/reminders/now" and method == "POST":  # demo: the owner's own next due-date reminder, at any hour
            r = nudges.send_next(o["id"], db.now())
            if not r:
                raise Invalid("Nothing to send: every return is filed, or a reminder went out in the last minute.")
            return 200, {"replies": [r]}, {}


def _link_invite(c, ch, code):
    """The link and the how-to for linking a phone on Telegram or WhatsApp."""
    if ch == "telegram":
        bot = c["telegram"]["bot"]
        url = f"https://t.me/{bot}?start={code}" if bot else None
        how = (f"Tap the link to open @{bot} and press Start." if bot else
               f"Open the Billbo bot in Telegram and send: /start {code}")
    else:
        num = c["whatsapp"]["number"]
        url = f"https://wa.me/{num}?text=LINK%20{code}" if num else None
        how = ("Tap the link and send the message as it is." if num else
               f"Send LINK {code} to Billbo's WhatsApp number.")
    return url, how
