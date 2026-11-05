# Customer-feedback guide

A short conversation with an owner, broker or CPA, to learn whether the site makes sense to them. **No feedback has been
collected yet.** Records exist only when a real conversation has happened. Never write up an interview that didn't occur.

## Questions (about 15 minutes)
Show the home page, then the sample report. Ask, then stay quiet.
1. In your own words, what does Tieout do?
2. What do you think you'd receive? (after the sample report)
3. What would stop you requesting a readiness check?
4. What's missing, or what would you need to hear first?
5. How do you, or owners you know, get records ready for a sale today?

Don't pitch, explain the page, or suggest answers. Don't ask for their financial details.

## Recording it
Use the evidence store. It's the one home for customer conversations (`docs/records-architecture.md`).
1. Copy `docs/interviews/TEMPLATE.md` and keep three things apart:
   - **Direct quotes:** their exact words, in quotation marks
   - **Our interpretation:** what we think it means
   - **Proposed changes:** what we might do about it
2. Get their permission to record notes, and keep private notes out of anything published.
3. Log it:
   ```
   python -m evidence_importer conversation --contact "Name" --org "Org" --date YYYY-MM-DD --notes path/to/notes.md --outside
   ```
   Leave off `--outside` for someone in your close circle. The notes file becomes the source, with its retrieval date.
4. Any claim taken from it needs its source, retrieval date and a verbatim excerpt, as with all evidence rows.
   Run `python -m evidence_importer report` to see the counts.

## What this can't tell you
A handful of conversations aren't proof of demand. Report the counts, not percentages. Interest isn't willingness to pay,
and neither is a customer.
