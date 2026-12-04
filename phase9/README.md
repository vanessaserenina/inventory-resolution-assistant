# Phase 9 evaluation

## Fixed-router result, 4 December 2026

The fixed router met the first-decision criterion on **2/24** complaints. Both were pricing cases. On H453 it requested accepted terms effective on the order date from sales. On H526 it used the matching agreement to explain the billed price. H380 and H858 produced the right credit amount but assigned billing as the owner at a point where the key requires the AR clerk to propose the adjustment.

| Frozen measure | Fixed result | Gate |
|---|---:|---:|
| Delivery / pricing / payment first decisions | 0/8 · 2/8 · 0/8 | ≥7/8 each |
| Correct action, owner, sources and applicable figures | 2/24 | ≥22/24 |
| Both event decisions correct | 0/24 | Report separately |
| Primary invoice in shortlist | 24/24 | Diagnostic |
| Correct category and primary invoice handle among those shortlisted | 13/24 | Diagnostic, ambiguity assessed separately by the key |
| Threads with an avoidable referral or follow-up | 14/24 | Paired comparator required |
| First visible route within 30 seconds, counting technical failures as misses | 21/24 | ≥22/24 |
| Ambiguous threads with a changed decision across three resets | 0/5 | Report instability |

All 24 rendered a route in Chrome in 131–974 ms. Three lost latency credit because an event-1 input failed ingestion. H391 supplied an allocation preview, H811 supplied an allocation receipt, and H877 supplied a finance search. Each adapter returned HTTP 422. Import times, rejection details and source versions are in the raw traces. No adapter mapping or synthetic receipt was substituted. The score command reports the median local import time by adapter. Distributor-side setup labor and missing production fields have no measurements.

The API run used three fresh resets for every thread, covering 72 attempts and 144 event observations. First attempts supply the 24-case denominator. Source rows were supplied in the prescribed order through the import endpoint. The ordinary intake, worker and case endpoints supplied the decisions. Each second message arrived after the first decision had been captured. No clerk split, proposal approval, simulated send or posting was forced. The observed sequences therefore yielded zero demonstrated end-to-end completions. Errors in the first or second decision preclude whole-sequence credit. The run did not test every possible assisted trajectory. The development suite separately exercises the clerk-mediated posting paths.

The fixed router used zero model tokens and incurred zero provider charges per attempt. Cost per completed complaint has no denominator. Active handling time, subsequent reply-to-supported-finding time when the route did not produce a supported finding, distributor demand, production costs and savings remain unmeasured. The API timings cover intake to case response. The separate Chrome sample covers intake submission to visible routing result with a warm server and freshly launched browser. It excludes preloading exports and launching Chrome. This is a local Windows demo-host measurement.

## Reproduce and review

From the repository root, install the dependencies in requirements.txt and the frontend lockfile. Build the interface and install Playwright Chrome. Use Python 3.12. The first JSONL record in fixed-initial.jsonl identifies the application revision, runner digest, input digest, host and package versions. The date field is the simulated message date. The runner digest identifies the original Windows script bytes before repository line-ending normalization. The routing window is 90 days. New output paths must be unused to protect the initial run.

```powershell
python -B phase0/verify.py
npm.cmd --prefix frontend run build
python -m phase9.run development fixed dev-check.jsonl
python -m phase9.run benchmark fixed repeat-fixed.jsonl
python -m phase9.latency fixed repeat-browser.jsonl
python -m phase9.score phase9/fixed-initial.jsonl phase9/fixed-review.csv --browser phase9/fixed-browser.jsonl
```

Compare each visible decision with its own frozen step, including permitted alternatives, required evidence, owner and figures. The reviewed CSV records first and second adjudications. An avoidable flag means a generic referral where a targeted supported action was available, an unnecessary scope or evidence request, or a repeated request. A poorly explained required referral may fail correctness without being avoidable. No independent adjudicator has reviewed the key or the grades. Future results require their own reviewed CSV. A follow-up after tuning on these results is a retest on exposed cases.

