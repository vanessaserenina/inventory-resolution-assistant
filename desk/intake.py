"""Atomic CSV, simulated inbox and scoped clerk-link operations."""
import hashlib
import json
import uuid
from datetime import UTC, date, datetime

from fastapi import HTTPException
from pydantic import Field, JsonValue, ValidationError

from .adapters import Export, InvalidExport, Payload, REGISTRY, parse
from .audit import record_event
from .evidence import Inventory, evidence_view, link_evidence, sync_case
from .runs import enqueue, routing_inputs
from .delivery_workflow import courtesy_reply, record_challenges, refresh_account


class ImportRequest(Export):
    case_id: str | None = None


class Envelope(Payload):
    mailbox: str = Field(default="demo", min_length=1, max_length=128)
    message_id: str = Field(min_length=1, max_length=255)
    thread_ref: str | None = Field(default=None, min_length=1)
    request_ref: str | None = Field(default=None, min_length=1)
    message_date: date | None = None
    sender: str = Field(min_length=1)
    text: str = Field(min_length=1, max_length=100_000)
    attachments: list[JsonValue] = Field(default_factory=list, max_length=25)
    challenged_issues: list[str] = Field(default_factory=list, max_length=100)


class LineChoice(Payload):
    expected_revision: int = Field(ge=1)
    invoice: str
    line: str
    source_ref: str | None = None


def timestamp():
    return datetime.now(UTC).isoformat()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def fingerprint(event):
    fields = event.model_dump(mode="json")
    if fields.get("message_date") is None:
        fields.pop("message_date", None)
    if not fields.get("challenged_issues"):
        fields.pop("challenged_issues", None)
    return hashlib.sha256(canonical(fields).encode()).hexdigest()


def revision(db, args):
    value = db.exec_driver_sql("SELECT facts_revision FROM complaint WHERE w=? AND a=? AND id=?", args).scalar()
    if value is None:
        raise HTTPException(404, "Complaint not found.")
    return value


def snapshots(db, scope, inventory):
    cases = db.exec_driver_sql("SELECT id FROM complaint WHERE w=? AND a=?", scope).scalars().all()
    return {case: {**evidence_view(db, (*scope, case), inventory, business=True),
                   "routing_inputs":routing_inputs(db,(*scope,case),inventory)} for case in cases}


def publish(db, scope, before, actor, kind, details, message_case=None, *, customer_followup=False):
    inventory = Inventory(db, scope)
    # A receipt may precede both dispatch and billing. Project only the active
    # shipment routes that now join unambiguously to a registered invoice line.
    db.exec_driver_sql("DELETE FROM shipment WHERE w=? AND a=?", scope)
    for shipment, dispatches in inventory.dispatches.items():
        routes = [inventory.match({"kind":"dispatch", "fields":d})[0] for d in dispatches]
        if all(len(r) == 1 for r in routes) and len(set.union(*routes)) == 1:
            db.exec_driver_sql("INSERT INTO shipment VALUES (?,?,?,?,?)",
                               (*scope,shipment,*next(iter(routes[0]))))
    revisions = {}
    for case, previous in before.items():
        args = (*scope, case)
        sync_case(db, args, inventory)
        view = evidence_view(db, args, inventory, business=True)
        changed = (any(view[k] != previous[k] for k in ("sources", "findings")) or
                   routing_inputs(db,args,inventory)!=previous["routing_inputs"])
        if changed or case == message_case:
            # Other complaints sharing the invoice see evidence, never private correspondence.
            changes = details if case == message_case or not message_case else {}
            revisions[case] = record_event(db, {"w":scope[0], "a":scope[1]}, case,
                kind if case == message_case or not message_case else "sources_updated", actor,
                {**changes, "findings":view["findings"],
                 "source_refs":[s["ref"] for s in view["sources"]]},
                material=changed or customer_followup or kind!="message_received")
            if changed:
                db.exec_driver_sql("""INSERT INTO run(w,a,complaint,id,operation,facts_revision,status,
                    queued_at,result) VALUES (?,?,?,?,'check_sources',?,'completed',?,?)""",
                    (*args,uuid.uuid4().hex,revisions[case],datetime.now(UTC).timestamp(),
                     canonical({"findings":view["findings"]})))
    refresh_account(db,scope,revisions)
    return {case: revision(db,(*scope,case)) for case in revisions}


