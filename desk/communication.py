"""Complaint correspondence. Only the approved immutable text is a simulated send."""
import json
import os
import re
import uuid
from typing import Literal

from fastapi import HTTPException
from pydantic import Field

from .adapters import Payload
from .audit import record_event
from .intake import canonical, revision
from .proposals import Version, decision_replay, digest


class Draft(Version):
    text: str = Field(min_length=1, max_length=8000, pattern=r"\S")


class Prepare(Payload):
    kind: Literal["interim", "clarification", "final"]
    expected_revision: int = Field(ge=1)


class Closure(Payload):
    expected_revision: int = Field(ge=1)
    outcome_reason: str = Field(min_length=1, max_length=1000)


def issue_facts(db, args):
    rows = db.exec_driver_sql("""SELECT i.id,i.category,i.state,i.invoice,i.line,i.provisional,
        f.body, q.issue IS NOT NULL AS pending FROM complaint_issue c JOIN issue i
        ON (c.w,c.a,c.issue)=(i.w,i.a,i.id) LEFT JOIN issue_recheck q USING(w,a,issue)
        LEFT JOIN delivery_finding f ON (f.w,f.a,f.complaint,f.issue)=(c.w,c.a,c.complaint,c.issue)
        AND f.seq=(SELECT max(seq) FROM delivery_finding WHERE
            (w,a,complaint,issue)=(c.w,c.a,c.complaint,c.issue))
        WHERE c.w=? AND c.a=? AND c.complaint=? ORDER BY i.category,i.id""", args).mappings()
    facts = [dict(row) for row in rows]
    for issue in facts:
        issue["finding"] = json.loads(issue.pop("body") or "{}")
    return facts


def final_blocker(db, args, facts):
    if not facts:
        return "Confirm the complaint's issues."
    if any(i["pending"] for i in facts):
        return "Wait for the pending evidence recheck."
    if any(i["provisional"] or i["state"] != "Resolved" or i["finding"].get("state") != "Resolved"
           for i in facts):
        return "Resolve every linked issue with a supported outcome."
    unfinished = db.exec_driver_sql("""SELECT 1 FROM complaint_issue c JOIN remedy r
        ON (r.w,r.a)=(c.w,c.a) AND (r.issue=c.issue OR EXISTS (SELECT 1 FROM bundle_member b
            WHERE (b.w,b.a,b.issue,b.remedy)=(c.w,c.a,c.issue,r.id)))
        WHERE c.w=? AND c.a=? AND c.complaint=? AND r.state!='completed' LIMIT 1""",args).first()
    if unfinished or any(i["finding"].get("pending_credits") for i in facts):
        return "Wait for matching remedy completion."


def money(sen):
    sign = "-" if sen < 0 else ""
    whole, fraction = divmod(abs(sen), 100)
    return f"{sign}RM{whole}.{fraction:02d}"


