"""Notice Helper Agent: explains a notice in plain language and prepares a checklist for the accountant.

Sample notices are matched to the rule cards. A notice sent as text (OCR or typed) is read by the
Billbo Notice Helper agent on Lyzr; its dates and amounts are copied from the notice, the days left are
counted here in code, and the reviewed rule card's advice wins wherever one exists for the form. The list of
papers combines what this notice points to with the rule card's standard list."""
import json
import re
from datetime import date

from .. import db, lyzr, rules
from ..util import inr

AGENT = "Notice Helper"
URGENT_DAYS = 7


def handle(owner, form, plus):
    info = rules.notice(form)
    if not info:
        db.audit(owner["id"], AGENT, "unknown notice sent to accountant", form)
        return ("I could not recognise this notice. I have sent the photo to your accountant. "
                "Please call him today.")
    payload = {"form": form, "title": info["title"], "reply_days": info["reply_days"], "papers": info["papers"]}
    db.run("INSERT INTO drafts(owner_id,kind,payload,status,ts) VALUES(?,?,?,?,?)",
           (owner["id"], "notice_pack", json.dumps(payload), "sent_to_accountant", db.now()))
    db.audit(owner["id"], AGENT, "notice checklist sent to accountant", form)
    head = (f"This is a GST notice, form {form}. It normally needs a reply within {info['reply_days']} days, "
            "so please do not ignore it. I have alerted your accountant.")
    if not plus:
        return head
    papers = "\n".join(f"- {p}" for p in info["papers"])
    return (f"{head}\n\nWhat it means: {info['meaning']}\nWhat to do: {info['what_to_do']}\n"
            f"Papers your accountant will need:\n{papers}\n\nI have not replied to the notice. "
            "Your accountant will.")


def _iso(value):
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _form(value):
    f = re.sub(r"^(FORM\s+)?(GST\s+)?", "", str(value or "").strip().upper())
    return re.sub(r"\s+", "-", f)[:20]


_FORM_TOKEN = re.compile(r"\b(?:GSTR|ASMT|DRC|REG|CMP|ADT)-?\s?\d+[A-Z]?\b", re.I)  # a form number, so "register" is not REG-
MAX_PAPERS = 8


def _paper_key(paper):
    """What a paper is about: its GST form names if it has any, else its plain words."""
    forms = {f.upper().replace(" ", "").replace("-", "") for f in _FORM_TOKEN.findall(paper)}
    words = set(re.sub(r"[^a-z ]", " ", paper.lower()).split()) - {"for", "the", "of", "and", "period", "month",
                                                                   "copy", "copies", "all", "your", "a", "an",
                                                                   # filler that hid repeats (14 Dec live test:
                                                                   # "E-way bills, if any" and "E-way bills
                                                                   # generated in the period")
                                                                   "if", "any", "in", "generated", "issued", "made",
                                                                   "during", "relevant", "related", "applicable"}
    return forms, words


def _covers(key, forms, words):
    """True if an already listed paper with this key covers a paper with these forms and words."""
    f2, w2 = key
    if forms:
        return forms <= f2
    return bool(words) and (words <= w2 or w2 <= words)


def _add_paper(out, keys, paper):
    """Add one paper to the list unless it repeats one already there."""
    paper = str(paper).strip()[:100]
    if not paper:
        return
    forms, words = _paper_key(paper)
    if any(_covers(key, forms, words) for key in keys):
        return  # already covered
    narrower = [i for i, (f2, _) in enumerate(keys) if f2 and forms and f2 < forms]
    if narrower:  # e.g. "GSTR-1 and GSTR-3B" replaces "GSTR-3B for the period"
        out[narrower[0]], keys[narrower[0]] = paper, (forms, words)
        for i in reversed(narrower[1:]):
            del out[i], keys[i]
        return
    out.append(paper)
    keys.append((forms, words))


def merge_papers(card_papers, notice_papers, notice_text):
    """Papers the notice itself points to first, then the reviewed rule card's standard list, without
    repeats. A paper the agent suggests is kept only if it adds no number that is not in the notice."""
    out, keys = [], []
    for p in notice_papers or []:
        if lyzr.no_new_numbers(notice_text, str(p)):
            _add_paper(out, keys, p)
    for p in card_papers or []:
        _add_paper(out, keys, p)
    return out[:MAX_PAPERS]


