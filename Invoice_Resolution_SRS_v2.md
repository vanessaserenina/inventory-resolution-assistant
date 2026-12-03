# Invoice Resolution Assistant | Software requirements specification
**Competition MVP · v2.1 · 2 December 2026 · Proposed for approval**

## Scope and operating policy

One distributor clerk handles English-language synthetic complaint threads in MYR. Record money in integer sen and quantities in whole boxes. Each complaint may link delivery, pricing and payment issues with separate owners and findings. The demo distributor bills for delivered goods. A confirmed final shortage defaults to a staged credit. An explicit replacement authorization selects fulfillment follow-up. Warehouse, sales, finance, billing, delivery investigation and customer destinations are simulated. Source authority and policies require validation with a distributor.

## Delivery evidence and dispositions

Let B be the quantity billed on the disputed line, R the sum of distinct verified signed receiving quantities, and S the final confirmed unshipped quantity on that line. The system retains shipment identity and quantity coverage throughout. Contradictory records, incompatible units, excess totals or overlapping coverage require review before a remedy or customer explanation. Never infer final non-shipment from subtraction.

| Condition | Recorded finding | Permitted next step |
|---|---|---|
| Several plausible lines or unknown customer | Link unresolved | Ask for identification or clerk confirmation. |
| R = B and no unresolved conflict | Delivery supported | Prepare sourced explanation. A customer challenge to the receipt requires review. |
| R < B and settlement is unknown | B − R unverified | Request the missing receipt or final disposition. If the warehouse has confirmed dispatch of all billed units and the signed receipt is short, assign the discrepancy to the delivery investigator for carrier proof or an exception report. Suppress an identical warehouse request. |
| R + S = B, S > 0, verified final record covers the remaining units | Shortage confirmed | Propose correction of S × billed unit price, or approved replacement follow-up when authorization exists. |
| Records disagree, or an unsupported unit, price policy or currency | Manual review with reason | Retain evidence, assign owner and show the precise blocker. |

## Price and payment policies

| Condition | Required outcome |
|---|---|
| A single applicable accepted agreement or explicitly superseding accepted amendment matches customer, order, item, unit, quantity band, currency, order date and terms | Compare invoiced and agreed unit prices on eligible billed units. Equal prices support an explanation. Overbilling supports a staged downward adjustment. Route underbilling for clerk review. |
| Missing agreement, conflicting accepted versions, tax/discount ambiguity or disagreement with the accepted order | Request the governing agreement or amendment from sales. A message quoting a price alone cannot authorize a correction. |
| A posted allocation already accounts for the claimed payment | Show its source and current balance. Explain the posting. Never allocate the same funds again. |
| Exactly one available transfer matches customer, currency, invoice reference, remittance evidence and the full outstanding balance | Propose allocation. Approval must atomically consume funds, record the allocation, recompute balance, record any reminder change, and return an action receipt. |
| No eligible transfer, partial payment, ambiguous reference, conflicting amount or multiple plausible matches | Request the missing reference or assign to finance. When a supported transfer is partial against an invoice with a pending credit, show that dependency and recheck on posting. Leave ledger and reminders unchanged until an authorized posting. |

Check outstanding and completed adjustments before any new proposal. For linked price and quantity claims on the same coverage, the clerk confirms the affected line and evidence for each component. For a verified final shortage with a correction and a uniquely applicable price, calculate the shortage at the billed price, then the price difference on retained eligible units. Display both components and the net credit in one proposal. A replacement, ambiguous quantity tier, conflicting evidence, or previous adjustment that cannot be attributed unambiguously requires manual reconciliation with a reason and owner. The automatic combined path is limited to supported evidence, clear terms and no earlier overlapping posting. A single matching billing completion posts both components atomically. Staging leaves the posted balance unchanged.

## Functional acceptance requirements

