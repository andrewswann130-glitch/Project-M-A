# Conversation — [Full name], [Firm], [City, State]

Copy this file to `docs/interviews/YYYY-MM-DD-lastname.md` the same day, then log it in the evidence store:

```powershell
$env:PYTHONPATH="tools"
.venv\Scripts\python.exe -m evidence_importer conversation --contact "Full Name" --org "Firm" --role "Business broker" --date YYYY-MM-DD --channel phone --notes docs\interviews\YYYY-MM-DD-lastname.md --outside
```

Drop `--outside` if they are family, a friend, a classmate or someone a teammate already knew.
Then add one row to the **Actuals** sheet of `finance/Tieout_Financial_Model.xlsx` (record type `conversation`).
Nothing goes in either place unless the conversation happened.

- **Date:** YYYY-MM-DD
- **Channel:** in person / phone / video
- **Role:** Business broker / Searcher / SBA lender / CPA / Owner (age 55+)
- **Firm and size:** what they do, how many listings or deals a year
- **Circle:** INSIDE / OUTSIDE (outside = not family, friend or classmate; not someone we already knew)
- **Interviewer:** [team member]

## Their words (quotes only)

Brokers
1. Last listing, engagement to live — where the time went: "…"
2. How they build the recast and what they check it against: "…"
3. Why the last deal that fell apart fell apart: "…"
4. What owners hand over, and what is usually missing: "…"
5. Has SBA SOP 50 10 8.1 (Oct 1) changed how they prep listings: "…"
6. A draft recast tied to tax returns and bank statements plus an issues list — worth paying for? What per listing: "…"

Searchers / buyers
1. What makes them drop a deal after the CIM: "…"
2. Which add-backs they throw out first: "…"
3. Time from CIM to knowing whether the numbers are real: "…"

SBA lenders / CPAs
1. What sends a deal back during underwriting: "…"
2. What the cash proof usually turns up: "…"
3. Would they rely on a seller-side readiness package, and what would make them trust it: "…"

Owners
1. Thought about selling? What's stopping them: "…"
2. Who they'd ask first (CPA, attorney, broker, friend): "…"
3. What they'd need to know before sharing tax returns: "…"
4. What being sell-ready is worth to them: "…"

## Anything they shared

Examples we asked for (CIM, teaser, recast template, data-room checklist, lender document list), with how they said we
may use them.

## Our read (interpretation, not evidence)

- Price signal (their words → which model input it changes):
- Would they pilot (send a real listing's documents under NDA)? yes / maybe / no — this is the demand-test signal
- Model inputs this changes (Assumptions sheet row):
- Follow-up owed and referrals:
