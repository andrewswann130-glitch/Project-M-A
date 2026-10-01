# Owner portal: 10-minute test script

**For:** someone outside the team, ideally a business owner, broker or CPA aged 50+. We need
**three of these by Oct 15**. Log each one with `docs/interviews/TEMPLATE.md` the same day.

**You (the facilitator) bring:** a laptop or the tester's own phone, the demo login (README, "Demo
logins"), and the two sample files in `practice/SYNTHETIC_portal_test_files/` (email them to the tester
beforehand if they're using their own phone). **Everything in the demo is made up.** Ask the tester not
to upload anything real.

**How to run it:** read the setup line, then hand over the device and stay quiet. Don't explain the
screen or point. If they're stuck for more than a minute, say "what would you try next?" and write down
where they got stuck. Time each task.

> **Setup (read aloud):** "You own Hollins Creek Lawn & Landscape and you're thinking of selling in
> about two years. A company called Tieout is helping you get your records in order. They sent you this
> login. Please think out loud as you go. We're testing the website, not you."

## Tasks

| # | Ask the tester to... | Success looks like | Time |
|---|---|---|---|
| 1 | Sign in with the email and password on this card. | Lands on Home and reads the greeting. | |
| 2 | "Without clicking anything yet: how far along are you, and what does Tieout need from you next?" | Says roughly "7 of 12" and names the profit & loss reports as the first thing needed. | |
| 3 | "Tieout says one of your documents needs a new copy. Find out why." | Finds the red reason (two different 2024 "FINAL" P&Ls) on Home or Documents. | |
| 4 | "Send Tieout your debt schedule." Use `SYNTHETIC_debt_schedule.csv`. | Uploads it, confirms or picks "Debt schedule", sees the thank-you message, and the item changes to "Sent, we're checking it". | |
| 5 | "Tieout asked you a question about your 2025 tax return. Answer it and attach the extension form." Use `SYNTHETIC_2025_tax_extension.pdf`. | Opens Questions, types any answer, attaches the PDF, sends, and sees "Answered, thank you". | |
| 6 | "Your accountant says the July family beach trip went on the business card. Tell Tieout about it." | Finds **Personal expenses**, enters it with a year and an amount, sees "Submitted, under review". | |
| 7 | "Fill in why you're thinking of selling. Then leave the page without pressing Save." Come back. | Types an answer, leaves, returns, and the answer is still there (it saves by itself). | |
| 8 | "Where would you find the report Tieout prepares for you?" | Opens Reports and understands it isn't ready yet. | |
| 9 | Sign out. | Uses "Sign out" in the top bar. | |

**If there's time:** try task 4 again on a phone, using its file picker.

## Write down while they work

- Where they hesitated or went the wrong way, and the words they used (quote them).
- Any word they didn't understand (watch for: tie out, add-backs, NDA, transcript).
- Whether text was big enough and buttons easy to hit, especially on a phone.

## Questions to ask afterwards (5 minutes)

1. In one sentence, what is this portal for?
2. Was anything confusing or worrying? What would you change first?
3. How did you feel about uploading tax returns and bank statements to a website like this? What would
   you need to see or hear before you did it for real?
4. The "Personal expenses" page: did it make sense why Tieout asks about those?
5. Would you rather do this on a phone or a computer? Why?
6. On a scale of 1 to 5, how easy was it overall? What would make it a 5?
7. If you were selling a business, would you use something like this? Would you want your broker or
   your CPA to see it too?

## After the session

- Score each task: done without help / done with a hint / not done.
- Note the time per task and the device used.
- Reset the demo if needed (restarting the demo server rebuilds the room), so the next tester starts
  from the same state.
