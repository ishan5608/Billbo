"""Orchestrator: routes every owner message to the right agent, keeps an audit trail, and applies
the plan (Free or Plus). Nothing here files a return or generates a real e-way bill."""
import contextvars
import functools
import json
import re

from .. import db, lyzr, media, nudges, plans, voice
from ..i18n import t
from ..util import find_amount, find_vehicle, inr, route_for
from . import advisor, chase, dispatch, intake, itc_guard, ledger, notice, returns

AGENT = "Orchestrator"
HELP = ("You can send me: a bill photo, a notice photo, or a voice note, or ask me anything about your GST. Or type: 'credit' (is my input "
        "credit safe), 'suppliers' (scorecard), 'due' (due dates), 'summary' (what am I signing), "
        "'hindi' / 'kannada' / 'english', 'voice on' / 'voice off', 'plan', 'upgrade', 'stop reminders' / 'start reminders'. "
        "On Billbo Ultra, start with /Billbom to ask Billbom, "
        "your AI Accountant: '/Billbom what should I do first this month?'")
# Quick replies (see say). Each "reply" is the exact word Billbo's own rules already accept, so a tap is
# answered at once by _resolve_pending or a one-word command, with no AI call in between.
YES_NO = [{"label": "Yes", "reply": "yes"}, {"label": "No", "reply": "no"}]
DIRECTION = [{"label": "I bought it", "reply": "bought"}, {"label": "I sold it", "reply": "sold"}]
BUYER_STATE = [{"label": "Karnataka", "reply": "karnataka"}, {"label": "Other state", "reply": "other"}]
AMOUNT_RIGHT = [{"label": "Yes, that's right", "reply": "yes"}]
HELP_BUTTONS = [{"label": "What's due?", "reply": "due"}, {"label": "Is my credit safe?", "reply": "credit"},
                {"label": "Suppliers", "reply": "suppliers"}, {"label": "What am I signing?", "reply": "summary"},
                {"label": "My plan", "reply": "plan"}]
PLUS_BUTTON = [{"label": "Try Billbo Plus", "reply": "upgrade"}]
ULTRA_BUTTON = [{"label": "Try Billbo Ultra", "reply": "upgrade to ultra"}]
_THREAD = contextvars.ContextVar("thread", default="text")  # "billbom" while answering a /Billbom message


def owner_row(owner_id):
    return db.one("SELECT * FROM owners WHERE id=?", (owner_id,))


_SEPARATORS = re.compile(r"[ ,]+")
_LETTERS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz")
_WORD_CHARS = _LETTERS | {"'"}


def _lead_len(piece, chars):
    """How many characters at the start of piece are in chars."""
    n = 0
    for ch in piece:
        if ch not in chars:
            break
        n += 1
    return n


def _has_english_run(text):
    """True when text holds a run of at least four English words (letters, apostrophes) separated by
    spaces or commas: the same test as r"[A-Za-z]{2,}(?:[ ,]+[A-Za-z']{2,}){3,}", in linear time."""
    pieces = _SEPARATORS.split(text)
    lead = [_lead_len(p, _WORD_CHARS) for p in pieces]
    for i in range(len(pieces) - 3):
        if (_lead_len(reversed(pieces[i]), _LETTERS) >= 2  # first word: 2+ letters just before a separator
                and lead[i + 1] == len(pieces[i + 1]) >= 2 and lead[i + 2] == len(pieces[i + 2]) >= 2
                and lead[i + 3] >= 2):  # last word only needs to start the piece
            return True
    return False


UNKNOWN_OWNER_ERR = "unknown owner"  # raised when a message names an owner id with no profile
AI = " \u00b7 Lyzr"  # shown after the agent name in the chat when a Lyzr agent did the work
# A typed message that names a GST notice form is the notice itself, however short (ASMT-10, DRC-01, ...).
NOTICE_FORM = re.compile(r"\b(ASMT|DRC|REG|RFD|ADT|CMP|GSTR)[-\s]?\d{1,2}[A-Z]?\b", re.I)


_WRITTEN = {}  # (language, English reply) -> the checked rewrite; the same reply is not sent to the Reply Writer twice


def _in_owner_language(owner_id, text, agent):
    """Hindi or Kannada owners get every English reply rewritten by the Billbo Reply Writer agent.
    The rewrite is used only if it keeps exactly the same numbers; otherwise the English reply stands."""
    if not lyzr.enabled():
        return text, agent
    owner = owner_row(owner_id)
    lang = owner["lang"] if owner else "en"
    if lang not in ("hi", "kn") or not _has_english_run(text):
        return text, agent
    if (lang, text) in _WRITTEN:
        return _WRITTEN[(lang, text)], agent if agent.endswith(AI) else agent + AI
    try:
        out = lyzr.chat("writer", f"LANG: {lang}\nMESSAGE:\n{text}")
    except lyzr.LyzrError as e:
        db.audit(owner_id, "Reply Writer", "translation failed, sent English", str(e))
        return text, agent
    if not lyzr.same_numbers(text, out) or len(out) > 3 * len(text) + 200:
        db.audit(owner_id, "Reply Writer", "translation rejected by number check, sent English", "")
        return text, agent
    if len(_WRITTEN) > 500:
        _WRITTEN.clear()
    _WRITTEN[(lang, text)] = out
    return out, agent if agent.endswith(AI) else agent + AI


