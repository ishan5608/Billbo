"""Billbom's weekly digest (billbo/digest.py): Monday 9:00 India time, once a week, figures from code only.
Fake Lyzr and a fixed clock. Run from the prototype folder: python -m unittest discover -s tests"""
import json
import os
import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_advisor import ANIL, RAMESH, FakeLyzrCase  # noqa: E402
from billbo import db, digest, mascot, scheduler, webapi, workspace  # noqa: E402
from billbo.agents import orchestrator as orch, returns  # noqa: E402
from billbo.util import inr  # noqa: E402
from test_lyzr import texts  # noqa: E402

MONDAY = datetime(2026, 12, 21, 9, 30, tzinfo=digest.IST).timestamp()  # Monday 21 Dec 2026, 9:30 in India
WEEK = 7 * 86400


def thread(oid):
    return db.rows("SELECT * FROM messages WHERE owner_id=? AND sender='billbo' AND kind='billbom' ORDER BY id", (oid,))


class DigestTests(FakeLyzrCase):
    def setUp(self):
        super().setUp()
        self.delivered = []
        self._deliver = digest.outbox.deliver
        digest.outbox.deliver = lambda oid, text, buttons=None: self.delivered.append((oid, text, buttons)) or ["telegram"]

    def tearDown(self):
        __import__("billbo.agents.advisor").agents.advisor.wait_early()  # no early answer outlives its test
        digest.outbox.deliver = self._deliver
        super().tearDown()

    def test_registered_with_the_scheduler(self):
        self.assertIn("weekly_digest", scheduler._jobs)

    def test_only_on_monday_from_nine_india_time(self):
        sunday = datetime(2026, 12, 20, 10, 0, tzinfo=digest.IST).timestamp()
        early = datetime(2026, 12, 21, 8, 59, tzinfo=digest.IST).timestamp()
        self.assertEqual(digest.job(sunday), "not Monday 9:00 yet")
        self.assertEqual(digest.job(early), "not Monday 9:00 yet")
        self.assertEqual(thread(ANIL), [])
        # 9:30 India time is 4:00 UTC: the server's own clock does not matter
        self.assertEqual(digest.week_of(MONDAY), "2026-W52")

    def test_once_a_week_for_ultra_owners_only(self):
        out = digest.job(MONDAY)  # no master handler: the AI call fails, so the code-written digest goes
        self.assertEqual(out, {"week": "2026-W52", "sent": [ANIL]})
        msgs = thread(ANIL)
        self.assertEqual(len(msgs), 1)
        m = msgs[0]
        self.assertEqual(m["agent"], "Billbom")
        self.assertIn("weekly digest", m["text"])
        self.assertIn("first weekly digest", m["text"])
        cash = returns.summary(ANIL)["net_payable"]
        self.assertIn(f"Cash to keep aside for GST: {inr(cash)}", m["text"])
        self.assertIn("Do this first:", m["text"])
        self.assertEqual([b["reply"] for b in json.loads(m["buttons"])][0], "/Billbom review")
        self.assertEqual([d[0] for d in self.delivered], [ANIL])  # pushed to the owner's phones too
        self.assertEqual(thread(RAMESH), [])  # Billbo Plus: no digest
        # later checks the same week, or after a restart (state is in the database): nothing more
        self.assertEqual(digest.job(MONDAY + 600)["sent"], [])
        self.assertEqual(digest.job(MONDAY + 12 * 3600)["sent"], [])
        self.assertEqual(digest.job(MONDAY + 3 * 86400), "not Monday 9:00 yet")
        self.assertEqual(len(thread(ANIL)), 1)
        self.assertEqual(digest.job(MONDAY + WEEK)["sent"], [ANIL])  # the next Monday

    def test_says_what_changed_since_last_week(self):
        digest.job(MONDAY)
        goa = db.one("SELECT id FROM bills WHERE owner_id=? AND invoice='GS/118'", (ANIL,))["id"]
        orch.supplier_reported(ANIL, goa)  # the supplier reported the held-back invoice
        db.run("INSERT INTO bills(owner_id,direction,party,party_gstin,invoice,date,taxable,gst,route,status,confidence,"
               "problems,ts) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
               (ANIL, "purchase", "Kaveri Tools", "29KLMNO9876P1Z3", "KT-77", "2026-11-20", 20000, 3600, "intra",
                "posted", 0.99, "[]", db.now()))
        digest.job(MONDAY + WEEK)
        text = thread(ANIL)[-1]["text"]
        self.assertIn("Since my last digest (Mon 21 Dec)", text)
        self.assertIn(f"1 new purchase bill(s): {inr(20000)} before tax, GST {inr(3600)}", text)
        self.assertIn(f"Credit newly held back: {inr(3600)} on Kaveri Tools invoice KT-77", text)
        self.assertIn("Goa Switchgear reported invoice GS/118", text)
        self.assertNotIn("first weekly digest", text)

    def test_the_ai_writes_it_from_the_facts(self):
        cash = inr(returns.summary(ANIL)["net_payable"])
        self.fake.handlers["master"] = lambda m: (f"Namaskara Anil! Keep {cash} aside for GST this week, and chase "
                                                  "Goa Switchgear first. Your accountant checks and files.\n"
                                                  "MASCOT: mood=alert; gesture=nod; say=Keep cash ready for GST")
        digest.job(MONDAY)
        m = thread(ANIL)[-1]
        self.assertTrue(m["agent"].startswith("Billbom") and m["agent"].endswith("Lyzr"))
        self.assertTrue(m["text"].startswith("Namaskara Anil!"))
        self.assertNotIn("MASCOT", m["text"])
        sent = self.fake.calls[-1][1]
        self.assertIn("MODE: digest", sent)
        self.assertIn("WEEKLY DIGEST", sent)
        self.assertIn(f"CASH TO KEEP ASIDE FOR GST (draft GST to pay for {db.meta('period')}): {cash}", sent)
        self.assertEqual(mascot.state(orch.owner_row(ANIL))["mood"], "alert")  # Billbom chose its mood with it

    def test_an_invented_figure_means_the_code_version(self):
        self.fake.handlers["master"] = lambda m: "Anil, you will save 48,213 rupees on GST this year!"
        digest.job(MONDAY)
        self.assertEqual(self.fake.agents_called().count("master"), 2)  # asked once more, then gave up
        m = thread(ANIL)[-1]
        self.assertNotIn("48,213", m["text"])
        self.assertEqual(m["agent"], "Billbom")
        self.assertIn("Cash to keep aside for GST", m["text"])

    def test_a_note_without_the_cash_figure_is_not_sent(self):
        self.fake.handlers["master"] = lambda m: "Namaskara Anil! A calm week. Your accountant checks and files."
        digest.job(MONDAY)
        self.assertNotIn("A calm week", thread(ANIL)[-1]["text"])

    def test_works_with_the_ai_off(self):
        os.environ["BILLBO_AI"] = "off"
        digest.job(MONDAY)
        self.assertEqual(self.fake.calls, [])
        self.assertIn("weekly digest", thread(ANIL)[-1]["text"])

    def test_owner_can_stop_and_start_it_by_chat(self):
        out = texts(orch.handle(ANIL, "text", "/Billbom stop digest"))
        self.assertIn("no more Monday digests", out)
        self.assertNotIn("master", self.fake.agents_called())  # a command, not a question for the AI
        self.assertEqual(digest.job(MONDAY)["sent"], [])
        self.assertIn("every Monday", texts(orch.handle(ANIL, "text", "/Billbom start the weekly digest")))
        self.assertEqual(digest.job(MONDAY)["sent"], [ANIL])

    def test_on_demand_digest_in_billboms_thread(self):
        replies = orch.handle(ANIL, "text", "/Billbom send me this week's digest")
        self.assertIn("weekly digest", texts(replies))
        self.assertEqual(replies[0]["buttons"][0]["reply"], "/Billbom review")
        self.assertEqual(thread(ANIL)[-1]["text"], replies[0]["text"])
        self.assertEqual(self.delivered, [])  # the reply goes back the way the question came
        self.assertEqual(digest.job(MONDAY)["sent"], [ANIL])  # does not use up Monday's digest
        self.assertNotIn("first weekly digest", thread(ANIL)[-1]["text"])  # compares with the one on demand
        self.assertIn("Billbo Ultra", texts(orch.handle(RAMESH, "text", "/Billbom digest")))  # Ultra only

    def test_switch_in_billboms_window(self):
        tok = workspace.sign_in("owner", ANIL)
        self.assertTrue(webapi.route("GET", "/api/v2/billbom", {}, {}, tok)[1]["digest"])
        self.assertEqual(webapi.route("POST", "/api/v2/digest", {}, {"on": False}, tok)[1], {"digest": False})
        self.assertFalse(webapi.route("GET", "/api/v2/billbom", {}, {}, tok)[1]["digest"])
        self.assertEqual(digest.job(MONDAY)["sent"], [])
        self.assertEqual(webapi.route("POST", "/api/v2/digest", {}, {"on": True}, tok)[1], {"digest": True})
        self.assertEqual(digest.job(MONDAY)["sent"], [ANIL])

    def test_a_failed_send_is_tried_again(self):
        broken, digest.send = digest.send, lambda *a, **k: 1 / 0
        try:
            self.assertEqual(digest.job(MONDAY)["sent"], [])
        finally:
            digest.send = broken
        self.assertEqual(digest.job(MONDAY + 600)["sent"], [ANIL])  # the week was given back


if __name__ == "__main__":
    unittest.main()
