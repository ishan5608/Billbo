"""Tests of the Lyzr agent workflow with a fake Lyzr (no network, no credits). Run from the prototype folder:
    python -m unittest discover -s tests"""
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

os.environ.setdefault("BILLBO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from billbo import db, lyzr  # noqa: E402
from billbo.agents import intake, itc_guard, notice as notice_agent, orchestrator as orch, returns  # noqa: E402

RAMESH, FATHIMA = 1, 2


def texts(replies):
    return " | ".join(r["text"] for r in replies)


class FakeLyzr:
    """Stands in for Lyzr: each agent is a function from the message to the answer text."""

    def __init__(self):
        self.handlers, self.calls, self.bodies = {}, [], []
        self.ids = {a["id"]: k for k, a in lyzr.config()["agents"].items()}

    def __call__(self, url, headers, body):
        assert url.endswith("/v3/inference/chat/") and headers["x-api-key"] == "test-key"
        agent = self.ids[body["agent_id"]]
        self.calls.append((agent, body["message"]))
        self.bodies.append(body)
        h = self.handlers.get(agent)
        if h is None:
            raise urllib.error.URLError("agent not faked")
        out = h(body["message"])
        return {"response": out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)}

    def agents_called(self):
        return [a for a, _ in self.calls]


def route(intent, **entities):
    e = {"amount": None, "buyer": None, "buyer_state": None, "vehicle": None, "language": None}
    e.update(entities)
    return lambda m: {"intent": intent, "confidence": 0.95, "entities": e, "reply_language": "en"}


KAVERI = {"direction": "purchase", "party": "Kaveri Tools", "party_gstin": "29KLMNO9876P1Z3", "invoice": "KT-20",
          "date": "2026-12-02", "taxable": 10000, "cgst": 900, "sgst": 900, "igst": None, "total": None,
          "hsn": [], "items": [], "confidence": 0.9, "unclear": [], "ask_back": None}
HINGLISH_BILL = ("bhaiya aaj Kaveri Tools se maal liya, invoice KT-20, GST number 29KLMNO9876P1Z3, "
                 "taxable das hazaar, CGST nau sau, SGST nau sau")


