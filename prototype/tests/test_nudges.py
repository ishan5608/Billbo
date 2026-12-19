"""Due-date nudges: when they go out, what they say, that they never repeat, and the owner's off switch.
Fixed clocks (India time), a fake Telegram, no Lyzr, no network. Run from the prototype folder:
    python -m unittest discover -s tests"""
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

os.environ.setdefault("BILLBO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from billbo import db, lyzr, nudges, plans, rules, scheduler, telegram, webapi, workspace  # noqa: E402
from billbo.agents import orchestrator as orch, returns  # noqa: E402
from billbo.util import inr  # noqa: E402

RAMESH, FATHIMA, ANIL = 1, 2, 4  # Plus, Free, Ultra in the seed


def at(day, hour=10, minute=0, month=12, year=2026):
    """A fixed clock: this day and time in India."""
    return datetime(year, month, day, hour, minute, tzinfo=nudges.IST).timestamp()


def nudges_for(owner_id):
    return db.rows("SELECT * FROM messages WHERE owner_id=? AND agent LIKE 'Reminders%' AND text LIKE 'Reminder:%' ORDER BY id", (owner_id,))


class FakeTelegram:
    def __init__(self):
        self.sent = []

    def __call__(self, method, url, body=None, timeout=None):
        if url.endswith("/sendMessage"):
            self.sent.append((str(body["chat_id"]), body["text"]))
            return {"ok": True, "result": {"message_id": 1}}
        return {"ok": True, "result": {"username": "billbo_test_bot"}}


class NudgeTests(unittest.TestCase):
    def setUp(self):
        self._env = {k: os.environ.get(k) for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHATS", "BILLBO_AI", "WHATSAPP_NUMBERS")}
        os.environ.update({"TELEGRAM_BOT_TOKEN": "", "TELEGRAM_CHATS": "", "BILLBO_AI": "off", "WHATSAPP_NUMBERS": ""})
        self._env_file, lyzr.ENV_FILE = lyzr.ENV_FILE, Path(tempfile.mkdtemp()) / "none.env"
        self.tg = FakeTelegram()
        telegram._transport = self.tg
        db.reset()
        db.run("DELETE FROM links")
        # The seed's month follows the real calendar; pin it to the fixed clocks' month (December's due dates
        # are for November's returns).
        db.run("UPDATE meta SET value='November 2026' WHERE key='period'")

    def tearDown(self):
        __import__("billbo.agents.advisor").agents.advisor.wait_early()  # no early answer outlives its test
        telegram._transport = telegram._http
        lyzr.ENV_FILE = self._env_file
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_job_is_registered_with_the_scheduler(self):
        self.assertIs(scheduler._jobs["due-nudges"]["fn"], nudges.check)

    def test_three_days_before_gstr3b_every_owner_gets_one_nudge_with_code_numbers(self):
        r = nudges.check(at(17))
        owners = db.one("SELECT COUNT(*) n FROM owners")["n"]
        self.assertEqual(r["sent"], owners)
        m = nudges_for(ANIL)
        self.assertEqual(len(m), 1)
        s = returns.summary(ANIL)
        self.assertIn("GSTR-3B for November 2026 is due in 3 days, on Sunday 20 Dec.", m[0]["text"])
        self.assertIn(f"Draft tax to pay: {inr(s['net_payable'])}.", m[0]["text"])
        self.assertIn(f"{inr(s['itc_at_risk'])} of credit is held back", m[0]["text"])
        self.assertIn("I do not file anything", m[0]["text"])
        self.assertNotIn("late fee", m[0]["text"])  # the late fee warning waits for the day before

    def test_never_sent_twice(self):
        nudges.check(at(17, 10))
        self.assertEqual(nudges.check(at(17, 10, 10))["sent"], 0)
        self.assertEqual(nudges.check(at(18, 12))["sent"], 0)  # still the 3-day step
        self.assertEqual(len(nudges_for(RAMESH)), 1)
        # a second clock (the CLI) racing the server's: the claim in meta lets only one through
        key = nudges.due_now(at(19))[0][2]
        self.assertTrue(nudges._claim(key, at(19)))
        self.assertFalse(nudges._claim(key, at(19)))

    def test_day_before_sends_the_second_step_with_the_late_fee_then_stops(self):
        nudges.check(at(17))
        nudges.check(at(19))
        m = nudges_for(RAMESH)
        self.assertEqual(len(m), 2)
        self.assertIn("is due tomorrow, Sunday 20 Dec.", m[1]["text"])
        self.assertIn(f"{inr(rules.value('LATEFEE-3B'))} a day in late fee", m[1]["text"])
        self.assertEqual(nudges.check(at(20))["sent"], 0)  # due day: the 1-day step already went out
        self.assertEqual(nudges.check(at(21))["sent"], 0)  # past the date: nothing

    def test_server_off_the_day_before_still_reminds_on_the_day(self):
        nudges.check(at(20, 9, 30))
        self.assertIn("is due today, Sunday 20 Dec.", nudges_for(RAMESH)[0]["text"])

    def test_nothing_outside_the_window(self):
        self.assertEqual(nudges.check(at(15))["sent"], 0)
        self.assertEqual(nudges.check(at(12))["sent"], 0)

    def test_gstr1_nudge_counts_the_draft_sales(self):
        nudges.check(at(8))
        m = nudges_for(ANIL)
        self.assertEqual(len(m), 1)
        s = returns.summary(ANIL)
        self.assertIn("GSTR-1 for November 2026 is due in 3 days, on Friday 11 Dec.", m[0]["text"])
        self.assertIn(f"Draft sales: 1 invoice, {inr(s['sales_taxable'])} before tax.", m[0]["text"])
        self.assertIn("No sales invoices in the draft yet", nudges_for(RAMESH)[0]["text"])  # Ramesh sold nothing

    def test_quiet_hours_india_time(self):
        self.assertEqual(nudges.check(at(17, 8, 59)), {"sent": 0, "quiet_hours": True})
        self.assertEqual(nudges.check(at(17, 20, 0)), {"sent": 0, "quiet_hours": True})
        self.assertEqual(nudges.check(at(17, 23)), {"sent": 0, "quiet_hours": True})
        self.assertEqual(nudges_for(RAMESH), [])
        self.assertGreater(nudges.check(at(17, 9, 0))["sent"], 0)

    def test_filed_return_is_not_nudged(self):
        db.run("INSERT INTO filings(owner_id,period,return_type,filed_by,ts) VALUES(?,?,?,?,?)",
               (RAMESH, "November 2026", "GSTR-3B", "Suresh", db.now()))
        nudges.check(at(17))
        self.assertEqual(nudges_for(RAMESH), [])
        self.assertEqual(len(nudges_for(FATHIMA)), 1)

    def test_plans_shape_the_message_and_buttons(self):
        plans.set_plan(FATHIMA, "free")
        nudges.check(at(17))
        replies = lambda oid: [b["reply"] for b in __import__("json").loads(nudges_for(oid)[0]["buttons"])]
        self.assertEqual(replies(FATHIMA), ["summary", "due", "plan"])  # Free: reminders yes, credit details no
        self.assertNotIn("held back", nudges_for(FATHIMA)[0]["text"])
        self.assertEqual(replies(RAMESH), ["summary", "credit", "due"])
        self.assertIn("/Billbom what should I do before this due date?", replies(ANIL))
        for oid in (FATHIMA, RAMESH, ANIL):  # every button is an ordinary command Billbo answers
            for reply in replies(oid):
                if not reply.startswith("/Billbom"):
                    self.assertTrue(orch.handle(oid, "text", reply))

    def test_draft_numbers_left_out_when_the_draft_is_for_another_month(self):
        nudges.check(at(17, month=1, year=2027))  # January's 3B is for December; the draft holds November
        text = nudges_for(RAMESH)[0]["text"]
        self.assertIn("GSTR-3B for December 2026 is due in 3 days", text)
        self.assertNotIn("Draft tax", text)

    def test_owner_can_stop_and_start_reminders_by_typing(self):
        out = orch.handle(RAMESH, "text", "Stop reminders.")
        self.assertIn("reminders are off", out[0]["text"])
        self.assertEqual(db.one("SELECT reminders FROM owners WHERE id=?", (RAMESH,))["reminders"], 0)
        nudges.check(at(17))
        self.assertEqual(nudges_for(RAMESH), [])
        self.assertEqual(len(nudges_for(FATHIMA)), 1)
        orch.handle(RAMESH, "text", "start due date reminders")
        nudges.check(at(17, 11))
        self.assertEqual(len(nudges_for(RAMESH)), 1)
        for text in ("stop", "remind me to stop", "no reminders please", "send the supplier reminder"):
            self.assertIsNone(nudges.command(text), text)
        self.assertIs(nudges.command("turn off nudges"), False)
        self.assertIs(nudges.command("RESUME REMINDERS"), True)

    def test_settings_toggle(self):
        workspace.update_owner(RAMESH, {"reminders": False})
        self.assertEqual(db.one("SELECT reminders FROM owners WHERE id=?", (RAMESH,))["reminders"], 0)
        workspace.update_owner(RAMESH, {"name": "Ramesh"})  # the details form does not touch the switch
        self.assertEqual(db.one("SELECT reminders FROM owners WHERE id=?", (RAMESH,))["reminders"], 0)
        workspace.update_owner(RAMESH, {"reminders": True})
        self.assertEqual(db.one("SELECT reminders FROM owners WHERE id=?", (RAMESH,))["reminders"], 1)

    def test_delivered_to_a_linked_telegram(self):
        os.environ["TELEGRAM_BOT_TOKEN"] = "1:T"
        db.run("INSERT INTO links(channel,address,owner_id,ts) VALUES('telegram','777001',?,?)", (RAMESH, db.now()))
        nudges.check(at(19))
        self.assertEqual(len(self.tg.sent), 1)
        self.assertEqual(self.tg.sent[0][0], "777001")
        self.assertIn("GSTR-3B for November 2026 is due tomorrow", self.tg.sent[0][1])

    def test_send_me_one_now_for_the_demo(self):
        token = workspace.sign_in("owner", FATHIMA)
        status, body, _ = webapi.route("POST", "/api/v2/reminders/now", {}, {}, token)
        self.assertEqual(status, 200)
        self.assertIn("is due", body["replies"][0]["text"])
        status, body, _ = webapi.route("POST", "/api/v2/reminders/now", {}, {}, token)
        self.assertEqual(status, 400)  # one a minute, so a double click is not two messages
        self.assertEqual(len(nudges_for(FATHIMA)), 1)
        nudges.check(at(17))  # it does not use up the real nudge: the scheduled one still goes out
        self.assertEqual(len(nudges_for(FATHIMA)), 2)

    def test_send_next_skips_filed_and_rolls_into_next_month(self):
        db.run("INSERT INTO filings(owner_id,period,return_type,filed_by,ts) VALUES(?,?,?,?,?)",
               (RAMESH, "November 2026", "GSTR-3B", "Suresh", db.now()))
        r = nudges.send_next(RAMESH, at(19))
        self.assertIn("GSTR-1 for December 2026 is due in 23 days, on Monday 11 Jan.", r["text"])


if __name__ == "__main__":
    unittest.main()
