"""Read-only clerk decisions derived from a scoped invoice and its evidence."""

import re

from .adapters import PAYMENT_HISTORY
from .domain import payments
from .evidence import evidence_view, verified_payment
from .invoice_holds import HOLD_OUTCOME
from .payment_scope import PAYMENT_ALIASES, for_invoice, named_payment_references, withdraws_payment
from .routing import mentioned

DOMAIN_SOURCES = {
    "delivery": {"dispatch", "receipt", "fulfillment", "replacement_authorization"},
    "price": {"agreement", "amendment"},
    "payment": {"transfer", "remittance", "allocation", "ledger_entry"} | PAYMENT_HISTORY,
}


def key_matches(known, text):
    """Match opaque identifiers before interpreting surrounding prose."""
    candidates = sorted((k for k in known if k and k in text), key=len, reverse=True)
    if not candidates:
        return ()
    # A punctuation mark inside an unknown identifier is not an operand
    # boundary. Only accept sentence punctuation followed by whitespace/end.
    pattern = (r"(?<![\w./-])(?:" + "|".join(map(re.escape, candidates))
               + r""")(?=$|\s|["'”’)]|[.,;:!?](?=\s|$))""")
    return tuple(re.finditer(pattern, text))


def requested_keys(known, text):
    return eligible_keys(key_matches(known, text), text)


def eligible_keys(matches, text):
    included, excluded = set(), set()
    end, negative = 0, False
    for match in matches:
        clauses = re.split(r"[;!?\n]|\.(?=\s|$)", text[end:match.start()])
        if len(clauses) > 1:
            negative = False
        negative = negative or re.search(r"(?<!\S)(?:do not|don['’]t|never|exclude|excluding|except|not)\s+",
                                         clauses[-1], re.I)
        (excluded if negative else included).add(match.group())
        end = match.end()
    return included - excluded


def inspect_receipt_request(db, args, invoice, inventory, text):
    from .delivery_workflow import quarantined_refs

    known = {f["request_key"] for _, f in payments.records(inventory, "allocation_receipt") if f["invoice"] == invoice}
    matches = key_matches(known, text)
    keys = eligible_keys(matches, text)
    # Keep offsets while hiding opaque identifiers from the instruction parser.
    prose = list(text)
    for match in matches:
        prose[match.start():match.end()] = "_" * len(match.group())
    prose = "".join(prose)
    correction = re.search(r"\b(?:correction\b\s*[:,]?\s*(?:(?:i|we) meant\s+)?|(?:i|we) meant\s+)", prose, re.I)
    if correction:
        replacement = text[correction.end():].strip()
        forms = {replacement, replacement.removesuffix(".")}
        forms.update(re.sub(r"\s+instead$", "", form, flags=re.I) for form in tuple(forms))
        keys &= forms
    elif re.search(r"\binstead\b", prose, re.I):
        keys.clear()
    else:
        bill = re.escape(invoice) + r"(?![\w-])"
        target = (re.search(r"\breceipt\s+for\s+(.+?)\s+(?:on|for)\s+" + bill, prose, re.I)
                  or re.search(r"\breceipt\s+(?:on|for)\s+" + bill +
                               r"\s+for\s+(.+?)(?=[.!?;](?:\s|$)|$)", prose, re.I))
        if target:
            operand = text[target.start(1):target.end(1)].strip().strip("\"'“”")
            if operand not in keys:
                keys.clear()
    explicit_lookup = (re.search(r"\b(?:retry|find|look\s*up|retrieve)\b", text, re.I) and
                       re.search(r"\b(?:(?:payment|allocation) receipt|request key|identical request)\b", text, re.I))
    if not keys and not explicit_lookup and not any(mentioned(key, text) for key in known):
        return None
    finding = payments.lookup_receipt(db, args, invoice, inventory, keys, quarantined_refs(db, args[:2]))
    return dict(receipt_lookup=True, refs=finding["sources"], findings=[], needs_scope=False,
                decision_owner=finding["owner"], payment=finding)


