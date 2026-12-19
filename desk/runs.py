"""Each attempt owns one snapshot and lease. Provider I/O happens after claim commits."""
import asyncio
import json
import logging
import os
import re
import time
import uuid
from datetime import date

from fastapi import HTTPException

from .inspection import DOMAIN_SOURCES, compound_inspection, inspect_receipt_request, inspect_sources
from .evidence import Inventory, verified_payment
from .payment_scope import confirms_payment, named_payment_references
from .routing import (MODEL, PROMPT_VERSION, RUN_TIMEOUT as DEADLINE, SCHEMA_VERSION,
                      AgentLimit, InvalidRoute, fixed, mentioned, plausible_candidates,
                      responses, shortlist, validate)

TIMEOUT = "The agent ran out of time. Retry the saved message or review it manually."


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
    inventory = inventory or Inventory(db,args[:2])
    guided = os.getenv("DESK_GUIDED") == "1" and os.getenv("DESK_ROUTER") == "openai"
    listing = shortlist(inventory, row.body, day, int(os.getenv("DESK_WINDOW_DAYS","90")),
                        customer_intake=row.sender == "customer" and (guided or not reply))
    if guided:
        from phase10.fixtures import catalogue

        # Date proximity alone cannot identify a catalogue invoice. Keep the QA
        # checkpoint and unrelated records out of the live agent's tool enum.
        numbers = {r["invoice"] for r in catalogue()}
        explicit = set(re.findall(r"(?<![\w-])INV-[\w-]+", row.body.upper()))
        unknown = sorted(explicit - numbers)
        matches = [c for c in listing["candidates"] if c["handle"] in numbers
                   and (not explicit or c["handle"] in explicit)]
        if not explicit:
            # Only business references can suggest a match. The clerk can still browse all invoices.
            matches = [c for c in matches if c["reasons"] != ["Within date window"]]
        if unknown:
            listing["unknown"] = unknown
            matches = []
        listing.update(candidates=matches, total=len(matches), truncated=len(matches) == 5 and listing["truncated"])
        if row.sender == "customer" and prior:
            from .clarification import resume
            context = dict(text=row.body, sender=row.sender, reply=reply, shortlist=listing)
            resume(db, args, row.received, inventory, context, day, numbers)
            return context
    return {"text":row.body, "sender":row.sender, "reply":reply, "shortlist":listing}


def routing_inputs(db,args,inventory):
    """Include evidence for proposed invoices before the clerk has bound a line."""
    messages = db.exec_driver_sql("""SELECT DISTINCT r.message,json_extract(r.result,'$.inspection.payment') IS NOT NULL
        OR r.status='running' FROM run r JOIN complaint c
        ON (r.w,r.a,r.complaint,r.facts_revision)=(c.w,c.a,c.id,c.facts_revision)
        WHERE r.w=? AND r.a=? AND r.complaint=? AND r.operation='interpret'
        AND r.status IN ('running','completed')""",args).all()
    listings = [context_for(db,args,m,inventory)["shortlist"] for m,_ in messages]
    payment_run = any(payment for _, payment in messages)
    invoices = {c["handle"] for listing in listings for c in listing["candidates"]}
    refs = [r for r,s in inventory.sources.items() if s["current"] and r not in inventory.copies and invoices and
            (any(i in invoices for i,_ in inventory.match(s)[0])
             or (payment_run and s["kind"] == "transfer" and not s["fields"]["invoice"]))]
    return listings, refs


DOCUMENT = r"(?:(?:signed|receiving|delivery|warehouse|original|scanned|requested)\s+)*(?:slip|receipt|proof|record|note|document|paperwork|copy|docket|ticket)"
ATTACHMENT_NOTICE = re.compile(
    rf"(?:(?:the|our) )?{DOCUMENT} (?:is |was )?attached|"
    rf"(?:(?:i|we|(?:our |the )?(?:[a-z]+ )?(?:clerk|team|office|buyer|receiver)) )?"
    rf"(?:(?:have|has) )?(?:attached|enclosed) (?:the |our |a |its )?{DOCUMENT}", re.I)


