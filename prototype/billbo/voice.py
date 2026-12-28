"""Voice replies: when the owner sends a voice note, Billbo also answers with a short voice message.

Many owners would rather listen than read, so the answer is spoken as well as written. The text reply is
always sent first; the voice message is a short extra (the first two sentences, at most about 300
characters), in the reply's own language: Hindi, Kannada or English.

Voices, first one that is set up and answers (BILLBO_TTS=sarvam,google,gemini,local picks and orders them):
  1. Sarvam AI Bulbul (SARVAM_API_KEY; dashboard.sarvam.ai). Made for Indian languages: natural Hindi,
     Kannada and Indian English. Free credits on sign-up. The default choice.
  2. Google Cloud Text-to-Speech (GOOGLE_TTS_API_KEY; an API key with the Text-to-Speech API enabled).
     Has Hindi, Kannada and Indian English voices and sends OGG/Opus, the voice-note format itself.
  3. Gemini speech (GEMINI_API_KEY, the key Billbo may already use for photos). Only when BILLBO_TTS lists
     "gemini": its preview voices have Hindi and English but no Kannada.
  4. On this laptop, free and offline: espeak-ng (Windows installer: github.com/espeak-ng/espeak-ng/releases;
     has Hindi and Kannada, robotic) or the voices that come with Windows (English; Hindi only if the Hindi
     speech pack is installed). Only when BILLBO_TTS lists "local", since these voices sound robotic.
With none of these, Billbo simply replies in text, as before. BILLBO_TTS=off switches voice replies off.

Formats: Telegram and WhatsApp show a real voice note only for OGG/Opus. Google sends that already; other
voices (MP3/WAV) are converted with ffmpeg if it is on the PATH, or with PyAV (installed by
setup_voice.bat with faster-whisper). Without either, Telegram gets an audio file instead, and WhatsApp an
MP3 (a WAV cannot go to WhatsApp, so that voice reply is skipped).

Owner control: type "voice on" (always), "voice off" (never) or "voice auto" (the default: only when the
owner sent a voice note), or choose in the workspace under Business and phone. Saved per owner.

Check:  python -m billbo.voice "Your GST of ₹11,800 is saved." hi
Standard library only (ffmpeg, PyAV and espeak-ng are optional and used only if present).
"""
import base64
import functools
import json
import os
import re
import shutil
import struct
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import uuid

from . import db
from .lyzr import _setting

TIMEOUT = 30
MAX_SPOKEN = 300         # characters read aloud: a short voice message, not the whole answer
MAX_SENTENCES = 2
COOL_DOWN = 300          # seconds a failing voice is skipped, so every reply does not wait on it again
SARVAM_URL = "https://api.sarvam.ai/text-to-speech"
GOOGLE_URL = "https://texttospeech.googleapis.com/v1/text:synthesize"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/"
DEFAULTS = {"SARVAM_TTS_MODEL": "bulbul:v3", "SARVAM_TTS_SPEAKER": "priya",
            "GEMINI_TTS_MODEL": "gemini-2.5-flash-preview-tts", "GEMINI_TTS_VOICE": "Kore"}
LOCALE = {"hi": "hi-IN", "kn": "kn-IN", "en": "en-IN"}
ENGINES = ("sarvam", "google", "gemini", "local")
CHOICES = ("auto", "on", "off")   # owners.voice_replies; empty means auto
OGG = "audio/ogg"
MP3 = "audio/mpeg"
MP4 = "audio/mp4"
NO_VOICE_REPLY = "no voice reply, text only"   # audit line when a reply falls back to text
# What WhatsApp accepts as an audio message (WAV is not on the list).
WHATSAPP_AUDIO = {OGG, MP3, "audio/aac", MP4, "audio/amr"}


class VoiceError(Exception):
    pass


STATS = {"spoken": 0, "failures": 0, "seconds": 0.0, "last": None}
_resting = {}  # engine -> time it may be tried again after a failure


# ---------- which voices are set up ----------

@functools.lru_cache(maxsize=1)
def _espeak():
    return shutil.which("espeak-ng") or shutil.which("espeak")


def _windows_voices():
    return os.name == "nt" and bool(shutil.which("powershell"))


def _available():
    return {"sarvam": bool(_setting("SARVAM_API_KEY")), "google": bool(_setting("GOOGLE_TTS_API_KEY")),
            "gemini": bool(_setting("GEMINI_API_KEY")), "local": bool(_espeak()) or _windows_voices()}


