"""Tally export: an owner's bills as a Tally XML import file, so the accountant need not retype them.

Two files, because Tally imports them from two different menus:
  vouchers(...) -> Gateway of Tally > Import > Transactions (Vouchers)   (REPORTNAME "Vouchers")
  masters(...)  -> Gateway of Tally > Import > Masters                   (REPORTNAME "All Masters")
Import the masters first if the ledgers do not exist yet in the company; Tally rejects a voucher whose
ledger is missing.

The Tally XML conventions this follows (from Tally's own samples and widely used integrations; checked
against the documentation, not against a running TallyPrime, so see the notes at the end):
  * ENVELOPE > HEADER > TALLYREQUEST "Import Data", then BODY > IMPORTDATA > REQUESTDESC (REPORTNAME)
    and REQUESTDATA holding one TALLYMESSAGE per object. No SVCURRENTCOMPANY, so the file goes into
    whichever company is open in Tally.
  * Every ledger line in a voucher is an ALLLEDGERENTRIES.LIST. A debit is ISDEEMEDPOSITIVE Yes with a
    NEGATIVE AMOUNT; a credit is ISDEEMEDPOSITIVE No with a positive AMOUNT. So the AMOUNTs of one
    voucher add up to exactly zero (Tally's "debits equal credits"); we assert that before writing.
      Sales:    party Dr (-total)       | Sales Cr (+taxable) | Output CGST/SGST or IGST Cr (+tax)
      Purchase: party Cr (+total)       | Purchase Dr (-taxable) | Input CGST/SGST or IGST Dr (-tax)
  * DATE is YYYYMMDD. VOUCHERNUMBER and REFERENCE both carry the bill's invoice number (for purchases
    REFERENCE is Tally's "Supplier Invoice No"); REFERENCEDATE is the bill date. The party line has a
    BILLALLOCATIONS.LIST "New Ref" against the invoice number, so bill-wise outstanding works.
  * Vouchers are in Accounting Voucher View (PERSISTEDVIEW, ISINVOICE No): ledgers only, no stock items,
    because Billbo knows a bill's taxable value and GST, not its items.
  * Amounts are rupees with 2 decimals. Billbo stores one GST figure per bill: the same state (first two
    GSTIN digits match) means CGST + SGST, split in half (an odd paisa goes to SGST); otherwise IGST.
  * Ledger masters: parties under Sundry Creditors (suppliers) / Sundry Debtors (customers) with
    PARTYGSTIN, GSTREGISTRATIONTYPE Regular, LEDSTATENAME and COUNTRYNAME India. A party who is both
    a supplier and a customer gets one ledger, under Sundry Debtors. Tax ledgers go under Duties & Taxes
    with TAXTYPE GST and GSTDUTYHEAD Central Tax / State Tax / Integrated Tax; Purchase and Sales under
    Purchase Accounts and Sales Accounts.
  * The file is ASCII only: anything else (a rupee sign, Kannada letters) is written as an XML character
    reference, and & < > " are escaped by ElementTree. That reads the same in Tally.ERP 9 and TallyPrime
    whatever encoding Tally assumes.
Not verified in a real Tally: TallyPrime 3+ keeps GST registration in LEDGSTREGDETAILS.LIST and may
ignore PARTYGSTIN / LEDSTATENAME on import (the ledger still imports; the GSTIN would need adding by
hand). Voucher-level STATENAME / PLACEOFSUPPLY / PARTYGSTIN are informational for Tally's GST reports.
"""
import calendar
import re
import xml.etree.ElementTree as ET
from datetime import datetime
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal

from . import db
from .workspace import Invalid

# Ledger names Tally will use. Change these if the firm's Tally company names them differently.
LEDGERS = {
    "purchase": "Purchase", "sale": "Sales",
    "input_cgst": "Input CGST", "input_sgst": "Input SGST", "input_igst": "Input IGST",
    "output_cgst": "Output CGST", "output_sgst": "Output SGST", "output_igst": "Output IGST",
}
SUPPLIER_GROUP, CUSTOMER_GROUP = "Sundry Creditors", "Sundry Debtors"

# GST state codes (first two digits of a GSTIN) to the state names Tally lists.
STATES = {
    "01": "Jammu & Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh", "05": "Uttarakhand",
    "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh", "10": "Bihar", "11": "Sikkim",
    "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur", "15": "Mizoram", "16": "Tripura",
    "17": "Meghalaya", "18": "Assam", "19": "West Bengal", "20": "Jharkhand", "21": "Odisha",
    "22": "Chhattisgarh", "23": "Madhya Pradesh", "24": "Gujarat", "26": "Dadra & Nagar Haveli and Daman & Diu",
    "25": "Dadra & Nagar Haveli and Daman & Diu", "27": "Maharashtra", "29": "Karnataka", "30": "Goa",
    "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu", "34": "Puducherry", "35": "Andaman & Nicobar Islands",
    "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh", "97": "Other Territory",
}

PAISA = Decimal("0.01")
_BAD_XML_CHARS = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f]")  # not allowed in XML 1.0 at all


