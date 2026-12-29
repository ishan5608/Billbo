"""Media reader: turns a real bill or notice photo into text, and a voice note into a transcript.

It only *copies*: the photo's printed text, or the words spoken. It never works out a field or a number.
The text then goes through exactly the same path as a typed bill, notice or message: the Lyzr Intake /
Notice / Router agents read it, and validate() and the rule engine decide what is counted. Keeping a
text copy also lets the Notice Helper's explanation be checked against the notice's own numbers.

Photos (and PDF bills), first one that is set up and answers:
  1. Lyzr: the photo is uploaded as an asset and the "Billbo Photo Reader" agent copies its text
     (LYZR_API_KEY + the reader agent's ID; see lyzr/AGENTS.md section 8)
  2. Gemini (GEMINI_API_KEY), as a fallback
Voice notes (Lyzr's voice agents are for live calls, not recorded clips), first that is set up and answers:
  1. Whisper on this laptop: Hugging Face's Whisper model run by faster-whisper (setup_voice.bat installs it).
     Free, no key, works offline after the first model download. The team's choice.
  2. Hugging Face Inference, openai/whisper-large-v3 (HF_TOKEN). Needs paid credits: a free account got
     HTTP 402 on 4 Dec 2026, and Docker/Gradio Spaces now need a paid plan too.
  3. Groq, Whisper large v3 (GROQ_API_KEY; free tier, no card)
  4. Gemini (GEMINI_API_KEY)
BILLBO_STT=groq|hf|local|gemini uses only that one. BILLBO_MEDIA_AI=off switches all of this off.

Check:  python -m billbo.media bill.jpg     python -m billbo.media voice.ogg
Standard library only (the offline Whisper is optional and used only if installed).
"""
import base64
import functools
import json
import re
import time
import urllib.error
import urllib.request
import uuid

from . import lyzr
from .lyzr import _setting

TIMEOUT = 60
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/"
GROQ_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
HF_URL = "https://router.huggingface.co/hf-inference/models/"
DEFAULTS = {"GEMINI_MODEL": "gemini-3.8-flash", "GROQ_STT_MODEL": "whisper-large-v3",
            "HF_STT_MODEL": "openai/whisper-large-v3", "LOCAL_STT_MODEL": "small"}
MAX_IMAGE = 10 * 1024 * 1024   # WhatsApp images are at most 5 MB; leave room for PDF bills
MAX_AUDIO = 16 * 1024 * 1024   # WhatsApp's own limit for audio
AUDIO_OGG = "audio/ogg"
AUDIO_MPEG = "audio/mpeg"
AUDIO_MP3 = "audio/mp3"
IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/heic", "image/heif", "application/pdf"}
AUDIO_TYPES = {AUDIO_OGG, "audio/opus", AUDIO_MPEG, AUDIO_MP3, "audio/wav", "audio/x-wav", "audio/wave",
               "audio/aac", "audio/mp4", "audio/m4a", "audio/x-m4a", "audio/flac", "audio/amr", "audio/webm"}
_EXT = {AUDIO_OGG: "ogg", "audio/opus": "ogg", AUDIO_MPEG: "mp3", AUDIO_MP3: "mp3", "audio/wav": "wav",
        "audio/x-wav": "wav", "audio/wave": "wav", "audio/aac": "m4a", "audio/mp4": "m4a", "audio/m4a": "m4a",
        "audio/x-m4a": "m4a", "audio/flac": "flac", "audio/amr": "amr", "audio/webm": "webm"}

PHOTO_PROMPT = """You are the eyes of Billbo, an assistant for small Indian shops. Look at the attached photo.
First line: exactly one of
TYPE: BILL     (a tax invoice, bill, cash memo or receipt)
TYPE: NOTICE   (a letter or notice from the GST department or any tax office)
TYPE: OTHER: <three to six words saying what the photo shows>
Then, for BILL or NOTICE, copy every piece of text you can see, line by line, top to bottom, exactly as
printed: names, GSTIN, invoice number, dates, item lines, HSN codes, taxable value, CGST, SGST, IGST,
totals, form numbers, due dates. Keep numbers exactly as printed. Do not add, correct, total, round or
translate anything. If a word or number cannot be read, write [unclear] in its place. Nothing else."""

