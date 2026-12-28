"""WhatsApp Cloud API channel: the owner chats with Billbo on real WhatsApp.

    Meta  --webhook-->  POST /webhook/whatsapp  -->  orchestrator (same agents as the web chat)
    Meta  <--Graph API--  replies sent back to the same owner

* Only numbers listed in WHATSAPP_NUMBERS are served (each mapped to a demo owner). Anyone else is
  ignored and logged: the prototype keeps to synthetic businesses and the team's own phones.
* Every webhook must carry Meta's X-Hub-Signature-256, checked with WHATSAPP_APP_SECRET.
* Meta retries a webhook it thinks failed, so message IDs are remembered and handled once.
* The webhook answers 200 at once; messages are handled one by one on a worker thread (Lyzr and the
  photo reader can take several seconds, and Meta expects a quick answer).
* Billbo only ever replies to the owner who wrote. Messages to suppliers stay drafts the owner forwards.

Settings (prototype/.env): WHATSAPP_TOKEN, WHATSAPP_PHONE_NUMBER_ID, WHATSAPP_VERIFY_TOKEN,
WHATSAPP_APP_SECRET, WHATSAPP_NUMBERS (e.g. 919876543210=1,919812345678=2), WHATSAPP_GRAPH_VERSION.
Setup steps: docs/WHATSAPP_SETUP.md. Check sending with:  python -m billbo.whatsapp 919876543210
Standard library only.
"""
import hashlib
import hmac
import json
import queue
import re
import threading
import time
import urllib.error
import urllib.request

from . import db, voice
from .lyzr import _setting

GRAPH = "https://graph.facebook.com/"
DEFAULT_VERSION = "v26.0"
TIMEOUT = 30
CONTENT_TYPE_JSON = "application/json"
MAX_TEXT = 4000            # WhatsApp allows 4096 characters per text message
MAX_MEDIA = 16 * 1024 * 1024
AGENT = "WhatsApp"
UNSUPPORTED = ("I can read bill photos (or PDF bills), notice photos, voice notes and text messages. "
               "Please send one of those.")


def config():
    numbers = {}
    for pair in re.split(r"[,\s]+", _setting("WHATSAPP_NUMBERS")):
        if "=" in pair:
            phone, oid = pair.split("=", 1)
            phone = re.sub(r"\D", "", phone)
            if phone and oid.strip().isdigit():
                numbers[phone] = int(oid.strip())
    return {"token": _setting("WHATSAPP_TOKEN"), "phone_number_id": _setting("WHATSAPP_PHONE_NUMBER_ID"),
            "verify_token": _setting("WHATSAPP_VERIFY_TOKEN"), "app_secret": _setting("WHATSAPP_APP_SECRET"),
            "version": _setting("WHATSAPP_GRAPH_VERSION", DEFAULT_VERSION), "numbers": numbers}


def enabled():
    c = config()
    return all(c[k] for k in ("token", "phone_number_id", "verify_token", "app_secret")) and bool(c["numbers"])


def status():
    c = config()
    return {"enabled": enabled(), "numbers": len(c["numbers"]),
            "missing": [k.upper() for k in ("token", "phone_number_id", "verify_token", "app_secret")
                        if not c[k]] + ([] if c["numbers"] else ["NUMBERS"])}


# ---------- webhook checks ----------

def verify(params):
    """Meta's one-time subscription check (GET). Returns the challenge to echo back, or None."""
    c = config()
    if (params.get("hub.mode") == "subscribe" and c["verify_token"]
            and hmac.compare_digest(params.get("hub.verify_token", ""), c["verify_token"])):
        return params.get("hub.challenge", "")
    return None


def signature_ok(raw_body, header):
    """X-Hub-Signature-256 is 'sha256=' + HMAC-SHA256 of the raw body with the app secret."""
    secret = config()["app_secret"]
    if not secret or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header[7:])


def incoming(payload):
    """The owner messages in a webhook payload (delivery receipts and other events are skipped)."""
    out = []
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            for m in value.get("messages") or []:
                if isinstance(m, dict) and m.get("id") and m.get("from"):
                    out.append(m)
    return out


def _first_time(msg_id):
    with db._lock:
        if db.one("SELECT 1 FROM wa_seen WHERE msg_id=?", (msg_id,)):
            return False
        db.run("INSERT INTO wa_seen(msg_id,ts) VALUES(?,?)", (msg_id, db.now()))
        return True


# ---------- Graph API calls ----------

def _http(method, url, headers, body=None):
    if isinstance(body, voice.Form):  # a media upload (voice replies)
        data, headers = body.data, dict(headers, **{"Content-Type": body.content_type})
    else:
        data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        raw = r.read(MAX_MEDIA + 1)
        if len(raw) > MAX_MEDIA:
            raise ValueError("media too large")
        if "json" in (r.headers.get("Content-Type") or ""):
            return json.loads(raw.decode("utf-8"))
        return raw


