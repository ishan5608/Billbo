"""HTTP server: owner chat, accountant dashboard and mock GST portal. Standard library only."""
import base64
import binascii
import csv
import io
import json
import random
import hashlib
import os
import socket
import sys
import time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import db, dialog360, lyzr, media, plans, rules, scheduler, telegram, twilio_wa, webapi, whatsapp
from . import nudges  # noqa: F401 - registers the due-date nudge job with the scheduler
from .agents import intake, itc_guard, ledger, orchestrator, returns
from . import digest  # noqa: F401,E402 - registers the weekly digest job with the scheduler

WEB = Path(__file__).resolve().parent.parent / "web"
PAGES = {"/": "index.html", "/app": "app.html", "/firm": "firm.html", "/chat": "app.html", "/dashboard": "firm.html",
         "/portal": "portal.html", "/classic/chat": "chat.html", "/classic/dashboard": "dashboard.html",
         "/style.css": "style.css", "/common.js": "common.js", "/ui.css": "ui.css", "/ui.js": "ui.js", "/billbom.js": "billbom.js",
         "/favicon.svg": "favicon.svg", "/logo.svg": "logo.svg", "/logo-mark.svg": "logo-mark.svg", "/brand": "brand.html",
         "/mascots": "mascots.html", "/mascots-v2": "mascots-v2.html", "/mascots/compare": "mascots-compare.html",
         "/mascots-v3": "mascots-v3.html", "/octopus.js": "octopus.js"}
PAGES.update({f"/{p.relative_to(WEB).as_posix()}": p.relative_to(WEB).as_posix() for p in (WEB / "mascot").rglob("*.svg")})
TYPES = {".html": "text/html", ".css": "text/css", ".js": "application/javascript", ".svg": "image/svg+xml"}
MAX_BODY = 24 * 1024 * 1024  # a base64 photo or voice note from the web chat; WhatsApp media is fetched


def drafts_for(owner_id):
    out = db.rows("SELECT * FROM drafts WHERE owner_id=? ORDER BY id DESC", (owner_id,))
    for d in out:
        d["payload"] = json.loads(d["payload"])
    return out


def client_detail(owner_id):
    owner = orchestrator.owner_row(owner_id)
    if not owner:
        return None
    return {"owner": owner, "purchases": ledger.register(owner_id, "purchase"),
            "sales": ledger.register(owner_id, "sale"), "review": ledger.review_queue(owner_id),
            "credit": itc_guard.reconcile(owner_id), "scorecard": itc_guard.scorecard(owner_id),
            "drafts": drafts_for(owner_id), "summary": returns.summary(owner_id),
            "reported": db.rows("SELECT * FROM gstr2b WHERE owner_id=? ORDER BY id", (owner_id,)),
            "filings": db.rows("SELECT * FROM filings WHERE owner_id=? ORDER BY id", (owner_id,)),
            "audit": db.rows("SELECT * FROM audit WHERE owner_id=? ORDER BY id DESC LIMIT 40", (owner_id,))}


def dashboard():
    acc = db.one("SELECT * FROM accountants ORDER BY id LIMIT 1")
    clients = []
    for o in db.rows("SELECT * FROM owners WHERE accountant_id=? ORDER BY id", (acc["id"],)):
        s, rec = returns.summary(o["id"]), itc_guard.reconcile(o["id"])
        n = db.one("SELECT COUNT(*) n FROM bills WHERE owner_id=?", (o["id"],))["n"]
        open_drafts = db.one("SELECT COUNT(*) n FROM drafts WHERE owner_id=? AND status IN "
                             "('needs_vehicle','ready','sent_to_accountant')", (o["id"],))["n"]
        clients.append({"id": o["id"], "name": o["name"], "business": o["business"], "plan": o["plan"],
                        "bills": n, "review": s["bills_waiting_review"], "at_risk": rec["at_risk"],
                        "open_items": open_drafts, "ready": s["ready_for_accountant"] and n > 0})
    return {"accountant": acc, "period": db.meta("period", ""), "clients": clients,
            "billing": plans.billing(acc["id"]), "deadlines": rules.deadlines()}