def affirms_reference(text, references):
    """Accept a direct scope answer, optionally accompanied by an attachment notice."""
    identifiers = "|".join(re.escape(ref) for ref in references if ref)
    if not identifiers:
        return False
    label = r"(?:(?:the|our) )?(?:order|invoice|line|po)(?: (?:number|id|reference))?"
    statement = re.compile(
        r"(?:(?:yes|confirmed)[, ]+)?(?:"
        rf"(?:(?:(?:i|we) )?(?:have )?(?:found|located|confirmed|verified) )?{label}\s*(?:is |was |[:#]\s*)?"
        r"|(?:it is|it was|it's|it concerns|i mean|we mean|our complaint concerns|our complaint is about) "
        r"|(?:the |our )?(?:attached )?(?:slip|receipt|proof) (?:is for|relates to|identifies) "
        r")?(?:" + identifiers + r")", re.I)
    confirmed = False
    for clause in re.split(r"\.\s+|\n+", text.strip().rstrip(".")):
        if statement.fullmatch(clause.strip()):
            confirmed = True
        elif not ATTACHMENT_NOTICE.fullmatch(clause.strip()):
            return False
    return confirmed


async def clarified_delivery(db, job, inventory):
    """Inspect an explicitly identified order after a customer answers a scope question."""
    context = job["context"]
    prior = db.exec_driver_sql("""SELECT m.body, r.result, r.shortlist FROM intake_receipt now
        JOIN intake_receipt prev USING(w,a,complaint)
        JOIN message m ON (m.w,m.a,m.complaint,m.id)=(prev.w,prev.a,prev.complaint,prev.message)
        LEFT JOIN run r ON (r.w,r.a,r.complaint,r.message)=(m.w,m.a,m.complaint,m.id) AND r.operation='interpret'
        WHERE now.w=? AND now.a=? AND now.complaint=? AND now.message=? AND prev.received<now.received
        ORDER BY prev.received DESC, r.queued_at DESC LIMIT 1""", (*job["args"], job["message"])).first()
    if not prior or not prior.result:
        return None
    previous = json.loads(prior.result)
    listing = json.loads(prior.shortlist)
    if previous["operation"] != "clarify_link":
        return None
    prior_scope = previous.get("inspection", {})
    excluded = prior_scope.get("excluded_delivery_invoices", listing.get("excluded_invoices", []))
    pending = prior_scope.get("pending_delivery_invoices")
    if pending is None:
        pending = [c["handle"] for c in plausible_candidates(listing)]
        if len(pending) < 2 and not excluded:
            return None
        claims = previous["claims"]
        if not claims and job["variant"] == "fixed":
            _, parsed, _ = await fixed(dict(text=prior.body, shortlist=listing, reply=None))
            claims = parsed["claims"]
        from .delivery_workflow import SIGNED_PROOF_DISPUTE
        if {c["category"] for c in claims} != {"delivery"} or SIGNED_PROOF_DISPUTE.search(prior.body):
            return None
    if db.exec_driver_sql("""SELECT 1 FROM complaint_issue c JOIN issue i
            ON (i.w,i.a,i.id)=(c.w,c.a,c.issue) WHERE c.w=? AND c.a=? AND c.complaint=?
            AND i.category='delivery' AND i.provisional=0 LIMIT 1""", job["args"]).first():
        return None
    candidates = plausible_candidates(context["shortlist"])
    unconfirmed = dict(pending_delivery_invoices=pending, needs_scope=True, refs=[], findings=[])
    if excluded:
        unconfirmed["excluded_delivery_invoices"] = excluded
    if len(candidates) != 1:
        return unconfirmed
    invoice = candidates[0]["handle"]
    aliases = {ref for (inv, line), bill in inventory.bills.items() if inv == invoice
               for ref in (inv, line, bill["order"])}
    if invoice in excluded or (pending and invoice not in pending) or not affirms_reference(context["text"], aliases):
        return unconfirmed
    inspection = inspect_sources(db, job["args"], dict(handle=invoice, category="delivery"),
                                 inventory, context, clarified_delivery=True)
    if inspection.get("delivery", {}).get("action") == "explanation" or (excluded and "delivery" in inspection):
        return dict(**inspection, reply_category="delivery")
    return unconfirmed if excluded else None


