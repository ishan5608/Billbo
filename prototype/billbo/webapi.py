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

from . import db, dialog360, lyzr, mascot, media, plans, rules, telegram, whatsapp, workspace
from .agents import advisor, itc_guard, ledger, orchestrator, returns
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
            "ultra_features": plans.ULTRA_FEATURES, "prices": {"plus": rules.value("PRICE-PLUS"), "ultra": rules.value("PRICE-ULTRA")},
            "activity": db.rows("SELECT * FROM audit WHERE owner_id=? ORDER BY id DESC LIMIT 8", (o["id"],))}


def firm_overview(acc):
    clients = []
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
                        "last_message": last["ts"] if last else None, "links": workspace.links_of(o["id"])})
    totals = {"clients": len(clients), "review": sum(c["review"] for c in clients),
              "at_risk": sum(c["at_risk"] for c in clients), "notices": sum(c["notices"] for c in clients),
              "ready": sum(1 for c in clients if c["ready"])}
    return {"firm": acc, "period": db.meta("period", ""), "clients": clients, "totals": totals,
            "billing": plans.billing(acc["id"]), "deadlines": rules.deadlines()}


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
    if not sess:
        raise Denied("Please sign in.")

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

    # ----- accountant only -----
    if sess["role"] == "accountant":
        acc = sess["user"]
        if p == "/firm" and method == "GET":
            return 200, firm_overview(acc), {}
        if p == "/clients" and method == "POST":
            return 200, workspace.create_owner(body, accountant_id=acc["id"], by="Accountant"), {}
        m = re.fullmatch(r"/review/(\d+)", p)
        if m and method == "POST":
            b = db.one("SELECT * FROM bills WHERE id=?", (int(m.group(1)),))
            workspace.owner_in_reach(sess, b["owner_id"] if b else 0)
            gst = body.get("gst")
            return 200, ledger.approve(b["id"], float(gst) if gst not in (None, "") else None), {}
        if p == "/note" and method == "POST":
            o = workspace.owner_in_reach(sess, body.get("owner_id"))
            return 200, workspace.accountant_note(acc, o, body.get("text")), {}

    # ----- one business: the owner themself, or their accountant (?owner_id=) -----
    oid = sess["id"] if sess["role"] == "owner" else (body.get("owner_id") or q.get("owner_id"))
    o = workspace.owner_in_reach(sess, oid)
    by = "Owner" if sess["role"] == "owner" else "Accountant"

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
    if p == "/credit" and method == "GET":
        return 200, {"credit": itc_guard.reconcile(o["id"]), "scorecard": itc_guard.scorecard(o["id"]),
                     "reported": db.rows("SELECT * FROM gstr2b WHERE owner_id=? ORDER BY id", (o["id"],)),
                     "plus": plans.is_plus(o)}, {}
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
    if p == "/client" and method == "GET" and sess["role"] == "accountant":
        return 200, dict(overview(o), parties=workspace.parties(o["id"]), drafts=_drafts(o["id"]),
                         review=[dict(b, problems=json.loads(b["problems"] or "[]")) for b in ledger.review_queue(o["id"])]), {}
    m = re.fullmatch(r"/export/(purchases|sales|parties|pack)\.csv", p)
    if m and method == "GET":
        fname = f"billbo_{m.group(1)}_{re.sub(r'[^A-Za-z0-9]+', '_', o['business'])}.csv"
        return 200, (export(o, m.group(1)), "text/csv"), {"Content-Disposition": f'attachment; filename="{fname}"'}

    # ----- the owner's own chat with Billbo, and their phones -----
    if sess["role"] == "owner":
        if p == "/chat" and method == "POST":
            text = str(body.get("text", "")).strip()[:4000]
            if not text:
                raise Invalid("Type a message first.")
            return 200, {"replies": orchestrator.handle(o["id"], "text", text)}, {}
        if p == "/billbom" and method == "GET":  # the floating mascot: its mood, and its chat window's thread
            after = int(q.get("after", 0) or 0)
            now = mascot.state(o)
            asking = mascot.maybe_ask(o, now)  # Billbom checks the books itself when they changed
            return 200, dict(now, asking=asking, ultra=plans.is_ultra(o), price=rules.value("PRICE-ULTRA"),
                             features=plans.ULTRA_FEATURES, ai=lyzr.enabled() and lyzr.has_agent("master"), name=o["name"],
                             messages=db.rows("SELECT * FROM messages WHERE owner_id=? AND kind='billbom' AND id>? "
                                              "ORDER BY id", (o["id"], after)) if q.get("thread") else [],
                             working=lyzr.activity(o["id"])), {}
        if p == "/billbom" and method == "POST":  # the chat window: the same as typing /Billbom in any chat
            text = str(body.get("text", "")).strip()[:2000]
            return 200, {"replies": orchestrator.handle(o["id"], "text", "/Billbom " + text)}, {}
        if p == "/master" and method == "GET":
            return 200, {"ultra": plans.is_ultra(o), "price": rules.value("PRICE-ULTRA"), "features": plans.ULTRA_FEATURES,
                         "ai": lyzr.enabled() and lyzr.has_agent("master"),
                         "answers": db.rows("SELECT * FROM messages WHERE owner_id=? AND agent LIKE ? ORDER BY id DESC LIMIT 6",
                                            (o["id"], advisor.MASTER + "%"))}, {}
        if p == "/master" and method == "POST":
            if not plans.is_ultra(o):
                raise Denied("The AI Accountant is part of Billbo Ultra. Switch plans under Business and phone.")
            question = str(body.get("question", "")).strip()[:2000]
            if question:
                db.run("INSERT INTO messages(owner_id,sender,kind,text,agent,ts) VALUES(?,?,?,?,?,?)",
                       (o["id"], "owner", "text", question, None, db.now()))
            return 200, {"replies": advisor.answer(o, question) if question else advisor.review(o)}, {}
        if p == "/chat/media" and method == "POST":
            try:
                data = base64.b64decode(str(body.get("data", "")), validate=True)
            except (binascii.Error, ValueError):
                raise Invalid("That file could not be read.")
            if body.get("kind") == "photo":
                return 200, {"replies": orchestrator.handle_photo(o["id"], data, str(body.get("mime", "")),
                                                                 str(body.get("caption", "")))}, {}
            if body.get("kind") == "audio":
                return 200, {"replies": orchestrator.handle_voice_note(o["id"], data, str(body.get("mime", "")))}, {}
            raise Invalid("Send a photo, a PDF or a voice note.")
        if p == "/link" and method == "POST":
            ch = body.get("channel")
            code = workspace.link_code(o["id"], ch)
            c = channels()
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
            return 200, {"code": code, "url": url, "how": how, "minutes": workspace.CODE_MINUTES,
                         "on": c[ch]["on"]}, {}
        if p == "/unlink" and method == "POST":
            workspace.unlink(o["id"], body.get("channel"))
            return 200, {"ok": True}, {}
        if p == "/links" and method == "GET":
            return 200, workspace.links_of(o["id"]), {}
    return 404, {"error": "Not found."}, {}
