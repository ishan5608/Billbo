"""The workspace: accounts, who may see what, typed-in bills, customers and suppliers, phone linking,
accountant messages and exports. Through the real HTTP server; Telegram and 360dialog are fakes."""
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

from billbo import db, dialog360, lyzr, server, telegram, workspace  # noqa: E402
from billbo.agents import returns  # noqa: E402

RAMESH, FATHIMA, ANIL = 1, 2, 4
SURESH, MEERA = 1, 2


class Fakes:
    def __init__(self):
        self.tg, self.wa = [], []

    def telegram(self, method, url, body=None, timeout=None):
        if url.endswith("/sendMessage"):
            self.tg.append((str(body["chat_id"]), body["text"]))
            return {"ok": True, "result": {}}
        if url.endswith("/getMe"):
            return {"ok": True, "result": {"username": "billbo_test_bot"}}
        raise AssertionError(url)

    def d360(self, method, url, headers, body=None):
        self.wa.append((body.get("to") or body.get("recipient"), body["text"]["body"]))
        return {"messages": [{"id": "x"}]}


class WorkspaceTests(unittest.TestCase):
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
        self._env = {k: os.environ.get(k) for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHATS", "BILLBO_AI",
                                                    "D360_API_KEY", "D360_WEBHOOK_SECRET", "WHATSAPP_NUMBERS")}
        os.environ.update({"TELEGRAM_BOT_TOKEN": "1:T", "TELEGRAM_CHATS": "", "BILLBO_AI": "off",
                           "D360_API_KEY": "k", "D360_WEBHOOK_SECRET": "s", "WHATSAPP_NUMBERS": ""})
        self._env_file, lyzr.ENV_FILE = lyzr.ENV_FILE, Path(tempfile.mkdtemp()) / "none.env"
        self.f = Fakes()
        telegram._transport, dialog360._transport = self.f.telegram, self.f.d360
        telegram._me.update(name=None, checked=0)
        telegram._told_unlinked.clear()
        db.reset()
        for t in ("sessions", "links", "link_codes", "wa_seen"):
            db.run(f"DELETE FROM {t}")
        dialog360._counter_table()
        db.run("DELETE FROM counters")

    def tearDown(self):
        __import__("billbo.agents.advisor").agents.advisor.wait_early()  # no early answer outlives its test
        telegram._transport, dialog360._transport = telegram._http, dialog360._http
        lyzr.ENV_FILE = self._env_file
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    # ---------- helpers ----------

    def call(self, path, body=None, cookie=None):
        req = urllib.request.Request(self.url + path, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json", **({"Cookie": cookie} if cookie else {})},
                                     method="POST" if body is not None else "GET")
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                raw, code, hdr = r.read(), r.status, r.headers
        except urllib.error.HTTPError as e:
            raw, code, hdr = e.read(), e.code, e.headers
        ctype = hdr.get("Content-Type", "")
        return code, (json.loads(raw) if "json" in ctype else raw.decode()), hdr

    def login(self, role, uid):
        code, _, hdr = self.call("/api/v2/signin", {"role": role, "id": uid})
        self.assertEqual(code, 200)
        return hdr["Set-Cookie"].split(";")[0]

    # ---------- accounts and access ----------

    def test_everyone_can_sign_in_and_sees_only_their_own(self):
        code, a, _ = self.call("/api/v2/accounts")
        self.assertEqual((len(a["owners"]), len(a["accountants"])), (7, 2))
        self.assertEqual(self.call("/api/v2/overview")[0], 403)  # not signed in
        ramesh = self.login("owner", RAMESH)
        code, d, _ = self.call("/api/v2/overview", cookie=ramesh)
        self.assertEqual((code, d["owner"]["business"]), (200, "Ramesh Plastics Trading"))
        # an owner cannot reach another business, even by asking for it
        code, d, _ = self.call(f"/api/v2/overview?owner_id={FATHIMA}", cookie=ramesh)
        self.assertEqual(d["owner"]["id"], RAMESH)
        self.assertEqual(self.call("/api/v2/firm", cookie=ramesh)[0], 404)
        # an accountant sees only the firm's own clients
        meera = self.login("accountant", MEERA)
        code, f, _ = self.call("/api/v2/firm", cookie=meera)
        self.assertEqual({c["business"] for c in f["clients"]},
                         {"Anil Electricals", "Lakshmi Textiles", "Prakash Hardware", "Zoya Bakery Supplies"})
        self.assertEqual(self.call(f"/api/v2/client?owner_id={ANIL}", cookie=meera)[0], 200)
        self.assertEqual(self.call(f"/api/v2/client?owner_id={RAMESH}", cookie=meera)[0], 403)
        self.assertEqual(self.call(f"/api/v2/bills?owner_id={RAMESH}", cookie=meera)[0], 403)
        self.call("/api/v2/signout", {}, cookie=meera)
        self.assertEqual(self.call("/api/v2/firm", cookie=meera)[0], 403)

    def test_sign_up_owner_and_firm(self):
        code, r, hdr = self.call("/api/v2/signup", {"role": "owner", "name": "Divya", "business": "Divya Crafts",
                                                    "gstin": "29divya1234d1z5", "accountant_id": MEERA})
        self.assertEqual(code, 200)
        cookie = hdr["Set-Cookie"].split(";")[0]
        o = self.call("/api/v2/overview", cookie=cookie)[1]["owner"]
        self.assertEqual((o["gstin"], o["accountant_id"]), ("29DIVYA1234D1Z5", MEERA))
        self.assertIn("Divya Crafts", [c["business"] for c in self.call("/api/v2/firm", cookie=self.login("accountant", MEERA))[1]["clients"]])
        self.assertEqual(self.call("/api/v2/signup", {"role": "owner", "name": "X", "business": "Y", "gstin": "12345"})[0], 400)
        code, r, _ = self.call("/api/v2/signup", {"role": "owner", "name": "X", "business": "Y", "gstin": "29DIVYA1234D1Z5"})
        self.assertEqual(code, 400)
        self.assertIn("already has an account", r["error"])
        code, r, hdr = self.call("/api/v2/signup", {"role": "accountant", "name": "Kini & Kini", "person": "R Kini"})
        self.assertEqual(self.call("/api/v2/firm", cookie=hdr["Set-Cookie"].split(";")[0])[1]["totals"]["clients"], 0)

    def test_accountant_adds_a_client_and_owner_changes_firm(self):
        meera = self.login("accountant", MEERA)
        code, o, _ = self.call("/api/v2/clients", {"name": "Ravi", "business": "Ravi Agencies", "gstin": "29RAVIA1111R1Z1"}, cookie=meera)
        self.assertEqual((code, o["accountant_id"]), (200, MEERA))
        ramesh = self.login("owner", RAMESH)
        self.call("/api/v2/profile", {"accountant_id": MEERA, "city": "Udupi"}, cookie=ramesh)
        self.assertIn("Ramesh Plastics Trading", [c["business"] for c in self.call("/api/v2/firm", cookie=meera)[1]["clients"]])
        self.assertEqual(self.call(f"/api/v2/client?owner_id={RAMESH}", cookie=self.login("accountant", SURESH))[0], 403)

    # ---------- bills typed in and corrected ----------

    def test_typed_bill_is_checked_like_a_photo(self):
        c = self.login("owner", RAMESH)
        bill = {"direction": "purchase", "party": "Kaveri Tools", "party_gstin": "29KLMNO9876P1Z3", "invoice": "KT-55",
                "date": "2026-10-20", "taxable": 10000, "rate": "18"}
        code, b, _ = self.call("/api/v2/bills", bill, cookie=c)
        self.assertEqual((code, b["gst"], b["status"], b["source"]), (200, 1800, "posted", "manual"))
        self.assertEqual(self.call("/api/v2/bills", bill, cookie=c)[0], 400)  # duplicate
        code, r, _ = self.call("/api/v2/bills", dict(bill, invoice="KT-56", rate="", gst=1234), cookie=c)
        self.assertEqual(r["status"], "needs_review")  # 12.34% is not a GST rate: the accountant checks it
        self.assertEqual(self.call("/api/v2/bills", dict(bill, invoice="KT-57", party_gstin="29RAMES1234R1Z8"), cookie=c)[0], 400)
        self.assertEqual(self.call("/api/v2/bills", dict(bill, invoice="KT-58", rate="7"), cookie=c)[0], 400)
        # the party joins the owner's list by itself
        names = [p["name"] for p in self.call("/api/v2/parties", cookie=c)[1]]
        self.assertIn("Kaveri Tools", names)

    def test_correct_and_remove_a_bill(self):
        c = self.login("owner", RAMESH)
        b = self.call("/api/v2/bills", {"direction": "sale", "party": "Hubli Hardware", "party_gstin": "29HUBLI1234H1Z7",
                                        "invoice": "R-9", "taxable": 20000, "gst": 3600}, cookie=c)[1]
        self.assertEqual(returns.summary(RAMESH)["output_tax"], 3600)
        code, b2, _ = self.call(f"/api/v2/bills/{b['id']}", {"taxable": 30000, "rate": "18"}, cookie=c)
        self.assertEqual((b2["taxable"], b2["gst"]), (30000, 5400))
        self.assertEqual(returns.summary(RAMESH)["output_tax"], 5400)
        self.assertTrue(db.one("SELECT 1 FROM audit WHERE action='bill corrected' AND detail LIKE '%taxable%'"))
        self.call(f"/api/v2/bills/{b['id']}/void", {}, cookie=c)
        self.assertEqual(returns.summary(RAMESH)["output_tax"], 0)
        self.assertEqual(self.call(f"/api/v2/bills/{b['id']}", {"taxable": 1}, cookie=c)[0], 400)
        # another owner cannot touch it
        self.assertEqual(self.call(f"/api/v2/bills/{b['id']}/void", {}, cookie=self.login("owner", FATHIMA))[0], 403)

    def test_accountant_reviews_and_corrects(self):
        meera = self.login("accountant", MEERA)
        lakshmi = 5
        b = db.one("SELECT * FROM bills WHERE owner_id=? AND status='needs_review'", (lakshmi,))
        code, r, _ = self.call(f"/api/v2/bills/{b['id']}", {"owner_id": lakshmi, "rate": "5"}, cookie=meera)
        self.assertEqual((code, r["status"], r["gst"]), (200, "posted", 1100))
        self.assertTrue(db.one("SELECT 1 FROM audit WHERE owner_id=? AND agent='Accountant' AND action='bill corrected'", (lakshmi,)))
        self.assertEqual(self.call(f"/api/v2/review/{b['id']}", {}, cookie=self.login("accountant", SURESH))[0], 403)

    def test_customers_and_suppliers(self):
        c = self.login("owner", ANIL)
        code, p, _ = self.call("/api/v2/parties", {"kind": "customer", "name": "Udupi Mall", "gstin": "29UDUPI1234U1Z1",
                                                   "alias": "mall"}, cookie=c)
        self.assertEqual(code, 200)
        self.assertEqual(self.call("/api/v2/parties", {"kind": "customer", "name": "Bad", "gstin": "XYZ"}, cookie=c)[0], 400)
        self.call(f"/api/v2/parties/{p['id']}", {"kind": "customer", "name": "Udupi City Mall", "gstin": "29UDUPI1234U1Z1",
                                                  "alias": "mall"}, cookie=c)
        self.assertIn("Udupi City Mall", [x["name"] for x in self.call("/api/v2/parties", cookie=c)[1]])
        self.assertEqual(self.call(f"/api/v2/parties/{p['id']}/delete", {}, cookie=self.login("owner", RAMESH))[0], 403)
        self.call(f"/api/v2/parties/{p['id']}/delete", {}, cookie=c)
        self.assertNotIn("Udupi City Mall", [x["name"] for x in self.call("/api/v2/parties", cookie=c)[1]])

    def test_exports(self):
        c = self.login("owner", ANIL)
        code, csv_text, hdr = self.call("/api/v2/export/purchases.csv", cookie=c)
        self.assertEqual(code, 200)
        self.assertIn("attachment", hdr["Content-Disposition"])
        self.assertIn("Vidyut Wires Pvt Ltd", csv_text)
        self.assertNotIn("Manipal Builders", csv_text)  # that is a sale
        self.assertIn("DRAFT", self.call("/api/v2/export/pack.csv", cookie=c)[1])
        self.assertIn("Goa Switchgear", self.call("/api/v2/export/parties.csv", cookie=c)[1])

    # ---------- phones link themselves ----------

    def test_telegram_links_itself_with_a_code(self):
        c = self.login("owner", ANIL)
        code, r, _ = self.call("/api/v2/link", {"channel": "telegram"}, cookie=c)
        self.assertEqual(r["url"], f"https://t.me/billbo_test_bot?start={r['code']}")
        chat = 777001
        upd = lambda uid, text: {"update_id": uid, "message": {"message_id": uid, "date": 1, "chat": {"id": chat}, "text": text}}
        telegram.handle_update(upd(1, "due"))  # not linked yet: told how, not served
        self.assertIn("Connect Telegram", self.f.tg[-1][1])
        telegram.handle_update(upd(2, f"/start {r['code']}"))
        self.assertIn("connected to Anil Electricals", self.f.tg[-1][1])
        self.assertEqual(self.call("/api/v2/links", cookie=c)[1]["telegram"]["address"][-4:], "7001")
        telegram.handle_update(upd(3, "due"))
        self.assertIn("Due dates", self.f.tg[-1][1])
        # the code works once; a reset keeps the phone linked
        telegram.handle_update({"update_id": 4, "message": {"message_id": 4, "date": 1, "chat": {"id": 999}, "text": f"/start {r['code']}"}})
        self.assertIn("expired or was already used", self.f.tg[-1][1])
        db.reset()
        self.assertEqual(telegram.owner_for(chat), ANIL)
        self.call("/api/v2/unlink", {"channel": "telegram"}, cookie=c)
        self.assertIsNone(telegram.owner_for(chat))

    def test_a_workspace_link_wins_over_the_env_file(self):
        os.environ["TELEGRAM_CHATS"] = f"777003={RAMESH}"
        try:
            self.assertEqual(telegram.owner_for(777003), RAMESH)  # first setup in .env
            workspace.redeem("/start " + workspace.link_code(ANIL, "telegram"), "telegram", "777003")
            self.assertEqual(telegram.owner_for(777003), ANIL)  # relinked from the workspace
        finally:
            os.environ.pop("TELEGRAM_CHATS", None)

    def test_old_code_does_not_link(self):
        code = workspace.link_code(ANIL, "telegram")
        db.run("UPDATE link_codes SET ts=ts-3600")
        self.assertIsNone(workspace.redeem(code, "telegram", "1"))
        self.assertIsNone(workspace.redeem("LINK " + workspace.link_code(ANIL, "telegram"), "whatsapp", "1"))

    def test_whatsapp_links_itself_with_a_code(self):
        c = self.login("owner", RAMESH)
        r = self.call("/api/v2/link", {"channel": "whatsapp"}, cookie=c)[1]
        self.assertEqual(r["url"], f"https://wa.me/551146733492?text=LINK%20{r['code']}")
        msg = lambda mid, text: {"entry": [{"changes": [{"value": {"messages": [
            {"from": "919800000099", "id": mid, "type": "text", "text": {"body": text}}]}}]}]}
        dialog360.process(msg("w1", f"LINK {r['code']}"))
        self.assertIn("connected to Ramesh Plastics Trading", self.f.wa[-1][1])
        dialog360.process(msg("w2", "due"))
        self.assertIn("GSTR-3B", self.f.wa[-1][1])

    def test_accountant_writes_to_a_client(self):
        workspace.redeem("/start " + workspace.link_code(ANIL, "telegram"), "telegram", "777002")
        meera = self.login("accountant", MEERA)
        code, r, _ = self.call("/api/v2/note", {"owner_id": ANIL, "text": "Please send the Goa Switchgear invoice."}, cookie=meera)
        self.assertEqual(r["sent_to"], ["telegram"])
        self.assertIn("Message from your accountant Meera Shetty", self.f.tg[-1][1])
        msgs = self.call("/api/v2/messages", cookie=self.login("owner", ANIL))[1]["messages"]
        self.assertEqual(msgs[-1]["sender"], "accountant")
        self.assertEqual(self.call("/api/v2/note", {"owner_id": RAMESH, "text": "hi"}, cookie=meera)[0], 403)

    def test_owner_chats_from_the_workspace(self):
        c = self.login("owner", RAMESH)
        code, r, _ = self.call("/api/v2/chat", {"text": "due"}, cookie=c)
        self.assertIn("Due dates", r["replies"][0]["text"])
        self.assertEqual(self.call("/api/v2/chat", {"text": "due"}, cookie=self.login("accountant", SURESH))[0], 403)

    def test_pages(self):
        for page in ("/", "/app", "/firm", "/ui.css", "/ui.js", "/favicon.svg", "/portal", "/classic/chat", "/brand",
                     "/logo.svg", "/logo-mark.svg", "/mascot/master.svg", "/mascot/master-thinking.svg",
                     "/mascot/master-happy.svg", "/mascot/master-alert.svg", "/mascot/master-avatar.svg", "/mascots",
                     "/mascot/master-thinking-avatar.svg", "/mascot/master-happy-avatar.svg", "/mascot/master-alert-avatar.svg",
                     "/mascots-v2", "/mascots/compare", "/mascot/v2/master.svg", "/mascot/v2/master-alert-avatar.svg", "/billbom.js", "/octopus.js", "/mascots-v3",
                     "/mascot/v2/master-thinking.svg", "/mascot/v2/master-happy.svg", "/mascot/v2/master-alert.svg"):
            self.assertEqual(self.call(page)[0], 200, page)


if __name__ == "__main__":
    unittest.main()
