# Getting started with Fern

[Try Fern now ↗](https://p01--fern-invoice-desk--gjxql9d9vc4s.code.run/) · [Back to the project](../README.md)

You’re the invoice clerk. A customer questions a bill. The AI agent identifies the claims and finds related records. You decide which records support a correction, a payment or a request for more evidence. Use fictional details only. All postings and messages are simulated.

## Your first case

1. Open Fern in a new tab to start the tour in dark mode. **Next** highlights each control. **Skip tour** or Escape dismisses it for that tab. Select **Tour** to replay it.
2. Choose **Full walkthrough** under **Customer message**. Use the arrows to return to **1 / 10**. Use the example or describe the delivery, price and payment in your own words. Select **Analyze with AI**.
3. Follow **Next action** on Overview. In **Review claims**, the receipt supports the reported 40 units, but the invoice shows a different rate. The transfer matches the amount claimed. Open any record to see the evidence or download it for Excel. **Back to review** returns to the same card.
4. Select **Confirm three claims** to investigate. **Review warehouse reply** shows what happened to the missing units. Check the attached record and select **Add reply to case**. Do the same for the sales agreement.
5. **Review credits** shows 10 unshipped units × RM24 and 40 retained units × (RM24 − RM20). Approve the RM400 total only if the evidence supports it. Check the billing reply before applying the RM800 transfer to the remaining balance.
6. Read or edit the generated customer message. **Restore generated message** undoes edits. **Approve and send** records your exact message. Enter a closing reason, then check **Messages** and **Activity**.

The case tour shows where to find your next action, supporting records and other disputes. Select **?** → **Replay case tour** to see it again. The sun or moon icon changes the dashboard theme. Reloading keeps your choice. **New dispute** starts in dark mode without repeating a dismissed tour.

[![First visit with the example picker highlighted](tour.png)](tour.png)

## Build a case from the starting records

Choose **Explore available sample invoices** next to the message box. Pick a number and add your own description. For instance, if the invoice shows 25 units and the customer says only 23 arrived, what does the receipt support?

| Invoice | Units billed | Signed for | Unit price | Invoice total | Transfer on file |
| --- | ---: | ---: | ---: | ---: | --- |
| INV-D10 | 50 | 40 | RM24 | RM1,200 | RM800 · BANK-D10-wire |
| INV-D13 | 32 | 28 | RM15 | RM480 | None |
| INV-D14 | 18 | 18 | RM35 | RM630 | None |
| INV-D15 | 60 | 60 | RM12 | RM720 | RM720 · BANK-D15-wire |
| INV-D16 | 45 | 41 | RM22 | RM990 | None |
| INV-D17 | 80 | 70 | RM9 | RM720 | RM630 · BANK-D17-wire |
| INV-D18 | 25 | 25 | RM42 | RM1,050 | None |
| INV-D19 | 36 | 36 | RM25 | RM900 | RM500 · BANK-D19-wire |
| INV-D20 | 16 | 16 | RM55 | RM880 | RM880 · BANK-D20-wire |
| INV-D21 | 100 | 100 | RM8 | RM800 | RM700 · BANK-D21-wire |

The [invoice catalogue CSV](../phase10/invoices.csv) supplies these fictional quantities, prices, transfers and example messages. Fern builds a fresh database from the catalogue using [development CSV templates](../phase0/development/exports/) for invoices, dispatches and signed receipts. Where a transfer is shown, Fern also imports a bank record and payment advice. A transfer on file still requires verification and approval. Warehouse and sales records are independent of the complaint. Review each simulated reply before adding it. Billing can confirm only an approved correction.

## Ten messages to try

Choose an example in Fern or copy a message below. You can edit any example. Use **Review claims** for a single issue or a combined dispute. If the invoice or claim remains unclear, open **Review matches** and check the details before continuing. An unknown invoice needs a correction. In **Messages**, enter a customer follow-up with the correct number and the disputed details, then choose **Analyze follow-up**.

1. **Review claims** opens one card per issue. Compare the quote, invoice number and source record. A payment enquiry with **No matching transfer** shows the original invoice. **Confirm claim** starts the investigation. Any financial action requires separate approval.
2. Use **[Edit matches](review-matches.png)** to correct a suggestion. Check the invoice and line for each claim, then select **Confirm matches** when ready. Choose **Whole line** when the claim covers that entire line. Check payment references against the table above. Leave uncertain matches unresolved.
3. **[Review findings](review-findings.png)** — Check the figures and open the source records on each card. If a claim says **Awaiting evidence**, look for the assigned team and select **Preview request** when available. Review the wording before approving.

### 1. Full walkthrough

> Only forty arrived, sales agreed RM20 and we paid RM800. Please check all three. Invoice INV-D10.

Compare the three claims with their records and follow the steps above.

### 2. Delivery shortage

> Only 28 units arrived for INV-D13. Why were we billed for 32?

Check the four-unit gap. Ask the warehouse for evidence before issuing a credit.

### 3. Price check

> We agreed to RM30 per unit for INV-D14. Can you check the billed price?

The invoice says RM35. Ask sales for the accepted terms before changing the rate.

### 4. Full payment

> We paid RM720 for INV-D15. Can you match the transfer to this invoice?

The cleared transfer covers all 60 units at RM12. Check the reference before applying it.

### 5. Delivery and pricing

> Only 41 units arrived on INV-D16 and sales quoted RM19 each. Please check both.

Check which units arrived and request the accepted price for those units.

### 6. Payment and delivery

> We paid RM630 for INV-D17 and only 70 units arrived. Can you check the shortage?

Compare the 70 units signed for with the 80 billed. Check the transfer against the outstanding balance.

### 7. Conflicting receipt

> We only signed for 23 units on INV-D18. What does the delivery receipt say?

The receipt records 25 units. Review that difference with the customer before offering a correction.

### 8. Partial payment

> We paid RM500 towards INV-D19. How much is still outstanding?

The RM500 transfer is smaller than the RM900 bill. After the clerk approves RM500, RM400 remains due. The payment enquiry can be resolved while the invoice remains outstanding.

### 9. Transfer reference

> Please match bank transfer BANK-D20-wire to INV-D20.

Match the reference, invoice number and RM880 amount against the bank record and payment advice.

### 10. Pricing and payment

> We paid RM700 for INV-D21 based on the agreed rate of RM7 per unit. Please verify both.

The invoice shows RM8 per unit. Verify the claimed RM7 rate before treating RM700 as full payment.

## Pick up where you left off

Open **My cases** and select a card. Each dispute has its own history. Selecting the unchanged **Full walkthrough** again offers **Resume dispute**. Cases in the same visit share invoice records, so separate invoices are best for independent trials. When evidence is missing, send an interim update and leave the case open.

Hosted cases expire after 30 minutes of inactivity or a service restart. Each visit allows ten AI calls, including replies and retries. Opening the tour, browsing invoices and revisiting cases use no calls. If an analysis fails, check the message and try **Ask the agent again** when calls are available.
