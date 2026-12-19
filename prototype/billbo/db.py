"""SQLite storage. One file, standard library only."""
import json
import os
import sqlite3
import threading
import calendar
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = os.environ.get("BILLBO_DB", str(ROOT / "billbo.db"))
_lock = threading.RLock()
_conn = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS accountants(id INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE IF NOT EXISTS owners(id INTEGER PRIMARY KEY, name TEXT, business TEXT, gstin TEXT,
    lang TEXT DEFAULT 'en', plan TEXT DEFAULT 'free', accountant_id INTEGER, pending TEXT);
CREATE TABLE IF NOT EXISTS customers(id INTEGER PRIMARY KEY, name TEXT, alias TEXT, gstin TEXT);
CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, owner_id INTEGER, sender TEXT, kind TEXT,
    text TEXT, agent TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS bills(id INTEGER PRIMARY KEY, owner_id INTEGER, direction TEXT, party TEXT,
    party_gstin TEXT, invoice TEXT, date TEXT, taxable REAL, gst REAL, route TEXT, status TEXT,
    confidence REAL, problems TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS gstr2b(id INTEGER PRIMARY KEY, owner_id INTEGER, gstin TEXT, invoice TEXT,
    taxable REAL, gst REAL);
CREATE TABLE IF NOT EXISTS drafts(id INTEGER PRIMARY KEY, owner_id INTEGER, kind TEXT, payload TEXT,
    status TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, ts REAL, owner_id INTEGER, agent TEXT,
    action TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS filings(id INTEGER PRIMARY KEY, owner_id INTEGER, period TEXT,
    return_type TEXT, filed_by TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS billbom_state(owner_id INTEGER PRIMARY KEY, mood TEXT, gesture TEXT, say TEXT, basis TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS wa_seen(msg_id TEXT PRIMARY KEY, ts REAL);
CREATE TABLE IF NOT EXISTS parties(id INTEGER PRIMARY KEY, owner_id INTEGER, kind TEXT, name TEXT, gstin TEXT,
    alias TEXT, phone TEXT, city TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, role TEXT, user_id INTEGER, ts REAL);
CREATE TABLE IF NOT EXISTS links(channel TEXT, address TEXT, owner_id INTEGER, ts REAL,
    PRIMARY KEY(channel, address));
CREATE TABLE IF NOT EXISTS link_codes(code TEXT PRIMARY KEY, owner_id INTEGER, channel TEXT, ts REAL);
"""

# Columns added after the first prototype; added to an existing billbo.db on start (never dropped).
COLUMNS = {
    "accountants": {"person": "TEXT", "city": "TEXT", "phone": "TEXT", "email": "TEXT"},
    "owners": {"phone": "TEXT", "city": "TEXT", "email": "TEXT", "ts": "REAL",
               "reminders": "INTEGER DEFAULT 1",  # due-date nudges on (1) or off (0); see nudges.py
               "voice_replies": "TEXT"},  # auto (empty) | on | off: answer by voice too (billbo/voice.py)
    "bills": {"source": "TEXT", "note": "TEXT", "edited_ts": "REAL"},
    "customers": {"owner_id": "INTEGER"},
    "messages": {"buttons": "TEXT",  # JSON quick replies [{"label", "reply"}] (orchestrator.say)
                 "voice": "INTEGER"},  # 1: a spoken copy is kept for the web chat's player (voice.for_web)
}
# Tables a demo reset clears. Sessions, channel links, link codes, the WhatsApp seen-list and the
# 360dialog message counter survive a reset, so nobody has to sign in or link a phone again.
RESET_TABLES = ("accountants", "owners", "customers", "messages", "bills", "gstr2b", "drafts", "audit",
                "filings", "meta", "parties", "billbom_state")


def conn():
    global _conn
    if _conn is None:
        _conn = sqlite3.connect(DB_PATH, check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.executescript(SCHEMA)
        for table, cols in COLUMNS.items():
            have = {r[1] for r in _conn.execute(f"PRAGMA table_info({table})")}
            for col, kind in cols.items():
                if col not in have:
                    _conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {kind}")
        _conn.commit()
    return _conn


def close():
    global _conn
    with _lock:
        if _conn is not None:
            _conn.close()
            _conn = None


def rows(sql, args=()):
    with _lock:
        return [dict(r) for r in conn().execute(sql, args).fetchall()]


def one(sql, args=()):
    r = rows(sql, args)
    return r[0] if r else None


def run(sql, args=()):
    with _lock:
        cur = conn().execute(sql, args)
        conn().commit()
        return cur.lastrowid


def now():
    return time.time()


def audit(owner_id, agent, action, detail=""):
    run("INSERT INTO audit(ts,owner_id,agent,action,detail) VALUES(?,?,?,?,?)",
        (now(), owner_id, agent, action, detail))


def get_pending(owner_id):
    r = one("SELECT pending FROM owners WHERE id=?", (owner_id,))
    return json.loads(r["pending"]) if r and r["pending"] else None


def set_pending(owner_id, state):
    run("UPDATE owners SET pending=? WHERE id=?", (json.dumps(state) if state else None, owner_id))


def meta(key, default=None):
    r = one("SELECT value FROM meta WHERE key=?", (key,))
    return r["value"] if r else default


def welcome(name):
    return (f"Namaskara {name}! I am Billbo. Send me a bill photo or a voice note and I will keep your GST "
            "paperwork ready. I prepare, you or your accountant file.")


def demo_period(today=None):
    """The month whose returns fall due this month (the due dates Billbo shows are this month's).
    The seed's bills are moved into it, so the demo always reads as one consistent month."""
    first = (today or date.today()).replace(day=1)
    return first - timedelta(days=1)  # last day of the previous month


def _in_period(iso, period_end):
    """Keep the seed bill's day of the month, in the demo period's month."""
    day = min(int(iso[8:10]), calendar.monthrange(period_end.year, period_end.month)[1])
    return period_end.replace(day=day).isoformat()


def reset():
    """Drop the demo data (not sign-ins or linked phones) and load the seed: synthetic businesses only."""
    with _lock:
        c = conn()
        for t in RESET_TABLES:
            c.execute(f"DELETE FROM {t}")
        c.commit()
    seed = json.loads((ROOT / "data" / "seed.json").read_text(encoding="utf-8"))
    period_end = demo_period()
    run("INSERT INTO meta(key,value) VALUES('period',?)", (period_end.strftime("%B %Y"),))
    firms = []
    for a in seed["accountants"]:
        firms.append(run("INSERT INTO accountants(name,person,city,phone,email) VALUES(?,?,?,?,?)",
                         (a["name"], a.get("person"), a.get("city"), a.get("phone"), a.get("email"))))
    for c_ in seed["customers"]:
        run("INSERT INTO customers(name,alias,gstin) VALUES(?,?,?)", (c_["name"], c_["alias"], c_["gstin"]))
    ids = []
    for o in seed["owners"]:
        oid = run("INSERT INTO owners(name,business,gstin,lang,plan,accountant_id,phone,city,email,ts) "
                  "VALUES(?,?,?,?,?,?,?,?,?,?)",
                  (o["name"], o["business"], o["gstin"], o["lang"], o["plan"], firms[o.get("accountant", 0)],
                   o.get("phone"), o.get("city"), o.get("email"), now()))
        ids.append(oid)
        run("INSERT INTO messages(owner_id,sender,kind,text,agent,ts) VALUES(?,?,?,?,?,?)",
            (oid, "billbo", "text", welcome(o["name"]), "Orchestrator", now()))
        for p in o.get("parties", []):
            run("INSERT INTO parties(owner_id,kind,name,gstin,alias,phone,city,ts) VALUES(?,?,?,?,?,?,?,?)",
                (oid, p["kind"], p["name"], p.get("gstin", ""), p.get("alias", ""), p.get("phone", ""),
                 p.get("city", ""), now()))
    for b in seed["opening_bills"]:
        oid = ids[b.get("owner", 0)]
        owner_gstin = seed["owners"][b.get("owner", 0)]["gstin"]
        run("INSERT INTO bills(owner_id,direction,party,party_gstin,invoice,date,taxable,gst,route,status,"
            "confidence,problems,ts,source) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (oid, b["direction"], b["party"], b["party_gstin"], b["invoice"], _in_period(b["date"], period_end), b["taxable"],
             b["gst"], "intra" if owner_gstin[:2] == b["party_gstin"][:2] else "inter",
             b.get("status", "posted"), 0.99, json.dumps(b.get("problems", [])), now(), b.get("source", "seed")))
    for oid in ids:
        for g in seed["gstr2b"]:
            run("INSERT INTO gstr2b(owner_id,gstin,invoice,taxable,gst) VALUES(?,?,?,?,?)",
                (oid, g["gstin"], g["invoice"], g["taxable"], g["gst"]))
    for g in seed.get("gstr2b_by_owner", []):
        run("INSERT INTO gstr2b(owner_id,gstin,invoice,taxable,gst) VALUES(?,?,?,?,?)",
            (ids[g["owner"]], g["gstin"], g["invoice"], g["taxable"], g["gst"]))
    audit(None, "System", "reset", "demo data loaded")