def say(owner_id, text, agent=AGENT, translate=True, buttons=None, kind=None):
    """Record one Billbo reply in the owner's chat. buttons: quick replies [{"label": "Yes", "reply": "yes"}];
    tapping one sends its reply text as if typed (Telegram buttons, web chat buttons)."""
    if translate:
        text, agent = _in_owner_language(owner_id, text, agent)
    buttons = [{"label": str(b["label"])[:40], "reply": str(b["reply"])[:60]} for b in (buttons or [])][:6] or None
    db.run("INSERT INTO messages(owner_id,sender,kind,text,agent,ts,buttons) VALUES(?,?,?,?,?,?,?)",
           (owner_id, "billbo", kind or _THREAD.get(), text, agent, db.now(), json.dumps(buttons) if buttons else None))
    out = {"text": text, "agent": agent}
    if buttons:
        out["buttons"] = buttons
    return out


def _timed(what):
    """Log how long a message took and which AI calls it waited on (see lyzr.end_turn)."""
    def wrap(fn):
        @functools.wraps(fn)
        def inner(*a, **kw):
            token = lyzr.begin_turn(a[0] if a else kw.get("owner_id"))
            try:
                return fn(*a, **kw)
            finally:
                lyzr.end_turn(token, what)
        return inner
    return wrap


@_timed("message")
def handle(owner_id, kind, text="", sample_id=None, log=True):
    """Entry point for every incoming message. Returns the list of replies Billbo sent.
    log=False when the caller has already recorded the owner's message (real voice notes)."""
    owner = owner_row(owner_id)
    if not owner:
        raise ValueError(UNKNOWN_OWNER_ERR)
    ask_billbom = advisor.BILLBOM.match(text) if kind in ("text", "voice") else None
    if ask_billbom:  # the whole exchange is Billbom's thread (the mascot's chat window shows it)
        return _on_billbom(owner, owner_id, text, ask_billbom, log)
    label = _intake_label(kind, text, sample_id)
    if log:
        _log_owner_message(owner_id, kind, label, f"received {kind}", label[:120])

    if kind == "bill":
        return _on_bill_photo(owner, sample_id)
    if kind == "notice":
        return _on_notice(owner, owner_id, text, sample_id)
    return _on_message_text(owner, owner_id, kind, text)


def _log_owner_message(owner_id, kind, label, action, detail):
    db.run("INSERT INTO messages(owner_id,sender,kind,text,agent,ts) VALUES(?,?,?,?,?,?)",
           (owner_id, "owner", kind, label, None, db.now()))
    db.audit(owner_id, AGENT, action, detail)


def _on_billbom(owner, owner_id, text, ask_billbom, log):
    token = _THREAD.set("billbom")
    try:
        if log:
            _log_owner_message(owner_id, "billbom", text.strip(), "received /Billbom", text[:120])
        return advisor.billbom(owner, ask_billbom.group(1))
    finally:
        _THREAD.reset(token)


def _sample_notice(sample_id):
    return next((x for x in intake.samples()["notices"] if x["id"] == sample_id), None)


def _intake_label(kind, text, sample_id):
    """How the owner's message is shown in the chat log."""
    if kind == "bill":
        b = intake.read_photo(sample_id)
        return "Photo: " + (b["label"] if b else "unknown bill")
    if kind == "notice":
        n = _sample_notice(sample_id)
        if n and n.get("form"):
            return n["label"]
        return "Notice (text): " + text if text.strip() else "Notice photo"
    if kind == "voice":
        return "Voice note (transcript): " + text
    return text


def _on_notice(owner, owner_id, text, sample_id):
    n = _sample_notice(sample_id)
    if text.strip() and not (n and n.get("form")):  # the notice's text (OCR or typed)
        return [_notice_text(owner, text)]
    return [say(owner_id, notice.handle(owner, n["form"] if n else "?", plans.is_plus(owner)), notice.AGENT)]


def _on_message_text(owner, owner_id, kind, text):
    # Button taps ("send reminder 12") and 'chase' are exact commands: no AI, whatever Billbo was waiting for.
    replies = chase.command(owner, text) if kind in ("text", "voice") else None
    if replies is None:
        replies = _resolve_pending(owner, text)
    if replies is None and db.get_pending(owner_id) and lyzr.enabled():
        canonical = _ai_pending_answer(owner, text)
        if canonical:
            replies = _resolve_pending(owner, canonical)
    if replies is None:
        replies = _on_text(owner, text)
    return replies


def _notice_text(owner, text):
    if not lyzr.enabled():
        db.run("INSERT INTO drafts(owner_id,kind,payload,status,ts) VALUES(?,?,?,?,?)",
               (owner["id"], "notice_pack", json.dumps({"form": "unread", "text": text[:2000]}),
                "sent_to_accountant", db.now()))
        db.audit(owner["id"], notice.AGENT, "notice text sent to accountant", text[:80])
        return say(owner["id"], "I have sent this notice to your accountant. Please call him today, and do not "
                   "ignore it.", notice.AGENT)
    return say(owner["id"], notice.handle_text(owner, text, plans.is_plus(owner)), notice.AGENT + AI)


# ---------- bills ----------

