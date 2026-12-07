"""Match payment references and retain customer disputes across linked complaints."""
import re

from .routing import disclaims_reference, mentioned

PAYMENT_ALIASES = ("reference", "transfer_id", "remittance")
REFERENCE_LABEL = re.compile(
    r"\b(?:bank|payment|transfer|remittance|wire)\s+ref(?:erence)?s?\b"
    r"(?:\s+(?:numbers?|no\.?))?(?:\s+(?:is|was|are|were))?\s*[:=#]?\s*", re.I)
REFERENCE_VALUE = re.compile(r"""["“]([^"”]+)["”]|['‘]([^'’]+)['’]|([^\s,;!?]+)""")
# An alternative may be an unknown, entirely alphabetic identifier.
NEXT_REFERENCE = re.compile(r"(?:\s*[,;|/]\s*(?:(?:and/or|and|or)\b\s*)?|\s+(?:and/or|and|or)\b\s*)", re.I)
EITHER_REFERENCE = re.compile(r"(?P<left>[\w-]+)\s+(?:and/or|or)\s+(?P<right>[\w-]+)", re.I)
REQUEST_CLAUSE = re.compile(
    r"(?:(?:can|could|would|will)\s+you\b|(?:please\s+|kindly\s+)?"
    r"(?:confirm|check|verify|tell|advise|explain|show|send|provide)\s+"
    r"(?:whether|if|that|when|why|how|which|what|the|me|us|a|an|it|its)\b)", re.I)
WITHDRAWAL = re.compile(
    r"\b(?:do\s+not|don['’]t|never)\s+(?:allocate\b|(?:post|apply|use)\s+(?:(?:this|that|the|our|my)\s+)?"
    r"(?:payment|wire|transfer|deposit|allocation|funds)\b)"
    r"|\b(?:hold|pause|stop|cancel)\s+(?:(?:this|that|the|our|my|its)\s+)?(?:allocation|payment|transfer)\b"
    r"|\b(?:withdraw|retract|revoke)\s+(?:(?:my|our|the|previous|prior|earlier|payment)\s+)*"
    r"(?:authorization|approval|confirmation)\b", re.I)
USE_INSTEAD = re.compile(r"\buse\s+([\w-]+)\s+instead\b", re.I)
SEPARATE_PAYMENT = re.compile(r"\b(?:another|additional|separate|second)\s+(?:payment|transfer|deposit|wire)\b", re.I)
DIRECTIVE_BREAK = re.compile(
    r"[.!?;\n]|(?:,\s*|\b(?:and|but|then)\s+)(?=(?:(?:please|instead|then)\s+)*"
    r"(?:use|apply|allocate|post|stop|hold|pause|cancel|withdraw|retract|revoke|do\s+not|don't)\b)", re.I)
WITHDRAWN_REFERENCE = re.compile(r"\s+(?:of|on)\s+(?:(?:the|our|my)\s+)?", re.I)
PAYMENT_PRONOUN = re.compile(r"\b(?:it|its|(?:this|that)\s+(?:transfer|payment|wire|deposit|allocation))\b", re.I)
PRONOUN_WITHDRAWAL = re.compile(
    r"\b(?:(?:cancel|pause|hold|stop)|(?:do\s+not|don['’]t|never)\s+(?:post|apply|use))\s+"
    r"(?:it|that\s+one|this\s+one)\b", re.I)


def withdrawal_targets(text, aliases):
    """Read references in the withdrawal directive separately from a new payment instruction."""
    targets = set()
    canonical = {a.casefold(): a for a in aliases}
    previous = set()
    for clause in filter(str.strip, DIRECTIVE_BREAK.split(text)):
        antecedents = previous
        previous = {a for a in aliases if mentioned(a, clause)}
        instruction = WITHDRAWAL.search(clause)
        if not instruction:
            if antecedents and PRONOUN_WITHDRAWAL.search(clause):
                targets.update(antecedents)
            continue
        explicit = previous.copy()
        # A customer can cancel a previously unknown transfer. Keep its name so
        # a different, proposed transfer cannot be mistaken for the canceled one.
        tail = clause[instruction.end():]
        intro = WITHDRAWN_REFERENCE.match(tail)
        if intro:
            tail = tail[intro.end():]
            label = REFERENCE_LABEL.match(tail)
            if label:
                tail = tail[label.end():]
            value = REFERENCE_VALUE.match(tail)
            if value:
                ref = next(s for s in value.groups() if s)
                if ref.casefold() not in {"my", "our", "the", "this", "that", "it", "invoice"}:
                    explicit.add(canonical.get(ref.casefold(), ref))
        if explicit:
            targets.update(explicit)
        elif antecedents and not SEPARATE_PAYMENT.search(clause) and (
            PAYMENT_PRONOUN.search(clause[instruction.start():])
            or (not tail.strip() and re.search(r"\b(?:payment|allocation|transfer)\b", instruction.group(), re.I))
        ):
            # A replacement named in the next directive is never the antecedent.
            # If the preceding clause named alternatives, keep those in finance review.
            targets.update(antecedents)
    return targets


