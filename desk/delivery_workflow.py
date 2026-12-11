"""Recompute confirmed delivery issues on their writer's SQLite transaction."""
import json
import re
import uuid
from itertools import groupby
from operator import itemgetter

from fastapi import HTTPException

from .audit import record_event
from .correspondence import courtesy_text
from . import rechecks
from .domain.delivery import assess
from .domain.credit_evidence import credit_matches, current_receipts
from .domain import payments, price, reconciliation
from .evidence import Inventory, evidence_view, link_evidence


def linked_issues(db, args, payment_pass):
    return db.exec_driver_sql("""SELECT i.* FROM complaint_issue c JOIN issue i
        ON (i.w,i.a,i.id)=(c.w,c.a,c.issue) WHERE c.w=? AND c.a=? AND c.complaint=?
        AND ((?=0 AND i.category IN ('delivery','price')) OR (?=1 AND i.category='payment'))
        ORDER BY i.id""", (*args, payment_pass, payment_pass)).mappings().all()


def parents(db, scope, issue):
    return db.exec_driver_sql("SELECT complaint FROM complaint_issue WHERE w=? AND a=? AND issue=?",
                              (*scope,issue)).scalars().all()


def audit_issue(db, scope, issue, kind, actor, details):
    for case in parents(db,scope,issue):
        record_event(db,dict(w=scope[0],a=scope[1]),case,kind,actor,
                     {"issue":issue,**details},material=True)


def courtesy_reply(event):
    return not event.challenged_issues and not event.attachments and courtesy_text(event.text)


SIGNED_PROOF_DISPUTE = re.compile(
    r"\b(dispute|challenge|reject|forged|wrong|invalid)\w*\b.{0,40}\b(receipt|signature|proof)\b"
    r"|\b(receipt|signature|proof)\b.{0,40}\b(wrong|forged|invalid|disputed)\b"
    r"|\b(never|did not|didn't) sign\b", re.I)


def named_invoices(rows,text):
    return {r["invoice"] for r in rows if r["invoice"] and
            re.search(r"(?<![\w-])"+re.escape(r["invoice"])+r"(?![\w-])",text,re.I)}


def record_challenges(db,args,event,message):
    """A challenge requests verification. It cannot reverse a posting."""
    rows = db.exec_driver_sql("""SELECT i.id,i.category,i.invoice,f.body,
        (i.state='Resolved' OR json_extract(f.body,'$.action')='review_outcome') AS reviewable
        FROM complaint_issue c JOIN issue i ON (c.w,c.a,c.issue)=(i.w,i.a,i.id)
        LEFT JOIN delivery_finding f ON (f.w,f.a,f.complaint,f.issue)=(c.w,c.a,c.complaint,c.issue)
        AND f.seq=(SELECT max(seq) FROM delivery_finding WHERE
            (w,a,complaint,issue)=(c.w,c.a,c.complaint,c.issue))
        WHERE c.w=? AND c.a=? AND c.complaint=?""",
        args).mappings().all()
    reviewable = {r["id"] for r in rows if r["body"] and r["reviewable"]}
    targets = set(event.challenged_issues)
    if targets and (event.sender!="customer" or targets-reviewable):
        raise HTTPException(422,"Choose a resolved issue on this complaint for the customer challenge.")
    proof_dispute = SIGNED_PROOF_DISPUTE.search(event.text)
    if not targets:
        subjects = {"price":r"\b(price|rate|agreement|pricing)\b",
                    "payment":r"\b(payment|allocation|transfer|remittance)\b",
                    "delivery":r"\b(receipt|signature|delivery|shipment|carrier)\b"}
        invoice_rows = rows
        if proof_dispute:
            # A reply may name a registered invoice before its delivery issue is linked.
            invoice_rows = db.exec_driver_sql("SELECT id AS invoice FROM invoice WHERE w=? AND a=?",
                                              args[:2]).mappings()
        invoices = named_invoices(invoice_rows,event.text)
        candidates = [r for r in rows if not invoices or r["invoice"] in invoices]
        categories = {category for category,pattern in subjects.items() if re.search(pattern,event.text,re.I)}
        if proof_dispute and not categories:
            categories.add("delivery")
        # Ambiguous follow-ups on settled work need a clerk to verify scope.
        targets = {r["id"] for r in candidates if not categories or r["category"] in categories}
        if not targets and not proof_dispute:
            targets = {r["id"] for r in candidates}
    if proof_dispute:
        # Capture scope before filtering out open investigations. A first message
        # without linked issues can be scoped by its later clerk-confirmed claims.
        record_event(db,dict(w=args[0],a=args[1]),args[2],"signed_proof_disputed","customer",
                     dict(message=message,issues=sorted(targets)),material=False)
    targets.intersection_update(reviewable)
    if not targets:
        return
    challenge = uuid.uuid4().hex
    for r in rows:
        if r["id"] in targets:
            finding = json.loads(r["body"])
            basis = finding.get("basis") or {}
            refs = [basis["agreement_source"]] if basis.get("agreement_source") else finding["sources"]
            for case in parents(db,args[:2],r["id"]):
                record_event(db,dict(w=args[0],a=args[1]),case,"outcome_challenged","customer",
                             dict(issue=r["id"],challenge=challenge,sources=refs),material=False)