def _on_bill_photo(owner, sample_id):
    bill = intake.read_photo(sample_id)
    if not bill:
        return [say(owner["id"], "I could not read that photo. Please send it again.", intake.AGENT)]
    db.audit(owner["id"], intake.AGENT, "bill read", f"{bill['party']} {bill['invoice']} conf {bill['confidence']}")
    if bill["confidence"] < intake.MIN_CONFIDENCE and bill["unclear"]:
        db.set_pending(owner["id"], {"type": "clarify", "bill": bill, "field": bill["unclear"]})
        return [say(owner["id"], f"The photo is not clear. I read the GST amount on {bill['invoice']} from "
                    f"{bill['party']} as {inr(bill['gst'])}. Is that right? Reply yes, or send the correct amount.",
                    intake.AGENT, buttons=AMOUNT_RIGHT if bill.get(bill["unclear"]) is not None else None)]
    return _post_bill(owner, bill)


def _post_bill(owner, bill):
    oid = owner["id"]
    if ledger.find(oid, bill):
        return [say(oid, f"I already have {bill['invoice']} from {bill['party']}. Not added again.", ledger.AGENT)]
    problems = intake.validate(bill)
    row = ledger.post(owner, bill, problems)
    total = inr(bill["taxable"] + bill["gst"])
    if problems:
        return [say(oid, f"I saved {bill['invoice']} from {bill['party']} ({total}), but it needs a check: "
                    f"{'; '.join(problems)}. I have sent it to your accountant to check. It is not counted yet.",
                    intake.AGENT)]
    out = [say(oid, t(owner["lang"], "saved", party=bill["party"], total=total), ledger.AGENT)]
    if bill["direction"] == "purchase":
        out += _credit_follow_up(owner, row)
    else:
        out += _dispatch_check(owner, bill["party"], bill["party_gstin"], bill["taxable"] + bill["gst"],
                               row["route"], bill["invoice"])
    return out


def _credit_follow_up(owner, row):
    oid = owner["id"]
    mine = [i for i in itc_guard.supplier_issues(oid, row["party_gstin"])]
    if not any(i["bill_id"] == row["id"] for i in mine):
        return []
    if not plans.is_plus(owner):
        return [say(oid, "I found input credit at risk on this bill. " + plans.upsell_line(), itc_guard.AGENT,
                    buttons=PLUS_BUTTON)]
    amount = inr(sum(i["at_risk"] for i in mine))
    if db.get_pending(oid):
        return [say(oid, f"Note: {row['party']} has not reported this invoice correctly. {amount} of credit is "
                    "at risk. Type 'credit' for details.", itc_guard.AGENT,
                    buttons=[{"label": f"Chase {row['party']}", "reply": f"chase {row['party_gstin']}"}])]
    db.set_pending(oid, {"type": "reminder", "gstin": row["party_gstin"], "supplier": row["party"]})
    return [say(oid, t(owner["lang"], "itc_risk", supplier=row["party"], n=len(mine), amount=amount),
                itc_guard.AGENT, buttons=[{"label": "Yes, draft it", "reply": f"chase {row['party_gstin']}"},
                                          {"label": "No", "reply": "no"}])]


# ---------- dispatch ----------

def _dispatch_check(owner, buyer, buyer_gstin, value, route, invoice=None):
    oid = owner["id"]
    needed, limit, _ = dispatch.needs_eway(value, route)
    if not needed:
        return []
    if not plans.is_plus(owner):
        return [say(oid, f"Careful: {inr(value)} is above the e-way bill limit of {inr(limit)}. Generate an "
                    "e-way bill before the goods leave. " + plans.upsell_line(), dispatch.AGENT,
                    buttons=PLUS_BUTTON)]
    draft_id = dispatch.create_draft(oid, buyer, buyer_gstin, value, route, invoice)
    db.set_pending(oid, {"type": "vehicle", "draft_id": draft_id})
    return [say(oid, t(owner["lang"], "eway_needed", value=inr(value), limit=inr(limit)), dispatch.AGENT)]


def _on_dispatch_text(owner, text, amount, buyer=None, buyer_state=None):
    low = (text + " " + (buyer or "")).lower()
    known = db.rows("SELECT name, alias, gstin FROM parties WHERE owner_id=? AND kind='customer' AND gstin<>''",
                    (owner["id"],)) + db.rows("SELECT name, alias, gstin FROM customers")
    cust = next((c for c in known if c["name"].lower() in low or (c["alias"] and c["alias"] in low)), None)
    if not cust and buyer_state in ("karnataka", "other"):
        route = "intra" if buyer_state == "karnataka" else "inter"
        name = (buyer or "Buyer (name to confirm)")[:60]
        out = _dispatch_check(owner, name, "", amount, route)
        return out or [say(owner["id"], f"An order of {inr(amount)} to {name} is below the e-way bill limit. "
                           "No e-way bill needed.", dispatch.AGENT)]
    if not cust:
        db.set_pending(owner["id"], {"type": "buyer_state", "value": amount})
        return [say(owner["id"], f"Noted, an order of {inr(amount)}. Is the buyer in Karnataka or in another "
                    "state? (reply 'karnataka' or 'other')", dispatch.AGENT, buttons=BUYER_STATE)]
    route = route_for(owner["gstin"], cust["gstin"])
    out = _dispatch_check(owner, cust["name"], cust["gstin"], amount, route)
    if not out:
        out = [say(owner["id"], f"An order of {inr(amount)} to {cust['name']} is below the e-way bill limit. "
                   "No e-way bill needed.", dispatch.AGENT)]
    out.append(say(owner["id"], "Send me the invoice photo when it is ready, so I can add it to your sales "
                   "register.", ledger.AGENT))
    return out