def pack_csv(owner_id):
    d = client_detail(owner_id)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([f"Billbo filing-ready pack (DRAFT) for {d['owner']['business']}", d["summary"]["period"]])
    w.writerow(["Prepared by Billbo. Not filed. To be checked and filed by the owner or accountant."])
    for title, key in (("PURCHASE REGISTER", "purchases"), ("SALES REGISTER", "sales")):
        w.writerow([])
        w.writerow([title])
        w.writerow(["Date", "Party", "GSTIN", "Invoice", "Taxable", "GST", "Route", "Status"])
        for b in d[key]:
            w.writerow([b["date"], b["party"], b["party_gstin"], b["invoice"], b["taxable"], b["gst"],
                        b["route"], b["status"]])
    w.writerow([])
    w.writerow(["INPUT CREDIT CHECK"])
    w.writerow(["Safe to claim", d["credit"]["safe"]])
    w.writerow(["At risk", d["credit"]["at_risk"]])
    for i in d["credit"]["issues"]:
        w.writerow([i["supplier"], i["invoice"], i["reason"], i["at_risk"]])
    w.writerow([])
    w.writerow(["DRAFT RETURN SUMMARY"])
    for k, v in d["summary"].items():
        w.writerow([k, v])
    return buf.getvalue()


def _header_value(value):
    """Drop CR, LF and NUL so a header value cannot split the HTTP response."""
    return str(value).replace("\r", "").replace("\n", "").replace("\0", "")


# Every Content-Type the server sends. The header always carries one of these constants, never the caller's text.
CONTENT_TYPES = tuple(sorted(set(TYPES.values()) | set(media.AUDIO_TYPES) | {
    "application/json", "application/xml", "application/octet-stream", "text/plain", "text/csv", "text/xml"}))


def _content_type(ctype):
    """The full Content-Type header for ctype, picked from CONTENT_TYPES (unknown types become octet-stream)."""
    wanted = str(ctype).strip().lower()
    for known in CONTENT_TYPES:
        if known == wanted:
            return known if known.startswith("audio/") else known + "; charset=utf-8"
    return "application/octet-stream"