def engines():
    """The voices to try, in order. Gemini and the laptop's own voices only when BILLBO_TTS asks for them."""
    wanted = _setting("BILLBO_TTS").lower().replace(" ", "")
    if wanted in ("off", "0", "false", "no", "none"):
        return []
    have = _available()
    if wanted:
        return [e for e in dict.fromkeys(wanted.split(",")) if e in ENGINES and have[e]]
    return [e for e in ("sarvam", "google") if have[e]]


def enabled():
    return bool(engines())


def status():
    return {"enabled": enabled(), "engines": engines(), "ogg": bool(_transcoders()), "stats": dict(STATS)}


# ---------- the owner's choice ----------

def preference(owner):
    v = (owner or {}).get("voice_replies") or "auto"
    return v if v in CHOICES else "auto"


def set_preference(owner_id, value, by="Owner"):
    if value not in CHOICES:
        raise ValueError("voice replies must be auto, on or off")
    db.run("UPDATE owners SET voice_replies=? WHERE id=?", (value, owner_id))
    db.audit(owner_id, by, "voice replies set", value)


def wanted(owner, heard_voice):
    """auto (default): answer by voice when the owner spoke. on: always. off: never."""
    p = preference(owner)
    return p == "on" or (p == "auto" and bool(heard_voice))


# ---------- what is said ----------

_DEVANAGARI = re.compile("[\u0900-\u097F]")
_KANNADA = re.compile("[\u0C80-\u0CFF]")
_LATIN = re.compile(r"[A-Za-z]")


def language_of(text):
    """The language to speak in, from the script the reply is written in (a Hindi owner can still get an
    English reply if the translation was not available, and it should then be read in English)."""
    hi, kn, en = len(_DEVANAGARI.findall(text)), len(_KANNADA.findall(text)), len(_LATIN.findall(text))
    best = max(hi, kn)
    if best and best * 3 >= en:  # a few English words (GST, GSTR-3B) inside Hindi or Kannada stay Hindi/Kannada
        return "hi" if hi >= kn else "kn"
    return "en"


_UNITS = {"en": ("crore", "lakh", "thousand", "rupees", "paise", "and"),
          "hi": ("करोड़", "लाख", "हज़ार", "रुपये", "पैसे", "और"),
          "kn": ("ಕೋಟಿ", "ಲಕ್ಷ", "ಸಾವಿರ", "ರೂಪಾಯಿ", "ಪೈಸೆ", "ಮತ್ತು")}


def _indian(n, lang):
    """118500 -> '1 lakh 18 thousand 500': the way an owner says it. Digits stay digits; every voice reads
    small numbers well, but '1,18,500' with Indian commas is often misread."""
    crore, lakh, thousand, _, _, _ = _UNITS[lang]
    parts = []
    for size, word in ((10 ** 7, crore), (10 ** 5, lakh), (1000, thousand)):
        if n >= size:
            parts.append(f"{n // size} {word}")
            n %= size
    if n or not parts:
        parts.append(str(n))
    return " ".join(parts)


_RUPEES = re.compile(r"(?:₹|\bRs\.?|\bINR)\s?(\d[\d,]*)(?:\.(\d{1,2}))?")
_COMMA_NUMBER = re.compile(r"\b\d{1,3}(?:,\d{2})*,\d{3}\b")


def _say_rupees(m, lang):
    _, _, _, rupees, paise, and_ = _UNITS[lang]
    out = f"{_indian(int(m.group(1).replace(',', '')), lang)} {rupees}"
    p = int((m.group(2) or "0").ljust(2, "0"))
    return out + (f" {and_} {p} {paise}" if p else "")


_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]")


def _line_sentences(line, lang):
    """One line of a reply as spoken sentences: bullet dropped, rupees and big numbers in words."""
    line = re.sub(r"^\s*(?:[-•·]|\d+[.)])\s+", "", line).strip()
    line = _RUPEES.sub(lambda m: _say_rupees(m, lang), line)
    line = _COMMA_NUMBER.sub(lambda m: _indian(int(m.group(0).replace(",", "")), lang), line)
    line = re.sub(r"\s+", " ", line)
    if not line:
        return []
    line = line if re.search(r"[.!?।:;,]$", line) else line + ("।" if lang == "hi" else ".")
    return [s for s in re.split(r"(?<=[.!?।])\s+", line) if s]


