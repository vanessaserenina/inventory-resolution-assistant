# Invoice Resolution Assistant | Product requirements
**Competition MVP · v2.1 · 2 December 2026 · Proposed for approval**

## Product decision

Give a distributor’s accounts receivable clerk one complaint thread for a customer questioning a delivery, an agreed price, a recorded payment, or any combination of the three. The clerk needs to know which claim the records support, who can supply missing evidence, what action has actually posted and what to tell the customer. The unit of customer service is the complaint. Each distinct issue has its own evidence, owner and decision.

All three investigations are competition deliverables. A warehouse reply is the opening demonstration. The same invoice then shows why a quantity decision changes a price correction and why both can change how a payment is matched.

## Who benefits and what to validate

The target setting is a distributor whose clerk can obtain invoice, warehouse, sales and finance exports but must connect the records across departments. The working hypothesis is that matching a complaint to evidence, choosing the right owner and repeating earlier checks after replies consume clerical time. Frequency, delays, record availability and purchasing interest are unmeasured.

Before prioritizing implementation depth, conduct walkthroughs with two or three intended clerks using fictional examples only. For each category, ask the clerk to reconstruct the steps, distinguish time spent handling the case from time spent waiting, identify the decisive record and its owner, and describe what happens when that evidence never arrives. Record aggregate ranges, repeated handoffs, approval authority and gaps in the proposed fields. Rank the three paths by observed burden and evidence availability. Where waiting dominates, judge value by avoided repeat requests and quality of handoff. Where required fields are unavailable, prioritize the handoff path and document the constraint on a pilot. Until walkthroughs occur these are research questions.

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

Use one English-language synthetic workspace, one distributor policy, MYR, structured source exports, a simulated inbox and a local ledger. Each investigation covers one issue. The complaint groups them and owns customer updates and closure. Quantity and price investigations focus on identified line coverage. Payment investigations use the invoice and payment claim across its lines. Live banking, external mail delivery, tax disputes, OCR and general accounting are outside the competition build.

Chaser documents invoice dispute marking. HighRadius describes shortage verification, pricing variance analysis and dispute approval workflows. These already cover substantial parts of the proposed workflow. The contribution to test is whether a clerk using ordinary exports can investigate loosely worded complaints, ask fewer unnecessary questions, and explain dependent decisions in one thread at an acceptable setup cost. Compare interpretation with fixed routing and overall handling with a manual export checklist. Record the effort to map each source and the fields a distributor would have to create. [Chaser dispute marking](https://help.chaserhq.com/invoice-dispute-marking) · [HighRadius deductions management](https://www.highradius.com/resources/platform/deductions-management/)

## Release order and definition of done

Build intake and source inspection, then complete delivery, price and payment through the same queue. Each category needs a successful path, ambiguity handling, replay protection and a sourced explanation. Release also requires the compound walkthrough above, the unresolved transit branch, and a single customer update that cannot close a complaint with an open issue. Evaluate model contribution against the fixed-routing baseline using the SRS criteria. Report stakeholder validation, operating costs, model advantage and organizational impact only when measured.

## Competition objectives and judging evidence

The handbook invites practical, customized agents for real operational needs. This project fits business operations and customer communication. The marks below are the published weights. The evidence is planned work.

| Category | Subcriteria and marks | Evidence to present |
|---|---|---|
| Problem identification and relevance · 20 | Problem definition 8, target user and needs 6, significance 6 | Show one distributor clerk’s task. If walkthroughs have been conducted, report the observed bottleneck and which evidence exists. Label remaining assumptions. |
| Innovation and creativity · 20 | Originality 10, innovative use of agent capabilities 10 | Competitor comparison, team contribution, an unfamiliar complaint and a new reply that changes the next action. Show what fixed rules miss. |
| Functionality and technical implementation · 25 | Agent execution and autonomy 8, architecture and integration 5, accuracy and reliability 5, prototype completeness 4, testing and validation 3 | Live evidence request and resumption, architecture view, duplicate and conflict tests, completed remedy and held-out results with failures. |
| Practical application and potential impact · 20 | Feasibility 6, usefulness 6, scalability and sustainability 4, broader impact 4 | Document the minimum distributor exports, setup effort, cost per case, observed time or rework, ownership of policy updates and potential benefits to warehouse staff and customers. |
| Presentation and demonstration · 15 | Clarity 5, live demo 5, response to judges 5 | Use one storyline, show the original evidence and exercise a judge-selected reply. Prepare answers on authority, novelty, failure cases, onboarding effort and measured impact. |


## Pitch and delivery

Use minutes 0–2 for the clerk’s task and evidence of need, 2–5 for the original complaint and a judge-selected warehouse reply, and 5–7 for the itemized reconciliation, payment recheck and customer update. Save labeled checkpoints for each branch. If the judge chooses the transit discrepancy, show the open handoff, then switch explicitly to the confirmed-shortage checkpoint. Use minutes 7–9 for a held-out language example, model-versus-rules results and the authority boundary. Use the final minute for setup requirements and limits. Reserve the separate five-minute Q&A.

Submit English slides and functional prototype access by 16 December 2026. Verify access before submission. The Word proposal is optional. Disclose tools, models and reused components. Use fictional material in every demonstration. The team leader must attend the final on site. The RM150 reimbursement limit concerns eligible API expenses. Source: XMUM AI Agent Innovation Competition Handbook 2026, pp. 2–8 and 12–13.
