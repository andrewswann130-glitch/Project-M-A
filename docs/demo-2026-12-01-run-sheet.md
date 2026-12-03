# Tieout demo run sheet: Tuesday, December 1, 2026

Everything shown is the SYNTHETIC Hollins Creek room. Evidence for every claim here is in
[`docs/demo-2026-12-01-readiness.md`](demo-2026-12-01-readiness.md).

> **Addresses below are historical.** Since December 3, 2026 the hosted site is https://tieoutbusiness.com on the
> `tieout-clients` service; `tieout-app.onrender.com` is suspended. See `client-ready-handoff.md`, "Update, 2026-12-03".

**Open first:** https://tieout-app.onrender.com/

**Two copies of the demo**

| Copy | Use it for | How to open |
|---|---|---|
| Hosted | The public pages: home, the example, the sample report | https://tieout-app.onrender.com/ (asleep after 15 idle minutes; first load takes about a minute) |
| Rehearsal, on this laptop | Anything that changes a record: sending a question, answering it, uploading, releasing | Double-click `start_demo_rehearsal.bat`, then open http://127.0.0.1:5055 |

The rehearsal copy rebuilds itself at every start, so it always begins in the same state. Logins for both are in
`README.md` under "Demo logins". Don't put them on the projector.

## 30-second opening

> When a business is sold, the buyer's lender compares the owner's earnings to the tax returns and the bank
> statements. Owners often have two or three versions of the same numbers and only find out they disagree in the
> middle of the sale. Tieout does that comparison first. It shows what disagrees and why it matters, keeps the
> evidence and the follow-up in one place, and a person signs off on every judgment. We sell it to business
> brokers first, then CPAs, then owners.

## Five-minute path

| Time | Where | Click | Say |
|---|---|---|---|
| 0:00 | **Hosted** home | Nothing yet | The opening above. "This is an invented company. Everything you'll see is labeled synthetic." |
| 0:40 | Hosted home, the card on the right | **Follow the tie-out →** | "The owner sent two 2024 P&Ls, both named FINAL. One says $1,157,750 and matches the filed tax return. The other says $1,145,100. That's $12,650 short. Software can show which one agrees with the return. It can't know which one the owner meant, so that's a question for a person." |
| 1:45 | **Rehearsal**, staff window: data rooms | **Enter room**, then **Documents** in the left menu. Type `FINAL` in the filter | "This is what our team works in. Twenty-five documents, filed by type and year. Here are the two files and the 2024 return." |
| 2:10 | Left menu: **Financial tie-out** | Click **QB export FINAL v2.xlsx** in the red row | "The tie-out keeps both versions, marks the one used, and links each figure to its document. Here is the line: Total Income 1,145,100." |
| 2:35 | Left menu: **Requests to owner**, row 8.8 | **Send to owner**, rewrite in plain words, **Send to owner's portal** | "The owner only ever sees the words we send. Our internal reference stays with us." |
| 2:50 | **Rehearsal**, owner window (phone-sized) | Home, then **Answer questions**, **Answer**, type, **Send answer** | "The owner sees one next step, and the reason we need a new copy, in plain language." |
| 3:30 | Owner: **Documents** | Optional: **Send documents**, pick `practice\SYNTHETIC_portal_test_files\SYNTHETIC_debt_schedule.csv`, **Send** | "Received isn't the same as accepted. It says a person at Tieout checks it next." |
| 3:45 | Staff: **Releases** (under Room tools) | Choose Sell-Ready Report, **Release to owner** | "Nothing reaches the owner until we release it, and what's released is frozen at that version." |
| 4:10 | Owner: **Reports** | **Download (Word)** | "This is what the owner receives: the tie-out, adjusted earnings counting only supported add-backs, the issues a buyer will raise, and what's still missing." |
| 4:40 | Back to hosted home | | "The owner or broker walks into the sale already knowing what a buyer will find, with the answer ready." |

**Two-minute version:** hosted home, **Follow the tie-out →**, the three numbers, then **See a sample report** and its
**Download this sample (Word)** link. Close with the last line above.

