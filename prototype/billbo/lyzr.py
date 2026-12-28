"""Lyzr client: Billbo's AI agents that run on Lyzr Agent Studio. Standard library only.

The agents only read and write language (bills, notices, replies). Every tax number, limit and due date
still comes from the rule engine, and every AI answer is checked before Billbo uses it:
  * JSON answers are parsed and validated field by field;
  * rewritten messages must keep exactly the numbers they were given (no new or changed numbers);
  * if Lyzr is off, slow, down or wrong, Billbo falls back to its own rules and the chat keeps working.

Switch it on by putting LYZR_API_KEY in prototype/.env (see .env.example). Agent IDs live in
prototype/lyzr_agents.json. Check the connection with:  python -m billbo.lyzr
"""
import contextvars
import http.client
import io
import json
import os
import re
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections import deque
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
    agents = data["agents"]
    for key, a in agents.items():  # LYZR_AGENT_READER_ID=... in .env fills or replaces an agent's ID
        a["id"] = _setting(f"LYZR_AGENT_{key.upper()}_ID", a.get("id", ""))
    return {"base_url": data["base_url"], "agents": agents,
            "api_key": _setting("LYZR_API_KEY"), "user_id": _setting("LYZR_USER_ID", "billbo-prototype"),
            "off": _setting("BILLBO_AI", "on").lower() in ("off", "0", "false", "no")}


def enabled():
    """True when a key is configured and AI is not switched off (BILLBO_AI=off)."""
    try:
        c = config()
    except (OSError, ValueError, KeyError):
        return False
    return bool(c["api_key"]) and not c["off"]


# Speed: keep connections to Lyzr open and share them between the server's threads (every web request runs in
# a new thread), so an AI call skips the TCP and TLS handshake. warm_up() opens one when Billbo starts. A
# connection idle for longer than IDLE_MAX is closed rather than reused (a network may have dropped it
# silently), and one that Lyzr closed is reopened once. A call that timed out is never repeated here.
IDLE_MAX = 45
_pool, _pool_lock = {}, threading.Lock()
_SSL = ssl.create_default_context()


def _open(scheme, host):
    if scheme == "https":
        return http.client.HTTPSConnection(host, timeout=TIMEOUT, context=_SSL)
    return http.client.HTTPConnection(host, timeout=TIMEOUT)


def _take(scheme, host):
    """An open connection from the pool, or a new one. Returns (connection, reused)."""
    now = time.time()
    with _pool_lock:
        idle = _pool.get((scheme, host), [])
        while idle:
            conn, since = idle.pop()
            if now - since < IDLE_MAX and conn.sock is not None:
                return conn, True
            conn.close()
    return _open(scheme, host), False


def _give_back(scheme, host, conn):
    with _pool_lock:
        idle = _pool.setdefault((scheme, host), [])
        if len(idle) < 8:
            idle.append((conn, time.time()))
            return
    conn.close()


def warm_up():
    """Open a connection to Lyzr in the background, so the first message does not wait for the handshake."""
    def go():
        try:
            u = urllib.parse.urlsplit(config()["base_url"])
            conn = _open(u.scheme, u.netloc)
            conn.connect()
            _give_back(u.scheme, u.netloc, conn)
        except Exception:  # noqa: BLE001 - only a head start; the first call connects anyway
            pass
    if enabled() and not (os.environ.get("https_proxy") or os.environ.get("HTTPS_PROXY")):
        threading.Thread(target=go, name="lyzr-warm-up", daemon=True).start()


_RETRY = object()  # _post_on: the kept-open connection had gone stale, try once more on a new one


def _post_via_proxy(url, headers, body):
    """Behind a proxy: urllib knows how."""
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8"))


def _post_on(conn, reused, attempt, u, url, path, data, headers):
    """One POST on a pooled connection: the decoded JSON answer, or _RETRY when a reused connection was stale."""
    try:
        conn.request("POST", path, body=data, headers=headers)
        r = conn.getresponse()
        raw = r.read()
    except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, http.client.RemoteDisconnected,
            http.client.CannotSendRequest, http.client.ResponseNotReady) as e:
        conn.close()
        if reused and attempt == 0:
            return _RETRY
        raise urllib.error.URLError(e) from e
    except http.client.HTTPException as e:
        conn.close()
        raise urllib.error.URLError(e) from e
    except OSError:
        conn.close()
        raise
    if r.getheader("connection", "").lower() == "close" or r.will_close:
        conn.close()
    else:
        _give_back(u.scheme, u.netloc, conn)
    if r.status >= 400:
        raise urllib.error.HTTPError(url, r.status, r.reason, r.headers, io.BytesIO(raw))
    return json.loads(raw.decode("utf-8"))


