# Three opportunities — Sept 10 foundation milestone

**Status:** under evaluation. Selection due **Sept 29**, defended with customer evidence and a live demand test.

## Why these three, and not the three we started with

Our first pass produced three ideas — an AI Solution Finder, an AI Opportunity Scanner, and an AI
Employee Builder — framed as *Discover → Decide → Deploy*. That framing is a good product roadmap
and a bad opportunity set: they are one business at three depths, aimed at the same buyer, sold
through the same channel, with the same failure mode. Choosing among them on Sept 29 would not be a
real choice, and if the buyer turns out not to exist, all three die together.

So we kept the strongest version of that concept as **Opportunity A** and developed two genuinely
different opportunities — different customer, different delivery, different economics — as real
alternatives.

What makes them comparable rather than arbitrary: all three run on the **same core capability**, which
is what we are actually building —

> ingest a business's real documents and operational records, extract structured facts with
> provenance, and produce a decision-grade report where every number traces to a source.

The evidence importer, the extraction pipeline, and the report generator are shared infrastructure.
Whichever we select on Sept 29, the September work carries forward rather than being thrown away.

---

## Opportunity A — AI Operations Audit

**Customer.** Owner-operated businesses, roughly 10–75 employees, reachable from Lexington and
through the W&L alumni network. The decision-maker is the owner, GM, or controller — one person who
can say yes without a committee.

**Problem.** They know they should be using AI. They have no idea where, and every vendor pitching
them is selling one tool. Nobody will tell them *which of their processes is worth automating first
and what it is worth*, because doing that honestly requires looking at their actual operations.

**Offer.** A fixed-fee AI Operations Audit. We collect real evidence — a two-week task log from three
staff, sample documents, current software stack, actual invoice/order volumes — and deliver a ranked
list of automation opportunities. Each opportunity carries implementation cost, expected hours saved,
payback period, and a buy/build/leave-alone recommendation, with **every number traceable to
something the client gave us.**

**Price hypothesis.** $750–$2,500 fixed fee. Cheap enough to be an owner's discretionary spend,
expensive enough to be worth our time.

**Delivery.** Pipeline ingests their documents and produces a draft report; we review, correct, and
present it. Human-in-the-loop by design, and the human minutes per report are a metric we track.

**Why us.** This buyer cannot afford a consulting engagement and is not on any AI vendor's target
list. A credible, cheap, evidence-based answer has no incumbent at this price point.

**The hard part — read this before falling in love with it.** The product *is* the numbers, and the
numbers are the thing we cannot easily verify. "Automation potential: 92%" is trivial to generate and
worthless if it's wrong. It is also the exact place where the Honor System bites: we cannot publish
estimated savings as if they were measured. This constrains the product in a useful way — the audit
must be built on evidence the client hands us (real time logs, real volumes), with model-generated
figures labeled as estimates and shown with their derivation.

**Kill criteria.**
- Fewer than 2 of 8 customer conversations indicate they'd pay >$500 for this.
- No business will hand over real operational data to students inside two weeks.
- We cannot produce a report a domain expert agrees with on an unfamiliar business.

---

## Opportunity B — Done-for-you automation of one process, one vertical

**Customer.** One industry, one process. Leading candidate: small contractors and trades firms in the
Shenandoah Valley. Candidate processes: AP/invoice intake, lien waivers, certified payroll, quote
follow-up.

**Problem.** A specific, expensive, universally hated task that one person does by hand every week
and everyone in the industry does the same way.

**Offer.** "We take over [process] for $X/month." We build the automation, we operate it, they get
the output.

**Price hypothesis.** $300–$900/month recurring.

**Delivery.** Software we build plus a workflow we run. This is the opportunity where we most
obviously *operate a company* rather than sell a document.

**Why us.** Recurring revenue, verifiable delivery, and a genuinely demonstrable product on Nov 5 —
we can run a real customer's real documents through a real workflow in front of the class.

**Risks.** High-touch. Each customer is a new integration with whatever software they already run.
One bad integration eats a month. Also puts us on the hook for ongoing customer obligations past
Dec 3, which the syllabus requires us to address before launch.

**Kill criteria.**
- We cannot complete one end-to-end run on a real customer's real documents by Oct 15.
- The process turns out to vary so much between firms that nothing is reusable.
- No firm will let us touch live financial documents (likely — plan a sandboxed variant).

---

## Opportunity C — Screening intelligence for search funds and lower-middle-market PE

**Customer.** Independent sponsors, search funds, and small PE firms. Reachable warm through the W&L
alumni network in finance, which is already partly mapped.

**Problem.** These buyers screen far more targets than they can diligence. Most screening is manual,
and the operational upside question — where labor cost sits in this business and what of it is
automatable post-close — is exactly the question they care about and rarely have time to answer.

**Offer.** A per-target screening brief. Ingest the CIM, website, job postings, reviews, and public
filings; produce a structured operational brief: labor cost concentration, process automatability,
estimated post-close margin impact, and the diligence questions that would confirm or kill it.

**Price hypothesis.** $500–$1,500 per target, or a monthly subscription for deal-flow volume.

**Delivery.** Same pipeline, different input corpus and output template.

**Why us.** Andrew's healthcare IB experience makes the output credible to this buyer, and the alumni
network is genuine warm distribution rather than cold outreach. This buyer already pays for research
as a matter of course — the budget exists and the purchase is routine.

**Risks.** Sophisticated buyers who will spot thin analysis immediately. Deal timing is lumpy, so a
"real customer by Nov 5" may depend on someone happening to have a live target that week. Confidential
information handling is a real obligation, not a formality.

**Kill criteria.**
- Fewer than 3 of 8 conversations willing to send us a live or recent target to test on.
- Our brief on a target they know well contains an error they consider disqualifying.

---

## What all three need us to prove — the frontier experiment

**Question.** Can an LLM pipeline produce automation-and-ROI judgments about an unfamiliar business
that a domain expert agrees with?

This is the load-bearing uncertainty under every one of the three. It is consequential (the product
has no value if the answer is no), genuinely uncertain, and measurable.

**Baseline.** A single generic prompt to a frontier chat model with the same inputs.

**Measures.**
- Expert agreement rate on the top-3 ranked opportunities
- Error band on hours-saved estimates against observed time logs
- Cost per report (API + tooling)
- Human intervention minutes per report
- Failure modes: where it hallucinates, where it is confidently wrong

**Unfamiliar cases.** Businesses not used in development, ideally supplied by the expert.

---

## Comparison

| | A — Operations Audit | B — Done-for-you process | C — Screening briefs |
|---|---|---|---|
| Buyer | SMB owner/GM | Trades firm owner | Searcher / sponsor |
| Revenue shape | One-time fee | Monthly recurring | Per-target or subscription |
| Price hypothesis | $750–2,500 | $300–900/mo | $500–1,500 |
| Distribution | Local + alumni | Local, industry-specific | Alumni network (warm) |
| Time to first dollar | Medium | Slow | Fast if a deal is live |
| Ease of real Nov 5 delivery | Medium | Hard but most impressive | Easy |
| Biggest risk | Numbers unverifiable | Integration cost per customer | Lumpy demand, low volume |
| Shares core pipeline | Yes | Partly | Yes |

## Open questions for Sept 17 customer conversations

Eight substantive conversations, at least four outside our close circle. What we need to learn:

1. Which specific process do they name first when asked what wastes the most time? (Do not lead.)
2. Have they tried to automate anything already, and what happened?
3. Who decides, and what does a $1,000 decision require?
4. What would they need to see to believe a savings number?
5. Would they hand over real operational data, and under what conditions?
