"""Customer instructions that suspend all payments against a specific invoice."""
import re
from functools import lru_cache
from itertools import groupby
from operator import itemgetter

from .payment_instructions import JOIN, POLITE, TRANSFER_RESTRICTION, TRANSFER_START

HOLD_OUTCOME = "Invoice payments on hold"
UNCLEAR_SCOPE = "Unclear invoice scope"

_PAYMENTS = (r"(?:(?:(?:any|all|further|incoming|new|future)\s+)*(?:payments|transfers|deposits|funds)"
             r"|(?:any|each|every)\s+(?:(?:further|incoming|new|future)\s+)*(?:payment|transfer|deposit))")
_HOLD = (r"(?:(?:do\s+not|don['’]t|never)\s+(?:apply|allocate|post|use)|hold|pause|stop|suspend)\s+"
         + _PAYMENTS)
_RELEASE = (r"(?:(?:release|lift|remove)\s+(?:the\s+)?(?:invoice-wide\s+)?payment\s+hold"
            r"|resume\s+(?:(?:applying|posting|allocating)\s+)?payments)")
_POLITE = r"(?:(?:please|kindly)\s+)?"
_PLACE = r"(?:put|place)\s+" + _PAYMENTS
_COMMAND = r"(?:" + _HOLD + "|" + _PLACE + r"\s+on\s+hold)"
_DESTINATION = r"\s+(?:to|on|for|against)\s+"
_HOLD_FOR = re.compile(POLITE + _COMMAND + _DESTINATION + r"(?P<targets>.+)", re.I | re.S)
_PLACE_FOR = re.compile(POLITE + _PLACE + _DESTINATION + r"(?P<targets>.+?)\s+on\s+hold", re.I | re.S)
_FINAL_HOLD = re.compile(r"(?<![\w-])" + POLITE + _COMMAND + r"$", re.I)
_HOLD_VERB = re.compile(rf"\b(?:{_COMMAND}|{_PLACE})\b", re.I)
_CONDITION = re.compile(r"\b(?:until|pending(?!\s+invoices?\b)|while|unless|for\s+now|(?:only\s+)?if|"
                        r"when|once|provided|after|before)\b", re.I)
# Invoice names are masked before splitting. A prefixed invoice list stays with
# its command, including when it follows a separate instruction in this message.
_INVOICE_PREFIX = (r"(?:(?:for|on|regarding)\s+)?(?:invoices?\s+)?~+"
                   r"(?:[\s,;&/]+(?:(?:and|or|invoices?)\s+)*~+)*\s*[,;:]?\s+")
_INVOICE_START = rf"(?:{_INVOICE_PREFIX})?{_POLITE}(?:{_HOLD}|{_PLACE}|{_RELEASE})\b"
_SEPARATOR = re.compile(r"[.!?](?=\s|$)|;(?!\s*(?:invoice\s+)?~)|" + JOIN, re.I)
_INSTRUCTION_START = re.compile(rf"{POLITE}(?:{_INVOICE_START}|{TRANSFER_START})", re.I)
_RESTRICTION = re.compile(rf"(?:{_HOLD_VERB.pattern}|{TRANSFER_RESTRICTION})", re.I)
_TRANSFER_RESTRICTION = re.compile(TRANSFER_RESTRICTION, re.I)
_LIST_WORDS = re.compile(r"""\b(?:invoices?|and|or|both|either|of|the|to|for|on|against|regarding)\b|[\s,;&/"'“”‘’]+""", re.I)


@lru_cache(maxsize=64)
def _invoice_names(invoices):
    # Prefer the longest registered name, including names containing punctuation.
    names = [re.escape(name) for name in sorted(invoices, key=len, reverse=True)]
    names.append(r"INV-[\w-]+")
    return re.compile(r"(?<![\w-])(?:" + "|".join(names) + r")(?![\w-])", re.I)


def _clauses(text, names):
    """Partition the original text without splitting a coordinated invoice list."""
    # Bank conditions and independent commands can follow a list. Invoice IDs
    # themselves can contain words and punctuation that look like clause breaks.
    syntax = names.sub(lambda m: "~" * len(m[0]), text)
    start = 0
    separators = list(_SEPARATOR.finditer(syntax))
    for i, boundary in enumerate(separators):
        prefix = syntax[start:boundary.start()]
        if boundary[0][0] not in ".!?":
            if "~" in prefix and not _LIST_WORDS.sub("", prefix.replace("~", "")):
                continue  # "For INV-A and INV-B, please hold all payments."
            if boundary[0][0] != ";" and not _INSTRUCTION_START.match(syntax, boundary.end()):
                # An introductory phrase can precede a withdrawal. Preserve it
                # for transfer assessment without treating a list item as an order.
                stop = separators[i+1].start() if i+1 < len(separators) else len(syntax)
                condition = _CONDITION.search(syntax, boundary.end(), stop)
                if not _RESTRICTION.search(syntax, boundary.end(), condition.start() if condition else stop):
                    continue
        yield start, boundary.start(), syntax[start:boundary.start()]
        start = boundary.end()
    yield start, len(text), syntax[start:]


