# Invoice Resolution Assistant | Software architecture document
**Competition MVP · v2.1 · 2 December 2026 · Proposed for approval**

## Architectural objective

The clerk works on one customer complaint with distinct delivery, pricing and payment investigations. Each issue has an owner, an evidence trail and a decision. The complaint service groups those decisions into one current customer update. The agent interprets language and proposes which issues or follow-ups to investigate. Deterministic services assess sources, recompute dependent findings and authorize eligible previews. A clerk approves every simulated send or financial effect.

## Components and ownership

```mermaid
flowchart TD
  UI["Clerk workspace"] --> API["Case API"]
  API --> Intake["Message and evidence intake"]
  API --> Decision["Approval and execution"]
  Intake --> DB["Case and source database"]
  DB --> Worker["Investigation worker"]
  Worker --> Model["Model adapter"]
  Worker --> Rules["Domain investigations"]
  Rules --> Reconcile["Invoice reconciliation"]
  Reconcile --> DB
  Decision --> Queue["Durable affected-issue queue"]
  Queue --> Worker
  Rules --> DB
  Decision --> Rules
  Decision --> DB
```

| Boundary | Responsibilities and interface |
|---|---|
| Clerk workspace | Case queue, original messages, candidate comparison, evidence inspection, request and remedy previews, inbound reply simulator, completion and history. One operator can exercise different synthetic sources through labeled controls. |
| Case API and intake | Derive operator and workspace from the session. Accept messages and attachments, assign trusted synthetic origin from the fixture adapter, validate rows, propose links, persist source versions and enqueue a fresh run. |
| Investigation worker | Read a versioned snapshot. For a language event obtain a proposed route, issue split or reply interpretation. For a source or posting event rerun the affected deterministic checks directly. Persist the decision, source links and trace. |
| Model adapter | Make a bounded structured request using only selected synthetic case context. Expose case-scoped read operations and clarification choices. Fail into the clerk workflow on timeout or invalid output. |
| Rules and repositories | Resolve account and line scope, document authority, signed quantities, governing price agreements, eligible payment allocations, discrepancies, permitted outcomes and remedy policy. Compute quantity coverage and integer-sen amounts. |
| Complaint and approval service | Confirm the issue split, link shared investigations, coordinate itemized reconciliation, validate current proposals and record approved simulated effects. Produce one complaint-level customer update and gate closure on all linked outcomes. |
| SQLite store | Store source history, cross-references, dispute ownership, run state, pending actions, receipts and outcome history. Maintain the authoritative state across application restarts. |

## Evidence arriving after a request

1. Clerk approves the specific warehouse request. The outbox records the shipment and open evidence requirement.
2. The synthetic inbox delivers a new message and optional attachment from a registered source. Intake records the message even if attachment validation fails. The invoice and warehouse exports retain separate identifiers.
3. Intake checks the origin, schema, source identity/version, line and shipment reference, unit, quantity and duplicate status. A valid ambiguous record is held for clerk linking. Unknown origin or conflicting values require review.
4. Accepting a new material source increments the case revision and queues reconsideration. The worker reevaluates the current evidence, including older receipts. A reply without adequate evidence can add context and change the request wording while leaving the quantity unverified.
5. Case history shows the earlier finding, new attachment, linkage decision and revised next action. A matching source completion settles a staged remedy. The clerk sends a current final customer update covering every issue before closing the complaint.

## Trust and authority

| Source | Can establish | Checks |
|---|---|---|
| Customer or warehouse free text | A claim, a clue, a challenge or a proposed source link | Text cannot grant authority or change verified quantities. |
| Dispatch export | Shipment identity and dispatch quantity | Must match account, product/unit and order line. |
| Signed receiving row | Quantity received for a distinct delivery event | Registered receiving origin, correct line/unit and non-overlapping event identity. “Signed” is a synthetic source field in this prototype. |
| Final warehouse fulfillment record | Explicit unshipped quantity and final disposition for identified units | Registered warehouse origin, final status, no conflict with later receipt or outstanding shipment. |
| Replacement authorization or completion | Approved replacement route, billing completion or replacement received | Check source role and remedy reference. An itemized billing completion must match each line, component, covered units and amount. A replacement completion must account for the expected delivered units. |
| Confirmed dispatch with a short signed receipt | A discrepancy requiring a delivery investigator | Retain dispatch and receiving evidence. Request carrier proof or a delivery exception report through the assigned investigator. A narrative supplies context. A new verified receiving record or final disposition must meet the ordinary authority checks before it settles quantities. |

## Domain components and interfaces

The complaint service preserves the inbound message once. The model may propose multiple claim spans in one structured operation. The clerk confirms the split and can correct scopes. Each domain receives a scoped snapshot and returns findings, sources, missing evidence, owner and eligible actions. One issue can serve multiple complaints about the same business event. Each complaint retains its own customer correspondence and closure decision.