def render(db, args, kind, wording):
    facts = issue_facts(db,args)
    blocker = final_blocker(db,args,facts)
    if kind == "final" and blocker:
        raise HTTPException(409,blocker)
    if db.exec_driver_sql("SELECT state FROM complaint WHERE w=? AND a=? AND id=?",args).scalar_one() != "Open":
        raise HTTPException(409,"A final update has already been sent for the current facts.")
    if kind == "clarification":
        from .clarification import question
        prompt = question(db,args,facts) if os.getenv("DESK_GUIDED") == "1" else None
        if not prompt:
            raise HTTPException(409, "Review the latest customer message before asking for details.")
        already_sent = db.exec_driver_sql("""SELECT 1 FROM complaint_update u
            JOIN update_decision d USING(w,a,complaint,version)
            WHERE u.w=? AND u.a=? AND u.complaint=? AND u.facts_revision=?
            AND json_extract(u.preview,'$.kind')='clarification'
            AND json_extract(d.receipt,'$.decision')='approve' LIMIT 1""", (*args,revision(db,args))).first()
        if already_sent:
            raise HTTPException(409, "A question has already been sent. Check for the customer’s reply.")
        return dict(kind=kind, wording=wording, recipient="customer", workspace=args[0], account=args[1],
                    complaint=args[2], policy="customer-update/2", effect="simulated customer send",
                    facts_revision=revision(db,args), issues=[i["id"] for i in facts], sources=[],
                    text="Hi, thanks for getting in touch.\n\n" + prompt[1] + "\n\nThank you.")
    lines = ["Thank you for contacting us."] if wording == "courteous" else []
    claims = db.exec_driver_sql("""SELECT DISTINCT m.sender,c.span FROM claim c JOIN message m
        ON (m.w,m.a,m.complaint,m.id)=(c.w,c.a,c.complaint,c.message)
        WHERE c.w=? AND c.a=? AND c.complaint=? ORDER BY m.sender,c.span""",args)
    by_sender = {}
    for sender, span in claims:
        by_sender.setdefault(sender, []).append(f'“{span}”')
    for sender, spans in by_sender.items():
        who = "You" if sender == "customer" else sender
        lines.append(f'{who} reported ' + ', '.join(spans) + '.')
    invoices = {issue["invoice"] for issue in facts}
    compact = len(invoices) == 1 and None not in invoices and len({i["line"] for i in facts if i["line"]}) == 1
    if compact:
        lines.append(f'Invoice {facts[0]["invoice"]}')
    refs, completions = set(), set()
    for issue in facts:
        f = issue["finding"]
        refs.update(f.get("sources",[]))
        category = issue["category"]
        label = " / ".join(filter(None,(issue["invoice"],issue["line"],category.capitalize())))
        if compact:
            label = category.capitalize()
        statements = []
        completion = f.get("completion")
        if completion and not f.get("completion_disputed") and completion["id"] not in completions:
            completions.add(completion["id"])
            refs.add(completion["source"])
            effect = f["approved_effect"]
            if completion["kind"] == "billing_completion":
                if compact and len(effect.get("components", [])) > 1:
                    label = "Invoice corrections"
                for part in effect.get("components") or [effect["component"]]:
                    reason = "unshipped boxes" if part["reason"]=="shortage" else "boxes at the corrected price"
                    statements.append(f'Billing posted a {money(part["amount_sen"])} credit for {part["quantity_boxes"]} {reason}.')
            else:
                statements.append(f'Receiving confirmed replacement of {effect["quantity_boxes"]} boxes.')
        if issue["pending"]:
            statements.append("The AR clerk is waiting for the evidence recheck.")
        elif f.get("state") != "Resolved":
            if category == "delivery" and f.get("owner") == "delivery investigator" and f.get("request") and f.get("unverified"):
                statements.append(f'{f["unverified"]} boxes remain unverified. Our delivery investigator '
                                  'has been asked for carrier proof of delivery or an exception report.')
            elif (category == "payment" and f.get("outcome") == "Partial payment" and
                  f.get("available_sen") is not None and f.get("balance_sen") is not None and
                  not f.get("pending_credits")):
                statements.append(f'Finance identified {money(f["available_sen"])} against an outstanding '
                                  f'balance of {money(f["balance_sen"])}. We still need to verify the difference.')
            elif category == "price" and f.get("owner") == "sales" and f.get("reason","").startswith("Supply the accepted agreement"):
                statements.append("Our sales team needs to confirm the agreed price for this order and quantity.")
            else:
                statements.append(f'{f.get("owner","AR clerk")} — {f.get("reason","Confirm the claim scope and supporting evidence.")}')
            next_step = {"explanation":"The AR clerk will review the sourced explanation.",
                         "allocate":"The AR clerk will verify and approve the allocation.",
                         "reconcile":"The AR clerk will review the two proposed corrections.",
                         "credit":"The AR clerk will review the proposed credit.",
                         "replacement":"The AR clerk will review the authorized replacement."}.get(f.get("action"))
            if next_step:
                statements.append(next_step)
        elif category == "payment":
            statements.append(f'Payment records show {money(f["basis"]["amount_sen"])} applied. '
                              f'Balance {money(f["balance_sen"])}. Reminders {f["reminders"]}.')
        elif f.get("posted_credit_sen"):
            statements.append(f'Billing posted a {money(f["posted_credit_sen"])} credit under receipt '
                              f'{f["original_receipt"]["id"]}. Balance {money(f["balance_sen"])}.')
        elif not completion and category == "delivery":
            statements.append(f'Signed receiving records account for {f["signed"]} of {f["billed"]} billed boxes.')
        elif not completion and category == "price":
            statements.append(f'The invoice and accepted agreement both show {money(f["basis"]["agreed_unit_sen"])} per box.')
        if statements:
            summary = " ".join(statements)
            if os.getenv("DESK_GUIDED") == "1":
                # Preserve quoted customer input above, format generated facts only.
                summary = re.sub(r"\bboxes\b", "units", summary)
                summary = re.sub(r"\bbox\b", "unit", summary)
                summary = re.sub(r"\((\d+) − (\d+)\) sen\b",
                                 lambda m: f"({money(int(m[1]))} − {money(int(m[2]))})", summary)
                summary = re.sub(r"\b(\d+)[ -]sen\b", lambda m: money(int(m[1])), summary)
            lines.append(label + " · " + summary)
    if not facts:
        lines.append("The AR clerk will confirm the scope and obtain the supporting records.")
    return dict(kind=kind,wording=wording,recipient="customer",workspace=args[0],account=args[1],complaint=args[2],
                policy="customer-update/2",effect="simulated customer send",
                facts_revision=revision(db,args),issues=[i["id"] for i in facts],sources=sorted(refs),
                text="\n".join(lines))