def _hold_targets(text, syntax, names, verb):
    """Return named invoices, None for unclear scope, or an empty set for other text."""
    if not verb:
        return set()
    condition = _CONDITION.search(syntax, verb.end())
    clause = text[:condition.start() if condition else len(text)].strip(" \t\r\n,")
    match = _HOLD_FOR.fullmatch(clause) or _PLACE_FOR.fullmatch(clause)
    if match:
        targets = match["targets"]
    elif order := _FINAL_HOLD.search(clause):
        targets = clause[:order.start()].strip().rstrip(",;:–—-").strip()
        if not targets:
            return None
        if re.search(r"\b(?:not|never|don['’]t)\s*$", targets, re.I):
            return set()
    else:
        # A restrictive command with an unknown preamble or suffix must not
        # silently authorize posting. Leave an actual negation alone.
        if ("~" in syntax and not re.search(r"\b(?:not|never|don['’]t)\s*$", syntax[:verb.start()], re.I)):
            return None
        return set()
    ids = {m.group().casefold() for m in names.finditer(targets)}
    if ids or re.search(r"\b(?:invoices?|it|them|those|these|the other one)\b", targets, re.I):
        remainder = _LIST_WORDS.sub("", names.sub(" ", targets))
        # An unresolved list member might refer to any invoice in this account.
        return ids if ids and not remainder else None
    return set()


@lru_cache(maxsize=256)
def _release(invoice):
    target = r"""(?:invoice\s+)?["'“‘]?""" + re.escape(invoice) + r"""["'”’]?"""
    prefix = r"(?:(?:for|on|regarding)\s+)?" + target + r"\s*[,;:\u2013\u2014-]?\s+"
    destination = r"\s+(?:to|on|for|against)\s+" + target

    return re.compile(rf"\s*(?:{prefix}{_POLITE}{_RELEASE}|{_POLITE}{_RELEASE}{destination})\s*[.!]?\s*", re.I)


def _instructions(text, names):
    for start, end, syntax in _clauses(text, names):
        clause = text[start:end].strip(" \r\n\t,")
        if not clause:
            continue
        verb = _HOLD_VERB.search(syntax)
        targets = _hold_targets(text[start:end], syntax, names, verb)
        release = None
        if targets is not None and not targets:
            name = names.search(clause)
            if name and _release(name[0]).fullmatch(clause):
                release = name[0].casefold()
        yield start, end, targets, release, verb


_QUALIFIED = re.compile(r"\?|" + _CONDITION.pattern, re.I)


def invoice_payment_held(db, scope, invoice, invoices):
    """Read the latest explicit invoice instruction across this account's complaints."""
    names = _invoice_names(tuple(sorted(invoices | {invoice})))
    target = invoice.casefold()
    messages = db.exec_driver_sql("""SELECT r.message IS NULL AS new_message,r.received,m.body
        FROM message m LEFT JOIN intake_receipt r
          ON (r.w,r.a,r.complaint,r.message)=(m.w,m.a,m.complaint,m.id)
        WHERE m.w=? AND m.a=? AND m.sender='customer'
        ORDER BY new_message DESC,r.received DESC""", scope)
    # The in-flight customer message is visible before intake writes its receipt.
    # A release must be strictly later than a hold, even for tied historical timestamps.
    for _, simultaneous in groupby(messages, key=itemgetter(0, 1)):
        released = unclear = False
        for _, _, body in simultaneous:
            # Grant a release only when every substantive clause is a clear
            # invoice instruction. Holds take precedence at the same timestamp.
            explicit_release = False
            unqualified = not _QUALIFIED.search(names.sub("~", body))
            for _, _, targets, release, _ in _instructions(body, names):
                if targets is None:
                    unclear = True
                elif target in targets:
                    return HOLD_OUTCOME
                if release == target:
                    explicit_release = True
                if not targets and not release:
                    unqualified = False
            if explicit_release and unqualified:
                released = True
        if unclear:
            return UNCLEAR_SCOPE
        if released:
            return False
    return False


def transfer_correspondence(text, invoices):
    """Yield ordinary text and restriction-only text in the customer's order."""
    names = _invoice_names(tuple(sorted(invoices)))
    ordinary = []
    cursor = 0
    for start, end, targets, release, verb in _instructions(text, names):
        if targets is not None and not targets and not release:
            continue
        ordinary.append(text[cursor:start])
        cursor = end
        if verb:
            # Check the original wording for additional withdrawals even when no
            # clause separator was recognized. A bank name in an invoice condition
            # alone is neither a withdrawal nor permission to use the transfer.
            begin = start + verb.start()
            placed = _PLACE_FOR.match(text, begin, end)
            # In "place payments for ... on hold", keep the original operands.
            tail = (placed["targets"] + " " + text[placed.end():end] if placed
                    else text[start + verb.end():end])
            remainder = text[start:begin] + " " + tail
            if _TRANSFER_RESTRICTION.search(remainder):
                yield " ".join(ordinary), False
                ordinary.clear()
                yield remainder, True
    ordinary.append(text[cursor:])
    yield " ".join(ordinary), False