# Tests replace this with a fake so they never touch the network.
_transport = _http


def _auth():
    return {"Authorization": "Bearer " + config()["token"]}


def send_text(to, text):
    """Send one reply (split if longer than WhatsApp allows). Returns True if Meta accepted every part."""
    c = config()
    parts = [text[i:i + MAX_TEXT] for i in range(0, len(text), MAX_TEXT)] or [""]
    ok = True
    for part in parts:
        body = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": to, "type": "text",
                "text": {"preview_url": False, "body": part}}
        try:
            _transport("POST", f"{GRAPH}{c['version']}/{c['phone_number_id']}/messages",
                       dict(_auth(), **{"Content-Type": CONTENT_TYPE_JSON}), body)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
            ok = False
            db.audit(c["numbers"].get(to), AGENT, "reply could not be sent", f"{type(e).__name__}: {e}"[:200])
    return ok


MAX_BUTTONS, MAX_BUTTON_TITLE, MAX_BUTTON_BODY = 3, 20, 1024  # Meta's limits for reply buttons
BUTTON_ID = "reply:"  # our reply buttons' ids carry the reply text after this prefix


def options_line(text, buttons):
    """For a route without buttons: the words to type, unless the message already names every one of them."""
    replies = [b["reply"] for b in buttons or []]
    if all(re.search(r"(?<!\w)" + re.escape(r) + r"(?!\w)", text, re.I) for r in replies):
        return ""
    return "\n\nReply: " + " / ".join(replies)


def send_with_buttons(to, text, buttons):
    """A reply with up to 3 tap-to-answer buttons (Meta's interactive message). More buttons, long titles or a
    long text do not fit Meta's limits, so those go as plain text with the words to type."""
    if not buttons:
        return send_text(to, text)
    if (len(buttons) > MAX_BUTTONS or len(text) > MAX_BUTTON_BODY
            or any(len(b["label"]) > MAX_BUTTON_TITLE for b in buttons)):
        return send_text(to, text + options_line(text, buttons))
    c = config()
    body = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": to, "type": "interactive",
            "interactive": {"type": "button", "body": {"text": text},
                            "action": {"buttons": [{"type": "reply", "reply": {"id": BUTTON_ID + b["reply"],
                                                                               "title": b["label"]}}
                                                   for b in buttons]}}}
    try:
        _transport("POST", f"{GRAPH}{c['version']}/{c['phone_number_id']}/messages",
                   dict(_auth(), **{"Content-Type": CONTENT_TYPE_JSON}), body)
        return True
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        db.audit(c["numbers"].get(to), AGENT, "reply with buttons could not be sent, sent as text",
                 f"{type(e).__name__}: {e}"[:200])
        return send_text(to, text + options_line(text, buttons))


def send_audio(to, data, mime):
    """A voice reply: upload the audio to Meta, then send it as an audio message. OGG/Opus shows as a
    voice note; MP3 as an audio file. WhatsApp does not take WAV, so that is skipped (text only)."""
    c = config()
    ready = voice.prepare(data, mime, voice.WHATSAPP_AUDIO)
    if not ready:
        db.audit(c["numbers"].get(to), AGENT, "voice reply skipped", f"WhatsApp cannot play {mime}; install ffmpeg")
        return False
    data, mime = ready
    base = f"{GRAPH}{c['version']}/{c['phone_number_id']}"
    try:
        up = _transport("POST", f"{base}/media", _auth(), voice.Form(
            {"messaging_product": "whatsapp", "type": mime}, "file", "billbo." + voice.EXT.get(mime, "ogg"), mime, data))
        if not isinstance(up, dict) or not up.get("id"):
            raise ValueError("no media id")
        _transport("POST", f"{base}/messages", dict(_auth(), **{"Content-Type": CONTENT_TYPE_JSON}),
                   {"messaging_product": "whatsapp", "recipient_type": "individual", "to": to, "type": "audio",
                    "audio": {"id": up["id"]}})
        return True
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        db.audit(c["numbers"].get(to), AGENT, "voice reply could not be sent", f"{type(e).__name__}: {e}"[:200])
        return False


def download_media(media_id):
    """Two steps: ask Graph for the media's short-lived URL, then fetch it with the same token."""
    c = config()
    meta = _transport("GET", f"{GRAPH}{c['version']}/{media_id}?phone_number_id={c['phone_number_id']}",
                      _auth())
    if not isinstance(meta, dict) or not meta.get("url"):
        raise ValueError("no media URL")
    if int(meta.get("file_size") or 0) > MAX_MEDIA:
        raise ValueError("media too large")
    data = _transport("GET", meta["url"], _auth())
    if not isinstance(data, (bytes, bytearray)):
        raise ValueError("media download failed")
    return bytes(data), meta.get("mime_type", "")


