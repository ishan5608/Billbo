"""Intake Agent: turns a bill into structured fields and checks them.

Two ways in:
  * read_photo(): the demo's sample photos (known fields and a confidence score);
  * read_with_ai(): any bill as text (OCR text, a typed note or a voice-note transcript in English,
    Hindi, Kannada or a mix), read by the Billbo Intake agent on Lyzr.
Whatever reads the bill, validate() and the rule engine decide whether it is counted.
"""
import json
import re
from datetime import date
from pathlib import Path

from .. import lyzr, rules
from ..util import GSTIN_RE, inr

AGENT = "Intake"
MIN_CONFIDENCE = 0.8
_SAMPLES = Path(__file__).resolve().parent.parent.parent / "data" / "samples.json"
_FIELD_LABEL = {"gst": "GST amount", "taxable": "taxable value"}


def samples():
    return json.loads(_SAMPLES.read_text(encoding="utf-8"))


def read_photo(sample_id):
    """Return the fields 'read' from a sample bill photo, or None if the sample is unknown."""
    for b in samples()["bills"]:
        if b["id"] == sample_id:
            return dict(b)
    return None


def parse_text(text):
    """Read a typed bill such as:
    'purchase from Kaveri Tools gstin 29KLMNO9876P1Z3 invoice KT-20 taxable 10000 gst 1800'"""
    m = re.search(r"(purchase|sale)\s+(?:from|to)\s+(.+?)\s+gstin\s+(\S+)\s+invoice\s+(\S+)\s+"
                  r"taxable\s+([\d,]+)\s+gst\s+([\d,]+)", text, re.I)
    if not m:
        return None
    return {"direction": m.group(1).lower(), "party": m.group(2).strip(), "party_gstin": m.group(3).upper(),
            "invoice": m.group(4), "date": "", "taxable": int(m.group(5).replace(",", "")),
            "gst": int(m.group(6).replace(",", "")), "confidence": 1.0, "unclear": None}


_ANY_GSTIN = re.compile(r"(?<![0-9A-Z])\d{2}[A-Z]{5}\d{4}[A-Z][0-9A-Z]Z[0-9A-Z](?![0-9A-Z])")


def infer_direction(text, owner):
    """Purchase or sale, worked out in code from where the owner's own GSTIN sits on the bill.
    A tax invoice starts with the seller's GSTIN, so if that is the owner's it is a sale; if the owner's
    GSTIN appears only further down (bill to / buyer), it is a purchase. None if the owner's GSTIN is not
    on the bill at all."""
    mine = re.sub(r"\s", "", str((owner or {}).get("gstin") or "")).upper()
    if not mine:
        return None
    found = _ANY_GSTIN.findall(text.upper())
    if mine not in found:
        return None
    return "sale" if found[0] == mine else "purchase"


def read_with_ai(text, today=None, owner=None, direction=None):
    """Ask the Lyzr Intake agent to read a bill given as text.

    Returns {"bill": dict or None, "ask": question for the owner or None, "not_a_bill": str or None,
    "need": "direction" when only purchase-or-sale is missing}.
    The agent only copies what is on the bill; the GST total is added up here, in code. Purchase or sale
    comes from the owner's answer (direction), else from the owner's GSTIN on the bill, else from the agent.
    Raises lyzr.LyzrError if Lyzr is unavailable or answers nonsense."""
    today = today or date.today().isoformat()
    ans = lyzr.parse_json(lyzr.chat("intake", f"Today is {today}.\n{_owner_note(owner)}{text}"))
    if ans.get("not_a_bill"):
        return {"bill": None, "ask": None, "not_a_bill": str(ans.get("looks_like") or "something else")[:80]}
    ask = str(ans["ask_back"]).strip()[:200] if ans.get("ask_back") else None
    direction = direction or infer_direction(text, owner) or str(ans.get("direction") or "").lower()
    unclear = {str(u).lower() for u in (ans.get("unclear") or [])}
    bill = _bill_from_answer(ans, direction)
    missing = _missing_fields(bill, owner)
    if direction not in ("purchase", "sale"):
        return {"bill": None, "not_a_bill": None, "need": "direction",
                "ask": ask or "Did you buy these goods (purchase) or sell them (sale)? Reply bought or sold."}
    if missing:
        return {"bill": None, "not_a_bill": None,
                "ask": ask or f"I could not read the {', '.join(missing).replace('party_gstin', 'GSTIN')} on this "
                              "bill. Please send it again or type those details."}
    _mark_doubts(bill, unclear)
    return {"bill": bill, "ask": ask, "not_a_bill": None}