def _first_sentences(sentences):
    """The first MAX_SENTENCES sentences that fit in MAX_SPOKEN characters."""
    out = ""
    for s in sentences[:MAX_SENTENCES]:
        if out and len(out) + 1 + len(s) > MAX_SPOKEN:
            break
        out = f"{out} {s}".strip()
    if len(out) > MAX_SPOKEN:  # one very long sentence: stop at a word
        out = out[:MAX_SPOKEN].rsplit(" ", 1)[0].rstrip(",;:") + "."
    return out


def speakable(text, lang=None):
    """A reply as it should be read aloud: no markdown, links or emoji, rupees said in words, and only the
    first two sentences (at most MAX_SPOKEN characters). The full answer is in the text message."""
    lang = lang or language_of(text)
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)          # [label](link) -> label
    t = re.sub(r"https?://\S+", "", t)
    t = re.sub(r"[*_`#>]+", "", t)
    t = _EMOJI.sub("", t)
    sentences = []
    for line in t.splitlines():  # each line of a list is its own sentence ("Due dates:", "20 Dec: GSTR-3B")
        sentences += _line_sentences(line, lang)
    return _first_sentences(sentences)


def to_speak(replies):
    """The part of Billbo's answer worth saying: not the 'I heard: ...' echo of the owner's own words."""
    said = [r.get("text", "") for r in replies
            if r.get("text") and not (r.get("agent") == "Voice" and r["text"].startswith("I heard:"))]
    return "\n".join(said).strip()


# ---------- network (tests replace this with a fake) ----------

def _http_json(url, headers, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                 headers=dict(headers, **{"Content-Type": "application/json"}), method="POST")
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8"))


_transport = _http_json


def _call(fn, *args):
    try:
        return fn(*args)
    except urllib.error.HTTPError as e:
        raise VoiceError(f"HTTP {e.code}")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        raise VoiceError(type(e).__name__)


def sniff(data):
    """The real format of audio bytes (a service may not send what was asked for)."""
    if data[:4] == b"OggS":
        return OGG
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "audio/wav"
    if data[:3] == b"ID3" or (len(data) > 1 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0):
        return MP3
    if data[4:8] == b"ftyp":
        return MP4
    return ""


def _b64_audio(s):
    try:
        data = base64.b64decode(s or "")
    except (ValueError, TypeError):
        raise VoiceError("audio could not be decoded")
    if len(data) < 100:
        raise VoiceError("no audio in the answer")
    return data


# ---------- the voices ----------

def _sarvam(text, lang):
    body = {"text": text, "language_code": LOCALE[lang],
            "model": _setting("SARVAM_TTS_MODEL", DEFAULTS["SARVAM_TTS_MODEL"]),
            "speaker": _setting("SARVAM_TTS_SPEAKER", DEFAULTS["SARVAM_TTS_SPEAKER"]),
            "output_audio_codec": "mp3"}  # MP3 always plays: WhatsApp takes it, Telegram sends it as audio
    out = _call(_transport, SARVAM_URL, {"api-subscription-key": _setting("SARVAM_API_KEY")}, body)
    return _b64_audio(((out or {}).get("audios") or [""])[0])


def _google(text, lang):
    body = {"input": {"text": text}, "voice": {"languageCode": LOCALE[lang]},
            "audioConfig": {"audioEncoding": "OGG_OPUS"}}  # the voice-note format itself: no converting
    name = _setting(f"GOOGLE_TTS_VOICE_{lang.upper()}")  # optional, e.g. GOOGLE_TTS_VOICE_HI=hi-IN-Wavenet-A
    if name:
        body["voice"]["name"] = name
    out = _call(_transport, GOOGLE_URL, {"x-goog-api-key": _setting("GOOGLE_TTS_API_KEY")}, body)
    return _b64_audio((out or {}).get("audioContent"))


def _wav(pcm, rate=24000):
    """16-bit mono PCM -> a WAV file."""
    return (b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt " +
            struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16) + b"data" + struct.pack("<I", len(pcm)) + pcm)