| Domain service | Sources and authority | Writes and completion |
|---|---|---|
| Delivery investigation | Invoice, dispatch, signed receiving events and authoritative final fulfillment | Warehouse follow-up, staged correction or authorized replacement. Billing or receiving completion closes the remedy. |
| Price investigation | Invoice and accepted agreement effective for that order. An accepted amendment explicitly identifies its predecessor. A sales email provides a lead. | Sales follow-up or staged adjustment tied to the invoice line and calculation. Only matching billing completion applies the adjustment. |
| Payment investigation | Finance ledger establishes whether money was received, available or already applied. Customer remittance supplies matching clues. | Finance follow-up or approved full allocation. Atomically reserve and apply available funds, recompute balance and stop reminders only at verified zero. The posting receipt supplies completion evidence. |

A payment issue belongs to the invoice and its payment claim, including invoices with multiple lines. Delivery and price issues identify the line and affected coverage. Independent issues can share evidence. When both price and quantity affect one line, the clerk reviews a single itemized credit with a source for each component. The reconciliation service prevents overlapping standalone credits and leaves the posted balance unchanged until billing completion. A replacement decision or prior overlapping credit routes the combined treatment to manual review.

### How a posted credit changes a payment investigation

1. At intake the parent complaint links three issues. An RM800 transfer is partial against an RM1,200 invoice. Keep the transfer available and expose the pending delivery and price issues.
2. Verified final non-shipment of 10 boxes at RM24 and an applicable RM20 agreement on 40 retained boxes support RM240 + RM160. The clerk approves the RM400 credit preview for billing.
3. A matching billing completion posts both components and records the invoice revision and durable dependent work in the same transaction. The dispatcher rechecks every relevant payment issue on the invoice, including earlier partial matches. It rereads all eligible funds. The UI shows recalculation pending and suppresses stale proposals.
4. The resulting balance is RM800. If the transfer is still uniquely supported and available, the clerk sees a fresh allocation preview. Approval posts RM800, updates reminders and settles the payment issue. Competing consumption produces a finance handoff.
5. The complaint service gathers posted credits, allocation, balance, reminder state and all remaining blockers. An approved interim update records outstanding work. A final update covers every issue and permits clerk closure only while its source revisions remain current.

## Price and payment walkthroughs

An invoice for 100 boxes at RM24 conflicts with a customer's claim of RM20. The worker asks sales for the accepted agreement when the existing quote is unsigned. A qualifying agreement arriving through the inbox makes RM400 eligible for approval. Billing acknowledgment must match the approved line, amount and remedy ID before the adjustment is posted. A conflicting order amendment returns the case to review.

A customer reports paying RM1,200. The worker checks existing postings before looking for available funds. One uniquely supported full transfer can be allocated after approval. If another case consumes it first, revalidation fails and the clerk sees a fresh finding. A posting can settle the payment issue while its parent complaint awaits a final explanation or another issue.

## Deployment, resilience and pilot feasibility

Deploy React and FastAPI behind one origin with one worker and a persistent SQLite file. The hosted model is the only external runtime dependency for interpretation. For judging, provide a resettable synthetic workspace with sample inbox and exports ready to load. Test submitted access from a separate browser. If the model service fails, retain the run error and use manual interpretation with the same rules. A labeled saved demonstration can illustrate a previously completed run. Distinguish it from the live session.

One transaction covers simulated effects. Real email, accounting and shipping integrations would need an outbox, external receipts and reconciliation of uncertain deliveries. Before a pilot, map the SDD source fields with a distributor and document who produces each decisive record, when it exists, the effort to connect it, and the responsible owner when it never arrives. Verify source authority, approval rights and billing policy. Measure clerical time, waiting, human touches, model cost and setup effort. A multi-organization deployment needs authenticated role separation, tenant isolation, a concurrent database and per-workspace retention controls.

## Architecture decisions

| Decision | Rationale | Evidence for revisiting |
|---|---|---|
| At most one model interpretation per incoming language event | Allows a structured split or follow-up interpretation within a bounded latency and cost. Source-only changes reuse the confirmed scope. | SRS measures shortlist inclusion and routing benefit separately. Review additional lookup only if observed failures justify it. |
| Relational lookup and deterministic coverage rules | Source identifiers and explicit policy support reproducible decisions and audit. | Measured unsupported matches from new source types. |
| Keep attachments and original source versions | A later correction can change an approved preview and must remain traceable. | Storage growth and retention requirements in a pilot. |
| Source-specific simulated actions | Allows judges to verify the complete request, reply, approval and completion sequence. | Distributor agreement on permissions, destinations and external recovery procedures. |

## Failure and acceptance walkthrough

Use the ordinary clerk interface for duplicate receipts, a distinct receipt, a final shortage, an authorized replacement and contradictory evidence. Add a confirmed dispatch discrepancy where no decisive evidence ever arrives. Verify correct ownership and an open complaint after the interim message. Exercise the compound settlement in both evidence-arrival orders. Verify one RM400 credit, one RM800 allocation, one current final explanation and a clerk-recorded closure. On a later challenge, reopen the affected issue, preserve postings and show the earlier explanation as historical. The SRS gives acceptance thresholds and the SDD gives transaction and API contracts.
