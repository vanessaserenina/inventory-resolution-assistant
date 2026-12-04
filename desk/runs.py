"""Each attempt owns one snapshot and lease. Provider I/O happens after claim commits."""
import asyncio
import json
import os
import time
import uuid
from datetime import date

from fastapi import HTTPException

from .adapters import PAYMENT_HISTORY
from .evidence import Inventory, evidence_view
from .routing import MODEL, PROMPT_VERSION, SCHEMA_VERSION, fixed, mentioned, plausible_candidates, responses, shortlist, validate

DEADLINE = 25


def enqueue(db, args, message, revision):
    ident = uuid.uuid4().hex
    variant = os.getenv("DESK_ROUTER", "fixed")
    if variant not in ("fixed", "openai"):
        raise ValueError("DESK_ROUTER must be fixed or openai")
    db.exec_driver_sql("""INSERT INTO run
        (w,a,complaint,id,operation,facts_revision,status,message,queued_at,variant)
        VALUES (?,?,?,?,'interpret',?,'queued',?,?,?)""", (*args,ident,revision,message,time.time(),variant))
    return ident


def context_for(db, args, message, inventory=None):
    row = db.exec_driver_sql("""SELECT m.body,r.request_ref,r.received,r.message_date,m.sender
        FROM message m LEFT JOIN intake_receipt r ON (r.w,r.a,r.complaint,r.message)=(m.w,m.a,m.complaint,m.id)
        WHERE m.w=? AND m.a=? AND m.complaint=? AND m.id=?""", (*args,message)).one()
    day = date.fromisoformat((row.message_date or row.received or date.today().isoformat())[:10])
    prior = db.exec_driver_sql("""SELECT count(*) FROM intake_receipt WHERE w=? AND a=? AND complaint=?
        AND (received IS NULL OR received<?) AND message!=?""", (*args,row.received,message)).scalar()
    reply = row.request_ref or ("Thread follow-up" if prior else None)
    listing = shortlist(inventory or Inventory(db,args[:2]), row.body, day, int(os.getenv("DESK_WINDOW_DAYS","90")))
    return {"text":row.body, "sender":row.sender, "reply":reply, "shortlist":listing}


def routing_inputs(db,args,inventory):
    """Include evidence for proposed invoices before the clerk has bound a line."""
    messages = db.exec_driver_sql("""SELECT DISTINCT r.message FROM run r JOIN complaint c
        ON (r.w,r.a,r.complaint,r.facts_revision)=(c.w,c.a,c.id,c.facts_revision)
        WHERE r.w=? AND r.a=? AND r.complaint=? AND r.operation='interpret'
        AND r.status IN ('running','completed')""",args).scalars()
    listings = [context_for(db,args,m,inventory)["shortlist"] for m in messages]
    invoices = {c["handle"] for listing in listings for c in listing["candidates"]}
    refs = [r for r,s in inventory.sources.items() if s["current"] and r not in inventory.copies and invoices and
            any(i in invoices for i,_ in inventory.match(s)[0])]
    return listings, refs


def claim(engine, worker):
    with engine.begin() as db:
        db.exec_driver_sql("BEGIN IMMEDIATE")
        now = time.time()
        db.exec_driver_sql("""UPDATE run SET status='interrupted',error='Lease expired. Select scope or retry.'
            WHERE status='running' AND deadline<=?""", (now,))
        row = db.exec_driver_sql("""SELECT r.w,r.a,r.complaint,r.id,r.message,r.variant,c.facts_revision
            FROM run r JOIN complaint c ON (c.w,c.a,c.id)=(r.w,r.a,r.complaint)
            WHERE r.status='queued' AND NOT EXISTS (SELECT 1 FROM run busy WHERE
            (busy.w,busy.a,busy.complaint)=(r.w,r.a,r.complaint) AND busy.status='running')
            ORDER BY r.queued_at,r.id LIMIT 1""").mappings().first()
        if not row:
            return None
        args = (row["w"],row["a"],row["complaint"])
        job = dict(row)
        context = context_for(db,args,row["message"])
        trace = dict(prompt=PROMPT_VERSION, schema=SCHEMA_VERSION, requested_model=MODEL if row["variant"]=="openai" else None)
        deadline = now+DEADLINE
        db.exec_driver_sql("""UPDATE run SET facts_revision=?,started=?,deadline=?,lease=?,status='running',
            shortlist=?,trace=? WHERE w=? AND a=? AND complaint=? AND id=?""",
            (row["facts_revision"],now,deadline,worker,json.dumps(context["shortlist"]),json.dumps(trace),*args,row["id"]))
        return dict(**job, args=args, context=context, trace=trace, deadline=deadline, lease=worker)


