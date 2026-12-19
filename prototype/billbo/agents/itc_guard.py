"""ITC Guard Agent: matches the purchase register against what suppliers reported (mock GSTR-2B)."""
from .. import db, lyzr
from ..util import inr

AGENT = "ITC Guard"


def reconcile(owner_id):
    """Return credit that is safe to claim, credit at risk, and the invoices causing the risk."""
    filed = {(r["gstin"], r["invoice"]): r for r in
             db.rows("SELECT * FROM gstr2b WHERE owner_id=?", (owner_id,))}
    safe, issues = 0, []
    for p in db.rows("SELECT * FROM bills WHERE owner_id=? AND direction='purchase' AND status='posted' "
                     "ORDER BY id", (owner_id,)):
        match = filed.get((p["party_gstin"], p["invoice"]))
        if match is None:
            issues.append({"bill_id": p["id"], "supplier": p["party"], "gstin": p["party_gstin"],
                           "invoice": p["invoice"], "at_risk": p["gst"], "bill_gst": p["gst"], "reported_gst": None,
                           "reason": "supplier has not reported this invoice"})
        elif abs(match["gst"] - p["gst"]) > 1:
            safe += min(p["gst"], match["gst"])
            issues.append({"bill_id": p["id"], "supplier": p["party"], "gstin": p["party_gstin"],
                           "invoice": p["invoice"], "at_risk": max(p["gst"] - match["gst"], 0),
                           "bill_gst": p["gst"], "reported_gst": match["gst"],
                           "reason": f"supplier reported GST {int(match['gst'])}, the bill says {int(p['gst'])}"})
        else:
            safe += p["gst"]
    return {"safe": safe, "at_risk": sum(i["at_risk"] for i in issues), "issues": issues}


def scorecard(owner_id):
    """Per supplier: how many of the owner's invoices they reported correctly."""
    risk = {i["bill_id"]: i["at_risk"] for i in reconcile(owner_id)["issues"]}
    out = {}
    for p in db.rows("SELECT * FROM bills WHERE owner_id=? AND direction='purchase' AND status='posted'",
                     (owner_id,)):
        s = out.setdefault(p["party_gstin"], {"supplier": p["party"], "gstin": p["party_gstin"],
                                              "invoices": 0, "reported_ok": 0, "at_risk": 0})
        s["invoices"] += 1
        if p["id"] in risk:
            s["at_risk"] += risk[p["id"]]
        else:
            s["reported_ok"] += 1
    for s in out.values():
        s["score"] = round(100 * s["reported_ok"] / s["invoices"])
    return sorted(out.values(), key=lambda s: s["score"])


def supplier_issues(owner_id, gstin):
    return [i for i in reconcile(owner_id)["issues"] if i["gstin"] == gstin]


def _supplier_line(i):
    """One invoice, as the supplier should read it. Every number comes from the bill and GSTR-2B."""
    if i.get("reported_gst") is None:
        return f"- {i['invoice']}: GST {inr(i['bill_gst'] if i.get('bill_gst') is not None else i['at_risk'])}, not in your GSTR-1 yet"
    return f"- {i['invoice']}: our bill shows GST {inr(i['bill_gst'])}, your GSTR-1 shows {inr(i['reported_gst'])}"


def reminder_text(owner, issues):
    """The reminder Billbo writes itself (AI off, or the AI draft failed a check)."""
    lines = "\n".join(_supplier_line(i) for i in issues)
    return (f"Namaskara {issues[0]['supplier']}, this is {owner['name']} from {owner['business']} (GSTIN {owner['gstin']}). "
            f"These invoice(s) from you are not showing correctly in our GSTR-2B, so we cannot claim the input "
            f"credit yet:\n{lines}\nPlease report or correct them in your GSTR-1 before your next filing. "
            "Thank you!")


def reminder_ai(owner, issues, lang="en"):
    """A friendlier reminder written by the Billbo Supplier Reminder agent on Lyzr, in the owner's language.
    Returns None (use reminder_text) if Lyzr is off or the draft changes, drops or invents any number.
    The invoice numbers, amounts and the owner's GSTIN are facts from code: the draft must keep every
    invoice and amount, and the GSTIN is added by code if the agent left it out."""
    if not issues or not lyzr.enabled():
        return None
    lines = "\n".join(f"- {i['invoice']}, GST {inr(i['at_risk'])}, {i['reason']}" for i in issues)
    request = (f"LANG: {lang}\nOWNER: {owner['business']}\nOWNER GSTIN: {owner['gstin']}\n"
               f"SUPPLIER: {issues[0]['supplier']}\nISSUES:\n{lines}")
    try:
        draft = lyzr.chat("reminder", request).strip()
    except lyzr.LyzrError as e:
        db.audit(owner["id"], AGENT, "AI reminder failed, used template", str(e))
        return None
    found = lyzr.numbers(draft)
    if not lyzr.no_new_numbers(request, draft) or any(i["invoice"] not in draft for i in issues) \
            or any(lyzr.numbers(inr(i["at_risk"])) - found for i in issues) or len(draft) > 1200:
        db.audit(owner["id"], AGENT, "AI reminder rejected by number check, used template", "")
        return None
    if owner["gstin"] and owner["gstin"] not in draft:
        draft += f"\n({owner['business']}, GSTIN {owner['gstin']})"
    return draft