# ---------- waiting for an answer ----------

_YES_WORDS = ("yes", "y", "ok", "haan", "ha", "houdu", "correct", "right")
_NO_WORDS = ("no", "n", "nahi", "beda")


def _pending_clarify(owner, state, text):
    oid, bill = owner["id"], state["bill"]
    yes = text.strip().lower() in _YES_WORDS
    amount = re.fullmatch(r"[₹\s]*([\d,]+)", text.strip())
    if yes and not amount and bill.get(state["field"]) is None:
        return [say(oid, "Please send the amount as a number, for example 1800.", intake.AGENT)]
    if not (yes or amount):
        return None
    if amount:
        bill[state["field"]] = int(amount.group(1).replace(",", ""))
    bill["confidence"] = 1.0
    db.set_pending(oid, None)
    db.audit(oid, intake.AGENT, "owner confirmed unclear field", bill["invoice"])
    return _post_bill(owner, bill)


def _pending_direction(owner, state, text):
    oid, low = owner["id"], text.strip().lower()
    bought = re.search(r"\b(bought|buy|purchased?|kharid\w*|liya|lia|maal aaya)\b", low)
    sold = re.search(r"\b(sold|sell|sale|bech\w*|diya)\b", low)
    if bool(bought) == bool(sold):
        return None
    db.set_pending(oid, None)
    return _on_ai_bill(owner, state["text"], "purchase" if bought else "sale") or [
        say(oid, "I could not read that bill again. Please send the photo once more.", intake.AGENT)]


def _pending_vehicle(owner, state, text):
    vehicle = find_vehicle(text)
    if not vehicle:
        return None
    dispatch.set_vehicle(state["draft_id"], vehicle)
    db.set_pending(owner["id"], None)
    return [say(owner["id"], t(owner["lang"], "eway_ready", vehicle=vehicle), dispatch.AGENT)]


def _pending_reminder(owner, state, text):
    oid, low = owner["id"], text.strip().lower()
    if low in _YES_WORDS:
        db.set_pending(oid, None)
        return chase.start(owner, state["gstin"])  # drafts it and shows Send / Edit / Not now
    if low in _NO_WORDS:
        db.set_pending(oid, None)
        return [say(oid, "Okay, no reminder. Type 'credit' any time to see the list.", itc_guard.AGENT,
                    buttons=[{"label": "See the list", "reply": "credit"}])]
    return None


def _pending_buyer_state(owner, state, text):
    oid, low = owner["id"], text.strip().lower()
    if any(w in low for w in ("karnataka", "same", "inside", "local")):
        route = "intra"
    elif any(w in low for w in ("other", "outside", "another")):
        route = "inter"
    else:
        return None
    db.set_pending(oid, None)
    out = _dispatch_check(owner, "Buyer (name to confirm)", "", state["value"], route)
    return out or [say(oid, f"An order of {inr(state['value'])} is below the e-way bill limit. No e-way "
                       "bill needed.", dispatch.AGENT)]


_PENDING_HANDLERS = {
    "clarify": _pending_clarify,
    "direction": _pending_direction,
    "vehicle": _pending_vehicle,
    "reminder": _pending_reminder,
    "buyer_state": _pending_buyer_state,
}


def _resolve_pending(owner, text):
    state = db.get_pending(owner["id"])
    if not state:
        return None
    if state["type"] == "notice_text":
        db.set_pending(owner["id"], None)  # asked once; anything short is routed as usual
        return [_notice_text(owner, text)] if len(text.strip()) >= 20 else None
    handler = _PENDING_HANDLERS.get(state["type"])
    if handler is not None:
        return handler(owner, state, text)
    if state["type"] in chase.PENDING:
        return chase.on_pending(owner, state, text)
    return None


# ---------- typed or spoken messages ----------

# "voice on" / "voice off" / "voice auto" (also awaaz chalu/band, ಧ್ವನಿ ಆನ್/ಆಫ್): checked before any AI call.
VOICE_CMD = re.compile(r"^\s*(?:voice(?:\s+repl(?:y|ies))?|awaaz|aawaz|आवाज़?|ಧ್ವನಿ)\s*[:\-]?\s*"
                       r"(on|off|auto|chalu|band|शुरू|बंद|ಆನ್|ಆಫ್)\s*[.!]*\s*$", re.I)
_VOICE_SAYS = {"on": "Okay, I will answer by voice too, as well as in text. Type 'voice off' to stop.",
               "off": "Okay, text replies only from now on. Type 'voice on' to hear my answers again.",
               "auto": "Okay, I will answer by voice when you send me a voice note, and in text always."}


def _voice_command(owner, m):
    choice = {"chalu": "on", "शुरू": "on", "ಆನ್": "on", "band": "off", "बंद": "off", "ಆಫ್": "off"}.get(
        m.group(1).lower(), m.group(1).lower())
    voice.set_preference(owner["id"], choice)
    reply = _VOICE_SAYS[choice]
    if choice != "off" and not voice.enabled():
        reply += (" (No voice is set up on this Billbo yet, so for now my replies stay in text: "
                  "SARVAM_API_KEY or GOOGLE_TTS_API_KEY in .env.)")
    return [say(owner["id"], reply, "Voice")]


