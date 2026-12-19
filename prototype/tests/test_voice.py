"""Voice replies: Billbo answers a voice note with a short voice message too (billbo/voice.py).
The voices (Sarvam, Google), Telegram, Meta and Lyzr are fakes: no network, no audio tools. Run from the
prototype folder:  python -m unittest discover -s tests"""
import base64
import os
import unittest
import urllib.error

import test_channels as tc  # a module, so its test classes are not collected twice
import test_telegram as tt
from test_lyzr import route

from billbo import db, telegram, voice, webapi, whatsapp, workspace
from billbo.agents import orchestrator as orch

RAMESH, FATHIMA = tc.RAMESH, tc.FATHIMA
MP3 = b"ID3\x04" + b"\x00" * 200       # what Sarvam sends (asked for MP3)
OGG_OPUS = b"OggS" + b"\x01" * 200     # what Google sends, and what a converter makes
WAV = b"RIFF\x00\x00\x00\x00WAVEfmt " + b"\x00" * 200
TTS_ENV = ("SARVAM_API_KEY", "GOOGLE_TTS_API_KEY", "BILLBO_TTS")


class FakeTTS:
    """Stands in for Sarvam's and Google's text-to-speech."""

    def __init__(self):
        self.calls, self.fail = [], set()

    def __call__(self, url, headers, body):
        if url == voice.SARVAM_URL:
            assert headers["api-subscription-key"] == "test-sarvam" and body["output_audio_codec"] == "mp3"
            who, text, lang, answer = "sarvam", body["text"], body["language_code"], {"audios": [base64.b64encode(MP3).decode()]}
        elif url == voice.GOOGLE_URL:
            assert headers["x-goog-api-key"] == "test-google" and body["audioConfig"]["audioEncoding"] == "OGG_OPUS"
            who, text, lang = "google", body["input"]["text"], body["voice"]["languageCode"]
            answer = {"audioContent": base64.b64encode(OGG_OPUS).decode()}
        else:
            raise AssertionError("unexpected voice call " + url)
        self.calls.append((who, lang, text))
        if who in self.fail:
            raise urllib.error.URLError("busy")
        return answer


class FakeTelegramWithVoice(tt.FakeTelegram):
    def __init__(self):
        super().__init__()
        self.voices, self.order = [], []

    def __call__(self, method, url, body=None, timeout=None):
        name = url[len(self.BOT):] if url.startswith(self.BOT) else ""
        if name in ("sendVoice", "sendAudio", "sendDocument"):
            assert isinstance(body, voice.Form)
            field, filename, mime, data = body.file
            self.voices.append((name, str(body.fields["chat_id"]), field, mime, data))
            self.order.append("voice")
            return {"ok": True, "result": {"message_id": 9}}
        if name == "sendMessage":
            self.order.append("text")
        return super().__call__(method, url, body, timeout)


class FakeMetaWithMedia(tc.FakeMeta):
    def __init__(self):
        super().__init__()
        self.uploads, self.audio = [], []

    def __call__(self, method, url, headers, body=None):
        if method == "POST" and url.endswith("/PNID/media"):
            assert headers["Authorization"] == "Bearer test-token" and isinstance(body, voice.Form)
            assert body.fields == {"messaging_product": "whatsapp", "type": body.file[2]}
            self.uploads.append(body.file)
            return {"id": "media-77"}
        if method == "POST" and url.endswith("/PNID/messages") and body.get("type") == "audio":
            self.audio.append((body["to"], body["audio"]["id"]))
            return {"messages": [{"id": "wamid.voice"}]}
        return super().__call__(method, url, headers, body)


class VoiceBase(unittest.TestCase):
    def setUp(self):
        tc.ChannelTests.setUp(self)
        self._tts_env = {k: os.environ.get(k) for k in TTS_ENV}
        for k in TTS_ENV:
            os.environ.pop(k, None)
        self.tts = voice._transport = FakeTTS()
        self._transcoders, voice._transcoders = voice._transcoders, lambda: []  # no ffmpeg/PyAV in tests
        voice._resting.clear()

    def tearDown(self):
        voice._transport, voice._transcoders = voice._http_json, self._transcoders
        voice._resting.clear()
        for k, v in self._tts_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        tc.ChannelTests.tearDown(self)

    def keys(self, sarvam=True, google=True, order=""):
        os.environ["SARVAM_API_KEY"] = "test-sarvam" if sarvam else ""
        os.environ["GOOGLE_TTS_API_KEY"] = "test-google" if google else ""
        os.environ["BILLBO_TTS"] = order

    def audits(self, like):
        return [r["action"] for r in db.rows("SELECT action FROM audit WHERE action LIKE ? ORDER BY id", (like,))]