# ---------- handling one message ----------

class MediaUnavailable(Exception):
    """A route that cannot fetch photos or voice notes; the message is said to the owner as is."""


def linked_text(owner):
    return (f"Linked! This chat is now connected to {owner['business']} on Billbo. Send a bill photo, a voice "
            "note, or type 'due'. Everything also shows in your Billbo workspace.")


def _redeem_link_code(m, send, channel, phone, workspace, orchestrator):
    """A text that is a one-time workspace code links this chat. Returns the replies sent, or None
    when the message is not a link code."""
    if m.get("type") != "text":
        return None
    linked = workspace.redeem(str((m.get("text") or {}).get("body", "")), channel, phone)
    if not linked:
        return None
    if not _first_time(m["id"]):
        return []
    r = orchestrator.say(linked["id"], linked_text(linked), "Workspace")
    send(phone, r["text"])
    return [r]


def _button_text(m):
    """The words a tapped button or list item stands for."""
    it = m.get("interactive") or {}
    choice = (it.get("button_reply") or it.get("list_reply") or m.get("button") or {})
    cid = str(choice.get("id") or "")  # our own buttons carry the exact reply word; others, their title
    said = cid[len(BUTTON_ID):] if cid.startswith(BUTTON_ID) else choice.get("title") or choice.get("text")
    return str(said or "")[:4000]


def _handle_media(owner_id, m, kind, fetch, orchestrator):
    item = m.get(kind) or {}
    mime = item.get("mime_type", "")
    if kind == "document" and not (mime.startswith("image/") or mime == "application/pdf"):
        return [orchestrator.say(owner_id, UNSUPPORTED, AGENT)]
    data, got_mime = fetch(item["id"])
    return orchestrator.handle_photo(owner_id, data, mime or got_mime, item.get("caption", ""))


def _dispatch(owner_id, m, kind, fetch, orchestrator):
    """Hand the message to the orchestrator by its type."""
    if kind == "text":
        return orchestrator.handle(owner_id, "text", str(m.get("text", {}).get("body", ""))[:4000])
    if kind in ("interactive", "button"):
        return orchestrator.handle(owner_id, "text", _button_text(m))
    if kind in ("image", "document"):
        return _handle_media(owner_id, m, kind, fetch, orchestrator)
    if kind == "audio":
        item = m.get("audio") or {}
        data, got_mime = fetch(item["id"])
        return orchestrator.handle_voice_note(owner_id, data, item.get("mime_type") or got_mime)
    db.audit(owner_id, AGENT, f"unsupported message type {kind}", "")
    return [orchestrator.say(owner_id, UNSUPPORTED, AGENT)]


def _replies_for(owner_id, m, kind, fetch, orchestrator):
    """Billbo's replies to one message, with media that cannot be fetched answered politely."""
    try:
        return _dispatch(owner_id, m, kind, fetch, orchestrator)
    except MediaUnavailable as e:
        db.audit(owner_id, AGENT, "photo or voice note not available on this route", kind or "")
        return [orchestrator.say(owner_id, str(e), AGENT)]
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError) as e:
        db.audit(owner_id, AGENT, "could not fetch the photo or voice note", f"{type(e).__name__}: {e}"[:200])
        return [orchestrator.say(owner_id, "That did not come through. Please send it again.", AGENT)]


def _send_replies(replies, phone, send, send_buttons, combine):
    if combine and len(replies) > 1:
        send(phone, "\n\n".join(r["text"] + options_line(r["text"], r.get("buttons")) for r in replies))
        return
    for r in replies:
        if r.get("buttons") and send_buttons:
            send_buttons(phone, r["text"], r["buttons"])
        else:
            send(phone, r["text"] + options_line(r["text"], r.get("buttons")))


