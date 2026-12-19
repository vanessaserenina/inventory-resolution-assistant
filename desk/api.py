import csv
import hashlib
import io
import json
import logging
import os
import secrets
import time
from typing import Annotated

from fastapi import Cookie, Depends, FastAPI, HTTPException, Request, Response
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection

from .db import ROOT, engine_for_demo
from .seed import WORKSPACE, ACCOUNT
from .evidence import Inventory, evidence_view
from .intake import Envelope, ImportRequest, LineChoice, available_records, confirm, import_csv, receive
from .adapters import REGISTRY
from .issues import Split, confirm_split, coverage_choices
from .runs import retry
from . import communication, proposals

engine = engine_for_demo()
app = FastAPI(title="Invoice Resolution Assistant")
log = logging.getLogger("uvicorn.error")


@app.middleware("http")
async def operation_log(request: Request, call_next):
    start = time.monotonic()
    response = await call_next(request)
    route = request.scope.get("route")
    log.info("operation=%s status=%s duration_ms=%d", getattr(route, "path", "static"),
             response.status_code, (time.monotonic()-start)*1000)
    return response


def connection():
    with engine.begin() as db:
        yield db


DB = Annotated[Connection, Depends(connection, scope="function")]


class Scope(BaseModel):
    model_config = ConfigDict(frozen=True)
    w: str
    a: str
    operator: str


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


@app.post("/session")
def session(db: DB, response: Response, request: Request):
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    db.exec_driver_sql("DELETE FROM session WHERE expires<=?", (now,))
    db.exec_driver_sql("INSERT INTO session VALUES (?,?,?,?)", (WORKSPACE, ACCOUNT, digest(token), now+28800))
    response.set_cookie("desk_session", token, httponly=True, secure=hasattr(request.state, "visit"),
                        samesite="strict", max_age=28800)
    result = {"case_id": "D01"}
    if os.getenv("DESK_GUIDED") == "1":
        from phase10.fixtures import OPENING_ID, catalogue, checkpoint_id, events
        result["demo"] = {"checkpoint": checkpoint_id(db, (WORKSPACE, ACCOUNT)),
                             "opening": events("D10")[0]["text"], "message_id": OPENING_ID,
                             "router": os.getenv("DESK_ROUTER", "fixed")}
        if hasattr(request.state, "ai_remaining"):
            result["demo"]["remaining"] = request.state.ai_remaining
        if result["demo"]["router"] == "openai":
            result["demo"]["catalogue"] = catalogue()
            receipt = db.exec_driver_sql(
                "SELECT receipt FROM intake_receipt WHERE w=? AND a=? AND mailbox=? AND external_id=?",
                (WORKSPACE, ACCOUNT, "demo", OPENING_ID)).scalar()
            if receipt:
                result["demo"]["active"] = json.loads(receipt)["case_id"]
            # Only include actual customer intake in this visit, never seeded cases.
            result["demo"]["cases"] = db.exec_driver_sql("""
                SELECT r.complaint FROM intake_receipt r
                JOIN message m ON (m.w,m.a,m.complaint,m.id)=(r.w,r.a,r.complaint,r.message)
                WHERE r.w=? AND r.a=? AND r.complaint NOT IN (?,?) AND m.sender='customer'
                GROUP BY r.complaint ORDER BY MIN(r.received) DESC, r.complaint
            """, (WORKSPACE, ACCOUNT, result["case_id"], result["demo"]["checkpoint"])).scalars().all()
    return result


def scope(db: DB, desk_session: Annotated[str | None, Cookie()] = None):
    row = db.exec_driver_sql("""SELECT w,a,operator FROM session JOIN workspace USING(w)
        WHERE token_hash=? AND expires>?""", (digest(desk_session or ""), int(time.time()))).mappings().first()
    if not row:
        raise HTTPException(401)
    return Scope(**row)


Clerk = Annotated[Scope, Depends(scope, scope="function")]


@app.post("/imports")
def imports(payload: ImportRequest, db: DB, clerk: Clerk, request: Request):
    if hasattr(request.state, "visit"):
        raise HTTPException(403, "Use the department inbox for this visit.")
    result = import_csv(db, (clerk.w,clerk.a), payload, clerk.operator)
    # Return the conflict after committing the quarantine receipt.
    return JSONResponse(result, status_code=409 if result["status"] == "quarantined" else 200)