def clarified_payment(db, job, inventory, candidates):
    """Display a verified answer to an outstanding payment question before clerk linking."""
    if len(candidates) != 1:
        return None
    invoice = candidates[0]["handle"]
    context = job["context"]
    args = job["args"]
    asked = db.exec_driver_sql("""SELECT 1 FROM run r JOIN intake_receipt prev
        ON (r.w,r.a,r.complaint,r.message)=(prev.w,prev.a,prev.complaint,prev.message)
        JOIN intake_receipt now USING(w,a,complaint)
        WHERE r.w=? AND r.a=? AND r.complaint=? AND now.message=? AND prev.received<now.received
        AND r.status='completed' AND json_extract(r.result,'$.inspection.payment.invoice')=?
        AND json_extract(r.result,'$.inspection.payment.outcome')='Reference needs clarification' LIMIT 1""",
        (*args,job["message"],invoice)).first()
    if not asked:
        return None
    named, denied = named_payment_references(inventory.finance, context["text"])
    if (len(named) != 1 or denied or not confirms_payment(context["text"], invoice, named)
            or not verified_payment(db, args[:2], inventory, invoice, next(iter(named)))[0]):
        return None
    result = inspect_sources(db,args,dict(category="payment",handle=invoice),inventory,context,clarified_payment=True)
    if "payment" in result:
        return dict(**result, reply_category="payment")
    return None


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
        prompt = "guided/6" if os.getenv("DESK_GUIDED") == "1" and row["variant"] == "openai" else PROMPT_VERSION
        trace = dict(prompt=prompt, schema=SCHEMA_VERSION, requested_model=MODEL if row["variant"]=="openai" else None)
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
        if os.getenv("DESK_GUIDED") == "1" and job["variant"] == "openai" and job["context"]["sender"] == "customer":
            from .clarification import distinguish_quantity
            distinguish_quantity(result, job["context"]["text"])
        if "claim_message" in job["context"]:
            result["claim_message"] = job["context"]["claim_message"]
    except TimeoutError:
        trace["failure"] = "timeout"
        error = TIMEOUT
    except AgentLimit as exc:
        trace["failure"] = "limit"
        error = str(exc) + "."
    except InvalidRoute as exc:
        error = f"{exc}. Select scope manually or retry."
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
        context = job["context"]
        candidates = plausible_candidates(context["shortlist"])
        if (not error and job["variant"] == "fixed" and context["sender"] == "customer" and not context["reply"]
                and len(candidates) == 1 and mentioned(candidates[0]["handle"], context["text"])
                and result["operation"] != "propose_issues"):
            invoice = candidates[0]["handle"]
            available = {s["kind"] for s in inventory.sources.values() if s["current"]
                         and any(i == invoice for i, _ in inventory.match(s)[0])}
            fallback, spans, _ = await fixed(context)
            grounded = validate(fallback, spans, context)
            proposed = result["operation"].removeprefix("inspect_")
            alternate = grounded["operation"].removeprefix("inspect_")
            if (alternate in DOMAIN_SOURCES and alternate != proposed and available & DOMAIN_SOURCES[alternate]
                    and not available & DOMAIN_SOURCES.get(proposed, set())):
                trace["interpreter_operation"] = result["operation"]
                result = grounded
        reply_inspection = None
        if (not error and context["sender"] == "customer" and context["reply"]
                and all(c["category"] == "delivery" for c in result["claims"])):
            reply_inspection = await clarified_delivery(db, job, inventory)
        if (not error and not reply_inspection and context["sender"] == "customer" and context["reply"]
                and all(c["category"] == "payment" for c in result["claims"])):
            reply_inspection = clarified_payment(db, job, inventory, candidates)
        if reply_inspection:
            operation = "clarify_link" if reply_inspection.get("needs_scope") else "check_reply"
            answer = context["text"] if operation == "check_reply" else None
            result = validate(operation, dict(claims=[], additional=[] if answer else [context["text"]],
                                              answer_span=answer), context)
            result["inspection"] = reply_inspection
        elif not error and result["operation"].startswith("inspect_"):
            result["inspection"] = inspect_sources(db,job["args"],result["claims"][0],inventory,job["context"])
        elif not error and result["operation"] in ("clarify_link", "propose_issues"):
            candidates = plausible_candidates(job["context"]["shortlist"])
            handles = {candidate["handle"] for candidate in candidates}
            refs = sorted(ref for ref, source in inventory.sources.items() if source["current"]
                          and source["kind"] == "invoice" and source["fields"]["invoice"] in handles)
            result["inspection"] = dict(refs=refs, findings=[], needs_scope=True)
            if result["operation"] == "propose_issues" and len(handles) == 1:
                compound_inspection(db, job["args"], inventory, context, result["claims"], handles, result["inspection"])
        # An operator can look up the original import by invoice and request key.
        # This inspection does not replay a decision or grant posting authority.
        if not error and context["sender"] == "operator" and len(result["claims"]) <= 1:
            handles = {candidate["handle"] for candidate in context["shortlist"]["candidates"]
                       if mentioned(candidate["handle"], context["text"])}
            if len(handles) == 1:
                invoice = next(iter(handles))
                lookup = inspect_receipt_request(db, job["args"], invoice, inventory, context["text"])
                if lookup:
                    result["inspection"] = lookup
        if time.time()>=job["deadline"]:
            trace["failure"] = "deadline"
            error = TIMEOUT
        trace["duration_ms"] = round(1000*(time.time()-job["deadline"]+DEADLINE))
        if worker == "public":
            logging.getLogger("uvicorn.error").info("agent_run=%s duration_ms=%d",
                trace.get("failure", "failed" if error else "completed"), trace["duration_ms"])
        db.exec_driver_sql("""UPDATE run SET status=?,result=?,trace=?,error=?
            WHERE w=? AND a=? AND complaint=? AND id=? AND status='running' AND lease=?""",
            ("failed" if error else "completed",None if error else json.dumps(result),json.dumps(trace),error,
             *job["args"],job["id"],job["lease"]))
    return True


def retry(db, args, message, expected, previous_run=None):
    from .intake import revision
    db.exec_driver_sql("BEGIN IMMEDIATE")
    if revision(db,args)!=expected:
        raise HTTPException(409,"Refresh the complaint before retrying.")
    if not db.exec_driver_sql("SELECT 1 FROM message WHERE w=? AND a=? AND complaint=? AND id=?",
                              (*args,message)).first():
        raise HTTPException(404,"Message not found.")
    # Public writes wait for the model. A second click or tab can arrive after
    # the first retry has already completed, when the active-run check misses it.
    if previous_run:
        latest = db.exec_driver_sql("""SELECT id FROM run WHERE w=? AND a=? AND complaint=?
            AND message=? AND operation='interpret' ORDER BY queued_at DESC,id DESC LIMIT 1""",
            (*args,message)).scalar()
        if latest and previous_run != latest:
            return {"run_id":latest}
    active = db.exec_driver_sql("""SELECT id FROM run WHERE w=? AND a=? AND complaint=? AND message=?
        AND status IN ('queued','running')""", (*args,message)).scalar()
    return {"run_id":active or enqueue(db,args,message,expected)}
