"""Resolve structured business references within one session account."""
import json
from bisect import bisect_right
from collections import defaultdict
from .adapters import PAYMENT_HISTORY


def rows(db, sql, args):
    return [dict(row) for row in db.exec_driver_sql(sql, args).mappings()]


class Inventory:
    def __init__(self, db, scope):
        self.sources = {}
        self.bills = {}
        self.dispatches = defaultdict(list)
        self.finance = []
        self.finance_versions = []
        arrival = {}
        for row in rows(db, """SELECT v.id,v.version,v.kind,v.role,v.body,c.version=v.version AS current
                ,p.received FROM source_version v JOIN current_source c USING(w,a,id)
                LEFT JOIN provenance p ON (p.w,p.a,p.source,p.version)=(v.w,v.a,v.id,v.version)
                WHERE v.w=? AND v.a=? ORDER BY v.id,v.version""", scope):
            f = row["fields"] = json.loads(row.pop("body"))
            ref = f'{row["id"]}@{row["version"]}'
            arrival[ref] = row.pop("received") or ""
            self.sources[ref] = row
            if row["kind"] in {"transfer", "remittance"}:
                self.finance_versions.append((arrival[ref], row["id"], row["version"], f))
            if row["current"]:
                if row["kind"] == "invoice":
                    self.bills[(f["invoice"], f["line"])] = f
                elif row["kind"] == "dispatch":
                    self.dispatches[f["shipment"]].append(f)
                elif row["kind"] in {"transfer", "remittance"}:
                    self.finance.append(f)
        self.finance_versions.sort(key=lambda version: version[:3])
        self.finance_times = [v[0] for v in self.finance_versions]
        # Retain every original row. A second copy of the same receiving event
        # or dispatch adds provenance without changing the complaint's facts.
        self.copies = {}
        originals = {}
        for ref in sorted(self.sources,key=lambda r:(arrival[r],r)):
            source = self.sources[ref]
            if source["current"] and source["kind"] in ("receipt","dispatch") and len(self.match(source)[0])==1:
                key = (source["kind"],tuple(sorted((k,v) for k,v in source["fields"].items()
                                                  if k not in ("source_id","version"))))
                original = originals.setdefault(key,ref)
                if original != ref:
                    self.copies[ref] = original
        if self.copies:
            for details in db.exec_driver_sql("""SELECT details FROM import_receipt
                    WHERE w=? AND a=? AND status='quarantined'""",scope).scalars():
                result = json.loads(details)
                for conflict in result.get("conflicts") or result["reason"].partition(": ")[2].split(", "):
                    self.copies.pop(conflict,None)

    def finance_epoch(self, received):
        # The message currently being received has no intake receipt until commit.
        return len(self.finance_times) if received is None else bisect_right(self.finance_times, received)

    def finance_at(self, epoch):
        """Reconstruct active versions at intake, including late, out-of-order imports."""
        if epoch == len(self.finance_versions):
            return self.finance
        active = {}
        for _, source, version, fields in self.finance_versions[:epoch]:
            if source not in active or version > active[source][0]:
                active[source] = (version, fields)
        return [fields for _, fields in active.values()]

    def match(self, source):
        """A missing or contradictory business reference never authenticates a link."""
        f = source["fields"]
        references = [f]
        if source["kind"] in ("billing_completion","approval"):
            lines = {part["line"] for part in json.loads(f["components"])}
            if len(lines) == 1:
                references.append({"line":lines.pop()})
        if "shipment" in f and source["kind"] != "dispatch":
            dispatches = self.dispatches.get(f["shipment"], ())
            if not dispatches:
                return set(), "Shipment has no registered dispatch."
            routes = {(d["order"], d["line"], d["sku"]) for d in dispatches}
            if len(routes) != 1:
                return set(), "Shipment has competing dispatch lines."
            references.append(dispatches[0])
        if source["kind"] in {"transfer", "remittance", "allocation", "ledger_entry"} and not f.get("invoice"):
            invoices = {other["invoice"] for other in self.finance if other["invoice"] and
                        any(f.get(k) and f[k] == other.get(k) for k in ("transfer_id", "reference", "remittance"))}
            if len(invoices) != 1:
                return set(), "Payment references need a confirmed invoice."
            references.append({"invoice": invoices.pop()})
        matches = {key for key, bill in self.bills.items()
                   if all(not record.get(k) or record[k] == bill[k]
                          for record in references for k in ("invoice", "order", "line", "sku"))}
        reason = ("Business references match one invoice line." if len(matches) == 1 else
                  "Several invoice lines match." if matches else "No invoice line matches the references.")
        return matches, reason

    def clerk_candidates(self, source):
        """Allow an unknown external reference to be mapped, preserving every known constraint."""
        matches, _ = self.match(source)
        if matches:
            return matches
        fields = source["fields"]
        candidates = set(self.bills)
        constraints = [fields]
        if source["kind"] != "dispatch" and fields.get("shipment"):
            constraints.extend(self.dispatches.get(fields["shipment"], ()))
        for record in constraints:
            for field in ("invoice", "order", "line", "sku"):
                if record.get(field):
                    known = {key for key,bill in self.bills.items() if bill[field] == record[field]}
                    if known:
                        candidates.intersection_update(known)
        return candidates


