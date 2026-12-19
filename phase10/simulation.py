"""Department records are released only for current, confirmed investigations."""
import csv
import json
import os
from pathlib import Path

from fastapi import HTTPException

from desk.communication import issue_facts, money
from desk.delivery_workflow import quarantined_refs
from desk.domain import payments
from desk.domain.delivery import WAREHOUSE_RECORD
from desk.evidence import Inventory
from desk.intake import Envelope, fingerprint, receive, revision
from phase10.fixtures import SCOPE, catalogue, checkpoint_id, export


def policies():
    with Path(__file__).with_name("departments.csv").open(encoding="utf-8", newline="") as source:
        return {row["invoice"]: row for row in csv.DictReader(source)}


def ledger(db, args, inventory, facts):
    """Include earlier postings even when this complaint has no payment claim."""
    invoices = {i["invoice"] for i in facts}
    if len(invoices) == 1 and None not in invoices:
        issue = dict(id="", invoice=invoices.pop(), coverage=None, provisional=True)
        totals = payments.assess(db, args, issue, inventory, quarantined_refs(db, args[:2]))
        if totals["balance_sen"] is not None:
            return {k: totals[k] for k in ("credit_sen", "applied_sen", "balance_sen")}


def available(db, args, inventory, facts):
    """Return eligible request kinds, not the future documents."""
    if args[:2] != SCOPE or not facts or any(i["pending"] for i in facts):
        return {}
    invoices = {i["invoice"] for i in facts}
    if len(invoices) != 1:
        return {}
    invoice = invoices.pop()
    checkpoint = args[2] == checkpoint_id(db, SCOPE)
    known = {r["invoice"]: r for r in catalogue()}
    if checkpoint:
        if invoice != "INV-D11":
            return {}
    elif invoice not in known:
        return {}
    bills = [b for (number, _), b in inventory.bills.items() if number == invoice]
    if len(bills) != 1:
        return {}
    bill = bills[0]
    if (bill["workspace"], bill["account"]) != SCOPE:
        return {}
    policy = policies().get(invoice, {})
    options = {}
    for issue in facts:
        finding = issue["finding"]
        if finding.get("invoice") != invoice or finding.get("line") != issue["line"]:
            continue
        if issue["category"] != "payment" and (issue["provisional"] or issue["line"] != bill["line"]):
            continue
        if finding.get("remedy") and finding.get("state") == "Awaiting completion":
            row = db.exec_driver_sql("""SELECT approved FROM remedy WHERE w=? AND a=? AND id=?
                AND invoice=? AND line=? AND state='staged' AND kind='credit'""",
                (*SCOPE, finding["remedy"], invoice, bill["line"])).scalar()
            if row:
                approved = json.loads(row)
                if (approved["complaint"] == args[2] and approved["issue"] == issue["id"]
                        and approved["effect"] == finding["approved_effect"]):
                    options["billing"] = bill, approved["effect"]
            continue
        if checkpoint or not (finding.get("action") == "request" or finding.get("request")):
            continue
        target = finding.get("target")
        owner = finding["owner"]
        if (issue["category"] == "delivery" and owner == "warehouse"
                and finding["effect"].get("record") == WAREHOUSE_RECORD
                and finding["signed"] == known[invoice]["signed"]
                and finding["billed"] == known[invoice]["billed"]
                and target in inventory.dispatches and finding["unverified"] > 0
                and all(d["line"] == bill["line"] for d in inventory.dispatches[target])):
            if policy.get("warehouse") == "short":
                options["shortage"] = bill, finding
                if os.getenv("DESK_ROUTER") == "fixed" and policy.get("practice") == "transit":
                    options["transit"] = bill, finding
            elif policy.get("warehouse") == "transit":
                options["transit"] = bill, finding
        elif (issue["category"] == "price" and owner == "sales" and target == bill["order"]
              and not finding["candidates"] and policy.get("accepted_unit_sen")):
            options["terms"] = bill, int(policy["accepted_unit_sen"])
        elif (issue["category"] == "payment" and owner == "finance" and target == invoice
              and finding["effect"].get("record", "").startswith("Supply invoice-linked remittance")
              and not finding.get("transfers") and known[invoice]["transfer_sen"] is None
              and not any(s["current"] and s["kind"] == "finance_search" and s["fields"]["invoice"] == invoice
                          for s in inventory.sources.values())):
            options["finance"] = bill, None
    return options