def _http_post(url, headers, body):
    if os.environ.get("https_proxy") or os.environ.get("HTTPS_PROXY"):
        return _post_via_proxy(url, headers, body)
    u = urllib.parse.urlsplit(url)
    path, data = (u.path or "/") + (f"?{u.query}" if u.query else ""), json.dumps(body).encode("utf-8")
    for attempt in range(2):
        conn, reused = _take(u.scheme, u.netloc)
        result = _post_on(conn, reused, attempt, u, url, path, data, headers)
        if result is not _RETRY:
            return result
    raise urllib.error.URLError("connection lost")


# Tests replace this with a fake so they never touch the network.
_transport = _http_post
STATS = {"calls": 0, "failures": 0, "seconds": 0.0, "agents": {}, "recent": deque(maxlen=20)}
# Every AI call made while answering one message, so the server log shows where the time went.
TURN = contextvars.ContextVar("lyzr_turn", default=None)
# What Billbo is doing right now for each owner, shown in the web chat while they wait ("Reading the bill…").
OWNER = contextvars.ContextVar("lyzr_owner", default=None)
DOING = {"router": "Reading your message", "assistant": "Billbo Assistant is writing your answer",
         "master": "Billbom is thinking it through", "writer": "Putting the reply in your language",
         "intake": "Reading the bill", "reader": "Reading the photo", "notice": "Reading the notice",
         "returns": "Preparing your summary", "reminder": "Drafting the reminder"}
_busy, _busy_lock = {}, threading.Lock()  # owner id -> the agents working for them, latest last


def _busy_mark(agent, on):
    oid = OWNER.get()
    if oid is None:
        return
    with _busy_lock:
        now = _busy.setdefault(oid, [])
        if on:
            now.append(agent)
        elif agent in now:
            now.remove(agent)


def activity(owner_id):
    """'Billbo Assistant is writing your answer', or '' when no AI agent is working for this owner."""
    with _busy_lock:
        now = _busy.get(owner_id) or []
        return DOING.get(now[-1], "Working on it") + "…" if now else ""


def _timed(agent, seconds, ok):
    a = STATS["agents"].setdefault(agent, {"calls": 0, "seconds": 0.0, "slowest": 0.0})
    a["calls"] += 1
    a["seconds"] = round(a["seconds"] + seconds, 3)
    a["slowest"] = round(max(a["slowest"], seconds), 3)
    turn = TURN.get()
    if turn is not None:
        turn.append((agent, seconds, ok))


def begin_turn(owner_id=None):
    """Start counting this message's AI calls. Returns a token for end_turn(), or None inside a turn already."""
    if TURN.get() is not None:
        return None
    return TURN.set([]), time.time(), OWNER.set(owner_id)


def end_turn(token, what=""):
    """Log the message's total time and each AI call in it: '[billbo] 3.42s text, AI: router 1.10s, assistant 3.20s'."""
    if not token:
        return
    calls, total = TURN.get() or [], time.time() - token[1]
    TURN.reset(token[0])
    OWNER.reset(token[2])
    if not calls:
        return
    spent = sum(c[1] for c in calls)
    line = (f"{total:.2f}s {what}, AI: " + ", ".join(f"{a} {sec:.2f}s{'' if ok else ' (failed)'}" for a, sec, ok in calls)
            + (f" (overlapping, {spent:.2f}s of calls)" if spent > total + 0.05 else ""))
    STATS["recent"].append(line)
    print("[billbo]", line, file=sys.stderr, flush=True)


def has_agent(agent):
    try:
        return enabled() and bool(config()["agents"].get(agent, {}).get("id"))
    except (OSError, ValueError, KeyError):
        return False


def chat(agent, message, session_id=None, assets=None):
    """Send one message to a Billbo agent on Lyzr and return its text answer. Raises LyzrError.
    assets: asset IDs from upload_asset() (bill or notice photos, PDFs) for the agent to look at."""
    c = config()
    if not c["api_key"] or c["off"]:
        raise LyzrError("Lyzr is not configured")
    a = c["agents"].get(agent)
    if not a or not a.get("id"):
        raise LyzrError(f"unknown agent {agent!r}")
    body = {"user_id": c["user_id"], "agent_id": a["id"], "message": message,
            "session_id": session_id or f"{a['id']}-{uuid.uuid4().hex[:10]}"}
    if assets:
        body["assets"] = list(assets)
    headers = {"Content-Type": "application/json", "x-api-key": c["api_key"]}
    last = None
    _busy_mark(agent, True)
    try:
        return _chat_tries(agent, c, headers, body)
    finally:
        _busy_mark(agent, False)