@app.post("/inbox/events")
def inbox(payload: Envelope, db: DB, clerk: Clerk, request: Request):
    if hasattr(request.state, "visit"):
        if (payload.sender != "customer" or payload.attachments or payload.request_ref
                or payload.mailbox != "demo" or payload.message_id.startswith("department-")):
            raise HTTPException(403, "Use the reviewed department reply for this case.")
        if payload.thread_ref and not db.exec_driver_sql(
                "SELECT 1 FROM complaint WHERE w=? AND a=? AND id=?",
                (clerk.w, clerk.a, payload.thread_ref)).first():
            raise HTTPException(404, "Unknown case. Reopen it from My cases.")
    return receive(db, (clerk.w,clerk.a), payload, clerk.operator)


@app.post("/cases/{case_id}/links")
def links(case_id: str, payload: LineChoice, db: DB, clerk: Clerk):
    return confirm(db, (clerk.w,clerk.a), case_id, payload, clerk.operator)


@app.get("/cases/{case_id}")
def case(case_id: str, db: DB, clerk: Clerk, request: Request):
    args = (clerk.w, clerk.a, case_id)
    def rows(sql):
        return [dict(row) for row in db.exec_driver_sql(sql,args).mappings()]
    cases = rows("SELECT id,state,owner,facts_revision FROM complaint WHERE w=? AND a=? AND id=?")
    if not cases:
        raise HTTPException(404)
    issues = rows("""SELECT i.id,i.category,i.state,i.owner,i.revision,i.invoice,i.line,i.coverage,i.provisional,
        v.revision AS invoice_revision,v.posting_state FROM complaint_issue c JOIN issue i
        ON (i.w,i.a,i.id)=(c.w,c.a,c.issue) LEFT JOIN invoice v ON (v.w,v.a,v.id)=(i.w,i.a,i.invoice)
        WHERE c.w=? AND c.a=? AND c.complaint=? ORDER BY i.id""")
    pending_rechecks = rows("""SELECT q.issue,q.target_revision,b.balance_sen,b.reminders FROM issue_recheck q
        JOIN complaint_issue c USING(w,a,issue) JOIN issue i ON (i.w,i.a,i.id)=(q.w,q.a,q.issue)
        LEFT JOIN payment_balance b ON (b.w,b.a,b.invoice)=(i.w,i.a,i.invoice)
        WHERE c.w=? AND c.a=? AND c.complaint=? ORDER BY q.issue""")
    inventory = Inventory(db, args[:2])
    evidence = evidence_view(db, args, inventory)
    coverages = coverage_choices(inventory)
    for line in evidence["candidate_lines"]:
        line["coverage"] = sorted(coverages[(line["invoice"],line["line"])])
    available = available_records(db, args, inventory, evidence)
    messages = rows("""SELECT m.id,COALESCE(r.external_id,m.id) AS message_id,m.sender,m.body,
        r.thread_ref,r.request_ref,r.received,r.receipt FROM message m LEFT JOIN intake_receipt r
        ON (r.w,r.a,r.complaint,r.message)=(m.w,m.a,m.complaint,m.id)
        WHERE m.w=? AND m.a=? AND m.complaint=? ORDER BY r.received,m.id""")
    statuses = {s["ref"]:s for s in evidence["sources"]}
    for message in messages:
        receipt = json.loads(message.pop("receipt") or "{}")
        message["attachments"] = receipt.get("attachments", [])
        for attachment in message["attachments"]:
            if attachment["refs"]:
                pending = [statuses[r]["reason"] for r in attachment["refs"] if statuses[r]["status"] == "pending"]
                attachment.update(status="pending" if pending else "accepted", reason=" ".join(dict.fromkeys(pending)))
    history = rows("""SELECT seq,kind,actor,facts_revision,details FROM history
        WHERE w=? AND a=? AND complaint=? ORDER BY seq""")
    for event in history:
        event["details"] = json.loads(event["details"])
    runs = rows("""SELECT id,operation,status,facts_revision,message,started,deadline,variant,
        shortlist,result,trace,error FROM run WHERE w=? AND a=? AND complaint=? ORDER BY queued_at,id""")
    for run in runs:
        for field in ("shortlist","result","trace"):
            run[field] = json.loads(run[field]) if run[field] else None
    claims = rows("""SELECT message,position,span,issue,reference FROM claim
        WHERE w=? AND a=? AND complaint=? ORDER BY message,position""")
    delivery = rows("""SELECT f.issue,f.seq,f.facts_revision,f.body FROM delivery_finding f
        JOIN complaint_issue c USING(w,a,complaint,issue)
        WHERE f.w=? AND f.a=? AND f.complaint=? ORDER BY f.issue,f.seq""")
    for finding in delivery:
        finding.update(json.loads(finding.pop("body")))
    # Offer every available original for the current finding, including later
    # copies of the same event. Earlier finding snapshots retain their old refs.
    for finding in {f["issue"]:f for f in delivery}.values():
        finding["sources"] += [ref for ref,original in inventory.copies.items()
                               if ref in statuses and original in finding["sources"] and ref not in finding["sources"]]
    decisions = rows("""SELECT r.receipt,p.preview FROM action_receipt r JOIN proposal p
        ON (r.w,r.a,r.proposal,r.version)=(p.w,p.a,p.id,p.version)
        WHERE p.w=? AND p.a=? AND p.complaint=? ORDER BY p.id,p.version""")
    correspondence = rows("""SELECT u.version,u.facts_revision,u.preview,d.receipt FROM complaint_update u
        JOIN update_decision d USING(w,a,complaint,version) WHERE u.w=? AND u.a=? AND u.complaint=?
        AND json_extract(d.receipt,'$.decision')='approve' ORDER BY u.version""")
    for update in correspondence:
        update.update(preview=json.loads(update["preview"]),receipt=json.loads(update["receipt"]),
                      historical=update["facts_revision"] != cases[0]["facts_revision"])
    facts = communication.issue_facts(db, args)
    blocker = communication.final_blocker(db, args, facts)
    result = {**cases[0], "updates":correspondence,"final_blocker":blocker,
            "pending_rechecks":pending_rechecks, "delivery_findings":[f for f in delivery if f.get("category") not in ("price", "payment")],
            "payment_findings":[f for f in delivery if f.get("category") == "payment"],
            "price_findings":[f for f in delivery if f.get("category") == "price"],
            "decisions":[{**json.loads(r["receipt"]),"preview":json.loads(r["preview"])} for r in decisions],
            "workspace": clerk.w, "account": clerk.a, "operator": clerk.operator, "runs": runs,
            "issues": issues, "claims":claims, **evidence, "available_records":available, "messages":messages, "history": history}
    if os.getenv("DESK_GUIDED") == "1":
        from phase10.fixtures import catalogue, guide_records
        from phase10.simulation import available, ledger
        result["replies"] = list(available(db, args, inventory, facts))
        result["ledger"] = ledger(db, args, inventory, facts)
        if hasattr(request.state, "visit"):
            numbers = {row["invoice"] for row in catalogue()}
            result["candidate_lines"] = [c for c in result["candidate_lines"] if c["invoice"] in numbers]
            result["available_records"] = []
        result["records"] = guide_records(inventory, result)
        if hasattr(request.state, "ai_remaining"):
            from .clarification import question
            prompt = question(db, args, facts)
            if prompt and result["state"] == "Open":
                result["clarification"] = dict(title=prompt[0], question=prompt[1])
            result["ai_remaining"] = request.state.ai_remaining
    return result


