# Phase 9 retest of payment withdrawals across source changes and replies

Application revision [f29a250](https://github.com/vanessaserenina/inventory-resolution-assistant/commit/f29a250a29127e93b68e2aa85d0c41724b2ce586) addresses the [three findings on 43729d4](https://github.com/vanessaserenina/inventory-resolution-assistant/pull/2#pullrequestreview-6216520742). The original reproductions failed on that revision and passed on the fix. One of the original failures posted RM1,200 in a disposable database.

## What changed

| Development case | Result |
|---|---|
| Finance changes the bank reference after the customer withdraws a transfer | The desk reconstructs the reference from versioned finance records available when the message arrived and follows the stable transfer ID on that invoice. The original complaint and a newly started API both request finance review. The retired reference and confirmation from another complaint cannot release the hold. The RM1,200 remains due with reminders active. A current reference confirmed on the originating complaint permits a fresh approval that posts once across retries. |
| A customer names the invoice and transfer, then cancels “that transfer” on the next message | The cancellation takes effect on intake, including when the bank reference changed between messages. A stale approval is rejected, and a fresh preview requests clarification. A pronoun on a different complaint or after a change of invoice cannot borrow that reference. Naming a replacement does not authorize posting it. |
| A customer explicitly confirms the bank reference and says “please do not cancel it” | The transfer stays eligible. A genuine hold later in the same message still takes effect. Saying “do not cancel it” alone cannot lift an existing hold. |

Migration `017_payment_consent_history` reassesses confirmed, unposted payment issues from stored correspondence and source provenance. The upgrade regression checks the stale approval and unchanged allocations, ledger, balances, reminders and action receipts. Additional tests cover bank-label reuse on a different invoice and a withdrawal that predates the finance imports. [Implementation CI](https://github.com/vanessaserenina/inventory-resolution-assistant/actions/runs/47764663585) passed.

The frontend build and fixture verifier passed, and the frozen benchmark has no changes against main. An initial full local run rejected a browser trace when the Git revision changed mid-run. With the revision held fixed, the complete local suite passed all 157 pytest checks, including the harness for 11 Chrome scenarios. The new and archived comparison summaries, event CSVs and outcome CSVs reproduced offline.

## Paired software results, 7 December 2026

| Measure on 24 scored first attempts per variant | Hosted | Fixed |
|---|---:|---:|
| Correct first decision | 24/24 | 22/24 |
| Delivery / pricing / payment, out of eight each | 8 / 8 / 8 | 8 / 6 / 8 |
| Both decisions correct | 13/24 | 5/24 |
| Threads with an avoidable referral or follow-up | 9/24 | 19/24 |
| First outcome visible within 30 seconds | 24/24 | 24/24 |
| First visible outcome, median / maximum | 1,605 / 2,252 ms | 226 / 1,011 ms |
| Median reply time to a correct decision, credited replies only | 1,616 ms (13) | 121 ms (5) |
| Appropriate open handoff / supported next action / incorrect reply | 6 / 7 / 11 | 1 / 4 / 19 |

Each variant ran all 24 previously exposed threads from three independent resets, completed 144/144 interpretations and accepted 294/294 imports. Hosted ran before fixed on Windows 11 build 26300 with Python 3.12.4 and Chrome 158.0.8127.108. Both used the same 90-day window and evidence rules. Hosted used `gpt-5.4-mini-2026-03-17`, `routing/4` and `issues/4`. The scored first attempt captured each result in Chrome before clerk intervention. All 96 scored event observations matched their respective [previous observations](../evidence-000fcc1/README.md) on displayed text, figures, sources, failure status and import acceptance. Their prior grading rationales were retained and bound to the new traces. Local diagnostic checks briefly overlapped hosted replay. The times describe this host and run.

Hosted had 12 paired wins, two losses and ten ties on avoidable referrals or follow-ups. Hosted routing varied across repeats on three of five tagged ambiguous cases (H190, H748 and H751). Fixed was stable and missed the 7/8 pricing threshold. The [comparison and per-adapter import measurements](comparison.json), [288 events](events.csv), [48 outcomes](outcomes.csv), [hosted grades](hosted-review.csv) and [fixed grades](fixed-review.csv) preserve the denominators.

The 48 scored hosted calls used 32,528 input and 5,288 output tokens. The evaluation's uncached rates give USD 0.048192 total, or USD 0.002008 per attempted thread. All 144 hosted calls together are estimated at USD 0.139437, excluding preflight. Fixed made no provider calls. All 48 scored attempts ended open with zero final sends and closures, so cost per completed complaint is undefined.

Reproduce both reports from the repository root with fresh output paths.

```powershell
python -m phase9.compare phase9/evidence-f29a250 --metrics .demo/recheck-f29a250-events.csv
python -m phase9.evidence_report phase9/evidence-f29a250 .demo/recheck-f29a250-outcomes.csv
```

## Open evidence

The three counterbalanced worksheets each contain 48 assigned events and zero observations. The [clerk protocol](../README.md#manual-comparator) separates active handling from simulated wait. The [adapter setup worksheet](../adapter-setup-template.csv) covers all 17 registered adapters. No distributor setup sessions or field-gap observations were available. Human benefit, distributor onboarding effort, demand and production costs remain unmeasured. Phase 9 remains open.
