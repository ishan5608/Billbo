"""The accountant's review desk: bulk accept and reject with undo, and the "needs attention first" client
order. Through the real HTTP server, like test_workspace."""
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

os.environ.setdefault("BILLBO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from billbo import db, lyzr, review, server  # noqa: E402
from billbo.agents import returns  # noqa: E402

RAMESH, ANIL, LAKSHMI = 1, 4, 5
SURESH, MEERA = 1, 2


class ReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.url = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def setUp(self):
        self._ai = os.environ.get("BILLBO_AI")
        os.environ["BILLBO_AI"] = "off"
        self._env_file, lyzr.ENV_FILE = lyzr.ENV_FILE, Path(tempfile.mkdtemp()) / "none.env"
        db.reset()
        db.run("DELETE FROM sessions")

    def tearDown(self):
        __import__("billbo.agents.advisor").agents.advisor.wait_early()  # no early answer outlives its test
        lyzr.ENV_FILE = self._env_file
        if self._ai is None:
            os.environ.pop("BILLBO_AI", None)
        else:
            os.environ["BILLBO_AI"] = self._ai

    def call(self, path, body=None, cookie=None):
        req = urllib.request.Request(self.url + path, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json", **({"Cookie": cookie} if cookie else {})},
                                     method="POST" if body is not None else "GET")
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def login(self, role, uid):
        req = urllib.request.Request(self.url + "/api/v2/signin", data=json.dumps({"role": role, "id": uid}).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.headers["Set-Cookie"].split(";")[0]

    def flagged(self, owner_id, n):
        """n bills the accountant must review (GST of 12.34% is not a GST rate)."""
        c = self.login("owner", owner_id)
        out = []
        for i in range(n):
            code, b = self.call("/api/v2/bills", {"direction": "purchase", "party": "Kaveri Tools", "party_gstin": "29KLMNO9876P1Z3",
                                                  "invoice": f"KT-{owner_id}-{i}", "taxable": 10000, "gst": 1234}, cookie=c)
            self.assertEqual((code, b["status"]), (200, "needs_review"))
            out.append(b["id"])
        return out

    def status(self, bid):
        return db.one("SELECT status FROM bills WHERE id=?", (bid,))["status"]

    # ---------- bulk review ----------

    def test_bulk_accept_checks_each_bill_and_can_be_undone(self):
        meera = self.login("accountant", MEERA)
        mine = self.flagged(ANIL, 2) + self.flagged(LAKSHMI, 1)
        posted = db.one("SELECT id FROM bills WHERE owner_id=? AND status='posted'", (ANIL,))["id"]
        theirs = self.flagged(RAMESH, 1)[0]  # Ramesh is Suresh's client, not Meera's
        self.assertEqual(returns.summary(ANIL)["bills_waiting_review"], 2)
        code, r = self.call("/api/v2/review/bulk", {"ids": mine + [mine[0], posted, theirs, 99999], "action": "approve"}, cookie=meera)
        self.assertEqual((code, r["done"], r["failed"]), (200, 3, 3))  # the repeated id counts once
        by = {x["id"]: x for x in r["results"]}
        self.assertTrue(all(by[i]["ok"] and by[i]["status"] == "posted" for i in mine))
        self.assertIn("review", by[posted]["error"])
        self.assertFalse(by[theirs]["ok"])
        self.assertFalse(by[99999]["ok"])
        self.assertEqual(self.status(theirs), "needs_review")  # untouched
        self.assertEqual(returns.summary(ANIL)["bills_waiting_review"], 0)  # accepted bills now count
        self.assertTrue(db.one("SELECT 1 FROM audit WHERE owner_id=? AND action='bulk review: 2 bills accepted'", (ANIL,)))
        self.assertEqual(db.one("SELECT COUNT(*) n FROM audit WHERE owner_id=? AND action='bill reviewed and accepted'",
                                (ANIL,))["n"], 2)  # the single-bill path wrote its own line for each
        # undo puts them back in review with their problems
        self.assertEqual(self.call("/api/v2/review/undo", {"undo": "wrong"}, cookie=meera)[0], 400)
        code, u = self.call("/api/v2/review/undo", {"undo": r["undo"]}, cookie=meera)
        self.assertEqual((code, sorted(u["restored"])), (200, sorted(mine)))
        self.assertEqual({self.status(i) for i in mine}, {"needs_review"})
        self.assertIn("12.3%", db.one("SELECT problems FROM bills WHERE id=?", (mine[0],))["problems"])
        self.assertEqual(self.call("/api/v2/review/undo", {"undo": r["undo"]}, cookie=meera)[0], 400)  # only once

    def test_bulk_reject_needs_a_reason_and_undo_skips_bills_changed_since(self):
        meera = self.login("accountant", MEERA)
        ids = self.flagged(ANIL, 2)
        code, r = self.call("/api/v2/review/bulk", {"ids": ids, "action": "reject"}, cookie=meera)
        self.assertEqual(code, 400)
        self.assertIn("why", r["error"])
        code, r = self.call("/api/v2/review/bulk", {"ids": ids, "action": "reject", "reason": "Duplicate photos"}, cookie=meera)
        self.assertEqual((code, r["done"]), (200, 2))
        self.assertEqual({self.status(i) for i in ids}, {"void"})
        self.assertTrue(db.one("SELECT 1 FROM audit WHERE owner_id=? AND action='bill removed' AND detail LIKE ?",
                               (ANIL, "%rejected in review: Duplicate photos%")))
        # a removed bill cannot come back through the single accept button either
        self.assertEqual(self.call(f"/api/v2/review/{ids[0]}", {}, cookie=meera)[0], 400)
        # someone corrects one bill after the bulk action: undo leaves that one alone
        db.run("UPDATE bills SET edited_ts=? WHERE id=?", (db.now() + 1, ids[1]))
        code, u = self.call("/api/v2/review/undo", {"undo": r["undo"]}, cookie=meera)
        self.assertEqual((u["restored"], u["skipped"]), ([ids[0]], [ids[1]]))

    def test_bulk_review_is_only_for_the_accountant(self):
        ids = self.flagged(ANIL, 1)
        self.assertEqual(self.call("/api/v2/review/bulk", {"ids": ids, "action": "approve"}, cookie=self.login("owner", ANIL))[0], 404)
        suresh = self.login("accountant", SURESH)
        code, r = self.call("/api/v2/review/bulk", {"ids": ids, "action": "approve"}, cookie=suresh)
        self.assertEqual((code, r["done"]), (200, 0))
        self.assertEqual(self.status(ids[0]), "needs_review")
        for bad in ({"ids": [], "action": "approve"}, {"ids": ids, "action": "file"}, {"ids": ["x"], "action": "approve"},
                    {"ids": list(range(1, 300)), "action": "approve"}):
            self.assertEqual(self.call("/api/v2/review/bulk", bad, cookie=suresh)[0], 400, bad)

    # ---------- needs attention first ----------

    def test_clients_come_needs_attention_first_with_reasons(self):
        meera = self.login("accountant", MEERA)
        self.flagged(ANIL, 3)
        db.run("INSERT INTO drafts(owner_id,kind,payload,status,ts) VALUES(?,?,?,?,?)",
               (ANIL, "notice_pack", json.dumps({"form": "ASMT-10"}), "sent_to_accountant", db.now()))
        db.run("INSERT INTO drafts(owner_id,kind,payload,status,ts) VALUES(?,?,?,?,?)",
               (ANIL, "question", json.dumps({"question": "Can I claim this?"}), "sent_to_accountant", db.now()))
        code, f = self.call("/api/v2/firm", cookie=meera)
        self.assertEqual(code, 200)
        scores = [c["attention"] for c in f["clients"]]
        self.assertEqual(scores, sorted(scores, reverse=True))
        top = f["clients"][0]
        self.assertEqual(top["id"], ANIL)
        texts = [w["text"] for w in top["why"]]
        self.assertIn("notice", texts)
        self.assertIn("1 question for you", texts)
        self.assertIn("3 to review", texts)
        self.assertEqual(top["questions"], 1)

    def test_attention_score_terms(self):
        base = {"notices": 0, "questions": 0, "review": 0, "at_risk": 0, "drafts": 0, "bills": 4, "ready": True}
        self.assertEqual(review.attention(base), (0, []))
        s, why = review.attention(dict(base, at_risk=18400))
        self.assertEqual((s, why[0]["text"]), (23, "₹18,400 at risk"))
        soon = {"id": "DUE-GSTR3B", "days_left": 2}
        self.assertEqual(review.attention(base, soon)[0], 0)  # nothing open: a deadline alone is no work
        s, why = review.attention(dict(base, review=1), soon)
        self.assertEqual((s, why[-1]["text"]), (10 + 30, "GSTR-3B due in 2 days"))
        # a filed return no longer counts as the next deadline
        dl = [{"id": "DUE-GSTR1", "days_left": 1}, {"id": "DUE-GSTR3B", "days_left": 9}, {"id": "GEN-GSTR2B", "days_left": 0}]
        self.assertEqual(review.next_deadline(ANIL, dl)["id"], "DUE-GSTR1")
        db.run("INSERT INTO filings(owner_id,period,return_type,filed_by,ts) VALUES(?,?,?,?,?)",
               (ANIL, db.meta("period", ""), "GSTR-1", "Meera", db.now()))
        self.assertEqual(review.next_deadline(ANIL, dl)["id"], "DUE-GSTR3B")


if __name__ == "__main__":
    unittest.main()