@app.post("/cases/{case_id}/proposals")
def prepare_proposal(case_id: str, payload: proposals.Prepare, db: DB, clerk: Clerk):
    return proposals.prepare(db,(clerk.w,clerk.a,case_id),payload)


@app.post("/cases/{case_id}/reconciliations")
def reconcile(case_id: str, payload: proposals.Reconcile, db: DB, clerk: Clerk):
    return proposals.prepare(db,(clerk.w,clerk.a,case_id),payload)


@app.patch("/proposals/{proposal_id}")
def edit_proposal(proposal_id: str, payload: proposals.Edit, db: DB, clerk: Clerk):
    if proposal_id.startswith("U-"):
        return communication.edit(db,(clerk.w,clerk.a,proposal_id[2:]),payload)
    return proposals.edit(db,(clerk.w,clerk.a),proposal_id,payload)


@app.post("/proposals/{proposal_id}/decisions")
def decide_proposal(proposal_id: str, payload: proposals.Decision, db: DB, clerk: Clerk):
    if proposal_id.startswith("U-"):
        return communication.decide(db,(clerk.w,clerk.a,proposal_id[2:]),payload,clerk.operator)
    return proposals.decide(db,(clerk.w,clerk.a),proposal_id,payload,clerk.operator)


@app.post("/cases/{case_id}/updates")
def prepare_update(case_id: str, payload: communication.Prepare, db: DB, clerk: Clerk):
    return communication.prepare(db,(clerk.w,clerk.a,case_id),payload)


@app.post("/cases/{case_id}/closure")
def close_case(case_id: str, payload: communication.Closure, db: DB, clerk: Clerk):
    return communication.close(db,(clerk.w,clerk.a,case_id),payload,clerk.operator)


@app.put("/cases/{case_id}/issues")
def edit_issues(case_id: str, payload: Split, db: DB, clerk: Clerk):
    receipt = confirm_split(db,(clerk.w,clerk.a,case_id),payload,clerk.operator)
    return JSONResponse(receipt,status_code=409 if receipt.get("status")=="needs_review" else 200)


