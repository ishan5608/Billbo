"""WhatsApp through the 360dialog Sandbox: free, official, no Meta business verification.

    phone --WhatsApp--> 360dialog --webhook--> POST /webhook/360dialog/<secret> --> same handling
    phone <--WhatsApp-- 360dialog <--POST /v1/messages-- Billbo's answer

What the sandbox allows (docs.360dialog.com, Dec 2026), and what Billbo does about it:
* Text only: media upload and download are not supported. A photo or voice note gets a short note
  pointing to the web chat, which reads photos and voice notes.
* 25 messages per key in total, counting every request that reaches the messaging API, even refused
  ones; then HTTP 429. Billbo sends each answer as ONE message, counts what it sends (the count
  survives a demo reset), and stops sending at the limit.
* One recipient per key: the phone that sent START. Its number must be in WHATSAPP_NUMBERS.
* Webhooks are not signed, so the webhook path carries a random secret (D360_WEBHOOK_SECRET); a
  call without it is refused.

Setup: send START on WhatsApp to +55 11 4673 3492, put the key it replies with in prototype/.env as
D360_API_KEY, start Billbo and the ngrok tunnel, then run  python -m billbo.dialog360 setup
(it makes the secret if needed and points the sandbox's webhook at the ngrok address).
Standard library only.
"""
import hmac
import json
import re
import secrets
import urllib.error
import urllib.request

from . import db, lyzr, whatsapp
from .lyzr import _setting

BASE = "https://waba-sandbox.360dialog.io"
LIMIT = 25
TIMEOUT = 30
MAX_TEXT = 4000
AGENT = "WhatsApp (360dialog)"
NO_MEDIA = ("This WhatsApp test number can only read text. Type the bill or the question here, or send "
            "the photo or voice note in the Billbo web chat, which reads both.")


def config():
    users = {}
    for pair in re.split(r"[,\s]+", _setting("D360_USER_IDS")):
        if "=" in pair and pair.split("=", 1)[1].strip().isdigit():
            users[pair.split("=", 1)[0].strip()] = int(pair.split("=", 1)[1])
    return {"key": _setting("D360_API_KEY"), "base": _setting("D360_BASE", BASE).rstrip("/") or BASE,
            "secret": _setting("D360_WEBHOOK_SECRET"), "numbers": whatsapp.config()["numbers"],
            "users": users, "limit": int(_setting("D360_LIMIT", str(LIMIT)) or LIMIT)}


def enabled():
    c = config()
    return bool(c["key"] and c["secret"])  # phones come from WHATSAPP_NUMBERS or are linked from the workspace


def status():
    c = config()
    return {"enabled": enabled(), "numbers": len(c["numbers"]) + len(c["users"]),
            "sent": used(), "limit": c["limit"],
            "missing": [k for k, v in (("D360_API_KEY", c["key"]), ("D360_WEBHOOK_SECRET", c["secret"]),
                                       ("WHATSAPP_NUMBERS", c["numbers"] or c["users"])) if not v]}


# ---------- the 25-message budget (kept outside the tables a demo reset clears) ----------

def _counter_table():
    db.run("CREATE TABLE IF NOT EXISTS counters(key TEXT PRIMARY KEY, value INTEGER)")


def _key_id():
    return "d360:" + config()["key"][-6:]


def used():
    _counter_table()
    r = db.one("SELECT value FROM counters WHERE key=?", (_key_id(),))
    return int(r["value"]) if r else 0


def _count_one():
    _counter_table()
    with db._lock:
        n = used() + 1
        db.run("INSERT OR REPLACE INTO counters(key,value) VALUES(?,?)", (_key_id(), n))
    return n


# ---------- webhook ----------

def secret_ok(given):
    s = config()["secret"]
    return bool(s) and hmac.compare_digest(given or "", s)


def _extract_message(m):
    """A copy of message m with "from" filled in, or None when it is not an owner message."""
    if not (isinstance(m, dict) and m.get("id") and (m.get("from") or m.get("from_user_id"))):
        return None
    m = dict(m)
    m["from"] = m.get("from") or m.get("from_user_id")
    return m


def incoming(payload):
    """Owner messages in a Cloud-API-style payload. Sandbox accounts with a business-scoped user ID
    send from_user_id instead of from."""
    out = []
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            for m in (change.get("value") or {}).get("messages") or []:
                msg = _extract_message(m)
                if msg is not None:
                    out.append(msg)
    return out


def owner_for(sender):
    from . import workspace
    c = config()
    digits = re.sub(r"\D", "", sender) if re.fullmatch(r"\+?\d+", sender) else None
    linked = workspace.linked_owner("whatsapp", digits or sender)  # a workspace link wins over .env
    if linked:
        return linked
    if sender in c["users"]:
        return c["users"][sender]
    return c["numbers"].get(digits) if digits else None


