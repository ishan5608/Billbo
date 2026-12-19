# Billbo on real WhatsApp: setup

About 20 minutes the first time. You get a Meta test number that the team's own phones (up to 5) can chat with. Billbo then answers on WhatsApp with the same agents as the web chat, and the web chat and accountant dashboard show the same conversation live.

> **Billbo's main phone channel is now Telegram** ([`TELEGRAM_SETUP.md`](TELEGRAM_SETUP.md)): photos and voice notes work there, with no tunnel or message limit. WhatsApp stays as a second channel.
>
> **For WhatsApp, use the 360dialog Sandbox (section 00).** It is official, free and needs no business verification. Meta's own route stays locked until the business is verified (checked again 12 Dec), and a Twilio trial cannot send free text.

## 00. 360dialog WhatsApp Sandbox (free, text only)

1. On the phone that will demo, send `START` (uppercase) on WhatsApp to **+55 11 4673 3492**. It replies with an API key tied to that phone.
2. Paste the key after `D360_API_KEY=` in `prototype/.env`. The phone's number must be in `WHATSAPP_NUMBERS` (it already is for the team's phone).
3. Double-click `prototype\start_whatsapp_ngrok.bat` and leave it open.
4. Double-click `prototype\setup_360dialog.bat`. It makes a random webhook secret (the sandbox does not sign its webhooks, so the secret in the URL is what keeps strangers out) and points the sandbox at `https://<NGROK_DOMAIN>/webhook/360dialog/<secret>`.
5. Message the sandbox number `due`.

Limits, and what Billbo does about them:
- **25 messages per key in total**, counting every request, even refused ones. Billbo sends each answer as one message, counts them (the Billbo window and `/api/ai` show how many are used; a demo reset does not clear the count) and stops at 25. Rehearse in the web chat and save WhatsApp for the recording.
- **Text only**: the sandbox cannot download photos or voice notes. Billbo answers those with a pointer to the web chat, which reads both.
- **One recipient**: only the phone that sent START.

> **Older note (5 Dec):** the Twilio route (section 0) A brand-new Meta business portfolio can receive messages but cannot send any until the business is verified (error 131031 "Business Account locked", 5 Dec). Twilio's WhatsApp Sandbox needs no business verification. Billbo runs both routes side by side with the same rules; sections 1 to 6 are the Meta route.

## 0. Twilio WhatsApp Sandbox (no business verification)

**Needs an upgraded (paid) Twilio account.** A free trial account ("Try out WhatsApp", number +1 737 221 2163) delivers incoming messages to Billbo, but sends only Twilio's pre-made templates: free text through the API is refused (21654 "ContentSid Required") and a reply in the webhook answer is silently dropped (both tested on 5 Dec). After upgrading, use the classic Sandbox number below with `TWILIO_REPLY=api`. On a trial, the webhook is set in **Home → Send a WhatsApp message → Receive a message → Custom**.

1. Sign up at https://www.twilio.com/try-twilio (free trial; verify your email and phone).
2. Console → **Messaging → Try it out → Send a WhatsApp message**. It shows the sandbox number (+1 415 523 8886) and a code like `join some-words`. From every phone that will demo, send that exact text to the sandbox number on WhatsApp. (The join lasts 72 hours; send it again after that.)
3. On the same page, **Sandbox settings → When a message comes in**: `https://satiable-drove-rubbed.ngrok-free.dev/webhook/twilio`, method **POST**. Save.
4. In `prototype/.env`: `TWILIO_ACCOUNT_SID` and `TWILIO_AUTH_TOKEN` from the Console home page (Account Info). `WHATSAPP_NUMBERS` already lists which phones Billbo serves.
5. Double-click `prototype\start_whatsapp_ngrok.bat` (close an old Billbo window first so the new settings load). The Billbo window should say `WhatsApp via Twilio: on`.
6. Check sending: `python -m billbo.twilio_wa 919876543210`, then message the sandbox number `due`.

Every Twilio webhook is checked against `X-Twilio-Signature` (the auth token signs the URL and fields). If a real message is refused with "bad signature" in the audit log, set `TWILIO_WEBHOOK_URL` to the exact URL from step 3.

What you need for the Meta route: a Facebook account, a phone with WhatsApp, the laptop running Billbo, the Lyzr key you already have, and a free Groq or Hugging Face key for voice notes.