def proof_disputed(db, scope, issue):
    rows = db.exec_driver_sql("""SELECT m.body, h.details, k.span
        FROM complaint_issue c JOIN message m ON (m.w,m.a,m.complaint)=(c.w,c.a,c.complaint)
        LEFT JOIN history h ON (h.w,h.a,h.complaint)=(m.w,m.a,m.complaint)
            AND h.kind='signed_proof_disputed' AND json_extract(h.details,'$.message')=m.id
        LEFT JOIN claim k ON (k.w,k.a,k.complaint,k.message,k.issue)=(m.w,m.a,m.complaint,m.id,c.issue)
        WHERE c.w=? AND c.a=? AND c.issue=? AND m.sender='customer'""",
        (*scope,issue["id"])).mappings()
    for row in rows:
        if row["details"]:
            targets = json.loads(row["details"])["issues"]
            if issue["id"] in targets or (not targets and SIGNED_PROOF_DISPUTE.search(row["span"] or "")):
                return True
        elif SIGNED_PROOF_DISPUTE.search(row["body"]):
            # Legacy disputes without a recoverable scope retain their proof hold.
            return True
    return False


def delivery_investigation(db, args, issue, inventory, view, *, compound=False):
    sql = db.exec_driver_sql
    challenged = proof_disputed(db,args[:2],issue)
    linked_price = sql("""SELECT 1 FROM issue i WHERE w=? AND a=? AND invoice=? AND line=?
        AND category='price' AND EXISTS (SELECT 1 FROM complaint_issue c
        WHERE (c.w,c.a,c.issue)=(i.w,i.a,i.id)) LIMIT 1""", (*args[:2],issue["invoice"],issue["line"])).first()
    finding = assess(issue,inventory,view,challenged=challenged,linked_price=bool(linked_price) and not compound)
    if finding["action"] not in ("credit","replacement"):
        return finding
    own = sql("SELECT id FROM remedy WHERE w=? AND a=? AND issue=?",(*args[:2],issue["id"])).scalar()
    coverage = finding["effect"]["coverage"]
    # Only a separately identified final shortage proves disjoint coverage.
    other_shortages = {s["fields"]["coverage"] for s in inventory.sources.values()
                       if s["current"] and s["kind"]=="fulfillment" and s["fields"]["final"]=="yes"
                       and int(s["fields"]["unshipped_boxes"])>0
                       and inventory.match(s)[0]=={(issue["invoice"],issue["line"])}
                       and s["fields"]["coverage"]!=coverage}
    for ref, fields in payments.records(inventory,"approval","billing_completion"):
        if fields["invoice"]!=issue["invoice"] or fields["remedy"]==own or fields["status"] not in ("staged","posted"):
            continue
        parts = json.loads(fields["components"])
        if any(part["line"]==issue["line"] and part["coverage"] not in other_shortages for part in parts):
            finding.update(action=None,effect={},state="Needs review",owner="AR clerk",
                           reason=f"Review the existing shortage coverage in {ref} before another remedy.",
                           original_receipt=dict(id=fields["external_id"],source=ref),
                           sources=sorted(set(finding["sources"]) | {ref}))
            break
    return finding


def investigation(db,args,issue,inventory,view):
    evaluate = price.assess if issue["category"] == "price" else delivery_investigation
    result = evaluate(db,args,issue,inventory,view)
    conflicts = quarantined_refs(db,args[:2]).intersection(result["sources"])
    if conflicts:
        result.update(action=None,state="Needs review",owner="AR clerk",
                      reason="Verify a superseding version for conflicting source " + ", ".join(sorted(conflicts)) + ".")
    return result