async def process(engine, worker, interpreter=None):
    job = claim(engine,worker)
    if not job:
        return False
    interpret = interpreter or (fixed if job["variant"]=="fixed" else responses)
    result, error = None, None
    trace = job["trace"]
    try:
        op, raw, metadata = await asyncio.wait_for(interpret(job["context"]), job["deadline"]-time.time())
        trace.update(metadata)
        result = validate(op,raw,job["context"])
    except Exception as exc:
        # Provider errors may include raw input. Persist only the exception class.
        error = f"{type(exc).__name__}. Select scope manually or retry."
    with engine.begin() as db:
        db.exec_driver_sql("BEGIN IMMEDIATE")
        current = db.exec_driver_sql("SELECT facts_revision FROM complaint WHERE w=? AND a=? AND id=?",
                                     job["args"]).scalar_one()
        inventory = Inventory(db, job["args"][:2])
        if (current!=job["facts_revision"] or
                context_for(db,job["args"],job["message"],inventory)["shortlist"]!=job["context"]["shortlist"]):
            error = "Evidence changed during interpretation. Review current evidence or retry."
        if not error and result["operation"].startswith("inspect_"):
            result["inspection"] = inspect_sources(db,job["args"],result["claims"][0],inventory,job["context"])
        elif not error and result["operation"] in ("clarify_link", "propose_issues"):
            candidates = plausible_candidates(job["context"]["shortlist"])
            handles = {candidate["handle"] for candidate in candidates}
            refs = sorted(ref for ref, source in inventory.sources.items() if source["current"]
                          and source["kind"] == "invoice" and source["fields"]["invoice"] in handles)
            result["inspection"] = dict(refs=refs, findings=[], needs_scope=True)
        # An operator can look up the original import by invoice and request key.
        # This inspection does not replay a decision or grant posting authority.
        context = job["context"]
        if not error and context["sender"] == "operator" and len(result["claims"]) <= 1:
            handles = {candidate["handle"] for candidate in context["shortlist"]["candidates"]
                       if mentioned(candidate["handle"], context["text"])}
            if len(handles) == 1:
                invoice = next(iter(handles))
                if any(s["current"] and s["kind"] == "allocation_receipt" and s["fields"]["invoice"] == invoice
                       and mentioned(s["fields"]["request_key"], context["text"]) for s in inventory.sources.values()):
                    inspection = result.get("inspection", {})
                    lookup = inspection if inspection.get("payment", {}).get("invoice") == invoice else inspect_sources(
                        db, job["args"], dict(handle=invoice, category="payment"), inventory, context)
                    if lookup.get("payment"):
                        result["inspection"] = dict(**lookup, receipt_lookup=True)
        if time.time()>=job["deadline"]:
            error = "Run deadline exceeded. Select scope manually or retry."
        trace["duration_ms"] = round(1000*(time.time()-job["deadline"]+DEADLINE))
        db.exec_driver_sql("""UPDATE run SET status=?,result=?,trace=?,error=?
            WHERE w=? AND a=? AND complaint=? AND id=? AND status='running' AND lease=?""",
            ("failed" if error else "completed",None if error else json.dumps(result),json.dumps(trace),error,
             *job["args"],job["id"],job["lease"]))
    return True


