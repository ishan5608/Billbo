"""The business model in code: Free for owners, Accountant plan per client, and two paid owner plans:
Billbo Plus and Billbo Ultra (Plus, and the Master Accountant agent)."""
from . import db, rules

PLANS = ("free", "plus", "ultra")
NAMES = {"free": "Free plan", "plus": "Billbo Plus", "ultra": "Billbo Ultra"}
PLUS_FEATURES = ("credit alerts", "supplier scorecard", "e-way bill drafts", "notice explanations")
ULTRA_FEATURES = ("everything in Plus", "Billbom, the Master Accountant agent: monthly review, advice on credit, cash and "
                  "notices, and answers to any GST question about your business")


def is_plus(owner):
    """Plus features: Billbo Plus, and Billbo Ultra which includes them."""
    return owner["plan"] in ("plus", "ultra")


def is_ultra(owner):
    return owner["plan"] == "ultra"


def set_plan(owner_id, plan):
    assert plan in PLANS
    db.run("UPDATE owners SET plan=? WHERE id=?", (plan, owner_id))
    db.audit(owner_id, "Plans", "plan changed", plan)


def upsell_line():
    return (f"Billbo Plus ({rules.value('PRICE-PLUS')} rupees a month, target price) adds "
            + ", ".join(PLUS_FEATURES) + ". Type 'upgrade' to switch it on in this demo (no payment).")


def ultra_line():
    return (f"Billbo Ultra ({rules.value('PRICE-ULTRA')} rupees a month, target price) adds Billbom, the Master Accountant: "
            "a monthly review of your business, advice on credit, cash and notices, and answers to any GST "
            "question. Type 'upgrade to ultra' to switch it on in this demo (no payment).")


def billing(accountant_id):
    """Monthly revenue Billbo would earn from one accountant and his clients, at target prices."""
    owners = db.rows("SELECT plan FROM owners WHERE accountant_id=?", (accountant_id,))
    clients = len(owners)
    plus = sum(1 for o in owners if o["plan"] == "plus")
    ultra = sum(1 for o in owners if o["plan"] == "ultra")
    pa, pp, pu = rules.value("PRICE-ACCOUNTANT"), rules.value("PRICE-PLUS"), rules.value("PRICE-ULTRA")
    return {"clients": clients, "plus_clients": plus, "ultra_clients": ultra, "price_accountant": pa,
            "price_plus": pp, "price_ultra": pu, "accountant_fee": clients * pa, "plus_revenue": plus * pp,
            "ultra_revenue": ultra * pu, "total": clients * pa + plus * pp + ultra * pu}
