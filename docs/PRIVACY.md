# Billbo privacy policy

*Last updated: 5 December 2026*

Billbo is a prototype built by team welovefrontshots (Ishan Ahirwar, Jaideep Mudigolam, Kush Saraogi,
NIT Karnataka, Surathkal) for the Tech4Bharat hackathon. It helps small Indian businesses prepare their
GST paperwork over WhatsApp. It never files anything on anyone's behalf.

## Who can use it

During the prototype, Billbo answers only the team's own phone numbers, which are registered as test
numbers. Messages from any other number are ignored. The businesses, bills and notices used in the
demo are made up (synthetic data).

## What Billbo receives

When a linked phone messages Billbo on WhatsApp, Billbo receives that message from Meta's WhatsApp
Business Platform: text, bill or notice photos (and PDF bills), and voice notes, together with the
sender's phone number.

## How it is used

- Photos are sent to our AI agents on Lyzr Agent Studio (which run on Anthropic Claude models) to copy
  the printed text. Voice notes are transcribed on the team's own laptop with the open-source Whisper
  model. Billbo then reads that text to prepare draft registers, input-credit checks, e-way bill drafts
  and explanations of GST notices.
- Replies are sent back only to the person who wrote. Billbo does not message anyone else; drafts for
  suppliers are given to the owner to forward themselves.
- Nothing is sold, shared for advertising, or used to train AI models by us.

## Where it is stored

Messages, drafts and an audit trail are kept in a local database on the team's laptop that runs the
prototype. Photos and audio are not kept after the text has been read. Lyzr and Meta process data
under their own terms while handling a request.

## Deleting your data

Ask us at ishan.ahirwar5608@gmail.com and we will delete everything Billbo holds about your number.
Resetting the prototype (`python run.py --reset`) also wipes the local database.

## Contact

Ishan Ahirwar, ishan.ahirwar5608@gmail.com