def overlapping_credits(db, scope, inventory, issue, remedy, components):
    """Find other credit identities covering the units already explained by this receipt."""
    def units(component):
        coverage = component["coverage"]
        # Compound retained coverage may contain several signed receiving events.
        try:
            parsed = json.loads(coverage)
        except ValueError:
            parsed = None
        return set(parsed) if isinstance(parsed, list) and all(isinstance(v, str) for v in parsed) else {coverage}

    covered = set().union(*(units(c) for c in components))
    whole_price_line = issue["category"] == "price" and issue["coverage"] == "Whole line"

    def overlaps(parts):
        for part in parts:
            if (issue["invoice"], part["line"]) not in inventory.bills:
                return True  # An unidentified line cannot prove disjoint coverage.
            if part["line"] == issue["line"]:
                other = units(part)
                if whole_price_line or "Whole line" in covered | other or covered & other:
                    return True
        return False

    others, refs = set(), set()
    for ref, row in payments.records(inventory, "approval", "billing_completion"):
        if (row["invoice"] == issue["invoice"] and row["remedy"] != remedy and
                (inventory.sources[ref]["kind"], row["status"]) in {("approval", "staged"), ("billing_completion", "posted")}
                and overlaps(json.loads(row["components"]))):
            others.add(row["remedy"])
            refs.add(ref)
    for other, approved in db.exec_driver_sql("""SELECT id,approved FROM remedy WHERE w=? AND a=?
            AND invoice=? AND line=? AND id!=? AND kind='credit'""", (*scope, issue["invoice"], issue["line"], remedy)):
        effect = json.loads(approved)["effect"]
        if overlaps(effect.get("components") or [effect["component"]]):
            others.add(other)
    return sorted(others), refs


def hold_credit_overlap(finding, remedies, refs, receipt):
    finding.update(action=None, effect={}, state="Needs review", owner="billing", overlapping_credits=remedies,
                   sources=sorted(set(finding["sources"]) | refs),
                   reason=f"Billing must reconcile overlapping credit {', '.join(remedies)} with posted receipt {receipt}.")


def inspect_posted_credit(db, args, issue, inventory, finding):
    """Explain a corroborated credit covering the disputed line, retaining unrelated balances."""
    category = issue["category"]
    if category == "delivery" and (not finding.get("original_receipt") or
                                   (issue["invoice"], issue["line"]) not in inventory.bills):
        return
    expected = finding.get("basis", {}).get("adjustment_sen") if category == "price" else (
        finding["final_unshipped"] * int(inventory.bills[issue["invoice"], issue["line"]]["unit_sen"]))
    if not expected or expected <= 0:
        return
    reason = "shortage" if category == "delivery" else "price"
    if category == "delivery":
        # A historical credit for another shipment on the same line may have the same amount.
        coverage = {(f["coverage"], int(f["unshipped_boxes"])) for ref, f in payments.records(inventory, "fulfillment")
                    if ref in finding["sources"] and f["final"] == "yes" and f["disposition"].lower().strip() == "permanently unshipped"}
    matches = {}
    for ref, f in payments.records(inventory, "billing_completion"):
        if f["invoice"] != issue["invoice"] or f["status"] != "posted":
            continue
        components = [c for c in json.loads(f["components"]) if c["reason"] == reason and c["line"] == issue["line"]]
        if category == "delivery" and {(c["coverage"], c["quantity_boxes"]) for c in components} != coverage:
            continue
        if category == "price" and sum(c["quantity_boxes"] for c in components) != finding["basis"]["quantity_boxes"]:
            continue
        if components and sum(c["amount_sen"] for c in components) == expected:
            matches[f["remedy"], f["external_id"]] = ref, components
    if len(matches) != 1:
        if matches:
            finding.update(action=None, effect={}, state="Needs review", owner="billing",
                           reason="Reconcile multiple posted credits for the same disputed coverage.",
                           sources=sorted(set(finding["sources"]) | {ref for ref, _ in matches.values()}))
        return
    conflicts = quarantined_refs(db, args[:2])
    if conflicts.intersection(finding["sources"]):
        return
    balance = payments.assess(db, args, dict(issue, coverage=None), inventory, conflicts)
    (remedy, receipt), (ref, components) = next(iter(matches.items()))
    approvals = {r for r, f in payments.records(inventory, "approval") if f["invoice"] == issue["invoice"]
                 and f["remedy"] == remedy and f["status"] == "staged"}
    local_receipt = db.exec_driver_sql("""SELECT 1 FROM delivery_completion WHERE w=? AND a=? AND remedy=?
        AND source=? AND version=?""", (*args[:2], remedy, inventory.sources[ref]["id"], inventory.sources[ref]["version"])).first()
    if balance["balance_sen"] is None or not (approvals or local_receipt) or not (approvals | {ref}) <= set(balance["sources"]):
        return
    finding.pop("projected_line_sen", None)
    finding.update(action="explanation", effect={}, owner="AR clerk", state="Open", balance_sen=balance["balance_sen"],
                   posted_credit_sen=expected,
                   original_receipt=dict(id=receipt, source=ref), sources=sorted(set(finding["sources"]) | set(balance["sources"])),
                   reason=f"Billing posted the {expected}-sen {reason} credit under receipt {receipt}. "
                          f"The remaining invoice balance is {balance['balance_sen']} sen. Prepare the customer update.")
    others, refs = overlapping_credits(db, args[:2], inventory, issue, remedy, components)
    if others:
        hold_credit_overlap(finding, others, refs, receipt)