class LyzrWorkflowTests(unittest.TestCase):
    def setUp(self):
        self._env = {k: os.environ.get(k) for k in ("BILLBO_AI", "LYZR_API_KEY")}
        os.environ["BILLBO_AI"], os.environ["LYZR_API_KEY"] = "on", "test-key"
        self._env_file, lyzr.ENV_FILE = lyzr.ENV_FILE, Path(tempfile.mkdtemp()) / "none.env"  # never the real .env
        self.fake, lyzr._transport = FakeLyzr(), None
        lyzr._transport = self.fake
        self._sleep = lyzr.time.sleep
        lyzr.time.sleep = lambda s: None
        db.reset()
        orch._WRITTEN.clear()

    def tearDown(self):
        __import__("billbo.agents.advisor").agents.advisor.wait_early()  # no early answer outlives its test
        lyzr.ENV_FILE = self._env_file
        lyzr._transport, lyzr.time.sleep = lyzr._http_post, self._sleep
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_hinglish_voice_bill_is_read_by_lyzr_and_checked_by_rules(self):
        self.fake.handlers.update(router=route("bill_text"), intake=lambda m: KAVERI)
        out = texts(orch.handle(RAMESH, "voice", HINGLISH_BILL))
        self.assertIn("Saved. Kaveri Tools, ₹11,800", out)
        b = db.one("SELECT * FROM bills WHERE invoice='KT-20'")
        self.assertEqual((b["gst"], b["status"]), (1800, "posted"))  # 900 + 900 added up in code, not by AI
        self.assertTrue(self.fake.calls[1][1].startswith("Today is "))

    def test_ai_bill_with_impossible_rate_goes_to_accountant(self):
        bad = dict(KAVERI, cgst=1000, sgst=1000)  # 20% is not a GST rate
        self.fake.handlers.update(router=route("bill_text"), intake=lambda m: bad)
        out = texts(orch.handle(RAMESH, "text", HINGLISH_BILL))
        self.assertIn("not a known GST rate", out)
        self.assertEqual(db.one("SELECT status FROM bills WHERE invoice='KT-20'")["status"], "needs_review")

    def test_unclear_amount_is_asked_and_a_hindi_yes_is_understood(self):
        unsure = dict(KAVERI, confidence=0.6, unclear=["cgst"], ask_back="Is the CGST ₹900?")
        self.fake.handlers.update(router=route("bill_text"), intake=lambda m: unsure)
        out = texts(orch.handle(RAMESH, "text", HINGLISH_BILL))
        # Billbo asks about the GST total in its own words: a number typed back replaces the total,
        # so the agent's question about one tax line must not be used here.
        self.assertIn("I read the GST amount on KT-20 from Kaveri Tools as ₹1,800", out)
        self.assertIsNone(db.one("SELECT * FROM bills WHERE invoice='KT-20'"))
        self.fake.handlers["router"] = route("confirm_yes")
        out = texts(orch.handle(RAMESH, "text", "haan bhai sahi hai"))
        self.assertIn("Saved. Kaveri Tools", out)
        self.assertEqual(self.fake.calls[-1][0], "router")
        self.assertTrue(self.fake.calls[-1][1].startswith("PENDING: yes, or the corrected amount"))

    def test_unreadable_gstin_never_counts_without_the_accountant(self):
        self.fake.handlers.update(router=route("bill_text"), intake=lambda m: dict(KAVERI, unclear=["party_gstin"]))
        orch.handle(RAMESH, "text", HINGLISH_BILL)
        self.assertEqual(db.one("SELECT status FROM bills WHERE invoice='KT-20'")["status"], "needs_review")

    def test_kannada_dispatch_to_another_state_prepares_an_eway_draft(self):
        self.fake.handlers["router"] = route("dispatch", amount=200000, buyer="Ram Traders", buyer_state="other")
        out = texts(orch.handle(RAMESH, "voice", "ನಾಳೆ ರಾಮ್ ಟ್ರೇಡರ್ಸ್ ಗೆ ಎರಡು ಲಕ್ಷದ ಮಾಲು ಹೋಗುತ್ತಿದೆ, ಅವರು ಗೋವಾದಲ್ಲಿದ್ದಾರೆ"))
        self.assertIn("needs an e-way bill", out)
        d = json.loads(db.one("SELECT payload FROM drafts WHERE kind='eway'")["payload"])
        self.assertEqual((d["value"], d["route"], d["buyer"]), (200000, "inter", "Ram Traders"))

    def test_the_chat_can_show_what_the_agents_are_doing(self):
        seen = []
        def router(m):
            seen.append(lyzr.activity(RAMESH))
            return route("due")(m)
        self.fake.handlers["router"] = router
        orch.handle(RAMESH, "text", "yaavaga kodbeku")
        self.assertEqual(seen, ["Reading your message…"])
        self.assertEqual(lyzr.activity(RAMESH), "")  # nothing shown once the answer is in
        self.assertEqual(lyzr.activity(FATHIMA), "")

    def test_reply_writer_is_used_only_if_every_number_survives(self):
        db.run("UPDATE owners SET lang='kn' WHERE id=?", (RAMESH,))
        self.fake.handlers["router"] = route("due")
        self.fake.handlers["writer"] = lambda m: "ಕನ್ನಡ: " + m.split("MESSAGE:\n", 1)[1]
        r = orch.handle(RAMESH, "text", "yaavaga kodbeku")
        self.assertTrue(r[0]["text"].startswith("ಕನ್ನಡ:"))
        self.assertTrue(r[0]["agent"].endswith("Lyzr"))
        writes = self.fake.agents_called().count("writer")
        r = orch.handle(RAMESH, "text", "yaavaga kodbeku")  # the same reply again: no second Reply Writer call
        self.assertTrue(r[0]["text"].startswith("ಕನ್ನಡ:"))
        self.assertEqual(self.fake.agents_called().count("writer"), writes)
        orch._WRITTEN.clear()
        self.fake.handlers["writer"] = lambda m: "ಕನ್ನಡ: ₹999 ಮಾತ್ರ"  # changed numbers
        r = orch.handle(RAMESH, "text", "yaavaga kodbeku")
        self.assertTrue(r[0]["text"].startswith("Due dates this month"))
        self.assertTrue(db.one("SELECT * FROM audit WHERE action LIKE 'translation rejected%'"))

    def test_lyzr_down_falls_back_to_rules(self):
        out = texts(orch.handle(RAMESH, "voice", "74,500 rupees order going to Pune Polymers tomorrow"))
        self.assertIn("needs an e-way bill", out)
        self.assertTrue(db.one("SELECT * FROM audit WHERE action='Lyzr unavailable, used rules'"))

    def test_notice_text_keeps_the_deadline_even_on_free_plan(self):
        notice = {"is_gst_notice": True, "form": "GST ASMT-10", "title": "Scrutiny notice", "period": "Apr-Jun 2026",
                  "reference": "ZD29", "issue_date": "2026-11-25", "reply_by": "2026-12-10", "amount_demanded": None,
                  "plain_meaning": "Credit claimed is ₹18,450 more than suppliers reported.",
                  "what_to_do": "Show your accountant today.", "papers_needed": ["GSTR-2B"], "urgency": "medium",
                  "confidence": 0.95}
        self.fake.handlers["notice"] = lambda m: notice
        text = intake.samples()["notices"][-1]["text"]
        out = texts(orch.handle(FATHIMA, "notice", text, "n3"))
        self.assertIn("form ASMT-10", out)
        self.assertIn("due by 10 Dec 2026", out)
        self.assertNotIn("What it means", out)  # Plus feature
        out = texts(orch.handle(RAMESH, "notice", text, "n3"))
        self.assertIn("₹18,450 more", out)
        self.assertIn("- GSTR-2B\n", out)  # from this notice
        self.assertIn("- Sales register", out)  # from the reviewed rule card
        self.assertEqual(db.one("SELECT COUNT(*) n FROM drafts WHERE kind='notice_pack'")["n"], 2)
        pack = json.loads(db.rows("SELECT payload FROM drafts WHERE kind='notice_pack' ORDER BY id")[-1]["payload"])
        self.assertEqual(pack["papers"][0], "GSTR-2B")

    def test_unreadable_notice_still_reaches_the_accountant(self):
        out = texts(orch.handle(RAMESH, "notice", "blurry text of some notice", "n3"))
        self.assertIn("sent it to your accountant", out)
        self.assertEqual(db.one("SELECT status FROM drafts WHERE kind='notice_pack'")["status"], "sent_to_accountant")

    def test_supplier_reminder_from_lyzr_must_not_invent_numbers(self):
        self.fake.handlers["reminder"] = lambda m: "Please fix MP-2231 (₹6,120) and pay ₹500 fine"
        orch.handle(RAMESH, "bill", sample_id="b2")
        out = texts(orch.handle(RAMESH, "text", "yes"))
        self.assertIn("not showing correctly in our GSTR-2B", out)  # template, because ₹500 was invented
        self.fake.handlers["reminder"] = lambda m: "Namaskara Mahadev Plastics, please report MP-2231 (₹6,120)."
        issues = itc_guard.supplier_issues(RAMESH, "29PQRSX5678K1Z2")
        self.assertIn("Namaskara Mahadev", itc_guard.reminder_ai(orch.owner_row(RAMESH), issues))

    def test_returns_explainer_uses_only_rule_engine_numbers(self):
        for s in ("b1", "s1"):
            orch.handle(RAMESH, "bill", sample_id=s)
        payable = returns.summary(RAMESH)["net_payable"]
        self.fake.handlers["returns"] = lambda m: f"You pay ₹{payable:,}. Your accountant files. Billbo does not."
        self.assertIn("You pay", returns.explain_ai(RAMESH))
        self.fake.handlers["returns"] = lambda m: "You pay ₹1,23,456."
        self.assertIsNone(returns.explain_ai(RAMESH))

    def test_one_word_commands_skip_the_router(self):
        for word in ("credit", "due", "summary", "suppliers"):
            orch.handle(RAMESH, "text", word)
        self.assertNotIn("router", self.fake.agents_called())
        self.assertEqual(set(self.fake.agents_called()), {"returns"})  # only 'summary' uses an agent

    def test_ai_off_switch(self):
        os.environ["BILLBO_AI"] = "off"
        self.assertFalse(lyzr.enabled())
        orch.handle(RAMESH, "text", "due")
        self.assertEqual(self.fake.calls, [])