class SpeechTextTests(unittest.TestCase):
    def test_markdown_links_and_emoji_are_not_read_out(self):
        said = voice.speakable("**Saved.** See [the guide](https://x.example/g) 🙂\n- one\n- two")
        self.assertEqual(said, "Saved. See the guide.")

    def test_rupees_are_said_the_indian_way_in_the_reply_language(self):
        self.assertEqual(voice.speakable("Saved. Kaveri Tools, ₹1,18,500.50 in all."),
                         "Saved. Kaveri Tools, 1 lakh 18 thousand 500 rupees and 50 paise in all.")
        self.assertEqual(voice.speakable("Pay Rs. 2,000 today."), "Pay 2 thousand rupees today.")
        self.assertEqual(voice.speakable("आपका GST ₹11,800 है।"), "आपका GST 11 हज़ार 800 रुपये है।")
        self.assertEqual(voice.speakable("ನಿಮ್ಮ GST ₹3,00,000."), "ನಿಮ್ಮ GST 3 ಲಕ್ಷ ರೂಪಾಯಿ.")

    def test_only_a_short_version_is_spoken(self):
        long = "First sentence here. Second one too. Third is never read. " + "word " * 200
        self.assertEqual(voice.speakable(long), "First sentence here. Second one too.")
        one = voice.speakable("word " * 200)
        self.assertLessEqual(len(one), voice.MAX_SPOKEN + 1)
        self.assertTrue(one.endswith("."))

    def test_language_follows_the_script_of_the_reply(self):
        self.assertEqual(voice.language_of("GSTR-3B: आपका GST ₹5,000 है"), "hi")
        self.assertEqual(voice.language_of("ನಿಮ್ಮ GSTR-3B ಸಿದ್ಧವಾಗಿದೆ"), "kn")
        self.assertEqual(voice.language_of("Your GSTR-3B is due on the 20th."), "en")

    def test_the_heard_echo_is_not_spoken(self):
        replies = [{"text": 'I heard: "due"', "agent": "Voice"}, {"text": "GSTR-3B is due.", "agent": "Returns"}]
        self.assertEqual(voice.to_speak(replies), "GSTR-3B is due.")

    def test_audio_formats_are_recognised(self):
        self.assertEqual([voice.sniff(x) for x in (MP3, OGG_OPUS, WAV, b"junk")],
                         ["audio/mpeg", "audio/ogg", "audio/wav", ""])


class EngineTests(VoiceBase):
    def test_which_voices_are_used(self):
        self.assertEqual(voice.engines(), [])  # nothing set up: text only
        self.keys(google=False)
        self.assertEqual(voice.engines(), ["sarvam"])
        self.keys()
        self.assertEqual(voice.engines(), ["sarvam", "google"])
        self.keys(order="google,sarvam")
        self.assertEqual(voice.engines(), ["google", "sarvam"])
        self.keys(order="off")
        self.assertEqual(voice.engines(), [])
        self.keys(order="gemini")  # Gemini only when asked for (GEMINI_API_KEY is set in these tests)
        self.assertEqual(voice.engines(), ["gemini"])

    def test_a_failing_voice_falls_back_and_then_rests(self):
        self.keys()
        self.tts.fail.add("sarvam")
        data, mime, who = voice.synthesize("Hello.", "kn")
        self.assertEqual((mime, who), ("audio/ogg", "google"))
        self.assertEqual([c[:2] for c in self.tts.calls], [("sarvam", "kn-IN"), ("google", "kn-IN")])
        voice.synthesize("Again.", "en")  # Sarvam is not asked again for a while
        self.assertEqual([c[0] for c in self.tts.calls], ["sarvam", "google", "google"])

    def test_every_voice_failing_is_an_error_not_a_crash(self):
        self.keys()
        self.tts.fail.update({"sarvam", "google"})
        with self.assertRaises(voice.VoiceError):
            voice.synthesize("Hello.", "en")

    def test_local_voice_runs_espeak_with_utf8_text(self):
        os.environ["BILLBO_TTS"] = "local"
        runs = []
        old_run, old_esp = voice._run, voice._espeak
        voice._run = lambda cmd, stdin=None, timeout=60: runs.append((cmd, stdin)) or WAV
        voice._espeak = lambda: "/usr/bin/espeak-ng"
        try:
            data, mime, who = voice.synthesize("ನಮಸ್ಕಾರ", "kn")
        finally:
            voice._run, voice._espeak = old_run, old_esp
        self.assertEqual((mime, who), ("audio/wav", "local"))
        self.assertEqual(runs[0][0][:3], ["/usr/bin/espeak-ng", "-v", "kn"])
        self.assertEqual(runs[0][1], "ನಮಸ್ಕಾರ".encode("utf-8"))


