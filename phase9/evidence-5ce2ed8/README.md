# Phase 9 paired evaluation, 7 December 2026

**The hosted agent met the first-decision accuracy and latency targets. Phase 9 remains open.** Two development integrity cases failed and no blinded clerk observations are available. This is a retest on previously exposed cases. The original frozen inputs, key and scores are unchanged.

| First attempt on each of 24 threads | Hosted | Fixed |
|---|---:|---:|
| Correct delivery / pricing / payment decisions, out of eight each | 8 / 8 / 8 | 8 / 6 / 8 |
| Correct first action with owner, source versions and applicable figures | 24 | 22 |
| Both decisions correct | 10 | 5 |
| Primary invoice in shortlist | 24 | 24 |
| Correct category and primary invoice handle in routing claims given inclusion | 22/24 | 21/24 |
| Threads with an avoidable referral or follow-up | 12 | 19 |
| First outcome within 30 seconds | 24 | 24 |
| Median / maximum time to first visible outcome | 1,474 / 2,295 ms | 311.5 / 1,599 ms |
| Median reply to visible outcome, all 24 | 1,477 ms | 120 ms |
| Median reply to correct visible decision, credited replies only | 1,498 ms (10) | 118 ms (5) |
| Appropriate open handoff / supported next clerk action / incorrect reply | 6 / 4 / 14 | 1 / 4 / 19 |
| Supported complaint closures / final sends | 0 / 0 | 0 / 0 |

Hosted won on ten threads, lost on three (H190, H504 and H516), and tied on eleven. The seven net wins exceed the minimum of three. The zero-critical-failure gate still fails, so **model benefit is unproven**. Fixed missed the pricing floor of 7/8. Whole-sequence credit requires both graded decisions. All scored complaints remained open. A valid open handoff can be the correct outcome. A historical credit or allocation appearing on screen is not a newly completed complaint.

The [hosted](hosted-review.csv) and [fixed](fixed-review.csv) grades explain each decision. In H190, finance correctly retained both deposits, but the hosted reply also asked the clerk to reconfirm the invoice or claim. In H740 the hosted reply showed the prior credit and remaining balance but also asked the clerk to identify the claim again. Neither reply earned credit. H380, H540 and H858 still missed the billing handoff after a staged credit. The three complete resets varied on two of five tagged ambiguous hosted cases. H748 switched from checking the reply to referring it to the clerk. H751 selected different evidence spans. All five fixed cases were stable.

### What was measured

The hosted variant ran first, then the fixed variant. Each used 72 fresh databases, 144 event interpretations and 294 source imports. All interpretations completed and all imports succeeded. Chrome captured both scored events on the actual first attempt before the scripted clerk acted. The 90-day window, application, inputs, permissions, screens and runner were identical. The hosted synthetic preflight passed. Windows 11 build 26300, Chrome 158.0.8127.108 and Python 3.12.4 were used. The model was `gpt-5.4-mini-2026-03-17`, prompt `routing/4`, schema `issues/4`. The trace date of 3 December is the simulated message date. A local test command overlapped part of the benchmark collection, so small timing differences should be interpreted cautiously.

- [Run comparison and per-adapter import counts and median times](comparison.json), [hosted trace](hosted-initial.jsonl), [fixed trace](fixed-initial.jsonl), and [hosted](hosted-browser.jsonl.manifest.json) and [fixed](fixed-browser.jsonl.manifest.json) browser manifests identify the tested revision and artifact digests.
- [288 event records](events.csv) include all resets, scopes, actions, owners, sources, interventions, technical outcomes and usage. [48 first-attempt thread results](outcomes.csv) distinguish correct open handoffs from errors, and give event-relative time to a correct visible decision. A blank time means no correct decision was observed for that event. The 60 scripted HTTP operations and one wait decision per variant measure the replay intervention count. Human inspection, editing and waiting time remain unknown.
- The scorer checks the current trace, browser binding, required visible sources and figures. One evaluator compared the actual screens with the frozen steps and published grades. Previous rationale was retained for identical observations. Changed observations received a fresh decision. No independent adjudicator has reviewed this run.
- The 48 first-attempt hosted calls recorded 32,528 input and 4,778 output tokens. The evaluation's uncached rate assumptions give USD 0.045897 total or USD 0.001912 per attempted thread. Across all 144 hosted calls the estimate was USD 0.139500, excluding preflight. Fixed used zero provider tokens. There were zero supported closures, so cost per completed complaint is undefined. Invoiced charges, production setup time, missing distributor fields, demand and savings were not measured.
- The frozen set has only single-category threads. Compound splitting, settlement, reopening, rollback and concurrent effects are covered separately by development and browser regressions. See the [requirement trace](../README.md#requirement-trace) and [CI on the evaluated application](https://github.com/vanessaserenina/inventory-resolution-assistant/actions/runs/47739662243).

### Open release evidence

The [clerk-facing integrity review](https://github.com/vanessaserenina/inventory-resolution-assistant/pull/2#pullrequestreview-6215176157) reproduced a withdrawal in one complaint that still allowed a fresh RM1,200 allocation on another, and a revised RM390 billing receipt that still allowed a final RM400 claim and closure. Capture a passing ledger, reminder, final-message and closure check on the corrected application before claiming zero critical failures.

Three facilitator worksheets were checked against rotations 0, 1 and 2. Each has 24 threads, two events per thread and 16 event assignments per condition. All 144 assignments are blank. There are zero observed participants, manual attempts or human timings. To complete this evidence, use the [existing blinded clerk protocol](../README.md#reproduce-and-review) with three eligible clerks. Keep keys, this report and other clerks' results out of view. Release each prefix only after the previous decision is recorded. Record inspected source versions, owner, action, figures, disposition, edits, retries, fallback and follow-ups. Time active work, simulated external waiting and administration separately. Retain incomplete sessions as partial observations.

### Reproduce the summaries

From the repository root use new paths for both generated CSVs. Reading the captured evidence requires no API key or new model calls.

```powershell
python -m phase9.compare phase9/evidence-5ce2ed8 --metrics .demo/reviewed-events.csv
python -m phase9.evidence_report phase9/evidence-5ce2ed8 .demo/reviewed-outcomes.csv
```

To collect another evaluation, check out the intended application revision, verify fixtures, build the frontend and run the following two commands sequentially with a new output directory. The hosted command requires the configured server-side key. A fresh hosted replay can produce different results and requires its own grades.

```powershell
python -m phase9.run benchmark openai $newDir/hosted-initial.jsonl --browser $newDir/hosted-browser.jsonl
python -m phase9.run benchmark fixed $newDir/fixed-initial.jsonl --browser $newDir/fixed-browser.jsonl
```