def _language_switch(oid, low):
    for word, lang, reply in (("hindi", "hi", "ठीक है, अब मैं हिंदी में जवाब दूँगा।"),
                              ("kannada", "kn", "ಸರಿ, ಈಗ ನಾನು ಕನ್ನಡದಲ್ಲಿ ಉತ್ತರಿಸುತ್ತೇನೆ."),
                              ("english", "en", "Okay, I will reply in English.")):
        if low.strip() == word:
            db.run("UPDATE owners SET lang=? WHERE id=?", (lang, oid))
            return [say(oid, reply + " (Only my most common replies are translated in this prototype.)")]
    return None


def _plan_change(oid, low):
    if "upgrade" in low and "ultra" in low:
        plans.set_plan(oid, "ultra")
        return [say(oid, "Billbo Ultra is on (demo, no payment taken). You now get " + "; ".join(plans.ULTRA_FEATURES)
                    + ". Type '/Billbom' followed by any question to ask Billbom, your AI Accountant, or '/Billbom review' "
                    "for a review of your month.", "Plans")]
    if "upgrade" in low:
        plans.set_plan(oid, "plus")
        return [say(oid, "Billbo Plus is on (demo, no payment taken). You now get " +
                    ", ".join(plans.PLUS_FEATURES) + ".", "Plans")]
    if "downgrade" in low or "free plan" in low:
        plans.set_plan(oid, "free")
        return [say(oid, "You are back on the Free plan: bill capture, registers and due-date reminders.", "Plans")]
    return None


def _plan_status(owner, low):
    oid = owner["id"]
    if low.strip() == "plan":
        line = {"ultra": "Billbo Ultra, with Billbom, your AI Accountant. Type '/Billbom' and a question, or '/Billbom review'.",
                "plus": "Billbo Plus. " + plans.ultra_line()}.get(owner["plan"], "the Free plan. " + plans.upsell_line())
        return [say(oid, "You are on " + line, "Plans",
                    buttons={"plus": ULTRA_BUTTON, "free": PLUS_BUTTON}.get(owner["plan"]))]
    return None


def _settings_command(owner, low):
    """Language, plan change or plan status: a reply, or None when the message is none of these."""
    oid = owner["id"]
    return _language_switch(oid, low) or _plan_change(oid, low) or _plan_status(owner, low)


def _on_text_rules(owner, text, low, early):
    """Billbo's own keyword rules, used when the AI did not handle the message."""
    oid = owner["id"]
    amount = find_amount(text)
    if amount and re.search(r"order|going|sold|sale|dispatch|send|ship|deliver", low):
        return _on_dispatch_text(owner, text, amount)
    if re.search(r"\b(credit|itc|safe)\b", low):
        return [_credit_status(owner)]
    if re.search(r"supplier|scorecard", low):
        return [_scorecard(owner)]
    if re.search(r"\bdue\b|deadline|last date|dates", low):
        return [say(oid, returns.deadline_text(), returns.AGENT)]
    if re.search(r"sign|summary|return", low):
        return [_summary(owner)]
    return advisor.answer(owner, text, early=early)  # anything else: a real answer, not a menu


def _on_text(owner, text):
    oid, low = owner["id"], text.lower()
    switch = nudges.command(text)  # 'stop reminders' / 'start reminders': instant, never sent to the AI
    if switch is not None:
        return [say(oid, nudges.set_reminders(oid, switch), nudges.AGENT)]
    m = VOICE_CMD.match(text)
    if m:
        return _voice_command(owner, m)
    settings = _settings_command(owner, low)
    if settings is not None:
        return settings
    if advisor.REVIEW.match(text):
        return advisor.review(owner)
    if low.strip(" ./?!") in ("help", "menu", "commands"):
        return [say(oid, HELP, buttons=HELP_BUTTONS)]
    parsed = intake.parse_text(text)
    if parsed:
        return _post_bill(owner, parsed)
    vehicle = find_vehicle(text)
    if vehicle and dispatch.open_draft(oid):
        dispatch.set_vehicle(dispatch.open_draft(oid)["id"], vehicle)
        return [say(oid, t(owner["lang"], "eway_ready", vehicle=vehicle), dispatch.AGENT)]
    command = low.strip(" .?!")
    early = None
    if lyzr.enabled() and command not in ("credit", "suppliers", "supplier", "scorecard", "due", "summary"):
        early = advisor.Early(owner, text) if _likely_question(text) else None
        out = _on_text_ai(owner, text, early)  # the one-word commands in HELP stay instant and free
        if out is not None:
            return out
    return _on_text_rules(owner, text, low, early)


def _summary(owner):
    text = returns.explain_ai(owner["id"], owner["lang"])
    if text:
        return say(owner["id"], text, returns.AGENT + AI, translate=False)
    return say(owner["id"], returns.explain(owner["id"]), returns.AGENT)


# ---------- the Lyzr Router: free-form messages in any language ----------

def _route(owner, text):
    try:
        r = lyzr.parse_json(lyzr.chat("router", text))
    except lyzr.LyzrError as e:
        db.audit(owner["id"], "Router", "Lyzr unavailable, used rules", str(e))
        return None
    e = r.get("entities") if isinstance(r.get("entities"), dict) else {}
    out = {"intent": str(r.get("intent", "")).strip().lower(), "amount": lyzr.to_int(e.get("amount")),
           "buyer": str(e["buyer"])[:60] if e.get("buyer") else None,
           "buyer_state": str(e.get("buyer_state") or "").lower() or None,
           "vehicle": find_vehicle(str(e.get("vehicle") or "")), "language": str(e.get("language") or ""),
           "reply_language": str(r.get("reply_language") or "")}
    db.audit(owner["id"], "Router", f"intent {out['intent']}", text[:80])
    return out


