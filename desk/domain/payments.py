"""Invoice-wide payment matching using scoped, versioned finance and billing records."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
import json
import os
import re

from ..adapters import PAYMENT_HISTORY
from ..evidence import verified_payment
from ..invoice_holds import HOLD_OUTCOME, UNCLEAR_SCOPE, invoice_payment_held
from ..payment_scope import linked_reference_disputed
from .credit_evidence import current_receipts


def records(inventory, *kinds):
    for ref, source in inventory.sources.items():
        if source["current"] and source["kind"] in kinds:
            yield ref, source["fields"]


@dataclass(frozen=True)
class Posting:
    invoice: str
    transfer: str
    amount: int
    kind: str
    reversal: str
    time: str


def applications(db, scope, inventory):
    """Count an action once across allocation records, ledger mirrors and local receipts."""
    entries = defaultdict(set)
    sources = defaultdict(set)
    local = set()
    for ref, f in records(inventory, "allocation", "ledger_entry"):
        action = f["origin_action"]
        entries[action].add(Posting(f["invoice"], f["transfer_id"], int(f["applied_sen"]),
                                    f["entry_type"], f["reversal_ref"], datetime.fromisoformat(f["posted_utc"]).isoformat()))
        sources[action].add(ref)
    for action, invoice, transfer, amount, time in db.exec_driver_sql("""
            SELECT origin_action,invoice,transfer_id,amount_sen,posted_utc FROM payment_allocation
            JOIN payment_ledger USING(w,a,origin_action) WHERE w=? AND a=?""", scope):
        local.add(action)
        entries[action].add(Posting(invoice, transfer, amount, "allocation", "", time))

    amounts = {}
    errors = set()
    reversals = defaultdict(list)
    for action, versions in entries.items():
        if len(versions) != 1:
            errors.add(action)
            continue
        entry = next(iter(versions))
        if entry.kind == "allocation" and not entry.reversal and entry.amount > 0:
            amounts[action] = entry.amount
        elif entry.kind == "reversal" and entry.reversal and entry.amount > 0:
            reversals[entry.reversal].append((action, entry))
        else:
            errors.add(action)
    for original, changes in reversals.items():
        total = sum(entry.amount for _, entry in changes)
        parent = next(iter(entries[original])) if original in amounts else None
        if (not parent or total > parent.amount or
                any((r.invoice, r.transfer) != (parent.invoice, parent.transfer) for _, r in changes)):
            errors.update(action for action, _ in changes)
            if parent:
                errors.add(original)
        else:
            amounts[original] -= total
            for action, _ in changes:
                sources[original].update(sources[action])
    return entries, sources, amounts, errors, local


def credits(db, scope, inventory, invoice, conflicts):
    """Use the posted credit ledger and verify historical imports against their approval."""
    posted, pending, sources = {}, {}, set()
    local = {}
    valid = True
    for remedy, state, approved in db.exec_driver_sql("""SELECT id,state,approved FROM remedy
            WHERE w=? AND a=? AND invoice=? AND kind='credit'""", (*scope, invoice)):
        local[remedy] = json.loads(approved)["effect"]
        if state == "staged":
            pending[remedy] = local[remedy]["amount_sen"]
    for remedy, source, version, external, amount in db.exec_driver_sql("""SELECT e.remedy,d.source,d.version,d.external_id,sum(e.amount_sen)
            FROM credit_entry e JOIN delivery_completion d USING(w,a,remedy)
            JOIN remedy r ON (r.w,r.a,r.id)=(e.w,e.a,e.remedy) WHERE e.w=? AND e.a=? AND r.invoice=?
            GROUP BY e.remedy,d.source,d.version,d.external_id""",
            (*scope, invoice)):
        posted[remedy] = amount
        sources.add(f"{source}@{version}")
        verified, related = current_receipts(inventory, invoice, remedy, local[remedy], source, external, conflicts)
        if not verified:
            valid = False
            sources.update(related)
    approvals, completions = defaultdict(set), defaultdict(set)
    evidence = defaultdict(set)
    external_ids = defaultdict(set)
    receipts = defaultdict(set)
    for kind, status, groups in (("approval", "staged", approvals), ("billing_completion", "posted", completions)):
        for ref, f in records(inventory, kind):
            if kind == "billing_completion" and f["status"] == status:
                external_ids[f["external_id"]].add((f["invoice"], f["remedy"]))
            if f["invoice"] != invoice or f["remedy"] in local or f["status"] != status:
                continue
            evidence[f["remedy"]].add(ref)
            parts = json.dumps(json.loads(f["components"]), sort_keys=True)
            groups[f["remedy"]].add((parts, int(f["total_sen"])))
            if kind == "billing_completion":
                receipts[f["remedy"]].add(f["external_id"])
    pending_refs = set()
    for remedy in approvals.keys() | completions.keys():
        approval = approvals[remedy]
        completed = completions[remedy]
        if not completed:
            if len(approval) == 1 and not conflicts.intersection(evidence[remedy]):
                pending[remedy] = next(iter(approval))[1]
                pending_refs.update(evidence[remedy])
            continue
        sources.update(evidence[remedy])
        ids = receipts[remedy]
        if len(approval) != 1 or completed != approval or len(ids) != 1 or len(external_ids[next(iter(ids))]) != 1:
            valid = False
        else:
            posted[remedy] = next(iter(approval))[1]
    return sum(posted.values()), pending, sources, pending_refs, valid


def receipt_evidence(fields, related, postings, conflicts):
    key = fields["request_key"]
    entries, posting_refs, _, errors, _ = postings
    identity = ("request_key", "receipt_id", "invoice", "transfer_id", "amount_sen", "payload")
    signatures = {tuple(f[name] for name in identity) for f in related.values()}
    support = set(related) | posting_refs.get(key, set())
    matches = entries.get(key, set())
    if len(signatures) != 1 or conflicts & support or key in errors or len(matches) != 1:
        return False, support
    posting = next(iter(matches))
    verified = (posting.kind == "allocation" and posting.invoice == fields["invoice"]
                and posting.transfer == fields["transfer_id"] and posting.amount == int(fields["amount_sen"]))
    return verified, support


def lookup_receipt(db, args, invoice, inventory, keys, conflicts):
    """Look up a historical request without making a new allocation decision."""
    records_by_ref = dict(records(inventory, "allocation_receipt"))
    matches = {ref: f for ref, f in records_by_ref.items()
               if f["invoice"] == invoice and f["request_key"] in keys}
    finding = dict(category="payment", invoice=invoice, scope=None, line=None, action=None, effect={},
                   owner="finance", state="Needs review", outcome="Verify allocation receipt",
                   reason="Identify one allocation request key for this invoice.", sources=sorted(matches))
    if len(keys) != 1 or not matches:
        if not matches:
            finding["reason"] = "No matching request receipt was found on this invoice. Ask finance to verify the key."
        return finding

    ref = min(matches)
    fields = matches[ref]
    key, receipt = fields["request_key"], fields["receipt_id"]
    related = {r: f for r, f in records_by_ref.items()
               if f["request_key"] == key or f["receipt_id"] == receipt}
    postings = applications(db, args[:2], inventory)
    verified, support = receipt_evidence(fields, related, postings, conflicts)
    finding["sources"] = sorted(support)
    if not verified:
        finding["reason"] = f"Finance must reconcile the receipt and posting for request {key}."
        return finding

    # Report today's invoice balance separately from the state of the named posting.
    # No other posting on this transfer can supply the original request's receipt.
    coverage, _ = verified_payment(db, args[:2], inventory, invoice, fields["transfer_id"])
    issue = dict(id="", invoice=invoice, coverage=coverage, provisional=True)
    current = assess_postings(db, args, issue, inventory, conflicts, postings)
    amount, net = int(fields["amount_sen"]), postings[2][key]
    status = "posted" if net == amount else "reversed" if net == 0 else "partially reversed"
    balance = current["balance_sen"]
    summary = f"Original receipt {receipt} records {amount} sen under request {key}. "
    summary += f"The posting is {status}, with {net} sen still applied."
    summary += f" Remaining invoice balance {balance} sen." if balance is not None else " Finance must verify the invoice balance."
    finding.update(action="explanation", owner="AR clerk", state="Open", outcome="Original allocation receipt",
                   reason=summary, original_receipt=dict(id=receipt, source=ref), request_key=key,
                   posting_status=status, net_applied_sen=net, balance_sen=balance,
                   reminders=current["reminders"] if balance is not None else None,
                   sources=sorted(support.union(current["sources"])))
    return finding


def assess(db, args, issue, inventory, conflicts):
    postings = applications(db, args[:2], inventory) if issue["invoice"] else None
    finding = assess_postings(db, args, issue, inventory, conflicts, postings)
    if postings is None:
        return finding

    history = [(ref, fields) for ref, fields in records(inventory, *PAYMENT_HISTORY)
               if fields["invoice"] == issue["invoice"]]
    if not history:
        return finding
    by_key, by_id = defaultdict(dict), defaultdict(dict)
    for ref, fields in records(inventory, "allocation_receipt"):
        by_key[fields["request_key"]][ref] = fields
        by_id[fields["receipt_id"]][ref] = fields
    sources = set(finding["sources"])
    notes, holds = [], []
    for ref, fields in history:
        sources.add(ref)
        kind = inventory.sources[ref]["kind"]
        if kind == "allocation_receipt":
            key, receipt = fields["request_key"], fields["receipt_id"]
            verified, support = receipt_evidence(fields, by_key[key] | by_id[receipt], postings, conflicts)
            sources.update(support)
            if not verified:
                holds.append(f"Verify historical receipt {receipt} against the posting for request {key}.")
            else:
                notes.append(f"Original receipt {receipt} records {fields['amount_sen']} sen under request {key}.")
                if key in finding.get("posted_actions", []) and len(finding["posted_actions"]) == 1:
                    finding.setdefault("original_receipt", dict(id=receipt, source=ref))
        elif ref in conflicts:
            notes.append(f"Finance must verify the conflicting historical source {ref}.")
        elif kind == "finance_search":
            count = fields["candidate_count"]
            noun = "candidate" if count == "1" else "candidates"
            notes.append(f"Finance recorded {count} {noun} in account {fields['scope_account']} ({fields['currency']}).")
        else:
            transfer = finding.get("transfers", {}).get(fields["transfer_id"], {})
            if transfer.get("supported") and (available := transfer["available_sen"]) < int(fields["amount_sen"]):
                notes.append(f"Unapproved preview {ref} is stale. Only {available} sen remain on {fields['transfer_id']}.")
    if holds:
        finding.pop("original_receipt", None)
        finding.update(action=None, effect={}, state="Needs review", owner="finance", outcome="Verify allocation receipt",
                       reason=" ".join(dict.fromkeys(holds)))
    if notes:
        finding["reason"] += " " + " ".join(dict.fromkeys(notes))
    finding["sources"] = sorted(sources)
    return finding


def conflicting_amount(db, args, issue, received):
    """A lone explicit MYR amount in the confirmed payment span can hold, never authorise, a posting."""
    spans = db.exec_driver_sql("""SELECT span FROM claim WHERE w=? AND a=? AND complaint=? AND issue=?""",
                               (*args, issue["id"])).scalars()
    for span in spans:
        amounts = re.findall(r"\b(?:RM|MYR)\s*(\d{1,3}(?:,\d{3})+|\d{1,16})(?:\.(\d{1,2}))?(?!\w|\.\d|,\d)", span, re.I)
        if len(amounts) == 1:
            whole, fraction = amounts[0]
            if int(whole.replace(",", ""))*100 + int(fraction.ljust(2, "0")) != received:
                return True
    return False


def assess_postings(db, args, issue, inventory, conflicts, postings):
    invoice, scope = issue["invoice"], args[:2]
    finding = dict(category="payment", invoice=invoice, scope=issue["coverage"], line=None, billed=None,
                   state="Needs review", owner="finance", action=None, effect={}, basis={}, sources=[],
                   balance_sen=None, reminders="active", target=invoice, outcome="Needs verification",
                   reason="Confirm the invoice for this payment.")
    if not invoice:
        return finding
    bills = defaultdict(set)
    basis_refs = set()
    for ref, f in records(inventory, "invoice"):
        if f["invoice"] == invoice:
            bills[f["line"]].add((int(f["billed_boxes"]), int(f["unit_sen"])))
            basis_refs.add(ref)
    lines = {line: (qty, rate) for line, qty, rate in db.exec_driver_sql(
        "SELECT id,boxes,unit_sen FROM invoice_line WHERE w=? AND a=? AND invoice=?", (*scope, invoice))}
    credit, pending, credit_refs, pending_refs, valid = credits(db, scope, inventory, invoice, conflicts)
    basis_refs.update(credit_refs)
    entries, refs, net, errors, local = postings
    paid = defaultdict(int)
    used = defaultdict(int)
    posted = defaultdict(list)
    for action, amount in net.items():
        entry = next(iter(entries[action]))
        paid[entry.invoice] += amount
        used[entry.transfer] += amount
        if entry.invoice == invoice and amount:
            posted[entry.transfer].append(action)
    invoice_actions = {k for k, values in entries.items() if any(v.invoice == invoice for v in values)}
    for action in invoice_actions:
        basis_refs.update(refs[action])
    balance = sum(qty * rate for qty, rate in lines.values()) - credit - paid[invoice]
    verified = (valid and lines and -(2**63) <= balance < 2**63
                and bills == {line: {values} for line, values in lines.items()}
                and not (errors & invoice_actions or conflicts & basis_refs))
    basis_refs.update(pending_refs)
    finding.update(sources=sorted(basis_refs), pending_credits=pending)
    if not verified:
        finding["reason"] = "Reconcile the invoice charges, credit records and posted applications."
        return finding
    finding.update(balance_sen=balance, reminders="stopped" if balance == 0 else "active")
    if os.getenv("DESK_GUIDED") == "1":
        finding.update(credit_sen=credit, applied_sen=paid[invoice])
    transfers = defaultdict(list)
    advice = list(records(inventory, "remittance"))
    for ref, f in records(inventory, "transfer"):
        transfers[f["transfer_id"]].append((ref, f))
    key = issue["coverage"]
    claim_refs = set(db.exec_driver_sql("""SELECT reference FROM claim WHERE w=? AND a=? AND complaint=?
        AND issue=? AND reference IS NOT NULL""", (*args, issue["id"])).scalars())
    token = None
    if key:
        token = key.split("/", 1)[1]
    elif len(claim_refs) == 1:
        token = next(iter(claim_refs))
    identity, linked = verified_payment(db, scope, inventory, invoice, token)
    identified = set()
    if identity and key in (None, identity):
        identified.update(f["transfer_id"] for f in linked if "transfer_id" in f)
    # A verified prior posting takes precedence even when another deposit now cites this invoice.
    for transfer in sorted(identified):
        actions = sorted(posted[transfer])
        if actions:
            basis_refs.update(f["source_id"]+"@"+f["version"] for f in linked)
            finding.update(sources=sorted(basis_refs))
            if conflicts & basis_refs:
                finding["reason"] = "Verify the conflicting payment reference with finance."
                return finding
            amount = sum(net[a] for a in actions)
            finding.update(owner="AR clerk", outcome="Already posted", posted_actions=actions,
                           basis=dict(actions=actions, amount_sen=amount, balance_sen=balance),
                           reason=f"Posted {amount} sen from {transfer} under {', '.join(actions)}. Remaining balance {balance} sen.")
            if local.intersection(actions):
                finding.update(state="Resolved", outcome="Allocation posted")
            else:
                finding.update(action="explanation", state="Open")
            return finding

    candidates = {}
    for transfer, rows in sorted(transfers.items()):
        related = [(ref, f) for ref, f in advice if any(
            (f["reference"] and f["reference"] == t["reference"]) or
            (f["remittance"] and f["remittance"] == t["remittance"]) for _, t in rows)]
        if not any(f["invoice"] == invoice for _, f in rows + related):
            continue
        evidence = {ref for ref, _ in rows + related}
        transfer_actions = {k for k, values in entries.items() if any(v.transfer == transfer for v in values)}
        for action in transfer_actions:
            evidence.update(refs[action])
        basis_refs.update(evidence)
        _, t = rows[0]
        available = int(t["received_sen"]) - used[transfer]
        support, family = verified_payment(db, scope, inventory, invoice, transfer)
        signatures = {(f["reference"], f["invoice"], f["remittance"], f["received_sen"], f["state"]) for _, f in rows}
        supported = (bool(support) and len(signatures) == 1 and t["currency"] == "MYR"
                     and t["state"] == "cleared" and bool(t["reference"]) and available >= 0
                     and any(f["invoice"] == invoice and f["reference"] == t["reference"]
                             and f["remittance"] and (not t["remittance"] or f["remittance"] == t["remittance"])
                             and f["currency"] == "MYR"
                             and f in family for _, f in related)
                     and not (evidence & conflicts or transfer_actions & errors))
        candidates[transfer] = dict(available_sen=available, supported=supported)
    finding.update(sources=sorted(basis_refs), transfers=candidates)
    if balance <= 0:
        finding["reason"] = "Review the payment against the non-positive posted balance."
        return finding
    hold = invoice_payment_held(db, scope, invoice, {i for i, _ in inventory.bills})
    if hold:
        reason = f"Payments to {invoice} are on hold. Ask the customer to explicitly release the payment hold on {invoice}."
        if hold == UNCLEAR_SCOPE:
            reason = (f"The customer's payment hold has unclear invoice scope. Ask which invoices it covers "
                      f"and obtain an explicit release before allocating to {invoice}.")
        finding.update(outcome=HOLD_OUTCOME, state="Awaiting evidence", owner="finance",
                       action="request", reason=reason, effect=dict(record=reason, target=invoice))
        return finding
    plausible = [k for k, c in candidates.items() if c["available_sen"] > 0 or not c["supported"]]
    if len(plausible) > 1:
        finding.update(outcome="Competing transfers", reason="Finance must distinguish the invoice-linked transfers: " + ", ".join(plausible) + ".")
        return finding
    if candidates and not plausible:
        applied = sorted(action for action, amount in net.items() if amount
                         and next(iter(entries[action])).transfer in candidates)
        reason = "Finance must reconcile the available funds for " + ", ".join(sorted(candidates)) + "."
        if applied:
            reason += " Funds were consumed by " + ", ".join(applied) + "."
        finding.update(outcome="Funds unavailable",owner="finance",reason=reason)
        return finding
    if not plausible or not candidates[plausible[0]]["supported"]:
        reason = "Supply invoice-linked remittance identifying the transfer for " + invoice + "."
        if candidates:
            reason = "Reconcile the cleared transfer, invoice advice and available funds for " + ", ".join(candidates) + "."
        else:
            invoice_advice = [(ref, f) for ref, f in advice if f["invoice"] == invoice]
            if invoice_advice:
                basis_refs.update(ref for ref, _ in invoice_advice)
                names = sorted({f["reference"] or f["remittance"] or ref for ref, f in invoice_advice})
                reason = f"Supply the cleared transfer record for {invoice} citing {', '.join(names)}."
            # Preserve a known bank reference while asking finance for the missing invoice link.
            unlinked = [(ref, f) for ref, f in records(inventory, "transfer") if not f["invoice"]
                        and claim_refs.intersection((f["transfer_id"], f["reference"], f["remittance"]))]
            if unlinked:
                basis_refs.update(ref for ref, _ in unlinked)
                names = sorted({f["transfer_id"] for _, f in unlinked})
                if invoice_advice:
                    reason = f"Reconcile the reference on {', '.join(names)} with the existing advice for {invoice}."
                else:
                    reason = f"Supply invoice-linked remittance for {', '.join(names)} identifying {invoice}."
            finding["sources"] = sorted(basis_refs)
        finding.update(reason=reason)
        if not candidates:
            finding.update(action="request", state="Awaiting evidence", effect=dict(record=reason, target=invoice))
        return finding
    transfer = plausible[0]
    available = candidates[transfer]["available_sen"]
    finding.update(available_sen=available, transfer_id=transfer)
    if identified != {transfer}:
        finding.update(owner="AR clerk", reason=f"Confirm the verified payment reference for {transfer} on this claim.")
    elif (os.getenv("DESK_GUIDED") == "1" and issue["id"]
          and conflicting_amount(db, args, issue, int(transfers[transfer][0][1]["received_sen"]))):
        finding.update(owner="finance", outcome="Amount differs",
                       reason="The claimed amount differs from the linked transfer. Verify the remittance before posting.")
    elif (os.getenv("DESK_GUIDED") == "1" and issue["id"] and
          (pending or db.exec_driver_sql("""SELECT 1 FROM issue i JOIN complaint_issue c
              ON (i.w,i.a,i.id)=(c.w,c.a,c.issue) WHERE i.w=? AND i.a=? AND i.invoice=?
              AND i.category!='payment' AND i.state!='Resolved'""", (*scope, invoice)).first())):
        finding.update(owner="AR clerk", outcome="Partial payment" if available < balance else "Awaiting reconciliation",
                       reason=f"{available} sen verified. Resolve the related invoice claims and recheck the balance first.")
    elif available < balance and os.getenv("DESK_GUIDED") != "1":
        finding.update(outcome="Partial payment", reason=f"{available} sen available against {balance} sen due. Review the remaining {balance-available} sen.")
        if pending:
            finding.update(owner="billing", state="Awaiting completion",
                           reason=f"{available} sen available against {balance} sen due. Await billing completion for pending credit "
                                  + ", ".join(f"{k} ({v} sen)" for k, v in sorted(pending.items())) + ".")
    elif not issue["provisional"] and linked_reference_disputed(db, scope, issue, inventory, linked):
        reason = (f"The customer disputed the reference for {transfer}. Ask finance to verify the remittance "
                  f"and obtain confirmation of the intended transfer for {invoice}.")
        finding.update(action="request", owner="finance", state="Awaiting evidence", outcome="Reference disputed",
                       reason=reason, effect=dict(record=reason, target=invoice))
    elif issue["provisional"]:
        finding.update(owner="AR clerk", outcome="Reference verified",
                       reason=f"Confirm the invoice-wide issue link to {transfer} before approving allocation.")
    else:
        amount = min(available, balance)
        partial = amount < balance
        reason = f"Apply {amount} sen from {transfer} to {invoice}. Available funds are {available} sen."
        if partial:
            reason += f" The remaining balance will be {balance - amount} sen."
        finding.update(outcome="Partial payment" if partial else "Full match",
                       owner="AR clerk", state="Open", action="allocate",
                       effect=dict(invoice=invoice, transfer_id=transfer, amount_sen=amount, available_sen=available),
                       reason=reason)
    return finding


def save_balance(db, scope, finding):
    if finding["invoice"]:
        db.exec_driver_sql("""INSERT INTO payment_balance VALUES (?,?,?,?,?)
            ON CONFLICT(w,a,invoice) DO UPDATE SET balance_sen=excluded.balance_sen,reminders=excluded.reminders
            WHERE balance_sen IS NOT excluded.balance_sen OR reminders!=excluded.reminders""",
            (*scope, finding["invoice"], finding["balance_sen"], finding["reminders"]))


def post(db, args, body, action, version, inventory, conflicts):
    effect = body["effect"]
    scope = args[:2]
    sql = db.exec_driver_sql
    sql("INSERT INTO payment_allocation VALUES (?,?,?,?,?,?,?,?)",
        (*scope, action, version, effect["invoice"], effect["transfer_id"], effect["amount_sen"], datetime.now(UTC).isoformat()))
    sql("INSERT INTO payment_ledger VALUES (?,?,?,'allocation')", (*scope, action))
    issue = sql("SELECT * FROM issue WHERE w=? AND a=? AND id=?", (*scope, body["issue"])).mappings().one()
    after = assess(db, args, issue, inventory, conflicts)
    expected = body["balance_sen"] - effect["amount_sen"]
    if (expected < 0 or after["balance_sen"] != expected or after["outcome"] != "Allocation posted"
            or after["basis"]["amount_sen"] != effect["amount_sen"]):
        raise ValueError("Posted allocation did not match the reviewed amount and balance")
    save_balance(db, scope, after)
    sql("UPDATE invoice SET revision=revision+1,posting_state='posted' WHERE w=? AND a=? AND id=?", (*scope, effect["invoice"]))
    sql("UPDATE issue SET effect_state='posted' WHERE w=? AND a=? AND id=?", (*scope, body["issue"]))
    return dict(origin_action=action, balance_sen=after["balance_sen"], reminders=after["reminders"])