| ID | Observable requirement | Acceptance check |
|---|---|---|
| FR01 | Import synthetic customer-scoped invoice, dispatch and receipt exports separately. Preserve raw values, origin, source row and version. | Independent files with local references appear in the workspace. An invalid import makes no partial changes. |
| FR02 | Preserve each complaint and link all inbound messages through the appropriate thread. Identify shared investigations even when messages have different IDs. | Replay returns the original intake receipt. Separate complaints for the same scope can share one investigation and financial effect while keeping their own correspondence. |
| FR03 | Interpret product, date, quantity and shipment clues. Expose candidate lines with a reason and uncertainty. | Two plausible same-customer shipments require an explicit choice. An absent account reference is resolved by the clerk before querying records. |
| FR04 | Count distinct signed receiving events for the selected line, unit and customer. Expose source row/version for every factual quantity. | A receipt for 40 submitted twice still supports 40. Dispatch of 10 contributes zero to received quantity. |
| FR05 | Identify the missing record and owner using the case history. | With 50 billed and 40 supported, show 10 unverified. Prepare a warehouse request identifying the shipment, quantity and acceptable evidence. Show any outstanding identical request. |
| FR06 | Accept a reply, its source role and optional structured attachment through the same intake path in both demo and tests. Validate provenance, scope, unit, identity, version and content. | A valid new receipt is linked and triggers recalculation. Unknown origin, ambiguous link or rejected rows stay visible for review. Prose alone cannot confirm delivery or shortage. |
| FR07 | Apply the decision table and demo policy after every material evidence change. | A distinct receipt for 10 supports 50. A verified final non-shipment of 10 at RM20 supports a proposed RM200 correction. An authorized replacement selects fulfillment. |
| FR08 | Preview recipient, exact text, quantities, evidence, expected effects and owner. Require explicit approval before a simulated send or remedy action. | An edit creates a new version. New evidence invalidates the old preview. Unsupported factual edits cannot pass as verified statements. |
| FR09 | Require a matching source completion to mark a remedy fulfilled and the issue resolved. | Billing confirms the exact components or the warehouse confirms replacement receipt. The parent complaint still requires a final customer update. |
| FR10 | Close a complaint only after every linked issue has a supported outcome, every remedy has completed and the current approved final update was sent. | A material challenge reopens the complaint and affected issue. Duplicate evidence leaves them unchanged. An interim update can never satisfy the final-update requirement. |
| FR11 | Record an auditable timeline of source versions, model interpretations, rule findings, decisions, actions, completion and closure. | A reviewer can reconstruct the prior 40-unit finding after a new receipt raises the supported total to 50. |
| FR12 | Preserve work across failures and support manual continuation. | A model timeout shows evidence and manual linking. Concurrent approval clicks, restarts and replay cannot duplicate a send or correction. |
| FR13 | Expose read-only run details for judging and evaluation. | For each case the team can show which clue drove the next step, what tool or rule ran, the source used and what required clerk approval. |
| FR14 | Route delivery, pricing and payment messages into the appropriate investigation. Show the selected category and allow clerk correction. | An ambiguous “you overcharged us” triggers clarification. A message disputing price and quantity preserves both and offers linked investigations. |
| FR15 | Validate agreement precedence, scope and order date, and calculate an adjustment in integer sen. | 100 × (2,400 − 2,000) = 40,000 sen. Conflicting accepted agreements block the proposal until qualifying evidence arrives. |
| FR16 | Distinguish a posted payment, an eligible unallocated transfer and an unresolved match. | With RM1,200 due, one uniquely referenced RM1,200 transfer can be proposed. A partial transfer, another customer’s money or two plausible transfers cannot be automatically allocated. |
| FR17 | Execute approved allocations exactly once, check current balance and funds, and keep dispute and payment statuses separate. | Replaying the approved RM1,200 allocation returns one receipt and a zero balance. The delivery issue can be resolved while the complaint remains open for its payment issue. |
| FR18 | Accept category-specific follow-ups and recognize completed remedies. | An accepted agreement amendment triggers price recalculation. A finance record reruns matching. A payment allocation receipt settles that issue. The parent complaint owns the final customer explanation. |
| FR19 | Let the clerk confirm, add or correct the issue split on one inbound message. Preserve claim spans, scopes and owners. | The compound fixture yields three linked issues, including an invoice-wide payment claim on a multi-line invoice variant. Repeating the split creates no duplicate. |
| FR20 | Reconcile supported delivery and price claims in one itemized correction. | For 50 billed at RM24, 10 finally unshipped and RM20 agreed for the 40 retained boxes, show RM240 + RM160 = RM400. Reject the RM440 overcredit, partial completion, stale preview and duplicate posting. |
| FR21 | Reassess dependent issues after a material change to an invoice, agreement or transfer. | The original RM800 transfer is partial against RM1,200. Staging has no effect. On posting the RM400 credit, queue a fresh deterministic payment check. Require a fresh approval to allocate RM800 and stop reminders at zero. A competing allocation blocks execution. |
| FR22 | Route a confirmed dispatch/receipt discrepancy to its delivery investigator. | With 50 confirmed dispatched and 40 signed, show 10 unresolved, owner and outstanding carrier evidence. A reply confirming dispatch again creates no repeat request. If proof never arrives, record the handoff and keep the issue open. A carrier note alone cannot authorize a credit. |
| FR23 | Generate one complaint-level update from the current linked findings and posted effects. | For the settled fixture include both credits, RM800 applied, zero balance and reminders stopped. For an unresolved issue identify the owner and next action. Any material change invalidates the unsent preview. |
| FR24 | Preserve distinct payment claims and recognize repeats. | Two different references on the same invoice open distinct issues. A repeat of the same uniquely verified transfer shares its issue. An ambiguous or missing reference remains provisional pending clerk linking. |