def _answer_text(data):
    """The answer text in a chat reply. Raises LyzrError when it is empty."""
    text = data.get("response") if isinstance(data, dict) else None
    if isinstance(text, dict):  # some deployments wrap the answer
        text = text.get("response") or json.dumps(text, ensure_ascii=False)
    if not isinstance(text, str) or not text.strip():
        raise LyzrError("empty answer")
    return text.strip()


def _chat_attempt(agent, c, headers, body, t0):
    try:
        data = _transport(c["base_url"].rstrip("/") + "/v3/inference/chat/", headers, body)
    finally:
        STATS["seconds"] += time.time() - t0
    _timed(agent, time.time() - t0, True)
    return _answer_text(data)


def _chat_failure(agent, e, t0):
    """Count one failed attempt. Returns (the LyzrError to raise, whether retrying can help)."""
    STATS["failures"] += 1
    if isinstance(e, urllib.error.HTTPError):
        _timed(agent, time.time() - t0, False)
        return LyzrError(f"HTTP {e.code}"), e.code >= 500 or e.code == 429  # bad key or bad request: no retry
    if not isinstance(e, LyzrError) or str(e) != "empty answer":
        _timed(agent, time.time() - t0, False)
    return (e if isinstance(e, LyzrError) else LyzrError(type(e).__name__)), True


def _chat_tries(agent, c, headers, body):
    last = None
    for attempt in range(RETRIES + 1):
        t0 = time.time()
        STATS["calls"] += 1
        try:
            return _chat_attempt(agent, c, headers, body, t0)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, LyzrError) as e:
            last, retry = _chat_failure(agent, e, t0)
            if not retry:
                break
        time.sleep(0.5 * (attempt + 1))
    raise last


# ---------- photos and PDFs: Lyzr's multimodal chat ----------
# Upload the file to POST /v3/assets/upload, then pass the returned asset ID in the chat's "assets" list.
# Checked against Lyzr Studio's own Playground on 4 Dec 2026: multipart field "files", the same upload
# settings as below, answer {"results": [{"success": true, "asset_id": "...", ...}], "total_files": 1, ...}.
# `python -m billbo.lyzr photo.jpg` prints Lyzr's raw answer and the Photo Reader's text.
UPLOAD_QUERY = ("parser_provider=lyzr_parse&parsing_mode=full&enable_vlm=false&vlm_provider=openai&vlm_model=gpt-4o"
                "&extract_tables=true&describe_images=false&chunking_strategy=hybrid")

_EXT = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "image/heic": "heic",
        "application/pdf": "pdf"}


def _http_upload(url, headers, data):
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8"))


_upload_transport = _http_upload  # tests replace this too


def multipart(field, filename, mime, data):
    boundary = "billbo" + uuid.uuid4().hex
    head = (f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'
            f"Content-Type: {mime}\r\n\r\n").encode()
    return head + data + f"\r\n--{boundary}--\r\n".encode(), f"multipart/form-data; boundary={boundary}"


def _direct_asset_id(answer):
    """The asset ID stored directly under one of the known keys of a dict answer, or None."""
    for k in ("asset_id", "assetId", "asset_ids", "id", "_id"):
        v = answer.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
        if isinstance(v, list) and v and isinstance(v[0], str):
            return v[0]
    return None


def find_asset_id(answer):
    """The asset ID in an upload answer, wherever Lyzr puts it ({"asset_id"}, {"results": [{"id"}]}, ...)."""
    if isinstance(answer, dict):
        direct = _direct_asset_id(answer)
        if direct is not None:
            return direct
        answer = [v for v in answer.values() if isinstance(v, (dict, list))]
    if isinstance(answer, list):
        for item in answer:
            found = find_asset_id(item)
            if found:
                return found
    return None


