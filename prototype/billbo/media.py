"""Media reader: turns a real bill or notice photo into text, and a voice note into a transcript.

Lyzr's API takes text only (its docs describe no image or audio upload), so this one step runs on
Google's Gemini API. It only *copies*: the photo's printed text, or the words spoken in the voice note.
It never works out a field or a number. The text then goes through exactly the same path as a typed
bill, notice or message: the Lyzr Intake / Notice / Router agents read it, and validate() and the rule
engine decide what is counted. A misread number is caught by the GST-rate, total and GSTIN checks, or
asked back to the owner, as for any other bill.

Switch it on with GEMINI_API_KEY in prototype/.env. BILLBO_MEDIA_AI=off switches it off.
Check the connection with:  python -m billbo.media path/to/photo.jpg   (or a .ogg / .wav voice note)
Standard library only.
"""
import base64
import json
import re
import time
import urllib.error
import urllib.request

from .lyzr import _setting

TIMEOUT = 60
BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models/"
DEFAULT_MODEL = "gemini-3.8-flash"
MAX_IMAGE = 10 * 1024 * 1024   # WhatsApp images are at most 5 MB; leave room for documents
MAX_AUDIO = 16 * 1024 * 1024   # WhatsApp's own limit for audio
IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/heic", "image/heif", "application/pdf"}  # PDF bills too
AUDIO_TYPES = {"audio/ogg", "audio/opus", "audio/mpeg", "audio/mp3", "audio/wav", "audio/x-wav", "audio/wave",
               "audio/aac", "audio/mp4", "audio/m4a", "audio/x-m4a", "audio/flac", "audio/amr", "audio/webm"}

PHOTO_PROMPT = """You are the eyes of Billbo, an assistant for small Indian shops. Look at this photo.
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


class MediaError(Exception):
    pass


def config():
    return {"api_key": _setting("GEMINI_API_KEY"), "model": _setting("GEMINI_MODEL", DEFAULT_MODEL),
            "off": _setting("BILLBO_MEDIA_AI", "on").lower() in ("off", "0", "false", "no")}


def enabled():
    c = config()
    return bool(c["api_key"]) and not c["off"]


def base_mime(mime):
    """'audio/ogg; codecs=opus' -> 'audio/ogg'."""
    return (mime or "").split(";")[0].strip().lower()


def _http_post(url, headers, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8"))


# Tests replace this with a fake so they never touch the network.
_transport = _http_post
STATS = {"calls": 0, "failures": 0, "seconds": 0.0}


def _ask(prompt, data, mime):
    c = config()
    if not c["api_key"] or c["off"]:
        raise MediaError("media reading is not configured")
    body = {"contents": [{"role": "user", "parts": [
                {"text": prompt}, {"inline_data": {"mime_type": mime, "data": base64.b64encode(data).decode()}}]}],
            "generationConfig": {"temperature": 0}}
    headers = {"Content-Type": "application/json", "x-goog-api-key": c["api_key"]}
    t0 = time.time()
    STATS["calls"] += 1
    try:
        out = _transport(BASE_URL + c["model"] + ":generateContent", headers, body)
    except urllib.error.HTTPError as e:
        STATS["failures"] += 1
        raise MediaError(f"HTTP {e.code}")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        STATS["failures"] += 1
        raise MediaError(type(e).__name__)
    STATS["seconds"] += time.time() - t0
    try:
        parts = out["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
    except (KeyError, IndexError, TypeError):
        STATS["failures"] += 1
        raise MediaError("no answer (the photo or audio may have been blocked)")
    if not text:
        STATS["failures"] += 1
        raise MediaError("empty answer")
    return text


def read_photo(data, mime):
    """Copy the text on a bill or notice photo.
    Returns {"type": "bill" | "notice" | "other", "text": str, "what": str}. Raises MediaError."""
    mime = base_mime(mime)
    if mime not in IMAGE_TYPES:
        raise MediaError(f"not a photo ({mime or 'unknown type'})")
    if not data or len(data) > MAX_IMAGE:
        raise MediaError("photo is empty or too large")
    answer = _ask(PHOTO_PROMPT, data, mime)
    first, _, rest = answer.partition("\n")
    m = re.match(r"\W*TYPE:\s*(BILL|NOTICE|OTHER)\b:?\s*(.*)", first.strip(), re.I)
    if not m:  # no type line: treat the whole answer as the text and let the Lyzr agents decide
        return {"type": "bill", "text": answer[:6000], "what": ""}
    kind = m.group(1).lower()
    return {"type": kind, "text": rest.strip()[:6000], "what": m.group(2).strip()[:80]}


def transcribe(data, mime):
    """Word-for-word transcript of a voice note, or "" if nothing could be heard. Raises MediaError."""
    mime = base_mime(mime)
    if mime not in AUDIO_TYPES:
        raise MediaError(f"not a voice note ({mime or 'unknown type'})")
    if not data or len(data) > MAX_AUDIO:
        raise MediaError("voice note is empty or too large")
    text = _ask(VOICE_PROMPT, data, "audio/mpeg" if mime == "audio/mp3" else mime)
    text = text.strip().strip('"').strip()
    return "" if "[inaudible]" in text.lower() and len(text) < 30 else text[:4000]


def status():
    c = config()
    return {"enabled": enabled(), "model": c["model"], "stats": dict(STATS)}


if __name__ == "__main__":
    import mimetypes
    import sys
    try:
        sys.stdout.reconfigure(errors="replace")
    except AttributeError:
        pass
    if not enabled():
        print("Photo and voice reading is OFF. Put GEMINI_API_KEY=... in prototype/.env, then run this again.")
        raise SystemExit(1)
    if len(sys.argv) < 2:
        print("Usage: python -m billbo.media <photo.jpg | voice.ogg>")
        raise SystemExit(1)
    path = sys.argv[1]
    mime = mimetypes.guess_type(path)[0] or ""
    if path.lower().endswith((".ogg", ".opus")):
        mime = "audio/ogg"
    raw = open(path, "rb").read()
    try:
        if mime.startswith("image/"):
            print(json.dumps(read_photo(raw, mime), ensure_ascii=False, indent=2))
        else:
            print("Transcript:", transcribe(raw, mime) or "(nothing heard)")
        print("Media reading is ON and working.")
    except MediaError as e:
        print("Media reading failed:", e)
        print("Check GEMINI_API_KEY and GEMINI_MODEL in prototype/.env and your internet connection.")
        raise SystemExit(2)