def quarantined_refs(db,scope):
    conflicts = set()
    for details in db.exec_driver_sql("""SELECT details FROM import_receipt
            WHERE w=? AND a=? AND status='quarantined'""",scope).scalars():
        receipt = json.loads(details)
        # Phase 2 receipts listed the conflicting immutable versions in the reason.
        conflicts.update(receipt.get("conflicts") or receipt["reason"].partition(": ")[2].split(", "))
    return conflicts


def reconcile_posted_credit(db, scope, inventory, remedy, effect, finding):
    """Keep the posting immutable, but require its current evidence before a final send."""
    receipt = finding["completion"]
    original = inventory.sources[receipt["source"]]["id"]
    verified, related = current_receipts(inventory, remedy["invoice"], remedy["id"], effect, original,
                                         receipt["external_id"], quarantined_refs(db, scope))
    if not verified:
        totals = ", ".join(f"{ref} ({f['total_sen']} sen)" for ref, f in sorted(related.items()))
        finding.update(state="Needs review", owner="billing", action=None, effect={}, completion_disputed=True,
                       sources=sorted(set(finding["sources"]) | related.keys() | {receipt["source"]}),
                       reason=f"Reconcile posted receipt {receipt['external_id']} ({receipt['posted_sen']} sen) "
                              f"with current billing evidence: {totals or 'no matching receipt'}.")


def replacement_matches(remedy, effect, fields):
    return (fields["remedy"] == remedy["id"] and fields["invoice"] == remedy["invoice"]
            and fields["line"] == remedy["line"] and fields["status"] == "received"
            and fields["signed"] == "yes" and fields["unit"] == "box"
            and int(fields["accepted_boxes"]) == effect["quantity_boxes"]
            and all(fields[k] == effect[k] for k in ("receipt_id", "receiving_event", "shipment")))


def reconcile_received_replacement(db, scope, inventory, remedy, effect, finding):
    """Keep the completion and its audit trail while checking what receiving now confirms."""
    receipt = finding["completion"]
    original = inventory.sources[receipt["source"]]["id"]
    related = {ref: s for ref, s in inventory.sources.items()
               if s["current"] and s["kind"] == "replacement_completion"
               and (s["id"] == original or s["fields"]["receiving_event"] == receipt["external_id"])}
    if (not any(s["id"] == original for s in related.values())
            or quarantined_refs(db, scope).intersection(related)
            or not all(replacement_matches(remedy, effect, s["fields"]) for s in related.values())):
        finding.update(state="Needs review", owner="receiving", action=None, effect={}, completion_disputed=True,
                       reason=f"Ask receiving to reconcile the current signed receipt, shipment and accepted box "
                              f"count with recorded replacement {receipt['external_id']}.")
    if finding.get("completion_disputed") or related.keys() != {receipt["source"]}:
        finding["sources"] = sorted(set(finding["sources"]) | related.keys() | {receipt["source"]})


def matching_completion(db, scope, remedy, inventory):
    approved = json.loads(remedy["approved"])
    effect = approved["effect"]
    credit = remedy["kind"] == "credit"
    kind = "billing_completion" if credit else "replacement_completion"
    records = [s for s in inventory.sources.values() if s["current"] and s["kind"] == kind
               and s["fields"]["remedy"] == remedy["id"]]
    conflicts = quarantined_refs(db,scope)
    if any(f'{s["id"]}@{s["version"]}' in conflicts for s in records):
        return None, "Verify a superseding completion record for the quarantined conflict."
    matches = []
    for source in records:
        f = source["fields"]
        if f["invoice"] != remedy["invoice"]:
            continue
        if credit:
            external = f["external_id"]
            if not credit_matches(effect, f):
                continue
        else:
            external = f["receiving_event"]
            if not replacement_matches(remedy, effect, f):
                continue
        # The same external identity must describe exactly one business event account-wide.
        identity = "external_id" if credit else "receiving_event"
        values = {tuple(sorted((k,v) for k,v in other["fields"].items() if k not in ("source_id","version")))
                  for other in inventory.sources.values() if other["current"] and other["kind"] == kind
                  and other["fields"][identity] == external}
        used = db.exec_driver_sql("""SELECT 1 FROM delivery_completion
            WHERE w=? AND a=? AND kind=? AND external_id=?""", (*scope,kind,external)).first()
        if len(values) == 1 and not used:
            matches.append((source,external))
    if matches and len({external for _,external in matches}) == 1:
        return matches[0], None
    reason = "Completion does not uniquely match the approved details." if records else "Awaiting matching completion."
    return None, reason


