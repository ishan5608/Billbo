# Billbo on real WhatsApp: setup

About 20 minutes the first time. You get a Meta test number that the team's own phones (up to 5) can chat with. Billbo then answers on WhatsApp with the same agents as the web chat, and the web chat and accountant dashboard show the same conversation live.

What you need: a Facebook account, a phone with WhatsApp, the laptop running Billbo, and a Gemini API key so real photos and voice notes can be read.

## 1. Gemini key (photos and voice notes)

1. Go to https://aistudio.google.com, sign in, then **Get API key** → **Create API key**.
2. In `prototype/.env` put `GEMINI_API_KEY=...`.
3. Check it: `cd prototype` then `python -m billbo.media path/to/any_bill_photo.jpg`. It should print the bill's text. A voice note works the same way: `python -m billbo.media note.ogg`.

This step alone also switches on the web chat's **Photo of a bill or notice** and **Record voice note** buttons, which is the fallback if WhatsApp or the venue Wi-Fi fails on stage.

## 2. Meta app and test number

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

Meta must reach the laptop over HTTPS. Use a free tunnel:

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
- Photos and voice notes: Gemini only copies the text or the spoken words. The Lyzr agents read that text, and the rule engine checks every number (GST rate, totals, GSTIN). Anything doubtful is asked back or sent to the accountant. Nothing is filed.
