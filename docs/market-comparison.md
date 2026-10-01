# Market comparison — competitors, prices, offers

**Status:** Sept 17 milestone. Sources retrieved 2026-09-16; every row cites a saved page in
`evidence/research/` and is loaded into the store by `tools/import_market_research.ps1`.
Customer rows come only from `conversation` logs — see the bottom of this file.

The question this table answers: *for each of our three opportunities, what does the buyer pay
today for the nearest thing, and what does that do to our price hypothesis?*

## A — AI Operations Audit (hypothesis $750–$2,500 fixed fee)

| Comparator | Offer | Price as quoted | Their buyer | Source |
|---|---|---|---|---|
| Marshland Software | 1-week audit: staff interviews, map of 10 workflows, 3–5 ranked AI opportunities with ROI estimates, written recommendation | "$750. One week. Fixed fee." | Phoenix/Scottsdale service businesses, "3–30 employees", "$500K–$10M/year" | `research/marshland_ai_audit.txt` |
| Density Labs | 2-week readiness assessment: observed workflows, ROI + TCO per candidate, first project to ship | "$1,250 fixed, two weeks" (promo); "standard fee… is $7,500" | "companies with 10 to 50 employees" | `research/densitylabs_ai_audit.txt` |
| HiVergent AI | Comprehensive assessment with report and roadmap (vendor blog, indicative) | "around $2,500, typically 1-2 weeks" | Small businesses | `research/hivergent_assessment_cost.txt` |

**Read:** the hypothesis sits squarely in market. Marshland is nearly our product at the bottom of
the band, aimed one size smaller than our 10–75 target. Density Labs' $7,500 list price says the
top of the band is not the ceiling. Both competitors sell the *honesty* of the answer ("Honest about
what won't work"; "an honest recommendation when the answer is that AI is not worth it yet") — which
is exactly the provenance discipline in our pipeline. Nobody in this set shows the derivation of
their savings numbers to the client. That is the gap.

## B — Done-for-you automation of one process (hypothesis $300–$900 / month)

| Comparator | Offer | Price as quoted | Their buyer | Source |
|---|---|---|---|---|
| Zapier | Self-serve automation platform (DIY) | "Starting from $19.99/month" (Professional); "$69/month" (Team) | SMB teams automating their own work | `research/zapier_pricing.txt` |
| BILL Accounts Payable | AP software: bill capture, AI invoice coding, approvals, payments | "$49 user/month" to "$89 user/month" | SMB finance / AP | `research/bill_ap_pricing.txt` |
| Aplos AI (agency) | Custom automation built for you, one-time | "$2,500-$7,500 for a single automation… one-time" | Small businesses choosing agency vs. DIY | `research/aplosai_agency_vs_diy.txt` |

**Read:** no clean public comparator for "we run it for you monthly" was found, which is itself a
finding. The market is priced at two poles — cheap software the customer has to operate
($20–$90/mo) and expensive one-time agency builds ($2.5k+). $300–$900/month has to be framed as
*the agency build amortised, plus somebody who keeps it running* — i.e. we are competing with the
owner's own time, not with Zapier. A one-time $2,500 build equals ~3–8 months of our fee.

## C — Screening briefs for search funds / LMM PE (hypothesis $500–$1,500 per target)

| Comparator | Offer | Price as quoted | Their buyer | Source |
|---|---|---|---|---|
| Turnstone | Upload a CIM → scored 15-factor deal card, red flags, LBO, exportable memo | "$9.99 /mo + $0.50 / screen" intro, then "$24.99/mo" | "search fund entrepreneurs screening 50+ deals/mo, independent sponsors…" | `research/turnstone_home.txt` |
| SearchFindr | CIM analyzer, Proceed/Park/Pass, SBA 7(a) model, investor memos | "$149/month" regular ("$79/month" early bird) | Searchers | `research/searchfindr_home.txt` |
| Devaland Deal OS | Cited screening memo, inconsistency register, management questions, IC memo | "starting at $249/month"; "one-time $99 CIM Pass" | Search funds, independent sponsors, boutique M&A, micro-PE | `research/devaland_deal_os.txt` |
| Lean Research | Analyst-led, AI-augmented CIM review, "24–48 HRS" | *no price published* | PE funds, private credit, family offices | `research/leanrs_private_markets.txt` |

**Read:** this is the most crowded and most aggressively priced of the three. Software already
summarises a CIM for $0.50–$99 per target. A $500–$1,500 brief cannot be a CIM summary; it has to
be the thing none of these do — an *operational* read (labor-cost concentration, what is automatable
post-close, margin impact) that a sponsor would otherwise pay an analyst-day for. Lean Research is
the real comparator and it does not publish a price, which is what the customer conversations need
to surface.

## What this changes in `docs/opportunities.md`

- A: keep the band. Add "shows its derivation" as the stated differentiator; test it in conversations.
- B: the price hypothesis needs a sentence on what it replaces (owner hours, not software).
- C: raise the bar in the kill criteria — the brief must contain something a $99 CIM pass does not.

## Customer evidence (separate, on purpose)

Competitor pages tell us what is *sold*. Only conversations tell us what is *bought*. Customer rows
live in the `conversations` table via `python -m evidence_importer conversation …` and are counted in
`report`. Status as of this file's date: see `report`. Target for Sept 17: 8, at least 4 outside the
close circle. Interview guide and note template: `docs/interviews/`.