def finish(db, scope, remedy, source, external):
    sql = db.exec_driver_sql
    effect = json.loads(remedy["approved"])["effect"]
    receipt = dict(id=uuid.uuid4().hex,remedy=remedy["id"],external_id=external,
                   source=f'{source["id"]}@{source["version"]}',kind=source["kind"],
                   quantity_boxes=effect["quantity_boxes"],posted_sen=effect["amount_sen"])
    if "components" in effect:
        receipt["components"] = effect["components"]
    sql("INSERT INTO delivery_completion VALUES (?,?,?,?,?,?,?,?)",
        (*scope,remedy["id"],source["kind"],external,source["id"],source["version"],json.dumps(receipt)))
    if remedy["kind"] == "credit":
        for part in effect.get("components") or [effect["component"]]:
            sql("INSERT INTO credit_entry VALUES (?,?,?,?,?)",
                (*scope,remedy["id"],part["component_id"],part["amount_sen"]))
        sql("UPDATE invoice SET revision=revision+1,posting_state='posted' WHERE w=? AND a=? AND id=?",
            (*scope,remedy["invoice"]))
    sql("UPDATE remedy SET state='completed' WHERE w=? AND a=? AND id=?",(*scope,remedy["id"]))
    sql("UPDATE issue SET effect_state='posted' WHERE w=? AND a=? AND id=?",(*scope,remedy["issue"]))
    for case in parents(db,scope,remedy["issue"]):
        sql("INSERT OR IGNORE INTO evidence_link VALUES (?,?,?,?,?)", (*scope,case,source["id"],source["version"]))
    category = sql("SELECT category FROM issue WHERE w=? AND a=? AND id=?",(*scope,remedy["issue"])).scalar_one()
    audit_issue(db,scope,remedy["issue"],category+"_completed",source["role"],receipt)
    if "components" in effect:
        price_issue = json.loads(remedy["approved"])["bundle_basis"]["price"]
        sql("UPDATE issue SET effect_state='posted' WHERE w=? AND a=? AND id=?",(*scope,price_issue))
        audit_issue(db,scope,price_issue,"price_completed",source["role"],receipt)


def compound_finding(db, args, issue, inventory, view, own=None):
    linked = reconciliation.members(db,args,issue)
    deliveries = [i for i in linked if i["category"] == "delivery"]
    prices = [i for i in linked if i["category"] == "price"]
    if not deliveries or not prices:
        return None
    if len(deliveries) != 1 or len(prices) != 1:
        return dict(action=None,owner="AR clerk",state="Needs review",reason="Reconcile competing claim scopes on this line.")
    shortage = delivery_investigation(db,args,deliveries[0],inventory,view,compound=True)
    if not own and not shortage["final_unshipped"]:
        return None
    conflicts = quarantined_refs(db,args[:2])
    def calculate(context,evidence,finding):
        return reconciliation.assess(db,context,deliveries[0],prices[0],inventory,evidence,finding,conflicts,own)
    result = calculate(args,view,shortage)
    if result["action"] == "reconcile":
        affected = set(parents(db,args[:2],deliveries[0]["id"])) | set(parents(db,args[:2],prices[0]["id"]))
        for case in sorted(affected - {args[2]}):
            context = (*args[:2],case)
            evidence = evidence_view(db,context,inventory,business=True)
            other = delivery_investigation(db,context,deliveries[0],inventory,evidence,compound=True)
            if calculate(context,evidence,other).get("bundle_basis") != result["bundle_basis"]:
                return dict(action=None,owner="AR clerk",state="Needs review",
                            reason="Review conflicting evidence or coverage in the linked complaints.")
    return result


