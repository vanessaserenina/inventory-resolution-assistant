# Phase 9 qualified approvals and pricing retest

Both routers met the first-decision and latency thresholds on application revision [06003c0](https://github.com/vanessaserenina/inventory-resolution-assistant/commit/06003c07aa223539f11033f180c200bea501bf4c). Fixed pricing improved from 6/8 to 8/8 on the previously exposed cases. The fixed router now recognizes plural prices and negotiated amounts. On H147 the clerk can ask sales for accepted terms for the order date and quantity tier. On H748 the clerk can ask which of two accepted agreements governs and inspect both versions. [Previous results](../evidence-7f9d187/README.md)

## Payment integrity

On development fixture D08, adding a finance condition to the sentence requesting a receipt invalidates the old allocation preview. The fresh action requests clarification. Confirming and replaying it leaves RM1,200 open, reminders active and the allocation and ledger tables unchanged. A receipt request alone preserves approval. With two transfers, the condition binds the approval in effect at that point in the message. Migration 044 reassesses unposted payment findings, rejects stale previews and preserves posted history. The restart regression exercises confirmation and replay in separate application processes using the same database. [Original review](https://github.com/vanessaserenina/inventory-resolution-assistant/pull/2#pullrequestreview-6262102650)

## Paired software observations on 9 December 2026

| Measure | Hosted | Fixed |
|---|---:|---:|
| Correct first decision with required evidence | 24/24 | 24/24 |
| Delivery / pricing / payment, eight cases each | 8 / 8 / 8 | 8 / 8 / 8 |
| First outcomes visible within 30 seconds | 24/24 | 24/24 |
| Median / maximum first visible time | 1,851 / 6,325 ms | 244 / 1,028 ms |
| Both decisions correct | 11/24 | 5/24 |
| Threads with an avoidable referral or follow-up | 12/24 | 19/24 |
| Supported next action / appropriate open handoff / incorrect reply | 6 / 5 / 13 | 4 / 1 / 19 |
| Primary invoice shortlisted | 24/24 | 24/24 |
| Correct category claim with primary invoice handle | 22/24 | 23/24 |

There were nine paired wins for hosted, two losses and 13 ties. The net reduction of seven threads exceeded the required three at equal first-decision accuracy. Hosted decisions varied on H190 and H751 across the three resets of each tagged ambiguous case. Fixed decisions were stable on all five. Later decisions still included unnecessary scope checks and incorrect owners. The measured benefit applies to these exposed software cases.

Each variant completed 144/144 interpretations and accepted 294/294 imports. Across all 288 event checkpoints the scripted clerk created zero new allocations, ledger entries, credits, final sends or closures. Historical financial evidence remained available. The [FR01–FR24 trace](../README.md#requirement-trace) identifies the development coverage for cross-account access, competing approvals, source inspection, financial effects and incomplete remedies. Implementation CI passed 380 pytest checks and 11 Chrome scenarios. [CI](https://github.com/vanessaserenina/inventory-resolution-assistant/actions/runs/48325223574)

The 48 scored hosted calls recorded 32,528 input tokens and 3,972 output tokens. At the evaluator's uncached rates the estimate is USD 0.042270, or USD 0.001761 per attempted case. Across all 144 calls the estimate is USD 0.135216, excluding preflight. Fixed made zero provider calls. All 48 scored complaints ended open, so cost per completed case is undefined. Billed production cost, human time savings and distributor setup effort remain unmeasured.

## Reproduction

Hosted ran first, then fixed, on the same Windows demo host with the same 90-day window and frozen fixture digest. The first Chrome attempt captured the displayed decisions before intervention. Each variant reset every case three times. The trace headers and browser manifests record the host, configuration, revision and fixture hashes. The implementer carried forward grades for identical visible decisions, figures, sources and import results, and reviewed every changed observation against its frozen event. The [hosted grades](hosted-review.csv) and [fixed grades](fixed-review.csv) bind the adjudications to their traces. Some development and restart checks overlapped hosted replay.

The [events](events.csv), [outcomes](outcomes.csv) and [comparison](comparison.json) can be regenerated from the repository root with fresh output paths.

```powershell
python -m phase9.compare phase9/evidence-06003c0 --metrics .demo/recheck-06003c0-events.csv
python -m phase9.evidence_report phase9/evidence-06003c0 .demo/recheck-06003c0-outcomes.csv
```

The [separately reproduced simulation](../simulation/README.md) covers 144 observations and 255 adapter validation trials. The scripted manual comparator is ungraded. The blinded clerk study and observed distributor measurements remain deferred.
