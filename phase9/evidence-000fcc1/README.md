# Phase 9 retest of payment consent, receiving evidence and final sends

Application revision [000fcc1](https://github.com/vanessaserenina/inventory-resolution-assistant/commit/000fcc1057e9c42336254055daa262cc1f8fb830) addresses three findings from the [review of 9b1ff54](https://github.com/vanessaserenina/inventory-resolution-assistant/pull/2#pullrequestreview-6216155211).

## Development regressions

| Review finding | Verified behavior |
|---|---|
| A customer named a transfer in one sentence and canceled it in the next | A separate D07 complaint now blocks both the outstanding approval and a fresh allocation. The cancellation can refer to “that transfer,” “its allocation” or “it.” The proposed alternative goes to finance, the RM1,200 balance stays due, and reminders stay active. Confirmation from the originating complaint allows a fresh approval that posts once across retries. Controls cover a different transfer, invoice and account. |
| A replacement discrepancy cited a receipt the clerk could not open | D01 now links the exact source version from a same-account import that contradicts the original ten-box receiving event. The affected complaint can open both the nine-box record and the original. An unrelated complaint and another account receive 404 for the conflicting record. |
| An interim-only message history counted as one final send | The exporter counts approved final receipts. Interim-only and observed empty histories yield zero. An approved final alongside an interim and a rejected final yields one. Unobserved history stays blank. |

Migration `016_finding_sources_and_consent` restores links from historical findings to their cited source versions and reassesses confirmed, unposted payment claims. The upgrade tests preserve the archived receiving finding and its complaint revision. The payment test invalidates a previously eligible preview without changing the financial records.

All three original review scenarios passed unchanged. Regenerating the [previous comparison](../evidence-f697d1d/README.md) reproduced its scores, 288 event rows and 48 outcomes. None of those outcomes had a send.

The frontend build, fixture verification and frozen-benchmark diff passed. The local suite passed 149 checks and 11 Chrome scenarios. Its focused rerun included the additional “cancel it” case. [GitHub CI on the committed revision](https://github.com/vanessaserenina/inventory-resolution-assistant/actions/runs/47760765359) passed all 150 pytest checks, including the harness for 11 Chrome scenarios.

## Paired software retest, 7 December 2026

| First-attempt measure | Hosted | Fixed |
|---|---:|---:|
| Correct first decisions | 24/24 | 22/24 |
| Delivery / pricing / payment, each out of eight | 8 / 8 / 8 | 8 / 6 / 8 |
| Both decisions correct | 13/24 | 5/24 |
| Threads with an avoidable referral or follow-up | 9/24 | 19/24 |
| First visible outcome within 30 seconds | 24/24 | 24/24 |
| Median / maximum first visible outcome | 1,426.5 / 2,245 ms | 198 / 1,003 ms |
| Median reply time to a correct decision, credited replies only | 1,541 ms (13) | 116 ms (5) |
| Appropriate open handoff / supported next clerk action / incorrect reply | 6 / 7 / 11 | 1 / 4 / 19 |

Each variant completed 144/144 event interpretations and accepted 294/294 imports over 72 fresh databases. The pair used the original 24 previously exposed threads and a 90-day routing window on Windows 11 build 26300 with Python 3.12.4 and Chrome 158.0.8127.108. Hosted ran first after local tests finished. Preflight used `gpt-5.4-mini-2026-03-17`, `routing/4` and `issues/4`.

Chrome recorded each first-attempt decision before the scripted clerk acted. Identical visible decisions retained their previous rationale. Three changed hosted replies were reviewed against the frozen key. H190 kept both deposits with finance but unnecessarily requested claim confirmation. H391 correctly showed the spent funds and remaining balance. H751 kept the deposit unallocated and omitted the transfer evidence, with no repeat clarification. On the five ambiguous cases repeated three times, only H190 varied under hosted routing. Fixed was stable and missed the 7/8 pricing floor. The paired count of avoidable referrals or follow-ups was 12 wins, two losses and ten ties for hosted. These exposed-case results cannot establish that the software fixes caused changes in model behavior.

The [comparison](comparison.json), [288 event records](events.csv), [48 outcomes](outcomes.csv) and [hosted](hosted-review.csv) and [fixed](fixed-review.csv) grades preserve the results and evidence bindings. The 48 scored hosted calls used 32,528 input and 4,765 output tokens. At the evaluation's uncached rates that is an estimated USD 0.045839 total or USD 0.001910 per attempted thread. Across all 144 hosted calls the estimate is USD 0.136071, excluding preflight. Fixed used no provider calls. All 48 scored attempts ended open with zero final sends or closures, so cost per completed complaint is undefined.

To verify offline, use new output paths from the repository root.

```powershell
python -m phase9.compare phase9/evidence-000fcc1 --metrics .demo/recheck-000fcc1-events.csv
python -m phase9.evidence_report phase9/evidence-000fcc1 .demo/recheck-000fcc1-outcomes.csv
```

## Remaining human evidence

The three facilitator worksheets still have 48 assigned events each and no clerk observations. Conduct the [counterbalanced sessions](../README.md#reproduce-and-review) and record source inspections, edits, retries, fallback and active time separately from simulated wait. No human time savings, demand or production cost can be inferred. Phase 9 remains open.