def current_finding(db, args, issue, inventory, view, *, execute=False):
    sql = db.exec_driver_sql
    if issue["category"] == "payment":
        base = payments.assess(db, args, issue, inventory, quarantined_refs(db, args[:2]))
        if execute:
            payments.save_balance(db, args[:2], base)
    else:
        base = investigation(db,args,issue,inventory,view)
    scope = args[:2]
    key = (*scope,issue["id"])
    basis_key = "basis" if issue["category"] in ("price", "payment") else "groups"
    remedy = sql("""SELECT * FROM remedy WHERE w=? AND a=? AND issue=?""",key).mappings().first()
    compound_schema = sql("SELECT 1 FROM sqlite_master WHERE name='bundle_member'").first()
    if compound_schema and issue["category"] in ("delivery","price"):
        bundle = sql("""SELECT r.* FROM remedy r JOIN bundle_member b ON (b.w,b.a,b.remedy)=(r.w,r.a,r.id)
            WHERE b.w=? AND b.a=? AND b.issue=?""",key).mappings().first()
        if bundle:
            remedy = bundle
            approved = json.loads(bundle["approved"])
            origin = (*scope,approved["complaint"])
            original_view = view if origin == args else evidence_view(db,origin,inventory,business=True)
            derived = compound_finding(db,origin,issue,inventory,original_view,bundle["id"])
            base.update(derived or dict(action=None,reason="Verify the original linked claim scopes."))
        else:
            derived = compound_finding(db,args,issue,inventory,view)
            if derived and (derived["action"] or base["action"] != "request") and issue["category"] == "delivery":
                base.update(derived)
            elif derived and derived.get("retained_price_basis") and issue["category"] == "price":
                base.update(action=None,basis=derived["retained_price_basis"],reason=derived["reason"],
                            projected_line_sen=derived["projected_line_sen"])
            if base["action"] == "reconcile":
                balance = payments.assess(db,args,dict(issue,coverage=None),inventory,quarantined_refs(db,scope))["balance_sen"]
                if balance is None:
                    base.update(action=None,state="Needs review",owner="finance",reason="Verify the posted invoice balance.")
                else:
                    base.update(balance_sen=balance,projected_balance_sen=balance-base["effect"]["amount_sen"])
        if issue["category"] == "price" and base.get("retained_price_basis"):
            base["basis"] = base["retained_price_basis"]
    if (not remedy and not issue["provisional"] and issue["category"] in ("delivery", "price")
            and base["action"] is None and issue["line"] and not base.get("retained_price_basis")
            and not (issue["category"] == "delivery" and proof_disputed(db, scope, issue))):
        inspect_posted_credit(db, args, issue, inventory, base)
    if remedy:
        approved = json.loads(remedy["approved"])
        effect = approved["effect"]
        def still_supported(finding):
            if "components" in effect:
                expected = [{k:v for k,v in c.items() if k != "component_id"} for c in effect["components"]]
                return (finding["action"] == "reconcile" and finding["effect"]["components"] == expected
                        and finding["bundle_basis"] == approved["bundle_basis"])
            return (finding["action"] == remedy["kind"] and finding["effect"].items() <= effect.items()
                    and finding[basis_key] == approved[basis_key] and finding["billed"] == approved["billed"])
        matches = still_supported(base)
        if matches and remedy["state"] == "staged" and "components" not in effect:
            for parent in parents(db,scope,issue["id"]):
                if parent != args[2]:
                    other_args = (*scope,parent)
                    other = investigation(db,other_args,issue,inventory,evidence_view(db,other_args,inventory,business=True))
                    if not still_supported(other):
                        matches = False
                        break
        state = remedy["state"]
        if state == "staged" and not matches:
            state = "held"
            if execute:
                sql("UPDATE remedy SET state='held' WHERE w=? AND a=? AND id=?",(*scope,remedy["id"]))
                audit_issue(db,scope,issue["id"],issue["category"]+"_remedy_held",issue["category"]+" rules",
                            dict(remedy=remedy["id"],reason=base["reason"],sources=base["sources"]))
        reason = "Awaiting matching completion."
        if state == "staged":
            match, reason = matching_completion(db,scope,remedy,inventory)
            if execute and match:
                finish(db,scope,remedy,*match)
                state = "completed"
        base.update(action=None,remedy=remedy["id"],approved_effect=effect)
        if state == "completed":
            receipt = sql("SELECT receipt FROM delivery_completion WHERE w=? AND a=? AND remedy=?",
                          (*scope,remedy["id"])).scalar_one()
            base.update(completion=json.loads(receipt),state="Resolved",owner="AR clerk",
                        reason="Matching completion recorded. Customer update remains due.")
            if not matches:
                base.update(state="Needs review",reason="Reconcile changed evidence with the recorded completion.")
            if remedy["kind"] == "credit":
                others, refs = overlapping_credits(db, scope, inventory, issue, remedy["id"],
                                                   effect.get("components") or [effect["component"]])
                if others:
                    hold_credit_overlap(base, others, refs, base["completion"]["id"])
                reconcile_posted_credit(db, scope, inventory, remedy, effect, base)
            elif remedy["kind"] == "replacement":
                reconcile_received_replacement(db, scope, inventory, remedy, effect, base)
        elif state == "held":
            original = sql("SELECT receipt FROM action_receipt WHERE w=? AND a=? AND proposal=?",
                           (*scope,remedy["id"])).scalar()
            receipt_id = json.loads(original)["id"] if original else remedy["id"]
            base.update(state="Needs review",owner="AR clerk",prior_receipt=receipt_id,
                        original_receipt=json.loads(original) if original else {"id":receipt_id},
                        reason=f"Staged remedy held for review. Receipt {receipt_id}. " + base["reason"])
        else:
            base.update(state="Awaiting completion",owner="billing" if remedy["kind"]=="credit" else "receiving",
                        reason=reason or "Awaiting matching completion.")
    elif issue["category"] == "delivery" and base["action"] in ("credit","replacement"):
        # Distinct identified shortages can have separate remedies. If the original
        # shortage disappeared, a changed coverage label cannot prove disjoint units.
        shortage_keys = {(s["fields"]["shipment"],s["fields"]["coverage"]) for r in base["sources"]
                         if (s := inventory.sources[r])["kind"] == "fulfillment" and s["current"]
                         and s["fields"]["final"] == "yes" and int(s["fields"]["unshipped_boxes"]) > 0}
        new_key = (base["effect"]["shipment"],base["effect"]["coverage"])
        for id,shipment,coverage in sql("""SELECT id,shipment,coverage FROM remedy
                WHERE w=? AND a=? AND invoice=? AND line=?""",(*scope,base["invoice"],base["line"])):
            if (shipment,coverage) == new_key or (shipment,coverage) not in shortage_keys:
                base.update(action=None,state="Needs review",owner="AR clerk",reason="Coverage already reserved by remedy "+id+".")
                break
    elif base["action"] == "explanation":
        accepted = sql("""SELECT p.preview FROM proposal p JOIN action_receipt r
            ON (r.w,r.a,r.proposal,r.version)=(p.w,p.a,p.id,p.version)
            WHERE p.w=? AND p.a=? AND p.issue=? AND json_extract(p.preview,'$.action')='explanation'
            AND json_extract(r.receipt,'$.decision')='approve'""",key).scalars()
        if any(p[basis_key] == base[basis_key] and p["billed"] == base["billed"]
               and (not base.get("posted_credit_sen") or
                    (p.get("original_receipt") == base["original_receipt"] and p.get("balance_sen") == base["balance_sen"]
                     and set(p["sources"]) == set(base["sources"])))
               for p in map(json.loads,accepted)):
            base.update(action=None,state="Resolved",reason=f"Clerk accepted the sourced {issue['category']} explanation.")
    if base["state"]=="Resolved":
        # Older challenge events predate the shared challenge ID. Their immutable
        # complaint and sequence still identify exactly which events were reviewed.
        outstanding = sql("""SELECT coalesce(json_extract(details,'$.challenge'),complaint || ':' || seq)
            FROM history WHERE w=? AND a=? AND kind='outcome_challenged' AND json_extract(details,'$.issue')=?
            EXCEPT SELECT j.value FROM action_receipt r, json_each(r.receipt,'$.effect.challenges') j
            WHERE r.w=? AND r.a=? AND json_extract(r.receipt,'$.issue')=?
            AND json_extract(r.receipt,'$.effect.action')='review_outcome' ORDER BY 1""",(*key,*key)).scalars().all()
        if outstanding:
            owner = {"delivery":"delivery investigator","price":"sales","payment":"finance"}[issue["category"]]
            base.update(state="Needs review",action="review_outcome",owner=owner,effect=dict(challenges=outstanding),
                        reason=f"Verify the disputed {issue['category']} outcome against its supporting records.")
    requirement = None
    if base["action"] == "request":
        requirement = sql("""SELECT request FROM requirement WHERE w=? AND a=? AND issue=? AND owner=?
            AND record=? AND target=? AND open=1""", (*key,base["owner"],base["effect"]["record"],base["target"])).scalar()
    if execute:
        sql("UPDATE requirement SET open=0 WHERE w=? AND a=? AND issue=? AND open=1 AND request IS NOT ?",
            (*key,requirement))
    if requirement:
        base.update(action=None,request=requirement,reason=base["reason"]+" Request outstanding.")
    if issue["category"] == "price" and base["billed"] is not None and not base.get("posted_credit_sen"):
        bill = inventory.bills[(issue["invoice"],issue["line"])]
        credits = sql("""SELECT coalesce(sum(e.amount_sen),0) FROM credit_entry e JOIN remedy r
            ON (r.w,r.a,r.id)=(e.w,e.a,e.remedy) WHERE r.w=? AND r.a=? AND r.invoice=? AND r.line=?""",
            (*scope,issue["invoice"],issue["line"])).scalar_one()
        base["posted_line_sen"] = base["billed"] * int(bill["unit_sen"]) - credits
    return base