## 1. Photos and voice notes

**Photos (Lyzr).** With `LYZR_API_KEY` already in `prototype/.env`:
1. In Lyzr Agent Studio, create the **Billbo Photo Reader** agent (settings in `lyzr/AGENTS.md`, section 8).
2. Put its ID in `prototype/.env` as `LYZR_AGENT_READER_ID=...`.
3. Check: `cd prototype` then `python -m billbo.lyzr path/to/bill.jpg`. It should print the bill's text.

**Voice notes (free, offline Whisper).** Double-click `prototype\setup_voice.bat`. It installs faster-whisper, downloads Hugging Face's Whisper `small` model once (about 500 MB) and transcribes a test voice note. No key, no account, no cost; works without internet afterwards. Backups, used only if offline Whisper fails:
- Hugging Face Inference: `HF_TOKEN=` (needs paid inference credits on the account).
- Groq: https://console.groq.com, then **API Keys** → **Create**. Put it in `GROQ_API_KEY=` (free, no card).
- Offline: `pip install faster-whisper`. No key; the first voice note downloads the model (about 500 MB).

Check: `python -m billbo.media path/to/voice.ogg` (send yourself a WhatsApp voice note and save it, or record a .wav).

**Voice replies (optional).** With `SARVAM_API_KEY` or `GOOGLE_TTS_API_KEY` in `.env` (or `BILLBO_TTS=local`), Billbo answers a voice note with a short voice message too: on the Meta route it uploads the audio and sends it as an audio message (OGG/Opus or MP3; a WAV is converted with ffmpeg or PyAV, or skipped). Twilio and the 360dialog sandbox stay text only: Twilio needs the audio at a public URL, and the sandbox is text only. Owners type `voice on` / `voice off`. Check: `setup_voice_replies.bat`.

These alone also switch on the web chat's **Photo of a bill or notice** and **Record voice note** buttons, the fallback if WhatsApp or the venue Wi-Fi fails on stage. A Gemini key (`GEMINI_API_KEY`) is optional: Billbo uses it only if Lyzr or Whisper cannot answer.

## 2. Meta app and test number

Meta first asks you to register as a developer, then to link a **business portfolio** (a free Meta Business account). A brand-new Facebook account must wait about an hour before it can create one.

1. Go to https://developers.facebook.com → **My Apps** → **Create app**. Choose the **Connect with customers through WhatsApp** use case (type Business), name it "Billbo", and create it.
2. In the app, open **WhatsApp → API Setup**. Meta gives you a test number. Copy into `prototype/.env`:
   - **Temporary access token** → `WHATSAPP_TOKEN=` (it lasts 24 hours; for the finale, make a permanent one, see step 6)
   - **Phone number ID** → `WHATSAPP_PHONE_NUMBER_ID=`
3. Under **To**, click **Manage phone number list** and add each team phone (Meta sends each a code to confirm).
4. **App settings → Basic → App secret → Show**, copy into `WHATSAPP_APP_SECRET=`.
5. Choose any secret word for `WHATSAPP_VERIFY_TOKEN=` (for example `billbo-tech4bharat-2026`).
6. Link each team phone to a demo owner (1 = Ramesh, 2 = Fathima, 3 = Girish), with the country code and no `+`:
   `WHATSAPP_NUMBERS=919876543210=1,919812345678=2`
   Messages from any other number are ignored.

Check sending: `python -m billbo.whatsapp 919876543210`. Your phone gets Meta's "Hello World" message.

## 3. A public address for the webhook

Meta must reach the laptop over HTTPS. **Best: ngrok's free fixed domain** (the address never changes, so Meta and Twilio are set up once): sign up at dashboard.ngrok.com, put `NGROK_AUTHTOKEN` and `NGROK_DOMAIN` (from dashboard → Domains) in `prototype/.env`, and double-click `prototype\start_whatsapp_ngrok.bat`. It installs ngrok, starts Billbo and opens the tunnel. Requests can be inspected at http://127.0.0.1:4040.

Other free tunnels (their address changes every run):

**Easiest on Windows:** double-click `prototype\start_whatsapp.bat`. If its Cloudflare tunnel hangs at "Requesting new quick Tunnel" (it did on the NITK network, 4 Dec), close it and double-click `prototype\start_whatsapp_backup.bat` instead: it uses localhost.run over Windows' built-in SSH and prints an `https://….lhr.life` address. Each run gives a new address, so update Meta's callback URL each time. It installs cloudflared the first time, starts Billbo in a second window and opens the tunnel; the address is printed and saved in `prototype\tunnel.log`. Or by hand:

