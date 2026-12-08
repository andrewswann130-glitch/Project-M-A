# Tieout: traction records

As of December 8, 2026. **The honest count is zero paying customers, zero orders and $0 revenue.** This file shows where
each record lives, what is in it today, and what the team still has to log before submitting. Nothing here is estimated
or synthetic. Practice companies and market research are not customer evidence and are not counted.

## 1. The funnel, stage by stage

| Stage | Count on record | Conversion from the stage before | Where the record lives | Evidence for the count |
|---|---|---|---|---|
| Outreach messages sent | 0 | n/a | No home defined yet ("Campaigns: TBD" in `docs/records-architecture.md`) | `docs/broker-referral-email.md` is marked "DRAFT… Not sent" |
| Conversations logged | 0 | n/a | `evidence/evidence.db`, table `conversations`, written by `tools/evidence_importer conversation` | `docs/interviews/` holds only `TEMPLATE.md` and `interview-guide.md`; `evidence/evidence.csv` has 11 rows, none a conversation |
| Website inquiries (real) | **Not in the repository** | n/a | Neon Postgres, table `inquiries` | Must be read from `/admin/inquiries` on the live site; see section 3 |
| Free check-ups held | 0 | n/a | The inquiry row's stage, via `tools/intake/prospects.py` | No engagement or room for a real owner exists in any committed record |
| NDAs signed by a real owner | 0 | n/a | `intake.db`, table `engagements` | The live service is closed to real accounts (`docs/client-ready-handoff.md`) |
| Paying clients (orders) | 0 | n/a | `finance/actuals.csv` | The file has a header and no rows |
| Revenue | $0 | n/a | `finance/actuals.csv` | Same |
| Businesses sold (2% earned) | 0 | n/a | `finance/actuals.csv` | Same |

No stage has a conversion rate, because no stage has a count above zero. The rates in the financial model are guesses
and are labelled as guesses there.

## 2. Customer and order log

| Customer id | First contact | Stage reached | Order date | Amount | Payment reference |
|---|---|---|---|---|---|
| (none) | | | | | |

There are no customers to anonymize. When there are, the counterparty in `finance/actuals.csv` is an inquiry or room id,
never a name (`docs/records-architecture.md`).

## 3. Activity that happened but is not yet on record

These are real, and they belong in this package, but only once they are logged with their details. They are not counted
in section 1 until then.

### 3a. Conversations with Lexington business owners

Reported by Andrew Swann on December 8, 2026: the team had real conversations with business owners in Lexington,
Virginia, and the owners did not want to give the team their information.

This is the most important finding the company has. It is the evidence behind the pivot recommendation. To turn it into
a record, the team needs to supply, for each conversation:

| Field | Needed |
|---|---|
| Date | The day it happened |
| Who spoke for the team | Andrew or Luke |
| Type of business and the person's role | For example "restaurant, owner". No names needed |
| Channel | In person, phone |
| Inside or outside the team's circle | Outside means not family, a friend or someone already known |
| What they said, in their words as closely as remembered | Especially the reason for declining |
| What was asked of them | A conversation, or documents |

Then, for each one, copy `docs/interviews/TEMPLATE.md` to `docs/interviews/YYYY-MM-DD-<business-type>.md`, fill it in, and log it:

```bash
PYTHONPATH=tools python -m evidence_importer conversation --contact "Owner, <business type>" --org "<business type>, Lexington VA" --role "Owner" --date YYYY-MM-DD --channel in-person --notes docs/interviews/YYYY-MM-DD-<business-type>.md --outside
```

Notes written from memory after the fact should say so in the file ("written from memory on <date>").

### 3b. Website inquiries

The live form at https://tieoutbusiness.com writes to a database outside the repository. A staff member should sign in,
open `/admin/inquiries` and `/pipeline/results`, and record here the number of real (non-test) inquiries by stage, with
names removed. If the count is zero, say so here.

### 3c. Demo and rehearsal checks (not traction)

For completeness: the December 1 demo "passed 45 of 45 scripted checks twice" locally and "36 of 36" signed-out checks on
the hosted site (`docs/demo-2026-12-01-readiness.md`). That file states "It is not an outside-user test". No outside
user has tested the product on record.

## 4. Campaign data

No campaign has run. What exists is preparation:

| Asset | State | Record |
|---|---|---|
| Broker referral email | Draft, not sent | `docs/broker-referral-email.md` |
| Broker discovery call guide | Written, unused | `docs/broker-discovery-guide.md` |
| "For brokers" page and form pre-fill | Live | `tools/intake/templates/brokers.html`; commit `46ea834` |
| Interview guide and template | Written, unused | `docs/interviews/` |
| The 30-broker demand test, with its pass mark | Set September 29, not run | `submissions/BUS3221_Sept29_GoNoGo_Tieout_Swann.docx` §4 |

## 5. Money

| Record | Content today |
|---|---|
| `finance/actuals.csv` (money received) | No rows |
| `finance/costs.csv` (money spent) | One row: Render free web service, $0.00, November 5, 2026 |

`finance/costs.csv` may be incomplete. `render-real-client.yaml` describes the live service as a paid plan with a disk,
and the domain `tieoutbusiness.com` has a registration cost. If either has been paid, add a row with the receipt
reference, who paid and who approved.