## Workflow invariants

Issue states are Open, Needs review, Awaiting evidence, Awaiting completion and Resolved. Each open issue shows its owner, blocker and next action. Run status is separate. An evidence-supported explanation can resolve an issue once accepted by the clerk. A staged remedy requires external simulated completion and an approved allocation requires its ledger receipt. At complaint level, Open means at least one issue or customer communication is outstanding. Ready to close requires all issues resolved, all remedies complete and an approved final update sent for the current business facts. The clerk records the outcome to enter Closed. An interim update or handoff preserves Open. Material evidence reopens affected issues and linked complaints, including those already closed, and supersedes earlier customer summaries.

## Quality and evaluation

| Dimension | Proposed release check |
|---|---|
| Evidence integrity | Zero unsupported delivery or shortage confirmations, cross-customer disclosures, duplicate effects or closures of incomplete remedies. Also require zero unsupported price corrections and zero wrong payment allocations. Exercise every decision-table branch. |
| Responsiveness | At least 22 of 24 held-out cases reach a visible first outcome within 30 seconds on the recorded demo host. Model timeouts and technical failures count as misses even if manual fallback is available. Measure subsequent reply-to-finding latency separately. |
| Usability | Clerk can open the exact record in one interaction, distinguish unverified and confirmed quantities, and identify the pending owner and action. Record observed mistakes in walkthroughs. |
| Data and access | Use supplied synthetic data and a designated demo operator session. Keep credentials server-side. Public judge access, if enabled, uses an isolated resettable synthetic workspace. |
| Recovery | Persist approved effects, return their receipts on replay and resume pending work from committed evidence after restart. |

### Benchmark protocol

Author development examples separately. Freeze 24 additional unseen case threads and a reference answer key before tuning. Use eight threads per category. Delivery covers proof already present, late receipt, final shortage, pending shipment, duplicate proof, ambiguity, contradiction and remedy completion. Pricing covers equal price, valid overcharge, quantity tier, expired quote, superseded quote, conflicting agreements, missing agreement resolved by reply and completed correction. Payment covers already posted, unique full match, missing reference, partial funds, competing matches, another account, stale available funds and replay. Include alternate wording, irrelevant records, multi-message threads and out-of-scope input as secondary labels. Independently review the key where feasible. Record any author overlap.

Run the full agent, the same app with fixed reference/keyword matching, and the manual export-and-checklist workflow. Give the software variants identical inputs, permissions, evidence rules and screens. Use equivalent counterbalanced scenarios for people and restart each from the same evidence state. Separate active handling time from simulated external wait. Report per-group counts, correct first requests, unnecessary follow-ups, escalations including avoidable ones, time to supported decision after reply, completion accuracy and cost per case. Source inspection, clerical edits and fallback time count as human work.

Target at least 7/8 correct in each category and 22/24 correct next actions with correct evidence at the predeclared decision point. Score the full event sequence separately. Accept manual review only when allowed by the key. Repeat ambiguous cases three times and report instability. Run concurrency, rollback and four required integration scenarios outside the 24-case denominator: compound settlement, missing transit evidence, a stale transfer after a credit, and a reopened complaint after a final message. Every scenario must satisfy its posting and closure invariants.

### Model contribution and operational value

Record shortlist inclusion for each known target, correct category and scope given inclusion, and completeness of issue detection for compound inputs. Log whether the clerk searched manually, corrected a split, intervened in the investigation or sent an avoidable request. Predeclare the first decision point per thread. For each software variant count threads with at least one avoidable referral or follow-up and publish the paired wins and losses. The proposed model-value gate is at least three fewer such threads out of 24 than fixed routing, with equal or better aggregate next-action correctness, the per-category correctness floors above and zero critical integrity failures. The threshold is a competition design decision. If missed, report model benefit as unproven and identify the cases where either method did better.

For each variant and the manual walkthrough, report active handling time, simulated wait, numbers reaching supported completion, appropriate handoff, and unresolved or erroneous outcome. Report clerk interventions separately within each outcome. Record setup time per adapter, missing source fields, and measured cost per completed case and per attempted case. Counts on synthetic threads describe the fixtures. Stakeholder outcomes and operating savings remain unmeasured until observed.
