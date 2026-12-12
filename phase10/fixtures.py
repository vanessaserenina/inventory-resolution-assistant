"""Fictional starting records for the invoice catalogue and a separate QA checkpoint."""
import csv
import io
import json
from pathlib import Path

from fastapi import HTTPException

from desk.intake import Envelope, ImportRequest, import_csv, receive, revision
from desk.issues import Split, confirm_split
from desk.seed import ACCOUNT, OPERATOR, WORKSPACE
from phase0.replay import DEV, catalog, read

SCOPE = WORKSPACE, ACCOUNT
CHECKPOINT = "demo-confirmed-shortage"
OPENING_ID = "demo-compound-opening"


def events(fixture):
    return read(DEV / "threads" / f"{fixture}.json")["events"]


def export(record, **overrides):
    fields = {**record["fields"], "account": ACCOUNT, **overrides}
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    writer.writerow(fields)
    return dict(adapter=record["adapter"], filename=record["export"], content=output.getvalue())


def catalogue():
    with Path(__file__).with_name("invoices.csv").open(encoding="utf-8", newline="") as source:
        return [dict(invoice=row["invoice"], focus=row["focus"], message=row["message"],
                     billed=int(row["billed"]), signed=int(row["signed"]),
                     unit_sen=int(row["unit_rm"]) * 100,
                     transfer_sen=int(row["transfer_rm"]) * 100 if row["transfer_rm"] else None)
                for row in csv.DictReader(source)]


def starter_exports(records):
    """Give each invoice independent source, order, shipment, receipt and payment IDs."""
    for row in catalogue():
        suffix = row["invoice"].removeprefix("INV-")
        for ref in events("D10")[0]["source_refs"]:
            record = records[ref]
            if record["adapter"] in ("transfer", "remittance") and row["transfer_sen"] is None:
                continue
            values = dict(billed_boxes=row["billed"], unit_sen=row["unit_sen"],
                          dispatched_boxes=row["signed"], accepted_boxes=row["signed"],
                          received_sen=row["transfer_sen"], amount_sen=row["transfer_sen"])
            yield export(record, **{k: values.get(k, v.replace("D10", suffix))
                                    for k, v in record["fields"].items() if k != "account"})


def prepare(engine):
    """Populate a new, unpublished demo database using ordinary intake and clerk decisions."""
    records = catalog(DEV)
    checkpoint = [export(records[ref]) for ref in events("D11")[0]["source_refs"]]
    for file in [*starter_exports(records), *checkpoint]:
        with engine.begin() as db:
            import_csv(db, SCOPE, ImportRequest(**file), OPERATOR)

    # The saved example already has a clerk-confirmed split. Never queue model
    # calls for its three historical messages when a visitor opens the app.
    opening, sales, warehouse = events("D11")[:3]
    with engine.begin() as db:
        receipt = receive(db, SCOPE, Envelope(message_id=opening["message_id"], thread_ref=CHECKPOINT,
                          sender="customer", text=opening["text"]), OPERATOR, queue_interpretation=False)
    case_args = (*SCOPE, receipt["case_id"])
    for event in (sales, warehouse):
        with engine.begin() as db:
            receive(db, SCOPE, Envelope(message_id=event["message_id"], thread_ref=CHECKPOINT,
                    sender=event["sender"], text=event["text"],
                    attachments=[export(records[ref]) for ref in event["source_refs"]]), OPERATOR,
                    queue_interpretation=False)
    with engine.begin() as db:
        claims = [dict(category=kind, span=opening["text"], invoice="INV-D11",
                       line="PO-D11-1", coverage="Whole line") for kind in ("delivery", "price")]
        claims.append(dict(category="payment", span=opening["text"], invoice="INV-D11",
                           reference="BANK-D11-wire"))
        confirm_split(db, case_args, Split(message=receipt["receipt_id"], request_key=CHECKPOINT,
                      expected_revision=revision(db, case_args), claims=claims), OPERATOR)


def checkpoint_id(db, scope):
    return db.exec_driver_sql("SELECT complaint FROM conversation_ref WHERE w=? AND a=? AND kind='thread' AND ref=?",
                              (*scope, CHECKPOINT)).scalar_one()


def guide_records(inventory, case):
    """Summarize only originals already inspectable by this case, never account-wide imports."""
    refs = {s["ref"] for s in case["sources"] if s["status"] == "accepted"}
    # After confirmation a follow-up can inspect other candidates. Only show
    # the linked records so a late interpretation cannot change the active bill.
    for run in ([] if case["issues"] else case["runs"]):
        if run["status"] == "completed" and run["facts_revision"] == case["facts_revision"]:
            inspection = (run["result"] or {}).get("inspection") or {}
            refs.update(inspection.get("refs", []))
    records = []
    for ref in sorted(refs):
        source = inventory.sources.get(ref)
        if source and source["current"]:
            fields = source["fields"]
            records.append(dict(ref=ref, kind=source["kind"], role=source["role"],
                                **{k: fields[k] for k in ("invoice", "line", "reference", "remittance",
                                    "unit_sen", "amount_sen", "received_sen", "billed_boxes") if k in fields}))
    return records


def sample_reply(db, scope, case_id, kind):
    fixture = "D11" if case_id == checkpoint_id(db, scope) else "D10"
    if fixture == "D10" and not db.exec_driver_sql(
            "SELECT 1 FROM intake_receipt WHERE w=? AND a=? AND complaint=? AND external_id=?",
            (*scope, case_id, OPENING_ID)).first():
        raise HTTPException(404, "Open the demo complaint first.")
    records = catalog(DEV)
    thread = events(fixture)
    if kind == "billing":
        row = db.exec_driver_sql("""SELECT f.body FROM delivery_finding f JOIN complaint_issue c
            USING(w,a,complaint,issue) JOIN issue i ON (i.w,i.a,i.id)=(c.w,c.a,c.issue)
            WHERE f.w=? AND f.a=? AND f.complaint=? AND i.category='delivery'
            ORDER BY f.seq DESC LIMIT 1""", (*scope, case_id)).scalar()
        remedy = json.loads(row or "{}").get("remedy")
        if not remedy:
            raise HTTPException(409, "Approve the reconciliation before loading billing completion.")
        event = thread[4]
        record = records[event["source_refs"][0]]
        parts = json.loads(record["fields"]["components"])
        for part in parts:
            part["component_id"] = remedy + "-" + part["reason"]
        attachment = export(record, remedy=remedy, components=json.dumps(parts))
    elif fixture == "D10" and kind == "transit":
        # A later warehouse export corrects the dispatched total. Receiving still signed for 40.
        record = records["dispatch-D10-dock@1"]
        transit = records["dispatch-D12-dock@1"]["fields"]
        attachment = export(record, version="2", **{key: transit[key] for key in
                            ("dispatched_boxes", "final")})
        event = {**events("D12")[1], "message_id": "operator-D10-transit"}
    elif fixture == "D10" and kind in ("shortage", "terms"):
        event = thread[1 if kind == "shortage" else 2]
        attachment = export(records[event["source_refs"][0]])
    else:
        raise HTTPException(404)
    wording = {"shortage": "We confirmed that 10 units were never shipped on this order.",
               "terms": "The agreed price is RM20 for each of the 40 units the customer kept."}
    return dict(message_id=event["message_id"], sender=event["sender"], text=wording.get(kind, event["text"]),
                attachments=[attachment])
