"""Delivery decisions from active, scoped evidence. Quantities are whole boxes."""
from collections import defaultdict


KINDS = {"invoice", "dispatch", "receipt", "fulfillment", "replacement_authorization"}
WAREHOUSE_RECORD = "signed receipt or final warehouse disposition"
CARRIER_RECORD = "carrier proof of delivery or delivery exception report"


def assess(issue, inventory, view, *, challenged=False, linked_price=False):
    invoice, line = issue["invoice"], issue["line"]
    records = defaultdict(list)
    refs = set()
    blockers = []
    for row in view["sources"]:
        if row["kind"] not in KINDS or row["status"] == "superseded":
            continue
        source = inventory.sources[row["ref"]]
        f = source["fields"]
        if row["status"] == "pending":
            if any((c["invoice"], c["line"]) == (invoice,line) for c in row["candidates"]) or (
                    f.get("line") == line or f.get("shipment") == issue["coverage"]):
                refs.add(row["ref"])
                blockers.append("Confirm the link for " + row["ref"] + ".")
        elif (row["invoice"], row["line"]) == (invoice, line):
            refs.add(row["ref"])
            records[row["kind"]].append(f)

    bills = records["invoice"]
    bill = bills[0] if len(bills) == 1 else {}
    billed = int(bill["billed_boxes"]) if bill else None
    groups = {}
    def group(shipment):
        return groups.setdefault(shipment, dict(shipment=shipment, signed=0, final_unshipped=0,
                                                dispatched=None, final_dispatch=False, coverages=[],receiving_events=[]))
    dispatches = defaultdict(set)
    for f in records["dispatch"]:
        dispatches[f["shipment"]].add((int(f["dispatched_boxes"]), f.get("final") or "unknown"))
    for shipment, values in dispatches.items():
        g = group(shipment)
        if len(values) != 1:
            blockers.append("Dispatch records disagree for " + shipment + ".")
        else:
            qty, final = next(iter(values))
            g.update(dispatched=qty, final_dispatch=final == "yes")

    seen = set()
    for proof in view["findings"]:
        if not proof.get("event") or (proof["invoice"],proof["line"]) != (invoice,line):
            continue
        refs.update(proof["refs"])
        if proof["label"] == "Conflicting receiving event":
            blockers.append("Conflicting receiving event " + proof["event"] + ".")
            continue
        if proof["label"] == "Overlapping receiving coverage":
            blockers.append("Signed receiving events overlap on the same shipment coverage.")
            continue
        if proof["label"] != "Signed receipt":
            continue
        f = inventory.sources[proof["refs"][0]]["fields"]
        key = (f["shipment"],f["coverage"])
        if key in seen:
            blockers.append("Signed events overlap on " + f["coverage"] + ".")
            continue
        seen.add(key)
        g = group(f["shipment"])
        g["signed"] += proof["boxes"]
        g["receiving_events"].append([proof["event"],f["coverage"],proof["boxes"]])
        g["coverages"].append(f["coverage"])

    final_rows = []
    dispositions = defaultdict(set)
    for f in records["fulfillment"]:
        dispositions[(f["shipment"],f["coverage"])].add(
            (f["final"],f["disposition"].strip().lower(),int(f["unshipped_boxes"])))
    for (shipment,coverage), values in dispositions.items():
        if len(values) != 1:
            blockers.append("Conflicting fulfillment records for " + coverage + ".")
            continue
        final, disposition, qty = next(iter(values))
        if final != "yes" or not qty:
            continue
        if disposition != "permanently unshipped":
            blockers.append("Verify the final disposition for " + coverage + ".")
            continue
        g = group(shipment)
        if (shipment,coverage) in seen:
            blockers.append("Signed receipt overlaps final non-shipment on " + coverage + ".")
        g["final_unshipped"] += qty
        g["coverages"].append(coverage)
        final_rows.append((shipment,coverage,qty))

    signed = sum(g["signed"] for g in groups.values())
    shortage = sum(g["final_unshipped"] for g in groups.values())
    dispatched = sum(g["dispatched"] or 0 for g in groups.values())
    final_dispatch = bool(groups) and all(g["final_dispatch"] for g in groups.values())
    if not bill or issue["provisional"]:
        blockers.append("Confirm the billed line and delivery coverage.")
    if any(f.get("unit") != "box" for rows in records.values() for f in rows):
        blockers.append("Reconcile incompatible quantity units.")
    if bill and (bill["currency"] != "MYR" or bill["terms"] != "flat net no tax or discount"):
        blockers.append("Verify the billed currency and pricing terms.")
    confirmed_outbound = sum(g["dispatched"] for g in groups.values() if g["final_dispatch"])
    if billed is not None and (signed + shortage > billed or dispatched > billed or
                               confirmed_outbound + shortage > billed):
        blockers.append("Dispatch, receipt or final shortage exceeds billed coverage.")
    for g in groups.values():
        if g["final_dispatch"] and g["signed"] > g["dispatched"]:
            blockers.append("Signed quantity exceeds final dispatch for " + g["shipment"] + ".")
    if challenged:
        blockers.append("The customer disputes the signed proof. Verify the receiving record.")
    scope = issue["coverage"]
    line_billed = billed
    target = next(iter(groups)) if len(groups) == 1 else invoice
    allocated = final_dispatch and dispatched + shortage == billed
    for g in groups.values():
        g["billed"] = billed if len(groups) == 1 else (
            g["dispatched"] + g["final_unshipped"] if allocated else None)
    if len(groups) > 1:
        if scope != "Whole line":
            selected = [g for g in groups.values() if scope == g["shipment"] or scope in g["coverages"]]
            if len(selected) != 1 or selected[0]["billed"] is None:
                blockers.append("Confirm whole-line coverage or obtain billed quantities per shipment.")
            else:
                g = selected[0]
                target,billed,signed,shortage = g["shipment"],g["billed"],g["signed"],g["final_unshipped"]
                final_dispatch,dispatched = g["final_dispatch"],g["dispatched"]
                final_rows = [r for r in final_rows if r[0] == target]
        elif allocated:
            short = [g["shipment"] for g in groups.values() if g["signed"] < g["dispatched"]]
            if len(short) == 1:
                target = short[0]
    if final_rows and scope not in ("Whole line",target) and not any(c == scope for _,c,_ in final_rows):
        blockers.append("The shortage lies outside the confirmed issue coverage.")
    if scope not in ("Whole line",target) and scope not in {c for g in groups.values() for c in g["coverages"]}:
        blockers.append("Verify the shipment for the selected coverage.")
    missing = None if billed is None else max(0,billed - signed - shortage)
    for g in groups.values():
        g["coverages"].sort()
        g["receiving_events"].sort()
    result = dict(invoice=invoice,line=line,scope=scope,target=target,billed=billed,line_billed=line_billed,signed=signed,
                  final_unshipped=shortage,unverified=missing,unit="box",groups=[groups[s] for s in sorted(groups)],
                  sources=sorted(refs),action=None,effect={},owner="AR clerk",state="Needs review")
    if not blockers and shortage and not missing:
        selected_rows = [r for r in final_rows if r[1] == scope] if scope not in ("Whole line",target) else final_rows
        if len(selected_rows) != 1:
            blockers.append("Select the specific final shortage coverage to stage its remedy.")
        elif linked_price:
            blockers.append("Reconcile the linked price and delivery claims before staging.")
        else:
            shipment,coverage,qty = selected_rows[0]
            other_coverages = {c for _,c,_ in final_rows if c != coverage}
            authorizations = [f for f in records["replacement_authorization"] if f["coverage"] not in other_coverages]
            approvals = {(f["order"],f["coverage"],int(f["quantity_boxes"]),f["approved"]) for f in authorizations}
            if approvals and approvals not in ({(bill["order"],coverage,qty,"yes")},
                                               {(bill["order"],coverage,qty,"no")}):
                blockers.append("Verify replacement authority, coverage and quantity with the warehouse.")
            else:
                replace = (bill["order"],coverage,qty,"yes") in approvals
                amount = qty * int(bill["unit_sen"])
                if not replace and (amount <= 0 or amount > 2**63-1):
                    blockers.append("Verify the positive credit amount with billing.")
                else:
                    result.update(action="replacement" if replace else "credit",
                                  owner="warehouse" if replace else "billing",state="Open",
                                  effect=dict(shipment=shipment,coverage=coverage,quantity_boxes=qty,
                                              amount_sen=0 if replace else amount,unit_sen=int(bill["unit_sen"])),
                                  reason=f"Warehouse confirmed {qty} boxes permanently unshipped on {coverage}.")
    elif not blockers and missing == 0:
        result.update(action="explanation",state="Open",reason=f"Signed receiving events account for all {billed} billed boxes.")
    elif not blockers:
        transit = final_dispatch and dispatched == billed and not shortage
        record = CARRIER_RECORD if transit else WAREHOUSE_RECORD
        result.update(action="request",state="Awaiting evidence",owner="delivery investigator" if transit else "warehouse",
                      effect=dict(record=record,target=target),reason=f"{missing} boxes remain unverified. Obtain {record}.")
    if blockers:
        result["reason"] = " ".join(dict.fromkeys(blockers))
        if all(b.startswith("Conflicting receiving event ") for b in blockers):
            request = "Ask the warehouse for a verified superseding signed receipt identifying the correct count."
            result.update(action="request", owner="warehouse", state="Awaiting evidence",
                          effect=dict(record=request, target=target), reason=result["reason"] + " " + request)
    return result
