"""Billbo answers every message. Two agents on Lyzr (Anthropic models) handle whatever the specialist
agents do not:

* Billbo Assistant (every plan): any question about the owner's business, GST or Billbo, a greeting, a
  thank-you. It answers from FACTS that Billbo's code computes for this business (never from memory).
* Billbom, the AI Accountant (Billbo Ultra only; also Billbo's mascot): the same, with more facts and
  more judgement: a monthly review, what to do first, which supplier to chase, cash to keep aside, how to
  prepare for a notice. Owners reach Billbom with "/Billbom <question>" on Telegram, WhatsApp or the web
  chat, or by tapping the floating mascot in the workspace.

The rules that keep Billbo safe still hold:
* No AI arithmetic on tax. Every figure an agent may use is in FACTS, computed in code. An answer with a
  number that is not in FACTS or in the owner's question is not sent: Billbo asks again once, then passes
  the question to the accountant instead of guessing.
* Prepare, never file. Agents explain and advise; a person files.
* If Lyzr is off or down, Billbo still answers from the same facts and passes open questions to the
  accountant, so nothing goes unanswered.
"""
import contextvars
import json
import re
from concurrent.futures import ThreadPoolExecutor

from .. import db, lyzr, plans, rules
from ..util import inr
from . import itc_guard, returns

ASSISTANT = "Billbo Assistant"
MASTER = "Billbom"  # the AI Accountant, shown as Billbo's mascot
LANGS = {"en": "English", "hi": "Hindi (Devanagari; simple words, Hinglish is fine)", "kn": "Kannada",
         "hinglish": "Hinglish: Hindi written in Roman letters, mixed with English, the way the owner wrote",
         "kn-latn": "Kannada written in Roman letters, mixed with English, the way the owner wrote"}
# Answer in the language of the question, not only the owner's saved language (Ishan, 14 Dec: a Hinglish
# /Billbom question got an English answer). Script first, then common Hindi / Kannada words typed in Roman letters.
_HINGLISH = set("""kya kyun kyu kaise kitna kitni kitne hai hain ho ka ki ke ko se mein mera meri mere mujhe ab aur nahi
nahin karu karun karna karo kar chahiye bhai bharna padega gaya gayi nikal abhi tak unka unki lekin toh bhi wala wali
aaj maal paisa paise bata batao raha rahi sakta sakte hoga kab kaun""".split())
_KANGLISH = set("""eshtu yaake yake beku illa maadi madi nanna nange hege yenu enu idhe ide kodi gottilla swalpa""".split())


def question_language(text):
    """The language a message is written in, or None if it reads as plain English (then the owner's own setting)."""
    text = str(text or "")
    if re.search(r"[\u0900-\u097F]", text):
        return "hi"
    if re.search(r"[\u0C80-\u0CFF]", text):
        return "kn"
    words = re.findall(r"[a-z]+", text.lower())
    if not words:
        return None
    hi = sum(w in _HINGLISH for w in words)
    kn = sum(w in _KANGLISH for w in words)
    if kn >= 2 and kn >= hi:
        return "kn-latn"
    if hi >= 2 and hi / len(words) >= 0.2:
        return "hinglish"
    return None
GREETING = re.compile(r"^\s*(hi+|hello|hey|namaste|namaskara|good (morning|afternoon|evening)|thanks?( you)?|"
                      r"thank you|ok(ay)?|ठीक है|धन्यवाद|ನಮಸ್ಕಾರ)\W*$", re.I)
REVIEW = re.compile(r"^\s*(review|monthly review|month review|master|master accountant|ai accountant|ca review|billbom review|"
                    r"review my (month|business))\W*$", re.I)


# ---------- facts: computed by code, the only numbers an agent may use ----------

def _accountant_text(firm):
    """The ACCOUNTANT line's value: firm name, person and phone, or that none is chosen."""
    if not firm:
        return "none chosen yet"
    text = firm["name"]
    if firm["person"]:
        text += ", " + firm["person"]
    if firm["phone"]:
        text += ", phone " + firm["phone"]
    return text