class Handler(BaseHTTPRequestHandler):
    server_version = "Billbo/0.1"

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json", extra=None):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", _content_type(ctype))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(_header_value(k), _header_value(v))
        self.end_headers()
        self.wfile.write(data)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False))

    def _token(self):
        c = SimpleCookie(self.headers.get("Cookie", ""))
        return c[webapi.COOKIE].value if webapi.COOKIE in c else ""

    def _v2(self, method, u, q, body):
        code, payload, headers = webapi.route(method, u.path, q, body, self._token())
        if isinstance(payload, tuple):
            return self._send(code, payload[0], payload[1], headers)
        return self._send(code, json.dumps(payload, ensure_ascii=False, default=str), "application/json", headers)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path.startswith("/api/v2/"):
                return self._v2("GET", u, q, {})
            if u.path in PAGES:
                f = WEB / PAGES[u.path]
                return self._send(200, f.read_bytes(), TYPES[f.suffix])
            oid = int(q.get("owner_id", 0) or 0)
            if u.path == "/api/version":
                return self._json({"code": CODE, "started": STARTED, "pid": os.getpid()})
            if u.path == "/api/owners":
                return self._json(db.rows("SELECT id,name,business,plan,lang FROM owners ORDER BY id"))
            if u.path == "/api/samples":
                return self._json(intake.samples())
            if u.path == "/api/messages":
                return self._json({"owner": orchestrator.owner_row(oid), "messages": db.rows(
                    "SELECT * FROM messages WHERE owner_id=? AND id>? ORDER BY id", (oid, int(q.get("after", 0))))})
            if u.path == "/api/dashboard":
                return self._json(dashboard())
            if u.path == "/api/client":
                d = client_detail(oid)
                return self._json(d) if d else self._json({"error": "unknown client"}, 404)
            if u.path == "/api/ai":
                return self._json(dict(lyzr.status(), media=media.status(), whatsapp=whatsapp.status(), twilio=twilio_wa.status(),
                                       dialog360=dialog360.status(), telegram=telegram.status()))
            if u.path == "/webhook/whatsapp":
                challenge = whatsapp.verify(q)
                if challenge is None:
                    return self._send(403, "verification failed", "text/plain")
                return self._send(200, challenge, "text/plain")
            if u.path == "/api/rules":
                return self._json(rules.all_cards())
            if u.path == "/api/pack.csv":
                return self._send(200, pack_csv(oid), "text/csv",
                                  {"Content-Disposition": f'attachment; filename="billbo_pack_{oid}.csv"'})
            self._json({"error": "not found"}, 404)
        except Exception as e:  # keep the demo server alive and show the reason
            self._json({"error": str(e)}, 500)

    def do_POST(self):
        u = urlparse(self.path)
        try:
            n = int(self.headers.get("Content-Length", 0) or 0)
            if n > MAX_BODY:
                return self._json({"error": "too large"}, 413)
            raw = self.rfile.read(n)
            if u.path.startswith("/api/v2/"):
                try:
                    body = json.loads(raw or b"{}")
                except ValueError:
                    return self._json({"error": "bad json"}, 400)
                return self._v2("POST", u, {k: v[0] for k, v in parse_qs(u.query).items()},
                                body if isinstance(body, dict) else {})
            if u.path == "/webhook/whatsapp":
                return self._whatsapp(raw)
            if u.path == "/webhook/twilio":
                return self._twilio(raw)
            if u.path.startswith("/webhook/360dialog"):
                return self._dialog360(u.path, raw)
            body = json.loads(raw or b"{}")
            oid = int(body.get("owner_id", 0) or 0)
            if u.path == "/api/media":
                return self._media(oid, body)
            if u.path == "/api/send":
                kind = body.get("kind", "text")
                if kind not in ("text", "voice", "bill", "notice"):
                    return self._json({"error": "bad kind"}, 400)
                return self._json({"replies": orchestrator.handle(oid, kind, str(body.get("text", ""))[:4000],
                                                                 body.get("sample_id"))})
            if u.path == "/api/owner":
                if body.get("plan") in ("free", "plus", "ultra"):
                    plans.set_plan(oid, body["plan"])
                if body.get("lang") in ("en", "hi", "kn"):
                    db.run("UPDATE owners SET lang=? WHERE id=?", (body["lang"], oid))
                return self._json(orchestrator.owner_row(oid))
            if u.path == "/api/review":
                gst = body.get("gst")
                return self._json(ledger.approve(int(body["bill_id"]), float(gst) if gst not in (None, "") else None))
            if u.path == "/api/portal/supplier_report":
                r = orchestrator.supplier_reported(oid, int(body["bill_id"]))
                return self._json({"ok": True, "message": r})
            if u.path == "/api/portal/eway":
                d = db.one("SELECT * FROM drafts WHERE id=? AND kind='eway' AND status='ready'", (int(body["draft_id"]),))
                if not d:
                    return self._json({"error": "draft is not ready"}, 400)
                p = json.loads(d["payload"])
                p["simulated_number"] = "SIM-" + str(random.randint(10**11, 10**12 - 1))
                db.run("UPDATE drafts SET payload=?, status='generated_simulated' WHERE id=?", (json.dumps(p), d["id"]))
                db.audit(d["owner_id"], "Human on mock portal", "e-way bill generated (simulated)", p["simulated_number"])
                return self._json(p)
            if u.path == "/api/portal/file":
                who = str(body.get("filed_by", "")).strip()[:60]
                if not who or body.get("return_type") not in ("GSTR-1", "GSTR-3B"):
                    return self._json({"error": "a person's name and a return type are required"}, 400)
                db.run("INSERT INTO filings(owner_id,period,return_type,filed_by,ts) VALUES(?,?,?,?,?)",
                       (oid, db.meta("period", ""), body["return_type"], who, db.now()))
                db.audit(oid, "Human on mock portal", f"{body['return_type']} filed (simulated)", who)
                return self._json({"ok": True})
            if u.path == "/api/reset":
                db.reset()
                return self._json({"ok": True})
            self._json({"error": "not found"}, 404)
        except Exception as e:
            self._json({"error": str(e)}, 500)


    def _whatsapp(self, raw):
        if not whatsapp.enabled():
            return self._send(503, "WhatsApp is not configured", "text/plain")
        if not whatsapp.signature_ok(raw, self.headers.get("X-Hub-Signature-256", "")):
            db.audit(None, whatsapp.AGENT, "webhook rejected: bad signature", "")
            return self._send(403, "bad signature", "text/plain")
        try:
            payload = json.loads(raw)
        except ValueError:
            return self._send(400, "bad json", "text/plain")
        whatsapp.enqueue(payload)  # answer Meta at once; the worker thread does the slow part
        return self._send(200, "ok", "text/plain")

    def _twilio(self, raw):
        if not twilio_wa.enabled():
            return self._send(503, "Twilio WhatsApp is not configured", "text/plain")
        fields = twilio_wa.parse_form(raw)
        url = twilio_wa.config()["url"] or "{}://{}{}".format(
            self.headers.get("X-Forwarded-Proto", "http").split(",")[0].strip(), self.headers.get("Host", ""),
            self.path)
        if not twilio_wa.signature_ok(url, fields, self.headers.get("X-Twilio-Signature", "")):
            db.audit(None, twilio_wa.AGENT, "webhook rejected: bad signature", url[:120])
            return self._send(403, "bad signature", "text/plain")
        return self._send(200, twilio_wa.answer(fields), "text/xml")  # replies ride on the answer

    def _dialog360(self, path, raw):
        if not dialog360.enabled():
            return self._send(503, "360dialog is not configured", "text/plain")
        if not dialog360.secret_ok(path[len("/webhook/360dialog/"):] if path.startswith("/webhook/360dialog/") else ""):
            db.audit(None, dialog360.AGENT, "webhook rejected: wrong or missing secret", "")
            return self._send(403, "forbidden", "text/plain")
        try:
            payload = json.loads(raw)
        except ValueError:
            return self._send(400, "bad json", "text/plain")
        dialog360.enqueue(payload)  # answer at once; the worker thread does the slow part
        return self._send(200, "ok", "text/plain")

    def _media(self, oid, body):
        """A real photo or voice note from the web chat's upload and record buttons."""
        kind = body.get("kind")
        try:
            data = base64.b64decode(str(body.get("data", "")), validate=True)
        except (binascii.Error, ValueError):
            return self._json({"error": "bad file"}, 400)
        if kind == "photo":
            return self._json({"replies": orchestrator.handle_photo(oid, data, str(body.get("mime", "")),
                                                                   str(body.get("caption", "")))})
        if kind == "audio":
            return self._json({"replies": orchestrator.handle_voice_note(oid, data, str(body.get("mime", "")))})
        return self._json({"error": "bad kind"}, 400)


