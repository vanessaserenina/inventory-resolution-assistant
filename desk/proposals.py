"""Versioned clerk previews and exactly-once decisions in the simulated workspace."""
import hashlib
import json
import os
import uuid
from typing import Literal

from fastapi import HTTPException
from pydantic import Field

from .adapters import Payload
from .delivery_workflow import audit_issue, current_finding, parents, refresh_account
from .domain import payments
from .delivery_workflow import quarantined_refs
from .evidence import Inventory, evidence_view
from .intake import canonical, revision


class Prepare(Payload):
    issue: str
    expected_revision: int = Field(ge=1)


class Reconcile(Payload):
    issues: list[str] = Field(min_length=2,max_length=2)
    line: str = Field(min_length=1)
    expected_revision: int = Field(ge=1)


class Version(Payload):
    expected_revision: int = Field(ge=1)
    version: int = Field(ge=1)
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")


class Edit(Version):
    wording: Literal["standard","courteous"]


class Decision(Version):
    request_key: str = Field(min_length=1,max_length=128)
    decision: Literal["approve","reject"]


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def preview(db,args,issue_id,proposal_id,wording, *, bundle_request=False):
    issue = db.exec_driver_sql("""SELECT i.* FROM issue i JOIN complaint_issue c
        ON (i.w,i.a,i.id)=(c.w,c.a,c.issue) WHERE c.w=? AND c.a=? AND c.complaint=?
        AND c.issue=? AND i.category IN ('delivery','price','payment')""", (*args,issue_id)).mappings().first()
    if not issue:
        raise HTTPException(404,"Linked investigation not found.")
    if db.exec_driver_sql("SELECT 1 FROM issue_recheck WHERE w=? AND a=? AND issue=?",(*args[:2],issue_id)).first():
        raise HTTPException(409,"Recheck pending. Review the refreshed finding before preparing an action.")
    inventory = Inventory(db,args[:2])
    finding = current_finding(db,args,issue,inventory,evidence_view(db,args,inventory,business=True))
    action = finding["action"]
    if not action:
        if bundle_request:
            raise HTTPException(409,f'{finding["owner"]}: {finding["reason"]}')
        raise HTTPException(409,finding["reason"])
    if bundle_request and action != "reconcile":
        raise HTTPException(409,f'{finding["owner"]}: {finding["reason"]}')
    effect = finding["effect"].copy()
    target = finding["target"]
    invoice, line = issue["invoice"],issue["line"]
    recipient = finding["owner"]
    pricing = issue["category"] == "price"
    if action == "review_outcome":
        text = f"Confirm after checking the disputed {issue['category']} outcome for {invoice} against the linked records."
        if wording == "courteous":
            text = "Please review the customer's follow-up. " + text
        return dict(workspace=args[0],account=args[1],complaint=args[2],issue=issue_id,invoice=invoice,line=line,
                    policy="outcome-review/1",action=action,recipient="AR clerk",owner=recipient,wording=wording,
                    text=text,effect=effect,sources=finding["sources"],basis=finding.get("basis") or finding.get("groups"),
                    completion=finding.get("completion"),facts_revision=revision(db,args))
    if action == "reconcile":
        effect["remedy"] = proposal_id
        effect["components"] = [dict(part,component_id=proposal_id+"-"+part["reason"]) for part in effect["components"]]
        text = finding["reason"]
        if wording == "courteous":
            text = "Please review the linked correction. " + text
        return dict(workspace=args[0],account=args[1],complaint=args[2],issue=issue_id,invoice=invoice,line=line,
                    policy="reconciliation/1",action=action,recipient="billing",owner="billing",wording=wording,
                    text=text,effect=effect,sources=finding["sources"],bundle_basis=finding["bundle_basis"],
                    billed=finding["billed"],signed=finding["signed"],final_unshipped=finding["final_unshipped"],
                    balance_sen=finding["balance_sen"],projected_balance_sen=finding["projected_balance_sen"],
                    facts_revision=revision(db,args))
    if issue["category"] == "payment":
        text = finding["reason"]
        if wording == "courteous":
            text = "Thank you for reviewing this payment. " + text
        return dict(workspace=args[0], account=args[1], complaint=args[2], issue=issue_id, policy="payment/1",
                    action=action, recipient=recipient, wording=wording, text=text, owner=recipient, effect=effect,
                    sources=finding["sources"], invoice=invoice, scope=issue["coverage"], currency="MYR",
                    basis=finding["basis"], balance_sen=finding["balance_sen"], transfers=finding.get("transfers", {}),
                    billed=None, facts_revision=revision(db,args))
    if pricing:
        text = finding["reason"]
        if action == "request":
            text = (f'{target}, {effect["order_date"]}, {effect["sku"]}, {effect["quantity_boxes"]} boxes '
                    f'in {effect["currency"]}. {text}')
        elif action == "credit":
            effect.update(remedy=proposal_id,component=dict(component_id=proposal_id+"-price",reason="price",
                          line=line,coverage=effect["coverage"],quantity_boxes=effect["quantity_boxes"],amount_sen=effect["amount_sen"]))
            text += f' Stage the credit. After matching billing completion the line total will be {finding["projected_line_sen"]} sen.'
    elif action == "request":
        text = f'Provide {effect["record"]} for {target}. {finding["unverified"]} boxes remain unverified.'
    elif action == "explanation":
        recipient = "AR clerk"
        text = finding["reason"] if finding.get("posted_credit_sen") else (
            f'Signed receiving records account for {finding["signed"]} of {finding["billed"]} billed boxes.')
    else:
        effect["remedy"] = proposal_id
        qty, coverage = effect["quantity_boxes"],effect["coverage"]
        if action == "credit":
            amount = effect["amount_sen"]
            effect["component"] = dict(component_id=proposal_id+"-shortage",reason="shortage",line=line,
                                       coverage=coverage,quantity_boxes=qty,amount_sen=amount)
            text = (f'Stage a credit of RM{amount//100}.{amount%100:02d} for {qty} finally unshipped boxes '
                    f'on {coverage}. Confirm posting against component {proposal_id}-shortage.')
        else:
            effect.update(receipt_id=proposal_id+"-receipt",receiving_event=proposal_id+"-receiving")
            text = (f'Arrange the authorized replacement of {qty} boxes for {coverage}. '
                    f'Return signed proof under receipt {effect["receipt_id"]} and receiving event {effect["receiving_event"]}.')
    text = f'{invoice}, line {line}. {text}'
    if wording == "courteous":
        text = ("Thank you for reviewing this price. " if pricing else "Thank you for reviewing this delivery. ") + text
    slots = {"basis":finding["basis"]} if pricing else {k:finding[k] for k in ("signed","final_unshipped","groups")}
    if action == "credit" and os.getenv("DESK_GUIDED") == "1":
        # Bind the whole-invoice projection to the reviewed version, just as for a bundle.
        balance = payments.assess(db, args, dict(issue, coverage=None), inventory,
                                  quarantined_refs(db, args[:2]))["balance_sen"]
        if balance is None:
            raise HTTPException(409, "Verify the posted invoice balance.")
        slots.update(balance_sen=balance, projected_balance_sen=balance - effect["amount_sen"])
    if finding.get("posted_credit_sen"):
        slots.update(balance_sen=finding["balance_sen"], original_receipt=finding["original_receipt"])
    return dict(workspace=args[0],account=args[1],complaint=args[2],issue=issue_id,policy="accepted-price/1" if pricing else "delivered-goods/1",
                action=action,recipient=recipient,wording=wording,text=text,owner=finding["owner"],effect=effect,
                sources=finding["sources"],invoice=invoice,line=line,scope=issue["coverage"],unit="box",
                billed=finding["billed"],**slots,
                facts_revision=revision(db,args))