def inspect_sources(db,args,claim,inventory,context, *, clarified_delivery=False, clarified_payment=False):
    """Read the proposed scope without binding a line or modifying complaint facts."""
    invoice = claim["handle"]
    explicit_intake = (not context["reply"] and context["sender"] == "customer" and mentioned(invoice, context["text"]))
    lines = {line for line in inventory.bills if line[0]==invoice}
    kinds = {"invoice"} | DOMAIN_SOURCES[claim["category"]]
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
    from .delivery_workflow import SIGNED_PROOF_DISPUTE, inspect_posted_credit, investigation, quarantined_refs

    category = claim["category"]
    issue = dict(id="", category=category, invoice=invoice, line=None,
                 coverage=None, provisional=True)
    linked = db.exec_driver_sql("""SELECT i.provisional FROM complaint_issue c JOIN issue i USING(w,a)
        WHERE i.id=c.issue AND c.w=? AND c.a=? AND c.complaint=? AND i.category=? AND i.invoice=?""",
        (*args, category, invoice)).scalars().all()
    if linked and not (clarified_payment and category == "payment" and linked == [1]):
        # Confirmed investigations already expose their current findings, challenges
        # and completion receipts. Only show a verified reply for a single provisional link.
        return result
    if category == "payment":
        tokens = {row["transfer_id"] for row in inventory.finance
                  if row.get("invoice") == invoice and row.get("transfer_id")}
        aliases = {row[k] for row in inventory.finance for k in PAYMENT_ALIASES if row.get(k)}
        payment_text = for_invoice(context["text"], {i for i, _ in inventory.bills}, invoice, aliases)
        named, disputed = named_payment_references(inventory.finance, payment_text)
        identities = {verified_payment(db, args[:2], inventory, invoice, ref)[0] for ref in named - disputed}
        if not disputed and len(identities) == 1:
            issue["coverage"] = next(iter(identities))
        elif not named and len(tokens) == 1:
            issue["coverage"], _ = verified_payment(db, args[:2], inventory, invoice, next(iter(tokens)))
        issue["provisional"] = not (explicit_intake and issue["coverage"])
        finding = payments.assess(db, args, issue, inventory, quarantined_refs(db, args[:2]))
        held = context["sender"] == "customer" and not finding.get("posted_actions") and withdraws_payment(payment_text, set())
        needs_reference_check = held or disputed or (named and (tokens or finding.get("transfers")) and not issue["coverage"])
        if finding["outcome"] != HOLD_OUTCOME and needs_reference_check:
            refs_named = {row["source_id"]+"@"+row["version"] for row in inventory.finance
                          if any(row.get(k) in named for k in PAYMENT_ALIASES)}
            reason = f"Ask finance to reconcile {', '.join(sorted(named))} with the remittance for {invoice} before allocating funds."
            if disputed:
                reason = (f"The customer did not confirm {', '.join(sorted(disputed))}. "
                          f"Ask finance to identify the intended transfer and verify the remittance for {invoice}.")
            elif held:
                reason = f"The customer asked to hold the payment. Ask finance to verify the intended transfer for {invoice}."
            finding.update(action="request", owner="finance", state="Awaiting evidence", outcome="Reference needs clarification",
                           reason=reason, effect=dict(record=reason, target=invoice), original_receipt=None,
                           available_sen=None, sources=sorted(set(finding["sources"]) | refs_named))
            finding.pop("transfer_id", None)
        elif finding["outcome"] != HOLD_OUTCOME and explicit_intake and finding["action"] == "request" and not finding.get("transfers"):
            inspect_unlinked_deposits(db, args, inventory, named, finding)
    else:
        _, line = next(iter(lines))
        issue.update(line=line, coverage="Whole line", provisional=(category=="delivery"))
        finding = investigation(db, args, issue, inventory, view)
        if (category == "delivery" and (explicit_intake or clarified_delivery) and len(finding["groups"]) == 1
                and not SIGNED_PROOF_DISPUTE.search(context["text"])):
            # Inspect the unique shipment. The proposal endpoint independently requires confirmed scope.
            finding = investigation(db, args, {**issue, "provisional": False}, inventory, view)
            if finding["action"] in ("credit", "replacement"):
                existing = db.exec_driver_sql("""SELECT id,state FROM remedy
                    WHERE w=? AND a=? AND invoice=? AND line=? AND coverage=?""",
                    (*args[:2], invoice, line, finding["effect"]["coverage"])).first()
                if existing:
                    finding.update(action=None, effect={}, state="Needs review", owner="AR clerk",
                                   original_receipt=dict(id=existing.id),
                                   reason=f"Review the {existing.state} remedy {existing.id} for this shortage.")
            if finding["action"] == "credit":
                finding["reason"] += f" Preview a shortage credit of {finding['effect']['amount_sen']} sen, subject to scope confirmation and approval."
        if explicit_intake and not (category == "delivery" and SIGNED_PROOF_DISPUTE.search(context["text"])):
            inspect_posted_credit(db, args, issue, inventory, finding)
    # A proposal is read-only. Execution still requires a confirmed issue and approval.
    # Inspection describes the next clerk decision separately from the remedy owner.
    result["decision_owner"] = ("AR clerk" if finding["action"] in
                                ("credit", "replacement", "allocate", "explanation") else finding["owner"])
    result[category] = finding
    result["refs"] = sorted(set(refs).union(finding["sources"]))
    return result