def _summary_lines(owner, firm, s, rec):
    """Business, accountant, period, sales, purchases, input credit and GST to pay."""
    purchases = db.rows("SELECT * FROM bills WHERE owner_id=? AND direction='purchase' AND status='posted'", (owner["id"],))
    p_tax, p_gst = sum(b["taxable"] for b in purchases), sum(b["gst"] for b in purchases)
    lines = [
        f"BUSINESS: {owner['business']} (owner {owner['name']}), GSTIN {owner['gstin']}, "
        f"{owner['city'] or 'city not given'}. Plan: {plans.NAMES.get(owner['plan'], owner['plan'])}.",
        f"ACCOUNTANT: {_accountant_text(firm)}.",
        f"PERIOD: {s['period']}. Everything below is a draft prepared by Billbo's code; nothing is filed.",
        f"SALES: {s['sales_invoices']} invoice(s), {inr(s['sales_taxable'])} before tax, GST collected {inr(s['output_tax'])}.",
        f"PURCHASES: {len(purchases)} bill(s) counted, {inr(p_tax)} before tax, GST on them {inr(p_gst)}.",
        f"INPUT CREDIT: safe to claim {inr(rec['safe'])} (suppliers reported it); held back {inr(rec['at_risk'])}.",
    ]
    for i in rec["issues"]:
        lines.append(f"  HELD BACK: {inr(i['at_risk'])} on {i['supplier']} invoice {i['invoice']}: {i['reason']}.")
    lines.append(f"GST TO PAY (draft): {inr(s['net_payable'])}." + (
        f" Extra credit carried forward: {inr(s['itc_safe'] - s['output_tax'])}." if s["itc_safe"] > s["output_tax"] else ""))
    return lines


def _waiting_lines(oid):
    """Bills waiting for the accountant's check, with their problems."""
    waiting = db.rows("SELECT * FROM bills WHERE owner_id=? AND status='needs_review' ORDER BY id", (oid,))
    lines = [f"BILLS WAITING FOR THE ACCOUNTANT'S CHECK (not counted): {len(waiting)}."]
    for b in waiting:
        lines.append(f"  REVIEW: {b['party']} {b['invoice']} {inr(b['taxable'] + b['gst'])}: "
                     + "; ".join(json.loads(b["problems"] or "[]")))
    return lines


def _when(days_left):
    """'in 3 days', 'today' or 'date passed 1 day ago'."""
    n = abs(days_left)
    days = f"{n} day" + ("" if n == 1 else "s")
    if days_left > 0:
        return f"in {days}"
    if days_left == 0:
        return "today"
    return f"date passed {days} ago"


def _deadline_lines(period):
    lines = [f"DUE DATES THIS MONTH (for the {period} returns):"]
    for d in rules.deadlines():
        lines.append(f"  {d['label']}: {d['title']} ({_when(d['days_left'])}).")
    return lines


def _draft_text(d):
    """What one prepared document is, in a few words."""
    p = json.loads(d["payload"])
    kind = d["kind"]
    if kind == "eway":
        return (f"e-way bill draft for {p.get('buyer', '')} {inr(p.get('value') or 0)}"
                + (f", vehicle {p['vehicle']}" if p.get("vehicle") else ""))
    if kind == "notice_pack":
        return f"GST notice {p.get('form', '')}" + (f", reply by {p['reply_by']}" if p.get("reply_by") else "")
    if kind == "supplier_reminder":
        return f"reminder to {p.get('supplier', '')}"
    if kind == "question":
        return f"question for the accountant: {str(p.get('question', ''))[:80]}"
    return kind


def _draft_lines(oid):
    """The latest documents Billbo prepared, and what was filed."""
    lines = []
    drafts = db.rows("SELECT * FROM drafts WHERE owner_id=? ORDER BY id DESC LIMIT 8", (oid,))
    if drafts:
        lines.append("DOCUMENTS BILLBO PREPARED:")
        for d in drafts:
            lines.append(f"  {_draft_text(d)} ({d['status'].replace('_', ' ')}).")
    filings = db.rows("SELECT * FROM filings WHERE owner_id=? ORDER BY id DESC LIMIT 4", (oid,))
    lines.append("FILED: " + ("; ".join(f"{f['return_type']} for {f['period']} by {f['filed_by']}" for f in filings)
                              if filings else "nothing filed yet for this period."))
    return lines


