# Billbo handoff notes

Read this first if you are picking the project up (a teammate, or an AI assistant on any model).

## What this is
Billbo is team welovefrontshots' entry for Tech4Bharat (GAVS Hackathon 2026), theme MSME Finance and Compliance, problem 3.1. Team: Ishan Ahirwar, Jaideep Mudigolam, Kush Saraogi, NIT Karnataka, Surathkal. Tagline: "No more bag of bills." Billbo is a set of WhatsApp AI agents that prepare a micro business's GST paperwork and never file it.

## Dates
- 20 Nov 2026, 11:59 PM IST: idea submission closes on HackCulture
- 23 Nov: shortlist; prototype round runs to 15 Dec, 11:59 PM
- 27 Dec: finale at Bangalore Palace

## Where everything is
Local folder: `C:\Users\ITS Laptop\Desktop\Hackathon\T4B\billbo` (a git repo, branch `main`).
GitHub: https://github.com/ishan5608/Billbo (public; renamed by Ishan, the local `origin` points here).

| Path | What |
|---|---|
| `SUBMISSION.md` | Title, brief and detailed explanation for the HackCulture form |
| `Billbo_Deck.pdf` | 6-slide deck for the form's upload box (an editable Slides copy exists in Claude) |
| `docs/PLAN.md` | Week-by-week plan, roles, risks |
| `prototype/` | Working prototype (run `python run.py`, open http://127.0.0.1:8000) |
| `rules/rule_cards.json` | Every limit, due date, GST rate, price and notice explanation |
| `lyzr/AGENTS.md` | The eight AI agents on Lyzr Agent Studio: IDs, models, exact instructions, test results |
| `prototype/billbo/lyzr.py` | Lyzr client plus the checks every AI answer must pass |
| `demo/` | Small command-line demo of the rule engine |

The claude.ai project "T4B" holds copies of the plan and submission text.

## Decisions already made (do not change without asking the team)
- Name Billbo; palette "Ledger green" (cream `#FAF6EE`, ink `#1E2B25`, green `#1F7A5A`, amber `#F2B441`), with a matching dark theme.
- Business model: Free for owners; Accountant plan at a target of Rs 99 per client per month (main revenue); Billbo Plus for owners at a target of Rs 149 per month. First town: Mangaluru.
- Six agents: Intake, Ledger, ITC Guard, Dispatch, Returns & Deadlines, Notice Helper, plus an orchestrator.
- AI runs on Lyzr Agent Studio (the team got $100 of Lyzr credits on being shortlisted). Eight Lyzr agents: Router, Intake, Notice Helper, Photo Reader, Supplier Reminder, Returns Explainer, Reply Writer, and a manager Orchestrator. **Anthropic models only** (decided 4 Dec): Claude Sonnet 5.5 for Intake, Router, Notice Helper, Photo Reader and Orchestrator; Claude Haiku 5.5 for Reply Writer, Supplier Reminder and Returns Explainer. The code calls the specialists directly; the manager agent is for demos inside Lyzr Studio.
- Speech-to-text for voice notes: Hugging Face's Whisper model (`small`) running on the laptop with faster-whisper: free, no key, offline after one download (`prototype/setup_voice.bat`). Lyzr's voice agents only handle live calls. Hosted Hugging Face Whisper needs paid credits (HTTP 402 on a free account, 4 Dec 2026; Docker/Gradio Spaces now need a paid plan too).

## Rules the code must keep
1. Prepare, never file. No agent code may write to `filings` or generate a real e-way bill; only a person on the mock portal does. A test enforces this.
2. No AI arithmetic on tax. Numbers come from `rules/rule_cards.json` through `prototype/billbo/rules.py`.
3. Anything that leaves the chat needs the owner's approval (for example supplier reminders are drafted, the owner forwards them).
4. Free-plan owners still get safety warnings (e-way limit, notice deadline); only the convenience features are held back.
5. Standard library only in the prototype, so it runs with plain Python and no installs (WhatsApp, Lyzr, Groq, Hugging Face and Gemini are all called with `urllib`; offline Whisper is an optional install).
6. Synthetic data only. On WhatsApp, only the team's own phones listed in `WHATSAPP_NUMBERS` are answered.
7. AI is optional and checked. With no `LYZR_API_KEY` (or `BILLBO_AI=off`) Billbo runs on its own rules. Every Lyzr answer goes through `billbo/lyzr.py` checks: JSON validated, rewrites keep exactly the same numbers, summaries invent none, and anything doubtful goes to the owner or the accountant. Tests use a fake Lyzr and must never call the real one.
8. Photos and voice notes are only *copied* to text (`billbo/media.py`): photos by the Lyzr Photo Reader agent (Gemini as fallback), voice notes by Whisper on the laptop (faster-whisper; backups: Hugging Face Inference if it has credits, Groq, Gemini). The Lyzr agents and the rule engine then treat that text like a typed bill or message. Nothing that copies text ever fills in fields or numbers. Tests use fakes for all of them and for Meta.

## Working agreement with Ishan
- Ishan has given full access for this project: commit and push on your own as the project is refined; don't wait to be asked.
- Commit only after the tests pass. Write clear commit messages.
- Commits go under Ishan's name only (Ishan Ahirwar <ishan5608@users.noreply.github.com>). No co-author or session lines in commit messages.

## How to check your work
```
cd prototype
python -m unittest discover -s tests      # 65 tests must pass (no network, no credits used)
python -m billbo.lyzr                      # optional: checks the real Lyzr connection if prototype/.env has a key
python -m billbo.lyzr bill.jpg             # optional: checks Lyzr photo upload + the Photo Reader agent
python -m billbo.media voice.ogg           # optional: checks speech-to-text (offline Whisper first)
python -m billbo.whatsapp 9198XXXXXXXX     # optional: sends Meta's hello_world to a linked phone
python run.py --reset                      # then click through the demo script on the home page
```
On Windows, double-click `prototype/setup_voice.bat` once to install offline Whisper (writes `voice_setup.log`), and `prototype/check_live.bat` to test the real services in one go (Lyzr photo reading, Whisper voice, Lyzr text agents; writes `live_check.log`). Both logs are git-ignored.

Check both light and dark themes after any change to `prototype/web/`.

## What is simulated in the prototype
- Real WhatsApp (Cloud API test number), real bill/notice photos (also PDF bills) and real voice notes all work when their keys are in `prototype/.env`: see `docs/WHATSAPP_SETUP.md`. Photos go to Lyzr as assets (multimodal chat, `/v3/assets/upload`) and the Photo Reader agent copies their text; voice notes are transcribed by Whisper on the laptop, because Lyzr's voice agents only stream live calls.
- The sample buttons in the web chat (`prototype/data/samples.json`) stay for a demo with no keys or no internet. The web chat also has real photo-upload and voice-record buttons.
- The GST portal is a mock. Nothing is filed.
- Hindi and Kannada replies in `prototype/billbo/i18n.py` cover only the most common messages and need a native speaker's review.

## Open items
- Playground checks on the Anthropic models passed on 4 Dec for Intake, Router, Notice Helper, Reply Writer and Photo Reader (`lyzr/AGENTS.md`). Supplier Reminder, Returns Explainer and Orchestrator are not re-checked yet.
- Live check on 4 Dec (`check_live.bat`): Lyzr photo upload + Photo Reader and the Lyzr text agents work from Billbo's own code. Hosted Hugging Face Whisper answered HTTP 402 (the free account has $0.00 inference credits), so voice moved to offline Whisper. `setup_voice.bat` installed faster-whisper 1.2.1 and the Whisper small model on the laptop (4 Dec). Its first test failed because faster-whisper's own audio decoder breaks on PyAV 19, so Billbo now decodes audio itself (`media._decode_16k`); re-run `setup_voice.bat` to confirm. The `HF_TOKEN` (billbo-whisper, inference only) stays in `.env` as a backup that works only if credits are added.
- Add the `WHATSAPP_*` settings (`docs/WHATSAPP_SETUP.md`), then try a real bill photo, a notice photo and a Hindi or Kannada voice note from a phone.
- Whisper's Kannada is weaker than its Hindi and English. If Kannada voice notes come out poorly, AI4Bharat's Indic speech models are the next thing to try.
- The HackCulture form is not confirmed as filled and saved. Paste from `SUBMISSION.md`, upload `Billbo_Deck.pdf`, save before 20 Nov.
- Keep GitHub up to date (pushed through 4 Dec), and add https://github.com/ishan5608/Billbo to the form's links field.
- Field interviews (3 owners, 1 accountant) to replace target numbers with real ones: prices, hours saved, clients per accountant.
- Rule cards, GST rates and notice explanations are illustrative; an accountant must review them.
- Numbers labelled "target" (Rs 99, Rs 149, "under 3 hours") are assumptions. Keep them labelled as targets.
- Known git quirk when an assistant commits through the desktop bridge: lock files under `.git` cannot be deleted, so move them aside (`stale-*`) after each commit.
- Pushing: the desktop bridge cannot reach GitHub, so an assistant commits locally, makes a bundle (`git bundle create .git/push-<sha>.bundle origin/main..main`), and pushes it from its cloud workspace with Ishan's GitHub connection (Ishan asked for this on 4 Dec). Commits stay under Ishan's name. Scan for secrets and run the tests before every push.
- The Lyzr API key is in `prototype/.env` (Ishan's Lyzr account). Never commit `.env`.
- Native speakers should check the Reply Writer's Hindi and Kannada on a few real replies.
- Lyzr Responsible AI guardrail policies are not set up (none existed in the account); the safety checks live in code.

## Next build steps (from PLAN.md)
1. ~~WhatsApp Cloud API test number~~ and ~~real bill photos and speech~~: built (Dec 2026); needs the live keys and a phone test.
2. Extend rule cards; accountant review of every card.
3. Field test and a 3-minute demo video (record it on real WhatsApp, with the web chat as backup).