STARTED = time.time()
CODE = hashlib.sha1(b"".join(p.read_bytes() for p in sorted(Path(__file__).parent.rglob("*.py")))).hexdigest()[:10]


class BillboServer(ThreadingHTTPServer):
    """One Billbo per port. On Windows, SO_REUSEADDR lets a second server share a port with an old one and
    requests go to whichever Windows picks, so Billbo asks for the port exclusively instead."""
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def serve(port=8000, host="127.0.0.1"):
    if not db.one("SELECT id FROM owners LIMIT 1"):
        db.reset()
    try:
        httpd = BillboServer((host, port), Handler)
    except OSError:
        print(f"Billbo is already running on port {port} (another window, or a VS Code terminal).\n"
              "Close that one first, then start Billbo again. Nothing was started.")
        sys.exit(1)
    print(f"Billbo prototype running: http://{host}:{port}  (Ctrl+C to stop)")
    print("  AI agents (Lyzr):      " + ("on" if lyzr.enabled() else "off"))
    print("  Photos read by:        " + (", then ".join(media.photo_readers()) or
                                         "nobody (set up the Lyzr Photo Reader or GEMINI_API_KEY)"))
    print("  Voice notes heard by:  " + (", then ".join(media.voice_readers()) or
                                         "nobody (double-click setup_voice.bat to install free offline Whisper)"))
    media.warm_up()
    lyzr.warm_up()  # open the connection to Lyzr now, not on the first message
    scheduler.start()  # Billbo's clock: due-date nudges, the weekly digest (jobs register in their modules)
    w = whatsapp.status()
    print("  WhatsApp:              " + (f"on, webhook at /webhook/whatsapp, {w['numbers']} linked number(s)"
                                         if w["enabled"] else "off (missing " + ", ".join(w["missing"]) + ")"))
    tg = telegram.status()
    if tg["enabled"]:
        telegram.start()
    print("  Telegram:              " + (f"on, polling for messages, {tg['chats']} linked chat(s)"
                                         if tg["enabled"] else "off (missing TELEGRAM_BOT_TOKEN)"))
    d = dialog360.status()
    print("  WhatsApp via 360dialog: " + (f"on, {d['sent']} of {d['limit']} sandbox messages used"
                                          if d["enabled"] else "off (missing " + ", ".join(d["missing"]) + ")"))
    t = twilio_wa.status()
    print("  WhatsApp via Twilio:   " + (f"on, webhook at /webhook/twilio, {t['numbers']} linked number(s)"
                                         if t["enabled"] else "off (missing " + ", ".join(t["missing"]) + ")"))
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