def payment_family(finance, invoice, token):
    if not invoice or not token:
        return [], []
    def aliases(row):
        return {row.get(k) for k in ("transfer_id","reference","remittance")} - {None,""}
    matches = [f for f in finance if token in aliases(f)]
    if not matches:
        return [], []
    # Resolve all finance rows sharing these business identities. Competing
    # transfer IDs, advice IDs, amounts or invoice links keep the claim provisional.
    keys = set.union(*(aliases(f) for f in matches))
    while True:
        matches = [f for f in finance if aliases(f) & keys]
        expanded = set.union(*(aliases(f) for f in matches))
        if keys == expanded:
            break
        keys = expanded
    invoices = {f["invoice"] for f in matches if f["invoice"]}
    transfers = {f["transfer_id"] for f in matches if "transfer_id" in f}
    advice = {f["remittance"] for f in matches if f.get("remittance")}
    amounts = {int(f.get("received_sen", f.get("amount_sen"))) for f in matches}
    if invoices!={invoice} or len(transfers)>1 or len(advice)>1 or len(amounts)!=1:
        return [], []
    identities = ["remittance/"+r for r in advice] + ["transfer/"+t for t in transfers]
    return identities, matches


def verified_payment(db, scope, inventory, invoice, token):
    identities, matches = payment_family(inventory.finance, invoice, token)
    if not identities:
        return None, []
    # Later advice may introduce an alias for an already confirmed transfer.
    # Keep its original issue key, even when the new claim names the advice.
    existing = [key for key in identities if db.exec_driver_sql("""SELECT 1 FROM issue WHERE
        w=? AND a=? AND invoice=? AND category='payment' AND coverage=? AND provisional=0""",
        (*scope,invoice,key)).first()]
    if len(existing)>1:
        return None, []
    return (existing or identities)[0], matches


def selected_lines(db, args):
    return set(db.exec_driver_sql("""SELECT invoice,line FROM case_line WHERE w=? AND a=? AND complaint=?
        UNION SELECT i.invoice,i.line FROM complaint_issue c JOIN issue i
        ON (i.w,i.a,i.id)=(c.w,c.a,c.issue) WHERE c.w=? AND c.a=? AND c.complaint=? AND i.line IS NOT NULL""",
        (*args,*args)))


def link_evidence(db, args, source):
    db.exec_driver_sql("INSERT OR IGNORE INTO evidence_link VALUES (?,?,?,?,?)",
                       (*args, source["id"], source["version"]))


def payment_sources(db,args,inventory):
    result = {}
    payments = db.exec_driver_sql("""SELECT i.invoice,i.coverage,i.provisional FROM complaint_issue c JOIN issue i
        ON (i.w,i.a,i.id)=(c.w,c.a,c.issue) WHERE c.w=? AND c.a=? AND c.complaint=?
        AND i.category='payment'""",args).all()
    invoices = {invoice for invoice, _, _ in payments if invoice}
    result.update({ref: source["fields"]["invoice"] for ref, source in inventory.sources.items()
                   if source["current"] and source["kind"] in PAYMENT_HISTORY and source["fields"]["invoice"] in invoices})
    for invoice,key,provisional in payments:
        if provisional:
            continue
        identity, matched = verified_payment(db,args[:2],inventory,invoice,key.split("/",1)[1])
        if identity==key:
            for f in matched:
                result[f["source_id"]+"@"+f["version"]] = invoice
    return result


def sync_case(db, args, inventory):
    selected = selected_lines(db, args)
    # A corrected version of a previously visible source remains auditable even
    # when the correction changes the very reference used for the original join.
    known = set(db.exec_driver_sql(
        "SELECT source FROM evidence_link WHERE w=? AND a=? AND complaint=?", args).scalars())
    known.update(inventory.sources[r]["id"] for r in payment_sources(db,args,inventory))
    if not selected:
        candidates = set()
        for source in inventory.sources.values():
            if source["current"] and source["id"] in known:
                candidates.update(inventory.match(source)[0])
        if len(candidates) == 1:
            selected = candidates
            db.exec_driver_sql("INSERT INTO case_line VALUES (?,?,?,?,?)", (*args,*next(iter(selected))))
    for source in inventory.sources.values():
        if source["current"]:
            matches, _ = inventory.match(source)
            if len(matches) == 1 and selected.intersection(matches):
                known.add(source["id"])
    # A receiving event is one identity across the account. Retain competing
    # versions as evidence even when their line or shipment references disagree.
    events = {s["fields"]["receiving_event"] for s in inventory.sources.values()
              if s["current"] and s["kind"] == "receipt" and s["id"] in known}
    known.update(s["id"] for s in inventory.sources.values() if s["current"] and s["kind"] == "receipt"
                 and s["fields"]["receiving_event"] in events)
    for source in inventory.sources.values():
        if source["id"] in known:
            link_evidence(db, args, source)