def _bill_lines(oid, limit):
    bills = db.rows("SELECT * FROM bills WHERE owner_id=? AND status<>'void' ORDER BY id DESC LIMIT ?", (oid, limit))
    if not bills:
        return []
    lines = [f"LATEST BILLS (up to {limit}):"]
    for b in bills:
        lines.append(f"  {b['date'] or 'no date'} {b['direction']} {b['party']} ({b['party_gstin']}) {b['invoice']}: "
                     f"{inr(b['taxable'])} + GST {inr(b['gst'])} = {inr(b['taxable'] + b['gst'])}, {b['status'].replace('_', ' ')}.")
    return lines


def _deep_lines(oid):
    """Billbom's extra facts: the supplier scorecard and parties by business."""
    lines = []
    sc = itc_guard.scorecard(oid)
    if sc:
        lines.append("SUPPLIER SCORECARD: " + "; ".join(
            f"{x['supplier']} reported {x['reported_ok']} of {x['invoices']} correctly" for x in sc) + ".")
    parties = db.rows("SELECT p.name, p.kind, SUM(b.taxable) AS total FROM parties p LEFT JOIN bills b ON "
                      "b.owner_id=p.owner_id AND b.party_gstin=p.gstin AND b.status='posted' WHERE p.owner_id=? "
                      "GROUP BY p.id ORDER BY total DESC LIMIT 10", (oid,))
    if parties:
        lines.append("PARTIES BY BUSINESS THIS PERIOD: " + "; ".join(
            f"{p['name']} ({p['kind']}) {inr(p['total'] or 0)}" for p in parties) + ".")
    return lines


def _card_text(c):
    value = ", ".join(str(v) for v in c["value"]) if isinstance(c["value"], list) else c["value"]
    unit = " " + c["unit"] if c.get("unit") and c["unit"] not in ("day", "list") else ""
    return f"{c['title']}: {value}{unit}"


def facts(owner, deep=False):
    oid = owner["id"]
    firm = db.one("SELECT * FROM accountants WHERE id=?", (owner["accountant_id"],)) if owner["accountant_id"] else None
    s, rec = returns.summary(oid), itc_guard.reconcile(oid)
    lines = _summary_lines(owner, firm, s, rec)
    lines += _waiting_lines(oid)
    lines += _deadline_lines(s["period"])
    lines += _draft_lines(oid)
    lines += _bill_lines(oid, 30 if deep else 12)
    if deep:
        lines += _deep_lines(oid)
    lines.append("RULES BILLBO USES (rule cards, illustrative, an accountant must confirm): "
                 + "; ".join(_card_text(c) for c in rules.all_cards()) + ".")
    return "\n".join(lines)


# ---------- the number guard ----------

SMALL = {str(n) for n in range(0, 32)} | {"2025", "2026", "2027", "100"}


def unknown_numbers(answer, *sources):
    """Numbers in the answer that are not in the facts or the question (small counts and years allowed)."""
    allowed = set(SMALL)
    for s in sources:
        allowed |= lyzr.numbers(s)
    return sorted(lyzr.numbers(answer) - allowed)


# ---------- answering ----------

def plain(text):
    """Chat apps show markdown as raw symbols: drop **bold**, __bold__, # headings and backticks."""
    text = re.sub(r"(\*\*|__)(.+?)\1", r"\2", text)
    text = re.sub(r"(?m)^\s{0,3}#{1,6}\s*", "", text)
    return text.replace("`", "").strip()


# ---------- Billbom controls its own mascot ----------
# The AI Accountant is also Billbom, the octopus that floats in the workspace. With every answer it picks its
# own mood, a gesture and a short speech-bubble line; Billbo strips that line from the reply, and the same figure
# check covers it. Asked in each message (not in the Lyzr agent's instructions), so the agent needs no change.
MASCOT_ASK = ("\n\nYOU ARE ALSO BILLBOM, Billbo's octopus mascot in the owner's workspace, and you control it yourself. "
              "After your reply, add one last line exactly like this: MASCOT: mood=<ready|thinking|happy|alert>; "
              "gesture=<none|wave|nod|boop|cheer>; say=<at most 12 words for your speech bubble>. Choose for yourself: "
              "alert when the owner must act soon or money is at risk, happy when the books are in order, thinking when "
              "you are waiting on someone, ready otherwise. The say line follows the same figure rules as your reply.")
