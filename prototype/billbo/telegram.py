"""Telegram: the owner chats with Billbo through a Telegram bot. Same agents and rules as WhatsApp.

    phone --Telegram--> api.telegram.org <--getUpdates (long polling)-- Billbo on the laptop
    phone <--Telegram-- api.telegram.org <--sendMessage-- Billbo's replies

* No tunnel and no webhook: Billbo asks Telegram for new messages itself, so it works from any
  laptop with internet, behind any campus network that lets api.telegram.org through.
* Free, no business verification, no message limit for a demo. Photos (also PDF bills sent as
  files) and voice notes work: Billbo downloads them with getFile, then the Lyzr Photo Reader and
  Whisper copy them to text as on WhatsApp.
* Only chats listed in TELEGRAM_CHATS are served (each mapped to a demo owner). Anyone else gets one
  short note with their chat id, so a teammate can link their own chat, and is otherwise ignored.
* Billbo only ever replies to the owner who wrote. The bot token never appears in the audit log.

Settings (prototype/.env): TELEGRAM_BOT_TOKEN (from @BotFather), TELEGRAM_CHATS (e.g. 123456789=1).
Setup steps: docs/TELEGRAM_SETUP.md. Standard library only.
"""
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import db, whatsapp
from .lyzr import _setting

API = "https://api.telegram.org/"
POLL_SECONDS = 25          # long-poll wait; Telegram answers as soon as a message arrives
TIMEOUT = POLL_SECONDS + 15
MAX_TEXT = 4000            # Telegram allows 4096 characters per message
MAX_FILE = 20 * 1024 * 1024  # bots can download files up to 20 MB
AGENT = "Telegram"
HELP = ("Hi, I am Billbo. Send me a bill photo (or a PDF bill), a GST notice photo, a voice note, "
        "or a message like 'due' or 'kal do lakh ka maal Ram Traders Goa ja raha hai'. On Billbo Ultra, "
        "type /Billbom and a question to ask Billbom, your AI Accountant.")
COMMANDS = [{"command": "billbom", "description": "Ask Billbom, your AI Accountant (Billbo Ultra)"},
            {"command": "help", "description": "What Billbo can do"}]


def config():
    chats = {}
    for pair in re.split(r"[,\s]+", _setting("TELEGRAM_CHATS")):
        if "=" in pair:
            cid, oid = pair.split("=", 1)
            if re.fullmatch(r"-?\d+", cid.strip()) and oid.strip().isdigit():
                chats[cid.strip()] = int(oid.strip())
    return {"token": _setting("TELEGRAM_BOT_TOKEN"), "chats": chats}


def enabled():
    return bool(config()["token"])


def status():
    c = config()
    return {"enabled": enabled(), "chats": len(c["chats"]), "polling": bool(_poller and _poller.is_alive()),
            "missing": [k for k, v in (("TELEGRAM_BOT_TOKEN", c["token"]), ("TELEGRAM_CHATS", c["chats"]))
                        if not v]}


_me = {"name": None, "checked": 0.0}


def bot_username():
    """The bot's @username for t.me links (asked once; a failure is retried after a minute)."""
    if _me["name"] or not enabled() or time.time() - _me["checked"] < 60:
        return _me["name"]
    _me["checked"] = time.time()
    try:
        _me["name"] = (_call("getMe", {}, 10) or {}).get("username")
    except Exception:
        pass
    return _me["name"]


def _hide(text):
    """Never let the bot token reach a log."""
    t = config()["token"]
    return text.replace(t, "<token>") if t else text


# ---------- Bot API calls ----------

def _http(method, url, body=None, timeout=TIMEOUT):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json"} if data else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read(MAX_FILE + 1)
        if len(raw) > MAX_FILE:
            raise ValueError("file too large")
        if "json" in (r.headers.get("Content-Type") or ""):
            return json.loads(raw.decode("utf-8"))
        return raw


# Tests replace this with a fake so they never touch the network.
_transport = _http


