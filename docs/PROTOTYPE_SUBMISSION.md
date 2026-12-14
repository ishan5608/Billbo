# Prototype submission text (Tech4Bharat, Round 2)

What we entered in the HackCulture "Prototype Development" form (closes 16 Dec 2026, 11:59 PM IST; the organisers moved it from 15 Dec). Plain text, so it pastes cleanly into the form. Last updated on the form 14 Dec, 23:25 (AI Accountant wording, the new deck and the re-cut demo video).

**Theme:** MSME Finance and Compliance
**Problem statement:** 3.1 Micro enterprises lose time and profit to compliance paperwork

**Project Title** (150 characters max)

Billbo: AI agents on Telegram and WhatsApp that prepare a micro business's GST paperwork and never file it

**Uploads and links**
- Presentation: `Billbo_Prototype_Deck.pdf`
- GitHub: https://github.com/ishan5608/Billbo
- Deployed application: none. Billbo runs on the team's laptop by design (synthetic data only, no hosting); the Telegram bot answers only the team's own chats.
- Demo video: https://youtu.be/nUJALt5pQAU (unlisted on Ishan's channel; `Billbo_Prototype_Walkthrough.mp4`, 3:54; web walkthrough recorded with the AI agents off, plus real Telegram conversations with the bot from 12 and 13 Dec with the AI agents on), uploaded to YouTube

---

## Brief Explanation of the Idea

Every small trader keeps a bag of bills for the accountant. Billbo empties it every day. The owner chats with Billbo on Telegram (WhatsApp next): forwards a bill photo or PDF, speaks a voice note, or types in English, Hindi, Kannada or Hinglish. Billbo's AI agents read the bill, keep the sales and purchase registers, warn when a supplier's filing puts input credit at risk, draft the e-way bill before goods leave, explain GST notices in plain words, and remind about due dates. The accountant gets every client's month sorted, checked and ready to file in one workspace. Billbo prepares; the owner or accountant files. The owner uses it free; the accountant pays.

## Describe your proposed solution and what makes it innovative.

WHAT WE BUILT (working prototype, github.com/ishan5608/Billbo)
1. A Telegram bot, Billbo's main channel, that takes text, bill photos, PDF bills, GST notice photos and voice notes. WhatsApp works through the 360dialog sandbox (text) and the Meta Cloud API route is built, waiting for business verification.
2. Six specialist agents behind an orchestrator: Intake (reads bills, asks one short question when unsure instead of guessing), Ledger (registers), ITC Guard (matches purchases with what suppliers reported in GSTR-2B, shows the rupees at risk, drafts a supplier reminder, keeps a supplier scorecard), Dispatch (e-way bill draft and vehicle number before the truck leaves), Returns and Deadlines (draft GSTR-1 / 3B summary, "what am I signing" explainer, due dates) and Notice Helper (plain-language notice explanation).
3. Ten AI agents on Lyzr Agent Studio, including Billbo Assistant, which answers any question from the owner's own figures, and Billbom, the AI Accountant (Billbo Ultra): a monthly review with priorities, also shown as an animated octopus mascot whose mood follows the books.
4. A multi-user web workspace: an owner workspace (this month's GST as a ledger, chat, bills, customers and suppliers, input credit, returns and documents, CSV filing pack) and an accountant workspace (all clients sorted, a review queue across clients, client detail with audit trail, messages that reach the owner's Telegram, billing). Phones link themselves with a one-time code inside a Telegram or WhatsApp link.
5. A mock GST portal for the government side, where only a person generates an e-way bill or files.

WHAT MAKES IT INNOVATIVE
- Zero data entry for the owner: the work happens in a chat they already use, by photo or voice, in their own language. Existing billing apps expect the owner to type.
- The AI never does tax arithmetic. Every rate, limit, price and due date comes from versioned rule cards (each with a source and effective date) through a deterministic rule engine. Code checks every AI answer: a reply with any figure that is not in the facts Billbo computed is asked again once, then sent to the accountant instead.
- Prepare, never file: no agent code can file a return or generate an e-way bill; a test enforces it. Anything that leaves the chat, such as a supplier reminder, needs the owner's approval.
- Credit protection before it is lost: Billbo shows the exact invoice and rupees held back while there is still time to chase the supplier, not after the return.
- Accountant-first design: the person who already files is the customer, so one accountant brings a whole client list.