def upload_asset(data, mime):
    """Upload a photo or PDF for an agent to look at. Returns the asset ID. Raises LyzrError."""
    c = config()
    if not c["api_key"] or c["off"]:
        raise LyzrError("Lyzr is not configured")
    body, ctype = multipart(_setting("LYZR_UPLOAD_FIELD", "files"), f"bill.{_EXT.get(mime, 'jpg')}", mime, data)
    STATS["calls"] += 1
    try:
        ans = _upload_transport(c["base_url"].rstrip("/") + "/v3/assets/upload?" + UPLOAD_QUERY,
                                {"Content-Type": ctype, "x-api-key": c["api_key"]}, body)
    except urllib.error.HTTPError as e:
        STATS["failures"] += 1
        raise LyzrError(f"upload HTTP {e.code}")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        STATS["failures"] += 1
        raise LyzrError(f"upload {type(e).__name__}")
    results = ans.get("results") if isinstance(ans, dict) else None
    if isinstance(results, list) and results and isinstance(results[0], dict) and results[0].get("success") is False:
        STATS["failures"] += 1
        raise LyzrError("upload failed: " + str(results[0].get("error"))[:120])
    asset = find_asset_id(ans)
    if not asset:
        STATS["failures"] += 1
        raise LyzrError("upload answer had no asset ID")
    return asset


# ---------- checking what comes back ----------

def _string_step(ch, esc):
    """One character inside a JSON string: returns (still_in_string, escape_pending)."""
    if esc:
        return True, False
    if ch == "\\":
        return True, True
    return ch != '"', False


def _matching_brace(text, start):
    """Index of the '}' closing the '{' at start (skipping strings), or -1 if none."""
    depth, in_str, esc = 0, False, False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            in_str, esc = _string_step(ch, esc)
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
    return -1


def _json_dict(block):
    """The block parsed as a JSON object, or None if it isn't one."""
    try:
        obj = json.loads(block)
    except ValueError:
        return None
    return obj if isinstance(obj, dict) else None


def parse_json(text):
    """First JSON object in an answer (tolerates ```json fences and words around it)."""
    text = re.sub(r"```(?:json)?", "", text)
    start = text.find("{")
    while start != -1:
        end = _matching_brace(text, start)
        if end != -1:
            obj = _json_dict(text[start:end + 1])
            if obj is not None:
                return obj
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
                                            for k, v in c["agents"].items()}, "stats": dict(STATS, recent=list(STATS["recent"]))}


def _check_photo(path):
    """python -m billbo.lyzr photo.jpg : upload a photo, show Lyzr's raw answer, then have the Photo Reader read it."""
    import mimetypes
    mime = mimetypes.guess_type(path)[0] or "image/jpeg"
    raw = Path(path).read_bytes()
    c = config()
    body, ctype = multipart(_setting("LYZR_UPLOAD_FIELD", "files"), Path(path).name, mime, raw)
    try:
        ans = _upload_transport(c["base_url"].rstrip("/") + "/v3/assets/upload?" + UPLOAD_QUERY,
                                {"Content-Type": ctype, "x-api-key": c["api_key"]}, body)
    except urllib.error.HTTPError as e:
        print("Upload refused:", e.code, e.read()[:400].decode("utf-8", "replace"))
        print("If Lyzr says a field is missing, set LYZR_UPLOAD_FIELD=file in prototype/.env and try again.")
        raise SystemExit(2)
    print("Upload answer from Lyzr:", json.dumps(ans, ensure_ascii=False)[:600])
    asset = find_asset_id(ans)
    print("Asset ID found:", asset)
    if not asset:
        raise SystemExit(2)
    if not c["agents"].get("reader", {}).get("id"):
        print("The Billbo Photo Reader agent has no ID yet: create it (lyzr/AGENTS.md, section 8) and put its ID in "
              "prototype/lyzr_agents.json or LYZR_AGENT_READER_ID in .env.")
        raise SystemExit(1)
    from .media import PHOTO_PROMPT
    print("Photo Reader answered:\n" + chat("reader", PHOTO_PROMPT, assets=[asset]))
    print("Photos through Lyzr are ON and working.")


if __name__ == "__main__":
    import sys
    try:  # Windows consoles may not print Hindi or Kannada
        sys.stdout.reconfigure(errors="replace")
    except AttributeError:
        pass
    if not enabled():
        print("Lyzr is OFF. Put LYZR_API_KEY=... in prototype/.env (see .env.example), then run this again.")
        raise SystemExit(1)
    if len(sys.argv) > 1:
        _check_photo(sys.argv[1])
        raise SystemExit(0)
    try:
        ans = chat("router", "kal 2 lakh ka maal Ram Traders Goa ja raha hai")
        print("Router answered:", ans)
        print("Parsed:", parse_json(ans))
        print("Lyzr is ON and working.")
    except LyzrError as e:
        print("Lyzr call failed:", e)
        print("Check the key in prototype/.env, your internet connection, and that the agents exist in Lyzr Studio.")
        raise SystemExit(2)