def save_export(db, scope, export, case=None, sender=None):
    parsed = parse(export, scope, sender)
    sql = db.exec_driver_sql
    role = REGISTRY[export.adapter][0]
    receipt_id, received = uuid.uuid4().hex, timestamp()
    refs, conflicts, fresh = [], [], {}
    known_kinds = {}
    for fields, number, header, raw in parsed:
        sid, ver = fields["source_id"], int(fields["version"])
        key = (sid, ver)
        ref = f"{sid}@{ver}"
        refs.append(ref)
        old = sql("""SELECT kind,body FROM source_version WHERE w=? AND a=? AND id=? AND version=?""",
                  (*scope, *key)).first()
        if sid not in known_kinds:
            known_kinds[sid] = sql("SELECT kind FROM source_version WHERE w=? AND a=? AND id=? LIMIT 1",
                                   (*scope,sid)).scalar()
        if (known_kinds[sid] not in (None, export.adapter)
            or (old and (old.kind != export.adapter or json.loads(old.body) != fields))
            or (key in fresh and fresh[key][0] != fields)):
            conflicts.append(ref)
        elif not old:
            fresh.setdefault(key, (fields, number, header, raw))
    status = "quarantined" if conflicts else "accepted"
    result = dict(receipt_id=receipt_id, status=status, accepted_rows=0 if conflicts else len(parsed),
                  new_versions=0 if conflicts else len(fresh), refs=list(dict.fromkeys(refs)),
                  case_id=case, received=received)
    if conflicts:
        result["conflicts"] = sorted(set(conflicts))
        result["reason"] = "Conflicting immutable source identity: " + ", ".join(sorted(set(conflicts)))
    sql("INSERT INTO import_receipt VALUES (?,?,?,?,?,?,?,?,?)",
        (*scope, receipt_id, export.adapter, export.filename, received, status, export.content, canonical(result)))
    if conflicts:
        return result
    for (sid, ver), (f, number, header, raw) in fresh.items():
        sql("INSERT INTO source_version VALUES (?,?,?,?,?,?,?,?)",
            (*scope, sid, ver, export.adapter, role, f"{export.filename}#{number}", canonical(f)))
        sql("INSERT INTO provenance VALUES (?,?,?,?,?,?,?,?,?,?)",
            (*scope, sid, ver, export.filename, number, header, raw, "csv/2", received))
        advanced = sql("""INSERT INTO current_source VALUES (?,?,?,?) ON CONFLICT(w,a,id)
                          DO UPDATE SET version=excluded.version WHERE excluded.version>current_source.version""",
                       (*scope,sid,ver)).rowcount
        if advanced and export.adapter == "invoice":
            previous = sql("SELECT sku,boxes,unit_sen FROM invoice_line WHERE w=? AND a=? AND invoice=? AND id=?",
                           (*scope,f["invoice"],f["line"])).first()
            sql("INSERT INTO invoice(w,a,id,currency) VALUES (?,?,?,?) ON CONFLICT DO NOTHING",
                (*scope, f["invoice"], f["currency"]))
            if previous and tuple(previous) != (f["sku"],int(f["billed_boxes"]),int(f["unit_sen"])):
                sql("UPDATE invoice SET revision=revision+1 WHERE w=? AND a=? AND id=?", (*scope,f["invoice"]))
            sql("""INSERT INTO invoice_line VALUES (?,?,?,?,?,?,?) ON CONFLICT(w,a,invoice,id)
                DO UPDATE SET sku=excluded.sku,boxes=excluded.boxes,unit_sen=excluded.unit_sen""",
                (*scope, f["invoice"], f["line"], f["sku"], int(f["billed_boxes"]), int(f["unit_sen"])))
    if case:
        for ref in result["refs"]:
            sid, ver = ref.rsplit("@", 1)
            link_evidence(db, (*scope,case), {"id":sid, "version":int(ver)})
    return result


