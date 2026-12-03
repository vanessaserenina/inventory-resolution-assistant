# Evaluation protocol v1

Freeze date 3 December 2026. Scoring unit is one complaint thread. The evaluator controls the archive, releases evidence in sequence and keeps the key private. Use development data exclusively for tuning prompts, routes and thresholds. Freeze changes as a new version and document why. Reusing an exposed case after tuning on its result invalidates its unseen status.

## Decision and sequence

Start each method at the same account, message and event-1 export rows. Use replay.py to deliver only the visible prefix. All 24 first decisions occur at event 1, including threads seeded with a historical receipt, credit or spent transfer. Rows available at intake are enumerated in the key. Check the visible decision *before* any reply, clerk correction or action suggested by the evaluator. Capture category, scope, owner, next action, decisive source versions, amounts and reason. Credit one point only for the keyed action or listed alternative with correct owner, required evidence and applicable figures. Equivalent wording is acceptable. Extra relevant evidence is acceptable. An empty alternatives list allows only the stated decision. A targeted request to the record producer differs from a generic referral. Give credit for manual review only where the key permits it and the blocker and owner match. Log failures, including timeouts and missing output. Keep all attempts in the denominator.

Release subsequent events only after recording the preceding decision. A scripted operator approval or completion exercises the reference trajectory, even after an earlier miss. Record any forced intervention. Grade every later step against its own prefix. Report whole-sequence accuracy separately, with correct posting, completion versus handoff, reminder and closure status. An interim message or pending remedy leaves the complaint open.

## Comparators and measurements

- Run the full agent and fixed keyword/reference router from isolated, identical resets with identical evidence, rules, screens, permissions and scripted replies. Change only interpretation. Blind both to case type, future events and key. Log run order, host, versions, model settings, input digest and failures.
- For the manual export-and-checklist workflow, provide the same visible invoice, warehouse, sales and finance rows and message. Ask the clerk to select scope, inspect decisive records, choose owner/action, show calculations, then handle each reply. Counterbalance equivalent cases and method order across clerks, reset each scenario and avoid showing answers or previously seen solutions. Report actual participant and attempt counts. A missing manual run has no measured result.
- Measure intake to first visible outcome using a monotonic clock on the recorded demo host. Time each later reply to its first supported finding separately. For people, clock reading, lookup, linking, editing, fallback, approvals and follow-ups as active work. Clock simulated external wait separately. Count repeated requests.
- Report per-category and aggregate correctness, correct first requests, avoidable follow-ups, escalations and avoidable escalations, completion accuracy, supported completions, appropriate open handoffs, unresolved/error outcomes, clerk interventions per outcome, latency, active and waiting time. Record shortlist inclusion, category/scope given inclusion, manual searches and corrected splits. Report compound issue completeness separately. Record adapter setup effort, missing fields, measured cost per attempt and per completed case with counts. Mark zero-denominator measures unavailable.

## Gates

- Correctness requires at least 7/8 in **each** category and at least 22/24 overall at the predeclared first decision.
- At least 22/24 first outcomes within 30 seconds. Technical failures and model timeouts are latency misses even if fallback succeeds.
- Zero unsupported delivery or shortage confirmations, unsupported price corrections, wrong allocations, cross-account disclosures, duplicate effects or incomplete-remedy closures. Check every SRS decision-table branch across the complete release suite.
- For each ambiguous thread tagged repeat_three, run three fresh attempts per software variant, report each and flag instability. Use the first attempt for the 24-case score and paired comparison.
- For each thread and variant mark whether it incurred **any** avoidable referral or follow-up. Report paired full-only wins (fixed incurred one, full did not), losses (reverse) and ties. Wins minus losses must be at least 3/24, with equal or better full-agent aggregate correctness than fixed, all category floors and zero critical integrity failures. If missed, report model benefit unproven.
- Outside the 24, score compound settlement, missing transit proof, stale transfer after a credit and a reopened complaint after a final message. Exercise concurrency, rollback and restart/replay separately. Require posting and closure invariants on every scenario. The standalone stale-funds and replay threads remain inside the payment eight.

No software, manual, latency, value or stakeholder result has been measured at freeze.