def _gemini(text, lang):
    if lang == "kn":
        raise VoiceError("no Kannada voice")
    body = {"contents": [{"role": "user", "parts": [{"text": "Read aloud in a warm, friendly voice: " + text}]}],
            "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {"voiceConfig": {
                "prebuiltVoiceConfig": {"voiceName": _setting("GEMINI_TTS_VOICE", DEFAULTS["GEMINI_TTS_VOICE"])}}}}}
    url = GEMINI_URL + _setting("GEMINI_TTS_MODEL", DEFAULTS["GEMINI_TTS_MODEL"]) + ":generateContent"
    out = _call(_transport, url, {"x-goog-api-key": _setting("GEMINI_API_KEY")}, body)
    try:
        part = next(p["inlineData"] for p in out["candidates"][0]["content"]["parts"] if "inlineData" in p)
    except (KeyError, IndexError, TypeError, StopIteration):
        raise VoiceError("no audio in the answer")
    rate = re.search(r"rate=(\d+)", part.get("mimeType", ""))
    return _wav(_b64_audio(part.get("data")), int(rate.group(1)) if rate else 24000)


def _run(cmd, stdin=None, timeout=60):
    """Run a helper program; tests replace this."""
    r = subprocess.run(cmd, input=stdin, capture_output=True, timeout=timeout)
    if r.returncode != 0:
        raise VoiceError(f"{os.path.basename(cmd[0])} failed: {r.stderr[:120]!r}")
    return r.stdout


_ESPEAK_VOICE = {"hi": "hi", "kn": "kn", "en": "en"}
# Windows voices: pick one for the language (Heera/Ravi are en-IN, Kalpana is hi-IN), or fail.
_SAPI = r"""
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$v = $s.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -like '{lang}*' } |
     Sort-Object { if ($_.VoiceInfo.Culture.Name -eq '{locale}') { 0 } else { 1 } } | Select-Object -First 1
if (-not $v) { exit 3 }
$s.SelectVoice($v.VoiceInfo.Name)
$s.SetOutputToWaveFile('{out}')
$s.Speak([IO.File]::ReadAllText('{inp}', [Text.Encoding]::UTF8))
$s.Dispose()
"""


def _local(text, lang):
    exe = _espeak()
    if exe:  # -b 1: the text is UTF-8, so Hindi and Kannada arrive intact on Windows too
        return _run([exe, "-v", _ESPEAK_VOICE[lang], "-s", "150", "-b", "1", "--stdout", "--stdin"],
                    text.encode("utf-8"))
    if not _windows_voices():
        raise VoiceError("no voice on this laptop")
    with tempfile.TemporaryDirectory() as d:
        inp, out = os.path.join(d, "say.txt"), os.path.join(d, "say.wav")
        with open(inp, "w", encoding="utf-8") as f:
            f.write(text)
        script = _SAPI.replace("{lang}", lang).replace("{locale}", LOCALE[lang]).replace("{out}", out).replace("{inp}", inp)
        try:
            _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script])
        except VoiceError:
            raise VoiceError(f"no Windows voice for {LOCALE[lang]}")
        with open(out, "rb") as f:
            return f.read()


_ENGINE_FN = {"sarvam": _sarvam, "google": _google, "gemini": _gemini, "local": _local}


def synthesize(text, lang):
    """Speak text in lang (hi, kn, en). Returns (audio bytes, mime, engine). Raises VoiceError."""
    lang = lang if lang in LOCALE else "en"
    if not text.strip():
        raise VoiceError("nothing to say")
    errors = []
    for who in engines():
        if _resting.get(who, 0) > time.time():
            errors.append(f"{who}: resting after a failure")
            continue
        t0 = time.time()
        try:
            data = _ENGINE_FN[who](text, lang)
        except VoiceError as e:
            STATS["failures"] += 1
            if "no Kannada" not in str(e) and "no Windows voice" not in str(e):
                _resting[who] = time.time() + COOL_DOWN  # a language gap is not a failure of the service
            errors.append(f"{who}: {e}")
            continue
        mime = sniff(data)
        if not mime:
            errors.append(f"{who}: unknown audio format")
            continue
        _resting.pop(who, None)
        STATS["spoken"] += 1
        STATS["seconds"] += time.time() - t0
        STATS["last"] = who
        return data, mime, who
    raise VoiceError("; ".join(errors) or "no voice is set up")


# ---------- converting to a voice note (OGG/Opus) ----------

def _ffmpeg(data):
    exe = shutil.which("ffmpeg")
    return _run([exe, "-hide_banner", "-loglevel", "error", "-i", "pipe:0", "-vn", "-ac", "1", "-ar", "48000",
                 "-c:a", "libopus", "-b:a", "32k", "-application", "voip", "-f", "ogg", "pipe:1"], data)


