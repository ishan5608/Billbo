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
            return {"ok": True, "result": {"message_id": 1}}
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

    def test_status_and_off_switch(self):
        self.assertEqual(telegram.status()["chats"], 2)
        os.environ["TELEGRAM_BOT_TOKEN"] = ""
        self.assertFalse(telegram.enabled())
        self.assertFalse(telegram.start())


if __name__ == "__main__":
    unittest.main()