def inspect_unlinked_deposits(db, args, inventory, named, finding):
    from .delivery_workflow import quarantined_refs

    # A reference or equal amount is a lead for a finance enquiry only.
    # Exclude transfers already tied to any invoice through advice or a posting.
    linked_ids = {f["transfer_id"] for _, f in payments.records(inventory, "allocation", "ledger_entry")}
    linked_ids.update(db.exec_driver_sql("SELECT transfer_id FROM payment_allocation WHERE w=? AND a=?", args[:2]).scalars())
    assigned = {f[k] for f in inventory.finance if f.get("invoice") for k in ("reference","remittance","transfer_id") if f.get(k)}
    leads = {}
    conflicts = quarantined_refs(db, args[:2])
    for ref, f in payments.records(inventory, "transfer"):
        aliases = {f[k] for k in ("reference","remittance","transfer_id") if f[k]}
        if (not f["invoice"] and f["state"] == "cleared" and f["transfer_id"] not in linked_ids
                and ref not in conflicts and not aliases & assigned
                and (aliases & named if named else int(f["received_sen"]) == finding["balance_sen"])):
            leads[ref] = f["transfer_id"]
    if leads:
        names = ", ".join(sorted(set(leads.values())))
        finding["reason"] += f" Ask finance whether {names} belongs to this invoice and obtain the linking remittance."
        finding["sources"] = sorted(set(finding["sources"]) | leads.keys())


def compound_inspection(db, args, inventory, context, claims, handles, inspection):
    for claim_scope in claims:
        if claim_scope["handle"] not in handles:
            continue
        category = claim_scope["category"]
        part = inspect_sources(db, args, claim_scope, inventory, context)
        if category not in part:
            continue
        finding = part[category]
        if finding["action"] in ("credit", "replacement", "allocate"):
            if category == "delivery":
                summary = f"{finding['signed']} boxes signed, {finding['final_unshipped']} finally unshipped."
            elif category == "price":
                basis = finding["basis"]
                summary = f"Verified billed and agreed rates are {basis['billed_unit_sen']} and {basis['agreed_unit_sen']} sen."
            else:
                summary = f"Current balance {finding['balance_sen']} sen. Available funds {finding['available_sen']} sen."
            finding.update(action=None, effect={}, owner="AR clerk",
                           reason=summary + " Confirm the linked claims and reconcile their effects before approval.")
        if category == "payment":
            finding["reason"] += " Recheck the available funds and invoice balance after any credit posts."
        inspection[category] = finding
        inspection["refs"] = sorted(set(inspection["refs"]) | set(finding["sources"]))
