"""Scheduler: Billbo's own clock, for messages nobody asked for yet (due-date nudges, the weekly digest).

Jobs register with every(name, seconds, fn). fn(now) is called about every `seconds` while the server runs,
in one background thread; a job must be idempotent (remember what it already sent, e.g. in the meta table),
because a restart runs it again. A failing job is logged and retried on the next tick; it never stops the others.
run_once(now) runs every job now (tests and `python -m billbo.scheduler`).
"""
import threading
import time
import traceback

from . import db

TICK = 30  # seconds between checks
_jobs = {}  # name -> {"every": seconds, "fn": fn, "last": ts}
_thread = None
_stop = threading.Event()


def every(name, seconds, fn):
    _jobs[name] = {"every": seconds, "fn": fn, "last": 0.0}


def run_once(now=None, force=True):
    """Run the jobs that are due (all of them when force). Returns {name: result or 'error: ...'}."""
    now = time.time() if now is None else now
    out = {}
    for name, j in list(_jobs.items()):
        if not force and now - j["last"] < j["every"]:
            continue
        j["last"] = now
        try:
            out[name] = j["fn"](now)
        except Exception as e:  # noqa: BLE001 - one broken job must not stop the others
            out[name] = f"error: {type(e).__name__}: {e}"
            db.audit(None, "Scheduler", f"job {name} failed", traceback.format_exc()[-200:])
    return out


def _run():
    while not _stop.wait(TICK):
        run_once(force=False)


def start():
    global _thread
    if _thread and _thread.is_alive():
        return
    _stop.clear()
    _thread = threading.Thread(target=_run, name="billbo-scheduler", daemon=True)
    _thread.start()


def stop():
    _stop.set()


if __name__ == "__main__":
    print(run_once())