VOICE_PROMPT = """Transcribe this voice note from a small shop owner in India, word for word.
It may be in Hindi, Kannada, English, Tulu or a mix. Write it as spoken: do not translate, summarise,
correct or add anything. Write numbers the way they were said ("das hazaar" stays "das hazaar", "10,000"
stays "10,000"). If nothing can be heard, reply exactly: [inaudible]"""
# Whisper takes a short "prompt" of words it is likely to hear; it improves Hinglish and GST words.
WHISPER_HINT = "GST, GSTIN, invoice, bill, CGST, SGST, IGST, e-way bill, lakh, hazaar, maal, taxable, Billbo."


class MediaError(Exception):
    pass


def _off():
    return _setting("BILLBO_MEDIA_AI", "on").lower() in ("off", "0", "false", "no")


def base_mime(mime):
    """'audio/ogg; codecs=opus' -> 'audio/ogg'."""
    return (mime or "").split(";")[0].strip().lower()


@functools.lru_cache(maxsize=1)
def _local_whisper_installed():
    try:
        import faster_whisper  # noqa: F401
        return True
    except Exception:
        return False


def photo_readers():
    if _off():
        return []
    out = []
    if lyzr.has_agent("reader"):
        out.append("lyzr")
    if _setting("GEMINI_API_KEY"):
        out.append("gemini")
    return out


def voice_readers():
    if _off():
        return []
    available = {"groq": bool(_setting("GROQ_API_KEY")), "hf": bool(_setting("HF_TOKEN")),
                 "local": _local_whisper_installed(), "gemini": bool(_setting("GEMINI_API_KEY"))}
    only = _setting("BILLBO_STT").lower()
    if only in available:
        return [only] if available[only] else []
    return [k for k in ("local", "hf", "groq", "gemini") if available[k]]


def photos_enabled():
    return bool(photo_readers())


def voice_enabled():
    return bool(voice_readers())


def enabled():
    return photos_enabled() or voice_enabled()


# ---------- network (tests replace these with fakes) ----------