class RetryRequest(BaseModel):
    message: str
    expected_revision: int = Field(ge=1)
    previous_run: str | None = None


@app.post("/cases/{case_id}/runs",status_code=202)
def retry_run(case_id: str, payload: RetryRequest, db: DB, clerk: Clerk):
    return retry(db,(clerk.w,clerk.a,case_id),payload.message,payload.expected_revision,payload.previous_run)


@app.get("/demo/adapters")
def demo_adapters(clerk: Clerk):
    return {kind: role for kind,(role,_) in REGISTRY.items()}


@app.get("/cases/{case_id}/demo-reply")
def demo_reply(case_id: str, db: DB, clerk: Clerk):
    from phase0.replay import DEV, catalog, read
    if case_id != "D01" or clerk.a != ACCOUNT:
        raise HTTPException(404)
    thread = read(DEV / "threads" / "D01.json")
    reply = thread["events"][1]
    records = catalog(DEV)
    attachments = []
    for ref in reply["source_refs"]:
        record = records[ref]
        if record["fields"]["account"] != clerk.a or record["fields"]["workspace"] != clerk.w:
            raise HTTPException(404)
        lines = (DEV/"exports"/record["export"]).read_bytes().decode().splitlines(keepends=True)
        attachments.append(dict(adapter=record["adapter"], filename=record["export"],
                                content=lines[0]+lines[record["row"]-1]))
    return Envelope(message_id=reply["message_id"], thread_ref=case_id, sender=reply["sender"],
                    text=reply["text"], attachments=attachments)


@app.get("/cases/{case_id}/sources/{ref}")
def source(case_id: str, ref: str, db: DB, clerk: Clerk):
    row = db.exec_driver_sql("""SELECT v.id,v.kind,v.role,v.locator,v.body,v.version,v.version=c.version AS current,
        p.filename,p.row_number,p.raw_header,p.raw_row,p.importer,p.received
        FROM source_version v
        JOIN current_source c ON (c.w,c.a,c.id)=(v.w,v.a,v.id)
        LEFT JOIN provenance p ON (p.w,p.a,p.source,p.version)=(v.w,v.a,v.id,v.version)
        WHERE v.w=? AND v.a=? AND v.id || '@' || v.version=?
        AND (EXISTS (SELECT 1 FROM evidence_link e WHERE (e.w,e.a,e.source,e.version)=
            (v.w,v.a,v.id,v.version) AND e.complaint=?) OR EXISTS (
            SELECT 1 FROM run r,json_each(r.result,'$.inspection.refs') inspected
            WHERE (r.w,r.a)=(v.w,v.a) AND r.complaint=? AND inspected.value=?))""",
        (clerk.w,clerk.a,ref,case_id,case_id,ref)).mappings().first()
    if not row:
        raise HTTPException(404)
    fields = json.loads(row["body"])
    parsed = {k: int(v) if k.endswith(("_boxes","_sen")) or k in {"version", "candidate_count"} else
              json.loads(v) if k == "components" else v for k,v in fields.items()}
    return {**row, "body": fields, "parsed_fields":parsed, "current": bool(row["current"])}


dist = ROOT / "frontend" / "dist"
if os.getenv("DESK_GUIDED") == "1":
    @app.patch("/cases/{case_id}/updates")
    def revise_update(case_id: str, payload: communication.Draft, db: DB, clerk: Clerk):
        return communication.revise(db, (clerk.w, clerk.a, case_id), payload)

    @app.get("/demo/{case_id}/samples/{kind}")
    def demo_sample(case_id: str, kind: str, db: DB, clerk: Clerk):
        from phase10.simulation import sample_reply
        from .intake import fingerprint

        event = sample_reply(db, (clerk.w, clerk.a, case_id), kind)
        reply = dict(**event.model_dump(), digest=fingerprint(event), kind=kind)
        # The guided replies each contain one record. Keep the upload bytes intact.
        [preview] = csv.DictReader(io.StringIO(reply["attachments"][0]["content"]))
        return {**reply, "preview": preview}

    class ReviewedReply(BaseModel):
        model_config = ConfigDict(extra="forbid")
        expected_revision: int
        digest: str
        message_id: str

    @app.post("/demo/{case_id}/samples/{kind}")
    def accept_sample(case_id: str, kind: str, payload: ReviewedReply, db: DB, clerk: Clerk):
        from phase10.simulation import add_reply
        return add_reply(db, (clerk.w, clerk.a, case_id), kind, payload, clerk.operator)


if dist.exists():
    app.mount("/", StaticFiles(directory=dist, html=True), name="desk")