# ---------- sending ----------

def _http(method, url, headers, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        raw = r.read(1_000_000)
        return json.loads(raw.decode("utf-8")) if raw else {}


# Tests replace this with a fake so they never touch the network.
_transport = _http


def _headers():
    return {"D360-API-KEY": config()["key"], "Content-Type": "application/json"}


def send_text(to, text):
    """One message (the sandbox counts every request). Returns True if 360dialog accepted it."""
    c = config()
    owner = owner_for(to)
    if used() >= c["limit"]:
        db.audit(owner, AGENT, "not sent: the sandbox's message limit is used up",
                 f"{c['limit']} messages; get a new key or switch route")
        return False
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT - 40].rstrip() + "\n(…the rest is in the Billbo web chat)"
    body = {"messaging_product": "whatsapp", "recipient_type": "individual", "type": "text",
            "text": {"preview_url": False, "body": text}}
    if re.fullmatch(r"\+?\d+", to):
        body["to"] = re.sub(r"\D", "", to)
    else:
        body["recipient"] = to  # a business-scoped user ID
    n = _count_one()
    try:
        _transport("POST", f"{c['base']}/v1/messages", _headers(), body)
        if n >= c["limit"] - 3:
            db.audit(owner, AGENT, "sandbox messages left", str(max(c["limit"] - n, 0)))
        return True
    except (OSError, ValueError) as e:  # URLError, HTTPError and TimeoutError are OSErrors
        detail = f"{type(e).__name__}: {e}"
        if isinstance(e, urllib.error.HTTPError):
            try:
                detail += " " + e.read()[:200].decode("utf-8", "replace")
            except Exception:
                pass
        db.audit(owner, AGENT, "reply could not be sent", detail[:200])
        return False


def _no_media(media_id):
    raise whatsapp.MediaUnavailable(NO_MEDIA)


def process(payload):
    for phone, why in whatsapp.failed_deliveries(payload):
        db.audit(owner_for(phone), AGENT, "360dialog could not deliver a reply", why[:200])
    out = []
    for m in incoming(payload):
        try:
            out += whatsapp.handle_message(m, send=send_text, fetch=_no_media, owner_lookup=owner_for,
                                           combine=True)
        except Exception as e:  # one bad message must not stop the rest
            db.audit(None, AGENT, "message failed", f"{type(e).__name__}: {e}"[:200])
    return out


def enqueue(payload):
    whatsapp.enqueue(lambda: process(payload))


# ---------- one-time setup ----------

def _save_setting(name, value):
    path = lyzr.ENV_FILE
    text = path.read_text(encoding="utf-8-sig") if path.exists() else ""
    if re.search(rf"^{name}=.*$", text, flags=re.M):
        text = re.sub(rf"^{name}=.*$", f"{name}={value}", text, flags=re.M)
    else:
        text = text.rstrip("\n") + f"\n{name}={value}\n"
    path.write_text(text, encoding="utf-8")


def setup(public_base):
    """Make the webhook secret if needed and point the sandbox's webhook at Billbo. Not a message:
    it does not use up the 25."""
    c = config()
    if not c["key"]:
        raise SystemExit("D360_API_KEY is empty in prototype/.env. Send START on WhatsApp to "
                         "+55 11 4673 3492 and paste the key it replies with.")
    if not c["secret"]:
        _save_setting("D360_WEBHOOK_SECRET", secrets.token_urlsafe(18))
        c = config()
    url = public_base.rstrip("/") + "/webhook/360dialog/" + c["secret"]
    _transport("POST", f"{c['base']}/v1/configs/webhook", _headers(), {"url": url})
    return url


if __name__ == "__main__":
    import sys
    if len(sys.argv) >= 2 and sys.argv[1] == "setup":
        domain = (sys.argv[2] if len(sys.argv) > 2 else _setting("NGROK_DOMAIN")).strip()
        if not domain:
            raise SystemExit("Give the public address: python -m billbo.dialog360 setup your-name.ngrok-free.dev")
        base = domain if domain.startswith("https://") else "https://" + domain
        try:
            setup(base)
        except urllib.error.HTTPError as e:
            raise SystemExit(f"360dialog answered {e.code}: {e.read()[:200].decode('utf-8', 'replace')}")
        except OSError as e:  # includes urllib.error.URLError
            raise SystemExit(f"Could not reach 360dialog: {e}")
        print("Done. 360dialog now sends your WhatsApp messages to", base + "/webhook/360dialog/<secret>")
        print("Billbo reads the new settings at once. Message the sandbox number 'due' to try it.")
        print(f"Sandbox messages used so far: {used()} of {config()['limit']}.")
    else:
        s = status()
        print(json.dumps(s, indent=2))