def refresh_account(db, scope, changed_cases=()):
    inventory = Inventory(db,scope)
    sql = db.exec_driver_sql
    advanced = set(changed_cases)
    indexed = sql("SELECT 1 FROM sqlite_master WHERE name='issue_dependency'").first()
    if indexed:
        rechecks.schedule(db,scope,inventory,advanced,quarantined_refs(db,scope))
    refresh_findings(db, scope, inventory, advanced, payment_pass=False)
    # Earlier migrations backfill delivery and pricing before payment tables exist.
    if sql("SELECT 1 FROM sqlite_master WHERE type='table' AND name='payment_balance'").first():
        deferred = set()
        if indexed:
            # Completion may have posted both components during the delivery pass.
            rechecks.schedule(db,scope,inventory,advanced,quarantined_refs(db,scope))
            deferred = set(sql("""SELECT q.issue FROM issue_recheck q JOIN issue i
                ON (q.w,q.a,q.issue)=(i.w,i.a,i.id) WHERE q.w=? AND q.a=? AND i.category='payment'
                AND i.effect_state!='posted' AND EXISTS (SELECT 1 FROM remedy r JOIN bundle_member b
                ON (r.w,r.a,r.id)=(b.w,b.a,b.remedy) WHERE (r.w,r.a,r.invoice)=(i.w,i.a,i.invoice)
                AND r.state='completed')""",scope).scalars())
        refresh_findings(db, scope, inventory, advanced, payment_pass=True,deferred=deferred)
        if indexed:
            for issue in sql("SELECT issue FROM issue_recheck WHERE w=? AND a=?",scope).scalars().all():
                if issue not in deferred:
                    sql("DELETE FROM issue_recheck WHERE w=? AND a=? AND issue=?",(*scope,issue))