def save(db,args,issue,id,version,body):
    checksum = digest(body)
    db.exec_driver_sql("INSERT INTO proposal VALUES (?,?,?,?,?,?,?,?,?)",
                       (*args[:2],id,version,args[2],issue,body["facts_revision"],checksum,canonical(body)))
    return dict(id=id,version=version,digest=checksum,preview=body)


def prepare(db,args,payload):
    db.exec_driver_sql("BEGIN IMMEDIATE")
    if revision(db,args) != payload.expected_revision:
        raise HTTPException(409,"Refresh the complaint before preparing a preview.")
    id = "P-"+uuid.uuid4().hex
    bundle_request = isinstance(payload,Reconcile)
    if bundle_request:
        chosen = db.exec_driver_sql("""SELECT i.id,i.category,i.invoice FROM issue i JOIN complaint_issue c
            ON (i.w,i.a,i.id)=(c.w,c.a,c.issue) WHERE c.w=? AND c.a=? AND c.complaint=?
            AND i.id IN (?,?) AND i.line=? AND i.provisional=0""",(*args,*payload.issues,payload.line)).all()
        pair = {row.category:row.id for row in chosen}
        if set(pair) != {"delivery","price"} or len({row.invoice for row in chosen}) != 1:
            raise HTTPException(409,"AR clerk: confirm one delivery issue and one price issue on the same invoice line.")
        issue_id = pair["delivery"]
    else:
        issue_id = payload.issue
    body = preview(db,args,issue_id,id,"standard",bundle_request=bundle_request)
    if not bundle_request and body["action"] == "reconcile":
        raise HTTPException(409,"Use the current finding to choose a linked reconciliation or standalone action.")
    return save(db,args,issue_id,id,1,body)


