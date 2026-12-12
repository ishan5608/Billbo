"""Billbo answers every message. Two agents on Lyzr (Anthropic models) handle whatever the specialist
agents do not:

* Billbo Assistant (every plan): any question about the owner's business, GST or Billbo, a greeting, a
  thank-you. It answers from FACTS that Billbo's code computes for this business (never from memory).
* Billbom, the Master Accountant (Billbo Ultra only; also Billbo's mascot): the same, with more facts and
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
import json
import re

from .. import db, lyzr, plans, rules
from ..util import inr
from . import itc_guard, returns

ASSISTANT = "Billbo Assistant"
MASTER = "Billbom"  # the Master Accountant, shown as Billbo's mascot
LANGS = {"en": "English", "hi": "Hindi (Devanagari; simple words, Hinglish is fine)", "kn": "Kannada"}
GREETING = re.compile(r"^\s*(hi+|hello|hey|namaste|namaskara|good (morning|afternoon|evening)|thanks?( you)?|"
                      r"thank you|ok(ay)?|ठीक है|धन्यवाद|ನಮಸ್ಕಾರ)\W*$", re.I)
REVIEW = re.compile(r"^\s*(review|monthly review|month review|master|master accountant|ca review|billbom review|"
                    r"review my (month|business))\W*$", re.I)


# ---------- facts: computed by code, the only numbers an agent may use ----------

def facts(owner, deep=False):
    oid = owner["id"]
    firm = db.one("SELECT * FROM accountants WHERE id=?", (owner["accountant_id"],)) if owner["accountant_id"] else None
    s, rec = returns.summary(oid), itc_guard.reconcile(oid)
    purchases = db.rows("SELECT * FROM bills WHERE owner_id=? AND direction='purchase' AND status='posted'", (oid,))
    p_tax, p_gst = sum(b["taxable"] for b in purchases), sum(b["gst"] for b in purchases)
    lines = [
        f"BUSINESS: {owner['business']} (owner {owner['name']}), GSTIN {owner['gstin']}, "
        f"{owner['city'] or 'city not given'}. Plan: {plans.NAMES.get(owner['plan'], owner['plan'])}.",
        f"ACCOUNTANT: {firm['name'] + (', ' + firm['person'] if firm['person'] else '') + (', phone ' + firm['phone'] if firm['phone'] else '') if firm else 'none chosen yet'}.",
        f"PERIOD: {s['period']}. Everything below is a draft prepared by Billbo's code; nothing is filed.",
        f"SALES: {s['sales_invoices']} invoice(s), {inr(s['sales_taxable'])} before tax, GST collected {inr(s['output_tax'])}.",
        f"PURCHASES: {len(purchases)} bill(s) counted, {inr(p_tax)} before tax, GST on them {inr(p_gst)}.",
        f"INPUT CREDIT: safe to claim {inr(rec['safe'])} (suppliers reported it); held back {inr(rec['at_risk'])}.",
    ]
    for i in rec["issues"]:
        lines.append(f"  HELD BACK: {inr(i['at_risk'])} on {i['supplier']} invoice {i['invoice']}: {i['reason']}.")
    lines.append(f"GST TO PAY (draft): {inr(s['net_payable'])}." + (
        f" Extra credit carried forward: {inr(s['itc_safe'] - s['output_tax'])}." if s["itc_safe"] > s["output_tax"] else ""))
    waiting = db.rows("SELECT * FROM bills WHERE owner_id=? AND status='needs_review' ORDER BY id", (oid,))
    lines.append(f"BILLS WAITING FOR THE ACCOUNTANT'S CHECK (not counted): {len(waiting)}.")
    for b in waiting:
        lines.append(f"  REVIEW: {b['party']} {b['invoice']} {inr(b['taxable'] + b['gst'])}: "
                     + "; ".join(json.loads(b["problems"] or "[]")))
    lines.append(f"DUE DATES THIS MONTH (for the {s['period']} returns):")
    for d in rules.deadlines():
        n = abs(d["days_left"])
        days = f"{n} day" + ("" if n == 1 else "s")
        when = f"in {days}" if d["days_left"] > 0 else "today" if d["days_left"] == 0 else f"date passed {days} ago"
        lines.append(f"  {d['label']}: {d['title']} ({when}).")
    drafts = db.rows("SELECT * FROM drafts WHERE owner_id=? ORDER BY id DESC LIMIT 8", (oid,))
    if drafts:
        lines.append("DOCUMENTS BILLBO PREPARED:")
        for d in drafts:
            p = json.loads(d["payload"])
            what = {"eway": f"e-way bill draft for {p.get('buyer', '')} {inr(p.get('value') or 0)}"
                            + (f", vehicle {p['vehicle']}" if p.get("vehicle") else ""),
                    "notice_pack": f"GST notice {p.get('form', '')}" + (f", reply by {p['reply_by']}" if p.get("reply_by") else ""),
                    "supplier_reminder": f"reminder to {p.get('supplier', '')}",
                    "question": f"question for the accountant: {str(p.get('question', ''))[:80]}"}.get(d["kind"], d["kind"])
            lines.append(f"  {what} ({d['status'].replace('_', ' ')}).")
    filings = db.rows("SELECT * FROM filings WHERE owner_id=? ORDER BY id DESC LIMIT 4", (oid,))
    lines.append("FILED: " + ("; ".join(f"{f['return_type']} for {f['period']} by {f['filed_by']}" for f in filings)
                              if filings else "nothing filed yet for this period."))
    limit = 30 if deep else 12
    bills = db.rows("SELECT * FROM bills WHERE owner_id=? AND status<>'void' ORDER BY id DESC LIMIT ?", (oid, limit))
    if bills:
        lines.append(f"LATEST BILLS (up to {limit}):")
        for b in bills:
            lines.append(f"  {b['date'] or 'no date'} {b['direction']} {b['party']} ({b['party_gstin']}) {b['invoice']}: "
                         f"{inr(b['taxable'])} + GST {inr(b['gst'])} = {inr(b['taxable'] + b['gst'])}, {b['status'].replace('_', ' ')}.")
    if deep:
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
    lines.append("RULES BILLBO USES (rule cards, illustrative, an accountant must confirm): " + "; ".join(
        f"{c['title']}: {', '.join(str(v) for v in c['value']) if isinstance(c['value'], list) else c['value']}"
        f"{' ' + c['unit'] if c.get('unit') and c['unit'] not in ('day', 'list') else ''}"
        for c in rules.all_cards()) + ".")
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


def _ask(agent, owner, question, mode, lang, fact_text):
    if mode == "question" and GREETING.match(question):
        mode = "greeting (reply warmly in at most two short sentences, with the one most useful fact)"
    msg = (f"MODE: {mode}\nREPLY IN: {LANGS.get(lang, 'English')}\n\nFACTS (computed by Billbo's code; the only "
           f"figures you may use):\n{fact_text}\n\nOWNER'S MESSAGE:\n{question}")
    answer = lyzr.chat(agent, msg)
    bad = unknown_numbers(answer, fact_text, question)
    if bad:  # one more try, saying exactly what went wrong
        db.audit(owner["id"], MASTER if agent == "master" else ASSISTANT, "answer used figures not in the facts; asked again",
                 ", ".join(bad)[:120])
        answer = lyzr.chat(agent, msg + "\n\nYour last answer used figures that are not in FACTS (" + ", ".join(bad)
                           + "). Answer again using only figures from FACTS, or none.")
        bad = unknown_numbers(answer, fact_text, question)
    if bad:
        raise FigureError("figures not in facts: " + ", ".join(bad)[:80])
    if answer.strip().upper().startswith("ESCALATE"):
        raise Escalate(answer.split(":", 1)[1].strip() if ":" in answer else "")
    return plain(answer)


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
        out += f", and next on the calendar: {nxt['title']} " + ("today" if n == 0 else f"in {n} day" + ("" if n == 1 else "s"))
    return out + "."


def _offline(owner, question):
    """Lyzr is off or down: answer greetings from the facts, pass real questions to the accountant."""
    from .orchestrator import HELP, say
    if GREETING.match(question) or len(question.strip()) < 4:
        return [say(owner["id"], f"Namaskara {owner['name']}! Here is where you stand: {_status_line(owner)} {HELP}", ASSISTANT)]
    return [_escalate(owner, question, "AI unavailable")]


def answer(owner, question, lang=None):
    """Answer any message the specialist agents did not take. Ultra owners get the Master Accountant."""
    from .orchestrator import AI, say
    lang = lang if lang in LANGS else owner["lang"]
    ultra = plans.is_ultra(owner)
    agent, name = ("master", MASTER) if ultra and lyzr.has_agent("master") else ("assistant", ASSISTANT)
    if not lyzr.enabled() or not lyzr.has_agent(agent):
        return _offline(owner, question)
    fact_text = facts(owner, deep=agent == "master")
    try:
        text = _ask(agent, owner, question, "question", lang, fact_text)
    except Escalate as e:
        return [_escalate(owner, question, str(e))]
    except lyzr.LyzrError as e:
        db.audit(owner["id"], name, "no safe answer", str(e)[:120])
        return _offline(owner, question)
    db.audit(owner["id"], name, "answered", question[:80])
    return [say(owner["id"], text, name + AI, translate=False)]


def review(owner, lang=None):
    """The Master Accountant's monthly review: Billbo Ultra only."""
    from .orchestrator import AI, say
    oid = owner["id"]
    if not plans.is_ultra(owner):
        return [say(oid, "The monthly review comes from the Master Accountant, part of Billbo Ultra. " + plans.ultra_line(),
                    "Plans")]
    lang = lang if lang in LANGS else owner["lang"]
    if not lyzr.enabled() or not lyzr.has_agent("master"):
        return [say(oid, "The Master Accountant needs Billbo's AI, which is off right now. Here is where you stand: "
                    + _status_line(owner), MASTER)]
    fact_text = facts(owner, deep=True)
    try:
        text = _ask("master", owner, "Review my month: what stands out, and what should I do first?", "review", lang, fact_text)
    except (Escalate, FigureError) as e:
        db.audit(oid, MASTER, "review not safe to send, passed to the accountant", str(e)[:120])
        return [_escalate(owner, "Please review my month (the Master Accountant could not do it safely).", str(e))]
    except lyzr.LyzrError as e:  # Lyzr is down: say so, with the figures Billbo has
        db.audit(oid, MASTER, "Lyzr unavailable for the review", str(e)[:120])
        return [say(oid, "The Master Accountant cannot be reached right now; try 'review' again in a minute. "
                    "Here is where you stand: " + _status_line(owner), MASTER)]
    db.audit(oid, MASTER, "monthly review", "")
    return [say(oid, text, MASTER + AI, translate=False)]


