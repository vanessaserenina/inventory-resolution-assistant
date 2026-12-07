# Phase 9 payment cancellation and receipt lookup retest

Application revision [7f9d187](https://github.com/vanessaserenina/inventory-resolution-assistant/commit/7f9d18740ccaa5b893f66800193d9ae1ab941957) fixes both [review findings on 931e759](https://github.com/vanessaserenina/inventory-resolution-assistant/pull/2#pullrequestreview-6216849549). The [preceding report](../evidence-f29a250/README.md) retains its original results.

## Development evidence

| Scenario | Verified result |
|---|---|
| The customer identifies a transfer, says thanks, and cancels “that transfer” in the next message. | The desk rejects the old approval and sends a fresh preview to finance. The RM1,200 remains due, reminders remain active, and no allocation, ledger entry or action receipt is written. A separate thank-you message preserves the same context. Changing the invoice or naming another transfer clears it. |
| An operator requests the original receipt for one of two payments of 60,000 sen on the same transfer. | Each key retrieves its own receipt and original source. After a full reversal the first receipt still shows 60,000 sen originally posted and zero applied now. After a 20,000-sen reversal it shows 40,000 sen still applied. The second receipt still shows 60,000 sen applied. Conflicting receipts, an unknown key and multiple independently named keys require finance clarification. Lookup has no posting effect. |
| An existing database has a cancellation that the previous release missed. | Migration `018_courtesy_payment_consent` refreshes unposted payment findings, invalidates the stale approval and preserves the original financial rows. |

Both original review reproductions passed unchanged, as did the three earlier payment reproductions. The frontend build, fixture verifier and frozen-benchmark diff passed. The software trial used the 24 previously exposed threads, three resets per thread per variant and first-attempt Chrome observations before clerk intervention. Hosted ran before fixed on Windows 11 build 26300, Python 3.12.4, with a 90-day window and the pinned model `gpt-5.4-mini-2026-03-17` using `routing/4` and `issues/4`. These measurements describe the local demo host. A short development diagnostic overlapped part of hosted replay.

## Paired software results, 7 December 2026

| Measure on 24 scored first attempts per variant | Hosted | Fixed |
|---|---:|---:|
| Correct first decisions | 24/24 | 22/24 |
| Correct first decisions in delivery / pricing / payment (out of eight each) | 8 / 8 / 8 | 8 / 6 / 8 |
| Both decisions correct | 14/24 | 5/24 |
| Threads with an avoidable referral or follow-up | 8/24 | 19/24 |
| First outcome visible within 30 seconds | 24/24 | 24/24 |
| First visible outcome, median / maximum | 1,631.5 / 4,791 ms | 196.5 / 261 ms |
| Median reply time to a correct decision, credited replies only | 1,557.5 ms (14) | 108 ms (5) |
| Appropriate open handoff / supported next action / incorrect reply | 7 / 7 / 10 | 1 / 4 / 19 |

Both variants completed 144/144 interpretations and accepted all 294 imports across 72 resets. Chrome 158.0.8127.108 recorded the scored attempts. The hosted variant had 12 paired wins, one loss and 11 ties on avoidable referrals or follow-ups. Two of five tagged ambiguous cases varied across hosted resets (H190 and H751). Fixed was stable but fell below the 7/8 pricing floor.

For each variant, identical scored screens retained the preceding review rationale. Both changed H811 opening screens identified the original 52,500-sen receipt, the amount still applied and the zero balance, with the required evidence. On the changed hosted replies, H145 still asked for unnecessary scope confirmation and H190 correctly retained both deposits with finance. These previously exposed cases cannot establish that the payment changes caused a difference in model behavior.

The 48 scored hosted calls used 32,528 input and 4,857 output tokens. At the report's uncached rates this is an estimated USD 0.046253 total, or USD 0.001927 per attempted thread. All 144 hosted calls used an estimated USD 0.136742, excluding preflight. Fixed made no provider calls. All 48 scored attempts ended open with zero final sends or closures, leaving no cost-per-completed-case denominator.

**Subsequent request-key refinement.** A development test with different receipts under `Allocation-A` and `allocation-a` exposed a false ambiguity. [Revision 5f3de02](https://github.com/vanessaserenina/inventory-resolution-assistant/commit/5f3de0206deda906e18c86217508b141cf615c31) distinguishes case and punctuation, selects a longer key intact and asks finance about an unknown key. That change followed the paired run. A comparison of old and new key selection on all 48 released benchmark prefixes found identical results. Only the H811 opening message named an imported request key. No later model or latency measurement is claimed for the refinement.

## Reproduction and open evidence

The final local suite passed 166 pytest checks, including the harness for 11 Chrome scenarios. The [implementation CI](https://github.com/vanessaserenina/inventory-resolution-assistant/actions/runs/47768185003) passed on the paired revision. Both the previous and new comparison, 288 events and 48 outcomes per pair reproduced offline.

The [comparison](comparison.json), [event export](events.csv), [outcome export](outcomes.csv), [hosted grades](hosted-review.csv) and [fixed grades](fixed-review.csv) bind the observations to the recorded software version. From the repository root, use fresh output paths.

```powershell
python -m phase9.compare phase9/evidence-7f9d187 --metrics .demo/recheck-7f9d187-events.csv
python -m phase9.evidence_report phase9/evidence-7f9d187 .demo/recheck-7f9d187-outcomes.csv
```

The counterbalanced clerk worksheets still have 0/144 observed events. The 17-adapter worksheet has no distributor setup observations. Human handling time, distributor field gaps, savings and production costs remain unmeasured. Phase 9 remains open.