def named_payment_references(finance, text):
    """Return all named references and the subset the customer rejects or doubts."""
    aliases = {row[k] for row in finance for k in PAYMENT_ALIASES if row.get(k)}
    named = {alias for alias in aliases if mentioned(alias, text)}
    # People often omit the label in a follow-up ("WIRE-1 or UNKNOWN").
    # Anchor the pair to an imported alias so ordinary prose isn't a reference.
    recognized = {a.casefold(): a for a in named}
    for pair in EITHER_REFERENCE.finditer(text):
        left, right = pair.groups()
        if ((left.casefold() in recognized or right.casefold() in recognized)
                and not REQUEST_CLAUSE.match(text[pair.start("right"):])):
            named.update(recognized.get(ref.casefold(), ref) for ref in (left, right))
    for ref in USE_INSTEAD.findall(text):
        if ref.casefold() not in {"it", "this", "that", "one"}:
            named.add(recognized.get(ref.casefold(), ref))
    # A supplied reference may be absent from the imports. Keep its original spelling.
    known = {alias.casefold() for alias in named}
    for label in REFERENCE_LABEL.finditer(text):
        tail = text[label.end():]
        while True:
            value = REFERENCE_VALUE.match(tail)
            # An unreadable reference must also prevent fallback to another deposit.
            ref = next((s.strip().rstrip(".") for s in value.groups() if s), "") if value else ""
            if ref.casefold() not in known:
                named.add(ref or "(unspecified reference)")
            separator = NEXT_REFERENCE.match(tail, value.end()) if value else None
            if not separator:
                break
            tail = tail[separator.end():]
            if REQUEST_CLAUSE.match(tail):
                break
    # Strip payment labels for the scope check only. Keep the original
    # identifiers for evidence matching, including unknown references.
    scope_text = REFERENCE_LABEL.sub("", text)
    disputed = {ref for ref in named if disclaims_reference(ref, scope_text) or
                (scope_text != text and disclaims_reference(ref, text))}
    withdrawn = withdrawal_targets(text, named)
    return named | withdrawn, disputed | withdrawn


def confirms_payment(text, invoice, refs):
    """Require an affirmative identification. A mention or a question cannot lift a hold."""
    if not refs:
        return False
    token = "(?:" + "|".join(re.escape(ref) for ref in refs) + ")"
    bill = re.escape(invoice)
    label = r"(?:(?:the |our )?(?:(?:bank|payment|wire|transfer|remittance) )?(?:reference|ref)\s*[:#]?\s*)?"
    affirmation = (r"(?:(?:i|we) (?:have )?(?:verified|confirmed|confirm)|(?:please )?use|"
                   r"(?:the |our )?(?:correct|intended) (?:payment |bank |transfer )?reference is)\s+")
    return bool(re.fullmatch(rf"(?:for {bill},\s*)?{affirmation}{label}[\"'“‘]?{token}[\"'”’]?"
                             rf"(?: (?:for|on) (?:invoice )?{bill})?\.?(?:\s+please use (?:this one|it)\.?)?",
                             text.strip(), re.I))


def withdraws_payment(text, aliases):
    for clause in re.split(r"[.!?;\n]", text):
        instruction = WITHDRAWAL.search(clause)
        if not instruction:
            continue
        # A complaint may also contain a delivery or pricing confirmation.
        if (re.search(r"\b(?:delivery|shipment|receipt signature|price|pricing|discount)\b", clause, re.I)
                and not re.search(r"\b(?:allocat\w*|payment|transfer|deposit|wire|funds)\b", clause, re.I)):
            continue
        separate = SEPARATE_PAYMENT.search(clause)
        if separate and not any(mentioned(a, clause) for a in aliases):
            if separate.start() < instruction.start() or re.fullmatch(
                    r"\s*(?:(?:a|the|my|our)\s+)?", clause[instruction.end():separate.start()], re.I):
                continue
        return True
    return False