def _save_pack(oid, payload, ensure_ascii=True):
    """Store a notice pack as a draft sent to the accountant."""
    db.run("INSERT INTO drafts(owner_id,kind,payload,status,ts) VALUES(?,?,?,?,?)",
           (oid, "notice_pack", json.dumps(payload, ensure_ascii=ensure_ascii), "sent_to_accountant", db.now()))


def _unread_reply(oid, text, error):
    """Send a notice the AI could not read to the accountant and tell the owner."""
    _save_pack(oid, {"form": "unread", "text": text[:2000]})
    db.audit(oid, AGENT, "notice could not be read, sent to accountant", str(error))
    return ("I could not read this notice right now. I have sent it to your accountant. "
            "Please call him today, and do not ignore it.")


def _not_gst_reply(oid, r):
    """The reply for text the AI says is not a GST notice, or None if it may be one."""
    if r.get("is_gst_notice") is not False:
        return None
    db.audit(oid, AGENT, "not a GST notice", str(r.get("title", ""))[:80])
    return ("This does not look like a GST notice to me. If it came from the GST department, please send "
            "all of its text, or show it to your accountant.")


def _notice_payload(r, form, info, text, today):
    """The accountant's checklist for a notice read by the AI."""
    reply_by, issued = _iso(r.get("reply_by")), _iso(r.get("issue_date"))
    amount = lyzr.to_int(r.get("amount_demanded"))
    days_left = (reply_by - today).days if reply_by else None
    urgent = (days_left is not None and days_left <= URGENT_DAYS) or form.startswith(("DRC", "REG-17")) \
        or reply_by is None
    return {"form": form, "title": (info or {}).get("title") or str(r.get("title", ""))[:120],
            "reference": str(r.get("reference", ""))[:60], "period": str(r.get("period", ""))[:60],
            "issue_date": issued.isoformat() if issued else None,
            "reply_by": reply_by.isoformat() if reply_by else None, "days_left": days_left,
            "amount_demanded": amount, "urgent": urgent, "source": "Lyzr Notice Helper",
            "papers": merge_papers((info or {}).get("papers"), r.get("papers_needed"), text)}


def _head_message(form, info, payload):
    """The short warning and deadline shown to every owner."""
    reply_by, days_left, amount = _iso(payload["reply_by"]), payload["days_left"], payload["amount_demanded"]
    head = f"This is a GST notice, form {form}."
    if reply_by:
        when = (f"{days_left} day(s) left" if days_left >= 0 else f"the date passed {-days_left} day(s) ago")
        head += f" The reply is due by {reply_by.strftime('%d %b %Y')} ({when})."
    elif info:
        head += f" It normally needs a reply within {info['reply_days']} days."
    else:
        head += " I could not find the reply date on it."
    if amount:
        head += f" Amount written on the notice: {inr(amount)}."
    return head + " Please do not ignore it. I have alerted your accountant."


def handle_text(owner, text, plus, today=None):
    """Explain a notice sent as text. Always alerts the accountant, even if the AI cannot read it."""
    today = today or date.today()
    oid = owner["id"]
    try:
        r = lyzr.parse_json(lyzr.chat("notice", f"Today is {today.isoformat()}.\n{text}"))
    except lyzr.LyzrError as e:
        return _unread_reply(oid, text, e)
    not_gst = _not_gst_reply(oid, r)
    if not_gst:
        return not_gst
    form = _form(r.get("form")) or "unknown form"
    info = rules.notice(form)
    payload = _notice_payload(r, form, info, text, today)
    _save_pack(oid, payload, ensure_ascii=False)
    db.audit(oid, AGENT, "notice read by Lyzr, checklist sent to accountant",
             f"{form} reply by {payload['reply_by']}")
    head = _head_message(form, info, payload)
    if not plus:  # the warning and the deadline are never held back
        return head
    meaning = str(r.get("plain_meaning") or "").strip()
    if not meaning or not lyzr.no_new_numbers(text, meaning):
        meaning = (info or {}).get("meaning", "Your accountant will explain what the officer is asking for.")
    what = (info or {}).get("what_to_do") or str(r.get("what_to_do") or "Show it to your accountant today.")
    papers = "\n".join(f"- {p}" for p in payload["papers"]) or "- Your accountant will tell you."
    return (f"{head}\n\nWhat it means: {meaning}\nWhat to do: {what}\nPapers your accountant will need:\n"
            f"{papers}\n\nI have not replied to the notice. Your accountant will.")