def _owner_note(owner):
    """The prompt line telling the agent who the owner is, or "" when the owner's GSTIN is unknown."""
    if not (owner and owner.get("gstin")):
        return ""
    return (f"The owner is {owner.get('business') or owner.get('name')}, GSTIN {owner['gstin']}. A bill addressed "
            "to the owner is a purchase and the party is the seller; a bill the owner issued is a sale and the "
            "party is the buyer. Never give the owner as the party.\n")


def _clean_gstin(value):
    return re.sub(r"\s", "", str(value or "")).upper()


def _gst_total(ans):
    """CGST + SGST + IGST added up in code, or None if the agent gave none of them."""
    parts = [lyzr.to_int(ans.get(k)) for k in ("cgst", "sgst", "igst")]
    if not any(p is not None for p in parts):
        return None
    return sum(p for p in parts if p)


def _confidence(ans):
    try:
        return max(0.0, min(1.0, float(ans.get("confidence", 0))))
    except (TypeError, ValueError):
        return 0.0


def _bill_from_answer(ans, direction):
    """The bill fields from the agent's answer, trimmed and with the GST total worked out here."""
    return {"direction": direction, "party": str(ans.get("party") or "").strip()[:80],
            "party_gstin": _clean_gstin(ans.get("party_gstin")),
            "invoice": str(ans.get("invoice") or "").strip()[:40], "date": str(ans.get("date") or "")[:10],
            "taxable": lyzr.to_int(ans.get("taxable")), "gst": _gst_total(ans),
            "total": lyzr.to_int(ans.get("total")),
            "confidence": _confidence(ans), "unclear": None, "doubts": [], "source": "lyzr"}


def _missing_fields(bill, owner):
    """Party fields the owner must send; the owner given as the party is not trusted."""
    missing = [k for k in ("party", "party_gstin", "invoice") if not bill[k]]
    gstin = bill["party_gstin"]
    if owner and gstin and gstin == _clean_gstin(owner.get("gstin")):
        missing = ["party", "party_gstin"] + [m for m in missing if m not in ("party", "party_gstin")]
    return missing


def _mark_doubts(bill, unclear):
    """A number the owner must confirm goes through the ask-back flow; any other doubt goes to the accountant."""
    if bill["taxable"] is None or "taxable" in unclear:
        bill["unclear"] = "taxable"
    elif bill["gst"] is None or unclear & {"gst", "cgst", "sgst", "igst"}:
        bill["unclear"] = "gst"
    for field, label in (("party_gstin", "GSTIN"), ("invoice", "invoice number"), ("party", "party name"),
                         ("date", "date")):
        if field in unclear:
            bill["doubts"].append(f"the {label} is missing" if not bill[field] else f"the {label} was hard to read")
    if bill["confidence"] < MIN_CONFIDENCE and not bill["unclear"] and not bill["doubts"]:
        bill["doubts"].append("Billbo was not sure it read this bill correctly")


def clarify_question(bill, ask=None):
    field = bill["unclear"]
    if bill.get(field) is None:
        return ask or (f"I could not read the {_FIELD_LABEL[field]} on {bill['invoice']} from {bill['party']}. "
                       "Please send the amount as a number.")
    return (f"The bill is not fully clear. I read the {_FIELD_LABEL[field]} on {bill['invoice']} from "
            f"{bill['party']} as {inr(bill[field])}. Is that right? Reply yes, or send the correct amount.")


def validate(bill):
    """Return a list of plain-language problems. Empty list means the bill passes."""
    problems = list(bill.get("doubts") or [])
    if not GSTIN_RE.match(bill["party_gstin"]):
        problems.append("the GSTIN does not look valid")
    if not rules.rate_ok(bill["taxable"], bill["gst"]):
        pct = round(bill["gst"] / bill["taxable"] * 100, 1) if bill["taxable"] else 0
        problems.append(f"the GST works out to {pct}%, which is not a known GST rate")
    total = bill.get("total")
    if total and abs(bill["taxable"] + bill["gst"] - total) > 1:
        problems.append("the bill total does not match taxable value plus GST")
    return problems
