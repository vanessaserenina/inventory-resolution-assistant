"""Standalone price comparison for the fictional distributor's flat-net orders."""
import json
import os
from collections import defaultdict


def has_acceptance(fields):
    marker = fields["acceptance"].strip().casefold()
    return marker not in {"", "no", "none", "unknown", "pending", "draft", "unsigned",
                          "unaccepted", "not accepted", "not signed", "rejected", "n/a"}


def agreement_selection(records, bill, quantity):
    by_id = defaultdict(list)
    reasons = {}
    applicable = {}
    uncertain = []
    for ref, kind, f in records:
        if f["order"] != bill["order"] or any(f[k] and f[k] != bill[k] for k in ("line","sku")):
            reasons[ref] = "Order or item differs from the billed line."
            continue
        by_id[f["agreement_id"]].append((ref,kind,f))
        if f["source_id"] != f["agreement_id"]:
            by_id[f["source_id"]].append((ref,kind,f))
        if not f["effective_from"] <= bill["order_date"] <= f["effective_to"]:
            reasons[ref] = "Outside the effective dates on the order date."
        elif not int(f["min_boxes"]) <= quantity <= int(f["max_boxes"]):
            reasons[ref] = f"The quantity tier excludes {quantity} billed boxes."
        elif not has_acceptance(f):
            reasons[ref] = "Supply the acceptance record."
            uncertain.append(ref)
        else:
            applicable[ref] = (kind,f)

    superseded = set()
    for ref,(kind,f) in applicable.items():
        visited = {f["agreement_id"]}
        current = f
        ancestors = []
        while current["supersedes_id"]:
            predecessor = current["supersedes_id"]
            options = by_id.get(predecessor, [])
            if (predecessor in visited or len(options) != 1 or not has_acceptance(current)
                    or not has_acceptance(options[0][2])):
                reasons[ref] = "Identify the accepted predecessor and governing amendment."
                uncertain.append(ref)
                break
            visited.add(predecessor)
            parent,_,current = options[0]
            ancestors.append(parent)
        else:
            superseded.update(ancestors)
    for ref in superseded:
        reasons[ref] = "Explicitly superseded by an applicable accepted amendment."
    governing = sorted(applicable.keys() - superseded)
    if any(ref not in superseded for ref in uncertain):
        problem = " ".join(dict.fromkeys(reasons[r] for r in uncertain if r not in superseded))
    elif len(governing) > 1:
        problem = "Identify which accepted agreement governs and supply its accepted superseding amendment."
    elif not governing:
        problem = "Supply the accepted agreement for this order date, item and billed quantity tier."
    else:
        ref = governing[0]
        _, f = applicable[ref]
        if (f["unit"],f["currency"],f["terms"]) != (bill["unit"],bill["currency"],bill["terms"]) or (
                f["terms"] != "flat net no tax or discount"):
            problem = "Confirm the accepted unit, currency, tax and discount terms against the order."
        else:
            reasons[ref] = "Accepted for this order, item, date, quantity tier and flat-net terms."
            return ref, f, reasons, None
    for ref in governing:
        reasons.setdefault(ref,problem)
    return None, None, reasons, problem


