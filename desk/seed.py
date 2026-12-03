"""Install the first development checkpoint for two accounts in one transaction."""
import json
import csv

from phase0.replay import DEV, catalog, read, snapshot

from .db import engine_for_demo
from .audit import record_event
from .intake import Envelope, canonical, fingerprint
from .delivery_workflow import refresh_account

WORKSPACE = "Fern Distribution"
OPERATOR = "Demo AR clerk"
ACCOUNT = "AC-D01"
ROLES = {"invoice": "billing", "dispatch": "warehouse", "receipt": "receiving"}


def enrich_checkpoint(db, case):
    """Recover the exact v1 fixture rows without inventing a historical receipt time."""
    args = (WORKSPACE, "AC-" + case, case)
    sql = db.exec_driver_sql
    msg = sql("""SELECT id,sender,body FROM message WHERE w=? AND a=? AND complaint=?
                 AND id=?""", (*args,case+"-M1")).first()
    if not msg:
        return
    event = Envelope(message_id=msg.id, thread_ref=case, sender=msg.sender, text=msg.body)
    receipt = dict(receipt_id=msg.id, case_id=case, message_id=msg.id,
                   facts_revision=1, received=None, attachments=[])
    sql("""INSERT OR IGNORE INTO intake_receipt
        (w,a,mailbox,external_id,complaint,message,digest,receipt,thread_ref,request_ref,received)
        VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (*args[:2],event.mailbox,msg.id,case,msg.id,fingerprint(event),canonical(receipt),case,None,None))
    sql("INSERT OR IGNORE INTO conversation_ref VALUES (?,?,?,?,?)", (*args[:2],"thread",case,case))
    sql("""INSERT OR IGNORE INTO case_line SELECT c.w,c.a,c.complaint,i.invoice,i.line
        FROM complaint_issue c JOIN issue i ON (i.w,i.a,i.id)=(c.w,c.a,c.issue)
        WHERE c.w=? AND c.a=? AND c.complaint=?""", args)
    for sid,version,kind,locator,body in sql("""SELECT id,version,kind,locator,body FROM source_version
            WHERE w=? AND a=?""", args[:2]):
        if kind not in ROLES:
            continue
        name, number = locator.rsplit("#", 1)
        if name != kind + ".csv":
            continue
        lines = (DEV/"exports"/name).read_bytes().decode().splitlines(keepends=True)
        row = lines[int(number)-1]
        if next(csv.DictReader([lines[0],row])) != json.loads(body):
            raise ValueError(f"Development checkpoint differs from stored source {sid}@{version}")
        sql("INSERT OR IGNORE INTO provenance VALUES (?,?,?,?,?,?,?,?,?,?)",
            (*args[:2],sid,version,name,int(number),lines[0],row,"development-seed/1",None))


def seed():
    records = catalog(DEV)
    engine = engine_for_demo()
    with engine.begin() as db:
        db.exec_driver_sql("BEGIN IMMEDIATE")
        def insert(table, **fields):
            names = ",".join(fields)
            marks = ",".join("?" for _ in fields)
            db.exec_driver_sql(f"INSERT INTO {table} ({names}) VALUES ({marks})", tuple(fields.values()))

        db.exec_driver_sql("INSERT INTO workspace VALUES (?,?) ON CONFLICT(w) DO NOTHING",
                           (WORKSPACE, OPERATOR))
        for case in ("D01", "D03"):
            checkpoint = snapshot(read(DEV / "threads" / f"{case}.json"), records, 1)
            account = checkpoint["account"]
            scope = dict(w=WORKSPACE, a=account)
            if db.exec_driver_sql("SELECT 1 FROM complaint WHERE w=? AND a=? AND id=?",
                                  (WORKSPACE, account, case)).first():
                continue
            insert("customer", **scope)
            insert("complaint", **scope, id=case, owner=OPERATOR)
            msg = checkpoint["messages"][0]
            insert("message", **scope, complaint=case, id=msg["message_id"],
                   sender=msg["sender"], body=msg["text"])
            by_kind = {}
            for ref, record in checkpoint["records"].items():
                fields = record["fields"]
                assert fields["workspace"] == WORKSPACE and fields["account"] == account
                kind = record["adapter"]
                by_kind[kind] = fields
                identity = dict(id=fields["source_id"], version=int(fields["version"]))
                insert("source_version", **scope, **identity, kind=kind, role=ROLES[kind],
                       locator=f'{record["export"]}#{record["row"]}', body=json.dumps(fields))
                insert("current_source", **scope, **identity)
                insert("evidence_link", **scope, complaint=case, source=identity["id"], version=identity["version"])
            bill = by_kind["invoice"]
            insert("invoice", **scope, id=bill["invoice"], currency=bill["currency"])
            insert("invoice_line", **scope, invoice=bill["invoice"], id=bill["line"], sku=bill["sku"],
                   boxes=int(bill["billed_boxes"]), unit_sen=int(bill["unit_sen"]))
            shipment = by_kind["dispatch"]["shipment"]
            insert("shipment", **scope, id=shipment, invoice=bill["invoice"], line=bill["line"])
            insert("issue", **scope, id=case+"-delivery", category="delivery", coverage=shipment,
                   invoice=bill["invoice"], line=bill["line"], owner=OPERATOR)
            insert("complaint_issue", **scope, complaint=case, issue=case+"-delivery")
            insert("claim", **scope, complaint=case, message=msg["message_id"], position=0,
                   span=msg["text"], issue=case+"-delivery")
            insert("run", **scope, complaint=case, id="seed-1", operation="load_checkpoint",
                   facts_revision=1, status="completed")
            record_event(db, scope, case, "checkpoint_loaded", "development seed",
                         dict(message=msg["message_id"], sources=list(checkpoint["records"]),
                              issue=case+"-delivery", run="seed-1", invoice_revision=1, issue_revision=1),
                         material=False)
            enrich_checkpoint(db, case)
            refresh_account(db,(WORKSPACE,account))
    engine.dispose()


if __name__ == "__main__":
    seed()