def handle_message(m, send=None, fetch=None, owner_lookup=None, combine=False, channel="whatsapp", send_buttons=None,
                   send_voice=None):
    """Handle one incoming message and send Billbo's replies. Returns the replies sent.

    send(sender, text) and fetch(media_id) -> (bytes, mime) default to Meta's Graph API; the other
    routes (Twilio, 360dialog, Telegram) pass their own, so every route shares the rules below.
    owner_lookup(sender) -> owner id defaults to WHATSAPP_NUMBERS; phones linked from the workspace
    (a one-time code sent from the phone) are found too. combine=True sends all of one answer as a
    single message (for a route that counts messages).
    send_buttons(sender, text, buttons) sends a reply that carries quick replies (Meta's own route and Telegram);
    a route without it gets the words to type added to the text instead.
    send_voice(sender, bytes, mime) sends a voice reply (voice.py); it defaults to Meta's for Meta's own route,
    and routes that cannot send audio pass none."""
    if send is None:
        send_buttons = send_buttons or send_with_buttons
        if send_voice is None:
            send_voice = send_audio
    send, fetch = send or send_text, fetch or download_media
    from . import workspace
    from .agents import orchestrator  # imported here: the orchestrator imports half of Billbo
    phone = str(m.get("from", "")) if owner_lookup else re.sub(r"\D", "", str(m.get("from", "")))
    linked_replies = _redeem_link_code(m, send, channel, phone, workspace, orchestrator)
    if linked_replies is not None:
        return linked_replies
    owner_id = workspace.linked_owner(channel, phone) or (owner_lookup or config()["numbers"].get)(phone)
    if owner_id is None or not orchestrator.owner_row(owner_id):
        db.audit(None, AGENT, "ignored message from a number that is not linked", phone[-4:].rjust(10, "*"))
        return []
    if not _first_time(m["id"]):
        return []
    kind = m.get("type")
    replies = _replies_for(owner_id, m, kind, fetch, orchestrator)
    _send_replies(replies, phone, send, send_buttons, combine)
    if send_voice:  # after the text, so the owner is never kept waiting for the voice
        voice.reply_by_voice(owner_id, replies, kind == "audio", lambda data, mime: send_voice(phone, data, mime))
    return replies


def _failed_status(st):
    """(phone, reason) for one failed delivery status, or None when the status is not a failure."""
    if not (isinstance(st, dict) and st.get("status") == "failed"):
        return None
    err = (st.get("errors") or [{}])[0] or {}
    return (re.sub(r"\D", "", str(st.get("recipient_id", ""))),
            f"{err.get('code', '?')} {err.get('title', '')}".strip())


def failed_deliveries(payload):
    """Meta's delivery reports that say a reply never reached the phone (e.g. 131031 account locked)."""
    out = []
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            for st in (change.get("value") or {}).get("statuses") or []:
                failed = _failed_status(st)
                if failed is not None:
                    out.append(failed)
    return out


def process(payload):
    """Handle every owner message in a webhook payload, in order."""
    for phone, why in failed_deliveries(payload):
        db.audit(config()["numbers"].get(phone), AGENT, "Meta could not deliver a reply", why[:200])
    out = []
    for m in incoming(payload):
        try:
            out += handle_message(m)
        except Exception as e:  # one bad message must not stop the rest
            db.audit(None, AGENT, "message failed", f"{type(e).__name__}: {e}"[:200])
    return out


_queue = queue.Queue()
_worker = None
_worker_lock = threading.Lock()


def _work():
    while True:
        payload = _queue.get()
        try:
            payload() if callable(payload) else process(payload)
        finally:
            _queue.task_done()


def enqueue(payload):
    """Called by a webhook: hand the payload (Meta JSON, or a ready job from the Twilio route) to the
    worker thread and return at once. One worker keeps both routes' messages in order."""
    global _worker
    with _worker_lock:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_work, name="whatsapp-worker", daemon=True)
            _worker.start()
    _queue.put(payload)


def wait_idle(timeout=10):
    """Tests and the demo script: wait until queued messages are handled."""
    end = time.time() + timeout
    while _queue.unfinished_tasks and time.time() < end:
        time.sleep(0.02)
    return not _queue.unfinished_tasks


if __name__ == "__main__":
    import sys
    s = status()
    if not s["enabled"]:
        print("WhatsApp is OFF. Missing in prototype/.env:", ", ".join(s["missing"]))
        print("Setup steps: docs/WHATSAPP_SETUP.md")
        raise SystemExit(1)
    if len(sys.argv) < 2:
        print("Usage: python -m billbo.whatsapp <your WhatsApp number with country code, e.g. 919876543210>")
        raise SystemExit(1)
    to = re.sub(r"\D", "", sys.argv[1])
    c = config()
    # A free text message only reaches someone who wrote in the last 24 hours, so the check uses the
    # hello_world template that Meta adds to every test number.
    try:
        _transport("POST", f"{GRAPH}{c['version']}/{c['phone_number_id']}/messages",
                   dict(_auth(), **{"Content-Type": CONTENT_TYPE_JSON}),
                   {"messaging_product": "whatsapp", "to": to, "type": "template",
                    "template": {"name": "hello_world", "language": {"code": "en_US"}}})
        ok = True
    except urllib.error.HTTPError as e:
        print("Meta answered", e.code, e.read()[:300].decode("utf-8", "replace"))
        ok = False
    except (urllib.error.URLError, OSError) as e:
        print("Could not reach Meta:", e)
        ok = False
    if ok:
        print("Sent. Check WhatsApp on", to, "- then reply to it with a bill photo or a voice note.")
    else:
        print("Meta refused the message. Check WHATSAPP_TOKEN (temporary tokens last 24 hours), "
              "WHATSAPP_PHONE_NUMBER_ID, and that this number is added as a test recipient.")
        raise SystemExit(2)