def store(db,args,body):
    version = db.exec_driver_sql("""SELECT coalesce(max(version),0)+1 FROM complaint_update
        WHERE w=? AND a=? AND complaint=?""",args).scalar_one()
    checksum = digest(body)
    db.exec_driver_sql("INSERT INTO complaint_update VALUES (?,?,?,?,?,?,?)",
                       (*args,version,body["facts_revision"],checksum,canonical(body)))
    return dict(id="U-"+args[2],version=version,digest=checksum,preview=body)


def prepare(db,args,payload):
    db.exec_driver_sql("BEGIN IMMEDIATE")
    if revision(db,args) != payload.expected_revision:
        raise HTTPException(409,"Refresh the complaint before preparing an update.")
    return store(db,args,render(db,args,payload.kind,"standard"))


def validate(db,args,payload):
    row = db.exec_driver_sql("""SELECT u.*,d.receipt FROM complaint_update u
        LEFT JOIN update_decision d USING(w,a,complaint,version)
        WHERE u.w=? AND u.a=? AND u.complaint=? ORDER BY version DESC LIMIT 1""",args).mappings().first()
    if not row:
        raise HTTPException(404,"Customer update not found.")
    if (row["receipt"] or row["version"] != payload.version or row["digest"] != payload.digest
            or row["facts_revision"] != payload.expected_revision or revision(db,args) != payload.expected_revision):
        raise HTTPException(409,"Review the current update and facts before approval.")
    body = json.loads(row["preview"])
    generated = render(db,args,body["kind"],body["wording"])
    if "original_digest" in body:
        generated = dict(generated, original_digest=digest(generated), text=body["text"])
    if digest(body) != payload.digest or generated != body:
        raise HTTPException(409,"The facts changed. Prepare a fresh update.")
    return body


def edit(db,args,payload):
    db.exec_driver_sql("BEGIN IMMEDIATE")
    body = validate(db,args,payload)
    return store(db,args,render(db,args,body["kind"],payload.wording))


def revise(db, args, payload):
    """Bind the clerk's exact wording to the original evidence-backed draft."""
    db.exec_driver_sql("BEGIN IMMEDIATE")
    body = validate(db, args, payload)
    original = body.get("original_digest", payload.digest)
    return store(db, args, dict(body, original_digest=original, text=payload.text))


def decide(db,args,payload,operator):
    sql = db.exec_driver_sql
    sql("BEGIN IMMEDIATE")
    checksum = digest(dict(proposal="U-"+args[2],**payload.model_dump()))
    old = decision_replay(db,args[:2],payload.request_key,checksum)
    if old:
        return old
    body = validate(db,args,payload)
    sent = payload.decision=="approve"
    receipt = dict(id=uuid.uuid4().hex,actor=operator,decision=payload.decision,kind=body["kind"],
                   version=payload.version,digest=payload.digest,facts_revision=payload.expected_revision)
    sql("INSERT INTO update_decision VALUES (?,?,?,?,?,?,?)",
        (*args,payload.version,payload.request_key,checksum,canonical(receipt)))
    if sent and body["kind"]=="final":
        sql("UPDATE complaint SET state='Ready to close' WHERE w=? AND a=? AND id=?",args)
    record_event(db,dict(w=args[0],a=args[1]),args[2],"update_sent" if sent else "update_rejected",
                 operator,receipt,material=False)
    return receipt


def close(db,args,payload,operator):
    sql = db.exec_driver_sql
    sql("BEGIN IMMEDIATE")
    current = revision(db,args)
    reason = payload.outcome_reason.strip()
    if not reason:
        raise HTTPException(422,"Enter an outcome reason.")
    if current != payload.expected_revision:
        raise HTTPException(409,"Refresh the complaint before closing.")
    key = (*args,current)
    old = sql("SELECT receipt FROM closure_receipt WHERE w=? AND a=? AND complaint=? AND facts_revision=?",key).scalar()
    if old:
        receipt = json.loads(old)
        if receipt["outcome_reason"] != reason:
            raise HTTPException(409,"A closure receipt already records the outcome.")
        return receipt
    blocker = final_blocker(db,args,issue_facts(db,args))
    if blocker:
        raise HTTPException(409,blocker)
    version = sql("""SELECT u.version FROM complaint_update u JOIN update_decision d USING(w,a,complaint,version)
        WHERE u.w=? AND u.a=? AND u.complaint=? AND u.facts_revision=?
        AND json_extract(u.preview,'$.kind')='final' AND json_extract(d.receipt,'$.decision')='approve'""",key).scalar()
    if version is None:
        raise HTTPException(409,"Send the approved final update for these facts before closing.")
    receipt = dict(id=uuid.uuid4().hex,actor=operator,outcome_reason=reason,final_version=version,facts_revision=current)
    sql("INSERT INTO closure_receipt VALUES (?,?,?,?,?,?)",(*key,version,canonical(receipt)))
    sql("UPDATE complaint SET state='Closed' WHERE w=? AND a=? AND id=?",args)
    record_event(db,dict(w=args[0],a=args[1]),args[2],"complaint_closed",operator,receipt,material=False)
    return receipt