**Marketplace:** leave it out. The hosted page has no listings.

## Before you present

**30 minutes before**
1. Open https://tieout-app.onrender.com/healthz. It should say `"status":"ok"` and `"demo_mode":true`. This also wakes the site.
2. Double-click `start_demo_rehearsal.bat`. Leave the black window open.
3. Staff window: open http://127.0.0.1:5055/login and sign in as demo staff. Stop on the data rooms page.
4. Owner window: open a private (InPrivate or Incognito) window, narrow it to phone width, open the same address and sign in as the demo owner.
5. Check the banner on both says "Demo: synthetic company and data."
6. Open `test-artifacts\demo-2026-12-01\run2\` in File Explorer for the fallback.
7. Check the projector: browser zoom at 125% reads well from the back.

**Two minutes before**
1. Reload the hosted home page so it's awake.
2. Staff window on data rooms, owner window on Home, hosted home in a third tab.
3. Close email, chat and anything with a password on screen.

**Where it can pause:** the hosted site's first load after sleeping. Talk through the opening while it loads, or start
from the rehearsal copy's home page at http://127.0.0.1:5055/, which is the same page.

## If something fails

Every file below was produced by the app during the December 1 rehearsal. Say "this is a screenshot from last night's
rehearsal" when you use one.

| What failed | Do this |
|---|---|
| Wi-Fi or the hosted site | Use http://127.0.0.1:5055/ for the public pages too. It needs no internet. |
| The rehearsal copy won't start | Show the hosted home and example live, then the screenshots in order: `06-staff-tie-out.png`, `07-staff-source-document.png`, `08-staff-request-to-owner.png`, `09-owner-home-phone.png`, `11-owner-answered-phone.png`, `14-staff-released.png`, `15-owner-reports-phone.png` |
| Sign-in | Same screenshots. Don't retry a password on the projector. |
| The upload | Skip it. Show `12-owner-upload-result-phone.png`. |
| Everything | Open `SYNTHETIC-sample-report.docx` from the same folder and walk through its sections. |

All in `test-artifacts\demo-2026-12-01\run2\`.

## Questions you may get

**What is a tie-out?** Checking that one record agrees with another: the P&L's revenue against the tax return, and
against bank deposits. Where they differ, we list the difference next to the documents it came from.

**What is an add-back?** An expense the business paid that a new owner wouldn't, such as the owner's own vehicle. It's
added back to earnings. We count one only when a document supports it and a person accepts it.

**What happens when two records disagree?** Both stay visible. We mark which one agrees with the filed return, use
that one in the analysis, and ask the owner which is final. We don't pick for them.

**Who can see an owner's records?** The owner and the Tieout team, after sign-in. Staff sign-in on a real server needs
a phone code as well as a password. Identifiers like SSNs and account numbers are hidden in the copy we work from,
and every view is logged. Buyers see nothing until the owner approves it.

**What does it cost?** As the site says today: an engagement fee quoted before work starts, and 2% of the sale price
when the business sells. The 2% still needs a legal review and a licensed partner before we could charge it. We
haven't charged anyone anything.

**How are inquiries handled?** The form goes to a staff queue. A team member reads each one and replies by email.
Records only change hands after an NDA.

**Have real customers used it?** No. No customer conversations, outside-user tests, pilots or revenue are logged.
What you saw is a synthetic company. The staff and owner journey was rehearsed by us and by automated browser tests,
not by an outside user.

**Is it a CPA service?** No. We organize and cross-check an owner's records. We aren't a CPA firm and give no
assurance on financial statements. Value ranges are estimates from published sale data, not appraisals.

**What's left before a real client?** A second server for real records is running but closed. Still open: phone
sign-in codes for staff, a real test email, an approved NDA and engagement letter, privacy and retention decisions,
and course sign-off for handling real financial records. The full list is in the readiness note.

## A 10-minute test to hand a classmate

Use `docs/test-scripts/owner-portal.md` on the rehearsal copy with the two files in
`practice\SYNTHETIC_portal_test_files\`. Log it the same day with `docs/interviews/TEMPLATE.md`. That would be the
first outside-user test on record.