def _call(name, body=None, timeout=TIMEOUT):
    got = _transport("POST", f"{API}bot{config()['token']}/{name}", body or {}, timeout)
    if not isinstance(got, dict) or not got.get("ok"):
        raise ValueError(f"Telegram {name} failed: {str(got)[:150]}")
    return got.get("result")


def send_text(chat_id, text):
    """Send one reply (split if long). Returns True if Telegram accepted every part."""
    ok = True
    for part in [text[i:i + MAX_TEXT] for i in range(0, len(text), MAX_TEXT)] or [""]:
        try:
            _call("sendMessage", {"chat_id": int(chat_id), "text": part, "disable_web_page_preview": True}, 30)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
            ok = False
            db.audit(config()["chats"].get(str(chat_id)), AGENT, "reply could not be sent",
                     _hide(f"{type(e).__name__}: {e}")[:200])
    return ok


def download(file_id):
    """getFile gives a path; the file itself is at /file/bot<token>/<path>."""
    f = _call("getFile", {"file_id": file_id}, 30)
    if not isinstance(f, dict) or not f.get("file_path"):
        raise ValueError("no file path")
    if int(f.get("file_size") or 0) > MAX_FILE:
        raise ValueError("file too large")
    data = _transport("GET", f"{API}file/bot{config()['token']}/{f['file_path']}", None, 60)
    if not isinstance(data, (bytes, bytearray)):
        raise ValueError("file download failed")
    return bytes(data), ""


# ---------- one update ----------

def to_message(update):
    """Turn a Telegram update into the message shape the WhatsApp route already handles."""
    msg = update.get("message") or {}
    chat = (msg.get("chat") or {}).get("id")
    if chat is None or "message_id" not in msg:
        return None
    m = {"from": str(chat), "id": f"tg:{chat}:{msg['message_id']}", "timestamp": str(msg.get("date", ""))}
    caption = msg.get("caption", "")
    if msg.get("photo"):
        sizes = [p for p in msg["photo"] if int(p.get("file_size") or 0) <= MAX_FILE] or msg["photo"]
        best = max(sizes, key=lambda p: int(p.get("width", 0)) * int(p.get("height", 0)))
        m.update(type="image", image={"id": best["file_id"], "mime_type": "image/jpeg", "caption": caption})
    elif msg.get("voice") or msg.get("audio"):
        a = msg.get("voice") or msg.get("audio")
        m.update(type="audio", audio={"id": a["file_id"], "mime_type": a.get("mime_type") or "audio/ogg"})
    elif msg.get("document"):
        d = msg["document"]
        m.update(type="document", document={"id": d["file_id"], "mime_type": d.get("mime_type", ""),
                                            "caption": caption})
    elif "text" in msg:
        text = msg["text"]
        if text.split(" ", 1)[0].split("@", 1)[0] in ("/start", "/help") and len(text.split()) == 1:
            m.update(type="help")
        else:
            m.update(type="text", text={"body": text})
    else:
        m.update(type=next((k for k in ("sticker", "video", "video_note", "location", "contact", "poll")
                            if k in msg), "other"))
    return m


_told_unlinked = set()


def owner_for(chat_id):
    """A chat linked from the workspace with a one-time code, or else TELEGRAM_CHATS in .env.
    The workspace link wins: it is the newer, deliberate choice (".env" is only the first setup)."""
    from . import workspace
    return workspace.linked_owner("telegram", chat_id) or config()["chats"].get(str(chat_id))


def _typing(chat_id):
    """Show 'typing…' in the owner's Telegram chat until the returned stop() is called. Telegram clears the
    indicator after about 5 seconds, so it is sent again every 4 while Billbo works. Never fails the reply."""
    done = threading.Event()

    def run():
        while not done.is_set():
            try:
                _call("sendChatAction", {"chat_id": int(chat_id), "action": "typing"}, 5)
            except Exception:  # noqa: BLE001 - a missing indicator must not stop the answer
                return
            done.wait(4)
    threading.Thread(target=run, name="telegram-typing", daemon=True).start()
    return done.set


