"""Tests of the real channels: WhatsApp, bill/notice photos and voice notes, end to end.
Meta, Gemini and Lyzr are all fakes: no network, no credits. Run from the prototype folder:
    python -m unittest discover -s tests"""
import base64
import hashlib
import hmac
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

os.environ.setdefault("BILLBO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from billbo import db, dialog360, lyzr, media, server, twilio_wa, whatsapp  # noqa: E402
from billbo.agents import intake  # noqa: E402
from billbo.agents import orchestrator as orch  # noqa: E402
from test_lyzr import KAVERI, FakeLyzr, route  # noqa: E402

RAMESH, FATHIMA = 1, 2
RAMESH_PHONE, FATHIMA_PHONE, STRANGER = "919800000001", "919800000002", "919811111111"
SECRET = "test-app-secret"
JPEG, OGG, PDF = b"\xff\xd8\xff fake jpeg", b"OggS fake voice", b"%PDF-1.7 fake"
BILL_OCR = ("TYPE: BILL\nKAVERI TOOLS, Mangaluru\nGSTIN 29KLMNO9876P1Z3\nTax Invoice No KT-20  Date 02-12-2026\n"
            "Taxable value 10,000.00\nCGST 9% 900.00\nSGST 9% 900.00\nTotal 11,800.00")
NOTICE_OCR = ("TYPE: NOTICE\nGovernment of India, Goods and Services Tax\nFORM GST ASMT-10\nNotice for "
              "scrutiny of returns for the period October 2026. Reply within 30 days.")
VOICE = "kal do lakh ka maal Ram Traders Goa ja raha hai"


class FakeUpload:
    """Stands in for Lyzr's POST /v3/assets/upload."""

    def __init__(self):
        self.files, self.fail = [], None

    def __call__(self, url, headers, body):
        assert "/v3/assets/upload?" in url and "parser_provider=lyzr_parse" in url and headers["x-api-key"] == "test-key"
        assert headers["Content-Type"].startswith("multipart/form-data; boundary=")
        assert b'name="files"' in body
        if self.fail:
            raise self.fail
        self.files.append(body)
        return {"results": [{"success": True, "asset_id": f"asset-{len(self.files)}", "file_name": "bill.jpg"}],
                "total_files": 1, "successful_uploads": 1, "failed_uploads": 0}


class FakeSTT:
    """Stands in for Groq's and Hugging Face's Whisper."""

    def __init__(self):
        self.text, self.calls = VOICE, []

    def __call__(self, url, headers, data):
        if url == media.GROQ_URL:
            assert headers["Authorization"] == "Bearer test-groq" and b'name="model"' in data and b'name="file"' in data
            self.calls.append("groq")
        else:
            assert url == media.HF_URL + "openai/whisper-large-v3" and headers["Authorization"] == "Bearer test-hf"
            self.calls.append("hf:" + headers["Content-Type"])
        if isinstance(self.text, Exception):
            raise self.text
        return {"text": self.text}


class FakeGemini:
    """Stands in for the Gemini API: answers the photo prompt or the voice prompt."""

    def __init__(self):
        self.photo, self.voice, self.calls = BILL_OCR, VOICE, []

    def __call__(self, url, headers, body):
        assert url.endswith(":generateContent") and headers["x-goog-api-key"] == "test-gemini"
        prompt, blob = body["contents"][0]["parts"]
        self.calls.append(blob["inline_data"]["mime_type"])
        base64.b64decode(blob["inline_data"]["data"], validate=True)
        if isinstance(self.photo, Exception):
            raise self.photo
        text = self.voice if prompt["text"] == media.VOICE_PROMPT else self.photo
        return {"candidates": [{"content": {"parts": [{"text": text}]}}]}


class FakeMeta:
    """Stands in for the Graph API: serves media and records every message sent."""

    def __init__(self):
        self.media = {"img1": (JPEG, "image/jpeg"), "aud1": (OGG, "audio/ogg; codecs=opus"),
                      "pdf1": (PDF, "application/pdf")}
        self.sent, self.buttons = [], []

    def __call__(self, method, url, headers, body=None):
        assert headers["Authorization"] == "Bearer test-token"
        if method == "POST" and url.endswith("/PNID/messages") and body["type"] == "interactive":
            it = body["interactive"]  # reply buttons: the text is kept with the others, the buttons beside it
            assert it["type"] == "button" and len(it["action"]["buttons"]) <= 3 and len(it["body"]["text"]) <= 1024
            self.sent.append((body["to"], it["body"]["text"]))
            self.buttons.append([(b["reply"]["title"], b["reply"]["id"]) for b in it["action"]["buttons"]])
            return {"messages": [{"id": "wamid.out"}]}
        if method == "POST" and url.endswith("/PNID/messages"):
            self.sent.append((body["to"], body["text"]["body"]))
            return {"messages": [{"id": "wamid.out"}]}
        if method == "GET" and url.startswith(whatsapp.GRAPH):
            mid = url.split("/")[-1].split("?")[0]
            data, mime = self.media[mid]
            return {"url": f"https://lookaside.example/{mid}", "mime_type": mime, "file_size": len(data)}
        if method == "GET" and url.startswith("https://lookaside.example/"):
            return self.media[url.rsplit("/", 1)[1]][0]
        raise AssertionError(f"unexpected call {method} {url}")

    def texts(self, to=RAMESH_PHONE):
        return " | ".join(t for p, t in self.sent if p == to)


class FakeTwilio:
    """Stands in for Twilio's REST API: media behind the account password, then a CDN redirect."""
    MEDIA = "https://api.twilio.com/2010-04-01/Accounts/ACtest/Messages/MM1/Media/"

    def __init__(self):
        self.files = {"ME1": (JPEG, "image/jpeg"), "ME2": (OGG, "audio/ogg")}
        self.sent, self.cdn_auth = [], []

    def __call__(self, method, url, headers, form=None):
        if url.startswith("https://cdn.example/"):
            self.cdn_auth.append(headers.get("Authorization"))
            return self.files[url.rsplit("/", 1)[1]][0]
        assert headers["Authorization"] == "Basic " + base64.b64encode(b"ACtest:tw-token").decode()
        if method == "POST" and url.endswith("/Accounts/ACtest/Messages.json"):
            assert form["From"] == "whatsapp:+14155238886"
            self.sent.append((form["To"].replace("whatsapp:+", ""), form["Body"]))
            return {"sid": "SMout"}
        if method == "GET" and url.startswith(self.MEDIA):
            return ("redirect", "https://cdn.example/" + url.rsplit("/", 1)[1])
        raise AssertionError(f"unexpected call {method} {url}")

    def texts(self, to=RAMESH_PHONE):
        return " | ".join(t for p, t in self.sent if p == to)


class FakeD360:
    """Stands in for the 360dialog sandbox API."""

    def __init__(self):
        self.sent, self.webhooks = [], []

    def __call__(self, method, url, headers, body=None):
        assert headers["D360-API-KEY"] == "d360-test-key"
        if url == "https://waba-sandbox.360dialog.io/v1/messages":
            self.sent.append((body.get("to") or body.get("recipient"), body["text"]["body"]))
            return {"messages": [{"id": "wamid.d360"}]}
        if url == "https://waba-sandbox.360dialog.io/v1/configs/webhook":
            self.webhooks.append(body["url"])
            return {"url": body["url"]}
        raise AssertionError(f"unexpected call {method} {url}")


def tw(body="", sender=RAMESH_PHONE, media=(), sid=None):
    f = {"MessageSid": sid or "SM" + os.urandom(6).hex(), "AccountSid": "ACtest", "From": f"whatsapp:+{sender}",
         "To": "whatsapp:+14155238886", "Body": body, "NumMedia": str(len(media)), "ProfileName": "Ramesh"}
    for i, (mid, mime) in enumerate(media):
        f[f"MediaUrl{i}"], f[f"MediaContentType{i}"] = FakeTwilio.MEDIA + mid, mime
    return f


def wa(msg_type, sender=RAMESH_PHONE, msg_id=None, **content):
    m = {"from": sender, "id": msg_id or f"wamid.{os.urandom(6).hex()}", "timestamp": "1764800000",
         "type": msg_type}
    m.update(content)
    return {"object": "whatsapp_business_account", "entry": [{"id": "WABA", "changes": [{"field": "messages",
            "value": {"messaging_product": "whatsapp", "metadata": {"phone_number_id": "PNID"},
                      "contacts": [{"wa_id": sender}], "messages": [m]}}]}]}


ENV = {"BILLBO_AI": "on", "LYZR_API_KEY": "test-key", "LYZR_AGENT_READER_ID": "test-reader",
       "GROQ_API_KEY": "test-groq", "HF_TOKEN": "test-hf", "GEMINI_API_KEY": "test-gemini", "BILLBO_MEDIA_AI": "on",
       "BILLBO_STT": "", "LYZR_UPLOAD_FIELD": "files",
       "WHATSAPP_TOKEN": "test-token", "WHATSAPP_PHONE_NUMBER_ID": "PNID", "WHATSAPP_VERIFY_TOKEN": "verify-me",
       "WHATSAPP_APP_SECRET": SECRET, "WHATSAPP_NUMBERS": f"{RAMESH_PHONE}={RAMESH}, +{FATHIMA_PHONE}={FATHIMA}",
       "TWILIO_ACCOUNT_SID": "ACtest", "TWILIO_AUTH_TOKEN": "tw-token", "TWILIO_WHATSAPP_FROM": "",
       "TWILIO_WEBHOOK_URL": "", "TWILIO_REPLY": "",
       "D360_API_KEY": "d360-test-key", "D360_WEBHOOK_SECRET": "s3cret-path", "D360_USER_IDS": "",
       "D360_LIMIT": "", "D360_BASE": ""}


class ChannelTests(unittest.TestCase):
    def setUp(self):
        self._env = {k: os.environ.get(k) for k in ENV}
        os.environ.update(ENV)
        self._env_file, lyzr.ENV_FILE = lyzr.ENV_FILE, Path(tempfile.mkdtemp()) / "none.env"  # never the real .env
        self.lyzr, self.gemini, self.meta = FakeLyzr(), FakeGemini(), FakeMeta()
        self.twilio = twilio_wa._transport = FakeTwilio()
        self.d360 = dialog360._transport = FakeD360()
        self.upload, self.stt = FakeUpload(), FakeSTT()
        self.lyzr.handlers["reader"] = lambda m: self.reader_answer
        self.reader_answer = BILL_OCR
        lyzr._transport, media._transport, whatsapp._transport = self.lyzr, self.gemini, self.meta
        lyzr._upload_transport, media._raw_transport = self.upload, self.stt
        self._local = media._local_whisper_installed
        media._local_whisper_installed = lambda: False  # tests never load a real Whisper model
        self._sleep = lyzr.time.sleep
        lyzr.time.sleep = lambda s: None
        db.reset()
        dialog360._counter_table()
        db.run("DELETE FROM counters")

    def tearDown(self):
        __import__("billbo.agents.advisor").agents.advisor.wait_early()  # no early answer outlives its test
        lyzr.ENV_FILE = self._env_file
        lyzr._transport, media._transport, whatsapp._transport = lyzr._http_post, media._http_json, whatsapp._http
        twilio_wa._transport = twilio_wa._http
        dialog360._transport = dialog360._http
        lyzr._upload_transport, media._raw_transport = lyzr._http_upload, media._http_raw
        media._local_whisper_installed = self._local
        lyzr.time.sleep = self._sleep
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def assertNothingFiled(self):
        self.assertEqual(db.rows("SELECT * FROM filings"), [])

    # ---------- photos ----------

    def test_whatsapp_bill_photo_is_read_checked_and_saved(self):
        self.lyzr.handlers["intake"] = lambda m: KAVERI
        whatsapp.process(wa("image", image={"id": "img1", "mime_type": "image/jpeg", "caption": "Kaveri bill"}))
        self.assertIn("Saved. Kaveri Tools, ₹11,800", self.meta.texts())
        b = db.one("SELECT * FROM bills WHERE invoice='KT-20'")
        self.assertEqual((b["gst"], b["status"]), (1800, "posted"))  # 900 + 900 added up in code
        # Lyzr: the photo is uploaded, the Photo Reader copies its text, the Intake agent reads that text
        self.assertEqual(self.lyzr.agents_called(), ["reader", "intake"])
        self.assertIn(JPEG, self.upload.files[0])
        self.assertEqual(self.lyzr.bodies[0]["assets"], ["asset-1"])
        agent, msg = self.lyzr.calls[1]
        self.assertIn("Taxable value 10,000.00", msg)
        self.assertIn("Owner's note with the photo: Kaveri bill", msg)
        self.assertEqual(self.gemini.calls, [])  # Gemini is only the fallback
        self.assertTrue(db.one("SELECT * FROM audit WHERE action='photo text copied by lyzr'"))
        self.assertNothingFiled()

    def test_misread_photo_number_is_caught_by_the_rules(self):
        self.lyzr.handlers["intake"] = lambda m: dict(KAVERI, cgst=1000, sgst=1000)  # 20%: not a GST rate
        whatsapp.process(wa("image", image={"id": "img1", "mime_type": "image/jpeg"}))
        self.assertIn("not a known GST rate", self.meta.texts())
        self.assertEqual(db.one("SELECT status FROM bills WHERE invoice='KT-20'")["status"], "needs_review")

    def test_pdf_bill_sent_as_a_document_is_read_too(self):
        self.lyzr.handlers["intake"] = lambda m: KAVERI
        whatsapp.process(wa("document", document={"id": "pdf1", "mime_type": "application/pdf"}))
        self.assertIn("Saved. Kaveri Tools", self.meta.texts())
        self.assertIn(b'filename="bill.pdf"', self.upload.files[0])
        self.assertIn(b"Content-Type: application/pdf", self.upload.files[0])

    def test_lyzr_upload_refused_falls_back_to_gemini(self):
        self.upload.__class__ = type("Refusing", (FakeUpload,), {"__call__": lambda self, u, h, b: {
            "results": [{"success": False, "asset_id": "", "error": {"msg": "bad file"}}], "failed_uploads": 1}})
        self.lyzr.handlers["intake"] = lambda m: KAVERI
        whatsapp.process(wa("image", image={"id": "img1", "mime_type": "image/jpeg"}))
        self.assertIn("Saved. Kaveri Tools", self.meta.texts())
        self.assertEqual((self.gemini.calls, self.lyzr.agents_called()), (["image/jpeg"], ["intake"]))

    def test_lyzr_upload_down_falls_back_to_gemini(self):
        self.upload.fail = urllib.error.URLError("down")
        self.lyzr.handlers["intake"] = lambda m: KAVERI
        whatsapp.process(wa("image", image={"id": "img1", "mime_type": "image/jpeg"}))
        self.assertIn("Saved. Kaveri Tools", self.meta.texts())
        self.assertEqual(self.gemini.calls, ["image/jpeg"])
        self.assertEqual(self.lyzr.agents_called(), ["intake"])

    def test_lyzr_off_and_gemini_down_asks_for_the_photo_again(self):
        os.environ["BILLBO_AI"] = "off"  # no Lyzr, and Gemini is down
        self.gemini.photo = urllib.error.URLError("down")
        whatsapp.process(wa("image", image={"id": "img1", "mime_type": "image/jpeg"}))
        self.assertIn("could not read that photo", self.meta.texts())

    def test_notice_photo_without_lyzr_goes_straight_to_the_accountant(self):
        os.environ["BILLBO_AI"] = "off"  # Lyzr off: Gemini copies the text, the accountant gets it
        self.gemini.photo = NOTICE_OCR
        whatsapp.process(wa("image", image={"id": "img1", "mime_type": "image/jpeg"}))
        self.assertIn("sent this notice to your accountant", self.meta.texts())
        d = db.one("SELECT * FROM drafts WHERE kind='notice_pack'")
        self.assertIn("ASMT-10", json.loads(d["payload"])["text"])
        self.assertEqual(self.lyzr.calls, [])

    def test_bill_photo_without_lyzr_is_sent_to_the_accountant_not_counted(self):
        os.environ["BILLBO_AI"] = "off"
        whatsapp.process(wa("image", image={"id": "img1", "mime_type": "image/jpeg"}))
        self.assertIn("sent it to your accountant to enter. It is not counted yet", self.meta.texts())
        self.assertIsNone(db.one("SELECT * FROM bills WHERE invoice='KT-20'"))
        self.assertEqual(db.one("SELECT status FROM drafts WHERE kind='bill_photo'")["status"], "sent_to_accountant")

    def test_notice_photo_with_lyzr_is_read_and_checked_against_the_copied_text(self):
        self.reader_answer = NOTICE_OCR
        self.lyzr.handlers["notice"] = lambda m: {
            "is_gst_notice": True, "form": "ASMT-10", "issue_date": "2026-11-20", "reply_by": "2026-12-20",
            "amount_demanded": None, "plain_meaning": "The officer found a difference of 99999 rupees.",
            "papers_needed": []}
        whatsapp.process(wa("image", image={"id": "img1", "mime_type": "image/jpeg"}))
        out = self.meta.texts()
        self.assertIn("form ASMT-10", out)
        self.assertNotIn("99999", out)  # a number that is not on the notice is never passed on
        self.assertIn("ASMT-10", self.lyzr.calls[1][1])  # the Notice Helper got the copied text

    def test_photo_of_something_else_is_politely_refused(self):
        self.reader_answer = "TYPE: OTHER: a cat on a scooter"
        whatsapp.process(wa("image", image={"id": "img1", "mime_type": "image/jpeg"}))
        self.assertIn("looks like a cat on a scooter, not a bill", self.meta.texts())
        self.assertEqual(self.lyzr.agents_called(), ["reader"])

    def test_photo_reader_down_asks_for_the_photo_again(self):
        self.upload.fail = urllib.error.URLError("down")
        self.gemini.photo = urllib.error.URLError("down")
        whatsapp.process(wa("image", image={"id": "img1", "mime_type": "image/jpeg"}))
        self.assertIn("could not read that photo", self.meta.texts())
        self.assertEqual(db.one("SELECT COUNT(*) n FROM bills WHERE invoice='KT-20'")["n"], 0)

    def test_media_switched_off_says_so_and_calls_nothing(self):
        os.environ["BILLBO_MEDIA_AI"] = "off"
        whatsapp.process(wa("image", image={"id": "img1", "mime_type": "image/jpeg"}))
        whatsapp.process(wa("audio", audio={"id": "aud1", "mime_type": "audio/ogg; codecs=opus", "voice": True}))
        out = self.meta.texts()
        self.assertIn("cannot read real photos", out)
        self.assertIn("cannot listen to voice notes", out)
        self.assertEqual((self.gemini.calls, self.stt.calls, self.upload.files), ([], [], []))

    # ---------- voice notes ----------

    def test_whatsapp_voice_note_is_transcribed_echoed_and_acted_on(self):
        self.lyzr.handlers["router"] = route("dispatch", amount=200000, buyer="Ram Traders", buyer_state="other")
        whatsapp.process(wa("audio", audio={"id": "aud1", "mime_type": "audio/ogg; codecs=opus", "voice": True}))
        sent = [t for _, t in self.meta.sent]
        self.assertEqual(sent[0], f'I heard: "{VOICE}"')  # the owner sees what was heard first
        self.assertIn("needs an e-way bill", " ".join(sent[1:]))
        self.assertEqual(self.stt.calls, ["hf:audio/ogg"])  # no offline Whisper here, so Hugging Face is next
        self.assertEqual(self.lyzr.calls[0], ("router", VOICE))
        self.assertTrue(db.one("SELECT * FROM audit WHERE action='voice note transcribed by hf'"))
        d = json.loads(db.one("SELECT payload FROM drafts WHERE kind='eway'")["payload"])
        self.assertEqual((d["value"], d["route"]), (200000, "inter"))
        owner_msgs = db.rows("SELECT * FROM messages WHERE owner_id=? AND sender='owner'", (RAMESH,))
        self.assertEqual([m["text"] for m in owner_msgs], ["Voice note (transcript): " + VOICE])
        self.assertNothingFiled()

    def test_voice_falls_back_from_hugging_face_to_groq(self):
        def flaky(url, headers, data):
            if url != media.GROQ_URL:
                raise urllib.error.HTTPError(url, 503, "model loading", {}, None)
            return {"text": VOICE}
        media._raw_transport = flaky
        self.assertEqual(media.transcribe(OGG, "audio/ogg; codecs=opus"), VOICE)
        self.assertEqual(media.STATS["last_voice"], "groq")

    def test_each_speech_to_text_can_be_chosen(self):
        os.environ["BILLBO_STT"] = "groq"
        self.assertEqual(media.transcribe(OGG, "audio/ogg"), VOICE)
        self.assertEqual(self.stt.calls, ["groq"])
        os.environ["BILLBO_STT"] = "gemini"
        self.assertEqual(media.transcribe(OGG, "audio/ogg"), VOICE)
        self.assertEqual(self.gemini.calls, ["audio/ogg"])

    def test_offline_whisper_on_the_laptop(self):
        class Seg:
            text = " kal do lakh ka maal "
        class Model:
            def __init__(self, size, **kw):
                self.size = size
            def transcribe(self, audio, **kw):
                assert list(audio) == [0.5, -0.25] and kw["task"] == "transcribe"
                return [Seg()], None
        fake = type(sys)("faster_whisper")
        fake.WhisperModel = Model
        sys.modules["faster_whisper"] = fake
        media._local_whisper_installed = lambda: True
        media._local_model = None
        decode = media._decode_16k
        media._decode_16k = lambda data: [0.5, -0.25] if data == OGG else []  # PyAV decoding is tested on its own
        try:
            self.assertEqual(media.voice_readers()[:2], ["local", "hf"])  # offline Whisper comes first
            self.assertEqual(media.transcribe(OGG, "audio/ogg"), "kal do lakh ka maal")
            self.assertEqual(media._local_model.size, "small")
        finally:
            del sys.modules["faster_whisper"]
            media._local_model = None
            media._decode_16k = decode

    def test_audio_decoding_for_whisper(self):
        try:
            import av  # noqa: F401  (comes with faster-whisper; skip where it is not installed)
            import numpy  # noqa: F401
        except ImportError:
            self.skipTest("PyAV not installed")
        import io
        import math
        import struct
        import wave
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:  # 1 s of stereo 22.05 kHz, like an odd recorder might send
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(22050)
            w.writeframes(b"".join(struct.pack("<hh", int(8000 * math.sin(i / 8)), 0) for i in range(22050)))
        audio = media._decode_16k(buf.getvalue())
        self.assertEqual(str(audio.dtype), "float32")
        self.assertTrue(15900 <= len(audio) <= 16100)  # 1 s at 16 kHz, mono
        self.assertLessEqual(float(abs(audio).max()), 1.0)

    def test_hugging_face_402_is_explained_and_falls_back(self):
        def no_credits(url, headers, data):
            if url != media.GROQ_URL:
                raise urllib.error.HTTPError(url, 402, "Payment Required", {}, None)
            return {"text": VOICE}
        media._raw_transport = no_credits
        self.assertEqual(media.transcribe(OGG, "audio/ogg"), VOICE)
        os.environ["BILLBO_STT"] = "hf"
        with self.assertRaisesRegex(media.MediaError, "payment required"):
            media.transcribe(OGG, "audio/ogg")

    def test_silent_voice_note_asks_again(self):
        self.stt.text = ""
        whatsapp.process(wa("audio", audio={"id": "aud1", "mime_type": "audio/ogg"}))
        self.assertIn("could not hear anything", self.meta.texts())
        self.assertEqual(self.lyzr.calls, [])

    def test_voice_answer_resolves_a_pending_question(self):
        self.lyzr.handlers["intake"] = lambda m: dict(KAVERI, confidence=0.6, unclear=["cgst"])
        whatsapp.process(wa("image", image={"id": "img1", "mime_type": "image/jpeg"}))
        self.assertIn("I read the GST amount on KT-20 from Kaveri Tools as ₹1,800", self.meta.texts())
        self.stt.text = "haan bhai sahi hai"
        self.lyzr.handlers["router"] = route("confirm_yes")
        whatsapp.process(wa("audio", audio={"id": "aud1", "mime_type": "audio/ogg"}))
        self.assertIn("Saved. Kaveri Tools", self.meta.texts())
        self.assertEqual(db.one("SELECT status FROM bills WHERE invoice='KT-20'")["status"], "posted")

    # ---------- WhatsApp rules ----------

    def test_text_message_gets_the_same_answer_as_the_web_chat(self):
        whatsapp.process(wa("text", text={"body": "due"}))
        self.assertIn("GSTR-3B", self.meta.texts())
        self.assertEqual(self.lyzr.calls, [])  # one-word commands stay instant and free

    def test_second_linked_number_reaches_its_own_owner(self):
        whatsapp.process(wa("text", sender=FATHIMA_PHONE, text={"body": "plan"}))
        self.assertTrue(self.meta.texts(FATHIMA_PHONE))
        self.assertTrue(db.rows("SELECT * FROM messages WHERE owner_id=? AND sender='owner'", (FATHIMA,)))

    def test_unknown_number_is_ignored_and_never_answered(self):
        whatsapp.process(wa("text", sender=STRANGER, text={"body": "hello"}))
        self.assertEqual(self.meta.sent, [])
        self.assertTrue(db.one("SELECT * FROM audit WHERE action LIKE 'ignored message%'"))

    def test_meta_retry_of_the_same_message_is_handled_once(self):
        self.lyzr.handlers["intake"] = lambda m: KAVERI
        p = wa("image", msg_id="wamid.same", image={"id": "img1", "mime_type": "image/jpeg"})
        whatsapp.process(p)
        whatsapp.process(p)
        self.assertEqual(self.meta.texts().count("Saved. Kaveri Tools"), 1)
        self.assertEqual(len(self.upload.files), 1)

    def test_delivery_receipts_and_stickers(self):
        receipt = {"entry": [{"changes": [{"value": {"statuses": [{"id": "wamid.out", "status": "read"}]}}]}]}
        self.assertEqual(whatsapp.process(receipt), [])
        whatsapp.process(wa("sticker", sticker={"id": "s1"}))
        whatsapp.process(wa("document", document={"id": "x", "mime_type": "application/zip"}))
        self.assertEqual(self.meta.texts().count("I can read bill photos"), 2)

    def test_long_reply_is_split_for_whatsapp(self):
        whatsapp.send_text(RAMESH_PHONE, "x" * 9000)
        self.assertEqual([len(t) for _, t in self.meta.sent], [4000, 4000, 1000])

    def test_webhook_signature_and_verification(self):
        raw = b'{"entry": []}'
        good = "sha256=" + hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()
        self.assertTrue(whatsapp.signature_ok(raw, good))
        self.assertFalse(whatsapp.signature_ok(raw + b" ", good))
        self.assertFalse(whatsapp.signature_ok(raw, ""))
        ok = {"hub.mode": "subscribe", "hub.verify_token": "verify-me", "hub.challenge": "42"}
        self.assertEqual(whatsapp.verify(ok), "42")
        self.assertIsNone(whatsapp.verify(dict(ok, **{"hub.verify_token": "wrong"})))

    def test_meta_delivery_failure_is_logged(self):
        locked = {"entry": [{"changes": [{"value": {"statuses": [{
            "id": "wamid.out", "status": "failed", "recipient_id": RAMESH_PHONE,
            "errors": [{"code": 131031, "title": "Business Account locked"}]}]}}]}]}
        self.assertEqual(whatsapp.process(locked), [])
        a = db.one("SELECT * FROM audit WHERE action='Meta could not deliver a reply'")
        self.assertEqual((a["owner_id"], a["detail"]), (RAMESH, "131031 Business Account locked"))

    # ---------- WhatsApp through Twilio ----------

    def test_twilio_text_photo_and_voice_get_the_same_answers(self):
        self.lyzr.handlers.update(intake=lambda m: KAVERI, router=route("due"))
        twilio_wa.process(tw("Kaveri bill", media=[("ME1", "image/jpeg")]))
        twilio_wa.process(tw(media=[("ME2", "audio/ogg")]))
        twilio_wa.process(tw("due"))
        sent = self.twilio.texts()
        self.assertIn("Saved. Kaveri Tools, ₹11,800", sent)
        self.assertIn("I heard:", sent)
        self.assertIn("GSTR-3B", sent)
        self.assertEqual(self.meta.sent, [])  # replies go back the way the message came
        self.assertEqual(self.twilio.cdn_auth, [None, None])  # the Twilio password never goes to the CDN
        self.assertEqual(self.lyzr.calls[1][0], "intake")
        self.assertIn("Owner's note with the photo: Kaveri bill", self.lyzr.calls[1][1])

    # ---------- tap-to-answer buttons ----------

    def test_meta_question_has_reply_buttons_and_a_tap_answers_it(self):
        self.lyzr.handlers["intake"] = lambda m: dict(KAVERI, confidence=0.6, unclear=["cgst"])
        whatsapp.process(wa("image", image={"id": "img1", "mime_type": "image/jpeg"}))
        self.assertEqual(self.meta.buttons, [[("Yes, that's right", "reply:yes")]])
        before = len(self.lyzr.calls)
        whatsapp.process(wa("interactive", interactive={"type": "button_reply", "button_reply": {
            "id": "reply:yes", "title": "Yes, that's right"}}))
        self.assertIn("Saved. Kaveri Tools", self.meta.texts())
        self.assertNotIn("router", [a for a, _ in self.lyzr.calls[before:]])  # the tap needed no AI
        self.assertEqual(db.one("SELECT status FROM bills WHERE invoice='KT-20'")["status"], "posted")

    def test_more_buttons_than_meta_allows_go_as_text(self):
        whatsapp.process(wa("text", text={"body": "help"}))  # five menu buttons: Meta takes three
        self.assertEqual(self.meta.buttons, [])
        self.assertIn("'credit'", self.meta.texts())
        self.assertNotIn("Reply:", self.meta.texts())  # the menu already names every word

    def test_routes_without_buttons_get_the_words_to_type(self):
        self.lyzr.handlers.update(intake=lambda m: dict(KAVERI, direction="", ask_back="Did you buy these goods "
                                                        "from Kaveri Tools, or sell them?"), router=route("help"))
        twilio_wa.process(tw("Kaveri bill", media=[("ME1", "image/jpeg")]))
        self.assertIn("Reply: bought / sold", self.twilio.texts())
        twilio_wa.process(tw("sold"))
        self.assertIn("Saved. Kaveri Tools", self.twilio.texts())
        self.assertEqual(whatsapp.options_line("Is that right? (yes / no)", orch.YES_NO), "")
        self.assertEqual(whatsapp.options_line("Did you buy it?", orch.DIRECTION), "\n\nReply: bought / sold")
        self.assertEqual(whatsapp.options_line("Hello", None), "")

    def test_every_question_billbo_waits_on_carries_buttons_it_understands(self):
        """Each button's reply is a word _resolve_pending already accepts, so a tap never needs the AI."""
        for state, buttons in ((dict(type="buyer_state", value=30000), orch.BUYER_STATE),
                               (dict(type="reminder", gstin="29KLMNO9876P1Z3", supplier="Kaveri Tools"), orch.YES_NO)):
            for b in buttons:
                db.set_pending(RAMESH, state)
                self.assertIsNotNone(orch._resolve_pending(orch.owner_row(RAMESH), b["reply"]), b)
                self.assertIsNone(db.get_pending(RAMESH))
        for b in orch.DIRECTION:
            self.assertTrue(orch.re.search(r"\b(bought|sold)\b", b["reply"]))
        orch.handle(RAMESH, "text", "kal 30000 ka order ja raha hai")
        row = db.one("SELECT buttons FROM messages WHERE owner_id=? ORDER BY id DESC LIMIT 1", (RAMESH,))
        self.assertEqual(json.loads(row["buttons"]), orch.BUYER_STATE)  # stored for the web chat

    def test_twilio_unknown_number_retry_and_unsupported(self):
        twilio_wa.process(tw("due", sender=STRANGER))
        self.assertEqual(self.twilio.sent, [])
        f = tw("hello")
        twilio_wa.process(f)
        twilio_wa.process(f)  # Twilio retried the same message
        self.assertEqual(len(self.twilio.sent), 1)
        twilio_wa.process(tw(media=[("ME9", "application/zip")]))
        self.assertIn("I can read bill photos", self.twilio.texts())
        twilio_wa.process({"MessageStatus": "undelivered", "To": f"whatsapp:+{RAMESH_PHONE}",
                           "ErrorCode": "63016", "MessageSid": "SMx"})
        self.assertTrue(db.one("SELECT 1 FROM audit WHERE action='Twilio could not deliver a reply'"))

    def test_twilio_long_reply_is_split(self):
        twilio_wa.send_text(RAMESH_PHONE, "y" * 3200)
        self.assertEqual([len(t) for _, t in self.twilio.sent], [1500, 1500, 200])

    def test_twilio_signature(self):
        url, f = "https://example.ngrok-free.dev/webhook/twilio", tw("due")
        good = twilio_wa.expected_signature(url, f, "tw-token")
        self.assertTrue(twilio_wa.signature_ok(url, f, good))
        self.assertFalse(twilio_wa.signature_ok(url, dict(f, Body="pay"), good))
        self.assertFalse(twilio_wa.signature_ok(url + "x", f, good))
        self.assertFalse(twilio_wa.signature_ok(url, f, ""))
        # Twilio's own documented example
        doc = {"CallSid": "CA1234567890ABCDE", "Caller": "+12349013030", "Digits": "1234", "From": "+12349013030",
               "To": "+18005551212"}
        self.assertEqual(twilio_wa.expected_signature("https://mycompany.com/myapp.php?foo=1&bar=2", doc,
                                                      "12345"), "0/KCTR6DLpKmkAf8muzZqo1nDgQ=")

    def test_bill_addressed_to_the_owner_is_a_purchase_without_asking(self):
        self.reader_answer = BILL_OCR + "\nBill to: Ramesh Plastics Trading, GSTIN: 29RAMES1234R1Z8"
        undecided = dict(KAVERI, direction="", ask_back="Did you buy these goods from Kaveri Tools, or sell them "
                                                         "to Ramesh Plastics Trading?")
        self.lyzr.handlers["intake"] = lambda m: undecided
        whatsapp.process(wa("image", image={"id": "img1", "mime_type": "image/jpeg"}))
        self.assertIn("Saved. Kaveri Tools, ₹11,800", self.meta.texts())
        self.assertNotIn("Did you buy", self.meta.texts())
        self.assertEqual(db.one("SELECT direction FROM bills WHERE invoice='KT-20'")["direction"], "purchase")
        self.assertIn("GSTIN 29RAMES1234R1Z8", self.lyzr.calls[1][1])  # the agent is told who the owner is

    def test_purchase_or_sale_question_is_remembered_and_answered(self):
        self.lyzr.handlers["intake"] = lambda m: dict(KAVERI, direction="")
        self.lyzr.handlers["router"] = route("help")
        whatsapp.process(wa("image", image={"id": "img1", "mime_type": "image/jpeg"}))
        self.assertIn("bought or sold", self.meta.texts())
        self.assertEqual(db.get_pending(RAMESH)["type"], "direction")
        whatsapp.process(wa("text", text={"body": "maine kharida"}))
        self.assertIn("Saved. Kaveri Tools, ₹11,800", self.meta.texts())
        self.assertNotEqual((db.get_pending(RAMESH) or {}).get("type"), "direction")  # next: the usual follow-up
        self.assertEqual(db.one("SELECT direction FROM bills WHERE invoice='KT-20'")["direction"], "purchase")

    def test_owner_given_as_the_party_is_not_trusted(self):
        self.lyzr.handlers["intake"] = lambda m: dict(KAVERI, party="Ramesh Plastics Trading",
                                                      party_gstin="29RAMES1234R1Z8")
        whatsapp.process(wa("image", image={"id": "img1", "mime_type": "image/jpeg"}))
        self.assertIn("could not read the party", self.meta.texts())
        self.assertEqual(db.rows("SELECT * FROM bills WHERE invoice='KT-20'"), [])

    def test_direction_from_where_the_owners_gstin_sits(self):
        owner = {"gstin": "29RAMES1234R1Z8"}
        self.assertEqual(intake.infer_direction("KAVERI TOOLS GSTIN 29KLMNO9876P1Z3 ... Bill to GSTIN "
                                                "29RAMES1234R1Z8", owner), "purchase")
        self.assertEqual(intake.infer_direction("Ramesh Plastics GSTIN: 29RAMES1234R1Z8 Bill to Ram Traders "
                                                "30ABCDE1234F1Z5", owner), "sale")
        self.assertIsNone(intake.infer_direction("KAVERI TOOLS GSTIN 29KLMNO9876P1Z3", owner))
        self.assertIsNone(intake.infer_direction("anything", {"gstin": ""}))

    def test_short_typed_notice_naming_its_form_is_read_at_once(self):
        self.lyzr.handlers["router"] = route("notice")
        self.lyzr.handlers["notice"] = lambda m: {
            "is_gst_notice": True, "form": "ASMT-10", "issue_date": None, "reply_by": None,
            "amount_demanded": None, "plain_meaning": "The officer wants to check your October return.",
            "papers_needed": []}
        dialog360.process(wa("text", text={"body": "GST notice aaya hai, FORM GST ASMT-10, October return, "
                                                   "30 din mein reply. Kya karu?"}))
        out = self.d360.sent[0][1]
        self.assertNotIn("Please send the notice", out)
        self.assertIn("ASMT-10", out)
        self.assertEqual(self.lyzr.agents_called(), ["router", "notice"])

    def test_after_asking_for_the_notice_the_next_message_is_the_notice(self):
        self.lyzr.handlers["router"] = route("notice")
        self.lyzr.handlers["notice"] = lambda m: {
            "is_gst_notice": True, "form": "DRC-01", "issue_date": None, "reply_by": None,
            "amount_demanded": None, "plain_meaning": "A demand notice.", "papers_needed": []}
        dialog360.process(wa("text", text={"body": "notice aaya hai"}))
        self.assertIn("Please send the notice", self.d360.sent[0][1])
        self.assertEqual(db.get_pending(RAMESH), {"type": "notice_text"})
        dialog360.process(wa("text", text={"body": "Form GST DRC-01, summary of show cause notice, tax 12000"}))
        self.assertIn("DRC-01", self.d360.sent[1][1])
        self.assertIsNone(db.get_pending(RAMESH))
        # a short reply after the question is routed as usual and the question is dropped
        dialog360.process(wa("text", text={"body": "notice aaya hai"}))
        self.lyzr.handlers["router"] = route("due")
        dialog360.process(wa("text", text={"body": "due"}))
        self.assertIn("GSTR-3B", self.d360.sent[3][1])
        self.assertIsNone(db.get_pending(RAMESH))

    # ---------- WhatsApp through the 360dialog sandbox ----------

    def test_360dialog_text_gets_one_combined_message(self):
        self.lyzr.handlers.update(router=route("dispatch", amount=200000, buyer="Ram Traders", buyer_state="other"))
        dialog360.process(wa("text", text={"body": "kal do lakh ka maal Ram Traders Goa ja raha hai"}))
        dialog360.process(wa("text", text={"body": "due"}))
        self.assertEqual(len(self.d360.sent), 2)  # one message per answer: the sandbox allows 25 in all
        self.assertEqual(self.d360.sent[0][0], RAMESH_PHONE)
        self.assertIn("e-way bill", self.d360.sent[0][1])
        self.assertEqual(dialog360.used(), 2)
        self.assertEqual(self.meta.sent, [])

    def test_360dialog_photo_and_voice_point_to_the_web_chat(self):
        dialog360.process(wa("image", image={"id": "img1", "mime_type": "image/jpeg"}))
        dialog360.process(wa("audio", audio={"id": "aud1", "mime_type": "audio/ogg"}))
        self.assertEqual([t for _, t in self.d360.sent], [dialog360.NO_MEDIA] * 2)
        self.assertEqual(self.upload.files, [])  # nothing was fetched or read

    def test_360dialog_unknown_number_and_retry(self):
        dialog360.process(wa("text", sender=STRANGER, text={"body": "due"}))
        p = wa("text", text={"body": "due"})
        dialog360.process(p)
        dialog360.process(p)
        self.assertEqual(len(self.d360.sent), 1)

    def test_360dialog_stops_at_the_sandbox_limit_and_survives_a_reset(self):
        os.environ["D360_LIMIT"] = "2"
        for _ in range(3):
            dialog360.process(wa("text", text={"body": "due"}))
        self.assertEqual(len(self.d360.sent), 2)
        self.assertTrue(db.one("SELECT 1 FROM audit WHERE action LIKE 'not sent: the sandbox%'"))
        db.reset()  # a demo reset must not forget how many sandbox messages are used
        self.assertEqual(dialog360.used(), 2)

    def test_360dialog_business_scoped_user_id(self):
        os.environ["D360_USER_IDS"] = "IN.555=1"
        p = wa("text", text={"body": "due"})
        m = p["entry"][0]["changes"][0]["value"]["messages"][0]
        m["from_user_id"] = "IN.555"
        del m["from"]
        dialog360.process(p)
        self.assertEqual(self.d360.sent[0][0], "IN.555")

    def test_360dialog_setup_makes_a_secret_and_sets_the_webhook(self):
        os.environ.pop("D360_WEBHOOK_SECRET")
        lyzr.ENV_FILE.write_text("D360_API_KEY=d360-test-key\n", encoding="utf-8")
        url = dialog360.setup("https://demo.ngrok-free.dev")
        secret = dialog360.config()["secret"]
        self.assertGreater(len(secret), 16)
        self.assertEqual(self.d360.webhooks, [url])
        self.assertEqual(url, "https://demo.ngrok-free.dev/webhook/360dialog/" + secret)
        self.assertEqual(dialog360.used(), 0)  # setting the webhook is not a message
        os.environ["D360_WEBHOOK_SECRET"] = "s3cret-path"


class ServerTests(ChannelTests.__base__):
    """The real HTTP server on a free port: Meta's webhook calls and the web chat's upload button."""

    @classmethod
    def setUpClass(cls):
        cls.httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.url = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    setUp, tearDown = ChannelTests.setUp, ChannelTests.tearDown

    def call(self, path, body=None, headers=None, method=None):
        req = urllib.request.Request(self.url + path, data=body, headers=headers or {}, method=method)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()

    def post_webhook(self, payload, secret=SECRET):
        raw = json.dumps(payload).encode()
        sig = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
        return self.call("/webhook/whatsapp", raw, {"Content-Type": "application/json",
                                                    "X-Hub-Signature-256": sig}, "POST")

    def test_meta_subscription_check(self):
        self.assertEqual(self.call("/webhook/whatsapp?hub.mode=subscribe&hub.verify_token=verify-me"
                                   "&hub.challenge=1158201444"), (200, "1158201444"))
        self.assertEqual(self.call("/webhook/whatsapp?hub.mode=subscribe&hub.verify_token=nope&hub.challenge=1")[0],
                         403)

    def test_forged_webhook_is_rejected(self):
        code, _ = self.post_webhook(wa("text", text={"body": "due"}), secret="not-the-secret")
        self.assertEqual(code, 403)
        whatsapp.wait_idle(timeout=60)
        self.assertEqual(self.meta.sent, [])

    def test_photo_voice_and_text_through_the_webhook_together(self):
        self.lyzr.handlers.update(intake=lambda m: KAVERI,
                                  router=route("dispatch", amount=200000, buyer="Ram Traders", buyer_state="other"))
        for p in (wa("image", image={"id": "img1", "mime_type": "image/jpeg"}),
                  wa("audio", audio={"id": "aud1", "mime_type": "audio/ogg; codecs=opus", "voice": True}),
                  wa("text", text={"body": "due"})):
            self.assertEqual(self.post_webhook(p), (200, "ok"))
        self.assertTrue(whatsapp.wait_idle(timeout=60))  # slow disks (a synced Windows folder) need time
        sent = self.meta.texts()
        self.assertLess(sent.index("Saved. Kaveri Tools"), sent.index("I heard:"))  # handled in order
        self.assertLess(sent.index("needs an e-way bill"), sent.index("GSTR-3B"))
        # The web chat and the accountant's dashboard see the same conversation and bill.
        code, body = self.call(f"/api/messages?owner_id={RAMESH}&after=0")
        self.assertIn("Bill photo (text read from the photo)", body)
        self.assertIn("Voice note (transcript)", body)
        detail = json.loads(self.call(f"/api/client?owner_id={RAMESH}")[1])
        self.assertTrue(any(b["invoice"] == "KT-20" for b in detail["purchases"]))
        self.assertEqual(detail["filings"], [])

    def test_web_chat_upload_and_recording(self):
        self.lyzr.handlers.update(intake=lambda m: KAVERI, router=route("due"))
        photo = json.dumps({"owner_id": RAMESH, "kind": "photo", "mime": "image/jpeg",
                            "data": base64.b64encode(JPEG).decode()}).encode()
        code, body = self.call("/api/media", photo, {"Content-Type": "application/json"}, "POST")
        self.assertEqual(code, 200)
        self.assertIn("Saved. Kaveri Tools", body)
        voice = json.dumps({"owner_id": RAMESH, "kind": "audio", "mime": "audio/wav",
                            "data": base64.b64encode(b"RIFF fake wav").decode()}).encode()
        code, body = self.call("/api/media", voice, {"Content-Type": "application/json"}, "POST")
        self.assertIn("I heard", body)
        self.assertEqual((len(self.upload.files), self.stt.calls), (1, ["hf:audio/wav"]))
        self.assertEqual(self.meta.sent, [])  # web chat replies stay in the web chat
        bad = json.dumps({"owner_id": RAMESH, "kind": "photo", "data": "not base64!"}).encode()
        self.assertEqual(self.call("/api/media", bad, {"Content-Type": "application/json"}, "POST")[0], 400)

    def post_twilio(self, fields, token="tw-token", host="demo.ngrok-free.dev"):
        raw = urllib.parse.urlencode(fields).encode()
        sig = twilio_wa.expected_signature(f"https://{host}/webhook/twilio", fields, token)
        return self.call("/webhook/twilio", raw, {"Content-Type": "application/x-www-form-urlencoded",
                                                  "X-Twilio-Signature": sig, "Host": host,
                                                  "X-Forwarded-Proto": "https"}, "POST")

    def test_twilio_replies_ride_on_the_webhook_answer(self):
        # A Twilio trial account refuses free text through the API (21654), so replies go in the TwiML.
        self.lyzr.handlers.update(intake=lambda m: KAVERI, router=route("due"))
        code, body = self.post_twilio(tw("Kaveri bill", media=[("ME1", "image/jpeg")]))
        self.assertEqual(code, 200)
        self.assertIn("<Message>Saved. Kaveri Tools", body)
        code, body = self.post_twilio(tw("due & <soon>"))
        self.assertIn("GSTR-3B", body)
        self.assertEqual(self.twilio.sent, [])  # nothing through the Messages API
        self.assertEqual(self.post_twilio(tw("due"), token="forged")[0], 403)

    def test_slow_answer_is_kept_for_the_next_message(self):
        gate, real = threading.Event(), orch.handle
        self.lyzr.handlers["router"] = route("due")

        def slow(*a, **k):
            gate.wait(5)
            return real(*a, **k)
        orch.handle = slow
        try:
            body = twilio_wa.answer(tw("due"), budget=0.2)
            self.assertIn("Working on it", body)
            self.assertNotIn("GSTR-3B", body)
            orch.handle = real
            gate.set()
            time.sleep(1)
        finally:
            orch.handle = real
        body = twilio_wa.answer(tw("ok"))
        self.assertLess(body.index("GSTR-3B"), body.rindex("<Message>"))  # the late answer comes first
        self.assertEqual(twilio_wa.twiml(["a < b & c"]),
                         '<?xml version="1.0" encoding="UTF-8"?><Response><Message>a &lt; b &amp; c</Message></Response>')

    def test_twilio_api_reply_mode_for_paid_accounts(self):
        os.environ["TWILIO_REPLY"] = "api"
        self.lyzr.handlers.update(intake=lambda m: KAVERI, router=route("due"))
        code, body = self.post_twilio(tw(media=[("ME1", "image/jpeg")]))
        self.assertEqual((code, "<Message>" in body), (200, False))
        self.assertEqual(self.post_twilio(tw("due"))[0], 200)
        self.assertTrue(whatsapp.wait_idle(timeout=60))
        self.assertLess(self.twilio.texts().index("Saved. Kaveri Tools"), self.twilio.texts().index("GSTR-3B"))
        before = len(self.twilio.sent)
        self.assertEqual(self.post_twilio(tw("due"), token="forged")[0], 403)
        whatsapp.wait_idle(timeout=60)
        self.assertEqual(len(self.twilio.sent), before)

    def test_360dialog_webhook_needs_the_secret(self):
        raw = json.dumps(wa("text", text={"body": "due"})).encode()
        h = {"Content-Type": "application/json"}
        self.assertEqual(self.call("/webhook/360dialog/wrong", raw, h, "POST")[0], 403)
        self.assertEqual(self.call("/webhook/360dialog", raw, h, "POST")[0], 403)
        self.assertEqual(self.call("/webhook/360dialog/s3cret-path", raw, h, "POST"), (200, "ok"))
        self.assertTrue(whatsapp.wait_idle(timeout=60))
        self.assertEqual(len(self.d360.sent), 1)
        self.assertIn("GSTR-3B", self.d360.sent[0][1])

    def test_status_shows_all_three_channels(self):
        s = json.loads(self.call("/api/ai")[1])
        self.assertTrue(s["enabled"] and s["whatsapp"]["enabled"])
        self.assertEqual(s["media"]["photos"], ["lyzr", "gemini"])
        self.assertEqual(s["media"]["voice"][:2], ["hf", "groq"])
        self.assertEqual(s["whatsapp"]["numbers"], 2)
        self.assertTrue(s["twilio"]["enabled"])
        self.assertEqual((s["dialog360"]["enabled"], s["dialog360"]["limit"]), (True, 25))
        self.assertNotIn("s3cret", json.dumps(s))


if __name__ == "__main__":
    unittest.main()
