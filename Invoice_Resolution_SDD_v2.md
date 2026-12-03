# Invoice Resolution Assistant | Software design document
**Competition MVP · v2.1 · 2 December 2026 · Proposed for approval**

## Runtime and model

Use React, TypeScript and Vite for the browser, Python 3.12 with FastAPI and Pydantic v2 for the API, SQLAlchemy 2 and Alembic for storage, and SQLite in WAL mode on persistent disk. Run one API process and one worker. Enable foreign keys per connection and use a bounded busy timeout. Keep model calls outside write transactions.

Use the official OpenAI Python SDK and Responses API with `gpt-5.4-mini-2026-03-17`, low reasoning effort, strict function schemas, one tool choice per call, a 900-output-token cap, a 12-second provider timeout, no automatic SDK retry, and `store=false`. Read the API key server-side. Record returned model ID, prompt/schema versions and token use. This is a proposed model choice to benchmark. [Model specification](https://developers.openai.com/api/docs/models/gpt-5.4-mini)

### At most one interpretation call per language event

1. Resolve workspace and customer from the synthetic envelope or clerk selection. Shortlist up to five same-account invoice candidates using exact invoice, order, product and remittance aliases and a configurable date window. Rank exact references first, then matching aliases, then distance to message date, with invoice ID as a stable tie breaker. An exact invoice reference may identify one outside the ordinary date window. Supply scoped handles, the prior request and short descriptions. Expose truncation and scoped clerk search. Log the shortlist before model selection so retrieval failures can be scored independently.
2. Permit one structured operation per language event. Choices are inspect_delivery, inspect_price, inspect_payment, propose_issues, clarify_link, check_reply and refer_to_clerk. The propose_issues arguments contain an array of category, exact claim span and candidate handle or unresolved status. Require one to three categories per compound proposal and preserve additional claims for clerk review. Validate every span against the original text and every handle against the event scope. Two genuinely plausible links require clerk confirmation. Even a single-category route may point to an invoice with several lines and require a line choice for delivery or price.
3. Single-issue reads run mandatory deterministic checks. A compound proposal shows claim spans and potential scopes. On confirmation, create or link the issues and run each domain check directly. A follow-up answering one request may introduce another claim. Include newly identified spans in the same reply result and expose them for confirmation. The rules produce findings, permitted actions and missing evidence. Templates render customer and departmental messages from verified fields and attributed claims. A model decision can never suppress a required evidence check.
4. Publish against the snapshot revision only. A worker has a 25-second run deadline and a persisted lease. On timeout or invalid output, expose current evidence and manual scope selection. A clerk retry is a new run. Source-only imports, billing completions and posted balance changes invoke deterministic rechecks directly. The fixed-routing benchmark uses the same shortlist, source checks, issue editor, queue and screens. Only language interpretation changes.

## Source contracts and validation

Fixtures contain independent CSV exports and synthetic inbox envelopes. Store raw content and parsed fields, original row index, importer version, received time and source role. Use the registered import adapter to assign authority. The simulator selects a synthetic sender and fixture payload; a role asserted inside a message has no effect.

| Source kind | Required business fields beyond workspace and source id/version |
|---|---|
| Invoice line | Account, invoice number, order and line reference, SKU, billed boxes, sen per box, currency. |
| Dispatch | Account, warehouse shipment reference, order line, SKU, quantity, unit, ship date and final dispatch status where available. A missing final status leaves dispatch finality unknown. |
| Receipt | Receipt identity, receiving event ID, shipment reference, order line, unit, quantity accepted, signed status. |
| Final fulfillment | Shipment and line, coverage reference, final unshipped quantity, unit, finality flag and disposition. |
| Replacement authorization | Authorizing warehouse role, shortage coverage, quantity, approval flag and order reference. |
| Remedy completion | Remedy reference, source role and final status. Billing supplies one external completion ID, invoice reference, itemized component identifiers, line, covered quantity, amount in sen and total. A single credit has one component. Warehouse supplies replacement receipt identity, signed quantity and unit. |

Seed the invoice and warehouse files separately. Join through declared business references within the customer scope. Missing links may use clerk-confirmed mappings; a clerk may link an authoritative record but cannot grant trusted origin to arbitrary text. Validate whole CSV imports before committing. For inbound messages, commit the original message, each attachment's acceptance or rejection, and the case revision consistently. Quarantine conflicting payloads for the same source/version. Duplicate receiving-event IDs with identical quantities count once even when filenames differ. Differing quantities for the same event require a verified superseding version or manual resolution.

## Price and payment sources

| Kind | Fields needed for investigation or execution |
|---|---|
| Price agreement and amendment | agreement_id, version, supersedes_id, account, order scope, line or SKU, unit, currency, quantity band, effective dates, acceptance record, unit_price_sen and terms. |
| Bank receipt and remittance | transfer_id, account, currency, received_sen, posting state, transfer reference, remittance reference and referenced invoice. Trust only registered synthetic finance adapters for available money. |
| Allocation and ledger entry | invoice_id, transfer_id, applied_sen, entry type, immutable originating action, UTC posting time and any reversal reference. |
| Invoice and reminder | invoice_id, account, currency, order date, line extensions, posted adjustments and allocations, reminder status and reason for change. |

### Availability and fallback to validate with a distributor

| Proposed source and producer | When the fixture makes it available | Missing field or record and next owner |
|---|---|---|
| Billed line from billing | At invoice posting | If order, unit or invoice scope cannot be resolved, the clerk asks billing to identify the original line. |
| Dispatch and receiving events from warehouse and receiving desk | At shipment and signed receipt respectively | If the shipment is final-dispatched but receipt is short, assign the delivery investigator to obtain carrier proof or an exception report. Capture follow-up and handoff even when the carrier cannot supply proof. |
| Final disposition from warehouse | After it establishes the final unshipped units and identifies coverage | Keep delivery unresolved when finality or coverage is missing. Dispatch does not establish receipt. |
| Accepted order/agreement or amendment from sales | On acceptance, with effective date and supersession reference where applicable | Request the governing sales record when terms, tier basis or authority are unclear. |
| Transfer, remittance and postings from finance | On receipt, remittance arrival or ledger posting | Finance owns missing references and uncertain ownership. Preserve a pending match for reevaluation after invoice adjustments. |
| Itemized completion from billing or signed replacement completion from receiving | After the external simulated remedy has completed | Acknowledgment without matching details remains pending. Show billing or receiving as the owner. |

During walkthroughs record whether the source exists, its actual producer, typical availability, and effort to map or obtain missing fields. The fixture timing and ownership above are assumptions.
## Domain rules

For each shipment coverage group, select the active versions of accepted records and identify distinct receiving events. Compare quantities in whole boxes. Match fulfillment evidence to the same coverage. Reject overlaps, conflicting final statuses, unknown units or excessive totals before aggregating. A later distinct receipt overlapping previously confirmed non-shipment invalidates the pending remedy and opens review. The demo supports split deliveries with individually identifiable coverage. If an export cannot distinguish overlapping units, block the automated recommendation.

Use the SRS evidence table. For 50 billed at 2,000 sen and 40 verified, 10 remain unverified. A trusted final non-shipment for 10 supports a staged 20,000-sen correction under the demo policy. Explicit replacement authorization selects fulfillment. If all 50 were confirmed dispatched and the signed receipt accounts for 40, open one delivery-investigator requirement for the shipment. Route new carrier evidence through normal source validation. A repeated dispatch confirmation cannot establish receipt or reissue the same request. If decisive proof never arrives, persist the open issue, investigator, unresolved quantity and next action for an interim customer update.

### Price comparison

In `domain/price.py`, select accepted agreement lines effective on the order date for the same customer, order, item, unit, currency, quantity tier and terms. Resolve amendments through explicit supersession. Multiple active conflicting values, an incompatible accepted order or unspecified discounts produce a targeted sales request. For an applicable unique price, compute `eligible_units * (billed_unit_sen - agreed_unit_sen)`. A positive result permits a proposal after checking overlapping credits. Zero supports an explanation. A negative amount requires manual review. Validate any billing completion against the approved amount, line and coverage before inserting one adjustment entry.

### Reconciliation of delivery and price

In `domain/reconciliation.py`, build a preview only after clerk-confirmed issue scopes and validated, compatible facts. Require one invoice line, verified final non-shipment, a unique accepted price on the retained units and no prior overlapping posted or staged remedy. An unapproved standalone preview becomes stale when the linked claim arrives. A pending overlapping remedy or earlier posting requires a clerk-owned review with the existing receipt. Do not silently reverse it. Replacement cases, ambiguous quantity tiers and mixed units also require review.

Use integer sen throughout. For the no-tax demonstration line, let B be billed units, S confirmed unshipped units, P billed unit price, and A accepted unit price. Require all B − S retained units verified, the agreement to cover them and P ≥ A. Calculate shortage_credit = S × P and price_credit = (B − S) × (P − A). Verify that original_line_total − total_credit equals (B − S) × A. Store source versions, line, quantity basis and component reason. With B=50, S=10, P=2400 and A=2000, the components are 24000 and 16000 sen, leaving 80000 sen. Reject an attempted 44000-sen credit. Show the clerk both amounts, quantities, sources and projected balance. Component amounts are read-only.

Approval stages one bundle. Billing completion validates invoice, bundle, external completion ID, both component IDs, quantities, amounts and total against the current authorized snapshot. Post both ledger entries and the invoice revision in one transaction. Invalid or partial acknowledgment leaves all components pending and sends discrepancies to billing. An exact replay returns the same receipt. Changed evidence after staging holds the remedy for reconciliation before posting.
### Payment matching

In `domain/payments.py`, first find posted allocations by verified reference and invoice. Otherwise search scoped available transfers and validate remittance linkage. Compute invoice balance from posted charges minus posted corrections and allocations. Compute available transfer funds from received funds minus posted applications, accounting for reversals. Only a unique, supported full match against a positive balance is eligible. A customer screenshot or an amount match alone is insufficient. On approval re-read the candidate set, balance, currency and available funds under the write lock. Insert a positive allocation and ledger entry with unique originating action keys. Recompute the balance and record the resulting reminder state in the same commit. A posted payment produces an explanation, with any remaining balance shown separately. For a uniquely referenced partial payment and a known pending credit that may change the balance, expose the dependency and monitor the invoice revision. Ask finance for additional evidence only when a fact is missing.

## Data design

| Tables | Key fields and invariants |
|---|---|
| workspace, customer, invoice_line, shipment, source_version | Workspace-bound foreign keys. Immutable source identity/version and raw-row locator. Maintain current-version pointers separately. |
| message, attachment, evidence_link | Unique mailbox/external message ID and content digest. Attachments refer to source versions and have pending, accepted or rejected linkage with reason. |
| complaint, complaint_message, issue, complaint_issue | Each complaint owns its messages, updates and closure. Each confirmed issue has category, account, invoice and scope. A many-to-many link permits one issue to serve repeat complaints. Delivery and price keys use category, invoice line and identified coverage. An invoice-level payment key uses account, currency, invoice and uniquely verified transfer or remittance identity. Enforce uniqueness for confirmed scopes within the workspace. Keep provisional unlinked claims distinct pending explicit linkage. |
| run, finding, requirement | Run revision, lease, status, model metadata, evidence links, missing record, shipment, owner and request status. Keep historical findings immutable. |
| proposal, decision, action_receipt, outbox | Immutable proposal versions and preview digest. Unique accepted execution per proposal version and unique request key per workspace. |
| remedy, remedy_component, remedy_coverage, completion, audit_event | Store one active or completed remedy per covered economic effect across cases. Distinguish shortage quantities from retained price-eligible quantities in an itemized bundle. Reserve its coverage together. Unique completion per remedy and unique ledger origin per component protect replay. Existing overlapping credits enter manual reconciliation. |

Store agreement_version, remittance, transfer, allocation, ledger_entry, reminder_state and complaint_update with workspace-scoped foreign keys. Index dependencies by invoice, transfer, account/currency and agreement scope, including partial or currently unmatched payment claims. Store an invoice business revision, an issue revision and a material facts revision for each complaint. Record the facts revision used in approved customer text. Sending the update or recording closure changes workflow history without itself invalidating the facts snapshot.

Maintain a durable reevaluation queue keyed by issue and target revision. In the same transaction as a material source, credit or allocation change, advance affected revisions, invalidate previews, flag relevant issues for recheck, and enqueue work. Include payment issues that had no eligible transfer on the old balance. On a material change to a closed complaint reopen the affected issue and parent, preserving posted entries and sent messages. Coalesce older queued revisions. Before publishing a new finding the worker verifies the revision. A recheck alone cannot allocate funds or send mail. Recovery drains committed pending work after restart.

## API and state transitions

| Method and path | Input and effect |
|---|---|
| POST /imports | Accept supported synthetic export and adapter context. Return import receipt, accepted row count or validation errors. |
| POST /inbox/events | Accept message ID, thread/request reference, synthetic sender and optional fixture attachments. Resolve the parent complaint or start one, retain the original, then enqueue interpretation or a source check. |
| GET /cases/{id} | Return the parent complaint, linked issues and scopes, owners, open requirements, source links, posted and pending effects, customer updates, revisions and history. |
| POST /cases/{id}/links | Confirm a candidate scope or pending attachment with expected revision. Check for shared investigations before attaching. |
| PUT /cases/{id}/issues | Submit the clerk-confirmed issue list with claim spans, category, scope, expected revision and request key. Link canonical issues or open provisional claims. Preserve previous decisions in history. An attempted removal of a posted or staged issue requires review. Return issue IDs and owners. |
| POST /cases/{id}/reconciliations | Accept issue IDs, line and expected material revision. Validate eligibility, derive both component quantities and amounts, return a versioned proposal or a specific blocker and owner. Approval uses the ordinary decision endpoint. |
| POST /cases/{id}/updates | Prepare interim or final customer text for the current complaint facts. Return a versioned send proposal. A final proposal requires resolved issues, completed remedies and no pending rechecks. Approval uses the ordinary decision endpoint. |
| GET /cases/{id}/sources/{version} | Resolve a permitted evidence link to the exact original row and active/superseded status. |
| POST /cases/{id}/runs | Queue an explicit retry against current evidence. Return the existing active run for the same revision on replay. |
| PATCH /proposals/{id} | Edit permitted wording and preview again. Quantities, source claims, remedy and recipient use validated slots. |
| POST /proposals/{id}/decisions | Approve or reject the exact preview using expected revision, version, digest and idempotency key. |
| POST /cases/{id}/closure | Require expected facts revision, outcome reason, resolved issues, completed remedies, no pending rechecks and a sent final update for the same facts. Record clerk and receipt. |

Issues move through Open, Needs review, Awaiting evidence, Awaiting completion and Resolved. A clerk-accepted sourced explanation, matched completion, or posted allocation resolves the corresponding issue. A credit awaiting billing cannot settle an issue. A pending owner handoff stays open. For each parent complaint, a current sent final update covering all resolved issues and all completed remedies permits Ready to close. Clerk confirmation enters Closed. Interim messaging preserves Open. Deduplicate pending requests by issue, owner, required record and shipment or invoice reference. Offer escalation against the same requirement after inconclusive replies.

## Atomic execution and recovery

Start a SQLite write transaction using BEGIN IMMEDIATE. Resolve the authorized workspace and clerk first. Check the request key and canonical payload hash. Exact replay returns the original receipt. On a new decision load the active proposal and current case revision, recalculate SHA-256 over canonical JSON containing scope, source versions, policy version, recipients, exact text and requested effects, and recompute domain prerequisites. Reject stale approval or conflicting coverage before writing. Commit decision, simulated effect, receipts, new revision and audit together. Rejecting a proposal records the decision without executing its effects. Return 202 for queued work, 200 for a committed decision or exact replay, 409 for stale or conflicting inputs and 422 for invalid data.

A crash before commit rolls back. After commit the request key retrieves the receipt. Expired worker leases become interrupted and can be reclaimed using the latest snapshot. Cap active runs at one per investigation or complaint-intake scope. If newer evidence arrives during a run, queue the newest revision and discard stale publication. Keep operational logs to IDs, timings, token counts, rule outcomes and errors. Store synthetic source bodies only in the scoped evidence store.

## Verification and delivery evidence

| Test layer | Checks and outputs |
|---|---|
| Domain tests with pytest | All five SRS evidence-table rows, duplicates under different filenames, superseded evidence, partial shipment, mixed units, customer challenges, both remedy routes. |
| API and storage tests | Replayed imports and messages, cross-case duplicate remedies, source updates during approval, pending attachment confirmation, crash rollback and closure prerequisites. |
| Browser tests with Playwright | Run successful, ambiguous and inconclusive single-category paths. Through the same UI confirm the three-way split, open sources, reconcile RM240 + RM160, reject a partial acknowledgment, post RM400, verify automatic RM800 rematching, approve allocation and send one final summary. Repeat with sales and warehouse replies reversed. Exercise the transit handoff with no decisive proof, a transfer consumed between preview and approval, and a material challenge after closure. Assert postings, revisions, reminders and customer text. |
| Live evaluation | Freeze separate development and held-out manifests. Log shortlist presence, selected route, matched scopes, expected action and evidence, requests, interventions, outcome, active and waiting time, cost and failures. Use the SRS paired model-value gate and publish results even if the fixed baseline performs better. |
| Competition handoff | Reproducible seed/reset, environment setup with server-side key, fresh-browser access test, English demo, dependency and model disclosures, and a trace from complaint to verified completion. |

**Acceptance boundary.** A successful local simulated action proves that the prototype implemented the workflow. Distributor-specific source reliability, live connectors, policy acceptance, production operating cost and measured organizational benefit require pilot evidence.
