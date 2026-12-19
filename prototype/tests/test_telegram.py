"""Telegram route: the same agents and rules as WhatsApp, through a bot that Billbo long-polls.
Telegram, Lyzr and the speech-to-text services are fakes: no network. Run from the prototype folder:
    python -m unittest discover -s tests"""
import os
import unittest
import urllib.error

import test_channels as tc  # a module, so its test classes are not collected twice
from test_lyzr import KAVERI, route

JPEG, OGG, PDF, RAMESH = tc.JPEG, tc.OGG, tc.PDF, tc.RAMESH

from billbo import db, telegram, whatsapp
from billbo.agents import orchestrator as orch

TOKEN = "123456:TEST-token-abc"
RAMESH_CHAT, FATHIMA_CHAT, STRANGER_CHAT = "5550001", "5550002", "999999"


class FakeTelegram:
    """Stands in for api.telegram.org: queued updates, files behind getFile, and sent messages."""
    BOT = f"https://api.telegram.org/bot{TOKEN}/"
    FILES = f"https://api.telegram.org/file/bot{TOKEN}/"

    def __init__(self):
        self.updates, self.sent, self.calls = [], [], []
        self.keyboards, self.answered, self.edits = {}, [], []  # message_id -> (chat, text, reply_markup)
        self.files = {"ph-small": (b"tiny", 900), "ph-big": (JPEG, 90000), "vc1": (OGG, 5000), "pdf1": (PDF, 8000)}
        self.fail_send = False

    def __call__(self, method, url, body=None, timeout=None):
        if url.startswith(self.FILES):
            path = url[len(self.FILES):]
            return self.files[path.split("/")[-1]][0]
        assert url.startswith(self.BOT), url
        name = url[len(self.BOT):]
        self.calls.append(name)
        if name == "getUpdates":
            self.allowed = body.get("allowed_updates")
            batch = [u for u in self.updates if u["update_id"] >= (body.get("offset") or 0)]
            return {"ok": True, "result": batch}
        if name == "getFile":
            fid = body["file_id"]
            return {"ok": True, "result": {"file_id": fid, "file_path": f"photos/{fid}",
                                           "file_size": self.files[fid][1]}}
        if name == "sendMessage":
            if self.fail_send:
                raise urllib.error.URLError(f"cannot reach {self.BOT}sendMessage")
            self.sent.append((str(body["chat_id"]), body["text"]))
            mid = len(self.sent)
            if "reply_markup" in body:
                for row in body["reply_markup"]["inline_keyboard"]:
                    assert all(len(k["callback_data"].encode()) <= 64 for k in row)  # Telegram's limit
                self.keyboards[mid] = (str(body["chat_id"]), body["text"], body["reply_markup"])
            return {"ok": True, "result": {"message_id": mid}}
        if name == "answerCallbackQuery":  # stops the spinner on the tapped button
            self.answered.append((body["callback_query_id"], body.get("text")))
            return {"ok": True, "result": True}
        if name in ("editMessageText", "editMessageReplyMarkup"):
            self.edits.append((name, body))
            return {"ok": True, "result": True}
        if name == "sendChatAction":  # "typing…" while Billbo works
            return {"ok": True, "result": True}
        if name in ("deleteWebhook", "getMe"):
            return {"ok": True, "result": True if name == "deleteWebhook" else {"username": "billbo_test_bot"}}
        raise AssertionError("unexpected call " + name)

    def push(self, chat=RAMESH_CHAT, **content):
        uid = 100 + len(self.updates)
        msg = {"message_id": uid, "date": 1765500000, "chat": {"id": int(chat), "type": "private"},
               "from": {"id": int(chat)}}
        msg.update(content)
        self.updates.append({"update_id": uid, "message": msg})

    def last_keyboard(self, chat=RAMESH_CHAT):
        """(message_id, text, [(label, callback_data)]) of the newest message with buttons in this chat."""
        mid = max(m for m, (c, _, _) in self.keyboards.items() if c == chat)
        _, text, markup = self.keyboards[mid]
        return mid, text, [(k["text"], k["callback_data"]) for row in markup["inline_keyboard"] for k in row]

    def tap(self, label, chat=RAMESH_CHAT, mid=None):
        """The owner taps a button, as Telegram reports it: a callback_query on the message that carried it."""
        mid = mid or self.last_keyboard(chat)[0]
        _, text, markup = self.keyboards[mid]
        data = next(k["callback_data"] for row in markup["inline_keyboard"] for k in row if k["text"] == label)
        uid = 100 + len(self.updates)
        self.updates.append({"update_id": uid, "callback_query": {
            "id": f"cb{uid}", "from": {"id": int(chat)}, "data": data, "chat_instance": "1",
            "message": {"message_id": mid, "date": 1765500000, "chat": {"id": int(chat), "type": "private"},
                        "text": text, "reply_markup": markup}}})

    def texts(self, chat=RAMESH_CHAT):
        return " | ".join(t for c, t in self.sent if c == chat)