def refresh_unposted_payments(db):
    """Reassess saved proposals after a payment authority rule changes."""
    issues = db.exec_driver_sql("""SELECT w,a,id FROM issue WHERE category='payment'
        AND provisional=0 AND effect_state!='posted' ORDER BY w,a,id""").all()
    for scope, scoped_issues in groupby(issues, key=itemgetter(0, 1)):
        inventory, advanced = Inventory(db, scope), set()
        for issue in scoped_issues:
            refresh_findings(db, scope, inventory, advanced, payment_pass=True, only=issue.id)


def refresh_findings(db, scope, inventory, advanced, payment_pass, *, deferred=(), only=None):
    sql = db.exec_driver_sql
    for case in sql("SELECT id FROM complaint WHERE w=? AND a=?",scope).scalars().all():
        args = (*scope,case)
        issues = linked_issues(db,args,payment_pass)
        if not issues:
            continue
        view = evidence_view(db,args,inventory,business=True)
        initial_revision = sql("SELECT facts_revision FROM complaint WHERE w=? AND a=? AND id=?",args).scalar_one()
        for issue in issues:
            if only is not None and issue["id"] != only:
                continue
            if issue["id"] in deferred:
                # Publish the posted balance atomically. The worker publishes eligibility separately.
                balance = payments.assess(db,args,issue,inventory,quarantined_refs(db,scope))
                payments.save_balance(db,scope,balance)
                continue
            finding = current_finding(db,args,issue,inventory,view,execute=only is None)
            # A finding can cite a conflicting record precisely because it fails
            # the invoice/line match. Persist its exact version for clerk inspection.
            for ref in finding["sources"]:
                link_evidence(db, args, inventory.sources[ref])
            key = (*args,issue["id"])
            old = sql("""SELECT seq,body FROM delivery_finding WHERE w=? AND a=? AND complaint=?
                AND issue=? ORDER BY seq DESC LIMIT 1""",key).first()
            if old and json.loads(old.body) == finding:
                continue
            rev = sql("SELECT facts_revision FROM complaint WHERE w=? AND a=? AND id=?",args).scalar_one()
            if old and case not in advanced and rev == initial_revision:
                rev = record_event(db,dict(w=scope[0],a=scope[1]),case,issue["category"]+"_rechecked",issue["category"]+" rules",
                                   dict(issue=issue["id"],sources=finding["sources"],reason=finding["reason"]),material=True)
                advanced.add(case)
            sql("INSERT INTO delivery_finding VALUES (?,?,?,?,?,?,?)",
                (*key,old.seq+1 if old else 1,rev,json.dumps(finding)))
            sql("""UPDATE issue SET owner=?,state=?,revision=revision+1 WHERE w=? AND a=? AND id=?""",
                (finding["owner"],finding["state"],*scope,issue["id"]))
