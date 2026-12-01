"""Lyzr client: Billbo's AI agents that run on Lyzr Agent Studio. Standard library only.

The agents only read and write language (bills, notices, replies). Every tax number, limit and due date
still comes from the rule engine, and every AI answer is checked before Billbo uses it:
  * JSON answers are parsed and validated field by field;
  * rewritten messages must keep exactly the numbers they were given (no new or changed numbers);
  * if Lyzr is off, slow, down or wrong, Billbo falls back to its own rules and the chat keeps working.

Switch it on by putting LYZR_API_KEY in prototype/.env (see .env.example). Agent IDs live in
prototype/lyzr_agents.json. Check the connection with:  python -m billbo.lyzr
"""
import json
import os
import re
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AGENTS_FILE = ROOT / "lyzr_agents.json"
ENV_FILE = ROOT / ".env"
TIMEOUT = 30
RETRIES = 1


class LyzrError(Exception):
    pass


def _read_env_file():
    """Minimal .env reader: KEY=value lines, # comments. Real environment variables win."""
    out = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8-sig").splitlines():  # Notepad may add a BOM
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def _setting(name, default=""):
    return os.environ.get(name) or _read_env_file().get(name) or default


def config():
    data = json.loads(AGENTS_FILE.read_text(encoding="utf-8"))
    return {"base_url": data["base_url"], "agents": data["agents"],
            "api_key": _setting("LYZR_API_KEY"), "user_id": _setting("LYZR_USER_ID", "billbo-prototype"),
            "off": _setting("BILLBO_AI", "on").lower() in ("off", "0", "false", "no")}


def enabled():
    """True when a key is configured and AI is not switched off (BILLBO_AI=off)."""
    try:
        c = config()
    except (OSError, ValueError, KeyError):
        return False
    return bool(c["api_key"]) and not c["off"]


def _http_post(url, headers, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8"))


# Tests replace this with a fake so they never touch the network.
_transport = _http_post
STATS = {"calls": 0, "failures": 0, "seconds": 0.0}


def chat(agent, message, session_id=None):
    """Send one message to a Billbo agent on Lyzr and return its text answer. Raises LyzrError."""
    c = config()
    if not c["api_key"] or c["off"]:
        raise LyzrError("Lyzr is not configured")
    a = c["agents"].get(agent)
    if not a or not a.get("id"):
        raise LyzrError(f"unknown agent {agent!r}")
    body = {"user_id": c["user_id"], "agent_id": a["id"], "message": message,
            "session_id": session_id or f"{a['id']}-{uuid.uuid4().hex[:10]}"}
    headers = {"Content-Type": "application/json", "x-api-key": c["api_key"]}
    last = None
    for attempt in range(RETRIES + 1):
        t0 = time.time()
        STATS["calls"] += 1
        try:
            data = _transport(c["base_url"].rstrip("/") + "/v3/inference/chat/", headers, body)
            STATS["seconds"] += time.time() - t0
            text = data.get("response") if isinstance(data, dict) else None
            if isinstance(text, dict):  # some deployments wrap the answer
                text = text.get("response") or json.dumps(text, ensure_ascii=False)
            if not isinstance(text, str) or not text.strip():
                raise LyzrError("empty answer")
            return text.strip()
        except urllib.error.HTTPError as e:
            last = LyzrError(f"HTTP {e.code}")
            STATS["failures"] += 1
            if e.code < 500 and e.code != 429:
                break  # bad key or bad request: retrying will not help
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, LyzrError) as e:
            last = e if isinstance(e, LyzrError) else LyzrError(type(e).__name__)
            STATS["failures"] += 1
        time.sleep(0.5 * (attempt + 1))
    raise last


# ---------- checking what comes back ----------

def parse_json(text):
    """First JSON object in an answer (tolerates ```json fences and words around it)."""
    text = re.sub(r"```(?:json)?", "", text)
    start = text.find("{")
    while start != -1:
        depth, in_str, esc = 0, False, False
        for i in range(start, len(text)):
            ch = text[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        obj = json.loads(text[start:i + 1])
                        if isinstance(obj, dict):
                            return obj
                    except ValueError:
                        pass
                    break
        start = text.find("{", start + 1)
    raise LyzrError("no JSON object in answer")


_FORM_NAMES = re.compile(r"\b(?:GSTR|ASMT|DRC|REG|CMP|ADT|RFD|PMT|IFF)[- ]?\d+[A-Z]?\b", re.I)
_NATIVE_DIGITS = str.maketrans("०१२३४५६७८९೦೧೨೩೪೫೬೭೮೯", "01234567890123456789")


def numbers(text):
    """The set of numbers in a text: '₹1,20,000.00' -> '120000'. Devanagari/Kannada digits count too."""
    out = set()
    text = _FORM_NAMES.sub(" ", text.translate(_NATIVE_DIGITS))  # GSTR-3B, ASMT-10 are names, not amounts
    for tok in re.findall(r"\d[\d,]*(?:\.\d+)?", text):
        tok = tok.replace(",", "")
        if "." in tok:
            tok = tok.rstrip("0").rstrip(".")
        out.add(tok.lstrip("0") or "0")
    return out


def same_numbers(source, output):
    """A rewrite may not drop, change or invent a single number."""
    return numbers(source) == numbers(output)


def no_new_numbers(source, output):
    """A summary may leave numbers out, but may not invent or change any."""
    return numbers(output) <= numbers(source)


def to_int(v):
    """Whole rupees from an AI field: 7600, '7,600', '7600.00' -> 7600. None if missing or not a number."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return int(round(v))
    s = str(v).translate(_NATIVE_DIGITS).replace(",", "").replace("₹", "").strip()
    try:
        return int(round(float(s)))
    except ValueError:
        return None


def status():
    c = config()
    return {"enabled": enabled(), "agents": {k: {"name": v["name"], "model": v["model"]}
                                            for k, v in c["agents"].items()}, "stats": dict(STATS)}


if __name__ == "__main__":
    import sys
    try:  # Windows consoles may not print Hindi or Kannada
        sys.stdout.reconfigure(errors="replace")
    except AttributeError:
        pass
    if not enabled():
        print("Lyzr is OFF. Put LYZR_API_KEY=... in prototype/.env (see .env.example), then run this again.")
        raise SystemExit(1)
    try:
        ans = chat("router", "kal 2 lakh ka maal Ram Traders Goa ja raha hai")
        print("Router answered:", ans)
        print("Parsed:", parse_json(ans))
        print("Lyzr is ON and working.")
    except LyzrError as e:
        print("Lyzr call failed:", e)
        print("Check the key in prototype/.env, your internet connection, and that the agents exist in Lyzr Studio.")
        raise SystemExit(2)