def handle_update(update):
    from . import workspace
    m = to_message(update)
    if m is None:
        return []
    if m["type"] == "text" and workspace.LINK_WORD.match(m["text"]["body"]):
        out = whatsapp.handle_message(m, send=send_text, fetch=download, owner_lookup=owner_for, channel="telegram")
        if not out and owner_for(m["from"]) is None and whatsapp._first_time(m["id"] + ":bad-code"):
            send_text(m["from"], "That link code has expired or was already used. Open your Billbo workspace, go to "
                                 "Business and phone, and tap 'Connect Telegram' for a new one.")
        return out
    owner_id = owner_for(m["from"])
    if owner_id is None:
        db.audit(None, AGENT, "ignored message from a chat that is not linked", m["from"][-4:].rjust(10, "*"))
        if m["from"] not in _told_unlinked:  # once, so a stranger cannot make the bot chatter
            _told_unlinked.add(m["from"])
            send_text(m["from"], "This chat is not linked to a Billbo business yet. Open your Billbo workspace, "
                                 "go to Business and phone, and tap 'Connect Telegram'. "
                                 f"(Or ask the Billbo team to add chat id {m['from']}.)")
        return []
    if m["type"] == "help":
        from .agents import orchestrator
        if not whatsapp._first_time(m["id"]):
            return []
        r = orchestrator.say(owner_id, HELP, AGENT)
        send_text(m["from"], r["text"])
        return [r]
    stop = _typing(m["from"])  # the owner sees Billbo typing at once, not silence while the agents work
    try:
        return whatsapp.handle_message(m, send=send_text, fetch=download, owner_lookup=owner_for, channel="telegram")
    finally:
        stop()


def poll_once(offset=None, wait=POLL_SECONDS):
    """Fetch and handle one batch of updates. Returns the next offset."""
    body = {"timeout": wait, "allowed_updates": ["message"]}
    if offset is not None:
        body["offset"] = offset
    updates = _call("getUpdates", body, wait + 15) or []
    for u in updates:
        offset = max(offset or 0, int(u.get("update_id", 0)) + 1)
        try:
            handle_update(u)
        except Exception as e:  # one bad message must not stop the rest
            db.audit(None, AGENT, "message failed", _hide(f"{type(e).__name__}: {e}")[:200])
    return offset


# ---------- the polling thread ----------

_poller = None
_stop = threading.Event()


def _run():
    offset, backoff = None, 2
    try:
        _call("deleteWebhook", {"drop_pending_updates": False}, 30)  # polling and a webhook cannot mix
    except Exception:
        pass
    try:  # the "/" menu in Telegram lists /billbom (Telegram command names are lower case; /Billbom works too)
        _call("setMyCommands", {"commands": COMMANDS}, 30)
    except Exception:
        pass
    while not _stop.is_set():
        try:
            offset = poll_once(offset)
            backoff = 2
        except Exception as e:
            db.audit(None, AGENT, "could not reach Telegram; retrying", _hide(f"{type(e).__name__}: {e}")[:200])
            _stop.wait(backoff)
            backoff = min(backoff * 2, 60)


def start():
    """Called by the server at startup when TELEGRAM_BOT_TOKEN is set."""
    global _poller
    if not enabled() or (_poller and _poller.is_alive()):
        return False
    _stop.clear()
    _poller = threading.Thread(target=_run, name="telegram-poller", daemon=True)
    _poller.start()
    return True


def stop():
    _stop.set()


if __name__ == "__main__":
    c = config()
    if not c["token"]:
        raise SystemExit("TELEGRAM_BOT_TOKEN is empty in prototype/.env. See docs/TELEGRAM_SETUP.md.")
    try:
        me = _call("getMe", {}, 30)
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise SystemExit("Could not reach Telegram: " + _hide(str(e)))
    print(f"Bot @{me.get('username')} is ready. Linked chats: {len(c['chats'])}.")
    print("Message the bot from Telegram. An unlinked chat is told its chat id; put it in TELEGRAM_CHATS.")