ADVICE = re.compile(r"\b(why|how|should|suggest|advice|advise|explain|enlighten|plan|strategy|automate|master|"
                    r"kyun|kyon|kaise|kya karu|kya karun|batao|samjhao)\b", re.I)


def _wants_advice(text):
    """A real question, not a one-word command: more than a few words, or asks why/how/what to do."""
    return len(text.split()) > 6 or bool(ADVICE.search(text))


# Words that mean a bill, a sale, a notice or a setting, in English, Hinglish or Kanglish: the Router sends
# these to a specialist, so the Assistant's answer is not started early for them.
_SPECIALIST = re.compile(r"\b(lakh|lac|lakhs|hazaa?r|crore|thousand|rupees?|rs|maal|maalu|invoice|bill|gstin|sold|"
                         r"bought|buy|sell|sale|order|dispatch|ship|deliver|truck|lorry|tempo|vehicle|gaadi|notice|bheja|"
                         r"bhej|liya|diya|becha|kharida|upgrade|downgrade|plan|hindi|kannada|english)\b", re.I)


def _likely_question(text):
    """Worth starting the Assistant's answer before the Router decides (see advisor.Early): a greeting, or a
    question with no amount, vehicle, notice form or bill or sale words that would send it to a specialist."""
    if advisor.GREETING.match(text):
        return True
    asks = "?" in text or ADVICE.search(text) or re.search(r"\b(what|when|which|who|kya|kab|kitna|kitni)\b", text, re.I)
    return bool(asks and not find_amount(text) and not find_vehicle(text) and not NOTICE_FORM.search(text)
                and not _SPECIALIST.search(text) and not re.search(r"[\u0900-\u097F\u0C80-\u0CFF]", text))


def _on_text_ai(owner, text, early=None):
    """Handle a message the fixed commands did not catch. None means: fall back to Billbo's own rules."""
    r = _route(owner, text)
    if not r:
        return None
    intent = r["intent"]
    if intent == "bill_text":
        return _on_ai_bill(owner, text)
    if intent == "dispatch" and r["amount"] and r["amount"] > 0:
        return _on_dispatch_text(owner, text, r["amount"], r["buyer"], r["buyer_state"])
    if intent == "vehicle" and r["vehicle"]:
        return _ai_vehicle(owner, r["vehicle"])
    if intent in ("credit", "suppliers", "due", "summary"):
        return _ai_figures(owner, text, intent, r["reply_language"], early)
    if intent == "notice":
        return _ai_notice(owner, text)
    if intent == "language" and r["language"] in ("en", "hi", "kn"):
        return _on_text(owner, {"en": "english", "hi": "hindi", "kn": "kannada"}[r["language"]])
    if intent in ("plan", "upgrade", "downgrade"):
        return _on_text(owner, text if "ultra" in text.lower() else intent)
    # Greetings, questions, advice, anything else: the Assistant (or, on Billbo Ultra, the AI Accountant).
    return advisor.answer(owner, text, r["reply_language"], early)


def _ai_vehicle(owner, vehicle):
    """The Router read a vehicle number: put it on the waiting e-way bill draft, if there is one."""
    oid = owner["id"]
    d = dispatch.open_draft(oid)
    if d:
        dispatch.set_vehicle(d["id"], vehicle)
        return [say(oid, t(owner["lang"], "eway_ready", vehicle=vehicle), dispatch.AGENT)]
    return [say(oid, f"Noted vehicle {vehicle}, but there is no e-way bill draft waiting for it.",
                dispatch.AGENT)]


def _ai_figures(owner, text, intent, reply_language, early):
    """credit / suppliers / due / summary: the specialist's figures, or the Assistant's advice on them."""
    if _wants_advice(text):
        # "summary aur batao kya karu", "why is my credit held back?": the specialist's figures alone are not
        # an answer, so the Assistant (AI Accountant on Ultra) answers with the same figures and advice.
        return advisor.answer(owner, text, reply_language, early)
    if intent == "credit":
        return [_credit_status(owner)]
    if intent == "suppliers":
        return [_scorecard(owner)]
    if intent == "due":
        return [say(owner["id"], returns.deadline_text(), returns.AGENT)]
    return [_summary(owner)]


def _ai_notice(owner, text):
    """A notice: explain it now, or ask for its text when the message only mentions one."""
    if len(text) < 120 and not NOTICE_FORM.search(text):
        db.set_pending(owner["id"], {"type": "notice_text"})  # the next message is the notice's text
        return [say(owner["id"], "Please send the notice: a photo, or type what is written on it. I will explain it "
                    "and alert your accountant.", notice.AGENT)]
    return [_notice_text(owner, text)]


