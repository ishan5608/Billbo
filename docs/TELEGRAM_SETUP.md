# Billbo on Telegram (the main chat channel)

Billbo's main phone channel, chosen on 12 Dec 2026 after live tests: everything works here. It's free and needs no business verification, no message limit for a demo, and **no tunnel**: Billbo fetches new messages from Telegram itself (long polling). Text, bill photos, PDF bills, GST notice photos and voice notes all work, with the same agents and rules as WhatsApp.

About 5 minutes.

## 1. Make the bot
1. In Telegram, open **@BotFather** (the blue-tick one) and send `/newbot`.
2. Give it a name (e.g. `Billbo Demo`) and a username ending in `bot` (e.g. `billbo_demo_bot`).
3. BotFather replies with a **token** like `123456789:AA...`. Paste it after `TELEGRAM_BOT_TOKEN=` in `prototype/.env`. It is a password: never commit it or post it.

## 2. Link your chat (no .env editing)
1. Double-click `prototype\start_telegram.bat` (or run `python run.py` in `prototype`). The window should say `Telegram: on, polling for messages`.
2. Open http://127.0.0.1:8000, sign in as the business, and go to **Business and phone**.
3. Tap **Connect Telegram**, then **Open Telegram** on the phone (or send `/start CODE` to the bot). Billbo answers "Linked!" and the workspace shows the phone as linked within a few seconds.

Each business links its own phone the same way, so many owners can use one bot. The code works once, for 30 minutes. Links survive a demo reset. `TELEGRAM_CHATS` in `.env` still works as a fixed list.

## 3. Try it
- `due`: due dates
- a photo of a bill: "Saved. ...", or a question back if a number is unclear
- a voice note: "kal do lakh ka maal Ram Traders Goa ja raha hai" gives "I heard: ...", then the e-way bill check (needs offline Whisper: `setup_voice.bat`)
- a photo of a GST notice: what it means, the reply date, and an alert to the accountant
- voice replies: after a voice note, Billbo also answers with a short voice note (the first two sentences, in Hindi, Kannada or English, rupees read the Indian way). Needs a voice: `SARVAM_API_KEY` (best for Indian languages) or `GOOGLE_TTS_API_KEY` in `.env`, or `BILLBO_TTS=local` for a free offline voice (espeak-ng or the Windows voices). Type `voice on` for voice after every message, `voice off` for never, `voice auto` for the default. Check with `setup_voice_replies.bat`. With no voice set up, replies stay text only.

Open http://127.0.0.1:8000/chat with the same owner selected: the conversation shows up there too, and on the accountant dashboard.

## Checks
- `python -m billbo.telegram` says whether the token works and which bot it is.
- If the window says "could not reach Telegram", the network is blocking api.telegram.org. Use a phone hotspot.

## How it is kept safe
- Only chats linked from the workspace (or listed in `TELEGRAM_CHATS`) are served. Any other chat gets one note on how to connect, and nothing else.
- Each message is handled once, even if Telegram sends it again.
- The bot token never appears in the audit log or in `/api/ai`.
- Billbo only replies to the owner who wrote. Supplier reminders stay drafts. Nothing is filed.