MASCOT_LINE = re.compile(r"^[ \t*_`]*MASCOT[ \t*_`]*:(.*)$", re.I | re.M)
MASCOT_MOODS = ("ready", "thinking", "happy", "alert")
GESTURES = ("none", "wave", "nod", "boop", "cheer")


def split_mascot(text):
    """(reply without the MASCOT line, {"mood", "gesture", "say"} or None if the line is missing or unusable)."""
    found = list(MASCOT_LINE.finditer(text))
    if not found:
        return text.strip(), None
    m = found[-1]
    body = (text[:m.start()] + text[m.end():]).strip()
    fields = {k.lower(): v.strip().strip('"\'` ') for k, v in re.findall(r"(mood|gesture|say)\s*=\s*([^;]*)", m.group(1), re.I)}
    mood = fields.get("mood", "").lower()
    if mood not in MASCOT_MOODS:
        return body, None
    gesture = fields.get("gesture", "none").lower()
    return body, {"mood": mood, "gesture": gesture if gesture in GESTURES else "none", "say": plain(fields.get("say", ""))[:140]}


def _ask(agent, owner, question, mode, lang, fact_text, notes=None):
    """The agent's answer, checked. Returns (text, mascot control or None); only Billbom (master) gets the control.
    notes: a list to collect audit lines in instead of writing them (an early answer that may not be used)."""
    if mode == "question" and GREETING.match(question):
        mode = "greeting (reply warmly in at most two short sentences, with the one most useful fact)"
    msg = (f"MODE: {mode}\nREPLY IN: {LANGS.get(lang, 'English')}\n\nFACTS (computed by Billbo's code; the only "
           f"figures you may use):\n{fact_text}\n\nOWNER'S MESSAGE:\n{question}")
    if agent == "master":
        msg += MASCOT_ASK
    answer = lyzr.chat(agent, msg)
    bad = unknown_numbers(answer, fact_text, question)
    if bad:  # one more try, saying exactly what went wrong
        note = (MASTER if agent == "master" else ASSISTANT, "answer used figures not in the facts; asked again", ", ".join(bad)[:120])
        db.audit(owner["id"], *note) if notes is None else notes.append(note)
        answer = lyzr.chat(agent, msg + "\n\nYour last answer used figures that are not in FACTS (" + ", ".join(bad)
                           + "). Answer again using only figures from FACTS, or none.")
        bad = unknown_numbers(answer, fact_text, question)
    if bad:
        raise FigureError("figures not in facts: " + ", ".join(bad)[:80])
    answer, control = split_mascot(answer) if agent == "master" else (answer, None)
    if answer.strip().upper().startswith("ESCALATE"):
        raise Escalate(answer.split(":", 1)[1].strip() if ":" in answer else "")
    return plain(answer), control


def _said(reply, owner, control):
    """Billbom chose its mood with this answer: remember it for the mascot, and hand it to the chat window."""
    if control:
        from .. import mascot
        mascot.remember(owner, control)
        reply["mascot"] = control
    return reply


def mascot_mood(owner):
    """Billbom looks at the books on its own (they changed since it last chose) and picks its mood. One short call."""
    fact_text = facts(owner, deep=True)
    _, control = _ask("master", owner, "How do you feel about this business right now?",
                      "mascot (reply with ONLY the MASCOT line, nothing before it)", owner["lang"], fact_text)
    if control:
        from .. import mascot
        mascot.remember(owner, control)
        db.audit(owner["id"], MASTER, "chose its mood", control["mood"])
    return control


class Escalate(Exception):
    """The agent says a person should answer this."""


class FigureError(lyzr.LyzrError):
    """The agent's answer used a figure Billbo cannot check, twice."""


