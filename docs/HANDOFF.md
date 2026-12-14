# Billbo handoff notes

Read this first if you are picking the project up (a teammate, or an AI assistant on any model).

## STATUS (14 Dec 2026, night): the AI Accountant (renamed everywhere)
- **Billbom is now "Billbom, your AI Accountant" (Ishan, 14 Dec), in every place it appears:** the app (chat window, mood bubble, palette, plan choices, sign-up), Telegram help and the bot's command menu, plan copy, rule card `PRICE-ULTRA`, code comments, README, `lyzr/AGENTS.md`, this handoff and `docs/PROTOTYPE_SUBMISSION.md`. Typing "master accountant" in a chat still opens the monthly review, so owners who learned the old words are not stuck. Internal keys are unchanged: the agent key `master` in `lyzr_agents.json`, the Lyzr agent id, and the mascot file names.
- **Lyzr Studio:** the agent is renamed "Billbo AI Accountant" and its instructions begin "You are the Billbo AI Accountant"; checked after saving and reloading that the model is still Claude Opus 5.5.
- **Prototype deck (`Billbo_Prototype_Deck.pdf`):** its four text mentions were rewritten in place in the deck's own typeface (DM Sans, sized to the original word widths), and the two screenshots that showed the old name (slides 4 and 9, the same files as the README's `docs/screenshots/owner_chat.jpg` and `owner_billbom.jpg`) were retaken in the same state (Anil Electricals, dark, AI off, 1440 x 900). Nothing else on the slides moved.
- **HackCulture form:** answers 2, 3 and 4 now say AI Accountant and the new deck is uploaded (saved with "Update", 14 Dec 22:19; status still Pending). The organisers moved the prototype deadline to **16 Dec, 11:59 PM IST**.
- **LinkedIn demo video** (`Billbo_LinkedIn_Demo.mp4` on Ishan's laptop, 51.5 s, not posted yet): the two shots that showed the old name were rebuilt frame by frame from the new screenshots, following the original zoom and fades, and the caption now reads "Billbom, the AI Accountant, reviews your month." (built from the video's own letters). No frame shows the old name.
- **Walkthrough video re-cut (14 Dec, night):** every "Master Accountant" in the web screens and captions of `Billbo_Prototype_Walkthrough.mp4` now reads "AI Accountant" (chat page header, the Telegram section's side text, the Billbom caption, window header and greeting, and the plan box on the business page), patched frame by frame in the original recording; the real Telegram screens were not touched. OCR of the new file finds no "Master". Uploaded as a new unlisted video, https://youtu.be/nUJALt5pQAU, with the same title and description, and the form's demo-video link now points to it (saved with Update; status still Pending). The old video (https://youtu.be/vRCcGTHYK6c) is still unlisted on the channel.

## STATUS (14 Dec 2026, early morning): final checks before submitting
- **Form checked (read only, 14 Dec, 01:30):** the HackCulture "Prototype Development" submission matches `docs/PROTOTYPE_SUBMISSION.md` word for word (title, five answers, deck, GitHub, video). Status is still **Pending**: someone on the team must press "Submit for Evaluation" before 15 Dec, 11:59 PM IST. Links checked: the GitHub repo is public and up to date; the uploaded deck is `Billbo_Prototype_Deck.pdf` (same bytes, 12 slides) and opens without signing in; the video is **Unlisted** on YouTube (anyone with the link can watch; switch to Public if the team wants no doubt about "publicly accessible"), and its HD version was still processing at 01:30. The form's tech answer says 133 tests; there are now 134 (not worth editing).
- **Reply language fixed:** Billbom and the Assistant now answer in the language of the question (`advisor.question_language`: Devanagari, Kannada script, or Hindi or Kannada typed in Roman letters, so Hinglish gets Hinglish), then the Router's guess, then the owner's setting. Before, `/Billbom` skipped the Router and a Hinglish question got English. Live check: "/Billbom GSTR-1 ki date nikal gayi, ab kya karu?" was answered in Hinglish. Fixed replies from the rule engine (saved, e-way needed) still follow the owner's saved language (English, Hindi or Kannada).
- **Notice papers fixed:** no repeated e-way line ("E-way bills, if any" and "E-way bills generated in the period"), and "Sales register" and "Purchase register" are no longer treated as one paper (the form-name pattern took "register" for a REG- form).
- **Live test pass (14 Dec, 01:35 to 01:45, Ishan's laptop, Telegram Web as Anil Electricals, AI on):** Hinglish /Billbom (Hinglish answer, figures from FACTS), a bill photo through the web chat upload (Photo Reader read it; Intake saw it was made out to another business and asked purchase or sale instead of guessing), "kal 3 lakh ka maal Ram Traders Goa ja raha hai" (e-way draft), vehicle number (draft complete, nothing generated), a typed ASMT-10 notice (form, deadline, amount, meaning, papers, accountant alerted), and the accountant workspace (Meera Shetty & Co.) showing the notice and the Telegram activity. Light and dark themes and the phone layout checked on every owner page and the accountant's client list: nothing wider than the screen, no script errors. Not re-run tonight: a recorded voice note (Whisper code unchanged since the 12 Dec live test). Lyzr credits left: 76.35 (129 runs in 7 days, 0% errors). A personal agent on the same Lyzr account shares these credits.
- Test messages left in the live data: Anil's Ram Traders e-way draft (vehicle KA19AB4321), an ASMT-10 notice, and a bill photo in Fathima General Stores' web chat waiting on "purchase or sale?" (the browser was signed in as Fathima). "Reset the demo data" on the sign-in page clears them before any recording.

## STATUS (13 Dec 2026, night): prototype-round submission
- Submission materials (deck, video, YouTube text, form answers) do not name Claude or Anthropic beyond the model table on the "How it works" slide and the model names in the form's tech-stack answer (Ishan, 14 Dec). No "Anthropic only" phrasing.
- The team's name on HackCulture is **billbo** (Team Billbo), not welovefrontshots (Ishan, 14 Dec). The Round 1 deck `Billbo_Deck.pdf` still says welovefrontshots; it was already submitted, so it is left as it is.
- HackCulture "Prototype Development" form (closes 15 Dec, 11:59 PM IST) filled from `docs/PROTOTYPE_SUBMISSION.md`: title, five answers, deck `Billbo_Prototype_Deck.pdf` (12 slides, new palette, real screenshots), GitHub link. Deployed link left empty (Billbo runs locally by design).
- The team has not interviewed MSME owners or accountants yet; the form says NA honestly and lists the field test planned before the finale. Replace this when the interviews happen.
- Demo video: a captioned 3:54 walkthrough (web workspace with the AI agents off, plus a Telegram section built from real Telegram Web screens of the bot chat on 12 and 13 Dec: bill photo, voice note, Hinglish e-way, review, Hindi answer, /Billbom) is on YouTube (unlisted): https://youtu.be/nUJALt5pQAU, and in the form. Rendered frame by frame on a stepped clock, so it plays smoothly. The submission still says "Pending" until someone presses "Submit for Evaluation".
- README now has screenshots (`docs/screenshots/`), the Assistant and Billbom agents, 133 tests and the Telegram-first architecture.

## STATUS (13 Dec 2026, early morning): Billbom, the AI Accountant, floats in the workspace

- **Billbom is the AI Accountant's name and Billbo's mascot (Ishan, 13 Dec).** The "AI Accountant" tab is gone from the owner workspace; instead Billbom floats around the work area (`prototype/web/billbom.js`, styles at the end of `ui.css`). It never rests on content: it only sits where no card, table, text, button or field is under it (computed from the page's boxes on a 16 px grid, never right under the pointer), and moves there within 0.6 s whenever the page changes (navigating, scrolling, a dialog or toast, the page finishing loading). On pages with no empty spot big enough (chat, settings, most phone screens) it tucks into the right edge and peeks out; pointing at it slides it out. It wanders to another free spot only after 5 to 6 seconds without mouse, scroll or keyboard use, can be dragged and parked (kept until you change page), stops as soon as the pointer comes near (so it is never a moving target), does not pop its mood bubble while peeking or while you are busy, and stands still under "reduce motion". The happy mood was toned down on 13 Dec (soft smile, one arm up, slower sparkles; also in /mascots-v3).
- **Billbom is one living octopus (Ishan's single-rig design, 13 Dec; `prototype/web/octopus.js`, showcase /mascots-v3).** Drawn and animated in code with springs: four moods glide into each other (ready teal with a waving arm, thinking indigo with an arm at the chin and orbiting pearls, happy emerald with crescent eyes and raised arms, alert coral with flared arms and pulsing rings). Two behaviours of the same octopus replace the v1/v2 sprite split: resting while idle (just showing the mood: slower, half-lidded, eyes only drift, 30 frames a second) and awake while active (chat window open or working: full motion, eyes follow the pointer, 60 frames, a "boop" squish when it wakes or is tapped). It leans in and trails its arms when it swims to a new spot. Under "reduce motion" it draws one still frame per mood. The four sea-creature sprites (/mascots, /mascots-v2) stay as earlier explorations. Ishan's uploaded showcase had the same broken SVG-export string as the earlier two (fixed), and its sample bubble said "GSTR-3B is filed" (changed: Billbo prepares, a person files). Idle mood comes from `GET /api/v2/billbom` (`billbo/mascot.py`, computed from the owner's figures, no AI): alert for credit held back, an owner due date within 3 days, or a notice with the accountant; thinking for bills waiting for review, a question with the accountant, or an e-way draft waiting for a vehicle; happy when all is clear. Hover or focus shows the mood in a speech bubble; an alert is said once per visit.
- **Billbom controls itself (13 Dec, Ishan: "let Billbom control itself").** With every answer and review, the AI Accountant agent also picks its own mascot mood, a gesture (wave, nod, boop, cheer) and a speech-bubble line of at most 12 words. Billbo asks for this in each message (`advisor.MASCOT_ASK`; the Lyzr agent's own instructions are unchanged), strips the `MASCOT:` line before anyone sees the reply, and runs the same figure check over it (a made-up figure in the bubble sends the question to the accountant like any other). An unknown mood is ignored, and ESCALATE still wins. The choice is stored in `billbom_state` with a fingerprint of the books and holds until they change (a bill, a draft, credit, GST to pay). Then, the next time the workspace asks, Billbom is asked once in the background to look at the books and choose again (`advisor.mascot_mood`, "MODE: mascot", at most once per owner every 10 minutes, Ultra only). Until it has chosen, with the AI off, or for Free and Plus owners, the computed mood below shows. The bubble is signed "Billbom" when the words are its own. Movement stays automatic (it keeps out of the way, below).
- **Chat window:** tapping Billbom opens a chat window it perches on (awake and ready; thinking while working; happy after an answer; alert when a question goes to the accountant). It shows Billbom's own thread (messages with `kind='billbom'`), so `/Billbom` questions from Telegram appear there too. Free and Plus owners get the Billbo Ultra card there instead (demo switch, no payment). Palette: "Talk to Billbom", "Review my month". The old `#master` link opens the window.
- **`/Billbom <question>`** in Telegram, WhatsApp or the web chat goes straight to the AI Accountant agent, whatever the question is about, and before any waiting question (vehicle number and so on). `/Billbom` alone (or with a greeting) answers with a computed status line, no AI credits; `/Billbom review` is the monthly review. Case does not matter; `/billbom@BotName` works in groups. Free and Plus owners get the Ultra line. The Telegram bot's "/" menu lists `/billbom` (set with setMyCommands when polling starts). Replies are signed "Billbom" (was "AI Accountant").
- Tests: 129 passing (7 new for /Billbom, the Telegram route, the mascot endpoint and the mood).

## STATUS (12 Dec 2026, night): Billbo answers everything; Billbo Ultra and the AI Accountant; new palette
- **Every message gets a real answer.** Anything the fixed commands and specialist agents do not take (questions, greetings, advice, "kitna GST bharna hai aur kyun?") now goes to a new Lyzr agent, **Billbo Assistant** (Claude Sonnet 5.5), instead of the old help menu. `billbo/agents/advisor.py` builds a FACTS block in code (month summary, credit held back and why, bills waiting, due dates, documents, latest bills, rule values) and the agent may only use figures from it. An answer with any other figure is asked again once, then the question goes to the accountant as a "Question for the accountant" draft (shown on both workspaces; the accountant's next message marks it answered). The agent can also say `ESCALATE:` itself. With AI off, greetings get a status line and real questions go to the accountant, so nothing is left unanswered.
- **Billbo Ultra (₹399 a month, target; rule card `PRICE-ULTRA`)** includes Plus and adds the **Billbo AI Accountant** agent (Claude Opus 5.5): deeper FACTS (supplier scorecard, parties), judgement and priorities, and a monthly review ("review" in any chat, or the new **AI Accountant** page in the owner workspace). Free and Plus owners see an upsell there. Ultra is a plan choice on sign-up, in Business and phone, in the accountant's "Add a client", and by chat ("upgrade to ultra"). Accountant billing counts Ultra revenue. Anil Electricals (Meera Shetty & Co.) is the seeded Ultra business.
- **Palette** (Ishan, 12 Dec, second change the same night): charcoal `#222629`, graphite `#474B4F`, slate `#6B6E70`, lime `#86C232`, moss `#61892F`. **Dark is now the default look**; a light theme derived from the same colours is one click away. Amber and red only for warnings and risk. Applies to the workspace (`ui.css`), the classic pages (`style.css`) and the favicon. The saved theme key is now `billbo_theme_v2`, so every browser starts on the new dark look.
- **Live end-to-end test (12 Dec, 20:30 to 20:45, Ishan's laptop, Telegram Web):** workspace reset (demo month November 2026), Telegram linked to Anil Electricals with a one-time code, then on Telegram: greeting, Hinglish "kitna GST bharna hai aur kyun?" (answered in Hinglish with reasons), "review" (AI Accountant priorities), a typed purchase bill (saved, supplier reminder drafted), "2 lakh ka maal Goa" (e-way draft, then vehicle number), and a person-only question (passed to Meera Shetty; her reply reached Telegram and marked it answered). The web chat showed the same conversation. Bugs found and fixed the same night: the `.env` chat mapping overrode a workspace link; "summary + suggest what to do" got bare figures; agent markdown showed as raw asterisks; a thank-you got a long answer; a second Billbo could silently share port 8000 with an old one (now refused; `/api/version` shows which code answers).
- Agent specs: `lyzr/AGENTS.md` sections 9 and 10. Tests: `tests/test_advisor.py` (13 tests; 122 in all). Live playground checks of both agents passed the figure check (AGENTS.md).

## Logo, mascot and interaction pass (12 Dec 2026, late)
- **Logo:** a lime bill with a torn edge, two printed lines and a tick ("your bills, sorted"), with the wordmark in Bahnschrift SemiBold. Files: `prototype/web/logo.svg`, `logo-mark.svg`, `favicon.svg`; inline in the workspace as `LOGO_MARK` / `brandHTML()` in `ui.js`.
- **Mascots (from Ishan's showcases, 12 Dec; floating in the app since 13 Dec as Billbom, see above):** four plush sea creatures in the same lime accountant's eyeshade, one per mood (ready = lobster, thinking = octopus, happy = sea turtle, alert = pufferfish). Two versions:
  - **v1** (`prototype/web/mascots.html`, /mascots): one round plush body for all four; files in `prototype/web/mascot/` (used by /brand today).
  - **v2** (`prototype/web/mascots-v2.html`, /mascots-v2): distinct anatomy (lobster with pincers, legs and tail fan; high-dome octopus with six tentacles; turtle with head, shell and flippers; three-quarter pufferfish with tail fin) and a slime morph between moods; files in `prototype/web/mascot/v2/`.
  - Both showcase pages had the same broken JavaScript string (the SVG download line) that stopped every script on the page; fixed in both. `python design/extract_mascots.py` cuts each version's creatures out as standalone SVGs that animate themselves (off under "reduce motion"), plus a round avatar per mood framed on the face.
  - **Comparison:** /mascots/compare shows both side by side (dark and light, avatars at 72/48/32 px, a scorecard). Claude's recommendation: v2's creatures (each mood readable from its shape, even at 32 px), with v1's lighter switch effect when the mascot floats in the workspace (v2's slime hides the creature for most of a second and is heavier). Ishan chose both on 13 Dec: v1 for idle mood, v2 when Billbom is active.
  - **Next step agreed with Ishan:** make the chosen set float around the workspace, switching mood with what Billbo is doing.
- **Background grid:** faint ledger lines with dots at the crossings on every workspace page, the sign-in page and /brand; around the pointer the lines and dots light up in lime, and a click sends a ring of light out. Drawn on one canvas (`bgGrid()` in `ui.js`), redrawn only when the pointer moves; static for touch screens and "reduce motion".
- **Interaction:** Ctrl+K (or /) command palette to jump to any page, client, customer or action; chat suggestion chips and a "Billbo is typing" bubble; the GST statement's lines open the bills or credit behind them and the GST-to-pay figure counts up once; due dates have a meter that fills as the date nears (amber within 3 days); skeleton loading; press and hover feedback; everything respects "reduce motion". GST rate choices in the bill forms now match the rule card (0, 5, 18, 40, 3, 0.25 percent).

## Earlier status (12 Dec 2026, evening): the Billbo workspace
Billbo is now a multi-user working environment, not a demo page (built 12 Dec for the 14 Dec target). Open http://127.0.0.1:8000 and sign in:
- **Sign-in:** pick an account or create a business or firm account. It's a local demo, so there are no passwords, but every `/api/v2` call is checked: an owner sees only their own business, and an accountant only their own clients.
- **Owner workspace (`/app`):** this month's GST as a ledger, chat with Billbo (text, photos and PDFs, voice), bills (add, correct, remove; checked and audited), customers and suppliers (filled automatically from bills), input credit, returns and documents, CSV exports, business details, accountant and plan.
- **Accountant workspace (`/firm`):** clients sorted, a review queue across clients, client detail (bills, chat, credit, documents, activity), messages to a client that also reach their Telegram, notices and drafts, billing, adding clients.
- **Hands-free linking:** "Connect Telegram" or "Connect WhatsApp" gives a one-time code inside a t.me or wa.me link, and the bot links the phone with no `.env` editing. Links and sign-ins survive a demo reset.
- **Seed:** two firms (Suresh Rao & Associates; Meera Shetty & Co.) and seven synthetic businesses with bills and GSTR-2B data. On a laptop with an old `billbo.db`, use "Reset the demo data" on the sign-in page once.
- **Code:** `billbo/workspace.py` (accounts, access, data entry, linking) and `billbo/webapi.py` (the `/api/v2` routes), plus `web/ui.css`, `web/ui.js`, `index.html`, `app.html` and `firm.html`. The old demo is at `/classic/chat`. 107 tests.

## Earlier status (12 Dec 2026)
**Telegram is Billbo's main chat platform** (Ishan's decision, 12 Dec, after live tests: text, bill photos, PDF bills, notices and voice notes all work; clear English voice notes transcribe well). It is on `main`. WhatsApp through the 360dialog Sandbox stays as a second, text-only channel.

| Branch | What |
|---|---|
| `main` (93 tests) | Everything: **Telegram bot (main channel)**, WhatsApp via 360dialog (text only, 25 messages per key, Billbo counts them), and the Meta and Twilio routes (built; sending blocked, see below). |
| `telegram` | Same commits as `main`; kept so old links work. Do new work on `main`. |
| `demo-web` (`57cbafa`) | Prototype from before the WhatsApp work: web chat demo only, the no-pressure fallback (`DEMO_BRANCH.md`). |

Live tests on 12 Dec (Ishan's phone, Telegram Web and WhatsApp Web) found and fixed two flows: a short typed GST notice that names its form is now read at once, and a bill photo's purchase-or-sale is worked out from the owner's own GSTIN (and the question is remembered when Billbo must ask).

**360dialog setup (second channel, WhatsApp text):**
1. Send uppercase `START` on WhatsApp to +55 11 4673 3492.
2. Paste the key into `D360_API_KEY` in `prototype/.env`.
3. Run `start_whatsapp_ngrok.bat`, then `setup_360dialog.bat`. It makes `D360_WEBHOOK_SECRET` and registers `https://satiable-drove-rubbed.ngrok-free.dev/webhook/360dialog/<secret>`; the sandbox doesn't sign webhooks, so the secret in the path is the guard.
4. Message `due`.

**Telegram setup (main channel):**
1. Get a bot token from @BotFather and put it in `TELEGRAM_BOT_TOKEN`.
2. Run `start_telegram.bat` and message the bot. It replies with your chat id.
3. Set `TELEGRAM_CHATS=<id>=1`.

**Why not Meta or Twilio:**
- Meta still blocks sending (checked 12 Dec): "This account cannot message on WhatsApp yet... verify your business" (error 131031). The portfolio is business 2094909684521729, WABA 3769606423221080, app 1169600168936116.
- A Twilio trial (account AC238c…) receives messages but sends only Twilio templates (21654), and drops replies in TwiML too. An upgraded Twilio account would work with `TWILIO_REPLY=api`.

Secrets live in `prototype/.env` only (never commit): Lyzr, HF, WhatsApp token/app secret/verify token, NGROK_AUTHTOKEN, TWILIO_AUTH_TOKEN, D360_API_KEY/D360_WEBHOOK_SECRET, TELEGRAM_BOT_TOKEN.

## What this is
Billbo is team Billbo's entry for Tech4Bharat (GAVS Hackathon 2026), theme MSME Finance and Compliance, problem 3.1. Team: Ishan Ahirwar, Jaideep Mudigolam, Kush Saraogi, NIT Karnataka, Surathkal. Tagline: "No more bag of bills." Billbo is a set of WhatsApp AI agents that prepare a micro business's GST paperwork and never file it.

## Dates
- 20 Nov 2026, 11:59 PM IST: idea submission closes on HackCulture
- 23 Nov: shortlist; prototype round runs to 15 Dec, 11:59 PM
- 27 Dec: finale at Bangalore Palace

## Where everything is
Local folder: `C:\Users\ITS Laptop\Desktop\Hackathon\T4B\billbo` (a git repo; branches `main`, `telegram` (same as main), `demo-web`).
GitHub: https://github.com/ishan5608/Billbo (public; renamed by Ishan, the local `origin` points here).

| Path | What |
|---|---|
| `SUBMISSION.md` | Title, brief and detailed explanation for the HackCulture form |
| `Billbo_Deck.pdf` | 6-slide deck for the form's upload box (an editable Slides copy exists in Claude). Has uncommitted local edits since 5 Dec, left untouched. |
| `docs/PLAN.md` | Week-by-week plan, roles, risks |
| `docs/WHATSAPP_SETUP.md` | 360dialog, Meta and Twilio setup, tunnels, and everything that went wrong on 4–5 Dec |
| `docs/TELEGRAM_SETUP.md` | Telegram bot setup (the main channel) |
| `prototype/` | Working prototype (run `python run.py`, open http://127.0.0.1:8000) |
| `rules/rule_cards.json` | Every limit, due date, GST rate, price and notice explanation |
| `lyzr/AGENTS.md` | The ten AI agents on Lyzr Agent Studio: IDs, models, exact instructions, test results |
| `prototype/billbo/lyzr.py` | Lyzr client plus the checks every AI answer must pass |
| `prototype/billbo/whatsapp.py` | Meta WhatsApp Cloud API route, and the message handling every channel shares |
| `prototype/billbo/dialog360.py` | 360dialog Sandbox route (text only, 25-message budget, secret webhook path) |
| `prototype/billbo/twilio_wa.py` | Twilio WhatsApp route (reply modes `twiml` / `api`) |
| `prototype/billbo/telegram.py` | Telegram bot, the main chat channel (long polling, no tunnel) |
| `prototype/billbo/workspace.py`, `webapi.py` | The multi-user workspace: accounts, access checks, data entry, phone linking, `/api/v2` |
| `prototype/web/app.html`, `firm.html`, `index.html`, `ui.css`, `ui.js` | Owner workspace, accountant workspace, sign-in, shared design and chat |
| `demo/` | Small command-line demo of the rule engine |

The claude.ai project "T4B" holds copies of the plan and submission text.

## Decisions already made (do not change without asking the team)
- Name Billbo; palette (Ishan, 12 Dec): charcoal `#222629`, graphite `#474B4F`, slate `#6B6E70`, lime `#86C232`, moss `#61892F`; dark by default; the light theme uses warm paper #E7E3D4 wherever it used white (Ishan, 13 Dec), on a slightly deeper #DAD5C3 page; amber and red only for warnings and risk.
- Business model: Free for owners; Accountant plan at a target of Rs 99 per client per month (main revenue); Billbo Plus for owners at a target of Rs 149 per month; Billbo Ultra (Plus and the AI Accountant agent) at a target of Rs 399 per month (Ishan, 12 Dec). First town: Mangaluru.
- Six agents: Intake, Ledger, ITC Guard, Dispatch, Returns & Deadlines, Notice Helper, plus an orchestrator.
- AI runs on Lyzr Agent Studio (the team got $100 of Lyzr credits on being shortlisted). Ten Lyzr agents: Router, Intake, Notice Helper, Photo Reader, Supplier Reminder, Returns Explainer, Reply Writer, Assistant, AI Accountant (Ultra only), and a manager Orchestrator. **Anthropic models only** (decided 4 Dec): Claude Sonnet 5.5 for Intake, Router, Notice Helper, Photo Reader and Orchestrator; Claude Haiku 5.5 for Reply Writer, Supplier Reminder and Returns Explainer; Sonnet 5.5 for the Assistant and Opus 5.5 for the AI Accountant (12 Dec). The code calls the specialists directly; the manager agent is for demos inside Lyzr Studio.
- Speech-to-text for voice notes: Hugging Face's Whisper model (`small`) running on the laptop with faster-whisper: free, no key, offline after one download (`prototype/setup_voice.bat`). Lyzr's voice agents only handle live calls. Hosted Hugging Face Whisper needs paid credits.
- WhatsApp tunnel: ngrok free fixed domain (5 Dec), because free localhost.run tunnels dropped every ~10 minutes and Cloudflare quick tunnels hung on the campus network.
- **Main chat platform: Telegram** (12 Dec). WhatsApp (360dialog Sandbox now; Meta Cloud API once the business is verified) is the second channel. The pitch still says owners live on WhatsApp; Billbo is channel-agnostic and every channel shares the same agents and rules. A web-only demo is always kept on `demo-web`.

## Rules the code must keep
1. Prepare, never file. No agent code may write to `filings` or generate a real e-way bill; only a person on the mock portal does. A test enforces this.
2. No AI arithmetic on tax. Numbers come from `rules/rule_cards.json` through `prototype/billbo/rules.py`.
3. Anything that leaves the chat needs the owner's approval (for example supplier reminders are drafted, the owner forwards them).
4. Free-plan owners still get safety warnings (e-way limit, notice deadline); only the convenience features are held back.
5. Standard library only in the prototype, so it runs with plain Python and no installs (every outside service is called with `urllib`; offline Whisper is an optional install).
6. Synthetic data only. On every phone channel, only the team's own phones or chats (`WHATSAPP_NUMBERS`, `TELEGRAM_CHATS`) are answered.
7. AI is optional and checked. With no `LYZR_API_KEY` (or `BILLBO_AI=off`) Billbo runs on its own rules. Every Lyzr answer goes through `billbo/lyzr.py` checks. Tests use a fake Lyzr and must never call the real one.
8. Photos and voice notes are only *copied* to text (`billbo/media.py`); the Lyzr agents and the rule engine then treat that text like a typed bill or message. Tests use fakes for every outside service (Lyzr, speech-to-text, Meta, Twilio, 360dialog, Telegram).

## Working agreement with Ishan
- Ishan has given full access for this project: commit and push on your own as the project is refined; don't wait to be asked.
- Commit only after the tests pass. Write clear commit messages.
- Commits go under Ishan's name only (Ishan Ahirwar <ishan5608@users.noreply.github.com>). No co-author or session lines in commit messages.
- Accepting terms, typing secrets or passwords into sites: Ishan does those himself.

## How to check your work
```
cd prototype
python -m unittest discover -s tests      # 134 tests on main (no network, no credits)
python -m billbo.lyzr                      # optional: checks the real Lyzr connection
python -m billbo.dialog360                 # optional: 360dialog status and sandbox messages used
python -m billbo.telegram                  # optional: checks the Telegram bot token
python run.py --reset                      # then click through the demo script on the home page
```
On Windows: `setup_voice.bat` (offline Whisper, once), `check_live.bat` (real services), `start_whatsapp_ngrok.bat` (Billbo + fixed tunnel; requests at http://127.0.0.1:4040), `setup_360dialog.bat`, and `start_telegram.bat` (the main channel; no tunnel needed).

Check both light and dark themes after any change to `prototype/web/`.

## What is simulated in the prototype
- Phone channels, real bill/notice photos (also PDF bills) and real voice notes are built; see the status section for what each channel allows.
- The sample buttons in the web chat stay for a demo with no keys or no internet. On `main` the web chat also has real photo-upload and voice-record buttons.
- The GST portal is a mock. Nothing is filed.
- Hindi and Kannada replies in `prototype/billbo/i18n.py` cover only the most common messages and need a native speaker's review.

## Open items
- Voice notes: clear English transcribes well (Ishan, 12 Dec). Hindi, Kannada and noisy audio need more testing; Whisper `small` is weaker there (try `medium`, or AI4Bharat's Indic models).
- Decide with the team whether the pitch (SUBMISSION.md, deck) should say "Telegram today, WhatsApp next".
- Playground checks on the Anthropic models: Supplier Reminder, Returns Explainer and Orchestrator are not re-checked yet.
- Whisper's Kannada is weaker than its Hindi and English; AI4Bharat's Indic speech models are the next thing to try.
- Prototype submission closes 15 Dec, 11:59 PM. The HackCulture form is filled and saved (14 Dec) but still "Pending": press "Submit for Evaluation" before the deadline.
- Field interviews (3 owners, 1 accountant) to replace target numbers with real ones.
- Rule cards, GST rates and notice explanations are illustrative; an accountant must review them. Keep "target" numbers labelled as targets.
- Git through the desktop bridge: lock files under `.git` cannot be deleted, so move them aside (`stale-*`) after each commit. Pushing: commit locally, make a bundle, push it from the cloud workspace with Ishan's GitHub connection, then `git update-ref refs/remotes/origin/<branch> <sha>` on the laptop. Scan for secrets and run the tests before every push.
- Native speakers should check the Reply Writer's Hindi and Kannada.
- Lyzr Responsible AI guardrail policies are not set up; the safety checks live in code.
- Assistant and AI Accountant: run a few live questions in Hindi and Kannada and a live "review" on Anil Electricals; tune the prompts if answers trip the figure check too often.

## Next build steps
1. Record the 3-minute demo video on Telegram (photos and voice), with the web chat and accountant dashboard alongside; WhatsApp via 360dialog as a short text-only extra.
2. Extend rule cards; accountant review of every card.
3. Field test.
