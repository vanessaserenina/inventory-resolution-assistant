# Phase 9 evaluation

Start with the [results cited in the project overview](evidence-06003c0/README.md) or [try Fern](https://p01--fern-invoice-desk--gjxql9d9vc4s.code.run/). These reports cover earlier revisions and previously exposed synthetic cases.

## Evidence guide

| Question | Where to look |
| --- | --- |
| How were the decisions scored? | [Scoring protocol](../phase0/benchmark/v1/scoring.md) and [reproduction steps](#reproduce-and-review) |
| What changed in earlier runs? | [Payment cancellation and receipt lookup](evidence-7f9d187/README.md), [receiving](evidence-f697d1d/README.md) and [withdrawals](evidence-f29a250/README.md) |
| What preceded those runs? | [Consent and final sends](evidence-000fcc1/README.md), [integrity checks](evidence-1f9842c/README.md) and the [7 December comparison](evidence-5ce2ed8/README.md) |
| What was simulated? | [Adapter validation and manual comparison](simulation/README.md) |

Each `evidence-*` directory identifies the tested code revision. The CSV and JSONL files preserve the underlying decisions and timings. The manifests identify the files used for each run.

## Phase 9 acceptance

The 8 December decision accepts simulation for the manual comparison and adapter measurements. The blinded clerk study and observed distributor setups are deferred field validation. The dated reports below preserve earlier decisions and measurements. See the [simulation report](simulation/README.md).

## Current paired evaluation

The [qualified approval and pricing retest](evidence-06003c0/README.md) covers application revision `06003c0`. Both routers scored 24/24 first decisions, including 8/8 pricing, and 24/24 within 30 seconds. Hosted had seven fewer threads with an avoidable referral or follow-up. The [preceding report](evidence-7f9d187/README.md) records the earlier fixed pricing result of 6/8.

## Measuring adapter setup with a distributor

The [blank adapter worksheet](adapter-setup-template.csv) lists the expected columns for all 17 registered adapters. For each distributor export tested, make a private copy and use an anonymous source code. Time active work from opening the export through mapping, validation and any retries. Record time spent waiting for a corrected file separately. List missing column names and required fields without usable values. Record the validation outcome, including a failed or incomplete attempt. Include field names only and keep invoice values, bank references, credentials and raw exports out of the worksheet.

Enter zero seconds or “none” only after observing it. Leave unobserved cells blank. The expected columns include optional fields, such as the dispatch final flag. Record which fields actually blocked validation. Report the number of observed setups alongside the per-adapter results. The automated benchmark records import response times. Distributor setup effort and production field gaps are still unmeasured.

## Payment withdrawals and overlapping credits

A customer can withdraw payment confirmation without repeating the bank reference. A conflicting reference on the same claim also requires finance verification. The hold covers linked complaints and keeps the balance and reminders unchanged until the originating customer confirms the verified transfer and the clerk approves a new preview. A separate payment or another invoice can still be handled independently.

If billing has posted a credit and another remedy covers the same disputed units, the desk retains the posted receipt and routes the overlap to billing. The clerk cannot accept the existing credit as a complete resolution, send a final update, or close the complaint while the overlap remains. A corrected source that places the second approval on another line allows a fresh review. Migration `013_review_holds` reassesses stored findings and reopens affected complaints without replaying any financial or communication action.

The D07 payment and D04 pricing regressions exercise these paths on development records. Five new regression cases failed before the fix. At `d3bb862`, 125 pytest checks and 11 Playwright scenarios passed, as did the [GitHub regression workflow](https://github.com/vanessaserenina/inventory-resolution-assistant/actions/runs/47738819424). The fixed router completed 144 events over 72 resets and accepted all 294 imports. All 24 first browser outcomes appeared within 1,088 ms on the recorded host. The 48 first-attempt observations matched the archived fixed reply retest on displayed text, figures, sources, failure status and rejected imports.

Supplemental live hosted checks used D07 and D04 development data. The clerk's findings held the RM1,200 payment in finance and the overlapping RM400 credit in billing. The first diagnostic stopped on a failed opening observation. In each of two subsequent three-scenario runs, the alternate-reference and overlapping-credit scenarios passed end to end. The withdrawal scenario missed its opening routing deadline in one run. With the benchmark preflight it opened successfully, but the model's reply failed category-split validation. The underlying hold still prevented posting in both runs. These technical failures remain part of the result. No new full hosted benchmark or human handling-time result is claimed. The counterbalanced clerk comparison still requires participant observations.

## Ambiguous and replaced payment references

If a customer questions which transfer belongs to a linked payment or names a replacement reference, the desk sends the claim to finance. The hold applies across complaints sharing the claim. It keeps the outstanding balance and active reminders intact. An explicit customer confirmation of the verified transfer on the originating complaint permits a fresh allocation preview. An earlier approval cannot be reused. Migration `012_payment_alternatives` reassesses existing unposted payment findings and preserves posting history.

When a replay opens with two possible payment references, the clerk now waits before linking either one. A later verified answer supplies the message and span for the confirmed claim. If a clerk already created a single provisional payment issue, the desk shows the verified remittance so the clerk can confirm its scope. Chrome regressions check the evidence shown before the clerk acts and the absence of any automatic ledger entry. These development checks add no human observations or new held-out accuracy grades.

## Linked payment corrections

A customer can retract a transfer after the clerk links it. The payment finding now reads the stored correspondence for that issue before offering an allocation. The hold covers every complaint sharing the issue. An unrelated message, an ambiguous reference, an operator instruction, or confirmation from a different parent complaint cannot release it. Once the customer who raised the dispute explicitly confirms the verified reference, the clerk can prepare a fresh preview. For example, “I confirm BANK-D07-wire for INV-D07.” Earlier previews stay stale. A challenge after posting preserves the original allocation and ledger history.

Migration `011_payment_scope_review` refreshes previously stored payment findings using existing correspondence. Development tests check the migration, cross-complaint holds, approval conflicts, unchanged funds and reminders during the dispute, and a single posting after reconfirmation. Chrome checks exercise both message orders. If the initial reference was disputed, the clerk sees the verified remittance on the confirming reply even when the interpreter returns no new claim. The replay clerk records the link against that reply's own message and claim span.

## Denied transfers and delivery follow-ups

When a customer rules out a named payment reference, the clerk sees a finance request to identify the intended deposit. The excluded deposit cannot supply an allocation recommendation through a direct match or a single-transfer fallback. A message containing both a disputed reference and another possible reference goes to finance for confirmation. An affirmative verified reference still shows the proposed amount, subject to clerk approval.

After an initial delivery complaint excludes an invoice, the reply handler retains the delivery question even if the shortlist became empty. A direct reply identifying an eligible invoice or order resumes evidence inspection. A guess or a reference to the excluded invoice keeps the question open. Chrome development checks verify the signed quantity and receipt on the accepted reply and the absence of a financial posting on the payment paths. Historical benchmark grades remain attached to their recorded revisions.

## Initial invoice exclusions and paired-run validation

When a customer explicitly excludes an invoice at intake, the shortlist removes it. An exclusion alone leaves the invoice open for clarification. The scripted clerk also waits for identification. Development checks cover delivery and payment exclusions, a separately identified correct invoice, and a verified bank reference followed by a request to confirm the balance. A genuine unknown payment alternative still requires finance clarification.

Before calculating paired wins or exporting event metrics, `python -m phase9.compare` checks the two trace headers. The application revision, fixture digest, runner, host, date, reset policy, dependencies and shared routing configuration must match. The variant, model and provider preflight may differ. The archived [reply retest](reply-retest/) still reproduces ten net hosted wins. Blinded clerk sessions remain outstanding.

## Reference alternatives, delivery clarification and sequence grading

In the D07 development case, either ordering of the verified bank reference and an unknown alphabetic alternative sends the clerk to finance for clarification. Inspection leaves the allocation and ledger tables empty. In the D02 browser workflow, excluding an order or asking whether it might be the right order keeps the scope question open. The scripted clerk also waits. A later affirmative order identification restores the signed 50-box explanation.

The full scorer requires a binary `later_correct` grade. It checks the observed sources and visible figures for each credited event, including a correct reply after a failed first decision. A failed event prevents whole-sequence credit. Historical CSVs without the later-event column remain available with their original scoring revision. Use `--first-only` for an intake-only review.

Rescoring the archived [reply retest](reply-retest/) still gives 24/24 hosted and 22/24 fixed first decisions, and 13/24 hosted and 5/24 fixed whole sequences. Those measurements belong to the revision in each manifest. The new regression cases use development fixtures. Blinded clerk observations remain outstanding.

## Payment references and evidence across replies

On 6 December 2026, application revision `eea16b0` ran on the same 24 previously exposed threads. Each router started from three fresh resets per thread. Chrome captured each scored decision before the scripted clerk acted. Both variants used routing/4 and issues/4. The run manifests identify the exact revision, host, model and frozen input digest. The local regression run overlapped with the fixed replay and the beginning of the hosted replay, so small timing differences across runs should be interpreted with that load in mind. [Hosted observations](reply-retest/hosted-browser.jsonl) · [Fixed observations](reply-retest/fixed-browser.jsonl)

| Scored first attempts on the Windows demo host | Hosted | Fixed |
|---|---:|---:|
| Correct first decision, delivery / pricing / payment (out of eight each) | 8 / 8 / 8 | 8 / 6 / 8 |
| Correct first decision | 24/24 | 22/24 |
| Both events correct | 13/24 | 5/24 |
| Threads with an avoidable referral or follow-up | 9/24 | 19/24 |
| First visible outcome within 30 seconds | 24/24 | 24/24 |
| First visible outcome, median / nearest-rank p95 | 1,577 / 2,343 ms | 302.5 / 571 ms |
| Reply to visible outcome, median / maximum | 1,588 / 2,388 ms | 167.5 / 330 ms |

Both routers explained all 39 signed boxes after the customer identified the order on H118. On H569 and H740 both showed the posted credit, original receipt and remaining balance on the reply. Fixed also asked the clerk to identify the claim again on both threads and lost second-event credit. Some staged billing and in-transit replies still triggered repeated requests. The paired comparison gave hosted 12 wins, two losses (H504 and H516) and ten ties on avoidable referrals or follow-ups. These single-reviewer grades describe the exposed software retest. There were zero blinded clerk sessions. [Hosted grades](reply-retest/hosted-review.csv) · [Fixed grades](reply-retest/fixed-review.csv)

All 294 imports per variant succeeded. Fixed completed 144/144 interpretations and hosted completed 143/144. On H751, reset three, the hosted reply failed category-split validation. Hosted decisions varied across resets on H190, H748 and H751. Fixed was stable on the tagged ambiguous cases. All 24 scored attempts in each variant ended open. The 48 scored hosted calls used 32,528 input and 5,252 output tokens, an estimated $0.04803 at the report's uncached rates, or about $0.0020 per attempted thread. Closed-case cost and human time savings remain unmeasured. [Hosted trace](reply-retest/hosted-initial.jsonl) · [Fixed trace](reply-retest/fixed-initial.jsonl)

Run `python -m phase9.compare phase9/reply-retest --metrics per-event.csv` with a new output path. The 288-row export preserves each pre-intervention finding separately from subsequent clerk operations. On all 48 scored replies it includes owner, action and source versions. When a domain finding calls for review without an executable action, the action summary carries its reason. On H339 both routers export the AR clerk's explanation and four underlying records.

The local regression suite passed 89 tests, including the browser harness's 11 Playwright scenarios and two new delivery follow-up browser cases. The payment regression covers quoted and labeled unknown references, mixed known and unknown references, a valid match and empty posting tables. The frozen fixture verifier and candidate CI passed. [Candidate CI](https://github.com/vanessaserenina/inventory-resolution-assistant/actions/runs/47656984136)

## Payment scope and hosted reply validation

Revision `12009be` retains the scored-attempt browser capture and payment reference checks described below. The hosted tool schema limits each invoice handle to the current shortlist or null and each clause number to the current message. The server checks the returned arguments again. A rejected semantic choice records its fixed validation reason without retaining raw provider output.

This retest uses all 24 previously exposed cases. Each variant ran in three fresh resets per case with the same snapshots, operator permissions and clerk interface. API and Chrome evidence for the scored first attempt come from the same run. The other two resets test interpretation stability. The first and later decisions were graded against their own event prefixes with the same review rules as the preceding retest.

| Scored first attempts on the Windows demo host | Hosted | Fixed |
|---|---:|---:|
| Delivery / pricing / payment correct (out of eight each) | 8 / 8 / 8 | 8 / 6 / 8 |
| Correct first decisions | 24/24 | 22/24 |
| Both events correct | 9/24 | 4/24 |
| Threads with an avoidable referral or follow-up | 13/24 | 20/24 |
| First visible outcomes within 30 seconds | 24/24 | 24/24 |
| First latency, median / nearest-rank p95 | 1,386.5 / 1,978 ms | 244.5 / 340 ms |

All 144 interpretations and 294 imports per variant completed. H391, H526 and H751 completed on every reset. Hosted decisions varied on the ambiguous H190 and H748 threads. Fixed decisions were stable on the tagged repeats. Chrome captured a sourced or actionable reply outcome on 23/24 first attempts per variant. H118's follow-up identified the invoice but produced no sourced delivery explanation before the clerk intervened. [Hosted trace and configuration](scope-retest/hosted-initial.jsonl) · [Fixed trace and configuration](scope-retest/fixed-initial.jsonl) · [Hosted browser observations](scope-retest/hosted-browser.jsonl) · [Fixed browser observations](scope-retest/fixed-browser.jsonl)

The paired comparison yielded nine hosted wins, two losses and 13 ties, or seven fewer affected threads. On H190 and H504, only the hosted router added an unnecessary clerk handoff. Both variants still referred some staged billing work back to the clerk. On H569 the first card correctly explained the posted credit, while the reply omitted the completion receipt and remaining balance. One reviewer graded the software runs. These results meet the numerical paired threshold on this exposed sample. Performance on unfamiliar complaints and human time savings remain unverified. [Hosted event grades](scope-retest/hosted-review.csv) · [Fixed event grades](scope-retest/fixed-review.csv)

The 48 hosted calls on the 24 scored first attempts used 32,528 input tokens and 4,564 output tokens. At the report's uncached rates, that is $0.044934 total or about $0.00187 per attempted thread. All 24 scripted first attempts ended open in each variant, giving no closed-case cost denominator. The owner confirmed there have been no blinded clerk sessions. Manual active time, usability errors and production setup costs remain open.

The local regression run passed 85 pytest tests, including 11 Chrome scenarios. The frozen verifier passed. The final schema passed the development routing suite, a hosted preflight and the full [candidate CI run](https://github.com/vanessaserenina/inventory-resolution-assistant/actions/runs/47307884900). Reproduce the scores and paired comparison with `python -m phase9.compare phase9/scope-retest`. Use `--metrics per-event.csv` to export the underlying interventions, timings and outcomes.

## Visible decisions and conflicting payment references

Candidate `67d9712` checks a payment reference mentioned by the customer against the current finance records in the same account. A conflicting or unresolved reference on an otherwise matched invoice sends the case to finance for clarification. The development regression uses two deposits of the same amount, a different bank reference, an unknown reference, both references together, and a matching reference in lower case. It checks the decision and verifies that inspection wrote no allocation or ledger row.

Chrome now captures the actual first attempt and each reply before a scripted clerk acts. The grader checks the rendered source links and labeled figures against the same event's API result and frozen key. On H391 the first card now distinguishes the unspent transfer funds from the amount due on the invoice. Historical scores below used an API replay with separately timed Chrome runs. Reproduce those results at their original revisions.

The hosted reply tools now select numbered clauses. The server resolves each selection back to the original message and validates the invoice handle and category. The earlier H391 and H526 traces retained the error class only, so their exact invalid model arguments are unknown.

| Exposed 24-thread retest at `67d9712` | Hosted | Fixed |
|---|---:|---:|
| Correct first decisions (delivery, pricing, payment) | 24/24 (8, 8, 8) | 22/24 (8, 6, 8) |
| Correct on both events | 11/24 | 4/24 |
| Threads with an avoidable referral or follow-up | 11/24 | 20/24 |
| First visible outcomes within 30 seconds | 24/24 | 24/24 |
| First latency, median / p95 | 1,559 / 1,968 ms | 272 / 551 ms |

Both variants accepted all 294 imports across their three resets. Hosted completed 143/144 event interpretations. H391 and H526 passed on all resets, while H751 reset two failed on its reply. Fixed completed 144/144. Both variants lacked a sourced reply finding on H118. Each first attempt ended open. [Hosted grades](visible-retest/hosted-review.csv) · [Fixed grades](visible-retest/fixed-review.csv)

One reviewer graded the actual first-attempt cards and both events' case records. A redundant prompt to identify a known scope, or a referral to review staged coverage already assigned to billing, counts as avoidable. An owner-label error alone can fail correctness without an extra request. A repeated warehouse request after a tracing update fails the step requiring an interim update. Previewing a proposal does not imply sending or posting it. Hosted had 11 paired wins, two losses and 11 ties. These are software observations on previously exposed cases. The blinded clerk study has zero sessions.

To reproduce the review, run `python -m phase9.compare phase9/visible-retest`. Add `--metrics per-event.csv` to write the per-event measurements to a new file. For a fresh run, build the frontend, then run `python -m phase9.run benchmark fixed fixed-initial.jsonl --browser fixed-browser.jsonl` and repeat with `openai` and new output paths. Each variant resets every case three times. Chrome observes attempt one. The hosted run uses the server-side API key.

## Delivery and payment first decisions

Revision `bc52dd6` uses the invoice records to choose the next clerk action. For an explicitly named invoice with one billed line and one shipment, the clerk can see what the signed receipts prove, request missing evidence or preview a confirmed shortage. Two counts for the same receiving event send the question to the warehouse for verified supersession. A signature dispute retains the review hold. A verified prior credit shows its receipt and remaining balance before the clerk considers another correction.

Finance sees both invoice-linked transfers when they compete. A cleared deposit without an invoice can appear as a lead when its reference is named or its amount matches the balance. The clerk requests the linking remittance. The deposit stays unallocated. When a complaint includes several claims, the clerk sees the next step and evidence for each proposed category, with a payment recheck after any credit posts.

Development tests cover a forced clarification on an explicitly named invoice, conflicting receipts, competing and unassigned transfers, an approved credit before and after posting, and an accepted successor that identifies its predecessor by source ID. The compound browser check opens the first event before the later agreement arrives and checks the evidence visible for all three categories.

| Correct first decisions | Hosted before | Hosted candidate | Fixed before | Fixed candidate |
|---|---:|---:|---:|---:|
| Delivery | 3/8 | 8/8 | 2/8 | 8/8 |
| Payment | 6/8 | 8/8 | 5/8 | 8/8 |
| Pricing | 6/8 | 8/8 | 4/8 | 6/8 |
| Overall | 15/24 | 24/24 | 11/24 | 22/24 |

Both variants produced a first visible outcome within 30 seconds on all 24 cases. Hosted median time rose from 1,257.5 ms to 1,490 ms, and its 95th percentile rose from 1,866 ms to 6,368 ms. Fixed median time changed from 448.5 ms to 444.5 ms, and its 95th percentile fell from 1,657 ms to 1,173 ms. These are independent local Chrome samples with fresh hosted calls. Percentiles use the nearest rank. [Hosted browser timings](domain-retest/hosted-browser.jsonl) · [Fixed browser timings](domain-retest/fixed-browser.jsonl)

Both variants identified which two deposits finance needed to distinguish, requested verified supersession for the two dock counts and showed the receipt for a posted shortage credit with 85,500 sen remaining. The fixed router referred two pricing cases to the clerk. One needed accepted terms from sales and the other needed precedence between competing agreements. [Hosted first-decision grades](domain-retest/hosted-review.csv) · [Fixed first-decision grades](domain-retest/fixed-review.csv)

Each variant ran three independent API resets on each of the 24 previously exposed threads. The first attempt supplies the accuracy denominator. One reviewer compared the action, owner, applicable figures and required source versions with the frozen key. The separate Chrome replay measured the first visible outcome. Whole-sequence performance, model benefit relative to the fixed router and the blinded clerk comparison remain open for this revision.

The fixed router completed all 144 API event interpretations. Hosted completed 142 of 144. Two follow-up interpretations returned a validation error on repeat attempts, H391 on reset 2 and H526 on reset 3. Both are retained in the transcripts. All 294 import calls per variant succeeded. [Hosted event trace](domain-retest/hosted-initial.jsonl) · [Fixed event trace](domain-retest/fixed-initial.jsonl)

The local regression suite passed 83 pytest tests, including the Chrome harness with 11 scenarios. The frontend built and the Phase 0 verifier confirmed the original benchmark hashes. To reproduce the first-decision scores and verify the browser manifests, run the following commands from the repository root.

```powershell
python -m phase9.score phase9/domain-retest/hosted-initial.jsonl phase9/domain-retest/hosted-review.csv --browser phase9/domain-retest/hosted-browser.jsonl --first-only
python -m phase9.score phase9/domain-retest/fixed-initial.jsonl phase9/domain-retest/fixed-review.csv --browser phase9/domain-retest/fixed-browser.jsonl --first-only
```

## Historical finance imports

Revision `75df2fc` accepts three versioned finance exports. An unapproved preview can show that a transfer has since been spent. A committed receipt identifies an original posting by request key, invoice, transfer and amount. A conflicting payload or an uncorroborated receipt sends the issue to finance for review. A finance search records the account searched, its currency and its candidate count. The clerk can open each original CSV row from the payment finding. Posting and balance calculations continue to use the allocation and ledger records.

Development checks cover foreign accounts and senders, invalid amounts and timestamps, renamed duplicates, conflicting payloads, source supersession and repeat receipt lookup. The tests compare allocations, ledger rows, balances and decision receipts across replay. All 79 pytest tests passed, including the browser harness with 11 Chrome scenarios. The frozen input verifier passed for all 24 benchmark threads.

The retest used the previously exposed 24 threads, three fresh API resets per thread for each variant and a separate local Chrome replay. The first attempt supplies each grade. The three repaired cases exercise different decisions.

| Case | First decision |
|---|---|
| H391, unapproved preview | Finance can see which posting spent the transfer. The preview is stale and 37,800 sen remains due. |
| H811, committed receipt | The clerk can open the original receipt for the single 52,500-sen posting. The balance is zero. |
| H877, finance search | Finance can see that its search found zero candidates in this account and request invoice-linked remittance. |

At `75df2fc`, the first API decisions above earned credit in both variants. Fixed reached 11/24 correct and hosted reached 15/24. Both variants showed a first outcome within 30 seconds in 24/24 cases. A fresh hosted Chrome call on H811 chose delivery and showed a scope question. The API grade and browser timing came from independent calls. [Initial fixed grades](history-retest/fixed-review.csv) · [Initial hosted grades](history-retest/hosted-review.csv) · [Hosted Chrome observations](history-retest/hosted-browser.jsonl)

Revision `a731590` gives an operator's explicit invoice and historical request key priority in the receipt display when the interpreter selects a single category or refers the message to a clerk. A regression forces a delivery classification and checks that the desk still returns the original receipt and preserves the financial state.

In the final hosted API run, H811 produced one clarification and two delivery classifications across three resets. All three displayed the original receipt, retained the zero balance and created zero local allocation or ledger rows. The fixed router also returned the original on all three resets. Each variant accepted all 294 imports across its 72 attempts. The three historical formats each contributed three accepted imports per variant.

| Measure | Hosted before | Hosted final | Fixed before | Fixed final |
|---|---:|---:|---:|---:|
| Correct first decisions | 12/24 | 15/24 | 8/24 | 11/24 |
| Correct payment decisions | 3/8 | 6/8 | 2/8 | 5/8 |
| First visible outcomes within 30 seconds | 21/24 | 24/24 | 21/24 | 24/24 |
| Median time to a usable first outcome | 1,202 ms | 1,257.5 ms | 315 ms | 448.5 ms |

The gains in latency credit came from accepting the three historical inputs. Median elapsed time increased in both samples. In the final Chrome replay the original receipt appeared in 1,866 ms hosted and 368 ms fixed. The slowest first outcome took 2,226 ms hosted and 4,560 ms fixed. The release requires 22/24 correct first decisions and at least 7/8 in every category. The clerk comparison and whole-sequence evaluation of this revision remain open. The first-decision grades have one reviewer. [Final hosted grades](history-retest/final/hosted-review.csv) · [Final fixed grades](history-retest/final/fixed-review.csv)

These commands verify the final grades and the bindings between API and browser runs.

```powershell
python -m phase9.score phase9/history-retest/final/hosted-initial.jsonl phase9/history-retest/final/hosted-review.csv --browser phase9/history-retest/final/hosted-browser.jsonl --first-only
python -m phase9.score phase9/history-retest/final/fixed-initial.jsonl phase9/history-retest/final/fixed-review.csv --browser phase9/history-retest/final/fixed-browser.jsonl --first-only
```

## First-decision experiment

The previous desk could identify the ten unverified boxes on a uniquely named invoice and still ask the clerk to select the line. Candidate `19452b3` uses the current case records to show a read-only request for missing proof when the customer names the invoice, the line is unique and the evidence identifies one shipment. A disputed signature retains the scope hold. A uniquely verified transfer can produce an allocation proposal with its amount and available funds. Posting still requires confirmation and approval.

Hosted first messages use `routing/3` and `issues/2`. The model selects the relevant clauses by number and provides a shortlisted invoice handle. The server restores the original text, preserves unclassified clauses and validates the result. Replies continue to support an answer span and newly raised claims. The fixed router also recognizes “signed for” as a delivery clue. On ambiguity or a proposed split, the clerk sees the original invoice records supporting the choices.

### Paired development results

Each of the 12 development threads ran once in Chrome per version and variant on the same Windows demo host. An outcome earned correctness credit when its action, owner, sources and applicable figures matched the first development expectation. The latency median covers visible outcomes with successful imports. The denominator for the 30-second gate includes every attempted case. Correctness was reviewed by the implementer. One timing sample per thread is sensitive to host and provider load. [Recorded decisions, sources, grades and elapsed times](intake-retest/development-first.jsonl)

| Development measure | Hosted before | Hosted after | Fixed before | Fixed after |
|---|---:|---:|---:|---:|
| Correct first decisions | 3/12 | 9/12 | 4/12 | 9/12 |
| First visible outcomes within 30 seconds | 11/12 | 12/12 | 11/12 | 12/12 |
| Median time to a visible outcome | 1,976 ms | 1,485 ms | 368 ms | 328 ms |

Both candidates still missed the unlinked-transfer evidence in D09 and the complete set of first actions on the compound complaints D10 and D11.

### Exposed 24-case retest

The implementation was committed at `19452b3` before this retest. Each software variant ran three isolated API resets per thread. The first attempt supplies the correctness grade. A separate Chrome replay with fresh hosted calls supplies visible latency. All 24 attempts stay in each primary denominator. These cases had been exposed in earlier evaluations. The prior published retest also predates the replay-authorization fixes, so the comparison covers the candidate as a whole. [Hosted first grades](intake-retest/hosted-review.csv) · [Fixed first grades](intake-retest/fixed-review.csv)

| Measure | Hosted prior | Hosted candidate | Fixed prior | Fixed candidate | Gate |
|---|---:|---:|---:|---:|---|
| Correct first decisions | 2/24 | 12/24 | 5/24 | 8/24 | 22/24 |
| Delivery / pricing / payment | 0 / 1 / 1 | 3 / 6 / 3 | 0 / 4 / 1 | 2 / 4 / 2 | 7/8 each |
| First visible outcomes within 30 seconds | 18/24 | 21/24 | 21/24 | 21/24 | 22/24 |
| Median time to a usable first browser outcome | 1,923 ms | 1,202 ms | 246 ms | 315 ms | Reported separately |

On the same 18 threads with usable hosted outcomes in both runs, median browser time fell from 1,923 to 1,209 ms. Across 24 scored first API calls, hosted output fell from 3,911 to 1,337 tokens and median API time from 1,593 to 1,177 ms. All successful candidate browser outcomes appeared within 1,509 ms for hosted and 788 ms for fixed. Both variants lost the same three latency credits to rejected imports. A quick response that answered the wrong question still failed correctness.

The first-decision review covered action, owner, required source versions and applicable figures. For example, the hosted candidate recognized an existing allocation and zero balance on H145, and requested proof for three unverified boxes on H768. It asked for invoice clarification on H190, where finance needed to distinguish two deposits. This review has one adjudicator and covers the first decision only. Whole-sequence performance, paired avoidable referrals and human handling time remain open for this candidate.

From the repository root, run the following commands to verify the grades and browser manifests against the recorded transcripts.

```powershell
python -m phase9.score phase9/intake-retest/hosted-initial.jsonl phase9/intake-retest/hosted-review.csv --browser phase9/intake-retest/hosted-browser.jsonl --first-only
python -m phase9.score phase9/intake-retest/fixed-initial.jsonl phase9/intake-retest/fixed-review.csv --browser phase9/intake-retest/fixed-browser.jsonl --first-only
```

### Proposed next iteration

1. **Recover the three import failures first.** The historical allocation preview, allocation receipt and finance search each have a distinct meaning. Add read-only adapters with development fixtures for originals, duplicate filenames, conflicting versions and foreign accounts. A stale preview should identify spent funds, an identical posting should return its original receipt, and a search should identify which account was searched. Verify the original source opens in one click and assert the allocation count, ledger and balance before and after replay. Recovering one of these three cases would clear the latency floor if the other 21 continue to pass.
2. **Use the domain finding to choose the next question.** If the invoice is known but two transfers compete, show finance both transfers. For conflicting receipts, show the two versions and request verified supersession from the warehouse. For a posted remedy or accepted amendment, trace the governing record and remaining balance before offering another correction. Develop these paths with independent fixtures. For compound complaints, show a next step and supporting records for each confirmed category, including the payment recheck after a credit.
3. **Measure the next candidate before making a release claim.** Freeze its configuration, compare it with this version on the same host and publish every first attempt. Report per-category correctness, median and tail latency, rejected imports, and cases without a visible finding. Add fresh blinded cases and counterbalanced clerk sessions to test generalization and handling effort.

## Replay authorization and measurement provenance

The scripted clerk prepares previews after the unassisted observation. To execute a preview, the operator must give the complete command `Approve proposal <id> version <version> digest <digest>`. An allocation also accepts `Approve allocation of <amount> sen from <transfer_id> to <invoice>`. A final send accepts `Send final update for <complaint> to <recipient>: <exact draft text>`. Closure requires `Close complaint <id> at revision <facts_revision>`. A hold, a question, a different amount or invoice, and a customer message leave the decision pending. Independently imported receipts retain their original authority.

For a new benchmark browser run, pass the completed API trace to `phase9.latency` with `--trace`. The runner checks the suite, variant, host, fixture manifest, revision, routing configuration and window before collecting timings. It writes a sibling `.manifest.json` with canonical LF SHA-256 digests of the API and browser files. After reviewing the pairing, put the manifest's canonical LF SHA-256 in the `browser_manifest_sha256` column of every grade for that variant. Use `phase9.provenance.trace_digest(Path(...))` to compute it. Keep the manifest with the browser file. The archived manifests bind the existing evidence retrospectively using the configuration recorded in each API header. The fixed retest manifest also binds the interrupted and continuation files.

The metrics export joins browser observations by thread and event on the first attempt, including when the API observation is missing. In the preserved retest, hosted H811 event 2 retains its 2,005 ms browser outcome and its API miss. The historical counts below describe the runs that produced them.

## Retest after the PR review

The original December 4 results below remain the initial evaluation. The exposed-case retest in `retest-1/` used application commit `09f810a`, prompt `routing/2`, the same hosted model, frozen inputs and key. The scorer binds each review to the canonical SHA-256 of the JSONL transcript (LF line endings), variant, first attempt and scored event. Missing or failed decisions stay in the denominator. Positive grades require the recorded source versions and applicable numeric evidence.

| Retest measure | Hosted | Fixed |
|---|---:|---:|
| First decision with evidence, delivery / pricing / payment | 0/8, 1/8, 1/8 | 0/8, 4/8, 1/8 |
| First decisions correct | 2/24 | 5/24 |
| Whole sequences correct | 1/24 | 0/24 |
| First visible outcomes within 30 seconds, with technical failures counted as misses | 18/24 | 21/24 |
| Replies with a visible outcome within 30 seconds, counting missing replies as misses | 24/24 | 22/24 |
| Threads with avoidable referral or follow-up | 18/24 | 14/24 |
| Ambiguous cases with differing outputs across three resets | 5/5 | 0/5 |

The hosted variant recorded zero paired wins, four losses and 20 ties. Model benefit remains unproven. The one successful hosted sequence kept a supported partial payment under finance review on both events. The model received neither an answer key nor evidence from future messages. The evaluator supplied a reference category to the scripted clerk only after capturing the decision. Clerk actions, posting evidence and after-action snapshots are recorded separately. A proposed financial remedy requires approval. Imported historical postings retain their own identities. No local duplicate allocation is created to simulate an externally posted transfer.

Chrome now reads the displayed finding and original-source links, or the explicit clarification or handoff, for each event. The reply clock starts before import of its released evidence. The first clock starts at intake after the initial exports were loaded. Each measurement includes opening the case page and observing the decision. The browser replay uses a synchronously drained worker on the local demo host. These times measure a controlled replay, with fresh hosted calls independent of the scored API calls. A visible clarification can be timely and still be incorrect. Inspect each recorded outcome to distinguish a substantive finding from a handoff.

**Replay interruption.** Both API variants captured H811 event 1, then interrupted before event 2 on all three resets because this thread starts with an operator. Six missing reply observations remain misses. Both variants retain all 24 threads in the primary denominator. The fixed browser replay also interrupted on H811. The original 20 completed browser rows and four continuation rows are preserved separately. The combined latency result counts H811 as a technical miss and uses the continuation for the remaining three previously unattempted cases. The hosted browser replay used the operator-intake recovery. The development regression exercises this path for both senders.

**Subsequent integrity correction.** The retest exposed a standalone delivery preview that offered another shortage credit after an independent remedy record had arrived. Development regressions reproduced the defect with both a staged approval and a posted credit. The corrected desk holds overlapping coverage for review, cites the earlier source, and checks fresh and stale proposals. The stored retest scores predate this correction.

Run `python -m phase9.compare phase9/retest-1 --metrics measurements.csv` to reproduce the paired comparison and export 288 event rows including the six missing observations. To take new measurements, use fresh output paths and independently adjudicate those traces before comparing them. Do not reuse the old review CSV on a new trace. First-attempt hosted usage was 44,773 input tokens and 8,573 output tokens across recorded calls, an estimated USD 0.07216 at standard uncached rates. This excludes browser calls, repeats and smoke checks.

### Manual comparator

Prepare a facilitator worksheet before each rotation with `python -m phase9.manual benchmark clerk-A clerk-A.csv --rotation 0 --worksheet`. Repeat with clerk-B and rotation 1, then clerk-C and rotation 2. Each CSV lists the session order and method for all 24 threads. It contains no case text or answers. Keep the worksheet with the facilitator and release only the current message to the participant. Mark an event observed only after the participant acts. Record inspected sources, edits, retries, fallback, follow-ups and active seconds, separating simulated wait and administrative time. Keep incomplete rows blank and report them separately. Preparing a worksheet contributes zero observations.

Zero blinded participants have completed the comparison. A facilitator can run `python -m phase9.manual development practice session.jsonl D07` as a dry run. For a study, assign three anonymous clerks rotations 0, 1 and 2. Use `python -m phase9.manual benchmark clerk-A clerk-A.jsonl --rotation 0` for the first clerk. The session header records the full software/manual assignment. Interleave the assigned software trials in that order. Each clerk sees each thread once, and each thread receives all three methods across the three clerks. Record software handling with the same event-level checklist. Keep other participants' results, raw archives, future events and keys out of view. The manual CLI records participant-entered decisions, inspections, interventions, figures, active seconds and release waits. A facilitator pause can include administrative time and should be identified separately from simulated external waiting. The development dry run contributes zero human measurements.

## Hosted comparison, 4 December 2026

The full-agent configuration reached the pinned OpenAI model. Its first-attempt decisions earned 0/8 in each category and 0/24 whole sequences. It shortlisted the primary invoice on 24/24 threads and returned the correct category and primary handle on 4/24. H118 identified ambiguity but omitted the two required invoice source versions. H380 identified the right amount but assigned the proposal to billing. Neither earned first-decision credit. Across the first two events on all 24 threads, 34/48 hosted outputs failed application validation and displayed manual fallback. Across all three resets, 96/144 failed. The application stores the exception class. The specific cause of each held-out validation failure is unknown.

The initial synthetic smoke reached the provider but failed the verbatim-span check. A separate synthetic diagnostic returned an exact span. The runner records a synthetic validation failure as a preflight result and counts each held-out failure under the ordinary application rules. The pinned model, prompt, shortlist, evidence rules, validators and application code were identical throughout. The app supplied one visible prefix at a time. The published traces omit provider response identifiers.

| Paired measure | Full agent | Fixed |
|---|---:|---:|
| Correct first action with evidence | 0/24 | 2/24 |
| Correct whole sequence | 0/24 | 0/24 |
| Threads with avoidable referral or follow-up | 17/24 | 14/24 |
| Ambiguous threads with differing decisions across three resets | 4/5 | 0/5 |

The paired result was zero hosted wins, three losses (H118, H751, H858) and 21 ties. Net wins were -3 against the required +3. Fallback on a thread that requires a human review can still fail action or evidence correctness. The four unstable threads were H118, H633, H748 and H751. **Model benefit is unproven.**

In a separate Chrome sample, 7/24 hosted first outcomes met the 30-second gate after counting model failures and rejected imports as misses. The frozen threshold was 22/24. Browser responses were fresh model calls and may differ from the scored API decisions.

The initial 24 hosted attempts logged 42,932 input tokens and 7,721 output tokens across both events. Applying standard uncached rates gives an estimated USD 0.06694 total or USD 0.00279 per attempted thread. Across the 72 hosted replays the analogous estimate is USD 0.20556. These estimates exclude browser and smoke calls. Billed totals, cache adjustments, cost per supported completion and production cost remain unavailable. [OpenAI model pricing](https://developers.openai.com/api/docs/models/gpt-5.4-mini)

Reproduce the paired results with `python -m phase9.compare phase9`. Add `--metrics output.csv` for event-level scopes, findings, sources, token estimates, import failures and separate browser timings. The human comparator remains open with zero participants and zero measured attempts.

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
python -m phase9.latency fixed repeat-browser.jsonl --trace repeat-fixed.jsonl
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
