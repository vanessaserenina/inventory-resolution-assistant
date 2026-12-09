"""Customer instructions that suspend all payments against a specific invoice."""
import re
from functools import lru_cache
from itertools import groupby
from operator import itemgetter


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
_HOLD_FOR = re.compile(_POLITE + _COMMAND + _DESTINATION + r"(?P<targets>.+)", re.I | re.S)
_PLACE_FOR = re.compile(_POLITE + _PLACE + _DESTINATION + r"(?P<targets>.+?)\s+on\s+hold", re.I | re.S)
_FINAL_HOLD = re.compile(r"(?<![\w-])" + _POLITE + _COMMAND + r"$", re.I)
_HOLD_VERB = re.compile(r"\b(?:apply|allocate|post|use|hold|pause|stop|suspend|put|place)\b", re.I)
_CONDITION = re.compile(r"\b(?:until|pending(?!\s+invoices?\b)|while|unless|for\s+now)\b", re.I)
_NEW_INSTRUCTION = (_POLITE + r"(?:i|we|my|our|do\s+not|don['’]t|never|hold|stop|cancel|pause|put|place|"
                    r"use|apply|allocate|confirm|release|withdraw|revoke)\b")
_NEXT_CLAUSE = re.compile(r"[.!?](?=\s|$)|;(?!\s*~)|(?:[,\n]\s*|\b(?:and|but|then)\s+)(?="
                          + _NEW_INSTRUCTION + ")", re.I)
_LIST_WORDS = re.compile(r"""\b(?:invoices?|and|or|both|either|of|the|to|for|on|against|regarding)\b|[\s,;&/"'“”‘’]+""", re.I)


@lru_cache(maxsize=64)
def _invoice_names(invoices):
    # Prefer the longest registered name, including names containing punctuation.
    names = [re.escape(name) for name in sorted(invoices, key=len, reverse=True)]
    names.append(r"INV-[\w-]+")
    return re.compile(r"(?<![\w-])(?:" + "|".join(names) + r")(?![\w-])", re.I)


def _holds(text, names):
    """Yield each directive's span and invoice set. None requires scope clarification."""
    # Bank conditions and independent commands can follow a list. Invoice IDs
    # themselves can contain words and punctuation that look like clause breaks.
    syntax = names.sub(lambda m: "~" * len(m[0]), text)
    start = 0
    for boundary in _NEXT_CLAUSE.finditer(syntax):
        prefix = syntax[start:boundary.start()]
        if boundary[0][0] in ",;\n" and "~" in prefix and not _LIST_WORDS.sub("", prefix.replace("~", "")):
            continue  # "For INV-A and INV-B, please hold all payments."
        yield from _clause_hold(text, syntax, start, boundary.start(), names)
        start = boundary.end()
    yield from _clause_hold(text, syntax, start, len(text), names)


def _clause_hold(text, syntax, start, end, names):
    verb = _HOLD_VERB.search(syntax, start, end)
    if not verb:
        return
    condition = _CONDITION.search(syntax, verb.end(), end)
    clause = text[start:condition.start() if condition else end].strip(" \t\r\n,")
    match = _HOLD_FOR.fullmatch(clause) or _PLACE_FOR.fullmatch(clause)
    if match:
        targets = match["targets"]
    elif order := _FINAL_HOLD.search(clause):
        targets = clause[:order.start()].strip().rstrip(",;:–—-").strip()
        if not targets:
            yield start, end, None
            return
        if re.search(r"\b(?:not|never|don['’]t)\s*$", targets, re.I):
            return
    else:
        return
    ids = {m.group().casefold() for m in names.finditer(targets)}
    if ids or re.search(r"\b(?:invoices?|it|them|those|these|the other one)\b", targets, re.I):
        remainder = _LIST_WORDS.sub("", names.sub(" ", targets))
        # An unresolved list member might refer to any invoice in this account.
        yield start, end, ids if ids and not remainder else None


@lru_cache(maxsize=256)
def _release(invoice):
    target = r"""(?:invoice\s+)?["'“‘]?""" + re.escape(invoice) + r"""["'”’]?"""
    prefix = r"(?:(?:for|on|regarding)\s+)?" + target + r"\s*[,;:\u2013\u2014-]?\s+"
    destination = r"\s+(?:to|on|for|against)\s+" + target

    return re.compile(rf"\s*(?:{prefix}{_POLITE}{_RELEASE}|{_POLITE}{_RELEASE}{destination})\s*[.!]?\s*", re.I)


def invoice_payment_held(db, scope, invoice, invoices):
    """Read the latest explicit invoice instruction across this account's complaints."""
    names = _invoice_names(tuple(sorted(invoices | {invoice})))
    release = _release(invoice)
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
            for _, _, targets in _holds(body, names):
                if targets is None:
                    unclear = True
                elif invoice.casefold() in targets:
                    return HOLD_OUTCOME
            if release.fullmatch(body):
                released = True
        if unclear:
            return UNCLEAR_SCOPE
        if released:
            return False
    return False


def transfer_correspondence(text, invoices):
    """Exclude invoice orders and their conditions from transfer-specific disputes."""
    if any(_release(invoice).fullmatch(text) for invoice in invoices):
        return ""
    names = _invoice_names(tuple(sorted(invoices)))
    for start, end, _ in reversed(list(_holds(text, names))):
        text = text[:start] + " " + text[end:]
    return text
