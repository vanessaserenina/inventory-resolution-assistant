# Invoice Resolution Assistant | Product requirements
**Prototype · v2.1 · 2 December 2026 · Proposed for approval**

## Product decision

Give a distributor’s accounts receivable clerk one complaint thread for a customer questioning a delivery, an agreed price, a recorded payment, or any combination of the three. The clerk needs to know which claim the records support, who can supply missing evidence, what action has actually posted and what to tell the customer. The unit of customer service is the complaint. Each distinct issue has its own evidence, owner and decision.

The prototype covers all three investigations. A warehouse reply is the opening demonstration. The same invoice then shows why a quantity decision changes a price correction and why both can change how a payment is matched.

## Who benefits and what to validate

The target setting is a distributor whose clerk can obtain invoice, warehouse, sales and finance exports but must connect the records across departments. The working hypothesis is that matching a complaint to evidence, choosing the right owner and repeating earlier checks after replies consume clerical time. Frequency, delays, record availability and purchasing interest are unmeasured.

Before prioritizing implementation depth, conduct walkthroughs with two or three intended clerks using fictional examples only. For each category, ask the clerk to reconstruct the steps, distinguish time spent handling the case from time spent waiting, identify the decisive record and its owner, and describe what happens when that evidence never arrives. Record aggregate ranges, repeated handoffs, approval authority and gaps in the proposed fields. Rank the three paths by observed burden and evidence availability. Where waiting dominates, assess value by avoided repeat requests and quality of handoff. Where required fields are unavailable, prioritize the handoff path and document the constraint on a pilot. Until walkthroughs occur these are research questions.

## Three customer journeys

| Message | Investigation and agent decision | Outcome visible to the clerk |
|---|---|---|
| “We only got 40 of the 50 blue cartons.” | Identify the line and shipment. Compare billed quantity with distinct signed receiving events. If 10 remain unverified, prepare a specific warehouse request and reassess the reply. | A complete receipt supports an explanation. A final shortage supports a correction or authorized replacement. An inconclusive reply leaves the case open. |
| “Sales agreed RM20 each. Why does the invoice say RM24?” | Identify the line, retrieve the accepted price agreement effective for the order, verify terms, and seek sales confirmation if governing versions conflict. | For 100 eligible units the proposed reduction is RM400. Approval stages it. A matching billing completion establishes that the correction was applied. |
| “We transferred RM1,200 last week. Why are we still getting reminders?” | Look for an existing posting and check unallocated transfers in the same account and currency. A transfer with incomplete or competing references prompts a precise finance follow-up. | Explain an existing posting or propose a unique full allocation. On approval, update the simulated ledger, verify balance and stop the reminder at zero. Partial and ambiguous matches go to review. |

## One complaint across three investigations

A customer reports 40 boxes received from 50 billed at RM24, an agreed price of RM20, and an RM800 payment. The clerk confirms three linked issues. A warehouse record confirming 10 permanently unshipped and an applicable sales agreement support two credit components. The clerk reviews RM240 for 10 missing boxes and RM160 for the price difference on the 40 retained boxes. The itemized RM400 proposal leaves the posted balance at RM1,200 until billing confirms both components. Posting reduces the balance to RM800 and automatically reopens payment matching against that balance. With a uniquely referenced available RM800 transfer, the clerk can approve allocation. The resulting zero balance stops reminders. One approved customer explanation itemizes both corrections, the payment, the balance and the reminder status before complaint closure.

If the warehouse instead confirms all 50 dispatched and the signed receipt covers 40, the discrepancy goes to the delivery investigator for carrier proof or a delivery exception report. If neither can be obtained, the clerk can send an interim update naming the owner and outstanding task. The complaint stays open. A documented handoff is measured separately from a completed resolution.

**Example final message after verified posting.** “We credited RM240 for the 10 boxes the warehouse confirmed were never shipped and RM160 for the price difference on the 40 boxes received. Your revised invoice was RM800. We applied your RM800 transfer, so the balance is RM0 and reminders for this invoice have stopped.”

## Product boundaries and differentiation

Use one English-language synthetic workspace, one distributor policy, MYR, structured source exports, a simulated inbox and a local ledger. Each investigation covers one issue. The complaint groups them and owns customer updates and closure. Quantity and price investigations focus on identified line coverage. Payment investigations use the invoice and payment claim across its lines. Live banking, external mail delivery, tax disputes, OCR and general accounting are outside the prototype.

Chaser documents invoice dispute marking. HighRadius describes shortage verification, pricing variance analysis and dispute approval workflows. These already cover substantial parts of the proposed workflow. The contribution to test is whether a clerk using ordinary exports can investigate loosely worded complaints, ask fewer unnecessary questions, and explain dependent decisions in one thread at an acceptable setup cost. Compare interpretation with fixed routing and overall handling with a manual export checklist. Record the effort to map each source and the fields a distributor would have to create. [Chaser dispute marking](https://help.chaserhq.com/invoice-dispute-marking) · [HighRadius deductions management](https://www.highradius.com/resources/platform/deductions-management/)

## Release order and definition of done

Build intake and source inspection, then complete delivery, price and payment through the same queue. Each category needs a successful path, ambiguity handling, replay protection and a sourced explanation. Release also requires the compound walkthrough above, the unresolved transit branch, and a single customer update that cannot close a complaint with an open issue. Evaluate model contribution against the fixed-routing baseline using the SRS criteria. Report stakeholder validation, operating costs, model advantage and organizational impact only when measured.