def assess(db,args,issue,inventory,view, *, retained=None):
    invoice,line = issue["invoice"],issue["line"]
    finding = dict(category="price",invoice=invoice,line=line,scope=issue["coverage"],target=invoice,
                   billed=None,action=None,effect={},owner="AR clerk",state="Needs review",sources=[],
                   candidates={},basis={},reason="Confirm the billed invoice line and eligible pricing coverage.")
    bills, agreements = [], []
    unlinked = {}
    pending = False
    for row in view["sources"]:
        if row["status"] == "superseded":
            continue
        ref,kind = row["ref"],row["kind"]
        f = inventory.sources[ref]["fields"]
        if kind == "invoice" and row["status"] == "accepted" and (f["invoice"],f["line"]) == (invoice,line):
            bills.append((ref,f))
        if kind in ("agreement","amendment"):
            if row["status"] == "accepted" and (row["invoice"],row["line"]) == (invoice,line):
                agreements.append((ref,kind,f))
            elif row["status"] == "pending" and any((c["invoice"],c["line"]) == (invoice,line) for c in row["candidates"]):
                pending = True
                unlinked[ref] = row["reason"]
    if issue["provisional"] or len(bills) != 1:
        return finding
    bill_ref,bill = bills[0]
    quantity = int(bill["billed_boxes"])
    finding.update(billed=quantity,target=bill["order"],sources=[bill_ref])
    if issue["coverage"] != "Whole line" and retained is None:
        return finding
    ref,agreement,reasons,problem = agreement_selection(agreements,bill,quantity if retained is None else retained)
    if retained is not None and not problem:
        billed_ref, _, _, _ = agreement_selection(agreements,bill,quantity)
        if billed_ref and billed_ref != ref:
            problem = "Confirm which accepted quantity tier governs retained boxes."
    reasons.update(unlinked)
    finding.update(candidates=reasons,sources=sorted([bill_ref,*reasons]))
    if pending:
        problem = "Confirm the accepted order and line for the ambiguous sales record."
    if problem:
        finding.update(action="request",state="Awaiting evidence",owner="sales",reason=problem,
                       effect=dict(record=problem,target=bill["order"],sku=bill["sku"],order_date=bill["order_date"],
                                   quantity_boxes=quantity,unit=bill["unit"],currency=bill["currency"]))
        return finding
    billed_rate,agreed_rate = int(bill["unit_sen"]),int(agreement["unit_sen"])
    eligible = quantity if retained is None else retained
    amount = eligible * (billed_rate-agreed_rate)
    basis = dict(invoice_source=bill_ref,agreement_source=ref,quantity_boxes=eligible,
                 billed_unit_sen=billed_rate,agreed_unit_sen=agreed_rate,adjustment_sen=amount)
    finding.update(basis=basis,reason=f"{eligible} boxes × ({billed_rate} − {agreed_rate}) sen = {amount} sen.")
    if retained is not None:
        return finding
    if amount < 0 or not quantity or amount > 2**63-1:
        finding["reason"] += " Review the billed quantity and underbilling or unsupported amount."
        return finding
    if amount == 0:
        finding.update(action="explanation",state="Open")
        return finding
    scope = (*args[:2],invoice,line)
    overlap = db.exec_driver_sql("""SELECT id FROM remedy WHERE w=? AND a=? AND invoice=? AND line=?
        AND issue!=? LIMIT 1""",(*scope,issue["id"])).scalar()
    own = db.exec_driver_sql("SELECT id FROM remedy WHERE w=? AND a=? AND issue=?",(*args[:2],issue["id"])).scalar()
    for source_ref,s in inventory.sources.items():
        f = s["fields"]
        if (s["current"] and (s["kind"],f.get("status")) in {("approval","staged"),("billing_completion","posted")}
                and f["invoice"] == invoice and f["remedy"] != own
                and any(c["line"] == line for c in json.loads(f["components"]))):
            overlap = source_ref
            break
    if overlap:
        finding["reason"] += " Review overlapping staged or posted coverage: " + overlap
        return finding
    linked = db.exec_driver_sql("""SELECT 1 FROM issue i JOIN complaint_issue c
        ON (i.w,i.a,i.id)=(c.w,c.a,c.issue) WHERE i.w=? AND i.a=? AND i.invoice=? AND i.line=?
        AND i.category='delivery' AND i.state!='Resolved' LIMIT 1""",scope).first()
    if linked:
        finding["reason"] += " Reconcile the linked delivery claim before staging."
        return finding
    if os.getenv("DESK_GUIDED") == "1":
        receipts = {s["fields"]["receiving_event"]: int(s["fields"]["accepted_boxes"])
                    for s in inventory.sources.values() if s["kind"] == "receipt" and s["current"]
                    and s["fields"]["signed"] == "yes" and inventory.match(s)[0] == {(invoice, line)}}
        if sum(receipts.values()) != quantity:
            finding.update(reason="The signed quantity differs from the bill. Confirm retained coverage "
                                  "before applying a price difference to the whole line.")
            return finding
    finding.update(action="credit",owner="billing",state="Open",effect=dict(coverage=issue["coverage"],
                   quantity_boxes=quantity,amount_sen=amount),projected_line_sen=quantity*billed_rate-amount)
    return finding