def inspect_sources(db,args,claim,inventory,context):
    """Read the proposed scope without binding a line or modifying complaint facts."""
    invoice = claim["handle"]
    explicit_intake = (not context["reply"] and context["sender"] == "customer" and mentioned(invoice, context["text"]))
    lines = {line for line in inventory.bills if line[0]==invoice}
    kinds = {"delivery":{"invoice","dispatch","receipt","fulfillment","replacement_authorization"},
             "price":{"invoice","agreement","amendment"},
             "payment":{"invoice","transfer","remittance","allocation","ledger_entry"} | PAYMENT_HISTORY}[claim["category"]]
    if not lines or (claim["category"]!="payment" and len(lines)!=1):
        return dict(refs=[],findings=[],needs_scope=True)
    refs = []
    for ref, source in inventory.sources.items():
        if not source["current"] or source["kind"] not in kinds:
            continue
        matches,_ = inventory.match(source)
        if matches and matches.issubset(lines):
            refs.append(ref)
    if claim["category"]=="delivery":
        events = {inventory.sources[r]["fields"]["receiving_event"] for r in refs
                  if inventory.sources[r]["kind"]=="receipt"}
        refs = sorted(set(refs) | {r for r,s in inventory.sources.items() if s["current"]
                      and s["kind"]=="receipt" and s["fields"]["receiving_event"] in events})
    view = evidence_view(db,args,inventory,selected=lines,refs=refs)
    result = dict(refs=refs,findings=view["findings"],needs_scope=False)
    from .delivery_workflow import SIGNED_PROOF_DISPUTE, investigation, quarantined_refs
    from .domain import payments
    from .evidence import verified_payment

    category = claim["category"]
    issue = dict(id="", category=category, invoice=invoice, line=None,
                 coverage=None, provisional=True)
    linked = db.exec_driver_sql("""SELECT i.id FROM complaint_issue c JOIN issue i USING(w,a)
        WHERE i.id=c.issue AND c.w=? AND c.a=? AND c.complaint=? AND i.category=? AND i.invoice=?""",
        (*args, category, invoice)).all()
    if linked:
        # Confirmed investigations already expose their current findings, challenges
        # and completion receipts. A new hypothetical scope could contradict them.
        return result
    if category == "payment":
        tokens = {row["transfer_id"] for row in inventory.finance
                  if row.get("invoice") == invoice and row.get("transfer_id")}
        if len(tokens) == 1:
            issue["coverage"], _ = verified_payment(db, args[:2], inventory, invoice, tokens.pop())
            issue["provisional"] = not (explicit_intake and issue["coverage"])
        finding = payments.assess(db, args, issue, inventory, quarantined_refs(db, args[:2]))
    else:
        _, line = next(iter(lines))
        issue.update(line=line, coverage="Whole line", provisional=(category=="delivery"))
        finding = investigation(db, args, issue, inventory, view)
        if (category == "delivery" and explicit_intake and len(finding["groups"]) == 1
                and not SIGNED_PROOF_DISPUTE.search(context["text"])):
            # A read-only request can name missing proof for this shipment before the
            # clerk confirms the issue. Leave remedies behind the normal scope check.
            projected = investigation(db, args, {**issue, "provisional": False}, inventory, view)
            if projected["action"] == "request":
                finding = projected
    # A proposal is read-only. Execution still requires a confirmed issue and approval.
    # Inspection describes the next clerk decision separately from the remedy owner.
    result["decision_owner"] = ("AR clerk" if finding["action"] in
                                ("credit", "replacement", "allocate", "explanation") else finding["owner"])
    result[category] = finding
    result["refs"] = sorted(set(refs).union(finding["sources"]))
    return result


def retry(db, args, message, expected):
    from .intake import revision
    db.exec_driver_sql("BEGIN IMMEDIATE")
    if revision(db,args)!=expected:
        raise HTTPException(409,"Refresh the complaint before retrying.")
    if not db.exec_driver_sql("SELECT 1 FROM message WHERE w=? AND a=? AND complaint=? AND id=?",
                              (*args,message)).first():
        raise HTTPException(404,"Message not found.")
    active = db.exec_driver_sql("""SELECT id FROM run WHERE w=? AND a=? AND complaint=? AND message=?
        AND status IN ('queued','running')""", (*args,message)).scalar()
    return {"run_id":active or enqueue(db,args,message,expected)}