def _money(x):
    return Decimal(str(x or 0)).quantize(PAISA, rounding=ROUND_HALF_UP)


def _amt(d):
    return f"{d:.2f}"


def _clean(s):
    return _BAD_XML_CHARS.sub("", str(s or "")).strip()


def state_of(gstin):
    return STATES.get(str(gstin or "")[:2], "")


# ---------- which bills ----------

def default_period():
    """The month Billbo is preparing returns for (meta 'period', e.g. 'November 2026'), as YYYY-MM."""
    try:
        return datetime.strptime(db.meta("period", "").strip(), "%B %Y").strftime("%Y-%m")
    except ValueError:
        return db.demo_period().strftime("%Y-%m")


def period_range(period):
    """'2026-11' -> ('2026-11-01', '2026-11-30'); 'all' -> (None, None)."""
    period = (period or "").strip() or default_period()
    if period == "all":
        return None, None
    m = re.fullmatch(r"(\d{4})-(\d{2})", period)
    if not m or not 1 <= int(m.group(2)) <= 12:
        raise Invalid("Pick a month like 2026-11, or 'all'.")
    y, mo = int(m.group(1)), int(m.group(2))
    return f"{y:04d}-{mo:02d}-01", f"{y:04d}-{mo:02d}-{calendar.monthrange(y, mo)[1]:02d}"


def _bill_outcome(b, start, end, include_review):
    """Where one bill goes: 'keep', a key of the left-out counts, or None (skipped silently)."""
    d = b["date"] or ""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
        return "no_date" if b["status"] != "void" and start is None else None
    if start and not start <= d <= end:
        return None
    if b["status"] == "void":
        return "void"
    if b["status"] == "needs_review" and not include_review:
        return "needs_review"
    if b["direction"] in ("purchase", "sale"):
        return "keep"
    return None


def pick_bills(owner_id, period=None, include_review=False):
    """The bills that go to Tally, plus what was left out and why.
    Void bills never go; bills waiting for review only when asked; a bill with no usable date cannot
    become a voucher, so it is left out too (the accountant sees the count)."""
    start, end = period_range(period)
    keep, left = [], {"void": 0, "needs_review": 0, "no_date": 0}
    for b in db.rows("SELECT * FROM bills WHERE owner_id=? ORDER BY date, id", (owner_id,)):
        outcome = _bill_outcome(b, start, end, include_review)
        if outcome == "keep":
            keep.append(b)
        elif outcome:
            left[outcome] += 1
    return keep, left


# ---------- ledger names ----------

def party_names(bills):
    """One Tally ledger name per party GSTIN. Two different GSTINs with the same name (a party's branch
    in another state, say) would clash in Tally, so those get the GSTIN added to the name."""
    by_gstin = {}
    for b in bills:
        by_gstin.setdefault(b["party_gstin"] or "", _clean(b["party"]) or "Unnamed party")
    count = {}
    for name in by_gstin.values():
        count[name] = count.get(name, 0) + 1
    return {g: (f"{n} ({g})" if count[n] > 1 and g else n) for g, n in by_gstin.items()}


def _split_tax(gst, intra):
    """(cgst, sgst, igst) in paise-exact Decimals that add up to the bill's GST."""
    gst = _money(gst)
    if not intra:
        return Decimal("0.00"), Decimal("0.00"), gst
    cgst = (gst / 2).quantize(PAISA, rounding=ROUND_DOWN)  # an odd paisa goes to SGST
    return cgst, gst - cgst, Decimal("0.00")


def voucher_lines(bill, owner_gstin, party_ledger):
    """[(ledger, amount)] in Tally's signs: debits negative, credits positive. Always sums to zero."""
    taxable, gst = _money(bill["taxable"]), _money(bill["gst"])
    intra = (owner_gstin or "")[:2] == (bill["party_gstin"] or "")[:2]
    cgst, sgst, igst = _split_tax(gst, intra)
    total = taxable + cgst + sgst + igst
    sale = bill["direction"] == "sale"
    side = "output" if sale else "input"
    sign = 1 if sale else -1  # a sale credits sales and tax; a purchase debits them
    lines = [(party_ledger, -sign * total), (LEDGERS["sale" if sale else "purchase"], sign * taxable)]
    for head, amt in (("cgst", cgst), ("sgst", sgst), ("igst", igst)):
        if amt:
            lines.append((LEDGERS[f"{side}_{head}"], sign * amt))
    assert sum(a for _, a in lines) == 0, f"Tally voucher for {bill['invoice']} does not balance"
    return lines


# ---------- XML ----------

def _sub(parent, tag, text=None, **attrs):
    el = ET.SubElement(parent, tag, attrs)
    if text is not None:
        el.text = _clean(text)
    return el


def _envelope(report):
    env = ET.Element("ENVELOPE")
    _sub(_sub(env, "HEADER"), "TALLYREQUEST", "Import Data")
    imp = _sub(_sub(env, "BODY"), "IMPORTDATA")
    _sub(_sub(imp, "REQUESTDESC"), "REPORTNAME", report)
    return env, _sub(imp, "REQUESTDATA")


def _message(data):
    return _sub(data, "TALLYMESSAGE", **{"xmlns:UDF": "TallyUDF"})