class TelegramVoiceTests(VoiceBase):
    def setUp(self):
        super().setUp()
        self._tg_env = {k: os.environ.get(k) for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHATS")}
        os.environ["TELEGRAM_BOT_TOKEN"] = tt.TOKEN
        os.environ["TELEGRAM_CHATS"] = f"{tt.RAMESH_CHAT}={RAMESH}"
        self.tg = telegram._transport = FakeTelegramWithVoice()
        db.run("DELETE FROM wa_seen")
        self.lyzr.handlers.update(router=route("due"))

    def tearDown(self):
        telegram._transport = telegram._http
        for k, v in self._tg_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        super().tearDown()

    def voice_note(self):
        self.tg.push(voice={"file_id": "vc1", "duration": 4, "mime_type": "audio/ogg"})
        telegram.poll_once(None, wait=0)

    def text(self, body):
        self.tg.push(text=body)
        telegram.poll_once(None, wait=0)

    def test_a_voice_note_gets_text_then_a_short_voice_note(self):
        self.keys(sarvam=False)
        self.voice_note()
        self.assertIn("I heard:", self.tg.texts())
        self.assertEqual(len(self.tg.voices), 1)
        name, chat, field, mime, data = self.tg.voices[0]
        self.assertEqual((name, chat, field, mime, data), ("sendVoice", tt.RAMESH_CHAT, "voice", "audio/ogg", OGG_OPUS))
        self.assertEqual(self.tg.order[-1], "voice")  # the text answer is never kept waiting for the voice
        who, lang, said = self.tts.calls[0]
        self.assertEqual((who, lang), ("google", "en-IN"))
        self.assertNotIn("I heard", said)
        self.assertLessEqual(len(said), voice.MAX_SPOKEN + 1)
        self.assertTrue(self.audits("voice reply sent (google, en)"))

    def test_typed_messages_get_text_only_unless_voice_is_on(self):
        self.keys()
        self.text("due")
        self.assertEqual(self.tg.voices, [])
        self.text("voice on")
        self.assertIn("I will answer by voice too", self.tg.texts())
        self.assertEqual(orch.owner_row(RAMESH)["voice_replies"], "on")
        self.assertEqual(len(self.tg.voices), 1)  # the confirmation itself is spoken
        self.text("due")
        self.assertEqual(len(self.tg.voices), 2)
        self.text("Voice off")
        self.voice_note()
        self.assertEqual(len(self.tg.voices), 2)  # off: not even after a voice note
        self.text("awaaz chalu")
        self.assertEqual(orch.owner_row(RAMESH)["voice_replies"], "on")
        self.text("voice auto")
        self.assertEqual(orch.owner_row(RAMESH)["voice_replies"], "auto")
        commands = ("voice on", "Voice off", "awaaz chalu", "voice auto")
        self.assertFalse([m for _, m in self.lyzr.calls if m.strip().endswith(commands)])  # no AI for commands

    def test_mp3_goes_as_audio_without_a_converter_and_as_a_voice_note_with_one(self):
        self.keys(google=False)
        self.voice_note()
        self.assertEqual(self.tg.voices[-1][:4], ("sendAudio", tt.RAMESH_CHAT, "audio", "audio/mpeg"))
        voice._transcoders = lambda: [lambda data: OGG_OPUS]
        self.voice_note()
        self.assertEqual(self.tg.voices[-1][:4], ("sendVoice", tt.RAMESH_CHAT, "voice", "audio/ogg"))

    def test_hindi_and_kannada_replies_are_spoken_in_their_language(self):
        self.keys(google=False)
        sent = []
        for text in ("GSTR-3B की आख़िरी तारीख 20 है। ₹11,800 तैयार रखें। बाकी कल।", "ನಿಮ್ಮ ಕ್ರೆಡಿಟ್ ₹2,500 ಸುರಕ್ಷಿತ."):
            self.assertTrue(voice.reply_by_voice(RAMESH, [{"text": text, "agent": "Returns"}], True,
                                                 lambda data, mime: sent.append(mime) or True))
        self.assertEqual([c[1:] for c in self.tts.calls],
                         [("hi-IN", "GSTR-3B की आख़िरी तारीख 20 है। 11 हज़ार 800 रुपये तैयार रखें।"),
                          ("kn-IN", "ನಿಮ್ಮ ಕ್ರೆಡಿಟ್ 2 ಸಾವಿರ 500 ರೂಪಾಯಿ ಸುರಕ್ಷಿತ.")])
        self.assertEqual(sent, ["audio/mpeg", "audio/mpeg"])

    def test_no_voice_set_up_means_text_only_and_no_errors(self):
        self.voice_note()
        self.assertIn("I heard:", self.tg.texts())
        self.assertEqual(self.tg.voices, [])
        self.assertEqual(self.tts.calls, [])
        self.assertEqual(self.audits("%voice reply%"), [])
        self.text("voice on")
        self.assertIn("No voice is set up on this Billbo yet", self.tg.texts())

    def test_voice_failing_still_delivers_the_text(self):
        self.keys()
        self.tts.fail.update({"sarvam", "google"})
        self.voice_note()
        self.assertIn("I heard:", self.tg.texts())
        self.assertEqual(self.tg.voices, [])
        self.assertTrue(self.audits("no voice reply, text only"))


class WhatsAppVoiceTests(VoiceBase):
    def setUp(self):
        super().setUp()
        self.meta = whatsapp._transport = FakeMetaWithMedia()

    def test_voice_note_is_answered_with_an_uploaded_audio_message(self):
        self.keys(sarvam=False)
        self.lyzr.handlers["router"] = route("due")
        whatsapp.process(tc.wa("audio", audio={"id": "aud1", "mime_type": "audio/ogg; codecs=opus", "voice": True}))
        self.assertIn("I heard:", self.meta.texts())
        self.assertEqual([u[2] for u in self.meta.uploads], ["audio/ogg"])
        self.assertEqual(self.meta.audio, [(tc.RAMESH_PHONE, "media-77")])

    def test_wav_cannot_go_to_whatsapp_so_text_only(self):
        os.environ["BILLBO_TTS"] = "local"
        old = voice._ENGINE_FN["local"]
        voice._ENGINE_FN["local"] = lambda text, lang: WAV
        voice._available_old, voice._available = voice._available, lambda: {"sarvam": False, "google": False,
                                                                            "gemini": False, "local": True}
        try:
            self.lyzr.handlers["router"] = route("due")
            whatsapp.process(tc.wa("audio", audio={"id": "aud1", "mime_type": "audio/ogg", "voice": True}))
        finally:
            voice._ENGINE_FN["local"], voice._available = old, voice._available_old
        self.assertIn("I heard:", self.meta.texts())
        self.assertEqual((self.meta.uploads, self.meta.audio), ([], []))
        self.assertTrue(db.one("SELECT 1 FROM audit WHERE action='voice reply skipped'"))

    def test_routes_without_audio_stay_text_only(self):
        self.keys()
        sent = []
        whatsapp.handle_message({"from": tc.RAMESH_PHONE, "id": "x-1", "type": "text", "text": {"body": "voice on"}},
                                send=lambda to, t: sent.append(t))  # e.g. Twilio, 360dialog: no send_voice
        self.assertIn("I will answer by voice too", sent[0])
        self.assertEqual(self.tts.calls, [])


class WebVoiceTests(VoiceBase):
    def setUp(self):
        super().setUp()
        self.token = workspace.sign_in("owner", RAMESH)

    def test_web_chat_voice_note_gets_a_player_clip(self):
        self.keys(sarvam=False)
        self.lyzr.handlers["router"] = route("due")
        code, out, _ = webapi.route("POST", "/api/v2/chat/media", {}, {"kind": "audio", "mime": "audio/wav",
                                    "data": base64.b64encode(WAV).decode()}, self.token)
        self.assertEqual(code, 200)
        mid = out["voice"]
        self.assertTrue(mid)
        last = db.one("SELECT * FROM messages WHERE owner_id=? ORDER BY id DESC LIMIT 1", (RAMESH,))
        self.assertEqual((last["id"], last["sender"], last["voice"]), (mid, "billbo", 1))
        code, payload, _ = webapi.route("GET", f"/api/v2/voice/{mid}", {}, {}, self.token)
        self.assertEqual((code, payload), (200, (OGG_OPUS, "audio/ogg")))
        other = workspace.sign_in("owner", FATHIMA)
        self.assertEqual(webapi.route("GET", f"/api/v2/voice/{mid}", {}, {}, other)[0], 403)
        self.assertEqual(webapi.route("GET", "/api/v2/voice/999999", {}, {}, self.token)[0], 404)

    def test_typed_web_chat_is_text_only_by_default(self):
        self.keys()
        self.lyzr.handlers["router"] = route("due")
        code, out, _ = webapi.route("POST", "/api/v2/chat", {}, {"text": "due"}, self.token)
        self.assertEqual((code, out["voice"]), (200, None))

    def test_workspace_setting_is_saved_per_owner(self):
        code, o, _ = webapi.route("POST", "/api/v2/profile", {}, {"voice_replies": "off"}, self.token)
        self.assertEqual((code, o["voice_replies"]), (200, "off"))
        webapi.route("POST", "/api/v2/profile", {}, {"voice_replies": "loud"}, self.token)  # ignored
        self.assertEqual(orch.owner_row(RAMESH)["voice_replies"], "off")
        self.assertIsNone(orch.owner_row(FATHIMA)["voice_replies"])  # others keep the default (auto)
        self.assertIn("voice", webapi.overview(orch.owner_row(RAMESH)))


if __name__ == "__main__":
    unittest.main()