def _pyav(data):
    """The same with PyAV (comes with faster-whisper), for a laptop without ffmpeg."""
    import io
    import av
    out_buf = io.BytesIO()
    with av.open(io.BytesIO(data), mode="r") as src, av.open(out_buf, mode="w", format="ogg") as dst:
        stream = dst.add_stream("libopus", rate=48000)
        stream.bit_rate = 32000
        resampler = av.AudioResampler(format="s16", layout="mono", rate=48000)
        for frame in src.decode(audio=0):
            for f in resampler.resample(frame):
                for packet in stream.encode(f):
                    dst.mux(packet)
        for f in resampler.resample(None):
            for packet in stream.encode(f):
                dst.mux(packet)
        for packet in stream.encode(None):
            dst.mux(packet)
    return out_buf.getvalue()


@functools.lru_cache(maxsize=1)
def _pyav_installed():
    try:
        import av  # noqa: F401
        return True
    except Exception:
        return False


def _transcoders():
    out = []
    if shutil.which("ffmpeg"):
        out.append(_ffmpeg)
    if _pyav_installed():
        out.append(_pyav)
    return out


def to_ogg(data, mime):
    """OGG/Opus bytes for a real voice note, or None if nothing here can convert."""
    if mime == OGG:
        return data
    for fn in _transcoders():
        try:
            got = fn(data)
            if got[:4] == b"OggS":
                return got
        except Exception:  # noqa: BLE001 - a broken converter just means no voice-note format
            continue
    return None


def prepare(data, mime, accept=None):
    """The best form of the audio for a channel: OGG/Opus if possible, else the audio as it is if the
    channel takes that format (accept=None: any). Returns (bytes, mime) or None."""
    ogg = to_ogg(data, mime)
    if ogg:
        return ogg, OGG
    if accept is None or mime in accept:
        return data, mime
    return None


# ---------- the whole thing, for a chat route ----------

def _speech_for(owner_id, replies, heard_voice):
    """(text, lang) to speak for these replies, or None when no voice reply is wanted or possible."""
    owner = db.one("SELECT * FROM owners WHERE id=?", (owner_id,))  # read now: 'voice on' may have just changed it
    if not owner or not replies or not wanted(owner, heard_voice) or not enabled():
        return None
    full = to_speak(replies)
    lang = language_of(full)
    text = speakable(full, lang)
    return (text, lang) if text else None


def reply_by_voice(owner_id, replies, heard_voice, send_audio):
    """After the text replies are sent: speak a short version and send it with send_audio(bytes, mime).
    Never raises; a voice reply is an extra and must not get in the way of the answer. Returns True if sent."""
    try:
        speech = _speech_for(owner_id, replies, heard_voice)
        if not speech:
            return False
        data, mime, who = synthesize(*speech)
        ok = bool(send_audio(data, mime))
        db.audit(owner_id, "Voice", f"voice reply {'sent' if ok else 'not sent'} ({who}, {speech[1]})", speech[0][:80])
        return ok
    except VoiceError as e:
        db.audit(owner_id, "Voice", NO_VOICE_REPLY, str(e)[:200])
    except Exception as e:  # noqa: BLE001 - a channel or converter problem must not lose the reply
        db.audit(owner_id, "Voice", NO_VOICE_REPLY, f"{type(e).__name__}: {e}"[:200])
    return False


# ---------- the web chat: a player under Billbo's bubble ----------

def _clips_table():
    db.run("CREATE TABLE IF NOT EXISTS voice_clips(message_id INTEGER PRIMARY KEY, mime TEXT, data BLOB, ts REAL)")