class CheckTests(unittest.TestCase):
    def test_notice_papers_merge_without_repeats_or_invented_numbers(self):
        card = ["GSTR-1 and GSTR-3B for the period", "Sales register", "Bank statement for the period"]
        from_notice = ["Purchase bills for April 2026 - June 2026", "GSTR-3B for the period", "sales register",
                       "Bank statement for 2019"]
        text = "FORM GST ASMT-10. Tax Period: April 2026 - June 2026. GSTR-3B exceeds GSTR-2B by Rs. 18,450"
        self.assertEqual(notice_agent.merge_papers(card, from_notice, text),
                         ["Purchase bills for April 2026 - June 2026", "GSTR-1 and GSTR-3B for the period",
                          "sales register", "Bank statement for the period"])
        self.assertEqual(notice_agent.merge_papers(card, None, text), card)
        merged = notice_agent.merge_papers(["Sales register for the period", "E-way bills, if any"],
                                           ["E-way bills generated in the period", "Purchase register"], text)
        self.assertEqual(sum("way" in p.lower() for p in merged), 1, merged)  # one e-way line, not two
        self.assertIn("Sales register for the period", merged)
        self.assertIn("Purchase register", merged)
        self.assertLessEqual(len(notice_agent.merge_papers(card, [f"Paper {c}" for c in "abcdefghij"], text)), 8)

    def test_parse_json(self):
        self.assertEqual(lyzr.parse_json('Sure! ```json\n{"a": "x}", "b": {"c": 1}}\n```'), {"a": "x}", "b": {"c": 1}})
        with self.assertRaises(lyzr.LyzrError):
            lyzr.parse_json("no json here")

    def test_numbers(self):
        self.assertEqual(lyzr.numbers("₹1,20,000.00 by 20 Dec, GSTR-3B"), {"120000", "20"})
        self.assertEqual(lyzr.numbers("೧೮೦೦"), {"1800"})
        self.assertTrue(lyzr.same_numbers("₹2,00,000 above ₹50,000", "ಮಿತಿ ₹50,000 ಕ್ಕಿಂತ ₹2,00,000"))
        self.assertFalse(lyzr.no_new_numbers("₹100", "₹100 and ₹300"))

    def test_lyzr_code_never_files(self):
        self.assertNotIn("INSERT INTO filings", (Path(lyzr.__file__)).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
