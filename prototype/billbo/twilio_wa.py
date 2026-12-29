"""WhatsApp through Twilio: the second route to the same Billbo, for when Meta's own Cloud API is not
usable yet (a new Meta business portfolio cannot send until the business is verified: error 131031).

    phone --WhatsApp--> Twilio --webhook--> POST /webhook/twilio --> same handling as the Meta route
    phone <--WhatsApp-- Twilio <--REST API-- Billbo's replies

* Twilio's WhatsApp Sandbox needs no business verification: each phone sends "join <code>" once.
* The same WHATSAPP_NUMBERS list decides who Billbo serves; anyone else is ignored and logged.
* Every webhook must carry a valid X-Twilio-Signature (HMAC-SHA1 with TWILIO_AUTH_TOKEN over the
  public URL plus the sorted form fields), so nobody else can post to it.
* Replies go back INSIDE the webhook answer (TwiML <Message>) when Billbo finishes within about
  12 seconds (Twilio waits 15). A Twilio trial account refuses free text sent through the Messages
  API (error 21654 "ContentSid Required") but delivers webhook replies. A slower answer is kept and
  delivered with the reply to the owner's next message (they are told to send "ok"). With
  TWILIO_REPLY=api (a paid account) replies go through the Messages API instead.

Settings (prototype/.env): TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_WHATSAPP_FROM (the sandbox
number, default whatsapp:+14155238886), TWILIO_WEBHOOK_URL (optional: the exact public URL set in
Twilio, if the Host header does not give it), WHATSAPP_NUMBERS.
Check sending with:  python -m billbo.twilio_wa 919876543210
Standard library only.
"""
import base64
import hashlib
import hmac
import json
import re
import threading
import urllib.error
import urllib.parse
import urllib.request

from . import db, whatsapp
from .lyzr import _setting

API = "https://api.twilio.com/2010-04-01/Accounts/"
SANDBOX = "whatsapp:+14155238886"
TIMEOUT = 30
MAX_TEXT = 1500            # Twilio caps a WhatsApp body at 1600 characters
MAX_MEDIA = whatsapp.MAX_MEDIA
AGENT = "WhatsApp (Twilio)"
EMPTY_TWIML = '<?xml version="1.0" encoding="UTF-8"?><Response></Response>'
TWIML_BUDGET = 12          # seconds; Twilio gives a webhook 15
STILL_WORKING = ("Working on it. Send 'ok' in a minute and I will reply with the answer.")
_pending = {}              # phone -> replies that missed their webhook answer
_pending_lock = threading.Lock()
_phone_locks = {}


def config():
    return {"sid": _setting("TWILIO_ACCOUNT_SID"), "token": _setting("TWILIO_AUTH_TOKEN"),
            "from": _setting("TWILIO_WHATSAPP_FROM", SANDBOX) or SANDBOX,
            "url": _setting("TWILIO_WEBHOOK_URL"), "numbers": whatsapp.config()["numbers"],
            "reply": "api" if _setting("TWILIO_REPLY").lower() == "api" else "twiml"}


def enabled():
    c = config()
    return bool(c["sid"] and c["token"] and c["numbers"])


def status():
    c = config()
    return {"enabled": enabled(), "numbers": len(c["numbers"]),
            "missing": [k for k, v in (("TWILIO_ACCOUNT_SID", c["sid"]), ("TWILIO_AUTH_TOKEN", c["token"]),
                                       ("WHATSAPP_NUMBERS", c["numbers"])) if not v]}


# ---------- webhook checks ----------

def expected_signature(url, params, token):
    """Twilio: base64(HMAC-SHA1(auth token, url + each form field name and value, sorted by name))."""
    data = url + "".join(k + v for k, v in sorted(params.items()))
    return base64.b64encode(hmac.new(token.encode(), data.encode("utf-8"), hashlib.sha1).digest()).decode()


def signature_ok(url, params, header):
    token = config()["token"]
    if not token or not header:
        return False
    return hmac.compare_digest(expected_signature(url, params, token), header)