class TelegramTests(unittest.TestCase):
    def setUp(self):
        tc.ChannelTests.setUp(self)
        self._tg_env = {k: os.environ.get(k) for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHATS")}
        os.environ["TELEGRAM_BOT_TOKEN"] = TOKEN
        os.environ["TELEGRAM_CHATS"] = f"{RAMESH_CHAT}={RAMESH}, {FATHIMA_CHAT}=2"
        self.tg = telegram._transport = FakeTelegram()
        telegram._told_unlinked.clear()
        db.run("DELETE FROM wa_seen")  # Telegram message ids repeat from test to test

    def tearDown(self):
        __import__("billbo.agents.advisor").agents.advisor.wait_early()  # no early answer outlives its test
        telegram._transport = telegram._http
        for k, v in self._tg_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        tc.ChannelTests.tearDown(self)

    def poll(self):
        return telegram.poll_once(None, wait=0)

    def test_text_photo_voice_and_pdf_get_the_same_answers_as_whatsapp(self):
        self.lyzr.handlers.update(intake=lambda m: KAVERI, router=route("due"))
        self.tg.push(text="due")
        self.tg.push(photo=[{"file_id": "ph-small", "width": 90, "height": 60, "file_size": 900},
                            {"file_id": "ph-big", "width": 1280, "height": 960, "file_size": 90000}],
                     caption="Kaveri bill")
        self.tg.push(voice={"file_id": "vc1", "duration": 4, "mime_type": "audio/ogg"})
        self.tg.push(document={"file_id": "pdf1", "file_name": "bill.pdf", "mime_type": "application/pdf"})
        nxt = self.poll()
        self.assertEqual(nxt, 104)
        sent = self.tg.texts()
        self.assertIn("GSTR-3B", sent)
        self.assertIn("Saved. Kaveri Tools, ₹11,800", sent)
        self.assertIn("I heard:", sent)
        self.assertIn(JPEG, self.upload.files[0])  # the biggest photo size was read
        self.assertIn("Owner's note with the photo: Kaveri bill", self.lyzr.calls[1][1])
        self.assertEqual(self.meta.sent, [])
        self.assertEqual(db.rows("SELECT * FROM filings"), [])

    def test_owner_sees_typing_while_billbo_works(self):
        self.lyzr.handlers.update(router=route("due"))
        self.tg.push(text="what is due this month?")
        self.poll()
        self.assertIn("sendChatAction", self.tg.calls)
        self.assertLess(self.tg.calls.index("sendChatAction"), self.tg.calls.index("sendMessage"))  # typing before the reply

    def test_next_poll_does_not_repeat_messages(self):
        self.tg.push(text="due")
        nxt = self.poll()
        telegram.poll_once(nxt, wait=0)
        self.tg.updates[0]["update_id"] = 0  # even if Telegram sent it again
        self.poll()
        self.assertEqual(len(self.tg.sent), 1)

    def test_unlinked_chat_is_told_its_id_once_and_never_served(self):
        self.tg.push(chat=STRANGER_CHAT, text="due")
        self.tg.push(chat=STRANGER_CHAT, text="due again")
        self.poll()
        self.assertEqual(len(self.tg.sent), 1)
        self.assertIn(f"chat id {STRANGER_CHAT}", self.tg.sent[0][1])
        self.assertIn("Connect Telegram", self.tg.sent[0][1])
        self.assertNotIn("GSTR", self.tg.sent[0][1])
        self.assertEqual(db.rows("SELECT * FROM messages WHERE text LIKE 'due%'"), [])

    def test_start_help_sticker_and_second_owner(self):
        self.lyzr.handlers["router"] = route("due")
        self.tg.push(text="/start")
        self.tg.push(sticker={"file_id": "s1"})
        self.tg.push(chat=FATHIMA_CHAT, text="due")
        self.poll()
        self.assertIn("Hi, I am Billbo", self.tg.texts())
        self.assertIn("I can read bill photos", self.tg.texts())
        self.assertIn("GSTR", self.tg.texts(FATHIMA_CHAT))

    def test_long_reply_is_split(self):
        telegram.send_text(RAMESH_CHAT, "z" * 9000)
        self.assertEqual([len(t) for _, t in self.tg.sent], [4000, 4000, 1000])

    def test_token_never_reaches_the_audit_log(self):
        self.tg.fail_send = True
        self.tg.push(text="due")
        self.poll()
        a = db.one("SELECT * FROM audit WHERE action='reply could not be sent'")
        self.assertIsNotNone(a)
        self.assertNotIn(TOKEN, a["detail"])
        self.assertIn("<token>", a["detail"])
        self.assertNotIn(TOKEN, str(telegram.status()))

    # ---------- tap-to-answer buttons ----------

    def test_question_comes_with_buttons_and_a_tap_answers_it_without_the_router(self):
        self.lyzr.handlers["intake"] = lambda m: dict(KAVERI, confidence=0.6, unclear=["cgst"])
        self.tg.push(photo=[{"file_id": "ph-big", "width": 1280, "height": 960, "file_size": 90000}])
        self.poll()
        mid, text, keys = self.tg.last_keyboard()
        self.assertIn("Is that right?", text)
        self.assertEqual(keys, [("Yes, that's right", "t:yes")])
        self.assertIn("callback_query", self.tg.allowed)  # the poller asks Telegram for button taps
        before = len(self.lyzr.calls)
        self.tg.tap("Yes, that's right")
        self.poll()
        self.assertIn("Saved. Kaveri Tools", self.tg.texts())
        self.assertNotIn("router", [a for a, _ in self.lyzr.calls[before:]])  # the tap needed no AI
        self.assertEqual(db.one("SELECT status FROM bills WHERE invoice='KT-20'")["status"], "posted")
        self.assertEqual(len(self.tg.answered), 1)  # the button's spinner stopped
        self.assertEqual(self.tg.edits[0][0], "editMessageText")
        self.assertEqual(self.tg.edits[0][1]["message_id"], mid)
        self.assertIn("You chose: Yes, that's right", self.tg.edits[0][1]["text"])
        self.assertNotIn("reply_markup", self.tg.edits[0][1])  # the buttons are gone
        self.assertTrue(db.one("SELECT 1 FROM messages WHERE owner_id=? AND sender='owner' AND text='yes'", (RAMESH,)))

    def test_second_tap_on_the_same_question_is_not_handled_twice(self):
        telegram.send_with_buttons(RAMESH_CHAT, "Is the buyer in Karnataka?", orch.BUYER_STATE)
        db.set_pending(RAMESH, {"type": "buyer_state", "value": 30000})
        self.tg.tap("Karnataka")
        self.tg.tap("Other state")
        self.poll()
        self.assertEqual(self.tg.texts().count("below the e-way bill limit"), 1)
        self.assertEqual(self.tg.answered[1][1], "Already answered.")

    def test_long_reply_rides_on_a_short_key_and_an_unknown_key_is_explained(self):
        long = "हाँ, सप्लायर को रिमाइंडर बनाओ"  # 30 characters, but over 64 bytes: Telegram counts bytes
        telegram.send_with_buttons(RAMESH_CHAT, "Pick one", [{"label": "Haan", "reply": long}])
        _, _, keys = self.tg.last_keyboard()
        self.assertTrue(keys[0][1].startswith("k:"))
        self.assertEqual(telegram._reply_for(keys[0][1]), long)
        self.assertEqual(telegram._reply_for("k:unknown"), None)
        self.tg.keyboards[99] = (RAMESH_CHAT, "Old", {"inline_keyboard": [[{"text": "Old", "callback_data": "k:gone"}]]})
        self.tg.tap("Old", mid=99)
        self.poll()
        self.assertIn("expired", self.tg.answered[0][1])
        self.assertEqual(self.tg.sent[1:], [])  # nothing was answered for a button Billbo cannot read

    def test_start_menu_and_help_have_buttons(self):
        self.tg.push(text="/start")
        self.poll()
        _, text, keys = self.tg.last_keyboard()
        self.assertIn("Hi, I am Billbo", text)
        self.assertIn(("What's due?", "t:due"), keys)
        self.tg.tap("What's due?")
        self.poll()
        self.assertIn("GSTR-3B", self.tg.texts())
        self.assertEqual(self.lyzr.calls, [])  # a one-word command: instant and free

    def test_tap_from_an_unlinked_chat_is_not_served(self):
        self.tg.keyboards[7] = (STRANGER_CHAT, "Hi", {"inline_keyboard": [[{"text": "Yes", "callback_data": "t:yes"}]]})
        self.tg.tap("Yes", chat=STRANGER_CHAT, mid=7)
        self.poll()
        self.assertEqual(self.tg.sent, [])
        self.assertIn("not linked", self.tg.answered[0][1])

    def test_outbox_sends_buttons_to_telegram(self):
        from billbo import outbox
        db.run("INSERT OR REPLACE INTO links(owner_id, channel, address, ts) VALUES(?,?,?,?)",
               (RAMESH, "telegram", RAMESH_CHAT, db.now()))
        try:
            r = outbox.push(RAMESH, "GSTR-3B is due in 3 days.", buttons=[{"label": "What's due?", "reply": "due"}])
        finally:
            db.run("DELETE FROM links WHERE channel='telegram' AND address=?", (RAMESH_CHAT,))
        self.assertEqual(sorted(r["sent_to"]), ["telegram", "whatsapp"])
        self.assertEqual(self.tg.last_keyboard()[2], [("What's due?", "t:due")])
        self.assertEqual(self.meta.buttons[-1], [("What's due?", "reply:due")])  # Meta's reply buttons too

    def test_status_and_off_switch(self):
        self.assertEqual(telegram.status()["chats"], 2)
        os.environ["TELEGRAM_BOT_TOKEN"] = ""
        self.assertFalse(telegram.enabled())
        self.assertFalse(telegram.start())


if __name__ == "__main__":
    unittest.main()