def _on_ai_bill(owner, text, direction=None):
    oid = owner["id"]
    try:
        r = intake.read_with_ai(text, owner=dict(owner), direction=direction)
    except lyzr.LyzrError as e:
        db.audit(oid, intake.AGENT, "Lyzr could not read the bill, used rules", str(e))
        return None
    if r["not_a_bill"]:
        return [say(oid, f"This looks like {r['not_a_bill']}, not a bill. " + HELP, intake.AGENT + AI,
                    buttons=HELP_BUTTONS)]
    if not r["bill"]:
        asks_direction = r.get("need") == "direction"
        if asks_direction:  # remember the bill so the answer can finish it
            db.set_pending(oid, {"type": "direction", "text": text[:4000]})
        return [say(oid, r["ask"], intake.AGENT + AI, buttons=DIRECTION if asks_direction else None)]
    bill = r["bill"]
    db.audit(oid, intake.AGENT, "bill read by Lyzr", f"{bill['party']} {bill['invoice']} conf {bill['confidence']}")
    if bill["unclear"]:
        db.set_pending(oid, {"type": "clarify", "bill": bill, "field": bill["unclear"]})
        return [say(oid, intake.clarify_question(bill, r["ask"]), intake.AGENT + AI,
                    buttons=AMOUNT_RIGHT if bill.get(bill["unclear"]) is not None else None)]
    return _post_bill(owner, bill)


_PENDING_HINT = {"clarify": "yes, or the corrected amount for the bill",
                 "direction": "did the owner buy (purchase) or sell (sale) the goods on this bill",
                 "vehicle": "the vehicle number",
                 "reminder": "yes or no: should Billbo draft a reminder to the supplier",
                 "buyer_state": "is the buyer in Karnataka or in another state",
                 "supplier_phone": "the supplier's WhatsApp phone number",
                 "reminder_edit": "the owner's new text for the supplier reminder"}


def _ai_pending_answer(owner, text):
    """Turn a free-form answer ('haan sahi hai', 'ಬೇರೆ ರಾಜ್ಯ') into the word Billbo is waiting for."""
    state = db.get_pending(owner["id"])
    if state["type"] == "reminder_send":
        return None  # sending to a supplier needs the owner's own tap or typed yes, never a guess
    r = _route(owner, f"PENDING: {_PENDING_HINT.get(state['type'], state['type'])}\n{text}")
    if not r:
        return None
    if r["intent"] == "confirm_yes":
        return "yes"
    if r["intent"] == "confirm_no":
        return "no"
    if r["intent"] in ("correction", "bill_text") and r["amount"] is not None and state["type"] == "clarify":
        return str(r["amount"])
    if r["vehicle"] and state["type"] == "vehicle":
        return r["vehicle"]
    if r["buyer_state"] in ("karnataka", "other") and state["type"] == "buyer_state":
        return r["buyer_state"]
    if state["type"] == "direction" and r["intent"] in ("purchase", "sale", "bought", "sold"):
        return "bought" if r["intent"] in ("purchase", "bought") else "sold"
    return None


def _credit_status(owner):
    oid, rec = owner["id"], itc_guard.reconcile(owner["id"])
    if not plans.is_plus(owner):
        extra = (f" I can see {len(rec['issues'])} bill(s) with credit at risk. " if rec["issues"] else " ")
        return say(oid, f"Credit reported by your suppliers so far: {inr(rec['safe'])}.{extra}" +
                   plans.upsell_line(), itc_guard.AGENT, buttons=PLUS_BUTTON)
    lines = [f"Credit safe to claim: {inr(rec['safe'])}", f"Credit at risk: {inr(rec['at_risk'])}"]
    lines += [f"- {i['supplier']} {i['invoice']}: {i['reason']} ({inr(i['at_risk'])})" for i in rec["issues"]]
    if not rec["issues"]:
        lines.append("All your purchase bills match what suppliers reported.")
    chase_buttons = [{"label": f"Chase {s['supplier']}", "reply": f"chase {s['gstin']}"}
                     for s in chase.suppliers(oid)[:3]]  # one tap drafts a reminder to that supplier
    return say(oid, "\n".join(lines), itc_guard.AGENT, buttons=chase_buttons)


def _scorecard(owner):
    oid = owner["id"]
    if not plans.is_plus(owner):
        return say(oid, plans.upsell_line(), itc_guard.AGENT, buttons=PLUS_BUTTON)
    cards = itc_guard.scorecard(oid)
    if not cards:
        return say(oid, "No purchase bills yet, so no scorecard.", itc_guard.AGENT)
    lines = ["Supplier scorecard (bills reported correctly):"]
    lines += [f"- {c['supplier']}: {c['reported_ok']} of {c['invoices']} ({c['score']}%)" for c in cards]
    return say(oid, "\n".join(lines), itc_guard.AGENT)


# ---------- events from the mock portal ----------

def supplier_reported(owner_id, bill_id):
    """A supplier has now reported an invoice on the (mock) portal. Tell the owner the credit is safe."""
    b = db.one("SELECT * FROM bills WHERE id=? AND owner_id=?", (bill_id, owner_id))
    if not b:
        return None
    db.run("DELETE FROM gstr2b WHERE owner_id=? AND gstin=? AND invoice=?", (owner_id, b["party_gstin"], b["invoice"]))
    db.run("INSERT INTO gstr2b(owner_id,gstin,invoice,taxable,gst) VALUES(?,?,?,?,?)",
           (owner_id, b["party_gstin"], b["invoice"], b["taxable"], b["gst"]))
    db.audit(owner_id, "Mock GST portal", "supplier reported invoice", f"{b['party']} {b['invoice']}")
    owner = owner_row(owner_id)
    if plans.is_plus(owner):
        return say(owner_id, t(owner["lang"], "credit_safe", supplier=b["party"], invoice=b["invoice"],
                               amount=inr(b["gst"])), itc_guard.AGENT)
    return None


# ---------- real photos and voice notes (WhatsApp or the web chat's upload buttons) ----------