def sample_reply(db, args, kind):
    inventory = Inventory(db, args[:2])
    option = available(db, args, inventory, issue_facts(db, args)).get(kind)
    if not option:
        raise HTTPException(409, "No matching open request or approved credit. Refresh the case.")
    bill, data = option
    invoice, line = bill["invoice"], bill["line"]
    suffix = invoice.removeprefix("INV-")
    if kind == "billing":
        sender, adapter = "billing", "billing_completion"
        parts = data.get("components") or [data["component"]]
        reference = data["remedy"]
        fields = dict(invoice=invoice, remedy=reference, external_id="posted-" + reference, status="posted",
                      components=json.dumps(parts), total_sen=data["amount_sen"])
        text = f"Billing posted the approved credit of {money(data['amount_sen'])} on {invoice}, line {line}."
    elif kind == "terms":
        sender, adapter = "sales", "agreement"
        reference = suffix + "-terms"
        fields = dict(agreement_id=reference, order=bill["order"], line=line, sku=bill["sku"],
                      unit="box", currency="MYR", min_boxes=1, max_boxes=200,
                      effective_from="2026-11-01", effective_to="2026-11-30",
                      acceptance=suffix + "-signed-terms", unit_sen=data, terms="flat net no tax or discount",
                      supersedes_id="")
        text = f"Sales confirmed {money(data)} per unit for {invoice}, line {line}. Accepted terms attached."
    elif kind == "finance":
        sender, adapter = "finance", "finance_search"
        reference = suffix + "-search"
        fields = dict(invoice=invoice, currency="MYR", candidate_count=0, scope_account=SCOPE[1],
                      result="No linked transfer. Request bank reference and remittance.")
        text = f"Finance found no transfer for {invoice}. Please obtain the bank reference and remittance."
    elif kind == "transit":
        sender, adapter = "warehouse", "dispatch"
        reference = suffix + "-dock"
        fields = dict(order=bill["order"], line=line, sku=bill["sku"], shipment=data["target"],
                      unit="box", ship_date="2026-11-17", dispatched_boxes=data["billed"], final="yes")
        text = f"All {data['billed']} units left the depot for {invoice}. Carrier proof is still outstanding."
    else:
        sender, adapter = "warehouse", "fulfillment"
        reference = suffix + "-tail"
        fields = dict(shipment=data["target"], line=line, coverage=reference, unit="box", final="yes",
                      unshipped_boxes=data["unverified"], disposition="permanently unshipped")
        text = f"Warehouse confirmed {data['unverified']} units never shipped on {invoice}, line {line}."
    record = dict(adapter=adapter, export=adapter + ".csv",
                  fields=dict(source_id=adapter + "-" + reference, version=2 if kind == "transit" else 1,
                              workspace=SCOPE[0], **fields))
    return Envelope(sender=sender, message_id=f"department-{args[2]}-{kind}-{reference}",
                    thread_ref=args[2], text=text, attachments=[export(record)])


def add_reply(db, args, kind, decision, operator):
    # The browser returns only the reviewed identity, digest and revision. Never trust upload bytes.
    prior = db.exec_driver_sql("""SELECT digest,receipt FROM intake_receipt WHERE w=? AND a=? AND complaint=?
        AND mailbox='demo' AND external_id=?""", (*args, decision.message_id)).first()
    if prior and prior.digest == decision.digest and decision.message_id.startswith(f"department-{args[2]}-{kind}-"):
        return json.loads(prior.receipt)
    if revision(db, args) != decision.expected_revision:
        raise HTTPException(409, "Evidence changed. Review the current reply.")
    event = sample_reply(db, args, kind)
    if event.message_id != decision.message_id or fingerprint(event) != decision.digest:
        raise HTTPException(409, "Reply changed. Review the current attachment.")
    return receive(db, args[:2], event, operator)
