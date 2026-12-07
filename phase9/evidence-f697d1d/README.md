# Phase 9 payment cancellation and receiving retest

Application revision [f697d1d](https://github.com/vanessaserenina/inventory-resolution-assistant/commit/f697d1d79b188320bcfea099190876691a29a278) addresses two integrity failures from the [previous PR review](https://github.com/vanessaserenina/inventory-resolution-assistant/pull/2#pullrequestreview-6215891934). Development fixtures D07 and D01 reproduce the failures independently of the frozen benchmark.

## Integrity checks

- **Payment.** When a separate complaint cancels an identified transfer and proposes another, intake immediately invalidates the original allocation preview. Both orders of the instructions direct the clerk to finance. In D07 the RM1,200 balance and active reminders stayed unchanged. Naming the verified transfer as the proposed alternative to a different canceled transfer left its original claim eligible. A confirmation from the wrong complaint could not lift the hold. Verified confirmation from the originating complaint permitted a fresh approval, which posted once across retries.
- **Receiving.** A newer signed receipt for nine of ten approved replacement boxes reopened D01 and assigned it to receiving. An unsigned receipt, changed slip, changed receiving event or contradictory copy of the same event also blocked confirmation. Interim text withheld the unsupported ten-box claim. Final send and closure remained blocked. A matching superseding receipt permitted a fresh final update citing its version. The database retained one original completion and no financial credit.
- **Upgrade.** Migration `015_recheck_transfer_receiving` reassesses confirmed unposted payment claims and completed replacements. Tests preserved prior customer sends and the original receipt, reopened the disputed closure and left an undisputed closure intact.

The frontend build, fixture verifier and frozen-benchmark diff passed. The local suite passed 144 pytest tests, including the harness that ran 11 Chrome scenarios. [CI passed for the implementation](https://github.com/vanessaserenina/inventory-resolution-assistant/actions/runs/47755544581). The suite also covers transaction rollback, idempotency, scoped access, stale approvals and the [FR01–FR24 trace](../README.md#requirement-trace).

## Paired software results, 7 December 2026

| First-attempt measure | Hosted | Fixed |
|---|---:|---:|
| Correct first decisions | 24/24 | 22/24 |
| Delivery / pricing / payment, each out of eight | 8 / 8 / 8 | 8 / 6 / 8 |
| Both decisions correct | 13/24 | 5/24 |
| Threads with an avoidable referral or follow-up | 10/24 | 19/24 |
| First visible outcome within 30 seconds | 24/24 | 24/24 |
| Median / maximum time to first visible outcome | 1,582 / 2,215 ms | 189 / 1,052 ms |
| Median reply time to a correct decision, credited replies only | 1,495 ms (13) | 113 ms (5) |
| Appropriate open handoff / supported next clerk action / incorrect reply | 6 / 7 / 11 | 1 / 4 / 19 |

Hosted had ten paired wins, one loss (H504) and 13 ties on avoidable referrals or follow-ups. Hosted varied across the three resets of H748 and H751. Fixed was stable across the five tagged ambiguous cases and missed the 7/8 pricing floor. All 48 scored software attempts ended open.

Both variants used the original 24 previously exposed threads, 72 independent database resets each, a 90-day routing window, Windows 11 build 26300, Python 3.12.4 and Chrome 158.0.8127.108. Hosted ran first after the local regression suite finished, followed by fixed. Each completed 144/144 event interpretations and accepted 294/294 imports. The hosted preflight used `gpt-5.4-mini-2026-03-17`, `routing/4` and `issues/4`. Chrome recorded the first attempt before scripted clerk action. Identical screens retained their previous rationale. Three changed hosted reply screens were checked against the frozen key. H190 retained both transfers for finance, H391 redundantly requested claim identification, and H751 omitted the deposit source and also requested clarification. These exposed-case observations cannot establish that the two fixes caused a performance change.

The [paired comparison](comparison.json), [288 event records](events.csv), [48 outcomes](outcomes.csv) and [hosted](hosted-review.csv) and [fixed](fixed-review.csv) grades bind the results to the API and browser artifacts. The 48 first-attempt hosted calls used 32,528 input and 4,929 output tokens. At the evaluation's uncached rates the estimated cost is USD 0.046577 total or USD 0.001941 per attempted thread. Across all 144 calls the estimate is USD 0.136863, excluding preflight. Fixed incurred no provider charges. With zero closures, cost per completed complaint is undefined.

## Human comparison

Each of the three facilitator worksheets has 48 assigned events and zero observations, for 0/144 overall. The remaining step is to run the [counterbalanced clerk sessions](../README.md#reproduce-and-review) and record actual decisions, source inspections, edits, retries, fallback and active time separately from simulated waiting. Human handling time, savings, demand and production cost remain unmeasured. Phase 9 stays open.

## Reproduce the software results without a provider call

Use new output paths from the repository root.

```powershell
python -m phase9.compare phase9/evidence-f697d1d --metrics .demo/recheck-f697d1d-events.csv
python -m phase9.evidence_report phase9/evidence-f697d1d .demo/recheck-f697d1d-outcomes.csv
```
