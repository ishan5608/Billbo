"""Returns & Deadlines Agent: drafts return summaries and explains them. Drafting only, never filing."""
import json
from datetime import date

from .. import db, lyzr, rules
from ..util import inr
from . import itc_guard

AGENT = "Returns & Deadlines"


def summary(owner_id):
    sales = db.rows("SELECT * FROM bills WHERE owner_id=? AND direction='sale' AND status='posted'", (owner_id,))
    waiting = db.one("SELECT COUNT(*) n FROM bills WHERE owner_id=? AND status='needs_review'", (owner_id,))["n"]
    rec = itc_guard.reconcile(owner_id)
    out_tax = sum(s["gst"] for s in sales)
    return {"period": db.meta("period", ""), "sales_invoices": len(sales),
            "sales_taxable": sum(s["taxable"] for s in sales), "output_tax": out_tax,
            "itc_safe": rec["safe"], "itc_at_risk": rec["at_risk"],
            "net_payable": max(out_tax - rec["safe"], 0), "bills_waiting_review": waiting,
            "ready_for_accountant": waiting == 0}


def explain(owner_id):
    s = summary(owner_id)
    lines = [f"Here is what you will sign for {s['period']} (draft):",
             f"1. You sold goods worth {inr(s['sales_taxable'])} before tax on {s['sales_invoices']} invoice(s) "
             f"and collected {inr(s['output_tax'])} GST.",
             f"2. You can claim {inr(s['itc_safe'])} credit, because suppliers have reported those bills.",
             f"3. So about {inr(s['net_payable'])} GST is payable."]
    if s["itc_at_risk"]:
        lines.append(f"4. {inr(s['itc_at_risk'])} credit cannot be claimed yet, because suppliers have not "
                     "reported it correctly.")
    if s["bills_waiting_review"]:
        lines.append(f"Note: {s['bills_waiting_review']} bill(s) are waiting for your accountant's check "
                     "and are not counted.")
    lines.append("Your accountant will confirm these numbers and file. I do not file anything.")
    return "\n".join(lines)


def deadline_text(today=None):
    fee = rules.value("LATEFEE-3B")
    lines = ["Due dates this month:"]
    for d in rules.deadlines(today):
        n = abs(d["days_left"])
        days = f"{n} day" + ("" if n == 1 else "s")
        if n == 0:
            when = "today"
        elif d["days_left"] > 0:
            when = f"in {days}"
        else:
            when = f"date passed {days} ago"
        lines.append(f"{d['label']}: {d['title']} ({when})")
    lines.append(f"A late GSTR-3B costs {inr(fee)} a day in late fee, plus interest.")
    return "\n".join(lines)


def explain_ai(owner_id, lang="en", today=None):
    """The same summary explained by the Billbo Returns Explainer agent on Lyzr, in the owner's language.
    The agent gets every number already worked out by the rule engine. Returns None (use explain) if Lyzr
    is off, or if the answer invents or changes a number or leaves out the amount payable."""
    if not lyzr.enabled():
        return None
    s, rec = summary(owner_id), itc_guard.reconcile(owner_id)
    due = {d["title"]: date.fromisoformat(d["date"]).strftime("%d %b %Y") for d in rules.deadlines(today)
           if d["id"] in ("DUE-GSTR1", "DUE-GSTR3B")}
    facts = {"month": s["period"], "sales_invoices": s["sales_invoices"], "sales_taxable": inr(s["sales_taxable"]),
             "tax_on_sales": inr(s["output_tax"]), "credit_safe": inr(s["itc_safe"]),
             "credit_at_risk": inr(s["itc_at_risk"]),
             "held_back": [f"{i['supplier']} {i['invoice']} ({inr(i['at_risk'])})" for i in rec["issues"]],
             "tax_payable": inr(s["net_payable"]), "bills_waiting_for_accountant": s["bills_waiting_review"],
             "due_dates": due, "status": "draft, to be checked and filed by the accountant"}
    request = f"LANG: {lang}\nSUMMARY: {json.dumps(facts, ensure_ascii=False)}"
    try:
        text = lyzr.chat("returns", request)
    except lyzr.LyzrError as e:
        db.audit(owner_id, AGENT, "AI explanation failed, used rules text", str(e))
        return None
    payable = lyzr.numbers(inr(s["net_payable"]))
    if not lyzr.no_new_numbers(request, text) or not payable.issubset(lyzr.numbers(text)):
        db.audit(owner_id, AGENT, "AI explanation rejected by number check, used rules text", "")
        return None
    return text
