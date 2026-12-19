"""Billbo answers every message: the Assistant (all plans) and the AI Accountant (Billbo Ultra).
Fake Lyzr only. Run from the prototype folder: python -m unittest discover -s tests"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("BILLBO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from billbo import db, lyzr, plans, rules, webapi, workspace  # noqa: E402
from billbo.agents import advisor, orchestrator as orch, returns  # noqa: E402
from billbo.util import inr  # noqa: E402
from test_lyzr import FakeLyzr, route, texts  # noqa: E402

RAMESH, FATHIMA, ANIL = 1, 2, 4


class FakeLyzrCase(unittest.TestCase):
    def setUp(self):
        keys = ("BILLBO_AI", "LYZR_API_KEY", "LYZR_AGENT_ASSISTANT_ID", "LYZR_AGENT_MASTER_ID")
        self._env = {k: os.environ.get(k) for k in keys}
        os.environ.update({"BILLBO_AI": "on", "LYZR_API_KEY": "test-key",
                           "LYZR_AGENT_ASSISTANT_ID": "fake-assistant", "LYZR_AGENT_MASTER_ID": "fake-master"})
        self._env_file, lyzr.ENV_FILE = lyzr.ENV_FILE, Path(tempfile.mkdtemp()) / "none.env"
        self.fake = FakeLyzr()
        lyzr._transport = self.fake
        self._sleep, lyzr.time.sleep = lyzr.time.sleep, (lambda s: None)
        from billbo import mascot
        mascot.BACKGROUND, mascot._asked = False, {}  # no agent calls from background threads in tests
        db.reset()

    def tearDown(self):
        __import__("billbo.agents.advisor").agents.advisor.wait_early()  # no early answer outlives its test
        lyzr.ENV_FILE = self._env_file
        lyzr._transport, lyzr.time.sleep = lyzr._http_post, self._sleep
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


class AdvisorTests(FakeLyzrCase):
    def test_demo_month_matches_the_due_dates(self):
        from datetime import date
        self.assertEqual(db.demo_period(date(2026, 12, 12)), date(2026, 11, 30))
        self.assertEqual(db.demo_period(date(2027, 1, 3)), date(2026, 12, 31))
        period = db.meta("period")
        months = {b["date"][:7] for b in db.rows("SELECT date FROM bills")}
        self.assertEqual(len(months), 1)  # every seed bill sits in the demo month
        self.assertEqual(date.fromisoformat(next(iter(months)) + "-01").strftime("%B %Y"), period)

    def test_ultra_is_a_priced_plan(self):
        self.assertEqual(rules.value("PRICE-ULTRA"), 399)
        anil = orch.owner_row(ANIL)
        self.assertTrue(plans.is_ultra(anil) and plans.is_plus(anil))  # Ultra includes Plus
        b = plans.billing(2)
        self.assertEqual(b["ultra_clients"], 1)
        self.assertEqual(b["total"], b["clients"] * 99 + b["plus_clients"] * 149 + 399)

    def test_a_question_gets_a_real_answer_from_facts(self):
        s = returns.summary(RAMESH)
        payable = inr(s["net_payable"])
        self.fake.handlers.update(router=route("other"),
                                  assistant=lambda m: f"Ramesh, your draft GST to pay is {payable}. Your accountant files it.")
        replies = orch.handle(RAMESH, "text", "bhai is mahine kitna GST bharna padega aur kyun?")
        self.assertIn(payable, texts(replies))
        # the Assistant starts while the Router is still reading (advisor.Early), so the order is not fixed
        self.assertEqual(sorted(self.fake.agents_called()), ["assistant", "router"])
        msg = next(m for a, m in self.fake.calls if a == "assistant")
        self.assertIn("FACTS", msg)
        self.assertIn(payable, msg)  # the figure comes from code, in the facts
        self.assertIn("Billbo Assistant", replies[0]["agent"])

    def test_greeting_is_answered_not_a_menu(self):
        self.fake.handlers.update(router=route("help"), assistant=lambda m: "Namaskara Ramesh! **Send me a bill** any time.")
        replies = orch.handle(RAMESH, "text", "thanks!")
        self.assertEqual(texts(replies), "Namaskara Ramesh! Send me a bill any time.")  # markdown removed for chat apps
        self.assertIn("MODE: greeting", next(m for a, m in self.fake.calls if a == "assistant"))  # asked to keep it short

    def test_invented_figure_is_retried_then_passed_to_the_accountant(self):
        self.fake.handlers.update(router=route("other"), assistant=lambda m: "You will save 73,519 rupees this year.")
        replies = orch.handle(FATHIMA, "text", "how much tax will I save if I switch to composition?")
        self.assertEqual(self.fake.agents_called().count("assistant"), 2)  # asked once more, then gave up
        self.assertNotIn("73,519", texts(replies))
        self.assertIn("passed your question to your accountant", texts(replies))
        q = db.one("SELECT * FROM drafts WHERE owner_id=? AND kind='question'", (FATHIMA,))
        self.assertEqual(q["status"], "sent_to_accountant")
        self.assertIn("composition", json.loads(q["payload"])["question"])
        # the accountant's reply marks it answered
        o = db.one("SELECT * FROM owners WHERE id=?", (FATHIMA,))
        workspace.accountant_note(db.one("SELECT * FROM accountants WHERE id=?", (o["accountant_id"],)), o,
                                  "Composition does not suit you: you sell to registered buyers.")
        self.assertEqual(db.one("SELECT status FROM drafts WHERE id=?", (q["id"],))["status"], "answered")

    def test_agent_can_ask_for_a_person(self):
        self.fake.handlers.update(router=route("other"), assistant=lambda m: "ESCALATE: needs a legal opinion")
        replies = orch.handle(RAMESH, "text", "can I fight a penalty from 2019 in court?")
        self.assertIn("passed your question", texts(replies))

    def test_ultra_owner_gets_the_master_accountant(self):
        self.fake.handlers.update(router=route("other"),
                                  master=lambda m: "First, chase the supplier holding back your credit. Then sign.")
        replies = orch.handle(ANIL, "text", "what should I do first this month?")
        self.assertEqual(sorted(self.fake.agents_called()), ["master", "router"])  # side by side (advisor.Early)
        self.assertIn("Billbom", replies[0]["agent"])
        self.assertIn("SUPPLIER SCORECARD", next(m for a, m in self.fake.calls if a == "master"))  # the deeper facts

    def test_a_real_question_about_a_summary_gets_advice_not_just_figures(self):
        self.fake.handlers.update(router=route("summary"), master=lambda m: "Do first: chase Goa Switchgear.")
        out = orch.handle(ANIL, "text", "AI accountant pls give me summary and suggest me what to do")
        self.assertIn("chase Goa Switchgear", texts(out))
        self.assertEqual(sorted(self.fake.agents_called()), ["master", "router"])  # side by side (advisor.Early)
        self.fake.calls.clear()
        self.fake.handlers.update(router=route("summary"))
        orch.handle(ANIL, "text", "show me the summary pls")  # a plain request stays with the Returns agent
        self.assertNotIn("master", self.fake.agents_called())

    def test_review_is_ultra_only(self):
        self.fake.handlers.update(master=lambda m: "Your month: sales are steady and all credit is safe.")
        self.assertIn("Billbo Ultra", texts(orch.handle(RAMESH, "text", "review")))
        self.assertNotIn("master", self.fake.agents_called())
        self.assertIn("sales are steady", texts(orch.handle(ANIL, "text", "review")))
        self.assertIn("MODE: review", self.fake.calls[-1][1])

    def test_review_when_lyzr_is_down(self):
        out = texts(orch.handle(ANIL, "text", "review"))  # no fake handler: the call fails
        self.assertIn("cannot be reached", out)
        self.assertIsNone(db.one("SELECT * FROM drafts WHERE owner_id=? AND kind='question'", (ANIL,)))

    def test_upgrade_to_ultra_by_chat(self):
        self.fake.handlers.update(router=route("upgrade"))
        self.assertIn("Billbo Ultra is on", texts(orch.handle(FATHIMA, "text", "upgrade to ultra")))
        self.assertEqual(orch.owner_row(FATHIMA)["plan"], "ultra")

    def test_offline_still_answers(self):
        os.environ["BILLBO_AI"] = "off"
        hi = texts(orch.handle(RAMESH, "text", "hi"))
        self.assertIn("GST to pay", hi)
        out = texts(orch.handle(RAMESH, "text", "can my brother's shop use my GSTIN for his sales?"))
        self.assertIn("accountant", out)
        self.assertEqual(self.fake.calls, [])

    def test_master_endpoint(self):
        self.fake.handlers.update(master=lambda m: "Keep the GST to pay aside now; your accountant files on time.")
        tok = workspace.sign_in("owner", RAMESH)
        call = lambda m, body=None: webapi.route(m, "/api/v2/master", {}, body or {}, tok)
        self.assertFalse(call("GET")[1]["ultra"])
        self.assertEqual(call("POST")[0], 403)
        self.assertEqual(webapi.route("POST", "/api/v2/profile", {}, {"plan": "ultra"}, tok)[0], 200)
        st, out, _ = call("POST")
        self.assertEqual(st, 200)
        self.assertIn("Keep the GST", out["replies"][0]["text"])
        self.assertEqual(len(call("GET")[1]["answers"]), 1)
        acc = workspace.sign_in("accountant", 1)  # accountants cannot use an owner's AI Accountant
        self.assertNotEqual(webapi.route("POST", "/api/v2/master", {"owner": RAMESH}, {}, acc)[0], 200)


    def test_the_early_answer_is_dropped_when_the_router_sends_the_message_elsewhere(self):
        self.fake.handlers.update(router=route("due"), assistant=lambda m: "This answer must not be sent.")
        replies = orch.handle(RAMESH, "text", "what's due?")
        self.assertTrue(texts(replies).startswith("Due dates this month"))
        self.assertNotIn("must not be sent", " ".join(m["text"] for m in db.rows("SELECT text FROM messages")))

    def test_the_early_answer_is_redone_when_the_router_picks_another_language(self):
        db.run("UPDATE owners SET lang='hi' WHERE id=?", (RAMESH,))
        self.fake.handlers.update(router=lambda m: {"intent": "other", "entities": {}, "reply_language": "en"},
                                  assistant=lambda m: "Answer in " + m.split("REPLY IN: ", 1)[1].split("\n", 1)[0][:5])
        replies = orch.handle(RAMESH, "text", "why is my credit held back?")
        self.assertEqual(texts(replies), "Answer in Engli")  # the early Hindi answer was not used
        self.assertEqual(self.fake.agents_called().count("assistant"), 2)

    def test_no_early_answer_for_a_sale_or_a_bill(self):
        self.fake.handlers.update(router=route("dispatch", amount=200000, buyer="Ram Traders", buyer_state="other"))
        orch.handle(RAMESH, "text", "kal do lakh ka maal Ram Traders ko Goa ja raha hai, kya karna hai?")
        self.assertEqual(self.fake.agents_called(), ["router"])  # no Assistant credits spent on a guess


class BillbomTests(FakeLyzrCase):
    """'/Billbom <question>' talks to the AI Accountant from any chat; the mascot shows a mood and a thread."""

    def test_billbom_goes_straight_to_the_master_accountant(self):
        self.fake.handlers.update(master=lambda m: "Chase the supplier first, then keep the GST aside.")
        out = orch.handle(ANIL, "text", "/Billbom is my credit safe this month?")  # a 'credit' question, still advice
        self.assertEqual(self.fake.agents_called(), ["master"])  # no router: /Billbom names the agent
        self.assertEqual(out[0]["agent"], "Billbom \u00b7 Lyzr")
        self.assertIn("OWNER'S MESSAGE:\nis my credit safe this month?", self.fake.calls[-1][1])
        kinds = [m["kind"] for m in db.rows("SELECT kind FROM messages WHERE owner_id=? ORDER BY id DESC LIMIT 2", (ANIL,))]
        self.assertEqual(kinds, ["billbom", "billbom"])  # the question and the answer are Billbom's thread
        orch.handle(ANIL, "text", "due")
        self.assertEqual(db.one("SELECT kind FROM messages WHERE owner_id=? ORDER BY id DESC LIMIT 1", (ANIL,))["kind"], "text")

    def test_billbom_spellings_hello_and_review(self):
        for t in ("/billbom", "/Billbom@BillboBot", "  /BILLBOM  hi"):
            self.assertIn("Billbom here", texts(orch.handle(ANIL, "text", t)), t)
        self.assertEqual(self.fake.calls, [])  # the hello is computed, no AI credits
        self.assertIsNone(advisor.BILLBOM.match("/billboms"))
        self.fake.handlers.update(master=lambda m: "Your month: steady.")
        orch.handle(ANIL, "text", "/Billbom review")
        self.assertIn("MODE: review", self.fake.calls[-1][1])

    def test_billbom_beats_a_waiting_question(self):
        db.set_pending(ANIL, {"type": "vehicle", "draft_id": 1})
        self.fake.handlers.update(master=lambda m: "Generate it once the vehicle is loaded.")
        self.assertIn("vehicle is loaded", texts(orch.handle(ANIL, "text", "/Billbom when should I generate the e-way bill?")))

    def test_billbom_is_ultra_only(self):
        out = texts(orch.handle(RAMESH, "text", "/Billbom what should I do first?"))
        self.assertIn("part of Billbo Ultra", out)
        self.assertEqual(self.fake.calls, [])

    def test_billbom_from_telegram(self):
        from billbo import telegram
        sent = []
        self._send, telegram.send_text = telegram.send_text, (lambda chat, text: sent.append(text) or True)
        self._owner, telegram.owner_for = telegram.owner_for, (lambda chat: ANIL)
        try:
            self.fake.handlers.update(master=lambda m: "Keep the GST aside this week.")
            telegram.handle_update({"update_id": 1, "message": {"message_id": 77, "date": 1, "chat": {"id": 555},
                                                                "text": "/Billbom how much cash should I keep?"}})
        finally:
            telegram.send_text, telegram.owner_for = self._send, self._owner
        self.assertEqual(sent, ["Keep the GST aside this week."])
        self.assertEqual(telegram.COMMANDS[0]["command"], "billbom")

    def test_mascot_endpoint(self):
        tok = workspace.sign_in("owner", ANIL)
        self.fake.handlers.update(master=lambda m: "Chase the supplier first.")
        st, out, _ = webapi.route("POST", "/api/v2/billbom", {}, {"text": "what first?"}, tok)
        self.assertEqual(st, 200)
        self.assertIn("Chase the supplier", out["replies"][0]["text"])
        st, out, _ = webapi.route("GET", "/api/v2/billbom", {"thread": "1"}, {}, tok)
        self.assertIn(out["mood"], ("ready", "thinking", "happy", "alert"))
        self.assertTrue(out["line"] and out["ultra"])
        self.assertEqual([m["sender"] for m in out["messages"]], ["owner", "billbo"])
        self.assertEqual(out["messages"][0]["text"], "/Billbom what first?")
        after = out["messages"][-1]["id"]
        self.assertEqual(webapi.route("GET", "/api/v2/billbom", {"thread": "1", "after": str(after)}, {}, tok)[1]["messages"], [])
        self.assertEqual(webapi.route("GET", "/api/v2/billbom", {}, {}, tok)[1]["messages"], [])  # mood only

    def test_answers_in_the_language_of_the_question(self):
        ql = advisor.question_language
        self.assertEqual(ql("GSTR-1 ki date nikal gayi, ab kya karu?"), "hinglish")
        self.assertEqual(ql("Goa Switchgear ne abhi tak report nahi kiya, kya mujhe unka payment rokna chahiye?"), "hinglish")
        self.assertEqual(ql("मेरा क्रेडिट क्यों रुका है?"), "hi")
        self.assertEqual(ql("ನನ್ನ GST ಎಷ್ಟು?"), "kn")
        self.assertEqual(ql("nanna GST eshtu beku?"), "kn-latn")
        for english in ("Is my credit safe this month?", "what should I do first?", "review", "Ok to pay Kaveri Tools now?", ""):
            self.assertIsNone(ql(english), english)
        self.fake.handlers.update(master=lambda m: "Meera ko aaj call karo.")
        orch.handle(ANIL, "text", "/Billbom GSTR-1 ki date nikal gayi, ab kya karu?")  # Anil's own setting is English
        self.assertIn("REPLY IN: Hinglish", self.fake.calls[-1][1])
        orch.handle(ANIL, "text", "/Billbom is my credit safe?")
        self.assertIn("REPLY IN: English", self.fake.calls[-1][1])

    def test_billbom_controls_its_own_mascot(self):
        from billbo import mascot
        self.fake.handlers.update(master=lambda m: "Chase Goa Switchgear today, then keep the GST aside.\n"
                                  "MASCOT: mood=alert; gesture=wave; say=Chase Goa Switchgear today")
        out = orch.handle(ANIL, "text", "/Billbom what first?")
        self.assertIn("YOU ARE ALSO BILLBOM", self.fake.calls[-1][1])
        self.assertNotIn("MASCOT", out[0]["text"])  # the owner never sees the control line
        self.assertEqual(out[0]["mascot"], {"mood": "alert", "gesture": "wave", "say": "Chase Goa Switchgear today"})
        anil = orch.owner_row(ANIL)
        now = mascot.state(anil)
        self.assertEqual((now["by"], now["mood"], now["line"]), ("billbom", "alert", "Chase Goa Switchgear today"))
        db.run("UPDATE bills SET status='void' WHERE id=(SELECT MAX(id) FROM bills WHERE owner_id=?)", (ANIL,))
        self.assertEqual(mascot.state(anil)["by"], "rules")  # the books changed: its choice no longer holds

    def test_mascot_line_is_checked_like_the_answer(self):
        self.fake.handlers.update(master=lambda m: "All in order.\nMASCOT: mood=happy; gesture=cheer; say=You saved 123456 rupees")
        out = texts(orch.handle(ANIL, "text", "/Billbom how am I doing?"))
        self.assertIn("passed your question", out)  # a made-up figure in the bubble is caught too
        self.fake.handlers.update(master=lambda m: "Fine.\nMASCOT: mood=ecstatic; gesture=moonwalk; say=hi")
        r = orch.handle(ANIL, "text", "/Billbom ok?")[0]
        self.assertNotIn("mascot", r)  # an unknown mood is ignored; the computed mood stays
        self.assertEqual(advisor.split_mascot("**MASCOT:** Mood=Ready; gesture=nod; say=\"Here\"")[1],
                         {"mood": "ready", "gesture": "nod", "say": "Here"})

    def test_escalation_still_wins_over_the_mascot_line(self):
        self.fake.handlers.update(master=lambda m: "ESCALATE: needs a lawyer\nMASCOT: mood=alert; gesture=none; say=Asking Meera")
        self.assertIn("passed your question", texts(orch.handle(ANIL, "text", "/Billbom can I sue my supplier?")))

    def test_billbom_checks_the_books_itself(self):
        from billbo import mascot
        self.fake.handlers.update(master=lambda m: "MASCOT: mood=thinking; gesture=nod; say=Waiting on Goa Switchgear")
        anil = orch.owner_row(ANIL)
        control = advisor.mascot_mood(anil)
        self.assertEqual(control["mood"], "thinking")
        self.assertIn("MODE: mascot", self.fake.calls[-1][1])
        self.assertEqual(mascot.state(anil)["line"], "Waiting on Goa Switchgear")
        tok = workspace.sign_in("owner", ANIL)
        self.assertEqual(webapi.route("GET", "/api/v2/billbom", {}, {}, tok)[1]["by"], "billbom")
        mascot.BACKGROUND = True  # once its choice is stale, one background check, then none for a while
        db.run("UPDATE billbom_state SET basis='old' WHERE owner_id=?", (ANIL,))
        self.assertTrue(mascot.maybe_ask(anil, mascot.state(anil)))
        self.assertFalse(mascot.maybe_ask(anil, mascot.state(anil)))
        import time
        for _ in range(50):
            if mascot.state(anil)["by"] == "billbom":
                break
            time.sleep(0.05)
        self.assertEqual(mascot.state(anil)["by"], "billbom")
        mascot.BACKGROUND = False
        self.assertFalse(mascot.maybe_ask(orch.owner_row(RAMESH), mascot.state(orch.owner_row(RAMESH))))  # not on Ultra

    def test_mood_follows_the_books(self):
        from billbo import mascot
        anil = orch.owner_row(ANIL)
        m = mascot.mood(anil)
        self.assertEqual(m["mood"], "alert")  # Anil's seed has credit held back
        self.assertIn("credit is held back", m["line"])
        db.run("DELETE FROM bills WHERE owner_id=?", (ANIL,))
        db.run("DELETE FROM drafts WHERE owner_id=?", (ANIL,))
        self.assertIn(mascot.mood(anil)["mood"], ("ready", "alert"))  # alert only if a due date is close today


class OneServerPerPortTests(unittest.TestCase):
    def test_a_second_billbo_cannot_take_the_same_port(self):
        from billbo import server
        first = server.BillboServer(("127.0.0.1", 0), server.Handler)
        try:
            with self.assertRaises(OSError):
                server.BillboServer(("127.0.0.1", first.server_address[1]), server.Handler)
        finally:
            first.server_close()


if __name__ == "__main__":
    unittest.main()