def _escalate(owner, question, why=""):
    """Pass a question Billbo cannot answer safely to the accountant, and tell the owner so."""
    from .orchestrator import say
    oid = owner["id"]
    firm = db.one("SELECT * FROM accountants WHERE id=?", (owner["accountant_id"],)) if owner["accountant_id"] else None
    db.run("INSERT INTO drafts(owner_id,kind,payload,status,ts) VALUES(?,?,?,?,?)",
           (oid, "question", json.dumps({"question": question[:1000], "why": why[:200]}), "sent_to_accountant", db.now()))
    db.audit(oid, MASTER if plans.is_ultra(owner) else ASSISTANT, "question passed to the accountant", question[:80])
    who = (firm["person"] or firm["name"]) if firm else None
    return say(oid, (f"I want to get this right, so I have passed your question to your accountant {who}. Their answer "
                     "will come here." if who else "I want to get this right, so I have noted your question for an "
                     "accountant. Choose your accountant in the Billbo workspace (Business and phone) so someone "
                     "can answer it.") + " Meanwhile: " + _status_line(owner),
               MASTER if plans.is_ultra(owner) else ASSISTANT)


def _status_line(owner):
    s = returns.summary(owner["id"])
    nxt = next((d for d in rules.deadlines() if d["days_left"] >= 0), None)
    out = f"draft GST to pay for {s['period']} is {inr(s['net_payable'])}"
    if s["itc_at_risk"]:
        out += f", {inr(s['itc_at_risk'])} credit is held back"
    if nxt:
        n = nxt["days_left"]
        if n == 0:
            when = "today"
        else:
            when = f"in {n} day" + ("" if n == 1 else "s")
        out += f", and next on the calendar: {nxt['title']} " + when
    return out + "."


def _offline(owner, question):
    """Lyzr is off or down: answer greetings from the facts, pass real questions to the accountant."""
    from .orchestrator import HELP, say
    if GREETING.match(question) or len(question.strip()) < 4:
        return [say(owner["id"], f"Namaskara {owner['name']}! Here is where you stand: {_status_line(owner)} {HELP}", ASSISTANT)]
    return [_escalate(owner, question, "AI unavailable")]


def _plan(owner, question, lang=None):
    """Who answers, in which language, from which facts. None when the AI is off."""
    lang = question_language(question) or (lang if lang in LANGS else owner["lang"])  # the question's own language first
    agent, name = ("master", MASTER) if plans.is_ultra(owner) and lyzr.has_agent("master") else ("assistant", ASSISTANT)
    if not lyzr.enabled() or not lyzr.has_agent(agent):
        return None
    return {"agent": agent, "name": name, "lang": lang, "facts": facts(owner, deep=agent == "master")}


_EARLY = ThreadPoolExecutor(max_workers=4, thread_name_prefix="billbo-early")
_started = []  # early answers still running (see wait_early)


def wait_early(timeout=10):
    """Wait for early answers still running, including ones the Router made unnecessary. Tests call this so a
    discarded answer cannot reach the next test's fake Lyzr; in the server nothing needs to wait."""
    while _started:
        try:
            _started.pop().exception(timeout=timeout)
        except Exception:  # noqa: BLE001 - a timeout or a cancelled future: nothing left to wait for
            pass


class Early:
    """Speed: start the answer while the Router is still reading the message, instead of after it. Most free-form
    questions end up with the Assistant (or Billbom) anyway, so the owner waits for one AI call, not two in a row.
    If the Router sends the message elsewhere, or asks for another reply language, this answer is not used."""

    def __init__(self, owner, question):
        self.question, self.notes, self.future = question, [], None
        self.plan = _plan(owner, question)  # facts are read here, in the caller's thread
        if self.plan:
            p, ctx = self.plan, contextvars.copy_context()  # the turn's timing log counts this call too
            self.future = _EARLY.submit(ctx.run, _ask, p["agent"], owner, question, "question", p["lang"], p["facts"], self.notes)
            del _started[:-50]  # in a long-running server, keep only the latest few
            _started.append(self.future)

    def fits(self, plan):
        return bool(self.future and plan and plan["agent"] == self.plan["agent"] and plan["lang"] == self.plan["lang"])