def parse_form(raw):
    """Twilio posts application/x-www-form-urlencoded; each field appears once."""
    return dict(urllib.parse.parse_qsl(raw.decode("utf-8", "replace"), keep_blank_values=True))


# ---------- Twilio REST calls ----------

def _basic():
    c = config()
    return "Basic " + base64.b64encode(f"{c['sid']}:{c['token']}".encode()).decode()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _http(method, url, headers, form=None):
    """Returns parsed JSON, raw bytes, or ('redirect', location) for a 3xx (media lives on a CDN that
    must not get the Twilio password)."""
    data = urllib.parse.urlencode(form).encode() if form is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/x-www-form-urlencoded")
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        r = opener.open(req, timeout=TIMEOUT)
    except urllib.error.HTTPError as e:
        if e.code in (301, 302, 303, 307, 308) and e.headers.get("Location"):
            return ("redirect", e.headers["Location"])
        raise
    with r:
        raw = r.read(MAX_MEDIA + 1)
        if len(raw) > MAX_MEDIA:
            raise ValueError("media too large")
        if "json" in (r.headers.get("Content-Type") or ""):
            return json.loads(raw.decode("utf-8"))
        return raw


# Tests replace this with a fake so they never touch the network.
_transport = _http


def send_text(to, text):
    """Send one reply through Twilio (split if long). Returns True if Twilio accepted every part."""
    c = config()
    to = "whatsapp:+" + re.sub(r"\D", "", to)
    ok = True
    for part in [text[i:i + MAX_TEXT] for i in range(0, len(text), MAX_TEXT)] or [""]:
        try:
            _transport("POST", f"{API}{c['sid']}/Messages.json", {"Authorization": _basic()},
                       {"From": c["from"], "To": to, "Body": part})
        except (OSError, ValueError) as e:  # URLError and TimeoutError are OSError subclasses
            ok = False
            detail = f"{type(e).__name__}: {e}"
            if isinstance(e, urllib.error.HTTPError):
                try:
                    detail += " " + e.read()[:200].decode("utf-8", "replace")
                except Exception:
                    pass
            db.audit(c["numbers"].get(to[10:]), AGENT, "reply could not be sent", detail[:200])
    return ok


def download_media(url):
    """Twilio media URLs need the account's password; they then redirect to a signed CDN link."""
    if not url.startswith("https://api.twilio.com/"):
        raise ValueError("unexpected media host")
    got = _transport("GET", url, {"Authorization": _basic()})
    for _ in range(3):
        if isinstance(got, tuple) and got[0] == "redirect":
            got = _transport("GET", got[1], {})
        else:
            break
    if not isinstance(got, (bytes, bytearray)):
        raise ValueError("media download failed")
    return bytes(got), ""


# ---------- one incoming message ----------

def _media_count(f):
    try:
        return min(int(f.get("NumMedia") or 0), 10)
    except ValueError:
        return 0


def _media_message(f, base, sid, i, caption):
    url, mime = f.get(f"MediaUrl{i}", ""), f.get(f"MediaContentType{i}", "")
    if mime.startswith("audio/"):
        return dict(base, id=f"{sid}-{i}", type="audio", audio={"id": url, "mime_type": mime})
    if mime.startswith("image/"):
        return dict(base, id=f"{sid}-{i}", type="image",
                    image={"id": url, "mime_type": mime, "caption": caption if i == 0 else ""})
    return dict(base, id=f"{sid}-{i}", type="document", document={"id": url, "mime_type": mime})


def _plain_message(f, base, sid, caption):
    if f.get("ButtonText") or f.get("ButtonPayload"):
        return dict(base, id=sid, type="button", button={"text": f.get("ButtonText") or f.get("ButtonPayload")})
    if f.get("Latitude"):
        return dict(base, id=sid, type="location")
    return dict(base, id=sid, type="text", text={"body": caption})


