# Presenter notes

Use the live workspace and the [English slides](judging-slides.pdf). The times below are elapsed pitch time. Pause at each source or decision so the judge can read it. The five-minute Q&A starts after the pitch.

## 0:00–2:00 · The clerk and the complaint

Imagine you are the accounts receivable clerk for a distributor. A customer says that only forty boxes arrived, sales agreed twenty ringgit a box, and they already paid eight hundred ringgit. Your invoice says twelve hundred. What would you put in your reply?

Look at the opening message. It sounds like one question about a balance. Receiving can tell us what someone signed for. Sales can tell us which price the customer accepted. Finance can tell us whether an incoming transfer is still available. A single record cannot answer all three questions. Our desk keeps the questions together so the clerk can send one accurate update.

This is a fictional distributor. We have reproduced the steps and checked what the records establish. We still need to observe working clerks to learn how often they face this problem and how much time they spend waiting for someone else.

## 2:00–5:00 · Let the judge choose

Open D10. Read one exact claim span aloud. Point to the invoice and signed receiving row, then confirm the three scopes in Issue review. Show where the transfer reference came from. The model can suggest a split. The clerk can inspect the rows and change it.

Ask the judge, “Should the warehouse confirm ten boxes never shipped, or confirm that all fifty left the depot?” Load their choice and show the attachment before submitting it.

**If the warehouse confirms dispatch only:** The warehouse has corrected its total to fifty. Receiving still supports forty. We need the carrier's proof of delivery or an exception report before anyone can decide what happened to the ten. Open the exact dispatch version, preview the investigator's request, approve it and show the interim customer message. Leave the outstanding request on screen long enough to read its owner. Say, “I am leaving this complaint open and switching to the saved D11 confirmed-shortage checkpoint.” Click the checkpoint link.

**If the warehouse confirms shortage:** Ten boxes on this line were permanently unshipped. Show the final fulfillment row. Load the sales reply. Its accepted agreement applies to the retained forty. Stay on the live D10 case.

## 5:00–7:00 · Follow the money

Open the reconciliation preview. Ten unshipped boxes at twenty-four ringgit explain the first credit of two hundred and forty. Forty retained boxes were billed four ringgit too high. That explains the second credit of one hundred and sixty. Together they bring twelve hundred down to eight hundred. Ask the judge to point out which boxes each credit covers.

Approve the displayed bundle. The desk still says billing owns completion. Load billing's matching receipt and submit it. Now the worker checks the transfer against the revised balance. Preview and approve the allocation. The invoice reaches zero and reminders stop.

Read the final update aloud. It gives the customer two reasons for the credit and explains where the payment went. Approve the simulated send. The receipt and the right to close are separate. Reopening the desk after a restart preserves the original send.

## 7:00–9:00 · Show one error and the comparison

Slide five is a recorded example. A customer asked for “the negotiated figure for this order line.” At first the right action was to ask sales for the accepted schedule. When sales produced it, the figures supported a correction of seventy-five ringgit and ninety-six sen. The screen then named billing too early. The clerk still had to approve the proposal. This is one reason we scored the reply as well as the opening.

On twenty-four previously exposed cases, both routers got every opening decision right. Hosted got both steps right on eleven threads. Fixed rules got both right on five. Hosted incurred an avoidable referral or follow-up in twelve threads and fixed did so in nineteen. Hosted won nine paired comparisons and lost two. Each variant had all its first results visible within thirty seconds.

Chaser already lets teams mark disputes, and HighRadius supports deduction investigations. Our comparison measures our own language router against our own fixed rules while the evidence and approval logic stay the same. It does not establish superior performance against either vendor.

## 9:00–10:00 · Setup and limits

The browser, API and one worker share a synthetic judging round. Point to the active interpreter label. The optional hosted key stays on the server. Every send and posting in this demonstration stays inside the synthetic workspace. Restarts preserve the round and a new round starts clean.

The adapter simulation checked missing headers, missing required values and corrected files across seventeen formats. We still need a distributor to show us which exports actually exist, who owns each one and what mapping costs. We also need direct observation before claiming that the desk saves a clerk time. Those are the questions we would take into a field trial.

## 10:00–15:00 · Questions

- **Why leave a customer waiting?** Show the D10 interim receipt. It names the ten unverified boxes, the delivery investigator and the specific missing document.
- **Can the model post money?** Open its trace, then a clerk approval and a billing receipt. They have different authorities. Stale approvals are rejected.
- **How expensive was the comparison?** The 48 scored hosted calls cost an estimated USD 0.04227 at the evaluation rates. All scored complaints ended open. Cost per completed benchmark case is undefined.
- **How would you measure practical value?** Observe active handling and waiting separately, count avoidable follow-ups, and time real mapping work. The current manual comparison and adapter timings are simulated.