def import_csv(db, scope, payload, operator):
    db.exec_driver_sql("BEGIN IMMEDIATE")
    if payload.case_id:
        revision(db, (*scope, payload.case_id))
    before = snapshots(db, scope, Inventory(db, scope))
    try:
        result = save_export(db, scope, payload, payload.case_id)
    except InvalidExport as exc:
        raise HTTPException(422, str(exc)) from exc
    if result["status"] == "accepted":
        publish(db, scope, before, operator, "sources_imported", {"import":result["receipt_id"]})
        add_completions(db,scope,result,result["refs"])
    else:
        refresh_account(db,scope)
    return result


def add_completions(db,scope,result,refs):
    refs = set(refs)
    receipts = [json.loads(receipt) for source,version,receipt in db.exec_driver_sql(
        "SELECT source,version,receipt FROM delivery_completion WHERE w=? AND a=?",scope)
        if f"{source}@{version}" in refs]
    if receipts:
        result["completion_receipts"] = receipts


def resolve_case(db, scope, event, operator):
    sql = db.exec_driver_sql
    aliases = [(k,v) for k,v in (("thread", event.thread_ref), ("request", event.request_ref)) if v]
    matches = {case for k,v in aliases if (case := sql(
        "SELECT complaint FROM conversation_ref WHERE w=? AND a=? AND kind=? AND ref=?",
        (*scope,k,v)).scalar())}
    if len(matches) > 1:
        raise HTTPException(409, "Thread and request belong to different complaints.")
    if matches:
        case = matches.pop()
    else:
        case = "C-" + uuid.uuid4().hex
        sql("INSERT INTO complaint(w,a,id,owner) VALUES (?,?,?,?)", (*scope,case,operator))
        sql("INSERT INTO conversation_ref VALUES (?,?,?,?,?)", (*scope,"thread",case,case))
    for kind, ref in aliases:
        sql("INSERT OR IGNORE INTO conversation_ref VALUES (?,?,?,?,?)", (*scope,kind,ref,case))
    return case


def receive(db, scope, event, operator, *, queue_interpretation=True):
    sql = db.exec_driver_sql
    sql("BEGIN IMMEDIATE")
    identity = (*scope, event.mailbox, event.message_id)
    digest = fingerprint(event)
    old = sql("SELECT digest,receipt FROM intake_receipt WHERE w=? AND a=? AND mailbox=? AND external_id=?",
              identity).first()
    if old:
        if digest != old.digest:
            raise HTTPException(409, "Message ID already received with different content.")
        return json.loads(old.receipt)
    case = resolve_case(db, scope, event, operator)
    args = (*scope, case)
    before = snapshots(db, scope, Inventory(db, scope))
    internal = uuid.uuid4().hex
    sql("INSERT INTO message VALUES (?,?,?,?,?,?)", (*args, internal, event.sender, event.text))
    customer_followup = event.sender=="customer" and not courtesy_reply(event)
    if customer_followup or event.challenged_issues:
        record_challenges(db,args,event,internal)
    outcomes = []
    for pos, data in enumerate(event.attachments, 1):
        item = data if isinstance(data, dict) else {}
        result = dict(position=pos, filename=str(item.get("filename", "(unnamed)")),
                      adapter=str(item.get("adapter", "(unknown)")), refs=[], receipt_id=None)
        try:
            export = Export.model_validate(data)
            saved = save_export(db, scope, export, case, event.sender)
            result.update(status=saved["status"], reason=saved.get("reason", ""), receipt_id=saved["receipt_id"])
            if saved["status"] == "accepted":
                result["refs"] = saved["refs"]
                for idx, ref in enumerate(saved["refs"]):
                    sid, ver = ref.rsplit("@", 1)
                    sql("INSERT INTO attachment VALUES (?,?,?,?,?,?,?)",
                        (*args,internal,f"{pos}/{idx}",sid,int(ver)))
        except (InvalidExport, ValidationError) as exc:
            result.update(status="rejected", reason=str(exc) if isinstance(exc, InvalidExport)
                          else "Expected adapter, filename and CSV content.")
        outcomes.append(result)
    inventory = Inventory(db, scope)
    sync_case(db, args, inventory)
    sources = {s["ref"]:s for s in evidence_view(db, args, inventory)["sources"]}
    for outcome in outcomes:
        pending = [sources[ref]["reason"] for ref in outcome["refs"] if sources[ref]["status"] == "pending"]
        if pending:
            outcome.update(status="pending", reason=" ".join(dict.fromkeys(pending)))
        sql("INSERT INTO attachment_outcome VALUES (?,?,?,?,?,?,?,?,?,?)",
            (*args, internal, outcome["position"], outcome["filename"], outcome["adapter"], outcome["status"],
             outcome["reason"], outcome["receipt_id"]))
    revisions = publish(db, scope, before, event.sender, "message_received",
                        {"message":event.message_id, "attachments":outcomes}, case, customer_followup=customer_followup)
    received = timestamp()
    result = dict(receipt_id=internal, case_id=case, message_id=event.message_id,
                  facts_revision=revisions[case], received=received, attachments=outcomes)
    add_completions(db,scope,result,(ref for outcome in outcomes for ref in outcome["refs"]))
    sql("INSERT INTO intake_receipt VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (*identity,case,internal,digest,canonical(result),event.thread_ref,event.request_ref,received,
         event.message_date.isoformat() if event.message_date else None))
    if queue_interpretation:
        enqueue(db, args, internal, revisions[case])
    return result