```
cd prototype
python run.py                # keeps running; it prints "WhatsApp: on, webhook at /webhook/whatsapp"
```
In a second terminal (install cloudflared once: `winget install --id Cloudflare.cloudflared`):
```
cloudflared tunnel --url http://127.0.0.1:8000
```
It prints an address like `https://something-random.trycloudflare.com`. (`ngrok http 8000` works too.)

## 4. Connect the webhook

1. In the Meta app: **WhatsApp → Configuration → Webhook → Edit**.
2. **Callback URL**: `https://something-random.trycloudflare.com/webhook/whatsapp`
3. **Verify token**: the same word as `WHATSAPP_VERIFY_TOKEN`. Click **Verify and save**. (Billbo must be running.)
4. Under **Webhook fields**, **Subscribe** to `messages`.

## 5. Try it

From a linked phone, message the test number:
- `due` → due dates
- a photo of a bill → "Saved. …", or a question back if a number is unclear
- a voice note: "kal do lakh ka maal Ram Traders Goa ja raha hai" → "I heard: …", then the e-way bill check
- a photo of a GST notice → what it means and the reply date, and your accountant is alerted

Open http://127.0.0.1:8000/chat on the laptop with the same owner selected: the conversation shows up there as it happens.

## 6. Before the finale

- The free tunnel address changes every time cloudflared restarts. Update the Callback URL in Meta each time, or set up a named Cloudflare tunnel.
- Make a permanent token: **business.facebook.com → Settings → System users → Add**, give it the app with `whatsapp_business_messaging` and `whatsapp_business_management`, generate a token, and put it in `WHATSAPP_TOKEN`.
- Never commit `.env`.

## How it is kept safe

- Every webhook is checked against Meta's signature (`X-Hub-Signature-256`, using the app secret); forged calls are refused.
- Only linked numbers are answered. Meta's retries of the same message are handled once.
- Billbo only replies to the owner who wrote. Supplier reminders are still drafts the owner forwards.
- Photos and voice notes are only copied to text (the Lyzr Photo Reader; Whisper for voice). The Lyzr agents read that text, and the rule engine checks every number (GST rate, totals, GSTIN). Voice notes are echoed back to the owner before anything is counted. Anything doubtful is asked back or sent to the accountant. Nothing is filed.

## Things that went wrong on 4 Dec (and the fixes)

- Brand-new Facebook account: Meta refused to create the business portfolio for about an hour.
- Cloudflare quick tunnel hung on the campus network: use `start_whatsapp_backup.bat`.
- The tunnel must forward to `127.0.0.1:8000`, not `localhost:8000` (on Windows `localhost` can mean IPv6 `::1`, and Billbo listens on IPv4 only; the symptom is "no tunnel").
- Webhook verified and `messages` subscribed, but a message from a verified test phone never arrived: Meta delivers only dashboard test webhooks while the app is **unpublished**. Publishing needs a privacy policy URL: https://github.com/ishan5608/Billbo/blob/main/docs/PRIVACY.md (App settings > Basic).
- Meta then asked to confirm the developer account ("unusual activity"); only the account owner can do that.
- The temporary access token lasts 24 hours; make a permanent one (step 6) before the demo.

## Things that went wrong on 5 Dec (and the fixes)

- Messages never reached the webhook although it was verified: the WhatsApp Business Account was not subscribed to the app. Fixed in Graph API Explorer with `POST /<WABA id>/subscribed_apps` → `{"success": true}`.
- localhost.run free tunnels dropped after about 10 minutes and came back with a new address: switched to ngrok's fixed free domain (`start_whatsapp_ngrok.bat`).
- Twilio trial account: incoming messages reached Billbo (signature checked, reply composed), but no reply was ever delivered, by API or by TwiML. Trial accounts only send Twilio templates.
- Replies were accepted by Meta but never arrived. Meta's delivery report said `131031 Business Account locked`; WhatsApp Manager showed "Account restricted: verify your business". A new portfolio cannot send until business verification. Billbo now logs such reports in the audit log ("Meta could not deliver a reply"). Workaround: the Twilio route (section 0).
