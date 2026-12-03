"""Read-only Phase 0 acceptance checks. Run with python -B phase0/verify.py."""
from collections import Counter, defaultdict
import hashlib
import json
from replay import BENCH, DEV, RUNNER, catalog, check, digest, read, snapshot

TYPES = {
    "delivery": {"proof present", "late receipt", "final shortage", "pending shipment",
                 "duplicate proof", "ambiguity", "contradiction", "remedy completion"},
    "pricing": {"equal price", "valid overcharge", "quantity tier", "expired quote",
                "supersession", "conflicts", "missing agreement", "completed correction"},
    "payment": {"posted", "unique full match", "missing reference", "partial funds",
                "competing matches", "other account", "stale funds", "replay"},
}


def verify_manifest(folder, scopes):
    manifest = read(folder / "manifest.json")
    for name, path in scopes.items():
        if path.is_file():
            files = [path]
        else:
            files = sorted(p for p in path.rglob("*") if p.is_file() and p != folder/"manifest.json")
        actual = {p.relative_to(folder).as_posix(): digest(p) for p in files}
        expected = manifest[name]
        check(actual == expected, f"Frozen contents differ: {path}")
        if folder == BENCH:
            encoded = json.dumps(actual, sort_keys=True, separators=(",", ":")).encode()
            check(hashlib.sha256(encoded).hexdigest() == manifest["sha256"][name], name)


def verify_amounts(view, step):
    groups = defaultdict(list)
    for record in view["records"].values():
        groups[record["adapter"]].append(record["fields"])
    bill = groups["invoice"][0]
    line, invoice = bill["line"], bill["invoice"]
    invoices = {row["invoice"] for row in groups["invoice"]}
    lines = {row["line"] for row in groups["invoice"]}
    shipments = {(row["shipment"], row["line"]) for row in groups["dispatch"]}
    for row in groups["receipt"] + groups["fulfillment"]:
        check((row["shipment"], row["line"]) in shipments and row["line"] in lines, row)
    for row in groups["agreement"]:
        check(row["line"] in lines and row["acceptance"] and row["currency"] == "MYR", row)
    transfers = {row["transfer_id"]: row for row in groups["transfer"]}
    for row in groups["remittance"]:
        check(row["invoice"] in invoices and any(
            all(row[f] == tr[f] for f in ("invoice", "currency", "remittance", "reference", "account"))
            for tr in transfers.values()), row)
    for row in groups["allocation"]:
        check(row["invoice"] in invoices and row["transfer_id"] in transfers, row)
    for row in groups["billing_completion"] + groups["approval"]:
        check(row["invoice"] in invoices, row)
    boxes, price = int(bill["billed_boxes"]), int(bill["unit_sen"])
    amount = boxes * price
    receipts = {r["receiving_event"]: int(r["accepted_boxes"]) for r in groups["receipt"]
                if r["signed"] == "yes" and r["line"] == line}
    received = sum(receipts.values())
    finals = sum(int(r["unshipped_boxes"]) for r in groups["fulfillment"] if r["final"] == "yes")
    agreements = groups["agreement"]
    superseded = {a["supersedes_id"] for a in agreements}
    eligible = [a for a in agreements if a["source_id"] not in superseded
                and all(a[f] == bill[f] for f in ("order", "line", "sku", "unit", "currency", "terms"))
                and a["effective_from"] <= bill["order_date"] <= a["effective_to"]
                and int(a["min_boxes"]) <= boxes-finals <= int(a["max_boxes"])]
    shortage = finals * price
    correction = None
    if len(eligible) == 1:
        rate = int(eligible[0]["unit_sen"])
        correction = (boxes-finals) * (price-rate)
        check(amount-shortage-correction == (boxes-finals)*rate, invoice)
    for memo in groups["approval"] + groups["billing_completion"]:
        components = json.loads(memo["components"])
        check(sum(c["amount_sen"] for c in components) == int(memo["total_sen"]), memo)
        for c in components:
            is_short = c["reason"] == "shortage"
            check(c["line"] == line and c["quantity_boxes"] == (finals if is_short else boxes-finals)
                  and c["amount_sen"] == (shortage if is_short else correction), c)
    for memo in groups["billing_completion"]:
        check(any(all(a[f] == memo[f] for f in ("invoice", "remedy", "components", "total_sen"))
                  for a in groups["approval"]), "Unmatched completion")
    paid = sum(int(r["applied_sen"]) for r in groups["allocation"] if r["invoice"] == invoice)
    posted_credit = sum(int(r["total_sen"]) for r in groups["billing_completion"])
    funds = sum(int(r["received_sen"]) for r in groups["transfer"])
    funds -= sum(int(r["applied_sen"]) for r in groups["allocation"])
    computed = dict(due_sen=amount-posted_credit-paid, available_sen=funds,
                    unverified_boxes=boxes-received, verified_boxes=received,
                    credit_sen=shortage if finals else correction, components_sen=[shortage, correction])
    state = step["expected_state"]
    for field, value in computed.items():
        if field in state:
            check(state[field] == value, f"{view['thread_id']} {field}: {state[field]} != {value}")
    if "allocation_sen" in state:
        check(len(groups["transfer"]) == len(groups["remittance"]) == 1 and
              state["allocation_sen"] == computed["due_sen"] == funds > 0, invoice)
        transfer, advice = groups["transfer"][0], groups["remittance"][0]
        check(all(transfer[f] == advice[f] for f in ("reference","remittance","account","currency","invoice"))
              and transfer["invoice"] == invoice, invoice)