# ---------- /Billbom: talk to the Master Accountant directly ----------

BILLBOM = re.compile(r"^\s*/billbom(?:@\w+)?(?![\w])[\s:,.-]*(.*)$", re.I | re.S)


def billbom(owner, question):
    """'/Billbom <question>' from any chat: straight to the Master Accountant, whatever the question is about
    (credit, due dates, a summary), so the owner gets advice and not a one-word command's figures."""
    from .orchestrator import HELP, say
    oid, q = owner["id"], question.strip()
    if not plans.is_ultra(owner):
        return [say(oid, "Billbom is Billbo's Master Accountant, part of Billbo Ultra. " + plans.ultra_line()
                    + " Until then, ask me anything without /Billbom and the Billbo Assistant answers.", "Plans")]
    if not q or GREETING.match(q):
        return [say(oid, f"Billbom here, {owner['name']}: your Master Accountant. Where you stand: {_status_line(owner)} "
                    "Ask me anything after /Billbom, for example '/Billbom should I pay a supplier who has not reported "
                    "my invoice?', or type '/Billbom review' for a review of your month.", MASTER)]
    if REVIEW.match(q):
        return review(owner)
    if not lyzr.enabled() or not lyzr.has_agent("master"):
        return _offline(owner, q)
    return answer(owner, q)
