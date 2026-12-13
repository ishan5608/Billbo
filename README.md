# Billbo

**No more bag of bills.** Chat AI agents that prepare a micro business's GST paperwork and never file it. Live on **Telegram** today (text, bill photos, PDF bills, voice notes); WhatsApp next.

Tech4Bharat (GAVS Hackathon 2026) · Theme: MSME Finance and Compliance · Problem 3.1 (Agentic AI)
Team welovefrontshots: Ishan Ahirwar, Jaideep Mudigolam, Kush Saraogi · NIT Karnataka, Surathkal

**Prototype round:** [demo video](https://youtu.be/hV79eMZDHys) · deck [`Billbo_Prototype_Deck.pdf`](Billbo_Prototype_Deck.pdf) · form answers [`docs/PROTOTYPE_SUBMISSION.md`](docs/PROTOTYPE_SUBMISSION.md) · idea round [`SUBMISSION.md`](SUBMISSION.md), [`Billbo_Deck.pdf`](Billbo_Deck.pdf)

![Owner workspace: this month's GST, prepared by Billbo from the bills](docs/screenshots/owner_home.jpg)

## The problem

Micro enterprises just above the GST threshold pay ₹1,500–3,000 per filing and lose 15–20 hours a month to paperwork. Bills pile up in a bag or a WhatsApp chat, e-way bills are made at the last minute, and notices arrive before anyone has noticed a problem. Input credit is lost when suppliers file badly.

## What Billbo does

The owner just chats, the way they already do: on Telegram today, and on WhatsApp once Meta verifies the business account. Billbo's agents do the paperwork as it happens.

| Agent | Trigger | What it does | What the owner sees |
|---|---|---|---|
| Intake | Bill photo, PDF or voice note | Extracts GSTIN, invoice no., HSN, value, tax; validates; asks back if unsure | "Saved. Sri Traders, ₹18,400" |
| Ledger | Every accepted bill | Posts to sales / purchase registers | Weekly summary voice note |
| ITC Guard | Daily, and before the 14th | Matches purchases with GSTR-2B / IMS; Supplier Scorecard | "₹8,280 credit at risk. Remind supplier?" |
| Dispatch | Sale above the e-way limit | Prepares e-way bill draft, asks vehicle number, checks documents | Draft ready before the truck leaves |
| Return & Deadline | Calendar and rule changes | Drafts GSTR-1 / 3B summaries, reminders, "what you are signing" explainer | 60-second voice note |
| Notice Helper | Photo of a notice | Explains meaning and urgency, gathers papers for the accountant | Plain-language voice note |

An **orchestrator** routes messages, logs every decision, and escalates low-confidence items to the accountant.

## Run the prototype

A working prototype is in `prototype/`. It needs only Python 3.8+ (standard library, nothing to install).

```
cd prototype
python run.py
```

Then open http://127.0.0.1:8000 and sign in. It is a multi-user workspace: seven synthetic businesses and two accountant firms to start with, and anyone can create a new business or firm account. Each account sees only its own data.

| Workspace | Who it is for | What you can do |
|---|---|---|
| Owner workspace (`/app`) | A shop owner | This month's GST as a ledger (sales tax, safe credit, GST to pay), chat with Billbo (text, bill photos and PDFs, voice notes), bills (add, correct, remove, export), customers and suppliers, input credit and supplier scorecard, returns and documents, business details, choosing an accountant, and connecting a phone |
| Accountant workspace (`/firm`) | An accountant firm | Every client sorted, a review queue across clients, each client's bills, chat (messages reach the client's Telegram), credit, documents and audit trail, notices and drafts, billing, adding clients |
| Mock GST portal (`/portal`) | The government side | Make a supplier report an invoice, generate an e-way bill, file a return (all simulated, all done by a person) |

**Phones link themselves:** in the owner workspace, *Business and phone* gives a one-time code inside a Telegram or WhatsApp link. Opening it on the phone links that chat; nobody edits `.env`. Linked phones and sign-ins survive *Reset the demo data* (on the sign-in page, or `python run.py --reset`).

The old single-page demo with sample bill buttons is still at `/classic/chat` and `/classic/dashboard`.

| Chat with Billbo (same thread as Telegram) | Input credit and supplier scorecard |
|---|---|
| ![Chat](docs/screenshots/owner_chat.jpg) | ![Input credit](docs/screenshots/owner_credit.jpg) |
| **Billbom, the Master Accountant (Ultra)** | **Accountant workspace** |
| ![Billbom](docs/screenshots/owner_billbom.jpg) | ![Accountant clients](docs/screenshots/firm_clients.jpg) |

All data in the screenshots is synthetic.

**What is real:** the six agents, the orchestrator and its routing, the rule engine, credit matching, the Free / Plus / Ultra plans, accountant billing, the audit trail, and (with a key) ten AI agents on Lyzr, all on Anthropic Claude models.
**Also real, on a phone, with keys in `prototype/.env`:**

| Channel | What works | Setup |
|---|---|---|
| **Telegram bot (main)** | Text, bill photos, PDF bills, GST notice photos, voice notes. Free, no tunnel, no message limit. | [`docs/TELEGRAM_SETUP.md`](docs/TELEGRAM_SETUP.md), then double-click `prototype/start_telegram.bat` |
| WhatsApp via 360dialog Sandbox | Text only, 25 messages per key (Billbo counts them) | [`docs/WHATSAPP_SETUP.md`](docs/WHATSAPP_SETUP.md), section 00 |
| WhatsApp Cloud API (Meta) / Twilio | Built and tested on receiving; sending waits for Meta business verification or a paid Twilio account | [`docs/WHATSAPP_SETUP.md`](docs/WHATSAPP_SETUP.md) |

Every channel uses the same agents, rules and checks, and the web chat and accountant dashboard show the same conversation.
**What is simulated:** the GST portal (a mock with synthetic data). The sample bill and voice-note buttons stay for demos with no keys or no internet.

### Switch on the AI agents (Lyzr)

Billbo's AI agents run on [Lyzr Agent Studio](https://studio.lyzr.ai). Without a key the prototype runs on its own rules, exactly as before.

1. In Lyzr Agent Studio, create an API key for your account.
2. Copy `prototype/.env.example` to `prototype/.env` and put the key after `LYZR_API_KEY=` (`.env` is git-ignored; never commit it).
3. Check the connection: `cd prototype` then `python -m billbo.lyzr`.
4. Run `python run.py` as usual. The chat page shows "AI agents: on", and replies written by an agent are marked "· Lyzr".

With AI on, the owner can write or speak in English, Hindi, Kannada or Hinglish, paste a bill or a notice as text, and get replies in their own language. Every AI answer is checked by the rule engine before Billbo uses it, and Billbo falls back to its own rules if Lyzr is down. Agent IDs are in `prototype/lyzr_agents.json`; their full setup, models and test results are in [`lyzr/AGENTS.md`](lyzr/AGENTS.md).

| Lyzr agent | Model | Job |
|---|---|---|
| Router | Claude Sonnet 5.5 | Understands free-form messages in any of the four languages: intent, amount, buyer, vehicle |
| Intake | Claude Sonnet 5.5 | Reads a bill from a photo's copied text, a typed note or a voice transcript into JSON; asks back when unsure |
| Notice Helper | Claude Sonnet 5.5 | Reads a GST notice, copies its dates and amounts, explains it in plain words |
| Supplier Reminder | Claude Haiku 5.5 | Drafts a polite reminder for the owner to forward |
| Returns Explainer | Claude Haiku 5.5 | Explains the month's draft return using only the rule engine's numbers |
| Reply Writer | Claude Haiku 5.5 | Rewrites replies in Hindi or Kannada without changing a single number |
| Orchestrator | Claude Sonnet 5.5 | Lyzr manager agent that ties the specialists together, for demos inside Lyzr Studio |
| Photo Reader | Claude Sonnet 5.5 | Copies the text off bill and notice photos (and PDF bills) for the agents above |
| Assistant | Claude Sonnet 5.5 | Answers any other question from a FACTS block computed in code; any figure not in FACTS sends the question to the accountant |
| Billbom, the Master Accountant (Ultra) | Claude Opus 5.5 | Monthly review, priorities and advice from the owner's own books; also picks the mascot's mood. `/Billbom` in any chat |

Tests (133, including the rule that no agent code can file a return; the AI tests use a fake Lyzr, so they cost no credits):

```
cd prototype
python -m unittest discover -s tests
```

There is also a smaller command-line demo of just the rule engine: `python demo/billbo_demo.py`.

## Business model in the prototype

| Plan | Who pays | Target price | In the prototype |
|---|---|---|---|
| Free | Nobody | ₹0 | Bill capture, registers, due dates, safety warnings |
| Accountant plan | The accountant | ₹99 per client per month | Dashboard, review queue, filing-ready pack |
| Billbo Plus | The owner | ₹149 per month | Credit alerts and reminders, supplier scorecard, e-way drafts, notice explanations |
| Billbo Ultra | The owner | ₹399 per month | Everything in Plus, and the Master Accountant agent: monthly review, priorities and advice from the owner's own books |

Prices live in `rules/rule_cards.json` and are targets to test in field interviews.

## Architecture

```
Owner (Telegram, main channel / WhatsApp / web chat: photo, PDF, voice, text)
        │
Telegram bot (long polling) · 360dialog / Meta / Twilio webhooks · /api/v2/chat   (linked chats only)
        │
   Orchestrator ──► Lyzr Router (any language) ──► Reply Writer (Hindi / Kannada)
   ├── Intake Agent ──► Lyzr Photo Reader (photos) / Whisper (voice) ──► Lyzr Intake
   ├── Ledger Agent ──► SQLite (registers, drafts, audit log)
   ├── ITC Guard ─────► Mock GST portal (GSTR-2B / IMS sandbox)
   ├── Dispatch Agent ► Mock e-way bill sandbox
   ├── Return & Deadline Agent
   ├── Notice Helper Agent
   └── Assistant / Billbom (Master Accountant) ──► FACTS computed in code, figure check
        │
   Rule engine (deterministic, versioned rule cards with source + effective date)
        │
Owner and accountant workspaces (web) ◄── filing-ready pack ──► owner / accountant files (simulated)
```

## Guardrails

1. **Prepare, never file.** Filing is done by the owner or a professional; simulated in the hackathon.
2. **No LLM arithmetic on tax.** Rates, thresholds and due dates come from the rule engine. The LLM reads, routes and explains, and code checks that it never changes or invents a number.
3. **Rule cards.** Each rule has a source and an effective date, so a rule change is a one-card update plus a plain-language alert. The cards in this repo are illustrative and must be reviewed by a practising accountant.
4. **Human approval** for anything that leaves the chat.
5. **Synthetic data only** during the hackathon.

## Repo layout

```
prototype/           working prototype: agents, server, three web screens, tests
  billbo/agents/     intake, ledger, itc_guard, dispatch, returns, notice, orchestrator
  billbo/            db, rules, plans, i18n, server, lyzr (AI agent client and checks)
  lyzr_agents.json   IDs and models of the Lyzr agents (the API key goes in prototype/.env)
  web/               sign-in, owner and accountant workspaces, Billbom mascot, mock GST portal
lyzr/AGENTS.md       how the ten Lyzr agents are set up, and how they were tested
  data/              sample bills, voice notes, notices and seed data (all synthetic)
rules/               rule cards (JSON): limits, due dates, GST rates, prices, notice explanations
demo/                small command-line demo of the rule engine + tests
docs/PLAN.md         hackathon plan
docs/HANDOFF.md      start here if you are new to the project
SUBMISSION.md        Round 1 idea submission text
Billbo_Deck.pdf      Round 1 presentation deck
docs/PROTOTYPE_SUBMISSION.md   Round 2 (prototype) form answers
Billbo_Prototype_Deck.pdf      Round 2 presentation deck
docs/screenshots/    screenshots of the workspaces (synthetic data)
```