def verify_suite(folder, keys):
    records = catalog(folder)
    paths = sorted((folder / "threads").glob("*.json"))
    check({p.name for p in paths} == {p.name for p in keys.glob("*.json")}, "Unpaired keys")
    types, inventory, used = defaultdict(list), defaultdict(set), set()
    for path in paths:
        thread, key = read(path), read(keys/path.name)
        tid = path.stem
        check(key["thread_id"] == thread["thread_id"] == tid, tid)
        types[key["category"]].append(key["case_type"])
        inventory["threads"].add(tid)
        events, steps = thread["events"], key["steps"]
        check(len(events) == len(steps) >= 2, tid)
        initial = snapshot(thread, records, key["first_scored_event"])
        check(list(initial["records"]) == key["available_source_refs"] and
              [e["message_id"] for e in initial["messages"]] == key["available_message_ids"], tid)
        for i, (event, step) in enumerate(zip(events, steps), 1):
            check(event["seq"] == step["after_event"] == i, tid)
            check(event["message_id"] not in inventory["messages"], event["message_id"])
            inventory["messages"].add(event["message_id"])
            inventory["wording"].add(event["text"])
            check(not used.intersection(event["source_refs"]), tid)
            used.update(event["source_refs"])
            view = snapshot(thread, records, i)
            check(step["required_evidence"] and set(step["required_evidence"]) <= view["records"].keys(), tid)
            check(step["owner"] and step["next_action"] and isinstance(step["manual_review_justified"], bool)
                  and isinstance(step["acceptable_alternatives"], list), tid)
            verify_amounts(view, step)
        if key["category"] == "compound":
            order = ["warehouse","sales"] if key["case_type"] == "warehouse first" else ["sales","warehouse"]
            check([e["sender"] for e in events] == ["customer",*order,"operator","billing","operator"], tid)
            check([s["expected_state"]["due_sen"] for s in steps] == [120000]*4+[80000,0], tid)
            check(steps[0]["expected_state"]["unverified_boxes"] == 10 and
                  steps[2]["expected_state"]["components_sen"] == [24000,16000], tid)
        if key["case_type"] == "transit":
            check(steps[-1]["owner"] == "delivery investigator" and
                  steps[-1]["expected_state"]["issue"] == steps[-1]["expected_state"]["complaint"] == "open"
                  and "interim" in steps[-1]["next_action"], tid)
    inventory["sources"] = set(records)
    check(used == set(records), "Orphaned source")
    return types, inventory


if __name__ == "__main__":
    verify_manifest(DEV, {"files": DEV})
    verify_manifest(BENCH, {"inputs": RUNNER, "key": BENCH/"evaluator/key", "rules": BENCH/"scoring.md"})
    dt, dev = verify_suite(DEV, DEV/"expectations")
    bt, held = verify_suite(RUNNER, BENCH/"evaluator/key")
    check(len(dev["threads"]) == 12 and len(held["threads"]) == 24, "Thread counts")
    check({c: Counter(v) for c,v in bt.items()} == {c: Counter(v) for c,v in TYPES.items()}, "Benchmark matrix")
    for kind in dev:
        check(dev[kind].isdisjoint(held[kind]), f"Development overlap: {kind}")
    print("PASS 12 development threads; 24 distinct held-out threads (8 delivery, 8 pricing, 8 payment).")
    print("PASS case types, disjoint IDs and wording, scoped source references, ordered snapshots and keys.")
    print("PASS source-derived amounts, compound checkpoints in both orders, open transit handoff and SHA-256 manifests.")


