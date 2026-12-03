"""Reconcile one confirmed shortage with the price of the goods actually retained."""
import json

from . import payments, price


def members(db, args, issue):
    return db.exec_driver_sql("""SELECT i.* FROM issue i JOIN complaint_issue c
        ON (c.w,c.a,c.issue)=(i.w,i.a,i.id) WHERE c.w=? AND c.a=? AND c.complaint=?
        AND i.invoice=? AND i.line=? AND i.category IN ('delivery','price') ORDER BY i.id""",
        (*args,issue["invoice"],issue["line"])).mappings().all()


def overlap(db, scope, inventory, invoice, line, own):
    for row in db.exec_driver_sql("""SELECT r.id,coalesce(d.receipt,a.receipt) AS receipt
            FROM remedy r LEFT JOIN delivery_completion d ON (d.w,d.a,d.remedy)=(r.w,r.a,r.id)
            LEFT JOIN action_receipt a ON (a.w,a.a,a.proposal)=(r.w,r.a,r.id)
            WHERE r.w=? AND r.a=? AND r.invoice=? AND r.line=? AND r.id IS NOT ? ORDER BY r.id""",
            (*scope,invoice,line,own)):
        return json.loads(row.receipt) if row.receipt else {"id":row.id}
    for ref, f in payments.records(inventory,"approval","billing_completion"):
        if (f["invoice"] == invoice and f["remedy"] != own and f["status"] in ("posted","staged")
                and any(c["line"] == line for c in json.loads(f["components"]))):
            return {"id":f["external_id"],"source":ref,"remedy":f["remedy"],"components":json.loads(f["components"])}


def assess(db, args, delivery, pricing, inventory, view, shortage, conflicts, own=None):
    invoice, line = delivery["invoice"], delivery["line"]
    def review(reason, **details):
        return dict(action=None, state="Needs review", owner="AR clerk", reason=reason, **details)

    receipt = overlap(db,args[:2],inventory,invoice,line,own)
    if receipt:
        return review("Review overlapping coverage with the original receipt " + receipt["id"] + ".",
                      prior_receipt=receipt["id"],original_receipt=receipt)
    if shortage["action"] == "replacement":
        refs = [r for r in shortage["sources"] if inventory.sources[r]["kind"]=="replacement_authorization"]
        return review("Review replacement authorization and the linked price claim.", sources=shortage["sources"],
                      original_receipt={"source":refs[0]} if refs else None)
    if shortage["action"] != "credit":
        return review(shortage["reason"])
    billed, retained = shortage["line_billed"], shortage["signed"]
    effect = shortage["effect"]
    missing = effect["quantity_boxes"]
    if not retained or retained + missing != billed:
        return review("Verify signed coverage for all retained boxes on this line.")
    events = [event for group in shortage["groups"] for event in group["receiving_events"]]
    coverages = sorted({coverage for _,coverage,_ in events})
    if pricing["provisional"] or pricing["coverage"] not in ("Whole line", *coverages):
        return review("Confirm price coverage for the retained boxes.")
    if pricing["coverage"] != "Whole line" and coverages != [pricing["coverage"]]:
        return review("Confirm price coverage across all signed receiving events.")
    terms = price.assess(db,args,pricing,inventory,view,retained=retained)
    if not terms["basis"]:
        return review(terms["reason"])
    basis = terms["basis"]
    sources = sorted(set(shortage["sources"] + terms["sources"]))
    if conflicts.intersection(sources):
        return review("Resolve the quarantined evidence before reconciliation.")
    billed_rate, agreed_rate = basis["billed_unit_sen"], basis["agreed_unit_sen"]
    shortage_sen, price_sen = missing*billed_rate, retained*(billed_rate-agreed_rate)
    total = shortage_sen + price_sen
    if price_sen < 0 or total > 2**63-1 or billed*billed_rate-total != retained*agreed_rate:
        return review("Verify unit prices and the retained line total.")
    components = [
        dict(reason="shortage",line=line,coverage=effect["coverage"],quantity_boxes=missing,amount_sen=shortage_sen),
        dict(reason="price",line=line,coverage=coverages[0] if len(coverages)==1 else json.dumps(coverages),
             quantity_boxes=retained,amount_sen=price_sen),
    ]
    return dict(action="reconcile",state="Open",owner="billing",sources=sources,
                retained_price_basis=basis,projected_line_sen=retained*agreed_rate,
                reason=f"Stage {shortage_sen} sen for {missing} unshipped boxes and {price_sen} sen for {retained} retained boxes.",
                effect=dict(amount_sen=total,components=components,quantity_boxes=billed,
                            shipment=effect["shipment"],coverage=effect["coverage"]),
                bundle_basis=dict(delivery=delivery["id"],price=pricing["id"],signed_events=events,
                                  shortage_sources=shortage["sources"],price_sources=terms["sources"],
                                  governing_agreement=basis["agreement_source"],billed_unit_sen=billed_rate,
                                  agreed_unit_sen=agreed_rate))