def to_messages(f):
    """Turn Twilio's form fields into the message shape the Meta route already handles."""
    phone = re.sub(r"\D", "", f.get("From", "").replace("whatsapp:", ""))
    sid = f.get("MessageSid") or f.get("SmsMessageSid") or ""
    if not phone or not sid:
        return []
    base = {"from": phone, "timestamp": ""}
    n = _media_count(f)
    caption = f.get("Body", "")
    if not n:
        return [_plain_message(f, base, sid, caption)]
    return [_media_message(f, base, sid, i, caption) for i in range(n)]


def process(fields):
    out = []
    if fields.get("MessageStatus") in ("failed", "undelivered"):  # a status callback, not a message
        phone = re.sub(r"\D", "", fields.get("To", ""))
        db.audit(config()["numbers"].get(phone), AGENT, "Twilio could not deliver a reply",
                 f"{fields.get('ErrorCode', '?')} {fields.get('ErrorMessage', '')}".strip()[:200])
        return out
    for m in to_messages(fields):
        try:
            out += whatsapp.handle_message(m, send=send_text, fetch=download_media)
        except Exception as e:  # one bad message must not stop the rest
            db.audit(None, AGENT, "message failed", f"{type(e).__name__}: {e}"[:200])
    return out


def enqueue(fields):
    whatsapp.enqueue(lambda: process(fields))


def _escape(t):
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def twiml(texts):
    parts = [t[i:i + MAX_TEXT] for t in texts for i in range(0, max(len(t), 1), MAX_TEXT)]
    return ('<?xml version="1.0" encoding="UTF-8"?><Response>'
            + "".join(f"<Message>{_escape(p)}</Message>" for p in parts) + "</Response>")


def _keep(phone, text):
    with _pending_lock:
        _pending.setdefault(phone, []).append(text)


def answer(fields, budget=None):
    """The webhook in reply mode 'twiml': handle the message and return the TwiML to answer with.
    Replies that are not ready within the budget are kept for the owner's next message."""
    if config()["reply"] == "api":
        enqueue(fields)
        return EMPTY_TWIML
    phone = re.sub(r"\D", "", fields.get("From", "").replace("whatsapp:", ""))
    out, late = [], {"on": False}

    def collect(to, text):
        with _pending_lock:
            if late["on"]:
                _pending.setdefault(to, []).append(text)
            else:
                out.append(text)

    def work():
        with _phone_locks.setdefault(phone, threading.Lock()):  # one message at a time per phone
            if fields.get("MessageStatus") in ("failed", "undelivered"):
                process(fields)
                return
            for m in to_messages(fields):
                try:
                    whatsapp.handle_message(m, send=collect, fetch=download_media)
                except Exception as e:
                    db.audit(None, AGENT, "message failed", f"{type(e).__name__}: {e}"[:200])

    t = threading.Thread(target=work, name="twilio-reply", daemon=True)
    t.start()
    t.join(TWIML_BUDGET if budget is None else budget)
    with _pending_lock:
        if t.is_alive():
            late["on"] = True
            ready = _pending.pop(phone, []) + out
            out.clear()
            ready.append(STILL_WORKING)
            db.audit(config()["numbers"].get(phone), AGENT, "answer took too long; kept for the next message", "")
        else:
            ready = _pending.pop(phone, []) + out
    return twiml(ready) if ready else EMPTY_TWIML


if __name__ == "__main__":
    import sys
    s = status()
    if not s["enabled"]:
        print("Twilio WhatsApp is OFF. Missing in prototype/.env:", ", ".join(s["missing"]))
        raise SystemExit(1)
    if len(sys.argv) < 2:
        print("Usage: python -m billbo.twilio_wa <your WhatsApp number with country code, e.g. 919876543210>")
        raise SystemExit(1)
    ok = send_text(sys.argv[1], "Billbo here. Twilio route works. Send 'due', a bill photo or a voice note.")
    print("Sent. Check WhatsApp." if ok else "Twilio refused it. Check the audit log, the SID/token, and that "
          "this phone has sent the sandbox 'join <code>' message in the last 3 days.")
    raise SystemExit(0 if ok else 2)