def _to_text(env):
    ET.indent(env, space=" ")
    # ASCII with character references: safe whichever encoding Tally assumes (see the docstring).
    return ET.tostring(env, encoding="unicode").encode("ascii", "xmlcharrefreplace").decode("ascii") + "\n"


def _ledger_entries(v, b, owner_gstin, party):
    for i, (ledger, amount) in enumerate(voucher_lines(b, owner_gstin, party)):
        e = _sub(v, "ALLLEDGERENTRIES.LIST")
        _sub(e, "LEDGERNAME", ledger)
        _sub(e, "ISDEEMEDPOSITIVE", "Yes" if amount < 0 else "No")
        _sub(e, "ISPARTYLEDGER", "Yes" if i == 0 else "No")
        _sub(e, "AMOUNT", _amt(amount))
        if i == 0:  # the party line carries the bill reference for bill-wise outstanding
            ba = _sub(e, "BILLALLOCATIONS.LIST")
            _sub(ba, "NAME", b["invoice"])
            _sub(ba, "BILLTYPE", "New Ref")
            _sub(ba, "AMOUNT", _amt(amount))


def _voucher(data, b, owner, party):
    vtype = "Sales" if b["direction"] == "sale" else "Purchase"
    when = b["date"].replace("-", "")
    v = _sub(_message(data), "VOUCHER", VCHTYPE=vtype, ACTION="Create", OBJVIEW="Accounting Voucher View")
    _sub(v, "DATE", when)
    _sub(v, "EFFECTIVEDATE", when)
    _sub(v, "VOUCHERTYPENAME", vtype)
    _sub(v, "VOUCHERNUMBER", b["invoice"])
    _sub(v, "REFERENCE", b["invoice"])
    _sub(v, "REFERENCEDATE", when)
    _sub(v, "PARTYLEDGERNAME", party)
    _sub(v, "PARTYNAME", party)
    if b["party_gstin"]:
        _sub(v, "PARTYGSTIN", b["party_gstin"])
    if state_of(b["party_gstin"]):
        _sub(v, "STATENAME", state_of(b["party_gstin"]))
    # Place of supply: where the goods land. Ours for a purchase, the customer's for a sale.
    pos = state_of(b["party_gstin"] if b["direction"] == "sale" else owner["gstin"])
    if pos:
        _sub(v, "PLACEOFSUPPLY", pos)
    _sub(v, "NARRATION", f"From Billbo, bill #{b['id']}" + (" (still waiting for review)"
                                                             if b["status"] == "needs_review" else ""))
    _sub(v, "PERSISTEDVIEW", "Accounting Voucher View")
    _sub(v, "ISINVOICE", "No")
    _ledger_entries(v, b, owner["gstin"], party)


def vouchers(owner, period=None, include_review=False):
    """(xml_text, summary) for Gateway of Tally > Import > Transactions."""
    bills, left = pick_bills(owner["id"], period, include_review)
    names = party_names(bills)
    env, data = _envelope("Vouchers")
    for b in bills:
        _voucher(data, b, owner, names[b["party_gstin"] or ""])
    summary = {"vouchers": len(bills), "purchases": sum(b["direction"] == "purchase" for b in bills),
               "sales": sum(b["direction"] == "sale" for b in bills), "left_out": left}
    return _to_text(env), summary


def masters(owner, period=None, include_review=False):
    """(xml_text, summary) for Gateway of Tally > Import > Masters: the ledgers the vouchers use."""
    bills, left = pick_bills(owner["id"], period, include_review)
    names = party_names(bills)
    sells_to = {b["party_gstin"] or "" for b in bills if b["direction"] == "sale"}
    env, data = _envelope("All Masters")

    def ledger(name, parent):
        el = _sub(_message(data), "LEDGER", NAME=name, ACTION="Create")
        _sub(_sub(el, "NAME.LIST", TYPE="String"), "NAME", name)
        _sub(el, "PARENT", parent)
        return el

    for gstin, name in sorted(names.items(), key=lambda x: x[1].lower()):
        el = ledger(name, CUSTOMER_GROUP if gstin in sells_to else SUPPLIER_GROUP)
        _sub(el, "ISBILLWISEON", "Yes")
        _sub(el, "COUNTRYNAME", "India")
        if gstin:
            _sub(el, "GSTREGISTRATIONTYPE", "Regular")
            _sub(el, "PARTYGSTIN", gstin)
            _sub(el, "LEDSTATENAME", state_of(gstin))
    ledger(LEDGERS["purchase"], "Purchase Accounts")
    ledger(LEDGERS["sale"], "Sales Accounts")
    for side in ("input", "output"):
        for head, duty in (("cgst", "Central Tax"), ("sgst", "State Tax"), ("igst", "Integrated Tax")):
            el = ledger(LEDGERS[f"{side}_{head}"], "Duties & Taxes")
            _sub(el, "TAXTYPE", "GST")
            _sub(el, "GSTDUTYHEAD", duty)
    return _to_text(env), {"parties": len(names), "ledgers": len(names) + 8, "left_out": left}
