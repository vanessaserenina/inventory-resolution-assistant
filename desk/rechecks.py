"""Durable issue invalidation and coalescing inside the source writer's transaction."""
from collections import defaultdict
import hashlib
import json

from .audit import record_event


def schedule(db, scope, inventory, advanced, conflicts):
    sql = db.exec_driver_sql
    inputs = defaultdict(list)
    receipt_keys = defaultdict(set)
    finance = {"allocation","ledger_entry","transfer","remittance"}
    for ref, source in inventory.sources.items():
        if not source["current"] or ref in inventory.copies:
            continue
        f, kind = source["fields"], source["kind"]
        stamp = (ref,ref in conflicts)
        for invoice in {i for i,_ in inventory.match(source)[0]} | ({f["invoice"]} if f.get("invoice") else set()):
            inputs["invoice",invoice].append(stamp)
        if kind == "allocation_receipt":
            for field in ("request_key", "receipt_id"):
                key = (field, f[field])
                receipt_keys[f["invoice"]].add(key)
                inputs[key].append(stamp)
        if kind in finance:
            inputs["currency","MYR"].append(stamp)
            if f.get("transfer_id"):
                inputs["transfer",f["transfer_id"]].append(stamp)
        if kind in ("agreement","amendment"):
            inputs["agreement",f["order"]].append(stamp)
    for invoice,rev in sql("SELECT id,revision FROM invoice WHERE w=? AND a=?",scope):
        inputs["invoice",invoice].append(("invoice revision",rev))
    for invoice,transfer,origin in sql("SELECT invoice,transfer_id,origin_action FROM payment_allocation WHERE w=? AND a=?",scope):
        for k in (("invoice",invoice),("transfer",transfer),("currency","MYR")):
            inputs[k].append(("application",origin))
    for invoice,remedy,state in sql("SELECT invoice,id,state FROM remedy WHERE w=? AND a=?",scope):
        inputs["invoice",invoice].append((remedy,state))
    issues = sql("""SELECT DISTINCT i.* FROM issue i JOIN complaint_issue c ON (i.w,i.a,i.id)=(c.w,c.a,c.issue)
        WHERE i.w=? AND i.a=?""",scope).mappings().all()
    for i in issues:
        if i["category"] in ("delivery","price") and i["invoice"]:
            inputs["invoice",i["invoice"]].append(("claim",i["id"]))
    def signature(key):
        return hashlib.sha256(json.dumps(sorted(inputs[key])).encode()).hexdigest()
    signatures = {key:signature(key) for key in list(inputs)}
    for i in issues:
        keys = set()
        if i["invoice"]:
            keys.add(("invoice",i["invoice"]))
        if i["category"] == "payment":
            keys.update(receipt_keys[i["invoice"]])
            transfers = {f["transfer_id"] for f in inventory.finance
                         if f.get("transfer_id") and f["invoice"] == i["invoice"]}
            keys.update(("transfer",transfer) for transfer in transfers)
            if not transfers or i["provisional"]:
                keys.add(("currency","MYR"))
        elif bill := inventory.bills.get((i["invoice"],i["line"])):
            keys.add(("agreement",bill["order"]))
        issue_key = (*scope,i["id"])
        old = {(k,t):s for k,t,s in sql("SELECT kind,target,signature FROM issue_dependency WHERE w=? AND a=? AND issue=?",issue_key)}
        current = {key:signatures.get(key,"empty") for key in keys}
        if old == current:
            continue
        sql("DELETE FROM issue_dependency WHERE w=? AND a=? AND issue=?",issue_key)
        for (kind,target),stamp in current.items():
            sql("INSERT INTO issue_dependency VALUES (?,?,?,?,?,?)",(*scope,kind,target,i["id"],stamp))
        if not old:
            continue
        sql("UPDATE issue SET revision=revision+1 WHERE w=? AND a=? AND id=?",issue_key)
        sql("""INSERT INTO issue_recheck VALUES (?,?,?,?) ON CONFLICT(w,a,issue)
            DO UPDATE SET target_revision=excluded.target_revision""",(*issue_key,i["revision"]+1))
        for case in sql("SELECT complaint FROM complaint_issue WHERE w=? AND a=? AND issue=?",issue_key).scalars():
            if case not in advanced:
                record_event(db,dict(w=scope[0],a=scope[1]),case,"recheck_queued","dependency rules",
                             dict(issue=i["id"],target_revision=i["revision"]+1),material=True)
                advanced.add(case)


def drain_one(engine):
    from .delivery_workflow import refresh_findings
    from .evidence import Inventory
    with engine.begin() as db:
        sql = db.exec_driver_sql
        sql("BEGIN IMMEDIATE")
        row = sql("""SELECT q.w,q.a,q.issue,q.target_revision,i.revision,i.category FROM issue_recheck q JOIN issue i
            ON (i.w,i.a,i.id)=(q.w,q.a,q.issue) ORDER BY q.target_revision,q.issue LIMIT 1""").first()
        if not row:
            return False
        scope = (row.w,row.a)
        if row.target_revision != row.revision:
            sql("UPDATE issue_recheck SET target_revision=? WHERE w=? AND a=? AND issue=?",
                (row.revision,*scope,row.issue))
            return True
        refresh_findings(db,scope,Inventory(db,scope),set(),row.category=="payment",only=row.issue)
        sql("DELETE FROM issue_recheck WHERE w=? AND a=? AND issue=? AND target_revision=?",
            (*scope,row.issue,row.target_revision))
        return True