def available_records(db, args, inventory, view):
    """Account imports can be brought into a complaint even without a known business reference."""
    visible = {s["ref"] for s in view["sources"]}
    refs = set()
    for details in db.exec_driver_sql("""SELECT details FROM import_receipt WHERE w=? AND a=?
            AND status='accepted' AND json_extract(details,'$.case_id') IS NULL""", args[:2]).scalars():
        refs.update(json.loads(details)["refs"])
    return [dict(ref=ref, kind=inventory.sources[ref]["kind"], reason=inventory.match(inventory.sources[ref])[1],
                 candidates=[dict(invoice=i,line=l) for i,l in sorted(inventory.clerk_candidates(inventory.sources[ref]))])
            for ref in sorted(refs-visible) if inventory.sources[ref]["current"]]


def confirm(db, scope, case, choice, operator):
    db.exec_driver_sql("BEGIN IMMEDIATE")
    args = (*scope,case)
    if revision(db, args) != choice.expected_revision:
        raise HTTPException(409, "Facts changed. Refresh the complaint before choosing a line.")
    inventory = Inventory(db, scope)
    before = snapshots(db, scope, inventory)
    target = (choice.invoice, choice.line)
    if target not in inventory.bills:
        raise HTTPException(404, "Invoice line not found.")
    if choice.source_ref:
        visible = {s["ref"] for s in before[case]["sources"] + available_records(db,args,inventory,before[case])}
        if choice.source_ref not in visible:
            raise HTTPException(404, "Record not found.")
        src = inventory.sources[choice.source_ref]
        if not src["current"] or target not in inventory.clerk_candidates(src):
            raise HTTPException(422, "Choose a current record and a compatible invoice line.")
        link_evidence(db, args, src)
    db.exec_driver_sql("INSERT OR IGNORE INTO case_line VALUES (?,?,?,?,?)", (*args,*target))
    if choice.source_ref:
        db.exec_driver_sql("""INSERT INTO confirmed_mapping VALUES (?,?,?,?,?,?,?)
            ON CONFLICT(w,a,complaint,source,version) DO UPDATE SET invoice=excluded.invoice,line=excluded.line""",
            (*args,src["id"],src["version"],*target))
    publish(db, scope, before, operator, "line_confirmed", choice.model_dump(), case)
    return {"facts_revision":revision(db,args)}
