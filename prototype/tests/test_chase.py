"""Chasing a supplier in one tap: the draft, the owner's Send, the supplier's WhatsApp, never twice.
Fake WhatsApp (Meta) and fake Lyzr: no network. Run from the prototype folder:
    python -m unittest discover -s tests"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("BILLBO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from billbo import db, lyzr, webapi, whatsapp, workspace  # noqa: E402
from billbo.agents import chase, itc_guard, orchestrator as orch  # noqa: E402
from test_channels import FakeMeta  # noqa: E402
from test_lyzr import FakeLyzr, route  # noqa: E402

RAMESH, FATHIMA = 1, 2
MAHADEV = "29PQRSX5678K1Z2"  # the supplier on sample bill b2 (MP-2231, GST 6,120), not in GSTR-2B
SUPPLIER_PHONE = "919845012345"
WA_ON = {"WHATSAPP_TOKEN": "test-token", "WHATSAPP_PHONE_NUMBER_ID": "PNID", "WHATSAPP_VERIFY_TOKEN": "v",
         "WHATSAPP_APP_SECRET": "s", "WHATSAPP_NUMBERS": f"919800000001={RAMESH}"}
OTHER_WA = ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "D360_API_KEY")  # only the Meta fake in these tests


def texts(replies):
    return " | ".join(r["text"] for r in replies)


def tap(owner_id, replies, label_start):
    """Tap the button whose label starts with label_start: its reply goes in as if typed."""
    b = next(b for r in replies for b in r.get("buttons", []) if b["label"].startswith(label_start))
    return orch.handle(owner_id, "text", b["reply"])


class Base(unittest.TestCase):
    def setUp(self):
        keys = list(WA_ON) + list(OTHER_WA) + ["BILLBO_AI", "LYZR_API_KEY"]
        self._env = {k: os.environ.get(k) for k in keys}
        for k in keys:
            os.environ.pop(k, None)
        os.environ["BILLBO_AI"] = "off"
        self._env_file, lyzr.ENV_FILE = lyzr.ENV_FILE, Path(tempfile.mkdtemp()) / "none.env"  # never the real .env
        self.meta = whatsapp._transport = FakeMeta()
        db.reset()
        orch.handle(RAMESH, "bill", sample_id="b2")  # Mahadev Plastics: 6,120 of credit at risk

    def tearDown(self):
        __import__("billbo.agents.advisor").agents.advisor.wait_early()  # no early answer outlives its test
        lyzr.ENV_FILE = self._env_file
        whatsapp._transport = whatsapp._http
        lyzr._transport = lyzr._http_post
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def wa_on(self):
        os.environ.update(WA_ON)

    def drafts(self):
        return [dict(d, payload=json.loads(d["payload"])) for d in
                db.rows("SELECT * FROM drafts WHERE kind='supplier_reminder' ORDER BY id")]

    def sent_to_supplier(self):
        return [t for to, t in self.meta.sent if to == SUPPLIER_PHONE]

    def offer(self):
        return orch.handle(RAMESH, "text", "chase mahadev")


class ChaseTests(Base):
    # ---------- the offer ----------

    def test_credit_risk_question_and_credit_status_carry_chase_buttons(self):
        ask = db.one("SELECT * FROM messages WHERE text LIKE '%Shall I draft a reminder%' ORDER BY id DESC")
        self.assertIn({"label": "Yes, draft it", "reply": f"chase {MAHADEV}"}, json.loads(ask["buttons"]))
        out = orch.handle(RAMESH, "text", "credit")
        self.assertIn({"label": "Chase Mahadev Plastics", "reply": f"chase {MAHADEV}"}, out[0]["buttons"])
        out = tap(RAMESH, out, "Chase Mahadev")
        self.assertIn("I will send it only when you tap Send", texts(out))
        self.assertEqual(db.get_pending(RAMESH)["type"], "reminder_send")  # the old question is answered

    def test_draft_has_code_facts_three_buttons_and_nothing_is_sent(self):
        self.wa_on()
        out = self.offer()
        draft = out[-1]
        for fact in ("MP-2231", "₹6,120", "29RAMES1234R1Z8", "Mahadev Plastics"):
            self.assertIn(fact, draft["text"])
        d = self.drafts()[0]
        self.assertEqual(d["status"], "drafted")
        self.assertEqual([b["reply"] for b in draft["buttons"]],
                         [f"send reminder {d['id']}", f"edit reminder {d['id']}", f"skip reminder {d['id']}"])
        self.assertEqual(draft["buttons"][0]["label"], "Send to Mahadev Plastics")
        self.assertTrue(all(len(b["reply"]) <= 60 for b in draft["buttons"]))
        self.assertEqual(self.meta.sent, [])
        self.offer()  # asking again reuses the open draft, it does not pile up copies
        self.assertEqual(len(self.drafts()), 1)

    def test_typed_chase_lists_suppliers_and_free_plan_is_upsold(self):
        out = orch.handle(RAMESH, "text", "chase")
        self.assertIn("Mahadev Plastics: MP-2231 (₹6,120)", texts(out))
        self.assertEqual(out[0]["buttons"][0]["reply"], f"chase {MAHADEV}")
        self.assertIn("Billbo Plus", texts(orch.handle(FATHIMA, "text", "chase")))
        self.assertIn("I do not see credit at risk", texts(orch.handle(RAMESH, "text", "chase sri lakshmi")))

    # ---------- sending ----------

    def test_send_asks_for_the_phone_saves_it_and_sends_once(self):
        self.wa_on()
        out = tap(RAMESH, self.offer(), "Send to")
        self.assertIn("What is Mahadev Plastics's WhatsApp number?", texts(out))
        self.assertEqual(db.get_pending(RAMESH)["type"], "supplier_phone")
        self.assertEqual(self.meta.sent, [])
        out = orch.handle(RAMESH, "text", "98450 12345")
        self.assertIn("Sent to Mahadev Plastics on WhatsApp (+919845012345)", texts(out))
        party = db.one("SELECT * FROM parties WHERE owner_id=? AND gstin=?", (RAMESH, MAHADEV))
        self.assertEqual(party["phone"], "+919845012345")
        [body] = self.sent_to_supplier()
        self.assertTrue(body.startswith("Message from Ramesh Plastics Trading (sent through Billbo)"))
        self.assertIn("MP-2231", body)
        d = self.drafts()[0]
        self.assertEqual((d["status"], d["payload"]["sent_to"]), ("sent", SUPPLIER_PHONE))
        self.assertIsNotNone(db.one("SELECT 1 FROM audit WHERE action='supplier reminder sent on WhatsApp'"))
        self.assertIsNone(db.get_pending(RAMESH))
        # A second tap on the same Send button: not sent again.
        out = orch.handle(RAMESH, "text", f"send reminder {d['id']}")
        self.assertIn("I do not send the same reminder twice", texts(out))
        self.assertEqual(len(self.sent_to_supplier()), 1)

    def test_typed_yes_sends_and_not_now_does_not(self):
        self.wa_on()
        chase.save_phone(RAMESH, MAHADEV, "Mahadev Plastics", SUPPLIER_PHONE)
        self.offer()
        orch.handle(RAMESH, "text", "not now")
        self.assertEqual(self.drafts()[0]["status"], "dismissed")
        self.assertEqual(self.meta.sent, [])
        self.offer()  # a fresh draft after "not now"
        self.assertIn("Sent to Mahadev Plastics", texts(orch.handle(RAMESH, "text", "yes")))
        self.assertEqual(len(self.sent_to_supplier()), 1)

    def test_whatsapp_off_is_honest_and_offers_the_text(self):
        chase.save_phone(RAMESH, MAHADEV, "Mahadev Plastics", SUPPLIER_PHONE)
        out = tap(RAMESH, self.offer(), "Send to")
        self.assertIn("WhatsApp is not set up on this Billbo yet. Nothing was sent", texts(out))
        self.assertIn("https://wa.me/919845012345?text=Namaskara%20Mahadev", texts(out))
        self.assertEqual(self.drafts()[0]["status"], "drafted")
        self.assertEqual(self.meta.sent, [])

    def test_failed_send_keeps_the_draft_unsent(self):
        self.wa_on()
        chase.save_phone(RAMESH, MAHADEV, "Mahadev Plastics", SUPPLIER_PHONE)
        from billbo import outbox
        send, outbox._send_whatsapp = outbox._send_whatsapp, lambda n, t: False
        try:
            out = tap(RAMESH, self.offer(), "Send to")
        finally:
            outbox._send_whatsapp = send
        self.assertIn("WhatsApp did not accept the message", texts(out))
        self.assertEqual(self.drafts()[0]["status"], "drafted")

    def test_edit_shows_the_new_text_again_before_sending_it(self):
        self.wa_on()
        chase.save_phone(RAMESH, MAHADEV, "Mahadev Plastics", SUPPLIER_PHONE)
        out = tap(RAMESH, self.offer(), "Edit")
        self.assertIn("Type the reminder the way you want it", texts(out))
        out = orch.handle(RAMESH, "text", "Hello Mahadev bhai, please upload MP-2231 in your GSTR-1 this week.")
        self.assertIn("Hello Mahadev bhai", out[-1]["text"])
        self.assertEqual(self.meta.sent, [])
        tap(RAMESH, out, "Send to")
        [body] = self.sent_to_supplier()
        self.assertIn("Hello Mahadev bhai", body)

    def test_supplier_reported_since_the_draft_means_nothing_is_sent(self):
        self.wa_on()
        chase.save_phone(RAMESH, MAHADEV, "Mahadev Plastics", SUPPLIER_PHONE)
        out = self.offer()
        orch.supplier_reported(RAMESH, db.one("SELECT id FROM bills WHERE invoice='MP-2231'")["id"])
        self.assertIn("no need to send it", texts(tap(RAMESH, out, "Send to")))
        self.assertEqual(self.meta.sent, [])

    def test_clean_phone(self):
        for raw, want in (("98450 12345", "919845012345"), ("+91 98450-12345", "919845012345"),
                          ("098450 12345", "919845012345"), ("his number is 9845012345 ok", "919845012345"),
                          ("+44 7700 900123", "447700900123"), ("12345", None), ("MP-2231", None)):
            self.assertEqual(chase.clean_phone(raw), want, raw)

    # ---------- the web workspace ----------

    def test_web_chase_and_send_owner_only(self):
        self.wa_on()
        tok = workspace.sign_in("owner", RAMESH)
        code, credit, _ = webapi.route("GET", "/api/v2/credit", {}, None, tok)
        self.assertEqual(credit["chase"][0]["gstin"], MAHADEV)
        code, r, _ = webapi.route("POST", "/api/v2/chase", {}, {"gstin": MAHADEV}, tok)
        self.assertEqual((code, r["whatsapp"], r["phone"]), (200, True, ""))
        did = r["draft"]["id"]
        code, r, _ = webapi.route("POST", f"/api/v2/chase/{did}/send", {}, {"phone": "12"}, tok)
        self.assertEqual(code, 400)
        code, r, _ = webapi.route("POST", f"/api/v2/chase/{did}/send", {}, {"phone": "98450 12345"}, tok)
        self.assertEqual(r["status"], "sent")
        self.assertEqual(len(self.sent_to_supplier()), 1)
        code, r, _ = webapi.route("POST", f"/api/v2/chase/{did}/send", {}, {}, tok)
        self.assertEqual(r["status"], "already_sent")
        self.assertEqual(len(self.sent_to_supplier()), 1)
        # The accountant can see the credit page but cannot send a reminder for the owner.
        acc = workspace.sign_in("accountant", orch.owner_row(RAMESH)["accountant_id"])
        code, _, _ = webapi.route("POST", "/api/v2/chase", {}, {"gstin": MAHADEV, "owner_id": RAMESH}, acc)
        self.assertEqual(code, 404)
        free = workspace.sign_in("owner", FATHIMA)
        self.assertEqual(webapi.route("POST", "/api/v2/chase", {}, {"gstin": MAHADEV}, free)[0], 403)


class ChaseWithLyzrTests(Base):
    """The Supplier Reminder agent writes it; code keeps the facts."""

    def setUp(self):
        Base.setUp(self)
        os.environ["BILLBO_AI"], os.environ["LYZR_API_KEY"] = "on", "test-key"
        self.fake = lyzr._transport = FakeLyzr()
        self._sleep, lyzr.time.sleep = lyzr.time.sleep, lambda s: None

    def tearDown(self):
        __import__("billbo.agents.advisor").agents.advisor.wait_early()  # no early answer outlives its test
        lyzr.time.sleep = self._sleep
        Base.tearDown(self)

    def issues(self):
        return itc_guard.supplier_issues(RAMESH, MAHADEV)

    def test_ai_draft_is_used_and_the_gstin_comes_from_code(self):
        self.fake.handlers["reminder"] = lambda m: "Namaskara Mahadev Plastics ji, please report MP-2231 (GST ₹6,120)."
        text = itc_guard.reminder_ai(orch.owner_row(RAMESH), self.issues())
        self.assertTrue(text.startswith("Namaskara Mahadev Plastics ji"))
        self.assertTrue(text.endswith("GSTIN 29RAMES1234R1Z8)"))
        self.assertIn("OWNER GSTIN: 29RAMES1234R1Z8", self.fake.calls[-1][1])

    def test_ai_draft_that_drops_the_amount_or_invents_one_falls_back_to_the_template(self):
        owner = orch.owner_row(RAMESH)
        self.fake.handlers["reminder"] = lambda m: "Namaskara, please report MP-2231 soon."
        self.assertIsNone(itc_guard.reminder_ai(owner, self.issues()))
        self.fake.handlers["reminder"] = lambda m: "Please report MP-2231 (₹6,120) within 7 days."
        self.assertIsNone(itc_guard.reminder_ai(owner, self.issues()))

    def test_router_never_turns_a_vague_answer_into_send(self):
        os.environ.update(WA_ON)
        chase.save_phone(RAMESH, MAHADEV, "Mahadev Plastics", SUPPLIER_PHONE)
        self.fake.handlers["reminder"] = lambda m: "Namaskara Mahadev Plastics, please report MP-2231 (₹6,120)."
        self.fake.handlers["router"] = route("confirm_yes")
        orch.handle(RAMESH, "text", "chase mahadev")
        orch.handle(RAMESH, "text", "theek hai dekhte hain")
        self.assertEqual(self.meta.sent, [])
        self.assertEqual(self.drafts()[0]["status"], "drafted")
        self.assertIn("Sent to Mahadev Plastics", texts(orch.handle(RAMESH, "text", "haan bhejo")))


if __name__ == "__main__":
    unittest.main()