def _http_json(url, headers, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8"))


def _http_raw(url, headers, data):
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8"))


_transport = _http_json      # Gemini (JSON body)
_raw_transport = _http_raw   # Hugging Face (raw audio bytes) and Groq (multipart)
STATS = {"calls": 0, "failures": 0, "seconds": 0.0, "last_photo": None, "last_voice": None}


def _call(fn, *args):
    t0 = time.time()
    STATS["calls"] += 1
    try:
        out = fn(*args)
    except urllib.error.HTTPError as e:
        STATS["failures"] += 1
        raise MediaError(f"HTTP {e.code}" + (" (payment required: no free credits left on that account)"
                                             if e.code == 402 else ""))
    except (OSError, ValueError) as e:  # OSError covers URLError and TimeoutError
        STATS["failures"] += 1
        raise MediaError(type(e).__name__)
    STATS["seconds"] += time.time() - t0
    return out


# ---------- the readers ----------

def _gemini(prompt, data, mime):
    key = _setting("GEMINI_API_KEY")
    body = {"contents": [{"role": "user", "parts": [
                {"text": prompt}, {"inline_data": {"mime_type": mime, "data": base64.b64encode(data).decode()}}]}],
            "generationConfig": {"temperature": 0}}
    url = GEMINI_URL + _setting("GEMINI_MODEL", DEFAULTS["GEMINI_MODEL"]) + ":generateContent"
    out = _call(_transport, url, {"Content-Type": "application/json", "x-goog-api-key": key}, body)
    try:
        parts = out["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
    except (KeyError, IndexError, TypeError):
        raise MediaError("no answer (the photo or audio may have been blocked)")


def _lyzr_photo(data, mime):
    try:
        asset = lyzr.upload_asset(data, mime)
        return lyzr.chat("reader", PHOTO_PROMPT, assets=[asset])
    except lyzr.LyzrError as e:
        raise MediaError(f"Lyzr: {e}")


def _groq(data, mime):
    fields = {"model": _setting("GROQ_STT_MODEL", DEFAULTS["GROQ_STT_MODEL"]), "response_format": "json",
              "temperature": "0", "prompt": WHISPER_HINT}
    boundary = "billbo" + uuid.uuid4().hex
    body = b"".join(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
                    for k, v in fields.items())
    body += (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="voice.{_EXT.get(mime, "ogg")}"'
             f"\r\nContent-Type: {mime}\r\n\r\n").encode() + data + f"\r\n--{boundary}--\r\n".encode()
    out = _call(_raw_transport, GROQ_URL, {"Authorization": "Bearer " + _setting("GROQ_API_KEY"),
                                           "Content-Type": f"multipart/form-data; boundary={boundary}"}, body)
    return str((out or {}).get("text", "")).strip()


def _hf(data, mime):
    url = HF_URL + _setting("HF_STT_MODEL", DEFAULTS["HF_STT_MODEL"])
    out = _call(_raw_transport, url, {"Authorization": "Bearer " + _setting("HF_TOKEN"), "Content-Type": mime}, data)
    if isinstance(out, list) and out:
        out = out[0]
    return str((out or {}).get("text", "")).strip()


_local_model = None


def _decode_16k(data):
    """Audio bytes (.ogg/opus from WhatsApp, .wav from the browser, .mp3, .m4a ...) -> 16 kHz mono float32.
    Done here with PyAV (installed with faster-whisper) rather than by faster-whisper itself: faster-whisper
    1.2.1's decoder passes an option that PyAV 19 removed (TypeError, seen on 4 Dec 2026)."""
    import io
    import av
    import numpy as np
    chunks = []
    with av.open(io.BytesIO(data), mode="r") as container:
        stream = next(s for s in container.streams if s.type == "audio")
        resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
        for frame in container.decode(stream):
            for out in resampler.resample(frame):
                chunks.append(out.to_ndarray().reshape(-1))
        for out in resampler.resample(None):  # flush what the resampler still holds
            chunks.append(out.to_ndarray().reshape(-1))
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks).astype(np.float32) / 32768.0


def _local(data, mime):
    """Whisper on this laptop. First use loads (or downloads) the model."""
    global _local_model
    try:
        from faster_whisper import WhisperModel
        if _local_model is None:
            _local_model = WhisperModel(_setting("LOCAL_STT_MODEL", DEFAULTS["LOCAL_STT_MODEL"]), device="cpu",
                                        compute_type="int8")
        audio = _decode_16k(data)
        if not len(audio):
            return ""
        segments, _ = _local_model.transcribe(audio, task="transcribe", beam_size=1,
                                              initial_prompt=WHISPER_HINT, vad_filter=True)
        return " ".join(s.text.strip() for s in segments).strip()
    except Exception as e:  # missing model download, unreadable audio, ...
        raise MediaError(f"local Whisper: {type(e).__name__}: {str(e)[:120]}")


def warm_up():
    """Load the offline Whisper model in the background when Billbo starts, so the first voice note is quick."""
    if "local" not in voice_readers():
        return

    def load():
        global _local_model
        try:
            from faster_whisper import WhisperModel
            if _local_model is None:
                _local_model = WhisperModel(_setting("LOCAL_STT_MODEL", DEFAULTS["LOCAL_STT_MODEL"]), device="cpu",
                                            compute_type="int8")
        except Exception:
            pass  # the first voice note will try again and report the problem

    import threading
    threading.Thread(target=load, name="whisper-warm-up", daemon=True).start()


def read_photo(data, mime):
    """Copy the text on a bill or notice photo.
    Returns {"type": "bill" | "notice" | "other", "text": str, "what": str, "by": reader}. Raises MediaError."""
    mime = base_mime(mime)
    if mime not in IMAGE_TYPES:
        raise MediaError(f"not a photo ({mime or 'unknown type'})")
    if not data or len(data) > MAX_IMAGE:
        raise MediaError("photo is empty or too large")
    readers = photo_readers()
    if not readers:
        raise MediaError("no photo reader is set up")
    errors = []
    for who in readers:
        try:
            answer = _lyzr_photo(data, mime) if who == "lyzr" else _gemini(PHOTO_PROMPT, data, mime)
        except MediaError as e:
            errors.append(f"{who}: {e}")
            continue
        if answer.strip():
            STATS["last_photo"] = who
            return dict(_parse_photo(answer), by=who)
        errors.append(f"{who}: empty answer")
    raise MediaError("; ".join(errors))


def _parse_photo(answer):
    answer = re.sub(r"^```\w*\s*", "", answer.strip())  # opening code fence
    answer = re.sub(r"```\s*$", "", answer)  # closing code fence
    first, _, rest = answer.partition("\n")
    m = re.match(r"\W*TYPE:\s*(BILL|NOTICE|OTHER)\b:?\s*(.*)", first.strip(), re.I)
    if not m:  # no type line: treat the whole answer as the text and let the Lyzr agents decide
        return {"type": "bill", "text": answer[:6000], "what": ""}
    return {"type": m.group(1).lower(), "text": rest.strip()[:6000], "what": m.group(2).strip()[:80]}


def _transcribe_with_reader(who, data, mime):
    """Run one speech-to-text reader on the voice note. Raises MediaError."""
    if who == "groq":
        return _groq(data, mime)
    if who == "hf":
        return _hf(data, mime)
    if who == "local":
        return _local(data, mime)
    return _gemini(VOICE_PROMPT, data, AUDIO_MPEG if mime == AUDIO_MP3 else mime)


def transcribe(data, mime):
    """Word-for-word transcript of a voice note, or "" if nothing could be heard. Raises MediaError."""
    mime = base_mime(mime)
    if mime not in AUDIO_TYPES:
        raise MediaError(f"not a voice note ({mime or 'unknown type'})")
    if not data or len(data) > MAX_AUDIO:
        raise MediaError("voice note is empty or too large")
    readers = voice_readers()
    if not readers:
        raise MediaError("no speech-to-text is set up")
    errors = []
    for who in readers:
        try:
            text = _transcribe_with_reader(who, data, mime)
        except MediaError as e:
            errors.append(f"{who}: {e}")
            continue
        STATS["last_voice"] = who
        text = text.strip().strip('"').strip()
        return "" if "[inaudible]" in text.lower() and len(text) < 30 else text[:4000]
    raise MediaError("; ".join(errors))


def status():
    return {"enabled": enabled(), "photos": photo_readers(), "voice": voice_readers(), "stats": dict(STATS)}


if __name__ == "__main__":
    import mimetypes
    import sys
    try:
        sys.stdout.reconfigure(errors="replace")
    except AttributeError:
        pass
    print("Photo readers, in order:", ", ".join(photo_readers()) or "none (see prototype/.env.example)")
    print("Voice readers, in order:", ", ".join(voice_readers()) or "none (see prototype/.env.example)")
    if len(sys.argv) < 2:
        print("Usage: python -m billbo.media <photo.jpg | bill.pdf | voice.ogg | voice.wav>")
        raise SystemExit(1)
    path = sys.argv[1]
    mime = mimetypes.guess_type(path)[0] or ""
    if path.lower().endswith((".ogg", ".opus")):
        mime = AUDIO_OGG
    raw = open(path, "rb").read()
    try:
        if mime.startswith("image/") or mime == "application/pdf":
            r = read_photo(raw, mime)
            print(f"Read by {r['by']}:")
            print(json.dumps(r, ensure_ascii=False, indent=2))
        else:
            t = transcribe(raw, mime)
            print(f"Transcript ({STATS['last_voice']}):", t or "(nothing heard)")
    except MediaError as e:
        print("Failed:", e)
        raise SystemExit(2)