def challenges_payment(text, aliases, named, disputed):
    if disputed & aliases or withdraws_payment(text, aliases):
        return True
    active = named - disputed
    if not active - aliases:
        return False  # Several names can identify the same verified transfer.
    if named.isdisjoint(aliases):
        # A second payment on this invoice can have its own claim. Only treat it
        # separately when the customer introduces it before the named references.
        relevant = [c for c in re.split(r"[.!?;\n]", text) if any(mentioned(ref, c) for ref in active)]
        if relevant and all((m := SEPARATE_PAYMENT.search(c)) and
                            not any(mentioned(ref, c[:m.start()]) for ref in active)
                            for c in relevant):
            return False
    # A conflicting live reference is enough to lose certainty about this claim.
    # Do not require a particular correction phrase before holding the transfer.
    return True


def for_invoice(text, invoices, invoice):
    """Keep a follow-up sentence with the invoice most recently identified."""
    bills = {i for i in invoices if mentioned(i, text)}
    if len(bills) <= 1:
        return text if not bills or invoice in bills else ""
    parts = []
    current = bills
    for clause in re.findall(r"[^.!?;\n]+[.!?;]*", text):
        current = {i for i in bills if mentioned(i, clause)} or current
        if invoice in current:
            parts.append(clause)
    return " ".join(p.strip() for p in parts)


def linked_reference_disputed(db, scope, issue, inventory, linked):
    """Fold stored customer messages for this verified identity, separately for each parent."""
    aliases = {row[k] for row in linked for k in PAYMENT_ALIASES if row.get(k)}
    invoice = issue["invoice"]
    invoices = {inv for inv,_ in inventory.bills}
    pending = set()
    # Intake publishes findings inside the same transaction, just before writing
    # the newest message's receipt. Process that message after the receipted ones.
    # A clerk may later edit the issue split. Its recorded finding still ties
    # the original complaint to the transfer until that customer reconciles it.
    messages = db.exec_driver_sql("""WITH identity AS (
          SELECT w,a,id FROM issue WHERE w=? AND a=? AND invoice=? AND coverage=?
          AND category='payment' AND provisional=0
        ), parents AS (
          SELECT c.w,c.a,c.complaint FROM complaint_issue c JOIN identity i ON (c.w,c.a,c.issue)=(i.w,i.a,i.id)
          UNION
          SELECT f.w,f.a,f.complaint FROM delivery_finding f JOIN identity i ON (f.w,f.a,f.issue)=(i.w,i.a,i.id)
        )
        SELECT m.complaint,m.body,c.complaint IS NOT NULL FROM message m
        LEFT JOIN parents c ON (m.w,m.a,m.complaint)=(c.w,c.a,c.complaint)
        LEFT JOIN intake_receipt r ON (r.w,r.a,r.complaint,r.message)=(m.w,m.a,m.complaint,m.id)
        WHERE m.w=? AND m.a=? AND m.sender='customer'
        ORDER BY m.complaint,r.message IS NULL,json_extract(r.receipt,'$.facts_revision'),r.received,m.id""",
        (*scope, invoice, issue["coverage"], *scope))
    for case, text, linked_parent in messages:
        text = for_invoice(text, invoices, invoice)
        if not text:
            continue
        # Across unlinked conversations require an explicit invoice and a known
        # alias. An unscoped withdrawal or another transfer cannot create a hold.
        if not linked_parent and not (
            (case in pending or mentioned(invoice, text)) and any(mentioned(a, text) for a in aliases)
        ):
            continue
        named, disputed = named_payment_references(inventory.finance, text)
        if (linked_parent and challenges_payment(text, aliases, named, disputed)) or (
            not linked_parent and named & aliases and (
                disputed & aliases or (named <= aliases and not USE_INSTEAD.search(text)
                                       and withdraws_payment(text, aliases))
            )
        ):
            pending.add(case)
        elif case in pending and not disputed and named <= aliases and confirms_payment(text, invoice, named):
            pending.remove(case)
    return bool(pending)
