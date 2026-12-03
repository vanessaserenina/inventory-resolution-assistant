"""Clerk-confirmed, message-local claims linked to account-scoped investigations."""
import json
import uuid

from fastapi import HTTPException
from pydantic import Field

from .adapters import Payload
from .audit import record_event
from .evidence import Inventory, evidence_view, link_evidence, sync_case, verified_payment
from .intake import canonical, fingerprint, revision
from .routing import Category
from .delivery_workflow import refresh_account


class Selection(Payload):
    category: Category
    span: str = Field(min_length=1)
    invoice: str | None = None
    line: str | None = None
    coverage: str | None = None
    reference: str | None = None


class Split(Payload):
    expected_revision: int = Field(ge=1)
    request_key: str = Field(min_length=1,max_length=128)
    message: str
    claims: list[Selection] = Field(max_length=100)


def coverage_choices(inventory):
    choices = {key:{"Whole line"} for key in inventory.bills}
    for source in inventory.sources.values():
        if source["current"] and source["kind"] in ("dispatch","receipt","fulfillment"):
            lines, _ = inventory.match(source)
            if len(lines)==1:
                fields = source["fields"]
                choices[next(iter(lines))].add(fields["shipment"])
                if fields.get("coverage"):
                    choices[next(iter(lines))].add(fields["coverage"])
    return choices


def confirm_split(db,args,split,operator):
    sql = db.exec_driver_sql
    sql("BEGIN IMMEDIATE")
    current = revision(db,args)
    digest = fingerprint(split)
    old = sql("SELECT complaint,digest,receipt FROM split_receipt WHERE w=? AND a=? AND request_key=?",
              (*args[:2],split.request_key)).first()
    if old:
        if (old.complaint,old.digest)!=(args[2],digest):
            raise HTTPException(409,"Request key already used for a different decision.")
        return json.loads(old.receipt)
    if split.expected_revision!=current:
        raise HTTPException(409,"Facts changed. Refresh before confirming issues.")
    margs = (*args,split.message)
    body = sql("SELECT body FROM message WHERE w=? AND a=? AND complaint=? AND id=?",margs).scalar()
    if body is None:
        raise HTTPException(404,"Message not found.")
    if any(not c.span.strip() or c.span not in body for c in split.claims):
        raise HTTPException(422,"Copy each claim span from the original message.")
    inventory = Inventory(db,args[:2])
    coverages = coverage_choices(inventory)
    invoices = {i for i,_ in inventory.bills}
    previous = list(sql("""SELECT c.span,c.reference,i.* FROM claim c JOIN issue i ON
        (i.w,i.a,i.id)=(c.w,c.a,c.issue) WHERE c.w=? AND c.a=? AND c.complaint=? AND c.message=?
        ORDER BY c.position""",margs).mappings())
    edit = db.begin_nested()
    sql("DELETE FROM claim WHERE w=? AND a=? AND complaint=? AND message=?",margs)
    issues, decisions, used = [], [], set()
    for pos,c in enumerate(split.claims):
        if c.invoice is not None and c.invoice not in invoices:
            raise HTTPException(422,"Choose an invoice from this account.")
        if c.line is not None and (c.invoice,c.line) not in inventory.bills:
            raise HTTPException(422,"Choose a line on this invoice.")
        if c.category=="payment":
            if c.line or c.coverage:
                raise HTTPException(422,"Payment scope is invoice-wide.")
            coverage, records = verified_payment(db,args[:2],inventory,c.invoice,c.reference)
            for f in records:
                link_evidence(db,args,{"id":f["source_id"],"version":int(f["version"])})
            if c.invoice:
                for src in inventory.sources.values():
                    if src["current"] and src["kind"]=="invoice" and src["fields"]["invoice"]==c.invoice:
                        link_evidence(db,args,src)
        else:
            coverage = c.coverage
            if c.reference or (coverage and coverage not in coverages.get((c.invoice,c.line),set())):
                raise HTTPException(422,"Select identified coverage on this line.")
        provisional = not coverage
        key = (c.category,c.invoice,c.line,coverage)
        issue = None
        if provisional:
            issue = next((row["id"] for row in previous if row["id"] not in used and row["provisional"]
                          and (row["category"],row["invoice"],row["line"],row["span"],row["reference"])
                          == (c.category,c.invoice,c.line,c.span,c.reference)),None)
        else:
            issue = sql("""SELECT id FROM issue WHERE w=? AND a=? AND category=? AND invoice=?
                AND line IS ? AND coverage=? AND provisional=0""",(*args[:2],*key)).scalar()
        if not issue:
            issue = "I-"+uuid.uuid4().hex
            sql("""INSERT INTO issue(w,a,id,category,invoice,line,coverage,provisional,owner)
                VALUES (?,?,?,?,?,?,?,?,?)""", (*args[:2],issue,*key,int(provisional),operator))
        used.add(issue)
        sql("INSERT OR IGNORE INTO complaint_issue VALUES (?,?,?,?)",(*args,issue))
        sql("INSERT INTO claim VALUES (?,?,?,?,?,?,?,?)",(*margs,pos,c.span,issue,c.reference))
        decisions.append({**c.model_dump(),"issue":issue,"provisional":provisional,"identity":coverage})
        owner = sql("SELECT owner FROM issue WHERE w=? AND a=? AND id=?",(*args[:2],issue)).scalar_one()
        issues.append(dict(id=issue,owner=owner,provisional=provisional))
    removed = {row["id"] for row in previous}-used
    if any(row["id"] in removed and row["effect_state"]!="none" for row in previous):
        edit.rollback()
        reason = "A staged or posted issue requires clerk review before removal."
        record_event(db,dict(w=args[0],a=args[1]),args[2],"issue_removal_review",operator,
                     {"message":split.message,"issues":sorted(removed),"reason":reason},material=False)
        receipt = dict(status="needs_review",reason=reason,facts_revision=current)
        sql("INSERT INTO split_receipt VALUES (?,?,?,?,?,?)",
            (*args[:2],split.request_key,args[2],digest,canonical(receipt)))
        return receipt
    edit.commit()
    for issue in removed:
        sql("""DELETE FROM complaint_issue WHERE w=? AND a=? AND complaint=? AND issue=?
            AND NOT EXISTS (SELECT 1 FROM claim WHERE w=? AND a=? AND complaint=? AND issue=?)""",
            (*args,issue,*args,issue))
    sync_case(db,args,inventory)
    findings = evidence_view(db,args,inventory)["findings"]
    old_claims = [(r["id"],r["span"],r["reference"]) for r in previous]
    new_claims = [(d["issue"],d["span"],d["reference"]) for d in decisions]
    record_event(db,dict(w=args[0],a=args[1]),args[2],"issues_confirmed",operator,
                           {"message":split.message,"claims":decisions,"findings":findings},
                           material=old_claims!=new_claims)
    refresh_account(db,args[:2],[args[2]] if old_claims!=new_claims else [])
    for entry in issues:
        entry["owner"] = sql("SELECT owner FROM issue WHERE w=? AND a=? AND id=?",
                             (*args[:2],entry["id"])).scalar_one()
    receipt = dict(issues=issues,facts_revision=revision(db,args))
    sql("INSERT INTO split_receipt VALUES (?,?,?,?,?,?)",(*args[:2],split.request_key,args[2],digest,canonical(receipt)))
    return receipt
