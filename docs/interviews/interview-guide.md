# Customer conversation guide

Eight substantive conversations by Sept 17, at least four outside our close circle. "Substantive"
means 15+ minutes with someone who owns or runs the process we would sell into — not a text to a
friend. Log each one the same day:

```powershell
$env:PYTHONPATH="tools"
.venv\Scripts\python.exe -m evidence_importer conversation --contact "Full Name" --org "Company" `
    --role "Owner" --date 2026-09-16 --channel "phone" --notes docs\interviews\2026-09-16-lastname.md --outside
```

`--outside` means the person is not family, not a friend, not a W&L classmate. An alum you have
never met counts as outside. Drop the flag for anyone inside.

## Who to talk to (pick by opportunity)

- **A / B — owner-operators, 10–75 people.** Lexington and Rockbridge County businesses; Atlanta
  contacts from home; anyone from the alumni spreadsheet who runs a company rather than works at
  one. Trades, home services, clinics, law/accounting, property management, agencies.
- **C — searchers and sponsors.** The alumni research already has PE/IB people; ask each one "who
  do you know running a search fund or doing independent-sponsor deals?" One warm intro beats five
  cold emails.
- **The ask, in one line:** "I'm in a class where we have to build a real business this semester.
  Could I get 15 minutes to ask how you handle [X] today? I'm not selling anything yet."

## The conversation (do not lead)

Open with what they do and how big the team is. Then, in this order:

1. **"What's the one task that wastes the most time every week?"** Let them name it. Write down
   the exact words. Do not say "AI" until they do.
2. **"Have you tried to automate or outsource any of it? What happened?"** Tools tried, why they
   stopped, what it cost.
3. **"Who decides on something like a $1,000 purchase, and what does that take?"** Owner alone,
   partner, "I'd need to see it work first"?
4. **"If someone told you a change would save your team ten hours a week, what would you need to
   see to believe it?"** This is the product. Listen for: their own numbers, a trial, a reference.
5. **"Would you let an outside team look at real records — invoices, schedules, time logs — to
   figure that out? What would you need first?"** NDA, anonymised, on-site only, never?
6. **Price, last and only if it fits:** "If a report like that told you where your first
   automation should go and what it's worth, is that a $500 thing, a $2,000 thing, or a
   'we wouldn't pay for that' thing?"
7. **"Who else should I talk to?"** Always. This is how four-outside becomes eight.

Close by asking whether you can come back with something to show them in October. A yes is a
warm test user for the Oct 15 milestone.

## What to write down

The template in `TEMPLATE.md` is the notes file the importer ingests. Verbatim quotes in quotation
marks; your interpretation below them, labelled. Never write a number they did not say.