The hosted run uses the same commands with the openai variant and a server-side OPENAI_API_KEY. The runner first checks a synthetic message. The model is gpt-5.4-mini-2026-03-17, prompt routing/1, schema issues/1, low reasoning effort and a 900-token output cap. Publish paired wins where only fixed incurred an avoidable action, losses where only hosted did, and ties. Model benefit requires at least three net wins plus the correctness and integrity gates.

For a manual session, the evaluator releases one prefix at a time with phase0/replay.py. Give the participant the visible message, source rows and blank checklist only. Record the participant code, order, thread, event, selected invoice, owner, action, sources and amounts before releasing the reply. Log inspected rows, searches, edits, retries, requests, external waiting time and active seconds separately. Rotate method order and use equivalent unseen cases across clerks. Preserve all attempts. Zero clerk participants and zero manual attempts were available for this handoff.

## Requirement trace

All named checks below passed in the local regression run on 4 December. Pytest reported 59 passes with 62 Alembic configuration warnings. Its browser harness ran ten Chrome scenarios. An earlier baseline ran the original eight. The integration and integrity checks use development fixtures outside the held-out denominator. They observed no critical failure in the asserted paths. They do not establish held-out correctness or human usability.

| Requirement | Phase and verifying test |
|---|---|
| FR01 independent sources, invalid import rollback | 2 · test_phase2_exit_and_source_history |
| FR02 replay and shared investigation | 2–3 · test_compound_correction_scope_sharing_and_replay |
| FR03 ambiguous same-account scope | 2–3 · test_ambiguous_link_and_clerk_scope and desk.spec.ts two-order selection |
| FR04 distinct signed quantities | 4 · test_duplicate_later_receipt_history_and_challenge |
| FR05 missing proof and responsible owner | 4 · test_inconclusive_transit_handoff |
| FR06 structured reply, version and provenance | 2–4 · test_phase2_exit_and_source_history and test_quarantined_active_version_blocks_until_verified_supersession |
| FR07 delivery remedy policy | 4 · test_credit_atomic_approval_completion_and_replay and test_replacement_requires_approved_identity_and_signed_units |
| FR08 versioned, exact approval | 4, 8 · test_credit_atomic_approval_completion_and_replay and test_compound_communication |
| FR09 matching completion | 4, 5 · test_replacement_requires_approved_identity_and_signed_units and test_sales_reply_through_posted_credit |
| FR10 closure and material challenge | 8 · test_shared_investigation_has_separate_parent_sends and test_signature_dispute_only_reopens_affected_deliveries |
| FR11 historical source and finding | 2, 4 · test_phase2_exit_and_source_history and desk.spec.ts signed-receipt history |
| FR12 lease, restart, rollback and replay | 3, 4, 6 · test_lease_timeout_and_new_evidence, test_abort_then_replay_from_a_fresh_process and test_version_rejection_and_receipt_failure_roll_back |
| FR13 trace and manual fallback | 3 · test_responses_sdk_contract_and_invalid_output and test_lease_timeout_and_new_evidence |
| FR14 routing and correction | 3 · test_shortlist_and_reply and desk.spec.ts compound split |
| FR15 pricing rules and integer adjustments | 5 · test_price_decision_table and test_conflicting_versions_and_explicit_amendment |
| FR16 payment eligibility and ambiguity | 6 · test_partial_and_pending_credit, test_unreferenced_and_other_account and ambiguity.spec.ts |
| FR17 one allocation under concurrency and replay | 6 · test_racing_two_cases and test_full_match_replay_and_restart |
| FR18 follow-up and completion | 5–8 · test_sales_reply_through_posted_credit and test_compound_communication |
| FR19 auditable compound split | 3 · test_compound_correction_scope_sharing_and_replay |
| FR20 itemized correction, both reply orders | 7 · test_compound_reply_orders_and_restart and test_changed_evidence_holds_both_components |
| FR21 recheck and stale transfer after credit | 7 · test_shared_reservation_and_disappearing_funds and payments.spec.ts |
| FR22 unresolved transit handoff | 4, 8 · test_inconclusive_transit_handoff and test_transit_interim_cannot_close |
| FR23 final update and reopening after send | 8 · test_compound_communication and payments.spec.ts compound close/reopen |
| FR24 shared versus separate payment claims | 3 · test_compound_correction_scope_sharing_and_replay |