## What tech stacks, tools and dataset did you use ?

- AI agents: Lyzr Agent Studio (10 agents): Claude Sonnet 5.5 (Router, Intake, Photo Reader, Notice Helper, Assistant, Orchestrator), Claude Haiku 5.5 (Reply Writer, Supplier Reminder, Returns Explainer), Claude Opus 5.5 (Billbom, the AI Accountant).
- Voice: Hugging Face Whisper (small) running offline on the laptop through faster-whisper; free, no key.
- Backend: Python 3 standard library only (http.server, sqlite3, urllib), so it runs anywhere with plain Python. SQLite for registers, drafts, messages and the audit trail.
- Rule engine: deterministic Python over versioned JSON rule cards (e-way limit, due dates, GST rates, late fees, plan prices, notice explanations).
- Channels: Telegram Bot API (long polling, main channel), WhatsApp through the 360dialog sandbox, Meta WhatsApp Cloud API and Twilio routes (built), ngrok fixed domain for webhooks.
- Web: plain HTML, CSS and JavaScript (owner workspace, accountant workspace, mock GST portal); the Billbom mascot is drawn and animated in code.
- Testing: 133 automated tests (Python unittest) with fake Lyzr, speech and messaging services, including the rule that no agent can file; live end-to-end tests on Telegram.
- Dataset: synthetic only. Seven made-up businesses and two accountant firms with bills, GSTR-2B (supplier-reported) data and notices, plus a synthetic bill photo for testing the photo reader. No real taxpayer data is used.
- Tools: GitHub, VS Code, Lyzr Studio playground.

## How would this scale or sustain itself beyond the hackathon (business model, scalability)?

BUSINESS MODEL (all prices are targets to test with real users)
1. Free for owners: bill capture, registers, due dates and safety warnings (e-way limit, notice deadlines). No barrier to start.
2. Accountant plan, the main revenue: Rs 99 per client per month. An accountant already earns Rs 1,500 to 3,000 per filing; sorted, reconciled books let him serve more clients in the same hours, so the fee pays for itself.
3. Billbo Plus for owners, Rs 149 a month: credit alerts and supplier reminders, supplier scorecard, e-way drafts and notice help, sold by showing the rupees of credit protected that month.
4. Billbo Ultra, Rs 399 a month: everything in Plus and Billbom, the AI Accountant agent, with a monthly review and priorities from the owner's own books.
5. Later, with the owner's consent: a verified compliance record that helps owners get working-capital loans, with a referral fee from lenders.

GO TO MARKET
We grow accountant by accountant: one accountant brings his whole client list. We start in Mangaluru, near our campus, then the rest of coastal Karnataka. The market is large: about 1.67 crore active GST registrations, most of them proprietorships.

WHY IT SCALES
- Channel-agnostic: every channel (Telegram, WhatsApp, web) shares the same agents, rules and checks, so adding a channel is a thin adapter.
- Rules are data: a GST change is a one-card update plus a plain-language alert to the owners it affects, not a code change.
- Cost control: cheap models (Haiku) for writing and translation, stronger ones only where judgement is needed; the rule engine and fixed commands answer common questions with no AI cost, and Billbo keeps working on its rules if the AI is down.
- Safety by design keeps the liability low: Billbo prepares and a person files.
- Next technical steps: PostgreSQL and a hosted deployment, the verified WhatsApp Business number, AI4Bharat Indic speech models for better Kannada, and an accountant's review of every rule card.

## Did you talk to any MSME owners or users while building? What did you learn and How did it contribute? (NA if no)

NA. We have not run formal interviews with MSME owners or accountants yet; during the prototype round we spent our time building and testing. Because of that, every price, hour figure and saving in our material is labelled as a target, not a finding, and every flow was designed from problem statement 3.1 and public GST rules (e-way bill limit, GSTR-2B and the Invoice Management System, due dates and late fees). Before the finale we plan to sit with 3 traders and 1 accountant in Mangaluru, let them use Billbo on their own phones, and ask how many hours bills take them each month, how bills reach their accountant today, whether Rs 99 per client is worth it to an accountant, and how many more clients an accountant could carry if the month arrived sorted. We will replace our targets with what they tell us.