def evidence_view(db, args, inventory, *, selected=None, refs=None, business=False):
    payments = payment_sources(db,args,inventory)
    if selected is None:
        selected = selected_lines(db, args)
    mappings = {r["ref"]: (r["invoice"], r["line"]) for r in rows(db,
        """SELECT source || '@' || version AS ref,invoice,line FROM confirmed_mapping
           WHERE w=? AND a=? AND complaint=?""", args)}
    if refs is None:
        refs = db.exec_driver_sql("""SELECT source || '@' || version FROM evidence_link
            WHERE w=? AND a=? AND complaint=? ORDER BY source,version""", args).scalars()
    if business and inventory.copies:
        refs = list(refs)
        visible = set(refs)
        refs = [r for r in refs if inventory.copies.get(r) not in visible]
    sources, findings = [], []
    events = defaultdict(list)
    for ref in refs:
        source = inventory.sources[ref]
        kind, fields = source["kind"], source["fields"]
        matches, reason = inventory.match(source)
        target = mappings.get(ref)
        if target and target in inventory.clerk_candidates(source):
            reason = "Clerk confirmed this invoice line."
        elif target:
            target = None
            reason = "New business references conflict with the clerk's earlier choice."
        elif len(matches) == 1:
            target = next(iter(matches))
        accepted = target is not None and target in selected
        if target and not accepted:
            reason = "Confirm the complaint's invoice line."
        if ref in payments:
            accepted = True
            target = (payments[ref],None)
            reason = "Verified finance identity for this invoice-wide payment."
        status = "superseded" if not source["current"] else "accepted" if accepted else "pending"
        sources.append(dict(ref=ref, kind=kind, role=source["role"], status=status, reason=reason,
                            candidates=[dict(invoice=i, line=l) for i,l in sorted(inventory.clerk_candidates(source))],
                            invoice=target[0] if target else None, line=target[1] if target else None))
        if kind == "receipt" and source["current"]:
            events[fields["receiving_event"]].append((ref, target if accepted else None, fields))
        if status != "accepted":
            continue
        if kind in ("invoice", "dispatch"):
            field = "billed_boxes" if kind == "invoice" else "dispatched_boxes"
            findings.append(dict(label="Billed" if kind == "invoice" else "Dispatched",
                                 boxes=int(fields[field]), invoice=target[0], line=target[1], refs=[ref]))
    for event, proofs in events.items():
        linked = [p for p in proofs if p[1] is not None]
        if not linked:
            continue
        keys = {(f["shipment"], f["line"], f["coverage"], f["signed"], f["accepted_boxes"])
                for _,target,f in proofs}
        _, target, f = linked[0]
        if len(keys) > 1 or len({p[1] for p in linked}) > 1:
            label, boxes = "Conflicting receiving event", None
        elif f["signed"] == "yes":
            label, boxes = "Signed receipt", int(f["accepted_boxes"])
        else:
            label, boxes = "Receipt awaiting signature", None
        findings.append(dict(label=label, boxes=boxes, event=event, invoice=target[0], line=target[1],
                             refs=[p[0] for p in proofs]))
    coverage_events = defaultdict(list)
    for proof in findings:
        if proof["label"] == "Signed receipt":
            f = inventory.sources[proof["refs"][0]]["fields"]
            coverage_events[(f["shipment"],f["coverage"])].append(proof)
    for proofs in coverage_events.values():
        if len(proofs) > 1:
            for proof in proofs:
                proof.update(label="Overlapping receiving coverage",boxes=None)
    totals = []
    for invoice, line in sorted(selected):
        proofs = [p for p in findings if (p["invoice"],p["line"]) == (invoice,line) and p.get("event")]
        if proofs:
            totals.append(dict(invoice=invoice, line=line, boxes=sum(p["boxes"] for p in proofs
                               if p["label"] == "Signed receipt"), refs=[r for p in proofs for r in p["refs"]]))
    candidates = [dict(invoice=i, line=l, sku=b["sku"], order=b["order"], selected=(i,l) in selected)
                  for (i,l),b in sorted(inventory.bills.items())]
    return dict(sources=sources, findings=findings, signed_totals=totals, candidate_lines=candidates)