PHOTO_OFF = ("I cannot read real photos on this setup yet (no photo reader is set up: the Lyzr Photo Reader "
             "agent or GEMINI_API_KEY). Please type the bill, or paste the notice text, and I will take it from there.")
VOICE_OFF = ("I cannot listen to voice notes on this setup yet (no speech-to-text is set up: GROQ_API_KEY, HF_TOKEN, "
             "faster-whisper or GEMINI_API_KEY). Please type the message instead.")


def _log_owner(owner_id, kind, label):
    db.run("INSERT INTO messages(owner_id,sender,kind,text,agent,ts) VALUES(?,?,?,?,?,?)",
           (owner_id, "owner", kind, label, None, db.now()))
    db.audit(owner_id, AGENT, f"received {kind}", label[:120])


@_timed("photo")
def handle_photo(owner_id, data, mime, caption=""):
    """A real photo of a bill or a notice. The media reader only copies its text; the same Lyzr agents
    and rule checks as for a typed bill or notice then decide what it is and whether it counts."""
    owner = owner_row(owner_id)
    if not owner:
        raise ValueError(UNKNOWN_OWNER_ERR)
    caption = (caption or "").strip()[:300]
    if not media.photos_enabled():
        _log_owner(owner_id, "bill", "Photo" + (f" ({caption})" if caption else ""))
        return [say(owner_id, PHOTO_OFF, intake.AGENT)]
    try:
        r = media.read_photo(data, mime)
    except media.MediaError as e:
        _log_owner(owner_id, "bill", "Photo (could not be read)")
        db.audit(owner_id, intake.AGENT, "photo could not be read", str(e))
        return [say(owner_id, "I could not read that photo. Please send it again in good light, flat, with the "
                    "whole bill in the frame.", intake.AGENT)]
    db.audit(owner_id, intake.AGENT, f"photo text copied by {r['by']}", f"{r['type']}: {r['text'][:80]}")
    text = r["text"] + (f"\nOwner's note with the photo: {caption}" if caption else "")
    if r["type"] == "other" or not r["text"].strip():
        _log_owner(owner_id, "bill", "Photo")
        what = r["what"] or "something else"
        return [say(owner_id, f"This photo looks like {what}, not a bill or a GST notice. Please send a photo of "
                    "the bill or the notice.", intake.AGENT)]
    if r["type"] == "notice":
        _log_owner(owner_id, "notice", "Notice photo (text read from the photo):\n" + r["text"][:600])
        return [_notice_text(owner, text)]
    _log_owner(owner_id, "bill", "Bill photo (text read from the photo):\n" + r["text"][:600])
    return _on_photo_bill(owner, owner_id, text)


def _on_photo_bill(owner, owner_id, text):
    """The text read from a bill photo: the Lyzr agents first when set up, else the rule parser,
    else it goes to the accountant to enter."""
    if db.get_pending(owner_id) and db.get_pending(owner_id).get("type") == "clarify":
        db.set_pending(owner_id, None)  # a new bill replaces an unanswered question about the last one
    out = None
    if lyzr.enabled():
        out = _on_ai_bill(owner, "Bill photo. Text copied from the photo by OCR:\n" + text)
    if out is not None:
        return out
    parsed = intake.parse_text(text)
    if parsed:
        return _post_bill(owner, parsed)
    return _photo_bill_to_accountant(owner_id, text)


def _photo_bill_to_accountant(owner_id, text):
    db.run("INSERT INTO drafts(owner_id,kind,payload,status,ts) VALUES(?,?,?,?,?)",
           (owner_id, "bill_photo", json.dumps({"text": text[:3000]}), "sent_to_accountant", db.now()))
    db.audit(owner_id, intake.AGENT, "bill photo text sent to accountant to enter", text[:80])
    return [say(owner_id, "I read the text on this bill but could not fill in the fields myself just now. I "
                "have sent it to your accountant to enter. It is not counted yet.", intake.AGENT)]


@_timed("voice note")
def handle_voice_note(owner_id, data, mime):
    """A real voice note: transcribed word for word, shown back to the owner, then handled exactly like
    a typed message (bills, dispatch, questions, yes/no answers, in any language)."""
    owner = owner_row(owner_id)
    if not owner:
        raise ValueError(UNKNOWN_OWNER_ERR)
    if not media.voice_enabled():
        _log_owner(owner_id, "voice", "Voice note")
        return [say(owner_id, VOICE_OFF, "Voice")]
    try:
        transcript = media.transcribe(data, mime)
    except media.MediaError as e:
        _log_owner(owner_id, "voice", "Voice note (could not be heard)")
        db.audit(owner_id, "Voice", "voice note could not be transcribed", str(e))
        return [say(owner_id, "I could not hear that voice note. Please send it again, or type the message.",
                    "Voice")]
    if not transcript:
        _log_owner(owner_id, "voice", "Voice note (nothing heard)")
        return [say(owner_id, "I could not hear anything in that voice note. Please speak close to the phone "
                    "and send it again.", "Voice")]
    _log_owner(owner_id, "voice", "Voice note (transcript): " + transcript)
    db.audit(owner_id, "Voice", f"voice note transcribed by {media.STATS['last_voice']}", transcript[:80])
    # Echo what was heard so the owner can catch a mishearing before anything is counted.
    heard = say(owner_id, f'I heard: "{transcript[:500]}"', "Voice", translate=False)
    return [heard] + handle(owner_id, "voice", transcript, log=False)