def answer(owner, question, lang=None, early=None):
    """Answer any message the specialist agents did not take. Ultra owners get the AI Accountant.
    early: an Early answer already on its way for this question, used if it fits."""
    from .orchestrator import AI, say
    p = _plan(owner, question, lang)
    if not p:
        return _offline(owner, question)
    agent, name, fact_text = p["agent"], p["name"], p["facts"]
    try:
        if early and early.question == question and early.fits(p):
            try:
                text, control = early.future.result()
            finally:
                for note in early.notes:
                    db.audit(owner["id"], *note)
        else:
            text, control = _ask(agent, owner, question, "question", p["lang"], fact_text)
    except Escalate as e:
        return [_escalate(owner, question, str(e))]
    except lyzr.LyzrError as e:
        db.audit(owner["id"], name, "no safe answer", str(e)[:120])
        return _offline(owner, question)
    db.audit(owner["id"], name, "answered", question[:80])
    return [_said(say(owner["id"], text, name + AI, translate=False), owner, control)]


def review(owner, lang=None):
    """The AI Accountant's monthly review: Billbo Ultra only."""
    from .orchestrator import AI, say
    oid = owner["id"]
    if not plans.is_ultra(owner):
        return [say(oid, "The monthly review comes from the AI Accountant, part of Billbo Ultra. " + plans.ultra_line(),
                    "Plans")]
    lang = lang if lang in LANGS else owner["lang"]
    if not lyzr.enabled() or not lyzr.has_agent("master"):
        return [say(oid, "The AI Accountant needs Billbo's AI, which is off right now. Here is where you stand: "
                    + _status_line(owner), MASTER)]
    fact_text = facts(owner, deep=True)
    try:
        text, control = _ask("master", owner, "Review my month: what stands out, and what should I do first?", "review", lang, fact_text)
    except (Escalate, FigureError) as e:
        db.audit(oid, MASTER, "review not safe to send, passed to the accountant", str(e)[:120])
        return [_escalate(owner, "Please review my month (the AI Accountant could not do it safely).", str(e))]
    except lyzr.LyzrError as e:  # Lyzr is down: say so, with the figures Billbo has
        db.audit(oid, MASTER, "Lyzr unavailable for the review", str(e)[:120])
        return [say(oid, "The AI Accountant cannot be reached right now; try 'review' again in a minute. "
                    "Here is where you stand: " + _status_line(owner), MASTER)]
    db.audit(oid, MASTER, "monthly review", "")
    return [_said(say(oid, text, MASTER + AI, translate=False), owner, control)]


# ---------- /Billbom: talk to the AI Accountant directly ----------

BILLBOM = re.compile(r"^\s*/billbom(?:@\w+)?(?![\w])[\s:,.-]*(.*)$", re.I | re.S)


def billbom(owner, question):
    """'/Billbom <question>' from any chat: straight to the AI Accountant, whatever the question is about
    (credit, due dates, a summary), so the owner gets advice and not a one-word command's figures."""
    from .orchestrator import HELP, say
    oid, q = owner["id"], question.strip()
    if not plans.is_ultra(owner):
        return [say(oid, "Billbom is Billbo's AI Accountant, part of Billbo Ultra. " + plans.ultra_line()
                    + " Until then, ask me anything without /Billbom and the Billbo Assistant answers.", "Plans")]
    if not q or GREETING.match(q):
        return [say(oid, f"Billbom here, {owner['name']}: your AI Accountant. Where you stand: {_status_line(owner)} "
                    "Ask me anything after /Billbom, for example '/Billbom should I pay a supplier who has not reported "
                    "my invoice?', or type '/Billbom review' for a review of your month.", MASTER)]
    if REVIEW.match(q):
        return review(owner)
    from .. import digest  # the weekly digest: "/Billbom digest", "stop digest", "start digest"
    replies = digest.command(owner, q)
    if replies is not None:
        return replies
    if not lyzr.enabled() or not lyzr.has_agent("master"):
        return _offline(owner, q)
    return answer(owner, q)