def for_web(owner_id, replies, heard_voice):
    """Speak the answer and keep the clip with Billbo's last message, for the web chat's player.
    Returns that message's id, or None. Never raises."""
    try:
        speech = _speech_for(owner_id, replies, heard_voice)
        if not speech:
            return None
        data, mime, who = synthesize(*speech)
        if mime == "audio/wav":  # a WAV is ten times the size; every current browser plays OGG/Opus
            data, mime = prepare(data, mime)
        last = db.one("SELECT id FROM messages WHERE owner_id=? AND sender='billbo' ORDER BY id DESC LIMIT 1",
                      (owner_id,))
        if not last:
            return None
        _clips_table()
        db.run("INSERT OR REPLACE INTO voice_clips(message_id,mime,data,ts) VALUES(?,?,?,?)",
               (last["id"], mime, data, db.now()))
        db.run("UPDATE messages SET voice=1 WHERE id=?", (last["id"],))
        # keep the table small: clips of a reset chat, and all but the newest 100, go
        db.run("DELETE FROM voice_clips WHERE message_id NOT IN (SELECT id FROM messages) OR message_id NOT IN "
               "(SELECT message_id FROM voice_clips ORDER BY message_id DESC LIMIT 100)")
        db.audit(owner_id, "Voice", f"voice reply ready in the web chat ({who}, {speech[1]})", speech[0][:80])
        return last["id"]
    except Exception as e:  # noqa: BLE001 - same as reply_by_voice: text is the answer, voice the extra
        db.audit(owner_id, "Voice", NO_VOICE_REPLY, f"{type(e).__name__}: {e}"[:200])
        return None


def clip(message_id):
    """(bytes, mime, owner_id) of a web chat voice reply, or None."""
    _clips_table()
    r = db.one("SELECT c.data, c.mime, m.owner_id FROM voice_clips c JOIN messages m ON m.id = c.message_id "
               "WHERE c.message_id=?", (int(message_id),))
    return (bytes(r["data"]), r["mime"], r["owner_id"]) if r else None


# ---------- uploads (Telegram sendVoice, WhatsApp media) ----------

class Form:
    """A multipart/form-data body with one file. Channel transports send it as is (tests can read .fields)."""

    def __init__(self, fields, name, filename, mime, data):
        self.fields, self.file = dict(fields), (name, filename, mime, data)
        boundary = "billbo" + uuid.uuid4().hex
        self.content_type = f"multipart/form-data; boundary={boundary}"
        body = b"".join(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
                        for k, v in self.fields.items())
        self.data = body + (f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{filename}"'
                            f"\r\nContent-Type: {mime}\r\n\r\n").encode() + data + f"\r\n--{boundary}--\r\n".encode()


SAMPLES = {"en": "Saved. Kaveri Tools, ₹11,800. Your input credit is safe.",
           "hi": "सेव हो गया। कावेरी टूल्स, ₹11,800। आपका इनपुट क्रेडिट सुरक्षित है।",
           "kn": "ಉಳಿಸಲಾಗಿದೆ. ಕಾವೇರಿ ಟೂಲ್ಸ್, ₹11,800. ನಿಮ್ಮ ಇನ್‌ಪುಟ್ ಕ್ರೆಡಿಟ್ ಸುರಕ್ಷಿತವಾಗಿದೆ."}
EXT = {OGG: "ogg", MP3: "mp3", "audio/wav": "wav", MP4: "m4a"}


if __name__ == "__main__":
    import sys
    try:
        sys.stdout.reconfigure(errors="replace")
    except AttributeError:
        pass
    s = status()
    print("Voices, in order:", ", ".join(s["engines"]) or "none (see prototype/.env.example: SARVAM_API_KEY, "
          "GOOGLE_TTS_API_KEY, or BILLBO_TTS=local)")
    print("Voice-note format (OGG/Opus) converter:", "yes" if s["ogg"] else "no (ffmpeg or PyAV not found)")
    if len(sys.argv) > 1 and sys.argv[1] == "--samples":  # setup_voice_replies.bat: one clip per language
        tests = list(SAMPLES.items())
    else:
        words = sys.argv[1] if len(sys.argv) > 1 else SAMPLES["en"]
        tests = [(sys.argv[2] if len(sys.argv) > 2 else language_of(words), words)]
    failed = False
    for lang, words in tests:
        said = speakable(words, lang)
        print(f"Would say ({lang}):", said)
        try:
            audio, mime, who = synthesize(said, lang)
        except VoiceError as e:
            print("  Failed:", e)
            failed = True
            continue
        ogg = to_ogg(audio, mime)
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "..", "docs", "samples",
                            f"voice_reply_test_{lang}." + ("ogg" if ogg else EXT.get(mime, "bin")))
        with open(path, "wb") as f:
            f.write(ogg or audio)
        print(f"  Spoken by {who} ({mime}{', converted to OGG/Opus' if ogg and mime != OGG else ''}): "
              f"{os.path.normpath(path)}")
    raise SystemExit(2 if failed else 0)
