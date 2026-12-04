# demo-web: the safe demo, no WhatsApp

This branch is frozen at the prototype from before the real-WhatsApp work (Lyzr agents, owner web chat, accountant dashboard, mock GST portal, sample bill/notice/voice buttons). Nothing here needs Meta, Twilio, a tunnel or a phone, so it can be demoed any time.

Run it:
```
cd prototype
python run.py --reset
```
Open http://127.0.0.1:8000 and follow the demo script on the home page. With `LYZR_API_KEY` in `prototype/.env` the Lyzr agents answer; without it Billbo runs on its own rules.

Real WhatsApp, real photo uploads and voice notes live on `main` (see `docs/WHATSAPP_SETUP.md` there). Keep new work on `main`; only bring a fix here if the demo itself breaks.
