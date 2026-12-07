# Phase 9 retest after the integrity fixes

Application revision `1f9842c` addresses the [review of the previous evidence](https://github.com/vanessaserenina/inventory-resolution-assistant/pull/2#pullrequestreview-6215569342). The benchmark remains the original 24 previously exposed threads. Development cases D04 and D07 exercise the two reported failures outside that denominator.

| Measure on first attempts | Hosted | Fixed |
|---|---:|---:|
| Correct first decisions | 24/24 | 22/24 |
| Correct delivery / pricing / payment decisions, out of eight each | 8 / 8 / 8 | 8 / 6 / 8 |
| Both decisions correct | 13/24 | 5/24 |
| Threads with an avoidable referral or follow-up | 9/24 | 19/24 |
| First visible outcome within 30 seconds | 24/24 | 24/24 |
| Median / maximum first visible outcome | 1,503 / 2,587 ms | 186.5 / 248 ms |
| Median reply time to a correct decision, credited replies only | 1,389 ms (13) | 113 ms (5) |
| Appropriate open handoff / supported next clerk action / incorrect reply | 6 / 7 / 11 | 1 / 4 / 19 |

The hosted agent had 12 paired wins, two losses (H190 and H504) and ten ties. All 48 scored software attempts ended open. Fixed missed the pricing floor of 7/8. Three hosted reply decisions changed from the previous run. H516 kept the challenged signature open for verification, H526 offered the sourced explanation and H740 showed the original posted credit and balance. These screens no longer included an unnecessary request to identify the claim. This single retest cannot attribute the difference to the integrity fixes. Hosted decisions varied across the three resets of H633, H748 and H751. Fixed was stable on the five tagged ambiguous cases.

After the full local suite finished, hosted ran first, then fixed, on the same Windows 11 build 26300 demo host with Chrome 158.0.8127.108, Python 3.12.4 and a 90-day routing window. Each variant completed 144/144 interpretations and accepted 294/294 imports over 72 fresh databases. Chrome captured the first attempt before scripted actions. Hosted preflight passed with `gpt-5.4-mini-2026-03-17`, `routing/4` and `issues/4`. One evaluator reviewed changed screens against the frozen steps. Identical visible decisions retained their prior rationale. The scorer validated source versions, figures and artifact digests.

The [comparison](comparison.json), [288 event records](events.csv), [48 thread outcomes](outcomes.csv), [hosted grades](hosted-review.csv) and [fixed grades](fixed-review.csv) preserve denominators, outcomes, interventions and timing. The 48 first-attempt hosted calls used 32,528 input and 4,952 output tokens. The evaluation's uncached rates give USD 0.046680 total or USD 0.001945 per attempted thread. Across 144 calls the estimate is USD 0.139572, excluding preflight. Fixed incurred no provider charges. Zero supported closures makes cost per completed complaint undefined.

For transparency, the superseded `fff9ad5` run was stopped when the local suite found that a rejected receipt with a different identity could prevent a later valid completion. Its partial trace recorded 50 resets and 100 events (68,012 input and 9,173 output tokens). Those observations and costs are excluded from both variants above. The corrected revision passed the original rejected-receipt, compound settlement and fresh-lookup regressions along with the new checks. The local result was 133 pytest tests and 11 Chrome scenarios, and [CI passed](https://github.com/vanessaserenina/inventory-resolution-assistant/actions/runs/47749750012).

### Integrity and reporting checks

- **Payment withdrawal.** A customer in a separate, unlinked complaint withdrew a verified transfer for the same invoice. Intake immediately invalidated the original complaint's approval and routed fresh requests to finance. The RM1,200 balance and active reminders remained unchanged. Only confirmation from the complaint that raised the hold released it. A fresh approval posted once, including when retried. Withdrawal controls covered a different transfer, a different invoice and the same identifiers in a different account.
- **Revised billing completion.** After a single RM400 credit, a revised receipt for RM390 required billing reconciliation. The desk retained the original posting and receipt, blocked final send and closure, and withheld the disputed amount from the interim statement of confirmed credits. A payment proposal based on the uncertain balance also became stale. A matching superseding version permitted a fresh decision without duplicating the posting.
- **Upgrade.** Migration `014_receipt_and_payment_holds` reassesses existing confirmed claims without replaying decisions. Development tests reopened a previously closed disputed complaint, preserved an undisputed closure and held a payment that had been withdrawn before upgrade.
- **Interrupted observations.** A replay can record an API decision before its browser observation or clerk intervention log exists. The outcome export now retains the thread and the failure class. Unobserved intervention totals and decision timings stay blank. The previous evidence package still reproduces its comparison and all 48 outcome rows.

### Human comparison

The three facilitator worksheets still contain zero observations across 144 assignments. No human active time, evidence inspection, editing, retries, fallback or usability results can be inferred from the scripted clerk. The [blinded protocol](../README.md#reproduce-and-review) remains outstanding. Release readiness, production costs, savings and demand remain open.

### Reproduce without provider calls

Use new output paths from the repository root.

```powershell
python -m phase9.compare phase9/evidence-1f9842c --metrics .demo/recheck-1f9842c-events.csv
python -m phase9.evidence_report phase9/evidence-1f9842c .demo/recheck-1f9842c-outcomes.csv
```
