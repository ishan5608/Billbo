"""Outbox: Billbo writes to an owner first (a due-date nudge, a weekly digest, a ready reminder), not only in reply.

push() records the message in the owner's Billbo chat, exactly like a reply, and delivers it to every phone the
owner linked: Telegram, and WhatsApp through whichever WhatsApp connection is switched on (Meta, Twilio or
360dialog). The web chat always shows it. A phone that cannot be reached is logged, never raised.

buttons: optional quick replies, [{"label": "Yes", "reply": "yes"}, ...]. Tapping one sends its "reply" text
as if the owner had typed it, so every button is handled by the same code as a typed message.
"""
from . import db

AGENT = "Billbo"


def phones(owner_id):
    """{'telegram': chat_id, 'whatsapp': number} for the phones this owner linked (and WhatsApp demo numbers)."""
    out = {r["channel"]: r["address"] for r in db.rows("SELECT channel, address FROM links WHERE owner_id=?", (owner_id,))}
    if "whatsapp" not in out:
        try:
            from . import whatsapp
            for number, oid in whatsapp.config()["numbers"].items():
                if oid == owner_id:
                    out["whatsapp"] = number
                    break
        except Exception:  # noqa: BLE001 - no WhatsApp set up
            pass
    return out


def _send_whatsapp(number, text, buttons=None):
    from . import dialog360, twilio_wa, whatsapp
    for mod in (whatsapp, twilio_wa, dialog360):
        try:
            if mod.enabled():
                if buttons and mod is whatsapp:  # Meta shows reply buttons; the others get the words to type
                    return whatsapp.send_with_buttons(number, text, buttons) is not False
                return mod.send_text(number, text + whatsapp.options_line(text, buttons)) is not False
        except Exception as e:  # noqa: BLE001
            db.audit(None, "Outbox", "WhatsApp send failed", f"{mod.__name__}: {type(e).__name__}"[:120])
            return False
    return False


def deliver(owner_id, text, buttons=None):
    """Send text to the owner's linked phones (not the web chat). Returns the channels that took it."""
    sent, p = [], phones(owner_id)
    if "telegram" in p:
        from . import telegram
        try:
            if telegram.enabled():
                send = getattr(telegram, "send_with_buttons", None)
                ok = send(p["telegram"], text, buttons) if (send and buttons) else telegram.send_text(p["telegram"], text)
                if ok:
                    sent.append("telegram")
        except Exception as e:  # noqa: BLE001 - the web chat still has the message
            db.audit(owner_id, "Outbox", "Telegram send failed", type(e).__name__)
    if "whatsapp" in p and _send_whatsapp(p["whatsapp"], text, buttons):
        sent.append("whatsapp")
    return sent


def push(owner_id, text, agent=AGENT, buttons=None, kind="text"):
    """Billbo writes first: record the message in the owner's chat and deliver it to their phones.
    Returns {"text", "agent", "buttons", "sent_to"}."""
    from .agents.orchestrator import say
    reply = say(owner_id, text, agent, buttons=buttons, kind=kind)
    reply["sent_to"] = deliver(owner_id, reply["text"], buttons)
    db.audit(owner_id, agent, "sent first (outbox)", reply["text"][:80])
    return reply