def validate(db,scope,id,payload):
    sql = db.exec_driver_sql
    row = sql("SELECT * FROM proposal WHERE w=? AND a=? AND id=? ORDER BY version DESC LIMIT 1",
              (*scope,id)).mappings().first()
    if not row:
        raise HTTPException(404,"Proposal not found.")
    args = (*scope,row["complaint"])
    body = json.loads(row["preview"])
    if (row["version"] != payload.version or row["facts_revision"] != payload.expected_revision
        or row["digest"] != payload.digest or digest(body) != payload.digest
        or revision(db,args) != payload.expected_revision):
        raise HTTPException(409,"Preview changed. Review the current facts and version.")
    if sql("SELECT 1 FROM action_receipt WHERE w=? AND a=? AND proposal=? AND version=?",
           (*scope,id,payload.version)).first():
        raise HTTPException(409,"This preview already has a decision.")
    if preview(db,args,row["issue"],id,body["wording"]) != body:
        raise HTTPException(409,"Eligibility changed. Refresh the preview.")
    return args,body


def edit(db,scope,id,payload):
    db.exec_driver_sql("BEGIN IMMEDIATE")
    args,body = validate(db,scope,id,payload)
    updated = preview(db,args,body["issue"],id,payload.wording)
    return save(db,args,body["issue"],id,payload.version+1,updated)


def decision_replay(db,scope,request_key,payload_hash):
    # The workspace request-key namespace covers both issue actions and customer sends.
    old = db.exec_driver_sql("""SELECT a,payload_hash,receipt FROM action_receipt WHERE w=? AND request_key=?
        UNION ALL SELECT a,payload_hash,receipt FROM update_decision WHERE w=? AND request_key=?""",
        (scope[0],request_key,scope[0],request_key)).first()
    if old:
        if old.a != scope[1] or old.payload_hash != payload_hash:
            raise HTTPException(409,"Request key already used for different content.")
        return json.loads(old.receipt)


def decide(db,scope,id,payload,operator):
    sql = db.exec_driver_sql
    sql("BEGIN IMMEDIATE")
    payload_hash = digest(dict(proposal=id,**payload.model_dump()))
    old = decision_replay(db,scope,payload.request_key,payload_hash)
    if old:
        return old
    args,body = validate(db,scope,id,payload)
    issue,action,effect = body["issue"],body["action"],body["effect"]
    receipt = dict(id=uuid.uuid4().hex,proposal=id,version=payload.version,digest=payload.digest,
                   decision=payload.decision,actor=operator,issue=issue,effect=None)
    if payload.decision == "approve":
        receipt["effect"] = dict(action=action,**effect)
        if action == "allocate":
            receipt["effect"].update(payments.post(db, args, body, id, payload.version, Inventory(db, scope),
                                                   quarantined_refs(db, scope)))
        elif action not in ("explanation","review_outcome"):
            sql("INSERT INTO outbox VALUES (?,?,?,?,?,?)",(*scope,id,issue,body["recipient"],body["text"]))
        if action == "request":
            sql("""INSERT INTO requirement VALUES (?,?,?,?,?,?,?,1)
                ON CONFLICT(w,a,issue,owner,record,target) DO UPDATE SET open=1,request=excluded.request""",
                (*scope,issue,body["owner"],effect["record"],effect["target"],id))
            sql("INSERT INTO conversation_ref VALUES (?,?,?,?,?)",(*scope,"request",id,args[2]))
        elif action in ("credit","replacement","reconcile"):
            sql("INSERT INTO remedy VALUES (?,?,?,?,?,?,?,?,?,?,'staged')",
                (*scope,id,issue,body["invoice"],body["line"],effect.get("shipment",""),effect["coverage"],
                 "credit" if action=="reconcile" else action,canonical(body)))
            sql("UPDATE issue SET effect_state='staged' WHERE w=? AND a=? AND id=?",(*scope,issue))
            if action == "reconcile":
                for member in (issue,body["bundle_basis"]["price"]):
                    sql("INSERT INTO bundle_member VALUES (?,?,?,?)",(*scope,member,id))
                    sql("UPDATE issue SET effect_state='staged' WHERE w=? AND a=? AND id=?",(*scope,member))
    audit_issue(db,scope,issue,"proposal_decided",operator,receipt)
    receipt["facts_revision"] = revision(db,args)
    sql("INSERT INTO action_receipt VALUES (?,?,?,?,?,?,?)",
        (*scope,payload.request_key,id,payload.version,payload_hash,canonical(receipt)))
    refresh_account(db,scope,parents(db,scope,issue))
    return receipt
